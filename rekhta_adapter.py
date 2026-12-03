"""Rekhta parser for authorized HTML copies. No networking or private API access."""
from pathlib import Path
import argparse, contextlib, json
from urllib.parse import urlsplit
from bs4 import BeautifulSoup
from worker import connect, save

def parse_html(html, url, language, evidence, include_translation=False):
    u=urlsplit(url)
    if u.scheme!="https" or u.hostname not in ("www.rekhta.org","rekhta.org") or u.username or u.password or u.port not in (None,443):
        raise ValueError("Expected a Rekhta source URL")
    if language not in ("hindi","urdu","hinglish"): raise ValueError("Specify the verified script of this HTML copy")
    if not evidence.strip(): raise ValueError("Written permission and field scope required")
    soup=BeautifulSoup(html,"html.parser")
    head=soup.select_one(".poemPageContentHeader")
    body=soup.select_one(".poemPageContentBody")
    if not head or not body: raise ValueError("Expected poem page layout not found")
    title=head.select_one("h1") or soup.select_one("h1")
    poet=head.select_one(".ghazalAuthor")
    if not title or not poet: raise ValueError("Missing poet or title")
    containers=body.select(".pMC")
    if len(containers)!=1:
        raise ValueError("Multiple or missing script containers; supply a single verified script container in the authorized HTML")
    def text(node): return node.get_text(" ",strip=True)
    couplets=[]; translations=[]
    for block in containers[0].select(".w"):
        lines=[text(x) for x in block.select(".c > p") if text(x)]
        if not lines: continue
        couplets.append("\n".join(lines))
        if include_translation:
            english=[text(x) for x in block.select(".t > p") if text(x)]
            translations.append("\n".join(english))
    if not couplets: raise ValueError("No verse blocks found")
    path=u.path.split("/")
    kind={"ghazals":"ghazal","nazms":"nazm","couplets":"shayari"}.get(path[1] if len(path)>1 else "", "poetry")
    poem="\n\n".join(couplets)
    result={"poet":text(poet),"title":text(title),"text":poem,language:poem,"kind":kind,"source_url":url,"rights":"licensed","rights_evidence":evidence,"review_status":"pending","couplets":couplets,"meanings":[],"source":"Rekhta"}
    if include_translation and any(translations):
        result["english"]="\n\n".join(translations)
        result["couplet_translations"]=[{"verse":v,"english":t or None} for v,t in zip(couplets,translations)]
    return result

def main():
    p=argparse.ArgumentParser(description="Import a locally supplied, authorized Rekhta HTML snapshot")
    p.add_argument("html")
    p.add_argument("--url",required=True)
    p.add_argument("--language",required=True,choices=["hindi","urdu","hinglish"])
    p.add_argument("--permission-file",required=True,help="Private file documenting access and reuse scope")
    p.add_argument("--include-translation",action="store_true",help="Use only if the permission explicitly covers translation rights")
    p.add_argument("--save",action="store_true",help="Otherwise output only a field-count preview")
    a=p.parse_args()
    item=parse_html(Path(a.html).read_bytes(),a.url,a.language,Path(a.permission_file).read_text(encoding="utf-8"),a.include_translation)
    if a.save:
        with contextlib.closing(connect()) as db: save(db,item)
    print(json.dumps({"couplets":len(item["couplets"]),"has_translation":bool(item.get("english")),"word_meanings":len(item["meanings"]),"saved":a.save}))
if __name__=="__main__": main()
