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

Both CLI and UI discard a frame after LED stabilization and retry a grossly dark crop once. The provisional mean-brightness thresholds are not calibrated for presence or medication identification. Failed attempts remain in diagnostic folders. No automatic medication sorting is enabled.

## Automatic guarded filming mode

```bash
bash launch_rxsort.sh --automatic-demo
```

Use the one-time READY preflight, empty bins and align bin 1, retract the
pusher with power isolated, and verify guards and emergency power disconnect.
Remain beside the system. Feed only one dedicated non-consumable specimen
at a time through a guarded inlet. Press START AUTOMATIC DEMO once.
No per-specimen manual confirmations: two consecutive strict matching
classifications are required before commanding the bin and pusher. Nothing
does not move motors; ambiguous scans pause; failed chamber-clear checks
after a push latch a fault and never trigger another push. Stop requests
are honored between safe stages, not an emergency stop. A physical power
disconnect is required for emergencies. Use supervised mode if the system
cannot be guarded or carousel alignment is unreliable.

There is no sensor to verify physical carousel position, bin delivery or
pusher retraction. Counts represent completed command cycles with an AI
empty-chamber result, not verified physical inventory. Logs are in
runtime/ui_scans/automatic_cycles.jsonl. Bin 10 stays reserved, but ambiguous
specimens are not automatically ejected. Never use demonstration output for
consumption or leave this prototype running unattended. The new mode does
not control an upstream feeder; feed one specimen at a time.
