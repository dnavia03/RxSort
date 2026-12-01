"""Reference metadata for supported demonstration specimens.

Properties from Pill Spreadsheet.xlsx, cross-checked against DailyMed
product labeling. These are catalog entries, not measurements or a
confirmation of an unknown pill's identity. Never use for medication decisions.
"""
from config import PILL_IMAGE_FOLDER, LABEL_TO_PILL_ID
from database.database_manager import get_pill_record
import sqlite3

# Set image to PILL_IMAGE_FOLDER / "your_filename.png" when available.
DEMO_PILLS = {
    5: {
        "name": "Amlodipine Besylate & Benazepril Hydrochloride",
        "strength": "5 mg / 40 mg",
        "imprint": "J / 01",
        "color": "Light Blue",
        "shape": "Oblong Capsule",
        "dosage_form": "Capsule",
        "image": None,
        "description": (
            "Amlodipine is a calcium channel blocker and benazepril is an "
            "ACE inhibitor. Together they help relax blood vessels and lower "
            "high blood pressure."
        ),
    },
    6: {
        "name": "Fexofenadine Hydrochloride",
        "strength": "180 mg",
        "imprint": "L847",
        "color": "Pink",
        "shape": "Oval",
        "dosage_form": "Film-Coated Tablet",
        "image": None,
        "description": (
            "Fexofenadine is a second-generation antihistamine used to relieve "
            "allergy symptoms, including sneezing, runny nose, and itchy or "
            "watery eyes."
        ),
    },
    9: {
        "name": "Prazosin Hydrochloride",
        "strength": "2 mg",
        "imprint": "020 / novitium",
        "color": "Brown / Light Brown",
        "shape": "Oblong Capsule",
        "dosage_form": "Capsule",
        "image": None,
        "description": (
            "Prazosin is an alpha-1 adrenergic blocker that relaxes blood "
            "vessels to help lower high blood pressure."
        ),
    },
    13: {
        "name": "Benadryl Allergy Ultratab Diphenhydramine",
        "strength": "25 mg",
        "imprint": "B / WL25",
        "color": "Pink",
        "shape": "Oblong",
        "dosage_form": "Film-Coated Tablet",
        "image": None,
        "description": (
            "Diphenhydramine is a first-generation antihistamine used for "
            "temporary relief of allergy symptoms. It may cause drowsiness."
        ),
    },
    15: {
        "name": "Labetalol Hydrochloride",
        "strength": "300 mg",
        "imprint": "AC 372",
        "color": "White / Off-White",
        "shape": "Round",
        "dosage_form": "Film-Coated Tablet",
        "image": None,
        "description": (
            "Labetalol blocks alpha-1 and beta adrenergic receptors to help "
            "lower blood pressure by reducing vascular resistance and "
            "the effects of adrenaline on the heart."
        ),
    },
}

# The expanded models use these existing SQLite records. Only activate an
# entry when the local model configuration includes its exact label and ID.
_EXPANDED_PILLS = {
    11: ("Acetaminophen Guaifenesin",
         "Combination of acetaminophen (pain reliever and fever reducer) "
         "and guaifenesin (expectorant)."),
    19: ("Advil", "Advil is a brand of ibuprofen, a nonsteroidal "
         "anti-inflammatory drug used for pain and fever relief."),
}


def _expanded_entry(pill_id, label, description):
    row = get_pill_record(pill_id)
    if row is None:
        raise ValueError(f"No database record for pill ID {pill_id}")

    name = str(row.get("medication_name") or "").strip().casefold()
    brand = str(row.get("brand_name") or "").strip().casefold()
    if pill_id == 11:
        # Preserve compatibility with the legacy catalog spelling while
        # keeping the UI name identical to the exported classifier label.
        valid = name in {
            "acetaminophen guaifenesin",
            "acetaminophen guifefenesin",
            "acetaminophen & guaifenesin",
            "acetaminophen and guaifenesin",
            "acetaminophen / guaifenesin",
            "acetaminophen/guaifenesin",
        }
    else:
        valid = name == "advil" or (name == "ibuprofen" and brand == "advil")
    if not valid:
        raise ValueError(f"Unexpected medication name for pill ID {pill_id}: {name!r}")

    def field(key):
        return str(row.get(key) or "").strip() or "Not recorded"

    if field("strength") == "Not recorded":
        raise ValueError(f"Missing strength for pill ID {pill_id}")
    return {
        "name": label,
        "strength": field("strength"),
        "imprint": field("imprint"),
        "color": field("color"),
        "shape": field("shape"),
        "dosage_form": field("dosage_form"),
        "image": None,
        "description": description,
    }


for _id, (_label, _description) in _EXPANDED_PILLS.items():
    if LABEL_TO_PILL_ID.get(_label) != _id:
        continue
    try:
        DEMO_PILLS[_id] = _expanded_entry(_id, _label, _description)
    except (sqlite3.Error, ValueError) as exc:
        # Do not permit automatic routing with missing/mismatched metadata.
        print(f"RxSort catalog: {_label} unavailable: {exc}", flush=True)
