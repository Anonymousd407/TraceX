import asyncio
import json
from urllib.parse import parse_qs

import httpx
import pytest

from tracex.engine import Engine
from tracex.html_report import finding_counts, render
from tracex.models import Search, digest
from tracex.registry import ADAPTERS
from tracex.transport import Transport
from tracex.verify_live import positive


def run(pid, value, payload, kind="username", **settings):
    calls = []
    def respond(req):
        calls.append(req)
        result = payload(req) if callable(payload) else payload
        if isinstance(result, httpx.Response):
            return result
        if isinstance(result, str):
            return httpx.Response(200, text=result, headers={"content-type":"text/html"})
        return httpx.Response(200, json=result)
    async def go():
        async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
            engine = Engine(Transport(client, spacing=0))
            req = Search(identifier=value, case_ref="C", kind=kind, authorized=True, providers=[pid], **settings)
            ident, report = engine.plan(req)
            await engine.execute(req, ident, report)
            return ident, report
    ident, report = asyncio.run(go())
    return ident, report, calls


JF = '<h1>Verified Members</h1><h3><a href="/members/fieldlab.42/"><span>FieldLab</span></a></h3>'
NL = """<h2>FieldLab's Profile</h2><a href="/profile/fieldlab">Self</a><a href="/profile/fieldlab/posts">Posts</a>"""
STACK = {"user_id":42,"display_name":"Field Lab","link":"https://stackoverflow.com/users/42/field-lab"}
CASES = [
    ("twitch","FieldLab",{"data":[{"login":"fieldlab","id":"12","display_name":"FieldLab"}]}),
    ("kick","fieldlab",{"data":[{"slug":"fieldlab","broadcaster_user_id":12}]}),
    ("vimeo","42",{"uri":"/users/42","link":"https://vimeo.com/lab","name":"Field Lab"}),
    ("tumblr","fieldlab",{"meta":{"status":200},"response":{"blog":{"name":"fieldlab","uuid":"t:id","title":"Field Lab"}}}),
    ("peertube","fieldlab",{"name":"fieldlab","host":"framatube.org","url":"https://framatube.org/c/fieldlab","id":12}),
    ("dailymotion","x12",{"profile_id":"x12","name":"fieldlab","display_name":"Field Lab","social_links":{"site":"https://example.org"}}),
    ("roblox","42",{"data":[{"id":42,"name":"Field Lab","hasVerifiedBadge":True}]}),
    ("soundcloud","fieldlab",{"kind":"user","urn":"soundcloud:users:42","permalink":"fieldlab","permalink_url":"https://soundcloud.com/fieldlab"}),
    ("steam-community","76561198000000042",{"response":{"players":[{"steamid":"76561198000000042","communityvisibilitystate":3,
                                                      "profileurl":"https://steamcommunity.com/id/lab","personaname":"Field Lab"}]}}),
    ("stack-overflow","42",{"items":[STACK]}),
    ("vk","fieldlab",{"response":{"groups":[{"id":42,"is_closed":0,"screen_name":"fieldlab","name":"Field Lab"}]}}),
    ("jamiiforums","FieldLab",JF), ("nairaland","FieldLab",NL)
]


@pytest.fixture(autouse=True)
def credentials(monkeypatch):
    for a in ADAPTERS.values():
        for key in (a.secret,*a.required_settings):
            if key:
                monkeypatch.setenv(key,"contract-test-secret")


@pytest.mark.parametrize(("pid","target","data"), CASES)
def test_structured_profile_and_mismatched_control(pid,target,data):
    ident, report, calls = run(pid,target,data)
    assert calls and report["profiles"] and positive(ADAPTERS[pid],ident,report)
    assert "contract-test-secret" not in json.dumps(report) + str(calls[0].url)
    assert all(e["digest"] == digest(e["fields"]) for e in report["evidence"])
    _, other, _ = run(pid, "different" if not target.isdigit() else str(int(target)+1),data)
    assert not other["profiles"]


def test_optional_actor_preserves_webfinger_profile_on_partial_failure():
    page = "https://mastodon.social/@lab"
    actor = "https://mastodon.social/users/lab"
    def handler(r):
        if r.url.path.endswith("webfinger"):
            return {"subject":"acct:lab@mastodon.social","links":[
                {"rel":"self","type":"application/activity+json","href":actor},
                {"rel":"http://webfinger.net/rel/profile-page","type":"text/html","href":page}]}
        return {"type":"Person","id":actor,"preferredUsername":"lab","url":page}
    ident, report, _ = run("mastodon-webfinger","lab",handler,include_activity=True)
    assert positive(ADAPTERS["mastodon-webfinger"],ident,report)
    assert len(report["profiles"][0]["evidence_ids"]) == 2
    _, report, _ = run("mastodon-webfinger","lab",lambda r: handler(r) if "webfinger" in r.url.path else {},include_activity=True)
    assert report["state"] == "partial" and report["profiles"][0]["actor_uri"] == actor


def test_flickr_form_secret_and_corroboration():
    def handler(r):
        form = parse_qs(r.content.decode())
        assert r.method == "POST" and form["api_key"] == ["contract-test-secret"]
        user = dict(nsid="12@N01",username={"_content":"lab"})
        if form["method"] == ["flickr.people.findByUsername"]:
            return {"stat":"ok","user":user}
        return {"stat":"ok","person":dict(user,description={"_content":"Lab photography"})}
    ident, report, calls = run("flickr","lab",handler)
    assert positive(ADAPTERS["flickr"],ident,report)
    assert len(calls)==2 and report["profiles"][0]["description"] == "Lab photography"
    assert "contract-test-secret" not in json.dumps(report)
    assert all(e["acquisition_method"]=="Provider HTTPS POST" for e in report["evidence"])


@pytest.mark.parametrize(("pid","body","expected"), [
    ("twitch",{"data":[]},"NOT_FOUND"),("kick",{"hello":1},"ERROR"),("tumblr",{},"ERROR"),
    ("nairaland","<h2>FieldLab's Profile</h2>","ERROR"), ("jamiiforums","<h1>Log in</h1>","ERROR"),
    ("vk",{"error":{"error_code":6}},"RATE_LIMITED"),("flickr",{"stat":"fail","code":1},"NOT_FOUND"),
    ("flickr",{"stat":"fail","code":100},"AUTHENTICATION_REQUIRED"),
    ("steam-community",{"response":{"players":[{"steamid":"76561198000000042","communityvisibilitystate":1}]}},"UNSUPPORTED_IDENTIFIER"),
])
def test_errors(pid, body, expected):
    _, report, _ = run(pid,"76561198000000042" if pid=="steam-community" else "FieldLab",body)
    assert report["operations"][-1]["outcome"] == expected and not report["profiles"]


@pytest.mark.parametrize("pid,value,data", [
    ("jamiiforums","FieldLab",JF),("stack-overflow","Field Lab",{"items":[STACK,dict(STACK,user_id=7,link="https://stackoverflow.com/users/7/lab")]}),
])
def test_names_are_candidates(pid,value,data):
    ident, report, _ = run(pid,value,data,kind="name")
    assert positive(ADAPTERS[pid],ident,report)
    assert all(r["record_type"]=="name_candidate" for r in report["profiles"])


@pytest.mark.parametrize("kind,value,field", [("phone","+12025550142","phoneNumbers"),("email","test@example.org","emailAddresses")])
def test_owner_google_minimized(kind,value,field):
    payload = {"resourceName":"people/secret-private-id",field:[{"value":value,"metadata":{"verified":False}}]}
    ident, report, calls = run("google-owner",value,payload,kind)
    assert positive(ADAPTERS["google-owner"],ident,report) and finding_counts(report)["owner"] == 1
    assert not report["profiles"][0]["provider_verified_field"]
    assert value not in json.dumps(report) + str(calls[0].url) and "secret-private-id" not in json.dumps(report)
    assert calls[0].url.params["personFields"] == field and calls[0].url.params["sources"] == "READ_SOURCE_TYPE_PROFILE"
    _, report, _ = run("google-owner",value,{"resourceName":"people/user"},kind)
    assert report["operations"][-1]["outcome"] == "POSSIBLE_MATCH"


@pytest.mark.parametrize("kind,value", [("phone","+12025550142"),("email","test@example.org")])
def test_facebook_page_declares_contact(kind,value):
    body = dict(username="fieldlab",id="42",name="Field Lab",category="Education",link="https://www.facebook.com/fieldlab",
                phone=value if kind=="phone" else "",emails=[value] if kind=="email" else [])
    ident, report, calls = run("facebook-contact",value,body,kind)
    assert positive(ADAPTERS["facebook-contact"],ident,report) and report["profiles"][0]["handle"]=="fieldlab"
    assert value not in json.dumps(report)+str(calls[0].url)


def statement(prop,value):
    return {"id":"Q42$"+prop,"rank":"normal","mainsnak":{"property":prop,"snaktype":"value","datavalue":{"value":value}}}


@pytest.mark.parametrize("kind,value,prop,raw", [
    ("email","test@example.org","P968","mailto:test@example.org"),("phone","+12025550142","P1329","+1 202 555 0142")])
def test_published_org_evidence_and_human_exclusion(kind,value,prop,raw):
    claims = {k:[statement(k,v)] for k,v in [("P31",{"id":"Q43229"}),(prop,raw),("P2002","fieldlab")]}
    data = {"entities":{"Q42":{"id":"Q42","type":"item","lastrevid":77,"claims":claims}}}
    ident, report, calls = run("wikidata-org",value,data,kind,organization_id="Q42")
    assert positive(ADAPTERS["wikidata-org"],ident,report)
    assert finding_counts(report)["public"]==0 and finding_counts(report)["published"]==1
    assert not report["profiles"][0]["url"] and "Wikidata social identifier declaration" in render(report)
    assert value not in str(calls[0].url)+json.dumps(report)
    claims["P31"].append(statement("P31",{"id":"Q5"}))
    _, report, _ = run("wikidata-org",value,data,kind,organization_id="Q42")
    assert not report["profiles"] and report["operations"][-1]["outcome"]=="UNSUPPORTED_IDENTIFIER"


def test_dns_policy_extract_and_conflict():
    def respond(req):
        name = req.url.params["name"]
        values = ['"v=DMARC1; " "p=reject; rua=mailto:hidden@example.org"'] if name.startswith("_dmarc.") else ["v=spf1 -all","v=spf1 ~all","unrelated=secret"]
        return {"Status":0,"Question":[{"type":16,"name":name}],"Answer":[{"type":16,"name":name,"data":v} for v in values]}
    _, report, calls = run("email-policy","test@example.org",respond,"email")
    assert len(calls)==2 and not report["profiles"]
    assert [op["outcome"] for op in report["operations"] if op["provider"]=="email-policy"] == ["POSSIBLE_MATCH","FOUND"]
    assert report["evidence"][-1]["fields"]["requested_disposition"]=="reject"
    assert "hidden@" not in json.dumps(report) and "unrelated=secret" not in json.dumps(report)


def test_single_transient_retry_and_auth_scope(monkeypatch):
    replies = iter([httpx.Response(502),httpx.Response(200,json=CASES[0][2])])
    _, report,calls = run("twitch","FieldLab",lambda _:next(replies))
    assert len(calls)==2 and report["state"]=="complete"
    monkeypatch.delenv("TRACEX_TWITCH_CLIENT_ID")
    _, report,calls = run("twitch","FieldLab",{})
    assert not calls and "TRACEX_TWITCH_CLIENT_ID" in report["operations"][0]["reason"]


def test_host_receipt_scope_and_evidence_tampering():
    ident, report, _ = run("jamiiforums","FieldLab",JF)
    adapter = ADAPTERS["jamiiforums"]
    assert positive(adapter,ident,report,"42")
    assert not positive(adapter,ident,report,"41")
    report["evidence"][0]["fields"]["account_id"]="41"
    assert not positive(adapter,ident,report,"42")


def test_host_missing_credentials_and_control_do_not_issue_requests(tmp_path, monkeypatch):
    from tracex.verify_live import check
    adapter = ADAPTERS["facebook-contact"]
    monkeypatch.delenv(adapter.secret)
    monkeypatch.delenv("TRACEX_CHECK_FACEBOOK_CONTACT_PHONE",raising=False)
    row = asyncio.run(check(None,adapter,"phone",tmp_path))
    assert row["result"] == "MISSING_CREDENTIALS" and "MISSING_CONTROL_ACCOUNT" in row["blockers"] and not row["queried"]
    assert set(row["missing"]) == {adapter.secret,"TRACEX_CHECK_FACEBOOK_CONTACT_PHONE"}


def test_current_wikidata_statements_drop_ended_or_future_claims():
    from tracex.providers.contacts import statements
    def start(date):
        return {"P580":[{"datavalue":{"value":{"time":date,"precision":11,"calendarmodel":"http://www.wikidata.org/entity/Q1985727"}}}]}
    claims = []
    for label,q in (("old",{"P582":[]}),("future",start("+2099-01-01T00:00:00Z")),
                    ("current",start("+2016-05-31T00:00:00Z")),("retrieved",{"P813":[]})):
        claims.append(dict(statement("P2013",label),qualifiers=q))
    assert [val for _,val in statements({"P2013":claims},"P2013")] == ["current","retrieved"]


def test_managed_profile_without_public_visibility_has_no_public_locator():
    _, report, _ = run("dailymotion","x12",{"profile_id":"x12","name":"fieldlab"})
    assert not report["profiles"][0]["url"]
    counts=finding_counts(report)
    assert counts["authorized"]==1 and counts["public"]==counts["owner"]==0


def test_conflicting_flickr_stages_preserve_independent_first_observation():
    def handler(r):
        if parse_qs(r.content.decode())["method"]==["flickr.people.findByUsername"]:
            return {"stat":"ok","user":{"nsid":"12@N01","username":{"_content":"lab"}}}
        return {"stat":"fail","code":1}
    ident, report, _ = run("flickr","lab",handler)
    assert report["state"]=="partial" and len(report["profiles"])==1
    assert not positive(ADAPTERS["flickr"],ident,report)
    assert any("contradicted" in s for s in report["limitations"])


def test_dependency_advisories_validate_package_and_version(monkeypatch):
    from tracex import verify_live
    monkeypatch.setattr(verify_live, "DIRECT_DEPENDENCIES", ("httpx",))
    async def check(body):
        async with httpx.AsyncClient(transport=httpx.MockTransport(lambda _:httpx.Response(200,json=body))) as c:
            return (await verify_live.dependency_advisories(Transport(c,spacing=0)))[0]
    body={"info":{"name":"httpx","version":verify_live.version("httpx")},"vulnerabilities":[{"id":"TEST-ADVISORY"}]}
    assert asyncio.run(check(body))["status"] == "ADVISORIES_REPORTED"
    body["info"]["version"]="wrong"
    assert asyncio.run(check(body))["status"] == "UNAVAILABLE"


def test_kernel_denial_stops_http_before_starting_dns_workers(monkeypatch):
    from tracex import transport
    def denied(*args, **kwargs):
        raise PermissionError(1, "socket permission denied")
    # Create the event loop before replacing the platform socket constructor.
    async def run_test():
        with monkeypatch.context() as patch:
            patch.setattr(transport.socket, "socket", denied)
            async with transport.http_client() as client:
                with pytest.raises(transport.Failure) as caught:
                    await transport.Transport(client).get("https://api.twitch.tv","/helix/users")
                assert caught.value.outcome == "PROVIDER_UNAVAILABLE"
                assert caught.value.reason == "Network access denied by the operating system."
    asyncio.run(run_test())
