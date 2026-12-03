"""One-click classical poetry collection, under confirmed project permission."""
import re, unicodedata
from urllib.parse import urlsplit
from bs4 import BeautifulSoup
from rekhta_adapter import parse_html

INDEX="https://www.rekhta.org/poets/mirza-ghalib/ghazals"
PATH=r"/ghazals/[A-Za-z0-9-]+-mirza-ghalib-ghazals/?"
def build(contact,reference,confirmed,limit=25):
    if confirmed is not True or not isinstance(reference,str) or not reference.strip(): raise ValueError("Confirm Rekhta permission first")
    if not isinstance(contact,str) or "@" not in contact or re.search(r"[\r\n]",contact): raise ValueError("Valid contact email required")
    if type(limit) is not int or not 1<=limit<=100: raise ValueError("Choose 1–100 poems per run")
    return {"name":"Rekhta · Mirza Ghalib automatic","adapter":"rekhta_auto","host":"www.rekhta.org","contact":contact,"rights":"licensed","rights_evidence":reference,"automated_access_confirmed":True,"seeds":[INDEX],"index_path":r"/poets/mirza-ghalib/ghazals","poem_path":PATH,"link_selector":"a[href]","max_depth":1,"max_urls":limit+1,"delay_seconds":15,"selectors":{"poet":".ghazalAuthor","title":"h1","text":".poemPageContentBody .c > p"}}

def detect(text):
    counts={"hindi":0,"urdu":0,"hinglish":0}
    for c in text:
        if not c.isalpha(): continue
        name=unicodedata.name(c,"")
        if "DEVANAGARI" in name: counts["hindi"]+=1
        elif "ARABIC" in name: counts["urdu"]+=1
        elif "LATIN" in name: counts["hinglish"]+=1
    n=sum(counts.values())
    if not n: return None
    lang=max(counts,key=counts.get)
    return lang if counts[lang]/n>=0.8 else None

def extract(c,url,html):
    soup=BeautifulSoup(html,"html.parser")
    head=soup.select_one(".poemPageContentHeader")
    author=head.select_one(".ghazalAuthor") if head else None
    if not author or urlsplit(author.get("href","")).path.rstrip("/")!="/poets/mirza-ghalib/ghazals":
        raise ValueError("Author verification failed")
    body=soup.select_one(".poemPageContentBody")
    if not body: raise ValueError("Poetry container missing")
    blocks=body.select(".pMC")
    choices={}
    for i,block in enumerate(blocks):
        lines=[p.get_text(" ",strip=True) for p in block.select(".w .c > p")]
        lang=detect(" ".join(lines))
        if not lines or not lang: continue
        score=(len(lines),block.get("data-roman")=="on")
        if lang not in choices or score>choices[lang][0]: choices[lang]=(score,i)
    if not choices: raise ValueError("No recognizable verse script")
    parsed=[parse_html(html,url,lang,c["rights_evidence"]+"; original Ghalib verse (d. 1869)",False,i) for lang,(_,i) in choices.items()]
    # Preserve exact source variants only where their stanza structure agrees.
    from enrichment import merge
    base=max(parsed,key=lambda x:len(x["couplets"]))
    compatible=[p for p in parsed if p is not base and len(p["couplets"])==len(base["couplets"]) and all(len(a.splitlines())==len(b.splitlines()) for a,b in zip(base["couplets"],p["couplets"]))]
    item=merge(base,compatible)
    item["attribution"]="Rekhta | "+url
    item["collection_note"]="Original classical verse only; translations and annotations not collected by this automatic preset."
    return item
