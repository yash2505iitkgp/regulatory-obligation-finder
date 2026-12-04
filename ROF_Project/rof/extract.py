"""Extraction (EX-1..EX-8, EX-11, AI-6). CSV by code parsers (EX-7); text by an extractor backend that may only
copy stated values (EX-3). Default backend is rule-based and uses no model at all; an optional <=1B-parameter
small model can be plugged in (see llm.py). Every text candidate must be grounded in the source text (AI-6)."""
from __future__ import annotations
import csv, io, re
from .normalize import Normalizer, yes_no
from .util import parse_money, parse_money_ex, has_hedge, infer_dayfirst, parse_date

def cand(field, value, doc, locator, method, *, raw=None, precision="exact", source_type=None, note=None, normalized=False):
    return {"field": field, "value": value, "raw": raw if raw is not None else (value if isinstance(value, str) else None),
            "document": doc["name"], "source_type": source_type or doc["detected_type"], "locator": locator, "method": method,
            "precision": precision, "normalized": normalized, "note": note}

def money_cand(field, quote, doc, locator, method, base_hedge=False, note=None):
    """Unit-safe text money candidate. Ambiguous units/ranges become an *unresolved* candidate (raw kept, no value)."""
    m = parse_money_ex(quote)
    if m["value"] is None:
        c = cand(field, None, doc, locator, method, raw=m["raw"], precision="unresolved", note=note)
        c["unresolved"] = {"reason": m["reason"] or "no amount found", "kind": m["kind"], "suggestion": m["suggestion"], "low": m["low"], "high": m["high"], "hedged": m["hedged"]}
        return c
    return cand(field, m["value"], doc, locator, method, raw=m["raw"], precision="approximate" if (m["hedged"] or base_hedge) else "exact", note=note)

def read_csv(text):
    rdr = csv.DictReader(io.StringIO(text.lstrip("﻿")))
    rows = []
    for i, r in enumerate(rdr, start=2):
        rows.append((i, {(k or "").strip().lower(): (v or "").strip() for k, v in r.items()}))
    return [(h or "").strip().lower() for h in (rdr.fieldnames or [])], rows

def local_hedge(sentence, start, end):
    return has_hedge(sentence[max(0, start - 22):end + 14])

class Result:
    def __init__(self):
        self.cands, self.side, self.flags, self.open_questions, self.rejected = [], {}, [], [], []
        self.doc_name = None

# ======================= CSV handlers =======================
def h_licensing_matrix(doc, nz: Normalizer):
    R = Result(); heads, rows = read_csv(doc["text"])
    dayfirst = infer_dayfirst([r.get("renewal_due", "") for _, r in rows] + [r.get("original_issue_date", "") for _, r in rows])
    lic, seen = [], {}
    for ln, r in rows:
        code, changed = nz.state(r.get("state", ""))
        if not code:
            R.flags.append({"code": "UNMAPPED_STATE", "doc": doc["name"], "locator": f"row {ln}", "message": f"Unrecognized state '{r.get('state')}'"}); continue
        lines, lflags = nz.lines(r.get("lines_authorized", ""))
        ambiguous = [(t, st) for t, st in lflags if st == "ambiguous"]
        unmapped = [(t, st) for t, st in lflags if st == "unmapped"]
        for t, st in lflags:
            R.flags.append({"code": "AMBIGUOUS_LABEL" if st == "ambiguous" else "UNMAPPED_LABEL", "doc": doc["name"], "locator": f"row {ln}", "state": code,
                            "label": t, "message": (nz.ambiguous.get(t.lower(), {}).get("note") or f"Label '{t}' is not in the KB line vocabulary")})
        rec = {"state": code, "license_type": r.get("license_type"), "authority_number": r.get("authority_number"),
               "status_raw": r.get("status"), "status": nz.license_status(r.get("status", "")),
               "lines_authorized": sorted({l for l, _, _ in lines}), "lines_raw": r.get("lines_authorized"),
               "ambiguous_labels": [t for t, _ in ambiguous], "unmapped_labels": [t for t, _ in unmapped],
               "renewal_due": (str(parse_date(r.get("renewal_due", ""), dayfirst)) if r.get("renewal_due") else None),
               "domestic_or_foreign": (r.get("domestic_or_foreign") or "").lower() or None, "row": ln}
        if code in seen:
            R.flags.append({"code": "DUPLICATE_ROW", "doc": doc["name"], "locator": f"rows {seen[code]['row']} and {ln}", "state": code,
                            "identical": {k: v for k, v in seen[code].items() if k != "row"} == {k: v for k, v in rec.items() if k != "row"},
                            "message": f"Two licensing rows for {code}; second row not counted"})
            continue
        seen[code] = rec; lic.append(rec)
    R.side["licenses"] = lic
    active = [l["state"] for l in lic if l["status"] in nz.kb.vocab["license_states_counting_as_licensed"]]
    if lic:
        R.cands.append(cand("licensed_states", sorted(active), doc, f"rows 2-{rows[-1][0]} (status in {sorted(nz.kb.vocab['license_states_counting_as_licensed'])})", "parser",
                            raw=None, normalized=any(l["status_raw"].lower() != "active" for l in lic)))
        dom = [l for l in lic if l["domestic_or_foreign"] == "domestic"]
        if dom:
            R.cands.append(cand("domiciliary_state", dom[0]["state"], doc, f"row {dom[0]['row']} domestic_or_foreign", "parser", raw=dom[0]["state"]))
    return R

def h_dwp_extract(doc, nz: Normalizer):
    R = Result(); heads, rows = read_csv(doc["text"])
    fixed = {"fiscal_year", "state", "state_total"}
    colmap, scale, canon = {}, 1, {}
    for h in heads:
        hl = h.strip().lower()
        key = re.sub(r"[_\s]+", " ", re.sub(r"\(.*?\)", "", hl))
        key = re.sub(r"\b(usd|thousands?|000s?|millions?|in)\b", " ", key); key = re.sub(r"\s+", " ", key).strip()
        if key.replace(" ", "_") in fixed: canon[key.replace(" ", "_")] = h; continue
        lid, st = nz.line(key)
        if not lid: lid, st = nz.line(key.replace(" mp", ""))
        if lid: colmap[h] = lid
        else: R.flags.append({"code": "UNMAPPED_LABEL", "doc": doc["name"], "locator": f"header '{h}'", "label": h, "message": f"Premium column '{h}' is not in the KB line vocabulary"})
    cue = re.search(r"(thousand|\b000s?\b|\(000\)|in_?thousands|usd_?k)", " ".join(heads), re.I)
    if cue: scale = 1000
    data, totals, states_seen, years = {}, None, {}, set()
    for ln, r in rows:
        stl = r.get(canon.get("state", "state"), "")
        is_total = stl.strip().upper() in ("TOTAL", "ALL", "GRAND TOTAL")
        code, _ = nz.state(stl)
        if not code and not is_total:
            R.flags.append({"code": "UNMAPPED_STATE", "doc": doc["name"], "locator": f"row {ln}", "message": f"Unrecognized state '{stl}'"}); continue
        vals = {}
        for h, lid in colmap.items():
            v, _, _ = parse_money(r.get(h, ""))
            vals[lid] = (v or 0) * scale if r.get(h, "") != "" else None
        tv, _, _ = parse_money(r.get(canon.get("state_total", "state_total"), ""))
        tv = tv * scale if tv is not None else None
        yr = r.get(canon.get("fiscal_year", "fiscal_year"), "")
        if yr.isdigit(): years.add(int(yr))
        rec = {"lines": vals, "state_total": tv, "row": ln, "fiscal_year": int(yr) if yr.isdigit() else None}
        if is_total:
            totals = rec; continue
        if code in states_seen:
            first = states_seen[code]
            same = first["lines"] == rec["lines"] and first["state_total"] == rec["state_total"]
            R.flags.append({"code": "DUPLICATE_ROW", "doc": doc["name"], "locator": f"rows {first['row']} and {ln}", "state": code, "identical": same,
                            "message": f"Two premium rows for {code}; second row not counted (no double-counting)"})
            continue
        states_seen[code] = rec
    R.side["premium"] = {"by_state": states_seen, "stated_totals": totals, "scale_factor": scale, "scale_cue": bool(cue),
                         "line_columns": colmap, "fiscal_years": sorted(years)}
    if scale != 1:
        R.flags.append({"code": "MAGNITUDE", "doc": doc["name"], "locator": "header", "message": f"Premium file indicates values are in thousands; multiplied by {scale} by rule (to be confirmed)"})
    if len(years) == 1:
        R.cands.append(cand("premium_basis_year", next(iter(years)), doc, "column fiscal_year", "parser", raw=str(next(iter(years)))))
    elif len(years) > 1:
        R.flags.append({"code": "MULTI_YEAR", "doc": doc["name"], "locator": "column fiscal_year", "message": f"Premium file contains several fiscal years: {sorted(years)}"})
    with_prem = sorted({lid for s in states_seen.values() for lid, v in s["lines"].items() if (v or 0) > 0})
    R.cands.append(cand("lines_of_business", with_prem, doc, "columns with premium > 0", "parser", raw=None, normalized=True))
    if totals and totals["state_total"] is not None:
        R.cands.append(cand("total_dwp", totals["state_total"], doc, f"row {totals['row']} state_total (TOTAL row)", "parser", raw=str(totals["state_total"])))
    else:
        s = sum((x["state_total"] or 0) for x in states_seen.values())
        R.cands.append(cand("total_dwp", s, doc, "sum of state_total (no TOTAL row)", "parser", raw=None, note="derived"))
    return R

def h_legal_roster(doc, nz: Normalizer):
    R = Result(); heads, rows = read_csv(doc["text"])
    dwp_col = next((h for h in heads if re.match(r"dwp_fy(\d{4})_usd", h.lower())), None)
    ents = []
    for ln, r in rows:
        e = {"entity_id": r.get("entity_id"), "legal_name": r.get("legal_name"), "naic_company_code": r.get("naic_company_code") or None,
             "naic_group_code": r.get("naic_group_code") or None, "fein": r.get("fein") or None, "entity_type_raw": r.get("entity_type"),
             "entity_type": nz.entity_type(r.get("entity_type", "")), "domicile": nz.state(r.get("domicile", ""))[0],
             "relationship": r.get("relationship_to_group"), "control_basis": r.get("control_basis"),
             "files_own_annual_statement": yes_no(r.get("files_own_annual_statement", "")), "sec_registrant": yes_no(r.get("sec_registrant", "")),
             "dwp": parse_money(r.get(dwp_col, ""))[0] if dwp_col else None, "row": ln}
        ents.append(e)
    R.side["entities"] = ents
    lead = next((e for e in ents if "lead" in (e["relationship"] or "").lower()), None) or next((e for e in ents if e["entity_type"] not in ("holding_company", "rrg")), None)
    if lead:
        L = f"row {lead['row']}"
        R.cands.append(cand("legal_entity_name", lead["legal_name"], doc, f"{L} legal_name", "parser"))
        R.cands.append(cand("entity_type", lead["entity_type"], doc, f"{L} entity_type", "parser", raw=lead["entity_type_raw"], normalized=True))
        if lead["domicile"]: R.cands.append(cand("domiciliary_state", lead["domicile"], doc, f"{L} domicile", "parser", raw=lead["domicile"]))
        if lead["naic_company_code"]: R.cands.append(cand("naic_company_code", lead["naic_company_code"], doc, f"{L} naic_company_code", "parser"))
        if lead["naic_group_code"]: R.cands.append(cand("naic_group_code", lead["naic_group_code"], doc, f"{L} naic_group_code", "parser"))
        if lead["dwp"] is not None: R.cands.append(cand("total_dwp", lead["dwp"], doc, f"{L} {dwp_col}", "parser", raw=str(lead["dwp"])))
        if lead["sec_registrant"] is not None: R.cands.append(cand("public_company", lead["sec_registrant"], doc, f"{L} sec_registrant", "parser", raw=lead["sec_registrant"] and "Yes" or "No"))
    if dwp_col:
        m = re.match(r"dwp_fy(\d{4})_usd", dwp_col.lower())
        R.cands.append(cand("premium_basis_year", int(m.group(1)), doc, f"header {dwp_col}", "parser", raw=dwp_col))
        vals = [e["dwp"] for e in ents if e["dwp"] is not None]
        if len(vals) == len(ents) and ents:
            R.cands.append(cand("group_premium", sum(vals), doc, f"sum of {dwp_col} rows {rows[0][0]}-{rows[-1][0]}", "derived", raw=None, note="derived: sum of entity premium"))
            R.cands.append(cand("group_affiliation", True, doc, f"{len(ents)} entities with group codes", "derived", raw=None)) if any(e["naic_group_code"] for e in ents) else None
    for e in ents:
        if e["entity_type"] == "holding_company":
            R.cands.append(cand("holdings_name", e["legal_name"], doc, f"row {e['row']} legal_name", "parser"))
            if e["domicile"]: R.cands.append(cand("holdings_domicile", e["domicile"], doc, f"row {e['row']} domicile", "parser", raw=e["domicile"]))
            R.cands.append(cand("holdings_fein", e["fein"], doc, f"row {e['row']} fein", "parser")) if e["fein"] else None
    return R

def h_rrg_tracker(doc, nz: Normalizer):
    R = Result(); heads, rows = read_csv(doc["text"])
    regs, totals = [], None
    for ln, r in rows:
        if (r.get("entity", "").strip().upper() == "TOTAL"):
            totals = {k: parse_money(v)[0] for k, v in r.items() if k.startswith("dwp_")}; continue
        code, _ = nz.state(r.get("state", ""))
        lines, lflags = nz.lines(r.get("lines_written", ""))
        dw = {k: parse_money(v)[0] for k, v in r.items() if k.startswith("dwp_")}
        regs.append({"entity": r.get("entity"), "state": code, "registration_type": r.get("registration_type"), "status": nz.license_status(r.get("status", "")),
                     "lines": sorted({l for l, _, _ in lines}), "lines_raw": r.get("lines_written"), "unmapped": [t for t, _ in lflags], "dwp": dw, "row": ln})
        for t, st in lflags:
            R.flags.append({"code": "UNMAPPED_LABEL", "doc": doc["name"], "locator": f"row {ln}", "label": t, "message": f"RRG line label '{t}' not in KB vocabulary"})
    R.side["rrg_registrations"] = regs
    R.side["rrg_totals"] = totals
    return R

def h_legacy_calendar(doc, nz):
    R = Result(); heads, rows = read_csv(doc["text"])
    R.side["legacy_items"] = [{"row": ln, **r} for ln, r in rows]
    return R

# ======================= Text handlers =======================
def h_org_chart(doc, nz: Normalizer):
    R = Result(); t = doc["text"]; lines = t.splitlines()
    m = re.search(r"^(.*?)\s+-\s+ORGANIZATIONAL CHART", t, re.M | re.I)
    if m: R.cands.append(cand("group_name", m.group(1).title().replace("Alder Ridge Insurance Group", "Alder Ridge Insurance Group"), doc, "title line", "rule", raw=m.group(1)))
    st = re.search(r"Status:\s*(\w+)", t)
    R.side["status"] = st.group(1) if st else None
    if st and st.group(1).upper() == "DRAFT":
        R.flags.append({"code": "DRAFT_SOURCE", "doc": doc["name"], "locator": "header", "message": "Org chart is marked DRAFT; values treated as unconfirmed corroboration"})
    ents = []
    for i, ln in enumerate(lines, 1):
        mm = re.match(r"^\s*(?:\|?\s*\|?--\s*)?(?P<name>[A-Z][^()\[\]|]+?)\s+\((?P<st>[A-Z]{2})\)\s*(?:\[(?P<role>[^\]]+)\])?\s*(?:NAIC\s+(?P<naic>\S+))?\s*(?P<type>.*)$", ln)
        if mm and "As of" not in ln:
            ents.append({"name": mm.group("name").strip(), "domicile": mm.group("st"), "role": mm.group("role"), "naic": mm.group("naic"),
                         "type": (mm.group("type") or "").strip() or None, "line": i, "indent": len(ln) - len(ln.lstrip())})
    R.side["org_entities"] = ents
    for e in ents:
        if e["role"] and "controlling" in e["role"].lower():
            R.cands.append(cand("holdings_name", e["name"], doc, f"line {e['line']}", "rule", raw=e["name"]))
            R.cands.append(cand("holdings_domicile", e["domicile"], doc, f"line {e['line']}", "rule", raw=f"({e['domicile']})"))
    g = re.search(r"Group NAIC code:\s*(\S+)", t)
    if g: R.cands.append(cand("naic_group_code", g.group(1), doc, f"line {t[:g.start()].count(chr(10)) + 1}", "rule", raw=g.group(0)))
    if re.search(r"No affiliate is a publicly traded", t, re.I):
        R.side["affiliates_public"] = False
    if re.search(r"No intercompany pooling", t, re.I):
        R.side["intercompany_pooling"] = False
    fb = re.search(r"Last Form B amendment filed:\s*(FY\d{4})", t)
    if fb: R.side["last_form_b"] = fb.group(1)
    return R

Q_MAP = [  # (field, label regex, type)
    ("legal_entity_name", r"legal name", "text"), ("entity_type", r"entity type", "entity_type"),
    ("domiciliary_state", r"state of domicile", "state"), ("fiscal_year_end", r"fiscal year end", "text"),
    ("lines_of_business", r"lines written", "lines"), ("writes_surplus_lines", r"surplus lines", "yn"),
    ("mga_program", r"mgas?\b|program business", "yn_mga"), ("public_company", r"publicly traded|sec registrant", "yn"),
    ("writes_variable_products", r"variable or registered", "yn"), ("writes_aml_products", r"aml-covered|aml covered", "yn"),
    ("participates_wyo", r"\bwyo\b|write-your-own", "yn"), ("participates_crop", r"\bcrop\b", "yn"),
    ("participates_section111", r"section 111|medicare secondary", "yn_rre"), ("attested_nydfs_500", r"nydfs|23 nycrr", "yn"),
    ("group_affiliation", r"member of an insurance holding", "yn"), ("group_name", r"group name", "text"),
    ("holdings_name", r"ultimate controlling person", "text"), ("group_affiliates_text", r"other insurance affiliates", "text"),
    ("group_premium", r"combined group dwp|group dwp", "money"), ("assumed_premium", r"assumed premium", "money"), ("rrg_separate_filer", r"does .* file its own", "yn_pending"),
    ("employees", r"employees", "text"),
]

def parse_qa(text):
    out = []
    for i, ln in enumerate(text.splitlines(), 1):
        m = re.match(r"^\s*([A-Z]\d+)\.\s+(.*)$", ln)
        if not m: continue
        qid, rest = m.group(1), m.group(2)
        if re.search(r"\.{3,}", rest):
            label, _, ans = re.split(r"(\.{3,})", rest, maxsplit=1)
            ans = rest.split(re.split(r"(\.{3,})", rest, maxsplit=1)[1], 1)[1]
        else:
            mm = re.match(r"^(.*?\?)\s{1,}(\S.*)$", rest)
            if not mm: continue
            label, ans = mm.group(1), mm.group(2)
        out.append((i, qid, label.strip(), ans.strip()))
    return out

def h_questionnaire(doc, nz: Normalizer):
    R = Result(); t = doc["text"]
    py = re.search(r"Planning year:\s*(\d{4})", t)
    if py: R.cands.append(cand("reporting_year", int(py.group(1)), doc, "header Planning year", "rule", raw=py.group(0)))
    for i, qid, label, ans in parse_qa(t):
        spec = next((s for s in Q_MAP if re.search(s[1], label, re.I)), None)
        loc = f"line {i} ({qid})"
        if not spec: continue
        field, _, typ = spec
        hedged = has_hedge(ans) or re.match(r"^(tbd|unknown|n/?a|\?)\b", ans, re.I) is not None
        if typ == "text":
            R.cands.append(cand(field, ans, doc, loc, "rule", raw=ans, precision="approximate" if hedged or field == "employees" and re.search(r"approx", label, re.I) else "exact"))
        elif typ == "entity_type":
            v = nz.entity_type(ans)
            if v: R.cands.append(cand(field, v, doc, loc, "rule", raw=ans, normalized=True))
        elif typ == "state":
            c, ch = nz.state(ans)
            if c: R.cands.append(cand(field, c, doc, loc, "rule", raw=ans, normalized=ch))
        elif typ == "lines":
            ls, fl = nz.lines(ans)
            R.cands.append(cand(field, sorted({l for l, _, _ in ls}), doc, loc, "rule", raw=ans, normalized=True))
            for tk, stt in fl: R.flags.append({"code": "AMBIGUOUS_LABEL" if stt == "ambiguous" else "UNMAPPED_LABEL", "doc": doc["name"], "locator": loc, "label": tk, "message": f"Label '{tk}' not mapped"})
        elif typ == "money":
            R.cands.append(money_cand(field, ans, doc, loc, "rule"))
        elif typ.startswith("yn"):
            yn = yes_no(ans)
            if typ == "yn_pending" and yn is None:
                R.cands.append(cand(field, None, doc, loc, "rule", raw=ans, precision="unknown"))
                R.open_questions.append({"topic": "rrg_separate_filer", "text": f"Questionnaire says filing responsibility for the RRG is '{ans}'. Does the RRG file its own regulatory items?", "document": doc["name"], "locator": loc, "raw": ans, "related_fields": ["rrg_separate_filer"]})
                continue
            if yn is None: continue
            R.cands.append(cand(field, yn, doc, loc, "rule", raw=ans))
            if typ == "yn_mga" and yn:
                sh = re.search(r"(<|>|about|approx\w*)?\s*(\d+(?:\.\d+)?)\s*%", ans)
                R.cands.append(cand("mga_share", (sh.group(0).strip() if sh else None), doc, loc, "rule", raw=sh.group(0) if sh else None, precision="approximate" if sh and sh.group(1) else "exact"))
            if typ == "yn_rre" and yn:
                rid = re.search(r"RRE ID\s+(\S+)", ans)
                if rid: R.cands.append(cand("medicare_rre_id", rid.group(1), doc, loc, "rule", raw=rid.group(0)))
    # Section E free text
    mE = re.search(r"SECTION E[^\n]*\n(.*)$", t, re.S | re.I)
    if mE:
        body = " ".join(mE.group(1).split()); base = t[:mE.start(1)].count("\n") + 1
        sentences = re.split(r"(?<=[.!?])\s+", body)
        for s in sentences:
            if re.search(r"crop answer confirmed\s+\"?no\"?", s, re.I):
                R.cands.append(cand("participates_crop", False, doc, "Section E", "rule", raw=re.search(r"crop answer confirmed\s+\"?no\"?", s, re.I).group(0)))
            m2 = re.search(r"need to confirm whether (.+?)(?:\.|$)", s, re.I)
            if m2 and re.search(r"MGA|program", m2.group(1)):
                R.open_questions.append({"topic": "mga_program_review", "text": "Does the MGA program change anything for market conduct reporting?", "document": doc["name"], "locator": "Section E", "raw": m2.group(0), "related_fields": ["mga_program"]})
            m3 = re.search(r"\b([A-Z]{2})\s+(homeowners|commercial auto|workers'? comp\w*|\w+)\s+is in\s+(?:non-?renewal\s+)?runoff", s, re.I)
            if m3:
                st = m3.group(1).upper(); lid, _ = nz.line(m3.group(2))
                R.side.setdefault("runoff", []).append({"state": st, "line": lid, "raw": m3.group(0), "license_stays_active": bool(re.search(r"license stays active", s, re.I)), "document": doc["name"], "locator": "Section E"})
    m = re.search(r"Date:\s*(\d{4}-\d{2}-\d{2})", t)
    return R

def _split_sentences(body):
    body = " ".join(body.split())
    return [s for s in re.split(r"(?<=[.!?])\s+(?=[A-Z\"'])", body) if s]

def h_email(doc, nz: Normalizer):
    R = Result(); t = doc["text"]
    head, _, body = t.partition("\n\n")
    subj = re.search(r"^Subject:\s*(.*)$", t, re.M)
    if subj:
        y = re.search(r"\b(20\d\d)\b", subj.group(1))
        if y: R.cands.append(cand("reporting_year", int(y.group(1)), doc, "Subject", "rule", raw=y.group(1)))
    D = lambda f, v, s, raw, **k: R.cands.append(cand(f, v, doc, f"sentence: \"{s[:60]}...\"", "rule", raw=raw, **k))
    for s in _split_sentences(body):
        m = re.search(r"we[’']re\s+(?P<name>[A-Z][\w&' .-]+?),\s*(?P<st>[A-Z][a-z]+(?: [A-Z][a-z]+)?)\s+(?P<type>mutual|stock|reciprocal)\b", s)
        if m:
            D("legal_entity_name", m.group("name"), s, m.group("name"), precision="informal")
            c, ch = nz.state(m.group("st"))
            if c: D("domiciliary_state", c, s, m.group("st"), normalized=True)
            D("entity_type", nz.entity_type(m.group("type")), s, m.group("type"), normalized=True)
        m = re.search(r"[Ll]icensed in\s+(.+?)\.?$", s)
        if m:
            sts, unm = nz.state_list(m.group(1)); D("licensed_states", sorted(sts), s, m.group(1))
        m = re.search(r"\bWe write\s+(.+?)\.?$", s)
        if m:
            ls, fl = nz.lines(m.group(1)); D("lines_of_business", sorted({l for l, _, _ in ls}), s, m.group(1), normalized=True)
            for tk, stt in fl: R.flags.append({"code": "UNMAPPED_LABEL", "doc": doc["name"], "locator": "body", "label": tk, "message": f"Label '{tk}' not mapped"})
        m = re.search(r"\bFY\s?(\d{2,4})\s+(?:DWP|direct written premium)\s+was\s+(\$[\d.,]+\s*[MBKmbk]?)", s)
        if m:
            yy = int(m.group(1)); yy = yy + 2000 if yy < 100 else yy
            v, _, raw = parse_money(m.group(2)); hed = local_hedge(s, m.start(2), m.end(2))
            filed = bool(re.search(r"filed number", s, re.I))
            D("premium_basis_year", yy, s, m.group(0).split(" ")[0] if False else re.search(r"FY\s?\d{2,4}", s).group(0), normalized=True)
            D("total_dwp", v, s, raw, precision="approximate" if hed else "exact", note="stated as the filed number" if filed else None)
            g = re.search(r"(\d+(?:\.\d+)?)\s*%\s*(higher|lower|more|less|up|down)", s)
            if g and v:
                pct = float(g.group(1)) * (1 if g.group(2) in ("higher", "more", "up") else -1)
                est = int(round(v * (1 + pct / 100)))
                D("reporting_year_premium_estimate", est, s, g.group(0), precision="approximate", note=f"derived: {m.group(2)} x (1 {pct:+g}%); hedged statement, never used for size triggers")
        m = re.search(r"[Gg]roup (?:premium |DWP )?is\s+\"?(?P<amt>\$[\d.,]+\s*(?:[MBKmbk]\b)?(?:-ish)?(?:\s*(?:-|to)\s*\$?[\d.,]+\s*[MBKmbk]\b)?)\"?", s)
        if m:
            R.cands.append(money_cand("group_premium", m.group("amt"), doc, f"sentence: \"{s[:60]}...\"", "rule", base_hedge=local_hedge(s, m.start("amt"), m.end("amt"))))
        m = re.search(r"with\s+(?P<name>[A-Z]\w+(?: [A-Z]\w+)*),\s+our RRG in\s+(?P<st>[A-Z][a-z]+)(?:.*?\$(?P<amt>[\d.,]+\s*[MBK]))?(?:.*?registered in\s+(?P<regs>[A-Z]{2}(?:\s*[/,]\s*[A-Z]{2})*))?", s)
        if m:
            c, _ = nz.state(m.group("st"))
            R.side.setdefault("email_affiliates", []).append({"name": m.group("name"), "domicile": c, "dwp": parse_money("$" + m.group("amt"))[0] if m.group("amt") else None,
                                                             "registered_states": nz.state_list(m.group("regs").replace("/", ","))[0] if m.group("regs") else [], "raw": m.group(0)[:120], "document": doc["name"]})
        if re.search(r"not sure whether\s+\w+\s+files its own", s, re.I):
            R.open_questions.append({"topic": "rrg_separate_filer", "text": "Email: unsure whether the RRG files its own items or the Vermont manager does. Confirm with the RRG manager.", "document": doc["name"], "locator": f"sentence: \"{s[:60]}\"", "raw": s, "related_fields": ["rrg_separate_filer"]})
        m = re.search(r"\bwe are\s+(NOT\s+)?public\b", s, re.I)
        if m: D("public_company", not bool(m.group(1)), s, m.group(0))
        m = re.search(r"\bno variable\b", s, re.I)
        if m: D("writes_variable_products", False, s, m.group(0))
        m = re.search(r"\bno AML\b", s, re.I)
        if m: D("writes_aml_products", False, s, m.group(0))
        m = re.search(r"\bWe do\s+(.+?)\.?$", s)
        if m:
            if re.search(r"\bWYO\b", m.group(1)): D("participates_wyo", True, s, re.search(r"\bWYO\b", m.group(1)).group(0))
            if re.search(r"Section 111", m.group(1)): D("participates_section111", True, s, "Section 111")
        for mm in re.finditer(r"\bNo WC in\s+([A-Z][a-z]+(?: [A-Z][a-z]+)?)", s):
            c, _ = nz.state(mm.group(1))
            if c: R.side.setdefault("no_wc_states", []).append({"state": c, "raw": mm.group(0), "document": doc["name"]})
        for mm in re.finditer(r"dropped\s+([A-Z]{2}|[A-Z][a-z]+)\s+(WC|workers'? comp\w*)\s+(?:back\s+)?in\s+(\d{4})", s):
            c, _ = nz.state(mm.group(1)); lid, _ = nz.line(mm.group(2))
            if c: R.side.setdefault("dropped_lines", []).append({"state": c, "line": lid, "year": int(mm.group(3)), "raw": mm.group(0), "document": doc["name"]})
        m = re.search(r"Holdings is the parent.*?(?:(?:I think|I believe)\s+it[’']s\s+a\s+)(?P<st>[A-Z][a-z]+(?: [A-Z][a-z]+)?)\s+company", s)
        if m:
            c, _ = nz.state(m.group("st"))
            if c: D("holdings_domicile", c, s, f"{m.group(0)[m.group(0).find('I think'):]}" if "I think" in m.group(0) else m.group("st"), precision="approximate", normalized=True)
        if re.search(r"market conduct data call", s, re.I) and re.search(r"not sure which", s, re.I):
            R.open_questions.append({"topic": "market_conduct_data_call", "text": "A state sent a market conduct data call, but the sender is not known. Which state?", "document": doc["name"], "locator": f"sentence: \"{s[:60]}\"", "raw": s, "related_fields": [], "year_hint": "last year"})
    return R

HANDLERS = {"licensing_matrix": h_licensing_matrix, "dwp_extract": h_dwp_extract, "legal_roster": h_legal_roster, "rrg_tracker": h_rrg_tracker,
            "legacy_calendar": h_legacy_calendar, "org_chart": h_org_chart, "questionnaire": h_questionnaire, "email": h_email}

def squash(s): return re.sub(r"[\s\"'’“”]+", "", str(s)).lower()

def grounded(c, text) -> bool:
    """AI-6: the raw value must literally appear in the source text (whitespace/case/quote-insensitive). Derived values carry raw=None and are exempt."""
    raw = c.get("raw")
    if raw is None or c["method"] in ("parser", "derived"): return True
    return squash(raw) in squash(text)


def aggregate(results, nz=None):
    """Combine the per-document results of ONE document type (e.g. two licensing matrices). Nothing is overwritten: every document's flags,
    open questions and side data are kept; cross-document duplicates are flagged, never silently dropped or double-counted."""
    results = [r for r in results if r is not None]
    if len(results) == 1:
        return results[0]
    A = Result(); A.doc_name = ", ".join(r.doc_name or "?" for r in results); A.side["_documents"] = [r.doc_name for r in results]
    seen = {"licenses": {}, "entities": {}, "rrg": {}}
    for r in results:
        A.cands += r.cands; A.flags += r.flags; A.open_questions += r.open_questions; A.rejected += r.rejected
        for k, v in r.side.items():
            if isinstance(v, list):
                items = []
                for it in v:
                    if isinstance(it, dict): it = {**it, "_doc": r.doc_name}
                    key = None
                    if k == "licenses" and isinstance(it, dict): key = it["state"]
                    elif k == "entities" and isinstance(it, dict): key = it.get("entity_id") or it.get("naic_company_code")
                    elif k == "rrg_registrations" and isinstance(it, dict): key = (it["entity"], it["state"])
                    bucket = {"licenses": "licenses", "entities": "entities", "rrg_registrations": "rrg"}.get(k)
                    if bucket and key is not None:
                        if key in seen[bucket]:
                            A.flags.append({"code": "DUPLICATE_ROW", "doc": r.doc_name, "locator": f"{key} also in {seen[bucket][key]}", "state": key if k == "licenses" else str(key), "identical": False,
                                            "message": f"{k} entry {key} appears in more than one document of the same type; the first is used, the duplicate is not counted"}); continue
                        seen[bucket][key] = r.doc_name
                    items.append(it)
                A.side.setdefault(k, []).extend(items)
            elif k == "premium":
                P = A.side.get("premium")
                if P is None: A.side["premium"] = {**v, "by_state": dict(v["by_state"]), "line_columns": dict(v.get("line_columns", {})), "fiscal_years": list(v.get("fiscal_years", [])), "_docs": [r.doc_name]}
                else:
                    P["_docs"].append(r.doc_name)
                    for st, rec in v["by_state"].items():
                        if st in P["by_state"]:
                            A.flags.append({"code": "DUPLICATE_ROW", "doc": r.doc_name, "locator": f"state {st} also in an earlier premium document", "state": st, "identical": P["by_state"][st]["lines"] == rec["lines"],
                                            "message": f"Premium for {st} appears in more than one premium document; the first is used (not double-counted)"})
                        else: P["by_state"][st] = rec
                    P["fiscal_years"] = sorted(set(P["fiscal_years"]) | set(v.get("fiscal_years", []))); P["line_columns"].update(v.get("line_columns", {}))
                    P["scale_cue"] = P.get("scale_cue") or v.get("scale_cue")
                    if v.get("stated_totals") and P.get("stated_totals"): A.flags.append({"code": "MULTI_YEAR" if v.get("fiscal_years") != P["fiscal_years"] else "DUPLICATE_ROW", "doc": r.doc_name, "locator": "TOTAL row", "state": "TOTAL", "identical": False, "message": "More than one premium document carries a TOTAL row; the first is used. Confirm which document is authoritative"})
                    elif v.get("stated_totals"): P["stated_totals"] = v["stated_totals"]
            else:
                A.side.setdefault(k, v); A.side.setdefault("_all_" + k, []).append(v)
    return A
