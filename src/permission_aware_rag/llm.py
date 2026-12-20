"""Generation models: the local model and Claude, behind one small interface, and their recordings.

- `local`: Qwen4-35B-A3B served by llama-server on this machine (OpenAI-compatible API). Nothing
  leaves the machine.
- `claude`: Claude Opus 5.5. The API answers one question at a time; the evaluations send theirs
  through the Message Batches API, at half price, with the system prompt cached.

Every request is keyed by the hash of everything that shapes its answer. `Recorded` replays
answers saved under that key, so tests, `make check` and the evaluations run with no model and
no key; a changed prompt, model or parameter misses its recording and fails loudly. Keys are read
from the environment and never logged.
"""

from __future__ import annotations

import hashlib
import json
import os
import time
from collections.abc import Callable, Mapping
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Any, Literal, Protocol, cast

if TYPE_CHECKING:
    from openai.types.chat import ChatCompletion

type Mode = Literal["replay", "record", "live"]
type Schema = Mapping[str, Any]

LOCAL_URL = "http://127.0.0.1:8642/v1"


@dataclass(frozen=True, slots=True)
class Prompt:
    """One request: a system prompt shared by many requests, a user turn, an output schema."""

    system: str
    user: str
    schema: Schema


@dataclass(frozen=True, slots=True)
class Usage:
    """Tokens billed for one request."""

    input_tokens: int = 0
    output_tokens: int = 0
    cache_read_tokens: int = 0
    cache_write_tokens: int = 0


@dataclass(frozen=True, slots=True)
class Reply:
    """A raw model answer and what it cost to get. Empty text means no usable answer."""

    text: str
    usage: Usage = field(default_factory=Usage)
    seconds: float = 0.0


@dataclass(frozen=True, slots=True)
class Spec:
    """Everything that shapes an answer, so that a recorded answer is only reused for it."""

    provider: str
    model: str
    params: Mapping[str, Any] = field(default_factory=dict[str, Any])
    batch: bool = False
    max_tokens: int = 4000


class Generator(Protocol):
    """Sends prompts to a model."""

    @property
    def spec(self) -> Spec:
        """What answers."""
        ...

    def complete(self, prompts: Mapping[str, Prompt]) -> dict[str, Reply]:
        """Answer every prompt, keyed as given."""
        ...


class ModelError(RuntimeError):
    """The model could not be reached or gave no answer."""


def _calling(call: Callable[..., Any]) -> Callable[..., Any]:
    """`call`, with the SDKs' errors (unreachable server, refused key, overload) as ModelError."""

    def wrapped(*args: Any, **kwargs: Any) -> Any:
        try:
            return call(*args, **kwargs)
        except Exception as error:
            if type(error).__module__.split(".")[0] in {"openai", "anthropic", "httpx"}:
                raise ModelError(f"{type(error).__name__}: the model could not answer") from error
            raise

    return wrapped


def api_key(name: str) -> str:
    """A key from the environment. Its value never appears in a message."""
    value = os.environ.get(name, "").strip()
    if not value:
        raise ModelError(f"{name} is not set; pass --env-file or export it")
    return value


def local_url() -> str:
    """`RAG_LLM_URL`: the local model's OpenAI-compatible endpoint."""
    return os.environ.get("RAG_LLM_URL") or LOCAL_URL


class OpenAICompatible:
    """A chat-completions endpoint with JSON-schema output, such as llama-server."""

    def __init__(self, spec: Spec, base_url: str | None = None) -> None:
        from openai import OpenAI  # noqa: PLC0415 - only live calls load the SDK

        self.spec = spec
        url = base_url or local_url()
        self.client = OpenAI(base_url=url, api_key="local", max_retries=2, timeout=600)

    def complete(self, prompts: Mapping[str, Prompt]) -> dict[str, Reply]:
        """One request at a time: the local server answers one at a time anyway."""
        replies: dict[str, Reply] = {}
        params = dict(self.spec.params)
        extra_body = params.pop("extra_body", None)
        for key, prompt in prompts.items():
            start = time.monotonic()
            # Parameters vary per provider, so the SDK's overloads cannot type this call.
            create = cast(Any, self.client.chat.completions).create
            response = cast(
                "ChatCompletion",
                _calling(create)(
                    model=self.spec.model,
                    max_tokens=self.spec.max_tokens,
                    messages=[
                        {"role": "system", "content": prompt.system},
                        {"role": "user", "content": prompt.user},
                    ],
                    response_format={
                        "type": "json_schema",
                        "json_schema": {"name": "reply", "schema": prompt.schema, "strict": True},
                    },
                    extra_body=extra_body,
                    **params,
                ),
            )
            usage = response.usage
            choice = response.choices[0]
            replies[key] = Reply(
                text="" if choice.finish_reason == "length" else choice.message.content or "",
                usage=Usage(
                    input_tokens=usage.prompt_tokens if usage else 0,
                    output_tokens=usage.completion_tokens if usage else 0,
                ),
                seconds=round(time.monotonic() - start, 2),
            )
        return replies


def _claude_params(spec: Spec, prompt: Prompt) -> dict[str, Any]:
    return {
        "model": spec.model,
        "max_tokens": spec.max_tokens,
        # The system prompt is the same for every question: cached, it is billed once per batch.
        "system": [{"type": "text", "text": prompt.system, "cache_control": {"type": "ephemeral"}}],
        "output_config": {
            "format": {"type": "json_schema", "schema": dict(prompt.schema)},
            **spec.params,
        },
        "messages": [{"role": "user", "content": prompt.user}],
    }


def _claude_reply(message: Any, seconds: float) -> Reply:
    text = next((b.text for b in message.content if b.type == "text"), "")
    if message.stop_reason in {"refusal", "max_tokens"}:
        text = ""  # never half a JSON object
    u = message.usage
    return Reply(
        text=text,
        usage=Usage(
            input_tokens=u.input_tokens,
            output_tokens=u.output_tokens,
            cache_read_tokens=u.cache_read_input_tokens or 0,
            cache_write_tokens=u.cache_creation_input_tokens or 0,
        ),
        seconds=seconds,
    )


class Claude:
    """Claude, one request at a time: for the API, where someone waits for the answer."""

    def __init__(self, spec: Spec) -> None:
        import anthropic  # noqa: PLC0415 - only live calls load the SDK

        self.spec = spec
        self.client = anthropic.Anthropic(api_key=api_key("ANTHROPIC_API_KEY"))

    def complete(self, prompts: Mapping[str, Prompt]) -> dict[str, Reply]:
        """Send each prompt and wait for its answer."""
        replies: dict[str, Reply] = {}
        for key, prompt in prompts.items():
            start = time.monotonic()
            create = cast(Any, self.client.messages).create
            message = _calling(create)(**_claude_params(self.spec, prompt))
            replies[key] = _claude_reply(message, round(time.monotonic() - start, 2))
        return replies


BATCH_WAIT = 2 * 3600
"""Seconds before an unfinished batch is canceled: most end within the hour."""


class ClaudeBatch:
    """Claude through the Message Batches API: half price, usually within the hour."""

    def __init__(self, spec: Spec, poll_seconds: float = 30) -> None:
        import anthropic  # noqa: PLC0415 - only live calls load the SDK

        self.spec = spec
        self.poll_seconds = poll_seconds
        self.client = anthropic.Anthropic(api_key=api_key("ANTHROPIC_API_KEY"))

    def complete(self, prompts: Mapping[str, Prompt]) -> dict[str, Reply]:
        """Send one batch, wait for it, read every result."""
        ids = {f"r{n:04d}": key for n, key in enumerate(prompts)}
        requests = [
            {"custom_id": custom_id, "params": _claude_params(self.spec, prompts[key])}
            for custom_id, key in ids.items()
        ]
        batches = cast(Any, self.client.messages.batches)
        start = time.monotonic()
        batch = _calling(batches.create)(requests=requests)
        canceled = False
        while batch.processing_status != "ended":
            if not canceled and time.monotonic() - start > BATCH_WAIT:
                # Answers already given are kept and billed; the rest come back empty.
                batches.cancel(batch.id)
                canceled = True
            time.sleep(self.poll_seconds)
            batch = _calling(batches.retrieve)(batch.id)
        seconds = round(time.monotonic() - start, 2)
        replies = {key: Reply("", Usage(), seconds) for key in prompts}
        for result in _calling(batches.results)(batch.id):
            if result.result.type == "succeeded":
                # A batch has no per-request latency: each answer carries the batch's wait.
                replies[ids[result.custom_id]] = _claude_reply(result.result.message, seconds)
        return replies


SPECS: dict[str, Spec] = {
    # Qwen4-35B-A3B served by llama-server, without reasoning, at temperature 0.
    "local": Spec(
        "local",
        "qwen4",
        {"temperature": 0, "extra_body": {"chat_template_kwargs": {"enable_thinking": False}}},
    ),
    "claude": Spec("claude", "claude-opus-5-5", {"effort": "medium"}),
}
"""One configuration per provider. Changing one invalidates its recordings."""


def live(spec: Spec) -> Generator:
    """The generator that really calls the model `spec` names."""
    if spec.provider == "local":
        return OpenAICompatible(spec)
    if spec.provider == "claude":
        return ClaudeBatch(spec) if spec.batch else Claude(spec)
    raise ValueError(f"unknown provider {spec.provider!r}: use `local` or `claude`")


class MissingRecordingError(LookupError):
    """Replay was asked for prompts that were never recorded."""


def request_key(spec: Spec, prompt: Prompt) -> str:
    """A stable hash of everything that shapes one answer. Batch or not, the answer is the same."""
    shape = {
        "provider": spec.provider,
        "model": spec.model,
        "params": spec.params,
        "max_tokens": spec.max_tokens,
        "system": prompt.system,
        "schema": prompt.schema,
        "user": prompt.user,
    }
    data = json.dumps(shape, sort_keys=True, ensure_ascii=False).encode()
    return hashlib.sha256(data).hexdigest()


def _reply(data: Mapping[str, Any]) -> Reply:
    return Reply(str(data["text"]), Usage(**data["usage"]), float(data["seconds"]))


class Recorded:
    """Replays recorded answers; in `record` mode, asks the live model for the missing ones.

    Recordings live in `path`, one file per provider and use. `live` mode calls the model every
    time and records nothing.
    """

    def __init__(
        self,
        spec: Spec,
        path: Path,
        mode: Mode = "replay",
        connect: Callable[[Spec], Generator] = live,
    ) -> None:
        self.spec = spec
        self.path = path
        self.mode = mode
        self.connect = connect
        self.fresh: dict[str, Reply] = {}
        """Answers that came from a real call in this run, by request key."""

    def stored(self) -> dict[str, dict[str, Any]]:
        """The recorded answers, by request key."""
        if self.mode == "live" or not self.path.is_file():
            return {}
        return json.loads(self.path.read_text(encoding="utf-8"))["answers"]

    def complete(self, prompts: Mapping[str, Prompt]) -> dict[str, Reply]:
        """Answer from the recording, calling the model only where `mode` allows."""
        keys = {name: request_key(self.spec, prompt) for name, prompt in prompts.items()}
        stored = self.stored()
        missing = {name: p for name, p in prompts.items() if keys[name] not in stored}
        if missing and self.mode == "replay":
            raise MissingRecordingError(
                f"{len(missing)} of {len(prompts)} prompts were never recorded for "
                f"{self.spec.provider}/{self.spec.model} in {self.path}; record them first"
            )
        replies = {name: _reply(stored[keys[name]]) for name in prompts if name not in missing}
        if missing:
            # Identical prompts are asked once: they share a key, so they must share an answer.
            unique = {keys[name]: prompt for name, prompt in missing.items()}
            answers = self.connect(self.spec).complete(unique)
            for name in missing:
                reply = answers[keys[name]]
                self.fresh[keys[name]] = reply
                replies[name] = reply
                # An empty reply is a failed request (an error, a cut-off): never recorded, so the
                # next `record` asks again instead of replaying the failure.
                if reply.text:
                    stored[keys[name]] = asdict(reply)
            if self.mode == "record":
                self._save(stored)
        return replies

    def prune(self, keep: set[str]) -> None:
        """Drop recordings whose key is not in `keep`: prompts that no run asks any more."""
        stored = self.stored()
        if set(stored) - keep:
            self._save({k: v for k, v in stored.items() if k in keep})

    def _save(self, answers: dict[str, dict[str, Any]]) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        data = {
            "provider": self.spec.provider,
            "model": self.spec.model,
            "params": self.spec.params,
            "answers": dict(sorted(answers.items())),
        }
        text = json.dumps(data, indent=1, sort_keys=True, ensure_ascii=False) + "\n"
        self.path.write_text(text, encoding="utf-8")


@dataclass(frozen=True, slots=True)
class Price:
    """US dollars per million tokens."""

    input: float
    output: float
    cache_read: float = 0.0
    cache_write: float = 0.0


PRICES: dict[str, Price] = {
    # The local model runs on the machine: no bill, only electricity.
    "qwen4": Price(0, 0),
    # platform.claude.com, December 2026: US$ per million tokens; cache reads cost 0.05x the input
    # price, cache writes 1.25x.
    "claude-opus-5-5": Price(4.0, 20.0, cache_read=0.20, cache_write=5.0),
}
BATCH_DISCOUNT = 0.5


def cost(model: str, usage: Usage, *, batch: bool) -> float:
    """What one request cost, in US dollars."""
    price = PRICES[model]
    total = (
        usage.input_tokens * price.input
        + usage.output_tokens * price.output
        + usage.cache_read_tokens * price.cache_read
        + usage.cache_write_tokens * price.cache_write
    )
    return total * (BATCH_DISCOUNT if batch else 1.0) / 1_000_000


def load_env_file(path: Path, wanted: tuple[str, ...] = ("ANTHROPIC_API_KEY", "RAG_")) -> None:
    """Read `KEY=value` lines into the environment, without printing any of them.

    Variables already set win. Only the names this tool reads are taken from the file.
    """
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip().removeprefix("export ").strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = (part.strip() for part in line.split("=", 1))
        if key.startswith(wanted) and key not in os.environ:
            os.environ[key] = value.strip("\"'")
