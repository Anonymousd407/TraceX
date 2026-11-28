# TraceX 0.4.0 release audit

## Assessment submission · build 8

The November 28 Kali run verified the indexed LinkedIn member search. It was a targeted run covering one adapter. Across the validated Kali receipts, 27 of the 59 implemented adapters have returned independently checked positive results. The catalog contains 217 entries. Build 8 includes the reduced receipt so the installed CLI can display these counts on a clean workstation. The remaining 32 adapters have contract tests and no qualifying positive host receipt. Build 8 changes verification packaging and the terminal count label. [Targeted Kali evidence index](../tracex/data/host-health-20261128T195054Z.json)

## Public LinkedIn name search · build 6

Full-name investigations include indexed public LinkedIn member pages when a Tavily key is configured. Matching Wikidata person items can also supply a LinkedIn member identifier without credentials. The manual People Search link is an operator action. Only returned evidence counts toward findings. The source regression suite passed 387 tests. The new index adapter has no live host verification receipt. The earlier 26 verified providers retain their historical status. [Configuration and limits](PROVIDERS.md)

## Name-search results · build 4

The ten name-compatible providers include a LinkedIn OIDC comparison scoped to the consenting member. Four public name operations can run without credentials. Completed searches returning no exact match retain a dated, digest-linked negative observation. CLI and HTML summaries identify those providers separately from missing credentials. The installed CLI was exercised with a public organization name. Network sockets were denied and the LinkedIn token was absent, so this build adds no live verification claim.

The source and installed Kali suites each passed 375 tests. The clean base installation passed 374 tests and skipped one optional Cairo check. The wheel SHA-256 is `d73c511f5b29a3b02c6c06ae3b18e8ac78775b9139f716aec377e75060e23a76`.

## Comprehensive investigation build 3

The shared planner now considers 48 username, nine full-name, eight email and three phone operations across 58 adapters. A single CLI invocation writes one private HTML case report. The 15:08 UTC Kali receipt verified 26 providers before this build. Workspace socket restrictions prevented new live confirmations. [Verification evidence](VERIFICATION.md)

The source suite and installed Kali wheel each passed 371 tests. A clean base installation passed 370 tests and skipped the optional Cairo-renderer check. Both installations passed `pip check`. All four input commands wrote one owner-only HTML file in installed-package checks. The installed renderer also reproduced the organization statements and original receipt digest from the verified Wikimedia Deutschland case.

Wheel build 3 has SHA-256 `029f46fb0acff878aaf09494079e9ba8a506382efb0a38cd93a6f904667cdff4`. Archive inspection covered 50 wheel files and 83 source-distribution files. [Installation and usage](../README.md)

## Network reliability build 2

Build 2 retains 25 historically verified providers across the two supplied host runs. The latest run verified 15 providers. The 25-second request budget, separate connection and read timeouts, shared investigation deadline, origin cooldowns and bounded concurrent verifier are in the installed CLI. [Receipt comparison and diagnostic results](VERIFICATION.md) · [Configuration and installation](../README.md)

| Build 2 check | Result |
| --- | --- |
| Source suite and installed wheel with Cairo | 350 passed in each environment |
| Clean base wheel | 349 passed, one optional Cairo test skipped. Dependency checks passed. |
| Installation package | Wheel build 2, SHA-256 `2f8158c92edd3c59ac7684653404a70dce9611383b662733983377be55efbe28`. The release archive inspection covered 49 wheel files and 81 source-distribution files. |
| Host evidence | Both original receipts retain their original SHA-256 digests. The newer receipt introduced one newly verified adapter, YouTube video attribution. |
| Workspace network run | 68 operations. Local socket restrictions accounted for 32 unavailable outcomes and 36 operations lacked credentials. |
| Reports | The installed CLI rendered the newer YouTube video-author case as standalone HTML with its source receipt digest. |

The test suite covers exponential backoff, TLS and DNS failures, dual-stack errors, origin cooldowns, completion under a shared deadline, first-failure trace attribution during cleanup, independent Telegram/X diagnostics and cumulative evidence after subsequent host runs. A fresh Kali receipt is required to measure upstream recovery. [Wheel](../dist/network-reliability/tracex_osint-0.4.0-2-py3-none-any.whl) · [Workspace verification receipt](../reports/network-reliability/20261127T145731Z-bw_0q_n1/verification/20261127T145732Z-168a4ec7/receipt.json)

## Prior build 1 integration audit

| Measurement | Result |
| --- | --- |
| Catalog | 217 platforms, 38 catalog entries with executable operations |
| Coverage | 58 contract-tested adapters, 28 keyless and 30 credentialed, 68 adapter/input combinations |
| Independent host evidence | 28 positive checks across 24 adapters in the 13:41 UTC Kali receipt |
| Host blockers in that run | 36 operations lacked credentials. Telegram Public and X Post timed out. |
| Source and installed Kali suites | 320 passed in each, including the optional Cairo renderer |
| Clean base wheel installation | 319 passed, one optional Cairo renderer test skipped. Base PDF tests passed. `pip check` found no dependency conflicts. |
| Current workspace verification | 32 unavailable because the OS denied internet sockets, 36 missing credentials, zero positive |
| Fresh results needed | Telegram and X fallback routes, YouTube video attribution, opt-in feed activity and Wikidata organization name declarations |

The CLI now exposes the reconciled 24-provider count. Standalone HTML reports were regenerated from the real YouTube and TikTok host cases. The report shows the original source, retrieval time and archived receipt digest. [YouTube report](../reports/integration-refresh/tracex-20261127T141844262336Z-724879548ccc.html) · [TikTok report](../reports/integration-refresh/tracex-20261127T141844968657Z-249ffc2763ad.html) · [Host and workspace results](VERIFICATION.md)

A clean Firefox ESR process exited on signal 11 and Chromium on signal 5 in this workspace. Chromium reported a denied socket operation. The desktop display was inaccessible and both Google Console HTTPS comparisons failed before TLS. The host's original Firefox protocol error remains undiagnosed. The new configuration command compares negotiated HTTP versions on the desktop and launches a disposable browser profile. A successful HTTP/1.1 response paired with an HTTP/2 framing or stream failure enables HTTP/1.1 in the temporary Firefox profile. [Setup commands](../README.md) · [Mozilla profile manager](https://support.mozilla.org/en-US/kb/profile-manager-create-remove-switch-firefox-profiles)

## Release checklist

- [x] Validate the host receipt and all 28 positive case records, including their SHA-256 digests.
- [x] Test scoped author attribution, uncertain or conflicting identities, organization namesakes, rate limits and bounded timeout fallback.
- [x] Render and inspect standalone reports from the original host cases.
- [x] Install wheel build 1 outside the checkout, run both renderer configurations, and inspect the release archives for credentials and private cases.

Build artifacts are in [dist/host-refresh](../dist/host-refresh/). The audited wheel contains 46 files and the source archive contains 77. Wheel SHA-256 is `789277035ff1292fda6feb5ab95b974c52d82a555953c80265305860edacd03d`.

- [ ] Obtain a fresh networked host receipt for the repaired and additional operations.
- [ ] Complete Google sign-in, the applicable account approvals and credential validation in the Kali desktop session.

## Archived TraceX 0.3.0 release audit

**Decision, 27 November 2026.** The assessment package is installable and exercises all four input types. Fresh native social network verification remains open. Release evidence is scoped to individual operations and collection dates.

| Measurement | Result |
| --- | --- |
| Cataloged platforms | 217 |
| Catalog entries with executable operations / catalog-only | 38 / 179 |
| Implemented and contract-tested adapters | 52, including 14 alternate or contact adapters |
| Keyless / credentialed adapters | 23 / 29 |
| Adapter and identifier combinations | 62 |
| Historical Kali checks with successful evidence | 8 adapters, including one domain DNS operation |
| Fresh native verification | 0 additional providers |
| Source regression suite | 266 passed |

## Working collection and reports

- Seven default keyless social sources cover Bluesky, Telegram channel previews, TikTok creator embeds, local Mastodon actors, local Framatube channels, JamiiForums' first verified-members page and Nairaland profile pages. Numeric community/profile IDs, authenticated sources and owner comparisons can be selected explicitly.
- Eight adapters support public full-name searches. Name candidates retain their source and native identity when available.
- Email supports MX/NS, optional SPF/DMARC, verified owner email claims, contact comparison on an authorized Facebook Page or Google profile, explicit Gravatar lookup, Wikidata organization declarations and supplied evidence. Phone supports local E.164 and numbering-plan analysis, those Facebook/Google contact comparisons, organization declarations and case evidence. A contact alone cannot establish someone’s worldwide account list.
- Dailymotion's grant can return a profile ID without establishing public visibility. Its records have a separate category and no inferred public URL. Conflicting Flickr stages keep the first observation and yield a partial report. The host verifier refuses such results as positive controls.
- The existing Kali receipt supports GitHub, Bluesky, DEV Community, Codeberg, Bitbucket, Lichess, Hugging Face and email-dns. Its timestamps and tested identifier kinds appear in the current matrix. Version 0.3.0 carries the 0.2.0 evidence forward as history. [Packaged receipt](../kali-live-checks.json)
- Independently reviewed publisher representations identified JamiiForums member 540 and the Bluesky organization's DID. Wikimedia Deutschland's published contact and Wikidata item supported Facebook and X declarations. The published phone numbers differed and an Instagram claim had an end date. The reports retain the uncertainty. Reader retrievals do not add native CLI successes. [JamiiForums HTML](../reports/release-0.3/publishers/jamiiforums.html) · [Bluesky HTML](../reports/release-0.3/publishers/bluesky.html) · [Organizational email HTML](../reports/release-0.3/publishers/wikimedia-de-email.html)

**Installed testing.** The project virtual environment passed all 266 tests using the system test runner and optional Cairo. In the isolated base environment, 265 tests passed and one optional Cairo-specific test was skipped. The base PDF exporter ran successfully. Inspecting all four formats confirmed matching case IDs, retained evidence and timestamps.

## Missing access and failed checks

The clean installed release enumerated all 62 routes. With this environment's credentials and control inputs, 25 attempted remote collection and 37 were skipped. Of the skipped routes, 35 lacked required credentials and two keyless routes lacked a suitable supplied control (a Nairaland organizational handle and a Stack Overflow site user ID). The sandbox refused AF_INET socket creation with EPERM. Its resolver returned EAI_AGAIN. An initial run timed out on 24 operations and reported DNS failure on Bitbucket. Resolver workers could delay exit after the receipt was saved. The repaired HTTP client checks whether the kernel permits IPv4 or IPv6 sockets before starting DNS workers. The final run classified all 25 attempts as PROVIDER_UNAVAILABLE with the operating-system denial reason. None produced a provider response. All eight native PyPI checks were unavailable. These diagnostics establish local access failure and leave upstream health undetermined. Credentials, site approval and checked identifiers must be tested on Kali. The configuration guide lists each setup command, supported operation and access restriction. [Provider matrix and setup](PROVIDERS.md)

The [machine-readable verification summary](../reports/release-0.3/verification-summary.json) includes package hashes, regression counts and the consolidated native receipt path. The [dependency review](../reports/release-0.3/dependency-version-review.json) records each package version inspected, advisory evidence and the two patched constraints. The advisory lists for two pydantic-core releases could not be read through the research browser.

## Release checklist

- [x] Source and installed entry points, package assets, terminal branding, structured output and four input types exercised.
- [x] New integrations covered by positive and adverse response contracts. Quotas, auth, retries, malformed data, privacy, partial results, deduplication, namesakes and evidence digests checked.
- [x] Standalone HTML, JSON, CSV and PDF generated from real organizational records. No dashboard required.
- [x] Release archives inspected against source and package contents. Case records, private verification runs, virtual environments and credentials excluded. The reviewed public Kali receipt is deliberately included.
- [x] New virtual environment without system site packages. Runtime dependencies resolved offline using locally available wheels. The unavailable email-validator, patched dnspython and patched OpenTelemetry wheels were reconstructed from installed files checked against RECORD. Dependency consistency checked with pip check.
- [ ] Obtain fresh native positive receipts on a networked Kali workstation. Credential-dependent operations require their publisher grants and suitable control accounts.
- [x] Reviewed version-specific PyPI records. Patched two affected cached dependencies before final clean-install verification. dnspython requires 2.9.2 or later and OpenTelemetry API requires 1.45.2 or later. [dnspython advisory](https://github.com/advisories/GHSA-vvf4-9x63-8xvv) · [OpenTelemetry advisory](https://github.com/advisories/GHSA-mf5v-w3w3-f6cg)
- [ ] Refresh the advisory review at deployment. The host verifier supports version-specific PyPI advisory checks for the eight direct runtime dependencies. Transitive dependencies require a separate audit.

## Run the installed release on Kali

~~~sh
cd /home/kali/Documents/cerficates/Projects/medium_level/TraceX
. .venv/bin/activate
python -m pip install --no-index --no-deps --force-reinstall dist/tracex_osint-0.3.0-py3-none-any.whl
python -m pip check
tracex --version
tracex providers --social
tracex search --username JamiiForums --provider jamiiforums
tracex search --email info@wikimedia.de --provider wikidata-org --organization-id Q8288
tracex search --kind phone --provider google-owner
tracex-verify-live --output reports/host-verification --audit-dependencies
~~~

For a new virtual environment with network access, install the wheel with dependencies using `python -m pip install dist/tracex_osint-0.3.0-py3-none-any.whl`. Enter owner contacts at the hidden prompt. The consolidated verification script is also callable as `python -m tracex.verify_live`. Each run creates a private timestamped directory with one receipt per route, an aggregate receipt and four report formats for each validated positive operation. Exit 2 means at least one route or requested advisory check is unresolved or flagged.

The verifier prints missing configuration names. Supply a controlled input with `TRACEX_CHECK_<ADAPTER>_<KIND>` (uppercase, hyphens become underscores). For example, set `TRACEX_CHECK_FACEBOOK_CONTACT_PHONE` for a consenting Page, or `TRACEX_CHECK_NAIRALAND_USERNAME` for an approved public forum profile. The credential setup function in the matrix can set these values privately. For a custom Wikidata control also supply `TRACEX_CHECK_ORGANIZATION_ID`. The default Wikidata controls are Wikimedia Germany’s public office email and the British Museum's published switchboard. A match tests the statement on the specified item. [Wikimedia Germany](https://www.wikidata.org/wiki/Q8288) · [British Museum](https://www.wikidata.org/wiki/Q6373)

## Archived 0.2.0 audit

The figures and commands below describe the previous release.

### TraceX 0.2.0 audit record

**AidersTech assessment · 27 November 2026 · Kali Linux, CPython 3.14.6**

**Release decision:** The CLI, offline reports and automated provider contracts passed the audit. Live integration sign-off remains open for 25 adapters. The November Kali receipt supports eight specific operations. The fresh audit confirmed zero additional live integrations.

| Scope | Result |
| --- | ---: |
| Cataloged platforms | 217 |
| Cataloged platforms with an executable adapter | 24 |
| Additional executable operations | 9 |
| Adapters reviewed and exercised individually | 33 |
| Supported adapter/input combinations | 38 |
| Public keyless adapters / credentialed adapters / local-only adapters | 15 / 18 / 0 |
| Independently recorded successful operations | 7 public profile lookups and 1 domain DNS lookup |
| Full-name operations with a successful live receipt | 0 of 6 |
| Regression suite | 225 passed |

## Working features and evidence boundaries

- **Username.** The default searches configured public social sources. Without credentials these are Bluesky, TikTok creator oEmbed and Telegram channel previews. Optional sources include professional profiles, owner-connected accounts and supplementary developer platforms. A confirmed public resource establishes profile existence at collection time. Ownership requires separate evidence.
- **Full name.** The CLI accepts an explicit organization or professional display name. Six adapters inspect up to five search records, retain exact normalized display names as candidates and keep distinct native IDs separate.
- **Email.** CLI default queries MX and NS for the normalized domain. The local part stays off the DNS request. Explicit GitHub and LinkedIn operations compare the connected owner's verified address. Explicit Gravatar lookup discloses a deterministic address hash. Domain records, declarations and owner matches are counted separately.
- **Phone.** E.164 and numbering-plan validation are local. National numbers require a region. The local plan and supplied case declarations can produce evidence without a remote request. TraceX does not identify a subscriber from a phone number.
- **Execution.** Progress comes from engine callbacks. The transport limits concurrency, spaces same-origin requests, bounds responses and applies deadlines and cooldowns. A failed provider leaves existing evidence available. A normal search instantiates the HTTPX transport. Synthetic HTTP handlers live in tests. The archived-report command is an explicit, separate entry point.
- **Reference presentation.** Read and compared Web Xploiter's `main.py`, report generators, README and directory structure. TraceX follows the shadowed block wordmark, accent colors, numbered phases and dark report cards, tables and status badges. Web Xploiter uses a fixed-width progress bar. TraceX displays actual providers reporting and completed, which accommodates multi-request providers. TTY, narrow-terminal, monochrome and clean JSON cases were exercised. No reference scanning module is imported.
- **Reports.** Generated HTML, JSON, CSV and PDF from the original `bsky.app` result, DID `did:plc:z72i7hdynmk6r22z27h6tvur`, observed at 07:18:46 UTC. The four formats preserved the case, outcome, timestamps and evidence digest. CSV detail rows matched JSON. PDF text extraction and standalone HTML rendering passed. The HTML retains the original source and marks the collection as archived. Images and creation dates depend on the publisher and the retained evidence.

Workspace evidence is under `reports/final-audit/`. These generated files are excluded from the distributions. [HTML](../reports/final-audit/bluesky.html) · [JSON](../reports/final-audit/bluesky.json) · [CSV](../reports/final-audit/bluesky.csv) · [PDF](../reports/final-audit/bluesky.pdf) · [Installed CLI per-route results](../reports/final-audit/installed-provider-results.json) · [Built-in live diagnostic](../reports/final-audit/doctor.json)

## Individual adapter results

Every row below dispatches a real HTTPS operation when its prerequisites are met. Every row has automated contract coverage. **DNS** means the normal CLI attempted a request and the resolver failed before any HTTP response. **Auth** means the CLI recorded `AUTHENTICATION_REQUIRED` before transmission. Neither outcome establishes account absence. The last column describes only the operation in the original independent Kali receipt. A dash means no successful receipt.

| Adapter | Operation exercised | Required environment setting | Fresh run | Recorded live |
| --- | --- | --- | --- | --- |
| bitbucket | Exact workspace slug and UUID | None | DNS | `atlassian` |
| bluesky | Exact handle and DID, display-name search | None | DNS, both | `bsky.app` handle |
| chess-com | Exact public player login and ID | None | DNS | — |
| codeberg | Exact public Forgejo login and ID | None | DNS | `Codeberg` |
| dev-community | Author or organization by username | None | DNS | `devteam` |
| email-dns | MX and NS for the email domain | None | DNS | `iana.org` |
| facebook | Connected Page by handle | `TRACEX_FACEBOOK_PAGE_TOKEN` | Auth | — |
| facebook-pages | Exact public Page name among search results | `TRACEX_FACEBOOK_SEARCH_TOKEN` | Auth | — |
| github | Exact login and declared public social links | None | DNS | `github` |
| github-owner | Verified email on token owner's account and public profile | `TRACEX_GITHUB_OWNER_TOKEN` | Auth | — |
| gitlab | Exact public username | None | DNS | — |
| gravatar | Email hash, returned public slug and published accounts | `TRACEX_GRAVATAR_TOKEN` | Auth | — |
| hacker-news | Case-sensitive public user activity record | None | DNS | — |
| hugging-face | Organization or public user by name and native ID | None | DNS | `huggingface` |
| instagram | Connected professional account by username | `TRACEX_INSTAGRAM_TOKEN` | Auth | — |
| instagram-business | Public professional account by handle | `TRACEX_INSTAGRAM_DISCOVERY_TOKEN`, `TRACEX_INSTAGRAM_BUSINESS_ID` | Auth | — |
| keybase | Exact public identity from the user lookup API | None | DNS | — |
| lichess | Player login, native ID and canonical profile | None | DNS | `lichess` |
| linkedin | Connected member's verified email claim | `TRACEX_LINKEDIN_TOKEN` | Auth | — |
| linkedin-org | Exact company or school vanity name | `TRACEX_LINKEDIN_ORG_TOKEN` | Auth | — |
| mastodon | Local public account on mastodon.social | `TRACEX_MASTODON_TOKEN` | Auth | — |
| pinterest | Connected account by username | `TRACEX_PINTEREST_TOKEN` | Auth | — |
| qiita | Public developer by login and permanent ID | None | DNS | — |
| reddit | Public subreddit by name, search by community title | `TRACEX_REDDIT_TOKEN` | Auth, both | — |
| reddit-user | Exact public user, distinct from subreddit | `TRACEX_REDDIT_TOKEN` | Auth | — |
| snapchat | Public creator by handle or display name | `TRACEX_SNAPCHAT_TOKEN` | Auth, both | — |
| telegram | Named public channel via Bot API | `TRACEX_TELEGRAM_BOT_TOKEN` | Auth | — |
| telegram-public | Published channel preview and subscriber metadata | None | DNS | — |
| threads | Public exact username via Profile Discovery | `TRACEX_THREADS_TOKEN` | Auth | — |
| tiktok | Consenting token holder's profile by handle | `TRACEX_TIKTOK_TOKEN` | Auth | — |
| tiktok-public | Public creator oEmbed with matching author and embed handle | None | DNS | — |
| x | Exact public handle or display-name candidates | `TRACEX_X_TOKEN` | Auth, both | — |
| youtube | Exact channel handle or channel title with ID corroboration | `TRACEX_YOUTUBE_API_KEY` | Auth, both | — |

### Failed live checks and missing credentials

The CLI exercised 16 keyless routes and 22 routes with missing credentials. The latter involve 17 distinct token/key variables, plus the requesting Instagram business ID. The installed built-in diagnostic separately returned exit 3 with eleven DNS failures on its configured targets. No current provider response was available to diagnose an upstream contract failure. The earlier receipt attests to its original run and carries no hash of the rebuilt wheel. The optional Bluesky activity enrichment and the six name-search routes have no successful independent receipt. JamiiForums remains catalog-only. [Original receipt](../kali-live-checks.json) · [Provider contracts, scopes and limitations](PROVIDERS.md)

## Repairs and package checks

- Reproduced and repaired archived CSV export, the missing Hacker News account query parameter in HTML, the stale API version, malformed federated handles and an uncaught EOF from the private prompt.
- Public and owner-connected observations of the same supported TikTok account now retain both evidence records and count once. Conflicting provider profile URLs are rejected. Matching declarations retain previous owner evidence. Mixed-identifier declaration files work for the requested identifier.
- Malformed and intermediary 404 responses remain inconclusive. Application-level outcomes preserve the actual HTTP 200 when an API encodes a scoped negative in its response body. Encoded contact details are filtered from exported profile links. GitHub email matches retain a separate, redacted evidence record. LinkedIn OIDC leaves the unavailable public handle empty.
- Receipt verification checks the target, source origin and exact set of referenced evidence. Historical digests were recomputed. Digests cover normalized fields. The receipt has no cryptographic signature and contains no original packet capture.
- The source and wheel use named data and documentation assets. Both include the reviewed public release receipt. The wheel excludes tests. The source distribution includes synthetic test contracts. Private investigation reports, local credentials, hidden environment files, editor locks and virtual environments are excluded. Both version 0.2.0 release archives were inspected by path and content, covering 35 wheel members and 63 source-distribution files. The packaged receipt matched the checkout byte for byte.
- Checked source layout, importability, packaged static assets and console, module and standalone entry points. Tests passed on the Kali dependency set and the project virtual environment's runtime dependencies. The source baseline passed 203 tests. The final suite passed 225 against the source and 225 against the installed wheel outside the checkout. Both used CPython 3.14.6. The declared Python minimum is 3.11; execution on 3.11 was not independently tested. The supported dependency ranges and tested Kali versions are in [pyproject.toml](../pyproject.toml) and [constraints-tested.txt](../constraints-tested.txt).

The optional API passed in-process HTTP and dashboard lifecycle tests. Starting the installed server reached application startup, then the sandbox denied loopback binding. A browser-over-TCP check therefore remains outstanding. From Kali, use `tracex serve --port 8765` and open `http://127.0.0.1:8765/`.

## Install and verify on network-enabled Kali

From the unpacked project root, install in a virtual environment. The test extra supplies pytest. The legacy dashboard regression also uses Node.js. A prebuilt installation can use the matching wheel in `dist/`.

```sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install '.[test]'
python -m pip check
python -m pytest -q
tracex --version
tracex providers --social
tracex doctor
```

Run the public smoke checks and keep a new, private evidence directory. `doctor --live` checks configured sources with built-in targets. Each search writes a standalone HTML report, including partial and unavailable runs. Exit 2 indicates partial coverage and exit 3 indicates unavailable sources or an unsuccessful diagnostic.

```sh
umask 077
mkdir -p reports
audit_dir=$(mktemp -d reports/kali-final-XXXXXXXX)
tracex doctor --live --export "$audit_dir/doctor.json"
tracex search --username bsky.app --provider bluesky --reports-dir "$audit_dir" \
  --export "$audit_dir/bluesky.json" --export "$audit_dir/bluesky.csv" \
  --export "$audit_dir/bluesky.pdf" --export "$audit_dir/bluesky.html"
tracex search --username telegram --provider telegram-public --reports-dir "$audit_dir"
tracex search --username tiktok --provider tiktok-public --reports-dir "$audit_dir"
tracex search --full-name "Bluesky" --provider bluesky --reports-dir "$audit_dir"
tracex search --email postmaster@iana.org --provider email-dns --reports-dir "$audit_dir"
tracex search --phone "+12025550142" --local-only --reports-dir "$audit_dir"
```

Four keyless adapters have no canned doctor probe. These commands exercise their public namespaces. Treat an inconclusive or negative result as its recorded outcome.

```sh
tracex search --username gitlab-bot --provider gitlab --reports-dir "$audit_dir"
tracex search --username ycombinator --provider hacker-news --reports-dir "$audit_dir"
tracex search --username chesscom --provider chess-com --reports-dir "$audit_dir"
tracex search --username keybase --provider keybase --reports-dir "$audit_dir"
```

For credentialed operations, configure the relevant variables from the table in the local environment with the scopes in the provider matrix. Use a public organization or the consenting token holder's own identifier. The following commands prompt for the owner input where needed.

```sh
tracex search --full-name "Meta" --provider facebook-pages --reports-dir "$audit_dir"
tracex search --username instagram --provider instagram-business --reports-dir "$audit_dir"
tracex search --kind username --provider instagram --reports-dir "$audit_dir"
tracex search --kind email --owner-accounts --reports-dir "$audit_dir"
tracex search --kind email --provider gravatar --reports-dir "$audit_dir"
```

## Final checklist

- [x] Both release archives inspected, installed wheel exercised outside the checkout, runtime dependencies checked.
- [x] Branding, CLI progress, all input types, 33 adapter contracts and local API regressions exercised.
- [x] Four real-evidence export formats validated, with timestamps, source attribution, limitations and private file permissions.
- [x] Eight earlier live checks reconciled to the public receipt; fresh failures and credential gaps documented individually.
- [ ] Run fresh successful public checks from normal Kali and retain the diagnostic receipt.
- [ ] Validate credential-dependent operations with approved credentials before claiming live coverage for them.
