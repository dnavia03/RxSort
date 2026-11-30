"""Guarded prototype demo sequencing, independent of GPIO/Tk.

No physical position or destination sensor is available. Never treat a
completed command sequence as verified medication sorting. Dedicated
non-consumable demonstration specimens only.
"""
from config import EMPTY
from ui.bin_assignment import next_available_bin

def _waiting(result):
    if result.get("decision") == "EMPTY":
        return True
    # Low-confidence dual-Nothing is an idle condition, NOT proof of an
    # empty chamber. No movement is permitted in this state.
    return (result.get("top", {}).get("label") == EMPTY
            and result.get("bottom", {}).get("label") == EMPTY)

def run_unsupervised_cycle(scan, rotate, push, assignments, stop_requested, progress, on_route=None):
    def stopped():
        return {"status": "STOPPED", "message": "Stopped before movement."}

    def fault(message):
        return {"status": "FAULT", "message": message}

    if stop_requested():
        return stopped()
    progress("Scanning chamber...")
    first = scan()
    if stop_requested():
        return stopped()
    if _waiting(first):
        return {"status": "WAITING", "message": "No confident medication candidate.",
                "empty_confirmed_by_ai": first.get("decision") == "EMPTY"}
    if first.get("decision") != "IDENTIFIED":
        return {"status": "REVIEW", "message": "Uncertain scan: no movement. Clear or reposition the specimen."}
    progress("Checking identification with a second capture...")
    second = scan()
    if stop_requested():
        return stopped()
    if (second.get("decision") != "IDENTIFIED"
            or second.get("pill_id") != first.get("pill_id")
            or second.get("label") != first.get("label")):
        return {"status": "REVIEW", "message": "Repeated scans disagree: no movement."}
    pill_id = second["pill_id"]
    target = next_available_bin(pill_id, assignments)
    if target is None:
        return {"status": "REVIEW", "message": "No eligible medication bin; no movement."}
    if stop_requested():
        return stopped()
    if on_route is not None:
        on_route({"pill_id": pill_id, "label": second["label"], "bin": target,
                  "confidence": min(first["confidence"], second["confidence"])})
    progress(f"Positioning carousel at bin {target}...")
    if stop_requested():
        return stopped()
    rotate(target)
    if stop_requested():
        return fault("Stopped after positioning. No push issued. Isolate power and inspect before restarting.")
    progress("Transferring specimen. Keep clear...")
    if stop_requested():
        return fault("Stopped after positioning. No push issued. Isolate power and inspect before restarting.")
    push()
    # Never repeat a push automatically. Verify chamber with up to three
    # fresh captures. This cannot prove physical delivery or retraction.
    for attempt in range(1, 4):
        progress(f"Checking chamber after transfer ({attempt}/3)...")
        after = scan()
        if after.get("decision") == "EMPTY":
            assignments[pill_id] = target
            return {"status": "COMPLETE", "message": "Motion commands completed; AI reports empty chamber. Physical bin delivery unverified.",
                    "pill_id": pill_id, "label": second["label"], "bin": target,
                    "confidence": min(first["confidence"], second["confidence"]),
                    "delivery_verified": False}
    return fault("Chamber not confidently empty after transfer. No further motion. Isolate power and inspect.")
