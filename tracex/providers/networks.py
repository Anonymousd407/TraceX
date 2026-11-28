"""Exact lookups against public, structured platform APIs."""
import re
from datetime import datetime, timezone
from uuid import UUID

from .base import Adapter, handle, match, profile, require
from ..models import Outcome
from ..transport import Failure


async def codeberg(ctx, value):
    login = handle(value)
    data = await ctx.get("/api/v1/users/" + login)
    name = require(data, "login")
    match(name, value)
    url = "https://codeberg.org/" + name
    if data.get("html_url"):
        match(data["html_url"].rstrip("/"), url)
    row = profile(ctx.id, name, require(data, "id", int), url, data.get("description"),
                  [data.get("website")], data.get("created"))
    ctx.found(row)


async def lichess(ctx, value):
    login = handle(value, r"[A-Za-z0-9_-]{2,30}")
    data = await ctx.get("/api/user/" + login)
    name = require(data, "username")
    native_id = require(data, "id")
    match(name, value)
    match(native_id, value.lower(), case_sensitive=True)
    url = require(data, "url")
    match(url.rstrip("/"), "https://lichess.org/@/" + name)
    created = data.get("createdAt")
    timestamp = datetime.fromtimestamp(created / 1000, timezone.utc).isoformat() if type(created) is int else None
    details = data.get("profile") or {}
    ctx.found(profile(ctx.id, name, native_id, url, details.get("bio"), created_at=timestamp))


async def bitbucket(ctx, value):
    slug = handle(value, r"[A-Za-z0-9][A-Za-z0-9_-]{0,61}")
    data = await ctx.get("/2.0/workspaces/" + slug)
    name = require(data, "slug")
    match(name, value)
    match(require(data, "type"), "workspace")
    uid = str(UUID(require(data, "uuid")))
    url = require(require(require(data, "links", dict), "html", dict), "href")
    match(url.rstrip("/"), "https://bitbucket.org/" + name)
    row = profile(ctx.id, name, uid, url, created_at=data.get("created_on"))
    row["account_type"] = "Workspace"
    ctx.found(row)


async def huggingface(ctx, value):
    login = handle(value, r"[A-Za-z0-9][A-Za-z0-9-]{0,95}")
    try:
        data = await ctx.get(f"/api/organizations/{login}/overview")
        field, kind = "name", "Organization"
    except Failure as exc:
        if exc.outcome != Outcome.NOT_FOUND:
            raise
        data = await ctx.get(f"/api/users/{login}/overview")
        field, kind = "user", "User"
    name = require(data, field)
    match(name, value)
    uid = require(data, "_id")
    if not re.fullmatch(r"[0-9a-f]{24}", uid):
        raise Failure(Outcome.ERROR, "Invalid Hub account ID.")
    row = profile(ctx.id, name, uid, "https://huggingface.co/" + name, data.get("details"))
    row["account_type"] = kind
    ctx.found(row)


NETWORKS = [
    Adapter("codeberg", "https://codeberg.org", "Public Forgejo account by login", codeberg, supplementary=True),
    Adapter("lichess", "https://lichess.org", "Public player, native ID and creation time", lichess, supplementary=True),
    Adapter("bitbucket", "https://api.bitbucket.org", "Public workspace by slug and UUID", bitbucket, supplementary=True),
    Adapter("hugging-face", "https://huggingface.co", "Exact organization or user overview", huggingface, supplementary=True),
]
