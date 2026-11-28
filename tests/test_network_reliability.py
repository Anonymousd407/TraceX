import asyncio
import errno
import json
import socket
import ssl
from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest

from tracex import cli, registry, verify_live
from tracex.engine import Engine
from tracex.models import Outcome, Search
from tracex.network import NetworkConfig
from tracex.providers.base import Adapter
from tracex.transport import Failure, Transport


def test_network_settings_reach_cli_and_transport(monkeypatch):
    monkeypatch.setenv("TRACEX_REQUEST_TIMEOUT", "29")
    monkeypatch.setenv("TRACEX_CONCURRENCY", "5")
    args = cli.parser().parse_args(["search", "--request-timeout", "27", "--connect-timeout", "12",
                                    "--read-timeout", "19", "--investigation-timeout", "100", "--retries", "1"])
    settings = NetworkConfig.load(args)
    assert settings == NetworkConfig(12, 19, 27, 100, 5, 1)
    async def run():
        def respond(req):
            assert req.extensions["timeout"] == {"connect":12,"read":19,"write":27,"pool":27}
            return httpx.Response(200, json={})
        async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
            assert await Transport(client, config=settings).get("https://example.org", "/") == {}
    asyncio.run(run())


@pytest.mark.parametrize("field,value", [("RETRIES","4"), ("CONCURRENCY","0"), ("CONNECT_TIMEOUT","nan"),
                                        ("READ_TIMEOUT","inf"), ("REQUEST_TIMEOUT","-1"), ("INVESTIGATION_TIMEOUT","abc")])
def test_invalid_network_settings_fail_before_requests(field, value, monkeypatch):
    monkeypatch.setenv("TRACEX_"+field,value)
    with pytest.raises(ValueError):
        NetworkConfig.load()


def test_get_retries_exponentially_without_holding_capacity(monkeypatch):
    async def run():
        backoff, attempts = [], []
        replies = iter([502, 504, 200])
        def respond(req):
            return httpx.Response(next(replies), json={"ok": True})
        async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
            t = Transport(client, concurrency=1, spacing=0)
            async def sleep(delay):
                if delay:
                    assert not t.slots.locked() and not t.locks["https://example.org"].locked()
                    backoff.append(delay)
            monkeypatch.setattr(asyncio,"sleep",sleep)
            assert await t.get("https://example.org","/ok",on_attempt=attempts.append) == {"ok":True}
        assert backoff == [0.5,1.0]
        assert [a["attempt"] for a in attempts] == [1,2,3]
        assert [a["http_status"] for a in attempts] == [502,504,200]
    asyncio.run(run())


@pytest.mark.parametrize("case,calls", [("tls",1),("denied",1),("nxdomain",1),("quota",1),("retry-after",1),
                                       ("auth",1),("schema",1),("post",1),("reset",3),("dns-temporary",3),("group-reset",3),("group-cert",1)])
def test_retry_boundary(case, calls, monkeypatch):
    original_sleep = asyncio.sleep
    async def no_wait(_):
        await original_sleep(0)
    monkeypatch.setattr(asyncio,"sleep",no_wait)
    async def run():
        seen=[]
        def respond(req):
            seen.append(req)
            causes = {"tls":ssl.SSLCertVerificationError("private certificate details"), "denied":PermissionError(errno.EPERM,"denied"),
                      "nxdomain":socket.gaierror(socket.EAI_NONAME,"missing"), "reset":ConnectionResetError(errno.ECONNRESET,"reset"),
                      "dns-temporary":socket.gaierror(socket.EAI_AGAIN,"temporary")}
            causes["group-reset"] = ExceptionGroup("address attempts",[causes["reset"],OSError(errno.ENETUNREACH,"unreachable")])
            causes["group-cert"] = ExceptionGroup("address attempts",[causes["reset"],causes["tls"]])
            if case in causes:
                raise httpx.ConnectError("private upstream detail",request=req) from causes[case]
            if case == "schema":
                return httpx.Response(200,content=b"invalid")
            code = {"quota":429, "retry-after":503, "auth":401, "post":502}[case]
            return httpx.Response(code,headers={"Retry-After":"30"} if case in {"quota","retry-after"} else {})
        async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
            t = Transport(client,spacing=0)
            with pytest.raises(Failure) as fault:
                if case=="post":
                    await t.get("https://api.vk.com","/method/groups.getById",read_form={"group_ids":"public"})
                else:
                    await t.get("https://example.org","/")
            assert "private" not in fault.value.reason
            if case in {"quota","retry-after"}:
                with pytest.raises(Failure,match="cooldown"):
                    await t.get("https://example.org","/")
        assert len(seen)==calls
    asyncio.run(run())


@pytest.mark.parametrize("stage", ["connect_tcp","start_tls","receive_response_body","response_closed"])
def test_deadline_keeps_first_failed_phase_during_cleanup(stage):
    async def run():
        attempts=[]
        async def respond(req):
            trace=req.extensions["trace"]
            await trace("connection."+stage+".started", {"headers":[("Authorization","private-token")]})
            try:
                await asyncio.Future()
            except asyncio.CancelledError:
                await trace("connection."+stage+".failed", {})
                if stage != "response_closed":
                    await trace("http11.response_closed.started", {})
                    await trace("http11.response_closed.complete", {})
                raise
        async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
            t = Transport(client,spacing=0,timeout=.025)
            with pytest.raises(Failure) as exc:
                await t.get("https://example.org","/",retry=False,on_attempt=attempts.append)
        assert exc.value.outcome == Outcome.TIMEOUT and stage in exc.value.reason
        assert attempts[0]["phase"] == stage and attempts[0]["phase_seconds"][stage] > 0
        assert "private-token" not in json.dumps(attempts)
    asyncio.run(run())


def test_provider_concurrency_and_shared_deadline_preserve_fast_results():
    async def run():
        active=peak=0
        finished=[]
        async def lookup(ctx,value):
            nonlocal active,peak
            active += 1
            peak = max(peak,active)
            try:
                if ctx.id=="slow":
                    await asyncio.Future()
                else:
                    await asyncio.sleep(0)
                    ctx.outcome(Outcome.NOT_FOUND,"Scoped negative.")
            finally:
                active -= 1
        adapters={p:Adapter(p,"https://"+p+".example","control",lookup) for p in ("slow","fast","next")}
        engine=Engine(Transport(None,config=NetworkConfig(concurrency=2,investigation_timeout=.06)),adapters=adapters)
        req=Search(identifier="FieldLab",providers=list(adapters),case_ref="test",authorized=True)
        ident, report=engine.plan(req)
        await engine.execute(req,ident,report,on_complete=lambda p,n: finished.append(p))
        assert peak==2 and active==0 and finished==["fast","next","slow"]
        assert report["state"]=="partial" and report["coverage"]["completed"]==3 and not report["pending"]
    asyncio.run(run())


def test_verifier_saves_fast_receipt_while_slow_provider_is_running(tmp_path,monkeypatch):
    async def run():
        fast_done=asyncio.Event()
        async def check(engine,adapter,kind,directory):
            if adapter.id=="telegram-public":
                async with asyncio.timeout(.5):
                    await fast_done.wait()
                assert (directory/"bitbucket-username.receipt.json").exists()
            else:
                fast_done.set()
            return dict(provider=adapter.id,kind=kind,result="INCONCLUSIVE",operations=[],verified=False)
        async def resolve(host,timeout):
            return {"status":"resolved"}
        monkeypatch.setattr(verify_live,"check",check)
        monkeypatch.setattr(verify_live,"resolve",resolve)
        args=SimpleNamespace(output=tmp_path,provider=["telegram-public","bitbucket"],concurrency=2,audit_dependencies=False)
        assert await verify_live.verify(args)==2
        j=json.loads(next(tmp_path.glob("*/receipt.json")).read_text())
        assert [r["provider"] for r in j["checks"]]==args.provider and j["network_settings"]["concurrency"]==2
    asyncio.run(run())


def test_current_health_and_cumulative_proof_are_independent():
    view=registry.matrix()
    rows={r["platform_id"]:r for r in view["catalog"]}
    assert view["stats"]["latest_verified"] == 1 and view["stats"]["live_verified"] == 27
    assert view["latest_run"]["verified_operations"] == view["latest_run"]["operations"] == 1
    assert rows["linkedin-search"]["latest_health"] == {"name": "VERIFIED"}
    for pid in ("bluesky", "youtube-feed", "youtube-video-author"):
        assert rows[pid]["live_verified"] and rows[pid]["latest_health"] == {}


def test_new_completed_receipt_and_invalid_receipt_on_disk(tmp_path):
    parent=registry.DEFAULT_HOST_RUNS/"20261129T090000Z-abcd"
    parent.mkdir(parents=True)
    path=parent/"receipt.json"
    check=dict(provider="youtube-feed",kind="username",result="TIMEOUT",verified=False,queried=True,
               operations=[{"outcome":"TIMEOUT"}])
    receipt=dict(tool_version="0.4.0",finished_at="2026-11-29T09:05:00+00:00",checks=[check],
                 verified_providers=[],counts={"TIMEOUT":1})
    path.write_text(json.dumps(receipt))
    view=registry.matrix()
    assert view["stats"]["live_verified"]==27 and view["stats"]["latest_verified"]==0
    assert view["latest_run"]["operations"]==1
    receipt["counts"]={"VERIFIED":1}
    path.write_text(json.dumps(receipt))
    assert registry.matrix()["latest_run"]["ignored_receipts"]==1
    with pytest.raises(ValueError):
        registry.matrix(path)


def test_network_diagnostic_keeps_routes_independent(monkeypatch,capsys):
    from tracex import network_diagnostics
    from test_provider_refresh import X_EMBED
    async def resolver(host,timeout):
        return {"host":host,"status":"resolved"}
    def respond(req):
        if req.url.host=="t.me":
            raise httpx.ConnectTimeout("private diagnostic information",request=req)
        post=cli.PUBLICATION_CONTROLS["x-post"]
        body=json.loads(json.dumps(X_EMBED).replace("FieldLab","Interior").replace("status/42","status/"+post))
        return httpx.Response(200,json=body)
    monkeypatch.setattr(network_diagnostics,"resolve",resolver)
    monkeypatch.setattr(cli,"http_client",lambda: httpx.AsyncClient(transport=httpx.MockTransport(respond)))
    assert cli.main(["network-diagnostic","--json"])==3
    raw=capsys.readouterr().out
    j=json.loads(raw)
    rows={r["provider"]:r for r in j["providers"]}
    assert rows["telegram-public"]["result"]=="TIMEOUT" and rows["x-post"]["result"]=="VERIFIED"
    assert [a["source"] for a in rows["telegram-public"]["attempts"]]==["https://t.me/telegram","https://t.me/s/telegram"]
    assert "private diagnostic information" not in raw


def test_optional_report_images_respect_remaining_investigation_budget():
    from tracex.report_images import collect_images
    async def run():
        calls=[]
        async def respond(req):
            calls.append(req)
            await asyncio.Future()
        rows=[{"provider":"github","image_url":f"https://avatars.githubusercontent.com/u/{i}"} for i in range(3)]
        async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
            loop=asyncio.get_running_loop()
            assert await collect_images(rows,client,cutoff=loop.time()-1)=={} and not calls
            assert await collect_images(rows,client,cutoff=loop.time()+.02,concurrency=1)=={}
            assert len(calls)==1
    asyncio.run(run())
