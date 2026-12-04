"""Deterministic rules engine (FR-4..FR-10, AI-1). Three-valued logic: True / False / Unknown(None).
Unknown -> 'Insufficient information'; soft doubts (unverified model-law adoption, open discrepancies on a used field) -> 'Likely applies (review)'.
Every result carries a structured `evidence` object: rule id/version, inputs and values, condition results, adoption basis, thresholds, unknowns, decision."""
from __future__ import annotations
import datetime as dt
from . import calendar_dates as cd
from .kbload import adoption_record

APPLIES, LIKELY, NOT, INSUF = "Applies", "Likely applies (review)", "Does not apply", "Insufficient information"
Q = {1: "Q1", 2: "Q1", 3: "Q1", 4: "Q2", 5: "Q2", 6: "Q2", 7: "Q3", 8: "Q3", 9: "Q3", 10: "Q4", 11: "Q4", 12: "Q4"}
def money(v): return f"${v:,.0f}" if v is not None else "unknown"

class Ctx:
    def __init__(self, prof, scope, entry, kb):
        self.prof, self.scope, self.entry, self.kb = prof, scope, entry, kb
        self.trace, self.review, self.used_fields = [], [], []
        self.conds, self.inputs, self.unknowns, self.adoption, self.threshold, self.taints_used = [], {}, [], [], None, []
    def note_taint(self, key):
        for t in self.scope.taints.get(key, []):
            self.review.append(f"depends on unresolved discrepancy {t['id']} ({t['title']})")
            self.taints_used.append({"key": key, "discrepancy": t["id"], "kind": t["kind"]})
    def inp(self, field, value=None, use_profile=True):
        self.used_fields.append(field)
        st = self.prof["fields"].get(field, {}).get("status") if use_profile else None
        self.inputs[field] = {"value": (sorted(value) if isinstance(value, (set, frozenset)) else value), "profile_status": st}
        self.note_taint("field:" + field)
    def cond(self, text, result, fields=()):
        self.trace.append(text); self.conds.append({"test": text, "result": result, "fields": list(fields)})
        if result is None: self.unknowns.append(text)

def _fact_value(ctx, name):
    s = ctx.scope
    return {"entity_type": s.entity_type, "domicile": s.domicile, "group_member": s.facts.get("group_affiliation"), "licensed_in": s.licensed}.get(name, s.facts.get(name))

def size_leaf(ctx):
    e = ctx.entry; st = e["size_trigger"]; s = ctx.scope; lvl = st["level"]
    if lvl == "state_line": return True        # evaluated per state in state_pass
    T = st["threshold_usd"]; assumed_needed = st.get("requires_assumed_premium")
    if lvl == "group":
        if s.facts.get("group_affiliation") is False: ctx.cond("not a member of a group, so a group-level trigger cannot apply", False, ["group_affiliation"]); return False
        v, f = s.group_dwp, "group_premium"; ctx.note_taint("premium_group")
        if s.facts.get("group_affiliation") is None: ctx.inp("group_affiliation", None); ctx.cond("group membership unknown", None, ["group_affiliation"]); return None
    else:
        v, f = s.entity_dwp, "total_dwp"; ctx.note_taint("premium_entity")
    ctx.inp(f, v); ctx.inp("premium_basis_year", s.basis_year)
    ctx.threshold = {"level": lvl, "threshold_usd": T, "comparator": "gte", "premium_definition": st["premium_definition"], "basis_year": s.basis_year, "premium": v, "requires_assumed_premium": bool(assumed_needed)}
    if v is None:
        ctx.cond(f"{lvl}-level premium ({f}) is unknown -> cannot test the {money(T)} threshold", None, [f]); return None
    if v >= T:
        ctx.cond(f"{lvl}-level premium {money(v)} (FY{s.basis_year}) >= threshold {money(T)}", True, [f]); return True
    # below the threshold on direct premium: assumed premium (if the definition includes it) could still lift the total over the line
    if assumed_needed:
        ctx.inp("assumed_premium", s.assumed_premium); ctx.threshold["assumed_premium"] = s.assumed_premium
        if s.assumed_premium is None:
            ctx.cond(f"{lvl}-level direct premium {money(v)} < {money(T)}, but the threshold counts assumed premium, which is not in the profile", None, [f, "assumed_premium"]); return None
        tot = v + s.assumed_premium; ctx.threshold["premium_incl_assumed"] = tot
        hit = tot >= T; ctx.cond(f"{lvl}-level premium {money(v)} + assumed {money(s.assumed_premium)} = {money(tot)} (FY{s.basis_year}) {'>=' if hit else '<'} threshold {money(T)}", hit, [f, "assumed_premium"]); return hit
    ctx.cond(f"{lvl}-level premium {money(v)} (FY{s.basis_year}) < threshold {money(T)}", False, [f]); return False

def ev(node, ctx):
    if "always" in node: return True
    if "all" in node:
        r = [ev(n, ctx) for n in node["all"]]; return False if any(x is False for x in r) else None if any(x is None for x in r) else True
    if "any" in node:
        r = [ev(n, ctx) for n in node["any"]]; return True if any(x is True for x in r) else None if any(x is None for x in r) else False
    if "not" in node:
        r = ev(node["not"], ctx); return None if r is None else (not r)
    if "size" in node: return size_leaf(ctx)
    if "review" in node:
        ctx.review.append(node["review"]); ctx.unknowns.append(node["review"]); return True
    if "open_item" in node:
        k = node["open_item"]; resolved = ctx.prof.get("open_items_resolved", {}).get(k)
        if any(q["topic"] == k for q in ctx.prof.get("open_questions", [])) and not resolved:
            ctx.cond(f"open item '{k}' is unresolved", None); return None
        ctx.cond(f"open item '{k}' resolved or absent", True); return True
    if "fact" in node:
        name, op, want = node["fact"], node.get("op", "true"), node.get("value")
        if name == "has_line":
            has = want in ctx.scope.lines; ctx.inp("lines_of_business", ctx.scope.lines); ctx.cond(f"lines_of_business {'includes' if has else 'does not include'} {want}", has, ["lines_of_business"]); return has
        v = _fact_value(ctx, name); pf = {"group_member": "group_affiliation", "licensed_in": "licensed_states", "domicile": "domiciliary_state"}.get(name, name)
        ctx.inp(pf, v)
        if name == "licensed_in":
            has = bool(set(want) & v); ctx.cond(f"licensed_states {'includes' if has else 'does not include'} {sorted(want)}", has, [pf]); return has
        if v is None: ctx.cond(f"{name} is not known", None, [pf]); return None
        r = {"true": lambda: bool(v), "false": lambda: not v, "eq": lambda: v == want, "in": lambda: v in want}[op]()
        ctx.cond(f"{name} = {v}" + ("" if op == "true" else f" ({'matches' if r else 'does not match'} {want})"), r, [pf]); return r
    raise ValueError(f"bad rule node {node}")

def adoption_status(kb, key, state):
    """-> 'adopted' | 'not_adopted' | 'own_rule' | 'unknown'. Unverified records are 'unknown' (KB-3)."""
    r = adoption_record(kb, key, state); return r["status"] if r["verified"] else "unknown"

def state_pass(ctx):
    e, s, kb = ctx.entry, ctx.scope, ctx.kb; ss = e["state_scope"]; out = []
    if ss == "none": return None
    if ss == "domicile": base = [s.domicile] if s.domicile else None; ctx.inp("domiciliary_state", s.domicile)
    elif ss == "licensed": base = sorted(s.licensed | set(s.pending_states)); ctx.inp("licensed_states", s.licensed)
    elif ss == "registered": base = sorted(s.registered)
    elif ss.startswith("states:"): base = sorted({x for x in ss.split(":")[1].split(",")} & (s.licensed | set(s.pending_states))); ctx.inp("licensed_states", s.licensed)
    elif ss.startswith("licensed_with_line:"):
        line = ss.split(":")[1]; ctx.inp("licensed_states", s.licensed); ctx.inp("lines_of_business", s.lines)
        base = sorted(s.wc_states) if line == "workers_comp" else sorted(st for st in s.licensed if (s.state_line.get(st, {}).get(line) or 0) > 0)
    else: base = []
    if base is None: return None
    sup = e.get("superseded_in_states", {})
    for st in base:
        rec = {"state": st, "status": "certain", "notes": []}
        if st in sup:
            rec["status"] = "superseded"; rec["notes"].append(f"state-specific rule applies instead: {sup[st]} (FR-10)"); out.append(rec); continue
        if e.get("adoption"):
            ar = adoption_record(kb, e["adoption"], st); ctx.adoption.append({"state": st, "model": e["adoption"], "status": ar["status"], "verified": ar["verified"], "claimed_unverified": ar.get("claimed")})
            if ar["verified"] and ar["status"] == "not_adopted": rec["status"] = "dropped"; rec["notes"].append("model law not adopted (verified)"); out.append(rec); continue
            if ar["verified"] and ar["status"] == "own_rule": rec["status"] = "superseded"; rec["notes"].append("state has its own rule (verified)"); out.append(rec); continue
            if not ar["verified"]:
                rec["status"] = "review"; ctx.unknowns.append(f"adoption of {e['adoption']} in {st} unknown")
                rec["notes"].append(f"adoption of {e['adoption']} in {st} is not verified in the KB" + (f" (unverified claim: {ar['claimed']})" if ar.get("claimed") else "") + " - verify")
        if st in s.pending_states: rec["status"] = "review"; rec["notes"].append("license pending: " + s.pending_states[st])
        st_ = e.get("size_trigger")
        if st_ and st_["level"] == "state_line":
            line = st_["line"]; v = (s.state_line.get(st) or {}).get(line); ctx.note_taint("premium_state_line"); ctx.inp("premium_by_state_line", f"{st}:{line}", use_profile=False)
            if not s.state_line: rec["status"] = "unknown"; rec["notes"].append("state-line premium unknown")
            elif v is None: rec["status"] = "unknown"; rec["notes"].append(f"{line} premium in {st} unknown")
            elif v < st_["threshold_usd"]: rec["status"] = "dropped"; rec["notes"].append(f"{line} premium {money(v)} below {money(st_['threshold_usd'])}")
            else: rec["notes"].append(f"{line} premium {money(v)} >= {money(st_['threshold_usd'])}")
        for r in s.runoff:
            if r["state"] == st and e.get("line") == r["line"]:
                if rec["status"] == "certain": rec["status"] = "review"
                rec["notes"].append(f"{r['line']} in runoff in {st} - stays in scope (RC-8)")
        out.append(rec)
    return out

def evaluate(entry, scope, prof, kb, as_of, reporting_year, fye, settings):
    ctx = Ctx(prof, scope, entry, kb)
    if scope.pending:
        status = INSUF; ctx.cond("filer scope pending: " + scope.pending, None); ctx.review.append(scope.pending); states = None
    elif scope.not_separate:
        status = NOT; ctx.cond("entity is not a separate filer (calendar scope off)", False); states = None
    else:
        r = ev(entry["rule"], ctx); states = None
        if r is True and entry["state_scope"] != "none":
            states = state_pass(ctx)
            kept = [x for x in (states or []) if x["status"] in ("certain", "review", "unknown")]
            if states is None and entry["state_scope"] == "domicile": r = None; ctx.cond("domiciliary state is not known", None, ["domiciliary_state"])
            elif not kept: r = False; ctx.cond("no state in scope meets the entry's conditions", False)
            elif all(x["status"] == "unknown" for x in kept): r = None
        if r is False: status = NOT
        elif r is None: status = INSUF
        else:
            status = APPLIES
            if states and any(x["status"] in ("review", "unknown") for x in states): status = LIKELY
            if ctx.review: status = LIKELY
    seen = set(); review = [x for x in ctx.review if not (x in seen or seen.add(x))]
    row = {"id": entry["id"], "scope_id": scope.id, "scope_name": scope.name, "status": status, "rule_trace": ctx.trace, "review_reasons": review,
           "profile_fields_used": sorted(set(ctx.used_fields)), "states": [{"state": x["state"], "status": x["status"], "notes": x["notes"]} for x in (states or [])]}
    occ = cd.occurrences(entry, reporting_year, fye) if (entry["kind"] == "recurring") else []
    row["occurrences"] = [{"date": o["date"].isoformat(), "nominal": o["nominal"], "basis": o["basis"], "rolled": o["rolled"], "rollover_source": o["rollover_source"], "verify": o["verify"], "note": o["note"]} for o in occ]
    if entry["kind"] == "recurring": row["due_text"] = "; ".join(o["date"].strftime("%b %d, %Y") + (" (rolled)" if o["rolled"] else "") for o in occ) if occ else entry["due"].get("text", "No nominal date in KB")
    elif entry["kind"] == "event": row["due_text"] = entry.get("deadline")
    else: row["due_text"] = entry.get("frequency")
    verify = []
    rv = entry.get("review", {}); draft = rv.get("status") != "approved"
    sim = bool(rv.get("simulated"))
    if sim: verify.append("KB review is SIMULATED for demonstration - no real SME verification")
    if draft: verify.append("KB entry is a DRAFT: not reviewed or approved by a named SME")
    if entry["confidence"] == "verify": verify.append(entry.get("verify_note") or "KB marks this entry as unconfirmed - verify")
    elif entry.get("verify_note"): verify.append(entry["verify_note"])
    if entry["due"]["type"] == "no_nominal_date": verify.append("No fixed date in KB - confirm the due date")
    verify += [o["note"] for o in row["occurrences"] if o["verify"]]
    stale_days = prof.get("_stale_days", kb.data.get("stale_after_days", 365))
    lv = dt.date.fromisoformat(entry["last_verified"]) if entry.get("last_verified") else None
    row["stale"] = bool(lv and (as_of - lv).days > stale_days)
    row["verified_by_sme"] = not draft and lv is not None and not sim
    if row["stale"]: verify.append(f"KB entry last verified {entry['last_verified']} - stale (older than {stale_days} days)")
    if lv is None: verify.append("KB entry has never been verified (last_verified is empty)")
    row["verify_tags"] = list(dict.fromkeys(verify))
    row["confidence"] = "Verify" if (entry["confidence"] == "verify" or [v for v in verify if "DRAFT" not in v and "never been verified" not in v]) else entry["confidence"].capitalize()
    row.update({"name": entry["name"] if scope.kind in ("lead", "group") else f"{entry['name']} - {scope.name}", "kb_category": entry["kb_category"], "category": entry["output_category"], "kind": entry["kind"],
                "frequency": entry["frequency"], "recipient": entry["recipient"], "channel": entry["channel"], "owner_role": entry["owner_role"], "owner": settings.get("owners", {}).get(entry["owner_role"], entry["owner_role"]),
                "citation": entry["citation"], "jurisdiction": entry["jurisdiction"], "size_triggered": bool(entry.get("size_trigger")), "size_trigger": entry.get("size_trigger"),
                "last_verified": entry.get("last_verified") or "never (draft authored %s)" % entry.get("drafted_on"), "verifier": entry["verifier"], "prep_class": entry["prep_class"], "trigger": entry.get("trigger"),
                "deadline": entry.get("deadline"), "state_scope": entry["state_scope"], "basis_year": scope.basis_year, "level": entry["level"], "kb_review_status": ("simulated-approved" if sim else rv.get("status", "draft"))})
    row["quarter"] = Q[dt.date.fromisoformat(row["occurrences"][0]["date"]).month] if row["occurrences"] else "Date to confirm"
    row["evidence"] = {"rule_id": entry["id"], "rule_version": entry.get("version", 1), "kb_version": kb.version, "kb_review_status": ("simulated-approved" if sim else rv.get("status", "draft")), "scope": scope.id, "inputs": [{"field": k, **v} for k, v in sorted(ctx.inputs.items())],
                       "conditions": ctx.conds, "threshold": ctx.threshold, "adoption": ctx.adoption, "state_results": row["states"], "unresolved_discrepancies": ctx.taints_used, "unknowns": list(dict.fromkeys(ctx.unknowns)),
                       "jurisdiction_level": entry["level"], "citation": entry["citation"], "date_rule": entry["due"], "decision": status}
    row["reason"] = explain(entry, scope, row, prof)
    return row

def explain(entry, scope, row, prof):
    """One-sentence deterministic explanation citing the profile fields used (FR-6). Phrasing only; the status was decided above."""
    st = row["status"]; base = []
    if not row["rule_trace"] or entry["state_scope"] != "none":
        if scope.entity_type: base.append(f"entity_type = {scope.entity_type}")
        ss = entry["state_scope"]
        if ss == "domicile" and scope.domicile: base.append(f"domiciliary_state = {scope.domicile}")
        elif ss == "licensed" or ss.startswith(("licensed_with", "states:")):
            n = len([x for x in row["states"] if x["status"] not in ("dropped", "superseded")]); base.append(f"licensed in {len(scope.licensed)} state(s); {n} in scope for this obligation")
        elif ss == "registered": base.append(f"registered in {', '.join(sorted(scope.registered))}")
    fields = set(row["profile_fields_used"]) | ({"entity_type"} if base else set()) | ({"domiciliary_state"} if any("domiciliary" in b for b in base) else set()) | ({"licensed_states"} if any("licensed" in b for b in base) else set())
    row["profile_fields_used"] = sorted(fields); used = ", ".join(sorted(fields)) or "no profile field"; detail = "; ".join(base + row["rule_trace"][:3])
    if st == NOT: return f"Does not apply: {detail or 'the KB rule did not match'} (fields: {used})."
    if st == INSUF: return f"Cannot be determined: {detail or 'a required input is unknown'} (fields: {used})."
    tail = f" Review: {row['review_reasons'][0]}." if row["review_reasons"] else ""
    return f"{st}: {detail or 'applies to every insurer in the KB scope'} (fields: {used}).{tail}"
