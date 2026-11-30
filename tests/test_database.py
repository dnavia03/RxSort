import unittest
from config import LABEL_TO_PILL_ID, EMPTY
from database.database_manager import get_pill_record

class Catalog(unittest.TestCase):
    def test_supported_rows(self):
        for label, pill_id in LABEL_TO_PILL_ID.items():
            if label == EMPTY:
                continue
            with self.subTest(label=label):
                row = get_pill_record(pill_id)
                self.assertIsNotNone(row)
                self.assertEqual(row["medication_name"].strip().casefold(), label.casefold())
