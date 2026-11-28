"""Synthetic contracts for public discovery. Normal providers always use the transport."""
import asyncio
import json
import logging

import httpx
import pytest

from tracex.cli import main, parser, search
from tracex.engine import Engine
from tracex.html_report import finding_counts, render
from tracex.identifiers import identify
from tracex.models import Search, digest
from tracex.registry import ADAPTERS, PRIORITY, matrix
from tracex.transport import Transport


NAME = "Field Lab"
HANDLE = "fieldlab"
SNAP_ID = "9fcb14a8-d4c1-4a58-8095-fdc5d5fd92da"
TOKEN = "12654:private_canary"
IG_ID = "82718270"
CHANNEL = "UC" + "a" * 22


@pytest.fixture
def credentials(monkeypatch):
    for adapter in ADAPTERS.values():
        if adapter.secret:
            monkeypatch.setenv(adapter.secret, TOKEN)
    monkeypatch.setenv("TRACEX_INSTAGRAM_BUSINESS_ID", IG_ID)


def run(pid, payload, *, kind="username", value=None, status=200):
    seen = []
    def respond(req):
        seen.append(req)
        body = payload(req) if callable(payload) else payload
        return httpx.Response(status, json=body)
    async def go():
        async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
            engine = Engine(Transport(client, spacing=0))
            request = Search(identifier=value or (NAME if kind == "name" else HANDLE), kind=kind, providers=[pid],
                             case_ref="contract", authorized=True)
            return await engine.execute(request, *engine.plan(request))
    return asyncio.run(go()), seen


def snap(name=HANDLE):
    return {"request_status":"SUCCESS", "public_profiles":[{"sub_request_status":"SUCCESS",
            "public_profile":{"id":SNAP_ID, "snap_user_name":name, "display_name":NAME, "website":"https://example.org",
                              "email":"private@example.org", "logo_urls":{"original_logo_url":"https://cf-st.sc-cdn.net/d/a"}}}]}


def creator(handle=HANDLE):
    return {"version":"1.0", "type":"rich", "author_url":"https://www.tiktok.com/@" + HANDLE,
            "provider_name":"TikTok", "author_name":NAME,
            "html":f'<blockquote data-embed-type="creator" data-unique-id="{handle}"></blockquote><script>bad()</script>'}


@pytest.mark.parametrize(("pid","payload","path","platform","uid"), [
    ("threads", {"username":HANDLE,"name":NAME,"biography":"Bio"}, "/v1.0/profile_lookup","threads",None),
    ("telegram", {"ok":True,"result":{"id":-101234,"type":"channel","username":HANDLE,"title":NAME}},
     "/bot"+TOKEN+"/getChat","telegram","-101234"),
    ("instagram-business", {"business_discovery":{"id":"123","username":HANDLE,"name":NAME,"website":"https://example.org"}},
     "/v27.0/"+IG_ID,"instagram","123"),
    ("snapchat", snap(), "/public/v1/public_profiles/discover","snapchat",SNAP_ID),
    ("tiktok-public",creator(),"/oembed","tiktok",None),
    ("reddit-user", {"kind":"t2","data":{"name":HANDLE,"id":"ae123","subreddit":{"title":NAME}}},
     "/user/"+HANDLE+"/about","reddit","t2_ae123"),
    ("linkedin-org", {"elements":[{"id":123,"vanityName":HANDLE,"localizedName":NAME,"primaryOrganizationType":"SCHOOL"}]},
     "/rest/organizations","linkedin","123"),
])
def test_public_handles(credentials, pid, payload, path, platform, uid, caplog):
    caplog.set_level(logging.INFO, logger="httpx")
    report, requests = run(pid,payload)
    assert [r.url.path for r in requests] == [path]
    row, = report["profiles"]
    assert (row["provider"],row["account_id"],row["handle"],row["display_name"]) == (platform,uid,HANDLE,NAME)
    assert report["operations"][-1]["outcome"] == "FOUND" and finding_counts(report)["public"] == 1
    assert all(e["digest"] == digest(e["fields"]) for e in report["evidence"])
    assert "&#" in render(report) and 'font/woff2;base64,' in render(report)
    for query_secret in (TOKEN, IG_ID, "private@example.org", "bad()"):
        assert query_secret not in json.dumps(report) + render(report)
    assert TOKEN not in caplog.text
    if pid == "linkedin-org":
        assert requests[0].headers["Linkedin-Version"] == "202607" and "/school/" in row["url"]
    if pid == "instagram-business":
        assert "business_discovery.username(fieldlab)" in requests[0].url.params["fields"]
    if pid == "tiktok-public":
        assert requests[0].url.params["url"] == row["url"] and "Authorization" not in requests[0].headers
    elif pid != "telegram":
        assert requests[0].headers["Authorization"] == "Bearer " + TOKEN


@pytest.mark.parametrize(("pid","payload","outcome"), [
    ("tiktok-public", creator("someoneelse"), "POSSIBLE_MATCH"),
    ("tiktok-public", {**creator(),"html":"<html>unrelated</html>"}, "ERROR"),
    ("threads", {"username":"someoneelse","name":NAME}, "POSSIBLE_MATCH"),
    ("telegram", {"ok":True,"result":{"type":"private"}}, "UNSUPPORTED_IDENTIFIER"),
    ("telegram", {"ok":True,"result":{"type":"channel","username":HANDLE,"title":NAME,"id":123}}, "ERROR"),
    ("instagram-business", {"business_discovery":{"id":"123","username":"someoneelse"}}, "POSSIBLE_MATCH"),
    ("snapchat", snap("another"), "NOT_FOUND"),
    ("reddit-user", {"kind":"t2","data":{"name":HANDLE,"is_suspended":True}}, "UNSUPPORTED_IDENTIFIER"),
    ("linkedin-org", {"elements":[{"vanityName":"someoneelse"}]}, "POSSIBLE_MATCH"),
])
def test_wrong_resource(credentials, pid, payload, outcome):
    report, _ = run(pid,payload)
    assert not report["profiles"] and report["operations"][-1]["outcome"] == outcome


@pytest.mark.parametrize(("pid","payload"), [
    ("facebook-pages", {"data":[{"id":"11","name":NAME,"link":"https://www.facebook.com/fieldlab/"}]}),
    ("snapchat", snap()),
    ("bluesky", {"actors":[{"did":"did:plc:one","displayName":NAME,"handle":"lab.bsky.social"}]}),
    ("x", {"data":[{"username":HANDLE,"id":"23","name":NAME,"protected":False}]}),
    ("reddit", {"kind":"Listing","data":{"children":[{"kind":"t5","data":{"name":"t5_a",
                "subreddit_type":"public","url":"/r/fieldlab/","display_name":HANDLE,"title":NAME}}]}}),
    ("youtube", lambda r: {"kind":"youtube#searchListResponse","items":[{"id":{"kind":"youtube#channel",
               "channelId":CHANNEL},"snippet":{"title":NAME}}]} if r.url.path.endswith("/search") else
               {"kind":"youtube#channelListResponse","items":[{"kind":"youtube#channel","id":CHANNEL,
                 "snippet":{"title":NAME,"customUrl":"@fieldlab","publishedAt":"2020-01-01T00:00:00Z"}}]}),
])
def test_exact_names_are_candidates(credentials, pid, payload):
    report, requests = run(pid,payload,kind="name")
    row, = report["profiles"]
    assert row["record_type"] == "name_candidate" and row["display_name"] == NAME
    assert finding_counts(report) == dict(public=0, owner=0, supplied=0, candidate=1)
    assert report["operations"][-1]["outcome"] == "POSSIBLE_MATCH"
    document = render(report)
    assert "Display-name candidate" in document and row["account_id"] in document
    assert len(requests) == (2 if pid == "youtube" else 1)
    assert TOKEN not in document + json.dumps(report)


def test_namesakes_are_separate_and_approximate_matches_are_excluded(credentials):
    pages = [{"name":name, "id":str(i)} for i,name in enumerate([NAME,NAME,"Field Lab Extra"], start=100)]
    report, _ = run("facebook-pages",{"data":pages},kind="name")
    assert [r["account_id"] for r in report["profiles"]] == ["100","101"]
    assert all(not r["handle"] for r in report["profiles"])
    assert finding_counts(report)["candidate"] == 2
    res, _ = run("facebook-pages",{"data":[pages[-1]]},kind="name")
    assert not res["profiles"] and "inspected result page" in res["operations"][-1]["reason"]


def test_protected_x_and_changed_youtube_channel_are_not_candidates(credentials):
    report,_ = run("x", {"data":[{"name":NAME,"protected":True}]},kind="name")
    assert not report["profiles"]
    def channel_payload(req):
        if req.url.path.endswith("/search"):
            return {"kind":"youtube#searchListResponse","items":[{"id":{"kind":"youtube#channel","channelId":CHANNEL},
                     "snippet":{"title":NAME}}]}
        return {"kind":"youtube#channelListResponse","items":[{"kind":"youtube#channel","id":"UC"+"b"*22}]}
    report,_ = run("youtube", channel_payload,kind="name")
    assert not report["profiles"] and report["operations"][-1]["outcome"] == "ERROR"


@pytest.mark.parametrize(("pid","status","body","outcome"), [
    ("threads",400,{"error":{"code":190}},"AUTHENTICATION_REQUIRED"),
    ("telegram",400,{"description":"Bad Request: chat not found"},"POSSIBLE_MATCH"),
    ("snapchat",403,{},"AUTHENTICATION_REQUIRED"),
    ("linkedin-org",404,{},"ERROR"),
    ("tiktok-public",404,{},"ERROR"),
    ("reddit-user",429,{},"RATE_LIMITED"),
])
def test_upstream_limits(credentials, pid,status,body,outcome):
    report,_ = run(pid,body,status=status)
    assert report["operations"][-1]["outcome"] == outcome and not report["profiles"]


def test_scope_and_capabilities(monkeypatch, capsys):
    for a in ADAPTERS.values():
        if a.secret:
            monkeypatch.delenv(a.secret,raising=False)
    e = Engine(None)
    def ids(kind="username",scope="social"):
        req = Search(identifier=NAME if kind=="name" else HANDLE,kind=kind,scope=scope,case_ref="C",authorized=True)
        return set(e.plan(req)[1]["pending"])
    assert ids() == {"bluesky","tiktok-public","telegram-public","jamiiforums","mastodon-webfinger","nairaland","peertube","threads-webfinger"} and ids("name") == {"bluesky","jamiiforums"}
    assert "github" in ids(scope="all")
    monkeypatch.setenv("TRACEX_INSTAGRAM_DISCOVERY_TOKEN",TOKEN)
    assert "instagram-business" not in ids()
    monkeypatch.setenv("TRACEX_INSTAGRAM_BUSINESS_ID",IG_ID)
    assert "instagram-business" in ids() and "instagram" not in ids()
    assert main(["providers","--social","--json"]) == 0
    rows = json.loads(capsys.readouterr().out)["catalog"]
    assert {r["platform"] for r in rows} == PRIORITY
    assert next(r for r in rows if r["platform_id"]=="jamiiforums")["limitation"]
    assert {r["platform_id"] for r in rows if r["live_verified_kinds"]} == {"linkedin-search", "bluesky", "jamiiforums", "mastodon-webfinger",
            "peertube", "tiktok-public", "youtube-feed", "youtube-video-author", "nairaland", "threads-webfinger"}
    assert next(r for r in matrix()["catalog"] if r["platform_id"]=="bluesky")["live_verified_kinds"] == ["username","name"]


def test_saved_name_report_and_terminal_results(tmp_path,capsys):
    async def invoke():
        data = {"actors":[{"handle":"fieldlab.bsky.social","did":"did:plc:one","displayName":NAME}]}
        async with httpx.AsyncClient(transport=httpx.MockTransport(lambda _:httpx.Response(200,json=data))) as c:
            args = parser().parse_args(["search","--full-name",NAME,"--provider","bluesky","--reports-dir",str(tmp_path)])
            return await search(args,Engine(Transport(c,spacing=0)))
    assert asyncio.run(invoke()) == 0
    msg = capsys.readouterr()
    assert "Display-name candidates 1" in msg.out and "POSSIBLE_MATCH" in msg.err and "Public profiles 0" in msg.out
    assert "fieldlab.bsky.social" in next(tmp_path.glob("*.html")).read_text()


@pytest.mark.parametrize("value", ["private@example.org","123456","Field\nLab","<bad>","X"*101])
def test_invalid_display_name(value):
    with pytest.raises(ValueError):
        identify(value,kind="name")


def test_multilingual_name():
    assert identify("  Chuo   cha 東京  ",kind="name").value == "Chuo cha 東京"


def test_declared_bio_links_are_scrubbed_and_never_contacted(credentials):
    biography = "Reports on https://example.org/news?tracking=secret-query and https://x.com/fieldlab."
    report, queries = run("threads", {"username":HANDLE, "name":NAME, "biography":biography})
    row, = report["profiles"]
    assert row["links"] == ["https://example.org/news", "https://x.com/fieldlab"]
    assert "secret-query" not in json.dumps(report)
    assert len(queries) == 1 and finding_counts(report)["public"] == 1


CHANNEL_PAGE = ('<meta property="og:title" content="Field Lab"><meta property="og:description" content="Field notes">'
                '<div class="tgme_page_extra">2 143 subscribers</div><a class="tgme_page_context_link" href="/s/fieldlab">Preview channel</a>')


@pytest.mark.parametrize(("page","mime","code","outcome"), [
    (CHANNEL_PAGE, "text/html; charset=utf-8", 200, "FOUND"),
    (CHANNEL_PAGE.replace("/s/fieldlab","/s/different"), "text/html", 200, "POSSIBLE_MATCH"),
    (CHANNEL_PAGE.replace("/s/fieldlab","https://other.example/s/fieldlab"), "text/html", 200, "POSSIBLE_MATCH"),
    (CHANNEL_PAGE.replace("tgme_page_extra","tgme_page_description"), "text/html", 200, "POSSIBLE_MATCH"),
    (CHANNEL_PAGE.replace("subscribers","members"), "text/html", 200, "POSSIBLE_MATCH"),
    (CHANNEL_PAGE.replace("Preview channel","Join group"), "text/html", 200, "POSSIBLE_MATCH"),
    ("<h1>Contact @fieldlab</h1>", "text/html", 200, "POSSIBLE_MATCH"),
    (CHANNEL_PAGE, "application/json", 200, "ERROR"),
    (CHANNEL_PAGE, "text/html", 404, "ERROR"),
    ("x" * (513 * 1024), "text/html", 200, "ERROR"),
])
def test_public_telegram_publisher_evidence(page, mime, code, outcome):
    def respond(req):
        assert str(req.url) == "https://t.me/fieldlab" and "Authorization" not in req.headers
        return httpx.Response(code, text=page, headers={"content-type":mime})
    async def go():
        async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as c:
            engine = Engine(Transport(c,spacing=0))
            case = Search(identifier=HANDLE,case_ref="channel",providers=["telegram-public"],authorized=True)
            return await engine.execute(case,*engine.plan(case))
    report = asyncio.run(go())
    assert report["operations"][-1]["outcome"] == outcome
    if outcome == "FOUND":
        row, = report["profiles"]
        assert row["handle"] == HANDLE and row["channel_preview"] == "https://t.me/s/fieldlab"
        assert row["account_id"] is None
    else:
        assert not report["profiles"]


@pytest.mark.parametrize("order", [["telegram","telegram-public"], ["telegram-public","telegram"]])
def test_channel_page_and_native_id_count_once(credentials, order):
    def respond(req):
        if req.url.host == "t.me":
            return httpx.Response(200,text=CHANNEL_PAGE,headers={"content-type":"text/html"})
        return httpx.Response(200,json={"ok":True,"result":{"id":-1234,"type":"channel","username":HANDLE,"title":NAME}})
    async def go():
        async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as c:
            e = Engine(Transport(c,spacing=0))
            r = Search(identifier=HANDLE,case_ref="C",providers=order,authorized=True)
            return await e.execute(r,*e.plan(r))
    report = asyncio.run(go())
    row, = report["profiles"]
    assert row["account_id"] == "-1234" and row["channel_preview"].endswith("/s/fieldlab")
    assert len(row["evidence_ids"]) == 2 and finding_counts(report)["public"] == 1
