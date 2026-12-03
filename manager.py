"""Private local management service. Run one worker process only."""
import json, sqlite3, time, threading, contextlib, io, tempfile, csv, os, secrets
from pathlib import Path
from fastapi import FastAPI, HTTPException, Depends, Request
from fastapi.security import HTTPBasic, HTTPBasicCredentials
from fastapi.responses import HTMLResponse, Response
from worker import ROOT, connect, collect
import bulk
import dataset_jobs
app=FastAPI(title="AirArchives Manager")
security=HTTPBasic()
def auth(request: Request, c: HTTPBasicCredentials=Depends(security)):
    if request.method == "POST" and request.headers.get("X-AirArchives") != "1": raise HTTPException(403,"Missing action header")
    password=os.environ.get("AIRARCHIVES_ADMIN_PASSWORD","")
    if not password or not secrets.compare_digest(c.username.encode(),b"admin") or not secrets.compare_digest(c.password.encode(),password.encode()):
        raise HTTPException(401,"Unauthorized",headers={"WWW-Authenticate":"Basic"})
app.include_router(bulk.router,dependencies=[Depends(auth)])
app.include_router(dataset_jobs.router,dependencies=[Depends(auth)])
def db():
    c=sqlite3.connect(ROOT/"jobs.db",timeout=30)
    c.row_factory=sqlite3.Row
    c.execute("CREATE TABLE IF NOT EXISTS jobs(id INTEGER PRIMARY KEY, config TEXT, state TEXT, log TEXT DEFAULT '')")
    c.commit()
    return c
def run():
    bulk.recover()
    dataset_jobs.recover()
    with contextlib.closing(db()) as c:
        c.execute("UPDATE jobs SET state='queued' WHERE state='running'")
        c.commit()
        while True:
            if dataset_jobs.tick(): continue
            if bulk.tick(): continue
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
                    import fcntl
                    with open(ROOT/"crawl.lock","a") as lock:
                        try: fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
                        except BlockingIOError: raise RuntimeError("Another bulk crawl is active; retry later")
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
        import hashlib
        items=[json.loads(r[0]) for r in c.execute("SELECT data FROM poetry WHERE poet LIKE ? OR title LIKE ? LIMIT 100",("%"+q+"%","%"+q+"%"))]
        for item in items:
            if item.get("ai_draft"):
                item["draft_sha256"]=hashlib.sha256(json.dumps(item["ai_draft"],sort_keys=True,ensure_ascii=False).encode()).hexdigest()
        return items
@app.get("/export",dependencies=[Depends(auth)])
def export():
    with contextlib.closing(connect()) as c:
        from api import public_data
        data="\n".join(json.dumps(public_data(r[0]),ensure_ascii=False) for r in c.execute("SELECT data FROM poetry WHERE json_extract(data,'$.review_status')='approved' AND json_extract(data,'$.publication_hold') IS NULL"))
    return Response(data,media_type="application/x-ndjson",headers={"Content-Disposition":"attachment; filename=poetry.jsonl"})
@app.get("/",response_class=HTMLResponse,dependencies=[Depends(auth)])
def home():
    return (ROOT/"manager.html").read_text()

@app.get("/sources",dependencies=[Depends(auth)])
def sources():
    return json.loads((ROOT/"sources.json").read_text())

@app.post("/sources",dependencies=[Depends(auth)])
def update_sources(conf:dict):
    from urllib.parse import urlsplit
    from bs4 import BeautifulSoup
    import math
    try:
        contact=conf["contact"]
        if not isinstance(contact,str) or "@" not in contact or "\n" in contact or "\r" in contact: raise ValueError("Provide a contact email")
        delay=float(conf.get("delay_seconds",5))
        if not math.isfinite(delay) or delay<5 or delay>3600: raise ValueError("Delay must be 5–3600 seconds")
        hosts=conf["allowed_hosts"]
        pages=conf["pages"]
        if not isinstance(hosts,list) or not isinstance(pages,list) or len(pages)>5000: raise ValueError("Invalid source list")
        for p in pages:
            u=urlsplit(p["source_url"])
            if u.scheme!="https" or u.netloc not in hosts or u.username or u.password or u.port not in (None,443): raise ValueError("Use an allowed HTTPS host")
            for key in ("poet","title","kind","rights_evidence"):
                if not isinstance(p[key],str) or not p[key].strip(): raise ValueError("Missing "+key)
            if p["rights"] not in ("licensed","public-domain"): raise ValueError("Document reuse and automated access permission")
            selectors=p["selectors"]
            if not isinstance(selectors,dict) or not selectors.get("text"): raise ValueError("Text CSS selector required")
            for k,v in selectors.items():
                if k not in ("text","title","hindi","hinglish","english"): raise ValueError("Unsupported selector")
                BeautifulSoup("", "html.parser").select(v)
            p["review_status"]="pending"
        conf["delay_seconds"]=delay
    except Exception as e:
        raise HTTPException(400,str(e))
    with tempfile.NamedTemporaryFile(mode="w",dir=ROOT,delete=False) as f:
        json.dump(conf,f,ensure_ascii=False,indent=2)
        name=f.name
    os.replace(name,ROOT/"sources.json")
    return {"saved":len(pages)}

@app.get("/stats",dependencies=[Depends(auth)])
def stats():
    with contextlib.closing(db()) as c, contextlib.closing(connect()) as p:
        return {"jobs":dict(c.execute("SELECT state,count(*) FROM jobs GROUP BY state").fetchall()),"records":p.execute("SELECT count(*) FROM poetry").fetchone()[0],"approved":p.execute("SELECT count(*) FROM poetry WHERE json_extract(data,'$.review_status')='approved'").fetchone()[0]}

@app.post("/records/{id}/review",dependencies=[Depends(auth)])
def review(id:str, decision:dict):
    state=decision.get("state")
    if state not in ("approved","pending","rejected"): raise HTTPException(400,"Invalid review state")
    if state=="approved" and decision.get("confirm_review") is not True: raise HTTPException(400,"Confirm text alignment, glossary, credits and rights review")
    with contextlib.closing(connect()) as c:
        row=c.execute("SELECT data FROM poetry WHERE id=?",(id,)).fetchone()
        if not row: raise HTTPException(404,"Record not found")
        item=json.loads(row[0])
        if state=="approved" and item.get("publication_hold"): raise HTTPException(409,item["publication_hold"])
        item["review_status"]=state
        if state=="approved":
            if item.get("alignment_status"): item["alignment_status"]="reviewed"
            for entry in item.get("meanings",[]):
                if isinstance(entry,dict) and entry.get("review_status")=="pending": entry["review_status"]="approved"
        c.execute("UPDATE poetry SET data=? WHERE id=?",(json.dumps(item,ensure_ascii=False),id))
        c.commit()
    return {"ok":True}

@app.post("/records/{id}/enrich",dependencies=[Depends(auth)])
def enrich(id:str, body:dict):
    from enrichment import merge, attach
    ids=body.get("variant_ids",[])
    glossary=body.get("glossary",[])
    if not isinstance(ids,list) or len(ids)>10 or not isinstance(glossary,list) or len(glossary)>5000:
        raise HTTPException(400,"Invalid enrichment batch")
    try:
        with contextlib.closing(connect()) as c:
            c.execute("BEGIN IMMEDIATE")
            def read(key):
                row=c.execute("SELECT data FROM poetry WHERE id=?",(key,)).fetchone()
                if not row: raise ValueError("Unknown record "+str(key))
                return json.loads(row[0])
            item=merge(read(id),[read(key) for key in ids])
            if glossary: item=attach(item,glossary)
            if body.get("save") is True:
                c.execute("UPDATE poetry SET data=? WHERE id=?",(json.dumps(item,ensure_ascii=False),id))
                c.commit()
            else: c.rollback()
        return item
    except (ValueError,KeyError,TypeError) as e:
        raise HTTPException(400,str(e))

@app.post("/records/{id}/approve-ai",dependencies=[Depends(auth)])
def approve_ai(id:str,body:dict):
    import hashlib
    if body.get("confirm_review") is not True: raise HTTPException(400,"Review generated text and every meaning first")
    with contextlib.closing(connect()) as c:
        c.execute("BEGIN IMMEDIATE")
        row=c.execute("SELECT data FROM poetry WHERE id=?",(id,)).fetchone()
        if not row: raise HTTPException(404,"Record not found")
        item=json.loads(row[0]);draft=item.get("ai_draft")
        if item.get("publication_hold") or item.get("review_status")=="rejected": raise HTTPException(409,"Record cannot be published")
        if not draft or draft.get("source_sha256")!=hashlib.sha256((item.get(draft["source_language"]) or "").encode()).hexdigest(): raise HTTPException(409,"Draft missing or source changed")
        if body.get("draft_sha256")!=hashlib.sha256(json.dumps(draft,sort_keys=True,ensure_ascii=False).encode()).hexdigest(): raise HTTPException(409,"Draft version changed; refresh")
        item["approved_annotations"]=dict(draft,status="reviewed")
        item.pop("ai_draft",None)
        # Source text and review state stay unchanged; approve the work separately.
        c.execute("UPDATE poetry SET data=? WHERE id=?",(json.dumps(item,ensure_ascii=False),id));c.commit()
    return {"ok":True}
