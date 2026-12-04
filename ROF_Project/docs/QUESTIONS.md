> **Superseded:** the live, tracked version of these questions is `docs/DECISIONS.md` (`rof/config/decisions.json`). This file is kept for history.

# Open questions for the sponsor / SME

Blocking or high-impact first. Defaults I used in the code are shown so you can simply say "OK" or correct them.

## A. Missing from the package
1. **Part B / SME answer key.** The SRS (section 10.1) refers to "the seven source files in Part B" and an "SME answer key" (AT-1, NFR-2).
   Neither is in the zip. Without the key I cannot measure recall or false positives; the KB is my own draft.
   *Default:* KB is a DRAFT (`kb_version 0.1.0-draft`, verifier "unreviewed"); all dates and citations need SME review (KB-6).
2. **Who is the named KB reviewer / verifier (KB-1, KB-6)?** Until then the release flag stays `release_approved_by: null`.
3. **"D7" and "D14".** The tests cover D1-D6 and D8-D13; D7 is absent and step 4 of the flow mentions D1-D14. What are D7 and D14?

## B. Language model (constraint: no model above 1B parameters)
4. Which approved small model do you want as the default? Supported: local Hugging Face or a local Ollama/llama.cpp server running one of
   Qwen2.5-0.5B (default), Qwen3-0.6B, SmolLM2-360M/135M, Gemma-3-270M. Hosted APIs were removed because their models exceed 1B.
   *Default:* no model (deterministic). Not run against a real downloaded model from this environment.
5. Should "1B" be read as total parameters including embeddings (our reading, stricter) or non-embedding parameters?

## C. Domain / rules (please confirm or correct)
6. **Premium basis year (RC-5, KB-8).** KB rules use "latest filed fiscal year" (FY2025 here) for ORSA/CGAD/ICFR/Climate. The ORSA model says "previous
   calendar year", which for a 2027 calendar would be FY2026 (not yet filed). Is "latest filed FY" the intended KB rule? (D3 is raised as informational.)
7. **Premium definition.** The profile only holds direct written premium. ORSA/CGAD thresholds use direct written **plus assumed**. Should the
   profile add an assumed-premium field? *Default:* use DWP and add a verify note.
8. **RRG scope (FR-2).** Roster says Lakeshore *files its own annual statement = Yes* but the questionnaire says the *calendar* responsibility is TBD.
   I keep all RRG-scope rows "Insufficient information" until someone answers. Is that the intended reading?
9. **Which items are "size-triggered"?** Beyond ORSA, CGAD (entity and group) and the Climate Risk survey, I also treated the Model Audit Rule ICFR report
   (>= $500M) and per-state MCAS line thresholds ($50k default) as size-triggered. Remove if you want only ORSA/CGAD/Climate.
10. **MCAS** date (Apr 30), participating states and thresholds, and model-law adoption by state are mostly unknown to me (KB-3). Everything unknown is shown as
    "Likely applies (review)" with a verify tag, never guessed. Can you supply an adoption table?
11. **Entity scopes.** Holdings (ultimate controlling person) is evaluated as its own scope for Form F; GCC is group-level. OK?
12. **NY WC (D6).** Treated as "not a WC state" when the licensing matrix authorizes WC with $0 premium AND the email says it was dropped. If only one of
    those is true, what should happen?
13. **Combined commercial auto (D12).** Raised whenever a KB line-level threshold exists for a combined line. Which KB rules actually need the liability/physical-damage split?
14. **Hedged units.** "$890-ish" has no unit. I read bare numbers < 10,000 as millions (flagged, lower confidence). Acceptable?

## D. Scope / delivery
15. **UI.** I built a CLI + a static HTML results screen (section 9 order, sortable, expandable rule logic) and the exports. No interactive web app yet
    (guided form IN-1, upload screen, discrepancy buttons FR-33). Do you want a web UI (e.g. FastAPI/Streamlit) next, and which stack?
16. **Pushing to Jira/ServiceNow/Outlook/Teams (FR-28)** is mocked (payload files only). Fine for the demo?
17. **Auth/RBAC/encryption (NFR-5), retention (NFR-13), WCAG audit (NFR-8)** are not implemented. Needed for the demo, or production only?
18. **Demo-mode real-data guard (EX-13)** is a heuristic (known insurer names, non-.example emails, NAIC codes without SYN-). Please give a better rule or a larger name list.
19. **"As-of" date** for the next-deadline indicator defaults to today's date and is passed explicitly in tests (2026-11-20).
