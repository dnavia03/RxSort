
"""
RxSort Dual Camera AI Comparison
MobileNet vs RxSortNet

Both architectures receive the same captured images.
Diagnostic testing only. No motor movement.
"""

import argparse
import csv
import hashlib
import json
import math
import os
import shutil

from contextlib import ExitStack
from datetime import datetime, timezone
from pathlib import Path
from time import perf_counter, sleep


# ============================================================
# PROJECT SETTINGS
# ============================================================

ROOT = Path(__file__).resolve().parent.parent
MODELS = ROOT / "models"

TOP_CAMERA_ID = 0
BOTTOM_CAMERA_ID = 1

TOP_FOCUS = 8.0
BOTTOM_FOCUS = 9.0

CAPTURE_SIZE = (1280, 720)

LIGHT_STABILIZATION_DELAY = 3.0

TOP_BRIGHTNESS = 0.25
BOTTOM_BRIGHTNESS = 0.0

SCAN_COLOR = (255, 225, 140)


# ============================================================
# MEDICATION LABELS
# ============================================================

LABEL_TO_PILL_ID = {
    "Amlodipine Besylate & Benazepril Hydrochloride": 5,
    "Benadryl Allergy Ultratab Diphenhydramine": 13,
    "Fexofenadine Hydrochloride": 6,
    "Labetalol Hydrochloride": 15,
    "Nothing": 18,
    "Prazosin Hydrochloride": 9,
}

EMPTY = "Nothing"
UNKNOWN = "UNSUPPORTED"


# ============================================================
# AI MODEL FILES
# ============================================================

FILES = {
    "original": {
        "top": "rxsort-pill-identification-(top)-linux-aarch64-v28-impulse-#1.eim",

        "bottom": "rxsort-pill-identification-(bottom)-linux-aarch64-v21-impulse-#1.eim",
    },

    "custom": {
        "top": "rxsort-pill-identification-(top)-(custom-ml)-linux-aarch64-v3-impulse-#1.eim",

        "bottom": "rxsort-pill-identification-(bottom)-(custom-ml)-linux-aarch64-v3-impulse-#1.eim",
    },
}

DISPLAY = {
    "original": "MobileNet",
    "custom": "RxSortNet",
}


# ============================================================
# MODEL FILE VERIFICATION
# ============================================================

def sha256(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


# ============================================================
# AI DECISION LOGIC
# ============================================================

def decision(top, bottom, adaptive=False):

    # Simulation only. Never commands motors.

    if (
        not top
        or not bottom
        or "error" in top
        or "error" in bottom
    ):
        return {
            "action": "REVIEW",
            "reason": "inference error"
        }

    t = top["label"]
    b = bottom["label"]

    tc = top["confidence"]
    bc = bottom["confidence"]

    # EXPERIMENTAL PRIMARY CAMERA OVERRIDE

    if adaptive and t != EMPTY and tc >= 0.90:
        return {
            "action": "CANDIDATE",
            "label": t,
            "reason": "top >= 90% (override simulation)"
        }

    # EMPTY CHAMBER DETECTION

    if t == b == EMPTY and min(tc, bc) >= 0.80:
        return {
            "action": "EMPTY",
            "label": EMPTY,
            "reason": "both empty >= 80%"
        }

    if EMPTY in (t, b):
        return {
            "action": "REVIEW",
            "reason": "empty disagreement or low confidence"
        }

    # DUAL CAMERA AGREEMENT

    if (
        t == b
        and tc >= (0.60 if adaptive else 0.80)
        and bc >= 0.80
    ):
        return {
            "action": "CANDIDATE",
            "label": t,
            "reason": "matching labels above thresholds"
        }

    return {
        "action": "REVIEW",
        "reason": "disagreement or low confidence"
    }


# ============================================================
# VERIFY DECISION AGAINST ACTUAL MEDICATION
# ============================================================

def outcome(d, actual):

    if not actual:
        return "UNVERIFIED"

    if d["action"] == "CANDIDATE":
        if d["label"] == actual:
            return "CORRECT_CANDIDATE"

        return "FALSE_ACCEPT"

    if d["action"] == "EMPTY":
        if actual == EMPTY:
            return "CORRECT_EMPTY"

        return "FALSE_EMPTY"

    return "REVIEW"


# ============================================================
# CAPTURE BOTH CAMERA IMAGES
# ============================================================

def capture_pair(cameras, directory, lighting, crops, cv2):

    directory.mkdir(parents=True, exist_ok=False)

    try:

        lighting.lights_on()

        sleep(LIGHT_STABILIZATION_DELAY)

        for side in ("top", "bottom"):

            print(f"Capturing {side.upper()}...")

            cameras[side].capture_file(
                str(directory / f"{side}_raw.jpg")
            )

            if side == "top":
                sleep(0.2)

    finally:

        lighting.lights_off()

    images = {}

    for side in ("top", "bottom"):

        raw = cv2.imread(
            str(directory / f"{side}_raw.jpg")
        )

        if raw is None:
            raise RuntimeError(
                f"Cannot read {side} image"
            )

        crop_function = getattr(
            crops,
            f"crop_{side}_image"
        )

        cropped = crop_function(raw)

        if cropped.shape[:2] != (500, 500):

            raise RuntimeError(
                f"{side} crop shape {cropped.shape}; "
                "expected 500x500"
            )

        path = directory / f"{side}_cropped.jpg"

        if not cv2.imwrite(str(path), cropped):

            raise RuntimeError(
                f"Cannot save {path}"
            )

        # Preserve the JPEG processing used by
        # the existing dual camera test.

        decoded = cv2.imread(str(path))

        if decoded is None:

            raise RuntimeError(
                f"Cannot read {path}"
            )

        images[side] = cv2.cvtColor(
            decoded,
            cv2.COLOR_BGR2RGB
        )

    return images


# ============================================================
# RUN EDGE IMPULSE CLASSIFICATION
# ============================================================

def classify(runner, image, debug_path, cv2):

    start = perf_counter()

    features, sdk_image = (
        runner.get_features_from_image(
            image.copy()
        )
    )

    if not cv2.imwrite(
        str(debug_path),
        cv2.cvtColor(
            sdk_image,
            cv2.COLOR_RGB2BGR
        )
    ):

        raise RuntimeError(
            f"Cannot save {debug_path}"
        )

    result = runner.classify(features)

    scores = {
        str(k).strip(): float(v)
        for k, v in
        result["result"]["classification"].items()
    }

    if (
        set(scores) != set(LABEL_TO_PILL_ID)
        or any(
            not math.isfinite(v)
            or not 0 <= v <= 1
            for v in scores.values()
        )
    ):

        raise RuntimeError(
            f"Unexpected classifier output: {scores}"
        )

    label = max(scores, key=scores.get)

    return {
        "label": label,

        "confidence": scores[label],

        "scores": scores,

        "elapsed_ms": round(
            (perf_counter() - start) * 1000,
            2
        ),

        "sdk_timing": result.get("timing", {}),
    }


# ============================================================
# PRINT AI RESULTS
# ============================================================

def print_prediction(side, p):

    if "error" in p:

        print(
            f'  {side.upper()}: ERROR {p["error"]}'
        )

        return

    print(
        f'  {side.upper()}: '
        f'{p["label"]} '
        f'({p["confidence"]:.2%}) '
        f'[{p["elapsed_ms"]:.0f} ms]'
    )

    sorted_scores = sorted(
        p["scores"].items(),
        key=lambda kv: -kv[1]
    )

    print(
        "    " + " | ".join(
            f"{k}: {v:.1%}"
            for k, v in sorted_scores
        )
    )


# ============================================================
# SAFE RESOURCE CLEANUP
# ============================================================

def safe_call(fn):

    try:
        fn()

    except Exception as exc:

        print(f"Cleanup warning: {exc}")


# ============================================================
# MAIN PROGRAM
# ============================================================

def main():

    parser = argparse.ArgumentParser(
        description=__doc__
    )

    parser.add_argument(
        "--mode",
        choices=["both", "original", "custom"],
        default="both"
    )

    parser.add_argument(
        "--verify",
        action="store_true",
        help="Record known specimen before prediction"
    )

    args = parser.parse_args()

    groups = (
        list(FILES)
        if args.mode == "both"
        else [args.mode]
    )

    paths = {
        (g, s): MODELS / FILES[g][s]
        for g in groups
        for s in ("top", "bottom")
    }

    # VERIFY MODEL FILES

    for path in paths.values():

        if (
            not path.is_file()
            or not os.access(path, os.X_OK)
        ):

            parser.error(
                f"Model missing or not executable: {path}"
            )

    # IMPORT EXISTING RXSORT DEPENDENCIES

    import cv2

    from picamera2 import Picamera2
    from libcamera import controls

    from edge_impulse_linux.image import (
        ImageImpulseRunner
    )

    from hardware import lighting
    from vision import crop_settings as crops

    # CREATE TEST SESSION

    run_id = datetime.now(timezone.utc).strftime(
        "%Y%m%dT%H%M%S_%fZ"
    )

    session = (
        ROOT
        / "runtime"
        / "ai_comparison"
        / run_id
    )

    session.mkdir(parents=True)

    settings = {
        k: getattr(crops, k)

        for k in (
            "TOP_CROP_X",
            "TOP_CROP_Y",
            "TOP_CROP_WIDTH",
            "TOP_CROP_HEIGHT",

            "BOTTOM_CROP_X",
            "BOTTOM_CROP_Y",
            "BOTTOM_CROP_WIDTH",
            "BOTTOM_CROP_HEIGHT"
        )
    }

    manifest = {

        "mode": args.mode,

        "camera_ids": {
            "top": TOP_CAMERA_ID,
            "bottom": BOTTOM_CAMERA_ID
        },

        "focus": {
            "top": TOP_FOCUS,
            "bottom": BOTTOM_FOCUS
        },

        "capture_size": CAPTURE_SIZE,

        "lighting": {
            "TOP_BRIGHTNESS": TOP_BRIGHTNESS,
            "BOTTOM_BRIGHTNESS": BOTTOM_BRIGHTNESS,
            "SCAN_COLOR": SCAN_COLOR,
            "delay_s": LIGHT_STABILIZATION_DELAY
        },

        "crop_settings": settings,

        "models": {},

        "test_only": True,

        "rules": {
            "strict":
                "both >=80%, agreement",

            "adaptive":
                "top >=90% overrides bottom "
                "for nonempty, otherwise match "
                "top >=60% and bottom >=80%; "
                "empty both >=80%"
        }
    }

    fields = [
        "trial",
        "actual",
        "model",

        "top_label",
        "top_confidence",

        "bottom_label",
        "bottom_confidence",

        "strict_action",
        "strict_label",
        "strict_outcome",

        "adaptive_action",
        "adaptive_label",
        "adaptive_outcome",

        "top_ms",
        "bottom_ms"
    ]

    trial = 0

    try:

        with ExitStack() as stack:

            # ================================================
            # INITIALIZE LIGHTING
            # ================================================

            stack.callback(
                safe_call,
                lighting.lights_off
            )

            lighting.lights_off()

            # Override lighting settings in this
            # process only.

            lighting.TOP_BRIGHTNESS = TOP_BRIGHTNESS

            lighting.BOTTOM_BRIGHTNESS = (
                BOTTOM_BRIGHTNESS
            )

            lighting.SCAN_COLOR = SCAN_COLOR

            # ================================================
            # INITIALIZE ALL AI MODELS
            # ================================================

            runners = {}

            for key, path in paths.items():

                print(f"Loading {path.name}...")

                runner = ImageImpulseRunner(
                    str(path)
                )

                stack.callback(
                    safe_call,
                    runner.stop
                )

                info = runner.init()

                params = info["model_parameters"]

                labels = [
                    str(x).strip()
                    for x in params["labels"]
                ]

                if (
                    len(labels) != len(LABEL_TO_PILL_ID)

                    or set(labels)
                    != set(LABEL_TO_PILL_ID)
                ):

                    raise RuntimeError(
                        f"Unexpected labels in "
                        f"{path.name}: {labels}"
                    )

                runners[key] = runner

                manifest["models"]["_".join(key)] = {

                    "file": path.name,

                    "sha256": sha256(path),

                    "labels": labels,

                    "model_parameters": params
                }

            (session / "session.json").write_text(
                json.dumps(manifest, indent=2)
            )

            # ================================================
            # INITIALIZE BOTH CAMERAS
            # ================================================

            cameras = {}

            for side, cam_id in [

                ("top", TOP_CAMERA_ID),

                ("bottom", BOTTOM_CAMERA_ID)

            ]:

                cam = Picamera2(camera_num=cam_id)

                stack.callback(
                    safe_call,
                    cam.close
                )

                cameras[side] = cam

            for side, cam in cameras.items():

                cam.configure(
                    cam.create_still_configuration(
                        main={
                            "size": CAPTURE_SIZE
                        }
                    )
                )

                cam.start()

                stack.callback(
                    safe_call,
                    cam.stop
                )

                sleep(0.5)

                cam.set_controls({

                    "AfMode":
                        controls.AfModeEnum.Manual,

                    "LensPosition":
                        TOP_FOCUS
                        if side == "top"
                        else BOTTOM_FOCUS

                })

                sleep(0.5)

            print("\n" + "=" * 60)

            print("RXSORT DUAL CAMERA COMPARISON")

            print("=" * 60)

            print(
                "Top camera: 0"
            )

            print(
                "Bottom camera: 1"
            )

            print(
                "Top LED: 25%"
            )

            print(
                "Bottom LED: OFF"
            )

            print(
                "DIAGNOSTIC ONLY - NO MOTOR MOVEMENT"
            )

            print(
                "Verify lighting and camera views physically."
            )

            # ================================================
            # CREATE RESULTS FILES
            # ================================================

            csvfile = stack.enter_context(
                (session / "results.csv").open(
                    "w",
                    newline=""
                )
            )

            writer = csv.DictWriter(
                csvfile,
                fieldnames=fields
            )

            writer.writeheader()

            csvfile.flush()

            log = stack.enter_context(
                (session / "trials.jsonl").open("w")
            )

            choices = (
                list(LABEL_TO_PILL_ID)
                + [UNKNOWN]
            )

            # ================================================
            # MAIN TESTING LOOP
            # ================================================

            while True:

                print(
                    f"\n--- Scan {trial + 1} ---"
                )

                actual = ""

                if args.verify:

                    for i, label in enumerate(
                        choices,
                        1
                    ):

                        print(f"{i}: {label}")

                    answer = input(
                        "\nKnown specimen number "
                        "(Enter=unverified, Q=quit): "
                    ).strip().lower()

                    if answer == "q":
                        break

                    if answer:

                        if (
                            not answer.isdigit()

                            or not
                            1 <= int(answer)
                            <= len(choices)
                        ):

                            print("Invalid number.")

                            continue

                        actual = choices[
                            int(answer) - 1
                        ]

                else:

                    answer = input(
                        "Place/reposition pill. "
                        "ENTER=scan, Q=quit: "
                    ).strip().lower()

                    if answer == "q":
                        break

                trial += 1

                folder = (
                    session
                    / "images"
                    / f"{trial:04d}"
                )

                # Capture only ONE pair of images.

                imgs = capture_pair(
                    cameras,
                    folder,
                    lighting,
                    crops,
                    cv2
                )

                record = {

                    "trial": trial,

                    "actual": actual,

                    "models": {}
                }

                # ============================================
                # CLASSIFY USING BOTH ARCHITECTURES
                # ============================================

                for group in groups:

                    print(
                        f"\n=== {DISPLAY[group]} ==="
                    )

                    predictions = {}

                    for side in ("top", "bottom"):

                        try:

                            p = classify(

                                runners[group, side],

                                imgs[side],

                                folder
                                / f"{group}_{side}_sdk.jpg",

                                cv2
                            )

                        except Exception as exc:

                            p = {
                                "error": str(exc)
                            }

                        predictions[side] = p

                        print_prediction(side, p)

                    t = predictions["top"]

                    b = predictions["bottom"]

                    # Original decision algorithm

                    strict = decision(t, b)

                    # Experimental adaptive algorithm

                    adaptive = decision(
                        t,
                        b,
                        True
                    )

                    so = outcome(strict, actual)

                    ao = outcome(adaptive, actual)

                    print(
                        "  STRICT (simulation):",
                        strict,
                        so
                    )

                    print(
                        "  ADAPTIVE (simulation):",
                        adaptive,
                        ao
                    )

                    record["models"][group] = {

                        **predictions,

                        "strict": strict,

                        "adaptive": adaptive,

                        "strict_outcome": so,

                        "adaptive_outcome": ao
                    }

                    # Save CSV results

                    writer.writerow(dict(

                        trial=trial,

                        actual=actual,

                        model=group,

                        top_label=t.get(
                            "label", ""
                        ),

                        top_confidence=t.get(
                            "confidence", ""
                        ),

                        bottom_label=b.get(
                            "label", ""
                        ),

                        bottom_confidence=b.get(
                            "confidence", ""
                        ),

                        strict_action=strict["action"],

                        strict_label=strict.get(
                            "label", ""
                        ),

                        strict_outcome=so,

                        adaptive_action=adaptive["action"],

                        adaptive_label=adaptive.get(
                            "label", ""
                        ),

                        adaptive_outcome=ao,

                        top_ms=t.get(
                            "elapsed_ms", ""
                        ),

                        bottom_ms=b.get(
                            "elapsed_ms", ""
                        )

                    ))

                # SAVE COMPLETE TRIAL

                log.write(
                    json.dumps(record) + "\n"
                )

                log.flush()

                csvfile.flush()

                print(
                    f"\nCompleted {trial} scans."
                )

                print(
                    "All outputs are test predictions only."
                )

    except (KeyboardInterrupt, EOFError):

        print("\nStopping comparison.")

    finally:

        # ================================================
        # EXPORT RESULTS ZIP
        # ================================================

        print(
            f"Output folder: {session}"
        )

        if (session / "results.csv").exists():

            archive = shutil.make_archive(

                str(session),

                "zip",

                root_dir=session

            )

            print(
                f"\nUpload this ZIP: {archive}"
            )


if __name__ == "__main__":
    main()
