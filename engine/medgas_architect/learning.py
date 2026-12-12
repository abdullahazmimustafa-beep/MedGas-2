"""The learning store (engine 5.0, design item 6, engine side).

    sid = signature_id(kind, evidence)
    store = Store.load(path); store.record(card, answer, source, date); store.save()
    answers2, used, disputed = apply_learned(cards, answers, store)

An answer is stored with its case signature: the question kind and the exact evidence the question rested on (for
example ``room_block`` + the room kind and the candidate blocks). Only questions whose evidence does not belong to one
drawing are stored (``card["signature"]["reusable"]``: the block of a room kind, the capacity of a bridge or column, the
placing rule of a room kind, a look-alike legend block, an unknown block by the fingerprint of its content: the same
content on another drawing is not asked again, another content under the same name is). Corridors, risers, valve boxes and sheet frames are always
asked per drawing.

Reuse: on another drawing a card is answered from the store only when its signature is exactly a stored one and that
entry is ``active``. Two different answers for one signature make the entry ``DISPUTED``: it is not applied, the card is
asked again and shows the earlier answers (``annotate``), until the engineer settles it (``settle``) or deletes it.
Every reuse is reported; ``times_applied`` counts the drawing runs that used an entry: once per run key (the
application's project, ``applied_in``), however many answer rounds that run takes; outputs mark what rests on a learned answer ("learned").
The file format is documented for the application's page in docs/LEARNING_STORE.md.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

FORMAT = "medgas-learning/1.0"


def signature_id(kind, evidence):
    blob = json.dumps({"kind": kind, "evidence": evidence}, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()[:20]


def _text(kind, evidence, answer):
    e = evidence
    if kind == "room_block":
        return f"Rooms of kind '{e.get('room_kind')}' take the block: {answer}" if answer != "none" else f"Rooms of kind '{e.get('room_kind')}' get no medical gas unit"
    if kind == "unit_capacity":
        return f"One '{e.get('block')}' serves {answer} patient(s)"
    if kind == "unit_place":
        how = "one unit at each drawn patient position" if e.get("basis") == "bed head" else "one unit on the wall facing the door when no position is drawn (assumed)"
        return f"'{e.get('room_kind')}' rooms: {how}: {'placed' if answer == 'accept' else 'not placed'}"
    if kind == "unknown_block":
        what = {"none": "not a medical-gas item", "plant": "plant or source equipment"}.get(answer, f"the standard block {answer}")
        return f"A block with this content (first met as '{e.get('first_name', '?')}') is: {what}"
    if kind == "legend_block":
        return f"A block close to {', '.join(e.get('candidates') or [])} (drawn as '{e.get('block_name')}') is: {answer}"
    return f"{kind}: {answer}"


class Store:
    def __init__(self, path=None, entries=None):
        self.path = Path(path) if path else None
        self.entries = entries or {}

    @classmethod
    def load(cls, path):
        p = Path(path)
        if p.is_file():
            data = json.loads(p.read_text(encoding="utf-8"))
            if data.get("format") != FORMAT:
                raise ValueError(f"learning store {p} is not {FORMAT}")
            return cls(p, data.get("entries") or {})
        return cls(p, {})

    def save(self, path=None):
        p = Path(path) if path else self.path
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps({"format": FORMAT, "entries": dict(sorted(self.entries.items()))}, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")

    def record(self, card, answer, source, date, by="engineer"):
        """Store the answer of a reusable card; returns the signature id (None for a card that is not reusable).
        A different answer for a stored signature makes the entry DISPUTED; the same answer adds its source."""
        sig = card.get("signature") or {}
        if not sig.get("reusable"):
            return None
        sid = signature_id(sig["kind"], sig["evidence"])
        e = self.entries.get(sid)
        row = {"answer": answer, "source": source, "date": date, "by": by}
        if e is None:
            self.entries[sid] = {"kind": sig["kind"], "evidence": sig["evidence"], "subject": card["subjects"][0]["key"],
                                 "writes": card["writes"], "state": "active", "answers": [row], "sources": [source],
                                 "times_applied": 0, "text": _text(sig["kind"], dict(sig["evidence"], first_name=card["subjects"][0]["key"]), answer)}
            return sid
        if any(a["answer"] == answer for a in e["answers"]):
            if source not in e["sources"]:
                e["sources"].append(source)
            return sid
        e["answers"].append(row)
        if source not in e["sources"]:
            e["sources"].append(source)
        e["state"] = "DISPUTED"
        e["text"] = "DISPUTED: " + " / ".join(_text(e["kind"], dict(e["evidence"], first_name=e["subject"]), a["answer"]) for a in e["answers"])
        return sid

    def describe(self, card, text, source, date):
        """Keep the engineer's free text on a question he did not answer. It is listed on the page and never applied: the
        entry's kind is ``description`` and no card's signature leads to it."""
        sig = card.get("signature") or {}
        sid = signature_id("description", {"kind": sig.get("kind"), "evidence": sig.get("evidence"), "source": source})
        subject = ", ".join(str(s_["key"]) for s_ in card["subjects"][:3])
        self.entries[sid] = {"kind": "description", "evidence": {"question": sig.get("kind"), "subject": subject}, "subject": subject,
                             "writes": None, "state": "described", "answers": [{"answer": text, "source": source, "date": date, "by": "engineer"}],
                             "sources": [source], "times_applied": 0,
                             "text": f"Engineer's description, not applied automatically ({sig.get('kind')}: {subject}): {text}"}
        return sid

    def settle(self, sid, answer, date, by="engineer"):
        """The engineer settles a disputed entry (or edits an active one): one answer stays."""
        e = self.entries[sid]
        if e["kind"] == "description":
            e["state"] = "described"
            e["answers"] = [dict(e["answers"][0], answer=answer, date=date, by=by)]
            e["text"] = f"Engineer's description, not applied automatically ({e['evidence']['question']}: {e['subject']}): {answer}"
            return
        source = next((a["source"] for a in e["answers"] if a["answer"] == answer), "settled by the engineer")
        e["answers"] = [{"answer": answer, "source": source, "date": date, "by": by}]
        e["state"] = "active"
        e["text"] = _text(e["kind"], dict(e["evidence"], first_name=e["subject"]), answer)

    def delete(self, sid):
        self.entries.pop(sid, None)

    def lookup(self, card):
        sig = card.get("signature") or {}
        if not sig.get("reusable"):
            return None, None
        sid = signature_id(sig["kind"], sig["evidence"])
        return sid, self.entries.get(sid)

    def listing(self):
        """Rows for the application's page: what was learned, from which drawing, when, how often applied."""
        return [{"signature_id": sid, "kind": e["kind"], "text": e["text"], "state": e["state"], "source": e["answers"][0]["source"],
                 "date": e["answers"][0]["date"], "sources": list(e["sources"]), "times_applied": e["times_applied"],
                 "answers": [a["answer"] for a in e["answers"]]} for sid, e in sorted(self.entries.items(), key=lambda kv: (kv[1]["kind"], kv[1]["text"], kv[0]))]


def _put(answers, card, value):
    answers.setdefault(card["writes"], {})[card["subjects"][0]["key"]] = value


def _has(answers, card):
    return card["subjects"][0]["key"] in (answers.get(card["writes"]) or {})


def apply_learned(cards, answers, store, run_key=None):
    """(answers with the learned ones added, used, disputed). An answer the engineer already gave is never replaced.
    ``run_key`` names the drawing run (the application's project): an entry is counted once per key, not per round;
    without a key every use is counted."""
    out = json.loads(json.dumps(answers or {}))
    used, disputed = [], []
    for c in cards:
        sid, e = store.lookup(c)
        if e is None or _has(out, c) or e.get("kind") == "description":
            continue
        if e["state"] != "active":
            disputed.append({"signature_id": sid, "kind": e["kind"], "subject": c["subjects"][0]["key"], "answers": [a["answer"] for a in e["answers"]]})
            continue
        a = e["answers"][0]
        _put(out, c, a["answer"])
        if run_key is None:
            e["times_applied"] += 1
        elif run_key not in e.setdefault("applied_in", []):
            e["applied_in"].append(run_key)
            e["times_applied"] += 1
        used.append({"signature_id": sid, "kind": e["kind"], "subject": c["subjects"][0]["key"], "answer": a["answer"],
                     "source": a["source"], "date": a["date"], "writes": c["writes"]})
    return out, used, disputed


def annotate(card, store):
    """Show a stored answer that was not applied (a disputed entry) on the card, as a proposal for the engineer."""
    sid, e = store.lookup(card)
    if e is not None:
        card["earlier_answers"] = {"signature_id": sid, "state": e["state"], "answers": [dict(a) for a in e["answers"]]}


def mark_learned(R, applied):
    """Units that rest on a learned answer (their block, their capacity or their placing rule) say so."""
    got = {(a["kind"], a["subject"]) for a in applied}
    for u in R["units"] + R.get("proposed_units", []):
        u["learned"] = bool(("room_block", u["room_kind"]) in got or ("unit_place", u.get("place_key")) in got
                            or ("unit_capacity", u["block"]) in got)


def record_run(propose, engineer_answers, store, source, date):
    """Record the engineer's answers of one drawing. ``propose(answers)`` returns the cards open under those answers;
    the questions are replayed in the order they were asked, so each answer is stored with the signature of the card
    it answered. Returns the signature ids recorded."""
    reusable = ("room_blocks", "unit_capacity", "unit_places", "legend_blocks")
    partial = {k: v for k, v in (engineer_answers or {}).items() if k not in reusable}
    done = []
    for _ in range(12):
        progress = False
        for c in propose(partial):
            if not (c.get("signature") or {}).get("reusable") or _has(partial, c):
                continue
            key = c["subjects"][0]["key"]
            given = (engineer_answers.get(c["writes"]) or {})
            if key not in given:
                continue
            done.append(store.record(c, given[key], source=source, date=date))
            _put(partial, c, given[key])
            progress = True
        if not progress:
            break
    return [d for d in done if d]
