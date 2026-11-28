"""Render one successful public organizational check from the packaged release receipt."""
import json
import hashlib
from importlib.resources import files

from .registry import release_checks


def release_report(provider):
    raw = files("tracex").joinpath("data/kali-live-checks.json").read_bytes()
    receipt = json.loads(raw)
    if provider not in release_checks(receipt):
        raise ValueError("No evidence-backed release check for that provider.")
    check = next(c for c in receipt["checks"] if c["provider"] == provider and c["verified"])
    evidence = check["evidence"]
    profiles = []
    for item in evidence:
        row = item["fields"]
        if row.get("record_type") != "observed_profile":
            continue
        result = dict(row, association="Candidate — matching public profile", evidence_ids=[item["id"]])
        for extra in evidence:
            fields = extra["fields"]
            if extra is not item and fields.get("account_id") == row["account_id"]:
                for key in ("links", "activity"):
                    if key in fields:
                        result[key] = fields[key]
                result["evidence_ids"].append(extra["id"])
        profiles.append(result)
    domain = provider == "email-dns"
    case_id = "Kali-release-" + provider
    return dict(id=case_id, schema_version=1, tool_version=receipt["tool_version"], case_ref=case_id,
                identifier=dict(masked=check["target"], kind="email" if domain else "username",
                                details={"domain":check["target"]} if domain else {}),
                started_at=min(e["collected_at"] for e in evidence), finished_at=check["finished_at"],
                profiles=profiles, evidence=evidence, operations=check["operations"], state="complete",
                coverage=dict(selected=1, queried=1, completed=1), queried_providers=[provider],
                collection_note="Archived Kali release check. Source file kali-live-checks.json, SHA-256 "
                                + hashlib.sha256(raw).hexdigest() + ".",
                limitations=["This report describes the source at its recorded collection time.",
                             "A matching public account does not establish personal identity."])



def host_report(receipt_path, provider, kind=None):
    from .verify_live import receipt_index
    index = receipt_index(receipt_path)
    checks = [c for c in index["checks"] if c["provider"] == provider and (kind is None or c["kind"] == kind)]
    if len(checks) != 1:
        raise ValueError("Select one verified provider and input kind from this host receipt.")
    check = checks[0]
    raw = (receipt_path.parent / f"{provider}-{check['kind']}.json").read_bytes()
    expected = check["case_sha256"]
    if index["tool_version"] == "0.3.0":
        released = json.loads(files("tracex").joinpath("data/host-checks-0.3.json").read_bytes())
        if (released["receipt_sha256"] != index["receipt_sha256"] or check not in released["checks"]):
            raise ValueError("This historical case differs from the reviewed Kali release.")
    elif not any(c.get("case_sha256") == expected and c["provider"] == provider and c["kind"] == check["kind"]
                 for c in json.loads(receipt_path.read_bytes())["checks"]):
        raise ValueError("This receipt lacks a matching case-file digest.")
    if hashlib.sha256(raw).hexdigest() != expected:
        raise ValueError("Case changed after verification.")
    report = json.loads(raw)
    report["collection_note"] = "Archived Kali host collection. Source receipt SHA-256 " + index["receipt_sha256"] + "."
    return report
