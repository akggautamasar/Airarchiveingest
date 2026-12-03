"""Private local management service. Run one worker process only."""
import json, sqlite3, time, threading, contextlib, io, tempfile, csv, os, secrets
from pathlib import Path
from fastapi import FastAPI, HTTPException, Depends, Request
from fastapi.security import HTTPBasic, HTTPBasicCredentials
from fastapi.responses import HTMLResponse, Response
from worker import ROOT, connect, collect
app=FastAPI(title="AirArchives Manager")
security=HTTPBasic()
def auth(request: Request, c: HTTPBasicCredentials=Depends(security)):
    if request.method == "POST" and request.headers.get("X-AirArchives") != "1": raise HTTPException(403,"Missing action header")
    password=os.environ.get("AIRARCHIVES_ADMIN_PASSWORD","")
    if not password or not secrets.compare_digest(c.username.encode(),b"admin") or not secrets.compare_digest(c.password.encode(),password.encode()):
        raise HTTPException(401,"Unauthorized",headers={"WWW-Authenticate":"Basic"})
def db():
    c=sqlite3.connect(ROOT/"jobs.db",timeout=30)
    c.row_factory=sqlite3.Row
    c.execute("CREATE TABLE IF NOT EXISTS jobs(id INTEGER PRIMARY KEY, config TEXT, state TEXT, log TEXT DEFAULT '')")
    c.commit()
    return c
def run():
    with contextlib.closing(db()) as c:
        c.execute("UPDATE jobs SET state='queued' WHERE state='running'")
        c.commit()
        while True:
            row=c.execute("SELECT * FROM jobs WHERE state='queued' ORDER BY id LIMIT 1").fetchone()
            if not row:
                time.sleep(2); continue
            if not c.execute("UPDATE jobs SET state='running' WHERE id=? AND state='queued'",(row['id'],)).rowcount:
                c.commit(); continue
            c.commit()
            log=io.StringIO()
            state="failed"
            try:
                with tempfile.NamedTemporaryFile(mode="w",suffix=".json") as f:
                    f.write(row["config"]); f.flush()
                    with contextlib.closing(connect()) as p, contextlib.redirect_stdout(log):
                        collect(f.name,p)
                state="done" if "Processed:" in log.getvalue() else "failed"
            except Exception as e:
                log.write(str(e))
            c.execute("UPDATE jobs SET state=?,log=? WHERE id=? AND state='running'",(state,log.getvalue()[-4000:],row["id"]))
            c.commit()
@app.on_event("startup")
def start():
    threading.Thread(target=run,daemon=True).start()
@app.get("/jobs",dependencies=[Depends(auth)])
def jobs():
    with contextlib.closing(db()) as c:
        return [dict(r) for r in c.execute("SELECT id,state,log FROM jobs ORDER BY id DESC LIMIT 200")]
@app.post("/enqueue",dependencies=[Depends(auth)])
def enqueue():
    conf=json.loads((ROOT/"sources.json").read_text())
    pages=conf.get("pages",[])
    if not pages: raise HTTPException(400,"No authorized pages configured in sources.json")
    with contextlib.closing(db()) as c:
        for page in pages:
            item=json.dumps(dict(conf,pages=[page]),sort_keys=True)
            if not c.execute("SELECT 1 FROM jobs WHERE config=? AND state IN ('queued','running','paused','done')",(item,)).fetchone():
                c.execute("INSERT INTO jobs(config,state) VALUES(?,'queued')",(item,))
        c.commit()
    return {"ok":True}
@app.post("/jobs/{id}/{action}",dependencies=[Depends(auth)])
def control(id:int,action:str):
    transitions={"pause":("queued","paused"),"resume":("paused","queued"),"cancel":("queued","cancelled"),"retry":("failed","queued")}
    if action not in transitions: raise HTTPException(400,"Unknown action")
    old,new=transitions[action]
    with contextlib.closing(db()) as c:
        n=c.execute("UPDATE jobs SET state=? WHERE id=? AND state=?",(new,id,old)).rowcount
        c.commit()
    if not n: raise HTTPException(409,"Action unavailable for current state")
    return {"ok":True}
@app.get("/records",dependencies=[Depends(auth)])
def records(q:str=""):
    with contextlib.closing(connect()) as c:
        return [json.loads(r[0]) for r in c.execute("SELECT data FROM poetry WHERE poet LIKE ? OR title LIKE ? LIMIT 100",("%"+q+"%","%"+q+"%"))]
@app.get("/export",dependencies=[Depends(auth)])
def export():
    with contextlib.closing(connect()) as c:
        data="\n".join(r[0] for r in c.execute("SELECT data FROM poetry WHERE json_extract(data,'$.review_status')='approved'"))
    return Response(data,media_type="application/x-ndjson",headers={"Content-Disposition":"attachment; filename=poetry.jsonl"})
@app.get("/",response_class=HTMLResponse,dependencies=[Depends(auth)])
def home():
    return (ROOT/"manager.html").read_text()
