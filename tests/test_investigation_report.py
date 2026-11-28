import asyncio
import json
import stat
from html.parser import HTMLParser

import httpx
import pytest

from tracex.cli import main
from tracex.engine import Engine
from tracex.html_report import finding_counts, render
from tracex.models import Search
from tracex.receipt_report import release_report
from tracex.registry import ADAPTERS
from tracex.report_images import collect_images
from tracex.transport import Transport


class Elements(HTMLParser):
    def __init__(self, document):
        super().__init__()
        self.tags = []
        self.feed(document)

    def handle_starttag(self, tag, attrs):
        self.tags.append((tag, dict(attrs)))


def test_automatic_reports_are_private_unique_and_json_stays_clean(tmp_path, capsys, monkeypatch):
    opened = []
    monkeypatch.setattr("tracex.cli.webbrowser.open", lambda url: opened.append(url) or True)
    args = ["--email","sample@example.org","--local-only","--json","--reports-dir",str(tmp_path)]
    for _ in range(2):
        assert main([*args, "--open-report"], standalone=True) == 0
        msg = capsys.readouterr()
        assert json.loads(msg.out)["state"] == "complete" and not msg.err
    paths = list(tmp_path.glob("*.html"))
    assert len(paths) == 2 and set(opened) == {p.as_uri() for p in paths}
    for path in paths:
        assert stat.S_IMODE(path.stat().st_mode) == 0o600
        content = path.read_text()
        assert "sample@example.org" not in content and "***@example.org" in content
        assert "No DNS records returned" in content and "No public profiles" in content
        assert "sample" not in path.name


def test_archived_report_preserves_source_and_escapes_untrusted_content():
    report = release_report("github")
    assert report["profiles"][0]["account_id"] == "9919"
    assert finding_counts(report) == dict(public=1, owner=0, supplied=0, candidate=0)
    row = report["profiles"][0]
    row["description"] = '<script>alert("escape")</script> mail analyst@example.org'
    row["links"] += ["javascript:alert(1)", "https://bad.example/path?token=secret-canary",
                     "https://bad.example/me%40example.org"]
    row["image_url"] = "https://bad.example/track"
    document = render(report)
    tags = Elements(document).tags
    assert not any(tag in {"script","img","iframe","form","link"} for tag,_ in tags)
    assert not any(v.get("href","").startswith("javascript:") for _,v in tags)
    assert 'secret-canary' not in document and 'analyst@example.org' not in document
    assert '&lt;script&gt;' in document and "Archived Kali release check" in document
    assert all(e["digest"] in document and e["collected_at"] in document for e in report["evidence"])
    assert ("a", {"href":"https://github.com/github","rel":"noreferrer noopener"}) in tags


@pytest.mark.parametrize("body, mime, allowed", [
    (b"\x89PNG\r\n\x1a\npng", "image/png", True),
    (b"<svg/onload=alert(1)>", "image/svg+xml", False),
    (b"<html>wrong</html>", "image/png", False),
    (b"\x89PNG\r\n\x1a\n" + b"x"*200000, "image/png", False),
])
def test_public_logo_is_offline_and_bounded(body, mime, allowed):
    report = release_report("github")
    url = "https://avatars.githubusercontent.com/u/9919"
    report["profiles"][0]["image_url"] = url
    seen = []
    def respond(req):
        seen.append(str(req.url))
        assert "Authorization" not in req.headers
        return httpx.Response(200, headers={"content-type":mime}, content=body)
    async def go():
        async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
            rows = [*report["profiles"], {"provider":"github","image_url":"https://example.net/tracker"}]
            return await collect_images(rows, client)
    logos = asyncio.run(go())
    assert seen == [url] and bool(logos) == allowed
    imgs = [a for tag,a in Elements(render(report,logos)).tags if tag == "img"]
    assert all(a["src"].startswith("data:image/png;base64,") for a in imgs) and bool(imgs) == allowed


@pytest.mark.parametrize("pid,status,payload,outcome", [
    ("linkedin",200,{"sub":"private","email":"other@example.org","email_verified":True},"NOT_FOUND"),
    ("linkedin",200,{"sub":"private","email":"test@example.org"},"POSSIBLE_MATCH"),
    ("instagram",200,{"username":"other","user_id":"9"},"POSSIBLE_MATCH"),
    ("instagram",400,{"error":{"code":190}},"AUTHENTICATION_REQUIRED"),
    ("youtube",403,{"error":{"errors":[{"reason":"quotaExceeded"}]}},"RATE_LIMITED"),
    ("youtube",200,{"kind":"youtube#channelListResponse","items":[]},"NOT_FOUND"),
    ("x",404,{"errors":[{"title":"Not Found Error","resource_type":"user"}]},"NOT_FOUND"),
    ("x",404,{"error":"wrong route"},"ERROR"),
    ("x",200,{"data":{"username":"sample","protected":True}},"UNSUPPORTED_IDENTIFIER"),
    ("pinterest",200,{"username":"sample","id":"bad","account_type":"BUSINESS"},"ERROR"),
    ("facebook",200,{"username":"sample","id":"123","link":"https://evil.example/sample"},"POSSIBLE_MATCH"),
    ("reddit",200,{"kind":"t5","data":{"display_name":"sample","name":"t5_9a","subreddit_type":"private"}},"UNSUPPORTED_IDENTIFIER"),
    ("qiita",404,{"type":"not_found","message":"Not found"},"NOT_FOUND"),
    ("qiita",404,{"message":"route missing"},"ERROR"),
])
def test_platform_boundaries(pid, status, payload, outcome, monkeypatch):
    adapter = ADAPTERS[pid]
    if adapter.secret:
        monkeypatch.setenv(adapter.secret,"private-token")
    value = "test@example.org" if adapter.kind == "email" else "sample"
    async def go():
        async with httpx.AsyncClient(transport=httpx.MockTransport(lambda r:httpx.Response(status,json=payload))) as client:
            engine = Engine(Transport(client,spacing=0))
            req = Search(case_ref="C", identifier=value, providers=[pid], authorized=True)
            return await engine.execute(req,*engine.plan(req))
    report = asyncio.run(go())
    assert report["operations"][-1]["outcome"] == outcome and not report["profiles"]
    assert all(s not in json.dumps(report) for s in ["test@example.org","other@example.org","private-token"])


def test_owner_search_reports_missing_tokens_without_claiming_accounts(monkeypatch, tmp_path, capsys):
    for env in ("TRACEX_GITHUB_OWNER_TOKEN","TRACEX_LINKEDIN_TOKEN","TRACEX_GOOGLE_OWNER_TOKEN","TRACEX_FACEBOOK_PAGE_TOKEN"):
        monkeypatch.delenv(env, raising=False)
    result = main(["--email","test@example.org","--owner-accounts","--provider","linkedin",
                   "--reports-dir",str(tmp_path),"--json"], standalone=True)
    data = json.loads(capsys.readouterr().out)
    assert result == 3 and not data["queried_providers"] and not data["profiles"]
    assert [(op["provider"],op["outcome"]) for op in data["operations"] if op["provider"] != "case-record"] == [
        ("linkedin","AUTHENTICATION_REQUIRED"),("github-owner","AUTHENTICATION_REQUIRED"),
        ("google-owner","AUTHENTICATION_REQUIRED"),("facebook-contact","AUTHENTICATION_REQUIRED")]
    assert len(list(tmp_path.glob("*.html"))) == 1
