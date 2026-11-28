"""HTTPS transport with origin-scoped scheduling and bounded JSON decoding."""
import asyncio
from dataclasses import replace
import errno
import json
import re
import time
import socket
import ssl
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime

import httpx

from . import __version__
from .models import Outcome
from .network import NetworkConfig


class Failure(Exception):
    def __init__(self, outcome, reason, status=None, api_error=False, *, transient=False):
        super().__init__(reason)
        self.outcome, self.reason, self.status = outcome, reason, status
        self.api_error = api_error
        self.transient = transient


def connection_reason(error):
    while error is not None:
        if isinstance(error, socket.gaierror):
            return "DNS resolution failed."
        if isinstance(error, PermissionError):
            return "Network access denied by the operating system."
        if isinstance(error, ssl.SSLError):
            return "TLS negotiation or certificate validation failed."
        error = error.__cause__ or error.__context__
    return "DNS, TLS or network connection failed."


def cooldown(headers):
    retry = headers.get("retry-after")
    if retry:
        try:
            return max(1, int(retry))
        except ValueError:
            try:
                return max(1, (parsedate_to_datetime(retry) - datetime.now(timezone.utc)).total_seconds())
            except (ValueError, TypeError, OverflowError):
                pass
    reset = headers.get("x-ratelimit-reset") or headers.get("ratelimit-reset", "")
    try:
        stamp = float(reset) if reset.isdigit() else datetime.fromisoformat(reset).timestamp()
        return max(1, stamp - time.time())
    except (ValueError, OverflowError):
        return 60


def transient_connection(error):
    # Dual-stack connection attempts can expose their OS failures as an exception group.
    pending = [error]
    seen = set()
    transient = isinstance(error, (httpx.ReadError, httpx.WriteError, httpx.RemoteProtocolError))
    while pending:
        cause = pending.pop()
        if id(cause) in seen:
            continue
        seen.add(id(cause))
        if isinstance(cause, (ssl.SSLError, PermissionError)):
            return False
        if isinstance(cause, socket.gaierror):
            if cause.errno != socket.EAI_AGAIN:
                return False
            transient = True
        elif isinstance(cause, OSError) and cause.errno in {
                errno.ECONNRESET, errno.ECONNREFUSED, errno.ETIMEDOUT, errno.ECONNABORTED, errno.EPIPE}:
            transient = True
        if isinstance(cause, BaseExceptionGroup):
            pending.extend(cause.exceptions)
        inner = cause.__cause__ or cause.__context__
        if inner is not None:
            pending.append(inner)
    return transient


class AttemptTrace:
    """Collect phase durations only. HTTP core's event info can contain headers and sockets."""
    def __init__(self):
        self.active = "request_start"
        self.failed = None
        self.started = {}
        self.durations = {}
        self.sent_at = None
        self.status = None

    async def event(self, event, info):
        _, stage, action = event.rsplit(".", 2)
        now = time.monotonic()
        if action == "started":
            if stage == "response_closed" and self.started and asyncio.current_task().cancelling() and not self.failed:
                self.failed = self.active
            self.active = stage
            self.started[stage] = now
        elif action in {"complete", "failed"}:
            start = self.started.pop(stage, None)
            if start is not None:
                self.durations[stage] = self.durations.get(stage, 0) + now - start
            if action == "failed" and self.failed is None:
                self.failed = stage
            self.active = next(reversed(self.started), "request_processing")

    @property
    def phase(self):
        return self.failed or self.active

    def summary(self, origin, attempt, outcome):
        now = time.monotonic()
        times = self.durations.copy()
        for stage, start in self.started.items():
            times[stage] = times.get(stage, 0) + now - start
        return dict(origin=origin, attempt=attempt, outcome=str(outcome), http_status=self.status,
                    phase="complete" if outcome == "OK" else self.phase, seconds=round(now-self.sent_at, 3),
                    phase_seconds={k: round(v, 3) for k, v in times.items()})


class Transport:
    def __init__(self, client, concurrency=None, spacing=None, timeout=None, *, config=None):
        self.client = client
        self.config = config or NetworkConfig.load()
        if concurrency is not None:
            self.config = replace(self.config, concurrency=concurrency)
        if timeout is not None:
            self.config = replace(self.config, request_timeout=timeout)
        self.slots = asyncio.Semaphore(self.config.concurrency)
        self.locks = {}
        self.next_start = {}
        self.cooldowns = {}
        self.spacing = spacing

    def defer(self, origin, seconds):
        self.cooldowns[origin] = max(self.cooldowns.get(origin, 0), time.monotonic() + seconds)

    async def get(self, origin, path, *, retry=True, on_attempt=None, **options):
        retries = self.config.retries if retry and options.get("read_form") is None and options.get("read_json") is None else 0
        for attempt in range(1, retries + 2):
            trace = AttemptTrace()
            outcome = "CANCELLED"
            try:
                data = await self._get_once(origin, path, trace=trace, **options)
                outcome = "OK"
                return data
            except Failure as exc:
                outcome = exc.outcome
                if (attempt > retries or not exc.transient or self.cooldowns.get(origin, 0) > time.monotonic()):
                    raise
            finally:
                if on_attempt is not None and trace.sent_at is not None:
                    on_attempt(trace.summary(origin, attempt, outcome))
            # All capacity and origin locks have been released before this wait.
            await asyncio.sleep(0.5 * 2 ** (attempt - 1))

    async def _get_once(self, origin, path, *, trace, params=None, headers=None, on_send=None, response_format="json", read_form=None, read_json=None):
        if not path.startswith("/") or path.startswith("//") or "://" in path:
            raise ValueError("Invalid provider path.")
        if read_json is not None and ((origin, path) != ("https://api.tavily.com", "/search") or read_form is not None):
            raise ValueError("Unsupported read-only JSON endpoint.")
        if read_form is not None and (origin, path, read_form.get("method")) not in {
            ("https://api.vk.com", "/method/groups.getById", None),
            ("https://www.flickr.com", "/services/rest/", "flickr.people.findByUsername"),
            ("https://www.flickr.com", "/services/rest/", "flickr.people.getInfo"),
        }:
            raise ValueError("Unsupported read-only form endpoint.")
        lock = self.locks.setdefault(origin, asyncio.Lock())
        async with lock:
            remaining = self.cooldowns.get(origin, 0) - time.monotonic()
            if remaining > 0:
                raise Failure(Outcome.RATE_LIMITED, f"Provider cooldown active for {int(remaining)+1}s.")
            await asyncio.sleep(max(0, self.next_start.get(origin, 0) - time.monotonic()))
            async with self.slots:
                remaining = self.cooldowns.get(origin, 0) - time.monotonic()
                if remaining > 0:
                    raise Failure(Outcome.RATE_LIMITED, f"Provider cooldown active for {int(remaining)+1}s.")
                spacing = self.spacing
                if spacing is None:
                    spacing = {"https://api.chess.com": 2.0, "https://keybase.io": 2.0}.get(origin, 1.0)
                self.next_start[origin] = time.monotonic() + spacing
                try:
                    seconds = self.config.request_timeout
                    request_timeout = httpx.Timeout(seconds, connect=min(seconds, self.config.connect_timeout),
                                                    read=min(seconds, self.config.read_timeout))
                    trace.sent_at = time.monotonic()
                    async with asyncio.timeout(seconds):
                        if on_send:
                            on_send()
                        method = "GET" if read_form is None and read_json is None else "POST"
                        async with self.client.stream(method, origin + path, params=params, data=read_form, json=read_json,
                                                      headers=headers, timeout=request_timeout, extensions={"trace": trace.event}, follow_redirects=False) as response:
                            trace.status = response.status_code
                            return await self._decode(origin, response, response_format)
                except httpx.ConnectTimeout:
                    raise Failure(Outcome.TIMEOUT, f"Connection timed out during {trace.phase}.", transient=True) from None
                except httpx.ReadTimeout:
                    raise Failure(Outcome.TIMEOUT, f"Provider read timed out during {trace.phase}.", transient=True) from None
                except (httpx.TimeoutException, TimeoutError):
                    raise Failure(Outcome.TIMEOUT, f"Request exceeded the {seconds:g}s budget during {trace.phase}.", transient=True) from None
                except httpx.RequestError as error:
                    raise Failure(Outcome.PROVIDER_UNAVAILABLE, connection_reason(error), transient=transient_connection(error)) from None

    async def _decode(self, origin, response, response_format="json"):
        code = response.status_code
        h = response.headers
        remaining = h.get("x-ratelimit-remaining", h.get("ratelimit-remaining"))
        limited = code == 429 or (code == 403 and (remaining == "0" or "retry-after" in h))
        if limited or remaining == "0":
            delay = cooldown(h)
            self.cooldowns[origin] = time.monotonic() + delay
            if limited:
                raise Failure(Outcome.RATE_LIMITED, f"Provider requested a cooldown of {int(delay)}s.", code)
        if code == 401:
            raise Failure(Outcome.AUTHENTICATION_REQUIRED, "Provider requires valid credentials.", code)
        if origin == "https://api.tavily.com" and code in (432, 433):
            self.defer(origin, cooldown(h))
            raise Failure(Outcome.RATE_LIMITED, "The search service reports that its usage allowance has been reached.", code)
        if (code == 400 and origin == "https://public.api.bsky.app" and
                response.request.url.path == "/xrpc/app.bsky.actor.getProfile" and
                h.get("content-type", "").split(";")[0].strip().lower() == "application/json"):
            body = await self._json(response)
            if isinstance(body, dict):
                if body.get("error") == "InvalidRequest" and body.get("message") == "Profile not found":
                    raise Failure(Outcome.NOT_FOUND, "Bluesky could not resolve a public profile for the supplied handle.", code)
                if body.get("error") in ("AccountDeactivated", "AccountTakedown"):
                    raise Failure(Outcome.PROVIDER_UNAVAILABLE, "Bluesky reports that this account is deactivated or suspended.", code)
        if code in (400, 403) and origin in {"https://www.googleapis.com", "https://graph.facebook.com",
                                             "https://graph.instagram.com", "https://graph.threads.com"}:
            data = await self._json(response)
            error = data.get("error", {}) if isinstance(data, dict) else {}
            if isinstance(error, dict):
                reasons = {entry.get("reason") for entry in error.get("errors", []) if isinstance(entry, dict)}
                if reasons & {"quotaExceeded", "dailyLimitExceeded", "rateLimitExceeded", "userRateLimitExceeded"} or error.get("code") in (4, 17, 32, 613):
                    self.cooldowns[origin] = time.monotonic() + cooldown(h)
                    raise Failure(Outcome.RATE_LIMITED, "Provider quota or rate limit reached.", code)
                if reasons & {"keyInvalid", "accessNotConfigured", "forbidden"} or error.get("code") in (10, 190, 200):
                    raise Failure(Outcome.AUTHENTICATION_REQUIRED, "Provider rejected the credential or its permissions.", code)
        if code == 400 and origin == "https://api.telegram.org":
            body = await self._json(response)
            if isinstance(body, dict) and body.get("description") == "Bad Request: chat not found":
                raise Failure(Outcome.POSSIBLE_MATCH, "The bot could not resolve a public channel with that username.", code)
        if code == 403 and origin in {"https://api.tavily.com", "https://people.googleapis.com", "https://api.kick.com", "https://api.twitch.tv",
                                      "https://api.vimeo.com", "https://api.tumblr.com", "https://api.dailymotion.com",
                                      "https://api.soundcloud.com", "https://api.steampowered.com", "https://businessapi.snapchat.com", "https://api.linkedin.com",
                                      "https://api.x.com", "https://graph.threads.com"}:
            raise Failure(Outcome.AUTHENTICATION_REQUIRED, "Provider denied this credential access to the selected operation.", code)
        if code == 403:
            raise Failure(Outcome.ERROR, "Provider denied access.", code)
        if code == 404:
            try:
                document = await self._json(response)
                message = document.get("error") or document.get("message") if isinstance(document, dict) else None
                if isinstance(message, dict):
                    message = message.get("type") or message.get("message")
                api_error = isinstance(message, str) and bool(re.fullmatch(
                    r"(?:not[ _]found|record not found|(?:user|account|organization|workspace|profile|player)\b.{0,100} not found)\.?",
                    message, re.IGNORECASE))
                if origin == "https://api.x.com":
                    api_error = isinstance(document, dict) and any(
                        isinstance(e, dict) and e.get("resource_type") == "user" and e.get("title") == "Not Found Error"
                        for e in document.get("errors", []))
                if origin == "https://framatube.org":
                    api_error = (response.request.url.path.startswith("/api/v1/video-channels/")
                                 and isinstance(document, dict) and any(isinstance(document.get(key), str)
                                     and document[key].rstrip(".").casefold() == "video channel not found"
                                     for key in ("error", "detail", "title")))
                if origin == "https://qiita.com":
                    api_error = isinstance(document, dict) and document.get("type") == "not_found"
            except Failure:
                api_error = False
            raise Failure(Outcome.NOT_FOUND, "No public resource at the queried locator.", code, api_error)
        if code in {408, 502, 503, 504} and h.get("retry-after"):
            self.defer(origin, cooldown(h))
        if code == 408:
            raise Failure(Outcome.TIMEOUT, "Upstream returned a request timeout.", code, transient=True)
        if code >= 500:
            raise Failure(Outcome.PROVIDER_UNAVAILABLE, "Upstream service unavailable.", code, transient=code in {502, 503, 504})
        if code != 200:
            raise Failure(Outcome.ERROR, f"Unexpected HTTP status {code}.", code)
        if response_format == "xml":
            mime = h.get("content-type", "").partition(";")[0].strip().lower()
            if mime not in {"application/atom+xml", "application/xml", "text/xml"}:
                raise Failure(Outcome.ERROR, "Expected a public XML feed.", code)
            try:
                return (await self._body(response)).decode("utf-8")
            except UnicodeDecodeError:
                raise Failure(Outcome.ERROR, "Invalid XML feed encoding.", code) from None
        if response_format == "html":
            if h.get("content-type", "").partition(";")[0].strip().lower() != "text/html":
                raise Failure(Outcome.ERROR, "Expected a public HTML profile page.", code)
            try:
                return (await self._body(response)).decode("utf-8")
            except UnicodeDecodeError:
                raise Failure(Outcome.ERROR, "Invalid public page encoding.", code) from None
        return await self._json(response)

    async def _body(self, response):
        body = bytearray()
        async for chunk in response.aiter_bytes(chunk_size=16384):
            body.extend(chunk)
            if len(body) > 512 * 1024:
                raise Failure(Outcome.ERROR, "Provider response exceeded the size limit.", response.status_code)
        return body

    async def _json(self, response):
        body = await self._body(response)
        try:
            return json.loads(body)
        except (ValueError, RecursionError):
            raise Failure(Outcome.ERROR, "Provider returned invalid JSON.", response.status_code)


def denied_network_sockets():
    """A denied socket cannot reach DNS. Leave other failures to the HTTP transport."""
    denied = None
    for family in (socket.AF_INET, socket.AF_INET6):
        try:
            with socket.socket(family, socket.SOCK_STREAM):
                return None
        except PermissionError as exc:
            denied = exc
        except OSError as exc:
            if exc.errno not in {errno.EAFNOSUPPORT, errno.EPROTONOSUPPORT}:
                return None
    return denied


def http_client():
    denied = denied_network_sockets()

    async def check_permission(request):
        raise httpx.ConnectError("The operating system denied network socket creation.", request=request) from denied

    hooks = {"request": [check_permission]} if denied is not None else {}
    return httpx.AsyncClient(timeout=NetworkConfig().request_timeout, trust_env=False, event_hooks=hooks,
                             headers={"User-Agent": f"TraceX/{__version__} (authorized public profile lookup)",
                                      "Accept": "application/json"})
