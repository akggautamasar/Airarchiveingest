"""Resumable, bounded HTML crawler for explicitly authorized sources.
Run locally as the service user, not through an exposed HTTP endpoint.
"""
import argparse, contextlib, csv, fcntl, hashlib, json, math, re, sqlite3, time
from pathlib import Path
from urllib.parse import urlsplit, urljoin, urlunsplit, unquote, quote
from urllib.robotparser import RobotFileParser
import requests
from bs4 import BeautifulSoup
from worker import ROOT, UA, connect, save

class Blocked(Exception): pass
class Permanent(Exception): pass

def config(path):
    c=json.loads(Path(path).read_text(encoding="utf-8"))
    for k in ("name","host","contact","rights","rights_evidence","index_path","poem_path"):
        if not isinstance(c.get(k),str) or not c[k].strip(): raise ValueError("Missing "+k)
    if c["rights"] not in ("licensed","public-domain") or c.get("automated_access_confirmed") is not True:
        raise ValueError("Document permission for automated access and reuse first")
    if not re.fullmatch(r"[A-Za-z0-9.-]+",c["host"]) or "." not in c["host"]:
        raise ValueError("Use an exact HTTPS hostname")
    if c.get("adapter")!="rekhta_auto" and ("@" not in c["contact"] or re.search(r"[\r\n]",c["contact"])): raise ValueError("Invalid contact")
    for k in ("index_path","poem_path"): re.compile(c[k])
    if c["host"].lower()=="localhost" or c["host"].lower().endswith((".local",".internal",".localhost")): raise ValueError("Public source host required")
    delay=float(c.get("delay_seconds",5))
    if not math.isfinite(delay) or not 5<=delay<=3600: raise ValueError("Invalid delay")
    c["delay_seconds"]=delay
    for k,default,cap in (("max_urls",500,100000),("max_depth",5,30)):
        c[k]=int(c.get(k,default))
        if not 1<=c[k]<=cap: raise ValueError("Invalid "+k)
    if not isinstance(c.get("seeds"),list) or not c["seeds"]: raise ValueError("Seed URLs required")
    s=c["selectors"]
    for k in ("text","poet","title"):
        if not s.get(k): raise ValueError("Missing selector "+k)
    for v in [c["link_selector"],*s.values(),*c.get("meaning_selectors",{}).values()]:
        BeautifulSoup("","html.parser").select(v)
    for u in c["seeds"]:
        if not scoped(c,u): raise ValueError("Seed outside configured scope")
    if c.get("adapter")=="rekhta_cleared":
        from rekhta_manifest import build
        expected=build(list(c["approved_pages"].values()),c["contact"],c["rights_evidence"],c["automated_access_confirmed"])
        if c!=expected: raise ValueError("Use the exact reviewed Rekhta manifest; do not change scope or rate settings")
    if c.get("adapter")=="rekhta_auto":
        from rekhta_auto import build
        if dict(c,contact="AirArchives")!=build(c["rights_evidence"],c["automated_access_confirmed"],c["max_urls"]-1,urlsplit(c["seeds"][0]).path.split("/")[2]): raise ValueError("Invalid automatic Rekhta preset")
    return c

def scoped(c,url):
    try: u=urlsplit(url)
    except ValueError: return None
    if u.scheme!="https" or u.netloc.lower()!=c["host"].lower() or u.username or u.password: return None
    if not (re.fullmatch(c["index_path"],unquote(u.path)) or re.fullmatch(c["poem_path"],unquote(u.path))): return None
    query="" if c.get("adapter")=="rekhta_auto" else u.query
    normalized=urlunsplit(("https",u.netloc.lower(),quote(unquote(u.path),safe="/:@-._~"),query,""))
    if c.get("adapter")=="rekhta_cleared" and normalized not in c.get("approved_pages",{}): return None
    return normalized

def extract(c,url,html):
    if c.get("adapter")=="rekhta_auto":
        from rekhta_auto import extract as auto_extract
        return auto_extract(c,url,html)
    if c.get("adapter")=="rekhta_cleared":
        from rekhta_adapter import parse_html
        entry=c["approved_pages"][url]
        item=parse_html(html,url,entry["language"],c["rights_evidence"]+"; "+entry["rights_reference"],entry.get("include_translation",False),entry.get("container_index"))
        item["attribution"]="Rekhta | "+url
        if item.get("english"): item["translator_credit"]=entry["translator_credit"]
        return item
    soup=BeautifulSoup(html,"html.parser")
    if c.get("adapter")=="ghalib_cc0":
        from ghalib_adapter import extract_ghalib
        return extract_ghalib(c,url,soup)
    s=c["selectors"]
    def values(sel,root=soup):
        return [n.get_text(" ",strip=True) for n in root.select(sel) if n.get_text(" ",strip=True)]
    item={"source_url":url,"rights":c["rights"],"rights_evidence":c["rights_evidence"],"review_status":"pending","kind":c.get("kind","poetry")}
    for k in ("poet","title","text","hindi","hinglish","urdu","english","explanation","kind"):
        if k in s:
            val=values(s[k])
            if val: item[k]="\n".join(val)
    if "couplets" in s: item["couplets"]=values(s["couplets"])
    ms=c.get("meaning_selectors",{})
    item["meanings"]=[]
    if ms.get("row"):
        for row in soup.select(ms["row"]):
            entry={k:" ".join(values(v,row)) for k,v in ms.items() if k in ("word","hindi","english","roman","context")}
            if entry.get("word") and any(v for k,v in entry.items() if k!="word"): item["meanings"].append(entry)
    for k in ("poet","title","text"):
        if not item.get(k): raise Permanent("Required field missing: "+k)
    return item

class Fetcher:
    def __init__(self,c):
        self.c=c; self.session=requests.Session()
        self.session.headers["User-Agent"]=UA if c.get("adapter")=="rekhta_auto" else UA+" "+c["contact"]
        self.session.trust_env=False
        self.last=0; self.delay=c["delay_seconds"]; self.robots=None
    def request(self,url,robots=False):
        time.sleep(max(0,self.delay-(time.monotonic()-self.last)))
        try:
            import socket, ipaddress
            addresses=socket.getaddrinfo(self.c["host"],443,type=socket.SOCK_STREAM)
            if not addresses or any(not ipaddress.ip_address(a[4][0]).is_global for a in addresses): raise Permanent("Non-public address refused")
            with self.session.get(url,timeout=(10,30),allow_redirects=False,stream=True) as r:
                if r.status_code in (401,403,429): raise Blocked("HTTP "+str(r.status_code)+"; Retry-After: "+r.headers.get("Retry-After","not supplied"))
                if r.status_code>=500: raise requests.RequestException("HTTP "+str(r.status_code))
                if r.status_code!=200: raise Permanent("HTTP "+str(r.status_code)+"; redirects not followed")
                chunks=[]; n=0
                for chunk in r.iter_content(65536):
                    n+=len(chunk)
                    if n>8*1024*1024: raise Permanent("Response too large")
                    chunks.append(chunk)
                raw=b"".join(chunks)
                if robots: return raw.decode("utf-8",errors="replace")
                if "html" not in r.headers.get("Content-Type","").lower(): raise Permanent("Not HTML")
                return raw
        finally: self.last=time.monotonic()
    def get(self,url):
        if not scoped(self.c,url): raise Permanent("Out of scope")
        if self.robots is None:
            try:
                raw=self.request("https://"+self.c["host"]+"/robots.txt",True)
            except Permanent as e: raise Blocked("Cannot verify robots policy: "+str(e))
            self.robots=RobotFileParser(); self.robots.parse(raw.splitlines())
            rate=self.robots.request_rate(UA)
            self.delay=max(self.delay,self.robots.crawl_delay(UA) or 0,rate.seconds/rate.requests if rate and rate.requests else 0)
        if not self.robots.can_fetch(UA,url): raise Permanent("Disallowed by robots.txt")
        return self.request(url)

def queue():
    q=sqlite3.connect(ROOT/"crawl.db",timeout=30)
    q.row_factory=sqlite3.Row
    q.execute("CREATE TABLE IF NOT EXISTS urls(run TEXT,url TEXT,depth INTEGER,state TEXT DEFAULT 'pending',attempts INTEGER DEFAULT 0,error TEXT DEFAULT '',PRIMARY KEY(run,url))")
    q.execute("CREATE TABLE IF NOT EXISTS runs(run TEXT PRIMARY KEY,blocked TEXT DEFAULT '')")
    q.commit(); return q

def key(c): return hashlib.sha256(json.dumps(c,sort_keys=True).encode()).hexdigest()
def add(q,c,run,url,depth):
    u=scoped(c,url)
    if not u or depth>c["max_depth"]: return
    if q.execute("SELECT count(*) FROM urls WHERE run=?",(run,)).fetchone()[0]>=c["max_urls"]: return
    q.execute("INSERT OR IGNORE INTO urls(run,url,depth) VALUES(?,?,?)",(run,u,depth))

def crawl(c,q,p,fetch,unblock=False,should_stop=lambda:False):
    run=key(c)
    q.execute("INSERT OR IGNORE INTO runs(run) VALUES(?)",(run,))
    if unblock: q.execute("UPDATE runs SET blocked='' WHERE run=?",(run,))
    q.commit()
    reason=q.execute("SELECT blocked FROM runs WHERE run=?",(run,)).fetchone()[0]
    if reason: raise Blocked("Previously blocked: "+reason+"; investigate before using --unblock")
    for seed in c["seeds"]: add(q,c,run,seed,0)
    q.execute("UPDATE urls SET state='pending' WHERE run=? AND state='running'",(run,)); q.commit()
    while True:
        if should_stop(): return
        r=q.execute("SELECT * FROM urls WHERE run=? AND state='pending' ORDER BY depth,url LIMIT 1",(run,)).fetchone()
        if not r: break
        url=r["url"]
        q.execute("UPDATE urls SET state='running' WHERE run=? AND url=?",(run,url)); q.commit()
        state="done"; error=""
        try:
            if c.get("adapter")=="rekhta_auto" and re.fullmatch(c["poem_path"],unquote(urlsplit(url).path)) and p.execute("SELECT 1 FROM poetry WHERE source_url=? AND json_extract(data,'$.source')='Rekhta' LIMIT 1",(url,)).fetchone():
                q.execute("UPDATE urls SET state='done',error='Already stored; no request made' WHERE run=? AND url=?",(run,url)); q.commit(); continue
            html=fetch.get(url)
            if re.fullmatch(c["poem_path"],unquote(urlsplit(url).path)):
                save(p,extract(c,url,html))
            if c.get("adapter")!="rekhta_cleared" and r["depth"]<c["max_depth"]:
                soup=BeautifulSoup(html,"html.parser")
                for link in soup.select(c["link_selector"]):
                    if link.get("href"): add(q,c,run,urljoin(url,link["href"]),r["depth"]+1)
                if c.get("adapter")=="rekhta_auto" and r["depth"]==0:
                    discovered=q.execute("SELECT count(*) FROM urls WHERE run=? AND depth>0",(run,)).fetchone()[0]
                    if not discovered: raise Permanent("No eligible poem links found on catalogue page; check public layout and URL scope")
        except Blocked as e:
            q.execute("UPDATE urls SET state='pending',error=? WHERE run=? AND url=?",(str(e),run,url))
            q.execute("UPDATE runs SET blocked=? WHERE run=?",(str(e),run)); q.commit()
            raise
        except requests.RequestException as e:
            state="pending" if r["attempts"]<2 else "failed"; error=str(e)
        except (Permanent,ValueError) as e: state="failed"; error=str(e)
        q.execute("UPDATE urls SET state=?,attempts=attempts+1,error=? WHERE run=? AND url=?",(state,error,run,url)); q.commit()
        print(state,url,error,flush=True)

def main():
    ap=argparse.ArgumentParser()
    ap.add_argument("action",choices=["run","status","retry","validate"])
    ap.add_argument("manifest")
    ap.add_argument("--unblock",action="store_true",help="Only after reviewing a server block and confirming permission")
    a=ap.parse_args(); c=config(a.manifest); run=key(c)
    if a.action=="validate": print("Configuration valid; no network access"); return
    with open(ROOT/"crawl.lock","a") as lock, contextlib.closing(queue()) as q:
        if a.action=="status":
            print(dict(q.execute("SELECT state,count(*) FROM urls WHERE run=? GROUP BY state",(run,)).fetchall()))
            print([dict(r) for r in q.execute("SELECT url,error FROM urls WHERE run=? AND state='failed' LIMIT 20",(run,))]); return
        try: fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError: raise SystemExit("Another bulk crawler is running")
        if a.action=="retry":
            q.execute("UPDATE urls SET state='pending',attempts=0 WHERE run=? AND state='failed'",(run,)); q.commit(); return
        with contextlib.closing(connect()) as p: crawl(c,q,p,Fetcher(c),a.unblock)
if __name__=="__main__": main()
