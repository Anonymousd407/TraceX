import re
from dataclasses import dataclass
from urllib.parse import quote, urlsplit

from ..models import Outcome, clean, safe_url
from ..transport import Failure


def require(obj, key, types=str):
    val = obj.get(key) if isinstance(obj, dict) else None
    if isinstance(val, bool) or not isinstance(val, types) or val == "" or (types is int and val < 1):
        raise Failure(Outcome.ERROR, f"Missing or invalid provider field: {key}.")
    return val


def match(actual, expected, case_sensitive=False):
    if (actual == expected if case_sensitive else actual.casefold() == expected.casefold()):
        return
    raise Failure(Outcome.POSSIBLE_MATCH, "Provider returned a different account identifier.")


def handle(value, pattern=r"[A-Za-z0-9][A-Za-z0-9_.-]{0,63}"):
    if not re.fullmatch(pattern, value):
        raise Failure(Outcome.UNSUPPORTED_IDENTIFIER, "Handle syntax is unsupported on this platform.")
    return quote(value, safe="")


def profile(provider, name, account_id, url, description="", links=(), created_at=None, activity=None):
    url = safe_url(url)
    if not url:
        raise Failure(Outcome.ERROR, "Provider profile locator is invalid.")
    loc = urlsplit(url)
    paths = {
        "github": ({"github.com"}, "/" + name),
        "gitlab": ({"gitlab.com"}, "/" + name),
        "chess-com": ({"www.chess.com", "chess.com"}, "/member/" + name),
        "mastodon": ({"mastodon.social"}, "/@" + name.split("@")[0]),
        "tiktok": ({"www.tiktok.com", "tiktok.com"}, "/@" + name),
    }
    if provider in paths:
        hosts, expected_path = paths[provider]
        if loc.netloc.lower() not in hosts or loc.path.rstrip("/").casefold() != expected_path.casefold():
            raise Failure(Outcome.POSSIBLE_MATCH, "Returned profile URL conflicts with the platform identity.")
        if provider == "tiktok":
            url = "https://www.tiktok.com/@" + name
    description = clean(description)
    published = []

    def published_url(match):
        raw = match.group().rstrip(".,;!?)")
        url = safe_url(raw)
        if not url or "[email]" in url or "[phone]" in url:
            return "[link]"
        published.append(url)
        return url + match.group()[len(raw):]

    description = re.sub(r'https://[^\s<>"“”]+', published_url, description)
    return dict(provider=provider, handle=name, account_id=str(account_id) if account_id is not None else None,
                url=url, description=description,
                links=list(dict.fromkeys(link for v in (*links, *published) if (link := safe_url(v))))[:12],
                created_at=created_at if isinstance(created_at, str) else None,
                activity=activity or [], association="Candidate — matching public profile",
                evidence_ids=[])


@dataclass(frozen=True)
class Adapter:
    id: str
    origin: str
    operation: str
    lookup: object
    kind: str = "username"
    secret: str = ""
    explicit: bool = False
    version: str = "1"
    name_lookup: object = None
    platform: str = ""
    required_settings: tuple[str, ...] = ()
    supplementary: bool = False

    other_kinds: tuple[str, ...] = ()
    public_aliases: tuple[str, ...] = ()

    @property
    def kinds(self):
        return (self.kind, *self.other_kinds, *(("name",) if self.name_lookup and self.kind != "name" else ()))
