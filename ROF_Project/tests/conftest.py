import datetime as dt, json, shutil, sys
from pathlib import Path
import pytest
ROOT = Path(__file__).resolve().parents[1]; sys.path.insert(0, str(ROOT))
from rof.pipeline import ingest_pack
from rof.confirm import confirm
from rof.analyze import analyze
from rof.kbload import KB
from rof.generator import gen

AS_OF = dt.date(2026, 11, 20)
BENCH = sorted((ROOT / "samples_bench001").glob("*"))

def accept_all(prof):
    return [{"discrepancy_id": d["id"], "action": "accept"} for d in prof["discrepancies"] if d["status"] == "open" and d["proposed"] and d["proposed"]["action"] == "accept"]

class Run:
    def __init__(self, files, resolutions="accept", answers=None, as_of=AS_OF, kb=None):
        self.kb = kb or KB()
        self.art = ingest_pack(files, None, kb=self.kb, now="t")
        self.cand = self.art["profile"]
        res = accept_all(self.cand) if resolutions == "accept" else (resolutions or [])
        self.conf = confirm(self.cand, res, answers or [], user="tester", now="t")
        self.res = analyze(self.conf, kb=self.kb, as_of=as_of, user="tester")
    def row(self, id, scope="lead"): return next((r for r in self.res["rows"] + self.res["not_applicable"] if r["id"] == id and r["scope_id"] == scope), None)
    def ids(self): return {r["id"] for r in self.res["rows"]}
    def codes(self): return {d["code"] for d in self.cand["discrepancies"]}
    def disc(self, code): return [d for d in self.cand["discrepancies"] if d["code"] == code]

@pytest.fixture(scope="session")
def kb(): return KB()
@pytest.fixture(scope="session")
def bench(kb): return Run(BENCH, kb=kb)
@pytest.fixture(scope="session")
def bench_noconfirm(kb): return Run(BENCH, resolutions=[], kb=kb)

@pytest.fixture(scope="session")
def packs(kb, tmp_path_factory):
    base = tmp_path_factory.mktemp("packs"); out = {}
    for p in gen.variants(kb):
        d = base / p["manifest"]["variant_id"]; gen.write_pack(p, d)
        out[p["manifest"]["variant_id"]] = (p, sorted(x for x in d.iterdir() if x.is_file()))
    return out

@pytest.fixture(scope="session")
def runs(kb, packs): 
    cache = {}
    def get(vid, **kw):
        if (vid, tuple(sorted(kw))) not in cache: cache[(vid, tuple(sorted(kw)))] = Run(packs[vid][1], kb=kb, **kw)
        return cache[(vid, tuple(sorted(kw)))]
    return get
