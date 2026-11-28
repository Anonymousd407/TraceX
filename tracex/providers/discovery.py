"""Bounded public social discovery using provider-issued identities."""
import logging
import re
from html.parser import HTMLParser
from unicodedata import normalize
from urllib.parse import quote, urljoin, urlsplit
from uuid import UUID

from ..settings import setting
from .base import Adapter, handle, match, profile, require
from ..models import Outcome, clean, safe_url
from ..transport import Failure


PAGE = 5


def same_name(left, right):
    def canonical(s):
        return " ".join(normalize("NFKC", s).casefold().split())
    return isinstance(left, str) and canonical(left) == canonical(right)


def candidate(ctx, row, display):
    row.update(record_type="name_candidate", display_name=clean(display),
               association="Display name matches; organization or professional identity unconfirmed")
    ctx.found(row)


def no_exact(ctx):
    ctx.outcome(Outcome.NOT_FOUND, "No exact public match in the inspected result page.", status=200)


class CreatorEmbed(HTMLParser):
    def __init__(self):
        super().__init__()
        self.handles = []

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "blockquote" and attrs.get("data-embed-type") == "creator":
            self.handles.append(attrs.get("data-unique-id"))


async def tiktok_public(ctx, value):
    handle(value, r"[A-Za-z0-9._]{2,24}")
    target = "https://www.tiktok.com/@" + value
    data = await ctx.get("/oembed", params={"url":target})
    if (require(data, "type") != "rich" or require(data, "provider_name") != "TikTok"
            or require(data, "version") != "1.0"):
        raise Failure(Outcome.ERROR, "Unexpected creator embed response.")
    url = require(data, "author_url")
    match(url.rstrip("/"), target)
    embed = CreatorEmbed()
    embed.feed(require(data, "html"))
    if len(embed.handles) != 1 or not isinstance(embed.handles[0], str):
        raise Failure(Outcome.ERROR, "Missing creator identifier in the embed.")
    name = embed.handles[0]
    match(name, value)
    row = profile("tiktok", name, None, url)
    row.update(account_type="Public creator", display_name=clean(require(data, "author_name")))
    ctx.found(row)


async def threads(ctx, value):
    handle(value, r"[A-Za-z0-9._]{1,30}")
    data = await ctx.get("/v1.0/profile_lookup", params={"username":value}, headers=ctx.bearer())
    name = require(data, "username")
    match(name, value)
    display = require(data, "name")
    row = profile("threads", name, None, "https://www.threads.com/@" + name, data.get("biography"))
    row.update(display_name=clean(display), image_url=safe_url(data.get("profile_picture_url")))
    ctx.found(row)


class ChannelPage(HTMLParser):
    """Read publisher metadata and captioned links; never load scripts or preview posts."""
    def __init__(self):
        super().__init__()
        self.metadata = {}
        self.links = []
        self.extra = []
        self.in_extra = False
        self.anchor = None

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "meta" and attrs.get("property") in {"og:title", "og:description", "og:image"}:
            self.metadata[attrs["property"]] = attrs.get("content", "")
        elif tag == "div" and "tgme_page_extra" in attrs.get("class", "").split():
            self.in_extra = True
        elif tag == "a" and "tgme_page_context_link" in attrs.get("class", "").split():
            self.anchor = [attrs.get("href", ""), []]

    def handle_data(self, data):
        if self.in_extra:
            self.extra.append(data)
        if self.anchor is not None:
            self.anchor[1].append(data)

    def handle_endtag(self, tag):
        if tag == "div":
            self.in_extra = False
        if tag == "a" and self.anchor is not None:
            href, pieces = self.anchor
            self.links.append((href, " ".join("".join(pieces).split()).casefold()))
            self.anchor = None


class BroadcastPreview(HTMLParser):
    """Read the publisher's channel header; ignore messages and comments."""
    def __init__(self):
        super().__init__()
        self.divs = []
        self.anchor = None
        self.profiles = []
        self.counter = None
        self.subscribers = False
        self.meta = {}

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        classes = (attrs.get("class") or "").split()
        if tag == "meta" and attrs.get("property") in {"og:title", "og:description", "og:image"}:
            self.meta[attrs["property"]] = attrs.get("content")
        if tag == "div":
            self.divs.append(classes)
        if not any("tgme_channel_info" in entry for entry in self.divs):
            return
        if tag == "a" and any("tgme_channel_info_header_username" in entry for entry in self.divs):
            self.anchor = [attrs.get("href") or "", []]
        if tag == "span" and "counter_type" in classes:
            self.counter = []

    def handle_endtag(self, tag):
        if tag == "div" and self.divs:
            self.divs.pop()
        if tag == "a" and self.anchor is not None:
            self.profiles.append((self.anchor[0], "".join(self.anchor[1]).strip()))
            self.anchor = None
        if tag == "span" and self.counter is not None:
            if "".join(self.counter).strip().lower() in {"subscriber", "subscribers"}:
                self.subscribers = True
            self.counter = None

    def handle_data(self, data):
        if self.anchor is not None:
            self.anchor[1].append(data)
        if self.counter is not None:
            self.counter.append(data)


async def broadcast_preview(ctx, value, headers):
    parser = BroadcastPreview()
    parser.feed(await ctx.get("/s/" + value, headers=headers, response_format="html", retry=False))
    parser.close()
    url = "https://t.me/" + value
    bindings = {(href, label) for href, label in parser.profiles}
    if (len(bindings) != 1 or not parser.subscribers or not clean(parser.meta.get("og:title"))):
        raise Failure(Outcome.POSSIBLE_MATCH, "Preview lacks a corroborated public broadcast header.", 200)
    href, label = bindings.pop()
    if href.casefold() != url.casefold() or label.casefold() != "@" + value.casefold():
        raise Failure(Outcome.POSSIBLE_MATCH, "Preview header identifies a different channel.", 200)
    row = profile("telegram", label[1:], None, href, parser.meta.get("og:description"))
    row.update(display_name=clean(parser.meta["og:title"]), account_type="Public broadcast channel",
               image_url=safe_url(parser.meta.get("og:image")), channel_preview=ctx.source)
    ctx.found(row)


async def telegram_public(ctx, value):
    handle(value, r"[A-Za-z][A-Za-z0-9_]{3,31}")
    page_url = "https://t.me/" + value
    headers = {"Accept": "text/html", "Accept-Language": "en"}
    try:
        document = await ctx.get("/" + value, headers=headers, response_format="html", retry=False)
    except Failure as err:
        if err.outcome != Outcome.TIMEOUT or err.status is not None:
            raise
        return await broadcast_preview(ctx, value, headers)
    page = ChannelPage()
    page.feed(document)
    title = clean(page.metadata.get("og:title"))
    previews = [urljoin(page_url, href) for href, caption in page.links if caption == "preview channel"]
    native_name = None
    for url in previews:
        parsed = urlsplit(url)
        parts = parsed.path.strip("/").split("/")
        if (parsed.scheme == "https" and parsed.netloc == "t.me" and len(parts) == 2 and
                parts[0] == "s" and parts[1].casefold() == value.casefold() and not parsed.query and not parsed.fragment):
            native_name = parts[1]
            break
    subscribers = re.fullmatch(r"[0-9][0-9 ,.\u00a0\u202f]*[KMB]? subscribers?", "".join(page.extra).strip(), re.I)
    if not native_name or not title or not subscribers:
        raise Failure(Outcome.POSSIBLE_MATCH, "No corroborated public broadcast channel on the returned page.", 200)
    row = profile("telegram", native_name, None, "https://t.me/" + native_name, page.metadata.get("og:description"))
    row.update(display_name=title, account_type="Public broadcast channel",
               image_url=safe_url(page.metadata.get("og:image")), channel_preview="https://t.me/s/" + native_name)
    ctx.found(row)


class _TelegramLogFilter(logging.Filter):
    """HTTPX includes the URL in its INFO request log; Telegram puts bot tokens in the path."""
    def filter(self, record):
        message = record.getMessage()
        if "api.telegram.org/bot" in message:
            record.msg = re.sub(r"(api\.telegram\.org/bot)[^/\s]+/", r"\1[redacted]/", message)
            record.args = ()
        return True


_telegram_filter = _TelegramLogFilter()


async def telegram(ctx, value):
    handle(value, r"[A-Za-z][A-Za-z0-9_]{3,31}")
    token = ctx.credential()
    if not re.fullmatch(r"[1-9][0-9]+:[A-Za-z0-9_-]+", token):
        raise Failure(Outcome.AUTHENTICATION_REQUIRED, "Invalid Telegram bot credential format.")
    logging.getLogger("httpx").addFilter(_telegram_filter)
    data = await ctx.get("/bot" + token + "/getChat", params={"chat_id":"@" + value},
                         locator="/bot[redacted]/getChat?chat_id=@" + value)
    if data.get("ok") is not True:
        raise Failure(Outcome.ERROR, "Telegram did not confirm access to a public channel.")
    chat = require(data, "result", dict)
    if require(chat, "type") != "channel":
        raise Failure(Outcome.UNSUPPORTED_IDENTIFIER, "Only named public broadcast channels are collected.")
    name = require(chat, "username")
    match(name, value)
    uid = chat.get("id")
    if type(uid) is not int or uid >= 0:
        raise Failure(Outcome.ERROR, "Missing native channel identifier.")
    row = profile("telegram", name, uid, "https://t.me/" + name, chat.get("description"))
    row.update(account_type="Public broadcast channel", display_name=clean(require(chat, "title")))
    ctx.found(row)


def snap_profile(user, name):
    uid = str(UUID(require(user, "id")))
    row = profile("snapchat", name, uid, "https://www.snapchat.com/add/" + name,
                  user.get("description"), [user.get("website")])
    row.update(account_type="Public creator or business", display_name=clean(require(user, "display_name")),
               image_url=safe_url((user.get("logo_urls") or {}).get("original_logo_url")))
    return row


async def snap_owner(ctx, value):
    handle(value, r"[A-Za-z0-9][A-Za-z0-9._-]{2,29}")
    data = await ctx.get("/v1/public_profiles/my_profile", headers=ctx.bearer())
    if require(data, "request_status") != "SUCCESS":
        raise Failure(Outcome.ERROR, "Snap did not return a successful owner response.")
    user = require(data, "public_profile", dict)
    name = require(user, "snap_user_name")
    if name.casefold() != value.casefold():
        raise Failure(Outcome.NOT_FOUND, "The connected public profile has a different username.", 200)
    row = snap_profile(user, name)
    row.update(association_source=ctx.source, association="Owner-connected account matched the supplied handle.")
    ctx.found(row)


async def snap_lookup(ctx, value, *, by_name):
    if not by_name:
        handle(value, r"[A-Za-z][A-Za-z0-9._-]{2,29}")
    data = await ctx.get("/public/v1/public_profiles/discover", params={"query":value,"limit":PAGE},
                         headers=ctx.bearer())
    if require(data, "request_status") != "SUCCESS":
        raise Failure(Outcome.ERROR, "Snap discovery request was unsuccessful.")
    found = False
    for item in require(data, "public_profiles", list)[:PAGE]:
        if require(item, "sub_request_status") != "SUCCESS":
            raise Failure(Outcome.ERROR, "Incomplete Snap discovery response.")
        user = require(item, "public_profile", dict)
        name, display = user.get("snap_user_name"), require(user, "display_name")
        if by_name and not same_name(display, value):
            continue
        if not by_name and (not name or name.casefold() != value.casefold()):
            continue
        if not name:
            ctx.outcome(Outcome.POSSIBLE_MATCH, "A matching creator has no published Snapchat username.", status=200)
            found = True
            continue
        handle(name, r"[A-Za-z][A-Za-z0-9._-]{2,29}")
        row = snap_profile(user, name)
        if by_name:
            candidate(ctx, row, display)
        else:
            ctx.found(row)
        found = True
    if not found:
        no_exact(ctx)


async def snapchat(ctx, value):
    if re.fullmatch(r"[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}", value):
        uid = str(UUID(value))
        data = await ctx.get("/v1/public_profiles/" + uid, headers=ctx.bearer())
        rows = require(data, "public_profiles", list)
        if require(data, "request_status") != "SUCCESS" or len(rows) != 1 or require(rows[0], "sub_request_status") != "SUCCESS":
            raise Failure(Outcome.ERROR, "Snap did not confirm the requested profile.")
        user = require(rows[0], "public_profile", dict)
        match(require(user, "id"), uid)
        name = require(user, "snap_user_name")
        handle(name, r"[A-Za-z0-9][A-Za-z0-9._-]{2,29}")
        ctx.found(snap_profile(user, name))
        return
    await snap_lookup(ctx, value, by_name=False)


async def snap_names(ctx, value):
    await snap_lookup(ctx, value, by_name=True)


async def instagram_business(ctx, value):
    handle(value, r"[A-Za-z0-9._]{1,30}")
    caller = setting("TRACEX_INSTAGRAM_BUSINESS_ID", "")
    if not re.fullmatch(r"[1-9][0-9]{1,30}", caller):
        raise Failure(Outcome.AUTHENTICATION_REQUIRED, "Configure TRACEX_INSTAGRAM_BUSINESS_ID for the requesting professional account.")
    fields = "business_discovery.username(" + value + "){id,username,name,biography,website,profile_picture_url,followers_count,media_count}"
    data = await ctx.get("/v27.0/" + caller, params={"fields":fields}, headers=ctx.bearer(),
                         locator="/v27.0/[connected-account]?fields=" + quote(fields, safe=""))
    user = require(data, "business_discovery", dict)
    name = require(user, "username")
    match(name, value)
    uid = require(user, "id")
    if not re.fullmatch(r"[1-9][0-9]+", uid):
        raise Failure(Outcome.ERROR, "Invalid professional account ID.")
    row = profile("instagram", name, uid, "https://www.instagram.com/" + name + "/", user.get("biography"), [user.get("website")])
    row.update(display_name=clean(user.get("name")), image_url=safe_url(user.get("profile_picture_url")),
               account_type="Business or creator",
               public_counts={key: user[key] for key in ("followers_count", "media_count")
                              if type(user.get(key)) is int and user[key] >= 0})
    ctx.found(row)


async def facebook_pages(ctx, value):
    data = await ctx.get("/v27.0/pages/search", params={"q":value, "limit":PAGE, "fields":"id,name,link"},
                         headers=ctx.bearer())
    found = False
    for page in require(data, "data", list)[:PAGE]:
        display = require(page, "name")
        if not same_name(display, value):
            continue
        uid = require(page, "id")
        if not uid.isascii() or not uid.isdigit():
            raise Failure(Outcome.ERROR, "Missing native Page ID.")
        public_url = safe_url(page.get("link"))
        if public_url and urlsplit(public_url).hostname not in {"facebook.com","www.facebook.com"}:
            raise Failure(Outcome.ERROR, "Unexpected Page link origin.")
        if not public_url or urlsplit(public_url).path.strip("/") in {"", "profile.php"}:
            public_url = "https://www.facebook.com/" + uid
        row = profile("facebook", "", uid, public_url)
        row["account_type"] = "Public Page"
        candidate(ctx, row, display)
        found = True
    if not found:
        no_exact(ctx)


DISCOVERY = [
    Adapter("snapchat-owner", "https://businessapi.snapchat.com", "Compare the connected public profile handle",
            snap_owner, secret="TRACEX_SNAPCHAT_TOKEN", platform="snapchat", explicit=True),
    Adapter("tiktok-public", "https://www.tiktok.com", "Public creator profile through oEmbed", tiktok_public, platform="tiktok"),
    Adapter("threads", "https://graph.threads.com", "Public profile by exact username", threads,
            secret="TRACEX_THREADS_TOKEN"),
    Adapter("telegram-public", "https://t.me", "Public broadcast channel from its published preview and subscriber label",
            telegram_public, platform="telegram"),
    Adapter("telegram", "https://api.telegram.org", "Public broadcast channel by exact username", telegram,
            secret="TRACEX_TELEGRAM_BOT_TOKEN"),
    Adapter("snapchat", "https://businessapi.snapchat.com", "Creator Discovery by username or display name, or permissioned profile by native UUID",
            snapchat, secret="TRACEX_SNAPCHAT_TOKEN", name_lookup=snap_names),
    Adapter("instagram-business", "https://graph.facebook.com", "Instagram professional account by public handle",
            instagram_business, secret="TRACEX_INSTAGRAM_DISCOVERY_TOKEN", platform="instagram",
            required_settings=("TRACEX_INSTAGRAM_BUSINESS_ID",)),
    Adapter("facebook-pages", "https://graph.facebook.com", "Search public Page names", facebook_pages,
            kind="name", secret="TRACEX_FACEBOOK_SEARCH_TOKEN", platform="facebook"),
]
