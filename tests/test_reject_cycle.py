"""Motor-free checks for operator-requested ejection."""
import unittest
from unittest.mock import patch
from ui.unsupervised_demo import run_reject_cycle
from config import REJECT_BIN


class RejectCycleTests(unittest.TestCase):
    def run_cycle(self, stop=lambda: False):
        events = []
        result = run_reject_cycle(
            lambda n: events.append(("rotate", n)),
            lambda: events.append(("push",)),
            stop, lambda _: None,
        )
        return result, events

    def test_reject_sequence(self):
        result, events = self.run_cycle()
        self.assertEqual(events, [("rotate", REJECT_BIN), ("push",)])
        self.assertEqual(result["status"], "REJECTED")
        self.assertFalse(result["delivery_verified"])

    def test_stop_before_movement(self):
        result, events = self.run_cycle(lambda: True)
        self.assertEqual(result["status"], "STOPPED")
        self.assertEqual(events, [])

    def test_stop_after_positioning(self):
        events = []
        result = run_reject_cycle(
            lambda n: events.append(("rotate", n)),
            lambda: events.append(("push",)),
            lambda: bool(events), lambda _: None,
        )
        self.assertEqual(result["status"], "FAULT")
        self.assertEqual(events, [("rotate", REJECT_BIN)])

    def test_zero_step_guard(self):
        with patch("ui.unsupervised_demo.PUSH_STEPS", 0):
            result, events = self.run_cycle()
        self.assertEqual(result["status"], "FAULT")
        self.assertEqual(events, [])
