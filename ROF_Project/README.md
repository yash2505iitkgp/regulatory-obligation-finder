# Regulatory Obligation Finder (SRS v0.2) - working prototype

Rules decide; **a language model is optional** and never decides applicability, dates or citations.
**Sponsor constraint: no LLM/SLM above 1 billion parameters.** This is enforced in code (`rof/llm.py`, `rof/config/llm.json`): only approved models with a
verified count of at most 1B can run (default `Qwen/Qwen2.5-0.5B-Instruct`, 0.49B), locally through Hugging Face or a local Ollama/llama.cpp server.
Hosted APIs (OpenRouter, Mistral, OpenAI) were removed. The whole benchmark runs with **no model at all** - see "Optional language model" below.
Everything shipped here is **DRAFT**: the knowledge base (`rof/kb/kb.json`, 55 entries) was written by the developer from general knowledge,
has no SME sign-off (KB-6), and every date/citation must be verified before use. Output is advisory, not legal advice.

## Pipeline (SRS section 10 flow)
`ingest` (type detection from content, SHA-256, injection scan, demo real-data guard) -> extraction (CSV by parser, TXT by rule-based extractor with AI-6
grounding check) -> normalization -> merge with provenance + precedence -> reconciliation (D1-D13, MESSY-1..9, FR-9) -> JSON-Schema validation ->
`confirm` (human resolutions, logged) -> rules engine + KB -> HTML / XLSX / ICS / PDF -> audit log + re-run diff.

## Simulated review (demo only)
`python -m rof kb simulate --out runs/simkb` writes a COPY of the KB with a clearly marked **SIMULATED** approval (reviewer `SIMULATED-REVIEWER (demo only)`) so the approved path can be shown end to end:
`python -m rof run samples_bench001 --out runs/sim --accept-proposed --kb runs/simkb/kb.json`. Every row is tagged "KB review is SIMULATED", a high-severity review flag and the disclaimer say so, `verified_by_sme` stays false,
and state-adoption data is deliberately NOT simulated (it remains unknown). The shipped KB is untouched and still DRAFT. Nothing here is, or should be presented as, real verification.

## Status of the improvement plan
See `docs/IMPROVEMENT_PLAN_STATUS.md` (item by item), `docs/DECISIONS.md` (open sponsor/SME decisions), `docs/SECURITY.md` and `docs/ARCHITECTURE.md`.
Key commands added: `python -m rof kb status|check|approve|release|verify-adoption` (KB governance), `python -m rof eval GOLD --run RUN` (metrics; REGRESSION ONLY unless the gold file is SME-approved),
`python -m rof audit-verify runs/x/audit.jsonl`, `python -m rof keygen` (encrypt uploaded documents at rest with `ROF_DATA_KEY`).
**Do not read any count or snapshot in this repo as accuracy**: the KB is an unreviewed draft, adoption data is unverified, and no SME answer key exists yet.

## Optional language model (1B-parameter limit)
```bash
# Option A - local Hugging Face model (offline; weights are counted after loading and refused if above 1B)
pip install transformers torch
python -m rof run samples_bench001 --out runs/b --accept-proposed --llm hf                          # default Qwen/Qwen2.5-0.5B-Instruct (0.49B)
python -m rof ingest pack/ --out runs/b --llm hf:HuggingFaceTB/SmolLM2-360M-Instruct
# Option B - local Ollama / llama.cpp server you control
ollama pull qwen2.5:0.5b && export ROF_LLM_BASE_URL=http://localhost:11434/v1
python -m rof ingest pack/ --out runs/b --llm compatible                                            # default qwen2.5:0.5b
python -m rof.web --llm compatible:smollm2:360m                                                    # same switch for the web app (or set ROF_LLM)
python -m rof model-check meta-llama/Llama-3.2-1B-Instruct                                          # REFUSED: not approved (really ~1.24B)
```
**How the limit is enforced.** (1) `config/llm.json` holds `approved_models`, each with its parameter count from the model card, all at or under 1B
(Qwen2.5-0.5B, Qwen3-0.6B, SmolLM2-360M/135M, Gemma-3-270M and their Ollama tags). A model that is not on the list is refused before anything is
downloaded or sent. (2) A Hugging Face model is checked again after loading by counting its weights. (3) If a local server answers with a different,
unapproved model name, the answer is discarded. (4) The 1B ceiling is a constant: `max_params` in the config can lower it but never raise it.
Names are not trusted near the limit: "Llama-3.2-1B" is really about 1.24B and is not approved. To add a model, put its verified count in `approved_models`.

What the model may do: (1) fill profile fields the rules could not find in the free-text documents (04, 06, 07), by copying a **verbatim quote**; a quote not found in the
source is rejected and the field stays null (AI-6); the value is then derived from the quote by code, marked `approximate` and listed for your confirmation;
(2) rephrase an explanation in plain English; text that adds a date or citation not in the KB entry is blocked (AI-5). Temperature 0, responses cached per run
(repeatable, EX-12), documents are sent wrapped as data with an ignore-instructions system prompt, and embedded instructions are still detected and logged by code.
Small models make more mistakes, which is acceptable here: every model output is validated, and a rejected output simply leaves the field for the rules and the human.
Verified against a mock server and a fake loader in the tests; not run against a real downloaded model from this build environment.

## Web app (no extra dependencies)
```bash
python -m rof.web --port 8080 --data runs/web [--users users.json] [--retention-days 30]
```
Upload CSV/TXT packs, paste free text (IN-2), use the guided form (IN-1) or import profile JSON/CSV (IN-3); review fields with provenance, resolve
discrepancies (accept / choose / unknown), answer follow-ups, then get the results page, exports, follow-up chat with diff, owner mapping/overrides.
`users.json` (`{"users":[{"user","role","token_sha256"}]}`, see `Users.make`) turns on token auth, roles (viewer/operator/admin) and per-user tenant folders.
`/demo/cached` serves a recorded run (`python -m rof cache-demo`) for offline demos. Sessions can be ended (deletes uploads) or expire (`--retention-days`).
TLS and encryption at rest are deployment concerns: run behind an HTTPS reverse proxy and an encrypted volume.

## Use
```bash
pip install -r requirements.txt      # python 3.11+; all free/open source
python -m rof run samples_bench001 --out runs/bench --accept-proposed --as-of 2026-11-20   # demo: one shot
# or step by step (human in the loop):
python -m rof ingest samples_bench001 --out runs/b1
python -m rof confirm runs/b1 --resolutions res.json --answers answers.json --user alice    # or --interactive / --accept-proposed
python -m rof analyze runs/b1 --as-of 2026-11-20
python -m rof ask runs/b1 "Why does ORSA apply?"            # also: "Remove Indiana workers' comp", "Set public company yes"
python -m rof push runs/b1 jira                             # mocked
python -m rof generate --seed 1 --out gen --variants --boundary         # synthetic packs, expected profiles, manifests
python -m rof generate --seed 1 --out gen --count 1000 --jsonl gen/profiles.jsonl
python -m pytest -q tests                                   # 124 tests: AT-1..AT-41, web/RBAC/retention/performance, 1B model limit
```
Outputs per run: `candidate_profile.json`, `confirmed_profile.json`, `discrepancies.json`, `follow_ups.json`, `results.json`, `report.html`, `obligations.{xlsx,ics,pdf}`, `audit.jsonl`, `diff.json`.

## Where things are configured (no code change needed - NFR-9)
`rof/kb/kb.json` (obligations, rules, dates, citations, thresholds) - `rof/kb/vocab.json` (line vocabulary + synonyms, monopolistic states, RRG limits, adoption)
- `rof/config/*.json` (document types, source precedence, owners/reminders/disclaimer, demo guard, injection patterns, coverage)
- `rof/generator/variants.json` (test variants = base + named mutations).
`tools/build_kb.py` and `tools/build_vocab.py` are authoring aids that regenerate those JSON files.

## Not done yet / known limits - see docs/QUESTIONS.md
No formal WCAG audit (semantic HTML, labels, skip link only), application-level encryption at rest, real Jira/ServiceNow/Outlook/Teams connections, OCR. Text extraction is template-oriented (regex), so unfamiliar free-text
phrasing may yield `null` (never an invented value). KB-3 adoption data is nearly empty, so many rows are "Likely applies (review)".
