import unittest
from ai_interface.decision_logic import decision
from config import LABEL_TO_PILL_ID

P = "Prazosin Hydrochloride"
F = "Fexofenadine Hydrochloride"
def pred(label, confidence):
    return {"label": label, "confidence": confidence}

class Decisions(unittest.TestCase):
    def test_strict(self):
        self.assertEqual(decision(pred(P,.8),pred(P,.8))["action"],"CANDIDATE")
        self.assertEqual(decision(pred(P,.8),pred(F,.99))["action"],"REVIEW")
        self.assertEqual(decision(pred(P,.79),pred(P,.99))["action"],"REVIEW")
    def test_empty(self):
        self.assertEqual(decision(pred("Nothing",.8),pred("Nothing",.8))["action"],"EMPTY")
        self.assertEqual(decision(pred("Nothing",.79),pred("Nothing",.99))["action"],"REVIEW")
        self.assertEqual(decision(pred(P,.99),pred("Nothing",.99),True)["action"],"REVIEW")
    def test_adaptive(self):
        self.assertEqual(decision(pred(P,.9),pred(F,.99),True)["label"],P)
        self.assertEqual(decision(pred(P,.6),pred(P,.8),True)["action"],"CANDIDATE")
        self.assertEqual(decision(pred(P,.59),pred(P,.8),True)["action"],"REVIEW")
    def test_invalid(self):
        for p in (None, {}, {"error":"failed"}, pred("unknown",.99), pred(P,float("nan")), pred(P,2)):
            self.assertEqual(decision(p,pred(P,.99),True)["action"],"REVIEW")
    def test_mapping(self):
        self.assertEqual(LABEL_TO_PILL_ID[P],9)
        self.assertEqual(LABEL_TO_PILL_ID["Nothing"],18)

if __name__ == "__main__":
    unittest.main()
