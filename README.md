# AirArchives ingestion starter

This is a source-agnostic collector, licensed JSONL importer and read-only API. No Rekhta selectors, crawl targets or data are bundled. Only add sources with documented permission for automated retrieval and republication, or verified reusable public-domain material from a source that allows automated access. Check the text, translation and annotation rights independently. Do not treat robots.txt as a copyright licence.

## Install
```
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
cp sources.example.json sources.json
```

For approved pages, edit sources.json: add the exact HTTPS hostname in allowed_hosts and a page record in pages, with poet, title, kind, source_url, rights (public-domain or licensed), rights_evidence (documented permission/provenance), and selectors (mapping fields text, hindi, hinglish, english, title to CSS selectors specific to that approved source). Selectors are intentionally not preconfigured. The collector processes only listed pages, checks robots.txt, delays requests and stops on access-denied/rate-limit responses. It does not recursively discover pages or extract JS-only meanings.
```
.venv/bin/python worker.py collect sources.json
```

Alternatively, import an authorized UTF-8 JSONL export (one object per line). Required keys: poet, title, kind, source_url, rights, rights_evidence, text. Optional: hindi, hinglish, english, meanings (array of word records), couplets, review_status. Default review_status is pending. Only set approved after verifying the content and its rights. Duplicate author+text records are skipped; corrections or enrichments need a later update workflow.
```
.venv/bin/python worker.py import licensed-poetry.jsonl
.venv/bin/uvicorn api:app --host 127.0.0.1 --port 18110
curl http://127.0.0.1:18110/health
curl 'http://127.0.0.1:18110/poetry?limit=10'
```

## Deployment
Run on Oracle Ubuntu in /opt/airarchives-ingest. Use the included systemd unit, adjusting User and paths as needed; reverse-proxy only the read API through HTTPS (add rate limiting, CORS if needed and a real domain before frontend integration). Keep DB and permissions documentation private. No source is enabled by default. No live site scraping or Oracle deployment has been performed. Automatic word annotations, a review UI, pagination discovery, recurring collection, and frontend integration are future components.
