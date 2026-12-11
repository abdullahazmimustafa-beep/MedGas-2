"""The agent seam: Python asks, the agent answers in contract 1.0, Python validates and caches.

Interface:
    ex = Exchange(run_dir, provider=None | callable, decisions_file=None)
    accepted = ex.ask(task, prompt, request, known_refs)   # -> {ref: item} accepted items only

Behaviour
- The request is canonical JSON; its SHA-256 (images included by their own hashes) is the cache key.
- A cached, previously validated reply for the same key is replayed: no call, deterministic.
- With no provider and no cached reply the request is written to ``agent-requests/<task>-<key>.json`` and
  ``ask`` returns {} (the run continues with the affected items left unresolved, never guessed).
- A reply must pass the JSON Schema and the semantic checks: every ``ref`` is one of ``known_refs``; the
  decision is allowed for the task; nothing else is accepted. Rejected items are logged with the reason.
- Live variability is measured separately (``measure_variability``): replay determinism is not a claim
  about live determinism.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

import jsonschema

SCHEMA = json.loads((Path(__file__).parent / "schema" / "agent-contract-1.0.json").read_text())


def canonical(obj):
    return json.dumps(obj, sort_keys=True, ensure_ascii=False, separators=(",", ":"))


def request_key(task, request):
    return hashlib.sha256((task + "\n" + canonical(request)).encode()).hexdigest()[:16]


class Exchange:
    def __init__(self, run_dir, provider=None, decisions_file=None):
        self.dir = Path(run_dir)
        self.provider = provider
        self.cache_file = Path(decisions_file) if decisions_file else self.dir / "agent-decisions.json"
        self.cache = json.loads(self.cache_file.read_text()) if self.cache_file.exists() else {}
        self.log = []
        self.calls = 0

    def ask(self, task, prompt, request, known_refs):
        key = request_key(task, request)
        reply = None
        source = None
        if key in self.cache:
            reply, source = self.cache[key]["reply"], "cache"
        elif self.provider is not None:
            self.calls += 1
            reply, source = self.provider(task, prompt, dict(request, request_id=key)), "live"
        else:
            out = self.dir / "agent-requests"
            out.mkdir(parents=True, exist_ok=True)
            (out / f"{task}-{key}.json").write_text(json.dumps({"task": task, "request_id": key, "prompt": prompt,
                                                                  "request": request}, indent=1, ensure_ascii=False))
            self.log.append({"task": task, "key": key, "status": "pending_no_provider"})
            return {}
        accepted, rejected = validate_reply(task, key, reply, known_refs)
        self.log.append({"task": task, "key": key, "source": source, "accepted": len(accepted), "rejected": rejected})
        if source == "live" and accepted:
            self.cache[key] = {"task": task, "reply": reply}
            self.save()
        return accepted

    def ask_document(self, task, prompt, request, check, tools=None, key_of=None):
        """Engine 5.1: a task whose reply is one whole JSON document with its own schema (``floor_reading``), not the
        item list of contract 1.0. ``check(reply) -> (accepted | None, report)`` validates it in Python. One retry with
        the rejection reasons when items were rejected or the reply was unusable; the second reply is final.
        ``tools``: [{"name", "description", "input_schema", "run"}] a provider with ``supports_tools`` may call.
        Returns {"accepted", "report", "source": "cache" | "live" | None, "attempts", "usage", "status"}.
        A cached reply (same task and request hash) is replayed and validated again: no call. With no provider and no
        cached reply the request is written to agent-requests/ without its image payloads and nothing is accepted.
        ``key_of``: the part of the request that identifies it (the cache key), without transport parts such as
        pre-rendered tiles, so a reply is replayed whichever provider asked."""
        key = request_key(task, key_of if key_of is not None else request)
        if key in self.cache:
            c = self.cache[key]
            acc, rep = check(c["reply"])
            self.log.append({"task": task, "key": key, "source": "cache", "accepted": acc is not None})
            return {"accepted": acc, "report": rep, "source": "cache", "attempts": c.get("attempts", 1), "usage": c.get("usage"),
                    "zoom_calls": c.get("zoom_calls"), "status": "read" if acc is not None else "rejected", "provider": c.get("provider")}
        if self.provider is None:
            out = self.dir / "agent-requests"
            out.mkdir(parents=True, exist_ok=True)
            from .providers import split_images
            slim, _ = split_images(request)
            (out / f"{task}-{key}.json").write_text(json.dumps({"task": task, "request_id": key, "prompt": prompt, "request": slim},
                                                               indent=1, ensure_ascii=False))
            self.log.append({"task": task, "key": key, "status": "pending_no_provider"})
            return {"accepted": None, "report": None, "source": None, "attempts": 0, "status": "pending_no_provider",
                    "reason": "no provider and no cached reply"}
        usage, zooms, attempts = [], 0, 0
        req = dict(request, request_id=key)
        reply, acc, rep = None, None, None
        for attempt in (1, 2):
            attempts = attempt
            self.calls += 1
            reply = _call(self.provider, task, prompt, req, tools)
            u = getattr(self.provider, "last_usage", None)
            if u:
                usage.append(u)
            zooms += int(getattr(self.provider, "last_tool_calls", 0) or 0)
            acc, rep = check(reply)
            if acc is not None and not rep.get("rejected"):
                break
            if attempt == 1:                         # one retry, same prompt and request, with the reasons
                req = dict(request, request_id=key, previous_validation={
                    "fatal": rep.get("fatal"), "rejected": rep.get("rejected", [])[:80],
                    "instruction": "Return one corrected full answer. Items still invalid after this are dropped."})
        self.log.append({"task": task, "key": key, "source": "live", "accepted": acc is not None, "attempts": attempts,
                         "rejected": (rep or {}).get("rejected_counts")})
        if acc is not None:
            self.cache[key] = {"task": task, "reply": reply, "attempts": attempts, "usage": usage, "zoom_calls": zooms,
                               "provider": getattr(self.provider, "label", type(self.provider).__name__)}
            self.save()
        return {"accepted": acc, "report": rep, "source": "live", "attempts": attempts, "usage": usage, "zoom_calls": zooms,
                "status": "read" if acc is not None else "rejected", "provider": getattr(self.provider, "label", type(self.provider).__name__)}

    def record(self, task, request, reply, decided_by):
        """Store a reply produced outside a live call (e.g. a reviewed development-session decision), after
        the same validation. The ``decided_by`` label travels with every item."""
        key = request_key(task, request)
        for it in reply.get("items", []):
            it["why"] = f"[{decided_by}] " + it["why"] if not it["why"].startswith("[") else it["why"]
        self.cache[key] = {"task": task, "reply": reply, "decided_by": decided_by}
        self.save()
        return key

    # Item-level memory: an accepted decision about one label or one symbol family is reused by later requests
    # that contain it, so adding one new label does not invalidate the others. Entries carry the contract
    # version and prompt hash; a changed prompt or contract invalidates them.
    def remember(self, kind, name, item, prompt):
        mem = self.cache.setdefault("_items", {}).setdefault(kind, {})
        mem[name] = {"item": item, "contract": SCHEMA["properties"]["contract"]["const"],
                     "prompt_sha": hashlib.sha256(prompt.encode()).hexdigest()[:12]}
        self.save()

    def recall(self, kind, prompt):
        sha = hashlib.sha256(prompt.encode()).hexdigest()[:12]
        mem = self.cache.get("_items", {}).get(kind, {})
        # v2.1: a model answer belongs to the prompt that produced it; a recorded review decision (its 'why' starts
        # with "[decided_by]") answers the question itself and survives prompt improvements.
        return {k: v["item"] for k, v in mem.items()
                if v.get("contract") == SCHEMA["properties"]["contract"]["const"]
                and (v.get("prompt_sha") == sha or str(v["item"].get("why", "")).startswith("["))}

    def save(self):
        self.cache_file.parent.mkdir(parents=True, exist_ok=True)
        self.cache_file.write_text(json.dumps(self.cache, indent=1, ensure_ascii=False, sort_keys=True))


def _call(provider, task, prompt, request, tools):
    if tools and getattr(provider, "supports_tools", False):
        return provider(task, prompt, request, tools=tools)
    return provider(task, prompt, request)


def validate_reply(task, key, reply, known_refs):
    rejected = []
    try:
        jsonschema.validate(reply, SCHEMA)
    except jsonschema.ValidationError as e:
        return {}, [{"ref": None, "reason": f"schema: {e.message}"}]
    if reply["task"] != task:
        return {}, [{"ref": None, "reason": f"task {reply['task']} does not match {task}"}]
    allowed = SCHEMA["x-allowed-decisions"][task]
    accepted = {}
    for it in reply["items"]:
        if it["ref"] not in known_refs:
            rejected.append({"ref": it["ref"], "reason": "unknown ref (the agent may only name ids from the request)"})
        elif it["decision"] not in allowed:
            rejected.append({"ref": it["ref"], "reason": f"decision {it['decision']!r} not allowed for {task}"})
        elif not _confidence_ok(task, it["confidence"]):
            rejected.append({"ref": it["ref"], "reason": f"confidence {it['confidence']!r} not valid for {task}"})
        elif it["ref"] in accepted:
            rejected.append({"ref": it["ref"], "reason": "duplicate ref"})
        else:
            accepted[it["ref"]] = it
    return accepted, rejected


def _confidence_ok(task, c):
    """region_kind takes a number from 0 to 1; every other task takes high, medium or low."""
    if task == "region_kind":
        return isinstance(c, (int, float)) and not isinstance(c, bool) and 0 <= c <= 1
    return isinstance(c, str)


def measure_variability(provider, task, prompt, request, known_refs, runs=3):
    """Ask the same request ``runs`` times live; return the share of refs whose decision is identical."""
    seen = {}
    for _ in range(runs):
        acc, _ = validate_reply(task, "x", provider(task, prompt, request), known_refs)
        for r, it in acc.items():
            seen.setdefault(r, []).append(it["decision"])
    stable = sum(1 for v in seen.values() if len(set(v)) == 1 and len(v) == runs)
    return {"refs": len(seen), "stable": stable, "runs": runs}
