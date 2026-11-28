"""Bounded public profiles, community records and photographic accounts."""
import re
from html.parser import HTMLParser
from urllib.parse import urlencode, urljoin, urlsplit

from .base import Adapter, handle, match, profile, require
from .channels import metadata, single
from ..models import Outcome
from ..transport import Failure


class ForumProfile(HTMLParser):
    def __init__(self):
        super().__init__()
        self.heading = False
        self.title = []
        self.links = set()

    def handle_starttag(self, tag, attrs):
        if tag == "h2":
            self.heading = True
        elif tag == "a":
            href = dict(attrs).get("href")
            if href:
                parsed = urlsplit(urljoin("https://www.nairaland.com/", href))
                if parsed.scheme == "https" and parsed.netloc == "www.nairaland.com" and not parsed.query:
                    self.links.add(parsed.path.rstrip("/").casefold())

    def handle_data(self, data):
        if self.heading:
            self.title.append(data)

    def handle_endtag(self, tag):
        if tag == "h2":
            self.heading = False


async def nairaland(ctx, value):
    name = handle(value, r"[A-Za-z0-9_]{1,40}")
    path = "/" + name.lower()
    page = ForumProfile()
    page.feed(await ctx.get(path, headers={"Accept": "text/html"}, response_format="html"))
    page.close()
    heading = "".join(page.title).strip()
    expected = name + "'s Profile"
    if heading.casefold() != expected.casefold():
        raise Failure(Outcome.POSSIBLE_MATCH, "Page has no unambiguous matching Nairaland profile heading.", 200)
    bases = [path, "/profile/" + name.lower()]
    if not any({base, base + "/posts"}.issubset(page.links) for base in bases):
        raise Failure(Outcome.ERROR, "Profile lacks matching self and posts links.", 200)
    row = profile(ctx.id, heading[:-len("'s Profile")], None, ctx.adapter.origin + path)
    ctx.found(metadata(row, account_type="Public forum profile"))


async def vk_group(ctx, value):
    slug = handle(value, r"[A-Za-z][A-Za-z0-9_.]{1,63}")
    path = "/method/groups.getById"
    data = await ctx.get(path, locator=path + "?" + urlencode({"group_id": slug}),
                         read_form={"group_id": slug, "fields": "description,site,verified,photo_100",
                                    "v": "5.199", "access_token": ctx.credential()})
    if "error" in data:
        code = require(require(data, "error", dict), "error_code", int)
        statuses = {5: Outcome.AUTHENTICATION_REQUIRED, 27: Outcome.AUTHENTICATION_REQUIRED, 28: Outcome.AUTHENTICATION_REQUIRED,
                    15: Outcome.AUTHENTICATION_REQUIRED, 6: Outcome.RATE_LIMITED, 29: Outcome.RATE_LIMITED}
        status = statuses.get(code, Outcome.ERROR)
        if status == Outcome.RATE_LIMITED:
            ctx.transport.defer(ctx.adapter.origin, 60)
        raise Failure(status, f"VK returned application error {code}.", 200)
    group = single(require(data, "response", dict), "groups")
    name = require(group, "screen_name")
    match(name, slug)
    if type(group.get("is_closed")) is not int or group["is_closed"] != 0 or group.get("deactivated"):
        raise Failure(Outcome.UNSUPPORTED_IDENTIFIER, "An active public VK community is required.", 200)
    row = profile(ctx.id, name, require(group, "id", int), "https://vk.com/" + name,
                  group.get("description"), [group.get("site")])
    if type(group.get("verified")) is int and group["verified"] in (0, 1):
        row["verification_status"] = "Badge present" if group["verified"] else "Badge absent"
    ctx.found(metadata(row, require(group, "name"), group.get("photo_100"), "Public VK community"))


async def flickr_call(ctx, method, **args):
    public = {"method": method, **args}
    path = "/services/rest/"
    data = await ctx.get(path, locator=path + "?" + urlencode(public), read_form={
        **public, "api_key": ctx.credential(), "format": "json", "nojsoncallback": "1"})
    status = require(data, "stat")
    if status == "fail":
        code = require(data, "code", int)
        outcome = {1: Outcome.NOT_FOUND, 100: Outcome.AUTHENTICATION_REQUIRED,
                   105: Outcome.PROVIDER_UNAVAILABLE}.get(code, Outcome.ERROR)
        raise Failure(outcome, f"Flickr returned application error {code}.", 200)
    if status != "ok":
        raise Failure(Outcome.ERROR, "Unrecognized Flickr response status.", 200)
    return data


async def flickr(ctx, value):
    result = await flickr_call(ctx, "flickr.people.findByUsername", username=value)
    user = require(result, "user", dict)
    name = require(require(user, "username", dict), "_content")
    match(name, value)
    uid = require(user, "nsid")
    if not re.fullmatch(r"[0-9]+@N[0-9]+", uid):
        raise Failure(Outcome.ERROR, "Invalid Flickr NSID.")
    row = profile(ctx.id, name, uid, "https://www.flickr.com/people/" + uid + "/")
    ctx.found(row)
    try:
        info = require(await flickr_call(ctx, "flickr.people.getInfo", user_id=uid), "person", dict)
        match(require(info, "nsid"), uid)
        match(require(require(info, "username", dict), "_content"), name)
    except Failure as failure:
        if failure.outcome in {Outcome.NOT_FOUND, Outcome.POSSIBLE_MATCH}:
            ctx.report["limitations"].append("Flickr account info contradicted the username lookup. The first observation was preserved.")
            raise Failure(Outcome.ERROR, "Flickr returned conflicting lookup and profile information.", 200) from None
        raise
    details = profile(ctx.id, name, uid, row["url"], (info.get("description") or {}).get("_content"))
    ctx.found(metadata(details, account_type="Flickr account"))


REGIONAL = [
    Adapter("nairaland", "https://www.nairaland.com", "Exact supplied forum profile heading and matching navigation", nairaland),
    Adapter("vk", "https://api.vk.com", "Public VK community by exact screen name", vk_group, secret="TRACEX_VK_TOKEN"),
    Adapter("flickr", "https://www.flickr.com", "Public username to NSID, corroborated by account info", flickr,
            secret="TRACEX_FLICKR_API_KEY"),
]
