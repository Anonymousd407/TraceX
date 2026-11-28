"""Standalone, script-free case reports built from retained investigation evidence."""
import base64
import hashlib
from datetime import datetime, timezone
from functools import lru_cache
from html import escape
from importlib.resources import files
from pathlib import Path
import re
from urllib.parse import parse_qsl, unquote, urlencode, urlsplit, urlunsplit
from uuid import uuid4

from .models import safe_url
from .reports import linkedin_people_search, name_search_notes, write_private


EMAIL = re.compile(r"[\w.+-]+@[\w.-]+\.[a-zA-Z]{2,}")
PHONE = re.compile(r"(?<!\w)\+\d[\d ().-]{6,}\d")
QUERY_FIELDS = {
    "publish.x.com": {"url"}, "publish.twitter.com": {"url"}, "www.jamiiforums.com": {"page"}, "www.youtube.com": {"channel_id", "v", "url"},
    "www.wikidata.org": {"action", "ids", "props", "format", "formatversion", "oldid", "search", "language",
                         "languages", "limit", "type", "list", "euquery", "eunamespace", "eulimit", "euprop"},
    "api.stackexchange.com": {"site", "inname", "pagesize"}, "api.kick.com": {"slug"},
    "api.twitch.tv": {"login"}, "groups.roblox.com": {"groupIds"}, "api.steampowered.com": {"steamids"},
    "people.googleapis.com": {"personFields", "sources"},
    "dns.google": {"name", "type"},
    "public.api.bsky.app": {"actor", "limit", "filter", "q"}, "gitlab.com": {"username"},
    "www.googleapis.com": {"forHandle", "part", "id", "q", "type", "maxResults"}, "mastodon.social": {"acct"},
    "dev.to": {"url"}, "keybase.io": {"usernames", "fields"},
    "graph.instagram.com": {"fields"}, "api.x.com": {"user.fields", "query", "max_results"},
    "www.tiktok.com": {"url"}, "graph.threads.com": {"username"},
    "businessapi.snapchat.com": {"query","limit"}, "api.telegram.org": {"chat_id"},
    "graph.facebook.com": {"q","limit","fields"}, "api.linkedin.com": {"q","vanityName"},
    "oauth.reddit.com": {"q","limit"},
    "news.ycombinator.com": {"id"},
}


# Brand glyphs from the bundled Font Awesome Free subset. The platform label is always visible.
BRANDS = {
    "vk": ("VK", 0xf189), "twitch": ("Twitch", 0xf1e8), "tumblr": ("Tumblr", 0xf173),
    "flickr": ("Flickr", 0xf16e), "dailymotion": ("Dailymotion", 0xe052), "vimeo": ("Vimeo", 0xf40a),
    "soundcloud": ("SoundCloud", 0xf1be), "steam-community": ("Steam Community", 0xf1b6),
    "stack-overflow": ("Stack Overflow", 0xf16c),
    "facebook": ("Facebook", 0xf09a), "instagram": ("Instagram", 0xf16d), "x": ("X", 0xe61b),
    "tiktok": ("TikTok", 0xe07b), "telegram": ("Telegram", 0xf2c6), "linkedin": ("LinkedIn", 0xf08c),
    "youtube": ("YouTube", 0xf167), "snapchat": ("Snapchat", 0xf2ac), "pinterest": ("Pinterest", 0xf0d2),
    "reddit": ("Reddit", 0xf1a1), "threads": ("Threads", 0xe618), "bluesky": ("Bluesky", 0xe671),
    "mastodon": ("Mastodon", 0xf4f6), "github": ("GitHub", 0xf09b), "gitlab": ("GitLab", 0xf296),
    "bitbucket": ("Bitbucket", 0xf171), "dev-community": ("DEV Community", 0xf6cc),
    "hacker-news": ("Hacker News", 0xf1d4), "keybase": ("Keybase", 0xf4f5),
}


def platform_label(provider):
    if provider not in BRANDS:
        names = {"jamiiforums": "JamiiForums", "nairaland": "Nairaland", "kick": "Kick", "peertube": "PeerTube",
                 "roblox": "Roblox", "google-owner": "Google", "wikidata-org": "Wikidata"}
        return text(names.get(provider, provider))
    name, symbol = BRANDS[provider]
    return f'<span class="brand" aria-hidden="true">&#{symbol};</span> {name}'


@lru_cache(maxsize=1)
def report_styles():
    data = files("tracex").joinpath("data")
    font = base64.b64encode(data.joinpath("platform-brands.woff2").read_bytes()).decode("ascii")
    return ("@font-face{font-family:PlatformSymbols;src:url(data:font/woff2;base64," + font +
            ") format('woff2')} .brand{font:1.4em PlatformSymbols;vertical-align:middle} " +
            data.joinpath("report.css").read_text(encoding="utf-8"))


def text(value):
    if value is None or value == "":
        return "—"
    return escape(PHONE.sub("[phone]", EMAIL.sub("[email]", str(value))), quote=True)


def location(value):
    """Retain useful public lookup parameters. Drop credentials, fragments and contact paths."""
    base = safe_url(value)
    if not base or "\\" in value or EMAIL.search(unquote(base)) or PHONE.search(unquote(base)):
        return ""
    parsed = urlsplit(value)
    keys = QUERY_FIELDS.get(parsed.hostname, set())
    if parsed.hostname == "www.linkedin.com" and parsed.path == "/search/results/people/":
        keys = {"keywords"}
    query = [(key, val) for key, val in parse_qsl(parsed.query)
             if key in keys and len(val) < 260 and not EMAIL.search(val) and not PHONE.search(val)]
    return urlunsplit(("https", parsed.netloc, parsed.path, urlencode(query), ""))


def link(value, label=None):
    url = location(value)
    if not url:
        return text(label) if label else "—"
    return f'<a href="{escape(url, quote=True)}" rel="noreferrer noopener">{text(label or url)}</a>'


def source(value):
    return link(value) if str(value).startswith("https://") else text(value)


def operation_label(provider):
    platform = {"x-post":"x", "snapchat-owner":"snapchat", "threads-webfinger":"threads", "youtube-video-author":"youtube", "youtube-feed":"youtube", "facebook-pages":"facebook", "instagram-business":"instagram", "tiktok-public":"tiktok",
                "linkedin-org":"linkedin", "linkedin-search":"linkedin", "reddit-user":"reddit", "telegram-public":"telegram", "facebook-contact":"facebook", "mastodon-webfinger":"mastodon"}.get(provider, provider)
    label = platform_label(platform)
    return label if platform == provider else label + " · " + text(provider)


def account_group(row):
    if row.get("record_type") == "post_author":
        return "post_author"
    if row.get("record_type") == "name_candidate":
        return "candidate"
    if row.get("record_type") == "authorized_profile":
        return "authorized"
    if row.get("record_type") == "published_association":
        return "published"
    if row.get("record_type") == "case_declaration":
        return "supplied"
    if row.get("record_type") == "owner_connection" or row.get("association_source") or row.get("association", "").startswith("Owner-connected"):
        return "owner"
    return "public"


def finding_counts(report):
    counts = dict(public=0, owner=0, supplied=0, candidate=0)
    for row in report["profiles"]:
        group = account_group(row)
        counts[group] = counts.get(group, 0) + 1
    return counts


def empty(message):
    return '<p class="empty">' + text(message) + '</p>'


def table(headers, rows, missing):
    if not rows:
        return empty(missing)
    head = "".join(f'<th scope="col">{text(h)}</th>' for h in headers)
    body = "".join("<tr>" + "".join(f"<td>{cell}</td>" for cell in row) + "</tr>" for row in rows)
    return f'<div class="scroll"><table><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table></div>'


def badge(value):
    tone = {"FOUND": "good", "complete": "good", "POSSIBLE_MATCH": "warn", "partial": "warn",
            "RATE_LIMITED": "warn", "AUTHENTICATION_REQUIRED": "warn",
            "PROVIDER_UNAVAILABLE": "fail", "TIMEOUT": "fail", "ERROR": "fail", "unavailable": "fail"}.get(value, "")
    return f'<span class="badge {tone}">{text(value)}</span>'


def fields(pairs):
    return '<dl>' + "".join(f'<dt>{text(k)}</dt><dd>{v}</dd>' for k, v in pairs) + '</dl>'


def account_cards(report, logos):
    entries = []
    evidence = {item["id"]: item for item in report["evidence"]}
    labels = {"post_author":"Publisher-attributed post author", "authorized": "Authorized provider profile", "published": "Wikidata social identifier declaration", "supplied": "Supplied association", "owner": "Owner-connected account", "public": "Observed public profile",
              "candidate": "Display-name candidate"}
    for row in sorted(report["profiles"], key=lambda x: (x["provider"], x["handle"])):
        refs = [evidence[eid] for eid in row["evidence_ids"] if eid in evidence]
        group = account_group(row)
        pairs = [("Account type", text(row.get("account_type") or labels[group])),
                 ("Profile URL", link(row.get("url"))),
                 ("Created", text(row.get("created_at"))), ("Association assessment", text(row["association"]))]
        outcomes = dict.fromkeys(op["outcome"] for op in report["operations"]
                                 if set(row["evidence_ids"]).intersection(op["evidence_ids"]))
        pairs.extend([("Username", text(row.get("handle"))), ("Display name", text(row.get("display_name"))),
                      ("Provider outcome", " ".join(badge(o) for o in outcomes) or "—")])
        if group == "authorized":
            pairs.insert(2, ("Authorized account ID", text(row.get("account_id"))))
        if group in {"public", "candidate"}:
            pairs.insert(2, ("Public account ID", text(row.get("account_id"))))
        if row.get("index_title"):
            pairs.append(("Indexed result title", text(row["index_title"])))
        if row.get("wikidata_item"):
            pairs.append(("Wikidata person item", text(row["wikidata_item"])))
        if row.get("post_url"):
            pairs.append(("Attributed post", link(row["post_url"])))
        if row.get("publication_title"):
            pairs.append(("Publication title", text(row["publication_title"])))
        if row.get("feed_url"):
            pairs.append(("Publisher feed", source(row["feed_url"])))
        if row.get("subject"):
            pairs.append(("Federated address", text(row["subject"])))
        if row.get("declaration_source"):
            pairs.append(("Declaration source", source(row["declaration_source"])))
        for e in refs:
            if e["provider"] in {"wikidata-org", "wikidata-social"} and e["fields"].get("revision_url"):
                pairs.append(("Statement revision", source(e["fields"]["revision_url"])))
                if e["fields"].get("organization_label"):
                    pairs.append(("Wikidata organization", text(e["fields"]["organization_label"] + " (" + e["fields"]["item"] + ")")))
                if e["fields"].get("contact_statements"):
                    pairs.append(("Contact statement references", text(", ".join(e["fields"].get("contact_statements", [])))))
                if e["fields"].get("social_statement"):
                    pairs.append(("Social statement reference", text(e["fields"]["social_statement"])))
        if row.get("channel_preview"):
            pairs.append(("Published channel preview", link(row["channel_preview"])))
        if row.get("association_source"):
            pairs.append(("Association source", source(row["association_source"])))
        if row.get("verification_status"):
            pairs.append(("Platform verification", text(row["verification_status"])))
        if row.get("actor_uri"):
            pairs.append(("ActivityPub actor", link(row["actor_uri"])))
        for counter, count in row.get("public_counts", {}).items():
            pairs.append((counter, text(count)))
        cited = "<br>".join(source(e["source"]) + " · " + text(e["collected_at"]) for e in refs)
        pairs.append(("Evidence sources", cited or "—"))
        image_url = location(row.get("image_url"))
        image = ""
        if image_url:
            pairs.append(("Profile image source", link(image_url)))
            if image_url in logos:
                mime, payload, when = logos[image_url]
                embedded = base64.b64encode(payload).decode("ascii")
                image = f'<img width="64" height="64" alt="Profile image" src="data:{mime};base64,{embedded}">'
                pairs.append(("Image collected", text(when)))
                pairs.append(("Image SHA-256", text(hashlib.sha256(payload).hexdigest())))
            else:
                pairs.append(("Image preview", "Only the source URL was retained."))
        links = [link(url) for url in row.get("links", []) if location(url)]
        activity = [link(post["uri"], post.get("title") or post["uri"]) + " · " + text(post.get("published_at"))
                    if str(post.get("uri", "")).startswith("https://") else text(post.get("uri"))
                    for post in row.get("activity", [])]
        extra = ""
        if activity:
            extra = "<h4>Public activity references</h4>" + "<br>".join(activity)
        entries.append(f'<article>{image}<div class="eyebrow">{platform_label(row["provider"])} · {labels[group]}</div>'
                       f'<h3>{text(row.get("display_name") or row["handle"] or labels[group])}</h3><p>{text(row.get("description") or "No description returned.")}</p>'
                       + fields(pairs) + '<h4>Declared websites and social links</h4>'
                       + ("<br>".join(links) if links else empty("No public links returned.")) + extra + '</article>')
    return "".join(entries) or empty("No public profiles or account associations were returned for this identifier.")


def render(report, logos=None):
    ident, cov = report["identifier"], report["coverage"]
    counts = finding_counts(report)
    start, finish = report["started_at"], report["finished_at"]
    elapsed = (datetime.fromisoformat(finish) - datetime.fromisoformat(start)).total_seconds()
    ops = [[operation_label(op["provider"]), badge(op["outcome"]), text(op["reason"]), source(op["source"]) if op["source"] else ("Local preflight" if op.get("skipped") else "—"),
            text(op["collected_at"])] for op in report["operations"]]
    by_provider = {}
    for op in report["operations"]:
        if op["provider"] != "case-record":
            outcomes = by_provider.setdefault(op["provider"], [])
            if op["outcome"] not in outcomes:
                outcomes.append(op["outcome"])
    queried = report.get("queried_providers")
    provider_rows = [[operation_label(pid), ("Unrecorded" if queried is None else ("Yes" if pid in queried else "No")),
                      " ".join(badge(outcome) for outcome in outcomes)]
                     for pid, outcomes in sorted(by_provider.items())]
    details = ident.get("details", {})
    metadata = [(k.replace("_", " ").capitalize(), text(", ".join(v) if isinstance(v, list) else v))
                for k, v in details.items() if v is not None]
    dns = []
    for e in report["evidence"]:
        if e["provider"] == "email-dns":
            data = e["fields"]
            for record in data.get("records", []):
                dns.append([text(data["domain"]), text(data["record_type"]), text(record.get("priority")), text(record["host"])])
        elif e["provider"] == "email-policy":
            data = e["fields"]
            dns.append([text(data["owner_name"]), text(data["record_type"]), "—", text(
                f'{data["matching_records"]} policy declaration(s) ' + data.get("requested_disposition", ""))])
    errors = [[operation_label(e["provider"]), source(e["source"]), text(e["outcome"]), text(e["reason"]),
               text(e["seconds"]), text(e["collected_at"])] for e in report.get("request_errors", [])]
    retries = ('<details><summary>Request diagnostics</summary>' +
               table(["Provider", "Source", "Outcome", "Reason", "Seconds", "Collected"], errors, "") +
               "</details>") if errors else ""
    ledger = []
    for e in report["evidence"]:
        ledger.append([text(e["provider"]), text(e.get("version")), text(e.get("acquisition_method")), source(e["source"]), text(e["collected_at"]),
                       '<code>' + text(e["id"]) + '<br>' + text(e["digest"]) + '</code>'])
    metrics = [("Sources selected", cov["selected"]), ("Sources queried", cov["queried"]),
               ("Sources completed", cov["completed"]), ("Public profiles", counts["public"]),
               ("Display-name candidates", counts["candidate"]), ("Owner-connected", counts["owner"]), ("Supplied associations", counts["supplied"])]
    if counts.get("post_author"):
        metrics.append(("Publisher-attributed authors", counts["post_author"]))
    if counts.get("authorized"):
        metrics.append(("Authorized provider profiles", counts["authorized"]))
    if counts.get("published"):
        metrics.append(("Wikidata social identifier declarations", counts["published"]))
    counters = (("Eligible providers", "eligible"), ("Skipped before remote query", "skipped"),
                ("Successful providers with evidence", "successful"))
    metrics.extend((label, cov[key]) for label, key in counters if key in cov)
    correlations = [[text(c["source_platform"]), text(c["source_handle"]), link(c["target_url"]), text(c["assessment"]),
                     text(", ".join(c["evidence_ids"]))] for c in report.get("correlations", [])]
    incompatible = report.get("incompatible_providers", [])
    gaps = ("<details><summary>Unsupported for this input type (" + str(len(incompatible)) + ")</summary><p>"
            + text(", ".join(incompatible)) + "</p></details>") if incompatible else ""
    coverage_note = ("Eligible counts selected providers that accept the input type. Queried counts distinct providers "
                     "with a request attempt. Skipped providers made no request. Successful counts providers with a "
                     "positive or candidate finding linked to evidence. A provider may also report a partial failure."
                     if "eligible" in cov else "")
    cards = "".join(f'<div><strong>{text(n)}</strong><span>{text(label)}</span></div>' for label, n in metrics)
    published_links = {url for row in report["profiles"] for item in row.get("links", []) if (url := location(item))}
    scope = report.get("collection_note", "")
    if ident["kind"] == "email" and report.get("queried_providers") == ["email-dns"]:
        scope += " Only domain DNS was queried. MX and NS records establish domain infrastructure."
    css = report_styles()
    duration_label = "Recorded evidence window" if report.get("collection_note") else "Investigation duration"
    cover = fields([("Case", text(report["case_ref"])), ("Identifier", text(ident["masked"])),
                    ("Input type", text(ident["kind"])), ("First timestamp (UTC)", text(start)),
                    ("Finished (UTC)", text(finish)), (duration_label, f"{elapsed:.3f} seconds")])
    notes = "".join("<p>" + text(note) + "</p>" for note in name_search_notes(report))
    if manual_url := linkedin_people_search(report):
        notes += "<p>" + link(manual_url, "Open LinkedIn People Search (manual)") + "</p>"
    # All dynamic text and URLs pass through text(), source() or link(). Sections are native HTML.
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1"><meta name="referrer" content="no-referrer">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; img-src data:; font-src data:; base-uri 'none'; form-action 'none'">
<title>TraceX investigation · {text(report["case_ref"])}</title><style>{css}</style></head><body>
<header><div><b>AIDERS TECH</b><span> / TraceX</span></div><span>Investigation report · v{text(report["tool_version"])}</span></header>
<main><section class="cover"><div class="eyebrow">{text(ident["kind"])} investigation</div><h1>{text(ident["masked"])}</h1>
{cover}</section><section><h2>Executive summary {badge(report["state"])}</h2>{notes}<div class="metrics">{cards}</div>
<p>{len(report["operations"])} operation records, {len(ledger)} evidence extracts and {len(published_links)} distinct published links. {text(scope) if scope else ""}</p></section>
<section><h2>Profiles and account associations</h2><div class="accounts">{account_cards(report, logos or {})}</div></section>
<section><h2>Identifier intelligence</h2>{fields(metadata) if metadata else empty("No additional identifier metadata was returned.")}
{('<h3>DNS records</h3>' + table(["Domain","Type","Priority","Host or policy"],dns,"No DNS records returned.")) if ident["kind"] == "email" else ""}</section>
<section><h2>Evidence correlation and limitations</h2><p>{counts["supplied"]} supplied association(s) and {counts["owner"]} owner-connected account(s).
Each profile lists its supporting sources and association assessment.</p>{table(["Declaring platform","Handle","Independently observed profile","Assessment","Evidence IDs"],correlations,"No independently corroborated profile links recorded.")}<ul>{''.join('<li>'+text(note)+'</li>' for note in report["limitations"])}</ul></section>
<section><h2>Provider coverage</h2><p>{cov["queried"]} of {cov["selected"]} selected sources queried <meter min="0" max="{max(1, int(cov["selected"]))}" value="{int(cov["queried"])}"></meter></p><p>{coverage_note}</p>{table(["Provider","Remote query attempted","Observed outcomes"],provider_rows,"No remote providers were selected.")}{gaps}</section>
<details open><summary>Provider and local operation outcomes ({len(ops)}) · Investigation timeline</summary>
{table(["Provider","Outcome","Finding","Source","Retrieved (UTC)"],ops,"No operations recorded.")}</details>
{retries}<details><summary>Technical evidence ledger ({len(ledger)})</summary>
{table(["Source","Version","Acquisition","Evidence URL or reference","Retrieved (UTC)","Evidence ID / SHA-256"],ledger,"No evidence returned.")}</details>
</main><footer>TraceX · AidersTech technical assessment · {text(report["case_ref"])}</footer></body></html>"""


def save_html(report, directory, logos=None):
    directory = Path(directory)
    directory.mkdir(exist_ok=True, parents=True, mode=0o700)
    timestamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    path = directory / f"tracex-{timestamp}-{uuid4().hex[:12]}.html"
    write_private(path, render(report, logos).encode("utf-8"))
    return path
