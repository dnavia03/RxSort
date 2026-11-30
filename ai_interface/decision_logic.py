"""Pure decision rules. CANDIDATE means a prediction, never permission to move."""
import math
from config import (LABEL_TO_PILL_ID, EMPTY, CONFIDENCE_THRESHOLD,
                    PRIMARY_THRESHOLD, FALLBACK_TOP_THRESHOLD, SECONDARY_THRESHOLD)

def decision(top, bottom, adaptive=False, threshold=CONFIDENCE_THRESHOLD):
    review = lambda reason: {"action": "REVIEW", "reason": reason}
    try:
        if not math.isfinite(threshold) or not 0 <= threshold <= 1:
            return review("invalid threshold")
        if not top or not bottom or "error" in top or "error" in bottom:
            return review("inference error")
        t, b = top["label"], bottom["label"]
        tc, bc = float(top["confidence"]), float(bottom["confidence"])
        if t not in LABEL_TO_PILL_ID or b not in LABEL_TO_PILL_ID:
            return review("unknown label")
        if not all(math.isfinite(x) and 0 <= x <= 1 for x in (tc, bc)):
            return review("invalid confidence")
    except (KeyError, TypeError, ValueError, OverflowError):
        return review("malformed prediction")
    if t == b == EMPTY and min(tc, bc) >= threshold:
        return {"action": "EMPTY", "label": EMPTY, "reason": "both empty above threshold"}
    if EMPTY in (t, b):
        return review("empty disagreement or low confidence")
    if adaptive and tc >= PRIMARY_THRESHOLD:
        return {"action": "CANDIDATE", "label": t, "reason": "experimental top override"}
    if t == b and tc >= (FALLBACK_TOP_THRESHOLD if adaptive else threshold) and bc >= (SECONDARY_THRESHOLD if adaptive else threshold):
        return {"action": "CANDIDATE", "label": t, "reason": "matching labels above thresholds"}
    return review("disagreement or low confidence")

def outcome(d, actual):
    if not actual:
        return "UNVERIFIED"
    if d["action"] == "CANDIDATE":
        return "CORRECT_CANDIDATE" if d["label"] == actual else "FALSE_ACCEPT"
    if d["action"] == "EMPTY":
        return "CORRECT_EMPTY" if actual == EMPTY else "FALSE_EMPTY"
    return "REVIEW"
