"""Keyless publisher feeds and opt-in federated social profiles."""
import re
from datetime import datetime
from html.parser import HTMLParser
from xml.etree import ElementTree as ET
from urllib.parse import urlsplit

from .base import Adapter, handle, match, profile, require
from ..models import Outcome, clean, safe_url
from ..transport import Failure


class EmbeddedVideo(HTMLParser):
    def __init__(self):
        super().__init__()
        self.players = []

    def handle_starttag(self, tag, attrs):
        if tag == "iframe":
            self.players.append(dict(attrs).get("src") or "")


async def youtube_video_author(ctx, value):
    handle(value, r"[A-Za-z0-9_.-]{3,30}")
    video = ctx.video_id
    if not video:
        raise Failure(Outcome.UNSUPPORTED_IDENTIFIER, "Supply a public video ID with --youtube-video-id.")
    watch = "https://www.youtube.com/watch?v=" + video
    data = await ctx.get("/oembed", params={"url": watch, "format": "json"})
    if (require(data, "version") != "1.0" or require(data, "type") != "video" or require(data, "provider_name") != "YouTube"
            or require(data, "provider_url").rstrip("/") != "https://www.youtube.com"):
        raise Failure(Outcome.ERROR, "Unrecognized YouTube publisher attribution.", 200)
    player = EmbeddedVideo()
    player.feed(require(data, "html"))
    player.close()
    if len(player.players) != 1:
        raise Failure(Outcome.POSSIBLE_MATCH, "No unique YouTube player for the supplied video ID.", 200)
    uri = urlsplit(player.players[0])
    if uri.scheme != "https" or uri.netloc != "www.youtube.com" or uri.path != "/embed/" + video:
        raise Failure(Outcome.POSSIBLE_MATCH, "Publisher player URL conflicts with the supplied video ID.", 200)
    author = require(data, "author_url").rstrip("/")
    uid = None
    if re.fullmatch(r"UC[A-Za-z0-9_-]{22}", value) and author == "https://www.youtube.com/channel/" + value:
        uid, name = value, value
    else:
        match(author, "https://www.youtube.com/@" + value)
        name = author.rsplit("@", 1)[1]
    row = profile("youtube", name, uid, author)
    row.update(record_type="post_author", post_url=watch, post_id=video, display_name=clean(require(data, "author_name")),
               publication_title=clean(require(data, "title")), association="YouTube attributes the supplied video to this channel.")
    ctx.found(row)


def feed_activity(feed, ns, channel_id):
    posts = []
    seen = set()
    for entry in feed.findall("a:entry", ns):
        vid = entry.findtext("yt:videoId", "", ns)
        owner = entry.findtext("yt:channelId", "", ns)
        if owner not in (channel_id, channel_id[2:]) or not re.fullmatch(r"[A-Za-z0-9_-]{11}", vid) or vid in seen:
            continue
        uri = "https://www.youtube.com/watch?v=" + vid
        if not any(link.get("rel") == "alternate" and link.get("href") == uri for link in entry.findall("a:link", ns)):
            continue
        when = entry.findtext("a:published", "", ns)
        try:
            if datetime.fromisoformat(when).tzinfo is None:
                continue
        except ValueError:
            continue
        posts.append({"uri": uri, "published_at": when, "title": clean(entry.findtext("a:title", "", ns))})
        seen.add(vid)
        if len(posts) == 3:
            break
    return posts


async def youtube_feed(ctx, value):
    if not re.fullmatch(r"UC[A-Za-z0-9_-]{22}", value):
        raise Failure(Outcome.UNSUPPORTED_IDENTIFIER, "The public YouTube feed requires a native UC channel ID.")

    raw = await ctx.get("/feeds/videos.xml", params={"channel_id": value}, response_format="xml",
                        headers={"Accept": "application/atom+xml, application/xml, text/xml"})
    if "\x00" in raw or re.search(r"<!\s*(?:DOCTYPE|ENTITY)", raw, re.I):
        raise Failure(Outcome.ERROR, "Unexpected XML declarations in the channel feed.")
    try:
        feed = ET.fromstring(raw)
    except ET.ParseError:
        raise Failure(Outcome.ERROR, "Invalid YouTube Atom document.") from None
    ns = {"a": "http://www.w3.org/2005/Atom", "yt": "http://www.youtube.com/xml/schemas/2015"}
    channel = "https://www.youtube.com/channel/" + value
    if feed.tag != "{http://www.w3.org/2005/Atom}feed":
        raise Failure(Outcome.ERROR, "The publisher did not return a channel feed.")
    ids = feed.findall("yt:channelId", ns)
    authors = feed.findall("a:author", ns)
    if len(ids) != 1 or ids[0].text not in (value, value[2:]) or len(authors) != 1:
        raise Failure(Outcome.POSSIBLE_MATCH, "The feed did not bind a unique author to the requested channel.")
    author = authors[0]
    if author.findtext("a:uri", "", ns) != channel:
        raise Failure(Outcome.POSSIBLE_MATCH, "The publisher author URI conflicts with the channel ID.")
    name = clean(author.findtext("a:name", "", ns))
    if not name:
        raise Failure(Outcome.ERROR, "Channel feed is missing its publisher name.")
    row = profile("youtube", value, value, channel, activity=feed_activity(feed, ns, value) if ctx.activity else [])
    row.update(display_name=name, account_type="YouTube channel", feed_url=ctx.source)
    ctx.found(row)


async def threads_federation(ctx, value):
    user, sep, host = value.partition("@")
    handle(user, r"[A-Za-z0-9._]{1,30}")
    if sep and host.lower() != "threads.net":
        raise Failure(Outcome.UNSUPPORTED_IDENTIFIER, "Supply a local Threads username or a threads.net federated address.")
    acct = f"acct:{user}@threads.net"
    result = await ctx.get("/.well-known/webfinger", params={"resource": acct},
                           headers={"Accept": "application/jrd+json"})
    match(require(result, "subject"), acct)
    links = require(result, "links", list)
    def binding(rel, mime, pattern):
        urls = {link["href"] for link in links if isinstance(link, dict) and link.get("rel") == rel
                and link.get("type") == mime and isinstance(link.get("href"), str)}
        if len(urls) == 1:
            url = urls.pop()
            allowed_hosts = {"www.threads.net", "threads.net", "www.threads.com", "threads.com"}
            parsed = urlsplit(url)
            if (parsed.scheme == "https" and parsed.netloc in allowed_hosts and not parsed.query
                    and not parsed.fragment and re.fullmatch(pattern, parsed.path, re.I)):
                return url
        raise Failure(Outcome.ERROR, "Threads did not publish an unambiguous matching federation link.")
    page = binding("http://webfinger.net/rel/profile-page", "text/html", "/@" + re.escape(user) + "/?")
    actor = binding("self", "application/activity+json", r"/ap/users/(?:" + re.escape(user) + r"|[1-9][0-9]*)/?")
    row = profile("threads", user, None, page)
    row.update(actor_uri=actor, subject=result["subject"], account_type="Federated Threads profile")
    ctx.found(row)


class PostEmbed(HTMLParser):
    """Collect only a quoted post's attribution link outside its content paragraph."""
    def __init__(self):
        super().__init__()
        self.quote = self.paragraph = False
        self.permalinks = []

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "blockquote":
            self.quote = "twitter-tweet" in attrs.get("class", "").split()
        elif tag == "p":
            self.paragraph = True
        elif self.quote and not self.paragraph and tag == "a" and attrs.get("href"):
            self.permalinks.append(attrs["href"])

    def handle_endtag(self, tag):
        if tag == "blockquote":
            self.quote = False
        elif tag == "p":
            self.paragraph = False


def x_path(url):
    parsed = urlsplit(url)
    if parsed.scheme == "https" and parsed.netloc in {"twitter.com", "x.com", "www.twitter.com", "www.x.com"}:
        return parsed.path.rstrip("/")
    return ""


async def x_post(ctx, value):
    handle(value, r"[A-Za-z0-9_]{1,15}")
    post = ctx.post_id
    if not post:
        raise Failure(Outcome.UNSUPPORTED_IDENTIFIER, "Supply a public X post ID with --x-post-id.")
    path = f"/{value}/status/{post}"
    params = {"url": "https://x.com" + path, "omit_script": "true", "hide_thread": "true"}
    try:
        data = await ctx.get("/oembed", params=params, retry=False)
    except Failure as err:
        if err.outcome != Outcome.TIMEOUT or err.status is not None:
            raise
        # The oEmbed registry also publishes this first-party endpoint for tweet permalinks.
        data = await ctx.get("/oembed", params={**params, "url": "https://twitter.com" + path},
                             origin="https://publish.twitter.com", retry=False)
    if (require(data, "version") != "1.0" or require(data, "type") != "rich"
            or require(data, "provider_name") not in {"Twitter", "X"}):
        raise Failure(Outcome.ERROR, "Unrecognized X post embed response.")
    author = require(data, "author_url")
    author_path = x_path(author)
    match(author_path, "/" + value)
    returned = require(data, "url")
    match(x_path(returned), path)
    parser = PostEmbed()
    parser.feed(require(data, "html"))
    parser.close()
    if len(parser.permalinks) != 1 or x_path(parser.permalinks[0]).casefold() != path.casefold():
        raise Failure(Outcome.POSSIBLE_MATCH, "No matching publisher attribution link in the post embed.")
    row = profile("x", author_path[1:], None, author)
    row.update(record_type="post_author", post_url=safe_url(returned), post_id=post,
               display_name=clean(require(data, "author_name")), association="Publisher attributes the supplied post to this handle.")
    ctx.found(row)


SYNDICATION = [
    Adapter("youtube-video-author", "https://www.youtube.com", "Publisher attribution for a supplied YouTube video and channel",
            youtube_video_author, platform="youtube", explicit=True),
    Adapter("x-post", "https://publish.x.com", "Public post author for a supplied post ID and handle", x_post, platform="x", explicit=True,
            public_aliases=("https://publish.twitter.com",)),
    Adapter("youtube-feed", "https://www.youtube.com", "Public Atom channel by supplied UC ID", youtube_feed,
            platform="youtube", explicit=True),
    Adapter("threads-webfinger", "https://threads.net", "Opt-in public Threads federation binding", threads_federation,
            platform="threads"),
]
