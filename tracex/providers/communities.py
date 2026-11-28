"""Structured community APIs, public identities and connected creator profiles."""
import re
from datetime import datetime, timezone
from html import unescape
from urllib.parse import urlsplit

from .base import Adapter, handle, match, profile, require
from .channels import metadata, single
from .discovery import PAGE, candidate, no_exact, same_name
from ..models import Outcome, safe_url
from ..transport import Failure


async def dailymotion(ctx, value):
    uid = handle(value, r"[A-Za-z0-9]{1,32}")
    result = await ctx.get("/v2/profiles/" + uid, headers=ctx.bearer(), params={
        "fields": "profile_id,name,display_name,description,created_at,social_links"})
    data = result.get("data", result)
    match(require(data, "profile_id"), uid, case_sensitive=True)
    name = require(data, "name")
    handle(name)
    links = data.get("social_links") or {}
    # profile.read can return a managed record without a public profile locator.
    row = profile(ctx.id, name, uid, ctx.source, data.get("description"),
                  links.values() if isinstance(links, dict) else [], data.get("created_at"))
    row.update(url="", record_type="authorized_profile", association="The grant returned the supplied profile ID. Public visibility and ownership unchecked.")
    ctx.found(metadata(row, data.get("display_name"), account_type="Authorized Dailymotion profile"))


async def soundcloud(ctx, value):
    handle(value, r"[A-Za-z0-9_-]{1,100}")
    data = await ctx.get("/me", headers={"Authorization": "OAuth " + ctx.credential()})
    if require(data, "kind") != "user":
        raise Failure(Outcome.ERROR, "Unexpected SoundCloud resource type.")
    slug, uid = require(data, "permalink"), require(data, "urn")
    match(slug, value)
    if not re.fullmatch(r"soundcloud:users:[1-9][0-9]*", uid):
        raise Failure(Outcome.ERROR, "Invalid SoundCloud user URN.")
    url = require(data, "permalink_url")
    match(url.rstrip("/"), "https://soundcloud.com/" + slug)
    row = profile(ctx.id, slug, uid, url, data.get("description"), [data.get("website")], data.get("created_at"))
    row.update(association="Owner-connected SoundCloud account", association_source=ctx.source)
    ctx.found(metadata(row, data.get("username"), data.get("avatar_url"), "SoundCloud account"))


async def roblox(ctx, value):
    gid = handle(value, r"[1-9][0-9]{0,18}")
    group = single(await ctx.get("/v2/groups", params={"groupIds": gid}), "data")
    match(str(require(group, "id", int)), gid)
    name = require(group, "name")
    row = profile(ctx.id, gid, gid, "https://www.roblox.com/communities/" + gid,
                  group.get("description"), created_at=group.get("created"))
    if isinstance(group.get("hasVerifiedBadge"), bool):
        row["verification_status"] = "Badge present" if group["hasVerifiedBadge"] else "Badge absent"
    ctx.found(metadata(row, name, account_type="Roblox community"))


async def steam(ctx, value):
    uid = handle(value, r"[1-9][0-9]{16}")
    result = await ctx.get("/ISteamUser/GetPlayerSummaries/v2/", params={"steamids": uid},
                           headers={"x-webapi-key": ctx.credential()})
    user = single(require(result, "response", dict), "players")
    match(require(user, "steamid"), uid)
    if require(user, "communityvisibilitystate", int) != 3:
        raise Failure(Outcome.UNSUPPORTED_IDENTIFIER, "Steam profile visibility is outside public scope.", 200)
    url = safe_url(require(user, "profileurl"))
    if not re.fullmatch(r"https://steamcommunity\.com/(?:profiles/" + uid + r"|id/[\w-]+)/?", url):
        raise Failure(Outcome.POSSIBLE_MATCH, "Steam returned a conflicting public profile URL.", 200)
    row = profile(ctx.id, uid, uid, url, created_at=unix_date(user.get("timecreated")))
    ctx.found(metadata(row, require(user, "personaname"), user.get("avatarmedium"), "Steam community profile"))


def unix_date(value):
    if type(value) is int and 0 < value < 32503680000:
        return datetime.fromtimestamp(value, timezone.utc).isoformat()
    return None


async def stack_users(ctx, value):
    by_name = ctx.report["identifier"]["kind"] == "name"
    path = "/2.3/users" if by_name else "/2.3/users/" + handle(value, r"(?:-1|[1-9][0-9]{0,18})")
    params = {"site": "stackoverflow"}
    if by_name:
        params.update(inname=value, pagesize=PAGE)
    data = await ctx.get(path, params=params)
    if "backoff" in data:
        ctx.transport.defer(ctx.adapter.origin, require(data, "backoff", int))
    if data.get("quota_remaining") == 0:
        ctx.transport.defer(ctx.adapter.origin, 86400)
    rows = require(data, "items", list)
    if not by_name and len(rows) > 1:
        raise Failure(Outcome.ERROR, "Multiple users returned for a single site user ID.", 200)
    found = False
    for user in rows[:PAGE]:
        uid = "-1" if user.get("user_id") == -1 and type(user["user_id"]) is int else str(require(user, "user_id", int))
        name = unescape(require(user, "display_name"))
        if by_name:
            if not same_name(name, value):
                continue
        else:
            match(uid, value)
        url = safe_url(require(user, "link"))
        if not re.fullmatch(r"https://stackoverflow\.com/users/" + uid + r"(?:/[\w%-]+)?/?", url):
            raise Failure(Outcome.POSSIBLE_MATCH, "Returned Stack Overflow URL conflicts with user ID.")
        row = profile(ctx.id, uid, uid, url, links=[user.get("website_url")], created_at=unix_date(user.get("creation_date")))
        metadata(row, name, user.get("profile_image"), "Stack Overflow account")
        if by_name:
            candidate(ctx, row, name)
        else:
            ctx.found(row)
        found = True
    if not found:
        if by_name:
            ctx.outcome(Outcome.NOT_FOUND, f"No exact display name among {len(rows[:PAGE])} Stack Overflow users inspected (first page, limit {PAGE}).")
        else:
            no_exact(ctx)


COMMUNITIES = [
    Adapter("roblox", "https://groups.roblox.com", "Public community by supplied numeric group ID", roblox, explicit=True),
    Adapter("dailymotion", "https://api.dailymotion.com", "Accessible channel by supplied profile ID", dailymotion,
            secret="TRACEX_DAILYMOTION_TOKEN", explicit=True),
    Adapter("soundcloud", "https://api.soundcloud.com", "Compare the connected creator's exact permalink", soundcloud,
            secret="TRACEX_SOUNDCLOUD_OWNER_TOKEN", explicit=True),
    Adapter("steam-community", "https://api.steampowered.com", "Public Steam profile by supplied SteamID64", steam,
            secret="TRACEX_STEAM_KEY", explicit=True),
    Adapter("stack-overflow", "https://api.stackexchange.com", "Public account by site user ID or exact display name on one page",
            stack_users, name_lookup=stack_users, supplementary=True, explicit=True),
]
