"""Application service used by the web UI (and testable without HTTP): sessions, upload, confirm+analyze, follow-ups,
owner mapping/overrides (FR-18/19), retention and session-end deletion (NFR-13), role-based access (NFR-5)."""
from __future__ import annotations
import datetime as dt, json, secrets, shutil, time, hmac, hashlib
from pathlib import Path
from types import SimpleNamespace
from .util import load_json, write_json
from .kbload import KB
from .pipeline import ingest_pack, import_profile, parse_profile_upload
from .confirm import confirm
from .analyze import analyze, load_settings, audit_entry
from . import chat as chatmod
from . import cli
from . import secure_store
from .llm import make_client, LLMBackend

ROLES = {"viewer": {"view"}, "operator": {"view", "upload", "confirm", "ask", "export"}, "admin": {"view", "upload", "confirm", "ask", "export", "settings", "purge"}}

class Forbidden(Exception): pass

def can(role, action): return action in ROLES.get(role, set())
def require(role, action):
    if not can(role, action): raise Forbidden(f"role '{role}' may not {action}")

class Users:
    """Token -> (user, role). Tokens are stored as SHA-256 hashes in users.json; no users file = open demo mode."""
    def __init__(self, path=None):
        self.path = Path(path) if path else None
        self.map = load_json(self.path)["users"] if self.path and self.path.exists() else None
    @property
    def enabled(self): return self.map is not None
    def lookup(self, token):
        if not self.enabled: return ("demo", "admin")
        h = hashlib.sha256((token or "").encode()).hexdigest()
        for u in self.map:
            if hmac.compare_digest(u["token_sha256"], h): return (u["user"], u["role"])
        return None
    @staticmethod
    def make(user, role, token): return {"user": user, "role": role, "token_sha256": hashlib.sha256(token.encode()).hexdigest()}

class Service:
    def __init__(self, base, kb=None, retention_days=0, as_of=None, llm=None):
        self.llm = llm; self.base = Path(base); self.base.mkdir(parents=True, exist_ok=True); self.kb = kb or KB(); self.retention_days = retention_days; self.as_of = as_of

    # ---- sessions
    def new_session(self, user="demo", tenant="default"):
        sid = secrets.token_hex(6); d = self.dir(sid, tenant); d.mkdir(parents=True)
        write_json(d / "session.json", {"id": sid, "owner": user, "tenant": tenant, "created": time.time(), "state": "new"}); return sid
    def dir(self, sid, tenant="default"):
        if not sid.isalnum(): raise ValueError("bad session id")
        return self.base / tenant / sid
    def meta(self, sid, tenant="default"): return load_json(self.dir(sid, tenant) / "session.json")
    def _state(self, sid, tenant, state):
        m = self.meta(sid, tenant); m["state"] = state; write_json(self.dir(sid, tenant) / "session.json", m)
    def authorize(self, sid, tenant, user, role, action):
        """Every protected action: role must allow it AND the caller must own the session (admins may act within their own tenant)."""
        require(role, action); m = self.meta(sid, tenant)
        if m["owner"] != user and role != "admin": raise Forbidden("this session belongs to another user")
        return m
    def list_sessions(self, tenant="default", user=None):
        out = []
        for d in sorted((self.base / tenant).glob("*/session.json")) if (self.base / tenant).exists() else []:
            m = load_json(d)
            if user in (None, m["owner"]): out.append(m)
        return out

    def _backend(self, d, demo):
        c = make_client(self.llm, cache_path=d / '.llm_cache.json')
        return LLMBackend(c, demo_mode=demo) if c else None

    # ---- intake
    def upload(self, sid, files: list[tuple[str, bytes]], tenant="default", demo=True, type_overrides=None, as_import=None):
        d = self.dir(sid, tenant); up = d / "uploads"; up.mkdir(exist_ok=True); tmp = None
        if as_import is not None:
            art = import_profile(as_import, "form-import", d, kb=self.kb, demo_mode=demo)
        else:
            import tempfile, contextlib
            paths = []; key = secure_store.key_from_env()
            if key:      # encrypted at rest: only ciphertext is kept in the session folder; plaintext lives in a temp dir during extraction only
                tmp = tempfile.TemporaryDirectory()
            for name, data in files:
                nm = Path(name).name
                if key: secure_store.write_encrypted(up / nm, data, key); p = Path(tmp.name) / nm; p.write_bytes(data)
                else: p = up / nm; p.write_bytes(data)
                paths.append(p)
            if len(paths) == 1 and paths[0].suffix.lower() == ".json" or (len(paths) == 1 and paths[0].name.lower().startswith("profile") and paths[0].suffix.lower() == ".csv"):
                art = import_profile(parse_profile_upload(paths[0].name, paths[0].read_bytes()), paths[0].name, d, kb=self.kb, demo_mode=demo)
            else:
                art = ingest_pack(paths, d, kb=self.kb, backend=self._backend(d, demo), demo_mode=demo, type_overrides=type_overrides)
        if tmp is not None: tmp.cleanup()
        self._state(sid, tenant, "review"); return art["profile"]
    def free_text(self, sid, text, tenant="default", demo=True):
        """IN-2: free text is treated as an e-mail style document; extracted values are shown for confirmation before running."""
        if not text.lstrip().lower().startswith(("from:", "to:", "subject:")):
            text = "From: user <user@request.example>\nSubject: free text request\n\n" + text
        return self.upload(sid, [("free_text_request.txt", text.encode())], tenant, demo, type_overrides={"free_text_request.txt": "email"})
    def candidate(self, sid, tenant="default"): return load_json(self.dir(sid, tenant) / "candidate_profile.json")
    def confirmed(self, sid, tenant="default"): return load_json(self.dir(sid, tenant) / "confirmed_profile.json")
    def results(self, sid, tenant="default"): return load_json(self.dir(sid, tenant) / "results.json")

    # ---- confirm + analyze
    def _ns(self, sid, tenant, user, as_of=None):
        d = self.dir(sid, tenant); sp = d / "settings.json"
        return SimpleNamespace(llm=self.llm, kb=None, as_of=(as_of or self.as_of), reporting_year=None, settings=str(sp) if sp.exists() else None, user=user)
    def confirm_and_analyze(self, sid, resolutions, answers, user="demo", tenant="default", as_of=None):
        d = self.dir(sid, tenant); cand = self.candidate(sid, tenant)
        conf = confirm(cand, resolutions, answers, user=user)
        write_json(d / "confirmed_profile.json", conf)
        res, diff = cli._run_analysis(d, self._ns(sid, tenant, user, as_of), profile=conf)
        self._state(sid, tenant, "analyzed"); return res, diff
    def reanalyze(self, sid, profile=None, user="demo", tenant="default", tag="", as_of=None, change=None):
        d = self.dir(sid, tenant); profile = profile or self.confirmed(sid, tenant)
        write_json(d / "confirmed_profile.json", profile)
        return cli._run_analysis(d, self._ns(sid, tenant, user, as_of), profile=profile, tag=tag, change=change)
    def answer(self, sid, answers, resolutions=(), user="demo", tenant="default", as_of=None):
        """FR-34: answers to follow-ups update the confirmed profile and trigger a re-run with a diff (FR-31)."""
        conf = self.confirmed(sid, tenant); new = confirm(conf, list(resolutions), answers, user=user)
        new["profile_version"] = conf["profile_version"] + 1
        return self.reanalyze(sid, new, user, tenant, "follow-up answers", as_of)
    def ask(self, sid, question, user="demo", tenant="default", as_of=None):
        res = self.results(sid, tenant); prof = self.confirmed(sid, tenant); it = chatmod.parse(question, prof, self.kb)
        if it["intent"] == "why": return {"answer": chatmod.answer_why(it["target"], res), "diff": None}
        if it["intent"] == "unknown": return {"answer": "I can answer 'Why does <obligation> apply?', 'Remove <state> <line>', 'Remove state <state>' and 'Set public company yes/no'. Nothing changed.", "diff": None}
        new, log = chatmod.apply_edit(prof, it); res2, diff = self.reanalyze(sid, new, user, tenant, "follow-up edit: " + json.dumps(log), as_of)
        return {"answer": "Profile edited (logged) and the rules were re-run.", "diff": diff}

    # ---- owners (FR-18, FR-19)
    def set_owners(self, sid, mapping: dict, user="demo", tenant="default", as_of=None):
        d = self.dir(sid, tenant); sp = d / "settings.json"; s = load_json(sp) if sp.exists() else {}
        s.setdefault("owners", {}).update({k: v for k, v in mapping.items() if v}); write_json(sp, s)
        return self.reanalyze(sid, None, user, tenant, "owner mapping", as_of)
    def override_owner(self, sid, oid, scope, owner, user="demo", tenant="default", as_of=None):
        d = self.dir(sid, tenant); sp = d / "settings.json"; s = load_json(sp) if sp.exists() else {}
        old = s.setdefault("owner_overrides", {}).get(f"{oid}|{scope}"); s["owner_overrides"][f"{oid}|{scope}"] = owner; write_json(sp, s)
        return self.reanalyze(sid, None, user, tenant, f"owner override {oid}|{scope}: {old} -> {owner}", as_of, change={"type": "owner_override", "key": f"{oid}|{scope}", "old": old, "new": owner, "by": user})

    # ---- retention (NFR-13)
    def end_session(self, sid, tenant="default"):
        """Demo uploads are deleted at session end (audit log is kept only if retention is configured)."""
        d = self.dir(sid, tenant)
        if d.exists(): shutil.rmtree(d)
    def purge_expired(self, now=None):
        if not self.retention_days: return []
        now = now or time.time(); gone = []
        for sj in list(self.base.glob("*/*/session.json")):
            m = load_json(sj)
            if now - m["created"] > self.retention_days * 86400: shutil.rmtree(sj.parent); gone.append(m["id"])
        return gone
