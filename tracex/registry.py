import csv
import json
import hashlib
import re
from datetime import datetime
from pathlib import Path
from collections import Counter
from importlib.resources import files

from .settings import setting
from . import __version__
from .models import Outcome, digest
from .providers.regional import REGIONAL
from .providers.channels import CHANNELS
from .providers.communities import COMMUNITIES
from .providers.contacts import CONTACTS
from .providers.connected import CONNECTED
from .providers.syndication import SYNDICATION
from .providers.social import SOCIAL
from .providers.discovery import DISCOVERY
from .providers.public import PUBLIC
from .providers.networks import NETWORKS
from .providers.email import EMAIL_SOURCES
from .providers.linkedin_search import LINKEDIN_SEARCH

ADAPTERS = {a.id: a for a in [*PUBLIC, *NETWORKS, *CONNECTED, *EMAIL_SOURCES, *SOCIAL, *DISCOVERY, *CHANNELS, *COMMUNITIES, *CONTACTS, *REGIONAL, *SYNDICATION, LINKEDIN_SEARCH]}
AUXILIARY = {
    "linkedin-search": "LinkedIn public member profile web search",
    "wikidata-social": "Wikidata social identifiers by name",
    "youtube-video-author": "YouTube public video authorship",
    "x-post": "X public post authorship",
    "snapchat-owner": "Snapchat connected public profile",
    "threads-webfinger": "Threads federated profiles",
    "youtube-feed": "YouTube channel feeds",
    "mastodon-webfinger": "Mastodon public actor",
    "wikidata-org": "Wikidata organization contact declarations",
    "facebook-contact": "Facebook Page contact",
    "google-owner": "Google owner profile contact fields",
    "email-policy": "Public mail policy DNS",
    "telegram-public": "Telegram public channels",
    "reddit-user": "Reddit user accounts",
    "linkedin-org": "LinkedIn organizations",
    "instagram-business": "Instagram Business Discovery",
    "facebook-pages": "Facebook Pages search",
    "tiktok-public": "TikTok public creators",
    "gravatar": "Gravatar",
    "email-dns": "Public mail domain DNS",
    "github-owner": "GitHub owner email",
}


PRIORITY = {"facebook", "instagram", "x", "tiktok", "telegram", "linkedin", "youtube",
            "snapchat", "pinterest", "reddit", "threads", "jamiiforums", "mastodon", "bluesky", "kick", "twitch", "vimeo", "dailymotion",
            "soundcloud", "peertube", "tumblr", "vk", "nairaland"}


LIMITATIONS = {
    "jamiiforums": "Inspects up to four linked public verified-members pages.",
    "youtube-feed": "Requires a native UC channel ID. Use --activity for up to three recent publisher entries.",
    "youtube-video-author": "Requires --youtube-video-id and an exact returned publisher channel identifier.",
    "x-post": "Requires --x-post-id and matching publisher attribution. Standalone usernames require the X API.",
    "telegram-public": "Public broadcast channels with a corroborated channel header. Personal accounts are outside scope.",
    "wikidata-social": "First five English search results. Reports organization social statements and explicitly published LinkedIn identifiers on named human items.",
    "linkedin-search": "Up to ten public web results. Index coverage and private or unindexed profiles limit discovery.",
}


def configured(adapter):
    settings = (adapter.secret, *adapter.required_settings)
    return all(setting(key) for key in settings if key)


def select_sources(adapters, kind, scope="all"):
    return [a.id for a in adapters.values() if kind in a.kinds
            and (scope == "all" or (not a.explicit and not a.supplementary))]


def prerequisite(adapter, ident, request):
    """Describe a local skip before scheduling any remote request."""
    pid = adapter.id
    if ident.kind not in adapter.kinds:
        return Outcome.UNSUPPORTED_IDENTIFIER, "This adapter accepts " + " or ".join(adapter.kinds) + " inputs.", "UNSUPPORTED_INPUT_TYPE"
    if pid == "gravatar" and pid not in (request.providers or []):
        return Outcome.UNSUPPORTED_IDENTIFIER, "Explicit --provider gravatar authorizes disclosure of the email-derived hash.", "CONSENT_REQUIRED"
    if pid == "x-post" and not request.x_post_id:
        return Outcome.UNSUPPORTED_IDENTIFIER, "Publisher attribution requires a supplied --x-post-id.", "MISSING_PUBLICATION_ID"
    if pid == "youtube-video-author" and not request.youtube_video_id:
        return Outcome.UNSUPPORTED_IDENTIFIER, "Publisher attribution requires a supplied --youtube-video-id.", "MISSING_PUBLICATION_ID"
    if pid == "wikidata-org" and ident.kind == "phone" and not request.organization_id:
        return (Outcome.UNSUPPORTED_IDENTIFIER, "A public phone comparison needs an organization's --organization-id. "
                "The number is compared locally.", "MISSING_ORGANIZATION_ID")
    if ident.kind == "username":
        native_ids = {
            "youtube-feed": (r"UC[A-Za-z0-9_-]{22}", "YouTube UC channel ID"),
            "stack-overflow": (r"-1|[1-9][0-9]{0,18}", "Stack Overflow numeric user ID"),
            "roblox": (r"[1-9][0-9]{0,18}", "Roblox numeric community ID"),
            "vimeo": (r"[1-9][0-9]{0,18}", "Vimeo numeric user ID"),
            "steam-community": (r"[1-9][0-9]{16}", "17-digit SteamID64"),
        }
        if pid in native_ids:
            pattern, label = native_ids[pid]
            if not re.fullmatch(pattern, ident.value):
                return Outcome.UNSUPPORTED_IDENTIFIER, f"This operation requires a {label}.", "NATIVE_ID_REQUIRED"
    missing = [key for key in (adapter.secret, *adapter.required_settings) if key and not setting(key)]
    if missing:
        return Outcome.AUTHENTICATION_REQUIRED, "Missing " + ", ".join(missing) + ".", "MISSING_CREDENTIALS"


def release_checks(receipt):
    """Index successful, evidence-backed checks for the installed adapter versions."""
    verified = {}
    if receipt.get("tool_version") not in {__version__, "0.2.0"}:
        return verified
    checks = receipt["checks"]
    occurrences = Counter(c["provider"] for c in checks)
    for check in checks:
        pid = check["provider"]
        adapter = ADAPTERS.get(pid)
        if check["verified"] is not True or not adapter or not check["finished_at"] or occurrences[pid] != 1:
            continue
        evidence = check["evidence"]
        evidence_sources = {
            item["id"]: item["source"] for item in evidence
            if item["provider"] == pid and item["version"] == adapter.version
            and item["source"].startswith(adapter.origin + "/")
            and item["digest"] == digest(item["fields"])
        }
        operations = check["operations"]
        used = {eid for op in operations for eid in op["evidence_ids"]}
        if len(evidence_sources) != len(evidence) or used != evidence_sources.keys():
            continue
        target = check["target"].casefold()
        if pid == "email-dns":
            matched = all(e["fields"].get("domain") == target for e in evidence)
        else:
            profiles = [e["fields"] for e in evidence if e["fields"].get("record_type") == "observed_profile"]
            matched = bool(profiles) and all(row.get("provider") == (adapter.platform or pid)
                                             and row.get("handle", "").casefold() == target for row in profiles)
        if matched and operations and all(
            op["provider"] == pid and op["version"] == adapter.version
            and op["outcome"] == "FOUND" and op["http_status"] == 200
            and op["evidence_ids"] and all(evidence_sources.get(eid) == op["source"] for eid in op["evidence_ids"])
            for op in operations
        ):
            verified[pid] = check["finished_at"]
    return verified


DEFAULT_HOST_RUNS = Path("reports/host-verification")


def host_indexes(selected):
    packaged = [json.loads(files("tracex").joinpath("data/" + name).read_bytes()) for name in
                ("host-checks-0.3.json", "host-checks.json", "host-health.json", "host-health-20261127T151106Z.json",
                 "host-health-20261128T195054Z.json")]
    latest = packaged[-1]
    known = {index["receipt_sha256"] for index in packaged}
    from .verify_live import health_index
    # Reports are private. Publish only reduced outcomes from completed host runs.
    baseline = datetime.fromisoformat(latest["finished_at"])
    ignored = 0
    for path in sorted(DEFAULT_HOST_RUNS.glob("*Z-*/receipt.json")):
        try:
            raw = path.read_bytes()
            if hashlib.sha256(raw).hexdigest() in known:
                continue
            ended = datetime.fromisoformat(json.loads(raw)["finished_at"])
            if ended <= baseline:
                continue
            inspected = health_index(path)
            known.add(inspected["receipt_sha256"])
            packaged.append(inspected)
            if ended >= datetime.fromisoformat(latest["finished_at"]):
                latest = inspected
        except (OSError, ValueError, TypeError, KeyError, AttributeError, IndexError):
            ignored += 1
    if selected is not None:
        try:
            inspected = health_index(selected)
        except (KeyError, TypeError, AttributeError, IndexError) as exc:
            raise ValueError("Invalid host verification receipt or case schema.") from exc
        if inspected["receipt_sha256"] not in known:
            packaged.append(inspected)
        latest = inspected

    return packaged, latest, ignored


def matrix(health_receipt=None):
    with files("tracex").joinpath("data/kali-live-checks.json").open(encoding="utf-8") as stream:
        receipt = json.load(stream)
        verified = release_checks(receipt)
    indexes, latest, ignored = host_indexes(health_receipt)
    receipts_by_provider = {}
    scopes = {pid: {ADAPTERS[pid].kind} for pid in verified}
    releases = {pid: receipt["tool_version"] for pid in verified}
    for index in indexes:
        for check in index["checks"]:
            pid, kind = check["provider"], check["kind"]
            adapter = ADAPTERS.get(pid)
            if adapter and check["version"] == adapter.version and kind in adapter.kinds and check["evidence_digests"]:
                receipts_by_provider.setdefault(pid, []).append({
                    "kind": kind, "finished_at": check["finished_at"], "tool_version": index["tool_version"],
                    "receipt_sha256": index["receipt_sha256"], "evidence_count": len(check["evidence_digests"])})
                scopes.setdefault(pid, set()).add(kind)
                if pid not in verified or check["finished_at"] > verified[pid]:
                    verified[pid], releases[pid] = check["finished_at"], index["tool_version"]
    with files("tracex").joinpath("data/catalog.csv").open(encoding="utf-8", newline="") as f:
        catalog = list(csv.DictReader(f))
    count = len(catalog)
    for pid, name in AUXILIARY.items():
        catalog.append(dict(platform_id=pid, display_name=name, category="Additional source operation",
                            aliases="", reference_url=ADAPTERS[pid].origin,
                            adapter_status="tested", planned_operation=""))
    for row in catalog:
        adapter = ADAPTERS.get(row["platform_id"])
        tested = bool(adapter and row["adapter_status"] == "tested")
        row.update(status=("tested" if tested else "implemented") if adapter else "catalog_only",
                   implemented=bool(adapter), tested=tested, live_verified=tested and row["platform_id"] in verified,
                   live_verified_kinds=[k for k in adapter.kinds if k in scopes.get(adapter.id, set())] if tested else [],
                   live_checks=receipts_by_provider.get(row["platform_id"], []),
                   latest_health=latest["health"].get(row["platform_id"], {}),
                   live_verified_release=releases.get(row["platform_id"]),
                   live_verified_at=verified.get(row["platform_id"]) if tested else None,
                   operation=adapter.operation if adapter else "", kinds=list(adapter.kinds) if adapter else [],
                   platform=adapter.platform or adapter.id if adapter else row["platform_id"],
                   required_settings=list(adapter.required_settings) if adapter else [],
                   limitation=LIMITATIONS.get(row["platform_id"], ""),
                   configured=bool(adapter and configured(adapter)),
                   explicit=bool(adapter and adapter.explicit), credential=adapter.secret if adapter else "",
                   auto_considered=bool(adapter), default=bool(adapter and configured(adapter) and not adapter.explicit and not adapter.supplementary),
                   cataloged=row["platform_id"] not in AUXILIARY)
    last = {"ignored_receipts": ignored, "finished_at": latest["finished_at"], "receipt_sha256": latest["receipt_sha256"],
            "operations": sum(map(len, latest["health"].values())),
            "verified_operations": len(latest["checks"]), "verified_providers": len({c["provider"] for c in latest["checks"]})}
    return {"catalog":catalog, "latest_run": last, "stats":{"cataloged":count, "implemented":len(ADAPTERS),
            "tested":sum(r["tested"] for r in catalog), "live_verified":sum(r["live_verified"] for r in catalog),
            "latest_verified":last["verified_providers"]}}
