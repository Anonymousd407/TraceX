"""Compare an input locally with a scoped owner profile or a supplied organization record."""
import re
from datetime import datetime, timezone
from urllib.parse import quote, unquote, urlsplit

from .base import Adapter, require
from .linkedin_search import member_slug
from .social import facebook_page
from ..identifiers import identify
from ..models import Outcome, merge_profile
from ..transport import Failure


def matches_contact(raw, kind, target):
    if not isinstance(raw, str):
        return False
    try:
        return identify(raw, kind=kind).value == target
    except ValueError:
        return False


async def google_owner(ctx, value):
    kind = ctx.report["identifier"]["kind"]
    field = "emailAddresses" if kind == "email" else "phoneNumbers"
    data = await ctx.get("/v1/people/me", params={"personFields": field, "sources": "READ_SOURCE_TYPE_PROFILE"},
                         headers=ctx.bearer())
    if not re.fullmatch(r"people/[A-Za-z0-9_-]+", require(data, "resourceName")):
        raise Failure(Outcome.ERROR, "Unexpected Google People resource.")
    if field not in data:
        raise Failure(Outcome.POSSIBLE_MATCH, "The connected profile did not disclose the requested field.", 200)
    rows = require(data, field, list)
    matches = [entry for entry in rows if isinstance(entry, dict) and matches_contact(
        entry.get("canonicalForm") or entry.get("value"), kind, value)]
    if not matches:
        raise Failure(Outcome.NOT_FOUND, "No exact match in the returned owner profile fields.", 200)
    verified = any((entry.get("metadata") or {}).get("verified") is True for entry in matches)
    assessment = f"Exact {kind} on the consenting Google profile. " + (
        "Google marks the field verified." if verified else "Field verification was not established.")
    row = dict(provider="google-owner", handle="", account_id=None, url="", description="", links=[],
               created_at=None, activity=[], record_type="owner_connection", account_type="Connected Google account",
               association=assessment, association_source=ctx.source, evidence_ids=[], contact_kind=kind,
               provider_verified_field=verified)
    ctx.found(row)


async def facebook_contact(ctx, value):
    kind = ctx.report["identifier"]["kind"]
    field = "emails" if kind == "email" else "phone"
    data = await ctx.get("/v27.0/me", params={"fields": "id,name,username,category,link,about,website," + field},
                         headers=ctx.bearer())
    row = facebook_page(data, require(data, "username"))
    contact = data.get(field)
    if not contact:
        raise Failure(Outcome.POSSIBLE_MATCH, "The authorized Page did not return this contact field.", 200)
    entries = require(data, field, list) if kind == "email" else [require(data, field)]
    if not any(matches_contact(entry, kind, value) for entry in entries):
        raise Failure(Outcome.NOT_FOUND, "No exact normalized contact match on the connected Facebook Page.", 200)
    row.update(association=f"The connected Facebook Page declares this {kind}. Contact control unverified.",
               association_source=ctx.source, contact_kind=kind)
    ctx.found(row)


# Direct organization classes with supported temporal scope only. This deliberately excludes individuals
# and unrecognized subclasses. Wikidata statements remain third-party declarations.
ORG_CLASSES = {"Q43229", "Q4830453", "Q783794", "Q163740", "Q484652", "Q327333", "Q3918", "Q31855", "Q33506", "Q17431399"}
SOCIAL_PROPERTIES = {"P2002": "x", "P2003": "instagram", "P2013": "facebook", "P2397": "youtube",
                     "P7085": "tiktok", "P3789": "telegram", "P4264": "linkedin",
                     "P11892": "threads", "P2984": "snapchat", "P3836": "pinterest",
                     "P3943": "tumblr", "P4265": "reddit", "P12361": "bluesky"}


def current_scope(qualifiers):
    if set(qualifiers) - {"P813", "P580"}:
        return False
    today = datetime.now(timezone.utc).date()
    for snak in qualifiers.get("P580", []):
        date = snak.get("datavalue", {}).get("value", {})
        stamp = date.get("time", "")
        if (date.get("precision") != 11 or not re.fullmatch(r"\+[0-9]{4}-[0-9]{2}-[0-9]{2}T00:00:00Z", stamp)
                or date.get("calendarmodel", "").split("/")[-1] != "Q1985727"):
            return False
        if datetime.strptime(stamp[1:11], "%Y-%m-%d").date() > today:
            return False
    return True


def statements(claims, prop):
    rows = claims.get(prop, [])
    if not isinstance(rows, list):
        raise Failure(Outcome.ERROR, "Unexpected Wikidata statement list.")
    preferred = [s for s in rows if s.get("rank") == "preferred"]
    for statement in preferred or rows:
        if statement.get("rank") not in {"normal", "preferred"} or not current_scope(statement.get("qualifiers", {})):
            continue
        snak = statement.get("mainsnak", {})
        if snak.get("property") == prop and snak.get("snaktype") == "value":
            yield statement.get("id"), snak.get("datavalue", {}).get("value")


def organization_class(claims):
    classes = {v.get("id") for _, v in statements(claims, "P31") if isinstance(v, dict)}
    human = any(s.get("rank") != "deprecated" and s.get("mainsnak", {}).get("datavalue", {}).get("value", {}).get("id") == "Q5"
                for s in claims.get("P31", []))
    return not human and bool(classes.intersection(ORG_CLASSES))


def social_statements(qid, claims):
    for prop, platform in SOCIAL_PROPERTIES.items():
        for sid, identifier in statements(claims, prop):
            if (isinstance(sid, str) and re.fullmatch(re.escape(qid) + r"\$[A-Za-z0-9_-]{1,80}", sid) and isinstance(identifier, str)
                    and re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9_.-]{0,99}", identifier)):
                yield prop, platform, sid, identifier


async def wikidata(ctx, value):
    qid = ctx.organization
    domain = None
    if qid:
        qids = [qid]
    else:
        domain = ctx.report["identifier"]["details"]["ascii_domain"]
        hosts = [domain] if domain.startswith("www.") else [domain, "www." + domain]
        qids = []
        for host in hosts:
            result = await ctx.get("/w/api.php", params={"action": "query", "list": "exturlusage", "euquery": host,
                                   "eunamespace": 0, "eulimit": 10, "euprop": "title", "format": "json", "formatversion": 2})
            for item in require(require(result, "query", dict), "exturlusage", list)[:10]:
                title = require(item, "title")
                if item.get("ns") == 0 and re.fullmatch(r"Q[1-9][0-9]{0,12}", title) and title not in qids:
                    qids.append(title)
        if not qids:
            raise Failure(Outcome.NOT_FOUND, "No organization candidate in the bounded Wikidata domain-link index results.", 200)
    data = await ctx.get("/w/api.php", params={"action": "wbgetentities", "ids": "|".join(qids), "props": "info|claims",
                                               "format": "json", "formatversion": "2"})
    entities = require(data, "entities", dict)
    matched = False
    for item_id in qids:
        entity = require(entities, item_id, dict)
        website_proofs = []
        if domain:
            claims = require(entity, "claims", dict) if "missing" not in entity else {}
            for sid, url in statements(claims, "P856"):
                if not isinstance(sid, str) or not sid.startswith(item_id + "$") or not isinstance(url, str):
                    continue
                page = urlsplit(url)
                if page.scheme in {"https", "http"} and page.hostname in hosts and not page.username and not page.password:
                    website_proofs.append(sid)
            if not organization_class(claims) or not website_proofs:
                continue
        if contact_statements(ctx, value, item_id, entity, domain, website_proofs):
            matched = True
    if not matched:
        reason = ("No exact published contact on the domain-matched organizations in the bounded index results."
                  if domain else "No eligible contact statement matches on this organization item.")
        raise Failure(Outcome.NOT_FOUND, reason, 200)


def contact_statements(ctx, value, qid, entity, domain, website_proofs):
    if "missing" in entity:
        raise Failure(Outcome.NOT_FOUND, "Wikidata reports that this item is missing.", 200)
    if entity.get("id") != qid or entity.get("type") != "item":
        raise Failure(Outcome.ERROR, "Returned Wikidata item differs from the supplied QID.")
    revision = require(entity, "lastrevid", int)
    claims = require(entity, "claims", dict)
    if not organization_class(claims):
        raise Failure(Outcome.UNSUPPORTED_IDENTIFIER, "Item lacks a supported direct organization class.", 200)
    kind = ctx.report["identifier"]["kind"]
    prop = "P968" if kind == "email" else "P1329"
    proofs = []
    for sid, contact in statements(claims, prop):
        if kind == "email" and isinstance(contact, str) and contact.startswith("mailto:"):
            contact = unquote(contact[7:])
        if matches_contact(contact, kind, value) and isinstance(sid, str) and sid.startswith(qid + "$"):
            proofs.append(sid)
    if not proofs:
        return False
    shared = dict(item=qid, revision=revision, contact_kind=kind, contact_property=prop,
                  contact_statements=proofs, revision_url="https://www.wikidata.org/w/index.php?oldid=" + str(revision))
    if domain:
        shared["official_website_domain"] = domain
        shared["official_website_statements"] = website_proofs
    eid = ctx.retain(shared)
    ctx.outcome(Outcome.FOUND, "Supplied contact matches an organization statement at this revision.", [eid])
    for social_prop, platform, sid, name in social_statements(qid, claims):
        fields = {**shared, "social_property": social_prop, "social_statement": sid,
                  "platform": platform, "published_identifier": name}
        ref = ctx.retain(fields)
        merge_profile(ctx.report["profiles"], dict(provider=platform, handle=name, organization_id=qid, account_id=None, url="",
                      description="", links=[], created_at=None, activity=[], record_type="published_association",
                      association="Same Wikidata organization item declares the contact and social identifier. Platform account unchecked.",
                      declaration_source=ctx.source, evidence_ids=[eid, ref]))
        ctx.outcome(Outcome.POSSIBLE_MATCH, "Organization item also declares this platform identifier.", [ref])
    return True


async def wikidata_social(ctx, value):
    """Recheck exact labels and published aliases on a revision of each candidate item."""
    options = {"format": "json", "formatversion": "2"}
    result = await ctx.get("/w/api.php", params={**options, "action": "wbsearchentities", "search": value,
                                               "language": "en", "type": "item", "limit": 5})
    qids = []
    languages = {"en", "mul"}
    candidates = require(result, "search", list)[:5]
    for candidate in candidates:
        qid = require(candidate, "id")
        if not re.fullmatch(r"Q[1-9][0-9]*", qid):
            raise Failure(Outcome.ERROR, "Unexpected Wikidata search result ID.")
        matched = candidate.get("match") or {}
        names = [require(candidate, "label"), matched.get("text"), *(candidate.get("aliases") or [])]
        if any(isinstance(name, str) and name.casefold() == value.casefold() for name in names) and qid not in qids:
            qids.append(qid)
            lang = matched.get("language")
            if isinstance(lang, str) and re.fullmatch(r"[a-z]{2,8}(?:-[a-z0-9]{1,8})*", lang):
                languages.add(lang)
    if not qids:
        raise Failure(Outcome.NOT_FOUND, f"No exact label or alias among {len(candidates)} Wikidata results inspected (English index, limit 5).", 200)
    data = await ctx.get("/w/api.php", params={**options, "action": "wbgetentities", "ids": "|".join(qids),
                                             "props": "info|labels|aliases|claims", "languages": "|".join(sorted(languages))})
    entities = require(data, "entities", dict)
    published = False
    for qid in qids:
        entity = require(entities, qid, dict)
        if "missing" in entity:
            continue
        if entity.get("id") != qid or entity.get("type") != "item":
            raise Failure(Outcome.ERROR, "Returned entity differs from the requested Wikidata item.")
        labels = require(entity, "labels", dict)
        aliases = entity.get("aliases", {})
        names = [term for lang in sorted(languages) for term in [labels.get(lang, {}), *aliases.get(lang, [])]
                 if term.get("language") == lang and term.get("value", "").casefold() == value.casefold()]
        claims = require(entity, "claims", dict)
        human = any(isinstance(v, dict) and v.get("id") == "Q5" for _, v in statements(claims, "P31"))
        if not names or not (human or organization_class(claims)):
            continue
        label = names[0]
        revision = require(entity, "lastrevid", int)
        if human:
            for sid, slug in statements(claims, "P6634"):
                if not member_slug(slug) or not isinstance(sid, str) or not re.fullmatch(qid + r"\$[A-Za-z0-9_-]{1,80}", sid):
                    continue
                revision_url = f"https://www.wikidata.org/w/index.php?oldid={revision}"
                ref = ctx.retain(dict(item=qid, matched_label=label["value"], revision=revision, revision_url=revision_url,
                                      social_property="P6634", social_statement=sid, platform="linkedin", published_identifier=slug))
                merge_profile(ctx.report["profiles"], dict(provider="linkedin", handle=slug, account_id=None,
                              display_name=label["value"], url="https://www.linkedin.com/in/" + quote(slug, safe=""),
                              description="", links=[], activity=[], created_at=None, record_type="published_association",
                              wikidata_item=qid, declaration_source=revision_url, evidence_ids=[ref],
                              association="Wikidata explicitly declares this LinkedIn identifier on a same-name person item. The member page was not checked."))
                ctx.outcome(Outcome.POSSIBLE_MATCH, "Same-name Wikidata person item explicitly declares a LinkedIn member identifier.", [ref])
                published = True
            continue
        for prop, platform, sid, name in social_statements(qid, claims):
            facts = dict(item=qid, organization_label=label["value"], social_property=prop, social_statement=sid,
                         platform=platform, published_identifier=name, revision=revision,
                         revision_url=f"https://www.wikidata.org/w/index.php?oldid={revision}")
            ref = ctx.retain(facts)
            merge_profile(ctx.report["profiles"], dict(provider=platform, handle=name, organization_id=qid,
                          organization_label=label["value"], account_id=None, url="", description="", links=[],
                          created_at=None, activity=[], record_type="published_association", evidence_ids=[ref],
                          association="Wikidata attributes this identifier to a same-name organization. Platform ownership unverified.",
                          declaration_source=facts["revision_url"]))
            ctx.outcome(Outcome.POSSIBLE_MATCH, "Exact organization label or alias with a published social identifier.", [ref])
            published = True
    if not published:
        raise Failure(Outcome.NOT_FOUND, "No eligible organization social declaration or LinkedIn personal identifier on the matching items.", 200)


CONTACTS = [
    Adapter("wikidata-social", "https://www.wikidata.org", "Declared organization social identifiers or a named person's published LinkedIn identifier",
            wikidata_social, kind="name", explicit=True),
    Adapter("facebook-contact", "https://graph.facebook.com", "Compare a contact field on the consenting Facebook Page",
            facebook_contact, kind="email", other_kinds=("phone",), platform="facebook", secret="TRACEX_FACEBOOK_PAGE_TOKEN", explicit=True),
    Adapter("google-owner", "https://people.googleapis.com", "Exact email or phone on the consenting Google profile",
            google_owner, kind="email", other_kinds=("phone",), secret="TRACEX_GOOGLE_OWNER_TOKEN", explicit=True),
    Adapter("wikidata-org", "https://www.wikidata.org", "Compare published contacts on a supplied organization or a bounded email-domain search",
            wikidata, kind="email", other_kinds=("phone",), explicit=True),
]
