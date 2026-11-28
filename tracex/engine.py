"""One investigation engine for all entry points. Mutable case state lives in memory."""
import asyncio
from dataclasses import asdict
import uuid
import time
from importlib.metadata import version
from urllib.parse import urlencode

from .settings import setting
from .identifiers import identify
from . import __version__
from .models import Outcome, Search, evidence, merge_profile, now, operation
from .registry import ADAPTERS, prerequisite, select_sources
from .transport import Failure, Transport
from .network import NetworkConfig


class Context:
    def __init__(self, adapter, transport, report, queried, activity, notify):
        self.adapter, self.transport = adapter, transport
        self.report, self.queried, self.activity = report, queried, activity
        self.id, self.source, self.notify = adapter.id, adapter.origin, notify
        self.http_status = None
        self.post_id = None
        self.video_id = None
        self.organization = None
        self.method = "GET"
        self.successful = False
        self.retained = {}
        self.recorded_outcomes = set()

    def credential(self):
        token = setting(self.adapter.secret)
        if not token:
            raise Failure(Outcome.AUTHENTICATION_REQUIRED, "Missing " + self.adapter.secret + ".")
        return token

    def bearer(self):
        return {"Authorization":"Bearer "+self.credential()}

    async def get(self, path, *, params=None, headers=None, locator=None, response_format="json", read_form=None, read_json=None, origin=None, retry=True):
        self.http_status = None
        self.method = "POST" if read_form is not None or read_json is not None else "GET"
        origin = origin or self.adapter.origin
        if origin != self.adapter.origin and (origin not in self.adapter.public_aliases or self.adapter.secret
                                              or headers or read_form is not None or read_json is not None or locator):
            raise ValueError("Unapproved public provider origin.")
        self.source = origin + (locator or path)
        if params and not locator:
            self.source += "?" + urlencode(params)
        if self.id in {"github", "github-owner"}:
            headers = {"X-GitHub-Api-Version":"2026-03-10", **(headers or {})}
        def sent():
            self.queried.add(self.id)
            self.report["coverage"]["queried"] = len(self.queried)
        def record_attempt(attempt):
            if self.id in {"telegram-public", "x-post"}:
                attempt["source"] = self.source
            self.report.setdefault("network_attempts", []).append({"provider": self.id, **attempt})

        started = time.monotonic()
        try:
            options = {"response_format":response_format} if response_format != "json" else {}
            if not retry:
                options["retry"] = False
            if read_form is not None:
                options["read_form"] = read_form
            if read_json is not None:
                options["read_json"] = read_json
            data = await self.transport.get(origin, path, params=params, headers=headers, on_send=sent, on_attempt=record_attempt, **options)
            self.http_status = 200
            return data
        except Failure as error:
            if self.id in {"x-post", "telegram-public"}:
                self.report.setdefault("request_errors", []).append(dict(
                    provider=self.id, source=self.source, outcome=str(error.outcome), reason=error.reason, http_status=error.status,
                    seconds=round(time.monotonic() - started, 3), collected_at=now()))
                if error.outcome == Outcome.TIMEOUT and error.status is None:
                    raise Failure(Outcome.TIMEOUT, error.reason + " No HTTP response established account or post availability.",
                                  transient=error.transient) from None
            if self.id == "tiktok-public" and error.status == 400:
                raise Failure(Outcome.ERROR, "TikTok rejected the creator oEmbed request (HTTP 400). Public embeddability and profile existence remain unresolved.", 400) from None
            if self.id == "bluesky" and error.status == 400 and error.outcome == Outcome.ERROR:
                raise Failure(Outcome.ERROR, "Bluesky rejected the XRPC lookup (HTTP 400). Account existence remains unresolved.", 400) from None
            if self.id == "threads-webfinger" and error.status == 404:
                raise Failure(Outcome.PROVIDER_UNAVAILABLE, "HTTP 404 on Threads WebFinger. No public federation binding could be retrieved for this resource.", 404) from None
            if self.id == "nairaland" and error.status == 404:
                raise Failure(Outcome.ERROR, "Nairaland returned HTTP 404 without a validated profile-absence signal.", 404) from None
            if self.id == "x" and path.startswith("/2/users/by/username/") and error.status == 404 and error.api_error:
                raise
            if error.status == 404 and not error.api_error:
                raise Failure(Outcome.ERROR, "Unrecognized 404 response; profile absence is inconclusive.", 404) from None
            if error.status == 404 and (self.id in {"gitlab","hacker-news","keybase","bluesky","tiktok","email-dns","github-owner",
                                                        "facebook","instagram","linkedin","linkedin-search","pinterest","youtube","reddit","x",
                                                        "linkedin-org","reddit-user","telegram-public","telegram","threads","tiktok-public","snapchat","instagram-business","facebook-pages"}
                                        or self.id in {"facebook-contact", "google-owner", "wikidata-org", "wikidata-social", "email-policy", "youtube-video-author", "x-post", "snapchat-owner", "threads-webfinger", "youtube-feed", "mastodon-webfinger", "twitch", "kick", "roblox",
                                                        "steam-community", "soundcloud", "stack-overflow", "jamiiforums"}
                                        or path.endswith("/social_accounts")):
                raise Failure(Outcome.ERROR, "API route unavailable; account absence is inconclusive.", 404) from None
            if error.status == 410 and self.id == "chess-com":
                raise Failure(Outcome.NOT_FOUND, "Provider reports this public player resource is gone.", 410) from None
            raise

    def outcome(self, code, reason, ids=(), status=None, category=None):
        if (not ids and code == Outcome.NOT_FOUND and self.report["identifier"]["kind"] == "name"
                and self.id in self.queried and self.http_status == 200 and status in (None, 200)):
            ids = [self.retain({"record_type": "scoped_search_negative", "http_status": 200,
                                "interpretation": reason})]
        if ids:
            key = (code, self.source, reason, tuple(ids))
            if key in self.recorded_outcomes:
                return
            self.recorded_outcomes.add(key)
        op = operation(self.id,code,reason,self.source,ids,version=self.adapter.version,
                       http_status=self.http_status if status is None else status)
        if category:
            op["error_category"] = category
        if ids and code in {Outcome.FOUND, Outcome.POSSIBLE_MATCH} and self.id in self.queried and not self.successful:
            self.successful = True
            self.report["coverage"]["successful"] += 1
        self.report["operations"].append(op)
        if self.notify:
            self.notify(op)

    def retain(self, fields):
        item = evidence(self.id,self.adapter.version,self.source,fields)
        key = (self.source, self.method, item["digest"])
        if key in self.retained:
            return self.retained[key]
        item["acquisition_method"] = "Provider HTTPS " + self.method
        self.retained[key] = item["id"]
        self.report["evidence"].append(item)
        return item["id"]

    def found(self, row):
        row.setdefault("record_type", "observed_profile")
        fields = {k:v for k,v in row.items() if k not in {"evidence_ids","association"}}
        eid = self.retain(fields)
        row["evidence_ids"].append(eid)
        merge_profile(self.report["profiles"],row)
        reason = ("The requested contact field matched on the connected account." if row["record_type"] == "owner_connection"
                  else "Structured profile matched the approved identifier.")
        if row["record_type"] == "authorized_profile":
            reason = "The authorized profile record matched the supplied native ID."
        if row.get("matched_claim") == "name":
            reason = "The consenting account returned the supplied display name."
        if row["record_type"] == "post_author":
            reason = "The publisher attributed this post ID to the supplied handle."
        if row["record_type"] == "name_candidate":
            reason = ("Public search result links to a LinkedIn member profile and its title matches the supplied name."
                      if self.id == "linkedin-search" else "Matching public display name; identity requires corroboration.")
            self.outcome(Outcome.POSSIBLE_MATCH, reason, [eid], 200)
        else:
            self.outcome(Outcome.FOUND,reason,[eid],200)

    def enrich(self, row, field, values):
        eid = self.retain({"account_id":row["account_id"],field:values})
        row[field] = values
        row["evidence_ids"].append(eid)
        merge_profile(self.report["profiles"], row)
        self.outcome(Outcome.FOUND,f"Collected {len(values)} {field} entries.",[eid],200)


class Engine:
    def __init__(self, transport, adapters=None, deadline=None):
        self.transport, self.adapters = transport, ADAPTERS if adapters is None else adapters
        self.config = transport.config if isinstance(transport, Transport) else NetworkConfig.load()
        self.deadline = self.config.investigation_timeout if deadline is None else deadline
        self.provider_slots = asyncio.Semaphore(self.config.concurrency)

    def prepare(self, request: Search):
        if not request.authorized:
            raise ValueError("Confirm authorization for the selected sources.")
        started_at = now()
        ident = identify(request.identifier,request.region,request.kind)
        selected = (select_sources(self.adapters, ident.kind, request.scope) if request.providers is None
                    else list(request.providers))
        if request.youtube_video_id:
            if ident.kind != "username":
                raise ValueError("--youtube-video-id requires a supplied YouTube channel identifier.")
            selected = list(dict.fromkeys([*selected, "youtube-video-author"]))
        if request.x_post_id and ident.kind != "username":
            raise ValueError("--x-post-id requires a supplied X username.")
        if request.x_post_id:
            selected = list(dict.fromkeys([*selected, "x-post"]))
        if request.organization_id and ident.kind not in {"email", "phone"}:
            raise ValueError("An organization contact check requires an email or phone.")
        if request.organization_id and request.providers is None and "wikidata-org" not in selected:
            selected.append("wikidata-org")
        if any(x not in self.adapters for x in selected):
            raise ValueError("Select implemented provider IDs from the capability matrix.")
        pending = []
        skips = {}
        for pid in selected:
            gap = prerequisite(self.adapters[pid], ident, request)
            if gap:
                outcome, reason, category = gap
                skips[pid] = operation(pid, outcome, reason, version=self.adapters[pid].version, http_status=None,
                                       skipped=True, error_category=category)
            else:
                pending.append(pid)
        limits = ["Collection is limited to selected sources at the stated time.",
                  "Matching handles alone do not establish identity."]
        if ident.kind == "name":
            limits.append("Display names can be shared. Each source inspects a bounded set of results. Candidates need independent evidence.")
        return ident, dict(id=uuid.uuid4().hex,state="running",case_ref=request.case_ref,identifier=ident.view(),
                           started_at=started_at,finished_at=None, schema_version=1, tool_version=__version__,
                           operations=[],profiles=[],evidence=[],pending=pending, preflight_skips=skips,
                           incompatible_providers=sorted(a.id for a in self.adapters.values() if ident.kind not in a.kinds),
                           coverage=dict(selected=len(selected),eligible=sum(ident.kind in self.adapters[p].kinds for p in selected),
                                         queried=0,skipped=len(skips),successful=0,completed=0),
                           limitations=limits)

    def declarations(self, request, ident, report):
        seen = set()
        for declaration in request.associations:
            try:
                other = identify(declaration.identifier,request.region,ident.kind)
            except ValueError:
                # A case may contain evidence for several different identifier types.
                for kind in ("auto", "username", "name"):
                    try:
                        identify(declaration.identifier, request.region, kind)
                        break
                    except ValueError:
                        continue
                else:
                    raise ValueError("Invalid identifier in case declaration.") from None
                continue
            if ident.value != other.value:
                continue
            name = identify(declaration.handle,kind="username").value
            key = (declaration.platform, name, declaration.reference)
            if key in seen:
                continue
            seen.add(key)
            fields = {"platform":declaration.platform,"handle":name,"reference":declaration.reference}
            item = evidence("case-record","1","case-record/"+declaration.reference,fields)
            report["evidence"].append(item)
            row = dict(provider=declaration.platform,handle=name,account_id=None,url="",description="",links=[],
                       record_type="case_declaration",
                       created_at=None,activity=[],association="Declared in supplied case evidence",
                       evidence_ids=[item["id"]])
            merge_profile(report["profiles"],row)
            report["operations"].append(operation("case-record",Outcome.POSSIBLE_MATCH,
                                       "Association supplied by the analyst.",item["source"],[item["id"]],version="1"))
        if ident.kind in ("email","phone") and request.associations and not report["profiles"]:
            report["operations"].append(operation("case-record",Outcome.NOT_FOUND,
                                       "No matching declaration in supplied case evidence.","case-record",version="1"))

    def plan(self, request):
        ident, report = self.prepare(request)
        if ident.kind in {"email", "phone"}:
            library = "email-validator" if ident.kind == "email" else "phonenumbers"
            item = evidence("local-validation", version(library), "local/" + library, dict(ident.details))
            report["evidence"].append(item)
            report["identifier"]["evidence_ids"] = [item["id"]]
        self.declarations(request,ident,report)
        return ident, report

    async def execute(self, request, ident, report, notify=None, on_complete=None):
        queried = set()
        report["network_settings"] = {**asdict(self.config), "investigation_timeout": self.deadline}
        cutoff = asyncio.get_running_loop().time() + self.deadline
        def complete(pid):
            report["coverage"]["completed"] += 1
            if on_complete:
                on_complete(pid, report["coverage"]["completed"])

        for pid, op in report.pop("preflight_skips").items():
            report["operations"].append(op)
            if notify:
                notify(op)
            complete(pid)

        async def run(pid):
            adapter = self.adapters[pid]
            include_metadata = request.providers is None and pid == "mastodon-webfinger"
            ctx = Context(adapter,self.transport,report,queried,request.include_activity or include_metadata,notify)
            ctx.organization = request.organization_id
            ctx.post_id = request.x_post_id
            ctx.video_id = request.youtube_video_id
            admitted = False
            try:
                async with asyncio.timeout_at(cutoff), self.provider_slots:
                    admitted = True
                    lookup = adapter.name_lookup if ident.kind == "name" and adapter.name_lookup else adapter.lookup
                    await lookup(ctx, ident.value)
            except Failure as error:
                ctx.outcome(error.outcome,error.reason,status=error.status)
            except TimeoutError:
                reason = "Investigation deadline reached." if admitted else "Investigation deadline reached in the provider queue."
                ctx.outcome(Outcome.TIMEOUT, reason)
            except Exception:
                ctx.outcome(Outcome.ERROR,"Provider payload or adapter failed validation.", category="IMPLEMENTATION_ERROR")
            finally:
                report["pending"].remove(pid)
                if pid not in queried:
                    report["coverage"]["skipped"] += 1
                    for op in report["operations"]:
                        if op["provider"] == pid:
                            op["skipped"] = True
                complete(pid)

        await asyncio.gather(*(run(pid) for pid in list(report["pending"])))
        report["queried_providers"] = sorted(queried)
        for row in report["profiles"]:
            if not row["account_id"] or row.get("record_type") == "name_candidate":
                continue
            supporting = [e for e in report["evidence"] if e["provider"]=="case-record"
                          and e["fields"]["platform"]==row["provider"] and e["fields"]["handle"]==row["handle"]]
            if supporting:
                if not row.get("association_source"):
                    row["association"]="Public profile with a matching case declaration — ownership unverified"
                row["evidence_ids"] = list(dict.fromkeys([*row["evidence_ids"], *(e["id"] for e in supporting)]))
        handles = {}
        for row in report["profiles"]:
            if row.get("account_id") and row.get("record_type") == "observed_profile":
                handles.setdefault((row["provider"], row["handle"].casefold()), set()).add(row["account_id"])
        for (platform, name), ids in sorted(handles.items()):
            if len(ids) > 1:
                report["limitations"].append(f"Conflicting native IDs for {platform} handle {name}. Separate observations retained.")
        bad = {Outcome.ERROR,Outcome.TIMEOUT,Outcome.PROVIDER_UNAVAILABLE,Outcome.RATE_LIMITED,
               Outcome.AUTHENTICATION_REQUIRED,Outcome.UNSUPPORTED_IDENTIFIER}
        report["correlations"] = declared_profile_links(report)
        results = [op["outcome"] for op in report["operations"] if op["provider"] != "case-record" and
                   (request.providers is not None or not op.get("skipped") or
                    op["outcome"] not in {Outcome.UNSUPPORTED_IDENTIFIER, Outcome.AUTHENTICATION_REQUIRED})]
        report["state"] = "complete"
        if any(outcome in bad for outcome in results):
            report["state"] = "partial" if report["profiles"] or any(o not in bad for o in results) else "unavailable"
        elif not results and report["coverage"]["selected"] and ident.kind in {"username", "name"} and not report["profiles"]:
            report["state"] = "unavailable"
        report["finished_at"] = now()
        return report


def declared_profile_links(report):
    """Corroborate an explicit link only when a second provider observed that exact profile."""
    evidence_by_id = {item["id"]: item for item in report["evidence"]}
    observed = {}
    for profile in report["profiles"]:
        url = profile.get("url")
        if url and profile.get("record_type") == "observed_profile":
            observed.setdefault(url, []).append(profile)
    links = []
    for origin in report["profiles"]:
        for url in dict.fromkeys(origin.get("links", [])):
            targets = observed.get(url, [])
            if len(targets) != 1 or origin["provider"] == targets[0]["provider"]:
                continue
            target = targets[0]
            declared = [evidence_by_id[i] for i in origin["evidence_ids"] if url in evidence_by_id[i]["fields"].get("links", [])]
            confirmed = [evidence_by_id[i] for i in target["evidence_ids"] if evidence_by_id[i]["fields"].get("url") == url]
            refs = sorted({e["id"] for e in declared for t in confirmed if t["provider"] != e["provider"]} |
                          {t["id"] for t in confirmed for e in declared if t["provider"] != e["provider"]})
            if refs:
                links.append(dict(source_platform=origin["provider"], source_handle=origin["handle"],
                                  target_platform=target["provider"], target_url=url, evidence_ids=refs,
                                  assessment="One profile publishes the exact URL independently observed for the other. Common ownership is unverified."))
    return links
