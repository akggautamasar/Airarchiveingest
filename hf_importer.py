"""Import three public Hugging Face CSVs and fill missing script fields.
Existing text is never overwritten. All new or changed records need review.
"""
import csv, io, re, json, contextlib, argparse, hashlib
from collections import defaultdict
from urllib.parse import urlsplit
import requests
from dataset_importer import POETS
from worker import connect, save
from rekhta_auto import detect

SOURCES={
 "hindi":("Hindi-Poetry-Dataset","output_hi.csv"),
 "urdu":("Urdu-Poetry-Dataset","output_ur.csv"),
 "hinglish":("English-Urdu-Dataset","output_en.csv")
}
BASE="https://huggingface.co/datasets/ReySajju742/"
def fetch(lang):
    name,file=SOURCES[lang]
    with requests.get(BASE+name+"/resolve/main/"+file,stream=True,timeout=(15,60)) as r:
        r.raise_for_status()
        buf=io.BytesIO()
        for chunk in r.iter_content(65536):
            buf.write(chunk)
            if buf.tell()>12*1024*1024: raise ValueError("CSV exceeds size limit")
        return buf.getvalue()

def parse(raw,lang):
    csv.field_size_limit(500000)
    reader=csv.DictReader(io.StringIO(raw.decode("utf-8-sig")))
    headers={k.strip().lower() for k in (reader.fieldnames or [])}
    if "title" not in headers or not headers.intersection({"content","poem"}):
        raise ValueError("Unexpected CSV schema for "+lang+"; found "+repr(sorted(headers))+"; expected title and content")
    text_column="content" if "content" in headers else "poem"
    seen={}
    for row in reader:
        row={k.strip().lower():v for k,v in row.items() if k}
        slug=(row.get("title") or "").strip().lower()
        text=(row.get(text_column) or "").strip()
        if not re.fullmatch(r"[a-z0-9-]+-ghazals",slug): continue
        poet=next((p for p in sorted(POETS,key=len,reverse=True) if slug.endswith("-"+p+"-ghazals")),None)
        if not poet or not text or detect(text)!=lang: continue
        if slug in seen and seen[slug]!=text: raise ValueError("Conflicting "+lang+" rows for "+slug)
        seen[slug]=text
    return seen

def ingest(reference,progress=lambda x:None,loader=fetch):
    if not reference or not str(reference).strip(): raise ValueError("Permission reference required")
    groups=defaultdict(dict)
    for lang in SOURCES:
        progress({"phase":"downloading "+lang})
        raw=loader(lang)
        progress({"phase":"parsing "+lang})
        digest=hashlib.sha256(raw).hexdigest()
        for slug,text in parse(raw,lang).items():
            groups[slug][lang]=(text,digest)
    if not groups: raise ValueError("No recognized classical records")
    stats={"phase":"merging","total":len(groups),"processed":0,"inserted":0,"enriched":0,"unchanged":0,"conflicts":0}
    with contextlib.closing(connect()) as db:
        for slug,variants in sorted(groups.items()):
            url="https://www.rekhta.org/ghazals/"+slug
            matches=db.execute("SELECT id,data FROM poetry WHERE lower(rtrim(source_url,'/'))=? OR lower(source_url) LIKE ?",(url,url+"?%")).fetchall()
            if len(matches)>1:
                stats["conflicts"]+=1
            elif matches:
                key,raw=matches[0]
                item=json.loads(raw)
                if item.get("review_status")=="rejected":
                    stats["unchanged"]+=1
                else:
                    added={}
                    for lang,(text,digest) in variants.items():
                        if not item.get(lang):
                            item[lang]=text; added[lang]={"dataset":BASE+SOURCES[lang][0],"sha256":digest}
                        elif " ".join(item[lang].split())!=" ".join(text.split()):
                            stats["conflicts"]+=1
                    if added:
                        item.setdefault("script_provenance",{}).update(added)
                        item["rights_evidence"]+="; "+reference
                        item["review_status"]="pending"
                        item["alignment_status"]="new script imported; review required"
                        db.execute("UPDATE poetry SET data=? WHERE id=?",(json.dumps(item,ensure_ascii=False),key)); db.commit()
                        stats["enriched"]+=1
                    else: stats["unchanged"]+=1
            else:
                poet=next(p for p in sorted(POETS,key=len,reverse=True) if slug.endswith("-"+p+"-ghazals"))
                primary=next(k for k in ("hindi","hinglish","urdu") if k in variants)
                text=variants[primary][0]
                item={"poet":POETS[poet],"title":slug,"kind":"ghazal","source_url":url,"text":text,"rights":"licensed","rights_evidence":reference+"; MIT-labelled CSV, classical original","review_status":"pending","source":"Rekhta via ReySajju742","attribution":"Rekhta Foundation | "+url,"alignment_status":"unverified CSV layout","script_provenance":{k:{"dataset":BASE+SOURCES[k][0],"sha256":v[1]} for k,v in variants.items()}}
                item.update({k:v[0] for k,v in variants.items()})
                before=db.total_changes; save(db,item)
                stats["inserted" if db.total_changes>before else "unchanged"]+=1
            stats["processed"]+=1
            if stats["processed"]%25==0: progress(dict(stats))
    stats["phase"]="done"; progress(stats); return stats

if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--confirm-permission",action="store_true");p.add_argument("--permission-reference",required=True);a=p.parse_args()
    if not a.confirm_permission: raise SystemExit("Confirm reuse first")
    print(json.dumps(ingest(a.permission_reference,lambda x:print(json.dumps(x),flush=True))))
