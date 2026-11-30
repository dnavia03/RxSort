# RxSort — cleanup branch

Academic proof-of-concept, not a certified medical device. Do not use predictions for medication consumption or unattended medication sorting.

This branch preserves the November 30 camera settings, four new models and physical calibration. The prior branch `pre-cleanup` preserves old code, models, videos and recorded trials. Generated captures are ignored by Git. Git history remains intact.

## On the Raspberry Pi

Use the existing working virtual environment. From the repository root:

```bash
source .venv/bin/activate
chmod +x models/*.eim
python -m unittest discover -s tests -v
```

Keep motor power physically disconnected for AI tests. Close any other camera program. Confirm top camera ID 0, bottom ID 1, top LED 25%, bottom LED physically off, and focus/crops in config.py.

```bash
python -m ai_interface.dual_camera_compare --mode both --verify
```

Select known specimens before each scan, Q to finish. The original program saves CSV, JSONL, images and a ZIP under runtime/ai_comparison. For large uploads:

```bash
python -m ai_interface.export_test_images
```

## Touchscreen

```bash
bash launch_rxsort.sh
```

The touchscreen uses the same capture and inference code as the comparison CLI, provisionally uses custom V3, and uses strict agreement. The default UI is motor-free: it displays candidate/empty/review results, not physical sorting success. No bin assignments are changed. The adaptive rule remains a test-only simulation and empty disagreement always requires review. This is a deliberate validation gate until independent supported/unsupported pill tests and carousel positioning are complete.

## Mechanical bench test

Use inert test pieces, supervision, physical alignment to bin 1 and a retracted pusher. Do not run with the camera/UI test or actual medication. The preserved mechanical diagnostic is:

```bash
python -m hardware.carousel_pusher_test
```

The original GPIO and pulse settings are unchanged. No home sensor or feedback confirms bin alignment. Stop if movement is interrupted, manually inspect and realign before restarting. Motor disable is protected on cycle exceptions.

## Other utilities

- `python -m vision.capture_images`: dataset collection, retains preview configuration for compatibility; capture configuration equivalence still needs testing.
- `python -m ai_interface.check_model "models/<file>.eim" --image path/to/cropped.jpg`: model metadata and saved-image replay.
- `python -m database.manage_pills`: read-only catalog inspection.
- `config.py`: shared camera, lighting, crop, model, label and motor settings.

Dependencies in requirements.txt are indicative, not a tested lockfile. Install Picamera2 and libcamera through Raspberry Pi OS; retain existing known-working packages. The SQLite catalog is preserved without modifying medication records. Tests verify mapped medication names and IDs, and may reveal catalog inconsistencies that require human verification.

## Before enabling automatic actuation

Complete independent verified AI validation, unsupported and empty trials, database record checks, repeated carousel alignment and fault tests, and coordinated hardware integration. The current motor-free UI intentionally does not claim that a pill was sorted. The historic working checkout is available on pre-cleanup.

## Supervised filming mode

Use only dedicated test specimens that will never be consumed. First verify the mechanical bench test with inert pieces. Empty all bins, physically align bin 1 and retract the pusher with power isolated; ensure guards and a power disconnect are available. Then:

```bash
bash launch_rxsort.sh --supervised-demo
```

Type READY after physical checks. Strict custom V3 agreement is used; nothing or review causes no movement. Select the known specimen independently of the candidate. Verify the destination bin is physically aligned before pressing PUSH, then confirm actual drop and retraction before the count increments. Stop on any uncertainty. Do not restart without emptying and realigning the carousel. New medication classes receive the lowest unused bin from 1–9; repeated specimens of the same medication reuse their assigned bin. Assignments and counts are committed only after operator-confirmed delivery and reset on restart; empty all bins before starting a new session. Bin 10 remains reserved but is not automatically actuated. The five-specimen reference catalog, including future image paths, is in `ui/pill_catalog.py`.

Both CLI and UI discard a frame after LED stabilization and retry a grossly dark crop once. The provisional mean-brightness thresholds are not calibrated for presence or medication identification. Failed attempts remain in diagnostic folders. The default UI does not enable motor movement.

## Unsupervised UI filming mode (guarded, attended prototype only)

```bash
bash launch_rxsort.sh --unsupervised-demo
```

This replaces the continuous automatic dashboard mode. The original
home, insert, scanning, sorting, completion, medication information and
carousel map screens are retained. Press START SORTING, insert one
dedicated non-consumable test specimen, then SCAN PILL. Each press
executes one cycle, automatically checking two consecutive strict
identifications, positioning the carousel, cycling the pusher and
checking the chamber. The three per-cycle operator confirmation screens
are omitted. The result stays on screen until SCAN NEXT or DONE.
There is no continuous camera polling or upstream feeder control.

Complete the one-time READY startup check before filming. Empty all
bins, align bin 1, retract the pusher with power isolated, verify guards
and a physical power disconnect. Stay at the machine, never reach into
moving hardware. Ctrl+Q requests exit at a stage boundary, not an
emergency stop; use the physical disconnect for an emergency.

Ambiguous scans cause no movement. Failed post-transfer empty checks
latch a fault; no second push is issued. Bin 10 is reserved and is not
automatically actuated. The carousel and pusher have no physical
position, retraction or bin-delivery sensors. Completion and bin counts
represent command cycles with AI-reported empty chamber, not verified
physical inventory. Logs are in runtime/ui_scans/unsupervised_cycles.jsonl.
Never consume demonstration specimens or run the mechanism unattended.
Use supervised-demo if physical alignment is unreliable.
