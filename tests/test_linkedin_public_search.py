import json

import httpx
import pytest

from test_expanded_providers import run, statement
from tracex.engine import Engine
from tracex.html_report import finding_counts, render
from tracex.models import Search, digest
from tracex.providers.linkedin_search import name_words
from tracex.registry import ADAPTERS
from tracex.verify_live import positive


NAME = "Amina Mrema"
QUERY = '"Amina Mrema"'
URL = "https://tz.linkedin.com/in/amina-mrema"


def hit(url=URL, title=NAME + " - Example | LinkedIn"):
    return {"url": url, "title": title, "content": "Unretained third-party text"}


def test_search_retains_distinct_namesakes_and_only_observed_member_locations(monkeypatch):
    monkeypatch.setenv("TRACEX_TAVILY_API_KEY", "test-index-key")
    monkeypatch.setenv("TRACEX_LINKEDIN_TOKEN", "test-oidc-key")
    results = [
        hit(URL + "?tracking=secret", "AMINA MREMA 🚀 - Example | LinkedIn"),
        hit(URL.replace("tz.", "www.")),
        hit("https://www.linkedin.com/in/amina-mrema-123"),
        hit("https://linkedin.com.example.org/in/amina-mrema"),
        hit("https://linkedin.com/company/amina-mrema"),
        hit("https://linkedin.com/in/amina%2Fmrema"),
        hit("https://linkedin.com/in/other", "Mrema Amina - Example | LinkedIn"),
        hit("https://linkedin.com/in/other", "Amina Mrema Ali - Example | LinkedIn"),
        hit("https://www.linkedin.com/posts/123"),
    ]
    req = Search(identifier=NAME, kind="name", case_ref="C", authorized=True)
    assert "linkedin-search" in Engine(None).plan(req)[1]["pending"]
    ident, report, calls = run("linkedin-search", NAME, {"query": QUERY, "results": results}, "name")
    assert len(calls) == 1
    request = calls[0]
    assert request.method == "POST" and str(request.url) == "https://api.tavily.com/search"
    assert request.headers["Authorization"] == "Bearer test-index-key"
    assert json.loads(request.content)["query"] == QUERY
    assert json.loads(request.content)["include_domains"] == ["linkedin.com"]
    assert json.loads(request.content)["exact_match"] is True
    assert finding_counts(report)["candidate"] == 2
    assert sorted(row["url"] for row in report["profiles"]) == sorted([URL, results[2]["url"]])
    assert all(row["account_id"] is None for row in report["profiles"])
    assert all(op["outcome"] == "POSSIBLE_MATCH" for op in report["operations"])
    for item in report["evidence"]:
        assert item["acquisition_method"] == "Provider HTTPS POST"
        assert item["source"] == str(request.url) and item["digest"] == digest(item["fields"])
    assert positive(ADAPTERS["linkedin-search"], ident, report)
    html = render(report)
    assert URL in html and "Indexed result title" in html and "Open LinkedIn People Search (manual)" in html
    for private in ["tracking=secret", "test-index-key", "test-oidc-key", "Unretained third-party text"]:
        assert private not in html and private not in json.dumps(report)


def test_missing_key_and_manual_link_do_not_count_as_search(monkeypatch):
    monkeypatch.delenv("TRACEX_TAVILY_API_KEY", raising=False)
    monkeypatch.setenv("TRACEX_LINKEDIN_TOKEN", "test-oidc-key")
    _, report, calls = run("linkedin-search", NAME, {}, "name")
    assert not calls and report["coverage"]["queried"] == 0 and not report["profiles"]
    assert report["operations"][0]["outcome"] == "AUTHENTICATION_REQUIRED"
    assert "https://www.linkedin.com/search/results/people/?keywords=Amina+Mrema" in render(report)


@pytest.mark.parametrize(("payload", "expected"), [
    ({"query": QUERY, "results": []}, "NOT_FOUND"),
    ({"query": "different query", "results": [hit()]}, "ERROR"),
    ({"query": QUERY, "results": [dict(title=NAME)]}, "ERROR"),
    (httpx.Response(401), "AUTHENTICATION_REQUIRED"),
    (httpx.Response(404, json={"message": "Not Found"}), "ERROR"),
    (httpx.Response(432), "RATE_LIMITED"),
    (httpx.Response(503), "PROVIDER_UNAVAILABLE"),
])
def test_index_misses_errors_and_quota_are_distinct(monkeypatch, payload, expected):
    monkeypatch.setenv("TRACEX_TAVILY_API_KEY", "test-index-key")
    ident, report, calls = run("linkedin-search", NAME, payload, "name")
    assert len(calls) == 1 and not report["profiles"]
    assert report["operations"][0]["outcome"] == expected
    if expected == "NOT_FOUND":
        assert "0 public web results inspected" in report["operations"][0]["reason"]
    assert not positive(ADAPTERS["linkedin-search"], ident, report)


def test_significant_combining_marks_preserved_in_names():
    assert name_words("लीना कुमार") != name_words("लिना कुमार")
    assert name_words("O’Neill Asha🚀") == name_words("O'Neill Asha")


def test_wikidata_explicit_person_declarations_have_revision_evidence_without_credentials():
    def respond(req):
        candidates = ["Q42", "Q43", "Q44", "Q45"]
        if req.url.params["action"] == "wbsearchentities":
            return {"search": [{"label": NAME, "id": qid} for qid in candidates]}
        entities = {}
        for qid in candidates:
            decl = statement("P6634", "amina-mrema" if qid != "Q44" else "../other")
            decl["id"] = qid + "$abc"
            if qid == "Q45":
                decl["rank"] = "deprecated"
            entities[qid] = dict(id=qid, type="item", lastrevid=99,
                                 labels={"en": {"language": "en", "value": NAME}},
                                 claims={"P31": [statement("P31", {"id": "Q5"})], "P6634": [decl]})
        return {"entities": entities}

    ident, report, calls = run("wikidata-social", NAME, respond, "name")
    assert len(calls) == 2 and all(r.url.host == "www.wikidata.org" for r in calls)
    assert {r["wikidata_item"] for r in report["profiles"]} == {"Q42", "Q43"}
    for row in report["profiles"]:
        assert row["record_type"] == "published_association" and row["evidence_ids"]
        assert row["url"] == "https://www.linkedin.com/in/amina-mrema"
        assert row["declaration_source"].endswith("oldid=99")
    assert positive(ADAPTERS["wikidata-social"], ident, report, "Q42")
    assert not positive(ADAPTERS["wikidata-social"], ident, report, "Q44")
    assert finding_counts(report)["public"] == 0
    assert "Wikidata person item" in render(report)


@pytest.mark.parametrize("returned", [
    "AMINA  MREMA", "  “AmInA\tMrema”  ", 'SITE:www.linkedin.com/in/ "Amina Mrema"',
    '"amina mrema" site:linkedin.com', "Ａｍｉｎａ Mrema",
])
def test_executed_query_equivalents_preserve_both_queries(monkeypatch, returned):
    monkeypatch.setenv("TRACEX_TAVILY_API_KEY", "test-index-key")
    ident, report, _ = run("linkedin-search", NAME, {"query": returned, "results": [hit()]}, "name")
    fields = report["evidence"][0]["fields"]
    assert fields["search_query"] == QUERY and fields["executed_query"] == returned
    assert positive(ADAPTERS["linkedin-search"], ident, report)
    # A refreshed digest cannot make an unrelated executed query acceptable to the host checker.
    fields["executed_query"] = "Different Person"
    report["evidence"][0]["digest"] = digest(fields)
    assert not positive(ADAPTERS["linkedin-search"], ident, report)


@pytest.mark.parametrize("returned", [
    pytest.param(..., id="missing query field"), None, {}, "", "   ", "Mrema Amina", "Amina Mrema OR Someone Else", "Amina Mrema -CEO",
    "Ámina Mrema", "-site:linkedin.com Amina Mrema", 'site:linkedin.com.evil.invalid "Amina Mrema"',
    'site:linkedin.com/company/ "Amina Mrema"',
])
def test_query_schema_and_scope_are_checked_before_reading_hits(monkeypatch, returned):
    monkeypatch.setenv("TRACEX_TAVILY_API_KEY", "test-index-key")
    data = {"results": [hit()], "query": returned}
    if returned is ...:
        del data["query"]
    _, report, _ = run("linkedin-search", NAME, data, "name")
    assert not report["profiles"] and not report["evidence"]
    assert report["operations"][0]["outcome"] == "ERROR"
    assert report["operations"][0]["http_status"] == 200


def test_formatting_preserves_meaningful_punctuation():
    from tracex.providers.linkedin_search import same_search_subject

    assert same_search_subject('“École d’Ouest”', "E\u0301cole d'Ouest")
    assert not same_search_subject("A B", "A & B")
    assert not same_search_subject("Anne Marie", "Anne-Marie")


@pytest.mark.parametrize("mode", ["verified", "unrelated", "other-url", "member", "malformed", "denied"])
def test_configure_validates_public_organization_and_preserves_other_keys(monkeypatch, capsys, mode):
    from tracex import configure, settings
    from tracex.cli import main

    org = "Wikimedia Foundation"
    token = "test-secret-for-tavily"
    canonical = "https://www.linkedin.com/company/wikimedia-foundation/"
    calls = []
    def service(req):
        calls.append(req)
        assert req.method == "POST" and str(req.url) == "https://api.tavily.com/search"
        assert req.headers["Authorization"] == "Bearer " + token
        body = json.loads(req.content)
        assert body["query"] == f'"{org}"' and body["include_domains"] == ["linkedin.com"]
        assert token not in req.content.decode()
        if mode == "denied":
            return httpx.Response(401, json={"detail": token})
        executed = '“wikimedia  foundation”' if mode != "unrelated" else "different query " + token
        url = {"other-url": canonical.replace("wikimedia-foundation", "namesake"),
               "member": canonical.replace("/company/", "/in/")}.get(mode, canonical)
        results = None if mode == "malformed" else [hit(url, org + " | LinkedIn")]
        return httpx.Response(200, json={"query": executed, "results": results})

    settings.store({"TRACEX_YOUTUBE_API_KEY": "unrelated-key", "TRACEX_TAVILY_API_KEY": "previous-key"})
    monkeypatch.delenv("TRACEX_CHECK_LINKEDIN_SEARCH_NAME", raising=False)
    monkeypatch.delenv("TRACEX_TAVILY_API_KEY", raising=False)
    monkeypatch.setattr(configure, "secret_prompt", lambda _: token)
    monkeypatch.setattr(configure, "http_client", lambda: httpx.AsyncClient(transport=httpx.MockTransport(service)))
    assert main(["configure", "linkedin-search"]) == (0 if mode == "verified" else 2)
    saved = settings.load()
    assert saved["TRACEX_YOUTUBE_API_KEY"] == "unrelated-key"
    assert saved["TRACEX_TAVILY_API_KEY"] == (token if mode == "verified" else "previous-key")
    assert len(calls) == 1
    logs = capsys.readouterr()
    assert token not in logs.out + logs.err and "unrelated-key" not in logs.out + logs.err
    if mode == "verified":
        assert "VERIFIED" in logs.out and canonical in logs.out
    else:
        assert "No changes saved." in logs.out and "VERIFIED" not in logs.out
