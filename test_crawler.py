import contextlib, tempfile, unittest, json, zipfile
from pathlib import Path
from unittest.mock import patch
import crawler, worker, exporter

BASE={"name":"fixture","host":"example.org","contact":"test@example.org","rights":"licensed","rights_evidence":"synthetic fixture","automated_access_confirmed":True,"index_path":"/index/.*","poem_path":"/poem/[a-z]+","seeds":["https://example.org/index/1"],"link_selector":"a[href]","selectors":{"poet":".poet","title":"h1","text":".verse","couplets":".verse","hindi":".verse","english":".translation"},"meaning_selectors":{"row":".glossary li","word":".word","english":".definition"},"delay_seconds":5,"max_urls":10,"max_depth":4}
INDEX=b'<a href="/poem/a">A</a><a href="/poem/a#x">duplicate</a><a href="https://elsewhere.org/poem/b">outside</a><a href="/index/1">loop</a>'
POEM='<h1>Test</h1><div class="poet">Fixture</div><div class="verse">एक सपना</div><div class="translation">A dream</div><ul class="glossary"><li><b class="word">सपना</b><span class="definition">dream</span></li></ul>'.encode()
class Fake:
    def __init__(self,blocked=False): self.calls=[]; self.blocked=blocked
    def get(self,url):
        self.calls.append(url)
        if url.endswith("/index/1"): return INDEX
        if self.blocked: raise crawler.Blocked("fixture block")
        return POEM
class Tests(unittest.TestCase):
    def setUp(self):
        self.t=tempfile.TemporaryDirectory()
        self.root=Path(self.t.name)
        self.p1=patch.object(crawler,"ROOT",self.root); self.p1.start()
        self.p2=patch.object(worker,"DB",self.root/"poetry.db"); self.p2.start()
        self.addCleanup(self.t.cleanup); self.addCleanup(self.p1.stop); self.addCleanup(self.p2.stop)
    def test_scope(self):
        self.assertIsNone(crawler.scoped(BASE,"https://example.org.evil.org/poem/a"))
        self.assertEqual(crawler.scoped(BASE,"https://example.org/poem/a#x"),"https://example.org/poem/a")
    def test_extract(self):
        item=crawler.extract(BASE,"https://example.org/poem/a",POEM)
        self.assertEqual(item["meanings"][0]["english"],"dream")
        self.assertEqual(item["review_status"],"pending")
        self.assertEqual(item["text"],"एक सपना")
    def test_resume_and_export(self):
        with contextlib.closing(crawler.queue()) as q, contextlib.closing(worker.connect()) as p:
            with self.assertRaises(crawler.Blocked): crawler.crawl(BASE,q,p,Fake(True))
            with self.assertRaises(crawler.Blocked): crawler.crawl(BASE,q,p,Fake())
            f=Fake(); crawler.crawl(BASE,q,p,f,True)
            self.assertEqual(f.calls,["https://example.org/poem/a"])
            f=Fake(); crawler.crawl(BASE,q,p,f); self.assertEqual(f.calls,[])
            self.assertEqual(p.execute("SELECT count(*) FROM poetry").fetchone()[0],1)
        output=self.root/"pending.zip"; exporter.export(output,True)
        with zipfile.ZipFile(output) as z:
            self.assertEqual(json.loads(z.read("manifest.json"))["records"],1)
        output=self.root/"approved.zip"; exporter.export(output)
        with zipfile.ZipFile(output) as z:
            self.assertEqual(json.loads(z.read("manifest.json"))["records"],0)
    def test_ghalib_adapter(self):
        from bs4 import BeautifulSoup
        from ghalib_adapter import extract_ghalib
        c=dict(BASE,host="saadatm.github.io",index_path=r"/ghalib/دیوان/index\.html",poem_path=r"/ghalib/دیوان/[^/]+\.html")
        url="https://saadatm.github.io/ghalib/دیوان/غزل.html"
        self.assertIsNotNone(crawler.scoped(c,url))
        soup=BeautifulSoup('<article class="content"><div class="poetry ghazal"><p class="stanza"><span class="line">Synthetic A <span class="fn-ref">1</span></span><br><span class="line">Synthetic B</span></p></div></article>',"html.parser")
        item=extract_ghalib(c,url,soup)
        self.assertEqual(item["couplets"],["Synthetic A\nSynthetic B"])
        self.assertEqual(item["source_license"],"CC0-1.0")
if __name__=="__main__": unittest.main()
