"""Reference metadata for the seven known demonstration specimens.

Properties from Pill Spreadsheet.xlsx, the local SQLite catalog, and
previously checked product labeling. These are catalog entries, not measurements or a
confirmation of an unknown pill's identity. Never use for medication decisions.
"""
from config import PILL_IMAGE_FOLDER

# Set image to PILL_IMAGE_FOLDER / "your_filename.png" when available.
DEMO_PILLS = {
    5: {
        "name": "Amlodipine Besylate & Benazepril Hydrochloride",
        "strength": "5 mg / 40 mg",
        "imprint": "J / 01",
        "color": "Light Blue",
        "shape": "Oblong Capsule",
        "dosage_form": "Capsule",
        "image": PILL_IMAGE_FOLDER / "Amlodipine Besylate & Benazepril Hydrochloride.png",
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
        "image": PILL_IMAGE_FOLDER / "Fexofenadine Hydrochloride.png",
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
        "image": PILL_IMAGE_FOLDER / "Prazosin Hydrochloride.png",
        "description": (
            "Prazosin is an alpha-1 adrenergic blocker that relaxes blood "
            "vessels to help lower high blood pressure."
        ),
    },
    11: {
        "name": "Acetaminophen Guaifenesin",
        "strength": "325 mg, 200 mg, 5 mg",
        "imprint": "44-527",
        "color": "White",
        "shape": "Oblong",
        "dosage_form": "Tablet",
        "image": PILL_IMAGE_FOLDER / "Acetaminophen Guaifenesin.png",
        "description": (
            "Acetaminophen is a pain reliever and fever reducer, and "
            "guaifenesin is an expectorant. Refer to the original packaging "
            "for the complete formulation."
        ),
    },
    13: {
        "name": "Benadryl Allergy Ultratab Diphenhydramine",
        "strength": "25 mg",
        "imprint": "B / WL25",
        "color": "Pink",
        "shape": "Oblong",
        "dosage_form": "Film-Coated Tablet",
        "image": PILL_IMAGE_FOLDER / "Benadryl.png",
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
        "image": PILL_IMAGE_FOLDER / "Labetalol Hydrochloride.png",
        "description": (
            "Labetalol blocks alpha-1 and beta adrenergic receptors to help "
            "lower blood pressure by reducing vascular resistance and "
            "the effects of adrenaline on the heart."
        ),
    },
    19: {
        "name": "Advil",
        "strength": "200 mg",
        "imprint": "Advil",
        "color": "Pink",
        "shape": "Round",
        "dosage_form": "Tablet",
        "image": PILL_IMAGE_FOLDER / "Advil.png",
        "description": (
            "Advil is a brand of ibuprofen, a nonsteroidal anti-inflammatory "
            "drug used for temporary relief of pain and fever."
        ),
    },
}
