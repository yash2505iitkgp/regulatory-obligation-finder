from __future__ import annotations
from functools import lru_cache
from pathlib import Path
from .util import load_json, PKG

@lru_cache(maxsize=4)
def _load(kb_path: str | None):
    p = kb_path or str(PKG / "kb" / "kb.json")
    return load_json(p)

class KB:
    def __init__(self, kb_path=None, vocab_path=None):
        self.data = _load(kb_path)
        self.vocab = load_json(vocab_path or PKG / "kb" / "vocab.json")
        self.entries = {e["id"]: e for e in self.data["entries"]}
        ap = Path(kb_path).parent / "adoption.json" if kb_path else PKG / "kb" / "adoption.json"
        self.adoption = load_json(ap) if ap.exists() else {"datasets": {}}
    @property
    def version(self): return self.data["kb_version"]
    @property
    def date(self): return self.data["kb_date"]
    def entry_list(self): return sorted(self.entries.values(), key=lambda e: e["id"])

def load_config(name):
    return load_json(PKG / "config" / name)


def adoption_record(kb, key, state):
    """KB-3: adoption counts as KNOWN only when the record is verified (source + date). Anything else is 'unknown' (never assumed true or false)."""
    rec = kb.adoption.get("datasets", {}).get(key, {}).get("records", {}).get(state)
    if not rec: return {"status": "unknown", "verified": False, "claimed": None}
    if rec.get("verified") and rec.get("source") and rec.get("last_checked"): return {"status": rec["status"], "verified": True, "claimed": rec["status"], "source": rec["source"], "last_checked": rec["last_checked"]}
    return {"status": "unknown", "verified": False, "claimed": rec.get("status")}
