# Release verification

## Assessment release · build 8

The targeted Kali check of 28 November verified one operation, `linkedin-search` by name. The published index contains the source receipt hash, the case hash and evidence digests. Historical positive checks cover 27 distinct adapters. Build 8 packages the new index for offline review. Credential checks on the contributor’s workstation are separate from these counted host receipts. [Latest evidence index](../tracex/data/host-health-20261128T195054Z.json)

## Comprehensive investigation build 3

The Kali receipt starting at 15:08 UTC on 27 November contains 68 operations and 30 evidence-backed successes across 26 providers. Its SHA-256 is `6c8d8758a2319909fb7cb214b4197393a22332f77abb3ec9e60b3c75f840da6d`. The package includes the validated health index and retains the older indexes. Telegram Public and X Post timed out. This receipt predates automatic email-domain organization discovery and the comprehensive planner.

The four standalone commands were exercised with the real transport in the workspace. The OS denied Internet socket creation. Username, name and email tried 19, four and three providers respectively. The phone control completed using local metadata and three explicit preflight skips. Each case produced a standalone HTML report. To repeat on the connected host, activate the project environment and run the commands in the README. `tracex-verify-live` independently verifies individual operations against their public controls.

## Network reliability build 2

Both host receipts were checked against their positive case exports. At 13:41 UTC there were 28 positive operations on 24 providers. At 14:37 UTC there were 16 positive operations on 15 providers, 16 timeouts and 36 missing-credential operations. Fourteen providers succeeded in both. YouTube video attribution succeeded for the first time, bringing the historical union to **25 providers**. The CLI shows receipt health per input kind, including the successful Bluesky name check and its timed-out username check. [Earlier Kali receipt](../reports/host-verification/20261127T134155Z-309b8120/receipt.json) · [Later Kali receipt](../reports/host-verification/20261127T143734Z-f3680121/receipt.json) · [Packaged outcomes and evidence index](../tracex/data/host-health.json)

| Latest receipt observation | Count | Interpretation |
| --- | ---: | --- |
| Six-second timeout at `connect_tcp` | 7 operations | HTTP core's connect phase includes resolution and connection establishment. The receipt's DNS control checked only the Bluesky endpoint. |
| Six-second timeout at `start_tls` | 2 operations | YouTube Feed and Wikidata email reached TLS negotiation. Neither recorded a certificate rejection. |
| Six-second timeout labeled `response_closed` | 5 operations | The old tracer stored the last started phase. Cleanup can follow an earlier failed body read. The original failure phase cannot be reconstructed. |
| Telegram Public | 1 operation, 2 attempts | Both the landing page and the public channel preview on `t.me` exhausted the ten-second connect limit. No HTTP response. |
| X Post | 1 operation, 2 attempts | The primary `publish.x.com` and alternate `publish.twitter.com` routes each exhausted the ten-second connect limit. No HTTP response. |

Build 2 records durations for the HTTP core phases actually observed, the first failed phase, HTTP status if received and elapsed time for each attempt. Reused connections can omit DNS/TCP/TLS events. The separate system DNS probe and the network request can differ in timing and cache state. Local socket denial prevented a fresh upstream measurement in this workspace. [Workspace diagnostic](../reports/network-reliability/20261127T145731Z-bw_0q_n1/network-diagnostic.json) · [HTTPX timeout semantics](https://www.python-httpx.org/advanced/timeouts/) · [HTTP core trace extension](https://www.encode.io/httpcore/extensions/)

From the connected Kali project directory:

```sh
. .venv/bin/activate
tracex network-diagnostic
tracex-verify-live --output reports/host-verification
tracex providers --implemented
```

Completed newer host receipts in this directory update the historical union and latest health on subsequent CLI invocations. A selected run can cover fewer providers. The JSON exposes its check count, end time, digest and per-input outcomes. For an alternate output directory, inspect a specific run with `tracex providers --health-receipt /path/to/receipt.json --implemented`. Receipt indexes exclude case contents, credentials and targets.

## Earlier 13:41 UTC verification

The 27 November 2026 13:41 UTC Kali run recorded **28 verified input operations across 24 distinct adapters**, 36 missing-credential operations and two timeouts. The positive checks were reconciled against their adjacent case exports, evidence digests, source origins and native identifiers. Receipt SHA-256 is `54cec0a8d88a35e5a0406d9f7f0c6393b9f3271b9fe557182e292ad355ce1b6b`. The 12:58 UTC run recorded 19 positive operations across 16 adapters. Both indexes remain available for historical reports. [Current host receipt](../reports/host-verification/20261127T134155Z-309b8120/receipt.json) · [Reviewed index](../tracex/data/host-checks.json) · [Earlier index](../tracex/data/host-checks-0.3.json)

| Verified input | Adapters |
| --- | --- |
| Username or supplied native ID | Bitbucket, Bluesky, Chess.com, Codeberg, DEV Community, GitHub, GitLab, Hacker News, Hugging Face, JamiiForums, Keybase, Lichess, Mastodon WebFinger, Nairaland, PeerTube, Qiita, Roblox, Stack Overflow, Threads WebFinger, TikTok Public, YouTube Feed |
| Display name | Bluesky, JamiiForums, Stack Overflow |
| Email | Email DNS, email-policy, wikidata-org |
| Phone | wikidata-org |

The original Telegram Public check timed out after 36.288 seconds over two attempts. X Post timed out after 6.004 seconds. Neither old receipt identifies the network phase. Both adapters now record per-attempt errors and actual endpoints. The alternate paths and the two new adapters need a positive workstation receipt. The workspace run of the updated verifier covered all 68 input operations. OS-denied sockets accounted for 32 unavailable operations. The other 36 lacked credentials. [Workspace diagnostic receipt](../reports/integration-refresh/verification/20261127T142925Z-48d1c333/receipt.json)

Run the following in the connected Kali project directory. The default controls cover repaired public operations. Owner grants use an operator-controlled identifier supplied through the `TRACEX_CHECK_<ADAPTER>_<KIND>` variable printed for missing controls. The CLI names each primary failure and records all missing prerequisites in `blockers` and `missing`. A run exits 2 if any selected check falls short of positive verification. Complete and partial results are saved before exit.

~~~sh
. .venv/bin/activate
tracex-verify-live --output reports/host-verification
~~~

Each positive check saves HTML, JSON, CSV and PDF. To re-render a verified case from the existing receipt:

~~~sh
tracex report --host-receipt reports/host-verification/20261127T134155Z-309b8120/receipt.json --release-check youtube-feed --kind username
~~~

## Archived 0.2.0 results

### TraceX v0.2.0 verification

The [final audit](FINAL-AUDIT.md) records the later 33-adapter release check, regression results and inspected packages.

## Social discovery release · 27 November 2026

| Measurement | Result |
| --- | --- |
| Catalog platforms | 217 |
| Catalog platforms with an adapter | 24 |
| Executable adapters, including alternate operations | 33 |
| Requested social platforms with an implemented operation | 11 of 12 |
| Automated regressions | 203 passed |
| Previously independently verified adapters | 8 |
| Newly verified adapters from the latest CLI live run | 0 of 12 selected |
| Live-verified full-name search routes | 0 of 6 |

The current CLI diagnostic recorded three DNS resolution failures for Bluesky, TikTok public creators and Telegram public channels. Nine OAuth or API-key operations stopped before making a request because their credentials were absent. A default username investigation attempted all three keyless sources. A separate full-name investigation attempted Bluesky actor search. Each generated a standalone report with the observed outcomes and zero discoveries. [Diagnostic receipt](../reports/social-assessment/social-live-checks.json) · [Username report](../reports/social-assessment/tracex-20261127T094022152872Z-4fea3447e3a9.html) · [Name report](../reports/social-assessment/tracex-20261127T093204119142Z-43acf67d14b2.html)

A separate research-browser check read Telegram's published channel landing page and followed its **Preview channel** link. The preview identifies **Telegram News** as `@telegram`. Bluesky's public AppView also returned the same organizational DID as the Kali receipt, plus its display name, creation date and avatar source. The two independent HTML reports record the time the cached source was read, the publisher URLs and digests. These checks contribute zero to CLI adapter verification. [Telegram report](../reports/social-assessment/tracex-20261127T094006099412Z-18e2c9bea8bb.html) · [Telegram publisher](https://t.me/s/telegram) · [Bluesky report](../reports/social-assessment/tracex-20261127T094006094184Z-b4a43e6c0685.html) · [Bluesky AppView](https://public.api.bsky.app/xrpc/app.bsky.actor.getProfile?actor=bsky.app)

The full suite exercises all 33 adapters, namesakes, changed YouTube channel identities, wrong preview links, lookalike pages, protected and suspended accounts, bot credential redaction, private reports and clean machine-readable output. Installed CLI commands, the packaged receipt, standalone report rendering and offline platform icons were also checked.

## Original Kali live checks

The recorded Kali check finished at 07:18:49 UTC on 27 November 2026. Eight of eight selected operations passed. [Original Kali receipt](../kali-live-checks.json) · [Archived Bluesky report](../reports/social-assessment/tracex-20261127T093202651796Z-5b67eb5b2b96.html)

| Provider | Target | Evidence retained by the live run |
| --- | --- | --- |
| GitHub | `github` | Organization ID `9919` and one declared social link |
| Bluesky | `bsky.app` | DID `did:plc:z72i7hdynmk6r22z27h6tvur` |
| DEV Community | `devteam` | Account ID `1` |
| Codeberg | `Codeberg` | Account ID `37566` |
| Bitbucket | `atlassian` | Workspace UUID `02b941e3-cfaa-40f9-9a58-cec53e20bdc3` |
| Lichess | `lichess` | Player ID `lichess` |
| Hugging Face | `huggingface` | Organization ID `5e67bd5b1009063689407478` |
| Public mail-domain DNS | `iana.org` | Four MX records and four NS records |

Twenty-five executable adapters lack a successful Kali release receipt. DNS establishes the queried domain records. Each social identity association requires its own evidence.

The packaged Kali receipt has SHA-256 `2cf40f9ec59ec617b91c81df414cc0eb1af5c556801aec9f472c7f91d0b8d255`. The registry checks the release and adapter versions, contract-test status, successful outcomes and references to digested evidence. Each `doctor --live` invocation measures current connectivity separately. An earlier restricted-sandbox run recorded eight resolver failures at 06:49:51 UTC. [Sandbox receipt](CLI-LIVE-CHECKS.json)

## CLI regression checks

On Kali with CPython 3.14.6, the baseline passed 92 tests. The previous CLI release passed 114 tests. The redesign passed **152 tests**. Coverage includes provider response validation, concurrent partial failures, case masking, JSON/CSV/PDF exports, API and dashboard regressions, startup and help, terminal width and color controls, clean machine-readable output, progress for providers with multiple operations and rejection of stale or inconsistent verification evidence.

The wheel was built from the source distribution, installed in the project virtual environment and exercised from outside the checkout. Real pseudo-terminal runs at widths of 80, 42 and 40 columns exercised cyan startup, monochrome diagnostics and JSON parsing. A single case produced matching stdout and file JSON, readable CSV and a PDF, all with 0600 file permissions. The packaged receipt matched the original byte for byte. A fresh sandbox diagnostic returned eight `PROVIDER_UNAVAILABLE` outcomes and exit code 3.

## Standalone report and social lookup checks

The direct GitHub organization search and the new public Qiita lookup both attempted HTTPS and returned `PROVIDER_UNAVAILABLE` because the sandbox resolver failed. The GitHub failure report retains its source and zero profile count. Rendering the original Kali check with `tracex report --release-check github` produced a positive standalone report containing the organization ID 9919, profile URL, published link, UTC timestamps and original digests. Both HTML files were parsed and rendered locally with WeasyPrint. Interactive Chromium startup was blocked by the environment's socket restrictions.

Contract tests cover authorized owner matches and mismatches, private communities, API quota and credential errors, visibility of published Gravatar social links and the absence of credentials or complete email addresses in evidence. Report tests exercise automatic file permissions, unique filenames, safe link schemes, escaped HTML, restricted logo fetching, JSON output and the optional browser launch.

## Reproduce

From the project root, run the regression suite in an environment with the test dependencies, then activate the CLI environment. The diagnostic export uses a fresh filename because TraceX preserves existing receipts.

```sh
python3 -m pytest -q
. .venv/bin/activate
tracex
tracex providers --implemented --json
tracex doctor --live --export "kali-check-$(date -u +%Y%m%dT%H%M%SZ).json"
python main.py --username telegram --provider telegram-public --open-report
python main.py --full-name "Bluesky" --provider bluesky
tracex doctor --live --provider bluesky --provider tiktok-public --provider telegram-public
tracex report --release-check bluesky
tracex search --kind email
```

Enter an authorized address at the hidden email prompt. The default operation sends only its domain for MX and NS lookups. [Provider capabilities](PROVIDERS.md)
