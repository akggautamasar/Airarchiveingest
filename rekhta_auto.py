"""One-click classical poetry collection, under confirmed project permission."""
import re, unicodedata
from urllib.parse import urlsplit
from bs4 import BeautifulSoup
from rekhta_adapter import parse_html

INDEX="https://www.rekhta.org/poets/mirza-ghalib/ghazals"
PATH=r"/ghazals/[A-Za-z0-9-]+-mirza-ghalib-ghazals/?"
POETS={"mirza-ghalib":"Mirza Ghalib","meer-taqi-meer":"Meer Taqi Meer","allama-iqbal":"Allama Iqbal","nazeer-akbarabadi":"Nazeer Akbarabadi","haidar-ali-aatish":"Haidar Ali Aatish","riyaz-khairabadi":"Riyaz Khairabadi","siraj-aurangabadi":"Siraj Aurangabadi"}
def build(reference,confirmed,limit=25,poet="mirza-ghalib"):
    if poet not in POETS: raise ValueError("Choose a supported classical poet")
    index_path="/poets/"+poet+("/miiriyaat" if poet=="meer-taqi-meer" else "/ghazals")
    index_url="https://www.rekhta.org"+index_path
    poem_path=r"/ghazals/(?:[A-Za-z0-9-]+-)?"+re.escape(poet)+r"-ghazals/?" if poet!="mirza-ghalib" else PATH
    if confirmed is not True or not isinstance(reference,str) or not reference.strip(): raise ValueError("Confirm Rekhta permission first")
    if type(limit) is not int or not 1<=limit<=100: raise ValueError("Choose 1–100 poems per run")
    return {"name":"Rekhta · "+POETS[poet]+" automatic","adapter":"rekhta_auto","host":"www.rekhta.org","contact":"AirArchives","rights":"licensed","rights_evidence":reference,"automated_access_confirmed":True,"seeds":[index_url],"index_path":index_path,"poem_path":poem_path,"link_selector":"a[href]","max_depth":1,"max_urls":limit+1,"delay_seconds":15,"selectors":{"poet":".ghazalAuthor","title":"h1","text":".poemPageContentBody .c > p"}}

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
    poet=urlsplit(c["seeds"][0]).path.split("/")[2]
    if poet not in POETS: raise ValueError("Unsupported poet")
    accepted={"/"+prefix+"/"+poet+suffix for prefix in ("poets","authors") for suffix in ("","/ghazals","/all","/miiriyaat")}
    if not author or urlsplit(author.get("href","")).path.rstrip("/") not in accepted:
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
    parsed=[parse_html(html,url,lang,c["rights_evidence"]+"; classical original verse of "+POETS[poet],False,i) for lang,(_,i) in choices.items()]
    # Preserve exact source variants only where their stanza structure agrees.
    from enrichment import merge
    base=max(parsed,key=lambda x:len(x["couplets"]))
    compatible=[p for p in parsed if p is not base and len(p["couplets"])==len(base["couplets"]) and all(len(a.splitlines())==len(b.splitlines()) for a,b in zip(base["couplets"],p["couplets"]))]
    item=merge(base,compatible)
    item["attribution"]="Rekhta | "+url
    item["collection_note"]="Original classical verse only; translations and annotations not collected by this automatic preset."
    return item
