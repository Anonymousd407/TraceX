"""Opt-in sources. Credentials are restricted to their adapter's origin."""
import hashlib
import re
from urllib.parse import urlsplit

from .base import Adapter, handle, match, profile, require
from ..models import Outcome, clean, safe_url
from ..transport import Failure


async def mastodon(ctx, value):
    local, sep, host = value.partition("@")
    if sep and host.casefold() != "mastodon.social":
        raise Failure(Outcome.UNSUPPORTED_IDENTIFIER, "Only local accounts on mastodon.social are supported.")
    handle(local, r"[A-Za-z0-9_]{1,64}")
    u = await ctx.get("/api/v1/accounts/lookup",params={"acct":local},headers=ctx.bearer())
    name = require(u,"acct")
    match(name,local)
    url = require(u,"url")
    if urlsplit(url).hostname != "mastodon.social":
        raise Failure(Outcome.POSSIBLE_MATCH,"Response identifies a different instance.")
    ctx.found(profile(ctx.id, name+"@mastodon.social","mastodon.social/"+require(u,"id"),url,
                      u.get("note"),created_at=u.get("created_at")))


async def tiktok(ctx, value):
    handle(value)
    data = await ctx.get("/v2/user/info/", params={"fields":"open_id,username,profile_deep_link,bio_description,display_name,avatar_url,is_verified"},
                         headers=ctx.bearer())
    error = require(data,"error",dict)
    code = require(error,"code")
    if code != "ok":
        status = {"access_token_invalid":Outcome.AUTHENTICATION_REQUIRED,"scope_not_authorized":Outcome.AUTHENTICATION_REQUIRED,
                  "rate_limit_exceeded":Outcome.RATE_LIMITED}.get(code, Outcome.ERROR)
        raise Failure(status,"TikTok rejected the owner-authorized request.")
    u = require(require(data,"data",dict),"user",dict)
    name = require(u,"username")
    match(name,value)
    row = profile(ctx.id,name,require(u,"open_id"),require(u,"profile_deep_link"),u.get("bio_description"))
    row.update(display_name=clean(u.get("display_name")), image_url=safe_url(u.get("avatar_url")))
    if type(u.get("is_verified")) is bool:
        row["verification_status"] = "Badge present" if u["is_verified"] else "Badge absent"
    row["association"] = "Owner-connected account — legal identity unverified"
    row["association_source"] = ctx.source
    ctx.found(row)


async def gravatar(ctx, value):
    hashed = hashlib.sha256(value.lower().encode()).hexdigest()
    u = await ctx.get("/v3/profiles/"+hashed, headers=ctx.bearer(), locator="/v3/profiles/{approved-email-hash}")
    if require(u,"hash").lower() != hashed:
        raise Failure(Outcome.POSSIBLE_MATCH, "Returned primary identifier differs from the approved email hash.")
    slug = require(u,"profile_url")
    parts = urlsplit(slug)
    name = parts.path.strip("/")
    if (parts.hostname not in {"gravatar.com","www.gravatar.com"} or not re.fullmatch(r"[\w-]{1,100}",name)
            or re.fullmatch(r"[a-fA-F0-9]{32,64}",name) or hashed in slug):
        raise Failure(Outcome.POSSIBLE_MATCH,"No safe public profile slug was returned.")
    description = u.get("description")
    if isinstance(description, str):
        description = description.replace(hashed, "[email identifier]")
    accounts = u.get("verified_accounts", [])
    if not isinstance(accounts, list):
        raise Failure(Outcome.ERROR, "Unexpected published accounts response.")
    links = [url for entry in accounts if isinstance(entry, dict) and entry.get("is_hidden") is False
             and (url := safe_url(entry.get("url"))) and hashed not in url.lower()]
    row = profile(ctx.id,name,None,slug,description,links)
    row["association"] = "Provider matched email-derived identifier — ownership unverified"
    ctx.found(row)


CONNECTED = [
    Adapter("mastodon","https://mastodon.social","Local profile on mastodon.social",mastodon,secret="TRACEX_MASTODON_TOKEN"),
    Adapter("tiktok","https://open.tiktokapis.com","Compare externally owner-authorized profile",tiktok,secret="TRACEX_TIKTOK_TOKEN",explicit=True),
    Adapter("gravatar","https://api.gravatar.com","Explicit disclosure of email-derived hash",gravatar,"email","TRACEX_GRAVATAR_TOKEN",True),
]
