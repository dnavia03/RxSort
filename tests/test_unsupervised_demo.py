import unittest
from ui.unsupervised_demo import run_unsupervised_cycle

def candidate(pill_id=5, label="Amlodipine Besylate & Benazepril Hydrochloride"):
    return {"decision": "IDENTIFIED", "pill_id": pill_id, "label": label, "confidence": .95}

EMPTY = {"decision": "EMPTY"}
REVIEW = {"decision": "REVIEW"}

class UnsupervisedDemoTests(unittest.TestCase):
    def run_cycle(self, scans, stop=lambda: False, assignments=None):
        events = []
        assignments = {} if assignments is None else assignments
        result = run_unsupervised_cycle(iter(scans).__next__,
            lambda n: events.append(("rotate",n)),
            lambda: events.append(("push",)),
            assignments, stop, lambda _: None)
        return result, events, assignments

    def test_matching_pair_and_empty(self):
        r,e,a = self.run_cycle([candidate(),candidate(),EMPTY])
        self.assertEqual(r["status"],"COMPLETE")
        self.assertFalse(r["delivery_verified"])
        self.assertEqual(e,[("rotate",1),("push",)])
        self.assertEqual(a,{5:1})

    def test_waiting_and_review(self):
        for scan in (EMPTY, REVIEW):
            r,e,a = self.run_cycle([scan])
            self.assertIn(r["status"],("WAITING","REVIEW"))
            self.assertEqual(e,[])
            self.assertEqual(a,{})

    def test_disagreement(self):
        r,e,a = self.run_cycle([candidate(),candidate(9,"Prazosin Hydrochloride")])
        self.assertEqual(r["status"],"REVIEW")
        self.assertEqual(e,[])
        self.assertEqual(a,{})

    def test_no_repeat_push_on_failed_clear(self):
        r,e,a = self.run_cycle([candidate(),candidate(),REVIEW,REVIEW,REVIEW])
        self.assertEqual(r["status"],"FAULT")
        self.assertEqual(e,[("rotate",1),("push",)])
        self.assertEqual(a,{})

    def test_repeat_bin(self):
        r,e,a = self.run_cycle([candidate(),candidate(),EMPTY], assignments={9:1,5:2})
        self.assertEqual(r["bin"],2)

    def test_routing_screen_event_precedes_motion(self):
        events = []
        result = run_unsupervised_cycle(iter([candidate(),candidate(),EMPTY]).__next__,
            lambda n: events.append(("rotate",n)), lambda: events.append(("push",)),
            {}, lambda:False, lambda _:None,
            on_route=lambda r: events.append(("route",r["bin"])))
        self.assertEqual(result["status"],"COMPLETE")
        self.assertEqual(events,[("route",1),("rotate",1),("push",)])

    def test_no_route_for_ambiguous_scan(self):
        events = []
        result = run_unsupervised_cycle(iter([REVIEW]).__next__,
            lambda n: events.append(("rotate",n)), lambda: events.append(("push",)),
            {}, lambda:False, lambda _:None,
            on_route=lambda r: events.append(("route",r["bin"])))
        self.assertEqual(result["status"],"REVIEW")
        self.assertEqual(events,[])

    def test_stop_before_start(self):
        r,e,a = self.run_cycle([], stop=lambda:True)
        self.assertEqual(r["status"],"STOPPED")
        self.assertEqual(e,[])

    def test_stop_after_rotation(self):
        events = []
        r = run_unsupervised_cycle(iter([candidate(),candidate()]).__next__,
            lambda n: events.append(("rotate",n)), lambda: events.append(("push",)),
            {}, lambda: bool(events), lambda _: None)
        self.assertEqual(r["status"],"FAULT")
        self.assertEqual(events,[("rotate",1)])

if __name__ == "__main__":
    unittest.main()
