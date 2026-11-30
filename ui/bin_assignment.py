"""Choose the next free medication bin without reserving it prematurely."""
from config import REJECT_BIN
from ui.pill_catalog import DEMO_PILLS

def next_available_bin(pill_id, assignments):
    if pill_id not in DEMO_PILLS:
        return None
    if pill_id in assignments:
        return assignments[pill_id]
    used = set(assignments.values())
    return next((n for n in range(1, REJECT_BIN) if n not in used), None)
