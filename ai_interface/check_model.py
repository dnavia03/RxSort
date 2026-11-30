"""Inspect a deployed model or replay a saved cropped JPEG."""
import argparse
import json
from pathlib import Path
from contextlib import ExitStack
from ai_interface.edge_impulse_interface import open_model, classify

def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("model", type=Path)
    p.add_argument("--image", type=Path)
    p.add_argument("--debug", type=Path, default=Path("runtime/replay_sdk.jpg"))
    a = p.parse_args()
    with ExitStack() as stack:
        runner, meta = open_model(a.model, stack)
        print(json.dumps(meta, indent=2))
        if a.image:
            import cv2
            im = cv2.imread(str(a.image))
            if im is None or im.shape[:2] != (500,500):
                raise ValueError("Expected a saved 500x500 cropped JPEG")
            a.debug.parent.mkdir(parents=True, exist_ok=True)
            print(json.dumps(classify(runner, cv2.cvtColor(im, cv2.COLOR_BGR2RGB), a.debug, cv2), indent=2))

if __name__ == "__main__":
    main()
