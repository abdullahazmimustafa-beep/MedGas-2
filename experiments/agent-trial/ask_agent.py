"""One question to the agent per floor tile: what kind of room is each numbered region? Replies are validated and cached."""
from __future__ import annotations

import base64
import hashlib
import json
import os
import re
from pathlib import Path

HERE = Path(__file__).resolve().parent
PROMPT = (
    "You read part of a hospital floor plan for a medical gas design. The picture shows the plan's line work, the "
    "architect's texts in blue, and red ids on some rooms. For every id in the table say what kind of room it is, "
    "choosing exactly one kind from the allowed list. A clinical kind means patients there receive medical gases. "
    "corridor: corridors, lobbies, waiting halls. prohibited: toilets, showers, electrical rooms, kitchens, lifts, "
    "stairs, shafts. non_clinical: offices, stores, staff rooms and similar. exterior: outside the building, roofs, "
    "courtyards. Use unknown when neither the picture nor the table shows it; do not guess. "
    "Reply with only a JSON array: [{\"region\": id, \"kind\": kind, \"confidence\": 0..1, \"reason\": one short sentence}]."
)


def load_kinds() -> list[str]:
    return json.loads((HERE / "kinds.json").read_text(encoding="utf-8"))["kinds"]


def validate_reply(reply, regions: dict, kinds: list[str]):
    """(accepted items, rejected items). An item is accepted when its region was asked, its kind is allowed and its
    confidence is a number in 0..1. A reply that is not a list is one rejection."""
    if not isinstance(reply, list):
        return [], [{"why": "reply is not a list", "reply": str(reply)[:200]}]
    ok, bad, seen = [], [], set()
    for it in reply:
        r = it.get("region") if isinstance(it, dict) else None
        c = it.get("confidence") if isinstance(it, dict) else None
        if r not in regions or r in seen:
            bad.append({"why": "unknown or repeated region", "item": it})
        elif it.get("kind") not in kinds:
            bad.append({"why": "kind not allowed", "item": it})
        elif not isinstance(c, (int, float)) or isinstance(c, bool) or not 0 <= c <= 1:
            bad.append({"why": "confidence not in 0..1", "item": it})
        else:
            seen.add(r); ok.append(it)
    return ok, bad


def parse_json(text: str):
    m = re.search(r"\[.*\]", text, re.S)
    try:
        return json.loads(m.group(0)) if m else text
    except json.JSONDecodeError:
        return text


def ask(tile_png: Path, table: list[dict], kinds: list[str], model: str, cache_dir: Path, client=None):
    """The raw reply (parsed JSON or text) for one tile. Cached by the hash of picture + table + model + prompt.
    A failed call returns {"error": ...} and is not cached, so a later run asks again."""
    png = Path(tile_png).read_bytes()
    body = json.dumps({"table": table, "kinds": kinds, "model": model, "prompt": PROMPT}, sort_keys=True, ensure_ascii=False)
    key = hashlib.sha256(png + body.encode("utf-8")).hexdigest()[:24]
    cache = Path(cache_dir) / f"{key}.json"
    if cache.exists():
        return json.loads(cache.read_text(encoding="utf-8"))["reply"]
    if client is None:
        import anthropic
        client = anthropic.Anthropic()            # ANTHROPIC_API_KEY from the environment only
    try:
        msg = client.messages.create(model=model, max_tokens=8000, system=PROMPT, messages=[{"role": "user", "content": [
            {"type": "image", "source": {"type": "base64", "media_type": "image/png", "data": base64.b64encode(png).decode()}},
            {"type": "text", "text": "Allowed kinds: " + ", ".join(kinds) + "\nRegions:\n" + json.dumps(table, ensure_ascii=False)}]}])
    except Exception as exc:                      # network, quota: keep what we have, report the gap
        return {"error": f"{type(exc).__name__}: {str(exc)[:200]}"}
    reply = parse_json("".join(b.text for b in msg.content if getattr(b, "type", "") == "text"))
    cache.parent.mkdir(parents=True, exist_ok=True)
    cache.write_text(json.dumps({"reply": reply, "model": model}, ensure_ascii=False), encoding="utf-8")
    return reply


MODEL = os.environ.get("MEDGAS_AGENT_MODEL", "claude-opus-5-5")
