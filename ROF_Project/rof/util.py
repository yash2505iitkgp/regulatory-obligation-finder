from __future__ import annotations
import hashlib, json, re, datetime as dt
from pathlib import Path

PKG = Path(__file__).parent

def load_json(path) -> dict:
    return json.loads(Path(path).read_text(encoding="utf-8"))

def dumps(obj) -> str:
    """Deterministic JSON (NFR-3, SD-3, EX-12)."""
    return json.dumps(obj, indent=2, sort_keys=True, ensure_ascii=False, default=str) + "\n"

def write_json(path, obj):
    p = Path(path); p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(dumps(obj), encoding="utf-8", newline="\n")

def sha256_bytes(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()

def sha256_file(path) -> str:
    return sha256_bytes(Path(path).read_bytes())

def stable_id(*parts, n=8, prefix="") -> str:
    h = hashlib.sha256("|".join(str(p) for p in parts).encode()).hexdigest()[:n]
    return f"{prefix}{h}"

# ---------------- money / scale (EX-6, EX-8, EX-10)
HEDGES = [r"\babout\b", r"\baround\b", r"\broughly\b", r"\bapprox(?:imately|\.)?\b", r"-ish\b", r"\bish\b", r"\bI think\b",
          r"\bnot sure\b", r"\bmaybe\b", r"\bprobably\b", r"\bsomething like\b", r"~", r"\bmore or less\b", r"\bor so\b", r"\bestimate[sd]?\b", r"\bcheck with\b", r"\bunsure\b"]
HEDGE_RE = re.compile("|".join(HEDGES), re.I)

def has_hedge(text: str) -> bool:
    return bool(HEDGE_RE.search(text or ""))

_MONEY = re.compile(r"\$?\s*(-?\d[\d,]*(?:\.\d+)?)\s*(billion|bn|b|million|mm|mil|m|thousand|k)?\b", re.I)
_SCALE = {"b": 1e9, "bn": 1e9, "billion": 1e9, "m": 1e6, "mm": 1e6, "mil": 1e6, "million": 1e6, "k": 1e3, "thousand": 1e3}

def parse_money(text) -> tuple[int | None, bool, str]:
    """'$850M' -> (850000000, approx?, raw). Deterministic; never guesses a unit when none is stated."""
    if text is None:
        return None, False, ""
    t = str(text).strip()
    m = _MONEY.search(t)
    if not m:
        return None, False, t
    num = float(m.group(1).replace(",", ""))
    unit = (m.group(2) or "").lower()
    val = num * _SCALE.get(unit, 1)
    return int(round(val)), has_hedge(t), m.group(0).strip()

# ---------------- dates
def parse_date(s: str, dayfirst: bool | None = None):
    s = (s or "").strip()
    if not s:
        return None
    for fmt in ("%Y-%m-%d", "%Y/%m/%d"):
        try: return dt.datetime.strptime(s, fmt).date()
        except ValueError: pass
    m = re.match(r"^(\d{1,2})[-/](\d{1,2})[-/](\d{4})$", s)
    if m:
        a, b, y = int(m.group(1)), int(m.group(2)), int(m.group(3))
        if dayfirst is None:
            dayfirst = a > 12 or b <= 12 and False
        d, mo = (a, b) if dayfirst else (b, a)
        try: return dt.date(y, mo, d)
        except ValueError: return None
    return None

def infer_dayfirst(values: list[str]) -> bool | None:
    """Column-level inference for NN-NN-YYYY dates. None when ambiguous."""
    df = mf = False
    for v in values:
        m = re.match(r"^(\d{1,2})[-/](\d{1,2})[-/]\d{4}$", (v or "").strip())
        if not m: continue
        a, b = int(m.group(1)), int(m.group(2))
        if a > 12: df = True
        if b > 12: mf = True
    if df and not mf: return True
    if mf and not df: return False
    return None


_RANGE = re.compile(r"\$?\s*(\d[\d,]*(?:\.\d+)?)\s*(billion|bn|b|million|mm|mil|m|thousand|k)?\s*(?:-|to|\u2013)\s*\$?\s*(\d[\d,]*(?:\.\d+)?)\s*(billion|bn|b|million|mm|mil|m|thousand|k)\b", re.I)
_SINGLE = re.compile(r"\$?\s*(-?\d[\d,]*(?:\.\d+)?)\s*(billion|bn|b|million|mm|mil|m|thousand|k)?\b(?!\s*%)", re.I)

def parse_money_ex(text, *, bare_dollars_min=100_000):
    """Unit-safe monetary parsing for TEXT sources (never guesses a unit). Returns
    {raw, value|None, unit: 'stated'|'full_dollars'|'unstated', hedged, kind: 'single'|'range'|'none', low, high, reason, suggestion}.
    - an explicit unit (K/M/B, thousand/million/billion) gives a value;
    - a bare number >= bare_dollars_min is read as full dollars ('$892,000,000');
    - a bare small number ('$890-ish') or a range with one unit is NOT converted: value=None, raw kept, a suggestion is offered for the human to confirm;
    - a range ('$850-900M') is kept as low/high, no point value."""
    t = (text or "").strip()
    out = {"raw": t, "value": None, "unit": None, "hedged": has_hedge(t), "kind": "none", "low": None, "high": None, "reason": None, "suggestion": None}
    m = _RANGE.search(t)
    if m:
        u2 = m.group(4).lower(); u1 = (m.group(2) or u2).lower()
        lo = float(m.group(1).replace(",", "")) * _SCALE[u1]; hi = float(m.group(3).replace(",", "")) * _SCALE[u2]
        out.update(kind="range", low=int(lo), high=int(hi), unit="stated", reason="a range, not a single figure")
        return out
    m = _SINGLE.search(t)
    if not m: return out
    num = float(m.group(1).replace(",", "")); unit = (m.group(2) or "").lower(); out["kind"] = "single"; out["raw"] = m.group(0).strip() + (("-ish" if re.search(r"-ish", t[m.end():m.end() + 5]) else ""))
    if unit:
        out.update(value=int(round(num * _SCALE[unit])), unit="stated")
    elif abs(num) >= bare_dollars_min or num == 0:
        out.update(value=int(round(num)), unit="full_dollars")
    else:
        out.update(unit="unstated", reason=f"no unit stated for '{m.group(0).strip()}'", suggestion=int(round(num * 1_000_000)))
    return out
