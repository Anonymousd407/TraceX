"""Scoped lookups using official platform APIs. Owner queries compare in memory."""
from datetime import datetime, timezone
import re
from urllib.parse import urlsplit

from .base import Adapter, handle, match, profile, require
from ..identifiers import identify
from .discovery import PAGE, candidate, no_exact, same_name
from ..models import Outcome, clean, safe_url
from ..transport import Failure


def numeric_id(data, field):
    uid = require(data, field, (str, int))
    if not re.fullmatch(r"[1-9][0-9]*", str(uid)):
        raise Failure(Outcome.ERROR, "Invalid native account ID.")
    return str(uid)


def owner_profile(ctx, row):
    row["association"] = "Owner-connected account — token profile matches the supplied handle"
    row["association_source"] = ctx.source
    ctx.found(row)


async def instagram(ctx, value):
    handle(value, r"[A-Za-z0-9._]{1,30}")
    data = await ctx.get("/v27.0/me", params={"fields": "user_id,username"}, headers=ctx.bearer())
    name = require(data, "username")
    match(name, value)
    row = profile(ctx.id, name, numeric_id(data, "user_id"), f"https://www.instagram.com/{name}/")
    row["account_type"] = "Professional account"
    owner_profile(ctx, row)


async def facebook(ctx, value):
    handle(value, r"[A-Za-z0-9.]{1,75}")
    data = await ctx.get("/v27.0/me", params={"fields":"id,username,category,link,about,website"},
                         headers=ctx.bearer())
    name = require(data, "username")
    match(name, value)
    owner_profile(ctx, facebook_page(data, name))


def facebook_page(data, name):
    handle(name, r"[A-Za-z0-9.]{1,75}")
    url = require(data, "link")
    parsed = urlsplit(safe_url(url))
    if parsed.hostname not in {"facebook.com", "www.facebook.com"} or parsed.path.strip("/").casefold() != name.casefold():
        raise Failure(Outcome.POSSIBLE_MATCH, "Returned Page URL differs from the requested handle.")
    row = profile("facebook", name, numeric_id(data, "id"), url, data.get("about"), [data.get("website")])
    row["account_type"] = "Page · " + require(data, "category")
    row["display_name"] = clean(data.get("name"))
    return row


async def pinterest(ctx, value):
    handle(value, r"[A-Za-z0-9_]{1,50}")
    data = await ctx.get("/v5/user_account", headers=ctx.bearer())
    name = require(data, "username")
    match(name, value)
    row = profile(ctx.id, name, numeric_id(data, "id"), f"https://www.pinterest.com/{name}/",
                  data.get("about"), [data.get("website_url")])
    row["account_type"] = require(data, "account_type")
    row["image_url"] = safe_url(data.get("profile_image"))
    owner_profile(ctx, row)


X_FIELDS = "verified,name,username,description,created_at,url,protected,profile_image_url"


def x_row(ctx, user):
    username = require(user, "username")
    handle(username, r"[A-Za-z0-9_]{1,15}")
    row = profile(ctx.id, username, numeric_id(user, "id"), "https://x.com/" + username,
                  user.get("description"), [user.get("url")], user.get("created_at"))
    row.update(display_name=clean(user.get("name")), image_url=safe_url(user.get("profile_image_url")))
    if isinstance(user.get("verified"), bool):
        row["verification_status"] = "Badge present" if user["verified"] else "Badge absent"
    return row


async def x_names(ctx, value):
    if len(value) > 50 or any(c in value for c in "()–"):
        raise Failure(Outcome.UNSUPPORTED_IDENTIFIER, "Display name falls outside X search query syntax.")
    data = await ctx.get("/2/users/search", params={"query":value, "max_results":PAGE, "user.fields":X_FIELDS},
                         headers=ctx.bearer())
    if data.get("errors"):
        raise Failure(Outcome.ERROR, "X returned an incomplete search response.")
    users = [] if data.get("meta", {}).get("result_count") == 0 and "data" not in data else require(data, "data", list)
    found = False
    for user in users[:PAGE]:
        if user.get("protected") is False and same_name(user.get("name"), value):
            candidate(ctx, x_row(ctx, user), user["name"])
            found = True
    if not found:
        no_exact(ctx)


async def x_user(ctx, value):
    name = handle(value, r"[A-Za-z0-9_]{1,15}")
    data = await ctx.get("/2/users/by/username/" + name, headers=ctx.bearer(),
                         params={"user.fields": X_FIELDS})
    if not data.get("data") and any(e.get("resource_type") == "user" and e.get("title") == "Not Found Error"
                                     for e in data.get("errors", [])):
        raise Failure(Outcome.NOT_FOUND, "X reported no user for this username.")
    user = require(data, "data", dict)
    match(require(user, "username"), value)
    if type(user.get("protected")) is not bool:
        raise Failure(Outcome.ERROR, "Missing account visibility.")
    if user["protected"]:
        raise Failure(Outcome.UNSUPPORTED_IDENTIFIER, "Protected account outside public collection scope.")
    ctx.found(x_row(ctx, user))


async def youtube(ctx, value):
    handle(value, r"[\w.\-·]{1,100}")
    data = await ctx.get("/youtube/v3/channels", params={"part":"snippet", "forHandle":value},
                         headers={"X-Goog-Api-Key": ctx.credential()})
    if require(data, "kind") != "youtube#channelListResponse":
        raise Failure(Outcome.ERROR, "Unexpected channel list schema.")
    items = require(data, "items", list)
    if not items:
        raise Failure(Outcome.NOT_FOUND, "YouTube returned no channel for this handle.")
    if len(items) != 1 or require(items[0], "kind") != "youtube#channel":
        raise Failure(Outcome.ERROR, "Unexpected channel result.")
    row = youtube_row(ctx, items[0])
    match(row["handle"], value)
    ctx.found(row)


def youtube_row(ctx, channel):
    uid = require(channel, "id")
    if not re.fullmatch(r"UC[A-Za-z0-9_-]{22}", uid):
        raise Failure(Outcome.ERROR, "Invalid channel ID.")
    snippet = require(channel, "snippet", dict)
    name = (snippet.get("customUrl") or "").removeprefix("@")
    row = profile(ctx.id, name, uid, "https://www.youtube.com/channel/" + uid,
                  snippet.get("description"), created_at=snippet.get("publishedAt"))
    row["account_type"] = "Channel"
    thumbnail = (snippet.get("thumbnails") or {}).get("default") or {}
    row["image_url"] = safe_url(thumbnail.get("url"))
    row["display_name"] = clean(snippet.get("title"))
    return row


async def youtube_names(ctx, value):
    headers = {"X-Goog-Api-Key": ctx.credential()}
    data = await ctx.get("/youtube/v3/search", headers=headers,
                         params={"part":"snippet", "type":"channel", "q":value, "maxResults":PAGE})
    if require(data, "kind") != "youtube#searchListResponse":
        raise Failure(Outcome.ERROR, "Unexpected channel search response.")
    ids = []
    for item in require(data, "items", list)[:PAGE]:
        identifier = require(item, "id", dict)
        if require(identifier, "kind") != "youtube#channel":
            raise Failure(Outcome.ERROR, "Unexpected search resource.")
        uid = require(identifier, "channelId")
        if not re.fullmatch(r"UC[A-Za-z0-9_-]{22}", uid):
            raise Failure(Outcome.ERROR, "Invalid search result channel ID.")
        if same_name(require(item, "snippet", dict).get("title"), value) and uid not in ids:
            ids.append(uid)
    if not ids:
        return no_exact(ctx)
    lookup_id = ctx.retain({"matched_channel_ids":ids})
    data = await ctx.get("/youtube/v3/channels", params={"part":"snippet","id":",".join(ids)}, headers=headers)
    if require(data, "kind") != "youtube#channelListResponse":
        raise Failure(Outcome.ERROR, "Unexpected channel detail response.")
    found = False
    for channel in require(data, "items", list)[:PAGE]:
        if require(channel, "kind") != "youtube#channel" or require(channel, "id") not in ids:
            raise Failure(Outcome.ERROR, "Channel details refer to an unexpected account.")
        if same_name(require(channel, "snippet", dict).get("title"), value):
            row = youtube_row(ctx, channel)
            row["evidence_ids"].append(lookup_id)
            candidate(ctx, row, row["display_name"])
            found = True
    if not found:
        ctx.outcome(Outcome.POSSIBLE_MATCH, "Search results could not be corroborated in channel details.", [lookup_id], 200)



async def reddit(ctx, value):
    name = handle(value, r"[A-Za-z0-9_]{2,21}")
    data = await ctx.get(f"/r/{name}/about", headers=ctx.bearer())
    if require(data, "kind") != "t5":
        raise Failure(Outcome.ERROR, "Expected a subreddit resource.")
    community = require(data, "data", dict)
    match(require(community, "display_name"), value)
    ctx.found(community_row(community))


def community_row(community):
    actual = require(community, "display_name")
    handle(actual, r"[A-Za-z0-9_]{2,21}")
    uid = require(community, "name")
    if not re.fullmatch(r"t5_[0-9a-z]+", uid):
        raise Failure(Outcome.ERROR, "Invalid subreddit ID.")
    if require(community, "subreddit_type") != "public":
        raise Failure(Outcome.UNSUPPORTED_IDENTIFIER, "Only public communities are supported.")
    match(require(community, "url").rstrip("/"), "/r/" + actual)
    row = profile("reddit", actual, uid, "https://www.reddit.com/r/" + actual + "/",
                  community.get("public_description"))
    row["account_type"] = "Public community"
    row["display_name"] = clean(community.get("title"))
    row["image_url"] = safe_url(community.get("community_icon") or community.get("icon_img"))
    created = community.get("created_utc")
    if type(created) in (int, float) and 0 < created < 253402300799:
        row["created_at"] = datetime.fromtimestamp(created, timezone.utc).isoformat()
    return row


async def reddit_names(ctx, value):
    data = await ctx.get("/subreddits/search", params={"q":value,"limit":PAGE}, headers=ctx.bearer())
    if require(data, "kind") != "Listing":
        raise Failure(Outcome.ERROR, "Unexpected Reddit listing response.")
    found = False
    for entry in require(require(data, "data", dict), "children", list)[:PAGE]:
        if require(entry, "kind") != "t5":
            raise Failure(Outcome.ERROR, "Unexpected community result.")
        community = require(entry, "data", dict)
        if community.get("subreddit_type") == "public" and same_name(community.get("title"), value):
            candidate(ctx, community_row(community), community["title"])
            found = True
    if not found:
        no_exact(ctx)


async def reddit_user(ctx, value):
    name = handle(value, r"[A-Za-z0-9_-]{3,20}")
    data = await ctx.get("/user/" + name + "/about", headers=ctx.bearer())
    if require(data, "kind") != "t2":
        raise Failure(Outcome.ERROR, "Unexpected Reddit account resource.")
    user = require(data, "data", dict)
    match(require(user, "name"), value)
    if user.get("is_suspended"):
        raise Failure(Outcome.UNSUPPORTED_IDENTIFIER, "Suspended account has no supported public profile.")
    uid = require(user, "id")
    if not re.fullmatch(r"[a-z0-9]+", uid):
        raise Failure(Outcome.ERROR, "Invalid Reddit account ID.")
    details = user.get("subreddit") or {}
    row = profile("reddit", user["name"], "t2_" + uid, "https://www.reddit.com/user/" + user["name"] + "/",
                  details.get("public_description"))
    row.update(account_type="Public user profile", display_name=clean(details.get("title")),
               image_url=safe_url(user.get("icon_img")))
    ctx.found(row)


async def linkedin_org(ctx, value):
    handle(value, r"[A-Za-z0-9][A-Za-z0-9-]{0,99}")
    headers = {**ctx.bearer(), "LinkedIn-Version":"202607", "X-Restli-Protocol-Version":"2.0.0"}
    result = await ctx.get("/rest/organizations", params={"q":"vanityName","vanityName":value}, headers=headers)
    orgs = require(result, "elements", list)
    if not orgs:
        raise Failure(Outcome.NOT_FOUND, "No organization for this vanity name.")
    if len(orgs) != 1:
        raise Failure(Outcome.POSSIBLE_MATCH, "Ambiguous organization lookup.")
    org = orgs[0]
    name = require(org, "vanityName")
    match(name, value)
    school = org.get("primaryOrganizationType") == "SCHOOL"
    url = "https://www.linkedin.com/" + ("school/" if school else "company/") + name + "/"
    row = profile("linkedin", name, numeric_id(org, "id"), url, links=[org.get("localizedWebsite")])
    row.update(display_name=clean(require(org, "localizedName")), account_type="School" if school else "Organization")
    ctx.found(row)


async def qiita(ctx, value):
    name = handle(value, r"[A-Za-z0-9_-]{1,64}")
    data = await ctx.get("/api/v2/users/" + name)
    actual = require(data, "id")
    match(actual, value)
    if data.get("team_only") is not False:
        raise Failure(Outcome.UNSUPPORTED_IDENTIFIER, "No public Qiita account confirmed.")
    ctx.found(profile(ctx.id, actual, require(data, "permanent_id", int), "https://qiita.com/" + actual,
                      data.get("description"), [data.get("website_url")]))


async def linkedin(ctx, value):
    data = await ctx.get("/v2/userinfo", headers=ctx.bearer())
    require(data, "sub")  # A pairwise OAuth subject is private. Discard it along with the email.
    row = dict(provider=ctx.id, handle="", account_type="Connected LinkedIn account", account_id=None, url="",
               description="", links=[], activity=[], created_at=None, evidence_ids=[],
               record_type="owner_connection", association_source=ctx.source,
               association="Verified email on the consenting LinkedIn account")
    if ctx.report["identifier"]["kind"] == "name":
        display = data.get("name")
        if not isinstance(display, str) or not display.strip():
            raise Failure(Outcome.POSSIBLE_MATCH, "The connected LinkedIn account did not return a display name. Check the profile scope.")
        if not same_name(display, value):
            raise Failure(Outcome.NOT_FOUND, "The display name on the single connected LinkedIn account differs from the supplied name.")
        row.update(display_name=clean(display), matched_claim="name",
                   association="Exact display name on the consenting LinkedIn account. Personal identity remains unconfirmed.")
    else:
        if not data.get("email") or data.get("email_verified") is not True:
            raise Failure(Outcome.POSSIBLE_MATCH, "No verified email claim was available for the connected account.")
        if identify(require(data, "email"), kind="email").value != value:
            raise Failure(Outcome.NOT_FOUND, "The connected LinkedIn account has a different verified address.")
    ctx.found(row)


SOCIAL = [
    Adapter("qiita", "https://qiita.com", "Public developer account and permanent ID", qiita, supplementary=True),
    Adapter("youtube", "https://www.googleapis.com", "Public channel by exact handle", youtube,
            secret="TRACEX_YOUTUBE_API_KEY", name_lookup=youtube_names),
    Adapter("x", "https://api.x.com", "Public X account by exact handle", x_user,
            secret="TRACEX_X_TOKEN", name_lookup=x_names),
    Adapter("instagram", "https://graph.instagram.com", "Connected professional account", instagram,
            secret="TRACEX_INSTAGRAM_TOKEN", explicit=True),
    Adapter("facebook", "https://graph.facebook.com", "Connected Facebook Page", facebook,
            secret="TRACEX_FACEBOOK_PAGE_TOKEN", explicit=True),
    Adapter("pinterest", "https://api.pinterest.com", "Connected Pinterest account", pinterest,
            secret="TRACEX_PINTEREST_TOKEN", explicit=True),
    Adapter("reddit", "https://oauth.reddit.com", "Public subreddit by exact community name", reddit,
            secret="TRACEX_REDDIT_TOKEN", name_lookup=reddit_names),
    Adapter("reddit-user", "https://oauth.reddit.com", "Public Reddit user profile by exact login", reddit_user,
            secret="TRACEX_REDDIT_TOKEN", platform="reddit"),
    Adapter("linkedin-org", "https://api.linkedin.com", "Public organization or school by vanity name", linkedin_org,
            secret="TRACEX_LINKEDIN_ORG_TOKEN", platform="linkedin"),
    Adapter("linkedin", "https://api.linkedin.com", "Compare the consenting member's display name or verified email", linkedin,
            kind="email", other_kinds=("name",), secret="TRACEX_LINKEDIN_TOKEN", explicit=True),
]
