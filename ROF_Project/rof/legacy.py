"""EX-15 / AT-37: the legacy internal calendar is never a source of regulatory dates, owners or citations.
It is used only to (a) suggest owner-name -> role mappings and (b) show a side-by-side comparison."""
from __future__ import annotations
import re
from .kbload import load_config

def compare(legacy_items, res):
    cfg = load_config("legacy_map.json")["map"]; syn = load_config("settings.json")["owner_synonyms"]
    byid = {}
    for r in res["rows"]:
        if r["scope_id"] in ("lead", "group", "ucp"): byid.setdefault(r["id"], r)
    out, suggestions = [], {}
    for it in legacy_items or []:
        name = it["item"]; kb = next((m["kb"] for m in cfg if re.search(m["match"], name, re.I)), None)
        role = syn.get(it["owner_as_entered"].strip().lower())
        if role: suggestions[it["owner_as_entered"]] = role
        r = byid.get(kb)
        if not kb or not r: cmp_ = "No matching KB obligation in this run"
        else:
            parts = []
            parts.append("owner role matches KB" if role == r["owner_role"] else f"KB default owner role is '{r['owner_role']}' (legacy: '{it['owner_as_entered']}')")
            parts.append(f"KB due: {r['due_text']}" if r["due_text"] else "")
            cmp_ = "; ".join(p for p in parts if p) + ". Legacy value NOT used."
        out.append({"item": name, "owner_as_entered": it["owner_as_entered"], "due_as_entered": it["due_as_entered"], "kb_match": kb or "-", "comparison": cmp_})
    return out, suggestions
