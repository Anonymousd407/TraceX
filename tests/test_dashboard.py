"""Run shipped dashboard handlers against the ASGI app with a Node DOM test double."""
import asyncio
import base64
import json
from importlib.util import find_spec
from pathlib import Path
import shutil

import httpx
import pytest

from tracex.engine import Engine
from tracex.transport import Transport
from tracex.web import make_app


def test_dashboard_case_lifecycle():
    if not shutil.which("node"):
        pytest.skip("Node.js is required to exercise the shipped dashboard JavaScript")

    async def run():
        called = []

        def profile_source(request):
            called.append((request.url.host, request.url.path))
            assert request.url.host == "api.github.com"
            if request.url.path == "/users/tracex-lab":
                return httpx.Response(200, json={
                    "login": "tracex-lab", "id": 11, "type": "Organization",
                    "html_url": "https://github.com/tracex-lab",
                })
            assert request.url.path == "/users/tracex-lab/social_accounts"
            return httpx.Response(200, json=[])

        async with httpx.AsyncClient(transport=httpx.MockTransport(profile_source)) as upstream:
            app = make_app(Engine(Transport(upstream, spacing=0)))
            async with app.router.lifespan_context(app), httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app), base_url="http://localhost"
            ) as client:
                formats = ["json", "csv"]
                if find_spec("cairo"):
                    formats.append("pdf")
                child = await asyncio.create_subprocess_exec(
                    "node", str(Path(__file__).with_name("dashboard_driver.cjs")), *formats,
                    stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE
                )
                try:
                    async with asyncio.timeout(20):
                        while line := await child.stdout.readline():
                            req = json.loads(line)
                            response = await client.request(req["method"], req["path"],
                                                            headers=req.get("headers"), content=req.get("body"))
                            reply = {"seq": req["seq"], "status": response.status_code,
                                     "body": base64.b64encode(response.content).decode("ascii")}
                            child.stdin.write(json.dumps(reply).encode() + b"\n")
                            await child.stdin.drain()
                        assert await child.wait() == 0, (await child.stderr.read()).decode()
                finally:
                    if child.returncode is None:
                        child.kill()
                        await child.wait()
        assert called == [("api.github.com", "/users/tracex-lab"), ("api.github.com", "/users/tracex-lab/social_accounts")]

    asyncio.run(run())
