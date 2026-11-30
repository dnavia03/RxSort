from picamera2 import Picamera2
from libcamera import controls
from time import sleep

from hardware.lighting import lights_on, lights_off
from hardware.pusher import initialize_pusher, push_cycle, shutdown_pusher
from ai_interface.edge_impulse_interface import identify_top_pill, identify_bottom_pill
from database.database_manager import get_pill_by_id
from vision.crop_settings import crop_top_image, crop_bottom_image
import cv2

TOP_CAMERA_ID = 0
BOTTOM_CAMERA_ID = 1
TOP_FOCUS = 8.00
BOTTOM_FOCUS = 9.00
TOP_IMAGE = "top_live.jpg"
BOTTOM_IMAGE = "bottom_live.jpg"
TOP_CROPPED_IMAGE = "top_live_cropped.jpg"
BOTTOM_CROPPED_IMAGE = "bottom_live_cropped.jpg"
CONFIDENCE_THRESHOLD = 0.80
NOTHING_PILL_ID = 18
LIGHT_STABILIZATION_DELAY = 3.0


def setup_camera(camera_id, focus_value):
    camera = Picamera2(camera_num=camera_id)
    config = camera.create_still_configuration(main={"size": (1280, 720)})
    camera.configure(config)
    camera.start()
    sleep(0.5)
    camera.set_controls({
        "AfMode": controls.AfModeEnum.Manual,
        "LensPosition": focus_value,
    })
    sleep(0.5)
    return camera


def print_result(camera_name, result):
    if result is None:
        print(f"{camera_name}: No valid AI result")
        return
    print(
        f"{camera_name}: {result['label']} ({result['confidence'] * 100:.2f}%)")


def evaluate_two_cameras(top_result, bottom_result):
    if top_result is None or bottom_result is None:
        return {"decision": "REJECT", "reason": "One or both AI results were invalid."}

    top_id = top_result["pill_id"]
    bottom_id = bottom_result["pill_id"]
    top_confidence = top_result["confidence"]
    bottom_confidence = bottom_result["confidence"]

    if top_id == NOTHING_PILL_ID and bottom_id == NOTHING_PILL_ID:
        return {"decision": "EMPTY"}

    if top_id == NOTHING_PILL_ID or bottom_id == NOTHING_PILL_ID:
        return {"decision": "REJECT", "reason": "Only one camera detected a pill."}

    if top_id != bottom_id:
        return {"decision": "REJECT", "reason": "Top and bottom AI models disagree."}

    if top_confidence < CONFIDENCE_THRESHOLD or bottom_confidence < CONFIDENCE_THRESHOLD:
        return {
            "decision": "REJECT",
            "reason": "One or both confidence scores are below threshold.",
        }

    average_confidence = (top_confidence + bottom_confidence) / 2
    return {
        "decision": "SORT",
        "pill_id": top_id,
        "label": top_result["label"],
        "confidence": average_confidence,
    }


def capture_both(top_camera, bottom_camera):
    print("\nTurning imaging lights ON...")
    lights_on()
    print("Imaging lights ON.")
    print(
        f"\nWaiting {LIGHT_STABILIZATION_DELAY:.0f} seconds for lighting and camera exposure to stabilize...")
    sleep(LIGHT_STABILIZATION_DELAY)

    print("\nCapturing TOP image...")
    top_camera.capture_file(TOP_IMAGE)
    print("TOP image captured.")
    sleep(0.2)

    print("\nCapturing BOTTOM image...")
    bottom_camera.capture_file(BOTTOM_IMAGE)
    print("BOTTOM image captured.")

    top_image = cv2.imread(TOP_IMAGE)
    bottom_image = cv2.imread(BOTTOM_IMAGE)
    if top_image is None:
        raise RuntimeError("Could not load TOP image.")
    if bottom_image is None:
        raise RuntimeError("Could not load BOTTOM image.")

    top_cropped = crop_top_image(top_image)
    bottom_cropped = crop_bottom_image(bottom_image)
    if top_cropped is None or top_cropped.size == 0:
        raise RuntimeError("TOP crop is empty.")
    if bottom_cropped is None or bottom_cropped.size == 0:
        raise RuntimeError("BOTTOM crop is empty.")

    if not cv2.imwrite(TOP_CROPPED_IMAGE, top_cropped):
        raise RuntimeError("Could not save TOP cropped image.")
    if not cv2.imwrite(BOTTOM_CROPPED_IMAGE, bottom_cropped):
        raise RuntimeError("Could not save BOTTOM cropped image.")

    print("\nCropped live images created.")
    print(f"TOP cropped: {TOP_CROPPED_IMAGE}")
    print(f"BOTTOM cropped: {BOTTOM_CROPPED_IMAGE}")


def run_test(top_camera, bottom_camera):
    print("\n================================")
    print("          STARTING TEST")
    print("================================")
    try:
        capture_both(top_camera, bottom_camera)

        print("\nRunning TOP AI model...")
        top_result = identify_top_pill(TOP_CROPPED_IMAGE)

        print("Running BOTTOM AI model...")
        bottom_result = identify_bottom_pill(BOTTOM_CROPPED_IMAGE)

        print("\n================================")
        print("           AI RESULTS")
        print("================================")
        print_result("TOP", top_result)
        print_result("BOTTOM", bottom_result)

        decision = evaluate_two_cameras(top_result, bottom_result)

        print("\n================================")
        print("         FINAL DECISION")
        print("================================")

        if decision["decision"] == "EMPTY":
            print("\nEMPTY")
            print("Both cameras detected an empty chamber.")
        elif decision["decision"] == "SORT":
            pill_id = decision["pill_id"]
            pill = get_pill_by_id(pill_id)
            print("\nSORT")
            print(f"Pill ID: {pill_id}")
            print(f"Medication: {decision['label']}")
            print(f"Average Confidence: {decision['confidence'] * 100:.2f}%")
            if pill:
                print(f"Database Match: {pill[1]}")
        else:
            print("\nREJECT")
            print(f"Reason: {decision.get('reason', 'Unknown reason')}")

        return {
            "top": top_result,
            "bottom": bottom_result,
            "decision": decision,
            "top_image": TOP_CROPPED_IMAGE,
            "bottom_image": BOTTOM_CROPPED_IMAGE,
        }
    finally:
        print("\nTest complete.")
        print("Turning imaging lights OFF...")
        try:
            lights_off()
        except Exception as error:
            print(f"Lighting error: {error}")


def eject_pill():
    print("\n================================")
    print("          EJECTING PILL")
    print("================================")
    try:
        lights_off()
    except Exception:
        pass

    print("Running one pusher cycle...")
    push_cycle()
    print("Pusher cycle complete.")
    print("The chamber should now be ready for the next pill.")


def main():
    top_camera = None
    bottom_camera = None
    pusher_initialized = False

    try:
        print("\n================================")
        print("     RxSort Dual Camera Test")
        print("================================")

        print("\nStarting TOP camera...")
        top_camera = setup_camera(TOP_CAMERA_ID, TOP_FOCUS)

        print("Starting BOTTOM camera...")
        bottom_camera = setup_camera(BOTTOM_CAMERA_ID, BOTTOM_FOCUS)

        print("\nBoth cameras are ready.")

        print("\nInitializing pusher...")
        pusher_result = initialize_pusher()
        if pusher_result is False:
            raise RuntimeError("Pusher failed to initialize.")
        pusher_initialized = True
        print("Pusher ready.")

        while True:
            print("\n================================")
            print("        RxSort AI Test Menu")
            print("================================")
            print("Place ONE pill in the chamber.\n")
            print("ENTER = Scan / rescan pill")
            print("P     = Eject pill with pusher")
            print("Q     = Quit")
            print("================================")

            user_input = input("\n> ").strip().lower()

            if user_input == "q":
                print("\nQuit selected.")
                break

            if user_input == "p":
                try:
                    eject_pill()
                except Exception as error:
                    print(f"\nPusher error: {error}")
                continue

            if user_input == "":
                try:
                    run_test(top_camera, bottom_camera)
                except Exception as error:
                    print(f"\nAI test error: {error}")

                print("\n================================")
                print("Ready for the next action.")
                print("ENTER = scan this pill again")
                print("P     = eject this pill")
                print("Q     = quit")
                print("================================")
                continue

            print("\nInvalid command.")
            print("Use ENTER, P, or Q.")

    finally:
        print("\nShutting down...")

        try:
            lights_off()
        except Exception as error:
            print(f"Lighting shutdown error: {error}")

        if pusher_initialized:
            try:
                shutdown_pusher()
                print("Pusher shut down.")
            except Exception as error:
                print(f"Pusher shutdown error: {error}")

        if top_camera is not None:
            try:
                top_camera.stop()
            except Exception:
                pass
            try:
                top_camera.close()
            except Exception:
                pass

        if bottom_camera is not None:
            try:
                bottom_camera.stop()
            except Exception:
                pass
            try:
                bottom_camera.close()
            except Exception:
                pass

        print("Cameras released.")
        print("RxSort dual camera test closed.")


if __name__ == "__main__":
    main()
