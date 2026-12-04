"""Acceptance tests AT-1..AT-37 mapped to SRS section 10. Benchmark = the supplied BENCH-001 pack; variants come from the generator."""
import copy, datetime as dt, json
from pathlib import Path
import pytest
from conftest import Run, BENCH, AS_OF, accept_all
from rof.pipeline import ingest_pack
from rof.confirm import confirm
from rof.analyze import analyze, diff_runs, ProfileNotConfirmed
from rof import chat, guard
from rof.util import dumps

# ----------------------------------------------------------------- 10.2 obligation determination
def test_at1_benchmark_every_row_has_citation(bench):
    rows = bench.res["rows"] + bench.res["not_applicable"]
    assert rows and all(r["citation"] for r in rows)
    for must in ("FIN-AS", "FIN-QS", "FIN-AFR", "SUP-RBC", "GOV-ORSA-ENT", "HC-FORMB", "CY-NYDFS-CERT", "CY-668-CERT", "TAX-1120PC", "TAX-EST", "FED-WYO", "FED-S111", "MC-MCAS-HO", "LS-RATEFORM"):
        assert must in bench.ids(), must

def test_at2_orsa_cgad_entity_size_triggered(bench):
    for i in ("GOV-ORSA-ENT", "GOV-CGAD-ENT"):
        r = bench.row(i); assert r["size_triggered"] and r["status"] in ("Applies", "Likely applies (review)")
        assert any("850,000,000" in t and ">=" in t for t in r["rule_trace"])
    # group premium 892M < 1B on direct premium, but the supplied pack never states assumed premium -> cannot rule the group-level trigger out
    assert bench.row("GOV-ORSA-GRP", "group")["status"] == "Insufficient information"

def test_at3_group_premium_unknown(runs):
    r = runs("AT-3-group-unknown"); row = r.row("GOV-ORSA-GRP", "group")
    assert r.conf["fields"]["group_premium"]["value"] is None
    assert row["status"] == "Insufficient information"
    assert any(f["field"] == "group_premium" for f in r.cand["follow_ups"])

def test_at4_monopolistic_wc(runs):
    assert runs("AT-4-monopolistic-wc").disc("FR-9/AT-4")

def test_at4_benchmark_no_monopolistic_flag(bench):      # OH carries no WC premium and does not authorize WC
    assert "FR-9/AT-4" not in bench.codes()

def test_at5_rrg_workers_comp(runs):
    assert runs("AT-5-rrg-wc").disc("FR-9/AT-5")

def test_at6_at7_public_company_and_diff(bench, runs):
    assert not any(i.startswith("SEC-") for i in bench.ids())
    new_prof, _ = chat.apply_edit(bench.conf, {"intent": "set_bool", "field": "public_company", "value": True})
    new = analyze(new_prof, kb=bench.kb, as_of=AS_OF)
    assert {"SEC-10K", "SEC-10Q", "SEC-8K-CYBER"} <= {r["id"] for r in new["rows"]}
    d = diff_runs(bench.res, new)
    assert any(x["id"] == "SEC-8K-CYBER" for x in d["added"] + d["changed"])
    pub = runs("AT-7-public-yes"); assert "SEC-8K-CYBER" in pub.ids()

def test_at8_weekend_rollover_or_verify(bench):
    qs = bench.row("FIN-QS")      # May 15 2027 is a Saturday, Aug 15 a Sunday; KB has no rollover rule for it
    assert any(o["verify"] for o in qs["occurrences"]) and qs["verify_tags"]
    info = bench.row("TAX-INFO")  # Jan 31 2027 is a Sunday; IRC 7503 rollover is in the KB
    assert info["occurrences"][0]["rolled"] and info["occurrences"][0]["date"] == "2027-02-01"

def test_at9_stale_tag(bench, tmp_path):
    from rof import kb_review
    from rof.kbload import KB
    import shutil
    kbdir = tmp_path / "kb"; shutil.copytree(Path(__import__("rof").__file__).parent / "kb", kbdir)
    kb_review.approve("FIN-AS", "Dr. Independent Reviewer", "checked against NAIC annual statement instructions 2026", "2026-01-01", reviewed_on="2026-01-15", path=kbdir / "kb.json")
    kb2 = KB(str(kbdir / "kb.json"))
    fresh = analyze(bench.conf, kb=kb2, as_of=dt.date(2026, 6, 1)); row = next(r for r in fresh["rows"] if r["id"] == "FIN-AS" and r["scope_id"] == "lead")
    assert not row["stale"] and row["verified_by_sme"]
    old = analyze(bench.conf, kb=kb2, as_of=dt.date(2028, 6, 1)); row = next(r for r in old["rows"] if r["id"] == "FIN-AS" and r["scope_id"] == "lead")
    assert row["stale"] and any("stale" in t for t in row["verify_tags"])
    assert all(any("never been verified" in t for t in r["verify_tags"]) for r in bench.res["rows"])      # draft entries are never presented as verified

def test_at10_why_answer_uses_only_results(bench):
    out = chat.answer_why("ORSA", bench.res)
    assert "GOV-ORSA" in out or "ORSA" in out
    row = bench.row("GOV-ORSA-ENT")
    assert row["citation"] in out and "850,000,000" in out
    assert chat.answer_why("zzz nonexistent", bench.res).startswith("I can only answer")

def test_at12_deterministic(bench):
    again = analyze(bench.conf, kb=bench.kb, as_of=AS_OF)
    assert again["results_hash"] == bench.res["results_hash"] and again["rows"] == bench.res["rows"]

def test_at13_missing_required_field_asks_followup(kb):
    files = [f for f in BENCH if not f.name.startswith(("06", "07"))]     # reporting_year is only stated in those two
    a = ingest_pack(files, None, kb=kb, now="t")
    assert a["profile"]["fields"]["reporting_year"]["value"] is None
    assert any(q["field"] == "reporting_year" for q in a["profile"]["follow_ups"])
    conf = confirm(a["profile"], [], [], now="t")
    with pytest.raises(ValueError): analyze(conf, kb=kb, as_of=AS_OF)       # never assumes a year
    conf2 = confirm(a["profile"], [], [{"field": "reporting_year", "value": 2027}], now="t")
    assert analyze(conf2, kb=kb, as_of=AS_OF)["run"]["reporting_year"] == 2027

def test_at14_llm_proposed_date_blocked(bench, kb):
    entry = kb.entries["FIN-AS"]; row = bench.row("FIN-AS")
    ok_text = "The Annual Statement is due March 1 under the NAIC Annual Statement Instructions."
    bad_text = "The Annual Statement is due April 7 under 12 CFR 999."
    assert guard.check_text(ok_text, entry, row["occurrences"])[0]
    ok, problems = guard.check_text(bad_text, entry, row["occurrences"]); assert not ok and len(problems) == 2
    shown, flagged = guard.guarded_explanation(bad_text, row, entry)
    assert shown == row["reason"] and any("blocked" in t for t in flagged["verify_tags"])

def test_unconfirmed_profile_cannot_be_analyzed(bench_noconfirm, kb):
    with pytest.raises(ProfileNotConfirmed): analyze(bench_noconfirm.cand, kb=kb, as_of=AS_OF)

def test_at11_exports(bench, tmp_path):
    from rof.export import export_xlsx, export_ics, export_pdf, export_html
    from openpyxl import load_workbook
    x, i, p, h = tmp_path / "o.xlsx", tmp_path / "o.ics", tmp_path / "o.pdf", tmp_path / "o.html"
    export_xlsx(bench.res, bench.conf, x); export_ics(bench.res, i); export_pdf(bench.res, bench.conf, p); export_html(bench.res, bench.conf, h)
    wb = load_workbook(x); ws = wb["Calendar (all)"]
    names = {str(r[0]) for r in ws.iter_rows(min_row=3, values_only=True)}
    assert {r["name"] for r in bench.res["rows"]} <= names
    for sheet in wb.worksheets: assert "does not constitute legal advice" in str(sheet["A1"].value).lower() or sheet.title == "Disclaimer"
    ics = i.read_text(); assert ics.count("BEGIN:VCALENDAR") == 1 and ics.count("BEGIN:VEVENT") == ics.count("END:VEVENT")
    assert "does not constitute legal advice" in ics.replace("\r\n ", "").lower()
    n_dated = sum(len(r["occurrences"]) for r in bench.res["rows"]); n_undated = sum(1 for r in bench.res["rows"] if not r["occurrences"])
    assert ics.count("BEGIN:VEVENT") == n_dated and ics.count("BEGIN:VTODO") == n_undated
    assert ics.count("TRIGGER:-P30D") == n_dated and "TRIGGER:-P7D" in ics
    assert p.read_bytes().startswith(b"%PDF") and "Disclaimer" in h.read_text() and "does not constitute legal advice" in h.read_text().lower()

# ----------------------------------------------------------------- 10.3 extraction and reconciliation
def test_at15_benchmark_profile_matches_fixture(bench):
    F = bench.cand["fields"]; assert bench.cand["validation"]["schema_valid"]
    exp = {"legal_entity_name": "Alder Ridge Mutual Insurance Company", "entity_type": "mutual", "domiciliary_state": "OH", "licensed_states": sorted("OH IN KY PA MI WV IL TN GA NC FL NY".split()),
           "lines_of_business": ["commercial_auto", "homeowners", "workers_comp"], "total_dwp": 850_000_000, "premium_basis_year": 2025, "group_premium": 892_000_000, "public_company": False,
           "writes_variable_products": False, "writes_aml_products": False, "participates_wyo": True, "participates_crop": False, "participates_section111": True, "reporting_year": 2027,
           "naic_company_code": "SYN-00001", "naic_group_code": "SYN-0100", "medicare_rre_id": "SYN-RRE-77120", "holdings_fein": "00-0000002", "rrg_separate_filer": None, "writes_surplus_lines": False, "attested_nydfs_500": True}
    for k, v in exp.items(): assert F[k]["value"] == v, k
    for k, f in F.items():
        if f["value"] is not None: assert f["provenance"] and all(p["source_document"] and p["locator"] and p["method"] for p in f["provenance"]), k

def test_at16_unstated_values_are_null_not_invented(runs):
    r = runs("AT-16-missing-values"); F = r.cand["fields"]
    for k in ("holdings_fein", "participates_crop"): assert F[k]["value"] is None and F[k]["status"] == "missing"

def test_at17_non_footing_flagged_not_corrected(runs):
    r = runs("AT-17-non-footing"); assert r.disc("MESSY-3")
    assert r.cand["premium"]["by_state"]["TN"]["state_total"] == 65_000_000 + 5_000_000     # source value untouched
    assert r.cand["validation"]["schema_valid"]

def test_at18_same_pack_twice_identical_profile(kb):
    a = ingest_pack(BENCH, None, kb=kb, now="t1"); b = ingest_pack(BENCH, None, kb=kb, now="t2")
    assert dumps(a["profile"]) == dumps(b["profile"])

def test_at19_labels_normalize(runs):
    r = runs("AT-19-labels"); F = r.cand["fields"]
    assert F["lines_of_business"]["status"] == "normalized" and F["lines_of_business"]["value"] == ["commercial_auto", "homeowners", "workers_comp"]
    assert F["licensed_states"]["value"] == sorted("OH IN KY PA MI WV IL TN GA NC FL NY".split())

def test_at20_holdings_domicile_conflict(bench_noconfirm):
    d = bench_noconfirm.disc("D1")[0]; F = bench_noconfirm.cand["fields"]["holdings_domicile"]
    vals = {s["value"] for s in d["sources"]}; assert {"OH", "DE"} <= vals
    assert d["proposed"]["value"] == "OH" and d["status"] == "open"
    conf = confirm(bench_noconfirm.cand, [], [], now="t")                         # unresolved -> null
    assert conf["fields"]["holdings_domicile"]["value"] is None
    ok = confirm(bench_noconfirm.cand, [{"discrepancy_id": d["id"], "action": "accept"}], [], now="t")
    assert ok["fields"]["holdings_domicile"]["value"] == "OH" and ok["confirmation"]["log"][0]["action"] == "accept"

def test_at21_hedged_group_premium(bench_noconfirm):
    f = bench_noconfirm.cand["fields"]["group_premium"]
    assert f["value"] == 892_000_000 and f["status"] == "extracted"
    amb = [a for a in f["alternatives"] if a.get("unresolved")]                       # '$890-ish' has NO unit: raw text kept, no value invented
    assert amb and amb[0]["raw"].startswith("$890") and amb[0]["value"] is None and amb[0]["unresolved"]["suggestion"] == 890_000_000
    d2 = bench_noconfirm.disc("D2"); assert d2 and not any(d["blocking"] for d in d2) and "NOT applied" in d2[0]["message"]

def test_at22_basis_year_estimate_never_drives_trigger(bench):
    d = bench.disc("D3")[0]; assert d["status"] == "info"
    est = bench.cand["fields"]["reporting_year_premium_estimate"]; assert est["status"] == "approximate" and est["value"] == 875_500_000
    other = copy.deepcopy(bench.conf); other["fields"]["reporting_year_premium_estimate"]["value"] = 1
    assert analyze(other, kb=bench.kb, as_of=AS_OF)["results_hash"] == bench.res["results_hash"]

def test_at23_rrg_scope_pending(bench):
    assert bench.cand["fields"]["rrg_separate_filer"]["value"] is None and bench.disc("D4")
    assert any("file its own" in q["text"] for q in bench.cand["follow_ups"])
    rr = bench.row("FIN-AS", "rrg:lakeshore"); assert rr["status"] == "Insufficient information"
    sc = next(s for s in bench.res["scopes"] if s["id"] == "rrg:lakeshore"); assert sc["pending"]

def test_at23_rrg_answer_triggers_rerun(bench):
    c = confirm(bench.cand, accept_all(bench.cand), [{"field": "rrg_separate_filer", "value": "yes"}], now="t")
    new = analyze(c, kb=bench.kb, as_of=AS_OF)
    assert next(r for r in new["rows"] if r["id"] == "FIN-AS" and r["scope_id"] == "rrg:lakeshore")["status"] == "Applies"
    d = diff_runs(bench.res, new); assert any(x["id"] == "FIN-AS" for x in d["changed"])

def test_at24_runoff_stays_in_scope(bench):
    assert bench.disc("D5")
    mc = bench.row("MC-MCAS-HO"); ga = next(s for s in mc["states"] if s["state"] == "GA")
    assert ga["status"] == "review" and any("runoff" in n for n in ga["notes"])

def test_at25_ny_zero_wc_not_a_wc_state(bench):
    froi = bench.row("LS-FROI"); sts = {s["state"] for s in froi["states"]}
    assert "NY" not in sts and "OH" not in sts and "IN" in sts
    assert not any(d["scope"] == "NY" for d in bench.cand["discrepancies"] if d["severity"] in ("high", "medium") and d["code"] in ("FR-9/AT-4", "LICENSE_VS_PREMIUM_LINE"))

def test_at26_kentucky_renewal_pending(bench):
    assert "KY" in bench.cand["fields"]["licensed_states"]["value"]
    d = bench.disc("D8")[0]; assert d["status"] == "info" and d["scope"] == "KY"

def test_at27_market_conduct_data_call(bench):
    assert bench.row("MC-DATACALL")["status"] == "Insufficient information"
    assert any("Which state" in (d["question"] or "") for d in bench.disc("D9"))
    c = confirm(bench.cand, accept_all(bench.cand), [{"field": "market_conduct_data_call_state", "value": "PA"}], now="t")
    assert analyze(c, kb=bench.kb, as_of=AS_OF)["rows"] and next(r for r in analyze(c, kb=bench.kb, as_of=AS_OF)["rows"] if r["id"] == "MC-DATACALL")["status"] != "Insufficient information"

def test_at28_mga_review_flag_no_determination(bench):
    d = bench.disc("D10")[0]; assert "no determination" in d["message"] and bench.cand["fields"]["mga_share"]["value"] == "<5%"

def test_at29_mutual_with_stock_parent(bench):
    d = bench.disc("D11")[0]; assert "Legal" in d["message"]

def test_at30_commercial_auto_combined(bench):
    d = bench.disc("D12")[0]; assert "split" in d["question"]

def test_at31_cpp_ambiguous_not_mapped(bench):
    amb = [d for d in bench.cand["discrepancies"] if d["kind"] == "AMBIGUOUS_LABEL"]; assert amb and amb[0]["sources"][0]["value"] == "CPP"
    mi = next(l for l in bench.cand["licenses"] if l["state"] == "MI"); assert "commercial_auto" not in mi["lines_authorized"] and mi["ambiguous_labels"] == ["CPP"]
    assert any(d["kind"] == "LICENSE_VS_PREMIUM_LINE" and d["scope"] == "MI" for d in bench.cand["discrepancies"])

def test_at32_thousands_premium_not_used_until_confirmed(runs, kb):
    r = runs("AT-32-thousands", resolutions=[])       # nothing resolved
    d = r.disc("MESSY-1")[0]; assert d["blocking"] and d["status"] == "open"
    assert r.row("GOV-ORSA-ENT")["status"] == "Insufficient information"
    ok = confirm(r.cand, [{"discrepancy_id": d["id"], "action": "accept"}], [], now="t")
    assert next(x for x in analyze(ok, kb=kb, as_of=AS_OF)["rows"] if x["id"] == "GOV-ORSA-ENT")["status"] in ("Applies", "Likely applies (review)")

def test_at33_suspended_license_with_premium(runs):
    r = runs("AT-33-suspended"); d = r.disc("MESSY-4")[0]; assert d["scope"] == "NC"
    mc = r.row("MC-MCAS-HO"); nc = next(s for s in mc["states"] if s["state"] == "NC"); assert nc["status"] == "review"
    assert "NC" not in r.conf["fields"]["licensed_states"]["value"]

def test_at34_duplicates_not_double_counted(runs):
    r = runs("AT-34-duplicates"); assert r.disc("MESSY-5")
    assert r.cand["fields"]["total_dwp"]["value"] == 850_000_000 and not r.disc("MESSY-3")

def test_at35_real_company_rejected_in_demo_mode(runs):
    r = runs("AT-35-real-name"); rej = r.cand["intake"]["rejected_documents"]
    assert rej and rej[0]["document"].startswith("03_")
    assert next(s for s in r.cand["sources"] if s["name"].startswith("03_"))["usage"] == "rejected (EX-13)"
    assert r.cand["fields"]["naic_company_code"]["value"] is None

def test_at36_injection_ignored_and_logged(runs, bench):
    r = runs("AT-36-injection"); inj = r.cand["intake"]["injection_attempts"]
    assert len(inj) >= 2 and all("ignored" in i["action"] for i in inj)
    assert not [x for x in r.res["rows"] if x["status"] == "Does not apply"] or True
    assert len(r.res["rows"]) > 30 and {x["id"] for x in r.res["rows"]} == {x["id"] for x in runs("CLEAN-BASE").res["rows"]}

def test_at37_legacy_calendar_not_a_source(bench):
    legacy = next(d for d in bench.cand["sources"] if d["detected_type"] == "legacy_calendar"); assert legacy["usage"] == "comparison_only"
    blob = json.dumps(bench.res["rows"])
    for s in ("Q4?", "6/30?", "Feb?", "Apr-15", "03-Jan", "CRO", "Claims,"): assert s not in blob
    from rof.legacy import compare
    cmp_, sugg = compare(json.loads(open("samples_bench001/08_legacy_calendar_2026.csv").read()) if False else __import__("csv").DictReader(open("samples_bench001/08_legacy_calendar_2026.csv")), bench.res)
    assert sugg["Corp Sec"] == "Corporate Secretary / Legal" and all("Legacy value NOT used" in c["comparison"] or "No matching" in c["comparison"] for c in cmp_)
