![AIDERS TECH — TraceX | Advanced OSINT Intelligence Engine](Docs/assets/tracex-banner.png)

## Investigation Report Preview

<img src="Docs/screenshots/investigation-overview.png" width="100%" alt="Bluesky investigation overview with the public handle bsky.app, collection timestamps and an executive summary showing one observed profile.">

*The Bluesky lookup returned one public profile in 7.171 seconds.*

<img src="Docs/screenshots/social-media-discovery.png" width="100%" alt="Two Wikimedia Germany account cards showing the Facebook and LinkedIn identifiers declared on Wikidata, with revision links and possible-match outcomes.">

*Wikidata lists Facebook and LinkedIn identifiers for Wikimedia Germany. Each card links to the revision supporting that association.*

<img src="Docs/screenshots/provider-coverage.png" width="100%" alt="The Bluesky provider outcome and UTC investigation timeline above the expanded technical evidence ledger, including the source URL and SHA-256 digest.">

*The timeline and evidence ledger trace the Bluesky finding to its API response, retrieval time and SHA-256 digest.*

# TraceX

TraceX is a command-line tool for investigating public social profiles and authorized account associations. Shadrack Musa Nzowa developed it independently for the AidersTech technical assessment in Tanzania. Enter one identifier to run the compatible adapters and generate a standalone HTML report.

A result records what a source returned, when TraceX collected it, and how strongly it supports an association. For example, Bluesky can return a stable account ID for a handle. A LinkedIn search result with the requested display name is a candidate that still needs corroboration.

## Installation

From the cloned source directory on Kali Linux, use Python 3.11 or newer.

```sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install .
tracex --version
```

Dependency installation and live lookups require network access. To inspect a previously collected public result offline, run `tracex report --release-check bluesky` and open the printed HTML path.

## CLI usage

```sh
tracex search --username bsky.app --provider bluesky
tracex search --full-name "Wikimedia Germany" --provider wikidata-social
tracex search --kind email
tracex search --phone "+12025550142" --local-only
tracex providers --social
```

The first two examples query public sources without credentials. The email command reads the identifier at a hidden prompt. The phone example uses a reserved example number and runs local numbering-plan analysis. Omit the provider selector to use the full set of compatible operations. The checkout also supports `python main.py --username bsky.app`.

| Input | Supported findings |
| --- | --- |
| Username | Exact public account lookups, native IDs, descriptions, declared links and supported activity metadata. Some sources require a numeric ID or a qualified handle. |
| Full name | Bounded display-name searches, indexed public LinkedIn member candidates and documented Wikidata declarations. Distinct namesakes remain separate. |
| Email | Domain normalization, MX and NS records, SPF and DMARC, explicit organizational contact declarations, supplied case evidence and supported owner-authorized comparisons. |
| Phone | E.164 normalization, numbering-plan region, type, time zones and allocation metadata where available. Supported source declarations and owner connections can supply account associations. |

## Platforms and API access

| Source | Example operation | Access |
| --- | --- | --- |
| Bluesky, Mastodon, PeerTube | Public handle, WebFinger or channel lookups on supported hosts | Public interfaces. Federated coverage depends on the instance. |
| JamiiForums, Nairaland | Verified-member directory search or profile lookup | Public pages with provider-specific evidence checks |
| TikTok, YouTube | Public creator embed, channel feed or video-author attribution | Selected public operations are keyless. YouTube Data API handle and name lookup requires an API key. |
| LinkedIn | Indexed public member name search, consenting-member comparison or organization lookup | Tavily key for web-index searches. LinkedIn tokens and the corresponding approved scopes for direct account operations. |
| Facebook, Instagram, X, Reddit, Snapchat | Documented Page, business, community, public profile or owner operations | Service-specific tokens, permissions and account types |
| GitHub, GitLab, Stack Overflow and other communities | Public account metadata and links | Public or credentialed depending on the adapter |

```sh
tracex configure --list
tracex configure youtube
tracex configure linkedin-search
tracex search --full-name "Example Organization" --provider linkedin-search
```

Configuration shows the provider portal and reads credentials at a hidden prompt. Local settings use an owner-only file at `~/.config/tracex/access.json` (mode 0600, unencrypted). Environment values take precedence. Missing credentials skip the dependent operation while the other providers continue. [Provider capabilities and setup](Docs/PROVIDERS.md)

## Evidence and reports

Every CLI investigation writes HTML under `reports/`. For additional formats, supply one export path per file.

```sh
tracex search --username bsky.app --provider bluesky \
  --export reports/bluesky.json --export reports/bluesky.csv --export reports/bluesky.pdf
```

**Terminal.** TraceX’s terminal formatter displays the public Bluesky organizational record from the verified Kali receipt of 27 November 2026.

![Terminal output for the archived Bluesky organizational lookup, showing the canonical profile, one source and one evidence extract](Docs/screenshots/terminal-bluesky.png)

**HTML report.** The overview preserves the Bluesky case timestamps and provider counts. The Wikimedia example shows revision-backed social identifiers published by Wikidata. The report labels these as declarations.

![Bluesky HTML report overview with the input, collection times and provider outcomes](Docs/screenshots/report-bluesky.png)

![Wikimedia Germany HTML report showing a declared account identifier and its source](Docs/screenshots/report-wikimedia.png)

The full standalone examples can be downloaded and opened locally. [Bluesky report](examples/bluesky-organization.html) · [Wikimedia report](examples/wikimedia-declarations.html)

## Architecture

| Component | Responsibility |
| --- | --- |
| `tracex/cli.py` and `tracex/identifiers.py` | Parse the command, normalize the identifier and validate the selected operation. |
| `tracex/registry.py` and `tracex/providers/` | Select compatible adapters, check prerequisites and translate provider responses into shared observations. |
| `tracex/engine.py` and `tracex/transport.py` | Run asynchronous requests with bounded concurrency, rate limits, timeouts and eligible retries. Preserve partial results. |
| `tracex/models.py`, `tracex/reports.py` and `tracex/html_report.py` | Deduplicate observations, retain evidence digests and render reports from the same case data. |

To add a provider, define its supported inputs and operation, register the adapter and test its positive, negative and error responses. [Architecture](Docs/ARCHITECTURE.md) · [Advanced CLI usage](Docs/CLI-REFERENCE.md)

## Verification and limitations

Version **0.4.0** catalogs **217 platforms** and implements **59 adapters**. Kali host receipts establish positive results for **27 distinct adapters** across historical runs. The broad run on 27 November 2026 verified **30 operations across 26 adapters**. The targeted run on 28 November verified **one additional adapter**, LinkedIn member name search. The other 32 adapters have no qualifying positive host receipt in this release.

```sh
python -m pip install '.[test]'
python -m pytest -q
tracex-verify-live --provider bluesky
```

The offline regression suite passed **411 tests**. Live verification uses the host network and configured credentials. A limited search can miss an account, and a timeout leaves availability unresolved. DNS records describe a domain. Numbering-plan metadata describes a number range. Neither establishes ownership of a social profile. Collection is limited to supported public, supplied or owner-authorized information. [Technical assessment](Docs/TECHNICAL-ASSESSMENT.md) · [Kali verification history](Docs/VERIFICATION.md)
