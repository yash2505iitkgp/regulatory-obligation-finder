"""Web app, roles, retention, imports, owners, performance (NFR-1, NFR-5, NFR-7-ish, NFR-10, NFR-11, NFR-13, IN-1..IN-6)."""
import json, threading, time, urllib.request, urllib.error, tempfile
import pytest
from pathlib import Path
from conftest import BENCH, AS_OF, ROOT
from rof.service import Service, Users, Forbidden, require, can
from rof.web import make_server

def files(): return [(p.name, p.read_bytes()) for p in BENCH]

@pytest.fixture()
def svc(tmp_path): return Service(tmp_path, as_of="2026-11-20")

def test_session_flow_and_followup_answers(svc):
    sid = svc.new_session(); cand = svc.upload(sid, files()); assert cand["validation"]["schema_valid"]
    res, _ = svc.confirm_and_analyze(sid, [{"discrepancy_id": d["id"], "action": "accept"} for d in cand["discrepancies"] if d["status"] == "open" and d["proposed"] and d["proposed"]["action"] == "accept"], [])
    assert res["summary"]["obligations_found"] > 30
    res2, diff = svc.answer(sid, [{"field": "rrg_separate_filer", "value": "yes"}])
    assert diff["changed"] and svc.confirmed(sid)["profile_version"] > 2
    out = svc.ask(sid, "Set public company yes"); assert any(x["id"] == "SEC-10K" for x in out["diff"]["changed"] + out["diff"]["added"])
    assert "GOV-ORSA" in svc.ask(sid, "Why does ORSA apply?")["answer"] or "ORSA" in svc.ask(sid, "Why does ORSA apply?")["answer"]

def test_in2_free_text_extracts_then_requires_confirmation(svc):
    sid = svc.new_session()
    p = svc.free_text(sid, "We're Syn Cedar Mutual, Ohio mutual, P&C. Licensed in OH, IN and PA. We write homeowners and commercial auto. FY25 DWP was $620M. We are NOT public. No variable, no AML products.")
    F = p["fields"]; assert F["licensed_states"]["value"] == ["IN", "OH", "PA"] and F["total_dwp"]["value"] == 620_000_000 and F["public_company"]["value"] is False
    assert F["reporting_year"]["value"] is None and any(q["field"] == "reporting_year" for q in p["follow_ups"])   # IN-4: asks, never assumes
    assert p["profile_state"] == "candidate"

def test_in1_in3_form_and_json_csv_import(svc):
    vals = {"legal_entity_name": "Syn Test Mutual", "entity_type": "Mutual", "domiciliary_state": "Ohio", "licensed_states": "OH, IN, NY", "lines_of_business": "HO MP; Comm Auto", "total_dwp": "$620M", "premium_basis_year": "2025", "public_company": "no", "reporting_year": "2027"}
    sid = svc.new_session(); p = svc.upload(sid, [], as_import=vals)
    assert p["fields"]["total_dwp"]["value"] == 620_000_000 and p["fields"]["domiciliary_state"]["value"] == "OH" and not p["follow_ups"]
    sid2 = svc.new_session(); p2 = svc.upload(sid2, [("profile.json", json.dumps(vals).encode())]); assert p2["fields"]["legal_entity_name"]["value"] == "Syn Test Mutual"
    csv = "field,value\n" + "\n".join(f"{k},{v}" for k, v in vals.items() if "," not in v)
    sid3 = svc.new_session(); p3 = svc.upload(sid3, [("profile.csv", csv.encode())]); assert p3["fields"]["reporting_year"]["value"] == 2027
    res, _ = svc.confirm_and_analyze(sid, [], []); assert res["summary"]["obligations_found"] > 10

def test_in6_batch_writes_jsonl(tmp_path, kb):
    from rof.generator import gen
    from rof import cli
    for i, p in enumerate(gen.batch(2, 3, kb, with_packs=True)[1]): gen.write_pack(p, tmp_path / "packs" / f"p{i}")
    out = tmp_path / "o.jsonl"; assert cli.main(["batch", str(tmp_path / "packs"), "--out", str(out)]) == 0
    lines = out.read_text().splitlines(); assert len(lines) == 3 and all("fields" in json.loads(l) for l in lines)

def test_owner_mapping_and_override_logged(svc):
    sid = svc.new_session(); cand = svc.upload(sid, files()); svc.confirm_and_analyze(sid, [], [])
    res, _ = svc.set_owners(sid, {"Controller": "Pat Lee (Controller)"}); assert next(r for r in res["rows"] if r["id"] == "FIN-AS" and r["scope_id"] == "lead")["owner"] == "Pat Lee (Controller)"
    res, diff = svc.override_owner(sid, "TAX-1120PC", "lead", "Tax Group")
    assert next(r for r in res["rows"] if r["id"] == "TAX-1120PC")["owner_overridden"] and any(c["id"] == "TAX-1120PC" for c in diff["changed"])
    audit = [json.loads(l) for l in (svc.dir(sid) / "audit.jsonl").read_text().splitlines()]; assert any("owner override" in (a.get("tag") or "") for a in audit)
    assert all(a["results_hash"] and a["documents"] for a in audit)

class Web:
    """Tiny cookie-aware HTTP client that follows the CSRF protocol like a browser would."""
    def __init__(self, port, token=None): self.port, self.token, self.cookies = port, token, {}
    def call(self, path, data=None, ctype="application/x-www-form-urlencoded", extra=None, bearer=True, csrf=True):
        import re
        headers = {"Content-Type": ctype, **(extra or {})}
        if self.token and bearer: headers["Authorization"] = f"Bearer {self.token}"
        if self.cookies: headers["Cookie"] = "; ".join(f"{k}={v}" for k, v in self.cookies.items())
        if data is not None and csrf and "rof_csrf" in self.cookies and ctype.startswith("application/x-www-form"):
            data = data + (b"&" if data else b"") + f"csrf={self.cookies['rof_csrf']}".encode()
        class NoR(urllib.request.HTTPRedirectHandler):
            def redirect_request(self, *a, **k): return None
        op = urllib.request.build_opener(NoR)
        try: r = op.open(urllib.request.Request(f"http://127.0.0.1:{self.port}{path}", data=data, headers=headers)); st, h, body = r.status, r.headers, r.read()
        except urllib.error.HTTPError as ex: st, h, body = ex.code, ex.headers, ex.read()
        for c in h.get_all("Set-Cookie") or []:
            k, _, v = c.split(";")[0].partition("="); self.cookies[k] = v
        return st, h, body
    def prime(self): self.call("/"); return self

def serve(tmp_path, users=None, as_of="2026-11-20"):
    srv = make_server("127.0.0.1", 0, tmp_path / "d", users, as_of); threading.Thread(target=srv.serve_forever, daemon=True).start(); return srv, srv.server_address[1]

def test_rbac_and_tenant_isolation(tmp_path):
    assert can("viewer", "view") and not can("viewer", "upload") and not can("operator", "settings") and can("admin", "settings")
    with pytest.raises(Forbidden): require("viewer", "confirm")
    up = tmp_path / "users.json"; up.write_text(json.dumps({"users": [Users.make("ann", "operator", "tok-ann"), Users.make("vic", "viewer", "tok-vic"), Users.make("bob", "operator", "tok-bob")]}))
    u = Users(up); assert u.lookup("tok-ann") == ("ann", "operator") and u.lookup("nope") is None and u.lookup("") is None and "tok-ann" not in up.read_text()
    srv, port = serve(tmp_path, up)
    ann, vic, bob = Web(port, "tok-ann").prime(), Web(port, "tok-vic").prime(), Web(port, "tok-bob").prime()
    assert Web(port).call("/")[0] == 401 and Web(port, "bad").call("/")[0] == 401
    assert vic.call("/demo/run", b"x=1")[0] == 403                                   # viewer cannot upload
    s, h, _ = ann.call("/demo/run", b"x=1"); assert s == 303; sid = h["Location"].split("/")[2]
    assert ann.call(f"/s/{sid}/review")[0] == 200 and bob.call(f"/s/{sid}/review")[0] == 404          # other tenant
    assert ann.call(f"/s/{sid}/confirm", b"accept_all=1")[0] == 303
    assert vic.call(f"/s/{sid}/confirm", b"accept_all=1")[0] == 404                  # viewer in another tenant cannot even see it
    assert ann.call(f"/s/{sid}/owners", b"role_Controller=Pat")[0] == 403           # operator lacks the 'settings' permission
    assert ann.call(f"/s/{sid}/file/obligations.xlsx")[0] == 200 and ann.call(f"/s/{sid}/file/..%2f..%2fusers.json")[0] == 404
    st, _, body = ann.call("/"); assert st == 200 and b"AI-assisted, not legal advice" in body
    srv.shutdown()

def test_session_ownership_inside_one_tenant(tmp_path):
    svc = Service(tmp_path, as_of="2026-11-20"); sid = svc.new_session(user="ann", tenant="t")
    svc.authorize(sid, "t", "ann", "operator", "view"); svc.authorize(sid, "t", "root", "admin", "view")
    with pytest.raises(Forbidden): svc.authorize(sid, "t", "bob", "operator", "view")          # not the owner
    with pytest.raises(Forbidden): svc.authorize(sid, "t", "ann", "viewer", "confirm")          # role too weak

def test_web_multipart_upload_and_pages(tmp_path):
    srv, port = serve(tmp_path); w = Web(port).prime(); b = "----ROFBOUND"; body = f'--{b}\r\nContent-Disposition: form-data; name="csrf"\r\n\r\n{w.cookies["rof_csrf"]}\r\n'.encode()
    for n, d in files(): body += f'--{b}\r\nContent-Disposition: form-data; name="files"; filename="{n}"\r\nContent-Type: text/plain\r\n\r\n'.encode() + d + b"\r\n"
    body += f"--{b}--\r\n".encode()
    st, h, _ = w.call("/upload", body, ctype=f"multipart/form-data; boundary={b}"); assert st == 303; loc = h["Location"]
    st, _, page = w.call(loc); page = page.decode(); assert "Extracted profile" in page and "holdings_domicile" in page and "<label>" in page and "lang='en'" in page and "name='csrf'" in page
    assert "quote" in page and "line " in page          # source review: exact line + quoted text for text-derived values
    assert w.call("/form")[0] == 200
    srv.shutdown()

def test_nfr13_session_end_and_retention(tmp_path):
    s = Service(tmp_path, retention_days=1); sid = s.new_session(); s.upload(sid, files()); d = s.dir(sid); assert (d / "uploads").exists()
    s.end_session(sid); assert not d.exists()
    sid2 = s.new_session(); s.upload(sid2, files()); assert s.purge_expired() == []
    assert s.purge_expired(now=time.time() + 3 * 86400) == [sid2] and not s.dir(sid2).exists()
    with pytest.raises(ValueError): s.dir("../x")

def test_nfr1_nfr11_performance(kb):
    from rof.pipeline import ingest_pack
    from rof.confirm import confirm
    from rof.analyze import analyze
    t = time.time(); a = ingest_pack(BENCH, None, kb=kb, now="t"); extract = time.time() - t
    c = confirm(a["profile"], [], [], now="t"); t = time.time(); analyze(c, kb=kb, as_of=AS_OF); rules = time.time() - t
    assert extract <= 30 and rules <= 10                   # NFR-11 / NFR-1 targets (actual figures are ~0.1 s)
    print(f"extraction+reconciliation {extract:.3f}s, analysis {rules:.3f}s")

def test_nfr10_cached_offline_demo_exists_and_matches_a_fresh_run(bench):
    cache = ROOT / "demo_cache"; assert (cache / "report.html").exists() and (cache / "obligations.xlsx").exists()
    cached = json.loads((cache / "results.json").read_text()); assert cached["results_hash"] == bench.res["results_hash"] and "does not constitute legal advice" in (cache / "report.html").read_text()

def test_reminder_offsets_configurable(bench, tmp_path):
    from rof.analyze import analyze, load_settings
    from rof.export import export_ics
    s = load_settings(); s["reminder_offsets_days"] = [60, 3]
    r = analyze(bench.conf, kb=bench.kb, as_of=AS_OF, settings=s); export_ics(r, tmp_path / "o.ics"); t = (tmp_path / "o.ics").read_text()
    assert "TRIGGER:-P60D" in t and "TRIGGER:-P3D" in t and "TRIGGER:-P30D" not in t
