"""Shared still-capture pipeline. No motor imports."""
from time import sleep
from config import (TOP_CAMERA_ID, BOTTOM_CAMERA_ID, TOP_FOCUS, BOTTOM_FOCUS,
                    CAPTURE_SIZE, LIGHT_STABILIZATION_DELAY, MIN_CROP_MEAN, CAPTURE_ATTEMPTS)

def safe_call(fn):

    try:
        fn()

    except Exception as exc:

        print(f"Cleanup warning: {exc}")



def open_cameras(stack):
    from picamera2 import Picamera2
    from libcamera import controls
    cameras = {}
    for side, cam_id in (("top", TOP_CAMERA_ID), ("bottom", BOTTOM_CAMERA_ID)):
        camera = Picamera2(camera_num=cam_id)
        stack.callback(safe_call, camera.close)
        cameras[side] = camera
    for side, camera in cameras.items():
        camera.configure(camera.create_still_configuration(main={"size": CAPTURE_SIZE}))
        camera.start()
        stack.callback(safe_call, camera.stop)
        sleep(0.5)
        camera.set_controls({"AfMode": controls.AfModeEnum.Manual,
                             "LensPosition": TOP_FOCUS if side == "top" else BOTTOM_FOCUS})
        sleep(0.5)
    return cameras

class CaptureQualityError(RuntimeError):
    pass

def _capture_once(cameras, directory, lighting, crops, cv2):
    try:
        lighting.lights_on()
        sleep(LIGHT_STABILIZATION_DELAY)
        for side in ("top", "bottom"):
            cameras[side].capture_array("main")
        for side in ("top", "bottom"):
            cameras[side].capture_file(str(directory / f"{side}_raw.jpg"))
            if side == "top":
                sleep(0.2)
    finally:
        lighting.lights_off()
    images, means = {}, {}
    for side in ("top", "bottom"):
        raw = cv2.imread(str(directory / f"{side}_raw.jpg"))
        if raw is None:
            raise CaptureQualityError(f"Cannot read {side} image")
        cropped = getattr(crops, f"crop_{side}_image")(raw)
        if cropped.shape[:2] != (500, 500):
            raise CaptureQualityError(f"Unexpected {side} crop: {cropped.shape}")
        path = directory / f"{side}_cropped.jpg"
        if not cv2.imwrite(str(path), cropped):
            raise RuntimeError(f"Cannot save {path}")
        decoded = cv2.imread(str(path))
        if decoded is None:
            raise CaptureQualityError(f"Cannot read {path}")
        means[side] = float(cv2.cvtColor(decoded, cv2.COLOR_BGR2GRAY).mean())
        images[side] = cv2.cvtColor(decoded, cv2.COLOR_BGR2RGB)
    print("Crop brightness:", means)
    if any(means[side] < MIN_CROP_MEAN[side] for side in means):
        raise CaptureQualityError(f"Dark capture: {means}")
    return images

def capture_pair(cameras, directory, lighting, crops, cv2):
    directory.mkdir(parents=True, exist_ok=False)
    for attempt in range(1, CAPTURE_ATTEMPTS + 1):
        try:
            return _capture_once(cameras, directory, lighting, crops, cv2)
        except CaptureQualityError as exc:
            print(f"Capture quality attempt {attempt}: {exc}")
            failed = directory / f"failed_attempt_{attempt}"
            failed.mkdir()
            for path in directory.glob("*.jpg"):
                path.rename(failed / path.name)
            (failed / "quality_error.txt").write_text(str(exc))
            if attempt == CAPTURE_ATTEMPTS:
                raise
