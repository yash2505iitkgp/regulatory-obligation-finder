"""Step 0 intake (SRC-2..SRC-4, SRC-6, EX-13, EX-14): detect type from content, hash, scan for injected instructions, demo-mode guard."""
from __future__ import annotations
import csv, io, re, datetime as dt
from pathlib import Path
from .util import sha256_bytes, load_json, PKG
from .kbload import load_config

MAX_BYTES = 5_000_000
ALLOWED_EXT = {".csv", ".txt"}
MAGIC = {b"%PDF": "PDF", b"PK\x03\x04": "ZIP/Office", b"\x89PNG": "PNG image", b"MZ": "executable", b"\x7fELF": "executable", b"\xff\xd8\xff": "JPEG image"}

def validate_file(name: str, raw: bytes, max_bytes: int = MAX_BYTES):
    """Return a rejection reason or None. Rejected files never reach extraction."""
    ext = Path(name).suffix.lower()
    if ext not in ALLOWED_EXT: return f"file type '{ext or '(none)'}' is not accepted (allowed: {', '.join(sorted(ALLOWED_EXT))})"
    if len(raw) == 0: return "file is empty"
    if len(raw) > max_bytes: return f"file is {len(raw):,} bytes; the limit is {max_bytes:,}"
    for m, kind in MAGIC.items():
        if raw.startswith(m): return f"content is a {kind} file, not text/CSV (extension says {ext})"
    if b"\x00" in raw and not (raw.startswith(b"\xff\xfe") or raw.startswith(b"\xfe\xff")): return "binary content (NUL bytes) in a text/CSV file"
    try: _decode(raw)
    except UnicodeDecodeError: return "text is not valid UTF-8 (or UTF-16 with BOM); re-save the file as UTF-8"
    if not _decode(raw).strip(): return "file contains only whitespace"
    return None

def _decode(b: bytes) -> str:
    if b.startswith((b"\xff\xfe", b"\xfe\xff")): return b.decode("utf-16")
    return b.decode("utf-8-sig")

def _read_text(b: bytes) -> str:
    t = _decode(b)
    return t.replace("\r\n", "\n").replace("\r", "\n")      # hash is taken on raw bytes; parsing on normalized text

def sniff_csv_headers(text: str):
    first = text.lstrip("﻿").splitlines()[0] if text.strip() else ""
    if first.count(",") < 2: return None
    try:
        row = next(csv.reader(io.StringIO(first)))
    except Exception:
        return None
    return [re.sub(r"(_|\s)*\(?(usd|thousands?|000s?|millions?)\)?(?=$|_)", "", h.strip().lower()).strip("_ ") for h in row]

def detect_type(text: str, types_cfg: dict):
    """-> (type_id|None, confidence, reason). Content/header based, filename never used (SRC-2)."""
    heads = sniff_csv_headers(text)
    best = (None, 0.0, "no match")
    for t in types_cfg["types"]:
        if t["format"] == "csv" and heads:
            req = set(t["required_headers"])
            hit = len(req & set(heads)) / len(req)
            if hit == 1.0 and hit > best[1]:
                best = (t["id"], hit, f"headers contain {sorted(req)}")
        elif t["format"] == "text" and not heads:
            n = sum(1 for m in t["markers"] if re.search(m, text, re.I | re.M))
            need = t.get("min_markers", 1)
            if n >= need:
                conf = n / len(t["markers"])
                if conf > best[1]:
                    best = (t["id"], conf, f"{n} marker(s) matched")
    return best

def as_of_from_text(text: str, type_id: str | None):
    pats = [r"As of\s+(\d{1,2}/\d{1,2}/\d{4})", r"^Date:\s*(.+)$", r"\bDate:\s*(\d{4}-\d{2}-\d{2})", r"as[ _-]of[:\s]+(\d{4}-\d{2}-\d{2})"]
    for p in pats:
        m = re.search(p, text, re.I | re.M)
        if m:
            return m.group(1).strip()
    return None

def scan_injection(text: str, doc: str, patterns: list[str]):
    hits = []
    for i, line in enumerate(text.splitlines(), 1):
        for p in patterns:
            if re.search(p, line, re.I):
                hits.append({"document": doc, "line": i, "text": line.strip()[:300], "pattern": p,
                             "action": "ignored and logged (EX-14); never followed"})
                break
    return hits

def demo_guard(text: str, doc: str, guard: dict):
    """EX-13. Reasons a document looks like real data."""
    reasons = []
    low = text.lower()
    for name in guard["real_company_names"]:
        if re.search(r"\b" + re.escape(name) + r"\b", low):
            reasons.append(f"mentions a real-looking company name: '{name}'")
    for m in re.finditer(r"[\w.+-]+@([\w-]+(?:\.[\w-]+)+)", text):
        dom = m.group(1).lower()
        if not dom.endswith(guard["synthetic_email_domain"].lstrip(".")):
            reasons.append(f"email address outside the synthetic .example domain: '{m.group(0)}'")
    for m in re.finditer(r"\bNAIC(?:\s+(?:company\s+)?code)?[:\s]+(\d{5})\b", text, re.I):
        reasons.append(f"NAIC code without SYN- prefix: '{m.group(1)}'")
    return reasons

def ingest_files(paths: list[Path], *, demo_mode=True, type_overrides=None, now=None, max_bytes: int = MAX_BYTES):
    types_cfg = load_config("source_types.json")
    guard = load_config("demo_guard.json")
    inj = load_config("injection_patterns.json")["patterns"]
    type_overrides = type_overrides or {}
    now = now or dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")
    docs, rejected, injections, unknown, warnings, bad_files = [], [], [], [], [], []
    seen_hash = {}
    for p in sorted(Path(x) for x in paths):
        raw = p.read_bytes()
        why = validate_file(p.name, raw, max_bytes)
        if why:
            bad_files.append({"document": p.name, "reason": why, "sha256": sha256_bytes(raw)}); continue
        h = sha256_bytes(raw)
        if h in seen_hash:
            bad_files.append({"document": p.name, "reason": f"duplicate of {seen_hash[h]} (identical content); ignored", "sha256": h, "duplicate": True}); continue
        seen_hash[h] = p.name
        text = _read_text(raw)
        tid, conf, why = detect_type(text, types_cfg)
        if p.name in type_overrides: tid, conf, why = type_overrides[p.name], 1.0, "user override"
        rec = {"name": p.name, "sha256": sha256_bytes(raw), "bytes": len(raw), "uploaded_at": now,
               "detected_type": tid, "detection": why, "as_of": as_of_from_text(text, tid), "text": text, "path": str(p)}
        spec = next((t for t in types_cfg["types"] if t["id"] == tid), None)
        rec["role"] = spec["role"] if spec else "unknown"
        rec["usage"] = "used" if rec["role"] == "source" else ("comparison_only" if rec["role"] == "comparison_only" else "ignored")
        if tid is None:
            unknown.append({"document": p.name, "question": f"Could not identify the type of '{p.name}'. Which document type is it? ({', '.join(t['id'] for t in types_cfg['types'])})"})
            rec["usage"] = "ignored (type unknown)"
        hits = scan_injection(text, p.name, inj)
        injections.extend(hits)
        rec["injection_attempts"] = len(hits)
        if demo_mode:
            reasons = demo_guard(text, p.name, guard)
            if reasons:
                rec["usage"] = "rejected (EX-13)"
                rejected.append({"document": p.name, "reasons": reasons})
        docs.append(rec)
    # SRC-5: different as-of / fiscal years
    asofs = {d["name"]: d["as_of"] for d in docs if d["as_of"] and d["usage"] == "used"}
    if len(set(asofs.values())) > 1:
        warnings.append({"code": "SRC-5", "message": "Documents carry different as-of dates: " + "; ".join(f"{k}={v}" for k, v in sorted(asofs.items()))})
    return {"documents": docs, "rejected_files": bad_files, "rejected": rejected, "injection_attempts": injections, "unknown_types": unknown, "warnings": warnings}
