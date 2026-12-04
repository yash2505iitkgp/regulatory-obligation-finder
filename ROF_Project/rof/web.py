"""Standard-library web app: upload -> review/confirm -> results -> follow-ups. No third-party web framework needed.
Run:  python -m rof.web --port 8080 [--data runs/web] [--users users.json]   (users.json enables role-based access)"""
from __future__ import annotations
import argparse, html, json, mimetypes, os, re, secrets, sys, hmac, urllib.parse
from email.parser import BytesParser
from email.policy import HTTP
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from .service import Service, Users, Forbidden, require
from .export import CSS, e
from .util import load_json, PKG
from .merge import SCALAR_TYPES, REQUIRED

MAX_BODY = int(os.environ.get("ROF_MAX_UPLOAD_BYTES", 25_000_000)); MAX_FILES = 20
SECURE_COOKIES = os.environ.get("ROF_SECURE_COOKIES", "") == "1"     # set when served over HTTPS
NAV = "<nav aria-label='Main'><a href='/'>Home</a> · <a href='/form'>Guided form</a> · <a href='/demo/cached'>Offline demo</a></nav>"
PAGE_CSS = CSS + "nav{margin:8px 0}form.inline{display:inline}input,select,textarea,button{font:inherit;padding:4px 6px}button{cursor:pointer}label{display:block;margin:6px 0}.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(260px,1fr));gap:8px}.ok{color:var(--ok)}.skip{position:absolute;left:-999px}.skip:focus{left:8px;top:8px;background:var(--bg);padding:6px;z-index:10}"

def page(title, body, user=None):
    who = f"<small class='mut'>Signed in as {e(user[0])} ({e(user[1])})</small>" if user else ""
    return (f"<!doctype html><html lang='en'><head><meta charset='utf-8'><meta name='viewport' content='width=device-width,initial-scale=1'><title>{e(title)}</title><style>{PAGE_CSS}</style></head>"
            f"<body><a class='skip' href='#main'>Skip to content</a><main id='main'><h1>{e(title)}</h1>{who}{NAV}"
            "<div class='notice' role='note'><b>AI-assisted, not legal advice.</b> Planning aid only; confirm with counsel and the regulator. Demo mode: synthetic data only.</div>" + body + "</main></body></html>").encode()

def review_page(sid, prof):
    F = prof["fields"]; b = [f"<p>Session <code>{e(sid)}</code> · profile {e(prof['profile_id'])} v{prof['profile_version']} · schema valid: <b>{prof['validation']['schema_valid']}</b></p>"]
    if prof["intake"]["rejected_documents"]: b.append("<div class='notice'><b>Rejected (demo mode):</b> " + e("; ".join(f"{r['document']} - {', '.join(r['reasons'])}" for r in prof["intake"]["rejected_documents"])) + "</div>")
    if prof["intake"]["injection_attempts"]: b.append("<div class='notice'><b>Embedded instructions ignored and logged:</b> " + e("; ".join(f"{i['document']} line {i['line']}" for i in prof["intake"]["injection_attempts"])) + "</div>")
    for u in prof["intake"]["unknown_types"]: b.append(f"<div class='notice'>{e(u['question'])}</div>")
    b.append("<form method='post' action='confirm'><h2>1. Extracted profile (confirm before analysis)</h2><table><caption class='mut'>Value, status and source for every field</caption><thead><tr><th>Field</th><th>Value</th><th>Status</th><th>Source</th></tr></thead><tbody>")
    for k, v in sorted(F.items()):
        src = "; ".join(f"{p['source_document']} [{p['locator']}]" + (f" line {p['line']}" if p.get('line') else "") + (f" row {p['row']} col {p['column']}" if p.get('row') else "") + (f" quote “{p['quote']}”" if p.get('quote') else "") + f" ({p['method']})" for p in v["provenance"]) or "-"
        alts = "".join(f"<br><small>also: {e(a['value'])} - {e(a['source_document'])}</small>" for a in v["alternatives"])
        req = " <b title='required'>*</b>" if k in REQUIRED else ""
        b.append(f"<tr><td>{e(k)}{req}</td><td>{e(v['value'])}{alts}</td><td>{e(v['status'])}</td><td><details><summary>{e(src[:50])}…</summary>{e(src)}</details></td></tr>")
    b.append("</tbody></table><h2>2. Discrepancies</h2>")
    open_d = [d for d in prof["discrepancies"] if d["status"] != "info"]
    for d in open_d:
        did = d["id"]; srcs = "".join(f"<li>{e(s['document'])} [{e(s['locator'])}]: <b>{e(s['value'])}</b></li>" for s in d["sources"])
        prop = f"{e(d['proposed']['rationale'])} → <b>{e(d['proposed']['value'])}</b>" if d["proposed"] else "none"
        b.append(f"<fieldset><legend>[{e(d['severity'])}] {e(d['code'])} · {e(d['title'])}</legend><p>{e(d['message'])}</p><ul>{srcs}</ul><p>Proposed: {prop}</p>"
                 f"<label>Action <select name='act_{did}'><option value=''>leave open</option>" + ("<option value='accept'>accept proposed</option>" if d["proposed"] and d["proposed"]["action"] == "accept" else "") +
                 f"<option value='choose'>choose value</option><option value='unknown'>mark as unknown</option></select></label><label>Value (for 'choose') <input name='val_{did}'></label></fieldset>")
    info = [d for d in prof["discrepancies"] if d["status"] == "info"]
    if info: b.append("<details><summary>Informational items (" + str(len(info)) + ")</summary><ul>" + "".join(f"<li>{e(d['code'])}: {e(d['title'])} - {e(d['message'])}</li>" for d in info) + "</ul></details>")
    b.append("<h2>3. Follow-up questions</h2>")
    for q in prof["follow_ups"]:
        if q.get("discrepancy_id"): continue
        b.append(f"<label>{e(q['text'])}<input name='ans_{e(q['field'] or q['id'])}'></label>")
    for q in prof["open_questions"]:
        if q["topic"] == "market_conduct_data_call": b.append("<label>Which state sent the market conduct data call? (state code)<input name='ans_market_conduct_data_call_state' maxlength='2'></label>")
    if any(a.get("entity_type") == "rrg" and a.get("separate_filer") is None for a in prof["affiliates"]):
        b.append("<label>Does the RRG file its own regulatory calendar items?<select name='ans_rrg_separate_filer'><option value=''>unknown</option><option>yes</option><option>no</option></select></label>")
    b.append("<p><label><input type='checkbox' name='accept_all' value='1'> Accept all proposed resolutions (logged as my action)</label></p><button type='submit'>Confirm and run analysis</button></form>")
    return page("Review extracted profile", "".join(b))

def parse_form(body):
    q = urllib.parse.parse_qs(body.decode(), keep_blank_values=True); return {k: v[0] for k, v in q.items()}

def resolutions_from(form, prof):
    res, ans = [], []
    for d in prof["discrepancies"]:
        a = form.get(f"act_{d['id']}", "")
        if form.get("accept_all") and not a and d["proposed"] and d["proposed"]["action"] == "accept" and d["status"] == "open": a = "accept"
        if a: res.append({"discrepancy_id": d["id"], "action": a, "value": form.get(f"val_{d['id']}") or None})
    for k, v in form.items():
        if k.startswith("ans_") and v.strip(): ans.append({"field": k[4:], "value": v.strip()})
    return res, ans

def results_page(sid, svc, tenant, role, extra=""):
    d = svc.dir(sid, tenant); html_ = (d / "report.html").read_text()
    exports = " · ".join(f"<a href='file/{n}'>{n}</a>" for n in ("obligations.xlsx", "obligations.ics", "obligations.pdf", "results.json", "audit.jsonl"))
    bar = (f"<div class='notice'><b>Actions:</b> {exports} · <a href='owners'>Owners</a> · <a href='ask'>Ask a follow-up</a> · <a href='answers'>Answer open questions</a> · <a href='/'>Home</a></div>{extra}")
    return html_.replace("<main>", "<main>" + bar, 1).encode()

class TooLarge(Exception): pass

class H(BaseHTTPRequestHandler):
    svc: Service; users: Users
    def log_message(self, *a): pass
    def _user(self):
        tok = (self.headers.get("Authorization", "").removeprefix("Bearer ").strip() or urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query).get("token", [""])[0]
               or self._cookies().get("rof_token", ""))
        return self.users.lookup(tok)
    def _send(self, code, body, ctype="text/html; charset=utf-8", headers=None):
        headers = dict(headers or {}); nonce = secrets.token_urlsafe(12)
        if ctype.startswith("text/html"):
            t = body.decode("utf-8", "replace")
            tok = getattr(self, "_csrf", None)
            if tok: t = re.sub(r"(<form\b[^>]*method=['\"]post['\"][^>]*>)", lambda m: m.group(1) + f"<input type='hidden' name='csrf' value='{tok}'>", t, flags=re.I)
            t = re.sub(r"<style>", f"<style nonce='{nonce}'>", t); t = re.sub(r"<script>", f"<script nonce='{nonce}'>", t); body = t.encode()
        self.send_response(code); self.send_header("Content-Type", ctype); self.send_header("Content-Length", str(len(body)))
        self.send_header("X-Content-Type-Options", "nosniff"); self.send_header("X-Frame-Options", "DENY"); self.send_header("Referrer-Policy", "no-referrer"); self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Security-Policy", f"default-src 'none'; style-src 'nonce-{nonce}'; style-src-attr 'unsafe-inline'; script-src 'nonce-{nonce}'; img-src 'self' data:; form-action 'self'; base-uri 'none'; frame-ancestors 'none'")
        if SECURE_COOKIES: self.send_header("Strict-Transport-Security", "max-age=31536000")
        for k, v in headers.items():
            if k == "Set-Cookie":
                for c in (v if isinstance(v, list) else [v]): self.send_header("Set-Cookie", c)
            else: self.send_header(k, v)
        self.end_headers(); self.wfile.write(body)
    def _redir(self, to): self._send(303, b"", headers={"Location": to})
    def _body(self):
        n = int(self.headers.get("Content-Length", 0) or 0)
        if n > MAX_BODY: raise TooLarge(f"request body {n:,} bytes exceeds the limit of {MAX_BODY:,}")
        return self.rfile.read(n)
    def _payload(self): return getattr(self, '_cached_body', None) if getattr(self, '_cached_body', None) is not None else self._body()
    def _cookies(self): return dict(c.strip().split("=", 1) for c in self.headers.get("Cookie", "").split(";") if "=" in c)
    def _csrf_ok(self, form_value):
        """Double-submit CSRF check. Requests authenticated by an Authorization header cannot be forged by a browser, so they are exempt."""
        if self.headers.get("Authorization"): return True
        c = self._cookies().get("rof_csrf", ""); v = form_value or self.headers.get("X-CSRF-Token", "")
        return bool(c) and bool(v) and hmac.compare_digest(c, v)
    def do_GET(self): self._handle("GET")
    def do_POST(self): self._handle("POST")
    def _handle(self, method):
        try:
            u = self._user(); url = urllib.parse.urlparse(self.path); path = url.path; q = urllib.parse.parse_qs(url.query)
            if u is None: return self._send(401, page("Sign in required", "<p>Provide a token via an <code>Authorization: Bearer</code> header, or open <code>/?token=…</code> once to set a session cookie.</p>"), headers={"WWW-Authenticate": "Bearer"})
            cook = self._cookies(); csrf = cook.get("rof_csrf") or secrets.token_urlsafe(24); self._csrf = csrf; sc = []
            flags = "; Path=/; HttpOnly; SameSite=Strict" + ("; Secure" if SECURE_COOKIES else "")
            if not cook.get("rof_csrf"): sc.append(f"rof_csrf={csrf}{flags}")
            if "token" in q and self.users.enabled and method == "GET":      # move the token out of the URL into an HttpOnly cookie, then redirect
                sc.append(f"rof_token={q['token'][0]}{flags}"); return self._send(303, b"", headers={"Location": path, "Set-Cookie": sc})
            user, role = u; tenant = "default" if not self.users.enabled else user
            parts = [p for p in path.split("/") if p]; hdr = {"Set-Cookie": sc} if sc else None
            if method == "POST" and not (parts == ["upload"]):     # multipart upload checks its own csrf part
                raw = self._body(); form = parse_form(raw) if "multipart" not in self.headers.get("Content-Type", "") else {}
                if not self._csrf_ok(form.get("csrf")): return self._send(403, page("Request blocked", "<p>Missing or invalid CSRF token. Reload the page and try again.</p>"), headers=hdr)
                self._cached_body = raw
            if not parts and method == "GET": return self._home(u, tenant, hdr)
            if parts == ["form"]: return self._form(method, u, tenant)
            if parts == ["upload"] and method == "POST": return self._upload(u, tenant)
            if parts == ["demo", "cached"]: return self._send(200, (PKG.parent / "demo_cache" / "report.html").read_bytes()) if (PKG.parent / "demo_cache" / "report.html").exists() else self._send(404, page("Offline demo", "<p>No cached run is installed. Run <code>python -m rof cache-demo</code>.</p>"))
            if parts == ["demo", "run"] and method == "POST": return self._upload(u, tenant, demo_pack=True)
            if len(parts) >= 2 and parts[0] == "s": return self._session(method, parts[1], parts[2:], u, tenant)
            self._send(404, page("Not found", "<p>No such page.</p>"))
        except TooLarge as ex: self._send(413, page("Too large", f"<p>{e(ex)}</p>"))
        except Forbidden as ex: self._send(403, page("Forbidden", f"<p>{e(ex)}</p>"))
        except (FileNotFoundError, KeyError, ValueError) as ex: self._send(404, page("Not found", f"<p>{e(ex)}</p>"))
        except Exception as ex: self._send(500, page("Error", f"<p>{e(type(ex).__name__)}</p>"))     # no internal details leaked
    def _home(self, u, tenant, hdr):
        user, role = u
        ss = "".join(f"<li><a href='/s/{m['id']}/'>{m['id']}</a> - {e(m['state'])}</li>" for m in self.svc.list_sessions(tenant, None if role == "admin" else user))
        body = ("<h2>Start a run</h2><form method='post' action='/upload' enctype='multipart/form-data'><label>Source documents (CSV/TXT) or a profile JSON/CSV<input type='file' name='files' multiple required></label>"
                "<button>Upload and extract</button></form><h3>Or paste free text (IN-2)</h3><form method='post' action='/upload' enctype='multipart/form-data'><label>Request text<textarea name='freetext' rows='6' cols='80' placeholder='We are Syn Cedar Mutual, Ohio mutual P&amp;C. Licensed in OH, IN. FY25 DWP was $620M. We are NOT public.'></textarea></label><button>Extract</button></form>"
                "<form method='post' action='/demo/run'><button>Run the BENCH-001 sample pack</button></form><h2>Sessions</h2><ul>" + (ss or "<li class='mut'>none yet</li>") + "</ul>")
        self._send(200, page("Regulatory Obligation Finder", body, u), headers=hdr)
    def _form(self, method, u, tenant):
        if method == "GET":
            rows = "".join(f"<label>{e(f)}{' *' if f in REQUIRED else ''} <input name='{f}'></label>" for f in SCALAR_TYPES if f not in ("employees", "group_affiliates_text"))
            return self._send(200, page("Guided form (IN-1)", f"<p>Enter what you know; leave unknown fields empty (they stay null and generate follow-up questions). Lists: comma separated. Booleans: yes/no.</p><form method='post' action='/form'><div class='grid'>{rows}</div><button>Extract and review</button></form>", u))
        require(u[1], "upload"); vals = {k: v for k, v in parse_form(self._payload()).items() if v.strip()}
        sid = self.svc.new_session(u[0], tenant); self.svc.upload(sid, [], tenant, as_import=vals); self._redir(f"/s/{sid}/review")
    def _upload(self, u, tenant, demo_pack=False):
        require(u[1], "upload"); sid = self.svc.new_session(u[0], tenant)
        if demo_pack:
            files = [(p.name, p.read_bytes()) for p in sorted((PKG.parent / "samples_bench001").glob("*"))]; self.svc.upload(sid, files, tenant)
        else:
            ct = self.headers.get("Content-Type", ""); msg = BytesParser(policy=HTTP).parsebytes(b"Content-Type: " + ct.encode() + b"\r\n\r\n" + self._body())
            files, text, tok = [], None, None
            for part in msg.iter_parts():
                nm = part.get_param("name", header="content-disposition")
                if nm == "csrf": tok = part.get_content().strip()
                if nm == "freetext": text = part.get_content() if part.get_content_type().startswith("text") else part.get_payload(decode=True).decode()
                elif part.get_filename(): files.append((part.get_filename(), part.get_payload(decode=True)))
            if not self._csrf_ok(tok): self.svc.end_session(sid, tenant); raise Forbidden("Missing or invalid CSRF token")
            if len(files) > MAX_FILES: self.svc.end_session(sid, tenant); raise TooLarge(f"at most {MAX_FILES} files per upload")
            if text and text.strip(): self.svc.free_text(sid, text, tenant)
            elif files: self.svc.upload(sid, files, tenant)
            else: raise ValueError("nothing uploaded")
        self._redir(f"/s/{sid}/review")
    def _session(self, method, sid, rest, u, tenant):
        user, role = u; d = self.svc.dir(sid, tenant)
        if not d.exists(): raise FileNotFoundError("unknown session")
        act = rest[0] if rest else ""
        self.svc.authorize(sid, tenant, user, role, "view")      # owner (or admin) check on EVERY session route; per-action role checks follow
        if act == "review": require(role, "view"); return self._send(200, review_page(sid, self.svc.candidate(sid, tenant)))
        if act == "confirm" and method == "POST":
            require(role, "confirm"); cand = self.svc.candidate(sid, tenant); res, ans = resolutions_from(parse_form(self._payload()), cand)
            self.svc.confirm_and_analyze(sid, res, ans, user, tenant); return self._redir(f"/s/{sid}/")
        if act == "file" and len(rest) == 2:
            require(role, "export"); p = d / Path(rest[1]).name
            if not p.exists(): raise FileNotFoundError(rest[1])
            return self._send(200, p.read_bytes(), mimetypes.guess_type(p.name)[0] or "application/octet-stream", {"Content-Disposition": f"attachment; filename={p.name}"})
        if act == "owners":
            if method == "POST": require(role, "settings"); m = parse_form(self._payload()); ov = {k[3:]: v for k, v in m.items() if k.startswith("ov_") and v}; self.svc.set_owners(sid, {k[5:]: v for k, v in m.items() if k.startswith("role_")}, user, tenant); [self.svc.override_owner(sid, *k.split("|"), v, user, tenant) for k, v in ov.items()]; return self._redir(f"/s/{sid}/")
            res = self.svc.results(sid, tenant); roles = sorted({r["owner_role"] for r in res["rows"]})
            body = "<p>Map roles to named people or groups (FR-18). Suggestions from the legacy calendar (names only) are shown when available.</p><form method='post'>" + "".join(f"<label>{e(r)} <input name='role_{e(r)}'></label>" for r in roles) + "<h2>Override one obligation (FR-19, logged)</h2><table><thead><tr><th>Obligation</th><th>Scope</th><th>Current owner</th><th>New owner</th></tr></thead><tbody>" + "".join(f"<tr><td>{e(r['name'])}</td><td>{e(r['scope_name'])}</td><td>{e(r['owner'])}</td><td><input aria-label='New owner for {e(r['name'])}' name='ov_{e(r['id'])}|{e(r['scope_id'])}'></td></tr>" for r in res["rows"]) + "</tbody></table><button>Save</button></form>"
            return self._send(200, page("Owners", body, u))
        if act == "ask":
            if method == "POST": require(role, "ask"); q = parse_form(self._payload()).get("q", ""); out = self.svc.ask(sid, q, user, tenant); d_ = out["diff"]; extra = ("<pre>" + e(out["answer"]) + "</pre>" + (f"<p>Changes: +{len(d_['added'])} -{len(d_['removed'])} ~{len(d_['changed'])}</p><ul>" + "".join(f"<li>{e(x['id'])} [{e(x['scope'])}] {e(x.get('changes') or x.get('status'))}</li>" for k in ("added", "removed", "changed") for x in d_[k][:30]) + "</ul>" if d_ else ""))
            else: extra = ""
            return self._send(200, page("Ask a follow-up (FR-30)", f"<form method='post'><label>Question <input name='q' size='60' placeholder='Why does ORSA apply?'></label><button>Ask</button></form>{extra}<p><a href='./'>Back to results</a></p>", u))
        if act == "answers":
            conf = self.svc.confirmed(sid, tenant)
            if method == "POST":
                require(role, "confirm"); f = parse_form(self._payload()); ans = [{"field": k[4:], "value": v} for k, v in f.items() if k.startswith("ans_") and v.strip()]; self.svc.answer(sid, ans, user=user, tenant=tenant); return self._redir(f"/s/{sid}/")
            qs = [q for q in conf["follow_ups"] if not q.get("discrepancy_id")] or []
            body = "<form method='post'>" + "".join(f"<label>{e(q['text'])}<input name='ans_{e(q['field'] or q['id'])}'></label>" for q in qs) + "<label>Market conduct data call state <input name='ans_market_conduct_data_call_state' maxlength='2'></label><label>RRG files its own items (yes/no) <input name='ans_rrg_separate_filer'></label><button>Update profile and re-run</button></form>"
            return self._send(200, page("Open questions", body, u))
        if act == "end" and method == "POST": require(role, "upload"); self.svc.end_session(sid, tenant); return self._redir("/")
        if act == "":
            require(role, "view")
            if not (d / "report.html").exists(): return self._redir(f"/s/{sid}/review")
            return self._send(200, results_page(sid, self.svc, tenant, role, f"<form method='post' action='end'><button>End session and delete uploads (NFR-13)</button></form>" if role != "viewer" else ""))
        raise FileNotFoundError(act)

def make_server(host, port, data, users_path=None, as_of=None, retention_days=0, llm=None):
    H.svc = Service(data, retention_days=retention_days, as_of=as_of, llm=llm); H.users = Users(users_path)
    return ThreadingHTTPServer((host, port), H)

def main(argv=None):
    ap = argparse.ArgumentParser("rof.web"); ap.add_argument("--host", default="127.0.0.1"); ap.add_argument("--port", type=int, default=8080); ap.add_argument("--data", default="runs/web")
    ap.add_argument("--users"); ap.add_argument("--as-of"); ap.add_argument("--retention-days", type=int, default=0); ap.add_argument("--llm", help="optional <=1B model: compatible[:qwen2.5:0.5b] (local Ollama/llama.cpp via ROF_LLM_BASE_URL) or hf[:Qwen/Qwen2.5-0.5B-Instruct]"); a = ap.parse_args(argv)
    srv = make_server(a.host, a.port, a.data, a.users, a.as_of, a.retention_days, a.llm); H.svc.purge_expired()
    print(f"http://{a.host}:{a.port}  (auth {'ON' if H.users.enabled else 'OFF - open demo mode'})")
    try: srv.serve_forever()
    except KeyboardInterrupt: pass
if __name__ == "__main__": main()
