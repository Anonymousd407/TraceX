"""Find public professional profile candidates in a web index, without visiting member pages."""
from html import unescape
import re
from unicodedata import category, normalize
from urllib.parse import unquote, urlsplit

from .base import Adapter, profile, require
from ..models import Outcome, clean, safe_url
from ..transport import Failure

QUERY_PUNCTUATION = str.maketrans({"“": '"', "”": '"', "’": "'", "‘": "'", "‐": "-", "‑": "-"})


def member_slug(value):
    return (isinstance(value, str) and 1 <= len(value) <= 120 and value[0].isalnum()
            and all(c.isalnum() or category(c).startswith("M") or c in "-_" for c in value))


def indexed_profile(url, section):
    parsed = urlsplit(safe_url(url))
    if not re.fullmatch(r"(?:(?:www|[a-z]{2})\.)?linkedin\.com", parsed.netloc.lower()):
        return None
    path = parsed.path.removesuffix("/").split("/")
    if len(path) == 3 and path[1] == section:
        slug = unquote(path[2], errors="replace")
        if member_slug(slug):
            return slug, parsed.geturl()


def indexed_member(url):
    return indexed_profile(url, "in")


def name_words(name):
    if not isinstance(name, str):
        return []
    normalized = normalize("NFKC", name).casefold()
    return "".join(c if c.isalnum() or category(c).startswith("M") else " " for c in normalized).split()


def indexed_display(title):
    # Professional headlines and site branding follow the leading public display name.
    return re.split(r"\s+[|–—-]\s+|\s*\|\s*", title, maxsplit=1)[0].strip()


def normalized_query(text):
    return " ".join(normalize("NFKC", text).translate(QUERY_PUNCTUATION).casefold().split())


def same_search_subject(executed, value, section="in"):
    """Allow formatting and the equivalent LinkedIn scope, retaining the entire ordered subject."""
    if not isinstance(executed, str) or len(executed) > 512:
        return False
    words = normalized_query(executed).split()
    scopes = {f"site:{domain}{path}" for domain in ("linkedin.com", "www.linkedin.com")
              for path in ("", "/", f"/{section}", f"/{section}/")}
    if words and words[0] in scopes:
        words = words[1:]
    elif words and words[-1] in scopes:
        words = words[:-1]
    subject = " ".join(words)
    if len(subject) >= 2 and subject[0] == subject[-1] == '"':
        subject = subject[1:-1].strip()
    return bool(subject) and subject == normalized_query(value)


async def search_index(get, headers, value, section):
    query = f'"{value}"'
    data = await get("/search", headers=headers, read_json={
        "query": query, "include_domains": ["linkedin.com"], "exact_match": True,
        "search_depth": "basic", "max_results": 10,
        "include_raw_content": False, "include_answer": False, "include_images": False,
    })
    try:
        return (query, *parse_index_response(data, value, section))
    except Failure as exc:
        raise Failure(exc.outcome, exc.reason, 200) from None


def parse_index_response(data, value, section):
    executed = require(data, "query")
    if not same_search_subject(executed, value, section):
        raise Failure(Outcome.ERROR, "Tavily returned a different search subject or scope. Results discarded.", 200)
    rows = require(data, "results", list)[:10]
    seen = set()
    matches = []
    expected = name_words(value)
    for result in rows:
        target = indexed_profile(require(result, "url"), section)
        title = clean(unescape(require(result, "title")))
        display = indexed_display(title)
        if not target or not expected or name_words(display) != expected:
            continue
        slug, url = target
        if slug.casefold() in seen:
            continue
        seen.add(slug.casefold())
        matches.append((slug, url, title, display))
    return executed, len(rows), matches


async def search_linkedin(ctx, value):
    query, executed, count, matches = await search_index(ctx.get, ctx.bearer(), value, "in")
    for slug, url, title, display in matches:
        row = profile("linkedin", slug, None, url)
        row.update(record_type="name_candidate", display_name=display, index_title=title,
                   search_query=query, executed_query=executed, account_type="Indexed LinkedIn member profile",
                   association="Public search index matches this name and profile URL. Identity and current profile visibility are unconfirmed.")
        ctx.found(row)
    if not matches:
        reason = f"No matching LinkedIn member profile in {count} public web results inspected. Other profiles may exist."
        ref = ctx.retain(dict(record_type="scoped_search_negative", http_status=200, interpretation=reason,
                              search_query=query, executed_query=executed, inspected=count))
        ctx.outcome(Outcome.NOT_FOUND, reason, [ref])


LINKEDIN_SEARCH = Adapter("linkedin-search", "https://api.tavily.com", "Find named public LinkedIn member profiles in Tavily's web index",
                          search_linkedin, kind="name", platform="linkedin", secret="TRACEX_TAVILY_API_KEY")
