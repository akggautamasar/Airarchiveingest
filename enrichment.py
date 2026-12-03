"""Offline multilingual and glossary enrichment. Never invent definitions."""
import argparse, contextlib, json, re, unicodedata
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit
from worker import connect

LANGS=("hindi","hinglish","urdu")
def normalize(value):
    return unicodedata.normalize("NFC",value).casefold().strip()
def canonical(url):
    u=urlsplit(url)
    if u.scheme!="https" or u.hostname not in ("rekhta.org","www.rekhta.org"): raise ValueError("Not Rekhta")
    return urlunsplit(("https","www.rekhta.org",u.path.rstrip("/"),"",""))
def tokens(lines):
    out=[]
    for i,verse in enumerate(lines):
        for j,line in enumerate(verse.splitlines()):
            # Keep Indic combining marks and joiners as part of words.
            start=None
            for k,ch in enumerate(line+" "):
                allowed=unicodedata.category(ch)[0] in ("L","M","N") or ch in "-'’\u200c\u200d"
                if allowed and start is None: start=k
                if not allowed and start is not None:
                    word=line[start:k]
                    if any(c.isalpha() for c in word):
                        out.append({"word":word,"verse":i,"line":j,"start":start,"end":k})
                    start=None
    return out
def merge(base,variants):
    result=dict(base)
    url=canonical(base["source_url"])
    original=base["couplets"]
    if not original: raise ValueError("No base verses")
    result["script_variants"]=dict(base.get("script_variants",{}))
    for item in [base,*variants]:
        if canonical(item["source_url"])!=url: raise ValueError("Different work URL")
        if item.get("rights") not in ("licensed","public-domain") or not item.get("rights_evidence"): raise ValueError("Missing variant rights")
        for lang in LANGS:
            if not item.get(lang): continue
            verses=item.get("script_variants",{}).get(lang,{}).get("couplets")
            if verses is None:
                if item[lang]!=item["text"]: raise ValueError("Variant has no verified verse alignment")
                verses=item["couplets"]
            if len(verses)!=len(original) or any(len(a.splitlines())!=len(b.splitlines()) for a,b in zip(original,verses)):
                raise ValueError("Verse structure mismatch; manual alignment required")
            previous=result["script_variants"].get(lang)
            if previous and previous["couplets"]!=verses: raise ValueError("Conflicting script text; manual review required")
            result[lang]="\n\n".join(verses)
            result["script_variants"][lang]={"title":item.get("title"),"poet":item.get("poet"),"source_url":item["source_url"],"couplets":verses,"tokens":tokens(verses)}
    evidence=list(dict.fromkeys([base["rights_evidence"],*[x["rights_evidence"] for x in variants]]))
    result["rights_evidence"]="; ".join(evidence)
    for item in variants:
        if item.get("english"):
            if not item.get("translator_credit"): raise ValueError("Missing translator credit")
            if result.get("english") and (result["english"]!=item["english"] or result.get("translator_credit")!=item["translator_credit"]): raise ValueError("Conflicting translation; manual review required")
            for field in ("english","translator_credit","couplet_translations"):
                if field in item: result[field]=item[field]
    refs=[]
    for item in [base,*variants]:
        for ref in item.get("word_references",[]):
            if ref not in refs: refs.append(ref)
    result["word_references"]=refs
    result["review_status"]="pending"
    result["alignment_status"]="structure-matched; human review required"
    return result

def attach(item,entries):
    """Attach contextual, rights-cleared definitions at exact verse/line/token offsets."""
    result=dict(item); meanings=list(item.get("meanings",[]))
    for entry in entries:
        if entry.get("rights_cleared") is not True or not str(entry.get("rights_reference","")).strip(): raise ValueError("Missing definition rights")
        if not entry.get("source_url") or not entry.get("credit"): raise ValueError("Definition source and credit required")
        source=urlsplit(entry["source_url"])
        if source.scheme!="https" or not source.hostname: raise ValueError("Invalid source URL")
        if not any(isinstance(entry.get(k),str) and entry[k].strip() for k in ("hindi","english","urdu")): raise ValueError("Missing definition")
        lang=entry["language"]; variant=item["script_variants"][lang]
        location={k:entry[k] for k in ("verse","line","start","end")}
        matches=[t for t in variant["tokens"] if all(t[k]==v for k,v in location.items()) and normalize(t["word"])==normalize(entry["word"])]
        if len(matches)!=1: raise ValueError("Word location mismatch")
        clean={k:v for k,v in entry.items() if k not in ("rights_reference","rights_cleared")}
        clean["review_status"]="pending"
        clean["rights_reference"]=entry["rights_reference"]
        if clean not in meanings: meanings.append(clean)
    result["meanings"]=meanings; result["review_status"]="pending"
    return result

def main():
    p=argparse.ArgumentParser()
    p.add_argument("base_id"); p.add_argument("--variants",nargs="*",default=[])
    p.add_argument("--glossary",help="Private JSON list of contextual definitions")
    p.add_argument("--save",action="store_true")
    a=p.parse_args()
    with contextlib.closing(connect()) as db:
        def read(id):
            row=db.execute("SELECT data FROM poetry WHERE id=?",(id,)).fetchone()
            if not row: raise ValueError("Unknown record "+id)
            return json.loads(row[0])
        base=read(a.base_id); result=merge(base,[read(id) for id in a.variants])
        if a.glossary: result=attach(result,json.loads(Path(a.glossary).read_text(encoding="utf-8")))
        if a.save:
            db.execute("UPDATE poetry SET data=? WHERE id=?",(json.dumps(result,ensure_ascii=False),a.base_id)); db.commit()
        print(json.dumps({"scripts":list(result["script_variants"]),"meanings":len(result.get("meanings",[])),"saved":a.save}))
if __name__=="__main__": main()
