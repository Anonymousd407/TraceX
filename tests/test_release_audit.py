"""Regression cases found while auditing the packaged assessment release."""
import asyncio
import csv
import io
import json
from importlib.resources import files

import httpx
import pytest

from tracex import __version__
from tracex.cli import main
from tracex.engine import Engine
from tracex.html_report import finding_counts, location
from tracex.identifiers import identify
from tracex.models import Search, digest, safe_url
from tracex.receipt_report import release_report
from tracex.registry import release_checks
from tracex.reports import export
from tracex.transport import Transport
from tracex.web import make_app


def test_receipt_exports_use_a_consistent_case_id():
    report = release_report("bluesky")
    records = list(csv.DictReader(io.StringIO(export(report, "csv")[0].decode())))
    assert {r["case_id"] for r in records} == {report["id"]}
    assert json.loads(next(r["details_json"] for r in records if r["record_type"] == "profiles")) == report["profiles"][0]
    assert json.loads(export(report, "json")[0]) == report
    assert report["evidence"][0]["digest"].encode() in export(report, "html")[0]
    assert export(report, "pdf")[0].startswith(b"%PDF-")


@pytest.mark.parametrize("fault", ["target", "unreferenced", "duplicate", "origin"])
def test_receipt_requires_attributed_evidence(fault):
    data = json.loads(files("tracex").joinpath("data/kali-live-checks.json").read_text())
    first = data["checks"][0]
    if fault == "target":
        first["target"] = "another"
    elif fault == "unreferenced":
        first["evidence"].append(dict(first["evidence"][0], id="unreferenced"))
    elif fault == "duplicate":
        data["checks"].append(first.copy())
    else:
        first["evidence"][0]["source"] = first["operations"][0]["source"] = "https://other.example/profile"
    assert first["provider"] not in release_checks(data)


def test_optional_api_advertises_installed_version():
    assert make_app().openapi()["info"]["version"] == __version__


def test_profile_locator_and_private_paths():
    assert location("https://news.ycombinator.com/user?id=lab&tracking=private") == "https://news.ycombinator.com/user?id=lab"
    assert not safe_url("https://example.org/contact/private%40example.org")
    assert not safe_url("https://example.org/contact/%2B12025550142")


@pytest.mark.parametrize("handle", ["name@", "@name@.", "name@-bad", "name@a..b"])
def test_malformed_federated_identifier(handle):
    with pytest.raises(ValueError):
        identify(handle, kind="username")
    assert identify("@name@mastodon.social").value == "name@mastodon.social"


def test_closed_stdin_returns_validation_error(monkeypatch, capsys):
    monkeypatch.setattr("sys.stdin", io.StringIO(""))
    assert main(["search", "--kind", "email", "--json"]) == 1
    output = capsys.readouterr()
    assert output.out == "" and "identifier" in output.err


def test_mixed_declarations_match_only_the_selected_identifier():
    decl = dict(platform="mastodon", handle="lab", reference="case-1")
    req = Search(case_ref="C", identifier="info@example.org", kind="email", providers=[], authorized=True,
                 associations=[dict(decl, identifier="+12025550142"),dict(decl, identifier="info@example.org")])
    _, report = Engine(None).plan(req)
    assert len(report["profiles"]) == 1 and report["profiles"][0]["record_type"] == "case_declaration"
    req.associations[0].identifier = "invalid/identifier"
    with pytest.raises(ValueError, match="case declaration"):
        Engine(None).plan(req)


def collect(ids, responder, identifier="fieldlab"):
    async def go():
        async with httpx.AsyncClient(transport=httpx.MockTransport(responder)) as client:
            engine = Engine(Transport(client, spacing=0))
            req = Search(case_ref="C", identifier=identifier, providers=ids, authorized=True)
            return await engine.execute(req, *engine.plan(req))
    return asyncio.run(go())


@pytest.mark.parametrize("pid", ["github", "chess-com", "codeberg", "gravatar", "mastodon"])
def test_intermediary_404_is_inconclusive(pid, monkeypatch):
    monkeypatch.setenv("TRACEX_GRAVATAR_TOKEN","test-secret")
    monkeypatch.setenv("TRACEX_MASTODON_TOKEN","test-secret")
    report = collect([pid], lambda _:httpx.Response(404,json={"message":"route not configured"}),
                     "lab@example.org" if pid=="gravatar" else "fieldlab")
    assert report["operations"][-1]["outcome"] == "ERROR" and not report["profiles"]


def test_application_negative_retains_http_200():
    report = collect(["gitlab"], lambda _:httpx.Response(200,json=[]))
    assert report["operations"][0]["http_status"] == 200 and report["operations"][0]["outcome"] == "NOT_FOUND"


@pytest.mark.parametrize("order", [["tiktok","tiktok-public"], ["tiktok-public","tiktok"]])
def test_public_and_owner_tiktok_evidence_count_once(order,monkeypatch):
    monkeypatch.setenv("TRACEX_TIKTOK_TOKEN","contract-token")
    url = "https://www.tiktok.com/@fieldlab"
    def respond(req):
        if req.url.host=="www.tiktok.com":
            data = dict(type="rich", provider_name="TikTok", version="1.0",author_url=url,author_name="Field Lab",
                        html='<blockquote data-embed-type="creator" data-unique-id="fieldlab"></blockquote>')
        else:
            data = {"error":{"code":"ok"},"data":{"user":{"username":"fieldlab","open_id":"fixture-id",
                    "profile_deep_link":"https://tiktok.com/@fieldlab/?ref=share"}}}
        return httpx.Response(200,json=data)
    report = collect(order,respond)
    row, = report["profiles"]
    assert finding_counts(report)["owner"] == 1 and row["display_name"] == "Field Lab"
    assert len(row["evidence_ids"]) == 2 and row["account_id"] == "fixture-id"
    assert all(e["digest"]==digest(e["fields"]) for e in report["evidence"])


def test_conflicting_owner_profile_url_cannot_be_a_finding(monkeypatch):
    monkeypatch.setenv("TRACEX_TIKTOK_TOKEN","contract-token")
    user = dict(username="fieldlab",open_id="id",profile_deep_link="https://unrelated.example/@fieldlab")
    report = collect(["tiktok"], lambda _:httpx.Response(200,json={"data":{"user":user},"error":{"code":"ok"}}))
    assert not report["profiles"] and report["operations"][0]["outcome"]=="POSSIBLE_MATCH"
