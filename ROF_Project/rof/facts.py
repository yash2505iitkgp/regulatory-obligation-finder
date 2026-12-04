"""Turns a (confirmed) profile into rule-ready facts, one 'scope' per filer entity (FR-2)."""
from __future__ import annotations

class Scope:
    def __init__(self, sid, name, kind, **kw):
        self.id, self.name, self.kind = sid, name, kind
        self.entity_type = kw.get("entity_type"); self.domicile = kw.get("domicile")
        self.licensed = set(kw.get("licensed", [])); self.pending_states = dict(kw.get("pending_states", {}))
        self.lines = set(kw.get("lines", [])); self.entity_dwp = kw.get("entity_dwp"); self.group_dwp = kw.get("group_dwp")
        self.state_line = kw.get("state_line", {}); self.registered = set(kw.get("registered", []))
        self.pending = kw.get("pending"); self.not_separate = kw.get("not_separate", False)
        self.wc_states = set(kw.get("wc_states", [])); self.assumed_premium = kw.get("assumed_premium")
        self.facts = kw.get("facts", {}); self.runoff = kw.get("runoff", [])
        self.taints = kw.get("taints", {}); self.basis_year = kw.get("basis_year")

def val(prof, f): return prof["fields"][f]["value"]

def taints_from(prof):
    """Open (unresolved) discrepancies that taint what a rule may rely on (FR-8)."""
    t = {}
    for d in prof.get("discrepancies", []):
        if d["status"] != "open": continue
        for a in list(d.get("affects", []) or []) + ["field:" + f for f in (d.get("fields") or [])]:
            t.setdefault(a, []).append({"id": d["id"], "kind": d["kind"], "title": d["title"], "hard": d["kind"] == "MAGNITUDE" and not a.startswith("field:")})
    return t

def build_scopes(prof, kb):
    mono = set(kb.vocab["monopolistic_wc_states"]["states"])
    tn = taints_from(prof)
    premium_hard = any(x["hard"] for k in ("premium_entity", "premium_group", "premium_state_line") for x in tn.get(k, []))
    by_state = prof["premium"].get("by_state", {})
    sl = {} if premium_hard else {s: {l: v for l, v in r["lines"].items()} for s, r in by_state.items()}
    licensed = set(val(prof, "licensed_states") or [])
    pending = {}
    for l in prof["licenses"]:
        if l["status"] not in kb.vocab["license_states_counting_as_licensed"] and l["state"] not in licensed and (by_state.get(l["state"], {}).get("state_total") or 0) > 0:
            pending[l["state"]] = f"license status '{l['status_raw']}' with premium reported"
    dropped = {(d["state"], d["line"]) for d in prof["wc_statements"]["dropped_lines"]}
    wc = set()
    for s in licensed | set(pending):
        v = (sl.get(s) or {}).get("workers_comp")
        if v: wc.add(s)
        elif v is None and s in {l["state"] for l in prof["licenses"] if "workers_comp" in l["lines_authorized"]} and (s, "workers_comp") not in dropped and not by_state: wc.add(s)
    lines = set(val(prof, "lines_of_business") or [])
    flags = {k: val(prof, k) for k in ("public_company", "writes_variable_products", "writes_aml_products", "participates_wyo", "participates_crop", "participates_section111", "group_affiliation", "attested_nydfs_500", "mga_program")}
    ent_dwp = None if premium_hard else val(prof, "total_dwp")
    grp = None if any(x["hard"] for x in tn.get("premium_group", [])) else val(prof, "group_premium")
    base = dict(entity_type=val(prof, "entity_type"), domicile=val(prof, "domiciliary_state"), licensed=licensed, pending_states=pending, lines=lines, entity_dwp=ent_dwp,
                group_dwp=grp, state_line=sl, wc_states=wc, facts=flags, runoff=prof["runoff"], taints=tn, basis_year=val(prof, "premium_basis_year"), assumed_premium=val(prof, "assumed_premium"))
    scopes = [Scope("lead", val(prof, "legal_entity_name") or "Lead insurer", "lead", **base)]
    if val(prof, "group_affiliation"):
        scopes.append(Scope("group", (val(prof, "group_name") or "Group") + " (group level)", "group", **base))
        if val(prof, "holdings_name"):
            scopes.append(Scope("ucp", val(prof, "holdings_name"), "ucp", **{**base, "entity_type": "holding_company", "domicile": val(prof, "holdings_domicile"), "entity_dwp": None, "licensed": set(), "lines": set(), "state_line": {}}))
    for a in prof["affiliates"]:
        if a.get("entity_type") != "rrg": continue
        sf = a.get("separate_filer")
        regs = set(a.get("registered_states", [])) | ({a["domicile"]} if a.get("domicile") else set())
        scopes.append(Scope("rrg:" + a["key"], a["name"], "rrg", entity_type="rrg", domicile=a.get("domicile"), licensed=regs, lines=set(a.get("lines", [])), entity_dwp=a.get("dwp") if not premium_hard else None,
                            group_dwp=grp, registered=set(a.get("registered_states", [])), facts={**flags, "public_company": False}, taints=tn, basis_year=val(prof, "premium_basis_year"),
                            pending=("separate-filer status unknown (TBD) - confirm with the RRG manager (FR-2)" if sf is None else None), not_separate=(sf is False)))
    return scopes
