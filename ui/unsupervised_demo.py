"""Guarded prototype demo sequencing, independent of GPIO/Tk.

No physical position or destination sensor is available. Never treat a
completed command sequence as verified medication sorting. Dedicated
non-consumable demonstration specimens only.
"""
from config import EMPTY, REJECT_BIN, PUSH_STEPS, RETRACT_STEPS, CAROUSEL_STEPS_PER_BIN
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
    if stop_requested():
        return fault("Stopped after transfer command. Isolate power and inspect before restarting.")
    # Demonstration only: command completion is not delivery verification.
    assignments[pill_id] = target
    return {"status": "COMPLETE", "message": "Motion commands completed; chamber and physical bin delivery unverified.",
            "pill_id": pill_id, "label": second["label"], "bin": target,
            "confidence": min(first["confidence"], second["confidence"]),
            "delivery_verified": False}


def run_reject_cycle(rotate, push, stop_requested, progress):
    """Reject one visible demo specimen after the operator requests it.

    No classification, medication-bin assignment, or delivery claim is made.
    The caller must enforce the pending uncertain-scan and hardware-ready gates.
    """
    if stop_requested():
        return {"status": "STOPPED", "message": "Ejection stopped before movement."}
    if min(PUSH_STEPS, RETRACT_STEPS, CAROUSEL_STEPS_PER_BIN) <= 0:
        return {"status": "FAULT", "message": "Invalid motor step calibration; no ejection."}
    progress(f"Positioning carousel at reject bin {REJECT_BIN}...")
    if stop_requested():
        return {"status": "STOPPED", "message": "Ejection stopped before movement."}
    rotate(REJECT_BIN)
    if stop_requested():
        return {"status": "FAULT", "message": "Stopped after positioning; no push issued."}
    progress("Ejecting specimen. Keep clear...")
    if stop_requested():
        return {"status": "FAULT", "message": "Stopped after positioning; no push issued."}
    push()
    if stop_requested():
        return {"status": "FAULT", "message": "Stopped after ejection command."}
    return {"status": "REJECTED", "bin": REJECT_BIN,
            "message": "Reject motion commands completed; physical delivery unverified.",
            "delivery_verified": False}
