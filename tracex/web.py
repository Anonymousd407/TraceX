"""Single-user loopback API with expiring in-memory cases."""
import asyncio
import hmac
import secrets
import time
from contextlib import asynccontextmanager, suppress
from importlib.resources import files

from fastapi import Depends, FastAPI, HTTPException, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
from starlette.middleware.trustedhost import TrustedHostMiddleware

from . import __version__
from .engine import Engine
from .identifiers import identify
from .models import Review, Search, record_review
from .registry import matrix
from .reports import export
from .transport import Transport, http_client


class IdentifyInput(BaseModel):
    identifier: str = Field(min_length=1,max_length=320)
    region: str | None = None
    kind: str = "auto"


def make_app(engine=None):
    token = secrets.token_urlsafe(32)
    cases, tasks = {}, {}
    ttl = 1800
    def expire():
        for key, (stamp, _) in list(cases.items()):
            if time.monotonic() - stamp > ttl and key not in tasks:
                cases.pop(key)

    @asynccontextmanager
    async def lifespan(app):
        async def clean():
            while True:
                await asyncio.sleep(60)
                expire()
        async with http_client() as client:
            app.state.engine = engine or Engine(Transport(client))
            janitor = asyncio.create_task(clean())
            try:
                yield
            finally:
                janitor.cancel()
                with suppress(asyncio.CancelledError):
                    await janitor
                running = list(tasks.values())
                for task in running:
                    task.cancel()
                await asyncio.gather(*running,return_exceptions=True)
                cases.clear()

    app = FastAPI(title="TraceX", version=__version__, lifespan=lifespan,docs_url=None,redoc_url=None)
    # Pure ASGI avoids buffering unbounded bodies or spawning a task per response chunk.
    class Guard:
        def __init__(self, app):
            self.app = app

        async def __call__(self, scope, receive, send):
            if scope["type"] != "http":
                return await self.app(scope,receive,send)
            req = Request(scope)
            origin = req.headers.get("origin")
            if origin and origin != str(req.base_url).rstrip("/"):
                return await JSONResponse({"detail":"Cross-origin access denied."},403)(scope,receive,send)
            if req.headers.get("sec-fetch-site") == "cross-site":
                return await JSONResponse({"detail":"Cross-site access denied."},403)(scope,receive,send)
            if req.method in {"POST","PUT","PATCH"}:
                if req.headers.get("content-type","").split(";")[0] != "application/json":
                    return await JSONResponse({"detail":"JSON body required."},415)(scope,receive,send)
                body = bytearray()
                while True:
                    event = await receive()
                    if event["type"] == "http.disconnect":
                        return
                    body.extend(event.get("body",b""))
                    if len(body)>65536:
                        return await JSONResponse({"detail":"Request too large."},413)(scope,receive,send)
                    if not event.get("more_body"):
                        break
                async def replay():
                    return {"type":"http.request","body":bytes(body),"more_body":False}
                receive = replay
            async def secured(event):
                if event["type"]=="http.response.start":
                    event["headers"].extend([(b"cache-control",b"no-store"),(b"x-content-type-options",b"nosniff"),
                        (b"referrer-policy",b"no-referrer"),
                        (b"content-security-policy",b"default-src 'self'; object-src 'none'; base-uri 'none'; frame-ancestors 'none'; form-action 'self'")])
                await send(event)
            await self.app(scope,receive,secured)

    app.add_middleware(Guard)
    app.add_middleware(TrustedHostMiddleware,allowed_hosts=["127.0.0.1","localhost"])

    @app.exception_handler(RequestValidationError)
    async def invalid(_, exc):
        return JSONResponse({"detail":"Invalid input. Check the case reference, identifier, region and evidence fields."},422)

    async def authorized(req: Request):
        if not hmac.compare_digest(req.headers.get("x-tracex-token","").encode(),token.encode()):
            raise HTTPException(403,"Local session token required.")

    protected = [Depends(authorized)]
    assets = files("tracex").joinpath("static")

    @app.get("/",include_in_schema=False)
    async def home():
        return Response(assets.joinpath("index.html").read_bytes(),media_type="text/html")

    @app.get("/static/{name}",include_in_schema=False)
    async def asset(name:str):
        types = {"app.js":"text/javascript","style.css":"text/css"}
        if name not in types:
            raise HTTPException(404)
        return Response(assets.joinpath(name).read_bytes(),media_type=types[name])

    @app.get("/api/session")
    async def session():
        return {"token":token}

    @app.get("/api/providers",dependencies=protected)
    async def providers():
        return matrix()

    @app.post("/api/identify",dependencies=protected)
    async def identifier(body:IdentifyInput):
        try:
            return identify(body.identifier,body.region,body.kind).view()
        except ValueError as e:
            raise HTTPException(422,str(e)) from None

    @app.post("/api/cases",dependencies=protected,status_code=202)
    async def create(body:Search):
        expire()
        if len(tasks)>=3 or len(cases)>=64:
            raise HTTPException(429,"Case capacity reached. Finish or close a case.")
        eng=app.state.engine
        try:
            ident,report=eng.plan(body)
        except ValueError as e:
            raise HTTPException(422,str(e)) from None
        key=report["id"]
        cases[key]=(time.monotonic(),report)
        task=asyncio.create_task(eng.execute(body,ident,report))
        tasks[key]=task
        task.add_done_callback(lambda _: tasks.pop(key,None))
        return {"id":key}

    def case(key):
        expire()
        if key not in cases:
            raise HTTPException(404,"Case expired or closed.")
        report=cases[key][1]
        cases[key]=(time.monotonic(),report)
        return report

    @app.get("/api/cases/{key}",dependencies=protected)
    async def get_case(key:str):
        return case(key)

    @app.post("/api/cases/{key}/reviews",dependencies=protected)
    async def review(key:str,body:Review):
        report=case(key)
        try:
            record_review(report,body)
        except ValueError as e:
            raise HTTPException(409,str(e)) from None
        return report

    @app.delete("/api/cases/{key}",dependencies=protected,status_code=204)
    async def close_case(key:str):
        case(key)
        if task:=tasks.get(key):
            task.cancel()
            await asyncio.gather(task,return_exceptions=True)
        cases.pop(key,None)
        return Response(status_code=204)

    @app.get("/api/cases/{key}/export/{fmt}",dependencies=protected)
    async def download(key:str,fmt:str):
        report=case(key)
        if report["state"]=="running":
            raise HTTPException(409,"Collection is still running.")
        try:
            data,mime=export(report,fmt)
        except ValueError as e:
            raise HTTPException(422,str(e)) from None
        return Response(data,media_type=mime,headers={"Content-Disposition":f'attachment; filename="tracex-{key}.{fmt}"'})
    return app
