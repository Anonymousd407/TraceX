"""Domain intelligence and explicitly owner-authorized email association."""
import re
from urllib.parse import quote

from .base import Adapter, match, profile, require
from .public import github_social_links
from ..identifiers import identify
from ..models import Outcome
from ..transport import Failure


def dns_name(value, allow_dmarc=False):
    if not isinstance(value, str):
        raise ValueError("Invalid DNS label.")
    value = value.removesuffix(".").lower()
    labels = value.removeprefix("_dmarc.") if allow_dmarc else value
    if len(value) > 253 or not all(re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?", label)
                                   for label in labels.split(".")):
        raise ValueError("Invalid DNS name.")
    return value


def dns_records(data, domain, rrtype):
    """Accept answers for the question name and its canonical-name chain only."""
    question = require(data, "Question", list)
    if len(question) != 1 or dns_name(question[0]["name"], rrtype == 16) != domain or question[0]["type"] != rrtype:
        raise Failure(Outcome.ERROR, "DNS response question differs from the requested record.")
    status = data.get("Status")
    if data.get("TC") or type(status) is not int or status not in {0, 3}:
        raise Failure(Outcome.PROVIDER_UNAVAILABLE, "Resolver returned an incomplete or unsuccessful answer.")
    if status == 3:
        return None
    answers = data.get("Answer", [])
    if not isinstance(answers, list):
        raise Failure(Outcome.ERROR, "Unexpected DNS answer format.")
    aliases = {dns_name(rr["name"], rrtype == 16): dns_name(rr["data"], rrtype == 16) for rr in answers if rr.get("type") == 5}
    current = domain
    seen = set()
    while current in aliases:
        if current in seen:
            raise Failure(Outcome.ERROR, "Invalid cyclic DNS alias.")
        seen.add(current)
        current = aliases[current]
    result = []
    for rr in answers:
        if rr.get("type") != rrtype or dns_name(rr["name"], rrtype == 16) != current:
            continue
        if rrtype == 16:
            result.append(require(rr, "data"))
        elif rrtype == 2:
            result.append({"host": dns_name(rr["data"])})
        else:
            priority, target = rr["data"].split()
            if not priority.isdecimal() or not 0 <= int(priority) <= 65535:
                raise ValueError("Invalid MX priority.")
            result.append({"priority": int(priority), "host": "." if target == "." else dns_name(target)})
    if rrtype == 15 and any(rr["host"] == "." for rr in result):
        if result != [{"priority": 0, "host": "."}]:
            raise Failure(Outcome.ERROR, "Malformed null MX record set.")
    return result


async def email_dns(ctx, value):
    domain = identify(value, kind="email").details["ascii_domain"]
    for record, code in (("MX", 15), ("NS", 2)):
        data = await ctx.get("/resolve", params={"name": domain, "type": record})
        records = dns_records(data, domain, code)
        if records is None:
            reason = "Resolver reports NXDOMAIN for the queried name."
        elif not records:
            reason = f"No explicit {record} records at this name."
        elif record == "MX" and records == [{"priority": 0, "host": "."}]:
            reason = "Null MX: this domain explicitly declines incoming mail."
        else:
            reason = f"Observed {len(records)} public {record} record(s)."
        fields = {"domain": domain, "record_type": record, "records": records or [],
                  "rcode": data["Status"], "interpretation": reason}
        eid = ctx.retain(fields)
        ctx.outcome(Outcome.FOUND if records else Outcome.NOT_FOUND, reason, [eid], 200)
        if records is None:
            return


def policy_text(record):
    # Google's JSON presentation can contain one string or quoted TXT character strings.
    if record.startswith('"'):
        if not re.fullmatch(r'(?:"[^"\\]*"\s*)+', record):
            return ""
        return "".join(re.findall(r'"([^"]*)"', record))
    return record


async def mail_policy(ctx, value):
    domain = identify(value, kind="email").details["ascii_domain"]
    for policy, qname in (("SPF", domain), ("DMARC", "_dmarc." + domain)):
        data = await ctx.get("/resolve", params={"name": qname, "type": "TXT"})
        answers = [policy_text(raw) for raw in dns_records(data, qname, 16) or []]
        regex = r"^v=spf1(?: |$)" if policy == "SPF" else r"^v=DMARC1\s*(?:;|$)"
        relevant = [v for v in answers if re.match(regex, v, re.I if policy == "SPF" else 0)]
        fields = {"record_type": policy, "domain": domain, "owner_name": qname,
                  "matching_records": len(relevant), "rcode": data["Status"]}
        reason = f"No {policy} policy at the queried name."
        outcome = Outcome.NOT_FOUND
        if len(relevant) == 1:
            outcome = Outcome.FOUND
            reason = f"Observed a {policy} policy declaration at the queried name."
            if policy == "DMARC":
                modes = re.findall(r"(?:^|;)\s*p=(none|quarantine|reject)\s*(?=;|$)", relevant[0])
                if len(modes) == 1:
                    fields["requested_disposition"] = modes[0]
                else:
                    outcome, reason = Outcome.POSSIBLE_MATCH, "DMARC declaration has no unambiguous p disposition."
        elif len(relevant) > 1:
            outcome, reason = Outcome.POSSIBLE_MATCH, f"Multiple {policy} declarations conflict at this name."
        ctx.outcome(outcome, reason, [ctx.retain(fields)])


async def github_owner(ctx, value):
    # Read the consenting token owner's verified addresses. Never submit the query email.
    headers = ctx.bearer()
    entries = await ctx.get("/user/emails", params={"per_page": 100}, headers=headers)
    if not isinstance(entries, list):
        raise Failure(Outcome.ERROR, "Unexpected owner email list.")
    matched = False
    for entry in entries:
        address = require(entry, "email")
        if entry.get("verified") is True and identify(address, kind="email").value == value:
            matched = True
            break
    if not matched:
        if len(entries) >= 100:
            raise Failure(Outcome.POSSIBLE_MATCH, "Bounded owner email list is incomplete; no confirmed match.")
        raise Failure(Outcome.NOT_FOUND, "No matching verified address on this authorized account.")
    proof_source = ctx.source
    proof_id = ctx.retain({"verified_email_match": True})
    ctx.outcome(Outcome.FOUND, "Verified email matched on the connected GitHub account.", [proof_id])
    data = await ctx.get("/user", headers=headers)
    name = require(data, "login")
    url = require(data, "html_url")
    match(url.rstrip("/"), "https://github.com/" + quote(name, safe=""))
    row = profile("github", name, require(data, "id", int), url)
    row["association"] = "Verified email on token owner's account — personal identity unverified"
    row["account_type"] = require(data, "type")
    row["association_source"] = proof_source
    row["evidence_ids"].append(proof_id)
    ctx.found(row)
    await github_social_links(ctx, row)


EMAIL_SOURCES = [
    Adapter("email-policy", "https://dns.google", "Domain-only SPF and exact-domain DMARC declarations", mail_policy,
            kind="email", explicit=True),
    Adapter("email-dns", "https://dns.google", "Domain-only public MX and NS records", email_dns,
            kind="email", explicit=True),
    Adapter("github-owner", "https://api.github.com", "Match verified email on the token owner's account",
            github_owner, kind="email", secret="TRACEX_GITHUB_OWNER_TOKEN", explicit=True),
]
