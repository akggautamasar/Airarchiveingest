import unittest, csv, io
from hf_importer import parse
SLUG="fixture-mirza-ghalib-ghazals"
def data(value,column="content",slug=SLUG):
    f=io.StringIO()
    w=csv.writer(f)
    w.writerow(["title",column])
    w.writerow([slug,value])
    return f.getvalue().encode("utf-8-sig")
class Tests(unittest.TestCase):
    def test_verified_schema_all_scripts(self):
        for lang,value in [("hindi","एक सपना\nदूसरी पंक्ति"),("urdu","ایک خواب\nدوسری سطر"),("hinglish","ek sapna\ndusri pankti")]:
            with self.subTest(lang=lang):
                self.assertEqual(parse(data(value),lang),{SLUG:value})
    def test_legacy_schema(self):
        self.assertEqual(parse(data("ek sapna","poem"),"hinglish"),{SLUG:"ek sapna"})
    def test_bad_schema(self):
        with self.assertRaisesRegex(ValueError,"expected title and content"):
            parse(data("ek sapna","unknown"),"hinglish")
    def test_wrong_script(self):
        self.assertEqual(parse(data("ek sapna"),"urdu"),{})
    def test_contemporary_excluded(self):
        self.assertEqual(parse(data("ek sapna",slug="fixture-ahmad-faraz-ghazals"),"hinglish"),{})
if __name__=="__main__": unittest.main()
