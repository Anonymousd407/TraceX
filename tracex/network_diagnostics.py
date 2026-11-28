"""Independent network diagnostics using fixed public verification controls."""
import asyncio
import json
import shutil
import socket
import sys
import time
from dataclasses import asdict
from urllib.parse import urlsplit

from .models import Search, now
from .registry import ADAPTERS
from .terminal import Terminal


DIAGNOSTIC_PROVIDERS = ("telegram-public", "x-post", "bluesky", "chess-com", "dev-community", "lichess", "nairaland",
                        "peertube", "qiita", "roblox", "stack-overflow", "wikidata-social", "youtube-feed")


def socket_status():
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM):
            return "available"
    except OSError as exc:
        return f"{type(exc).__name__} (errno {exc.errno})"


async def resolve(host, timeout):
    """Bound the Kali system resolver probe, including wait and process cleanup."""
    start = time.monotonic()
    binary = shutil.which("getent")
    if not binary:
        return {"host": host, "status": "getent unavailable"}
    try:
        proc = await asyncio.create_subprocess_exec(binary, "ahosts", host, stdout=asyncio.subprocess.PIPE,
                                                    stderr=asyncio.subprocess.DEVNULL)
    except OSError as exc:
        return {"host": host, "status": f"resolver unavailable (errno {exc.errno})"}
    try:
        async with asyncio.timeout(timeout):
            stdout, _ = await proc.communicate()
        addresses = {line.split()[0] for line in stdout.splitlines() if line.split()}
        status = "resolved" if proc.returncode == 0 and addresses else "resolution failed"
    except TimeoutError:
        status = "DNS timeout"
    finally:
        if proc.returncode is None:
            try:
                proc.kill()
            except ProcessLookupError:
                pass
            await proc.wait()
    return {"host": host, "status": status, "seconds": round(time.monotonic()-start, 3)}


async def diagnose(args, engine):
    from .cli import PUBLICATION_CONTROLS
    from .verify_live import NAMES, PINNED_IDS, PUBLIC_TARGETS, classify, positive

    providers = list(dict.fromkeys(args.provider or ("telegram-public", "x-post")))
    hosts = sorted({urlsplit(origin).hostname for pid in providers
                    for origin in (ADAPTERS[pid].origin, *ADAPTERS[pid].public_aliases)})

    async def probe(pid):
        post = PUBLICATION_CONTROLS.get(pid)
        kind = ADAPTERS[pid].kind
        target = NAMES[pid] if kind == "name" else PUBLIC_TARGETS[pid]
        req = Search(identifier=target, kind=kind, case_ref="network-diagnostic", authorized=True,
                     providers=[pid], x_post_id=post, include_activity=pid == "youtube-feed")
        ident, report = engine.plan(req)
        await engine.execute(req, ident, report)
        expected = "Q8288" if pid == "wikidata-social" else PINNED_IDS.get(pid)
        verified = positive(ADAPTERS[pid], ident, report, expected, publication_id=post)
        return dict(provider=pid, result=classify(report["operations"], verified, bool(report["queried_providers"])),
                    operations=report["operations"], attempts=report.get("network_attempts", []))

    dns_slots = asyncio.Semaphore(engine.config.concurrency)

    async def dns_probe(host):
        async with dns_slots:
            return await resolve(host, min(8, engine.config.connect_timeout, engine.deadline))

    start = now()
    dns, routes = await asyncio.gather(
        asyncio.gather(*(dns_probe(host) for host in hosts)),
        asyncio.gather(*(probe(pid) for pid in providers)))
    result = dict(started_at=start, finished_at=now(), settings=asdict(engine.config),
                  inet_socket=socket_status(), dns=dns, providers=routes)
    if args.json:
        print(json.dumps(result, indent=2))
    else:
        out = Terminal(sys.stdout, getattr(args, "no_color", False))
        out.line("Local IPv4 socket  " + result["inet_socket"])
        out.table(["SYSTEM DNS", "RESULT"], [[r["host"], r["status"]] for r in dns])
        for row in routes:
            out.line(row["provider"] + "  " + row["result"])
            for attempt in row["attempts"]:
                out.line(f"  {attempt.get('source', attempt['origin'])}  {attempt['outcome']}  HTTP {attempt['http_status'] or '—'}  {attempt['seconds']}s")
                out.line("    " + (", ".join(f"{key} {seconds}s" for key, seconds in attempt["phase_seconds"].items())
                                     or "No HTTP core phase event recorded."))
            for op in row["operations"]:
                out.line("  " + op["reason"])
    return 0 if all(r["result"] == "VERIFIED" for r in routes) else 3
