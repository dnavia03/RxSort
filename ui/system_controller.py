"""Prototype controller: shared inference; motor-free touchscreen validation."""
from contextlib import ExitStack
from datetime import datetime, timezone
import json
from ui.pill_catalog import DEMO_PILLS
from ui.bin_assignment import next_available_bin
from vision.camera import CaptureQualityError
from config import (ROOT, MODELS, FILES, DEFAULT_MODEL_PAIR, LABEL_TO_PILL_ID,
                    PILL_IMAGE_FOLDER, CONFIDENCE_THRESHOLD)
from ai_interface.decision_logic import decision
from ai_interface.edge_impulse_interface import open_model, classify
from vision.camera import open_cameras, capture_pair, safe_call
from ui.unsupervised_demo import run_unsupervised_cycle, run_reject_cycle

class RxSortHardwareError(RuntimeError):
    pass

class RxSortController:
    def __init__(self, confidence_threshold=CONFIDENCE_THRESHOLD, model_pair=DEFAULT_MODEL_PAIR, supervised_demo=False, unsupervised_demo=False):
        self.confidence_threshold = confidence_threshold
        self.model_pair = model_pair
        self.initialized = False
        self.busy = False
        self.stack = ExitStack()
        self.runs = ROOT / "runtime" / "ui_scans"
        self.supervised_demo = supervised_demo
        self.unsupervised_demo = unsupervised_demo
        self.pending = None
        self.motion_fault = False
        self.phase = "idle"
        self.bin_assignments = {}
        self.pending_delivery = None
        self.reject_pending = False

    def initialize(self, progress_callback=None):
        if self.initialized:
            return
        try:
            import cv2
            from hardware import lighting
            from vision import crop_settings
            self.cv2, self.lighting, self.crops = cv2, lighting, crop_settings
            self.stack.callback(safe_call, lighting.lights_off)
            lighting.lights_off()
            self._progress(progress_callback, 0.2, "Loading current AI models...")
            self.runners = {side: open_model(MODELS / FILES[self.model_pair][side], self.stack)[0]
                            for side in ("top", "bottom")}
            self._progress(progress_callback, 0.6, "Starting both cameras...")
            self.cameras = open_cameras(self.stack)
            if self.supervised_demo or self.unsupervised_demo:
                from hardware import carousel, pusher
                self.carousel, self.pusher = carousel, pusher
                self.stack.callback(safe_call, carousel.shutdown_carousel)
                if carousel.initialize_carousel() is False:
                    raise RxSortHardwareError("Carousel initialization failed")
                carousel.home_carousel()
                self.stack.callback(safe_call, pusher.shutdown_pusher)
                if pusher.initialize_pusher() is False:
                    raise RxSortHardwareError("Pusher initialization failed")
            self.initialized = True
            mode = "unsupervised demonstration" if self.unsupervised_demo else ("supervised demonstration" if self.supervised_demo else "motor-free validation")
            self._progress(progress_callback, 1.0, f"Ready: {mode}")
        except Exception as exc:
            self.stack.close()
            raise RxSortHardwareError(str(exc)) from exc

    def _scan_once(self, progress_callback=None):
        try:
            folder = self.runs / datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S_%fZ")
            self._progress(progress_callback, 0.15, "Capturing images...")
            images = capture_pair(self.cameras, folder, self.lighting, self.crops, self.cv2)
            predictions = {}
            for side in ("top", "bottom"):
                self._progress(progress_callback, 0.5 if side == "top" else 0.75, f"Classifying {side}...")
                predictions[side] = classify(self.runners[side], images[side], folder / f"{side}_sdk.jpg", self.cv2)
            top, bottom = predictions["top"], predictions["bottom"]
            result = decision(top, bottom, threshold=self.confidence_threshold)
            label = result.get("label")
            output = {"decision": {"CANDIDATE": "IDENTIFIED", "EMPTY": "EMPTY", "REVIEW": "REVIEW"}[result["action"]],
                      "label": label, "pill_id": LABEL_TO_PILL_ID.get(label),
                      "confidence": min(top["confidence"], bottom["confidence"]),
                      "reason": result["reason"], "top": top, "bottom": bottom}
            (folder / "result.json").write_text(json.dumps(output, indent=2))
            self._progress(progress_callback, 1.0, result["reason"])
            return output
        except CaptureQualityError as exc:
            return {"decision": "REVIEW", "reason": str(exc) + ". Reposition and rescan."}
        except Exception as exc:
            raise RxSortHardwareError(str(exc)) from exc

    def scan_and_identify(self, progress_callback=None):
        if self.unsupervised_demo:
            raise RxSortHardwareError("Use unsupervised_cycle in automatic demo mode")
        if not self.initialized or self.busy or self.motion_fault or self.phase != "idle":
            raise RxSortHardwareError("Controller is not ready")
        self.pending = None
        self.busy = True
        try:
            output = self._scan_once(progress_callback)
            if self.supervised_demo and output["decision"] == "IDENTIFIED":
                self.pending = output.copy()
            return output
        finally:
            self.busy = False

    def unsupervised_cycle(self, stop_requested, progress_callback=None, on_route=None):
        if not self.unsupervised_demo or not self.initialized or self.busy or self.motion_fault or self.phase != "idle":
            raise RxSortHardwareError("Unsupervised demonstration not ready")
        self.reject_pending = False
        self.busy = True
        try:
            result = run_unsupervised_cycle(
                scan=lambda: self._scan_once(),
                rotate=self.carousel.rotate_to_bin,
                push=self.pusher.push_cycle,
                assignments=self.bin_assignments,
                stop_requested=stop_requested,
                progress=lambda msg: self._progress(progress_callback, 0, msg),
                on_route=on_route,
            )
            if result["status"] == "FAULT":
                self.motion_fault = True
            self.reject_pending = (result["status"] == "REVIEW"
                                   or (result["status"] == "WAITING"
                                       and not result.get("empty_confirmed_by_ai")))
            # Record actual command outcomes; no physical destination feedback.
            log = self.runs / "unsupervised_cycles.jsonl"
            log.parent.mkdir(parents=True, exist_ok=True)
            with log.open("a") as f:
                f.write(json.dumps({"timestamp": datetime.now(timezone.utc).isoformat(), **result}) + "\n")
            return result
        except BaseException:
            self.motion_fault = True
            raise
        finally:
            self.busy = False

    def eject_uncertain_specimen(self, stop_requested, progress_callback=None):
        """One operator-requested reject cycle, only after an uncertain scan."""
        if (not self.unsupervised_demo or not self.initialized or self.busy
                or self.motion_fault or self.phase != "idle" or not self.reject_pending):
            raise RxSortHardwareError("No uncertain specimen eligible for ejection")
        self.reject_pending = False
        self.busy = True
        try:
            result = run_reject_cycle(
                rotate=self.carousel.rotate_to_bin,
                push=self.pusher.push_cycle,
                stop_requested=stop_requested,
                progress=lambda msg: self._progress(progress_callback, 0, msg),
            )
            if result["status"] == "FAULT":
                self.motion_fault = True
            log = self.runs / "unsupervised_cycles.jsonl"
            log.parent.mkdir(parents=True, exist_ok=True)
            with log.open("a") as f:
                f.write(json.dumps({"timestamp": datetime.now(timezone.utc).isoformat(),
                                    **result}) + "\n")
            return result
        except BaseException:
            self.motion_fault = True
            raise
        finally:
            self.busy = False

    def cancel_candidate(self):
        if self.phase != "idle" or self.busy:
            raise RxSortHardwareError("Cannot cancel during motion")
        self.pending = None

    def preview_demo_bin(self, pill_id):
        return next_available_bin(pill_id, self.bin_assignments)

    def position_demo_bin(self, verified_label):
        if not self.supervised_demo or not self.initialized or self.motion_fault or self.busy or self.phase != "idle":
            raise RxSortHardwareError("Demo movement is not enabled or ready")
        candidate = self.pending
        self.pending = None
        if not candidate or candidate["label"] != verified_label:
            raise RxSortHardwareError("Known specimen does not match AI candidate; rescan")
        bin_number = self.preview_demo_bin(candidate["pill_id"])
        if bin_number is None:
            raise RxSortHardwareError("No available medication bin or unsupported specimen")
        self.busy = True
        try:
            self.carousel.rotate_to_bin(bin_number)
            self.pending_delivery = (candidate["pill_id"], bin_number)
            self.phase = "positioned"
            return bin_number
        except BaseException:
            self.motion_fault = True
            raise
        finally:
            self.busy = False

    def push_demo_specimen(self):
        if not self.supervised_demo or not self.initialized or self.motion_fault or self.busy or self.phase != "positioned":
            raise RxSortHardwareError("No confirmed positioned demonstration")
        self.busy = True
        try:
            self.pusher.push_cycle()
            self.phase = "awaiting_drop"
        except BaseException:
            self.motion_fault = True
            raise
        finally:
            self.busy = False

    def confirm_demo_drop(self):
        if self.phase != "awaiting_drop" or self.busy or self.motion_fault:
            raise RxSortHardwareError("No completed cycle to confirm")
        if self.pending_delivery is None:
            raise RxSortHardwareError("No pending delivery")
        pill_id, bin_number = self.pending_delivery
        self.bin_assignments[pill_id] = bin_number
        self.pending_delivery = None
        self.phase = "idle"
        return bin_number

    def stop_demo(self):
        self.reject_pending = False
        self.pending = None
        self.motion_fault = True

    def get_pill_info(self, pill_id, fallback_label=""):
        entry = DEMO_PILLS.get(pill_id)
        if entry is None or (fallback_label and entry["name"] != fallback_label):
            raise RxSortHardwareError("Unsupported or mismatched catalog entry")
        return entry.copy()

    def shutdown(self, suppress_errors=False):
        if self.busy:
            raise RxSortHardwareError("Scan in progress; wait before shutting down.")
        self.stack.close()
        self.initialized = False

    @staticmethod
    def _normalize_name(value):
        return "".join(c.lower() for c in str(value) if c.isalnum())

    @staticmethod
    def _progress(callback, value, message):
        if callback is not None:
            callback(float(value), str(message))
