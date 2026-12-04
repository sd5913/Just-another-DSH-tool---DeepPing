"""Search routing: text search vs image search, from a usability score."""

from __future__ import annotations

from dataclasses import dataclass
from urllib.parse import quote_plus

from . import ocr
from .config import Config

#: Kept in sync with ``ocr.HIGH_CONFIDENCE`` / ``ocr.LOW_CONFIDENCE``.
HIGH_CONFIDENCE = 60
LOW_CONFIDENCE = 25

#: Default browser search engine (the user's default browser opens these).
TEXT_SEARCH_URL = "https://www.google.com/search?q={query}"
IMAGE_SEARCH_URL = "https://lens.google.com/"

#: Optional later: a per-user template in the settings dialog.
SEARCH_TEMPLATE = TEXT_SEARCH_URL


def text_search_url(query: str, template: str = SEARCH_TEMPLATE) -> str:
    return template.format(query=quote_plus(query.strip()))


def image_search_url() -> str:
    return IMAGE_SEARCH_URL


@dataclass
class SearchDecision:
    mode: str          # "text" | "both" | "image"
    query: str
    score: int
    reason: str


def decide(text: str, score: int) -> SearchDecision:
    """Route one ping to a search strategy.

    * high score -> a text search with the recognised line
    * middle     -> text search now, image search available as a fallback
    * low        -> image search only
    """
    query = (text or "").strip()
    if not query or score < LOW_CONFIDENCE:
        return SearchDecision("image", query, score, "no usable text")
    if not ocr.plausible_query(query):
        return SearchDecision("image", query, score, "implausible text")
    if score >= HIGH_CONFIDENCE:
        return SearchDecision("text", query, score, "confident text")
    return SearchDecision("both", query, score, "ambiguous text")


#: Window titles that identify a browser well enough to paste into.
BROWSER_TITLE_TOKENS = (
    "chrome", "edge", "firefox", "brave", "opera", "vivaldi", "chromium",
)


def looks_like_browser(title: str) -> bool:
    token = (title or "").lower()
    return any(name in token for name in BROWSER_TITLE_TOKENS)


def should_auto_paste(previous: int, current: int, title: str) -> bool:
    """Paste only when the foreground window is a browser (never a game)."""
    if current == 0:
        return False
    lowered = (title or "").lower()
    if "deepping" in lowered or "deep ping" in lowered or "lolping" in lowered:
        return False
    if looks_like_browser(title):
        return True
    return current != previous


def urls_for(decision: SearchDecision) -> list[str]:
    """URLs for a decision: middle tier opens text + image search."""
    if decision.mode == "text":
        return [text_search_url(decision.query)]
    if decision.mode == "both":
        return [text_search_url(decision.query), image_search_url()]
    return [image_search_url()]
