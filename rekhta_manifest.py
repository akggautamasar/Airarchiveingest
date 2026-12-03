"""Build a conservative live crawl manifest from individually cleared Rekhta URLs.
No network requests; no credentials or email contents are stored in the manifest.
"""
import argparse, json, re
from pathlib import Path
from urllib.parse import urlsplit

def build(entries,contact,reference,confirmed):
    if confirmed is not True or not reference.strip(): raise ValueError("Confirm sender and record the private permission reference")
    if not isinstance(entries,list) or not 1<=len(entries)<=100: raise ValueError("Choose 1–100 individually cleared pages per batch")
    pages={}
    for e in entries:
        url=e["url"]; u=urlsplit(url)
        if u.scheme!="https" or u.netloc!="www.rekhta.org" or u.fragment or not re.fullmatch(r"/(?:ghazals|nazms|couplets)/[^/]+/?",u.path): raise ValueError("Expected an exact public Rekhta poem URL")
        if e.get("rights_cleared") is not True or not str(e.get("rights_reference","")).strip(): raise ValueError("Per-work copyright clearance required")
        if e.get("language") not in ("hindi","hinglish","urdu"): raise ValueError("Verified language required")
        if e.get("include_translation") and not str(e.get("translator_credit","")).strip(): raise ValueError("Translation rights and credited translator required")
        if e.get("include_translation") and e.get("translation_rights_cleared") is not True: raise ValueError("Translation clearance required")
        if url in pages: raise ValueError("Duplicate exact URL")
        pages[url]=e
    return {"name":"Rekhta cleared poetry batch","adapter":"rekhta_cleared","host":"www.rekhta.org","contact":contact,"rights":"licensed","rights_evidence":reference,"automated_access_confirmed":True,"seeds":list(pages),"index_path":"(?!)","poem_path":r"/(?:ghazals|nazms|couplets)/[^/]+/?","link_selector":"a[href]","max_depth":1,"max_urls":len(pages),"delay_seconds":15,"selectors":{"poet":".ghazalAuthor","title":"h1","text":".poemPageContentBody .c > p"},"approved_pages":pages}

def main():
    p=argparse.ArgumentParser()
    p.add_argument("entries")
    p.add_argument("output")
    p.add_argument("--contact",required=True)
    p.add_argument("--permission-reference",required=True,help="Reference to the privately retained original permission, not the correspondence itself")
    p.add_argument("--confirm-permission",action="store_true")
    a=p.parse_args()
    c=build(json.loads(Path(a.entries).read_text(encoding="utf-8")),a.contact,a.permission_reference,a.confirm_permission)
    with Path(a.output).open("x",encoding="utf-8") as f: json.dump(c,f,ensure_ascii=False,indent=2)
    print("Manifest written; no requests made")
if __name__=="__main__": main()
