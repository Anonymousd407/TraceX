"""Keyless public-profile adapters. Only structured, matched identities produce findings."""
from datetime import datetime, timezone
import re
from urllib.parse import quote

from .base import Adapter, handle, match, profile, require
from .discovery import PAGE, candidate, same_name
from ..models import Outcome, clean, safe_url
from ..transport import Failure


async def github(ctx, value):
    login = handle(value, r"[A-Za-z0-9][A-Za-z0-9-]{0,38}")
    path = "/users/" + login
    obj = await ctx.get(path)
    name = require(obj, "login")
    match(name, value)
    row = profile(ctx.id, name, require(obj, "id", int), require(obj, "html_url"),
                  obj.get("bio"), [obj.get("blog")], obj.get("created_at"))
    row["account_type"] = require(obj, "type")
    if row["account_type"] == "Organization" and safe_url(obj.get("avatar_url")):
        row["image_url"] = safe_url(obj["avatar_url"])
    ctx.found(row)
    await github_social_links(ctx, row)


async def github_social_links(ctx, row):
    login = handle(row["handle"], r"[A-Za-z0-9][A-Za-z0-9-]{0,38}")
    data = await ctx.get("/users/" + login + "/social_accounts")
    if not isinstance(data, list):
        raise Failure(Outcome.ERROR, "Unexpected social links response.")
    links = [url for item in data if isinstance(item, dict) and (url := safe_url(item.get("url")))]
    ctx.enrich(row, "links", list(dict.fromkeys(row["links"] + links))[:12])


def bluesky_row(ctx, data):
    name, did = require(data, "handle"), require(data, "did")
    if not re.fullmatch(r"did:[a-z0-9]+:[A-Za-z0-9._:%-]+", did):
        raise Failure(Outcome.ERROR, "Invalid account DID.")
    row = profile(ctx.id, name, did, "https://bsky.app/profile/" + quote(did, safe=":"),
                  data.get("description"), [data.get("website")], data.get("createdAt"))
    row.update(display_name=clean(data.get("displayName")), image_url=safe_url(data.get("avatar")))
    verification = data.get("verification") or {}
    status = verification.get("verifiedStatus")
    if status in {"valid", "invalid", "none"}:
        row["verification_status"] = "Bluesky verification: " + status
    row["public_counts"] = {key: data[key] for key in ("postsCount", "followersCount", "followsCount")
                            if type(data.get(key)) is int and data[key] >= 0}
    return row


async def bluesky_names(ctx, value):
    result = await ctx.get("/xrpc/app.bsky.actor.searchActors", params={"q": value, "limit": PAGE})
    found = False
    actors = require(result, "actors", list)[:PAGE]
    for actor in actors:
        if not isinstance(actor, dict):
            raise Failure(Outcome.ERROR, "Invalid actor entry in the Bluesky search response.")
        if same_name(actor.get("displayName"), value):
            candidate(ctx, bluesky_row(ctx, actor), actor["displayName"])
            found = True
    if not found:
        ctx.outcome(Outcome.NOT_FOUND, f"No exact display name among {len(actors)} returned Bluesky accounts (first page, limit {PAGE}).")


async def bluesky(ctx, value):
    target = value.lower() if "." in value else value.lower() + ".bsky.social"
    if len(target) > 253 or not re.match(r"[a-z]", target.rsplit(".", 1)[-1]) or not all(re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?", part)
                                    for part in target.split(".")):
        raise Failure(Outcome.UNSUPPORTED_IDENTIFIER, "Invalid Bluesky handle.")
    data = await ctx.get("/xrpc/app.bsky.actor.getProfile", params={"actor": target})
    row = bluesky_row(ctx, data)
    match(row["handle"], target)
    did = row["account_id"]
    ctx.found(row)
    if not ctx.activity:
        return
    data = await ctx.get("/xrpc/app.bsky.feed.getAuthorFeed", params={"actor":did,"limit":10,"filter":"posts_no_replies"})
    feed = require(data, "feed", list)
    activity = []
    for entry in feed:
        post = entry.get("post", {})
        record = post.get("record", {})
        if entry.get("reason") or record.get("reply") or record.get("embed", {}).get("$type","").startswith("app.bsky.embed.record"):
            continue
        uri = post.get("uri", "")
        if post.get("author", {}).get("did") == did and uri.startswith(f"at://{did}/app.bsky.feed.post/"):
            activity.append({"uri":uri, "published_at":record.get("createdAt")})
    ctx.enrich(row, "activity", activity[:3])


async def gitlab(ctx, value):
    handle(value)
    data = await ctx.get("/api/v4/users", params={"username":value})
    if not isinstance(data, list):
        raise Failure(Outcome.ERROR, "Unexpected user-list response.")
    if not data:
        raise Failure(Outcome.NOT_FOUND, "Exact username filter returned an empty list.")
    matches = [u for u in data if isinstance(u, dict) and str(u.get("username","")).casefold() == value.casefold()]
    if len(matches) != 1:
        raise Failure(Outcome.POSSIBLE_MATCH, "Exact username filter returned ambiguous results.")
    u = matches[0]
    ctx.found(profile(ctx.id, u["username"], require(u,"id",int), require(u,"web_url"), u.get("bio")))


async def hackernews(ctx, value):
    login = handle(value, r"[A-Za-z0-9_-]{1,32}")
    u = await ctx.get("/v0/user/" + login + ".json")
    if u is None:
        raise Failure(Outcome.NOT_FOUND, "No public activity record for this case-sensitive username.")
    name = require(u,"id")
    match(name, value, case_sensitive=True)
    created = datetime.fromtimestamp(require(u,"created",int), timezone.utc).isoformat()
    # Retain the username in the canonical HN URL as its essential identity parameter.
    row = profile(ctx.id, name, name, "https://news.ycombinator.com/user", u.get("about"), created_at=created)
    row["url"] += "?id=" + login
    ctx.found(row)


async def dev(ctx, value):
    login = handle(value)
    headers = {"accept":"application/vnd.forem.api-v1+json"}
    try:
        u = await ctx.get("/api/users/by_username", params={"url":login}, headers=headers)
        account_type = "User"
    except Failure as exc:
        if exc.outcome != Outcome.NOT_FOUND:
            raise
        u = await ctx.get("/api/organizations/" + login, headers=headers)
        account_type = "Organization"
    name = require(u,"username")
    match(name,value)
    row = profile(ctx.id,name,require(u,"id",int),"https://dev.to/" + quote(name,safe=""),
                  u.get("summary"),[u.get("website_url")],u.get("joined_at"))
    row["account_type"] = account_type
    ctx.found(row)


async def chess(ctx, value):
    login = handle(value, r"[A-Za-z0-9_-]{2,50}")
    u = await ctx.get("/pub/player/" + login.lower())
    name = require(u,"username")
    match(name,value)
    joined = u.get("joined")
    date = datetime.fromtimestamp(joined,timezone.utc).isoformat() if type(joined) is int else None
    row = profile(ctx.id,name,require(u,"player_id",int),require(u,"url"),links=[u.get("twitch_url")],created_at=date)
    row["account_type"] = str(u.get("status","unspecified"))[:40]
    ctx.found(row)


async def keybase(ctx, value):
    handle(value, r"[A-Za-z0-9_]{2,16}")
    data = await ctx.get("/_/api/1.0/user/lookup.json", params={"usernames":value,"fields":"basics"})
    code = require(data,"status",dict).get("code")
    if type(code) is not int or code != 0:
        raise Failure(Outcome.ERROR,"Keybase returned an application error.")
    users = require(data,"them",list)
    if users == [None]:
        raise Failure(Outcome.NOT_FOUND,"No public Keybase account for this username.")
    if len(users) != 1:
        raise Failure(Outcome.ERROR,"Unexpected result count for exact lookup.")
    basics = require(users[0],"basics",dict)
    name = require(basics,"username")
    match(name,value)
    ctx.found(profile(ctx.id,name,require(users[0],"id"),"https://keybase.io/"+quote(name,safe="")))


PUBLIC = [
    Adapter("github","https://api.github.com","Exact public login and declared social links",github, supplementary=True),
    Adapter("bluesky","https://public.api.bsky.app","Handle or approved .bsky.social expansion; optional public post references",bluesky, name_lookup=bluesky_names),
    Adapter("gitlab","https://gitlab.com","Exact public username filter",gitlab, supplementary=True),
    Adapter("hacker-news","https://hacker-news.firebaseio.com","Case-sensitive public user activity record",hackernews, supplementary=True),
    Adapter("dev-community","https://dev.to","Exact public author or organization",dev, supplementary=True),
    Adapter("chess-com","https://api.chess.com","Exact public player profile and account status",chess, supplementary=True),
    Adapter("keybase","https://keybase.io","Exact public Keybase account",keybase, supplementary=True),
]
