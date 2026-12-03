import unittest
from rekhta_adapter import parse_html
HTML="""<div class="poemPageContentHeader"><h1>Fixture title</h1><a class="ghazalAuthor">Fixture poet</a></div><div class="poemPageContentBody"><div class="pMC"><div class="w"><div class="c"><p><span data-m="123">Test</span> line</p><p>Second line</p></div><div class="t"><p>English test</p></div></div></div></div>"""
URL="https://www.rekhta.org/ghazals/synthetic-ghazals"
class Tests(unittest.TestCase):
    def test_parse(self):
        x=parse_html(HTML,URL,"hinglish","synthetic permission")
        self.assertEqual(x["couplets"],["Test line\nSecond line"])
        self.assertEqual(x["meanings"],[])
        self.assertNotIn("english",x)
        self.assertEqual(x["review_status"],"pending")
    def test_translation(self):
        x=parse_html(HTML,URL,"hinglish","synthetic permission",True)
        self.assertEqual(x["english"],"English test")
    def test_missing_permission(self):
        with self.assertRaises(ValueError): parse_html(HTML,URL,"hinglish","")
    def test_multiple_scripts(self):
        with self.assertRaises(ValueError): parse_html(HTML.replace('<div class="pMC">','<div class="pMC"></div><div class="pMC">'),URL,"hinglish","test")
if __name__=="__main__": unittest.main()
