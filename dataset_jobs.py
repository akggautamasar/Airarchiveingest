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
                ingest(row["reference"],progress=progress)
                state="done"; error=""
            except Exception as e: state="failed"; error=str(e)[:2000]
            c.execute("UPDATE dataset_jobs SET state=?,error=? WHERE id=?",(state,error,jid))
            c.commit()
    return True
@router.post("/datasets/start")
def start(body:dict):
    if body.get("confirm_permission") is not True: raise HTTPException(400,"Confirm dataset and poetry reuse permission")
    with contextlib.closing(db()) as c:
        c.execute("BEGIN IMMEDIATE")
        row=c.execute("SELECT id,state FROM dataset_jobs WHERE state IN ('queued','running','done') ORDER BY id DESC LIMIT 1").fetchone()
        if row:
            c.commit(); return {"id":row["id"],"state":row["state"],"message":"Existing import retained"}
        cur=c.execute("INSERT INTO dataset_jobs(state,reference) VALUES('queued',?)",("Rekhta correspondence retained privately; classical dataset reuse confirmed by operator",))
        c.commit()
        return {"id":cur.lastrowid,"state":"queued"}
@router.get("/datasets/jobs")
def jobs():
    with contextlib.closing(db()) as c:
        return [{"id":r["id"],"state":r["state"],"progress":json.loads(r["progress"]),"error":r["error"],"source":SOURCE} for r in c.execute("SELECT * FROM dataset_jobs ORDER BY id DESC LIMIT 20")]
