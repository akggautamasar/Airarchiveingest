import unittest
from enrichment import merge,attach,tokens
from rekhta_adapter import parse_html

URL="https://www.rekhta.org/ghazals/synthetic-ghazals"
def fixture(lang,text):
    return {"source_url":URL+"?lang="+lang,"rights":"licensed","rights_evidence":"fixture","title":"Fixture","poet":"Fixture poet","text":text,lang:text,"couplets":[text],"meanings":[]}
class Tests(unittest.TestCase):
    def test_merge(self):
        a=fixture("hindi","एक सपना\nदूसरी पंक्ति"); b=fixture("hinglish","ek sapna\ndusri pankti")
        c=merge(a,[b])
        self.assertEqual(c["text"],a["text"])
        self.assertEqual(c["hinglish"],b["text"])
        self.assertEqual(c["review_status"],"pending")
        self.assertEqual(c["script_variants"]["hindi"]["tokens"][0]["word"],"एक")
        with self.assertRaises(ValueError): merge(a,[fixture("urdu","single line")])
        with self.assertRaises(ValueError): merge(a,[dict(b,source_url=URL+"-different")])
    def test_glossary(self):
        c=merge(fixture("hindi","एक सपना"),[])
        token=c["script_variants"]["hindi"]["tokens"][1]
        e=dict(token,language="hindi",english="dream",source_url="https://example.org/fixture",credit="Synthetic",rights_cleared=True,rights_reference="Fixture")
        d=attach(c,[e])
        self.assertEqual(d["meanings"][0]["english"],"dream")
        self.assertEqual(d["meanings"][0]["review_status"],"pending")
        with self.assertRaises(ValueError): attach(c,[dict(e,start=0)])
        with self.assertRaises(ValueError): attach(c,[dict(e,rights_cleared=False)])
    def test_word_ref(self):
        html='<div class="poemPageContentHeader"><h1>Fixture</h1><a class="ghazalAuthor">Fixture</a></div><div class="poemPageContentBody"><div class="pMC"><div class="w"><div class="c"><p><span data-m="42">word</span></p></div></div></div></div>'
        x=parse_html(html,URL,"hinglish","fixture")
        self.assertEqual(x["word_references"][0]["source_word_id"],"42")
        self.assertEqual(x["meanings"],[])
if __name__=="__main__": unittest.main()
