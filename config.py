"""One configuration for the November 30 controlled-lighting prototype."""
from pathlib import Path

ROOT = Path(__file__).resolve().parent
MODELS = ROOT / "models"
DATABASE_PATH = ROOT / "database" / "rxsort.db"
PILL_IMAGE_FOLDER = ROOT / "assets" / "pill_images"
TOP_CAMERA_ID, BOTTOM_CAMERA_ID = 0, 1
TOP_FOCUS, BOTTOM_FOCUS = 8.0, 9.0
CAPTURE_SIZE = (1280, 720)
TOP_CROP = (390, 200, 500, 500)
BOTTOM_CROP = (340, 220, 500, 500)
TOP_BRIGHTNESS, BOTTOM_BRIGHTNESS = 0.25, 0.0
SCAN_COLOR = (255, 225, 140)
LIGHT_STABILIZATION_DELAY = 3.0
CONFIDENCE_THRESHOLD = 0.80
PRIMARY_THRESHOLD = 0.90
FALLBACK_TOP_THRESHOLD = 0.60
SECONDARY_THRESHOLD = 0.80
EMPTY = "Nothing"
UNKNOWN = "UNSUPPORTED"
NO_PILL_ID = 18
LABEL_TO_PILL_ID = {

    "Amlodipine Besylate & Benazepril Hydrochloride": 5,
    "Benadryl Allergy Ultratab Diphenhydramine": 13,
    "Fexofenadine Hydrochloride": 6,
    "Labetalol Hydrochloride": 15,
    "Nothing": 18,
    "Prazosin Hydrochloride": 9,
    "Acetaminophen Guaifenesin": 11,
    "Advil": 19,
}

FILES = {
    "original": {
        "top": "rxsort-pill-identification-(top)-linux-aarch64-v30-impulse-#1.eim",
        "bottom": "rxsort-pill-identification-(bottom)-linux-aarch64-v23-impulse-#1.eim",
    },
    "custom": {
        "top": "rxsort-pill-identification-(top)-(custom-ml)-linux-aarch64-v5-impulse-#1.eim",
        "bottom": "rxsort-pill-identification-(bottom)-(custom-ml)-linux-aarch64-v5-impulse-#1.eim",
    },
}
# Provisional for motor-disabled UI validation; neither pair is medically validated.
DEFAULT_MODEL_PAIR = "custom"
TOTAL_BINS, REJECT_BIN, HOME_BIN = 10, 10, 1
CAROUSEL_PINS = (3, 2, 4)
CAROUSEL_STEPS_PER_BIN, CAROUSEL_STEP_DELAY = 39, 0.004
PUSHER_PINS = (9, 10, 11)
PUSH_STEPS, RETRACT_STEPS, PUSHER_STEP_DELAY = 3200, 3200, 0.001
# Actual Steps are 3200 for push and 3200 for retract

# Provisional gross-dark-frame check (not a presence detector).
MIN_CROP_MEAN = {"top": 25.0, "bottom": 30.0}
CAPTURE_ATTEMPTS = 2
