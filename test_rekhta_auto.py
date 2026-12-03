import json,tempfile,unittest
from pathlib import Path
from rekhta_auto import build,detect,extract,INDEX
from crawler import config,scoped
URL="https://www.rekhta.org/ghazals/synthetic-mirza-ghalib-ghazals"
HTML="""<div class="poemPageContentHeader"><h1>Fixture</h1><a class="ghazalAuthor" href="/poets/mirza-ghalib/ghazals">Fixture</a></div><div class="poemPageContentBody"><div class="pMC" data-roman="on"><div class="w"><div class="c"><p>ek sapna</p><p>dusri pankti</p></div><div class="t"><p>Uncleared translation</p></div></div></div><div class="pMC"><div class="w"><div class="c"><p>एक सपना</p><p>दूसरी पंक्ति</p></div></div></div></div>"""
class Tests(unittest.TestCase):
    def test_preset(self):
        c=build("fixture",True,5)
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/"x.json";path.write_text(json.dumps(c))
            c=config(path)
        self.assertEqual(c["seeds"],[INDEX])
        self.assertEqual(scoped(c,URL+"?sort=year-asc"),URL)
        self.assertIsNone(scoped(c,URL.replace("mirza-ghalib","modern-poet")))
        self.assertEqual(c["max_urls"],6)
        from crawler import Fetcher
        f=Fetcher(c)
        try: self.assertEqual(f.session.headers["User-Agent"],"AirArchivesCollector/1.0")
        finally: f.session.close()
    def test_scripts(self):
        self.assertEqual(detect("ایک خواب"),"urdu")
        item=extract(build("fixture",True),URL,HTML)
        self.assertEqual(set(item["script_variants"]),{"hindi","hinglish"})
        self.assertFalse(item.get("english"))
        self.assertEqual(item["review_status"],"pending")
        with self.assertRaises(ValueError): extract(build("fixture",True),URL,HTML.replace("/poets/mirza-ghalib/ghazals","/poets/other"))
    def test_permission(self):
        with self.assertRaises(ValueError): build("fixture",False)
if __name__=="__main__": unittest.main()
