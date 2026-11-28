"""Public community and streaming operations with provider-issued identifiers."""
import re
from html.parser import HTMLParser
from urllib.parse import urljoin, urlsplit

from ..settings import setting
from .base import Adapter, handle, match, profile, require
from .discovery import candidate, same_name
from ..models import Outcome, clean, safe_url
from ..transport import Failure


def single(data, field):
    rows = require(data, field, list)
    if not rows:
        raise Failure(Outcome.NOT_FOUND, "The exact provider filter returned no public record.", 200)
    if len(rows) != 1:
        raise Failure(Outcome.POSSIBLE_MATCH, "The provider returned multiple records for one identifier.", 200)
    return rows[0]


def metadata(row, display=None, image=None, account_type=None):
    row.update(display_name=clean(display), image_url=safe_url(image), account_type=account_type)
    return row


async def twitch(ctx, value):
    handle(value, r"[A-Za-z0-9_]{1,25}")
    data = await ctx.get("/helix/users", params={"login": value}, headers={
        **ctx.bearer(), "Client-Id": setting("TRACEX_TWITCH_CLIENT_ID")})
    user = single(data, "data")
    name = require(user, "login")
    match(name, value)
    uid = require(user, "id")
    if not re.fullmatch(r"[1-9][0-9]*", uid):
        raise Failure(Outcome.ERROR, "Invalid Twitch user ID.")
    row = profile(ctx.id, name, uid, "https://www.twitch.tv/" + name,
                  user.get("description"), created_at=user.get("created_at"))
    ctx.found(metadata(row, user.get("display_name"), user.get("profile_image_url"), "Twitch channel"))


async def kick(ctx, value):
    handle(value, r"[A-Za-z0-9_-]{1,25}")
    data = await ctx.get("/public/v1/channels", params={"slug": value}, headers=ctx.bearer())
    channel = single(data, "data")
    slug = require(channel, "slug")
    match(slug, value)
    row = profile(ctx.id, slug, require(channel, "broadcaster_user_id", int),
                  "https://kick.com/" + slug, channel.get("channel_description"))
    ctx.found(metadata(row, account_type="Kick channel"))


async def vimeo(ctx, value):
    uid = handle(value, r"[1-9][0-9]{0,18}")
    user = await ctx.get("/users/" + uid, params={"fields": "uri,name,link,bio,created_time,websites,pictures"},
                         headers=ctx.bearer())
    match(require(user, "uri"), "/users/" + uid, case_sensitive=True)
    url = safe_url(require(user, "link"))
    parts = urlsplit(url)
    if parts.netloc != "vimeo.com" or not re.fullmatch(r"/[\w-]+/?", parts.path):
        raise Failure(Outcome.POSSIBLE_MATCH, "The provider returned an unexpected Vimeo profile URL.")
    links = [entry.get("link") for entry in user.get("websites") or [] if isinstance(entry, dict)]
    pictures = (user.get("pictures") or {}).get("sizes") or []
    row = profile(ctx.id, parts.path.strip("/"), uid, url, user.get("bio"), links, user.get("created_time"))
    ctx.found(metadata(row, require(user, "name"), pictures[0].get("link") if pictures else None, "Vimeo profile"))


async def tumblr(ctx, value):
    blog = handle(value, r"[A-Za-z0-9][A-Za-z0-9-]{0,31}")
    result = await ctx.get("/v2/blog/" + blog + ".tumblr.com/info", headers=ctx.bearer())
    if require(require(result, "meta", dict), "status", int) != 200:
        raise Failure(Outcome.ERROR, "Tumblr did not confirm a successful blog response.")
    data = require(require(result, "response", dict), "blog", dict)
    name = require(data, "name")
    match(name, value)
    uid = require(data, "uuid")
    if not re.fullmatch(r"t:[A-Za-z0-9_-]+", uid):
        raise Failure(Outcome.ERROR, "Invalid Tumblr blog UUID.")
    # A blog can use its own domain. Tumblr's native URL remains tied to the returned name.
    row = profile(ctx.id, name, uid, "https://www.tumblr.com/" + name, data.get("description"), [data.get("url")])
    avatars = data.get("avatar") or []
    ctx.found(metadata(row, data.get("title"), avatars[0].get("url") if avatars else None, "Tumblr blog"))


async def peertube(ctx, value):
    local, sep, host = value.partition("@")
    if sep and host.lower() != "framatube.org":
        raise Failure(Outcome.UNSUPPORTED_IDENTIFIER, "Select a channel hosted on framatube.org.")
    name = handle(local, r"[A-Za-z0-9_][A-Za-z0-9_.-]{0,63}")
    data = await ctx.get("/api/v1/video-channels/" + name)
    returned = require(data, "name")
    match(returned, local)
    match(require(data, "host"), "framatube.org")
    url = require(data, "url").rstrip("/")
    if url not in {"https://framatube.org/video-channels/" + returned, "https://framatube.org/c/" + returned}:
        raise Failure(Outcome.POSSIBLE_MATCH, "Returned channel URL conflicts with its local actor.")
    row = profile(ctx.id, returned, "framatube.org/" + str(require(data, "id", int)),
                  url, data.get("description"), created_at=data.get("createdAt"))
    avatars = data.get("avatars") or []
    ctx.found(metadata(row, data.get("displayName"), avatars[0].get("fileUrl") if avatars else None, "PeerTube channel"))


async def mastodon_webfinger(ctx, value):
    user, separator, host = value.partition("@")
    handle(user, r"[A-Za-z0-9_]{1,64}")
    if separator and host.lower() != "mastodon.social":
        raise Failure(Outcome.UNSUPPORTED_IDENTIFIER, "Only mastodon.social local accounts are supported.")
    acct = user + "@mastodon.social"
    data = await ctx.get("/.well-known/webfinger", params={"resource": "acct:" + acct},
                         headers={"Accept": "application/jrd+json"})
    if require(data, "subject").casefold() != ("acct:" + acct).casefold():
        raise Failure(Outcome.POSSIBLE_MATCH, "Mastodon returned a different WebFinger subject. No binding to the requested account was established.", 200)
    links = require(data, "links", list)
    actor = "https://mastodon.social/users/" + user
    page = "https://mastodon.social/@" + user
    self_urls = {link.get("href") for link in links if link.get("rel") == "self"
                 and link.get("type") == "application/activity+json"}
    pages = {link.get("href") for link in links if link.get("rel") == "http://webfinger.net/rel/profile-page"
             and link.get("type") == "text/html"}
    if len(pages) != 1 or len(self_urls) != 1:
        raise Failure(Outcome.ERROR, "WebFinger lacks a unique profile page and ActivityPub actor.")
    actor_url, page_url = self_urls.pop(), pages.pop()
    if not isinstance(actor_url, str) or not isinstance(page_url, str):
        raise Failure(Outcome.ERROR, "Invalid WebFinger actor or profile link.", 200)
    if actor_url.casefold() != actor.casefold() or page_url.casefold() != page.casefold():
        raise Failure(Outcome.POSSIBLE_MATCH, "Mastodon's actor or profile link differs from the requested local handle. No binding established.", 200)
    binding = profile("mastodon", acct, None, page_url)
    binding.update(actor_uri=actor_url, subject=data["subject"])
    ctx.found(binding)
    if not ctx.activity:
        return
    obj = await ctx.get(urlsplit(actor_url).path, headers={"Accept": "application/activity+json"})
    match(require(obj, "id"), actor_url, case_sensitive=True)
    match(require(obj, "preferredUsername"), user)
    match(require(obj, "url"), page_url)
    if obj.get("type") not in {"Person", "Service", "Organization", "Group", "Application"}:
        raise Failure(Outcome.ERROR, "Unsupported ActivityPub actor type.")
    row = profile("mastodon", acct, None, page_url, obj.get("summary"), created_at=obj.get("published"))
    row.update(actor_uri=actor_url)
    ctx.found(metadata(row, obj.get("name"), (obj.get("icon") or {}).get("url"), obj["type"]))


class MemberDirectory(HTMLParser):
    """Read only the page title and member links inside directory headings."""
    def __init__(self):
        super().__init__()
        self.heading = None
        self.title = []
        self.href = None
        self.label = []
        self.members = {}
        self.page_links = set()

    def handle_starttag(self, tag, attrs):
        if tag in {"a", "link"}:
            href = dict(attrs).get("href") or ""
            link = urljoin("https://www.jamiiforums.com/verified/", href)
            page = re.fullmatch(r"https://www\.jamiiforums\.com/verified/\?page=([1-9][0-9]{0,3})", link)
            if page:
                self.page_links.add(int(page[1]))
        if tag in {"h1", "h3"}:
            self.heading = tag
        if self.heading == "h3" and tag == "a":
            self.href = dict(attrs).get("href")
            self.label = []

    def handle_data(self, data):
        if self.heading == "h1":
            self.title.append(data)
        elif self.href:
            self.label.append(data)

    def handle_endtag(self, tag):
        if tag == "a" and self.href:
            url = urljoin("https://www.jamiiforums.com/", self.href)
            path = re.fullmatch(r"https://www\.jamiiforums\.com/members/[\w%-]+\.([1-9][0-9]*)/", url)
            label = clean("".join(self.label))
            if path and label:
                self.members[(label, path[1])] = url
            self.href = None
        if tag == self.heading:
            self.heading = None
            self.href = None


async def jamii(ctx, value):
    by_name = ctx.report["identifier"]["kind"] == "name"
    seen = set()
    limit = 4
    inspected = 0
    for page in range(1, limit + 1):
        parser = MemberDirectory()
        params = {"page": page} if page > 1 else None
        parser.feed(await ctx.get("/verified/", params=params, response_format="html", headers={"Accept": "text/html"}))
        parser.close()
        if not same_name("".join(parser.title), "Verified Members") or not parser.members:
            raise Failure(Outcome.ERROR, "The verified-members directory could not be recognized.")
        inspected += len(parser.members)
        hits = [(name, uid, url) for (name, uid), url in parser.members.items() if same_name(name, value)]
        for name, uid, url in hits:
            if uid in seen:
                continue
            seen.add(uid)
            row = metadata(profile(ctx.id, name, uid, url), name, account_type="Public forum member")
            row["verification_status"] = "Listed in JamiiForums' verified-members directory"
            if by_name or len(hits) > 1:
                candidate(ctx, row, name)
            else:
                ctx.found(row)
        if (hits and not by_name) or page + 1 not in parser.page_links:
            break
    scope = f"JamiiForums inspected {page} verified-directory page(s), with a limit of {limit} per lookup."
    ctx.report["limitations"].append(scope)
    if not seen:
        ctx.outcome(Outcome.NOT_FOUND, scope + f" No exact match among {inspected} directory entries inspected.", status=200)


CHANNELS = [
    Adapter("mastodon-webfinger", "https://mastodon.social", "WebFinger profile binding and optional ActivityPub actor metadata",
            mastodon_webfinger, platform="mastodon"),
    Adapter("jamiiforums", "https://www.jamiiforums.com", "Exact member on up to four linked verified-directory pages", jamii, name_lookup=jamii),
    Adapter("peertube", "https://framatube.org", "Exact local Framatube video channel", peertube),
    Adapter("kick", "https://api.kick.com", "Public channel by exact slug", kick, secret="TRACEX_KICK_TOKEN"),
    Adapter("twitch", "https://api.twitch.tv", "Public channel by exact login", twitch, secret="TRACEX_TWITCH_TOKEN",
            required_settings=("TRACEX_TWITCH_CLIENT_ID",)),
    Adapter("vimeo", "https://api.vimeo.com", "Public profile by supplied numeric user ID", vimeo, secret="TRACEX_VIMEO_TOKEN", explicit=True),
    Adapter("tumblr", "https://api.tumblr.com", "Public blog by exact Tumblr name", tumblr, secret="TRACEX_TUMBLR_TOKEN"),
]
