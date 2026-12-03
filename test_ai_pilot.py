import unittest
from ai_enrich import grounded_hints,PILOT_LIMIT
class PilotTests(unittest.TestCase):
    def test_hints_are_script_specific(self):
        item={"draft_glossary":{"occurrences":[{"language":"urdu","word":"وصل","candidates":[{"hindi":"मिलन","english":"union"}]},{"language":"hindi","word":"वस्ल","candidates":[{"english":"union"}]}]}}
        hints,context=grounded_hints(item,"hindi",[{"word":"वस्ल"},{"word":"अज्ञात"}])
        self.assertEqual(hints["0"],[{"hi":"","en":"union"}])
        self.assertEqual(hints["1"],[])
        self.assertEqual(context[0]["senses"][0]["hi"],"मिलन")
    def test_limit(self):
        self.assertEqual(PILOT_LIMIT,3)
if __name__=="__main__": unittest.main()
