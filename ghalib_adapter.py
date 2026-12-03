"""CC0 Kulliyat-e-Ghalib HTML adapter, based on its published Pollen templates."""
def extract_ghalib(c,url,soup):
    from crawler import Permanent
    from urllib.parse import urlsplit
    if urlsplit(url).hostname!="saadatm.github.io": raise Permanent("Adapter host mismatch")
    for node in soup.select(".fn-ref"): node.decompose()
    couplets=[]
    for stanza in soup.select("article.content .poetry.ghazal p.stanza"):
        lines=[x.get_text(" ",strip=True) for x in stanza.select("span.line")]
        lines=[x for x in lines if x]
        if len(lines)!=2: raise Permanent("Unexpected ghazal stanza layout")
        couplets.append("\n".join(lines))
    if not couplets: raise Permanent("No ghazal stanzas found")
    notes=[]
    for node in soup.select("article.content section.footnotes li"):
        notes.append(node.get_text(" ",strip=True))
    return {"poet":"Mirza Ghalib","title":couplets[0].split("\n")[0],"kind":"ghazal","source_url":url,"rights":"public-domain","rights_evidence":c["rights_evidence"],"source_license":"CC0-1.0","attribution":"Kulliyat-e-Ghalib, compiled by Javeria Masood; Urdu Mahfil; web edition saadatm/ghalib","review_status":"pending","text":"\n\n".join(couplets),"urdu":"\n\n".join(couplets),"couplets":couplets,"source_notes":notes,"meanings":[]}
