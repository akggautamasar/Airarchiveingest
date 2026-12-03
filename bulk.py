"""Authenticated bulk collection controls for the loopback manager."""
import contextlib, json, sqlite3, tempfile, fcntl, os
from pathlib import Path
from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse
from starlette.background import BackgroundTask
import crawler, exporter
from worker import ROOT, connect
router=APIRouter()

def db():
    c=sqlite3.connect(ROOT/"jobs.db",timeout=30)
    c.row_factory=sqlite3.Row
    c.execute("CREATE TABLE IF NOT EXISTS bulk_jobs(id INTEGER PRIMARY KEY, config TEXT NOT NULL, run_key TEXT NOT NULL UNIQUE, state TEXT NOT NULL, error TEXT DEFAULT '')")
    c.commit()
    return c

def recover():
    with contextlib.closing(db()) as c:
        c.execute("UPDATE bulk_jobs SET state='paused' WHERE state IN ('running','pausing')")
        c.execute("UPDATE bulk_jobs SET state='cancelled' WHERE state='cancelling'")
        c.commit()

def tick():
    """Process at most one bulk job; called by the manager's single worker."""
    with contextlib.closing(db()) as c:
        row=c.execute("SELECT * FROM bulk_jobs WHERE state='queued' ORDER BY id LIMIT 1").fetchone()
        if not row: return False
        jid=row["id"]
        conf=json.loads(row["config"])
        if conf.get("host")=="www.rekhta.org" and c.execute("SELECT 1 FROM bulk_jobs WHERE state='blocked' AND json_extract(config,'$.host')='www.rekhta.org' LIMIT 1").fetchone():
            c.execute("UPDATE bulk_jobs SET state='paused',error='Another Rekhta job was blocked; review source access before resuming' WHERE id=?",(jid,)); c.commit(); return True
        with open(ROOT/"crawl.lock","a") as lock:
            try: fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
            except BlockingIOError: return False
            if not c.execute("UPDATE bulk_jobs SET state='running',error='' WHERE id=? AND state='queued'",(jid,)).rowcount:
                c.commit(); return True
            c.commit()
            conf=json.loads(row["config"]); state="done"; error=""
            def should_stop():
                return c.execute("SELECT state FROM bulk_jobs WHERE id=?",(jid,)).fetchone()[0]!="running"
            try:
                with contextlib.closing(crawler.queue()) as q, contextlib.closing(connect()) as p:
                    fetch=crawler.Fetcher(conf)
                    try: crawler.crawl(conf,q,p,fetch,should_stop=should_stop)
                    finally: fetch.session.close()
                    if q.execute("SELECT 1 FROM urls WHERE run=? AND state='failed' LIMIT 1",(row["run_key"],)).fetchone(): state="partial"
            except crawler.Blocked as e:
                state="blocked"; error=str(e)
                if conf.get("host")=="www.rekhta.org":
                    c.execute("UPDATE bulk_jobs SET state='paused',error='Rekhta access blocked; collection suspended' WHERE state='queued' AND json_extract(config,'$.host')='www.rekhta.org'")
            except Exception as e:
                state="failed"; error=str(e)
            c.execute("UPDATE bulk_jobs SET state=CASE WHEN ?='blocked' THEN 'blocked' WHEN state='pausing' THEN 'paused' WHEN state='cancelling' THEN 'cancelled' ELSE ? END,error=? WHERE id=?",(state,state,error[:2000],jid))
            c.commit()
            return True

@router.get("/bulk/template")
def template(ghalib:bool=False):
    return json.loads((ROOT/("ghalib.example.json" if ghalib else "crawl.example.json")).read_text())

@router.post("/bulk/jobs")
def create(conf:dict):
    try:
        if len(json.dumps(conf))>200000: raise ValueError("Manifest too large")
        with tempfile.NamedTemporaryFile(mode="w",encoding="utf-8",suffix=".json") as f:
            json.dump(conf,f); f.flush(); conf=crawler.config(f.name)
    except Exception as e: raise HTTPException(400,str(e))
    run=crawler.key(conf)
    with contextlib.closing(db()) as c:
        # Saving configuration does not initiate collection.
        c.execute("INSERT OR IGNORE INTO bulk_jobs(config,run_key,state) VALUES(?,?,'paused')",(json.dumps(conf,ensure_ascii=False),run))
        c.commit()
        jid=c.execute("SELECT id FROM bulk_jobs WHERE run_key=?",(run,)).fetchone()[0]
    return {"id":jid,"message":"Saved. Press Start when authorized and ready."}

@router.get("/bulk/jobs")
def jobs():
    out=[]
    with contextlib.closing(db()) as c, contextlib.closing(crawler.queue()) as q:
        for r in c.execute("SELECT * FROM bulk_jobs ORDER BY id DESC LIMIT 100"):
            conf=json.loads(r["config"])
            counts=dict(q.execute("SELECT state,count(*) FROM urls WHERE run=? GROUP BY state",(r["run_key"],)).fetchall())
            errors=[dict(x) for x in q.execute("SELECT url,error FROM urls WHERE run=? AND state='failed' LIMIT 10",(r["run_key"],))]
            out.append({"id":r["id"],"name":conf["name"],"host":conf["host"],"state":r["state"],"error":r["error"],"counts":counts,"errors":errors,"max_urls":conf["max_urls"]})
    return out

@router.post("/bulk/jobs/{jid}/{action}")
def action(jid:int,action:str):
    with contextlib.closing(db()) as c:
        row=c.execute("SELECT * FROM bulk_jobs WHERE id=?",(jid,)).fetchone()
        if not row: raise HTTPException(404,"Job not found")
        old=row["state"]
        transitions={"start":{"paused":"queued"},"pause":{"queued":"paused","running":"pausing"},"cancel":{"queued":"cancelled","paused":"cancelled","running":"cancelling"},"retry":{"failed":"queued","partial":"queued"}}
        new=transitions.get(action,{}).get(old)
        if not new: raise HTTPException(409,"Action not available for "+old)
        if action=="retry":
            # Use the same process lock as the CLI crawler.
            with open(ROOT/"crawl.lock","a") as lock:
                try: fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
                except BlockingIOError: raise HTTPException(409,"Another crawl is active")
                with contextlib.closing(crawler.queue()) as q:
                    q.execute("UPDATE urls SET state='pending',attempts=0 WHERE run=? AND state='failed'",(row["run_key"],)); q.commit()
        n=c.execute("UPDATE bulk_jobs SET state=? WHERE id=? AND state=?",(new,jid,old)).rowcount
        c.commit()
        if not n: raise HTTPException(409,"Job changed; refresh")
    return {"state":new}

@router.get("/download")
def download(include_pending:bool=False):
    folder=tempfile.TemporaryDirectory(prefix="airarchives-export-")
    file=Path(folder.name)/"poetry.zip"
    try: exporter.export(file,include_pending)
    except Exception:
        folder.cleanup(); raise
    return FileResponse(file,media_type="application/zip",filename="poetry-review.zip" if include_pending else "poetry-approved.zip",background=BackgroundTask(folder.cleanup),headers={"Cache-Control":"no-store"})

@router.post("/bulk/rekhta/start")
def rekhta_start(body:dict):
    from rekhta_auto import build
    try:
        conf=build(body.get("permission_reference"),body.get("confirm_permission"),body.get("limit",25),body.get("poet","mirza-ghalib"))
    except (ValueError,TypeError) as e: raise HTTPException(400,str(e))
    result=create(conf)
    jid=result["id"]
    with contextlib.closing(db()) as c:
        row=c.execute("SELECT state FROM bulk_jobs WHERE id=?",(jid,)).fetchone()
    if row["state"]=="paused": action(jid,"start")
    return {"id":jid,"message":"Collection job ready; existing completed jobs are not fetched again."}

@router.post("/bulk/rekhta/all")
def rekhta_all(body:dict):
    from rekhta_auto import build, POETS
    try:
        configs=[build(body.get("permission_reference"),body.get("confirm_permission"),body.get("limit",5),poet) for poet in POETS]
        with tempfile.NamedTemporaryFile(mode="w+",encoding="utf-8",suffix=".json") as f:
            for i,conf in enumerate(configs):
                f.seek(0); f.truncate(); json.dump(conf,f); f.flush()
                configs[i]=crawler.config(f.name)
    except (ValueError,TypeError,KeyError) as e: raise HTTPException(400,str(e))
    out=[]
    with contextlib.closing(db()) as c:
        c.execute("BEGIN IMMEDIATE")
        if c.execute("SELECT 1 FROM bulk_jobs WHERE state='blocked' AND json_extract(config,'$.host')='www.rekhta.org' LIMIT 1").fetchone():
            c.rollback(); raise HTTPException(409,"A Rekhta job was blocked. Review source access before starting more jobs.")
        for conf in configs:
            run=crawler.key(conf)
            c.execute("INSERT OR IGNORE INTO bulk_jobs(config,run_key,state) VALUES(?,?,'queued')",(json.dumps(conf,ensure_ascii=False),run))
            c.execute("UPDATE bulk_jobs SET state='queued',error='' WHERE run_key=? AND state='paused'",(run,))
            row=c.execute("SELECT id,state FROM bulk_jobs WHERE run_key=?",(run,)).fetchone()
            out.append({"id":row["id"],"state":row["state"],"name":conf["name"]})
        c.commit()
    return {"message":"All classical poet jobs prepared; one worker runs them sequentially.", "jobs":out}
