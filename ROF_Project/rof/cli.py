"""Command line: ingest -> confirm -> analyze (-> ask / push / batch / generate)."""
from __future__ import annotations
import argparse, datetime as dt, json, sys
from pathlib import Path
from .util import load_json, write_json
from .kbload import KB
from .pipeline import ingest_pack
from .confirm import confirm as do_confirm
from .analyze import analyze, diff_runs, audit_entry, load_settings
from .export import export_xlsx, export_ics, export_pdf, export_html
from .legacy import compare
from . import chat as chatmod
from .llm import make_client, LLMBackend, LLMPhraser, LLMError

def _files(args_paths):
    out = []
    for p in args_paths:
        p = Path(p)
        out += sorted(x for x in p.iterdir() if x.is_file() and not x.name.startswith(".") and x.suffix.lower() in (".csv", ".txt")) if p.is_dir() else [p]
    return out

def _pack_files(run): return sorted(Path(run).glob("candidate_profile.json"))

def _backend(a, out=None):
    spec = getattr(a, "llm", None)
    c = make_client(spec, cache_path=(Path(out) / ".llm_cache.json") if out else None)
    return LLMBackend(c, demo_mode=not getattr(a, "production", False), allow_external=getattr(a, "allow_external_llm", False)) if c else None

def cmd_ingest(a):
    art = ingest_pack(_files(a.paths), a.out, backend=_backend(a, a.out), demo_mode=not a.production, type_overrides=dict(x.split("=") for x in (a.type or [])))
    p = art["profile"]
    print(f"Profile {p['profile_id']} candidate written to {a.out}/candidate_profile.json (schema valid: {p['validation']['schema_valid']})")
    for d in art["documents"]: print(f"  {d['name']:42} {str(d['detected_type']):18} {d['usage']}")
    op = [d for d in p["discrepancies"] if d["status"] == "open"]
    print(f"{len(op)} open discrepancies, {len(p['follow_ups'])} follow-up questions. Review {a.out}/discrepancies.json, then run: rof confirm {a.out}")
    if p["intake"]["injection_attempts"]: print(f"  {len(p['intake']['injection_attempts'])} embedded instruction(s) ignored and logged.")
    if p["intake"]["rejected_documents"]: print("  REJECTED (demo mode):", [r["document"] for r in p["intake"]["rejected_documents"]])
    if not p["validation"]["schema_valid"]: print("  SCHEMA FAILED - analysis will not proceed:", p["validation"]["errors"][:3]); return 2
    return 0

def _interactive(prof, user):
    res = []
    for d in prof["discrepancies"]:
        if d["status"] != "open" or d["severity"] == "info": continue
        print(f"\n[{d['id']}] {d['code']} ({d['severity']}) {d['title']}\n  {d['message']}")
        for s in d["sources"]: print(f"   - {s['document']} [{s['locator']}]: {s['value']}")
        if d["proposed"]: print(f"  proposed: {d['proposed']['rationale']} -> {d['proposed']['value']}")
        ans = input("  (a)ccept / (c)hoose value / (u)nknown / (s)kip > ").strip().lower()[:1]
        if ans == "a": res.append({"discrepancy_id": d["id"], "action": "accept"})
        elif ans == "c": res.append({"discrepancy_id": d["id"], "action": "choose", "value": input("  value > ").strip()})
        elif ans == "u": res.append({"discrepancy_id": d["id"], "action": "unknown"})
    return res

def cmd_confirm(a):
    prof = load_json(Path(a.run) / "candidate_profile.json")
    resolutions = load_json(a.resolutions).get("resolutions", []) if a.resolutions else []
    answers = load_json(a.answers).get("answers", []) if a.answers else []
    if a.accept_proposed:   # explicit user opt-in; every accepted item is logged as a user action
        have = {r.get("discrepancy_id") for r in resolutions}
        resolutions += [{"discrepancy_id": d["id"], "action": "accept", "note": "bulk accept-proposed (demo)"} for d in prof["discrepancies"] if d["status"] == "open" and d["proposed"] and d["proposed"]["action"] == "accept" and d["id"] not in have]
    if a.interactive and sys.stdin.isatty(): resolutions += _interactive(prof, a.user)
    conf = do_confirm(prof, resolutions, answers, user=a.user)
    write_json(Path(a.run) / "confirmed_profile.json", conf)
    print(f"Confirmed profile v{conf['profile_version']} written. Unresolved items stay null / 'Insufficient information': {len(conf['confirmation']['unresolved'])}")
    return 0

def _run_analysis(run, a, profile=None, tag="", change=None):
    run = Path(run); prof = profile or load_json(run / "confirmed_profile.json")
    kb = KB(a.kb) if getattr(a, "kb", None) else KB()
    c = make_client(getattr(a, "llm", None), cache_path=run / ".llm_cache.json")
    res = analyze(prof, phraser=LLMPhraser(c) if c else None, kb=kb, as_of=dt.date.fromisoformat(a.as_of) if getattr(a, "as_of", None) else dt.date.today(), reporting_year=getattr(a, "reporting_year", None),
                  settings=load_settings(getattr(a, "settings", None)), user=getattr(a, "user", "operator"))
    prev = run / "results.json"
    diff = None
    if prev.exists():
        old = load_json(prev); diff = diff_runs(old, res); write_json(run / "diff.json", diff); write_json(run / "results_prev.json", old)
    write_json(run / "results.json", res)
    intake = load_json(run / "intake.json") if (run / "intake.json").exists() else {"documents": []}
    legacy_cmp = None
    if (run / "legacy_calendar_parsed.json").exists():
        legacy_cmp, sugg = compare(load_json(run / "legacy_calendar_parsed.json"), res); write_json(run / "legacy_comparison.json", {"comparison": legacy_cmp, "owner_suggestions": sugg, "note": "Suggestions only (FR-18); nothing copied into results (EX-15)."})
    export_html(res, prof, run / "report.html", legacy_cmp=legacy_cmp); export_xlsx(res, prof, run / "obligations.xlsx"); export_ics(res, run / "obligations.ics"); export_pdf(res, prof, run / "obligations.pdf")
    audit_entry(run, prof, res, intake["documents"], user=getattr(a, "user", "operator"), extra={**({"tag": tag} if tag else {}), **({"change": change} if change else {})} or None)
    return res, diff

def _print_summary(res, diff):
    s = res["summary"]
    print(f"Obligations found {s['obligations_found']} | size-triggered {s['size_triggered']} | event-driven {s['event_driven']} | needs review {s['needs_review']} (insufficient {s['insufficient_information']}) | not applicable {s['does_not_apply']}")
    if s["next_deadline"]: print(f"Next deadline: {s['next_deadline']['date']} {s['next_deadline']['obligation']} ({s['next_deadline']['owner']})")
    if diff: print(f"Changes vs previous run: +{len(diff['added'])} -{len(diff['removed'])} ~{len(diff['changed'])}")

def cmd_analyze(a):
    res, diff = _run_analysis(a.run, a); _print_summary(res, diff); print(f"Report and exports in {a.run}/ (report.html, obligations.xlsx/.ics/.pdf)"); return 0

def cmd_run(a):
    class NS: pass
    ns = argparse.Namespace(paths=a.paths, out=a.out, production=False, type=None, llm=getattr(a, "llm", None), allow_external_llm=False); rc = cmd_ingest(ns)
    if rc: return rc
    prof = load_json(Path(a.out) / "candidate_profile.json")
    resolutions = [{"discrepancy_id": d["id"], "action": "accept", "note": "demo: accept-proposed"} for d in prof["discrepancies"] if d["status"] == "open" and d["proposed"] and d["proposed"]["action"] == "accept"] if a.accept_proposed else []
    conf = do_confirm(prof, resolutions, [], user=a.user); write_json(Path(a.out) / "confirmed_profile.json", conf)
    res, diff = _run_analysis(a.out, a); _print_summary(res, diff); return 0

def cmd_ask(a):
    run = Path(a.run); res = load_json(run / "results.json"); prof = load_json(run / "confirmed_profile.json"); kb = KB()
    it = chatmod.parse(a.question, prof, kb)
    if it["intent"] == "why": print(chatmod.answer_why(it["target"], res)); return 0
    if it["intent"] == "unknown": print("I can answer 'Why does <obligation> apply?', 'Remove <state> <line>', 'Remove state <state>' and 'Set public company yes/no'. Nothing was changed."); return 1
    new, log = chatmod.apply_edit(prof, it); write_json(run / "confirmed_profile.json", new)
    res2, diff = _run_analysis(run, a, profile=new, tag="follow-up edit: " + json.dumps(log)); print("Profile edited (logged) and the rules re-run."); _print_summary(res2, diff)
    for k in ("added", "removed", "changed"):
        for x in diff[k][:12]: print(f"  {k}: {x['id']} [{x['scope']}] {x.get('changes') or x.get('status')}")
    return 0

def cmd_push(a):
    from .integrations import push_mock
    res = load_json(Path(a.run) / "results.json"); n = push_mock(res, a.target, a.run); print(f"MOCK push to {a.target}: {n} payloads written to {a.run}/outbox/ (nothing sent)"); return 0

def cmd_batch(a):
    out = []
    for pack in sorted(p for p in Path(a.root).iterdir() if p.is_dir()):
        try: art = ingest_pack(_files([pack]), None, demo_mode=True, now="batch"); prof = art["profile"]
        except Exception as ex: out.append({"pack": pack.name, "error": str(ex)}); continue
        out.append({"pack": pack.name, **{k: prof[k] for k in ("profile_id", "fields", "discrepancies")}})
    Path(a.out).write_text("".join(json.dumps(o, sort_keys=True) + "\n" for o in out), encoding="utf-8"); print(f"{len(out)} profiles written to {a.out} (one per line)"); return 0

def cmd_modelcheck(a):
    from .llm import assert_model_allowed, check_model, approved_models, ModelNotAllowed
    try:
        if a.model.lower() in approved_models(): n = check_model(a.model); print(f"OK: {a.model} (~{n/1e6:.0f}M parameters) is on the approved list (<= 1B)")
        else: n = assert_model_allowed(a.model, a.params, limit=a.limit); print(f"SIZE OK: {a.model} (~{(n or 0)/1e6:.0f}M parameters) is under 1B, but it can only run after it is added to approved_models in config/llm.json with its verified count")
    except ModelNotAllowed as e: print("REFUSED:", e); return 1
    return 0

def cmd_keygen(a):
    from .secure_store import new_key
    print(new_key()); print("# export ROF_DATA_KEY=<the value above>  (keep it out of git; losing it makes encrypted uploads unrecoverable)", file=sys.stderr); return 0

def cmd_auditcheck(a):
    from .analyze import verify_audit
    bad = verify_audit(a.path); print("audit chain intact" if not bad else "\n".join(bad)); return 1 if bad else 0

def cmd_cachedemo(a):
    """NFR-10: record a run of the benchmark pack so the demo works offline / without the pipeline."""
    import shutil
    root = Path(__file__).resolve().parents[1]; out = root / "demo_cache"
    if out.exists(): shutil.rmtree(out)
    ns = argparse.Namespace(paths=[str(root / "samples_bench001")], out=str(out), accept_proposed=True, as_of=a.as_of, reporting_year=None, settings=None, kb=None, user="demo-recording")
    rc = cmd_run(ns)
    for junk in ("candidate_profile.json", "uploads"): pass
    print(f"Recorded offline demo in {out}"); return rc

def cmd_kb(a):
    from . import kb_review as K
    kp = a.kb or None; ap_ = a.adoption or None
    try:
        if a.action == "status": print(json.dumps(K.status(kp), indent=2)); return 0
        if a.action == "check":
            probs = K.validate_kb(K._load(kp or K.default_paths()[0])); print("OK: no governance problems" if not probs else "\n".join(probs)); return 1 if probs else 0
        if a.action == "approve": K.approve(a.entry, a.reviewer, a.evidence, a.effective_from, reviewed_on=a.reviewed_on, effective_to=a.effective_to, path=kp, note=a.note); print(f"{a.entry} approved by {a.reviewer}"); return 0
        if a.action == "revoke": K.revoke(a.entry, a.reason, path=kp, by=a.reviewer or "reviewer"); print(f"{a.entry} approval revoked"); return 0
        if a.action == "simulate": path = K.simulate_review(a.out); print(f"SIMULATED review KB written to {path} (demo only; use --kb {path})"); return 0
        if a.action == "release": K.release(a.reviewer, path=kp); print("KB release approved"); return 0
        if a.action == "verify-adoption": K.verify_adoption(a.model, a.state, a.adoption_status, a.source, a.effective_date, a.last_checked, path=ap_); print("adoption record verified"); return 0
    except K.GovernanceError as e: print("REFUSED:", e); return 2

def cmd_eval(a):
    from . import evaluate as E
    if a.template_from:
        run = Path(a.template_from); out = E.template_from_run(load_json(run / "results.json"), load_json(run / "confirmed_profile.json"), a.benchmark_id or "TEMPLATE")
        write_json(a.gold, out); print(f"Template written to {a.gold}: UNAPPROVED - an SME must review and approve it before it counts as a gold standard"); return 0
    gold = load_json(a.gold); run = Path(a.run); m = E.evaluate(gold, load_json(run / "results.json"), load_json(run / "confirmed_profile.json")); print(E.report(m))
    if a.json: write_json(a.json, m)
    return 0

def cmd_generate(a):
    from .generator.gen import main as gen_main
    return gen_main(a)

def build():
    ap = argparse.ArgumentParser("rof", description="Regulatory Obligation Finder"); sp = ap.add_subparsers(dest="cmd", required=True)
    s = sp.add_parser("ingest"); s.add_argument("paths", nargs="+"); s.add_argument("--out", required=True); s.add_argument("--production", action="store_true"); s.add_argument("--type", action="append", help="file.csv=type_id"); s.add_argument("--llm"); s.add_argument("--allow-external-llm", action="store_true"); s.set_defaults(f=cmd_ingest)
    s = sp.add_parser("confirm"); s.add_argument("run"); s.add_argument("--resolutions"); s.add_argument("--answers"); s.add_argument("--accept-proposed", action="store_true"); s.add_argument("--interactive", action="store_true"); s.add_argument("--user", default="operator"); s.set_defaults(f=cmd_confirm)
    for n, f in (("analyze", cmd_analyze),):
        s = sp.add_parser(n); s.add_argument("run"); s.add_argument("--as-of"); s.add_argument("--reporting-year", type=int); s.add_argument("--settings"); s.add_argument("--kb"); s.add_argument("--user", default="operator"); s.add_argument("--llm"); s.set_defaults(f=f)
    s = sp.add_parser("run", help="demo: ingest + accept proposals + analyze"); s.add_argument("paths", nargs="+"); s.add_argument("--out", required=True); s.add_argument("--accept-proposed", action="store_true"); s.add_argument("--as-of"); s.add_argument("--reporting-year", type=int); s.add_argument("--settings"); s.add_argument("--kb"); s.add_argument("--user", default="operator"); s.add_argument("--llm"); s.set_defaults(f=cmd_run)
    s = sp.add_parser("ask"); s.add_argument("run"); s.add_argument("question"); s.add_argument("--as-of"); s.add_argument("--settings"); s.add_argument("--kb"); s.add_argument("--user", default="operator"); s.set_defaults(f=cmd_ask)
    s = sp.add_parser("push"); s.add_argument("run"); s.add_argument("target", choices=["jira", "servicenow", "outlook", "teams"]); s.set_defaults(f=cmd_push)
    s = sp.add_parser("batch"); s.add_argument("root"); s.add_argument("--out", required=True); s.set_defaults(f=cmd_batch)
    s = sp.add_parser("model-check"); s.add_argument("model"); s.add_argument("--params", type=int); s.add_argument("--limit", type=int, default=None, help="optional lower limit; the 1B ceiling always applies"); s.set_defaults(f=cmd_modelcheck)
    s = sp.add_parser("keygen"); s.set_defaults(f=cmd_keygen)
    s = sp.add_parser("audit-verify"); s.add_argument("path"); s.set_defaults(f=cmd_auditcheck)
    s = sp.add_parser("cache-demo"); s.add_argument("--as-of", default="2026-11-20"); s.set_defaults(f=cmd_cachedemo)
    s = sp.add_parser("kb", help="KB governance: status | check | approve | revoke | release | verify-adoption"); s.add_argument("action", choices=["status", "check", "approve", "revoke", "release", "verify-adoption", "simulate"]); s.add_argument("--out")
    s.add_argument("--kb"); s.add_argument("--adoption"); s.add_argument("--entry"); s.add_argument("--reviewer"); s.add_argument("--evidence"); s.add_argument("--effective-from"); s.add_argument("--effective-to"); s.add_argument("--reviewed-on"); s.add_argument("--note"); s.add_argument("--reason")
    s.add_argument("--model"); s.add_argument("--state"); s.add_argument("--adoption-status"); s.add_argument("--source"); s.add_argument("--effective-date"); s.add_argument("--last-checked"); s.set_defaults(f=cmd_kb)
    s = sp.add_parser("eval", help="score a run against a gold file (or write an SME template from a run)"); s.add_argument("gold"); s.add_argument("--run"); s.add_argument("--json"); s.add_argument("--template-from"); s.add_argument("--benchmark-id"); s.set_defaults(f=cmd_eval)
    s = sp.add_parser("generate"); s.add_argument("--seed", type=int, default=1); s.add_argument("--out", required=True); s.add_argument("--config"); s.add_argument("--variants", action="store_true"); s.add_argument("--boundary", action="store_true")
    s.add_argument("--count", type=int, default=1); s.add_argument("--jsonl"); s.add_argument("--write-packs", action="store_true"); s.set_defaults(f=cmd_generate)
    return ap

def main(argv=None):
    a = build().parse_args(argv)
    try: return a.f(a)
    except LLMError as e: print("REFUSED (language model):", e, file=sys.stderr); return 3
if __name__ == "__main__": sys.exit(main())
