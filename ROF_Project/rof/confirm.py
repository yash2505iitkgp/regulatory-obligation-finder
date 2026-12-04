"""Step 6: human confirmation (FR-1, FR-32..FR-34, EX-16). Resolutions are explicit user actions and are logged (NFR-4).
Unresolved blocking items stay null -> 'Insufficient information' downstream."""
from __future__ import annotations
import copy, datetime as dt
from .validate import validate_profile

def _coerce(field, value):
    from .merge import SCALAR_TYPES
    t = SCALAR_TYPES.get(field, "str")
    if value is None: return None
    if t == "money":
        from .util import parse_money
        return value if isinstance(value, int) else parse_money(str(value))[0]
    if t == "int": return int(value)
    if t == "bool":
        if isinstance(value, bool): return value
        return str(value).strip().lower() in ("yes", "y", "true", "1")
    if t == "list" and isinstance(value, str): return [x.strip() for x in value.replace(";", ",").split(",") if x.strip()]
    return value

def _set_field(prof, field, value, user, note, status="extracted"):
    fv = prof["fields"][field]
    fv["value"] = value
    fv["status"] = "missing" if value is None else status
    fv["provenance"] = [{"source_document": "user", "source_type": "user", "locator": "confirmation", "method": "user", "raw": value, "precision": "exact", "precedence_rank": 0, "note": note or "confirmed by user"}] + \
                       [p for p in fv["provenance"] if p.get("source_document") != "user"][:0 if value is None else 5]
    fv["precision"] = "exact" if value is not None else None

def _rescale(prof, factor):
    pr = prof["premium"]
    for r in pr["by_state"].values():
        r["lines"] = {k: (v * factor if v is not None else None) for k, v in r["lines"].items()}
        r["state_total"] = r["state_total"] * factor if r["state_total"] is not None else None
    if pr.get("stated_totals"):
        st = pr["stated_totals"]; st["lines"] = {k: (v * factor if v is not None else None) for k, v in st["lines"].items()}
        st["state_total"] = st["state_total"] * factor if st["state_total"] is not None else None
    pr["scale_factor"] = pr.get("scale_factor", 1) * factor

def find(prof, ref):
    ds = prof["discrepancies"]
    if "discrepancy_id" in ref: return next((d for d in ds if d["id"] == ref["discrepancy_id"]), None)
    c = ref.get("code")
    return next((d for d in ds if d["code"] == c and (ref.get("scope") is None or d.get("scope") == ref["scope"]) and d["status"] == "open"), None)

def confirm(profile: dict, resolutions=None, answers=None, user="operator", now=None, accept_info=True):
    prof = copy.deepcopy(profile); now = now or dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")
    log = []
    def snap(f): return None if f not in prof["fields"] else prof["fields"][f]["value"]
    for ref in resolutions or []:
        d = find(prof, ref); before = snap(((d or {}).get("fields") or [None])[0]) if d else None
        if not d: log.append({"ref": ref, "result": "discrepancy not found"}); continue
        act, val = ref.get("action", "accept"), ref.get("value")
        d["resolution"] = {"action": act, "value": val if act == "choose" else (d["proposed"] or {}).get("value") if act == "accept" else None, "user": user, "at": now, "note": ref.get("note")}
        d["status"] = {"accept": "accepted", "choose": "chosen", "unknown": "marked_unknown"}[act]
        f = (d["fields"] or [None])[0]
        if d["kind"] == "FIELD_CONFLICT" and f:
            if act == "accept": prof["fields"][f]["status"] = "extracted"; prof["fields"][f]["note"] = "conflict resolved: proposed value accepted by user"
            elif act == "choose": _set_field(prof, f, _coerce(f, val), user, "chosen by user in conflict " + d["id"])
            else: _set_field(prof, f, None, user, "marked unknown by user")
        elif d["kind"] == "MAGNITUDE":
            if act == "choose": 
                try: _rescale(prof, int(val)) if int(val) != 1 else None
                except (TypeError, ValueError): pass
                prof["premium"]["confirmed"] = True
            elif act == "accept": prof["premium"]["confirmed"] = True
            if act == "choose" or act == "accept":
                if prof["premium"].get("stated_totals"): _set_field(prof, "total_dwp", prof["premium"]["stated_totals"]["state_total"], user, "premium scale confirmed")
        elif d["kind"] == "LICENSE_STATUS":
            if act in ("accept", "choose") and (act == "accept" or str(val).lower() in ("active", "yes", "true")):
                s = d["scope"]; ls = set(prof["fields"]["licensed_states"]["value"] or []); ls.add(s)
                _set_field(prof, "licensed_states", sorted(ls), user, f"license in {s} confirmed active")
        elif d["kind"] == "SEPARATE_FILER_UNKNOWN":
            if act == "choose":
                v = _coerce("rrg_separate_filer", val); _set_field(prof, "rrg_separate_filer", v, user, "answered by user")
                for a in prof["affiliates"]:
                    if a.get("entity_type") == "rrg": a["separate_filer"] = v
        f0 = (d["fields"] or [None])[0]
        log.append({"discrepancy_id": d["id"], "code": d["code"], "field": f0, "action": act, "value": d["resolution"]["value"], "old_value": before, "new_value": snap(f0), "reason": ref.get("note") or (d["proposed"] or {}).get("rationale"), "user": user, "at": now})
    for ans in answers or []:
        f = ans.get("field"); v = ans.get("value"); old = snap(f)
        if f in prof["fields"]:
            _set_field(prof, f, _coerce(f, v), user, "answer to follow-up question")
            if f == "rrg_separate_filer":
                for a in prof["affiliates"]:
                    if a.get("entity_type") == "rrg": a["separate_filer"] = _coerce(f, v)
            if f == "group_premium": 
                pass
            log.append({"answer_for": f, "old_value": old, "new_value": snap(f), "value": v, "user": user, "at": now})
        elif f in ("market_conduct_data_call_state",):
            prof.setdefault("open_items_resolved", {})["market_conduct_data_call"] = v; log.append({"answer_for": f, "value": v, "user": user, "at": now})
        elif f == "premium_scale":
            _rescale(prof, int(v)); prof["premium"]["confirmed"] = True; log.append({"answer_for": f, "value": v, "user": user, "at": now})
        else: log.append({"answer_for": f, "result": "unknown field", "value": v})
    # info items confirmed alongside the review (the operator reviewed the panel)
    # unresolved blocking conflicts -> null
    for d in prof["discrepancies"]:
        if d["status"] == "open" and d["blocking"] and d["kind"] == "FIELD_CONFLICT":
            f = d["fields"][0]; fv = prof["fields"][f]
            fv["proposed_value"] = fv["value"]; fv["value"] = None; fv["note"] = "unresolved conflict; left null until the user resolves it (Insufficient information)"
    prof["profile_state"] = "confirmed"; prof["profile_version"] = profile["profile_version"] + 1
    prof["confirmation"] = {"user": user, "at": now, "log": log, "unresolved": [d["id"] for d in prof["discrepancies"] if d["status"] == "open"]}
    errs = validate_profile(prof); prof["validation"] = {"schema_valid": not errs, "errors": errs}
    return prof
