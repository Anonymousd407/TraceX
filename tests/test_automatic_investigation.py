"""Automatic planning, cross-source attribution and conservative provider outcomes."""
import asyncio
import json

import httpx
import pytest

from tracex import cli
from tracex.engine import Engine
from tracex.models import Search
from tracex.registry import ADAPTERS
from tracex.transport import Transport
from test_expanded_providers import run, statement


@pytest.fixture
def unconfigured(monkeypatch, tmp_path):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
    for a in ADAPTERS.values():
        for key in (a.secret, *a.required_settings):
            if key:
                monkeypatch.delenv(key, raising=False)


@pytest.mark.parametrize(("value", "kind", "eligible", "ready"), [
    ("wikimedia", "username", 48, {"telegram-public", "mastodon-webfinger", "github", "gitlab"}),
    ("Wikimedia Deutschland", "name", 11, {"bluesky", "jamiiforums", "wikidata-social", "stack-overflow"}),
    ("contact@example.org", "email", 8, {"email-dns", "email-policy", "wikidata-org"}),
    ("+12025550142", "phone", 3, set()),
])
def test_default_plan(value, kind, eligible, ready, unconfigured):
    ident, report = Engine(None).plan(Search(identifier=value, case_ref="plan", authorized=True))
    assert ident.kind == kind
    assert set(report["pending"]) | set(report["preflight_skips"]) == {a.id for a in ADAPTERS.values() if kind in a.kinds}
    assert report["coverage"]["eligible"] == eligible
    assert set(report["pending"]).issuperset(ready)
    if kind != "username":
        assert set(report["pending"]) == ready
    if kind == "email":
        assert "hash" in report["preflight_skips"]["gravatar"]["reason"]


def test_connected_owner_auto_selected_without_enabling_hash_disclosure(unconfigured, monkeypatch):
    monkeypatch.setenv("TRACEX_GOOGLE_OWNER_TOKEN", "test-owner-token")
    monkeypatch.setenv("TRACEX_GRAVATAR_TOKEN", "test-gravatar-token")
    for value in ("contact@example.org", "+12025550142"):
        _, report = Engine(None).plan(Search(identifier=value, case_ref="owner", authorized=True))
        assert "google-owner" in report["pending"] and "gravatar" not in report["pending"]


def organization(website="https://www.example.org", mailbox="mailto:contact@example.org", kind="Q43229"):
    claims = {k: [statement(k, v)] for k, v in [
        ("P31", {"id": kind}), ("P856", website), ("P968", mailbox), ("P2002", "example_lab")]}
    return {"id": "Q42", "type": "item", "lastrevid": 71, "claims": claims}


def domain_reply(request, entity):
    if request.url.params["action"] == "query":
        return {"query": {"exturlusage": [{"ns": 0, "title": "Q42"}]}}
    assert request.url.params["ids"] == "Q42"
    return {"entities": {"Q42": entity}}


def test_one_email_command_collects_dns_policy_and_org_evidence(unconfigured, monkeypatch, tmp_path, capsys):
    requests = []
    def respond(request):
        requests.append(str(request.url))
        params = request.url.params
        if request.url.host == "www.wikidata.org":
            data = domain_reply(request, organization())
        else:
            assert request.url.host == "dns.google"
            rr = {"MX": 15, "NS": 2, "TXT": 16}[params["type"]]
            value = {15: "1 mx.example.org.", 2: "ns.example.org.", 16: "v=spf1 -all"}[rr]
            if params["name"].startswith("_dmarc."):
                value = "v=DMARC1; p=reject"
            data = {"Status": 0, "Question": [{"name": params["name"], "type": rr}],
                    "Answer": [{"name": params["name"], "type": rr, "data": value}]}
        return httpx.Response(200, json=data)
    monkeypatch.setattr(cli, "http_client", lambda: httpx.AsyncClient(transport=httpx.MockTransport(respond)))
    assert cli.main(["--email", "contact@example.org", "--reports-dir", str(tmp_path), "--json"], standalone=True) == 0
    report = json.loads(capsys.readouterr().out)
    assert report["coverage"] == {"selected": 8, "eligible": 8, "queried": 3, "completed": 8, "successful": 3, "skipped": 5}
    assert len(requests) == 7 and "contact@" not in str(requests)
    assert [p["record_type"] for p in report["profiles"]] == ["published_association"]
    assert len(list(tmp_path.glob("*.html"))) == 1
    html = next(tmp_path.glob("*.html")).read_text()
    for word in ("example_lab", "DMARC", "MX", "Q42", "AUTHENTICATION_REQUIRED", "Successful providers with evidence"):
        assert word in html
    assert "contact@example.org" not in html + json.dumps(report)
    assert report["queried_providers"] == ["email-dns", "email-policy", "wikidata-org"]


@pytest.mark.parametrize("params", [{"kind": "Q5"}, {"website": "https://example.org.other.invalid"},
                                    {"mailbox": "mailto:other@example.org"}])
def test_domain_alone_never_attributes_a_social_identifier(params):
    _, report, _ = run("wikidata-org", "contact@example.org", lambda r: domain_reply(r, organization(**params)), "email")
    assert not report["profiles"] and report["operations"][-1]["outcome"] == "NOT_FOUND"


@pytest.mark.parametrize(("pid", "status", "message"), [
    ("tiktok-public", 400, "embeddability"), ("bluesky", 400, "XRPC"),
    ("threads-webfinger", 404, "federation binding"), ("nairaland", 404, "absence signal"),
])
def test_ambiguous_http_results(pid, status, message):
    _, rep, _ = run(pid, "exampleorg", httpx.Response(status, text="Upstream error"))
    op = rep["operations"][-1]
    assert op["http_status"] == status and op["outcome"] in {"ERROR", "PROVIDER_UNAVAILABLE"}
    assert message in op["reason"] and rep["coverage"]["successful"] == 0 and not rep["profiles"]


def test_name_alias_requires_independent_revision_match():
    def upstream(r):
        if r.url.params["action"] == "wbsearchentities":
            return {"search": [{"id": "Q42", "label": "Example Germany",
                                "match": {"type": "alias", "language": "de", "text": "Example Deutschland"}}]}
        assert "de" in r.url.params["languages"].split("|")
        entity = organization()
        entity.update(labels={"en": {"language": "en", "value": "Example Germany"}},
                      aliases={"de": [{"language": "de", "value": "Example Deutschland"}]})
        return {"entities": {"Q42": entity}}
    _, report, _ = run("wikidata-social", "Example Deutschland", upstream, "name")
    assert len(report["profiles"]) == 1 and report["profiles"][0]["record_type"] == "published_association"


def test_cross_platform_link_needs_an_observed_target_and_independent_sources():
    async def investigate(link):
        def upstream(r):
            if r.url.host == "gitlab.com":
                return httpx.Response(200, json=[{"username": "review", "id": 12, "web_url": "https://gitlab.com/review"}])
            if r.url.path.endswith("/social_accounts"):
                return httpx.Response(200, json=[{"url": link}, {"url": link}])
            return httpx.Response(200, json={"login": "review", "type": "Organization", "id": 10,
                                             "html_url": "https://github.com/review"})
        async with httpx.AsyncClient(transport=httpx.MockTransport(upstream)) as client:
            engine = Engine(Transport(client, spacing=0))
            req = Search(identifier="review", providers=["github", "gitlab"], case_ref="links", authorized=True)
            return await engine.execute(req, *engine.plan(req))
    match = asyncio.run(investigate("https://gitlab.com/review"))
    assert len(match["correlations"]) == 1 and len(match["profiles"]) == 2
    ids = match["correlations"][0]["evidence_ids"]
    assert {e["provider"] for e in match["evidence"] if e["id"] in ids} == {"github", "gitlab"}
    assert "unverified" in match["correlations"][0]["assessment"]
    assert asyncio.run(investigate("https://gitlab.com/unobserved"))["correlations"] == []


@pytest.mark.parametrize(("body", "expected"), [
    ({"error": "InvalidRequest", "message": "Profile not found"}, "NOT_FOUND"),
    ({"error": "InvalidRequest", "message": "Bad parameter"}, "ERROR"),
    ({"error": "AccountTakedown", "message": "Profile not found"}, "PROVIDER_UNAVAILABLE"),
    ({"error": "AccountDeactivated"}, "PROVIDER_UNAVAILABLE"),
])
def test_bluesky_scoped_error_semantics(body, expected):
    _, report, _ = run("bluesky", "exampleorg", httpx.Response(400, json=body))
    assert report["operations"][-1]["outcome"] == expected
    assert report["coverage"]["queried"] == 1 and not report["profiles"]


def test_deduplication_preserves_distinct_case_sources():
    declaration = dict(identifier="+12025550142", platform="x", handle="example", reference="one")
    req = Search(identifier=declaration["identifier"], case_ref="dedup", authorized=True, providers=[],
                 associations=[declaration, declaration, {**declaration, "reference": "two"}])
    engine = Engine(None)
    _, report = engine.plan(req)
    assert len(report["profiles"]) == 1
    assert len(report["profiles"][0]["evidence_ids"]) == 2
    assert len([e for e in report["evidence"] if e["provider"] == "case-record"]) == 2


def test_enrichment_cannot_change_original_observation_digest():
    from tracex.models import digest, evidence

    details = {"activity": [{"uri": "first"}], "links": ["https://example.org"]}
    saved = evidence("provider", "1", "https://example.org/profile", details)
    details["activity"][0]["uri"] = "later"
    details["links"].append("https://second.example.org")
    assert saved["fields"]["activity"][0]["uri"] == "first"
    assert saved["fields"]["links"] == ["https://example.org"]
    assert saved["digest"] == digest(saved["fields"])


def test_name_search_retains_scoped_misses_and_explains_gaps(unconfigured):
    from tracex.html_report import render
    from tracex.models import digest
    from test_expanded_providers import JF

    def respond(request):
        if request.url.host == "www.jamiiforums.com":
            return httpx.Response(200, text=JF, headers={"Content-Type": "text/html"})
        payloads = {"public.api.bsky.app": {"actors": []}, "api.stackexchange.com": {"items": []},
                    "www.wikidata.org": {"search": []}}
        return httpx.Response(200, json=payloads[request.url.host])

    async def go():
        async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
            engine = Engine(Transport(client, spacing=0))
            req = Search(identifier="Example Organization", kind="name", case_ref="MISS", authorized=True)
            return await engine.execute(req, *engine.plan(req))
    report = asyncio.run(go())
    assert report["coverage"] == dict(eligible=11, selected=11, queried=4, skipped=7, successful=0, completed=11)
    assert not report["profiles"] and len(report["evidence"]) == 4
    evidence = {e["id"]: e for e in report["evidence"]}
    for op in report["operations"]:
        assert op["collected_at"] >= report["started_at"]
        if op["outcome"] == "NOT_FOUND":
            item = evidence[op["evidence_ids"][0]]
            assert item["fields"]["record_type"] == "scoped_search_negative"
            assert item["fields"]["interpretation"] == op["reason"] and item["source"] == op["source"]
            assert item["digest"] == digest(item["fields"])
        else:
            assert op["evidence_ids"] == [] and op["skipped"]
    html = render(report)
    assert "Completed searches with no match" in html and "LinkedIn compares the display name" in html


@pytest.mark.parametrize(("claim", "outcome"), [
    ("Example Organization", "FOUND"), ("Different Member", "NOT_FOUND"), (None, "POSSIBLE_MATCH"),
])
def test_linkedin_connected_name_only(claim, outcome, monkeypatch):
    from tracex.verify_live import positive
    monkeypatch.setenv("TRACEX_LINKEDIN_TOKEN", "test-oidc-token")
    payload = {"sub": "private-subject", "email": "private@example.org", "name": claim}
    ident, report, calls = run("linkedin", "example organization", payload, "name")
    assert len(calls) == 1 and str(calls[0].url) == "https://api.linkedin.com/v2/userinfo"
    assert calls[0].headers["Authorization"] == "Bearer test-oidc-token"
    assert report["operations"][0]["outcome"] == outcome
    serialized = json.dumps(report)
    assert all(s not in serialized for s in ("test-oidc-token", "private-subject", "private@example.org", "Different Member"))
    assert positive(ADAPTERS["linkedin"], ident, report) is (outcome == "FOUND")
    if outcome == "FOUND":
        assert report["profiles"][0]["record_type"] == "owner_connection" and not report["profiles"][0]["url"]
    else:
        assert not report["profiles"]
