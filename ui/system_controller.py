"""Prototype controller: shared inference; motor-free touchscreen validation."""
from contextlib import ExitStack
from datetime import datetime, timezone
from config import (ROOT, MODELS, FILES, DEFAULT_MODEL_PAIR, LABEL_TO_PILL_ID,
                    PILL_IMAGE_FOLDER, CONFIDENCE_THRESHOLD)
from database.database_manager import get_pill_record
from ai_interface.decision_logic import decision
from ai_interface.edge_impulse_interface import open_model, classify
from vision.camera import open_cameras, capture_pair, safe_call

class RxSortHardwareError(RuntimeError):
    pass

class RxSortController:
    def __init__(self, confidence_threshold=CONFIDENCE_THRESHOLD, model_pair=DEFAULT_MODEL_PAIR):
        self.confidence_threshold = confidence_threshold
        self.model_pair = model_pair
        self.initialized = False
        self.busy = False
        self.stack = ExitStack()
        self.runs = ROOT / "runtime" / "ui_scans"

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
            self.initialized = True
            self._progress(progress_callback, 1.0, "Ready: motor-free validation")
        except Exception as exc:
            self.stack.close()
            raise RxSortHardwareError(str(exc)) from exc

    def scan_and_identify(self, progress_callback=None):
        if not self.initialized or self.busy:
            raise RxSortHardwareError("Controller is not ready")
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
            self._progress(progress_callback, 1.0, result["reason"])
            return output
        except Exception as exc:
            raise RxSortHardwareError(str(exc)) from exc
        finally:
            self.busy = False

    def sort_to_bin(self, *args, **kwargs):
        raise RxSortHardwareError("Motor movement disabled in cleanup UI; use supervised mechanical test separately.")

    def reject_pill(self, *args, **kwargs):
        raise RxSortHardwareError("Motor movement disabled; remove the specimen manually.")

    def get_pill_info(
        self,
        pill_id: int,
        fallback_label: str = "",
    ):
        row = self._database_row_for_pill(
            pill_id
        )
        if not row:
            raise RxSortHardwareError(f"No verified database record for pill ID {pill_id}")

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
                or "Medication identified by the RxSort dual-camera AI system."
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
