"""AI-5 / AT-14: any language-model-produced text must only contain dates and citations that exist in the KB entry it describes.
Failures block display and the row falls back to the deterministic template with a verify tag."""
from __future__ import annotations
import re

MONTHS = "jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec"
DATE_RE = re.compile(rf"\b(?:{MONTHS})[a-z]*\.?\s+\d{{1,2}}(?:st|nd|rd|th)?\b|\b\d{{4}}-\d{{2}}-\d{{2}}\b|\b\d{{1,2}}/\d{{1,2}}(?:/\d{{2,4}})?\b", re.I)
CITE_RE = re.compile(r"\b(?:\d+\s*(?:CFR|NYCRR|U\.S\.C\.)\s*[\w.()§-]*|Model\s*(?:Law\s*)?#\s*\d+|#\s*\d{3}\b|R\.C\.\s*[\w.]+|IRC\s*s+\.?\s*[\w()]+)", re.I)

def _month_day(s):
    m = re.match(rf"({MONTHS})[a-z]*\.?\s+(\d{{1,2}})", s.strip(), re.I)
    return (m.group(1).lower()[:3], int(m.group(2))) if m else None

def kb_dates(entry, occurrences=()):
    out = set()
    for m, d in entry["due"].get("dates", []): out.add((["jan","feb","mar","apr","may","jun","jul","aug","sep","oct","nov","dec"][m-1], d))
    for o in occurrences:
        import datetime as dt; x = dt.date.fromisoformat(o["date"]); out.add((x.strftime("%b").lower(), x.day)); y = dt.date.fromisoformat(o["nominal"]); out.add((y.strftime("%b").lower(), y.day))
    text = " ".join(str(entry.get(k) or "") for k in ("deadline", "verify_note", "frequency")) + str(entry["due"].get("text", ""))
    for mm in DATE_RE.finditer(text):
        md = _month_day(mm.group(0))
        if md: out.add(md)
    return out

def check_text(text, entry, occurrences=()):
    """-> (ok, problems). Dates in `text` must be among the entry's KB dates; citations must be substrings of the entry's citation."""
    problems = []
    allowed = kb_dates(entry, occurrences)
    for mm in DATE_RE.finditer(text):
        md = _month_day(mm.group(0))
        if md and md not in allowed: problems.append(f"date '{mm.group(0)}' is not in KB entry {entry['id']}")
        elif not md and mm.group(0) not in " ".join(str(entry.get(k) or "") for k in ("deadline", "frequency", "verify_note")): problems.append(f"date '{mm.group(0)}' is not in KB entry {entry['id']}")
    cit = entry["citation"].lower()
    for mm in CITE_RE.finditer(text):
        if re.sub(r"\s+", "", mm.group(0).lower()) not in re.sub(r"\s+", "", cit): problems.append(f"citation '{mm.group(0)}' is not in KB entry {entry['id']}")
    return not problems, problems

def guarded_explanation(llm_text, row, entry):
    ok, problems = check_text(llm_text, entry, row.get("occurrences", ()))
    if ok: return llm_text, row
    row = dict(row); row["verify_tags"] = list(row.get("verify_tags", [])) + ["LLM-proposed content blocked (AI-5): " + "; ".join(problems)]; row["confidence"] = "Verify"
    return row["reason"], row
