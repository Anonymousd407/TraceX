import asyncio
import csv
import io
import json
import stat

import httpx
import pytest

from tracex.cli import main
from tracex.engine import Engine
from tracex.models import Search
from tracex.reports import export, save
from tracex.transport import Transport, Failure
from tracex.web import make_app


def test_cli_private_input_exports_and_case_boundaries(tmp_path,capsys,monkeypatch):
    phone="+12025550142"
    evidence=tmp_path/"input.json"
    evidence.write_text(json.dumps({"case_ref":"C1","associations":[{"identifier":phone,"platform":"github",
        "handle":"a-team","reference":"statement-1"}]}))
    out=tmp_path/"case.json"
    args=["search","-","--authorized","--case","C1","--local-only","--associations",str(evidence),"--export",str(out)]
    monkeypatch.setattr("sys.stdin",io.StringIO(phone+"\n"))
    assert main(args)==0
    msg=capsys.readouterr()
    data=out.read_bytes()
    assert phone not in msg.out+msg.err+data.decode()
    assert stat.S_IMODE(out.stat().st_mode)==0o600
    rep=json.loads(data)
    assert rep["profiles"][0]["handle"]=="a-team" and rep["coverage"]["queried"]==0
    with pytest.raises(FileExistsError):
        save(rep,out)
    assert out.read_bytes()==data
    monkeypatch.setattr("sys.stdin",io.StringIO(phone+"\n"))
    args[args.index("C1")]="C2"
    assert main(args)==1 and "same case_ref" in capsys.readouterr().err


def test_catalog_from_cli(capsys):
    assert main(["catalog","quora","--json"])==0
    data=json.loads(capsys.readouterr().out)
    assert data["catalog"][0]["status"]=="catalog_only"
    assert data["stats"]["implemented"]==59


def test_incompatible_username_provider_never_prints_phone(capsys):
    phone = "+12025550142"
    assert main(["search",phone,"--authorized","--case","C","--provider","bluesky"]) == 3
    output = capsys.readouterr()
    assert phone not in output.out + output.err and "UNSUPPORTED_IDENTIFIER" in output.err


def test_csv_and_pdf_evidence_exports():
    req=Search(identifier="A+test@example.org",authorized=True,case_ref="REPORT",providers=[],
               associations=[dict(identifier="another@example.org",platform="x",handle="example",reference="org")])
    engine=Engine(None)
    ident,rep=engine.plan(req)
    asyncio.run(engine.execute(req,ident,rep))
    csv_bytes,mime=export(rep,"csv")
    rows=list(csv.DictReader(io.StringIO(csv_bytes.decode())))
    assert mime=="text/csv" and rows[0]["record_type"]=="case"
    assert json.loads(rows[1]["details_json"])["outcome"]=="NOT_FOUND"
    pytest.importorskip("cairo")
    pdf,mime=export(rep,"pdf")
    assert pdf.startswith(b"%PDF-") and b"%%EOF" in pdf and mime=="application/pdf"


def test_api_auth_origin_size_status_and_lifecycle():
    async def run():
        app=make_app(Engine(None))
        async with app.router.lifespan_context(app), httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app),base_url="http://localhost") as client:
            assert (await client.get("/api/providers")).status_code==403
            assert (await client.get("/api/session",headers={"Host":"untrusted.invalid"})).status_code==400
            assert (await client.get("/api/session",headers={"Origin":"https://untrusted.invalid"})).status_code==403
            token=(await client.get("/api/session")).json()["token"]
            client.headers["X-TraceX-Token"]=token
            assert (await client.post("/api/identify",json={"identifier":"+12025550142"})).json()["kind"]=="phone"
            assert (await client.post("/api/cases",json={"identifier":"example","case_ref":"C"})).status_code==422
            assert (await client.post("/api/cases",content="x"*66000,headers={"Content-Type":"application/json"})).status_code==413
            body={"identifier":"A+case@example.org","case_ref":"C","providers":[],"authorized":True}
            res=await client.post("/api/cases",json=body)
            assert res.status_code==202
            url="/api/cases/"+res.json()["id"]
            await asyncio.sleep(.01)
            rep=(await client.get(url)).json()
            assert rep["state"]=="complete" and "A+case" not in json.dumps(rep)
            res=await client.get(url+"/export/json")
            assert res.json()==rep and res.headers["cache-control"]=="no-store"
            res=await client.post(url+"/reviews",json={"provider":"github","account_id":"1","decision":"verified",
                "proof_reference":"proof","reviewer":"analyst"})
            assert res.status_code==409
            assert (await client.delete(url)).status_code==204
            assert (await client.get(url)).status_code==404
    asyncio.run(run())


def test_oversize_drop_and_timeout_classification():
    async def run():
        async def respond(req):
            if req.url.path=="/slow":
                raise httpx.ReadTimeout("sensitive information",request=req)
            return httpx.Response(200,content=b"x"*600000)
        async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as http:
            transport=Transport(http,spacing=0)
            for path,expected in [("/large","ERROR"),("/slow","TIMEOUT")]:
                with pytest.raises(Failure) as err:
                    await transport.get("https://fake.test",path)
                assert err.value.outcome==expected and "sensitive information" not in err.value.reason
    asyncio.run(run())


def test_one_failed_source_does_not_cancel_public_profile(monkeypatch):
    monkeypatch.delenv("TRACEX_MASTODON_TOKEN",raising=False)
    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(lambda _:httpx.Response(200,json={
            "username":"sample","player_id":5,"url":"https://www.chess.com/member/sample"}))) as http:
            engine=Engine(Transport(http,spacing=0))
            req=Search(identifier="sample",providers=["mastodon","chess-com"],case_ref="C",authorized=True)
            ident,rep=engine.plan(req)
            await engine.execute(req,ident,rep)
            assert rep["coverage"]["queried"]==1 and rep["state"]=="partial" and len(rep["profiles"])==1
    asyncio.run(run())
