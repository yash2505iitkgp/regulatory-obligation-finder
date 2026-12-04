from __future__ import annotations
import jsonschema
from .util import load_json, PKG

def validate_profile(profile: dict):
    """EX-2: returns list of error strings; empty means valid. Failures must stop the run."""
    schema = load_json(PKG / "schema" / "profile.schema.json")
    v = jsonschema.Draft202012Validator(schema)
    return sorted(f"{'/'.join(map(str, e.absolute_path)) or '(root)'}: {e.message}" for e in v.iter_errors(profile))


def semantic_checks(profile: dict):
    """Contradictions / impossible combinations. These are FLAGS for a human (never silently coerced, never schema failures).
    -> list of {code, message, fields}"""
    F = profile["fields"]; v = lambda k: (F.get(k) or {}).get("value"); out = []
    ent, grp = v("total_dwp"), v("group_premium")
    if ent is not None and grp is not None and grp < ent: out.append({"code": "GROUP_LT_ENTITY", "message": f"group premium {grp:,} is smaller than the entity's own premium {ent:,}", "fields": ["group_premium", "total_dwp"]})
    by, ry = v("premium_basis_year"), v("reporting_year")
    if by and ry and by > ry: out.append({"code": "BASIS_AFTER_REPORTING", "message": f"premium basis year {by} is after the reporting year {ry}", "fields": ["premium_basis_year", "reporting_year"]})
    if by and ry and ry - by > 3: out.append({"code": "BASIS_TOO_OLD", "message": f"premium basis year {by} is more than 3 years before the reporting year {ry}", "fields": ["premium_basis_year"]})
    dom, lic = v("domiciliary_state"), v("licensed_states") or []
    if dom and lic and dom not in lic and (v("entity_type") not in ("rrg", "captive")): out.append({"code": "DOMICILE_NOT_LICENSED", "message": f"domicile {dom} is not among the licensed states", "fields": ["domiciliary_state", "licensed_states"]})
    if v("public_company") is False and (profile.get("entities") and any(e.get("sec_registrant") for e in profile["entities"])): out.append({"code": "PUBLIC_CONTRADICTION", "message": "profile says not public but an entity is flagged SEC registrant", "fields": ["public_company"]})
    if v("group_affiliation") is False and grp is not None: out.append({"code": "GROUP_WITHOUT_GROUP", "message": "a group premium is stated but the entity is said not to be in a group", "fields": ["group_affiliation", "group_premium"]})
    if v("mga_program") is False and v("mga_share"): out.append({"code": "MGA_CONTRADICTION", "message": "an MGA share is stated although MGA business is 'No'", "fields": ["mga_program", "mga_share"]})
    if profile.get("currency", "USD") != "USD": out.append({"code": "NON_USD", "message": f"currency {profile['currency']} is not supported (USD only)", "fields": ["total_dwp"]})
    for k, f in F.items():
        if f.get("value") is not None and f.get("status") != "missing" and not f.get("provenance"): out.append({"code": "NO_PROVENANCE", "message": f"'{k}' has a value but no provenance", "fields": [k]})
    for st in (lic or []):
        if st not in profile.get("_state_codes", []) and profile.get("_state_codes"): out.append({"code": "BAD_STATE", "message": f"unknown state code {st}", "fields": ["licensed_states"]})
    return out
