"""Standalone classical couplets from Fizza-Rubab; private staging only."""
import csv,io,json,hashlib,contextlib,unicodedata,re
import requests
from worker import connect,save
SOURCE="https://github.com/Fizza-Rubab/Poet-Ghazal-Dataset"
URL="https://raw.githubusercontent.com/Fizza-Rubab/Poet-Ghazal-Dataset/02156a01859371ed8c54f57d316e2c9b76326119/dataset.csv"
LABELS={"مير تقی میر":"Mir Taqi Mir","مرزا غالب":"Mirza Ghalib","ریاضؔ خیرآبادی":"Riyaz Khairabadi","نظیر اکبر آبادی":"Nazeer Akbarabadi","حیدر علی آتش":"Haider Ali Atish","سراج اورنگ آبادی":"Siraj Aurangabadi","علامہ اقبال":"Allama Iqbal"}
def norm(s):
    s=unicodedata.normalize("NFC",s).translate(str.maketrans({"ي":"ی","ك":"ک","ى":"ی"}))
    return "".join(c for c in s if unicodedata.category(c)[0] in ("L","N"))
def download():
    with requests.get(URL,timeout=(15,60),stream=True,allow_redirects=False) as r:
        if r.status_code!=200: raise ValueError("Couplet download HTTP "+str(r.status_code))
        out=io.BytesIO()
        for b in r.iter_content(65536):
            out.write(b)
            if out.tell()>12*1024*1024: raise ValueError("Dataset exceeds limit")
        return out.getvalue()
def records(raw,reference):
    if not reference or not str(reference).strip(): raise ValueError("Private staging permission reference required")
    reader=csv.DictReader(io.StringIO(raw.decode("utf-16")),delimiter="\t")
    if not {"text","label"}.issubset(set(reader.fieldnames or [])): raise ValueError("Expected UTF-16 TSV with text and label")
    digest=hashlib.sha256(raw).hexdigest()
    for n,row in enumerate(reader,2):
        label=(row.get("label") or "").strip()
        poet=LABELS.get(label)
        text=(row.get("text") or "").strip()
        if not poet or not text or len(text)>3000: continue
        # Rows contain concatenated misras. Never fabricate a split or a ghazal title.
        yield {"poet":poet,"title":"Couplet "+str(n),"kind":"shayari","text":text,"urdu":text,"source_url":SOURCE+"/blob/02156a01859371ed8c54f57d316e2c9b76326119/dataset.csv","rights":"public-domain","rights_evidence":reference+"; classical original verse only; dataset compilation permission and exact Rekhta work link not established","review_status":"pending","publication_hold":"Identify original work URL, compare edition and clear dataset compilation rights before publication","dataset_url":SOURCE,"dataset_sha256":digest,"dataset_row":n,"source":"Fizza-Rubab research corpus (Rekhta-derived)","attribution":"Poet; Fizza-Rubab dataset; Rekhta Foundation (reported source)","couplets":[],"meanings":[]}
def ingest(reference,progress=lambda x:None,raw=None):
    progress({"phase":"downloading classical couplets"})
    raw=download() if raw is None else raw
    rows=list(records(raw,reference))
    if not rows: raise ValueError("No recognized classical labels")
    counts={"phase":"importing","total":len(rows),"processed":0,"inserted":0,"duplicates":0}
    with contextlib.closing(connect()) as db:
        seen=set()
        for (data,) in db.execute("SELECT data FROM poetry"):
            item=json.loads(data); ur=item.get("urdu") or ""
            if not ur: continue
            lines=[x for x in ur.splitlines() if x.strip()]
            poet=item["poet"].casefold()
            seen.add((poet,norm(ur)))
            for i in range(0,len(lines)-1,2):
                seen.add((poet,norm(lines[i]+lines[i+1])))
        for item in rows:
            key=(item["poet"].casefold(),norm(item["urdu"]))
            if not key[1] or key in seen: counts["duplicates"]+=1
            else:
                before=db.total_changes; save(db,item); seen.add(key)
                counts["inserted" if db.total_changes>before else "duplicates"]+=1
            counts["processed"]+=1
            if counts["processed"]%100==0: progress(dict(counts))
    counts["phase"]="done"; progress(counts); return counts
