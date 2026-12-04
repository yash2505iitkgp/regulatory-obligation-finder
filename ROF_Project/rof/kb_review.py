"""KB governance (KB-1, KB-2, KB-5, KB-6): no entry becomes 'approved' without a named reviewer, evidence, effective date and citation;
the release flag needs every entry approved; adoption records count only when verified with a source. Developers cannot self-approve."""
from __future__ import annotations
import datetime as dt, json
from pathlib import Path
from .util import PKG

class GovernanceError(Exception): pass
PLACEHOLDER_REVIEWERS = {"", "none", "tbd", "unknown", "developer", "claude", "author", "sme", "n/a", "draft"}

def _load(path): return json.loads(Path(path).read_text(encoding="utf-8"))
def _save(path, data): Path(path).write_text(json.dumps(data, indent=2, sort_keys=True, ensure_ascii=False) + "\n", encoding="utf-8")
def default_paths(): return PKG / "kb" / "kb.json", PKG / "kb" / "adoption.json"

def entry_problems(e):
    """Problems that stop an entry from being (or staying) approved."""
    p = []; rv = e.get("review") or {}
    if rv.get("status") != "approved": return p
    for k, label in (("reviewer", "named reviewer"), ("reviewed_on", "review date"), ("evidence", "evidence of verification")):
        if not rv.get(k) or str(rv.get(k)).strip().lower() in PLACEHOLDER_REVIEWERS: p.append(f"{e['id']}: approved without {label}")
    if not e.get("citation"): p.append(f"{e['id']}: approved without a citation")
    if not e.get("effective_from"): p.append(f"{e['id']}: approved without effective_from")
    if not e.get("last_verified"): p.append(f"{e['id']}: approved without last_verified")
    if not e.get("jurisdiction"): p.append(f"{e['id']}: approved without jurisdiction")
    if rv.get("reviewer") and any(str(rv["reviewer"]).strip().lower() == str(h.get("author", "")).strip().lower() for h in e.get("version_history", [])): p.append(f"{e['id']}: reviewer is also the author (independent review required)")
    return p

def validate_kb(data):
    p = []; ids = [e["id"] for e in data["entries"]]
    if len(ids) != len(set(ids)): p.append("duplicate entry ids")
    for e in data["entries"]:
        if not e.get("citation"): p.append(f"{e['id']}: no citation (FR-23)")
        p += entry_problems(e)
        if e.get("rollover_policy") and not e["rollover_policy"].get("source"): p.append(f"{e['id']}: rollover policy without a source")
    if data.get("release_approved_by"):
        bad = [e["id"] for e in data["entries"] if (e.get("review") or {}).get("status") != "approved"]
        if bad: p.append(f"release approved by {data['release_approved_by']} but {len(bad)} entries are not approved: {', '.join(bad[:5])}...")
    return p

def status(path=None):
    d = _load(path or default_paths()[0]); n = len(d["entries"]); ap = sum(1 for e in d["entries"] if (e.get("review") or {}).get("status") == "approved")
    return {"kb_version": d["kb_version"], "status": d["status"], "entries": n, "approved": ap, "draft": n - ap, "release_approved_by": d.get("release_approved_by"), "problems": validate_kb(d)}

def approve(entry_id, reviewer, evidence, effective_from, *, reviewed_on=None, effective_to=None, path=None, note=None):
    path = path or default_paths()[0]; d = _load(path); e = next((x for x in d["entries"] if x["id"] == entry_id), None)
    if not e: raise GovernanceError(f"unknown entry {entry_id}")
    reviewed_on = reviewed_on or dt.date.today().isoformat()
    cand = json.loads(json.dumps(e)); cand["review"] = {"status": "approved", "reviewer": reviewer, "reviewed_on": reviewed_on, "evidence": evidence}
    cand["effective_from"], cand["effective_to"], cand["last_verified"] = effective_from, effective_to, reviewed_on
    cand["verifier"] = reviewer; cand["version"] = e.get("version", 1) + 1
    cand["version_history"] = list(e.get("version_history", [])) + [{"version": cand["version"], "date": reviewed_on, "change": note or "approved after SME review", "author": reviewer}]
    cand["version_history"][-1]["author"] = f"reviewer:{reviewer}"
    probs = entry_problems({**cand, "version_history": [h for h in cand["version_history"] if not str(h.get("author", "")).startswith("reviewer:")] or cand["version_history"]})
    if probs: raise GovernanceError("; ".join(probs))
    e.clear(); e.update(cand); _save(path, d); return e

def revoke(entry_id, reason, *, path=None, by="reviewer"):
    path = path or default_paths()[0]; d = _load(path); e = next(x for x in d["entries"] if x["id"] == entry_id)
    e["review"] = {"status": "draft", "reviewer": None, "reviewed_on": None, "evidence": None}; e["last_verified"] = None; e["version"] += 1
    e["version_history"].append({"version": e["version"], "date": dt.date.today().isoformat(), "change": f"approval revoked: {reason}", "author": f"reviewer:{by}"})
    d["release_approved_by"] = None; d["status"] = "DRAFT - not approved by a named reviewer (KB-6)"; _save(path, d)

def release(reviewer, *, path=None, version=None):
    path = path or default_paths()[0]; d = _load(path)
    if str(reviewer).strip().lower() in PLACEHOLDER_REVIEWERS: raise GovernanceError("release needs a named reviewer")
    bad = [e["id"] for e in d["entries"] if (e.get("review") or {}).get("status") != "approved"]
    if bad: raise GovernanceError(f"{len(bad)} entries are not approved yet: {', '.join(bad[:8])}")
    probs = validate_kb(d)
    if probs: raise GovernanceError("; ".join(probs[:5]))
    d["release_approved_by"] = reviewer; d["status"] = f"APPROVED by {reviewer}"
    if version: d["kb_version"] = version
    d.setdefault("history", []).append({"version": d["kb_version"], "date": dt.date.today().isoformat(), "change": f"release approved by {reviewer}"}); _save(path, d); return d

def verify_adoption(key, state, status, source, effective_date, last_checked, *, path=None):
    path = path or default_paths()[1]; d = _load(path)
    if status not in ("adopted", "not_adopted", "own_rule"): raise GovernanceError("status must be adopted / not_adopted / own_rule")
    if not source or not last_checked: raise GovernanceError("a verified adoption record needs a source and last_checked date")
    ds = d["datasets"].setdefault(key, {"name": key, "records": {}})
    ds["records"][state] = {"status": status, "verified": True, "source": source, "effective_date": effective_date, "last_checked": last_checked, "claimed_by": "SME"}
    _save(path, d)


SIM_REVIEWER = "SIMULATED-REVIEWER (demo only)"

def simulate_review(out_dir, *, src_kb=None, src_adoption=None):
    """DEMO ONLY. Writes a COPY of the KB in which every entry carries a clearly-marked SIMULATED approval, so the 'approved' path of the workflow
    (rows, exports, release flag) can be shown end to end. Nothing is verified: adoption records are copied unchanged (still unverified => unknown), and
    every row/export/flag says the review is simulated. The shipped KB is never modified."""
    import shutil
    out = Path(out_dir); out.mkdir(parents=True, exist_ok=True)
    d = _load(src_kb or default_paths()[0]); today = dt.date.today().isoformat()
    for e in d["entries"]:
        e["review"] = {"status": "approved", "reviewer": SIM_REVIEWER, "reviewed_on": today, "evidence": "SIMULATED - no real verification took place", "simulated": True}
        e["effective_from"] = "SIMULATED"; e["last_verified"] = today; e["verifier"] = SIM_REVIEWER; e["version"] = e.get("version", 1) + 1
        e["version_history"] = list(e.get("version_history", [])) + [{"version": e["version"], "date": today, "change": "SIMULATED approval for demonstration", "author": f"reviewer:{SIM_REVIEWER}"}]
    d["release_approved_by"] = SIM_REVIEWER; d["status"] = "SIMULATED APPROVAL - DEMO ONLY - NOT VERIFIED BY ANY SME"; d["simulated"] = True
    _save(out / "kb.json", d); shutil.copy(src_adoption or default_paths()[1], out / "adoption.json")
    return out / "kb.json"
