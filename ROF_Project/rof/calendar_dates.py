"""Date computation (FR-11, FR-12, A5). Distinguishes the STATUTORY (nominal) date from the COMPUTED date and records any rollover with its source.
Rollover is applied only when the KB entry carries a sourced rollover_policy; otherwise the nominal date is shown with a verify tag."""
from __future__ import annotations
import calendar as _cal, datetime as dt, re
from .util import PKG, load_json

def nth_weekday(y, m, wd, n):
    d = dt.date(y, m, 1)
    return d + dt.timedelta(days=(wd - d.weekday()) % 7 + 7 * (n - 1))
def last_weekday(y, m, wd):
    d = dt.date(y + (m == 12), m % 12 + 1, 1) - dt.timedelta(days=1)
    return d - dt.timedelta(days=(d.weekday() - wd) % 7)
def observed(d): return d - dt.timedelta(days=1) if d.weekday() == 5 else d + dt.timedelta(days=1) if d.weekday() == 6 else d

def federal_holidays(y):
    h = {observed(dt.date(y, 1, 1)): "New Year's Day", nth_weekday(y, 1, 0, 3): "Martin Luther King Jr. Day", nth_weekday(y, 2, 0, 3): "Presidents' Day",
         last_weekday(y, 5, 0): "Memorial Day", observed(dt.date(y, 6, 19)): "Juneteenth", observed(dt.date(y, 7, 4)): "Independence Day", nth_weekday(y, 9, 0, 1): "Labor Day",
         nth_weekday(y, 10, 0, 2): "Columbus Day", observed(dt.date(y, 11, 11)): "Veterans Day", nth_weekday(y, 11, 3, 4): "Thanksgiving", observed(dt.date(y, 12, 25)): "Christmas Day"}
    nxt = observed(dt.date(y + 1, 1, 1))
    if nxt.year == y: h[nxt] = "New Year's Day (observed)"
    return h

_CFG = None
def calendars():
    """Configurable holiday calendars (config/holidays.json): add a jurisdiction by data, not code."""
    global _CFG
    if _CFG is None:
        p = PKG / "config" / "holidays.json"; _CFG = load_json(p) if p.exists() else {"calendars": {}}
    return _CFG["calendars"]

def holidays_for(cal, y):
    if cal in (None, "us_federal"): return federal_holidays(y)
    spec = calendars().get(cal)
    if spec is None: raise KeyError(f"unknown holiday calendar '{cal}'")
    h = dict(federal_holidays(y)) if spec.get("extends_federal", True) else {}
    for d, name in spec.get("dates", {}).items():
        if d.startswith(str(y)): h[dt.date.fromisoformat(d)] = name
    return h

def non_business(d, cal="us_federal"):
    if d.weekday() >= 5: return d.strftime("%A")
    return holidays_for(cal, d.year).get(d)

def next_business_day(d, cal="us_federal"):
    while non_business(d, cal): d += dt.timedelta(days=1)
    return d

def parse_fye(text):
    if not text: return (12, 31)
    m = re.match(r"\s*([A-Za-z]+)\.?\s+(\d{1,2})", text)
    if m:
        try: return (dt.datetime.strptime(m.group(1)[:3], "%b").month, int(m.group(2)))
        except ValueError: pass
    return (12, 31)

def safe_date(y, m, d):
    """Feb 29 in a non-leap year (or day 31 in a 30-day month) clamps to the last day of the month; the caller records the clamp."""
    last = _cal.monthrange(y, m)[1]
    return dt.date(y, m, min(d, last)), d > last

def occurrences(entry, reporting_year, fye=(12, 31)):
    """-> list of {date, nominal, statutory_basis, computed_from, rolled, rollover_source, verify, note}. 'nominal' is the date the KB rule yields;
    'date' is the final date after any sourced rollover."""
    due = entry["due"]; out = []
    if due["type"] not in ("fixed", "days_after_fye"): return out
    noms = []
    if due["type"] == "fixed":
        for m, d in due["dates"]:
            n, clamped = safe_date(reporting_year, m, d); noms.append((n, f"fixed statutory date {m}/{d}", clamped))
    else:
        fy_end, clamped = safe_date(reporting_year - 1, *fye)
        noms.append((fy_end + dt.timedelta(days=due["days"]), f"{due['days']} days after fiscal year end {fy_end.isoformat()}", clamped))
    pol = entry.get("rollover_policy")
    for n, basis, clamped in noms:
        rec = {"date": n, "nominal": n.isoformat(), "basis": basis, "rolled": False, "rollover_source": None, "verify": False, "note": None}
        if clamped: rec["note"] = f"{basis}: day does not exist in that year; clamped to month end"; rec["verify"] = True
        nb = non_business(n, (pol or {}).get("calendar", "us_federal")); pre = rec["note"]
        if nb:
            if pol and pol.get("policy") == "next_business_day" and pol.get("source"):
                rec["date"] = next_business_day(n, pol.get("calendar", "us_federal")); rec["rolled"] = True; rec["rollover_source"] = pol["source"]
                rec["note"] = f"{n.isoformat()} is a {nb} - rolled to the next business day per {pol['source']}"
            else:
                rec["verify"] = True; rec["note"] = f"Nominal date {n.isoformat()} is a {nb}; the KB has no sourced rollover rule - verify with the regulator"
        if pre and nb: rec["note"] = pre + "; " + rec["note"]
        out.append(rec)
    return out
