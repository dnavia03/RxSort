"""Shared Edge Impulse inference for the comparison CLI and touchscreen."""
import math
import hashlib
from time import perf_counter
from config import LABEL_TO_PILL_ID

def sha256(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

def open_model(path, stack):
    import os
    from edge_impulse_linux.image import ImageImpulseRunner
    from vision.camera import safe_call
    if not path.is_file() or not os.access(path, os.X_OK):
        raise RuntimeError(f"Missing or non-executable model: {path}")
    runner = ImageImpulseRunner(str(path))
    stack.callback(safe_call, runner.stop)
    params = runner.init()["model_parameters"]
    labels = [str(x).strip() for x in params["labels"]]
    if len(labels) != len(LABEL_TO_PILL_ID) or set(labels) != set(LABEL_TO_PILL_ID):
        raise RuntimeError(f"Unexpected labels in {path.name}: {labels}")
    if (params.get("image_input_width"), params.get("image_input_height"),
        params.get("image_channel_count")) != (224, 224, 3):
        raise RuntimeError(f"Unexpected image input in {path.name}")
    return runner, {"file": path.name, "sha256": sha256(path),
                    "labels": labels, "model_parameters": params}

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


