"""FR-30: follow-up questions. Answers are looked up from computed results; profile edits re-run the rules (never text edits)."""
from __future__ import annotations
import re
from .normalize import Normalizer
from .kbload import KB

def _find_rows(q, res):
    qt = set(re.findall(r"[a-z0-9]+", q.lower())) - {"why", "does", "do", "is", "the", "apply", "applies", "to", "us", "we", "a", "an", "for", "of", "my", "our", "need", "i"}
    best = []
    for r in res["rows"] + res["not_applicable"]:
        ids = set(re.findall(r"[a-z0-9]+", (r["id"] + " " + r["name"]).lower()))
        if qt and qt <= ids: best.append((len(ids), r))
        elif r["id"].lower() in q.lower(): best.append((0, r))
    return [r for _, r in sorted(best, key=lambda x: x[0])]

def parse(q, prof, kb: KB):
    ql = q.strip().rstrip("?.")
    nz = Normalizer(kb)
    m = re.match(r"(?i)^why\b.*?(?:does|is|do)\s+(.+?)\s+(?:apply|applicable|required|listed)\b.*$", ql) or re.match(r"(?i)^why\s+(.+)$", ql)
    if m: return {"intent": "why", "target": m.group(1)}
    m = re.match(r"(?i)^remove\s+(.+?)\s+(.+)$", ql)
    if m:
        st, _ = nz.state(m.group(1)); ln, _ = nz.line(m.group(2).replace("’", "'"))
        if st and ln: return {"intent": "remove_state_line", "state": st, "line": ln}
        st, _ = nz.state(m.group(2))
        if m.group(1).lower() in ("state", "license") and st: return {"intent": "remove_state", "state": st}
    m = re.match(r"(?i)^(?:set|change|make)\s+(public company|writes? aml.*|writes variable.*)\s+(?:to|is|as)?\s*(yes|no|true|false)$", ql) or re.match(r"(?i)^(public company)\s+(?:is|=)\s*(yes|no)$", ql)
    if m:
        f = {"public": "public_company", "writes aml": "writes_aml_products", "writes variable": "writes_variable_products"}
        key = next(v for k, v in f.items() if m.group(1).lower().startswith(k))
        return {"intent": "set_bool", "field": key, "value": m.group(2).lower() in ("yes", "true")}
    return {"intent": "unknown"}

def answer_why(target, res):
    rows = _find_rows(target, res)
    if not rows: return "I can only answer from the computed results, and no obligation matches that name or id. (No new facts are added.)"
    out = []
    for r in rows[:3]:
        out.append(f"{r['name']} [{r['scope_name']}] - {r['status']}.\n  Why: {r['reason']}\n  Rule logic: " + " | ".join(r["rule_trace"]) + f"\n  Source: {r['citation']} ({r['jurisdiction']}); KB last verified {r['last_verified']}" + (f"\n  Verify: {' | '.join(r['verify_tags'])}" if r["verify_tags"] else ""))
    return "\n".join(out)

def apply_edit(prof, intent):
    """Returns a list of confirm()-style answers plus direct structural edits (all logged by confirm)."""
    import copy
    p = copy.deepcopy(prof); log = []
    if intent["intent"] == "remove_state_line":
        s, l = intent["state"], intent["line"]
        r = p["premium"]["by_state"].get(s)
        if r and r["lines"].get(l) is not None:
            old = r["lines"][l] or 0; r["lines"][l] = 0
            if r["state_total"] is not None: r["state_total"] -= old
            st = p["premium"].get("stated_totals")
            if st:
                st["lines"][l] = (st["lines"].get(l) or 0) - old
                if st["state_total"] is not None: st["state_total"] -= old
                p["fields"]["total_dwp"]["value"] = st["state_total"]
        p["wc_statements"]["dropped_lines"].append({"state": s, "line": l, "year": None, "raw": "removed by user", "document": "user"})
        for lic in p["licenses"]:
            if lic["state"] == s and l in lic["lines_authorized"]: lic["lines_authorized"] = [x for x in lic["lines_authorized"] if x != l]
        if not any((rr["lines"].get(l) or 0) > 0 for rr in p["premium"]["by_state"].values()):
            p["fields"]["lines_of_business"]["value"] = [x for x in p["fields"]["lines_of_business"]["value"] if x != l]
        log.append({"edit": "remove_state_line", **{k: intent[k] for k in ("state", "line")}})
    elif intent["intent"] == "remove_state":
        s = intent["state"]; p["fields"]["licensed_states"]["value"] = [x for x in p["fields"]["licensed_states"]["value"] if x != s]
        log.append({"edit": "remove_state", "state": s})
    elif intent["intent"] == "set_bool":
        p["fields"][intent["field"]]["value"] = intent["value"]; p["fields"][intent["field"]]["status"] = "extracted"
        p["fields"][intent["field"]]["provenance"] = [{"source_document": "user", "source_type": "user", "locator": "follow-up edit", "method": "user", "raw": intent["value"], "precision": "exact", "precedence_rank": 0}]
        log.append({"edit": "set_bool", "field": intent["field"], "value": intent["value"]})
    p["profile_version"] = prof["profile_version"] + 1
    p.setdefault("confirmation", {"log": []})["log"] = list((prof.get("confirmation") or {}).get("log", [])) + log
    return p, log
