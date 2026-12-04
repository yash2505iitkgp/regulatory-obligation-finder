"""Evaluation against a gold standard (plan section 4). Metrics are only reported as ACCURACY when the gold file is SME-approved
(approved_by + approved_on). Anything else is labelled 'regression only'. Citation presence is NOT counted as citation correctness."""
from __future__ import annotations
import json
from pathlib import Path

POSITIVE = {"Applies", "Likely applies (review)"}

def _prf(tp, fp, fn):
    p = tp / (tp + fp) if tp + fp else None; r = tp / (tp + fn) if tp + fn else None
    f = (2 * p * r / (p + r)) if p and r else (0.0 if (p is not None and r is not None) else None)
    return {"tp": tp, "fp": fp, "fn": fn, "precision": p, "recall": r, "f1": f}

def validity(gold):
    ok = bool(gold.get("sme_approved") and gold.get("approved_by") and gold.get("approved_on"))
    return {"sme_approved": ok, "label": "SME-APPROVED gold standard: metrics are accuracy measurements" if ok else "UNAPPROVED gold: these are REGRESSION metrics only - not an accuracy claim",
            "holdout": bool(gold.get("holdout")), "benchmark_id": gold.get("benchmark_id")}

def evaluate(gold, results, profile):
    exp = {(o["id"], o.get("scope", "lead")): o for o in gold["expected_obligations"]}
    got = {(r["id"], r["scope_id"]): r for r in results["rows"] + results["not_applicable"]}
    pos_exp = {k for k, o in exp.items() if o["status"] in POSITIVE}; pos_got = {k for k, r in got.items() if r["status"] in POSITIVE}
    tp, fp, fn = pos_exp & pos_got, pos_got - pos_exp - {k for k in got if k not in exp and False}, pos_exp - pos_got
    fp = {k for k in pos_got if k not in pos_exp}
    def group(keyf):
        buckets = {}
        for k in pos_exp | pos_got:
            src = exp.get(k) or {"category": got[k]["category"], "jurisdiction_level": got[k]["level"]}
            buckets.setdefault(keyf(src), {"tp": 0, "fp": 0, "fn": 0})
            buckets[keyf(src)]["tp" if k in tp else "fp" if k in fp else "fn"] += 1
        return {b: _prf(v["tp"], v["fp"], v["fn"]) for b, v in sorted(buckets.items())}
    status_match = [k for k in exp if k in got and got[k]["status"] == exp[k]["status"]]
    date_checked = [k for k, o in exp.items() if "dates" in o and k in got]; date_ok = [k for k in date_checked if sorted(x["date"] for x in got[k]["occurrences"]) == sorted(exp[k]["dates"])]
    cit_checked = [k for k, o in exp.items() if o.get("citation_contains") and k in got]; cit_ok = [k for k in cit_checked if exp[k]["citation_contains"].lower() in got[k]["citation"].lower()]
    F = profile["fields"]; fields = gold.get("expected_profile", {}); f_ok, f_bad, invented = [], [], []
    for f, e in fields.items():
        g = F.get(f, {}); val_ok = g.get("value") == e.get("value") and (e.get("status") is None or g.get("status") == e["status"])
        (f_ok if val_ok else f_bad).append(f)
        if e.get("value") is None and g.get("value") is not None: invented.append(f)
    return {"validity": validity(gold), "obligations": {**_prf(len(tp), len(fp), len(fn)), "false_negatives": sorted(f"{i}|{s}" for i, s in fn), "false_positives": sorted(f"{i}|{s}" for i, s in fp),
            "by_category": group(lambda o: o.get("category", "?")), "by_jurisdiction_level": group(lambda o: o.get("jurisdiction_level", "?")),
            "status_exact_match": {"matched": len(status_match), "of": len(exp)}},
            "fields": {"correct": len(f_ok), "of": len(fields), "accuracy": (len(f_ok) / len(fields)) if fields else None, "wrong": f_bad, "invented_values": invented, "note": "an unresolved (null) value counts as correct when the gold expects null"},
            "dates": {"correct": len(date_ok), "of": len(date_checked)}, "citations": {"correct": len(cit_ok), "of": len(cit_checked), "note": "correctness = expected citation text found in the row's citation; presence alone is not scored"}}

def template_from_run(results, profile, benchmark_id="TEMPLATE"):
    """Starting point for an SME: the system's own output, with every status to be confirmed/corrected. NOT a gold standard until approved."""
    return {"benchmark_id": benchmark_id, "sme_approved": False, "approved_by": None, "approved_on": None, "holdout": False,
            "instructions": "SME: correct every expected_obligations/expected_profile entry against the source documents and the law, then set sme_approved=true, approved_by and approved_on. Do not tune rules against holdout=true sets.",
            "expected_profile": {k: {"value": v["value"]} for k, v in sorted(profile["fields"].items())},
            "expected_obligations": [{"id": r["id"], "scope": r["scope_id"], "status": r["status"], "category": r["category"], "jurisdiction_level": r["level"], "dates": [o["date"] for o in r["occurrences"]],
                                      "citation_contains": r["citation"][:60], "sme_comment": None} for r in sorted(results["rows"] + results["not_applicable"], key=lambda r: (r["id"], r["scope_id"]))]}

def report(m):
    o, f = m["obligations"], m["fields"]; fmt = lambda x: "n/a" if x is None else f"{x:.3f}"
    L = [m["validity"]["label"], f"Benchmark: {m['validity']['benchmark_id']}  holdout={m['validity']['holdout']}", "",
         f"Obligations: precision {fmt(o['precision'])}  recall {fmt(o['recall'])}  F1 {fmt(o['f1'])}  (TP {o['tp']} FP {o['fp']} FN {o['fn']})",
         f"False negatives: {', '.join(o['false_negatives']) or 'none'}", f"False positives: {', '.join(o['false_positives']) or 'none'}",
         f"Status exact match: {o['status_exact_match']['matched']}/{o['status_exact_match']['of']}", f"Fields correct: {f['correct']}/{f['of']}  invented values: {len(f['invented_values'])}",
         f"Dates correct: {m['dates']['correct']}/{m['dates']['of']}   Citations correct: {m['citations']['correct']}/{m['citations']['of']}", "By category:"]
    L += [f"  {k}: P {fmt(v['precision'])} R {fmt(v['recall'])} F1 {fmt(v['f1'])}" for k, v in o["by_category"].items()]
    return "\n".join(L)
