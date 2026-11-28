"""Low-volume verification of each installed adapter operation from a networked host."""
import argparse
from dataclasses import asdict
import asyncio
import hashlib
import json
import os
import time
from collections import Counter
from datetime import datetime, timezone
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import quote
from uuid import uuid4

from .settings import setting
from . import __version__
from .cli import PROBES, PUBLICATION_CONTROLS
from .engine import Engine
from .network import NetworkConfig, add_network_options
from .network_diagnostics import resolve, socket_status
from .models import Search, digest, now
from .providers.discovery import same_name
from .providers.linkedin_search import indexed_display, indexed_member, name_words, same_search_subject
from .registry import ADAPTERS
from .reports import save, write_private
from .transport import Failure, Transport, http_client

# Owner comparisons have no built-in target. Supply only accounts controlled for the check.
PUBLIC_TARGETS = {**PROBES, "x-post": "Interior", "email-policy": "postmaster@iana.org", "gitlab": "gitlab-bot",
                  "chess-com": "chesscom",
                  "mastodon": "Mastodon", "mastodon-webfinger": "Mastodon",
                  "jamiiforums": "JamiiForums", "tumblr": "staff",
                  "vk": "team", "twitch": "twitchdev", "kick": "kick", "roblox": "1200769"}
NAMES = {"linkedin-search": "Reid Hoffman", "wikidata-social": "Wikimedia Germany", "bluesky": "Bluesky", "jamiiforums": "JamiiForums", "x": "X Developers",
         "youtube": "Google for Developers", "reddit": "Reddit", "snapchat": "Snapchat",
         "facebook-pages": "Meta", "stack-overflow": "Stack Overflow"}
PINNED_IDS = {"github": "9919", "bluesky": "did:plc:z72i7hdynmk6r22z27h6tvur",
              "dev-community": "1", "hugging-face": "5e67bd5b1009063689407478", "jamiiforums": "540"}


def target_key(pid, kind):
    return "TRACEX_CHECK_" + pid.upper().replace("-", "_") + "_" + kind.upper()


def positive(adapter, ident, report, expected_id=None, *, publication_id=None):
    ops = [op for op in report["operations"] if op["provider"] == adapter.id]
    items = {e["id"]: e for e in report["evidence"] if e["provider"] == adapter.id}
    if (adapter.id not in report["queried_providers"] or report["state"] != "complete" or not ops or not items
            or any(e["version"] != adapter.version or e["digest"] != digest(e["fields"])
                   or not e["source"].startswith(tuple(o + "/" for o in (adapter.origin, *adapter.public_aliases))) for e in items.values())):
        return False
    linked = {ref for op in ops for ref in op["evidence_ids"]}
    if len(items) != sum(e["provider"] == adapter.id for e in report["evidence"]) or any(op["version"] != adapter.version for op in ops):
        return False
    if linked != items.keys() or any(op["source"] != items[ref]["source"] for op in ops for ref in op["evidence_ids"]):
        return False
    if any(op["http_status"] != 200 or op["outcome"] not in {"FOUND", "POSSIBLE_MATCH"} or not op["evidence_ids"] for op in ops):
        return False
    if adapter.id in {"email-policy", "email-dns"}:
        return all(e["fields"]["domain"] == ident.details["ascii_domain"] for e in items.values()) and all(
            op["outcome"] == "FOUND" for op in ops)
    if adapter.id == "wikidata-social":
        for row in report["profiles"]:
            if row.get("record_type") != "published_association" or row.get("account_id"):
                continue
            for ref in row["evidence_ids"]:
                fields = items.get(ref, {}).get("fields", {})
                if row.get("url"):
                    member = indexed_member(row["url"])
                    qid = fields.get("item")
                    if (member and row["provider"] == fields.get("platform") == "linkedin" and
                            fields.get("social_property") == "P6634" and isinstance(qid, str) and
                            qid == row.get("wikidata_item") and (not expected_id or qid == expected_id) and
                            fields.get("social_statement", "").startswith(qid + "$") and
                            same_name(fields.get("matched_label"), ident.value) and
                            member[0] == row["handle"] == fields.get("published_identifier")):
                        return True
                    continue
                if (fields.get("item") == row.get("organization_id") and (not expected_id or fields["item"] == expected_id)
                        and fields.get("organization_label", "").casefold() == ident.value.casefold()
                        and fields.get("published_identifier") == row.get("handle") and fields.get("platform") == row["provider"]
                        and fields.get("social_statement", "").startswith(fields.get("item", "") + "$")):
                    return True
        return False
    if adapter.id == "wikidata-org":
        return any(e["fields"].get("contact_statements") and e["fields"].get("contact_kind") == ident.kind for e in items.values())
    for row in report["profiles"]:
        if not set(row["evidence_ids"]).intersection(items) or (expected_id and row.get("account_id") != expected_id):
            continue
        fields = [items[eid]["fields"] for eid in row["evidence_ids"] if eid in items]
        if not any(all(proof.get(k) == row.get(k) for k in ("record_type", "provider", "handle", "account_id", "url"))
                   for proof in fields):
            continue
        if ident.kind == "name":
            if adapter.id == "linkedin-search":
                target = indexed_member(row.get("url"))
                if (target and target[0] == row["handle"] and row.get("account_id") is None and
                        row["provider"] == "linkedin" and row["record_type"] == "name_candidate" and
                        name_words(row.get("display_name")) == name_words(ident.value) and
                        all(op["outcome"] == "POSSIBLE_MATCH" for op in ops) and
                        any(item["source"] == adapter.origin + "/search" and
                            item.get("acquisition_method") == "Provider HTTPS POST" and
                            linkedin_search_proof(item["fields"], row, ident.value)
                            for ref, item in items.items() if ref in row["evidence_ids"])):
                    return True
                continue
            if adapter.id == "linkedin":
                endpoint = "https://api.linkedin.com/v2/userinfo"
                return (row["record_type"] == "owner_connection" and row.get("association_source") == endpoint and
                        same_name(row.get("display_name"), ident.value) and
                        any(item["fields"].get("matched_claim") == "name" and item["source"] == endpoint
                            and same_name(item["fields"].get("display_name"), ident.value)
                            for ref, item in items.items() if ref in row["evidence_ids"]))
            if row["record_type"] == "name_candidate" and same_name(row["display_name"], ident.value):
                return True
        elif ident.kind in {"phone", "email"}:
            if row.get("association_source") or (adapter.id == "gravatar" and row["url"]):
                return True
        elif row["record_type"] == "post_author" and adapter.id in {"x-post", "youtube-video-author"}:
            if row["handle"].casefold() == ident.value.casefold() and row["post_url"] and row["post_id"] and (
                    publication_id is None or row["post_id"] == publication_id):
                return True
        elif row["record_type"] == "authorized_profile":
            if row["account_id"] == ident.value:
                return True
        else:
            target = ident.value.casefold()
            if adapter.id in {"mastodon", "mastodon-webfinger"} and "@" not in target:
                target += "@mastodon.social"
            if adapter.id == "peertube":
                target = target.removesuffix("@framatube.org")
            if adapter.id == "threads-webfinger":
                target = target.removesuffix("@threads.net")
            if adapter.id == "bluesky" and "." not in target:
                target += ".bsky.social"
            if row["record_type"] == "observed_profile" and row["url"] and (
                    row["handle"].casefold() == target or str(row.get("account_id")) == ident.value):
                return True
    return False


def linkedin_search_proof(proof, row, name):
    if not all(proof.get(k) == row.get(k) for k in ("record_type", "provider", "handle", "account_id", "url")):
        return False
    title = proof.get("index_title")
    if not isinstance(title, str) or name_words(indexed_display(title)) != name_words(name):
        return False
    if "executed_query" in proof:
        return proof.get("search_query") == f'"{name}"' and same_search_subject(proof["executed_query"], name)
    # Build 6 retained only the submitted query after requiring a literal echo.
    return proof.get("search_query") == f'site:linkedin.com/in/ "{name}"'


def classify(ops, verified, queried=True):
    if verified:
        return "VERIFIED"
    outcomes = {op["outcome"] for op in ops}
    if queried and outcomes == {"NOT_FOUND"}:
        return "GENUINE_NEGATIVE"
    if "FOUND" in outcomes and len(outcomes) > 1:
        return "PARTIAL"
    if not ops:
        return "INCONCLUSIVE"
    for outcome, label in (("TIMEOUT", "TIMEOUT"), ("AUTHENTICATION_REQUIRED", "AUTHORIZATION_REQUIRED"),
                           ("RATE_LIMITED", "RATE_LIMITED"), ("PROVIDER_UNAVAILABLE", "PROVIDER_UNAVAILABLE"),
                           ("UNSUPPORTED_IDENTIFIER", "UNSUPPORTED_OPERATION")):
        if outcome in outcomes:
            return label
    if "ERROR" in outcomes:
        if any(op.get("error_category") == "IMPLEMENTATION_ERROR" for op in ops):
            return "IMPLEMENTATION_ERROR"
        if any(op.get("http_status") in (403, 404) for op in ops):
            return "ACCESS_OR_ROUTE_ERROR"
        return "RESPONSE_ERROR"
    return "INCONCLUSIVE"


def receipt_index(path):
    """Reduce reviewed, successful host records to shareable provenance, without case contents."""
    raw = path.read_bytes()
    receipt = json.loads(raw)
    result = dict(tool_version=receipt["tool_version"], receipt_sha256=hashlib.sha256(raw).hexdigest(), checks=[])
    seen = set()
    for row in receipt["checks"]:
        if not row["verified"]:
            continue
        pid, kind = row["provider"], row["kind"]
        adapter = ADAPTERS[pid]
        if (kind not in adapter.kinds or (pid, kind) in seen or row["result"] != "VERIFIED"
                or not row["queried"] or row["version"] != adapter.version):
            raise ValueError("Invalid or duplicate successful verification record.")
        case_bytes = (path.parent / f"{pid}-{kind}.json").read_bytes()
        case_hash = hashlib.sha256(case_bytes).hexdigest()
        if row.get("case_sha256", case_hash) != case_hash:
            raise ValueError(f"Case digest mismatch for {pid}/{kind}.")
        report = json.loads(case_bytes)
        ident = SimpleNamespace(kind=kind, value=row["target"], details=report["identifier"]["details"])
        items = [e for e in report["evidence"] if e["provider"] == pid]
        ops = [op for op in report["operations"] if op["provider"] == pid]
        if (row["evidence"] != items or row["operations"] != ops or row["finished_at"] != report["finished_at"]
                or receipt["tool_version"] != report["tool_version"] or report["identifier"]["kind"] != kind
                or report["identifier"]["masked"] != row["target"]
                or not positive(adapter, ident, report, row["expected_native_id"], publication_id=row.get("publication_id"))):
            raise ValueError(f"Evidence validation failed for {pid}/{kind}.")
        seen.add((pid, kind))
        result["checks"].append(dict(provider=pid, kind=kind, version=adapter.version, finished_at=row["finished_at"],
                                     case_sha256=case_hash, evidence_digests=[e["digest"] for e in items], operations=len(ops)))
    if set(receipt["verified_providers"]) != {pid for pid, _ in seen}:
        raise ValueError("Provider summary conflicts with the individual checks.")
    return result


def health_index(path):
    """Retain dated, per-operation health and evidence references without raw case contents."""
    index = receipt_index(path)
    raw = path.read_bytes()
    if hashlib.sha256(raw).hexdigest() != index["receipt_sha256"]:
        raise ValueError("Receipt changed during validation.")
    receipt = json.loads(raw)
    allowed = {"VERIFIED", "TIMEOUT", "MISSING_CREDENTIALS", "MISSING_CONTROL_ACCOUNT", "INVALID_CHECK_INPUT",
               "GENUINE_NEGATIVE", "PARTIAL", "INCONCLUSIVE", "AUTHORIZATION_REQUIRED", "RATE_LIMITED",
               "PROVIDER_UNAVAILABLE", "UNSUPPORTED_OPERATION", "IMPLEMENTATION_ERROR", "ACCESS_OR_ROUTE_ERROR",
               "RESPONSE_ERROR"}
    finished = datetime.fromisoformat(receipt["finished_at"])
    if finished.tzinfo is None:
        raise ValueError("Receipt collection time requires a time zone.")
    health = {}
    for row in receipt["checks"]:
        pid, kind, result = row["provider"], row["kind"], row["result"]
        if (pid not in ADAPTERS or kind not in ADAPTERS[pid].kinds or result not in allowed
                or kind in health.setdefault(pid, {}) or row["verified"] != (result == "VERIFIED")):
            raise ValueError("Receipt contains an inconsistent operation outcome.")
        if result in {"MISSING_CREDENTIALS", "MISSING_CONTROL_ACCOUNT", "INVALID_CHECK_INPUT"}:
            if row["queried"] or row["operations"]:
                raise ValueError("Skipped operation has conflicting query evidence.")
        elif result != classify(row["operations"], row["verified"], row["queried"]):
            raise ValueError("Provider health conflicts with its recorded outcomes.")
        health[pid][kind] = result
    counts = Counter(r for kinds in health.values() for r in kinds.values())
    if not health or dict(counts) != receipt["counts"]:
        raise ValueError("Receipt totals differ from its individual outcomes.")
    return {**index, "finished_at": receipt["finished_at"], "health": health}


async def check(engine, adapter, kind, directory):
    pid = adapter.id
    started = time.monotonic()
    target_var = target_key(pid, kind)
    custom = os.getenv(target_var)
    value = custom or (NAMES.get(pid) if kind == "name" else PUBLIC_TARGETS.get(pid))
    required = [k for k in (adapter.secret, *adapter.required_settings) if k and not setting(k)]
    qid = os.getenv("TRACEX_CHECK_ORGANIZATION_ID") if pid == "wikidata-org" else None
    if pid == "wikidata-org" and not custom and not qid:
        # Published institutional contact controls. Only the item ID goes to Wikidata.
        qid, value = ("Q8288", "info@wikimedia.de") if kind == "email" else ("Q6373", "+442073238000")
    if pid == "wikidata-org" and not qid:
        required.append("TRACEX_CHECK_ORGANIZATION_ID")
    video_id = None
    if pid == "youtube-video-author":
        video_id = os.getenv("TRACEX_CHECK_YOUTUBE_VIDEO_ID") or (PUBLICATION_CONTROLS[pid] if not custom else None)
        if not video_id:
            required.append("TRACEX_CHECK_YOUTUBE_VIDEO_ID")
    post_id = None
    if pid == "x-post":
        post_id = os.getenv("TRACEX_CHECK_X_POST_ID") or (PUBLICATION_CONTROLS[pid] if not custom else None)
        if not post_id:
            required.append("TRACEX_CHECK_X_POST_ID")
    if not value:
        required.append(target_var)
    row = dict(provider=pid, version=adapter.version, kind=kind, target_variable=target_var, started_at=now(),
               finished_at=None, queried=False, verified=False, evidence=[], operations=[])
    if required:
        blockers = ["MISSING_CONTROL_ACCOUNT" if k.startswith("TRACEX_CHECK_") else "MISSING_CREDENTIALS" for k in required]
        return dict(row, result=blockers[0], blockers=list(dict.fromkeys(blockers)), missing=required, finished_at=now())
    try:
        req = Search(identifier=value, kind=kind, providers=[pid], authorized=True,
                     organization_id=qid, x_post_id=post_id, youtube_video_id=video_id, include_activity=pid == "youtube-feed", case_ref=f"host-{pid}-{kind}")
        ident, report = engine.plan(req)
    except ValueError:
        return dict(row, result="INVALID_CHECK_INPUT", finished_at=now())
    await engine.execute(req, ident, report)
    expected = PINNED_IDS.get(pid) if not custom and kind == "username" else None
    if pid == "wikidata-social" and not custom:
        expected = "Q8288"
    ops = [op for op in report["operations"] if op["provider"] == pid]
    verified = positive(adapter, ident, report, expected, publication_id=video_id or post_id)
    row.update(target=ident.masked, publication_id=video_id or post_id, request_errors=report.get("request_errors", []),
               network_attempts=report.get("network_attempts", []), queried=pid in report["queried_providers"], operations=ops,
               evidence=[e for e in report["evidence"] if e["provider"] == pid],
               expected_native_id=expected, organization_id=qid, result=classify(ops, verified, pid in report["queried_providers"]), elapsed_seconds=round(time.monotonic()-started, 3),
               verified=verified, finished_at=report["finished_at"])
    if verified:
        for ext in ("json", "csv", "pdf", "html"):
            file = directory / f"{pid}-{kind}.{ext}"
            save(report, file)
            if ext == "json":
                row["case_sha256"] = hashlib.sha256(file.read_bytes()).hexdigest()
    return row


# Public distribution names only. Never submit a workstation package inventory.
DIRECT_DEPENDENCIES = ("dnspython", "opentelemetry-api", "email-validator", "fastapi", "httpx", "phonenumbers", "pydantic", "uvicorn")


async def dependency_advisories(transport):
    results = []
    for name in DIRECT_DEPENDENCIES:
        try:
            installed = version(name)
        except PackageNotFoundError:
            results.append(dict(package=name, status="MISSING"))
            continue
        path = f"/pypi/{name}/{quote(installed, safe='')}/json"
        row = dict(package=name, version=installed, source="https://pypi.org" + path, checked_at=now())
        try:
            record = await transport.get("https://pypi.org", path)
            entries = record["vulnerabilities"]
            normalize = lambda v: v.casefold().replace("_", "-")
            if (not isinstance(entries, list) or record["info"]["version"] != installed
                    or normalize(record["info"]["name"]) != name):
                raise ValueError("Unexpected package response")
            advisories = [entry["id"] for entry in entries if not entry.get("withdrawn")]
            row.update(status="ADVISORIES_REPORTED" if advisories else "NONE_REPORTED", advisory_ids=advisories)
        except Failure as exc:
            row.update(status="UNAVAILABLE", reason=exc.reason)
        except (AttributeError, KeyError, TypeError, ValueError):
            row.update(status="UNAVAILABLE", reason="Invalid PyPI release metadata.")
        results.append(row)
    return results


async def verify(args):
    config = NetworkConfig.load(args)
    directory = args.output / (datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ") + "-" + uuid4().hex[:8])
    directory.mkdir(parents=True, mode=0o700)
    print("Writing private verification records to", directory, flush=True)
    started = now()
    dns = await resolve("public.api.bsky.app", min(8, config.connect_timeout))
    receipt = dict(tool_version=__version__, started_at=started, network={"inet_socket": socket_status(),
                   "dns_public_api_bsky_app": "available" if dns["status"] == "resolved" else dns["status"]},
                   network_settings=asdict(config), checks=[])
    selected = list(dict.fromkeys(args.provider or sorted(ADAPTERS)))
    async with http_client() as client:
        engine = Engine(Transport(client, config=config))
        workers = asyncio.Semaphore(config.concurrency)

        async def verify_provider(pid):
            rows = []
            async with workers:
                for kind in ADAPTERS[pid].kinds:
                    row = await check(engine, ADAPTERS[pid], kind, directory)
                    rows.append(row)
                    data = json.dumps(row, indent=2) + "\n"
                    write_private(directory / f"{pid}-{kind}.receipt.json", data.encode())
                    reasons = row.get("missing") or [op["outcome"] + " " + op["reason"] for op in row["operations"]]
                    print(f"{pid:20} {kind:9} {row['result']:15} {' | '.join(reasons)}", flush=True)
            return rows

        groups = await asyncio.gather(*(verify_provider(pid) for pid in selected))
        receipt["checks"] = [row for group in groups for row in group]
        if args.audit_dependencies:
            receipt["direct_dependency_advisories"] = await dependency_advisories(engine.transport)
    receipt.update(finished_at=now(), counts=dict(Counter(r["result"] for r in receipt["checks"])),
                   verified_providers=sorted({r["provider"] for r in receipt["checks"] if r["verified"]}))
    write_private(directory / "receipt.json", (json.dumps(receipt, indent=2) + "\n").encode())
    print(f"{len(receipt['verified_providers'])} provider(s) verified in this run. {directory / 'receipt.json'}")
    print("Compare with recorded history using tracex providers --implemented --health-receipt", directory / "receipt.json")
    audits_ok = all(r["status"] == "NONE_REPORTED" for r in receipt.get("direct_dependency_advisories", []))
    return 0 if audits_ok and all(r["verified"] for r in receipt["checks"]) else 2


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=Path("reports/host-verification"))
    parser.add_argument("--audit-dependencies", action="store_true",
                        help="Also check the installed direct runtime versions against PyPI release advisories.")
    parser.add_argument("--provider", action="append", choices=sorted(ADAPTERS))
    parser.add_argument("--index-receipt", type=Path, help="Validate a completed host receipt and print its shareable evidence index.")
    add_network_options(parser)
    args = parser.parse_args(argv)
    if args.index_receipt:
        print(json.dumps(receipt_index(args.index_receipt), indent=2))
        return 0
    try:
        return asyncio.run(verify(args))
    except ValueError as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    raise SystemExit(main())
