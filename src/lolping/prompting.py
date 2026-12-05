"""Default and custom DSH follow-up prompts.

DeepPing is not a game recogniser: the follow-up asks the agent what is visible
around the cursor and whether anything is worth acting on. Users may replace the
template in Settings; ``{label}`` is the only placeholder.
"""

from __future__ import annotations

from typing import Any

DEFAULT_DANGER_PROMPT = (
    "[DeepPing ping: {label}]\n"
    "The previous agent approach has been stopped. "
    "Inspect this fresh screenshot, explain what should change, "
    "and only continue when the correction is clear.\n"
    "Do not discuss the ping or session mechanism."
)

DEFAULT_DSH_FOLLOWUP_PROMPT = (
    "[DeepPing ping: {label}]\n"
    "Attached is a screenshot of the area around the cursor at ping time.\n"
    "In 1-2 sentences, say what is visible and what, if anything, is worth acting on.\n"
    "Do not discuss the ping or session mechanism.\n"
    'If the screenshot is not informative, reply only with "Nothing actionable."'
)


def template_for_sector(config: Any, index: int) -> tuple[str, str]:
    """Return ``(template, source)`` honouring the per-sector override."""
    prompts = getattr(config, "dsh_sector_prompts", None) or {}
    override = prompts.get(index) if isinstance(prompts, dict) else None
    if isinstance(override, str) and override.strip():
        return override, "sector"
    global_prompt = getattr(config, "dsh_followup_prompt", "") or ""
    if str(global_prompt).strip():
        return str(global_prompt), "default"
    return DEFAULT_DSH_FOLLOWUP_PROMPT, "builtin"


def resolve_followup_prompt(
    template: str | None, label: str, window_line: str = ""
) -> str:
    """Resolve ``{label}`` / ``{window}``; append the window line if missing."""
    text = (template or "").strip() or DEFAULT_DSH_FOLLOWUP_PROMPT
    text = text.replace("{label}", str(label or "ping"))
    if window_line:
        if "{window}" in text:
            text = text.replace("{window}", window_line)
        else:
            text = text.rstrip() + "\nWindow: " + window_line
    else:
        text = text.replace("{window}", "")
    return text.strip()
