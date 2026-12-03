import unittest, io, zipfile, tempfile, pathlib, unittest.mock
from dataset_importer import records,ingest
import worker

def fixture():
    buf=io.BytesIO()
    slug="fixture-mirza-ghalib-ghazals"
    with zipfile.ZipFile(buf,"w") as z:
        for lang,txt in [("hi","एक सपना\nदूसरी पंक्ति"),("en","ek sapna\ndusri pankti"),("ur","ایک خواب\nدوسری سطر")]:
            z.writestr("repo-main/dataset/mirza-ghalib/"+lang+"/"+slug,txt)
        z.writestr("repo-main/dataset/ahmad-faraz/en/fixture-ghazals","example words")
    return buf.getvalue()

class Tests(unittest.TestCase):
    def test_group(self):
        rows=list(records(fixture(),"fixture"))
        self.assertEqual(len(rows),1)
        r=rows[0]
        self.assertEqual(r["hinglish"],"ek sapna\ndusri pankti")
        self.assertEqual(r["review_status"],"pending")
        self.assertNotIn("english",r)
        self.assertTrue(r["source_url"].endswith("fixture-mirza-ghalib-ghazals"))
    def test_repeat(self):
        with tempfile.TemporaryDirectory() as d, unittest.mock.patch.object(worker,"DB",pathlib.Path(d)/"test.db"):
            self.assertEqual(ingest("fixture",fixture())["inserted"],1)
            self.assertEqual(ingest("fixture",fixture())["skipped"],1)

    def test_nested_archive(self):
        outer=io.BytesIO()
        with zipfile.ZipFile(outer,"w") as z:
            z.writestr("repo-main/dataset/dataset.zip",fixture())
        self.assertEqual(len(list(records(outer.getvalue(),"fixture"))),1)
    def test_direct_archive(self):
        raw=io.BytesIO()
        with zipfile.ZipFile(raw,"w") as z:
            z.writestr("mirza-ghalib/en/fixture-ghazals.txt","example words")
        self.assertEqual(len(list(records(raw.getvalue(),"fixture"))),1)
if __name__=="__main__": unittest.main()
