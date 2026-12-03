"""Private persistent dataset-import job controls."""
import contextlib, json, sqlite3, fcntl
from fastapi import APIRouter, HTTPException
from worker import ROOT
from dataset_importer import ingest, SOURCE
router=APIRouter()
def db():
    c=sqlite3.connect(ROOT/"jobs.db",timeout=30)
    c.row_factory=sqlite3.Row
    c.execute("CREATE TABLE IF NOT EXISTS dataset_jobs(id INTEGER PRIMARY KEY, state TEXT NOT NULL, reference TEXT NOT NULL, progress TEXT DEFAULT '{}', error TEXT DEFAULT '')")
    if "source" not in {r[1] for r in c.execute("PRAGMA table_info(dataset_jobs)")}: c.execute("ALTER TABLE dataset_jobs ADD COLUMN source TEXT NOT NULL DEFAULT 'github'")
    c.commit()
    return c
def recover():
    with contextlib.closing(db()) as c:
        c.execute("UPDATE dataset_jobs SET state='queued' WHERE state='running'")
        c.commit()
def tick():
    with contextlib.closing(db()) as c:
        row=c.execute("SELECT * FROM dataset_jobs WHERE state='queued' ORDER BY id LIMIT 1").fetchone()
        if not row: return False
        jid=row["id"]
        with open(ROOT/"crawl.lock","a") as lock:
            try: fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
            except BlockingIOError: return False
            if not c.execute("UPDATE dataset_jobs SET state='running',error='' WHERE id=? AND state='queued'",(jid,)).rowcount:
                c.commit(); return True
            c.commit()
            def progress(data):
                c.execute("UPDATE dataset_jobs SET progress=? WHERE id=?",(json.dumps(data),jid))
                c.commit()
            try:
                progress({"phase":"downloading"})
                if row["source"]=="huggingface":
                    from hf_importer import ingest as import_hf
                    import_hf(row["reference"],progress=progress)
                elif row["source"]=="couplets":
                    from couplet_importer import ingest as import_couplets
                    import_couplets(row["reference"],progress=progress)
                elif row["source"]=="lexical":
                    from lexical_enrich import run
                    run(row["reference"],progress=progress)
                elif row["source"]=="ai":
                    from ai_enrich import run
                    run(row["reference"],progress=progress)
                else: ingest(row["reference"],progress=progress)
                state="done"; error=""
            except Exception as e: state="failed"; error=str(e)[:2000]
            c.execute("UPDATE dataset_jobs SET state=?,error=? WHERE id=?",(state,error,jid))
            c.commit()
    return True
@router.post("/datasets/start")
def start(body:dict):
    if body.get("confirm_permission") is not True: raise HTTPException(400,"Confirm dataset and poetry reuse permission")
    source=body.get("source","github")
    if source not in ("github","huggingface","couplets","lexical","ai"): raise HTTPException(400,"Unknown dataset")
    with contextlib.closing(db()) as c:
        c.execute("BEGIN IMMEDIATE")
        states="('queued','running')" if source in ("ai","lexical") else "('queued','running','done')"
        row=c.execute("SELECT id,state FROM dataset_jobs WHERE source=? AND state IN "+states+" ORDER BY id DESC LIMIT 1",(source,)).fetchone()
        if row:
            c.commit(); return {"id":row["id"],"state":row["state"],"message":"Existing import retained"}
        cur=c.execute("INSERT INTO dataset_jobs(state,reference,source) VALUES('queued',?,?)",("Rekhta correspondence retained privately; classical dataset reuse confirmed by operator",source))
        c.commit()
        return {"id":cur.lastrowid,"state":"queued"}
@router.get("/datasets/jobs")
def jobs():
    with contextlib.closing(db()) as c:
        return [{"id":r["id"],"state":r["state"],"progress":json.loads(r["progress"]),"error":r["error"],"source":r["source"]} for r in c.execute("SELECT * FROM dataset_jobs ORDER BY id DESC LIMIT 20")]

@router.post("/datasets/all")
def all_sources(body:dict):
    if body.get("confirm_permission") is not True: raise HTTPException(400,"Confirm dataset rights and private research staging")
    # The existing worker processes these in insertion order. Repeat completed imports only if explicitly reset.
    jobs=[start({"confirm_permission":True,"source":source}) for source in ("github","huggingface","couplets","lexical")]
    return {"jobs":jobs,"message":"Dataset expansion and dictionary matching queued. AI enrichment remains separately opt-in."}
