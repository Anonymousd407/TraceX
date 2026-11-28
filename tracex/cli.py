"""Terminal interface for TraceX."""
import argparse
import asyncio
import getpass
import json
import sys
import webbrowser
from datetime import datetime
from functools import partial
from pathlib import Path
from uuid import uuid4

from pydantic import ValidationError

from .settings import setting
from . import __version__
from .engine import Engine
from .identifiers import identify
from .models import Search, digest, now
from .registry import ADAPTERS, PRIORITY, configured, matrix, select_sources
from .reports import export, linkedin_people_search, name_search_notes, save, write_private
from .html_report import finding_counts, save_html
from .report_images import collect_images
from .terminal import OUTCOME_COLORS, Terminal
from .transport import Transport, http_client
from .network import NetworkConfig, add_network_options
from .network_diagnostics import DIAGNOSTIC_PROVIDERS

DEFAULT_REPORT_DIR = Path("reports")


class TraceParser(argparse.ArgumentParser):
    def __init__(self, *args, no_color=False, **kwargs):
        self.no_color = no_color
        if sys.version_info >= (3, 14):
            kwargs["color"] = False  # argparse has its own ANSI policy in 3.14
        super().__init__(*args, **kwargs)

    def print_help(self, file=None):
        Terminal(file or sys.stdout, self.no_color).banner(matrix()["stats"])
        super().print_help(file)


class VersionAction(argparse.Action):
    def __call__(self, parser, namespace, values, option_string=None):
        if sys.stdout.isatty():
            Terminal(sys.stdout, parser.no_color).banner(matrix()["stats"])
        else:
            print("TraceX " + __version__)
        parser.exit()


def parser(no_color=False, standalone=False):
    make_parser = partial(TraceParser, no_color=no_color)
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--no-color", action="store_true", default=argparse.SUPPRESS,
                        help="Disable ANSI colors.")
    p=make_parser(prog="python main.py" if standalone else "tracex", parents=[common],
                  description="Investigate authorized public profiles and case evidence.")
    p.add_argument("--version", action=VersionAction, nargs=0, help="Show the installed TraceX version.")
    if standalone:
        run = p
        run.set_defaults(command="search")
    else:
        sub=p.add_subparsers(dest="command", title="commands", parser_class=partial(make_parser, parents=[common]))
        run=sub.add_parser("search", help="Look up one authorized identifier.",
                           description="Run every applicable authorized lookup and write one consolidated HTML report.")
    add_network_options(run)
    run.add_argument("identifier",nargs="?",help="Omit to enter privately, or use '-' to read stdin.")
    typed = run.add_mutually_exclusive_group()
    for kind in ("username", "email", "phone"):
        typed.add_argument("--" + kind, metavar="VALUE", help=f"Look up a {kind}. Use '-' for stdin.")
    typed.add_argument("--full-name", dest="name", metavar="NAME", help="Search public organization or professional display names.")
    run.add_argument("--scope", choices=["social", "all"], default="all",
                     help="All compatible sources by default. Choose social to restrict discovery to the public social preset.")
    run.add_argument("--kind",choices=["auto","username","email","phone","name"],default="auto")
    run.add_argument("--region",help="Two-letter region for national phone numbers.")
    run.add_argument("--case",dest="case_ref",help="Optional case reference. Generated when omitted.")
    run.add_argument("--authorized",action="store_true",help=argparse.SUPPRESS)
    run.add_argument("--provider",action="append",choices=sorted(ADAPTERS),dest="providers",
                     help="Repeat to select sources. Bluesky expands bare aliases to .bsky.social.")
    run.add_argument("--owner-accounts", action="store_true", help="Compare contact fields on consenting owner accounts.")
    run.add_argument("--youtube-video-id", help="Check YouTube attribution for one supplied public video and author.")
    run.add_argument("--x-post-id", help="Check the publisher attribution of one supplied public X post ID.")
    run.add_argument("--organization-id", metavar="QID", help="Compare an email or phone on one supplied Wikidata organization.")
    run.add_argument("--mail-policy", action="store_true", help="Include SPF and DMARC when restricting providers. Included by default.")
    run.add_argument("--local-only",action="store_true",help="Use only local identifier information and case evidence.")
    run.add_argument("--activity",action="store_true",help="Include supported public activity or actor metadata. YouTube feeds retain up to three attributed videos.")
    run.add_argument("--associations",type=Path,help="Case-scoped JSON declaration file.")
    run.add_argument("--export",type=Path,action="append",default=[],help="Write JSON, CSV, PDF or HTML. Repeat for several formats.")
    run.add_argument("--reports-dir", type=Path, default=DEFAULT_REPORT_DIR, help="Directory for automatic HTML reports (default: reports/).")
    run.add_argument("--open-report", action="store_true", help="Open the saved HTML report in your default browser.")
    run.add_argument("--json", action="store_true", help="Print the investigation report as JSON.")
    if standalone:
        return p
    cat=sub.add_parser("providers",aliases=["catalog"],help="Inspect the provider registry.")
    cat.add_argument("filter",nargs="?",default="")
    cat.add_argument("--social", action="store_true", help="Show the priority social platforms and associated operations.")
    cat.add_argument("--implemented",action="store_true")
    cat.add_argument("--json",action="store_true")
    cat.add_argument("--health-receipt", type=Path, help="Compare a completed host receipt with the recorded verification history.")
    cfg = sub.add_parser("configure", help="Set up provider credentials and validate a supported operation.")
    cfg.add_argument("provider", nargs="?", choices=sorted(p for p, a in ADAPTERS.items() if a.secret))
    mode = cfg.add_mutually_exclusive_group()
    mode.add_argument("--list", action="store_true", help="Show credential status, portals and supported operations.")
    mode.add_argument("--validate", action="store_true", help="Check the existing grant against the service.")
    mode.add_argument("--oauth", action="store_true", help="Acquire a GitHub device grant or Twitch app grant.")
    cfg.add_argument("--browser", choices=("auto", "firefox", "chromium"),
                     help="Open the official grant portal in a temporary profile while entering settings.")
    cfg.add_argument("--save-without-validation", action="store_true", help="Explicitly store the grant without a service check.")
    cfg.add_argument("--kind", choices=("username", "name", "email", "phone"))
    diag=sub.add_parser("doctor",help="Inspect provider configuration and optional live health probes.")
    net = sub.add_parser("network-diagnostic", help="Diagnose public Telegram and X control routes with DNS and HTTPS phase timings.")
    net.add_argument("--provider", choices=DIAGNOSTIC_PROVIDERS, action="append", help="Fixed public control. Default: Telegram Public and X Post.")
    net.add_argument("--json", action="store_true", help="Emit only the diagnostic JSON.")
    add_network_options(net)
    add_network_options(diag)
    diag.add_argument("--live",action="store_true",help="Probe documented public organizational accounts.")
    diag.add_argument("--provider", action="append", choices=sorted(PROBES),
                      help="Restrict live checks to this provider. Repeat to select several.")
    diag.add_argument("--export", type=Path, help="Write a dated live verification receipt as JSON.")
    saved = sub.add_parser("report", help="Render a recorded Kali release check as offline HTML.")
    saved.add_argument("--release-check", required=True, metavar="PROVIDER")
    saved.add_argument("--host-receipt", type=Path, help="Use a completed host verifier receipt and its adjacent case files.")
    saved.add_argument("--kind", choices=("username", "name", "email", "phone"), help="Select a successful host operation.")
    saved.add_argument("--reports-dir", type=Path, default=DEFAULT_REPORT_DIR)
    serve=sub.add_parser("serve",help="Start the local investigation API and dashboard.")
    serve.add_argument("--port",type=int,default=8765)
    return p


def catalog(args):
    summary=matrix(args.health_receipt)
    rows=[r for r in summary["catalog"] if (r["implemented"] or not args.implemented)
          and (not args.social or r["platform"] in PRIORITY)
          and args.filter.casefold() in (r["display_name"]+" "+r["platform_id"]+" "+r.get("aliases","")).casefold()]
    if args.json:
        print(json.dumps({"stats":summary["stats"],"latest_run":summary["latest_run"],"catalog":rows},ensure_ascii=False,indent=2))
        return
    out = Terminal(sys.stdout, getattr(args, "no_color", False))
    latest = summary["latest_run"]
    out.line(f'Host receipt  {latest["finished_at"]}  ·  {latest["verified_providers"]} providers verified  ·  '
             f'{latest["verified_operations"]}/{latest["operations"]} operations verified')
    if latest["ignored_receipts"]:
        out.line(f'Unreadable or invalid host receipts skipped  {latest["ignored_receipts"]}')
    if args.social:
        out.table(["SOURCE","INPUT","ACCESS","RECEIPT OUTCOME","OPERATION"], [
            [r["platform_id"], ", ".join(r["kinds"]) or "—",
             ("Ready" if r["configured"] else "Credentials required") if r["implemented"] else "Catalog only",
             health_label(r), r["operation"] or r["limitation"]] for r in rows])
        return
    out.table(["ID","PLATFORM","STATUS","HISTORICAL","RECEIPT OUTCOME","OPERATION"],
              [[r["platform_id"], r["display_name"], r["status"], "verified" if r["live_verified"] else "—",
                health_label(r), r["operation"] or r["limitation"]] for r in rows])


def health_label(row):
    return ", ".join(f"{kind} {value}" for kind, value in row["latest_health"].items()) or "unmeasured"


def load_declarations(path, ref):
    if not path:
        return ref or "TX-" + uuid4().hex[:12], []
    with path.open("rb") as f:
        raw=f.read(65537)
    if len(raw)>65536:
        raise ValueError("Declaration file exceeds 64 KiB.")
    try:
        obj=json.loads(raw)
    except (ValueError,UnicodeError):
        raise ValueError("Declaration file must contain JSON.") from None
    if (not isinstance(obj,dict) or not obj.get("case_ref") or (ref and obj.get("case_ref")!=ref)
            or not isinstance(obj.get("associations"),list)):
        raise ValueError("Declaration file needs the same case_ref and an associations list.")
    return obj["case_ref"], obj["associations"]


async def search(args, engine):
    log = Terminal(sys.stderr, getattr(args, "no_color", False))
    def step(title):
        if not args.json:
            log.step(title)
    step("Identifier detection and validation")
    value=args.identifier
    kind = args.kind
    for field in ("username","email","phone","name"):
        typed = getattr(args, field)
        if typed is not None:
            if value is not None or kind not in {"auto", field}:
                raise ValueError("Provide one identifier and one consistent type.")
            value, kind = typed, field
    if value == "-" or (value is None and not sys.stdin.isatty()):
        value = sys.stdin.readline(322).rstrip("\n")
        if not value:
            raise ValueError("An identifier is required on stdin.")
    if value is None:
        label = {"email": "Email address", "phone": "Phone number", "username": "Username",
                 "name": "Public display name", "auto": "Username, full name, email address or phone number"}[kind]
        try:
            value = getpass.getpass(f"{label} (input hidden, press Enter to search): ")
        except EOFError:
            raise ValueError("No identifier supplied.") from None
    if args.local_only and (args.providers or args.x_post_id or args.youtube_video_id):
        raise ValueError("Choose local-only processing or select remote providers.")
    detected = identify(value, args.region, kind)
    step("Provider initialization")
    ref, declarations = load_declarations(args.associations, args.case_ref)
    selected = [] if args.local_only else args.providers
    if selected is None and args.scope == "social" and (args.owner_accounts or args.mail_policy):
        selected = select_sources(engine.adapters, detected.kind, args.scope)
    if args.mail_policy:
        if detected.kind != "email" or args.local_only:
            raise ValueError("--mail-policy requires a remote email investigation.")
        if selected is not None:
            selected = list(dict.fromkeys([*selected, "email-policy"]))
    if args.organization_id:
        if detected.kind not in {"email", "phone"} or args.local_only:
            raise ValueError("--organization-id requires an email or phone investigation with remote sources enabled.")
        if selected is not None:
            selected = list(dict.fromkeys([*selected, "wikidata-org"]))
    if args.owner_accounts:
        if detected.kind not in {"email", "phone"} or args.local_only:
            raise ValueError("--owner-accounts requires an email or phone lookup with remote sources enabled.")
        owners = ["google-owner"] if detected.kind == "phone" else ["github-owner", "linkedin", "google-owner"]
        owners.append("facebook-contact")
        if selected is not None:
            selected = list(dict.fromkeys([*selected, *owners]))
    req=Search(identifier=value,region=args.region,kind=detected.kind,case_ref=ref,scope=args.scope,
               providers=selected, authorized=True, organization_id=args.organization_id, x_post_id=args.x_post_id, youtube_video_id=args.youtube_video_id,
               associations=declarations,include_activity=args.activity)
    ident,report=engine.plan(req)
    no_color = getattr(args, "no_color", False)
    out = Terminal(sys.stdout, no_color)
    pending = report["pending"]
    total = report["coverage"]["selected"]
    reporting = set()
    def show_coverage():
        cov = report["coverage"]
        return (f'Eligible {cov["eligible"]} | Queried {cov["queried"]} | '
                f'Skipped {cov["skipped"]} | Successful {cov["successful"]}')
    if not args.json:
        log.line(f'{req.case_ref} · {ident.kind} · {ident.masked}', "1;36")
        log.line("Ready: "+(", ".join(pending) or "no remote providers ready"))
        log.line(show_coverage(), "36")
        if "email-dns" in pending and ident.kind=="email":
            log.line("Mail routing lookup: "+ident.details["ascii_domain"]+" (domain only)")
        if "gravatar" in pending and ident.kind=="email":
            log.line("Gravatar receives the SHA-256 identifier for the normalized email.")
        if ident.kind == "username" and "bluesky" in pending and "." not in ident.value:
            log.line("Bluesky lookup: "+ident.value.lower()+".bsky.social")
        if total:
            log.line(f"Sources reporting [0/{total}]", "36")
    if declarations:
        step("Supplied account associations")
        if not args.json:
            log.line(f'{len(report["profiles"])} matching declaration(s) retained.')
    if pending:
        if ident.kind == "email" and pending == ["email-dns"]:
            step("Email domain intelligence")
        else:
            step("Public display-name search" if ident.kind == "name" else "Selected provider lookups and profile metadata")
    elif ident.kind == "phone":
        step("Phone numbering-plan intelligence")
        if not args.json:
            log.line(f'Validated locally using {report["evidence"][0]["source"]}.')

    def progress(op):
        reporting.add(op["provider"])
        log.progress(len(reporting), total, op["provider"], op["outcome"], op["reason"], op["source"])

    def completed(pid, count):
        log.line(f"Providers completed [{count}/{total}]  {pid}  {show_coverage()}", "36")

    collection_cutoff = asyncio.get_running_loop().time() + engine.deadline
    await engine.execute(req,ident,report,notify=None if args.json else progress,
                         on_complete=None if args.json else completed)
    observed = [row for row in report["profiles"] if row["record_type"] == "observed_profile"]
    if observed and not args.json:
        step("Collected profile metadata and public footprints")
        for row in observed:
            out.line(f'{row["provider"]} · {row["handle"]} · {row.get("account_type") or "Public profile"}')
            if row.get("description"):
                out.line(row["description"])
    if report["evidence"]:
        step("Evidence digest verification")
        if any(item["digest"] != digest(item["fields"]) for item in report["evidence"]):
            raise ValueError("Retained evidence failed its integrity check.")
        if not args.json:
            log.line(f'{len(report["evidence"])} evidence digest(s) matched.')
    step("Evidence correlation and findings summary")
    if not args.json:
        out.line(show_coverage(), "1;36")
        display_findings(out, ident, report)
    step("Standalone HTML report")
    images = {}
    if any(row.get("image_url") for row in report["profiles"]):
        images = await collect_images(report["profiles"], engine.transport.client, cutoff=collection_cutoff,
                                     concurrency=engine.config.concurrency)
    report_path = save_html(report, args.reports_dir, images)
    if not args.json:
        out.line("HTML report  " + str(report_path.resolve()), "36")
    if args.open_report:
        try:
            opened = webbrowser.open(report_path.resolve().as_uri())
        except (OSError, webbrowser.Error):
            opened = False
        if not opened:
            log.line("Browser unavailable. Open the saved report from " + str(report_path.resolve()))
    for path in args.export:
        if path.suffix.lower() == ".html":
            write_private(path, report_path.read_bytes())
        else:
            save(report, path)
        if not args.json:
            out.line("Exported "+str(path))
    if args.json:
        data, _ = export(report, "json")
        sys.stdout.write(data.decode("utf-8"))
    return {"unavailable":3,"partial":2}.get(report["state"],0)


def display_findings(out, ident, report):
    counts = finding_counts(report)
    for note in name_search_notes(report):
        out.line(note)
    if manual_url := linkedin_people_search(report):
        out.line("Open LinkedIn People Search (manual)  " + manual_url)
    out.line(f'Public profiles {counts["public"]}  |  Owner-connected accounts {counts["owner"]}  |  '
             f'Supplied associations {counts["supplied"]}  |  Display-name candidates {counts["candidate"]}', "1;36")
    if ident.kind == "email" and report.get("queried_providers") == ["email-dns"]:
        out.line("Only domain DNS was queried. MX and NS records describe mail routing and name servers.")
        out.line("Configured owner accounts are compared automatically in a comprehensive email search.")
    if counts.get("post_author"):
        out.line(f'Publisher-attributed post authors {counts["post_author"]}')
    if counts.get("authorized"):
        out.line(f'Authorized provider profiles {counts["authorized"]}')
    published = counts.get("published", 0)
    if published:
        out.line(f"Wikidata social identifier declarations {published}")
    if report["profiles"]:
        out.table(["PLATFORM","HANDLE","ASSOCIATION"],[[r["provider"],r["handle"] or r.get("display_name",""),r["association"]]
              for r in report["profiles"]])
        for row in report["profiles"]:
            if row["url"]:
                locator = "declared profile" if row.get("wikidata_item") else "profile"
                out.line(f'{row["provider"]} {locator}  {row["url"]}')
            if row.get("organization_id"):
                out.line(f'  Wikidata organization  {row.get("organization_label", "")} ({row["organization_id"]})')
                out.line("  Statement revision  " + row["declaration_source"])
            if row.get("post_url"):
                out.line("  Attributed post  " + row["post_url"])
            for link in row["links"]:
                out.line("  Published link (source-declared)  "+link)
            for post in row["activity"]:
                out.line("  Public post  "+post["uri"])
    else:
        out.line("No attributed profiles returned.")
    state = report["state"].upper()
    queried = report["coverage"]["queried"]
    extracts = len(report["evidence"])
    sources = "source" if queried == 1 else "sources"
    noun = "extract" if extracts == 1 else "extracts"
    out.line(f'{state} · {queried} {sources} queried · {extracts} evidence {noun}', OUTCOME_COLORS.get(state))
    elapsed = datetime.fromisoformat(report["finished_at"]) - datetime.fromisoformat(report["started_at"])
    out.line(f"Investigation duration  {elapsed.total_seconds():.3f} seconds")
    for key, detail in ident.details.items():
        if detail:
            out.line(f'{key.replace("_"," "):26} {", ".join(detail) if isinstance(detail,list) else detail}')
    for item in report["evidence"]:
        if item["provider"] == "email-policy":
            f = item["fields"]
            out.line(f'{f["record_type"]}  {f["owner_name"]}  {f["matching_records"]} declaration(s)  {f.get("requested_disposition", "")}')
        if item["provider"] == "email-dns":
            for record in item["fields"]["records"]:
                out.line(f'{item["fields"]["record_type"]:3} {record.get("priority","")} {record["host"]}')
    for op in report["operations"]:
        if op["provider"]=="case-record":
            out.line(op["reason"])


PUBLICATION_CONTROLS = {"youtube-video-author": "ddcZnW1HKUY", "x-post": "463440424141459456"}
PROBES = {"linkedin-search":"Reid Hoffman", "x-post":"Interior", "wikidata-social":"Wikimedia Germany", "youtube-video-author":"GoogleDevelopers", "threads-webfinger":"threads", "youtube-feed":"UC_x5XG1OV2P6uZZ5FSM9Ttw", "jamiiforums":"JamiiForums", "peertube":"bf54d359-cfad-4935-9d45-9d6be93f63e8", "nairaland":"nairametrics",
          "stack-overflow":"-1", "hacker-news":"whoishiring", "keybase":"githubbot", "tumblr":"staff", "kick":"kick",
          "twitch":"twitchdev", "vk":"team", "roblox":"1200769", "github":"github", "bluesky":"bsky.app", "dev-community":"devteam",
          "codeberg":"Codeberg", "bitbucket":"atlassian", "lichess":"lichess",
          "hugging-face":"huggingface", "email-dns":"postmaster@iana.org", "qiita":"qiitan",
          "youtube":"GoogleDevelopers", "x":"XDevelopers", "reddit":"reddit", "tiktok-public":"tiktok", "threads":"threads",
          "telegram":"telegram", "telegram-public":"telegram", "snapchat":"snapchat", "instagram-business":"instagram",
          "linkedin-org":"linkedin", "reddit-user":"reddit"}


async def doctor(args, engine):
    no_color = getattr(args, "no_color", False)
    out = Terminal(sys.stdout, no_color)
    log = Terminal(sys.stderr, no_color)
    rows=[r for r in matrix()["catalog"] if r["implemented"]]
    out.table(["PROVIDER","CONFIGURATION","HISTORICAL","LAST KALI CHECK"],[[r["platform_id"],
              "configured" if r["configured"] else "missing "+", ".join(key for key in [r["credential"], *r["required_settings"]] if key and not setting(key)),
              "verified" if r["live_verified"] else "unverified", health_label(r)] for r in rows])
    if not args.live:
        if args.provider or args.export:
            raise ValueError("Use --live with --provider or --export for diagnostics.")
        return 0
    if args.export and args.export.suffix.lower() != ".json":
        raise ValueError("Choose a .json file for the live verification receipt.")
    selected = list(dict.fromkeys(args.provider or [
        pid for pid in PROBES if configured(ADAPTERS[pid])
    ]))
    completed = 0
    log.line(f"Live checks completed [0/{len(selected)}]", "36")

    async def probe(pid,name):
        nonlocal completed
        req=Search(identifier=name, kind=ADAPTERS[pid].kind, case_ref="org-smoke", providers=[pid], authorized=True,
                   x_post_id=PUBLICATION_CONTROLS["x-post"] if pid == "x-post" else None,
                   youtube_video_id=PUBLICATION_CONTROLS["youtube-video-author"] if pid == "youtube-video-author" else None,
                   include_activity=pid == "youtube-feed")
        ident,report=engine.plan(req)
        await engine.execute(req,ident,report)
        ops = [op for op in report["operations"] if op["provider"] == pid]
        from .verify_live import PINNED_IDS, positive
        remote_evidence = [e for e in report["evidence"] if e["provider"] == pid]
        expected = "Q8288" if pid == "wikidata-social" else PINNED_IDS.get(pid)
        verified = positive(ADAPTERS[pid], ident, report, expected, publication_id=PUBLICATION_CONTROLS.get(pid))
        completed += 1
        log.line(f'[{completed}/{len(selected)}] {pid}  {"verified" if verified else "unverified"}',
                 "32" if verified else "33")
        return {"provider":pid, "target":name.partition("@")[2] if pid=="email-dns" else name,
                "verified":verified,"operations":ops,"evidence":remote_evidence,
                "finished_at":report["finished_at"]}
    results = await asyncio.gather(*(probe(pid,PROBES[pid]) for pid in selected))
    out.table(["PROVIDER","TARGET","LIVE VERIFIED","OUTCOME"],
          [[r["provider"],r["target"],"yes" if r["verified"] else "no",
            " / ".join(op["outcome"] for op in r["operations"])] for r in results])
    for r in results:
        for op in r["operations"]:
            out.line(f'  {op["provider"]}  {op["source"]}  {op["reason"]}')
    total = sum(r["verified"] for r in results)
    print(f"Live-verified in this run: {total}/{len(results)}")
    if args.export:
        receipt={"tool_version":__version__,"checked_at":now(),"verified_this_run":total,"checks":results}
        write_private(args.export,(json.dumps(receipt,indent=2)+"\n").encode())
        out.line("Exported "+str(args.export))
    return 0 if total == len(results) else 3


async def run_async(args):
    if args.command == "configure":
        from .configure import configure
        return await configure(args)
    async with http_client() as client:
        engine=Engine(Transport(client, config=NetworkConfig.load(args)))
        if args.command == "network-diagnostic":
            from .network_diagnostics import diagnose
            return await diagnose(args, engine)
        return await (search(args,engine) if args.command=="search" else doctor(args,engine))


def run_terminal(args):
    with asyncio.Runner() as runner:
        loop = runner.get_loop()

        def wake():
            # Keep DNS worker completions and Ctrl-C responsive on restricted terminals
            # where the selector's own wakeup socket cannot deliver notifications.
            loop.call_later(0.5, wake)

        wake()
        return runner.run(run_async(args))


def main(argv=None, *, standalone=False):
    argv = list(sys.argv[1:] if argv is None else argv)
    # Help and version actions can exit inside argparse before a namespace exists.
    options = argv[:argv.index("--")] if "--" in argv else argv
    cli = parser(no_color="--no-color" in options, standalone=standalone)
    args = cli.parse_args(argv)
    if args.command is None or (standalone and not argv):
        cli.print_help()
        return 0
    no_color = getattr(args, "no_color", False)
    if not getattr(args, "json", False):
        Terminal(sys.stdout, no_color).banner(matrix()["stats"])
    try:
        if args.command in {"catalog","providers"}:
            catalog(args)
            return 0
        if args.command == "report":
            from .receipt_report import release_report
            if args.host_receipt:
                from .receipt_report import host_report
                report = host_report(args.host_receipt, args.release_check, args.kind)
            elif args.kind:
                raise ValueError("--kind requires --host-receipt.")
            else:
                report = release_report(args.release_check)
            path = save_html(report, args.reports_dir)
            print("Archived Kali release check · HTML report  " + str(path.resolve()))
            return 0
        if args.command=="serve":
            if not 1<=args.port<=65535:
                raise ValueError("Port must be between 1 and 65535.")
            from .web import make_app
            import uvicorn
            uvicorn.run(make_app(),host="127.0.0.1",port=args.port,access_log=False,proxy_headers=False,
                        use_colors=Terminal(sys.stderr, no_color).color)
            return 0
        return run_terminal(args)
    except ValidationError:
        print("Invalid case, identifier or declaration fields.",file=sys.stderr)
    except (ValueError,OSError) as exc:
        Terminal(sys.stderr, no_color or getattr(args, "json", False)).line(str(exc), "31")
    except KeyboardInterrupt:
        return 130
    return 1
