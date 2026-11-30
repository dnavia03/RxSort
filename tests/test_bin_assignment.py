import unittest
from ui.bin_assignment import next_available_bin
from ui.pill_catalog import DEMO_PILLS
from config import LABEL_TO_PILL_ID, EMPTY, REJECT_BIN

class BinAssignmentTests(unittest.TestCase):
    def test_catalog_matches_model(self):
        self.assertEqual({p["name"]: k for k, p in DEMO_PILLS.items()},
                         {name: k for name, k in LABEL_TO_PILL_ID.items() if name != EMPTY})
        self.assertEqual(DEMO_PILLS[15]["strength"], "300 mg")

    def test_first_seen_order_and_repeat(self):
        assignments = {}
        for i, pill_id in enumerate((9, 15, 5, 13, 6), 1):
            self.assertEqual(next_available_bin(pill_id, assignments), i)
            assignments[pill_id] = i
        self.assertEqual(next_available_bin(9, assignments), 1)
        self.assertEqual(next_available_bin(15, assignments), 2)

    def test_no_early_reservation(self):
        assignments = {}
        self.assertEqual(next_available_bin(5, assignments), 1)
        self.assertEqual(assignments, {})
        self.assertEqual(next_available_bin(9, assignments), 1)

    def test_reserved_bin_and_unknown(self):
        assignments = {100 + i: i for i in range(1, REJECT_BIN)}
        self.assertIsNone(next_available_bin(5, assignments))
        self.assertIsNone(next_available_bin(18, {}))
        self.assertIsNone(next_available_bin(999, {}))

if __name__ == "__main__":
    unittest.main()
