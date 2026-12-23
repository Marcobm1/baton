"""Model pickers from the installed CLIs. Discovery never submits a user prompt."""
import difflib
import json
import logging
import os
import re
import subprocess
import threading
import time

from . import model_lists
from .i18n import STRINGS
from .ping import _NO_WINDOW, agent_env, find_agy, find_claude, find_codex

_cache = {}
_refreshing: set[str] = set()      # agents whose list is being re-read in the background
_refresh_lock = threading.Lock()

KNOWN_OPENCODE_GO_MODELS = (
    "opencode-go/beam-free",
    "opencode-go/claude-haiku-5-5",
    "opencode-go/deepseek-v4-pro",
    "opencode-go/deepseek-v4.1-flash",
    "opencode-go/gemini-4-argon",
    "opencode-go/glm-5.3",
    "opencode-go/glm-5.3-flash",
    "opencode-go/gpt-5.6-luna",
    "opencode-go/gpt-6-luna",
    "opencode-go/grok-4.7",
    "opencode-go/hungerg-free",
    "opencode-go/hy3",
    "opencode-go/hy4",
    "opencode-go/hy4-flash-free",
    "opencode-go/hy4-preview",
    "opencode-go/iceman-contributor-free",
    "opencode-go/kimi-k2.7-code",
    "opencode-go/kimi-k3",
    "opencode-go/kimi-k3.1-pro",
    "opencode-go/longcat-2.5",
    "opencode-go/mimo-v2.6-flash",
    "opencode-go/mimo-v2.6-pro",
    "opencode-go/minimax-m3",
    "opencode-go/minimax-m3.1-flash",
    "opencode-go/muse-spark-1.2-contributor",
    "opencode-go/muse-spark-1.3-contributor",
    "opencode-go/qwen3.7-plus",
    "opencode-go/qwen3.8-flash",
    "opencode-go/qwen3.8-max",
    "opencode-go/qwen4-max",
    "opencode-go/step-5-preview",
)


def opencode_groups(models: list[str], t: dict[str, str] | None = None,
                    active_families: set[str] | None = None) -> list[dict]:
    """Group OpenCode models by provider with clear labels for OpenCode Go vs pay-as-you-go."""
    labels = t or STRINGS["en"]
    active = {f.casefold() for f in (active_families or ()) if f}
    by_provider: dict[str, list[str]] = {}
    for model in models:
        provider = model.split("/", 1)[0] if "/" in model else model
        by_provider.setdefault(provider, []).append(model)
    order = sorted(
        by_provider,
        key=lambda p: (
            (0, 0) if p == "opencode-go"
            else (1, 0) if p == "opencode"
            else (2, 0 if any(f in p.casefold() for f in active) else 1)
        ),
    )
    groups = []
    for provider in order:
        if provider == "opencode-go":
            label = labels.get("oc_group_go", STRINGS["en"]["oc_group_go"])
        elif provider == "opencode":
            label = labels.get("oc_group_payg", STRINGS["en"]["oc_group_payg"])
        else:
            label = provider
        groups.append({
            "provider": provider,
            "label": label,
            "included": provider == "opencode-go",
            "payg": provider == "opencode",
            "models": by_provider[provider],
        })
    return groups


_MODEL_BRANDS = {
    "gpt": "GPT", "glm": "GLM", "hy": "HY", "deepseek": "DeepSeek",
    "minimax": "MiniMax", "qwen": "Qwen", "claude": "Claude", "gemini": "Gemini",
    "grok": "Grok", "kimi": "Kimi", "llama": "Llama", "mistral": "Mistral",
    "codestral": "Codestral", "devstral": "Devstral", "mimo": "MiMo",
    "longcat": "LongCat", "openai": "OpenAI", "phi": "Phi", "gemma": "Gemma",
}


def readable_model_name(model_id: str, label: str = "") -> str:
    """Turn a raw CLI model slug into a short human-readable display name.

    Prefers an explicit catalog display label when the CLI provides one
    (e.g. "Gemini 4 Neon", "Claude Opus 4.6"). Otherwise strips any
    ``provider/`` prefix and formats hyphenated tokens cleanly.
    """
    clean_label = (label or "").strip()
    if clean_label and clean_label != model_id:
        return clean_label
    slug = (model_id or "").strip()
    if not slug:
        return ""
    if "/" in slug:
        slug = slug.split("/", 1)[1]
    raw_parts = [p for p in re.split(r"[-_]+", slug) if p]
    if not raw_parts:
        return model_id
    out: list[str] = []
    i = 0
    while i < len(raw_parts):
        part = raw_parts[i]
        low = part.lower()
        # Merge adjacent short numeric parts like `claude-haiku-5-5` -> `5.5`.
        if part.isdigit() and len(part) <= 2 and i + 1 < len(raw_parts) and raw_parts[i + 1].isdigit() and len(raw_parts[i + 1]) <= 2:
            out.append(f"{part}.{raw_parts[i + 1]}")
            i += 2
            continue
        m_brand = re.fullmatch(r"([a-z]{2,})(\d+(?:\.\d+)*)", low)
        if m_brand:
            head, ver = m_brand.groups()
            out.append(_MODEL_BRANDS.get(head, head.capitalize()))
            out.append(ver)
            i += 1
            continue
        m_ver = re.fullmatch(r"([a-z])(\d+(?:\.\d+)*)", low)
        if m_ver:
            letter, ver = m_ver.groups()
            out.append((letter if letter == "o" else letter.upper()) + ver)
            i += 1
            continue
        if low in _MODEL_BRANDS:
            out.append(_MODEL_BRANDS[low])
        elif part.isdigit() or re.fullmatch(r"\d+(?:\.\d+)+", part):
            out.append(part)
        else:
            out.append(part[:1].upper() + part[1:])
        i += 1
    return " ".join(out)


def _model_tokens(slug: str) -> list[str]:
    return re.findall(r"[a-z]+|\d+(?:\.\d+)?", slug.lower())


def _common_prefix_len(a: list[str], b: list[str]) -> int:
    count = 0
    for x, y in zip(a, b, strict=False):
        if x != y:
            break
        count += 1
    return count


def closest_opencode_go_model(model: str, models: list[str] | None = None) -> str:
    """Return the closest included `opencode-go/...` model for a given model name."""
    if not model:
        return ""
    if model.startswith("opencode-go/"):
        return model
    candidates = [m for m in (models or ()) if m.startswith("opencode-go/")]
    if not candidates:
        candidates = list(KNOWN_OPENCODE_GO_MODELS)
    target = model.split("/", 1)[-1].lower()
    target_tokens = _model_tokens(target)
    if not target_tokens:
        return candidates[0]

    def score(candidate: str) -> tuple:
        slug = candidate.split("/", 1)[-1].lower()
        cand_tokens = _model_tokens(slug)
        same_family = bool(cand_tokens and cand_tokens[0] == target_tokens[0])
        prefix_tokens = _common_prefix_len(target_tokens, cand_tokens)
        shared_tokens = len(set(target_tokens) & set(cand_tokens))
        char_prefix = len(os.path.commonprefix([target, slug]))
        ratio = difflib.SequenceMatcher(None, target, slug).ratio()
        return (slug == target, prefix_tokens, same_family, shared_tokens, char_prefix, ratio)

    return max(candidates, key=score)


# Only Gemini models are offered through agy: its Claude and GPT models have a
# separate allowance and are already reachable through their own CLIs.
GEMINI_MODEL = re.compile(r"gemini-[\w.-]+")
GEMINI_EFFORTS = ("low", "medium", "high", "xhigh", "max")


def parse_agy_models(text: str) -> dict:
    """`agy models` lines ("gemini-4-neon-high<TAB>Gemini 4 Neon (High)") as
    {base model: {"label", "efforts"}}, the same shape as the other catalogs.

    agy lists one slug per model and thinking level; its own `--model` and
    `--effort` flags take them apart (`--model gemini-4-neon --effort high`),
    as its ACP server does (`model` + `thought_level`). A slug without a level
    suffix (the Orchestrators) is a model with no effort choice.
    """
    models: dict = {}
    for line in text.splitlines():
        slug, _, label = line.strip().partition("	")
        if not GEMINI_MODEL.fullmatch(slug):
            continue
        base, _, level = slug.rpartition("-")
        if level in GEMINI_EFFORTS and base:
            item = models.setdefault(base, {"label": re.sub(r"\s*\([^)]*\)$", "", label.strip()) or base,
                                            "efforts": []})
            item["efforts"].append(level)
        else:
            models.setdefault(slug, {"label": label.strip() or slug, "efforts": []})
    for item in models.values():
        item["efforts"].sort(key=GEMINI_EFFORTS.index)
    return models


def begin(kept: dict) -> None:
    """HX-102: the lists of the last time (`model_lists`), as ones that are due."""
    for agent in model_lists.CLIS:
        if kept.get(agent):
            _cache.setdefault(agent, (0, kept[agent]))


def catalog(agent: str) -> dict:
    """The agent's models, read from its CLI (1-2 s) and cached for 10 minutes.

    When the cache has expired but holds a list, that list is returned at once
    and a background thread reads a fresh one ("stale-while-revalidate"), so no
    page waits for `claude`, `codex` or `agy` after the first read: not even
    after a start, which begins with the lists of the last time (`begin`).
    """
    expires, previous = _cache.get(agent, (0, {}))
    if time.monotonic() < expires:
        return previous
    if previous:
        with _refresh_lock:
            start = agent not in _refreshing
            _refreshing.add(agent)
        if start:
            threading.Thread(target=_refresh, args=(agent,), daemon=True,
                             name=f"catalog-{agent}").start()
        return previous
    return _read_catalog(agent)


def _refresh(agent: str) -> None:
    previous = _cache.get(agent, (0, {}))[1]
    try:
        if not _read_catalog(agent) and previous:
            # A failed read keeps the last good list and tries again in 30 s.
            _cache[agent] = (time.monotonic() + 30, previous)
    except Exception as exc:
        logging.getLogger(__name__).warning("Could not refresh the %s model list (%s)",
                                            agent, type(exc).__name__)
    finally:
        with _refresh_lock:
            _refreshing.discard(agent)


def renew(agent: str) -> None:
    """HX-74: read the list again now, because its CLI has just changed. The old one stays when the
    new one cannot be read."""
    with _refresh_lock:
        _refreshing.add(agent)
    _refresh(agent)


FAST_TIERS = ("priority", "fast")      # Codex's service tiers that only answer sooner


def _codex_fast(model: dict) -> bool:
    """Whether Codex lists a faster service for it. A list that does not say so offers none."""
    tiers = [t.get("id") for t in model.get("service_tiers") or [] if isinstance(t, dict)]
    return any(t in FAST_TIERS for t in tiers or model.get("additional_speed_tiers") or [])


def _read_catalog(agent: str) -> dict:
    now = time.monotonic()
    models = {}
    if agent == "gemini":
        exe = find_agy()
        if not exe:
            return {}
        try:
            result = subprocess.run([exe, "models"], capture_output=True, text=True, encoding="utf-8",
                                    errors="replace", timeout=60, stdin=subprocess.DEVNULL,
                                    env=agent_env(), **_NO_WINDOW)
            models = parse_agy_models(result.stdout)
        except (OSError, subprocess.SubprocessError):
            models = {}
        _cache[agent] = (now + (600 if models else 30), models)
        model_lists.keep(agent, models)
        return models
    cmd = find_claude() if agent == "claude-code" else find_codex()
    if not cmd:
        return {}
    try:
        args = [cmd, "debug", "models"]
        request = ""
        if agent == "claude-code":
            args = [cmd, "-p", "--input-format", "stream-json", "--output-format",
                    "stream-json", "--verbose", "--no-session-persistence"]
            request = json.dumps({"type": "control_request", "request_id": "baton",
                                  "request": {"subtype": "initialize"}}) + "\n"
        result = subprocess.run(args, input=request, capture_output=True, text=True,
                                encoding="utf-8", errors="replace", timeout=15,
                                env=agent_env(), check=True, **_NO_WINDOW)
        if agent == "codex":
            rows = [(m["slug"], m["display_name"], [v["effort"] for v in m["supported_reasoning_levels"]], _codex_fast(m))
                    for m in json.loads(result.stdout)["models"] if m.get("visibility") == "list"]
        else:
            rows = []
            for line in result.stdout.splitlines():
                message = json.loads(line)
                response = message.get("response", {})
                if message.get("type") == "control_response" and response.get("request_id") == "baton":
                    rows = [(m["value"], m["displayName"], m.get("supportedEffortLevels") or [], m.get("supportsFastMode") is True)
                            for m in response["response"]["models"] if m["value"] != "default"]
                    break
        for value, label, efforts, fast in rows:
            if re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._:/-]*", value):
                models[value] = {"label": label, "efforts": [e for e in efforts if re.fullmatch("[a-z]+", e)],
                                 **({"fast": True} if fast else {})}       # HX-74: it can answer faster, for more
    except (OSError, subprocess.SubprocessError, KeyError, TypeError, ValueError):
        pass
    _cache[agent] = (now + (600 if models else 30), models)
    model_lists.keep(agent, models)
    return models
