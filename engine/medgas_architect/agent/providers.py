"""Model providers for the agent boundary: how the application lets the code call a model.

    provider = providers.from_name("anthropic")          # needs the `anthropic` package and two environment variables
    exchange = agent.Exchange(outdir, provider=provider)

A provider is a callable `(task, prompt, request) -> reply`. It sends exactly the fixed prompt and the current
request, nothing else: no conversation, no earlier drawing, no memory. Images in the request are sent as real
image attachments (a model cannot see a picture passed as Base64 text) and each is announced by a line of text
that names the item it belongs to.

Environment for the built-in provider:
    ANTHROPIC_API_KEY     the account key
    MEDGAS_AGENT_MODEL    the model to call; there is no default, so that a run records which model answered

Status: the request construction is covered by a test with a stand-in client. The live call has not been run
in the package's own tests, which have no network access. Check one request by hand before relying on it.
"""
import copy
import json
import os


def split_images(request):
    """(request without image payloads, [(label, media_type, base64 data)]) in a stable order."""
    slim = copy.deepcopy(request)
    images = []

    def walk(node, label):
        if isinstance(node, dict):
            here = node.get("id") or node.get("handle") or label
            for key in sorted(node):
                value = node[key]
                if isinstance(value, dict) and "data_base64" in value and "sha256" in value:
                    name = f"image {len(images) + 1}"
                    images.append((f"{name}: item {here}", value.get("media_type", "image/png"), value["data_base64"]))
                    node[key] = {k: v for k, v in value.items() if k != "data_base64"} | {"attached_as": name}
                else:
                    walk(value, here)
        elif isinstance(node, list):
            for item in node:
                walk(item, label)

    walk(slim, "request")
    return slim, images


def build_content(prompt, request):
    """The single user message: the request as JSON text, then each image preceded by its label."""
    slim, images = split_images(request)
    content = [{"type": "text", "text": "REQUEST\n" + json.dumps(slim, ensure_ascii=False)}]
    for label, media_type, data in images:
        content.append({"type": "text", "text": label})
        content.append({"type": "image", "source": {"type": "base64", "media_type": media_type, "data": data}})
    return content


def parse_reply(text):
    """The JSON object in a model's text reply; a code fence around it is tolerated, anything else is not."""
    text = text.strip()
    if text.startswith("```"):
        text = text.split("\n", 1)[1] if "\n" in text else ""
        text = text.rsplit("```", 1)[0]
    return json.loads(text)


def system_prompt(task, prompt):
    """The task prompt plus the reply contract the code validates: the model must know it to comply."""
    from .exchange import SCHEMA
    allowed = SCHEMA["x-allowed-decisions"].get(task, [])
    if task == "region_kind":
        return (prompt + "\n\nREPLY FORMAT (mandatory). Reply with ONE JSON object and nothing else:\n"
                '{"contract": "1.0", "task": "region_kind", "request_id": "<copy request_id from the REQUEST>", '
                '"items": [{"ref": "<an id from the REQUEST>", "decision": "<one allowed decision>", '
                '"confidence": <number 0 to 1>, "why": "<one short sentence>"}]}\n'
                "Allowed decisions for this task: " + ", ".join(allowed) + ".\n"
                "Give exactly one item per id in the REQUEST. Use unknown, with a low number, when the picture does not show it.")
    return (prompt + "\n\nREPLY FORMAT (mandatory). Reply with ONE JSON object and nothing else:\n"
            '{"contract": "1.0", "task": "' + task + '", "request_id": "<copy request_id from the REQUEST>", '
            '"items": [{"ref": "<an id from the REQUEST>", "decision": "<one allowed decision>", '
            '"confidence": "high|medium|low", "why": "<one short sentence>"}]}\n'
            "Allowed decisions for this task: " + ", ".join(allowed) + ".\n"
            "Give exactly one item per id in the REQUEST. Use confidence 'high' only when the text or picture leaves no "
            "reasonable doubt; otherwise 'medium' or 'low', or the decision cannot_tell.")


DOCUMENT_TASKS = ("floor_reading",)


def provider_identity(provider):
    """Public model settings that affect answers. Never serialise clients, credentials or per-call state."""
    if provider is None:
        return None
    return {"label": str(getattr(provider, "label", type(provider).__name__)),
            "model": getattr(provider, "model", None), "max_tokens": getattr(provider, "max_tokens", None)}


def document_system(prompt):
    """A document task's system text: its fixed prompt and the schema of the one JSON reply."""
    from ..understand.visual import schema
    return prompt + "\n\nREPLY SCHEMA (mandatory; reply with ONE JSON object valid against it and nothing else):\n" + json.dumps(schema(), ensure_ascii=False)


class AnthropicProvider:
    supports_tools = True
    label = "anthropic"

    def __init__(self, model=None, client=None, max_tokens=8000):
        self.model = model or os.environ.get("MEDGAS_AGENT_MODEL")
        if not self.model:
            raise ValueError("set MEDGAS_AGENT_MODEL to the model that should answer agent requests")
        if client is None:
            try:
                import anthropic
            except ImportError as exc:
                raise ValueError("the anthropic package is not installed: python -m pip install anthropic") from exc
            client = anthropic.Anthropic()
        self.client, self.max_tokens = client, max_tokens

    def _create(self, **kw):
        import time
        for attempt in range(4):
            try:
                return self.client.messages.create(model=self.model, max_tokens=self.max_tokens, **kw)
            except Exception:                        # rate limit / overload / network: back off, then give up loudly
                if attempt == 3:
                    raise
                time.sleep(5 * 2 ** attempt)

    def document(self, task, prompt, request, tools=None):
        """A document task (engine 5.1): one JSON reply; ``tools`` the model may call (the zoom), each tool call
        answered with the tool's picture and text, until the model replies or the tool budget is spent (the tool itself
        refuses further calls). Records ``last_usage`` (input/output tokens summed over the turns) and ``last_tool_calls``."""
        import base64
        system = document_system(prompt)
        messages = [{"role": "user", "content": build_content(prompt, request)}]
        spec = [{k: t[k] for k in ("name", "description", "input_schema")} for t in tools or []]
        by_name = {t["name"]: t for t in tools or []}
        usage = {"input_tokens": 0, "output_tokens": 0, "turns": 0}
        calls = 0
        for _ in range(64):
            kw = {"system": system, "messages": messages}
            if spec:
                kw["tools"] = spec
            message = self._create(**kw)
            usage["turns"] += 1
            u = getattr(message, "usage", None)
            if u is not None:
                usage["input_tokens"] += int(getattr(u, "input_tokens", 0) or 0)
                usage["output_tokens"] += int(getattr(u, "output_tokens", 0) or 0)
            uses = [b for b in message.content if getattr(b, "type", None) == "tool_use"]
            if getattr(message, "stop_reason", None) != "tool_use" or not uses:
                break
            messages.append({"role": "assistant", "content": message.content})
            results = []
            for b in uses:
                calls += 1
                t = by_name.get(b.name)
                png, text = t["run"](dict(b.input or {})) if t else (None, f"unknown tool {b.name}")
                content = [{"type": "text", "text": text}]
                if png:
                    content.insert(0, {"type": "image", "source": {"type": "base64", "media_type": "image/png", "data": base64.b64encode(png).decode("ascii")}})
                results.append({"type": "tool_result", "tool_use_id": b.id, "content": content, "is_error": png is None})
            messages.append({"role": "user", "content": results})
        self.last_usage, self.last_tool_calls = usage, calls
        text = "".join(block.text for block in message.content if getattr(block, "type", None) == "text")
        try:
            return parse_reply(text)
        except json.JSONDecodeError:
            return text

    def __call__(self, task, prompt, request, tools=None):
        import time
        if task in DOCUMENT_TASKS:
            return self.document(task, prompt, request, tools)
        for attempt in range(4):
            try:
                message = self.client.messages.create(model=self.model, max_tokens=self.max_tokens, system=system_prompt(task, prompt),
                                                      messages=[{"role": "user", "content": build_content(prompt, request)}])
                break
            except Exception as exc:                 # rate limit / overload / network: back off, then give up loudly
                if attempt == 3:
                    raise
                time.sleep(5 * 2 ** attempt)
        text = "".join(block.text for block in message.content if getattr(block, "type", None) == "text")
        try:
            return parse_reply(text)
        except json.JSONDecodeError:
            return text                       # the agent boundary reports "reply is not JSON" and retries once


class ReplayProvider:
    """REPLAY, development and tests only: answers a ``floor_reading`` request with a reply that was produced earlier by
    an independent agent for the same drawing and floor (the hybrid experiment's ``answers/<drawing>/<floor>/run1/
    answer.json``), never a reply written for the purpose. Found by the request's ``drawing_sha16`` and floor id.

    When the engine's reading of that floor differs from the one the reply was made on (``requests/<drawing>/<floor>/
    geometry.json`` of the experiment), region ids are translated by area overlap: each current region takes the old
    region that covers most of it (at least ``min_cover``), and a point (door, bed, riser) refers to the current region
    holding it; regions with no such old region are left unlabelled. The translation is recorded in ``last_replay``.
    Every reply goes through the engine's own validation like a live one."""
    supports_tools = False
    label = "REPLAY"

    def __init__(self, root, run="run1", min_cover=0.5):
        from pathlib import Path
        self.root, self.run, self.min_cover = Path(root), run, min_cover
        self.index = {}
        for ans in sorted(self.root.glob(f"answers/*/*/{run}/answer.json")):
            try:
                a = json.loads(ans.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                continue
            if isinstance(a, dict) and a.get("drawing_sha16") and a.get("floor"):
                name, floor = ans.parts[-4], ans.parts[-3]
                self.index[(a["drawing_sha16"], a["floor"])] = (ans, self.root / "requests" / name / floor / "geometry.json")
        self.last_replay = None
        self.last_usage, self.last_tool_calls = None, 0

    def __call__(self, task, prompt, request, tools=None):
        if task != "floor_reading":                     # other tasks: no decision (as with no agent for them)
            self.last_replay = {"found": False, "task": task}
            return {"contract": "1.0", "task": task, "request_id": request.get("request_id", ""), "items": []}
        if request.get("previous_validation"):          # the replayed reply is final: no second answer exists
            return self._last
        key = (request["drawing_sha16"], request["floor"]["id"])
        hit = self.index.get(key)
        if hit is None:
            self.last_replay = {"found": False, "key": list(key)}
            self._last = {"replay": "no earlier reply for this drawing and floor"}
            return self._last
        ans = json.loads(hit[0].read_text(encoding="utf-8"))
        old = json.loads(hit[1].read_text(encoding="utf-8")) if hit[1].exists() else None
        ans, note = translate(ans, old, request["geometry"], self.min_cover) if old else (ans, {"translated": False, "why": "no geometry of the earlier request"})
        self.last_replay = dict(note, found=True, source=str(hit[0]))
        self._last = ans
        return ans


def _union(polys):
    from shapely.geometry import Polygon
    from shapely.ops import unary_union
    ps = [Polygon(p[0], p[1:]).buffer(0) for p in polys if len(p[0]) >= 3]
    return unary_union(ps) if ps else None


def translate(ans, old_geom, new_geom, min_cover=0.5):
    """(reply with region ids of ``new_geom``, note). Identity when every region id has the same outline (within 1 %)."""
    import copy
    from shapely.geometry import Point
    old = {r["id"]: _union(r["polygon_m"]) for r in old_geom["regions"]}
    new = {r["id"]: _union(r["polygon_m"]) for r in new_geom["regions"]}
    same = set(old) == set(new) and all(old[k] is not None and new[k] is not None and
                                        old[k].symmetric_difference(new[k]).area <= 0.01 * max(new[k].area, 1e-9) for k in new)
    if same:
        return ans, {"translated": False, "why": "the reading is the one the reply was made on"}
    a = copy.deepcopy(ans)
    kinds = {r["id"]: r for r in ans.get("regions", [])}
    mapping = {}
    for nid, g in sorted(new.items(), key=lambda kv: int(kv[0][1:])):
        if g is None or g.area <= 0:
            continue
        best = max(((oid, g.intersection(og).area) for oid, og in old.items() if og is not None and og.intersects(g)), key=lambda t: (t[1], -int(t[0][1:])), default=(None, 0))
        if best[0] and best[1] >= min_cover * g.area and best[0] in kinds:
            mapping[nid] = best[0]
    a["regions"] = [dict(kinds[o], id=n) for n, o in mapping.items()]

    def holder(pt):
        p = Point(pt)
        return next((nid for nid, g in sorted(new.items(), key=lambda kv: int(kv[0][1:])) if g is not None and g.buffer(0.3).contains(p)), None)
    a["doors"] = []                                        # doors are recorded only (never used); not translated
    beds = []
    for b in ans.get("beds", []):
        room = holder(b["point_m"])
        if room:
            beds.append(dict(b, room=room))
    a["beds"] = beds
    rs = dict(ans.get("riser") or {})
    if rs.get("shaft_region"):
        rs["shaft_region"] = holder(rs["point_m"]) if rs.get("point_m") else None
    a["riser"] = rs
    a["declared_corridors"] = [dict(d, overlaps_regions=[]) for d in ans.get("declared_corridors", [])]
    # an earlier region the reply calls a corridor that now lies inside a larger region (the reading merged it): the
    # reply's statement "this area is a corridor" is kept as a corridor area of the same outline (validated like any)
    corr_new = {n for n, o in mapping.items() if kinds[o]["kind"] == "corridor"}
    n_decl = 0
    for oid, og in sorted(old.items(), key=lambda kv: int(kv[0][1:])):
        r = kinds.get(oid)
        if r is None or r["kind"] != "corridor" or og is None or og.area <= 0 or r.get("status") == "unresolved":
            continue
        inside = sum(og.intersection(new[n]).area for n in corr_new if new.get(n) is not None)
        if inside >= 0.5 * og.area:
            continue
        poly = og if og.geom_type == "Polygon" else max(og.geoms, key=lambda q: q.area)
        n_decl += 1
        a["declared_corridors"].append({"id": f"D{100 + n_decl}", "polygon_m": [[round(x, 3), round(y, 3)] for x, y in list(poly.exterior.coords)[:-1]],
                                        "overlaps_regions": [], "status": r["status"],
                                        "evidence": (r["evidence"] + f" [translated: region {oid} of the reading the reply was made on]")[:600]})
    keep = set(mapping)
    for sec in ("conflicts", "review"):
        a[sec] = [dict(it, about=[x for x in it.get("about", []) if not str(x).startswith("R") or x in keep]) for it in ans.get(sec, [])]
    return a, {"translated": True, "regions_mapped": len(mapping), "regions_now": len(new), "regions_then": len(old),
               "doors_dropped": len(ans.get("doors", [])), "corridors_as_areas": n_decl, "why": "the reading differs from the one the reply was made on: region ids translated by area overlap"}


def from_name(name):
    if name in (None, "", "none"):
        return None
    if name == "anthropic":
        return AnthropicProvider()
    if str(name).startswith("replay:"):
        return ReplayProvider(str(name).split(":", 1)[1])
    raise ValueError(f"unknown agent provider {name!r}; available: anthropic")
