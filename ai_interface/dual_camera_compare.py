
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

from config import (ROOT, MODELS, TOP_CAMERA_ID, BOTTOM_CAMERA_ID, TOP_FOCUS,
                    BOTTOM_FOCUS, CAPTURE_SIZE, LIGHT_STABILIZATION_DELAY,
                    TOP_BRIGHTNESS, BOTTOM_BRIGHTNESS, SCAN_COLOR,
                    LABEL_TO_PILL_ID, EMPTY, UNKNOWN, FILES)
from vision.camera import capture_pair, open_cameras, safe_call
from ai_interface.edge_impulse_interface import classify, open_model
from ai_interface.decision_logic import decision, outcome

DISPLAY = {
    "original": "MobileNet",
    "custom": "RxSortNet",
}


# ============================================================
# MODEL FILE VERIFICATION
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
                "top >=90% overrides bottom (except empty disagreements) "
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

                runner, metadata = open_model(path, stack)
                runners[key] = runner
                manifest["models"]["_".join(key)] = metadata

            (session / "session.json").write_text(
                json.dumps(manifest, indent=2)
            )

            # ================================================
            # INITIALIZE BOTH CAMERAS
            # ================================================

            cameras = open_cameras(stack)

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

                capture_error = None
                try:
                    imgs = capture_pair(cameras, folder, lighting, crops, cv2)
                except Exception as exc:
                    imgs = {}
                    capture_error = str(exc)
                    print("Capture failed; trial recorded for review:", capture_error)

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

                            if capture_error:
                                raise RuntimeError(capture_error)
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
