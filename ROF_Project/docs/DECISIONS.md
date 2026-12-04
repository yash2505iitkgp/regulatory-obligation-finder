# Decision log

Generated from `rof/config/decisions.json`. Open items with *affects output* appear as review flags in every run. Answer a decision by editing its JSON entry (`status`, `answer`, `answered_on`) in a reviewed commit.

| ID | Question | Owner | Status | Default used until answered | Affects output |
|---|---|---|---|---|---|
| D-01 | SME answer key (Part B) for the benchmark pack is missing | SME / sponsor | open | Metrics are reported as REGRESSION ONLY (rof eval refuses to call them accuracy unless gold is SME-approved) | yes |
| D-02 | Who is the named KB reviewer(s) for KB-6 approval? | Sponsor | open | All 55 entries remain draft; rows are tagged 'KB entry is a DRAFT'; developer self-approval is refused by `rof kb approve` | yes |
| D-03 | What are discrepancies D7 and D14? | Sponsor | open | Not implemented; no placeholder logic invented | no |
| D-04 | Is 'latest filed fiscal year' the intended premium basis year for ORSA/CGAD/ICFR/Climate (RC-5, KB-8)? | SME | open | Latest filed FY is used; the estimate for the next year is never used (D3 is shown as informational) | yes |
| D-05 | Must assumed premium be added to direct written premium for size triggers (KB-8)? | SME | open | Assumed premium is a profile field. If direct premium is below a threshold and assumed premium is unknown, the result is 'Insufficient information' (never 'Does not apply') | yes |
| D-06 | RRG scope: roster says Lakeshore files its own annual statement, questionnaire says calendar responsibility is TBD. Which governs the calendar scope (FR-2)? | RRG manager / CCO | open | RRG scope stays pending => 'Insufficient information' until answered | yes |
| D-07 | MCAS dates, lines, thresholds and participating states | SME | open | Typical NAIC date + $50,000 default are shown with verify tags; participation is unknown (adoption unverified) | yes |
| D-08 | Verified state-by-state adoption data for NAIC models (KB-3) | SME | open | All adoption records are unverified claims and are treated as UNKNOWN => 'Likely applies (review)' with the unknowns listed; `rof kb verify-adoption` records verified data | yes |
| D-09 | Entity scopes: is Holdings its own filer scope (Form F) and GCC group-level? | Legal | open | Holdings = own scope for Form F; GCC = group scope | no |
| D-10 | Hedged amounts without a unit (e.g. '$890-ish') | Improvement plan | closed | DECIDED: a unit is never inferred. The raw statement is kept, no value is derived, and a confirmation question is asked | no |
| D-11 | Weekend/holiday rollover per obligation and jurisdiction (FR-12, A5) | SME | open | Rollover is applied ONLY where the KB entry has a sourced rollover_policy (currently IRC s. 7503 items); otherwise the nominal date gets a verify tag | yes |
| D-12 | NY WC authorized with $0 premium and 'dropped in 2023': treated as not a WC state - correct? | Compliance | open | Not a WC state only when both statements agree | no |
| D-13 | Which KB rules need the commercial auto liability / physical damage split? | SME | open | Combined figure used; D12 asks for the split | no |
| D-14 | Default small model (<= 1B parameters) and where it runs | Sponsor | open | No model by default; optional local Qwen2.5-0.5B / Qwen3-0.6B / SmolLM2 / Gemma-3-270M via Hugging Face or Ollama. Hosted APIs removed (sponsor 1B limit) | no |
| D-15 | Is "1B parameters" total parameters (incl. embeddings) or non-embedding? | Sponsor | open | Total parameters (stricter); approved list and load-time count use totals | no |
| D-16 | WCAG 2.1 AA: is a formal third-party audit required? | Sponsor | open | Only automated static checks run; no screen-reader audit performed, so conformance is NOT claimed | no |
