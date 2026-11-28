"""Shared request, evidence and report models."""
import hashlib
import json
import re
import uuid
from copy import deepcopy
from datetime import datetime, timezone
from enum import StrEnum
from urllib.parse import unquote, urlsplit, urlunsplit
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator


class Outcome(StrEnum):
    FOUND = "FOUND"
    NOT_FOUND = "NOT_FOUND"
    POSSIBLE_MATCH = "POSSIBLE_MATCH"
    AUTHENTICATION_REQUIRED = "AUTHENTICATION_REQUIRED"
    RATE_LIMITED = "RATE_LIMITED"
    UNSUPPORTED_IDENTIFIER = "UNSUPPORTED_IDENTIFIER"
    PROVIDER_UNAVAILABLE = "PROVIDER_UNAVAILABLE"
    TIMEOUT = "TIMEOUT"
    ERROR = "ERROR"


def now():
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


def digest(fields):
    data = json.dumps(fields, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)
    return hashlib.sha256(data.encode()).hexdigest()


def safe_url(value):
    if not isinstance(value, str) or len(value) > 2048:
        return ""
    try:
        u = urlsplit(value)
        if (u.scheme != "https" or not u.hostname or u.username or u.password or "\\" in value
                or any(c.isspace() or not c.isprintable() for c in value)):
            return ""
        decoded = unquote(u.path)
        if (any(not c.isprintable() for c in decoded) or re.search(r"[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}", decoded)
                or re.search(r"(?<!\w)\+\d[\d ().-]{6,}\d", decoded)):
            return ""
        return urlunsplit(("https", u.netloc, u.path, "", ""))
    except ValueError:
        return ""


def clean(value, limit=600):
    if not isinstance(value, str):
        return ""
    value = re.sub(r"<[^>]*>", " ", value)
    value = re.sub(r"[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}", "[email]", value)
    value = re.sub(r"(?<!\w)\+\d[\d\s().-]{6,}\d", "[phone]", value)
    return " ".join("".join(c if c.isprintable() else " " for c in value).split())[:limit]


class Declaration(BaseModel):
    model_config = ConfigDict(extra="forbid")
    identifier: str = Field(max_length=320)
    platform: str = Field(pattern=r"^[a-z0-9-]{1,64}$")
    handle: str = Field(min_length=1, max_length=253)
    reference: str = Field(pattern=r"^[A-Za-z0-9_.-]{1,80}$")


class Search(BaseModel):
    model_config = ConfigDict(extra="forbid")
    identifier: str = Field(min_length=1, max_length=320)
    kind: Literal["auto", "username", "email", "phone", "name"] = "auto"
    scope: Literal["social", "all"] = "all"
    region: str | None = Field(default=None, pattern=r"^[A-Za-z]{2}$")
    case_ref: str = Field(pattern=r"^[A-Za-z0-9_.-]{1,64}$")
    authorized: bool = False
    providers: list[str] | None = Field(default=None, max_length=64)
    associations: list[Declaration] = Field(default_factory=list, max_length=50)
    organization_id: str | None = Field(default=None, pattern=r"^Q[1-9][0-9]{0,12}$")
    youtube_video_id: str | None = Field(default=None, pattern=r"^[A-Za-z0-9_-]{11}$")
    x_post_id: str | None = Field(default=None, pattern=r"^[1-9][0-9]{0,19}$")
    include_activity: bool = False

    @field_validator("providers")
    @classmethod
    def unique(cls, ids):
        if ids and len(set(ids)) != len(ids):
            raise ValueError("Duplicate provider selection.")
        return ids


def evidence(provider, version, source, fields):
    fields = deepcopy(fields)
    return dict(id=uuid.uuid4().hex, provider=provider, version=version, source=source,
                collected_at=now(), fields=fields, digest=digest(fields))


def operation(provider, outcome, reason, source="", evidence_ids=(), **metadata):
    return dict(provider=provider, outcome=str(outcome), reason=reason, source=source,
                collected_at=now(), evidence_ids=list(evidence_ids), **metadata)


def merge_profile(profiles, incoming):
    # A declared handle can be recycled. Keep it separate from a native account ID.
    def identity(row):
        return (row["provider"], row.get("record_type"), row["account_id"] or
                (row["handle"], row.get("organization_id") or row.get("wikidata_item"), row.get("post_id") or row.get("video_id")))
    # The public Telegram and TikTok pages omit IDs available from their authenticated adapters.
    if incoming["provider"] in {"telegram", "tiktok", "mastodon"} and incoming.get("record_type") == "observed_profile":
        peers = [r for r in profiles if r["provider"] == incoming["provider"] and r.get("record_type") == "observed_profile"
                 and r["url"].casefold() == incoming["url"].casefold()
                 and r["handle"].casefold() == incoming["handle"].casefold()]
        if len(peers) == 1 and bool(peers[0]["account_id"]) != bool(incoming["account_id"]):
            if incoming["account_id"]:
                peers[0]["account_id"] = incoming["account_id"]
            else:
                incoming["account_id"] = peers[0]["account_id"]
    key = identity(incoming)
    for row in profiles:
        if identity(row) == key:
            for field in ("channel_preview", "image_url", "description", "display_name", "account_type", "created_at", "actor_uri", "verification_status"):
                if not row.get(field) and incoming.get(field):
                    row[field] = incoming[field]
            if incoming.get("association_source") and not row.get("association_source"):
                row["association_source"] = incoming["association_source"]
                row["association"] = incoming["association"]
            row["links"] = list(dict.fromkeys(row.get("links", []) + incoming.get("links", [])))
            for item in incoming.get("activity", []):
                if item not in row.get("activity", []):
                    row.setdefault("activity", []).append(item)
            row["evidence_ids"] = list(dict.fromkeys(row["evidence_ids"] + incoming["evidence_ids"]))
            return
    profiles.append(incoming)


class Review(BaseModel):
    model_config = ConfigDict(extra="forbid")
    provider: str = Field(pattern=r"^[a-z0-9-]{1,64}$")
    account_id: str = Field(min_length=1, max_length=253)
    decision: Literal["verified","rejected"]
    reviewer: str = Field(pattern=r"^[A-Za-z0-9_.-]{1,80}$")
    proof_reference: str = Field(pattern=r"^[A-Za-z0-9_.-]{1,80}$")


def record_review(report, review):
    if report["state"] == "running":
        raise ValueError("Complete collection before reviewing an association.")
    for row in report["profiles"]:
        if (row["record_type"] == "observed_profile" and row["provider"] == review.provider
                and row["account_id"] == review.account_id):
            fields = review.model_dump()
            item = evidence("analyst-review","1","case-proof/"+review.proof_reference,fields)
            report["evidence"].append(item)
            row["evidence_ids"].append(item["id"])
            row["association"] = ("Verified by analyst using independent evidence" if review.decision == "verified"
                                  else "Rejected by analyst using independent evidence")
            return
    raise ValueError("Review requires an observed account with the specified native ID.")
