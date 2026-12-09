"""What a block definition itself says about its gases (v3.3).

A unit's symbol usually carries its own evidence: a gas label beside each outlet (``O2``, ``Vac``, ``Air``), outlet
symbols that are themselves blocks named by a gas (``Oxygen Outlet ...``) or that sit on a gas layer. That evidence is
stronger than the block's name, where a number counts outlets on one unit and services on another.

Only the BLOCKS section is read, as plain DXF tags in one pass, so a very large drawing costs little. A binary DXF or
an unreadable section gives no definitions: the name reading then applies, as before. Label spellings are settings
(config/conventions.json, ``gas_names_in_text``).
"""
from __future__ import annotations

import json
import re
from functools import lru_cache
from pathlib import Path

from . import vocab

CONFIG = Path(__file__).resolve().parent.parent / "config"
_FORMAT = re.compile(r"\\[A-Za-z][^;\\]*;|\\[A-Za-z~]|[{}]")
_UNI = re.compile(r"\\U\+([0-9A-Fa-f]{4})")


@lru_cache(maxsize=1)
def _label_patterns():
    cfg = json.loads((CONFIG / "conventions.json").read_text(encoding="utf-8")).get("gas_names_in_text") or {}
    return [(g, re.compile(r"^\s*(?:" + "|".join(pats) + r")\s*$", re.I)) for g, pats in cfg.items()]


def label_gas(text):
    """The gas a text names when the WHOLE text is a gas label; a gas word inside a sentence is not a label."""
    s = _FORMAT.sub("", text or "").strip()
    if not s or len(s) > 24:
        return None
    hits = {g for g, rx in _label_patterns() if rx.match(s)}
    return hits.pop() if len(hits) == 1 else None


class Definition:
    """counts: gas -> number of outlet marks seen for it (at least 1 for every service the block shows)."""

    def __init__(self, counts):
        self.counts = {g: int(n) for g, n in (counts or {}).items() if n}

    @property
    def services(self):
        return [g for g in vocab.GAS_ORDER if g in self.counts]

    def outlets(self, name):
        """Outlets per gas, only when they add up to the number written in the name; otherwise None (unknown)."""
        m = vocab.COUNT.search((name or "").upper())
        if not m or not self.counts or sum(self.counts.values()) != int(m.group(1)):
            return None
        return {g: self.counts[g] for g in self.services}

    def __bool__(self):
        return bool(self.counts)

    def __repr__(self):
        return f"Definition({self.counts})"


def _pairs(path):
    with open(path, "rb") as fh:
        while True:
            code = fh.readline()
            value = fh.readline()
            if not value:
                return
            try:
                yield int(code), value.rstrip(b"\r\n")
            except ValueError:
                return                                   # not an ASCII DXF


def _text(b):
    try:
        s = b.decode("utf-8")
    except UnicodeDecodeError:
        s = b.decode("cp1252", errors="replace")
    return _UNI.sub(lambda m: chr(int(m.group(1), 16)), s)


def _raw_blocks(path):
    """name -> {"labels": [text], "inserts": [(block name, layer)]} from the BLOCKS section."""
    blocks, cur, ent, in_blocks, want_section = {}, None, None, False, False

    def flush():
        if cur is None or ent is None:
            return
        if ent["type"] in ("TEXT", "MTEXT"):
            cur["labels"].append("".join(ent["more"]) + ent["text"])
        elif ent["type"] == "INSERT" and ent["name"]:
            cur["inserts"].append((ent["name"], ent["layer"]))

    for code, raw in _pairs(path):
        if code == 0:
            v = raw.strip().decode("ascii", "replace")
            if not in_blocks:
                want_section = v == "SECTION"
                continue
            flush(); ent = None
            if v == "ENDSEC":
                break
            if v == "BLOCK":
                cur = {"labels": [], "inserts": [], "name": None}
            elif v == "ENDBLK":
                if cur is not None and cur["name"]:
                    blocks[cur["name"]] = cur
                cur = None
            elif cur is not None and cur["name"] is not None:
                ent = {"type": v, "text": "", "more": [], "name": None, "layer": "0"}
        elif not in_blocks:
            if want_section and code == 2:
                in_blocks = raw.strip() == b"BLOCKS"
                want_section = False
        elif cur is not None and ent is None:
            if code == 2 and cur["name"] is None:
                cur["name"] = _text(raw.strip())
        elif ent is not None:
            if code == 1:
                ent["text"] = _text(raw)
            elif code == 3:
                ent["more"].append(_text(raw))
            elif code == 2:
                ent["name"] = _text(raw.strip())
            elif code == 8:
                ent["layer"] = _text(raw.strip())
    return blocks


def _gas_of_symbol_name(name):
    found = {vocab._canon(m.group(1)) for m in vocab.GAS_TOKEN.finditer((name or "").upper())}
    return found.pop() if len(found) == 1 else None


def read_definitions(path):
    """block name -> Definition, for every block of the drawing. {} when the section cannot be read."""
    try:
        raw = _raw_blocks(path)
    except OSError:
        return {}
    memo = {}

    def counts(name, stack=()):
        if name in memo:
            return memo[name]
        b = raw.get(name)
        if b is None or name in stack:
            return {}
        by_spelling = {}                                # two spellings of one gas label the same outlets twice
        for t in b["labels"]:
            g = label_gas(t)
            if g:
                key = (g, _FORMAT.sub("", t).strip().upper())
                by_spelling[key] = by_spelling.get(key, 0) + 1
        labels = {}
        for (g, _), n in by_spelling.items():
            labels[g] = max(labels.get(g, 0), n)
        symbols = {}
        for child, layer in b["inserts"]:
            g = _gas_of_symbol_name(child)
            if g:
                symbols[g] = symbols.get(g, 0) + 1
                continue
            inner = counts(child, stack + (name,))
            if inner:
                for g2, n in inner.items():
                    symbols[g2] = symbols.get(g2, 0) + n
            else:
                g = vocab.gas_of_layer(layer) if vocab.norm(layer) in sum(vocab.ALIASES.values(), []) else None
                if g:
                    symbols[g] = symbols.get(g, 0) + 1
        out = {g: max(labels.get(g, 0), symbols.get(g, 0)) for g in set(labels) | set(symbols)}
        memo[name] = out
        return out

    return {name: Definition(counts(name)) for name in raw}


def lookup(definitions, name):
    """The definition of a block, also when the reader and the tag scan spell a non-ASCII name differently."""
    if not definitions or not name:
        return None
    d = definitions.get(name)
    if d is None:
        key = vocab.norm(name)
        hits = [v for k, v in definitions.items() if vocab.norm(k) == key]
        d = hits[0] if len(hits) == 1 else None
    return d
