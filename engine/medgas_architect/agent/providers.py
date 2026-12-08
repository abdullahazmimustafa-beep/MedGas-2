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


class AnthropicProvider:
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

    def __call__(self, task, prompt, request):
        import time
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


def from_name(name):
    if name in (None, "", "none"):
        return None
    if name == "anthropic":
        return AnthropicProvider()
    raise ValueError(f"unknown agent provider {name!r}; available: anthropic")
