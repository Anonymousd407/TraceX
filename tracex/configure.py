"""Configure approved service grants and test the selected operation."""
import asyncio
from contextlib import nullcontext
from functools import partial
import getpass
import json
import re
import sys
import time
import warnings

import httpx

from .portal import clean_browser, google_protocol_checks
from .engine import Engine
from .identifiers import identify
from .models import Outcome, Search
from .providers.linkedin_search import search_index
from .registry import ADAPTERS
from .settings import load, setting, store, store_path, use_settings
from .transport import Failure, Transport, http_client


# One guide per grant. Adapters that use the same grant share its settings.
GUIDES = {
    "linkedin-search": ("https://app.tavily.com/", "Create a Tavily Search API key. It searches indexed public LinkedIn member profiles by name."),
    "dailymotion": ("https://developers.dailymotion.com/", "Create an approved API client and obtain a bearer token with profile.read."),
    "facebook": ("https://developers.facebook.com/apps/", "Select your Pages app and grant pages_show_list and pages_read_engagement. Use a Page token for the consenting Page."),
    "facebook-pages": ("https://developers.facebook.com/apps/", "Request Page Public Metadata Access for your app and obtain an authorized Pages Search token."),
    "flickr": ("https://www.flickr.com/services/apps/create/apply/", "Register an application and copy its API key."),
    "github-owner": ("https://github.com/settings/developers", "Enable device flow on your OAuth app and use --oauth, or issue a token with user:email."),
    "google-owner": ("https://console.cloud.google.com/apis/library/people.googleapis.com", "Enable People API, configure OAuth consent and authorize user.emails.read or user.phonenumbers.read."),
    "gravatar": ("https://gravatar.com/developers/", "Register an application and issue a Gravatar profile API access token."),
    "instagram": ("https://developers.facebook.com/apps/", "Add Instagram Login, connect the professional account and grant instagram_business_basic."),
    "instagram-business": ("https://developers.facebook.com/apps/", "Use Instagram API with Facebook Login. Connect a Page to a professional IG account, grant instagram_basic and pages_read_engagement, and supply its IG user ID."),
    "kick": ("https://dev.kick.com/", "Register your app and obtain an app access token, or a user token with channel:read."),
    "linkedin": ("https://www.linkedin.com/developers/apps", "Enable Sign In with LinkedIn using OpenID Connect. Authorize openid profile email."),
    "linkedin-org": ("https://www.linkedin.com/developers/apps", "Request Community Management access and authorize the organization administrator through three-legged OAuth."),
    "mastodon": ("https://mastodon.social/settings/applications", "Create an application for this instance and grant read:accounts."),
    "pinterest": ("https://developers.pinterest.com/apps/", "Register your app, then authorize the owner with user_accounts:read."),
    "reddit": ("https://support.reddithelp.com/hc/en-us/articles/14945211791892", "Obtain approved Data API access and an OAuth token with read scope."),
    "snapchat": ("https://business.snapchat.com/", "Register an OAuth app, obtain Public Profile API allowlisting and grant snapchat-profile-api."),
    "soundcloud": ("https://developers.soundcloud.com/docs/api/guide", "Register an app and complete authorization-code OAuth for the consenting creator."),
    "steam-community": ("https://steamcommunity.com/dev/apikey", "Register a domain to obtain a Steam Web API key."),
    "telegram": ("https://core.telegram.org/bots/tutorial#obtain-your-bot-token", "Create your bot using BotFather and supply the bot token."),
    "threads": ("https://developers.facebook.com/apps/", "Enable the Threads use case and authorize threads_basic and threads_profile_discovery."),
    "tiktok": ("https://developers.tiktok.com/apps/", "Add Login Kit and Display API. Authorize user.info.basic and user.info.profile for the owner."),
    "tumblr": ("https://www.tumblr.com/oauth/apps", "Register an app and obtain an OAuth bearer grant with basic access."),
    "twitch": ("https://dev.twitch.tv/console/apps", "Register the application. Use --oauth with its Client ID and client secret to obtain an app token."),
    "vimeo": ("https://developer.vimeo.com/apps", "Create an app and generate a token with public read scope."),
    "vk": ("https://id.vk.com/about/business/go", "Register an app and obtain a token permitted to call groups.getById."),
    "x": ("https://console.x.com/", "Create a project and app with Users lookup/search access. Generate an app bearer token."),
    "youtube": ("https://console.cloud.google.com/apis/library/youtube.googleapis.com", "Select your project, enable YouTube Data API v3, then go to APIs & Services > Credentials > Create credentials > API key. Restrict the key to YouTube Data API v3. Enter the key at the hidden TraceX prompt."),
}


def guide(adapter):
    family = {"snapchat-owner": "snapchat", "facebook-contact": "facebook", "reddit-user": "reddit"}.get(adapter.id, adapter.id)
    return GUIDES[family]


def hidden_input(label):
    if not sys.stdin.isatty():
        raise ValueError("Hidden input requires a terminal.")
    with warnings.catch_warnings():
        warnings.simplefilter("error", getpass.GetPassWarning)
        try:
            return getpass.getpass(label + ": ").strip()
        except getpass.GetPassWarning:
            raise ValueError("The terminal cannot disable input echo.") from None


def secret_prompt(label):
    value = hidden_input(label)
    if not value or len(value) > 8192 or not all(32 < ord(c) < 127 for c in value):
        raise ValueError("Enter a nonempty printable setting.")
    return value


async def oauth_request(client, url, form):
    try:
        async with client.stream("POST", url, data=form, headers={"Accept": "application/json"}, follow_redirects=False) as response:
            if response.status_code != 200:
                raise ValueError(f"Authorization service returned HTTP {response.status_code}.")
            data = bytearray()
            async for chunk in response.aiter_bytes(chunk_size=8192):
                data.extend(chunk)
                if len(data) > 32768:
                    raise ValueError("Authorization response exceeded the size limit.")
            obj = json.loads(data)
            if not isinstance(obj, dict):
                raise ValueError("Invalid authorization response.")
            return obj
    except httpx.RequestError:
        raise ValueError("Authorization endpoint could not be reached.") from None
    except (UnicodeError, json.JSONDecodeError):
        raise ValueError("Authorization endpoint returned invalid JSON.") from None


async def oauth(client, pid):
    if pid == "twitch":
        client_id = setting("TRACEX_TWITCH_CLIENT_ID") or secret_prompt("Twitch Client ID")
        data = await oauth_request(client, "https://id.twitch.tv/oauth2/token", {
            "client_id": client_id, "client_secret": secret_prompt("Twitch client secret"), "grant_type": "client_credentials"})
        values = {"TRACEX_TWITCH_CLIENT_ID": client_id}
    elif pid == "github-owner":
        client_id = secret_prompt("GitHub OAuth app client ID with device flow enabled")
        device = await oauth_request(client, "https://github.com/login/device/code", {"client_id": client_id, "scope": "user:email"})
        code = device.get("user_code")
        if (device.get("verification_uri") != "https://github.com/login/device"
                or not isinstance(code, str) or not re.fullmatch(r"[A-Z0-9-]{4,20}", code)
                or not isinstance(device.get("device_code"), str)):
            raise ValueError("GitHub did not issue a valid device challenge.")
        print(f"Open https://github.com/login/device and enter {code} to authorize your account.")
        end = time.monotonic() + min(int(device["expires_in"]), 900)
        interval = max(5, int(device.get("interval", 5)))
        while time.monotonic() + interval < end:
            await asyncio.sleep(interval)
            data = await oauth_request(client, "https://github.com/login/oauth/access_token", {
                "client_id": client_id, "device_code": device["device_code"], "grant_type": "urn:ietf:params:oauth:grant-type:device_code"})
            if "access_token" in data:
                break
            if data.get("error") == "slow_down":
                interval += 5
            elif data.get("error") != "authorization_pending":
                raise ValueError("GitHub device authorization was denied or expired.")
        else:
            raise ValueError("GitHub device authorization expired.")
        values = {}
    else:
        raise ValueError("Built-in OAuth grants are available for twitch and github-owner. Use the listed portal for this grant.")
    token = data.get("access_token")
    if not isinstance(token, str) or not token.isascii() or not token.isprintable() or not token:
        raise ValueError("Authorization service did not issue an access token.")
    values[ADAPTERS[pid].secret] = token
    return values


async def validate_tavily_organization(client, adapter):
    """Check the search key against a known public page without recording a member finding."""
    from .verify_live import classify
    org = "Wikimedia Foundation"
    get = partial(Transport(client).get, adapter.origin)
    try:
        sent, executed, count, matches = await search_index(get, {"Authorization": "Bearer " + setting(adapter.secret)}, org, "company")
    except Failure as exc:
        outcome = Outcome.ERROR if exc.status == 404 else exc.outcome
        print("Service validation ·", classify([{"outcome": outcome}], False))
        print(" ", outcome, exc.status or "", "Search API route unavailable." if exc.status == 404 else exc.reason)
        return False
    print(f"Public organization check · {org} · submitted {ascii(sent)} · executed {ascii(executed)}")
    for slug, url, _, _ in matches:
        if slug.casefold() == "wikimedia-foundation":
            print("Service validation · VERIFIED")
            print("  HTTP 200 · Indexed organization page ·", url)
            return True
    print(f"Service validation · INCONCLUSIVE · Expected organization page missing from {count} inspected results.")
    return False


async def validate(client, adapter, kind):
    from .verify_live import PUBLIC_TARGETS, NAMES, positive, classify, target_key
    from os import getenv
    if kind not in adapter.kinds:
        raise ValueError("That input kind is unsupported by the selected operation.")
    override = getenv(target_key(adapter.id, kind))
    if adapter.id == "linkedin-search" and not override:
        return await validate_tavily_organization(client, adapter)
    target = override or (NAMES.get(adapter.id) if kind == "name" else PUBLIC_TARGETS.get(adapter.id))
    if not target:
        if not sys.stdin.isatty():
            raise ValueError("Set " + target_key(adapter.id, kind) + " to a controlled identifier for validation.")
        label = ("Email verified on the GitHub account that authorized this token"
                 if adapter.id == "github-owner" and kind == "email" else f"Controlled {kind} for this operation")
        while True:
            try:
                target = hidden_input(label + " (input hidden)")
            except EOFError:
                raise ValueError("Configuration cancelled.") from None
            try:
                identify(target, kind=kind)
            except ValueError as exc:
                print(str(exc) if target else f"Enter the {kind} before pressing Enter.", file=sys.stderr)
                continue
            break
    req = Search(identifier=target, kind=kind, providers=[adapter.id], case_ref="credential-check", authorized=True)
    engine = Engine(Transport(client))
    ident, report = engine.plan(req)
    await engine.execute(req, ident, report)
    ops = [op for op in report["operations"] if op["provider"] == adapter.id]
    valid = positive(adapter, ident, report)
    print("Service validation ·", classify(ops, valid))
    for op in ops:
        print(" ", op["outcome"], op["http_status"] or "", op["reason"])
    return valid


async def configure(args):
    load()  # Diagnose insecure or damaged settings before editing.
    available = {p: a for p, a in sorted(ADAPTERS.items()) if a.secret}
    if (not args.provider and not sys.stdin.isatty()
            and (args.validate or args.oauth or args.save_without_validation or args.kind)):
        raise ValueError("Supply a credentialed provider to configure or validate.")
    if args.list or not args.provider:
        for pid, adapter in available.items():
            if args.list and args.provider and pid != args.provider:
                continue
            keys = (adapter.secret, *adapter.required_settings)
            present = all(setting(k) for k in keys)
            print(f"{pid:20} {'configured' if present else 'missing':12} {adapter.operation}")
            portal, steps = guide(adapter)
            print("  ", ", ".join(keys), "·", portal, "·", steps)
        if args.list or not sys.stdin.isatty():
            return 0
        args.provider = input("Provider to configure (Enter to finish): ").strip()
        if not args.provider:
            return 0
    if args.provider not in available:
        raise ValueError("Choose an implemented credentialed provider.")
    adapter = available[args.provider]
    portal, steps = guide(adapter)
    print(portal, "\n" + steps)
    shared = [p for p, a in available.items() if a.secret == adapter.secret]
    for pid in shared:
        print("Capability ·", pid, "·", available[pid].operation)
    kind = args.kind or adapter.kind
    if kind not in adapter.kinds:
        raise ValueError("Unsupported validation input kind.")
    if args.browser and args.validate:
        raise ValueError("Use --browser for interactive grant setup and --validate to check an existing grant.")
    http1_only = args.browser and adapter.id in {"youtube", "google-owner"} and google_protocol_checks()
    browser = clean_browser(args.browser, portal, http1_only=http1_only) if args.browser else nullcontext()
    with browser:
        return await configure_grant(args, adapter, kind)


async def configure_grant(args, adapter, kind):
    async with http_client() as client:
        if args.validate:
            missing = [key for key in (adapter.secret, *adapter.required_settings) if not setting(key)]
            if missing:
                print("Missing settings ·", ", ".join(missing))
                return 2
            return 0 if await validate(client, adapter, kind) else 2
        print("Storage · owner-only local file (0600, unencrypted) ·", store_path())
        values = await oauth(client, adapter.id) if args.oauth else {
            key: secret_prompt(key) for key in (adapter.secret, *adapter.required_settings)}
        with use_settings(values):
            if not args.save_without_validation and not await validate(client, adapter, kind):
                print("No changes saved.")
                return 2
        store(values)
        print("Settings saved. Environment values take precedence over this file.")
        return 0
