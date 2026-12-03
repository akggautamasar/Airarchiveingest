import argparse, json, sqlite3, hashlib, time
from pathlib import Path
from urllib.parse import urlsplit
from urllib.robotparser import RobotFileParser
import requests
from bs4 import BeautifulSoup

ROOT=Path(__file__).resolve().parent
DB=ROOT/'poetry.db'
UA='AirArchivesCollector/1.0'

def connect():
    db=sqlite3.connect(DB)
    db.execute('''CREATE TABLE IF NOT EXISTS poetry(id TEXT PRIMARY KEY, poet TEXT NOT NULL, title TEXT NOT NULL, kind TEXT NOT NULL, source_url TEXT NOT NULL, rights TEXT NOT NULL, data TEXT NOT NULL)''')
    return db

def save(db, item):
    for key in ('poet','title','kind','source_url','rights','text'):
        if not isinstance(item.get(key),str) or not item[key].strip():
            raise ValueError(f'Missing {key}')
    if item.get('rights') not in ('public-domain','licensed','original') or not item.get('rights_evidence'):
        raise ValueError('Rights status and evidence required')
    item.setdefault('hindi',None); item.setdefault('hinglish',None)
    item.setdefault('english',None); item.setdefault('meanings',[])
    item.setdefault('couplets',[])
    item.setdefault('review_status','pending')
    identity=' '.join(item['poet'].casefold().split())+'\n'+' '.join(item['text'].split())
    key=hashlib.sha256(identity.encode()).hexdigest()
    item['id']=key
    db.execute('INSERT OR IGNORE INTO poetry VALUES(?,?,?,?,?,?,?)',(key,item['poet'],item['title'],item['kind'],item['source_url'],item['rights'],json.dumps(item,ensure_ascii=False)))
    db.commit()

def collect(manifest, db):
    conf=json.loads(Path(manifest).read_text())
    session=requests.Session(); session.headers['User-Agent']=UA+' '+conf['contact']
    hosts=set(conf['allowed_hosts']); robots={}; last=0.0
    delay=max(3,float(conf.get('delay_seconds',5)))
    for page in conf['pages']:
        url=page['source_url']; parsed=urlsplit(url)
        if parsed.scheme!='https' or parsed.netloc not in hosts:
            print('Skipped unapproved host:',url); continue
        if page.get('rights') not in ('public-domain','licensed') or not page.get('rights_evidence'):
            print('Skipped missing rights:',url); continue
        try:
            origin=f'{parsed.scheme}://{parsed.netloc}'
            if origin not in robots:
                response=session.get(origin+'/robots.txt',timeout=20,allow_redirects=False)
                if response.status_code!=200:
                    print('Cannot verify robots policy:',origin); continue
                rp=RobotFileParser(); rp.parse(response.text.splitlines()); robots[origin]=rp
                last=time.monotonic()
            rp=robots[origin]
            if not rp.can_fetch(UA,url):
                print('Robots disallows:',url); continue
            wait=max(delay,rp.crawl_delay(UA) or 0)
            time.sleep(max(0,wait-(time.monotonic()-last)))
            response=session.get(url,timeout=30,allow_redirects=False); last=time.monotonic()
            if response.status_code in (401,403,429):
                print('Access denied or rate limited; stopping run:',response.status_code); return
            if response.status_code!=200:
                print('Skipped HTTP',response.status_code,url); continue
            soup=BeautifulSoup(response.text,'html.parser')
            item={k:v for k,v in page.items() if k!='selectors'}
            for field, selector in page['selectors'].items():
                if field not in ('text','hindi','hinglish','english','title'):
                    raise ValueError('Unsupported selector field')
                item[field]='\n'.join(el.get_text(' ',strip=True) for el in soup.select(selector))
            save(db,item); print('Processed:',url)
        except (requests.RequestException,ValueError) as exc:
            print('Skipped:',url,exc)

def main():
    p=argparse.ArgumentParser(); p.add_argument('mode',choices=['import','collect']); p.add_argument('file'); a=p.parse_args()
    with connect() as db:
        if a.mode=='collect': collect(a.file,db)
        else:
            for n,line in enumerate(Path(a.file).read_text().splitlines(),1):
                if not line.strip(): continue
                try: save(db,json.loads(line))
                except (ValueError,TypeError) as exc: print(f'Line {n} skipped: {exc}')
        print('Total unique records:',db.execute('SELECT COUNT(*) FROM poetry').fetchone()[0])
if __name__=='__main__': main()
