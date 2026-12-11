"""Build the legend library of the engine from the engineer's legend drawing (engine 5.0, design item 1).

    python tools/build_legend.py LEGEND.dxf [OUT_DIR]        (default OUT_DIR: medgas_architect/legend)

Reads the legend sheet: a table whose rows are separated by horizontal lines; each row holds one or more placed blocks
and one description text. Only the blocks placed in model space are the standard: other block definitions of the
file are ignored. Writes

    legend.json   one entry per placed block: name, description, role, unit type, services with counts, rooms served,
                  fingerprint, and ``description_conflict`` where the row disagrees with the block's name and content
    legend.dxf    a drawing holding only the placed blocks (with the definitions they use), one insert per block

Rules (general: nothing here names a block of this legend; spellings live in legend/aliases.json, room words in
legend/rooms.json):
  services   kinds from the block's name; multiplicities from the description ("2XO2") when the description's kinds
             equal the name's and its sum fits the name's number. Where the description disagrees with the name and the
             block's content (texts and outlet symbols inside it) supports the name, the name stands and the
             disagreement is recorded: block content wins. Where nothing states a service, ``services`` is null
             (unknown is not zero).
  rooms      the list after "USE(D) IN", else the words before the unit type in the description.
The input is never modified.
"""
from __future__ import annotations

import hashlib
import json
import re
import sys
from pathlib import Path

ENGINE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ENGINE))

from medgas_architect.legend import fingerprint as FP          # noqa: E402

LEGEND_DIR = ENGINE / "medgas_architect" / "legend"
GAS_ORDER = ["O2", "N2O", "MA4", "SA7", "VAC", "AGSS", "CO2"]
COUNT = re.compile(r"(\d+)(?:\s*-\s*(\d+))?\s*GA[A-Z]*S?[A-Z]*\b", re.I)


def _cfg():
    return (json.loads((LEGEND_DIR / "aliases.json").read_text(encoding="utf-8")),
            json.loads((LEGEND_DIR / "rooms.json").read_text(encoding="utf-8")))


def _gas(token, aliases):
    return aliases["gas_tokens"].get(re.sub(r"[^A-Z0-9]", "", token.upper()))


def parse_name(name, aliases):
    """{"kinds": [gas ids in the order written], "total": outlets or None, "kind_count": n or None}."""
    m = COUNT.search(name)
    kinds = []
    tail = name[m.end():] if m else name
    for tok in re.split(r"[.,\s]+|\band\b", tail, flags=re.I):
        g = _gas(tok or "", aliases)
        if g and g not in kinds:
            kinds.append(g)
    total = kind_count = None
    if m:
        if m.group(2):
            kind_count, total = int(m.group(1)), int(m.group(2))
        else:
            total = int(m.group(1))
    return {"kinds": kinds, "total": total, "kind_count": kind_count}


def _split_top(text):
    """Split on commas and the word AND outside parentheses."""
    out, depth, cur = [], 0, ""
    for part in re.split(r"(\(|\)|,|\band\b)", text, flags=re.I):
        if part == "(":
            depth += 1; cur += part
        elif part == ")":
            depth -= 1; cur += part
        elif depth == 0 and (part == "," or part.lower() == "and"):
            out.append(cur); cur = ""
        else:
            cur += part
    out.append(cur)
    return [re.sub(r"\s+", " ", x).strip(" .") for x in out if x.strip(" .")]


def _paren_after(text, start):
    """(content, end index) of the first parenthesis group at or after ``start`` (nested groups kept), or (None, start)."""
    i = text.find("(", start)
    if i < 0:
        return None, start
    depth = 0
    for j in range(i, len(text)):
        if text[j] == "(":
            depth += 1
        elif text[j] == ")":
            depth -= 1
            if depth == 0:
                return text[i + 1:j], j + 1
    return None, start


def parse_description(desc, aliases):
    """{"stated_total", "services": {gas: n} in written order, "sum", "unread": [tokens], "rooms_text": [..]}."""
    text = re.sub(r"\s+", " ", desc).strip()
    m = COUNT.search(text)
    services, unread = {}, []
    rest_from = 0
    if m:
        group, end = _paren_after(text, m.end())
        if group is not None and not text[m.end():text.find("(", m.end())].strip():
            for item in _split_top(group):
                mm = re.fullmatch(r"(?:(\d+)\s*X\s*)?([A-Z0-9]+)", item.strip(), re.I)
                g = _gas(mm.group(2), aliases) if mm else None
                if g is None:
                    unread.append(item)
                    continue
                services[g] = services.get(g, 0) + int(mm.group(1) or 1)
            rest_from = end
        else:
            rest_from = m.end()
    rest = text[rest_from:]
    rooms = []
    u = re.search(r"\bUSED?\s+IN\b(?:\s+THE\b)?", rest, re.I)
    if u:
        tail = rest[u.end():].strip()
        tail = re.sub(r"\bROOMS?\s*$", "", tail, flags=re.I).strip()
        group, end = _paren_after(tail, 0)
        if group is not None and not tail[:tail.find("(")].strip():
            rooms = _split_top(group)
        elif tail:
            rooms = [tail]
        rooms = [re.sub(r"\s+", " ", re.sub(r"\bROOMS?\s*$", "", r, flags=re.I)).strip() for r in rooms]
    else:
        head = text[:m.start()] if m else text
        types = "|".join(f"(?:{rx})" for _, rx in aliases["unit_types"])
        t = re.search(types, head, re.I)
        if t and head[:t.start()].strip():
            rooms = [re.sub(r"\bROOMS?\s*$", "", head[:t.start()].strip(), flags=re.I).strip()]
    return {"stated_total": int(m.group(2) or m.group(1)) if m else None, "services": services,
            "sum": sum(services.values()) if services else None, "unread": unread, "rooms_text": [r for r in rooms if r]}


def content_gases(fp, aliases):
    """(strong kinds, weak kinds, generic outlets): what the block's own texts and nested outlet symbols show."""
    strong, weak, generic = set(), set(), 0
    for t in fp["texts"]:
        key = re.sub(r"[^A-Z0-9]", "", t)
        if key in aliases["gas_tokens"]:
            strong.add(aliases["gas_tokens"][key])
        elif key in aliases["weak_content_tokens"]:
            weak.add(aliases["weak_content_tokens"][key])
        elif t in aliases["generic_outlet_texts"]:
            generic += 1
    for n in fp["nested"]:
        for rx, g in aliases["outlet_block_gases"]:
            if re.search(rx, n, re.I):
                strong.add(g)
    return strong, weak, generic


def _first(pairs, *texts):
    for key, rx in pairs:
        if any(re.search(rx, t or "", re.I) for t in texts):
            return key
    return None


def room_kinds(rooms_text, rooms_cfg):
    """(kinds, unread): the room kinds of rooms.json the row's room words name, in the row's order."""
    kinds, unread = [], []
    from medgas_architect.legend.library import kind_of_text
    for r in rooms_text:
        k = kind_of_text(r, rooms_cfg)
        if k is None:
            unread.append(r)
        elif k not in kinds:
            kinds.append(k)
    return kinds, unread


def decide_services(name, desc, content, role):
    """(services or None, basis, description_conflict or None, notes)."""
    strong, weak, generic = content
    nk, dk = name["kinds"], list(desc["services"])
    notes = []
    if role not in ("terminal_unit", "valve_box"):
        return None, "not a unit that takes services", None, notes
    if not nk and not dk:
        return None, "no service is stated in the name or the description: unknown", None, notes
    order = lambda ks: [g for g in GAS_ORDER if g in ks]
    said = []
    if desc["services"] and desc["stated_total"] is not None and desc["stated_total"] != desc["sum"]:
        said.append(f"the description says {desc['stated_total']} gases and lists {desc['sum']}")
    if nk and dk and set(nk) != set(dk):
        said.append(f"the description lists {', '.join(order(dk))}; the name lists {', '.join(order(nk))}")
    supports = (strong | weak) >= set(nk) and not (strong - set(nk)) if nk else False
    if not said:
        kinds = nk or dk
        if desc["services"] and set(dk) == set(kinds) and (name["total"] is None or name["total"] == desc["sum"]
                                                             or name["kind_count"] == len(kinds)):
            sv = {g: desc["services"][g] for g in order(kinds)}
            basis = "description, agreeing with the name"
        else:
            sv = {g: 1 for g in order(kinds)}
            basis = "name" if nk else "description"
        if generic and generic != sum(sv.values()):
            notes.append(f"the block shows {generic} generic outlet symbols; name and description give {sum(sv.values())} outlets")
        return sv, basis, None, notes
    # the description disagrees with itself or with the name: the name stands when the block's content supports it
    if nk and (supports or not strong):
        total_ok = name["total"] in (None, len(nk)) or name["kind_count"] == len(nk)
        mult = desc["services"] if set(dk) == set(nk) and name["total"] == desc["sum"] else None
        sv = {g: (mult[g] if mult else 1) for g in order(nk)}
        conflict = {"description": "; ".join(said), "name_kinds": order(nk), "name_total": name["total"],
                    "description_kinds": order(dk), "description_stated_total": desc["stated_total"],
                    "content_kinds": order(strong), "content_supports_name": bool(supports),
                    "used": "name and content" if supports else "name (content shows no gas)",
                    "settled": bool(supports) and total_ok}
        return sv, "name, supported by the block's content (the description disagrees)", conflict, notes
    conflict = {"description": "; ".join(said), "name_kinds": order(nk), "name_total": name["total"],
                "description_kinds": order(dk), "description_stated_total": desc["stated_total"],
                "content_kinds": order(strong), "content_supports_name": False, "used": "none", "settled": False}
    return None, "name, description and content disagree: the engineer decides", conflict, notes


def _bands(msp):
    """Row bands of the legend table: consecutive horizontal lines that span most of the table."""
    hs = []
    for e in msp:
        if e.dxftype() == "LINE" and abs(e.dxf.start.y - e.dxf.end.y) < 1e-6 * max(1.0, abs(e.dxf.start.x - e.dxf.end.x)):
            hs.append((e.dxf.start.y, abs(e.dxf.start.x - e.dxf.end.x)))
    if not hs:
        return []
    w = max(x for _, x in hs)
    ys = sorted({round(y, 3) for y, x in hs if x >= 0.5 * w}, reverse=True)
    return [(lo, hi) for hi, lo in zip(ys, ys[1:])]


def _band_of(y, bands):
    for i, (lo, hi) in enumerate(bands):
        if lo <= y <= hi:
            return i
    return None


def read_legend(src):
    import ezdxf
    aliases, rooms_cfg = _cfg()
    doc = ezdxf.readfile(str(src))
    msp = doc.modelspace()
    unit_m = {4: 0.001, 5: 0.01, 6: 1.0}.get(doc.header.get("$INSUNITS"))
    if unit_m is None:
        raise SystemExit("the legend drawing does not declare millimetres, centimetres or metres ($INSUNITS)")
    bands = _bands(msp)
    rows = {}
    for e in msp:
        t = e.dxftype()
        if t in ("MTEXT", "TEXT"):
            h = e.dxf.get("char_height", None) if t == "MTEXT" else e.dxf.get("height", None)
            i = _band_of(e.dxf.insert.y - 0.5 * float(h or 0.0), bands)     # the middle of the first line
            if i is not None:
                rows.setdefault(i, {"texts": [], "blocks": []})["texts"].append(
                    (e.dxf.insert.x, FP._text(e).replace("\t", " ").strip()))
        elif t == "INSERT":
            ys = sorted(p[1] for p in FP.geometry_points([e]))
            i = _band_of(ys[len(ys) // 2], bands) if ys else None      # the median: stray geometry does not move it
            if i is None:
                i = _band_of(e.dxf.insert.y, bands)
            if i is None:
                raise SystemExit(f"placed block {e.dxf.name!r} is in no row of the legend table")
            rows.setdefault(i, {"texts": [], "blocks": []})["blocks"].append(e)
    blocks, problems = [], []
    for i in sorted(rows):
        row = rows[i]
        if not row["blocks"]:
            continue                                     # a heading row
        if len(row["texts"]) != 1:
            problems.append(f"row {i + 1}: {len(row['texts'])} description texts for {len(row['blocks'])} block(s)")
        desc_text = " ".join(t for _, t in sorted(row["texts"]))
        desc = parse_description(desc_text, aliases)
        for e in sorted(row["blocks"], key=lambda e: e.dxf.name):
            name = e.dxf.name
            fp = FP.of_block(doc, name)
            role = _first(aliases["roles"], name, desc_text) or "unknown"
            unit_type = _first(aliases["unit_types"], name, desc_text) if role == "terminal_unit" else None
            pn = parse_name(name, aliases)
            content = content_gases(fp, aliases)
            sv, basis, conflict, notes = decide_services(pn, desc, content, role)
            kinds, unread_rooms = room_kinds(desc["rooms_text"], rooms_cfg) if role == "terminal_unit" else ([], [])
            entry = {"name": name, "row": i + 1, "description": desc_text, "role": role, "unit_type": unit_type,
                     "services": sv, "services_basis": basis,
                     "gases": [g for g in GAS_ORDER if g in (sv or {})],
                     "rooms_text": desc["rooms_text"] if role == "terminal_unit" else [],
                     "room_kinds": kinds,
                     "fingerprint": dict(fp, size_m=[round(v * unit_m, 4) for v in fp["size"]])}
            if conflict:
                entry["description_conflict"] = conflict
            if notes:
                entry["content_notes"] = notes
            if desc["unread"] and role in ("terminal_unit", "valve_box"):
                entry["unread_description_tokens"] = desc["unread"]
            if unread_rooms:
                entry["unread_rooms"] = unread_rooms
            if role == "line_valve":
                m = re.search(r"(\d+)\s*MM", name, re.I)
                entry["size_mm"] = int(m.group(1)) if m else None
            if role == "plant":
                entry["supplies"] = next((gs for rx, gs in aliases.get("plant_supplies", []) if re.search(rx, name, re.I)), [])
            if role == "shaft_mark":
                entry["direction"] = "up" if re.search(r"\bUP\b", name, re.I) else ("down" if re.search(r"\bDOWN\b", name, re.I) else None)
            blocks.append(entry)
    blocks.sort(key=lambda b: (b["row"], b["name"]))
    twins = {}
    for b in blocks:
        key = json.dumps([b["fingerprint"]["types"], b["fingerprint"]["texts"]], sort_keys=True)
        twins.setdefault(key, []).append(b["name"])
    aliases, ambiguous = find_aliases(doc, blocks)
    for b in blocks:
        b["aliases"] = aliases[b["name"]]
    return doc, {"format": "medgas-legend/1.1",
                 "aliases_note": "aliases: other definitions of the legend file with the same fingerprint (the same block under an older name); "
                                 "ambiguous_aliases: an old definition equal to several standard blocks, with its candidates",
                 "ambiguous_aliases": ambiguous,
                 "source": {"file": Path(src).name, "sha256": hashlib.sha256(Path(src).read_bytes()).hexdigest()},
                 "units": {"metres_per_unit": unit_m, "note": "fingerprint sizes: 'size' in the legend drawing's units, 'size_m' in metres"},
                 "blocks": blocks,
                 "fingerprint_twins": sorted(v for v in twins.values() if len(v) > 1),
                 "problems": problems}


ANONYMOUS = re.compile(r"^(\*|A\$C[0-9A-F]+$)", re.I)      # layouts, anonymous blocks and exporter-made names: not names


def find_aliases(doc, blocks):
    """({standard block: [old names]}, {old name: [standard blocks]}): the other definitions of the legend file that are
    the same block under an older name: equal fingerprints (primitives after expanding nested blocks, texts, proportions:
    the recognition's own "exact" test). A definition equal to several standard blocks is ambiguous: it is recorded with
    its candidates and is an alias of none. Exporter-made names (A$C..., *U...) are not names and are left out."""
    from medgas_architect.legend.recognise import ASPECT_TOL, _aspect_close
    standard = {b["name"] for b in blocks}
    limit = 2 * max(sum(b["fingerprint"]["types"].values()) for b in blocks)
    aliases, ambiguous = {b["name"]: [] for b in blocks}, {}
    for blk in doc.blocks:
        name = blk.name
        if name in standard or ANONYMOUS.match(name):
            continue
        fp = FP.of_block(doc, name, limit)
        if fp is None or not fp["n_geometry"]:
            continue
        same = sorted(b["name"] for b in blocks if fp["types"] == b["fingerprint"]["types"] and fp["texts"] == b["fingerprint"]["texts"]
                      and _aspect_close(fp["aspect"], b["fingerprint"]["aspect"], ASPECT_TOL))
        if len(same) == 1:
            aliases[same[0]].append(name)
        elif same:
            ambiguous[name] = same
    return {k: sorted(v) for k, v in aliases.items()}, dict(sorted(ambiguous.items()))


def write_legend_dxf(doc, names, out_path, unit_m):
    """A drawing with only the named blocks (and the definitions they use), one insert per block in a column."""
    import ezdxf
    from ezdxf.addons import Importer
    new = ezdxf.new(doc.dxfversion)
    new.header["$INSUNITS"] = doc.header.get("$INSUNITS", 4)
    imp = Importer(doc, new)
    for n in names:
        imp.import_block(n, rename=False)
    imp.finalize()
    for k, v in (("$TDCREATE", 2461000.0), ("$TDUPDATE", 2461000.0), ("$TDUCREATE", 2461000.0), ("$TDUUPDATE", 2461000.0)):
        new.header[k] = v
    msp = new.modelspace()
    if "MG-LEGEND" not in new.layers:
        new.layers.add("MG-LEGEND", color=7)
    step = 6.0 / unit_m
    for i, n in enumerate(names):
        msp.add_blockref(n, (0, -i * step), dxfattribs={"layer": "MG-LEGEND"})
        msp.add_text(n, height=0.25 / unit_m, dxfattribs={"layer": "MG-LEGEND"}).set_placement((-12.0 / unit_m, -i * step))
    new.saveas(str(out_path))


def build_legend(src, out_dir=LEGEND_DIR):
    out_dir = Path(out_dir); out_dir.mkdir(parents=True, exist_ok=True)
    doc, data = read_legend(src)
    (out_dir / "legend.json").write_text(json.dumps(data, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    write_legend_dxf(doc, [b["name"] for b in data["blocks"]], out_dir / "legend.dxf", data["units"]["metres_per_unit"])
    return data


if __name__ == "__main__":
    if len(sys.argv) not in (2, 3):
        sys.exit(__doc__)
    d = build_legend(sys.argv[1], *(sys.argv[2:3]))
    print(json.dumps({"blocks": len(d["blocks"]), "conflicts": [b["name"] for b in d["blocks"] if b.get("description_conflict")],
                      "twins": d["fingerprint_twins"], "problems": d["problems"]}, indent=1))
