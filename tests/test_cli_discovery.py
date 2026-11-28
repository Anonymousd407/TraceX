"""CLI-first regressions. Synthetic HTTP responses live only in tests."""
import asyncio
import json
import sys

import httpx
import pytest

from tracex.cli import doctor, main, parser, search
from tracex.engine import Engine
from tracex.models import Search
from tracex.reports import export
from tracex.transport import Transport


def collect(pid, value, handler, kind="username"):
    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            e = Engine(Transport(client, spacing=0))
            req = Search(identifier=value, kind=kind, case_ref="TEST", providers=[pid], authorized=True)
            return await e.execute(req, *e.plan(req))
    return asyncio.run(run())


def dns_response(request, *, status=0, records=None):
    name = request.url.params["name"]
    rrtype = {"MX":15, "NS":2}[request.url.params["type"]]
    return httpx.Response(200, json={"Status":status, "Question":[{"name":name+".","type":rrtype}],
                                    "Answer":records or []})


def test_email_cli_queries_only_domain_and_exports_once_per_case(tmp_path, capsys):
    exports = [tmp_path / ("report." + ext) for ext in ("json","csv","pdf")]
    argv = ["search","--email","Alice+tag@example.org","--provider","email-dns","--reports-dir",str(tmp_path)]
    for path in exports:
        argv.extend(["--export",str(path)])
    calls = []
    def respond(req):
        calls.append(str(req.url))
        assert req.url.host == "dns.google" and req.url.params["name"] == "example.org"
        if req.url.params["type"] == "MX":
            answers = [{"name":"example.org.","type":15,"data":"5 mx.example.org."}]
        else:
            answers = [{"name":"example.org.","type":2,"data":"ns.example.org."}]
        return dns_response(req, records=answers)
    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as c:
            return await search(parser().parse_args(argv), Engine(Transport(c, spacing=0)))
    assert asyncio.run(run()) == 0
    out = capsys.readouterr()
    report = json.loads(exports[0].read_text())
    assert len(calls)==2 and report["coverage"]["queried"]==1 and report["profiles"]==[]
    assert "Alice" not in str(calls)+str(report)+out.out+out.err
    assert "mx.example.org" in out.out and calls[0] in out.err
    assert "Sources reporting [0/1]" in out.err and out.err.count("[1/1] email-dns  FOUND") == 2
    assert exports[1].read_text().startswith("record_type,") and exports[2].read_bytes().startswith(b"%PDF-")


@pytest.mark.parametrize(("status","answer","expected","text"),[
    (0, [], "NOT_FOUND", "No explicit MX"),
    (3, [], "NOT_FOUND", "NXDOMAIN"),
    (0, [{"name":"example.org.","type":15,"data":"0 ."}], "FOUND", "Null MX"),
    (2, [], "PROVIDER_UNAVAILABLE", "unsuccessful"),
    (0, [{"name":"example.org.","type":15,"data":"10 ."}], "ERROR", "Malformed null MX"),
    (0, [{"name":"unrelated.org.","type":15,"data":"10 private.other."}], "NOT_FOUND", "No explicit MX"),
])
def test_resolver_semantics(status, answer, expected, text):
    report=collect("email-dns","owner@example.org", lambda r:dns_response(r,status=status,records=answer),"email")
    op=next(op for op in report["operations"] if op["provider"]=="email-dns")
    assert op["outcome"]==expected and text in op["reason"] and not report["profiles"]


def test_wrong_dns_question_rejected():
    report=collect("email-dns","owner@example.org",lambda _:httpx.Response(200,json={
        "Status":0,"Question":[{"name":"somewhere.else.","type":15}]}),"email")
    assert report["operations"][-1]["outcome"]=="ERROR"


def test_html_404_does_not_become_a_genuine_negative():
    report = collect("hugging-face", "lab", lambda _:httpx.Response(404, text="<html>Proxy error</html>"))
    assert report["operations"][0]["outcome"] == "ERROR" and not report["profiles"]


def test_owner_verified_email_matches_only_one_authorized_account(monkeypatch):
    monkeypatch.setenv("TRACEX_GITHUB_OWNER_TOKEN","test-secret")
    def respond(req):
        if req.url.path == "/users/public-name/social_accounts":
            assert "Authorization" not in req.headers
            return httpx.Response(200,json=[{"url":"https://www.instagram.com/lab-org/"}])
        assert req.headers["Authorization"]=="Bearer test-secret" and req.url.host=="api.github.com"
        assert "owner" not in str(req.url)
        if req.url.path=="/user/emails":
            return httpx.Response(200,json=[{"email":"private@example.org","verified":True},
                                            {"email":"owner@example.org","verified":True}])
        assert req.url.path=="/user"
        return httpx.Response(200,json={"id":3,"type":"User","login":"public-name","html_url":"https://github.com/public-name"})
    report=collect("github-owner","owner@example.org",respond,"email")
    assert report["profiles"][0]["provider"]=="github"
    proof = next(e for e in report["evidence"] if e["fields"].get("verified_email_match"))
    assert "/user/emails" in proof["source"] and proof["id"] in report["profiles"][0]["evidence_ids"]
    assert report["profiles"][0]["links"] == ["https://www.instagram.com/lab-org/"]
    assert report["profiles"][0]["association_source"].startswith("https://api.github.com/user/emails")
    for secret in ["owner@example.org","private@example.org","test-secret"]:
        assert secret not in json.dumps(report)


@pytest.mark.parametrize(("size","expected"),[(1,"NOT_FOUND"),(100,"POSSIBLE_MATCH")])
def test_owner_unverified_or_incomplete(size,expected,monkeypatch):
    monkeypatch.setenv("TRACEX_GITHUB_OWNER_TOKEN","test-secret")
    def respond(req):
        assert req.url.path=="/user/emails"
        return httpx.Response(200,json=[{"email":"owner@example.org","verified":False}]*size)
    report=collect("github-owner","owner@example.org",respond,"email")
    assert not report["profiles"] and report["operations"][-1]["outcome"]==expected


@pytest.mark.parametrize("pid",["email-dns","github-owner"])
def test_auxiliary_html_rejected(pid,monkeypatch):
    monkeypatch.setenv("TRACEX_GITHUB_OWNER_TOKEN","test")
    report=collect(pid,"owner@example.org",lambda _:httpx.Response(200,text="<h1>Welcome</h1>"),"email")
    assert report["operations"][-1]["outcome"]=="ERROR" and not report["profiles"]


def test_typed_local_commands_and_conflicts(capsys):
    assert main(["search","--phone","+255754123456"])==0
    msg=capsys.readouterr()
    assert "MOBILE" in msg.out and "Africa/Dar_es_Salaam" in msg.out and "0 sources queried" in msg.out
    assert "+255754123456" not in msg.out+msg.err
    assert main(["search","--username","example_org","--local-only"])==0
    assert main(["search","foo","--username","bar"])==1
    assert main(["search","--username","foo","--kind","email"])==1
    assert main(["providers","--implemented","--json"])==0


@pytest.mark.parametrize(("pid","first","second","data"),[
    ("hugging-face","/api/organizations/lab/overview","/api/users/lab/overview",
     {"_id":"a2"*12,"user":"lab"}),
    ("dev-community","/api/users/by_username","/api/organizations/lab",
     {"id":91,"username":"lab","name":"Lab"}),
])
def test_secondary_account_namespaces(pid,first,second,data):
    seen=[]
    def respond(req):
        seen.append(req.url.path)
        return httpx.Response(404,json={"error":"Not found"}) if req.url.path==first else httpx.Response(200,json=data)
    report=collect(pid,"lab",respond)
    assert seen==[first,second] and len(report["profiles"])==1
    assert report["profiles"][0]["account_type"] in {"User","Organization"}


def test_doctor_receipt_checks_stable_id(tmp_path):
    def go(uid,path):
        async def run():
            payload={"did":uid,"handle":"bsky.app"}
            async with httpx.AsyncClient(transport=httpx.MockTransport(lambda _:httpx.Response(200,json=payload))) as c:
                args=parser().parse_args(["doctor","--live","--provider","bluesky","--export",str(path)])
                return await doctor(args,Engine(Transport(c,spacing=0)))
        return asyncio.run(run())
    for did,ok in [("did:plc:unexpected",False),("did:plc:z72i7hdynmk6r22z27h6tvur",True)]:
        path=tmp_path/f"{ok}.json"
        assert go(did,path)==(0 if ok else 3)
        receipt=json.loads(path.read_text())
        assert receipt["checks"][0]["verified"] is ok and receipt["verified_this_run"]==int(ok)


def test_pdf_without_cairo(monkeypatch):
    monkeypatch.setitem(sys.modules,"cairo",None)
    report={"case_ref":"PDF","profiles":[],"evidence":[],"operations":[],"note":"Unicode 日本 (test)"}
    data,_=export(report,"pdf")
    assert data.startswith(b"%PDF-") and b"xref" in data and data.endswith(b"%%EOF\n")


def test_gravatar_only_retains_explicitly_visible_safe_social_links(monkeypatch):
    import hashlib
    monkeypatch.setenv("TRACEX_GRAVATAR_TOKEN","example-secret")
    address = "owner@example.org"
    hashed = hashlib.sha256(address.encode()).hexdigest()
    payload = {"hash":hashed, "profile_url":"https://gravatar.com/lab", "verified_accounts":[
        {"is_hidden":False,"url":"https://www.instagram.com/fieldlab/?tracking=x"},
        {"is_hidden":True,"url":"https://example.org/private"},
        {"url":"https://example.org/unknown"},
        {"is_hidden":False,"url":"https://example.org/"+hashed},
        {"is_hidden":False,"url":"javascript:alert(1)"}]}
    report = collect("gravatar",address,lambda req:httpx.Response(200,json=payload),"email")
    assert report["profiles"][0]["links"] == ["https://www.instagram.com/fieldlab/"]
    assert len(report["profiles"]) == 1 and hashed not in json.dumps(report)
