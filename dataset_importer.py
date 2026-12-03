"""One-click ingestion of the multilingual amir9ume dataset.
Downloads one public repository archive; never fetches individual Rekhta pages.
"""
import argparse, contextlib, io, json, re, zipfile, hashlib, time
from pathlib import PurePosixPath, Path
from collections import defaultdict
import requests
from worker import ROOT, connect, save
from rekhta_auto import detect
from enrichment import tokens

SOURCE="https://github.com/amir9ume/urdu_ghazals_rekhta"
ARCHIVE="https://raw.githubusercontent.com/amir9ume/urdu_ghazals_rekhta/main/dataset/dataset.zip"
# Conservative set of authors whose original works are public domain in India.
POETS={"mirza-ghalib":"Mirza Ghalib","meer-taqi-meer":"Mir Taqi Mir","dagh-dehlvi":"Daagh Dehlvi","bahadur-shah-zafar":"Bahadur Shah Zafar","allama-iqbal":"Allama Iqbal","meer-anees":"Mir Anees","wali-mohammad-wali":"Wali Deccani","akbar-allahabadi":"Akbar Allahabadi","altaf-hussain-hali":"Altaf Hussain Hali","ameer-khusrau":"Amir Khusrau","nazm-tabatabai":"Nazm Tabatabai","jigar-moradabadi":"Jigar Moradabadi"}
LANG={"hi":"hindi","ur":"urdu","en":"hinglish"}
MAX=32*1024*1024

def download():
    with requests.Session() as s:
        s.trust_env=False
        with s.get(ARCHIVE,stream=True,timeout=(15,60),allow_redirects=False,headers={"User-Agent":"AirArchivesDatasetImporter/1.0"}) as r:
            if r.status_code!=200: raise ValueError("GitHub archive HTTP "+str(r.status_code))
            buf=io.BytesIO()
            for b in r.iter_content(65536):
                buf.write(b)
                if buf.tell()>MAX: raise ValueError("Archive exceeds limit")
            return buf.getvalue()

@contextlib.contextmanager
def open_dataset(raw):
    # Support the actual dataset.zip and an enclosing GitHub repository ZIP.
    with zipfile.ZipFile(io.BytesIO(raw)) as outer:
        nested=[i for i in outer.infolist() if PurePosixPath(i.filename).parts[-2:]==("dataset","dataset.zip") and not i.is_dir()]
        if len(nested)>1: raise ValueError("Multiple nested dataset archives")
        if nested:
            if nested[0].file_size>MAX: raise ValueError("Nested archive exceeds limit")
            with zipfile.ZipFile(io.BytesIO(outer.read(nested[0]))) as inner:
                yield inner
        else:
            yield outer

def records(raw,reference):
    if not isinstance(reference,str) or not reference.strip(): raise ValueError("Permission reference required")
    groups=defaultdict(dict)
    digest=hashlib.sha256(raw).hexdigest()
    with open_dataset(raw) as z:
        if sum(i.file_size for i in z.infolist())>128*1024*1024: raise ValueError("Uncompressed archive exceeds limit")
        for info in z.infolist():
            p=PurePosixPath(info.filename).parts
            if info.is_dir() or len(p)<3 or "__MACOSX" in p: continue
            poet,lang,slug=p[-3:]
            poet=poet.lower(); lang=lang.lower()
            if slug.lower().endswith(".txt"): slug=slug[:-4]
            if poet not in POETS or lang not in LANG or not re.fullmatch(r"[A-Za-z0-9-]+-ghazals",slug,re.IGNORECASE): continue
            if info.file_size>200000: continue
            try: text=z.read(info).decode("utf-8-sig").strip()
            except UnicodeDecodeError: continue
            if not text or detect(text)!=LANG[lang]: continue
            key=(poet,slug.lower())
            if LANG[lang] in groups[key] and groups[key][LANG[lang]][0]!=text: raise ValueError("Conflicting dataset variants")
            groups[key][LANG[lang]]=(text,info.filename)
    if not groups:
        with open_dataset(raw) as z:
            sample=[i.filename for i in z.infolist() if not i.is_dir()][:12]
        raise ValueError("No matching classical poetry files. Inner archive sample: "+repr(sample))
    for (poet,slug),variants in sorted(groups.items()):
        primary=next(k for k in ("hindi","hinglish","urdu") if k in variants)
        text=variants[primary][0]
        # Do not assume line pairs or alter the source wording.
        lines=[line.strip() for line in text.splitlines() if line.strip()]
        title=lines[0] if lines else slug
        url="https://www.rekhta.org/ghazals/"+slug
        item={"poet":POETS[poet],"title":title,"kind":"ghazal","source_url":url,"rights":"licensed","rights_evidence":reference+"; classical original verse; source repository MIT-labelled","source":"Rekhta via amir9ume","attribution":"Rekhta Foundation | "+SOURCE,"dataset_url":SOURCE,"dataset_files":{k:v[1] for k,v in variants.items()},"dataset_sha256":digest,"text":text,"couplets":[],"meanings":[],"review_status":"pending","alignment_status":"not verified; dataset line layout retained"}
        item.update({k:v[0] for k,v in variants.items()})
        yield item

def ingest(reference,raw=None,progress=lambda x:None):
    raw=download() if raw is None else raw
    progress({"phase":"parsing"})
    rows=list(records(raw,reference))
    if not rows: raise ValueError("No matching classical poetry files; inspect archive layout")
    result={"phase":"importing","total":len(rows),"processed":0,"inserted":0,"skipped":0}
    with contextlib.closing(connect()) as db:
        for item in rows:
            # Exact work URL is preferred over script-dependent text hashes.
            if db.execute("SELECT 1 FROM poetry WHERE lower(rtrim(source_url,'/'))=lower(?) OR lower(source_url) LIKE lower(?) LIMIT 1",(item["source_url"],item["source_url"]+"?%")).fetchone():
                result["skipped"]+=1
            else:
                before=db.total_changes
                save(db,item)
                if db.total_changes>before: result["inserted"]+=1
                else: result["skipped"]+=1
            result["processed"]+=1
            if result["processed"]%25==0: progress(dict(result))
    result["phase"]="done"; progress(result); return result

if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("--permission-reference",required=True)
    p.add_argument("--confirm-permission",action="store_true")
    p.add_argument("--archive",help="Optional existing local ZIP")
    a=p.parse_args()
    if not a.confirm_permission: raise SystemExit("Verify permission before importing")
    raw=Path(a.archive).read_bytes() if a.archive else None
    print(json.dumps(ingest(a.permission_reference,raw,lambda s:print(json.dumps(s),flush=True))))
