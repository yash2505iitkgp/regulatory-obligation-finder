"""Deterministic normalization (EX-6, EX-10). No LLM involvement."""
from __future__ import annotations
import re
from .kbload import KB

class Normalizer:
    def __init__(self, kb: KB):
        self.kb = kb
        v = kb.vocab
        self.states = v["states"]
        self.name2code = {n.lower(): c for c, n in self.states.items()}
        self.name2code.update(v.get("state_aliases", {}))
        self.syn2line = {}
        for lid, l in v["lines"].items():
            self.syn2line[lid.replace("_", " ")] = lid
            for s in l["synonyms"]:
                self.syn2line[s.lower()] = lid
        self.ambiguous = v["ambiguous_labels"]

    def state(self, raw: str):
        """-> (code|None, changed:bool). Names, codes and 'Ohio.' forms."""
        t = (raw or "").strip().strip(".").strip()
        if not t: return None, False
        if t.upper() in self.states: return t.upper(), t != t.upper()
        c = self.name2code.get(t.lower())
        return (c, True) if c else (None, False)

    def state_list(self, raw: str):
        out, unmapped = [], []
        for tok in re.split(r"[,/;&]|\band\b", raw or ""):
            tok = tok.strip()
            if not tok: continue
            c, _ = self.state(tok)
            (out if c else unmapped).append(c or tok)
        return out, unmapped

    def line(self, raw: str):
        """-> (line_id|None, status) status in exact|normalized|ambiguous|unmapped."""
        t = re.sub(r"\s+", " ", (raw or "").strip().lower())
        if not t: return None, "unmapped"
        if t in self.ambiguous: return None, "ambiguous"
        if t in self.kb.vocab["lines"]: return t, "exact"
        lid = self.syn2line.get(t) or self.syn2line.get(t.replace("’", "'"))
        if lid: return lid, "normalized"
        return None, "unmapped"

    def lines(self, raw: str):
        out, flags = [], []
        for tok in re.split(r"[;,]|\band\b|/", raw or ""):
            tok = tok.strip()
            if not tok: continue
            lid, st = self.line(tok)
            if lid: out.append((lid, tok, st))
            else: flags.append((tok, st))
        return out, flags

    def entity_type(self, raw: str):
        t = (raw or "").strip().lower()
        m = self.kb.vocab["entity_type_map"]
        if t in m: return m[t]
        for k, v in m.items():
            if k in t: return v
        return None

    def license_status(self, raw: str):
        t = re.sub(r"\s+", " ", (raw or "").strip().lower())
        m = self.kb.vocab["license_status_map"]
        if t in m: return m[t]
        for k in sorted(m, key=len, reverse=True):
            if t.startswith(k): return m[k]
        return "unknown"

def yes_no(text: str):
    """-> (bool|None, hedged). Only leading Yes/No; free prose is never guessed."""
    t = (text or "").strip()
    m = re.match(r"^(yes|no|y|n|true|false)\b", t, re.I)
    if not m: return None
    return m.group(1).lower() in ("yes", "y", "true")
