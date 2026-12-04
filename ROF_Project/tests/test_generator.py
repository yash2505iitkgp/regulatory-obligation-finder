"""AT-38..AT-41, SD-3, SD-5, SD-13 + model policy."""
import json, shutil
import pytest
from pathlib import Path
from conftest import Run, AS_OF
from rof.generator import gen
from rof.kbload import KB
from rof.llm import assert_model_allowed, ModelNotAllowed
from rof.util import load_json

def tree_bytes(d): return {p.relative_to(d).as_posix(): p.read_bytes() for p in sorted(Path(d).rglob("*")) if p.is_file()}

def test_at38_byte_identical(kb, tmp_path):
    for i in (1, 2):
        gen.write_pack(gen.make_pack(7, {"preset": "random", "index": 3, "messiness": 2}, ["D9_mc_datacall"], kb, "X"), tmp_path / str(i))
    assert tree_bytes(tmp_path / "1") == tree_bytes(tmp_path / "2")
    a = gen.batch(5, 50, kb)[0]; b = gen.batch(5, 50, kb)[0]; assert a == b
    assert gen.batch(6, 5, kb)[0] != gen.batch(5, 5, kb)[0]

def test_at39_clean_packs_pass_schema_and_consistency_and_manifest(kb, packs, runs):
    for vid, (p, files) in packs.items():
        r = runs(vid)
        assert r.cand["validation"]["schema_valid"], vid
        assert r.cand["intake"]["rejected_documents"] == ([] if vid != "AT-35-real-name" else r.cand["intake"]["rejected_documents"])
        if vid == "AT-35-real-name": continue
        ex = p["expected_discrepancies"]
        assert set(ex["planted"]) | set(ex["inherent"]) <= r.codes(), (vid, r.codes())
        for f, e in p["expected_profile"].items():
            g = r.cand["fields"][f]; assert (g["value"], g["status"]) == (e["value"], e["status"]), (vid, f)
        if ex["intake_findings"]: assert r.cand["intake"]["injection_attempts"] or r.cand["intake"]["rejected_documents"]
    clean = runs("CLEAN-BASE")      # nothing unplanted: only inherent / informational items
    assert {d["code"] for d in clean.cand["discrepancies"] if d["severity"] in ("high", "medium")} <= set(packs["CLEAN-BASE"][0]["expected_discrepancies"]["inherent"])

def test_synthetic_markers_everywhere(kb, packs):
    import re
    for vid, (p, files) in packs.items():
        if vid == "AT-35-real-name": continue
        for f in files:
            t = f.read_text()
            for m in re.finditer(r"NAIC[ :]+(\S+)", t): assert m.group(1).startswith("SYN-") or not m.group(1)[0].isdigit()
            for m in re.finditer(r"@([\w.-]+)", t): assert m.group(1).endswith(".example")
        assert p["manifest"]["synthetic"] and p["manifest"]["seed"] == 1 and p["manifest"]["generator_version"] and p["manifest"]["schema_version"]

def test_at40_boundary_values_flip_status(kb, tmp_path):
    packs = gen.boundary_variants(kb)
    assert len(packs) == 3 * len({(e["size_trigger"]["level"], e["size_trigger"]["threshold_usd"]) for e in kb.entry_list() if e.get("size_trigger") and e["size_trigger"]["level"] != "state_line"})
    for p in packs:
        d = tmp_path / p["manifest"]["variant_id"]; gen.write_pack(p, d)
        r = Run(sorted(x for x in d.iterdir() if x.is_file()), kb=kb)
        for eid, o in p["expected_outcomes"].items():
            e = kb.entries[eid]; st = e["size_trigger"]
            scope = "group" if st["level"] == "group" else "lead"
            row = r.row(eid, scope)
            assert row is not None, eid
            assert (row["status"] != "Does not apply") == o["size_condition_met"], (p["manifest"]["variant_id"], eid, o, row["status"])
    names = {p["manifest"]["variant_id"] for p in packs}; assert any(n.endswith("-BELOW") for n in names) and any(n.endswith("-ABOVE") for n in names) and any(n.endswith("-AT") for n in names)

def test_at41_threshold_change_moves_boundaries_without_code_change(kb, tmp_path):
    data = load_json(Path(kb.__class__.__module__.replace(".", "/")).parent / "kb" / "kb.json") if False else json.loads((Path(__file__).parents[1] / "rof" / "kb" / "kb.json").read_text())
    for e in data["entries"]:
        if e["id"] == "GOV-ORSA-ENT": e["size_trigger"]["threshold_usd"] = 700_000_000
    p = tmp_path / "kb2.json"; p.write_text(json.dumps(data))
    kb2 = KB(str(p))
    before = {pk["manifest"]["variant_id"] for pk in gen.boundary_variants(kb)}; packs = gen.boundary_variants(kb2)
    after = {pk["manifest"]["variant_id"] for pk in packs}
    assert "BOUNDARY-entity-700000000-BELOW" in after and "BOUNDARY-entity-500000000-BELOW" in before
    below = next(pk for pk in packs if pk["manifest"]["variant_id"] == "BOUNDARY-entity-700000000-BELOW")
    assert below["truth"]["entity_total"] == 699_999_999 and below["expected_outcomes"]["GOV-ORSA-ENT"]["size_condition_met"] is False

def test_sd13_manifest_lists_every_planted_discrepancy(kb, packs):
    for vid, (p, _) in packs.items():
        planted_names = [m["name"] for m in p["manifest"]["mutations"]]
        listed = set(p["expected_discrepancies"]["planted"]) | set(p["expected_discrepancies"]["intake_findings"])
        for n in planted_names: assert set(c.replace("intake:", "") for c in gen.MUTATIONS[n]["plants"]) <= listed, (vid, n)

def test_sd10_thousand_profiles(kb, tmp_path):
    import time; t = time.time(); profs, _ = gen.batch(11, 1000, kb); assert len(profs) == 1000 and time.time() - t < 120
    assert len({p["pack_id"] for p in profs}) == 1000

def test_random_packs_roundtrip(kb, tmp_path):
    profs, packs = gen.batch(3, 12, kb, with_packs=True)
    for p in packs:
        d = tmp_path / p["manifest"]["variant_id"]; gen.write_pack(p, d)
        r = Run(sorted(x for x in d.iterdir() if x.is_file()), kb=kb)
        for f, e in p["expected_profile"].items():
            g = r.cand["fields"][f]; assert (g["value"], g["status"]) == (e["value"], e["status"]), (p["manifest"]["variant_id"], f, g["value"], e)

# ------------------------------------------------------------- model-size policy (sponsor constraint)
def test_model_size_policy_1b_limit():
    assert assert_model_allowed("Qwen2.5-0.5B-Instruct") == 500_000_000
    for bad in ("Llama-3.2-3B", "mistral-7b", "Llama-3.2-1B"):
        with pytest.raises(ModelNotAllowed): assert_model_allowed(bad)               # 1B ceiling (Llama-3.2-1B is really ~1.24B)
    with pytest.raises(ModelNotAllowed): assert_model_allowed("mystery-model")
    with pytest.raises(ModelNotAllowed): assert_model_allowed("mistral-7b", limit=None)  # the ceiling cannot be switched off