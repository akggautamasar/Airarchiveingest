import json
from fastapi import FastAPI, Query, HTTPException
from worker import connect
app=FastAPI(title='AirArchives poetry API')
def public_data(raw):
    item=json.loads(raw)
    def redact(value):
        if isinstance(value,dict):
            return {k:redact(v) for k,v in value.items() if k not in ("rights_evidence","rights_reference","word_references","ai_draft","publication_hold","draft_glossary")}
        if isinstance(value,list): return [redact(v) for v in value]
        return value
    item["meanings"]=[m for m in item.get("meanings",[]) if isinstance(m,dict) and m.get("review_status","approved")=="approved"]
    return redact(item)
@app.get('/health')
def health():
    with connect() as db:
        return {'status':'ok','records':db.execute('SELECT COUNT(*) FROM poetry').fetchone()[0]}
@app.get('/poetry')
def poetry(q: str='',limit: int=Query(25,ge=1,le=100),offset: int=Query(0,ge=0)):
    term='%'+q+'%'
    with connect() as db:
        rows=db.execute("SELECT data FROM poetry WHERE (poet LIKE ? OR title LIKE ? OR data LIKE ?) AND json_extract(data,'$.review_status')='approved' AND json_extract(data,'$.publication_hold') IS NULL ORDER BY title,id LIMIT ? OFFSET ?",(term,term,term,limit,offset)).fetchall()
    return {'items':[public_data(r[0]) for r in rows],'limit':limit,'offset':offset}
@app.get('/poetry/{id}')
def detail(id:str):
    with connect() as db:
        row=db.execute("SELECT data FROM poetry WHERE id=? AND json_extract(data,'$.review_status')='approved'",(id,)).fetchone()
    if not row: raise HTTPException(404,'Not found')
    return public_data(row[0])
