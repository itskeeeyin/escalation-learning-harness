"""Model contract: messages and tool schemas in, tool calls or text out.

``ScriptedModel`` replays a fixture. CI, trajectory evals, and the hosted trace
use it. ``OpenAICompatModel`` posts to an OpenAI-compatible ``/chat/completions``
endpoint with the standard library. The maintainer command is the only caller.
"""

import json
import os
import re
import time
import urllib.error
import urllib.request

from agent.failures import (
    EmptyCompletion,
    FoundryAuthFailed,
    FoundryKeyMissing,
    FoundryRateLimited,
    FoundryRequestRejected,
    FoundryServerBusy,
)

DEFAULT_BASE_URL = "https://api.inference.crusoecloud.com/v1"
DEFAULT_MODEL = "crusoe-model"
DEFAULT_SMALL_MODEL = "nvidia/Nemotron-3.5-Lightning-30B-A3B"
DEFAULT_LARGE_MODEL = "zai-org/GLM-5.3"
# USD per 1M tokens. Source: https://crusoe.ai/cloud/pricing on 2026-11-28.
DEFAULT_SMALL_PRICE_IN = 0.05
DEFAULT_SMALL_PRICE_OUT = 0.20
DEFAULT_LARGE_PRICE_IN = 1.40
DEFAULT_LARGE_PRICE_OUT = 4.40
DEFAULT_MAX_TOKENS = 4000
DEFAULT_REASONING_EFFORT = "low"
DEFAULT_CONFIDENCE_THRESHOLD = 0.5
DEFAULT_CONFIDENCE_MISSING_STREAK = 3
BACKOFF_SECONDS = (0.5, 1.0, 2.0)
MAX_ATTEMPTS = 4


class ToolCall:
    def __init__(self, name, arguments, call_id):
        self.name = name
        self.arguments = arguments if isinstance(arguments, dict) else {}
        self.id = call_id

    def as_dict(self):
        return {"name": self.name, "arguments": self.arguments, "id": self.id}


class ModelTurn:
    def __init__(
        self, *, tool_calls, text, prompt_tokens, completion_tokens, cost_usd, latency_s,
        decision=None, confidence=None, routing=None,
    ):
        self.tool_calls = tool_calls
        self.text = text or ""
        self.prompt_tokens = prompt_tokens
        self.completion_tokens = completion_tokens
        self.cost_usd = cost_usd
        self.latency_s = latency_s
        self.decision = decision
        self.confidence = confidence
        self.confidence_form = None
        self.routing = routing


class ScriptedModel:
    """Return the next fixture tool call. Used by CI and the hosted trace."""

    name = "scripted"

    def __init__(self, calls, *, start=0):
        self.calls = list(calls)
        self.index = start

    def complete(self, messages, tools, *, on_retry=None):
        started = time.perf_counter()
        if self.index >= len(self.calls):
            return ModelTurn(
                tool_calls=[], text="", prompt_tokens=0, completion_tokens=0,
                cost_usd=0.0, latency_s=time.perf_counter() - started,
                decision=decision_block(None, "", (), "scripted fixture"),
            )
        spec = self.calls[self.index]
        self.index += 1
        if spec.get("empty"):
            return ModelTurn(
                tool_calls=[], text="", prompt_tokens=int(spec.get("prompt_tokens") or 0),
                completion_tokens=int(spec.get("completion_tokens") or 0),
                cost_usd=0.0, latency_s=time.perf_counter() - started,
                decision=decision_block(None, spec.get("reason") or "", spec.get("alternatives") or [], spec.get("relied_on") or ""),
                confidence=spec.get("confidence"),
            )
        text = spec.get("text") or ""
        if spec.get("text_only"):
            return ModelTurn(
                tool_calls=[], text=text, prompt_tokens=int(spec.get("prompt_tokens") or 0),
                completion_tokens=int(spec.get("completion_tokens") or 0),
                cost_usd=0.0, latency_s=time.perf_counter() - started,
                decision=decision_block(None, spec.get("reason") or text, spec.get("alternatives") or [], spec.get("relied_on") or "model text"),
                confidence=spec.get("confidence"),
            )
        name = spec["name"]
        call = ToolCall(name, spec.get("arguments") or {}, f"scripted-{self.index}")
        return ModelTurn(
            tool_calls=[call], text=text,
            prompt_tokens=int(spec.get("prompt_tokens") or 0),
            completion_tokens=int(spec.get("completion_tokens") or 0),
            cost_usd=0.0, latency_s=time.perf_counter() - started,
            decision=decision_block(
                name,
                spec.get("reason") or f"Fixture selects {name}.",
                spec.get("alternatives") or [],
                spec.get("relied_on") or "scripted fixture",
            ),
            confidence=spec.get("confidence"),
        )


def classify_http(status):
    """Return ``ok``, ``retry``, or ``stop`` and the failure class for a status."""
    if status == 200:
        return "ok", None
    if status == 429:
        return "retry", FoundryRateLimited
    if status >= 500:
        return "retry", FoundryServerBusy
    if status in {401, 403}:
        return "stop", FoundryAuthFailed
    return "stop", FoundryRequestRejected


def http_failure_message(status):
    if status == 429:
        return "The model endpoint returned 429. The retry budget is exhausted."
    if status >= 500:
        return f"The model endpoint returned {status}. The retry budget is exhausted."
    if status in {401, 403}:
        return f"The model endpoint rejected the credentials ({status})."
    return f"The model endpoint rejected the request ({status})."


def parse_completion(payload):
    """Turn a chat-completions body into text, tool calls, and token counts."""
    choices = payload.get("choices") if isinstance(payload, dict) else None
    if not choices:
        raise EmptyCompletion("The completion returned no choices.")
    message = choices[0].get("message") or {}
    if not message.get("tool_calls") and not (message.get("content") or "").strip():
        raise EmptyCompletion("The completion returned no tool call and no text.")
    calls = []
    for raw in message.get("tool_calls") or []:
        function = raw.get("function") or {}
        arguments = function.get("arguments") or {}
        if isinstance(arguments, str):
            try:
                arguments = json.loads(arguments or "{}")
            except json.JSONDecodeError as exc:
                raise FoundryRequestRejected("A tool call had arguments that were not JSON.") from exc
        if not isinstance(arguments, dict):
            raise FoundryRequestRejected("A tool call had arguments that were not an object.")
        name = function.get("name")
        if not name:
            raise FoundryRequestRejected("A tool call was missing a name.")
        calls.append(ToolCall(name, arguments, raw.get("id") or f"call-{len(calls) + 1}"))
    usage = payload.get("usage") or {}
    return {
        "text": message.get("content") or "",
        "tool_calls": calls,
        "prompt_tokens": int(usage.get("prompt_tokens") or 0),
        "completion_tokens": int(usage.get("completion_tokens") or 0),
    }


def _env_float(name, default):
    raw = os.environ.get(name)
    if raw is None or raw.strip() == "":
        return default
    return float(raw)


def price_table():
    """USD per 1M tokens. Defaults are the 2026-11-28 Crusoe price card; env overrides them."""
    return {
        "small": {
            "in": _env_float("CRUSOE_SMALL_PRICE_IN", DEFAULT_SMALL_PRICE_IN),
            "out": _env_float("CRUSOE_SMALL_PRICE_OUT", DEFAULT_SMALL_PRICE_OUT),
        },
        "large": {
            "in": _env_float("CRUSOE_LARGE_PRICE_IN", DEFAULT_LARGE_PRICE_IN),
            "out": _env_float("CRUSOE_LARGE_PRICE_OUT", DEFAULT_LARGE_PRICE_OUT),
        },
    }


def token_cost(prompt_tokens, completion_tokens, price_in, price_out):
    return (prompt_tokens / 1_000_000) * price_in + (completion_tokens / 1_000_000) * price_out


def resolve_max_tokens():
    raw = os.environ.get("CRUSOE_MAX_TOKENS")
    if raw is None or raw.strip() == "":
        return DEFAULT_MAX_TOKENS
    value = int(raw)
    if value < DEFAULT_MAX_TOKENS:
        return DEFAULT_MAX_TOKENS
    return value


def confidence_threshold():
    return _env_float("CRUSOE_CONFIDENCE_THRESHOLD", DEFAULT_CONFIDENCE_THRESHOLD)


DEFAULT_STALL_TURNS = 3


def stall_turn_limit():
    raw = os.environ.get("CRUSOE_STALL_TURNS")
    if raw is None or raw.strip() == "":
        return DEFAULT_STALL_TURNS
    return max(2, int(raw))


def confidence_missing_limit():
    raw = os.environ.get("CRUSOE_CONFIDENCE_MISSING_STREAK")
    if raw is None or raw.strip() == "":
        return DEFAULT_CONFIDENCE_MISSING_STREAK
    return max(1, int(raw))


def decision_block(tool, reason, alternatives, relied_on):
    return {
        "tool": tool,
        "reason": (reason or "").strip(),
        "alternatives": list(alternatives or []),
        "relied_on": (relied_on or "").strip(),
    }


def decision_from_text(text, tool):
    """Read a short reason from model text. Fixture text is handled by ScriptedModel."""
    reason, alternatives, relied_on = "", [], ""
    for line in (text or "").splitlines():
        stripped = line.strip()
        lower = stripped.lower()
        if lower.startswith("reason:"):
            reason = stripped.split(":", 1)[1].strip()
        elif lower.startswith("alternatives:"):
            rest = stripped.split(":", 1)[1].strip()
            alternatives = [part.strip() for part in rest.split(",") if part.strip()]
        elif lower.startswith("relied_on:") or lower.startswith("relied on:"):
            relied_on = stripped.split(":", 1)[1].strip()
    if not reason:
        sentence = " ".join((text or "").split())
        reason = sentence[:180] if sentence else "The model named the tool and did not add a reason."
    if not relied_on:
        relied_on = "model text"
    return decision_block(tool, reason, alternatives, relied_on)


_CONFIDENCE_WORDS = {"high": 0.8, "medium": 0.5, "low": 0.2}


def normalize_confidence(value):
    """Return (number or None, form tag or None).

    A bare number from 0 to 1 has no tag. Other accepted shapes are tagged
    so the routing decision can say which one was used.
    """
    if value is None or isinstance(value, bool):
        return None, None
    if isinstance(value, (int, float)):
        number = float(value)
        if 0 <= number <= 1:
            return number, None
        if 1 < number <= 100:
            return number / 100, "confidence_percent"
        return None, None
    if isinstance(value, str):
        text = value.strip().lower()
        if text in _CONFIDENCE_WORDS:
            return _CONFIDENCE_WORDS[text], "confidence_word"
        if text.endswith("%"):
            try:
                number = float(text[:-1].strip())
            except ValueError:
                return None, None
            if 0 <= number <= 100:
                return number / 100, "confidence_percent"
        if re.fullmatch(r"0(?:\.\d+)?|1(?:\.0+)?", text):
            return float(text), "confidence_string"
    return None, None


def content_fields(text):
    """A top-level JSON object in the message, when it carries reason or confidence."""
    raw = (text or "").strip()
    if not raw:
        return None
    candidates = [raw]
    start, end = raw.find("{"), raw.rfind("}")
    if start != -1 and end > start:
        candidates.append(raw[start:end + 1])
    for candidate in candidates:
        try:
            obj = json.loads(candidate)
        except json.JSONDecodeError:
            continue
        if isinstance(obj, dict) and ("reason" in obj or "confidence" in obj):
            return obj
    return None


def parse_confidence(text, explicit=None):
    if explicit is not None:
        value, _form = normalize_confidence(explicit)
        return value
    obj = content_fields(text)
    if obj is not None and "confidence" in obj:
        value, _form = normalize_confidence(obj.get("confidence"))
        if value is not None:
            return value
    match = re.search(
        r"confidence\s*[:=]\s*(high|medium|low|0(?:\.\d+)?|1(?:\.0+)?|\d{1,3}\s*%)",
        text or "",
        re.IGNORECASE,
    )
    if not match:
        return None
    value, _form = normalize_confidence(match.group(1))
    return value


def build_chat_payload(messages, tools, model, *, max_tokens=None, reasoning_effort=None):
    return {
        "model": model,
        "messages": messages,
        "tools": tools,
        "temperature": 0,
        "max_tokens": DEFAULT_MAX_TOKENS if max_tokens is None else max_tokens,
        "reasoning_effort": reasoning_effort or DEFAULT_REASONING_EFFORT,
    }


def request_completion(post, payload, *, sleep, on_retry):
    """POST until 200, a non-retry status, or the backoff budget ends.

    ``post`` returns ``(status, body)``. ``on_retry`` records a ModelRetry.
    ``sleep`` receives the delay so tests can skip waiting.
    """
    last_type = FoundryServerBusy
    for attempt in range(MAX_ATTEMPTS):
        status, body = post(payload)
        kind, exc_type = classify_http(status)
        if kind == "ok":
            return body
        last_type = exc_type
        if kind != "retry" or attempt == MAX_ATTEMPTS - 1:
            raise exc_type(http_failure_message(status))
        delay = BACKOFF_SECONDS[min(attempt, len(BACKOFF_SECONDS) - 1)]
        on_retry(exc_type("The model endpoint returned %s. Retrying." % status).args[0], delay)
        sleep(delay)
    raise last_type(http_failure_message(503))


def _scrub(text, secret):
    if secret and secret in text:
        text = text.replace(secret, "[redacted]")
    return text[:300]


class OpenAICompatModel:
    """Stdlib client for an OpenAI-compatible chat endpoint.

    Construct this from the maintainer command only. CI and the demo call
    ``ScriptedModel`` and do not construct this class.
    """

    name = "foundry"

    def __init__(self, *, base_url=None, api_key=None, model=None, sleep=time.sleep, post=None):
        if os.environ.get("CI") == "true" and post is None:
            raise FoundryRequestRejected(
                "The Foundry backend is a maintainer command. CI uses the scripted model."
            )
        key = api_key if api_key is not None else os.environ.get("CRUSOE_API_KEY")
        if not key:
            raise FoundryKeyMissing("CRUSOE_API_KEY is not set. The model request was not sent.")
        self._key = key
        self.base_url = (base_url or os.environ.get("CRUSOE_BASE_URL") or DEFAULT_BASE_URL).rstrip("/")
        self.model_id = model or os.environ.get("CRUSOE_MODEL") or DEFAULT_MODEL
        self.max_tokens = resolve_max_tokens()
        self.reasoning_effort = os.environ.get("CRUSOE_REASONING_EFFORT") or DEFAULT_REASONING_EFFORT
        self._sleep = sleep
        self._post = post

    def complete(self, messages, tools, *, on_retry):
        payload = build_chat_payload(
            messages, tools, self.model_id,
            max_tokens=self.max_tokens, reasoning_effort=self.reasoning_effort,
        )
        started = time.perf_counter()

        def post(body):
            if self._post is not None:
                return self._post(body)
            return self._urllib_post(body)

        raw = request_completion(post, payload, sleep=self._sleep, on_retry=on_retry)
        parsed = parse_completion(raw)
        tool = parsed["tool_calls"][0].name if parsed["tool_calls"] else None
        turn = ModelTurn(
            tool_calls=parsed["tool_calls"],
            text=parsed["text"],
            prompt_tokens=parsed["prompt_tokens"],
            completion_tokens=parsed["completion_tokens"],
            cost_usd=float((raw.get("usage") or {}).get("cost") or 0),
            latency_s=time.perf_counter() - started,
            decision=decision_from_text(parsed["text"], tool),
            confidence=None,
        )
        return absorb_decision_args(turn)

    def _urllib_post(self, payload):
        data = json.dumps(payload).encode()
        request = urllib.request.Request(
            self.base_url + "/chat/completions",
            data=data,
            method="POST",
        )
        request.add_header("Content-Type", "application/json")
        request.add_header("Accept", "application/json")
        request.add_header("Authorization", "Bearer " + self._key)
        try:
            with urllib.request.urlopen(request, timeout=60) as response:
                return response.status, json.loads(response.read().decode())
        except urllib.error.HTTPError as error:
            detail = _scrub(error.read().decode(errors="replace"), self._key)
            kind, exc_type = classify_http(error.code)
            if kind == "retry":
                return error.code, {"error": detail}
            raise exc_type(http_failure_message(error.code)) from error
        except urllib.error.URLError as error:
            raise FoundryServerBusy("The model endpoint could not be reached.") from error


def _usage_row(model_id, turn, tier, prices):
    cost = token_cost(turn.prompt_tokens, turn.completion_tokens, prices[tier]["in"], prices[tier]["out"])
    return {
        "model_id": model_id,
        "prompt_tokens": turn.prompt_tokens,
        "completion_tokens": turn.completion_tokens,
        "cost_usd": round(cost, 6),
    }


def _schema_for(tools, name):
    for tool in tools or []:
        function = tool.get("function") or {}
        if function.get("name") == name:
            return function.get("parameters") or {}
    return None


def execution_parameters(parameters):
    """Schema used after reason and confidence have been removed from the call."""
    properties = {
        key: value for key, value in (parameters.get("properties") or {}).items()
        if key not in {"reason", "confidence"}
    }
    required = [key for key in (parameters.get("required") or []) if key not in {"reason", "confidence"}]
    return {**parameters, "properties": properties, "required": required}


def absorb_decision_args(turn):
    """Take reason and confidence off tool arguments, and accept the forms a small model sends."""
    for call in turn.tool_calls:
        arguments = dict(call.arguments or {})
        reason = arguments.pop("reason", None)
        raw_confidence = arguments.pop("confidence", None)
        call.arguments = arguments
        decision = turn.decision or decision_from_text(turn.text, call.name)
        decision = dict(decision)
        decision["tool"] = call.name
        form = None
        value, form = normalize_confidence(raw_confidence)
        obj = content_fields(turn.text)
        if value is None and obj is not None and "confidence" in obj:
            value, _inner = normalize_confidence(obj.get("confidence"))
            if value is not None:
                form = "content_json"
        if not (isinstance(reason, str) and reason.strip()) and obj and isinstance(obj.get("reason"), str):
            reason = obj["reason"]
            if form is None:
                form = "content_json"
        if value is None:
            match = re.search(
                r"confidence\s*[:=]\s*(high|medium|low|0(?:\.\d+)?|1(?:\.0+)?|\d{1,3}\s*%)",
                turn.text or "",
                re.IGNORECASE,
            )
            if match:
                value, form = normalize_confidence(match.group(1))
        if isinstance(reason, str) and reason.strip():
            fallback = str(decision.get("reason") or "")
            if (
                not fallback.strip()
                or fallback.startswith("The model named the tool")
                or fallback.startswith("{")
            ):
                decision["reason"] = reason.strip()
        turn.decision = decision
        if turn.confidence is None and value is not None:
            turn.confidence = value
            turn.confidence_form = form
    return turn


def _small_problem(turn, tools, *, require_confidence):
    """Return (escalation reason or None, whether confidence was omitted).

    An omitted confidence is not itself an escalation reason. Explicit low
    confidence, an empty reply, a missing tool, an unknown tool, and a schema
    failure are.
    """
    if not turn.tool_calls and not (turn.text or "").strip():
        return "EmptyCompletion", False
    if not turn.tool_calls:
        return "ModelNoToolCall", False
    from agent.tools import arguments_valid
    for call in turn.tool_calls:
        schema = _schema_for(tools, call.name)
        if schema is None:
            return "UnknownTool", False
        if not arguments_valid(execution_parameters(schema), call.arguments):
            return "schema_validation", False
    if turn.confidence is not None and turn.confidence < confidence_threshold():
        return "low_confidence", False
    return None, bool(require_confidence and turn.confidence is None)


class RoutedModel:
    """Call the small model first and the large model when that reply cannot be used.

    Tests pass two ``ScriptedModel`` instances. The maintainer command passes
    two Foundry clients. This class does not read ``CRUSOE_API_KEY``.
    """

    def __init__(self, small, large, *, backend="routed", live=False):
        self.small = small
        self.large = large
        self.name = backend
        self.live = live
        self.small_model_id = getattr(small, "model_id", None) or os.environ.get("CRUSOE_SMALL_MODEL") or DEFAULT_SMALL_MODEL
        self.large_model_id = getattr(large, "model_id", None) or os.environ.get("CRUSOE_LARGE_MODEL") or DEFAULT_LARGE_MODEL
        if getattr(small, "name", "") == "scripted":
            self.small_model_id = "scripted-small"
        if getattr(large, "name", "") == "scripted":
            self.large_model_id = "scripted-large"
        self.confidence_missing_streak = 0
        self._last_small_tool = None
        self._same_tool_run = 0
        self._last_gate = None
        self._gate_run = 0

    def note_outcome(self, failure_class):
        """Record a recoverable gate, or clear it when a tool succeeds."""
        if failure_class:
            if failure_class == self._last_gate:
                self._gate_run += 1
            else:
                self._last_gate = failure_class
                self._gate_run = 1
        else:
            self._last_gate = None
            self._gate_run = 0

    @property
    def index(self):
        return getattr(self.small, "index", 0)

    @index.setter
    def index(self, value):
        if hasattr(self.small, "index"):
            self.small.index = value

    def _complete_one(self, model, messages, tools, on_retry):
        if isinstance(model, ScriptedModel):
            return model.complete(messages, tools)
        return model.complete(messages, tools, on_retry=on_retry)

    def complete(self, messages, tools, *, on_retry=None):
        prices = price_table()
        started = time.perf_counter()
        reason = None
        stall_gate = None
        if self._gate_run >= 2 and self._last_gate:
            stall_gate = self._last_gate
            self._gate_run = 0
            self._last_gate = None
        require_confidence = getattr(self.small, "name", "") == "foundry"
        if stall_gate:
            small_turn = ModelTurn(
                tool_calls=[], text="", prompt_tokens=0, completion_tokens=0,
                cost_usd=0.0, latency_s=0.0,
            )
            reason = "stall"
        else:
            try:
                small_turn = absorb_decision_args(self._complete_one(self.small, messages, tools, on_retry))
            except EmptyCompletion:
                small_turn = ModelTurn(
                    tool_calls=[], text="", prompt_tokens=0, completion_tokens=0,
                    cost_usd=0.0, latency_s=0.0,
                )
                reason = "EmptyCompletion"
        confidence_missing = False
        if reason is None:
            reason, confidence_missing = _small_problem(
                small_turn, tools, require_confidence=require_confidence,
            )
        retried = False
        if reason is None and confidence_missing:
            retry_messages = list(messages) + [{
                "role": "user",
                "content": (
                    "Same tool call. Add reason as one sentence and confidence as a number from 0 to 1. "
                    "Do not change the tool."
                ),
            }]
            retry_turn = absorb_decision_args(
                self._complete_one(self.small, retry_messages, tools, on_retry)
            )
            retried = True
            retry_problem, retry_missing = _small_problem(
                retry_turn, tools, require_confidence=require_confidence,
            )
            small_turn.prompt_tokens += retry_turn.prompt_tokens
            small_turn.completion_tokens += retry_turn.completion_tokens
            small_turn.cost_usd += retry_turn.cost_usd
            if retry_problem is None and not retry_missing:
                retry_turn.prompt_tokens = small_turn.prompt_tokens
                retry_turn.completion_tokens = small_turn.completion_tokens
                retry_turn.cost_usd = small_turn.cost_usd
                small_turn = retry_turn
                confidence_missing = False
        routing_decision = "stay"
        form = getattr(small_turn, "confidence_form", None)
        if stall_gate:
            routing_decision = "escalate:stall:" + stall_gate
        elif reason:
            self.confidence_missing_streak = 0
            routing_decision = "escalate:" + reason
        elif confidence_missing:
            self.confidence_missing_streak += 1
            if self.confidence_missing_streak >= confidence_missing_limit():
                reason = "confidence_missing"
                routing_decision = "escalate:confidence_missing"
            else:
                routing_decision = "confidence_missing"
        else:
            self.confidence_missing_streak = 0
            if retried and form:
                routing_decision = "retry:" + form
            elif retried:
                routing_decision = "retry:confidence"
            elif form:
                routing_decision = "normalize:" + form
        tool_name = small_turn.tool_calls[0].name if small_turn.tool_calls else None
        if reason is None and tool_name:
            run = self._same_tool_run + 1 if tool_name == self._last_small_tool else 1
            if run >= stall_turn_limit():
                reason = "stall"
                routing_decision = "escalate:stall:" + tool_name
                self._last_small_tool = None
                self._same_tool_run = 0
            else:
                self._last_small_tool = tool_name
                self._same_tool_run = run
        elif reason:
            self._last_small_tool = None
            self._same_tool_run = 0
        small_row = _usage_row(self.small_model_id, small_turn, "small", prices)
        if reason is None:
            chosen = small_turn
            large_row = None
            tier = "small"
            model_id = self.small_model_id
        else:
            large_turn = absorb_decision_args(self._complete_one(self.large, messages, tools, on_retry))
            large_row = _usage_row(self.large_model_id, large_turn, "large", prices)
            chosen = large_turn
            tier = "large"
            model_id = self.large_model_id
            if not chosen.tool_calls and not (chosen.text or "").strip():
                raise EmptyCompletion("The large model returned an empty completion.")
        cost = small_row["cost_usd"] + (large_row["cost_usd"] if large_row else 0)
        routing = {
            "answered_by": tier,
            "model_id": model_id,
            "escalation_reason": reason,
            "routing_decision": routing_decision,
            "confidence_missing_streak": self.confidence_missing_streak,
            "models": {"small": small_row, "large": large_row},
        }
        decision = chosen.decision or decision_from_text(chosen.text, chosen.tool_calls[0].name if chosen.tool_calls else None)
        return ModelTurn(
            tool_calls=chosen.tool_calls,
            text=chosen.text,
            prompt_tokens=small_turn.prompt_tokens + (chosen.prompt_tokens if tier == "large" else 0),
            completion_tokens=small_turn.completion_tokens + (chosen.completion_tokens if tier == "large" else 0),
            cost_usd=round(cost, 6),
            latency_s=time.perf_counter() - started,
            decision=decision,
            confidence=chosen.confidence,
            routing=routing,
        )
