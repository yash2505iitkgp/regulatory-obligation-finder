"""Step 4: reconciliation (RC-1..RC-9, FR-9). Never auto-corrects (RC-2). Each discrepancy has a stable ID, severity, sources,
proposed resolution and resolution status (RC-9)."""
from __future__ import annotations
from .util import stable_id
from .merge import SCALAR_TYPES, REQUIRED
from .validate import semantic_checks

SEV = {"high": 0, "medium": 1, "low": 2, "info": 3}
FIELD_CODE = {"holdings_domicile": "D1"}
MATERIAL = set(REQUIRED) | {"group_premium", "group_affiliation", "participates_wyo", "participates_section111", "participates_crop", "writes_aml_products", "writes_variable_products", "holdings_domicile"}

def D(kind, key, *, code=None, severity="medium", title, message, sources=(), fields=(), proposed=None, blocking=False, affects=(), question=None, status="open", scope=None):
    return {"id": stable_id(kind, key, prefix="DSC-", n=8), "kind": kind, "code": code or kind, "severity": severity, "title": title, "message": message,
            "sources": list(sources), "fields": list(fields), "proposed": proposed, "blocking": blocking, "affects": list(affects), "question": question,
            "status": status, "scope": scope, "resolution": None}

def src(doc, loc, value=None, note=None):
    return {"document": doc, "locator": loc, "value": value, **({"note": note} if note else {})}

def reconcile(profile, results_by_type, nz, kb):
    out, qs = [], []
    F = profile["fields"]
    prem = profile["premium"]; by_state = prem.get("by_state", {})
    lic = {l["state"]: l for l in profile["licenses"]}
    docname = lambda t: next((s["name"] for s in profile["sources"] if s["detected_type"] == t), t)
    # ---- generic field conflicts and approximate agreement
    explained = set()
    if F["licensed_states"]["status"] == "conflicted":
        inactive = {l["state"] for l in profile["licenses"] if l["status"] not in kb.vocab["license_states_counting_as_licensed"]}
        diffs = set()
        vals = [set(F["licensed_states"]["value"] or [])] + [set(a["value"] or []) for a in F["licensed_states"]["alternatives"]]
        for v in vals: diffs |= (v ^ vals[0])
        if diffs and diffs <= inactive:       # disagreement fully explained by a non-active license status -> reported once as LICENSE_STATUS
            F["licensed_states"]["status"] = "normalized"; F["licensed_states"]["note"] = "other sources list " + ", ".join(sorted(diffs)) + " as licensed, but the licensing matrix shows a non-active status (see license-status discrepancy)"
            explained.add("licensed_states")
    for f, fv in F.items():
        if fv["status"] == "conflicted":
            allv = [src(p["source_document"], p["locator"], fv["value"], f"rank {p['precedence_rank']}, {p['precision']}") for p in fv["provenance"]] + \
                   [src(a["source_document"], a["locator"], a["value"], a["precision"]) for a in fv["alternatives"]]
            d = D("FIELD_CONFLICT", f, code=FIELD_CODE.get(f, "FIELD_CONFLICT"), severity="medium" if f not in ("total_dwp", "entity_type", "domiciliary_state") else "high",
                  title=f"Sources disagree on '{f}'", message=f"{len(allv)} source statements for '{f}' do not agree. Nothing was auto-corrected.",
                  sources=allv, fields=[f], proposed={"action": "accept", "value": fv["value"], "rationale": "highest-precedence exact value (RC-4)"}, blocking=True,
                  affects=["premium_entity"] if f == "total_dwp" else ["premium_group"] if f == "group_premium" else [f],
                  question=f"Which value is correct for '{f}'?")
            out.append(d); fv["discrepancy_ids"].append(d["id"])
        elif fv.get("note", "").startswith("approximate statements agree") and f not in ("legal_entity_name", "group_name", "holdings_name"):
            allv = [src(p["source_document"], p["locator"], fv["value"], "used (exact)") for p in fv["provenance"]] + [src(a["source_document"], a["locator"], a["value"], f"{a['precision']} - lower confidence") for a in fv["alternatives"]]
            d = D("APPROX_AGREES", f, code="D2" if f == "group_premium" else "APPROX_AGREES", severity="info", title=f"Hedged value for '{f}' kept as lower-confidence", status="info",
                  message=f"The exact value was used; the hedged statement agrees within tolerance and is retained only as lower confidence (EX-8). Does not block the run.", sources=allv, fields=[f],
                  proposed={"action": "accept", "value": fv["value"], "rationale": "exact value outranks approximate statement"})
            out.append(d); fv["discrepancy_ids"].append(d["id"])
        elif fv["status"] == "approximate" and f in MATERIAL:
            d = D("LOW_CONFIDENCE_ONLY", f, severity="low", title=f"'{f}' rests on a hedged or low-precedence statement only", message="Used as uncertain; confirm before relying on it (RC-6).",
                  sources=[src(p["source_document"], p["locator"], fv["value"], p["precision"]) for p in fv["provenance"]], fields=[f], proposed={"action": "accept", "value": fv["value"], "rationale": "only evidence available"})
            out.append(d); fv["discrepancy_ids"].append(d["id"])
    for f, fv in F.items():
        for a in fv["alternatives"]:
            u = a.get("unresolved")
            if not u: continue
            sug = f" Suggested reading (NOT applied): {u['suggestion']:,}." if u.get("suggestion") else ""
            d = D("AMBIGUOUS_UNIT", (f, a["raw"], a["source_document"]), code="D2" if f == "group_premium" else "AMBIGUOUS_UNIT", severity="low",
                  title=f"'{a['raw']}' for '{f}' has no usable unit" if u["kind"] != "range" else f"'{a['raw']}' for '{f}' is a range",
                  message=f"{u['reason']}. The raw statement is kept as a lower-confidence note; no value was derived from it.{sug} It does not block the run.",
                  sources=[src(a["source_document"], a["locator"], a["raw"])], fields=[f], proposed={"action": "unknown", "value": None, "rationale": "never infer a unit; confirm with the author"} ,
                  question=f"What amount and unit does '{a['raw']}' mean for {f}?")
            out.append(d); fv["discrepancy_ids"].append(d["id"])
    # ---- handler flags (labels, duplicates, magnitude, unmapped, draft)
    for t, res in sorted(results_by_type.items()):
        for fl in res.flags:
            c = fl["code"]
            if c == "AMBIGUOUS_LABEL":
                d = D("AMBIGUOUS_LABEL", (fl["doc"], fl.get("state"), fl["label"]), code="D13", severity="medium", title=f"Ambiguous label '{fl['label']}'" + (f" ({fl['state']})" if fl.get("state") else ""),
                      message=fl["message"] + " It was not mapped to a line (EX-6).", sources=[src(fl["doc"], fl["locator"], fl["label"])], fields=["lines_authorized"],
                      proposed={"action": "unknown", "value": None, "rationale": "never guess an ambiguous label"}, blocking=False, question=f"What lines does '{fl['label']}' authorize" + (f" in {fl['state']}?" if fl.get("state") else "?"))
                out.append(d)
            elif c == "UNMAPPED_LABEL":
                out.append(D("UNMAPPED_LABEL", (fl["doc"], fl["label"]), severity="low", title=f"Unmapped label '{fl['label']}'", message=fl["message"], sources=[src(fl["doc"], fl["locator"], fl["label"])],
                             proposed={"action": "unknown", "value": None, "rationale": "add a synonym to the KB vocabulary (KB-9) or choose a line"}, question=f"Which KB line does '{fl['label']}' correspond to?"))
            elif c == "DUPLICATE_ROW":
                out.append(D("DUPLICATE_ROW", (fl["doc"], fl["state"]), code="MESSY-5", severity="low" if fl["identical"] else "medium", title=f"Duplicate row for {fl['state']}",
                             message=fl["message"] + (" (rows identical)" if fl["identical"] else " (rows differ - confirm which is right)"), sources=[src(fl["doc"], fl["locator"])],
                             proposed={"action": "accept", "value": "first row", "rationale": "first row kept, duplicate not counted"}, affects=["premium_state_line"] if "premium" in fl["doc"].lower() or t == "dwp_extract" else [], blocking=not fl["identical"] and t == "dwp_extract"))
            elif c == "MAGNITUDE":
                d = D("MAGNITUDE", fl["doc"], code="MESSY-1", severity="high", title="Premium file appears to be in thousands", message=fl["message"] + ". Premium is not used until confirmed (AT-32).",
                      sources=[src(fl["doc"], fl["locator"], "scale x1000")], fields=["total_dwp"], proposed={"action": "accept", "value": "scale x1000", "rationale": "header indicates thousands"}, blocking=True, affects=["premium_entity", "premium_group", "premium_state_line"],
                      question="Is the premium extract in dollars, thousands or millions?")
                out.append(d)
            elif c == "DRAFT_SOURCE":
                out.append(D("DRAFT_SOURCE", fl["doc"], severity="info", status="info", title="Source marked DRAFT", message=fl["message"], sources=[src(fl["doc"], fl["locator"])]))
            elif c == "MULTI_YEAR":
                out.append(D("MULTI_YEAR", fl["doc"], severity="medium", title="Premium file spans several fiscal years", message=fl["message"], sources=[src(fl["doc"], fl["locator"])], blocking=True, affects=["premium_entity"],
                             question="Which fiscal year should drive size triggers?", fields=["premium_basis_year"]))
    # magnitude by cross-check (no header cue)
    ros_lead = next((e for e in profile["entities"] if "lead" in (e["relationship"] or "").lower()), None)
    st = prem.get("stated_totals")
    if st and ros_lead and ros_lead["dwp"] and st["state_total"] and not prem.get("scale_cue"):
        r = ros_lead["dwp"] / st["state_total"] if st["state_total"] else 0
        if any(abs(r - x) / x < 0.01 for x in (1e3, 1e6)):
            out.append(D("MAGNITUDE", "xcheck", code="MESSY-1", severity="high", title="Premium file magnitude differs from roster by a factor of 1,000+",
                         message=f"Premium total {st['state_total']:,} vs roster {ros_lead['dwp']:,}. Premium is not used until confirmed.", sources=[src(docname("dwp_extract"), "TOTAL row", st["state_total"]), src(docname("legal_roster"), f"row {ros_lead['row']}", ros_lead["dwp"])],
                         fields=["total_dwp"], proposed={"action": "unknown", "value": None, "rationale": "scale cannot be established from the file"}, blocking=True, affects=["premium_entity", "premium_group", "premium_state_line"], question="Is the premium extract in dollars, thousands or millions?"))
    # ---- footing (RC-1)
    if by_state:
        for s, r in sorted(by_state.items()):
            vals = [v for v in r["lines"].values() if v is not None]
            if r["state_total"] is not None and vals and sum(vals) != r["state_total"]:
                out.append(D("FOOTING", ("state", s), code="MESSY-3", severity="high", title=f"{s}: line premiums do not sum to the state total", message=f"Sum of lines {sum(vals):,} vs stated state total {r['state_total']:,}. Not auto-corrected.",
                             sources=[src(docname("dwp_extract"), f"row {r['row']}", {"sum_of_lines": sum(vals), "state_total": r["state_total"]})], fields=["total_dwp"], proposed={"action": "unknown", "value": None, "rationale": "source figures disagree; finance to confirm"},
                             affects=["premium_state_line"], question=f"Which figure is right for {s}: the lines or the state total?"))
        if st and st["state_total"] is not None:
            sm = sum((r["state_total"] or 0) for r in by_state.values())
            if sm != st["state_total"]:
                out.append(D("FOOTING", "entity", code="MESSY-3", severity="high", title="State totals do not sum to the stated entity total", message=f"Sum of state totals {sm:,} vs stated total {st['state_total']:,}. Not auto-corrected.",
                             sources=[src(docname("dwp_extract"), f"row {st['row']} (TOTAL)", {"sum_of_states": sm, "stated_total": st["state_total"]})], fields=["total_dwp"], proposed={"action": "accept", "value": st["state_total"], "rationale": "stated total from the finance extract outranks the recomputed sum (RC-4); finance to confirm"},
                             affects=["premium_entity"], blocking=True, question="Which entity total is correct: the stated total or the sum of states?"))
            for lid in sorted({l for r in by_state.values() for l in r["lines"]}):
                sm = sum((r["lines"].get(lid) or 0) for r in by_state.values()); stv = st["lines"].get(lid)
                if stv is not None and stv != sm:
                    out.append(D("FOOTING", ("line", lid), code="MESSY-3", severity="medium", title=f"{lid}: state premiums do not sum to the line total", message=f"Sum {sm:,} vs stated {stv:,}. Not auto-corrected.",
                                 sources=[src(docname("dwp_extract"), f"row {st['row']} (TOTAL)", {"sum": sm, "stated": stv})], affects=["premium_state_line"], proposed={"action": "unknown", "value": None, "rationale": "finance to confirm"}, question=f"Which total is correct for {lid}?"))
    # ---- licensed states vs states with premium
    prem_states = {s for s, r in by_state.items() if (r["state_total"] or sum(v or 0 for v in r["lines"].values())) > 0}
    licensed = set(F["licensed_states"]["value"] or [])
    for s in sorted(prem_states):
        l = lic.get(s)
        if l and l["status"] not in kb.vocab["license_states_counting_as_licensed"]:
            out.append(D("LICENSE_STATUS", s, code="MESSY-4", severity="high", title=f"{s}: license is {l['status_raw']} but premium is reported", message=f"Licensing matrix shows '{l['status_raw']}' for {s} while the finance extract has premium. State marked pending; not auto-corrected.",
                         sources=[src(docname("licensing_matrix"), f"row {l['row']}", l["status_raw"]), src(docname("dwp_extract"), f"row {by_state[s]['row']}", by_state[s]["state_total"])], fields=["licensed_states"], scope=s,
                         proposed={"action": "unknown", "value": "pending", "rationale": "license status must be confirmed by Licensing"}, question=f"What is the current license status in {s}?"))
        elif not l or s not in licensed:
            out.append(D("LICENSED_VS_PREMIUM_STATE", s, severity="high", title=f"{s}: premium reported but no active license", message=f"Finance extract shows premium in {s}; the licensing matrix has no active license for it.",
                         sources=[src(docname("dwp_extract"), f"row {by_state[s]['row']}", by_state[s]["state_total"])], fields=["licensed_states"], proposed={"action": "unknown", "value": None, "rationale": "Licensing to confirm"}, scope=s, question=f"Is the company licensed in {s}?"))
    # ---- authorized lines vs premium lines (+ambiguous)
    for s, r in sorted(by_state.items()):
        l = lic.get(s)
        if not l: continue
        for lid, v in sorted(r["lines"].items()):
            if (v or 0) > 0 and lid not in l["lines_authorized"]:
                amb = [a for a in l["ambiguous_labels"] if lid in nz.ambiguous.get(a.lower(), {}).get("candidates", [])] or l["ambiguous_labels"]
                out.append(D("LICENSE_VS_PREMIUM_LINE", (s, lid), code="D13" if amb else "LICENSE_VS_PREMIUM_LINE", severity="high", title=f"{s}: premium in {lid} but the licensing matrix does not clearly authorize it",
                             message=(f"Licensing matrix lists '{l['lines_raw']}' for {s}" + (f"; label(s) {amb} are ambiguous and were not mapped." if amb else ".")) + f" Finance extract shows {lid} premium {v:,}.",
                             sources=[src(docname("licensing_matrix"), f"row {l['row']}", l["lines_raw"]), src(docname("dwp_extract"), f"row {r['row']}", {lid: v})], fields=["lines_authorized"], scope=s,
                             proposed={"action": "unknown", "value": None, "rationale": "Licensing to confirm authorized lines"}, question=f"Is {lid} authorized in {s}?"))
    # ---- group premium vs sum of entity premium
    gp = F["group_premium"]
    ents = profile["entities"]
    if ents and all(e["dwp"] is not None for e in ents) and gp["value"] is not None and gp["status"] != "conflicted":
        sm = sum(e["dwp"] for e in ents)
        if sm != gp["value"] and gp["precision"] == "exact":
            out.append(D("GROUP_SUM", "group", severity="medium", title="Group premium does not equal the sum of entity premium", message=f"Group {gp['value']:,} vs roster sum {sm:,}.", sources=[src(docname("legal_roster"), "dwp column", sm)],
                         fields=["group_premium"], proposed={"action": "accept", "value": gp["value"], "rationale": "stated group figure"}, affects=["premium_group"]))
    for sg in profile.get("affiliate_match_suggestions", []):
        out.append(D("AFFILIATE_MATCH", (sg["source"], sg["name"]), severity="medium", title=f"Is '{sg['name']}' one of the known affiliates?",
                     message=f"'{sg['name']}' in {sg['source']} was NOT merged automatically (no NAIC code or identical normalized name). Possible matches: {', '.join(m['name'] for m in sg['possible_matches']) or 'none'}.",
                     sources=[src(sg["source"], sg["locator"], sg["name"])], proposed={"action": "unknown", "value": None, "rationale": "ambiguous entity match must be confirmed by a person"},
                     question=f"Is '{sg['name']}' the same entity as " + (" / ".join(m['name'] for m in sg['possible_matches']) or "a listed affiliate") + "?"))
    # ---- RRG (FR-9, FR-2)
    bar = set(kb.vocab["rrg_restrictions"]["barred_lines"])
    for a in profile["affiliates"]:
        isrrg = (a.get("entity_type") == "rrg")
        if isrrg:
            badl = sorted(set(a.get("lines", [])) & bar)
            if badl:
                out.append(D("RRG_BARRED_LINE", a["key"], code="FR-9/AT-5", severity="high", title=f"{a['name']}: RRG lists a line federal law bars it from writing", message=f"Lines {badl} are outside the federal RRG liability-only definition ({kb.vocab['rrg_restrictions']['citation']}).",
                             sources=[src("rrg_tracker", f"row {r['row']}", r["lines"]) for r in a.get("registrations", []) if set(r["lines"]) & bar] or [src("profile", a["name"], badl)], fields=["affiliates"], scope=a["name"],
                             proposed={"action": "unknown", "value": None, "rationale": "RRG manager / counsel to confirm"}, question=f"Does {a['name']} actually write {badl}?"))
            tr = a.get("tracker_dwp"); 
            if tr is not None and a.get("dwp") is not None and tr != a["dwp"]:
                out.append(D("RRG_PREMIUM", a["key"], severity="medium", title=f"{a['name']}: tracker premium does not match roster", message=f"RRG tracker sums to {tr:,}; roster shows {a['dwp']:,}.", sources=[src("rrg_tracker", "state rows", tr), src("legal_roster", "RRG row", a["dwp"])],
                             proposed={"action": "accept", "value": a["dwp"], "rationale": "roster outranks tracker (RC-4)"}, scope=a["name"]))
            ec = a.get("email_claims") or {}
            if ec.get("registered_states") and a["registered_states"] and sorted(ec["registered_states"]) != a["registered_states"]:
                out.append(D("RRG_STATES", a["key"], severity="medium", title=f"{a['name']}: registered states differ between email and tracker", message=f"Email says {ec['registered_states']}; tracker says {a['registered_states']}.", sources=[src("email", "RRG sentence", ec["registered_states"]), src("rrg_tracker", "rows", a["registered_states"])],
                             proposed={"action": "accept", "value": a["registered_states"], "rationale": "tracker outranks email"}, scope=a["name"]))
            if a.get("separate_filer") is None:
                out.append(D("SEPARATE_FILER_UNKNOWN", a["key"], code="D4", severity="medium", title=f"{a['name']}: separate-filer status unknown",
                             message="Stated as TBD / unsure. The RRG calendar scope is shown as pending and its obligations stay 'Insufficient information' (FR-2).", sources=[src(q["document"], q["locator"], q["raw"]) for q in results_by_type.get("questionnaire").open_questions if q["topic"] == "rrg_separate_filer"] if results_by_type.get("questionnaire") else [],
                             fields=["rrg_separate_filer"], scope=a["name"], proposed={"action": "unknown", "value": None, "rationale": "do not assume"}, question=f"Does {a['name']} file its own regulatory calendar items (yes/no)?", affects=["scope_rrg"]))
    # ---- monopolistic WC (FR-9)
    mono = kb.vocab["monopolistic_wc_states"]["states"]
    dropped = {(d["state"], d["line"]) for d in profile["wc_statements"]["dropped_lines"]}
    no_wc = {d["state"] for d in profile["wc_statements"]["no_wc_states"]}
    for s in sorted(mono):
        l = lic.get(s); r = by_state.get(s)
        wcp = (r["lines"].get("workers_comp") if r else None) or 0
        auth = bool(l and "workers_comp" in l["lines_authorized"])
        if (wcp > 0) or (auth and r is None and (s, "workers_comp") not in dropped):
            out.append(D("MONOPOLISTIC_WC", s, code="FR-9/AT-4", severity="high", title=f"{s} is a monopolistic workers' compensation state", message=f"The profile shows workers' comp {'premium ' + format(wcp, ',') if wcp else 'authorization'} in {s}, where private carriers generally cannot write primary WC ({mono[s]}).",
                         sources=[src(docname("dwp_extract"), f"row {r['row']}", wcp) if r else src(docname("licensing_matrix"), f"row {l['row']}", l["lines_raw"])], fields=["lines_of_business"], scope=s,
                         proposed={"action": "unknown", "value": None, "rationale": "confirm with Legal whether this is a stop-gap/excess product or a data error"}, question=f"Does the company really write workers' comp in {s}?"))
    # ---- informational items
    for s, l in sorted(lic.items()):
        if l["status"] == "active_renewal_pending":
            out.append(D("LICENSE_RENEWAL_PENDING", s, code="D8", severity="info", status="info", title=f"{s}: license renewal pending", message=f"{s} stays licensed (status '{l['status_raw']}'); renewal due {l['renewal_due']}.", sources=[src(docname("licensing_matrix"), f"row {l['row']}", l["status_raw"])], scope=s))
    for r in profile["runoff"]:
        out.append(D("RUNOFF", (r["state"], r["line"]), code="D5", severity="low", status="info", title=f"{r['state']} {r['line']} is in runoff", message="Stays in scope with a review flag (RC-8). " + ("License stated to remain active until runoff completes." if r["license_stays_active"] else ""),
                     sources=[src(r["document"], r["locator"], r["raw"])], scope=r["state"], fields=["runoff"]))
    if F["mga_program"]["value"] or F["mga_share"]["value"]:
        out.append(D("MGA_PROGRAM", "mga", code="D10", severity="medium", title="MGA / program business stated", message=f"Share: {F['mga_share']['value']}. Review flag for market conduct; no determination is made.", sources=[src(p["source_document"], p["locator"], F["mga_share"]["value"] or True) for p in (F["mga_program"]["provenance"] or F["mga_share"]["provenance"])],
                     fields=["mga_program"], proposed={"action": "accept", "value": None, "rationale": "review only"}, question="Does the MGA/program business change market conduct reporting?"))
    lead = next((e for e in ents if "lead" in (e["relationship"] or "").lower()), None)
    if lead and lead["entity_type"] == "mutual" and any(e["entity_type"] == "holding_company" for e in ents):
        h = next(e for e in ents if e["entity_type"] == "holding_company")
        out.append(D("CONTROL_BASIS", "control", code="D11", severity="medium", title="Mutual company with a stock-style parent", message=f"Roster shows a mutual insurer ('{lead['legal_name']}') with parent '{h['legal_name']}'. Roster control basis: {lead['control_basis']}. Legal to confirm the control basis.",
                     sources=[src(docname("legal_roster"), f"row {lead['row']}", lead["control_basis"]), src(docname("legal_roster"), f"row {h['row']}", h["relationship"])], fields=["entity_type"], proposed={"action": "accept", "value": None, "rationale": "review flag only"}, question="Legal: confirm the control structure (mutual holding company, stock parent, or other)."))
    # combined line limitation (D12)
    thresholds_lines = {e["line"] for e in kb.entry_list() if e.get("size_trigger") and e["size_trigger"].get("level") == "state_line"}
    for lid, spec in kb.vocab["lines"].items():
        if spec.get("combines") and lid in prem.get("line_columns", {}).values() and lid in thresholds_lines and any((r["lines"].get(lid) or 0) > 0 for r in by_state.values()):
            out.append(D("COMBINED_LINE", lid, code="D12", severity="low", title=f"{lid} premium is reported combined ({' + '.join(spec['combines'])})", message="Line-level thresholds that depend on the split cannot be tested precisely; the combined figure is used and the result is marked for review.",
                         sources=[src(docname("dwp_extract"), "column " + lid)], fields=["premium"], proposed={"action": "unknown", "value": None, "rationale": "finance to provide split"}, question=f"Please provide the {lid} split ({' / '.join(spec['combines'])}) by state."))
    for q in profile["open_questions"]: pass
    # attestation vs license
    att = F["attested_nydfs_500"]["value"]
    if att and "NY" not in licensed:
        out.append(D("ATTESTATION_MISMATCH", "nydfs", severity="medium", title="Attested subject to 23 NYCRR 500 but not licensed in NY", message="Stored as an attestation only; the rule engine decides applicability (AI-1).", sources=[src(p["source_document"], p["locator"], True) for p in F["attested_nydfs_500"]["provenance"]], fields=["attested_nydfs_500"]))
    for sc in semantic_checks(profile):
        out.append(D("CONTRADICTION", sc["code"], code=sc["code"], severity="medium", title=sc["message"], message="Contradictory or impossible combination; nothing was coerced. A person must confirm which statement is right.",
                     sources=[src(p["source_document"], p["locator"], F[f]["value"]) for f in sc["fields"] if f in F for p in F[f]["provenance"][:1]], fields=sc["fields"],
                     proposed={"action": "unknown", "value": None, "rationale": "confirm with the source owner"}, question=sc["message"] + " - which is correct?"))
    # basis year (D3 / RC-5)
    ry, by = F["reporting_year"]["value"], F["premium_basis_year"]["value"]
    est = F["reporting_year_premium_estimate"]
    if est["value"] is not None or (ry and by and by != ry - 1):
        out.append(D("BASIS_YEAR", "basis", code="D3", severity="info", status="info", title=f"Premium basis year is FY{by}; a reporting-year estimate was also given",
                     message=("KB size-trigger rules use 'latest filed fiscal year' (KB-8), so FY%s filed premium is used. " % by) + (f"A hedged estimate ({est['value']:,}) exists and is never used for size triggers." if est["value"] else ""),
                     sources=[src(p["source_document"], p["locator"], est["value"]) for p in est["provenance"]] + [src(p["source_document"], p["locator"], by) for p in F["premium_basis_year"]["provenance"]], fields=["premium_basis_year", "reporting_year_premium_estimate"],
                     proposed={"action": "accept", "value": by, "rationale": "KB rule fixes the basis year to the latest filed fiscal year"}, question=f"Confirm that FY{by} filed premium is the basis year to test thresholds against."))
    # open items (RC-7)
    for t, res in sorted(results_by_type.items()):
        for q in res.open_questions:
            if q["topic"] == "market_conduct_data_call":
                out.append(D("OPEN_ITEM", "mc_datacall", code="D9", severity="medium", title="Market conduct data call from an unknown state", message="Related obligations are set to 'Insufficient information' until the state is identified (RC-7).", sources=[src(q["document"], q["locator"], q["raw"][:140])],
                             proposed={"action": "unknown", "value": None, "rationale": "never guess"}, question="Which state sent the market conduct data call?", affects=["open_item:market_conduct_data_call"]))
            elif q["topic"] == "mga_program_review":
                out.append(D("OPEN_ITEM", "mga_q", severity="low", status="info", title="Open question: does the MGA program change market conduct reporting?", message=q["text"], sources=[src(q["document"], q["locator"], q["raw"][:140])]))
    out.sort(key=lambda d: (SEV[d["severity"]], d["code"], d["id"]))
    # ---- follow-ups (FR-34, IN-4)
    follow = []
    for f in REQUIRED:
        if F[f]["value"] is None:
            follow.append({"id": stable_id("fu", f, prefix="Q-", n=6), "field": f, "text": f"The required field '{f}' is not stated in any source. Please provide it.", "answer_type": SCALAR_TYPES.get(f, "str"), "reason": "missing_required"})
    if F["group_affiliation"]["value"] and F["group_premium"]["value"] is None:
        follow.append({"id": stable_id("fu", "group_premium", prefix="Q-", n=6), "field": "group_premium", "text": "Group premium is not stated. Group-level obligations (ORSA/CGAD/GCC) stay 'Insufficient information' until it is provided.", "answer_type": "money", "reason": "group_level_input"})
    for d in out:
        if d["question"] and d["status"] != "info":
            follow.append({"id": stable_id("fu", d["id"], prefix="Q-", n=6), "field": (d["fields"] or [None])[0], "text": d["question"], "answer_type": "text", "reason": "discrepancy", "discrepancy_id": d["id"]})
    seen, uniq = set(), []
    for f in follow:
        if f["id"] not in seen: seen.add(f["id"]); uniq.append(f)
    return out, uniq
