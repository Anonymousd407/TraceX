"""Checks for the current host receipt, bounded fallback routes and keyless publisher attribution."""
import json
import subprocess
from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest

from tracex import portal
from tracex.html_report import finding_counts, render
from tracex.registry import ADAPTERS
from tracex.verify_live import positive
from test_expanded_providers import run, statement
from test_integration_release import CHANNEL, FEED


def xml_response(body):
    return httpx.Response(200, text=body, headers={"Content-Type": "application/atom+xml"})


def test_feed_activity_requires_video_id_owner_and_canonical_url():
    video = "0123456789A"
    entry = f'''<entry><yt:channelId>{CHANNEL}</yt:channelId><yt:videoId>{video}</yt:videoId>
<link rel="alternate" href="https://www.youtube.com/watch?v={video}"/>
<published>2026-10-15T11:12:10Z</published><title>Organization update</title></entry>'''
    entries = [entry.replace(CHANNEL, "Other"), entry.replace("/watch?v=", "/watch?v=x"), entry.replace("T11:12:10Z",""),
               entry, entry, *(entry.replace(video, video[:-1] + suffix) for suffix in "BCDE")]
    data = xml_response(FEED.replace("</feed>", "".join(entries) + "</feed>"))
    _, report, _ = run("youtube-feed", CHANNEL, data, include_activity=True)
    activity = report["profiles"][0]["activity"]
    assert [item["uri"].split("=")[1] for item in activity] == [video, video[:-1]+"B", video[:-1]+"C"]
    assert "watch?v="+video in render(report) and "Organization update" in render(report)
    _, report, _ = run("youtube-feed", CHANNEL, data)
    assert not report["profiles"][0]["activity"]


VIDEO = "0123456789A"
WATCH = "https://www.youtube.com/watch?v=" + VIDEO
EMBED = {"version": "1.0", "type": "video", "provider_url": "https://www.youtube.com/", "provider_name": "YouTube",
         "title": "Organization update", "author_url": "https://www.youtube.com/@FieldLab", "author_name": "Field Lab",
         "html": f'<iframe src="https://www.youtube.com/embed/{VIDEO}?feature=oembed"></iframe>'}


@pytest.mark.parametrize("patch,ok", [
    ({}, True), ({"author_url":"https://www.youtube.com/@different"}, False),
    ({"html":'<iframe src="https://evil.example/embed/0123456789A"></iframe>'}, False),
    ({"html":EMBED["html"].replace(VIDEO, "0123456789B")}, False),
    ({"html":EMBED["html"]*2}, False), ({"provider_name":"Other"}, False)])
def test_youtube_video_attribution(patch, ok):
    ident, report, calls = run("youtube-video-author", "fieldlab", {**EMBED, **patch}, youtube_video_id=VIDEO)
    assert len(calls) == 1 and calls[0].url.path == "/oembed" and calls[0].url.params["url"] == WATCH
    assert bool(report["profiles"]) is ok and positive(ADAPTERS["youtube-video-author"], ident, report) is ok
    if ok:
        assert report["profiles"][0]["post_url"] == WATCH and "Organization update" in render(report)


def test_youtube_video_id_control():
    _, report, calls = run("youtube-video-author", "fieldlab", {})
    assert not calls and report["operations"][0]["outcome"] == "UNSUPPORTED_IDENTIFIER"
    _, report, _ = run("youtube-video-author", CHANNEL, {**EMBED, "author_url":"https://www.youtube.com/channel/"+CHANNEL},
                       youtube_video_id=VIDEO)
    assert report["profiles"][0]["account_id"] == CHANNEL


PUBLIC_HEADER = '''<meta property="og:title" content="Field Lab"><div class="tgme_channel_info">
<div class="tgme_channel_info_header_username"><a href="https://t.me/FieldLab">@FieldLab</a></div>
<span class="counter_type">subscribers</span></div>'''
POST = "https://twitter.com/FieldLab/status/42"
X_EMBED = dict(version="1.0", type="rich", provider_name="Twitter", url=POST, author_url="https://twitter.com/FieldLab",
               author_name="Field Lab", html=f'<blockquote class="twitter-tweet"><p>Test</p><a href="{POST}">Date</a></blockquote>')


@pytest.mark.parametrize("pid", ["x-post", "telegram-public"])
@pytest.mark.parametrize("mode", ["timeout_then_found", "denied", "twice", "wrong_author"])
def test_timeout_fallback_never_converts_a_denial_or_wrong_author(pid, mode):
    def upstream(req):
        if req.url.host == "publish.x.com" or req.url.path == "/FieldLab" or mode == "twice":
            if mode == "denied":
                return httpx.Response(429)
            raise httpx.ReadTimeout("timeout", request=req)
        if pid == "x-post":
            return {**X_EMBED, "author_url":"https://twitter.com/Other"} if mode == "wrong_author" else X_EMBED
        return PUBLIC_HEADER.replace("@FieldLab", "@Other") if mode == "wrong_author" else PUBLIC_HEADER
    options = {"x_post_id":"42"} if pid == "x-post" else {}
    ident, report, calls = run(pid, "FieldLab", upstream, **options)
    assert len(calls) == (1 if mode == "denied" else 2)
    assert all("Authorization" not in call.headers for call in calls)
    assert positive(ADAPTERS[pid], ident, report) == (mode == "timeout_then_found")
    assert len(report["request_errors"]) == (2 if mode == "twice" else 1)
    if mode == "timeout_then_found":
        assert report["evidence"][0]["source"].startswith(str(calls[-1].url).split("?")[0])
        assert report["request_errors"][0]["outcome"] == "TIMEOUT"
        assert "Provider read timed out" in render(report)
    else:
        assert not report["profiles"]


def item(qid, label, kind):
    props = {k: [{**statement(k, v), "id": qid + "$" + k}] for k,v in {"P31":{"id":kind}, "P2002":"shared_handle"}.items()}
    return {"id":qid, "type":"item", "lastrevid":12, "labels":{"en":{"language":"en", "value":label}}, "claims":props}


def test_wikidata_name_organizations_remain_separate_from_people_and_each_other():
    name = "Field Lab"
    def upstream(req):
        if req.url.params["action"] == "wbsearchentities":
            return {"search":[{"id":qid,"label":name} for qid in ("Q42","Q43","Q44","Q45")]}
        return {"entities":{qid:item(qid, label, kind) for qid,label,kind in
                            [("Q42",name,"Q43229"), ("Q43",name,"Q43229"), ("Q44",name,"Q5"), ("Q45","Other","Q43229")]}}
    ident, report, calls = run("wikidata-social", name, upstream, kind="name")
    assert len(calls) == 2 and calls[-1].url.params["ids"] == "Q42|Q43|Q44|Q45"
    assert {row["organization_id"] for row in report["profiles"]} == {"Q42","Q43"}
    assert all(not row["url"] and row["record_type"] == "published_association" for row in report["profiles"])
    assert positive(ADAPTERS["wikidata-social"], ident, report, "Q42")
    assert not positive(ADAPTERS["wikidata-social"], ident, report, "Q44")
    assert "Q43$P2002" in render(report) and finding_counts(report)["public"] == 0


@pytest.mark.parametrize("data,outcome", [({"search":[]}, "NOT_FOUND"), ({"search":[{}]}, "ERROR"),
                                     ({"search":[{"id":"Q42","label":"Other"}]}, "NOT_FOUND")])
def test_wikidata_scoped_absence(data,outcome):
    _, report, calls = run("wikidata-social","Field Lab",data,kind="name")
    assert len(calls) == 1 and report["operations"][0]["outcome"] == outcome and not report["profiles"]


def test_isolated_browser_falls_back_and_cleans_only_new_profile(monkeypatch):
    launched = []
    monkeypatch.setenv("TRACEX_YOUTUBE_API_KEY","private-test-value")
    monkeypatch.setattr(portal.shutil,"which",lambda name:"/bin/"+name)
    class Child:
        pid = 999999
        def wait(self, timeout=None):
            if timeout == 1.5:
                raise subprocess.TimeoutExpired("chromium", timeout)
            return 0
    def start(argv, **kwargs):
        launched.append((argv, kwargs))
        if "firefox" in argv[0]:
            raise OSError(1,"restricted")
        return Child()
    monkeypatch.setattr(portal.subprocess,"Popen",start)
    monkeypatch.setattr(portal.os,"killpg",lambda *args: None)
    with portal.clean_browser("auto","https://console.cloud.google.com/"):
        profile = Path(next(s.split("=",1)[1] for s in launched[-1][0] if s.startswith("--user-data-dir=")))
        assert profile.is_dir() and profile.stat().st_mode & 0o777 == 0o700
        assert len(launched) == 2 and all("TRACEX_YOUTUBE_API_KEY" not in kw["env"] for _,kw in launched)
        assert all("--no-sandbox" not in args for args,_ in launched)
    assert not profile.parent.exists()


def test_google_comparison_reports_negotiated_version_and_dns(monkeypatch,capsys):
    results = iter([SimpleNamespace(returncode=0,stdout="302 1.1"),SimpleNamespace(returncode=6,stdout="000 0")])
    calls = []
    def curl(args,**kwargs):
        calls.append(args)
        return next(results)
    monkeypatch.setattr(portal.shutil,"which",lambda name:"/usr/bin/curl")
    monkeypatch.setattr(portal.subprocess,"run",curl)
    portal.google_protocol_checks()
    assert "--http1.1" in calls[0] and "--http2" in calls[1] and all("--insecure" not in args for args in calls)
    text = capsys.readouterr().out
    assert "302 1.1" in text and "DNS failure" in text


def test_http2_framing_diagnosis_changes_only_disposable_firefox_settings(monkeypatch):
    results = iter([SimpleNamespace(returncode=0, stdout="302 1.1"), SimpleNamespace(returncode=92,stdout="000 0")])
    monkeypatch.setattr(portal.shutil, "which", lambda name: "/bin/"+name)
    monkeypatch.setattr(portal.subprocess, "run", lambda *args, **kwargs: next(results))
    assert portal.google_protocol_checks() is True
    captured = []
    class Child:
        pid = 999999
        def wait(self, timeout=None):
            if timeout == 1.5:
                raise subprocess.TimeoutExpired("firefox", timeout)
            return 0
    def start(args, **kwargs):
        captured.append(Path(args[args.index("--profile")+1]))
        return Child()
    monkeypatch.setattr(portal.subprocess, "Popen", start)
    monkeypatch.setattr(portal.os, "killpg", lambda *args: None)
    with portal.clean_browser("firefox", "https://console.cloud.google.com/", http1_only=True):
        assert 'network.http.http2.enabled' in (captured[0] / "user.js").read_text()
    assert not captured[0].exists()


@pytest.mark.parametrize("entry", ["doctor", "search"])
def test_youtube_publication_control_through_cli(entry, monkeypatch, tmp_path, capsys):
    from tracex import cli
    video = cli.PUBLICATION_CONTROLS["youtube-video-author"]
    def upstream(req):
        assert req.url.params["url"] == "https://www.youtube.com/watch?v=" + video
        return httpx.Response(200, json={**EMBED, "html": EMBED["html"].replace(VIDEO, video),
                                          "author_url":"https://www.youtube.com/@GoogleDevelopers"})
    monkeypatch.setattr(cli, "http_client", lambda: httpx.AsyncClient(transport=httpx.MockTransport(upstream)))
    if entry == "doctor":
        path = tmp_path / "doctor.json"
        assert cli.main(["doctor","--live","--provider","youtube-video-author","--export",str(path)]) == 0
        assert json.loads(path.read_text())["checks"][0]["verified"] is True
    else:
        assert cli.main(["search","--username","GoogleDevelopers","--youtube-video-id",video,"--provider","youtube-video-author",
                         "--reports-dir",str(tmp_path),"--json"]) == 0
        result = json.loads(capsys.readouterr().out)
        assert result["queried_providers"] == ["youtube-video-author"] and result["profiles"][0]["post_id"] == video
        assert len(list(tmp_path.glob("*.html"))) == 1
