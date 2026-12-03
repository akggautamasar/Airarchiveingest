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

## Bulk scraper v3 (separate from the single-page manager)

`crawler.py` discovers links starting from approved index/poetry URLs, persists a bounded queue in crawl.db, and extracts text, script variants, translations, explanations, couplets and glossary rows when the source provides those fields in HTML. It never generates missing translations or meanings. The example selectors are placeholders, not a working adapter for any real website. Configure the exact host, path patterns, CSS selectors and written access/reuse evidence before using it. Limit the run to material covered by that permission. No live targets are enabled.

After updating, execute the offline tests first (no website requests):
```
.venv/bin/python -m unittest -v test_crawler
```

Prepare a local manifest, for example crawls/poetry.json, based on crawl.example.json. Keep it private. Start with a small max_urls (e.g. 10). The validate command makes no network requests.
```
mkdir -p crawls exports
cp -n crawl.example.json crawls/poetry.json
# Edit and validate the approved-source manifest before starting:
.venv/bin/python crawler.py validate crawls/poetry.json
```

Only when ready to collect, install the systemd template and manually start the named crawl:
```
sudo cp airarchives-crawl@.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl start airarchives-crawl@poetry
sudo journalctl -u airarchives-crawl@poetry -f
```

Stop with systemctl stop airarchives-crawl@poetry; start again with the same unchanged manifest to resume. A changed manifest produces a new queue identity. A stop may interrupt the current page; it will be retried on restart. Duplicates are suppressed in the poetry database. Do not run the legacy single-page collector or queue concurrently with the bulk scraper. The bulk queue is not yet exposed through the management dashboard.

```
.venv/bin/python crawler.py status crawls/poetry.json
.venv/bin/python crawler.py retry crawls/poetry.json
```

HTTP 401/403/429 blocks the run; inspect logs, respect Retry-After and contact the source as necessary. Do not use --unblock until the access issue is legitimately resolved. The crawler uses a single process, no redirects, robots.txt checks and at least five seconds between requests. Failed network requests are retried up to three times. The configured URL/depth cap may truncate discovery; review coverage before claiming completeness.

Export a private snapshot after collection. Pending records must be reviewed before publication; default export includes approved records only:
```
.venv/bin/python exporter.py exports/poetry-approved.zip
.venv/bin/python exporter.py exports/poetry-review.zip --include-pending
```

ZIP contains UTF-8 JSONL, CSV and a manifest with record counts and checksums. Do not publish private rights evidence or pending records. Use the existing review API to approve verified records; the public API excludes pending/rejected items. The exporter refuses to overwrite an existing output path. No bulk scraping was performed as part of this upgrade.

## V4 — dashboard-driven bulk scraper

The private manager now supports saving a bulk manifest without starting it, explicit Start, Pause, Resume (Start on a paused job), Cancel, retry of failed URLs, per-job counters, review controls and authenticated ZIP downloads. Stop requests are cooperative between pages: the current request may finish first. A running job becomes paused after a manager restart. A source block requires investigation; there is deliberately no browser unblock button. The CLI and manager bulk runner share a lock. The dashboard is intended only for an authenticated loopback connection via SSH, never public exposure.

The optional `ghalib.example.json` adapter targets the main ghazal collection of [Kulliyat-e-Ghalib](https://saadatm.github.io/ghalib/), whose [source repository](https://github.com/saadatm/ghalib) declares CC0 for the book text. It uses the published Pollen template classes to extract stanzas, remove footnote reference markers, preserve editorial notes and retain attribution. It handles percent-encoded Urdu paths. The manifest is disabled by default; replace the contact and confirm applicable automated-access terms before saving it. No live crawl or corpus download is included. This is not a Rekhta adapter and does not supply Hindi, Roman Urdu, English translations or word definitions where the source lacks them.

When ready to deploy (no live crawl needed):
```
cd /opt/airarchives-ingest
git pull --ff-only origin main
.venv/bin/python -m compileall -q crawler.py bulk.py manager.py exporter.py ghalib_adapter.py
.venv/bin/python -m unittest -v test_crawler
sudo systemctl restart airarchives-manager
```

Open the existing SSH-tunnel dashboard. Load the generic or Ghalib template; only after configuration and review of source rights, save a job and explicitly Start. Once collection and review are complete, use Download approved ZIP; the private review ZIP also includes pending records. Downloads retain source attribution and rights evidence and are private by design. Keep rights documents out of public frontend builds.

Limitations: HTML-only live extraction, no automated browser or translation generation, no Rekhta-specific integration, no claim of complete corpus coverage, and no live source validation or runtime test execution in the development session. The URL count is a cap, not an estimate of the source size.

## Rekhta authorized import adapter

Rekhta's terms (https://www.rekhta.org/cms/disclaimer) restrict downloading and reuse; obtain written permission, including separate translation/annotation rights, or request a licensed JSONL export via contact@rekhta.org. The offline HTML adapter is based on inspection of one publicly accessible ghazal page. It never requests Rekhta pages, logs in, or retrieves glossary endpoints. Use only HTML supplied or collected under the granted permission. Script must be verified by the operator; if multiple .pMC script blocks exist, provide --container-index explicitly. No dictionary definitions or interpretation are inferred from word IDs. Live crawling and multi-script merging are not implemented.

```
.venv/bin/python -m unittest -v test_rekhta_adapter
.venv/bin/python rekhta_adapter.py authorized.html --url 'https://www.rekhta.org/ghazals/authorized-example' --language hinglish --permission-file /path/to/private-permission.txt
```
This previews counts only; add --save to import a pending review record, and --include-translation only if translation rights are included. No Rekhta corpus or raw page HTML is committed.

## Rekhta pilot batches (supersedes the offline-only limitation above)

If a genuine authorized representative grants the project written permission, retain the original correspondence privately. This code does not verify the sender or override third-party rights. Begin with individually cleared poems. The manifest generator takes a private JSON list of records with fields url, language (hindi/hinglish/urdu), rights_cleared (true after review), rights_reference, optional container_index. For English add include_translation, translation_rights_cleared, and translator_credit. Do not guess author credits. Use a permission reference rather than embedding private emails. Keep entries in crawls/ (ignored by Git).

```
.venv/bin/python -m unittest -v test_crawler test_rekhta_adapter
.venv/bin/python rekhta_manifest.py crawls/rekhta-entries.json crawls/rekhta-pilot.json --contact your-email@example.org --permission-reference PRIVATE-REFERENCE --confirm-permission
.venv/bin/python crawler.py validate crawls/rekhta-pilot.json
```

The manifest can be pasted into the bulk dashboard and saved; collection starts only when Start is pressed. It is limited to the exact reviewed URLs (no recursive Rekhta discovery), a single worker and a minimum 15-second delay; robots policy may require slower access. It stops on blocks and rate limits. Begin with 1–5 works. No live pilot run was performed in development. The HTML parser may require additional layout adjustments and language/container verification after the pilot. Dictionary extraction, merging separate script versions, and unrestricted catalog discovery are not implemented. Recommended third-party technical reference: https://www.shakeeb.in/2020/12/rekhta-content-scraper-by-shakeeb-ahmad.html and https://github.com/ShakesVision/scraperForLitUrdu . No third-party scraper code was copied.

## V6 — multilingual and contextual glossary enrichment

The Rekhta adapter retains word-associated source IDs as unresolved references; they are not definitions. It also retains each verified script's original verse layout. Use the private dashboard's Multilingual and glossary editor to combine records with the same canonical poem path and matching verse/line counts. This is structural alignment only: inspect the preview for correct verse order and text. The original base record ID and text remain unchanged; other variant records remain in the database and should not be separately approved if redundant.

Contextual glossary entries require language, word, verse, line, start, end (zero-based Unicode code point offsets), at least one of hindi/english/urdu, source_url, credit, rights_cleared and rights_reference. The editor verifies the word at that location. It does not fetch glossary definitions automatically. A source word ID cannot substitute for a definition. Import only authorized definitions or original reviewed explanations. The public API excludes private rights references and unapproved definitions. Approval requires explicit confirmation of alignment, meanings, credits and rights. Private ZIP exports include review evidence; do not publish them directly.

Offline tests and deployment, when ready:
```
cd /opt/airarchives-ingest
git pull --ff-only origin main
.venv/bin/python -m unittest -v test_crawler test_rekhta_adapter test_enrichment
sudo systemctl restart airarchives-poetry airarchives-manager
```
No live collection, dictionary API calls or automated translation generation are performed by this upgrade. Runtime tests have not yet been executed.

## V7 — one-click Rekhta collection

The private dashboard now includes Automatic Rekhta collection. Confirm the genuine permission, select a batch size and click Start. No contact email is required for this preset; its HTTP User-Agent is AirArchivesCollector/1.0. Generic source configuration is unchanged. No manual URL or manifest editing is needed. The preset starts at https://www.rekhta.org/poets/mirza-ghalib/ghazals and discovers original Ghalib ghazal links present in that page's HTML, strips sorting query parameters, verifies the author link, and detects scripts by Unicode character distributions. Compatible script containers are merged for review. Poems already stored at the exact canonical URL are not fetched again. Collection remains limited to links visible in the listing HTML; dynamic pagination is not implemented. No automatic dictionary definitions, contemporary works, or uncredited modern translations are collected. Records stay pending until reviewed. The job cap includes the catalogue request. A larger run may find fewer links than requested. The same configuration reuses its job; no automatic retries of blocked jobs.

Update and test before starting:
```
git pull --ff-only origin main
.venv/bin/python -m unittest -v test_crawler test_rekhta_adapter test_enrichment test_rekhta_auto
sudo systemctl restart airarchives-manager
```
No live collection or Oracle deployment was performed by the code author; offline tests are committed, not yet executed.


## Dataset ingestion — amir9ume multilingual corpus

One click in the private manager under Dataset importer downloads the GitHub archive, groups files by author and original Rekhta ghazal slug, validates the script, imports classical poets only and preserves exact text variants, dataset file paths, attribution and archive hash. Roman Urdu is not English translation. The original parser's filename convention is used for the Rekhta source link; links and alignment require review. Existing URLs and exact author/text duplicates are skipped; no existing records are overwritten. All imported records are pending. A restarted manager retries an interrupted import; repeated starts after success retain the existing job. The download is bounded and ZIP entries are read without extraction. Contemporary poetry is excluded from automatic ingestion.

```
cd /opt/airarchives-ingest
git pull --ff-only origin main
.venv/bin/python -m unittest -v test_dataset_importer
sudo systemctl restart airarchives-manager
```

Open the SSH-tunnel dashboard, confirm applicable reuse permissions, then click Import multilingual dataset. Progress appears in that section; download the private review ZIP after completion. CLI alternative (do not run concurrently with the manager's collection jobs):
```
.venv/bin/python dataset_importer.py --permission-reference 'PRIVATE-REFERENCE' --confirm-permission
```
The optional --archive flag accepts a previously downloaded ZIP. No other datasets are enabled yet. No automatic meanings, translations, or verse alignment are invented. No live import or runtime test was performed during development.


## All-source expansion and enrichment

Run the normal update and offline tests:
```
cd /opt/airarchives-ingest
git pull --ff-only origin main
.venv/bin/python -m unittest -v test_dataset_importer test_hf_importer test_expansion
sudo systemctl restart airarchives-manager airarchives-poetry
```
The authenticated dashboard now offers **Run all dataset imports and dictionary matching**. Existing successful GitHub and HF jobs are retained, and the Fizza-Rubab classical couplet import and lexical candidate matching are queued. The research CSV is UTF-16/tab-separated, with Urdu labels. It has no explicit licence file; its records have a publication hold until compilation rights and exact original source links are cleared. They are private staging only, not verified full ghazals. No contemporary poems are automatically imported. The original source is reported by the dataset, not independently matched to each row.

The lexical job uses existing AirxArchives dictionary seed, earlier editorial gloss candidates and Kaikki/Wiktionary derivative, with source attribution and CC BY-SA 4.0 metadata where applicable. Lexical matches are candidates, not contextual definitions. Draft dictionary and AI fields are excluded from approved exports and public API. The seven classical poet presets can be started individually; the crawler remains single-worker, rate-limited, robots-aware and bounded. Index markup and script alignment require live validation.

The optional model job uses only an installed local Ollama server at 127.0.0.1:11434. Set AIR_POETRY_MODEL to an actual installed model name in /etc/airarchives-manager.env (do not overwrite existing credentials), restart the manager, then select Generate translation and word-meaning drafts. It sends one poem at a time, validates line/token IDs, skips completed annotations and holds, and saves original AI-assisted drafts without changing source text. Review each annotation before using the dedicated promotion button; approving a poem alone does not approve its AI annotations. Check model resources and literary accuracy before a full run. No model installation or live execution is performed by this repository.

Public release: review records, download approved ZIP, then use AirxArchives scripts/import_ingested_release.py and build_site.py. Do not upload private review archives to the public repository. All new code is committed; runtime tests and actual Oracle jobs are not yet executed in this development session.
