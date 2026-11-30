"""Default and custom DSH follow-up prompts.

DeepPing is not a game recogniser: the follow-up asks the agent what is visible
around the cursor and whether anything is worth acting on. Users may replace the
template in Settings; ``{label}`` is the only placeholder.
"""

from __future__ import annotations

DEFAULT_DSH_FOLLOWUP_PROMPT = (
    "[DeepPing ping: {label}]\n"
    "Attached is a screenshot of the area around the cursor at ping time.\n"
    "In 1-2 sentences, say what is visible and what, if anything, is worth acting on.\n"
    "Do not discuss the ping or session mechanism.\n"
    'If the screenshot is not informative, reply only with "Nothing actionable."'
)


def resolve_followup_prompt(template: str | None, label: str) -> str:
    """Substitute ``{label}``; blank templates fall back to the default."""
    text = (template or "").strip() or DEFAULT_DSH_FOLLOWUP_PROMPT
    return text.replace("{label}", str(label or "ping"))
