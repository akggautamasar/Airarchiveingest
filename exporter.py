"""Export consistent private dataset snapshots without reading the live DB files directly."""
import argparse, contextlib, csv, hashlib, json, sqlite3, tempfile, zipfile
from pathlib import Path
from datetime import datetime, timezone
from worker import connect

FIELDS=["id","poet","title","kind","source_url","source_license","attribution","translator_credit","rights","rights_evidence","review_status","text","hindi","hinglish","urdu","english","explanation","couplets","couplet_translations","script_variants","alignment_status","word_references","meanings","source_notes"]
def export(output, include_pending=False):
    target=Path(output).resolve()
    if target.exists(): raise FileExistsError(target)
    target.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(dir=target.parent) as folder:
        root=Path(folder); count=0
        predicate="json_extract(data,'$.review_status') IN ('approved','pending')" if include_pending else "json_extract(data,'$.review_status')='approved' AND json_extract(data,'$.publication_hold') IS NULL"
        with contextlib.closing(connect()) as db, (root/"poetry.jsonl").open("w",encoding="utf-8") as jl, (root/"poetry.csv").open("w",encoding="utf-8-sig",newline="") as cf:
            db.execute("BEGIN")
            writer=csv.DictWriter(cf,fieldnames=FIELDS); writer.writeheader()
            for row in db.execute("SELECT data FROM poetry WHERE "+predicate+" ORDER BY id"):
                item=json.loads(row[0])
                if not include_pending:
                    from api import public_data
                    item=public_data(row[0])
                jl.write(json.dumps(item,ensure_ascii=False)+"\n")
                rec={}
                for k in FIELDS:
                    val=item.get(k)
                    if isinstance(val,(list,dict)): val=json.dumps(val,ensure_ascii=False)
                    if isinstance(val,str) and val.lstrip().startswith(("=","+","-","@","\t","\r")): val="'"+val
                    rec[k]=val
                writer.writerow(rec); count+=1
        metadata={"records":count,"created_utc":datetime.now(timezone.utc).isoformat(),"scope":"approved and pending; private review only" if include_pending else "approved only","sha256":{}}
        for name in ("poetry.jsonl","poetry.csv"):
            h=hashlib.sha256()
            with (root/name).open("rb") as f:
                for chunk in iter(lambda:f.read(1024*1024),b""): h.update(chunk)
            metadata["sha256"][name]=h.hexdigest()
        (root/"manifest.json").write_text(json.dumps(metadata,indent=2),encoding="utf-8")
        tmp=root/"export.zip"
        with zipfile.ZipFile(tmp,"w",compression=zipfile.ZIP_DEFLATED) as z:
            for name in ("poetry.jsonl","poetry.csv","manifest.json"): z.write(root/name,name)
        tmp.chmod(0o600)
        tmp.replace(target)
    print(json.dumps({"output":str(target),"records":count}))
if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("output"); p.add_argument("--include-pending",action="store_true",help="Private review only; not for publication")
    a=p.parse_args(); export(a.output,a.include_pending)
