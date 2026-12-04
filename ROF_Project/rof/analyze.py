"""Step 7-9: rules engine run, summary, review flags, coverage, diff and audit (FR-4..FR-35, NFR-3, NFR-4)."""
from __future__ import annotations
import datetime as dt, hashlib, json
from pathlib import Path
from .kbload import KB, load_config
from .facts import build_scopes
from .rules import evaluate, APPLIES, LIKELY, NOT, INSUF
from . import calendar_dates as cd
from .util import write_json, sha256_bytes, dumps
from .validate import validate_profile

class ProfileNotConfirmed(Exception): pass

def load_settings(path=None):
    s = load_config("settings.json")
    if path: s.update(json.loads(Path(path).read_text()))
    return s

def analyze(profile, *, phraser=None, kb: KB | None = None, as_of: dt.date | None = None, reporting_year: int | None = None, settings=None, user="operator", require_confirmed=True):
    kb = kb or KB(); settings = settings or load_settings(); as_of = as_of or dt.date.today()
    if require_confirmed and profile.get("profile_state") != "confirmed":
        raise ProfileNotConfirmed("Profile must be confirmed by the user before analysis (FR-1, EX-16).")
    errs = validate_profile(profile)
    if errs: raise ValueError("Profile failed schema validation; analysis stopped (EX-2): " + "; ".join(errs[:3]))
    ry = reporting_year or profile["fields"]["reporting_year"]["value"]
    if ry is None: raise ValueError("reporting_year is unknown; ask the user (IN-4)")
    from .facts import val
    fye = cd.parse_fye(val(profile, "fiscal_year_end"))
    profile = dict(profile); profile["_stale_days"] = settings.get("stale_after_days", kb.data.get("stale_after_days", 365))
    scopes = build_scopes(profile, kb)
    rows = []
    for sc in scopes:
        for e in kb.entry_list():
            if sc.kind in e["scopes"]:
                rows.append(evaluate(e, sc, profile, kb, as_of, ry, fye, settings))
    for r in rows:   # FR-19: user owner overrides (logged by the caller)
        ov = settings.get("owner_overrides", {}).get(f"{r['id']}|{r['scope_id']}")
        if ov: r["owner"], r["owner_overridden"] = ov, True
    rows.sort(key=lambda r: (r["id"], r["scope_id"]))
    if phraser:   # optional model wording (AI-1/AI-5); blocked text falls back to the template and is tagged
        for r in rows:
            text, problems = phraser(r, kb.entries[r["id"]])
            if text: r["reason_plain"] = text
            elif problems: r["llm_notes"] = ["LLM wording blocked (AI-5): " + "; ".join(problems)]
    shown = [r for r in rows if r["status"] != NOT]
    na = [r for r in rows if r["status"] == NOT]
    for r in shown + na:
        if not r["citation"]: raise AssertionError(f"{r['id']} has no citation (FR-23)")
    found = [r for r in shown if r["status"] in (APPLIES, LIKELY)]
    upcoming = sorted(((o["date"], r) for r in found for o in r["occurrences"] if o["date"] >= as_of.isoformat()), key=lambda x: (x[0], x[1]["id"]))
    summary = {"obligations_found": len(found), "size_triggered": sum(1 for r in found if r["size_triggered"] and any("threshold" in t for t in r["rule_trace"])),
               "event_driven": sum(1 for r in found if r["kind"] == "event"), "needs_review": sum(1 for r in shown if r["status"] in (LIKELY, INSUF)),
               "insufficient_information": sum(1 for r in shown if r["status"] == INSUF), "does_not_apply": len(na),
               "next_deadline": ({"date": upcoming[0][0], "obligation": upcoming[0][1]["name"], "owner": upcoming[0][1]["owner"]} if upcoming else None), "as_of": as_of.isoformat()}
    flags = review_flags(profile, shown, kb)
    decisions = [d for d in load_config("decisions.json")["decisions"] if d["status"] == "open" and d["affects_output"]]
    for d in decisions: flags.append({"type": "decision", "id": d["id"], "code": d["id"], "severity": "low", "status": "open", "text": f"Open decision {d['id']} ({d['owner']}): {d['question']} - default used: {d['default_used']}", "question": None})
    kb_cats = load_config("coverage.json")
    by_cat = {}
    for e in kb.entry_list(): by_cat[e["kb_category"]] = by_cat.get(e["kb_category"], 0) + 1
    coverage = {"assessed": [{"category": c, "kb_entries": by_cat.get(c, 0)} for c in kb_cats["kb_categories"] if by_cat.get(c)],
                "not_assessed": kb_cats["not_assessed"] + [{"area": c, "reason": "no KB entries"} for c in kb_cats["kb_categories"] if not by_cat.get(c)]}
    disclaimer = settings["disclaimer"].replace("verified as of [date]", ("SIMULATED-APPROVAL DEMO, NOT VERIFIED; " if kb.data.get("simulated") else "") + f"drafted {kb.date} (KB {kb.version}; {kb.data['status']})") if (kb.data.get("release_approved_by") is None or kb.data.get("simulated")) else settings["disclaimer"].replace("[date]", f"{kb.date} (KB {kb.version}; approved by {kb.data['release_approved_by']})")
    res = {"run": {"profile_id": profile["profile_id"], "profile_version": profile["profile_version"], "kb_version": kb.version, "kb_date": kb.date, "kb_status": kb.data["status"],
                   "reporting_year": ry, "as_of": as_of.isoformat(), "extraction": profile["extraction"], "user": user, "app_version": "0.1.0"},
           "scopes": [{"id": s.id, "name": s.name, "kind": s.kind, "pending": s.pending, "not_separate_filer": s.not_separate} for s in scopes],
           "summary": summary, "review_flags": flags, "open_decisions": decisions, "rows": shown, "not_applicable": na, "coverage": coverage, "disclaimer": disclaimer, "ai_notice": settings["ai_notice"],
           "reminder_offsets_days": settings["reminder_offsets_days"]}
    strip = lambda rs: [{k: v for k, v in r.items() if k not in ("reason_plain", "llm_notes")} for r in rs]      # only explanation wording may vary (NFR-3)
    res["results_hash"] = sha256_bytes(dumps({"rows": strip(shown), "na": strip(na)}).encode())
    res["run"]["llm"] = None if phraser is None else f"{phraser.client.provider}:{phraser.client.model}"
    if phraser is not None: res["run"]["llm_log"] = phraser.log
    res["run"]["run_id"] = "RUN-" + sha256_bytes(f"{profile['profile_id']}|{profile['profile_version']}|{kb.version}|{res['results_hash']}|{ry}|{as_of}".encode())[:12]     # NFR-3: identical for identical inputs
    return res

def review_flags(profile, rows, kb):
    fl = []
    sev = {"high": 0, "medium": 1, "low": 2, "info": 3}
    for d in profile.get("discrepancies", []):
        fl.append({"type": "discrepancy", "id": d["id"], "code": d["code"], "severity": d["severity"], "status": d["status"], "text": d["title"] + " - " + d["message"], "question": d["question"]})
    for q in profile.get("open_questions", []):
        fl.append({"type": "open_question", "id": q["topic"], "code": q["topic"], "severity": "medium", "status": "open", "text": q["text"], "question": q["text"]})
    for r in rows:
        if r["status"] == INSUF and r["scope_id"].startswith("rrg:"):
            fl.append({"type": "pending_scope", "id": r["scope_id"], "code": "FR-2", "severity": "medium", "status": "open", "text": f"{r['scope_name']}: calendar scope pending - {r['review_reasons'][0] if r['review_reasons'] else ''}", "question": None}); break
    if kb.data.get("simulated"):
        fl.append({"type": "kb", "id": "KB-SIM", "code": "KB-SIM", "severity": "high", "status": "open", "text": "The KB approval in this run is SIMULATED for demonstration. No SME verified any entry; do not rely on the output.", "question": None})
    elif kb.data.get("release_approved_by") is None:
        fl.append({"type": "kb", "id": "KB-6", "code": "KB-6", "severity": "medium", "status": "open", "text": f"KB {kb.version} is a draft with no named reviewer approval; every row is advisory (KB-6).", "question": None})
    fl.sort(key=lambda f: (sev[f["severity"]], f["code"], f["id"]))
    seen, out = set(), []
    for f in fl:
        k = (f["type"], f["id"], f["code"])
        if k in seen: continue
        seen.add(k); out.append(f)
    return out

def diff_runs(old, new):
    """FR-31: what changed between two analyses."""
    k = lambda r: (r["id"], r["scope_id"])
    o = {k(r): r for r in old["rows"] + old["not_applicable"]}; n = {k(r): r for r in new["rows"] + new["not_applicable"]}
    out = {"added": [], "removed": [], "changed": []}
    for key in sorted(n):
        if key not in o: out["added"].append({"id": key[0], "scope": key[1], "status": n[key]["status"], "name": n[key]["name"]})
        else:
            a, b = o[key], n[key]
            ch = {f: (a[f], b[f]) for f in ("status", "owner", "due_text") if a[f] != b[f]}
            if [x["date"] for x in a["occurrences"]] != [x["date"] for x in b["occurrences"]]: ch["dates"] = ([x["date"] for x in a["occurrences"]], [x["date"] for x in b["occurrences"]])
            if ch: out["changed"].append({"id": key[0], "scope": key[1], "name": b["name"], "changes": ch})
    for key in sorted(o):
        if key not in n: out["removed"].append({"id": key[0], "scope": key[1], "status": o[key]["status"], "name": o[key]["name"]})
    # rows that merely moved between applicable and not-applicable are reported as status changes above
    return out

def _canon(rec): return json.dumps({k: v for k, v in rec.items() if k != "entry_hash"}, sort_keys=True, default=str)

def audit_entry(run_dir, profile, res, documents, user="operator", now=None, extra=None):
    """NFR-4: append-only, HASH-CHAINED audit record. Each record carries prev_hash and its own entry_hash, so editing or deleting an earlier line is detectable."""
    now = now or dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")
    p = Path(run_dir) / "audit.jsonl"; p.parent.mkdir(parents=True, exist_ok=True)
    prev = "GENESIS"
    if p.exists() and p.read_text().strip(): prev = json.loads(p.read_text().strip().splitlines()[-1])["entry_hash"]
    rec = {"at": now, "user": user, "run_id": res["run"].get("run_id"), "profile_id": profile["profile_id"], "profile_version": profile["profile_version"],
           "documents": [{"name": d["name"], "sha256": d["sha256"], "usage": d.get("usage")} for d in documents], "kb_version": res["run"]["kb_version"], "model": profile["extraction"],
           "llm_log": res["run"].get("llm_log"), "discrepancy_resolutions": (profile.get("confirmation") or {}).get("log", []), "results_hash": res["results_hash"], "summary": res["summary"],
           "provenance_ref": "profile.fields[*].provenance", "prev_hash": prev, **(extra or {})}
    rec["entry_hash"] = hashlib.sha256((prev + _canon(rec)).encode()).hexdigest()
    with p.open("a", encoding="utf-8", newline="\n") as f: f.write(json.dumps(rec, sort_keys=True, default=str) + "\n")
    return rec

def verify_audit(path):
    """Returns a list of problems (empty = chain intact)."""
    bad, prev = [], "GENESIS"
    for i, line in enumerate(Path(path).read_text().splitlines(), 1):
        try: rec = json.loads(line)
        except json.JSONDecodeError: bad.append(f"line {i}: not valid JSON"); continue
        if rec.get("prev_hash") != prev: bad.append(f"line {i}: chain broken (a previous record was altered or removed)")
        if hashlib.sha256((rec.get("prev_hash", "") + _canon(rec)).encode()).hexdigest() != rec.get("entry_hash"): bad.append(f"line {i}: record content was altered")
        prev = rec.get("entry_hash", "")
    return bad
