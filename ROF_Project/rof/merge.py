"""Step 3: merge candidates into the candidate profile (EX-4, EX-5, RC-3, RC-4, EX-8, RC-6)."""
from __future__ import annotations
import re
from .util import stable_id
from .kbload import load_config

SCALAR_TYPES = {
 "legal_entity_name": "name", "entity_type": "str", "domiciliary_state": "str", "licensed_states": "list", "lines_of_business": "list",
 "total_dwp": "money", "premium_basis_year": "int", "group_affiliation": "bool", "group_premium": "money", "public_company": "bool",
 "writes_variable_products": "bool", "writes_aml_products": "bool", "participates_wyo": "bool", "participates_crop": "bool", "participates_section111": "bool",
 "reporting_year": "int", "naic_company_code": "str", "naic_group_code": "str", "fiscal_year_end": "str", "writes_surplus_lines": "bool",
 "mga_program": "bool", "mga_share": "str", "medicare_rre_id": "str", "attested_nydfs_500": "bool", "reporting_year_premium_estimate": "money", "assumed_premium": "money",
 "group_name": "name", "holdings_name": "name", "holdings_domicile": "str", "holdings_fein": "str", "rrg_separate_filer": "bool", "employees": "str",
}
REQUIRED = ["legal_entity_name", "entity_type", "domiciliary_state", "licensed_states", "lines_of_business", "total_dwp", "premium_basis_year", "public_company", "reporting_year"]

def _tok(s): return {t for t in re.findall(r"[a-z0-9&]+", str(s).lower()) if t not in ("inc", "co", "company", "the", "corp", "corporation", "llc")}

def agree(typ, a, b, tol_pct):
    if typ == "money":
        return a == b or (b and abs(a - b) / abs(b) * 100 <= tol_pct)
    if typ == "name":
        ta, tb = _tok(a), _tok(b); return bool(ta and tb) and (ta <= tb or tb <= ta)
    if typ == "list": return sorted(a) == sorted(b)
    if typ == "str": return str(a).strip().lower() == str(b).strip().lower()
    return a == b

def key(typ, v): return repr(sorted(v)) if typ == "list" else repr(v)

def rank_of(c, source_rank, doc_types):
    pk = doc_types.get(c["source_type"])
    r = source_rank.get(pk, 99)
    return r + (100 if c["precision"] in ("approximate", "informal", "unknown") else 0)

def prov(c, r):
    return {"source_document": c["document"], "source_type": c["source_type"], "locator": c["locator"], "method": c["method"], "raw": c["raw"],
            "precision": c["precision"], "precedence_rank": r, **({"note": c["note"]} if c.get("note") else {}), **{k: c[k] for k in ("line", "quote", "row", "column") if c.get(k) is not None}}

def merge_field(field, cands, source_rank, doc_types, tol):
    unres = [c for c in cands if c.get("unresolved")]
    fv = _merge_field(field, [c for c in cands if not c.get("unresolved")], source_rank, doc_types, tol)
    for c in unres:     # unit-ambiguous / range statements: raw text preserved, never converted into a value
        fv["alternatives"].append({"value": None, "source_document": c["document"], "source_type": c["source_type"], "locator": c["locator"], "method": c["method"], "precision": "unresolved", "raw": c["raw"], "unresolved": c["unresolved"]})
    return fv

def _merge_field(field, cands, source_rank, doc_types, tol):
    typ = SCALAR_TYPES.get(field, "str")
    cs = [c for c in cands if c["value"] is not None and c["value"] != [] or c["field"] == "licensed_states" and c["value"] == []]
    if not cs:
        pending = [c for c in cands if c["precision"] == "unknown"]
        fv = {"value": None, "status": "missing", "precision": None, "provenance": [prov(c, 0) for c in pending], "alternatives": [], "discrepancy_ids": []}
        if pending: fv["note"] = "stated as unknown / TBD in the source; left null (EX-3)"
        return fv
    ranked = sorted(cs, key=lambda c: (rank_of(c, source_rank, doc_types), c["document"], c["locator"]))
    exact = [c for c in ranked if c["precision"] == "exact"]
    approx = [c for c in ranked if c["precision"] != "exact"]
    alts = lambda lst: [{"value": c["value"], "source_document": c["document"], "source_type": c["source_type"], "locator": c["locator"], "method": c["method"], "precision": c["precision"], "raw": c["raw"]} for c in lst]
    if exact:
        win = exact[0]
        groups = []
        for c in exact:
            for g in groups:
                if agree(typ, c["value"], g[0]["value"], 0): g.append(c); break
            else: groups.append([c])
        conflict = len(groups) > 1
        # approximate candidates: agree (lower-confidence corroboration) or conflict
        disagreeing_approx = [c for c in approx if not agree(typ, c["value"], win["value"], tol)]
        agreeing_approx = [c for c in approx if c not in disagreeing_approx]
        if conflict or disagreeing_approx:
            status = "conflicted"
        else:
            agreeing = groups[0]
            status = ("derived" if all(c["method"] == "derived" for c in agreeing) else
                      "normalized" if win["normalized"] else "extracted")
        used = groups[0]
        fv = {"value": win["value"], "status": status, "precision": "exact",
              "provenance": [prov(c, rank_of(c, source_rank, doc_types)) for c in used],
              "alternatives": alts([c for c in ranked if c not in used]), "discrepancy_ids": []}
        if agreeing_approx and not conflict: fv["note"] = "approximate statements agree within tolerance; kept as lower-confidence alternatives (EX-8)"
        return fv
    win = approx[0]
    return {"value": win["value"], "status": "approximate", "precision": "approximate", "provenance": [prov(win, rank_of(win, source_rank, doc_types))],
            "alternatives": alts(approx[1:]), "discrepancy_ids": [], "note": "only hedged/low-precedence evidence; used as uncertain, listed for confirmation (RC-6)"}

_ABBR = {"rrg": "risk retention group", "ins": "insurance", "co": "company", "mut": "mutual", "grp": "group"}
_SUFFIX = {"inc", "llc", "ltd", "corp", "corporation", "company", "co", "the"}
def norm_name(name):
    t = re.sub(r"[^a-z0-9 ]", " ", (name or "").lower()); out = []
    for w in t.split():
        out += _ABBR.get(w, w).split()
    return " ".join(w for w in out if w not in _SUFFIX)

def match_entity(rec, records):
    """Safer matching ladder. Returns (record|None, method, suggestions). 1) NAIC code 2) identical normalized name 3) unique token-subset corroborated by
    domicile. Anything weaker is only a SUGGESTION for a human; ambiguous matches are never merged automatically."""
    if rec.get("naic"):
        for r in records:
            if r.get("naic_company_code") and r["naic_company_code"] == rec["naic"]: return r, "naic_code", []
    n = norm_name(rec["name"])
    for r in records:
        if norm_name(r["name"]) == n: return r, "normalized_name", []
    toks = set(n.split()); cands = []
    for r in records:
        rt = set(norm_name(r["name"]).split())
        if toks and rt and (toks <= rt or rt <= toks): cands.append(r)
    same_dom = [c for c in cands if rec.get("domicile") and rec["domicile"] == c.get("domicile")]
    if len(same_dom) == 1: return same_dom[0], "unique_token_subset+domicile", []
    sug = [{"name": r["name"], "key": r["key"]} for r in cands] or [{"name": r["name"], "key": r["key"]} for r in records if len(toks & set(norm_name(r["name"]).split())) >= 1 and toks & set(norm_name(r["name"]).split()) - {"risk", "retention", "group", "insurance", "mutual"}]
    return None, None, sug

def build_affiliates(results_by_type, nz):
    """Assemble affiliate records (roster -> org chart -> RRG tracker -> email). Each non-roster source is attached through match_entity();
    unmatched/ambiguous sources become suggestions (profile['affiliate_match_suggestions']) instead of being merged."""
    aff, suggestions, used = [], [], set()
    def newkey(name, naic):
        k = re.sub(r"[^a-z0-9]", "", (name or "x").lower().split()[0])
        if k in used: k = re.sub(r"[^a-z0-9]", "", norm_name(name)) or (naic or k)
        base, n = k, 1
        while k in used: n += 1; k = f"{base}{n}"
        used.add(k); return k
    def add(name, doc, loc, **kw):
        rec = {"name": name, "naic": kw.get("naic_company_code") or kw.get("naic"), "domicile": kw.get("domicile")}
        r, how, sug = match_entity(rec, aff)
        if r is None:
            r = {"key": newkey(name, rec["naic"]), "name": name, "sources": [], "match_methods": []}; aff.append(r)
            if sug: suggestions.append({"source": doc, "locator": loc, "name": name, "possible_matches": sug})
        else: r["match_methods"].append({"source": doc, "method": how})
        r["sources"].append({"document": doc, "locator": loc})
        for k, v in kw.items():
            if k == "naic": k = "naic_company_code"
            if v is not None and (r.get(k) in (None, [], "")): r[k] = v
        return r
    lead_name = None
    roster = results_by_type.get("legal_roster")
    if roster:
        for e in roster.side["entities"]:
            if "lead" in (e["relationship"] or "").lower(): lead_name = e["legal_name"]; continue
            if e["entity_type"] == "holding_company": continue
            add(e["legal_name"], e.get("_doc") or "legal_roster", f"row {e['row']}", entity_type=e["entity_type"], domicile=e["domicile"], naic_company_code=e["naic_company_code"], dwp=e["dwp"],
                files_own_annual_statement=e["files_own_annual_statement"], relationship=e["relationship"], control_basis=e["control_basis"], entity_id=e["entity_id"])
    org = results_by_type.get("org_chart")
    if org:
        for e in org.side["org_entities"]:
            if (e["role"] and "controlling" in e["role"].lower()) or (lead_name and norm_name(e["name"]) == norm_name(lead_name)): continue
            add(e["name"], "org_chart", f"line {e['line']}", domicile=e["domicile"], entity_type=nz.entity_type(e["type"] or ""), naic_company_code=e["naic"])
    tr = results_by_type.get("rrg_tracker")
    if tr:
        for rg in tr.side["rrg_registrations"]:
            r = add(rg["entity"], rg.get("_doc") or "rrg_tracker", f"row {rg['row']}")
            r.setdefault("registrations", []).append({"state": rg["state"], "type": rg["registration_type"], "status": rg["status"], "lines": rg["lines"], "dwp": rg["dwp"], "row": rg["row"]})
    em = results_by_type.get("email")
    if em:
        for e in em.side.get("email_affiliates", []):
            r = add(e["name"], "email", e["raw"][:40], domicile=e["domicile"]); r.setdefault("email_claims", {}).update({"dwp": e["dwp"], "registered_states": e["registered_states"], "domicile": e["domicile"]})
    for a in aff:
        regs = a.get("registrations", [])
        a["registered_states"] = sorted({r["state"] for r in regs if r["status"] in ("active", "active_renewal_pending") and r["type"] and "charter" not in r["type"].lower()})
        a["lines"] = sorted({l for r in regs for l in r["lines"]})
        if regs: a["tracker_dwp"] = sum(sum(v or 0 for k2, v in r["dwp"].items() if k2 != "dwp_state_total") for r in regs)
        a.setdefault("separate_filer", None)
    aff.sort(key=lambda x: x["key"]); build_affiliates.suggestions = suggestions
    return aff

_ROSTER_DOC = {}
def roster_doc(rbt): return rbt["legal_roster"].__dict__.get("doc_name", "legal_roster")

def build_profile(docs, results_by_type, all_cands, nz, backend, kb, *, demo_mode=True):
    prec = load_config("precedence.json")
    cfg = load_config("source_types.json")
    doc_types = {t["id"]: t["precedence_key"] for t in cfg["types"]}
    source_rank = {k: i + 1 for i, k in enumerate(prec["ranking"])}
    tol = prec["approximate_tolerance_pct"]
    by_field = {}
    for c in all_cands: by_field.setdefault(c["field"], []).append(c)
    fields = {}
    for f in SCALAR_TYPES:
        fields[f] = merge_field(f, by_field.get(f, []), source_rank, doc_types, tol)
    # group_affiliation from group premium / roster evidence is merged above; default stays missing
    sources = [{"name": d["name"], "sha256": d["sha256"], "as_of": d["as_of"], "detected_type": d["detected_type"], "detection": d["detection"], "usage": d["usage"], "injection_attempts": d["injection_attempts"]} for d in docs]
    prof = {"schema_version": "1.0.0", "profile_id": stable_id(*sorted(d["sha256"] for d in docs), prefix="PRF-", n=10), "profile_version": 1,
            "profile_state": "candidate", "currency": "USD", "data_classification": "SYNTHETIC-DEMO" if demo_mode else "CONFIDENTIAL",
            "extraction": {"backend": backend.name, "model": backend.model, "prompt_version": backend.prompt_version, "temperature": 0, "kb_version": kb.version},
            "fields": fields, "sources": sources}
    lic = results_by_type.get("licensing_matrix"); prem = results_by_type.get("dwp_extract")
    prof["licenses"] = lic.side["licenses"] if lic else []
    prof["premium"] = prem.side["premium"] if prem else {"by_state": {}, "stated_totals": None, "scale_factor": 1, "fiscal_years": []}
    prof["entities"] = (results_by_type["legal_roster"].side["entities"] if "legal_roster" in results_by_type else [])
    prof["affiliates"] = build_affiliates(results_by_type, nz)
    prof["affiliate_match_suggestions"] = build_affiliates.suggestions
    run = []
    q = results_by_type.get("questionnaire")
    if q: run += q.side.get("runoff", [])
    prof["runoff"] = run
    em = results_by_type.get("email")
    prof["wc_statements"] = {"no_wc_states": em.side.get("no_wc_states", []) if em else [], "dropped_lines": em.side.get("dropped_lines", []) if em else []}
    org = results_by_type.get("org_chart")
    prof["org_notes"] = {k: org.side.get(k) for k in ("affiliates_public", "intercompany_pooling", "last_form_b", "status")} if org else {}
    sf = fields["rrg_separate_filer"]["value"]
    for a in prof["affiliates"]:
        if a.get("entity_type") == "rrg" and sf is not None: a["separate_filer"] = sf
    prof["open_questions"] = []
    prof["notes"] = []
    return prof
