# Architecture and data flow

```
sources (CSV/TXT) --ingest--> validated files (type from content, size/ext/encoding checks, SHA-256, duplicates dropped, injection scan, demo guard)
  --extract--> per-document results (CSV: parsers; TXT: rule extractor, optional LLM quotes) -- ALL kept; same-type documents are aggregated, never overwritten
  --normalize/merge--> candidate profile (status + provenance with row/column or line/quote; precedence; approximate/unresolved kept separately)
  --reconcile--> discrepancies (stable IDs) + follow-up questions + contradiction checks
  --schema validation--> stop on failure
  --human confirmation--> confirmed profile (resolutions logged with old/new value, user, time)
  --rules engine + KB--> rows with structured evidence (inputs, conditions, adoption basis, thresholds, unknowns, date derivation)
  --exports--> report.html / .xlsx / .ics / .pdf (+ results.json, canonical) --> verify_exports() proves they match results.json
  --audit--> hash-chained audit.jsonl
```
Rules decide. A language model (optional) can only (a) copy verbatim quotes for fields the rules missed, and (b) rephrase an explanation; both are validated.

Key files: `rof/pipeline.py` (flow), `rof/extract.py` (handlers + aggregate), `rof/merge.py` (profile), `rof/reconcile.py`, `rof/rules.py` (+ `facts.py`), `rof/kb_review.py` (KB governance),
`rof/calendar_dates.py`, `rof/export.py`, `rof/evaluate.py`, `rof/web.py` + `rof/service.py`, `rof/llm.py`, `rof/secure_store.py`.

## Assumptions and limits
* The KB is a developer-authored DRAFT; nothing is SME-approved. Adoption data is unverified and therefore "unknown".
* Text extraction is template-oriented. Unfamiliar phrasing yields null (never an invented value) or, with a model enabled, a quoted/approximate value for review.
* Metrics from the generator/regression sets are not accuracy claims (see `benchmarks/README.md`).
* Integrations (Jira/ServiceNow/Outlook/Teams) are mocked.

## Run it
```bash
pip install -r requirements.txt
python -m pytest -q tests
python -m rof run samples_bench001 --out runs/demo --accept-proposed --as-of 2026-11-20      # synthetic sample
python -m rof.web --port 8080                                                                  # web app
```
