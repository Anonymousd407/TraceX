"""All subjects and responses in this file are synthetic."""
import asyncio
import copy
import hashlib
import json
import time

import httpx
import pytest

from tracex.engine import Engine
from tracex.identifiers import identify
from tracex.models import Outcome, Review, Search, digest, merge_profile, record_review
from tracex.providers.base import Adapter
from tracex.registry import ADAPTERS, matrix
from tracex.transport import Failure, Transport

HANDLE = "auditlab"
EMAIL = "auditlab@example.org"
DID = "did:plc:fixture"
DIGEST = hashlib.sha256(EMAIL.encode()).hexdigest()
PAYLOAD = {
    "instagram":{"username":HANDLE,"user_id":"101"},
    "facebook":{"username":HANDLE,"id":"101","link":"https://www.facebook.com/"+HANDLE,"category":"Organization"},
    "x":{"data":{"username":HANDLE,"id":"101","protected":False}},
    "youtube":{"kind":"youtube#channelListResponse","items":[{"kind":"youtube#channel","id":"UC"+"a"*22,
               "snippet":{"customUrl":"@"+HANDLE,"publishedAt":"2024-01-01T00:00:00Z"}}]},
    "pinterest":{"username":HANDLE,"id":"101","account_type":"BUSINESS"},
    "reddit":{"kind":"t5","data":{"display_name":HANDLE,"name":"t5_a103","subreddit_type":"public","url":"/r/"+HANDLE+"/"}},
    "qiita":{"id":HANDLE,"permanent_id":27,"team_only":False},
    "linkedin":{"sub":"private-pairwise-subject","email":EMAIL,"email_verified":True},
    "codeberg":{"id":9,"login":HANDLE,"html_url":"https://codeberg.org/"+HANDLE},
    "hugging-face":{"_id":"a1"*12,"name":HANDLE,"details":"Test organization"},
    "bitbucket":{"type":"workspace","uuid":"{45cc8666-a760-43c6-85a0-af2590f75dc8}","slug":HANDLE,
                 "links":{"html":{"href":"https://bitbucket.org/"+HANDLE}}},
    "lichess":{"id":HANDLE,"username":HANDLE,"url":"https://lichess.org/@/"+HANDLE,"createdAt":1600000000000},
    "github":{"login":HANDLE,"id":12,"type":"Organization","html_url":"https://github.com/auditlab",
              "bio":"Audit team","blog":"https://example.org/"},
    "bluesky":{"handle":HANDLE+".bsky.social","did":DID},
    "gitlab":[{"username":HANDLE,"id":7,"web_url":"https://gitlab.com/auditlab"}],
    "hacker-news":{"id":HANDLE,"created":123456,"about":"<b>Example</b>"},
    "dev-community":{"username":HANDLE,"id":21,"summary":"Public metadata"},
    "chess-com":{"username":HANDLE,"player_id":11,"url":"https://www.chess.com/member/auditlab","joined":111},
    "keybase":{"status":{"code":0},"them":[{"id":"ab12","basics":{"username":HANDLE}}]},
    "mastodon":{"id":"100","acct":HANDLE,"url":"https://mastodon.social/@auditlab"},
    "tiktok":{"error":{"code":"ok"},"data":{"user":{"open_id":"ab123","username":HANDLE,
              "profile_deep_link":"https://www.tiktok.com/@auditlab"}}},
    "gravatar":{"profile_url":"https://gravatar.com/auditlab","hash":DIGEST}
}


def run_case(pid, handler, value=None, **kwargs):
    req=Search(identifier=value or (EMAIL if ADAPTERS[pid].kind=="email" else HANDLE),case_ref="TEST",
               authorized=True,providers=[pid],**kwargs)
    async def go():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http:
            engine=Engine(Transport(http,spacing=0))
            ident,report=engine.plan(req)
            return await engine.execute(req,ident,report)
    return asyncio.run(go())


@pytest.mark.parametrize("pid",list(PAYLOAD))
def test_success_contract(pid, monkeypatch):
    adapter=ADAPTERS[pid]
    if adapter.secret:
        monkeypatch.setenv(adapter.secret,"credential-canary")
    seen=[]
    def respond(req):
        seen.append(req)
        assert str(req.url).startswith(adapter.origin+"/")
        if pid == "youtube":
            assert req.headers["X-Goog-Api-Key"] == "credential-canary" and "credential-canary" not in str(req.url)
        elif adapter.secret:
            assert req.headers["authorization"]=="Bearer credential-canary"
        if req.url.path.endswith("/social_accounts"):
            return httpx.Response(200,json=[{"url":"https://instagram.com/auditlab?tracking=abc"}])
        return httpx.Response(200,json=PAYLOAD[pid])
    report=run_case(pid,respond)
    assert report["state"]=="complete"
    assert len(report["profiles"])==1 and report["profiles"][0]["record_type"]==("owner_connection" if pid=="linkedin" else "observed_profile")
    if pid == "linkedin":
        assert EMAIL not in json.dumps(report) and "private-pairwise-subject" not in json.dumps(report)
        assert not report["profiles"][0]["url"] and not report["profiles"][0]["handle"]
    assert all(op["outcome"]=="FOUND" for op in report["operations"] if op["provider"]==pid)
    assert all(e["digest"]==digest(e["fields"]) for e in report["evidence"])
    assert {e["id"] for e in report["evidence"] if e["provider"]==pid}==set(report["profiles"][0]["evidence_ids"])
    assert report["coverage"]=={"selected":1,"queried":1,"completed":1,"eligible":1,"skipped":0,"successful":1}
    assert "credential-canary" not in json.dumps(report)
    if pid=="gravatar":
        assert EMAIL not in json.dumps(report) and DIGEST not in json.dumps(report)
    if pid=="github":
        assert len(seen)==2 and report["profiles"][0]["account_type"]=="Organization"
        assert report["profiles"][0]["links"][-1]=="https://instagram.com/auditlab"


@pytest.mark.parametrize("pid",list(PAYLOAD))
def test_200_or_html_alone_never_proves_account(pid,monkeypatch):
    if ADAPTERS[pid].secret:
        monkeypatch.setenv(ADAPTERS[pid].secret,"test-secret")
    report=run_case(pid,lambda _:httpx.Response(200,text="<title>Found</title>"))
    assert next(op for op in report["operations"] if op["provider"]==pid)["outcome"]=="ERROR"
    assert not report["profiles"]


@pytest.mark.parametrize(("pid","body"),[("hacker-news",None),("gitlab",[]),("keybase",{"status":{"code":0},"them":[None]})])
def test_documented_negative(pid,body):
    report=run_case(pid,lambda _:httpx.Response(200,content=json.dumps(body)))
    assert report["operations"][0]["outcome"]=="NOT_FOUND"
    assert report["state"]=="complete"


@pytest.mark.parametrize(("code","headers","expected"),[
    (401,{},"AUTHENTICATION_REQUIRED"),(404,{},"NOT_FOUND"),(429,{"Retry-After":"6"},"RATE_LIMITED"),
    (403,{"X-RateLimit-Remaining":"0"},"RATE_LIMITED"),(403,{},"ERROR"),
    (503,{},"PROVIDER_UNAVAILABLE"),(302,{"Location":"https://elsewhere.invalid"},"ERROR")])
def test_status_mapping(code,headers,expected):
    report=run_case("github",lambda _:httpx.Response(code,headers=headers,json={"message":"Not Found"} if code==404 else {}))
    assert report["operations"][0]["outcome"]==expected and not report["profiles"]


def test_schema_validation_and_mismatch():
    report=run_case("github",lambda _:httpx.Response(200,json={**PAYLOAD["github"],"login":"different"}))
    assert report["operations"][0]["outcome"]=="POSSIBLE_MATCH" and not report["profiles"]
    report=run_case("bluesky",lambda _:httpx.Response(404))
    assert report["operations"][0]["outcome"]=="ERROR"


def test_failed_enrichment_preserves_parent_and_partial_state():
    report=run_case("github",lambda r:httpx.Response(429 if r.url.path.endswith("social_accounts") else 200,json=PAYLOAD["github"]))
    assert [x["outcome"] for x in report["operations"]]==["FOUND","RATE_LIMITED"]
    assert report["state"]=="partial" and len(report["profiles"])==1


def test_bounded_original_activity():
    item={"post":{"uri":f"at://{DID}/app.bsky.feed.post/1","author":{"did":DID},"record":{"createdAt":"2026-01-01T12:00:00Z"}}}
    other=copy.deepcopy(item)
    other["post"]["author"]["did"]="did:plc:other"
    def response(req):
        return httpx.Response(200,json=({"feed":[item,other,{**item,"reason":{"$type":"repost"}}]}
                                       if req.url.path.endswith("getAuthorFeed") else PAYLOAD["bluesky"]))
    report=run_case("bluesky",response,include_activity=True)
    assert len(report["profiles"][0]["activity"])==1


@pytest.mark.parametrize(("value","kind"),[("@demo","username"),("@demo@mastodon.social","username"),
    ("bsky.app","username"),("A+lab@Example.org","email"),("+1 202-555-0142","phone")])
def test_identifier_types(value,kind):
    assert identify(value).kind==kind


def test_email_phone_semantics():
    assert identify("A+lab@Example.org").value=="A+lab@example.org"
    assert identify("0754 123 456","TZ").value==identify("+255754123456").value
    assert identify("12345",kind="username").value=="12345"


@pytest.mark.parametrize("value",["","bad/handle","test@@example.org","0754123456","+xx","+1 23","a\nb"])
def test_invalid_inputs(value):
    with pytest.raises(ValueError):
        identify(value)


def test_gravatar_requires_explicit_selection_and_secrets(monkeypatch):
    monkeypatch.delenv("TRACEX_GRAVATAR_TOKEN",raising=False)
    engine=Engine(None)
    req=Search(identifier=EMAIL,case_ref="T",authorized=True)
    assert "gravatar" not in engine.plan(req)[1]["pending"]
    report=run_case("gravatar",lambda _:pytest.fail("network attempted"))
    assert report["operations"][-1]["outcome"]=="AUTHENTICATION_REQUIRED"
    assert report["coverage"]["queried"]==0


def test_declarations_do_not_trigger_remote_enumeration():
    req=Search(identifier="+12025550142",authorized=True,case_ref="T",associations=[
        {"identifier":"+12025550142","platform":"mastodon","handle":"demo","reference":"consent-1"}])
    engine=Engine(None)
    ident,rep=engine.plan(req)
    asyncio.run(engine.execute(req,ident,rep))
    assert rep["profiles"][0]["record_type"]=="case_declaration"
    assert rep["coverage"]["queried"]==0
    assert rep["identifier"]["evidence_ids"] == [rep["evidence"][0]["id"]]
    assert rep["evidence"][0]["provider"]=="local-validation"
    assert "+12025550142" not in json.dumps(rep)


def test_authority_and_unsupported_identifier():
    engine=Engine(None)
    with pytest.raises(ValueError):
        engine.plan(Search(identifier=HANDLE,case_ref="T",providers=["github"]))
    report=run_case("github", lambda _:pytest.fail("network attempted"), value=EMAIL)
    assert report["operations"][-1]["outcome"]=="UNSUPPORTED_IDENTIFIER"
    assert report["coverage"]["queried"]==0


def test_dedup_review_and_evidence_integrity():
    report=run_case("github",lambda r:httpx.Response(200,json=[] if r.url.path.endswith("social_accounts") else PAYLOAD["github"]))
    row=report["profiles"][0]
    merge_profile(report["profiles"],copy.deepcopy(row))
    assert len(report["profiles"])==1
    merge_profile(report["profiles"],{**row,"provider":"elsewhere"})
    assert len(report["profiles"])==2
    review=Review(provider="github",account_id="12",decision="verified",reviewer="analyst1",proof_reference="evidence-5")
    record_review(report,review)
    assert row["association"].startswith("Verified") and len(report["evidence"])==3
    assert report["profiles"][1]["association"].startswith("Candidate")
    item=report["evidence"][0]
    assert item["digest"]==digest(item["fields"])
    assert item["digest"]!=digest({**item["fields"],"handle":"changed"})


def test_transport_concurrency_origin_spacing_and_cooldown():
    active=set()
    overlap=[]
    starts=[]
    async def respond(req):
        origin=req.url.host
        assert origin not in active
        starts.append((origin,time.monotonic()))
        active.add(origin)
        overlap.append(len(active))
        await asyncio.sleep(.005)
        active.remove(origin)
        if req.url.path=="/quota":
            return httpx.Response(429,headers={"Retry-After":"30"})
        return httpx.Response(200,json={})
    async def go():
        async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as http:
            t=Transport(http,concurrency=2,spacing=.02)
            await asyncio.gather(t.get("https://a.test","/1"),t.get("https://b.test","/1"),t.get("https://a.test","/2"))
            with pytest.raises(Failure):
                await t.get("https://a.test","/quota")
            before=len(starts)
            with pytest.raises(Failure,match="cooldown"):
                await t.get("https://a.test","/again")
            assert len(starts)==before
    asyncio.run(go())
    assert max(overlap)==2 and starts[2][1]-starts[0][1]>=.018


def test_deadline_partial_and_registry_extension():
    async def go():
        async def stall(ctx,value):
            await asyncio.sleep(1)
        async def ok(ctx,value):
            ctx.outcome(Outcome.NOT_FOUND,"Synthetic contract returned no public match.")
        engine=Engine(None,adapters={"slow":Adapter("slow","https://slow.test","test",stall),
                                     "ok":Adapter("ok","https://ok.test","test",ok)},deadline=.03)
        req=Search(identifier=HANDLE,case_ref="T",authorized=True)
        ident,rep=engine.plan(req)
        await engine.execute(req,ident,rep)
        assert rep["state"]=="partial" and rep["pending"]==[]
        assert {o["outcome"] for o in rep["operations"]}=={"TIMEOUT","NOT_FOUND"}
    asyncio.run(go())


def test_matrix_catalog_and_unknown_provider():
    result=matrix()
    assert result["stats"]["cataloged"]==217 and result["stats"]["live_verified"]==27
    assert {r["platform_id"] for r in result["catalog"] if r["tested"]}==set(ADAPTERS)
    assert set(PAYLOAD) | {"github-owner","email-dns","facebook-pages","instagram-business","snapchat",
                           "telegram","tiktok-public","threads","reddit-user","linkedin-org","telegram-public",
                           "vk","nairaland","flickr","twitch","tumblr","vimeo","kick","jamiiforums","peertube",
                           "mastodon-webfinger","google-owner","facebook-contact","wikidata-org","email-policy","dailymotion",
                           "roblox","steam-community","soundcloud","stack-overflow","youtube-feed","threads-webfinger","snapchat-owner","x-post","youtube-video-author","wikidata-social","linkedin-search"} == set(ADAPTERS)
    assert not next(r for r in result["catalog"] if r["platform_id"]=="quora")["implemented"]
    with pytest.raises(ValueError):
        Engine(None).plan(Search(identifier=HANDLE,case_ref="T",authorized=True,providers=["quora"]))


def test_foreign_profile_url_never_creates_a_hit():
    for url in ("https://unrelated.example/auditlab", "https://github.com/different"):
        rep=run_case("github",lambda _:httpx.Response(200,json={**PAYLOAD["github"],"html_url":url}))
        assert rep["operations"][0]["outcome"]=="POSSIBLE_MATCH"
        assert rep["profiles"]==[]


def test_wrong_connected_subject_is_discarded(monkeypatch):
    monkeypatch.setenv("TRACEX_TIKTOK_TOKEN","secret-canary")
    report=run_case("tiktok",lambda _:httpx.Response(200,json=PAYLOAD["tiktok"]),value="different")
    assert report["operations"][0]["outcome"]=="POSSIBLE_MATCH"
    assert report["profiles"]==report["evidence"]==[]
    assert HANDLE not in json.dumps(report)


def test_credentials_do_not_cross_provider_origins(monkeypatch):
    monkeypatch.setenv("TRACEX_MASTODON_TOKEN","must-remain-on-mastodon")
    async def run():
        def handler(req):
            if req.url.host=="mastodon.social":
                assert req.headers["Authorization"]=="Bearer must-remain-on-mastodon"
                return httpx.Response(200,json=PAYLOAD["mastodon"])
            assert "Authorization" not in req.headers
            return httpx.Response(200,json=PAYLOAD["bluesky"])
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            engine=Engine(Transport(client,spacing=0))
            req=Search(identifier=HANDLE,case_ref="C",providers=["mastodon","bluesky"],authorized=True)
            ident,rep=engine.plan(req)
            await engine.execute(req,ident,rep)
            assert rep["state"]=="complete" and len(rep["profiles"])==2
            assert "must-remain" not in json.dumps(rep)
    asyncio.run(run())


def test_gravatar_secondary_hash_preserves_uncertainty(monkeypatch):
    monkeypatch.setenv("TRACEX_GRAVATAR_TOKEN","fixture-token")
    report=run_case("gravatar",lambda _:httpx.Response(200,json={**PAYLOAD["gravatar"],"hash":"other"}))
    assert report["operations"][-1]["outcome"]=="POSSIBLE_MATCH" and not report["profiles"]
    assert DIGEST not in json.dumps(report)
