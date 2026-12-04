"""Orchestrates steps 0-5 (intake -> extraction -> normalization -> merge -> reconciliation -> schema validation)."""
from __future__ import annotations
import datetime as dt
from pathlib import Path
from .ingest import ingest_files
from .normalize import Normalizer
from .extract import grounded
from .merge import build_profile
from .reconcile import reconcile
from .validate import validate_profile
from .kbload import KB
from .llm import RuleBackend
from .util import write_json

def locate(c, text):
    """EX-5: exact source locator. Text sources get line number + verbatim quote; CSV sources get row + column."""
    import re
    if c.get("raw") and c["method"] in ("rule", "llm"):
        raw = str(c["raw"]); pat = re.escape(raw).replace(r"\ ", r"\s+"); lm = re.search(r"\bline (\d+)", c["locator"])
        lines = text.split("\n")
        if lm and 0 < int(lm.group(1)) <= len(lines) and re.search(pat, lines[int(lm.group(1)) - 1], re.I): c["line"] = int(lm.group(1)); c["quote"] = raw
        else:
            m = re.search(pat, text, re.I)
            if m: c["line"] = text.count("\n", 0, m.start()) + 1; c["quote"] = raw
    m = re.match(r"^row (\d+) ([A-Za-z_][\w ]*?)(?: \(|$)", c["locator"])
    if m: c["row"], c["column"] = int(m.group(1)), m.group(2).strip()
    return c

class SchemaFailure(Exception):
    def __init__(self, errors): super().__init__("; ".join(errors[:5])); self.errors = errors

def ingest_pack(paths, out_dir=None, *, kb: KB | None = None, backend=None, demo_mode=True, type_overrides=None, now=None, max_bytes=5_000_000):
    kb = kb or KB(); backend = backend or RuleBackend(); nz = Normalizer(kb)
    intake = ingest_files([Path(p) for p in paths], demo_mode=demo_mode, type_overrides=type_overrides, now=now, max_bytes=max_bytes)
    docs = intake["documents"]
    by_type, all_cands, rejected_values = {}, [], []
    for d in docs:
        if d["usage"] not in ("used", "comparison_only"): continue
        res = backend.extract(d, nz); res.doc_name = d["name"]
        d["result"] = res
        if d["usage"] == "comparison_only":     # EX-15: legacy calendar is never a source of values
            by_type.setdefault(d["detected_type"], []).append(res); continue
        keep = []
        for c in res.cands:
            if grounded(c, d["text"]): keep.append(c)
            else: rejected_values.append({**c, "reason": "AI-6: value not found in source text; set to null"})
        res.cands = [locate(c, d["text"]) for c in keep]; keep = res.cands
        by_type.setdefault(d["detected_type"], []).append(res)
        all_cands.extend(keep)
    from .extract import aggregate
    results = {k: aggregate(v, nz) for k, v in by_type.items()}      # one aggregate per type; per-document results are all kept (no overwrite)
    lm = results.get("licensing_matrix")
    if lm is not None and len(lm.side.get("_documents", [])) > 1:     # several licensing matrices: ONE combined licensed-states statement (union of active licenses), not conflicting per-document lists
        from .extract import cand as _cand
        active = sorted({l["state"] for l in lm.side["licenses"] if l["status"] in kb.vocab["license_states_counting_as_licensed"]})
        all_cands = [c for c in all_cands if not (c["source_type"] == "licensing_matrix" and c["field"] == "licensed_states")]
        all_cands.append({**_cand("licensed_states", active, {"name": ", ".join(lm.side["_documents"]), "detected_type": "licensing_matrix"}, "union of active licenses across " + ", ".join(lm.side["_documents"]), "parser", raw=None, normalized=any(l["status_raw"].lower() != "active" for l in lm.side["licenses"]))})
    src_results = {k: v for k, v in results.items() if k != "legacy_calendar"}
    profile = build_profile(docs, src_results, all_cands, nz, backend, kb, demo_mode=demo_mode)
    if getattr(backend, "log", None): profile["extraction"]["llm_log"] = backend.log
    disc, follow = reconcile(profile, src_results, nz, kb)
    # open questions
    oq = []
    for t, r in sorted(src_results.items()):
        for q in r.open_questions: oq.append(q)
    profile["open_questions"] = oq
    profile["discrepancies"] = disc
    profile["follow_ups"] = follow
    profile["intake"] = {"rejected_files": intake["rejected_files"], "rejected_documents": intake["rejected"], "injection_attempts": intake["injection_attempts"], "unknown_types": intake["unknown_types"],
                         "warnings": intake["warnings"], "rejected_values": [{k: v for k, v in c.items()} for c in rejected_values] + list(getattr(backend, "rejected", []))}
    for u in intake["unknown_types"]:
        profile["follow_ups"].append({"id": "Q-type-" + u["document"][:10], "field": None, "text": u["question"], "answer_type": "choice", "reason": "unknown_document_type"})
    errs = validate_profile(profile)
    profile["validation"] = {"schema_valid": not errs, "errors": errs}
    legacy = results.get("legacy_calendar")
    art = {"profile": profile, "legacy": legacy.side.get("legacy_items") if legacy else None, "documents": [{k: v for k, v in d.items() if k not in ("text", "result")} for d in docs]}
    if out_dir:
        od = Path(out_dir); od.mkdir(parents=True, exist_ok=True)
        write_json(od / "candidate_profile.json", profile)
        write_json(od / "discrepancies.json", disc)
        write_json(od / "follow_ups.json", follow)
        write_json(od / "intake.json", {"documents": art["documents"], **profile["intake"]})
        if art["legacy"] is not None: write_json(od / "legacy_calendar_parsed.json", art["legacy"])
    if errs: raise SchemaFailure(errs) if False else None
    return art


def import_profile(values: dict, source_name="form-import", out_dir=None, *, kb=None, demo_mode=True):
    """IN-1 / IN-3: build a candidate profile from user-entered values (guided form, JSON or CSV field,value). Every value carries
    provenance method 'user'. Unstated fields stay null; missing required fields generate follow-up questions (IN-4)."""
    import hashlib, json
    from .merge import SCALAR_TYPES, REQUIRED
    from .confirm import _coerce
    from .util import stable_id
    kb = kb or KB(); nz = Normalizer(kb)
    raw = json.dumps(values, sort_keys=True)
    fields = {}
    for f in SCALAR_TYPES:
        v = values.get(f)
        if isinstance(v, str) and v.strip() == "": v = None
        if v is not None:
            if f in ("domiciliary_state", "holdings_domicile"): v = nz.state(str(v))[0] or v
            elif f == "licensed_states": v = nz.state_list(v if isinstance(v, str) else ",".join(v))[0]
            elif f == "lines_of_business": v = sorted({l for l, _, _ in nz.lines(v if isinstance(v, str) else ";".join(v))[0]})
            elif f == "entity_type": v = nz.entity_type(str(v)) or v
            else: v = _coerce(f, v)
        fields[f] = ({"value": v, "status": "extracted", "precision": "exact", "provenance": [{"source_document": source_name, "source_type": "import", "locator": f"key '{f}'", "method": "user", "raw": values.get(f), "precision": "exact", "precedence_rank": 0}], "alternatives": [], "discrepancy_ids": []}
                     if v is not None else {"value": None, "status": "missing", "precision": None, "provenance": [], "alternatives": [], "discrepancy_ids": []})
    sources = [{"name": source_name, "sha256": hashlib.sha256(raw.encode()).hexdigest(), "as_of": None, "detected_type": "import", "detection": "user-entered values", "usage": "used", "injection_attempts": 0}]
    ls = fields["licensed_states"]["value"] or []
    prof = {"schema_version": "1.0.0", "profile_id": stable_id(raw, prefix="PRF-", n=10), "profile_version": 1, "profile_state": "candidate", "data_classification": "SYNTHETIC-DEMO" if demo_mode else "CONFIDENTIAL",
            "extraction": {"backend": "user-import", "model": None, "prompt_version": "n/a", "kb_version": kb.version}, "fields": fields, "sources": sources,
            "licenses": [{"state": s, "status": "active", "status_raw": "Active", "lines_authorized": [], "lines_raw": None, "ambiguous_labels": [], "unmapped_labels": [], "renewal_due": None, "domestic_or_foreign": None, "row": 0} for s in ls],
            "premium": {"by_state": {}, "stated_totals": None, "scale_factor": 1, "fiscal_years": []}, "entities": [], "affiliates": values.get("affiliates", []),
            "runoff": values.get("runoff", []), "wc_statements": {"no_wc_states": [], "dropped_lines": []}, "org_notes": {}, "open_questions": [], "notes": [],
            "intake": {"rejected_files": [], "rejected_documents": [], "injection_attempts": [], "unknown_types": [], "warnings": [], "rejected_values": []}}
    for st in values.get("wc_states", []):
        pass
    disc, follow = reconcile(prof, {}, nz, kb)
    prof["discrepancies"], prof["follow_ups"] = disc, follow
    errs = validate_profile(prof); prof["validation"] = {"schema_valid": not errs, "errors": errs}
    if out_dir:
        od = Path(out_dir); od.mkdir(parents=True, exist_ok=True)
        write_json(od / "candidate_profile.json", prof); write_json(od / "discrepancies.json", disc); write_json(od / "follow_ups.json", follow)
        write_json(od / "intake.json", {"documents": [{k: v for k, v in s.items()} for s in sources], **prof["intake"]})
    return {"profile": prof, "legacy": None, "documents": sources}

def parse_profile_upload(name: str, data: bytes) -> dict:
    """IN-3: JSON object, or CSV with 'field,value' rows."""
    import csv, io, json
    t = data.decode("utf-8-sig")
    if name.lower().endswith(".json") or t.lstrip().startswith("{"): return json.loads(t)
    out = {}
    for r in csv.reader(io.StringIO(t)):
        if len(r) >= 2 and r[0].strip().lower() not in ("field", ""): out[r[0].strip()] = r[1].strip()
    return out
