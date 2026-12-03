"""Draft lexical candidates from AirArchives' existing dictionary sources."""
import json,contextlib,unicodedata,hashlib
from collections import defaultdict
import requests
from worker import connect
from enrichment import tokens

BASE="https://raw.githubusercontent.com/akggautamasar/AirxArchives/main/data/poetry/dictionary/"
LINK="https://github.com/akggautamasar/AirxArchives/tree/main/data/poetry/dictionary"
def normalize(s):
    # Match orthographic variants; leave ambiguous senses separate.
    s=unicodedata.normalize("NFC",s).translate(str.maketrans({"ي":"ی","ك":"ک","ى":"ی"}))
    return "".join(c for c in s if c!="ـ" and not (ord(c) in range(0x64b,0x660) or ord(c)==0x670)).casefold()
def load(name):
    with requests.get(BASE+name,timeout=(15,60),stream=True,allow_redirects=False) as r:
        if r.status_code!=200: raise ValueError("Dictionary HTTP "+str(r.status_code))
        raw=bytearray()
        for chunk in r.iter_content(65536):
            raw.extend(chunk)
            if len(raw)>16*1024*1024: raise ValueError("Dictionary too large")
    return json.loads(raw),hashlib.sha256(raw).hexdigest()
def dictionary(loader=load):
    seed,seed_hash=loader("seed.json")
    lexical,lex_hash=loader("wiktionary-candidates.json")
    editorial,ed_hash=loader("editorial-gloss-candidates.json")
    result=defaultdict(list)
    def add(lang,word,entry):
        if word and entry not in result[(lang,normalize(word))]: result[(lang,normalize(word))].append(entry)
    for word,entry in seed.items():
        add("urdu",word,{"hindi":entry.get("hi"),"english":entry.get("en"),"source_url":LINK,"credit":"AirArchives seed dictionary (editorial candidate)","sha256":seed_hash})
    for word,entry in editorial.get("entries",{}).items():
        for sense in entry:
            add("urdu",word,{"hindi":sense.get("hi"),"english":sense.get("en"),"source_url":LINK,"credit":"AirArchives earlier poetic gloss; context differs","sha256":ed_hash})
    for word,entry in lexical.get("entries",{}).items():
        candidate={"hindi":None,"english":"; ".join(entry.get("english_senses",[])[:5]),"source_urls":entry.get("source_pages",[]),"source_url":"https://kaikki.org/dictionary/Urdu/","credit":"Wiktionary contributors via Kaikki/wiktextract, normalized by AirArchives","license":"CC BY-SA 4.0","license_url":"https://creativecommons.org/licenses/by-sa/4.0/","sha256":lex_hash}
        add("urdu",word,candidate)
        for variant in entry.get("devanagari",[]): add("hindi",variant,candidate)
        for variant in entry.get("roman",[]): add("hinglish",variant,candidate)
    return result
def candidates(item,index):
    output=[]
    for lang in ("hindi","urdu","hinglish"):
        if not item.get(lang): continue
        for token in tokens(item[lang].splitlines()):
            senses=index.get((lang,normalize(token["word"])),[])
            if senses: output.append(dict(token,language=lang,candidates=senses,status="draft"))
    return output
def run(reference,progress=lambda x:None,loader=load):
    progress({"phase":"loading dictionary sources"})
    index=dictionary(loader)
    with contextlib.closing(connect()) as db:
        rows=db.execute("SELECT id,data FROM poetry").fetchall()
        stats={"phase":"matching lexical candidates","total":len(rows),"processed":0,"with_candidates":0,"occurrences":0}
        for key,raw in rows:
            item=json.loads(raw)
            if item.get("review_status")!="rejected" and not item.get("publication_hold"):
                hits=candidates(item,index)
                if hits:
                    item["draft_glossary"]={"status":"draft","scope":"lexical matches, not contextual definitions","occurrences":hits}
                    db.execute("UPDATE poetry SET data=? WHERE id=?",(json.dumps(item,ensure_ascii=False),key));db.commit()
                    stats["with_candidates"]+=1;stats["occurrences"]+=len(hits)
            stats["processed"]+=1
            if stats["processed"]%25==0: progress(dict(stats))
    stats["phase"]="done";progress(stats);return stats
