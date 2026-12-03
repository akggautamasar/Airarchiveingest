import unittest,io,csv
from couplet_importer import records,norm
from lexical_enrich import dictionary,candidates
from rekhta_auto import build
from api import public_data
import json
class Tests(unittest.TestCase):
    def test_utf16(self):
        f=io.StringIO();w=csv.writer(f,delimiter="\t");w.writerow(["text","label"])
        w.writerow(["ایک خواب","مرزا غالب"]);w.writerow(["ایک خواب","احمد فراز"])
        a=list(records(f.getvalue().encode("utf-16"),"fixture"))
        self.assertEqual(len(a),1);self.assertEqual(a[0]["kind"],"shayari");self.assertTrue(a[0]["publication_hold"])
    def test_norm(self):
        self.assertEqual(norm("ایک خواب"),norm("ايک  خواب"))
    def test_dictionary(self):
        def loader(name):
            return ({"خواب":{"hi":"स्वप्न","en":"dream"}} if name=="seed.json" else {"entries":{}},"fixture")
        index=dictionary(loader)
        a=candidates({"urdu":"ایک خواب"},index)
        self.assertEqual(a[0]["word"],"خواب")
        self.assertEqual(a[0]["status"],"draft")
    def test_presets(self):
        a=build("fixture",True,5,"allama-iqbal")
        self.assertIn("allama-iqbal",a["seeds"][0])
        with self.assertRaises(ValueError):build("fixture",True,5,"ahmad-faraz")
    def test_private_redaction(self):
        a=public_data(json.dumps({"ai_draft":{"text":"draft"},"draft_glossary":{"status":"draft"},"rights_evidence":"private","meanings":[{"review_status":"pending"},{"review_status":"approved"}]}))
        self.assertNotIn("ai_draft",a);self.assertNotIn("draft_glossary",a);self.assertNotIn("rights_evidence",a);self.assertEqual(len(a["meanings"]),1)
if __name__=="__main__":unittest.main()
