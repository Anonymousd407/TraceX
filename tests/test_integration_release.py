"""Regression contracts for host reconciliation, public discovery and provider configuration."""
import asyncio
import json

import httpx
import pytest

from tracex import configure, settings
from tracex.cli import main
from tracex.html_report import render
from tracex.registry import ADAPTERS, configured, matrix
from tracex.transport import Transport
from tracex.verify_live import classify, positive
from test_expanded_providers import JF, run, statement


CHANNEL = "UC0123456789012345678901"
FEED = f'''<feed xmlns="http://www.w3.org/2005/Atom" xmlns:yt="http://www.youtube.com/xml/schemas/2015">
<yt:channelId>{CHANNEL}</yt:channelId><author><name>Field Lab</name>
<uri>https://www.youtube.com/channel/{CHANNEL}</uri></author></feed>'''
JRD = {"subject": "acct:fieldlab@threads.net", "links": [
    {"rel": "self", "type": "application/activity+json", "href": "https://www.threads.net/ap/users/1234/"},
    {"rel": "http://webfinger.net/rel/profile-page", "type": "text/html", "href": "https://www.threads.com/@fieldlab"}]}


@pytest.mark.parametrize("xml,expected", [(FEED, "FOUND"), (FEED.replace("channel/UC", "channel/XX"), "POSSIBLE_MATCH"),
    ("<!DOCTYPE feed>" + FEED, "ERROR"), ("<!DOCTYPE feed>".encode("utf-16le").decode("ascii") + FEED, "ERROR"), (FEED.replace("schemas/2015", "unknown"), "POSSIBLE_MATCH"),
    (FEED.replace("Field Lab", ""), "ERROR")])
def test_youtube_feed_validates_publisher_identity(xml, expected):
    ident, report, calls = run("youtube-feed", CHANNEL, httpx.Response(200, text=xml, headers={"content-type": "text/xml"}))
    assert calls[0].url.params["channel_id"] == CHANNEL
    assert report["operations"][-1]["outcome"] == expected
    assert positive(ADAPTERS["youtube-feed"], ident, report) == (expected == "FOUND")
    if report["profiles"]:
        assert "channel_id=" + CHANNEL in render(report)


@pytest.mark.parametrize("wrong", [None, "https://evil.example/@fieldlab", "https://www.threads.net/@other",
                                   "https://www.threads.net/@fieldlab?token=private"])
def test_threads_binding_and_foreign_links(wrong):
    data = {**JRD, "links": [dict(link) for link in JRD["links"]]}
    if wrong:
        data["links"][1]["href"] = wrong
    ident, report, calls = run("threads-webfinger", "@fieldlab@threads.net", data)
    assert len(calls) == 1 and not calls[0].headers.get("Authorization")
    assert positive(ADAPTERS["threads-webfinger"], ident, report) == (wrong is None)


def test_directory_scopes_follow_only_numbered_first_party_links():
    def handler(req):
        if not req.url.params:
            return JF.replace("FieldLab", "Elsewhere") + '<a href="?page=2">2</a><a href="https://outside.example/?page=3">3</a>'
        return JF
    _, report, calls = run("jamiiforums", "FieldLab", handler)
    assert len(calls) == 2 and report["profiles"][0]["account_id"] == "42"
    assert report["evidence"][0]["source"].endswith("/verified/?page=2")
    assert "verified/?page=2" in render(report)
    _, report, calls = run("jamiiforums", "Elsewhere", lambda r: JF + '<a href="https://outside.example/verified/?page=2">next</a>')
    assert len(calls) == 1 and not report["profiles"]


def test_exact_directory_name_can_stop_before_bound_but_name_candidates_continue():
    def handler(req):
        page = int(req.url.params.get("page", 1))
        return JF.replace("42", str(page)) + f'<a href="/verified/?page={page+1}">next</a>'
    _, report, calls = run("jamiiforums", "FieldLab", handler, kind="name")
    assert len(calls) == 4 and len(report["profiles"]) == 4
    assert all(row["record_type"] == "name_candidate" for row in report["profiles"])


@pytest.mark.parametrize("body,expected", [({"detail": "Video channel not found"}, "NOT_FOUND"),
    ({"title": "Not Found", "detail": "Route unavailable"}, "ERROR")])
def test_peertube_scoped_problem_response(body, expected):
    _, report, _ = run("peertube", "org", httpx.Response(404, json=body))
    assert report["operations"][0]["outcome"] == expected


def test_stackoverflow_native_system_account():
    ident, report, _ = run("stack-overflow", "-1", {"items": [{"user_id": -1, "display_name": "Community",
                                                            "link": "https://stackoverflow.com/users/-1/community"}]})
    assert positive(ADAPTERS["stack-overflow"], ident, report, "-1")


def test_partial_timeout_retry_stays_bounded():
    calls = []
    def handler(req):
        calls.append(req)
        if len(calls) == 1:
            raise httpx.ReadTimeout("test", request=req)
        return httpx.Response(200, json={"next": True})
    async def go():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            return await Transport(client, spacing=0).get("https://t.me", "/test")
    assert asyncio.run(go()) == {"next": True} and len(calls) == 2


def test_connected_snap_and_native_id(monkeypatch):
    uid = "76da494b-76bc-4bbb-bb27-c5a66fb0d1ab"
    account = dict(id=uid, snap_user_name="fieldlab", display_name="Field Lab")
    monkeypatch.setenv("TRACEX_SNAPCHAT_TOKEN", "test-token")
    ident, report, calls = run("snapchat-owner", "FieldLab", {"request_status": "SUCCESS", "public_profile": account})
    assert positive(ADAPTERS["snapchat-owner"], ident, report) and report["profiles"][0]["association_source"]
    assert calls[0].url.path.endswith("/my_profile")
    data = {"request_status": "SUCCESS", "public_profiles": [{"sub_request_status": "SUCCESS", "public_profile": account}]}
    ident, report, calls = run("snapchat", uid, data)
    assert positive(ADAPTERS["snapchat"], ident, report, uid) and calls[0].url.path.endswith(uid)
    _, report, _ = run("snapchat-owner", "other", {"request_status": "SUCCESS", "public_profile": account})
    assert not report["profiles"] and report["operations"][0]["outcome"] == "NOT_FOUND"


def test_store_permissions_sharing_precedence_and_symlink(monkeypatch, tmp_path):
    key = ADAPTERS["reddit"].secret
    settings.store({key: "local"})
    path = settings.store_path()
    assert path.stat().st_mode & 0o777 == 0o600 and path.parent.stat().st_mode & 0o777 == 0o700
    assert configured(ADAPTERS["reddit-user"]) and settings.setting(key) == "local"
    monkeypatch.setenv(key, "env")
    with settings.use_settings({key: "pending"}):
        assert settings.setting(key) == "pending"
    assert settings.setting(key) == "env"
    monkeypatch.delenv(key)
    path.chmod(0o644)
    assert settings.setting(key) is None
    with pytest.raises(ValueError):
        settings.store({key: "replacement"})
    path.unlink()
    target = tmp_path / "untouched"
    target.write_text("sentinel")
    path.symlink_to(target)
    with pytest.raises(OSError):
        settings.store({key: "replacement"})
    assert target.read_text() == "sentinel"


def test_configure_list_covers_every_grant_without_values(monkeypatch, capsys):
    monkeypatch.setenv("TRACEX_SNAPCHAT_TOKEN", "hidden-test-value")
    assert main(["configure", "--list"]) == 0
    output = capsys.readouterr().out
    assert "hidden-test-value" not in output
    for adapter in ADAPTERS.values():
        if adapter.secret:
            assert adapter.secret in output and configure.guide(adapter)[0].startswith("https://")


@pytest.mark.parametrize("success", [True, False])
def test_configure_validates_before_storing(monkeypatch, capsys, success):
    def handler(req):
        assert req.headers["X-Goog-Api-Key"] == "test-token"
        if not success:
            return httpx.Response(401)
        return httpx.Response(200, json={"kind":"youtube#channelListResponse","items":[{"kind":"youtube#channel","id":CHANNEL,
            "snippet":{"title":"Field Lab","customUrl":"@GoogleDevelopers"}}]})
    monkeypatch.setattr(configure, "secret_prompt", lambda _: "test-token")
    monkeypatch.setattr(configure, "http_client", lambda: httpx.AsyncClient(transport=httpx.MockTransport(handler)))
    assert main(["configure", "youtube"]) == (0 if success else 2)
    assert (settings.setting("TRACEX_YOUTUBE_API_KEY") == "test-token") == success
    assert "test-token" not in capsys.readouterr().out


@pytest.mark.parametrize("pid", ["github-owner", "twitch"])
def test_documented_oauth_flows_use_only_fixed_service_origins(pid, monkeypatch):
    urls = []
    monkeypatch.setattr(configure, "secret_prompt", lambda prompt: "client-setting")
    async def fast_sleep(_):
        return
    monkeypatch.setattr(asyncio, "sleep", fast_sleep)
    def handler(req):
        urls.append(str(req.url))
        assert req.method == "POST" and "client-setting" not in str(req.url)
        if req.url.path.endswith("/device/code"):
            return httpx.Response(200,json=dict(user_code="TEST-CODE", device_code="device", expires_in=600,
                                               verification_uri="https://github.com/login/device"))
        if pid == "github-owner" and len(urls) == 2:
            return httpx.Response(200,json={"error":"slow_down"})
        return httpx.Response(200,json={"access_token":"new-grant"})
    async def go():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            return await configure.oauth(client, pid)
    assert asyncio.run(go())[ADAPTERS[pid].secret] == "new-grant"
    assert all(url.startswith(("https://github.com/login/", "https://id.twitch.tv/oauth2/")) for url in urls)


def test_host_taxonomy_and_operation_scope():
    def op(outcome, **kwargs):
        return dict(outcome=outcome, **kwargs)
    assert classify([op("NOT_FOUND")], False) == "GENUINE_NEGATIVE"
    assert classify([op("FOUND"), op("AUTHENTICATION_REQUIRED")], False) == "PARTIAL"
    assert classify([op("FOUND")], False) == "INCONCLUSIVE"
    assert classify([op("ERROR", error_category="IMPLEMENTATION_ERROR")], False) == "IMPLEMENTATION_ERROR"
    rows = {r["platform_id"]: r for r in matrix()["catalog"]}
    assert rows["stack-overflow"]["live_verified_kinds"] == ["username", "name"]
    assert rows["youtube-feed"]["live_verified_kinds"] == ["username"]
    assert rows["youtube-video-author"]["live_verified_kinds"] == ["username"]

def test_contact_comparison_keeps_new_social_statements_distinct():
    claims = {p: [statement(p, value)] for p, value in {
        "P31": {"id": "Q43229"}, "P968": "mailto:test@example.org", "P11892": "fieldlab",
        "P2984": "fieldlab", "P3836": "fieldlab", "P3943": "fieldlab", "P4265": "fieldlab",
        "P12361": "fieldlab.example.org"}.items()}
    _, report, calls = run("wikidata-org", "test@example.org", {
        "entities": {"Q42": {"id": "Q42", "type": "item", "lastrevid": 3, "claims": claims}}},
        kind="email", organization_id="Q42")
    assert len(calls) == 1 and "test@example.org" not in str(calls[0].url) + json.dumps(report)
    assert {row["provider"] for row in report["profiles"]} == {"threads","snapchat","pinterest","tumblr","reddit","bluesky"}
    assert all(row["record_type"] == "published_association" and not row["url"] for row in report["profiles"])
    assert "Q42$P11892" in render(report)


@pytest.mark.parametrize("wrong", [None, "author", "permalink", "body-link-only"])
def test_x_public_post_authorship_requires_independent_attribution(wrong):
    post = "42"
    base = "https://twitter.com/fieldlab/status/42"
    html = f'<blockquote class="twitter-tweet"><p>Post</p><a href="{base}?ref_src=platform">Date</a></blockquote>'
    if wrong == "body-link-only":
        html = f'<blockquote class="twitter-tweet"><p><a href="{base}">Mentioned post</a></p></blockquote>'
    data = dict(version="1.0", type="rich", provider_name="Twitter", url=base if wrong != "permalink" else base+"0",
                author_url="https://twitter.com/" + ("other" if wrong == "author" else "fieldlab"), author_name="Field Lab", html=html)
    ident, report, calls = run("x-post", "fieldlab", data, x_post_id=post)
    assert len(calls) == 1 and not calls[0].headers.get("Authorization")
    assert positive(ADAPTERS["x-post"], ident, report) == (wrong is None)
    if wrong is None:
        assert report["profiles"][0]["record_type"] == "post_author" and "Attributed post" in render(report)
        assert data["html"] not in json.dumps(report)
    else:
        assert not report["profiles"]


def test_github_setup_retries_only_the_hidden_email(monkeypatch, capsys):
    monkeypatch.delenv("TRACEX_CHECK_GITHUB_OWNER_EMAIL", raising=False)
    monkeypatch.delenv("TRACEX_GITHUB_OWNER_TOKEN", raising=False)
    monkeypatch.setattr(configure.sys.stdin, "isatty", lambda: True)
    inputs = iter(["token-for-test", "", "missing-domain", "verified@example.org"])
    prompts, requests = [], []

    def read(label):
        prompts.append(label)
        return next(inputs)

    def reply(req):
        requests.append(req.url.path)
        if req.url.path in {"/user", "/user/emails"}:
            assert req.headers["Authorization"] == "Bearer token-for-test"
        else:
            assert "Authorization" not in req.headers
        body = {"/user/emails": [{"email": "verified@example.org", "verified": True}],
                "/user": {"login": "test-org", "html_url": "https://github.com/test-org", "id": 42, "type": "User"},
                "/users/test-org/social_accounts": []}
        return httpx.Response(200, json=body[req.url.path])

    monkeypatch.setattr(configure, "hidden_input", read)
    monkeypatch.setattr(configure, "http_client", lambda: httpx.AsyncClient(transport=httpx.MockTransport(reply)))
    assert main(["configure", "github-owner"]) == 0
    assert requests == ["/user/emails", "/user", "/users/test-org/social_accounts"]
    assert prompts[0] == "TRACEX_GITHUB_OWNER_TOKEN" and len(prompts) == 4
    assert all("GitHub" in p and "input hidden" in p for p in prompts[1:])
    captured = capsys.readouterr()
    assert "Enter the email" in captured.err and "Settings saved" in captured.out
    assert settings.setting("TRACEX_GITHUB_OWNER_TOKEN") == "token-for-test"
    assert all(value not in captured.out + captured.err for value in ("verified@example.org", "token-for-test"))
