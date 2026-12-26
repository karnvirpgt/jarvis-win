"""Direct web search through Claude's server-side web search tool. No browser is opened."""

from datetime import date
import traceback

import anthropic

import jarvis_win_tools as win

# Fast model that answered a live search on this key on 2026-12-26.
# Set CLAUDE_SEARCH_MODEL in .env to use another one. It must accept the effort setting.
DEFAULT_MODEL = "claude-haiku-5-5"
SEARCH_TOOL = {"type": "web_search_20250305", "name": "web_search", "max_uses": 2}
TIMEOUT_S = 20
MAX_TOKENS = 2048
SUMMARY_LIMIT = 600
SOURCE_LIMIT = 3
INSTRUCTION = (
    "Always search the web first, then answer only from what you found in 2 or 3 short factual sentences. "
    "Plain text only, with no lists, headings or links, because the answer is spoken aloud. "
    "Give the answer itself. Do not comment on the sources unless they leave the answer unsettled. "
    "If they do not answer the question, say so instead of guessing."
)
NO_GUESS = "Nothing was found, so do not guess an answer."
_settings = {"key": None, "model": DEFAULT_MODEL}


def configure(config):
    _settings["key"] = config.get("ANTHROPIC_API_KEY")
    _settings["model"] = config.get("CLAUDE_SEARCH_MODEL") or DEFAULT_MODEL


def _shorten(text):
    text = " ".join(text.split())
    if len(text) <= SUMMARY_LIMIT:
        return text
    cut = text[:SUMMARY_LIMIT]
    end = cut.rfind(". ")
    return cut[:end + 1] if end > 0 else cut.rsplit(" ", 1)[0] + "..."


def summarize(response):
    """Turn a search response into a short answer plus the sources Claude cited."""
    if response.stop_reason != "end_turn":
        return f"web_search failed: Claude stopped early ({response.stop_reason}). {NO_GUESS}"
    # A failed search still arrives as a normal reply, with an error object where the result list would be.
    results = [block.content for block in response.content if block.type == "web_search_tool_result"]
    errors = [result.error_code for result in results if not isinstance(result, list)]
    if results and len(errors) == len(results):
        return f"web_search failed: the search tool returned {', '.join(dict.fromkeys(errors))}. {NO_GUESS}"
    # Text before the last search is only Claude saying what it is about to look up.
    last = max((i for i, block in enumerate(response.content) if block.type == "web_search_tool_result"), default=-1)
    texts = [block for block in response.content[last + 1:] if block.type == "text"]
    answer = _shorten("".join(block.text for block in texts))
    if not answer:
        return "The web search returned no answer."
    if not results:
        return f"{answer}\nSources: none. Claude did not search the web, so this may be out of date."
    cited = {cite.url: cite.title or cite.url for block in texts for cite in block.citations or []
             if cite.type == "web_search_result_location"}
    if not cited:
        return f"{answer}\nSources: none cited, so treat this as unconfirmed."
    return "\n".join([answer, "Sources:", *[f"{title}: {url}" for url, title in cited.items()][:SOURCE_LIMIT]])


def web_search(query):
    query = win.redact(query).strip()
    if not query:
        return "Say what to search for."
    if not _settings["key"]:
        return "web_search is unavailable because ANTHROPIC_API_KEY is missing."
    try:
        with anthropic.Anthropic(api_key=_settings["key"], timeout=TIMEOUT_S, max_retries=1) as client:
            response = client.messages.create(
                model=_settings["model"],
                max_tokens=MAX_TOKENS,
                system=f"{INSTRUCTION} Today is {date.today().isoformat()}.",
                output_config={"effort": "low"},
                tools=[SEARCH_TOOL],
                messages=[{"role": "user", "content": query}],
            )
    except anthropic.APIStatusError as exc:
        traceback.print_exc()
        return f"web_search failed: Claude returned {exc.status_code} {exc.type or 'error'}. {NO_GUESS}"
    except anthropic.APITimeoutError:
        traceback.print_exc()
        return f"web_search failed: no answer within {TIMEOUT_S} seconds. {NO_GUESS}"
    except anthropic.APIConnectionError:
        traceback.print_exc()
        return f"web_search failed: could not reach Claude. Check the internet connection. {NO_GUESS}"
    return summarize(response)
