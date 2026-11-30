"""Prototype controller: shared inference; motor-free touchscreen validation."""
from contextlib import ExitStack
from datetime import datetime, timezone
import json
from config import DEMO_BIN_BY_ID
from vision.camera import CaptureQualityError
from config import (ROOT, MODELS, FILES, DEFAULT_MODEL_PAIR, LABEL_TO_PILL_ID,
                    PILL_IMAGE_FOLDER, CONFIDENCE_THRESHOLD)
from database.database_manager import get_pill_record
from ai_interface.decision_logic import decision
from ai_interface.edge_impulse_interface import open_model, classify
from vision.camera import open_cameras, capture_pair, safe_call

class RxSortHardwareError(RuntimeError):
    pass

class RxSortController:
    def __init__(self, confidence_threshold=CONFIDENCE_THRESHOLD, model_pair=DEFAULT_MODEL_PAIR, supervised_demo=False):
        self.confidence_threshold = confidence_threshold
        self.model_pair = model_pair
        self.initialized = False
        self.busy = False
        self.stack = ExitStack()
        self.runs = ROOT / "runtime" / "ui_scans"
        self.supervised_demo = supervised_demo
        self.pending = None
        self.motion_fault = False
        self.phase = "idle"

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
            if self.supervised_demo:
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
            self._progress(progress_callback, 1.0, "Ready: supervised demonstration" if self.supervised_demo else "Ready: motor-free validation")
        except Exception as exc:
            self.stack.close()
            raise RxSortHardwareError(str(exc)) from exc

    def scan_and_identify(self, progress_callback=None):
        if not self.initialized or self.busy or self.motion_fault or self.phase != "idle":
            raise RxSortHardwareError("Controller is not ready")
        self.pending = None
        self.busy = True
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
            if self.supervised_demo and output["decision"] == "IDENTIFIED":
                self.pending = output.copy()
            self._progress(progress_callback, 1.0, result["reason"])
            return output
        except CaptureQualityError as exc:
            return {"decision": "REVIEW", "reason": str(exc) + ". Reposition and rescan."}
        except Exception as exc:
            raise RxSortHardwareError(str(exc)) from exc
        finally:
            self.busy = False

    def cancel_candidate(self):
        if self.phase != "idle" or self.busy:
            raise RxSortHardwareError("Cannot cancel during motion")
        self.pending = None

    def position_demo_bin(self, verified_label):
        if not self.supervised_demo or not self.initialized or self.motion_fault or self.busy or self.phase != "idle":
            raise RxSortHardwareError("Demo movement is not enabled or ready")
        candidate = self.pending
        self.pending = None
        if not candidate or candidate["label"] != verified_label:
            raise RxSortHardwareError("Known specimen does not match AI candidate; rescan")
        bin_number = DEMO_BIN_BY_ID.get(candidate["pill_id"])
        if bin_number is None:
            raise RxSortHardwareError("Specimen outside five-class demo")
        self.busy = True
        try:
            self.carousel.rotate_to_bin(bin_number)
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
        self.phase = "idle"

    def stop_demo(self):
        self.pending = None
        self.motion_fault = True

    def get_pill_info(
        self,
        pill_id: int,
        fallback_label: str = "",
    ):
        row = self._database_row_for_pill(
            pill_id
        )
        if not row or str(row.get("medication_name", "")).strip().casefold() != fallback_label.strip().casefold():
            row = {}

        name = (
            row.get("medication_name")
            or row.get("name")
            or fallback_label
            or f"Pill {pill_id}"
        )

        info = {
            "name": name,
            "strength": row.get("strength") or "",
            "imprint": row.get("imprint") or "",
            "color": row.get("color") or "Unknown",
            "shape": row.get("shape") or "Unknown",
            "dosage_form": (
                row.get("dosage_form")
                or row.get("form")
                or "Medication"
            ),
            "description": (
                row.get("description")
                or "Demonstration specimen; not for medication-use decisions."
            ),
        }

        info["image"] = self._find_pill_image(
            name,
            fallback_label,
        )

        return info


    def _database_row_for_pill(self, pill_id):
        return get_pill_record(pill_id)

    def _find_pill_image(self, *names):
        if not PILL_IMAGE_FOLDER.exists():
            return None

        targets = [
            self._normalize_name(name)
            for name in names
            if name
        ]

        files = []

        for pattern in (
            "*.png",
            "*.jpg",
            "*.jpeg",
            "*.PNG",
            "*.JPG",
            "*.JPEG",
        ):
            files.extend(
                PILL_IMAGE_FOLDER.glob(pattern)
            )

        for path in files:
            stem = self._normalize_name(
                path.stem
            )

            if stem in targets:
                return path

        for path in files:
            stem = self._normalize_name(
                path.stem
            )

            for target in targets:
                if target and (
                    target in stem
                    or stem in target
                ):
                    return path

        return None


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
