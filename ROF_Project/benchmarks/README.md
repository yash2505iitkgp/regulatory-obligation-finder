# Benchmarks and evaluation

* `python -m rof eval GOLD.json --run RUNDIR` scores a run against a gold file: precision, recall, F1 (overall, per category, per jurisdiction level), false negatives and positives,
  exact status matches, field accuracy (an unresolved/null value is correct when the gold expects null), invented values, date correctness, citation **correctness** (expected text found - presence alone is not scored).
* A gold file counts as accuracy evidence only if it has `sme_approved: true`, `approved_by` and `approved_on`. Otherwise the report is labelled **REGRESSION ONLY**.
* `python -m rof eval GOLD.json --template-from RUNDIR` writes the system's own output as a *template* for an SME to correct. It is not a gold standard.
* Keep a **holdout** set (`holdout: true`) that nobody tunes rules against. Edge cases to include: just below / at / just above every threshold (generator boundary variants), missing values, conflicting
  sources, unknown adoption, multiple entities, duplicate document types (`EDGE-duplicate-doc-types`), changed reporting year (`EDGE-reporting-year-2028`), date rollover.
* `synthetic_regression_bench001.gold.json` is a frozen snapshot of the current output for the supplied sample pack. It guards against regressions only.
