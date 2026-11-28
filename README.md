# TraceX CLI

TraceX investigates one authorized social username, public display name, email address or phone number at a time. It prints provider outcomes as they arrive and saves a private standalone HTML report after every CLI investigation, including partial or unavailable runs. Additional exports support JSON, CSV and PDF. A case reference is generated automatically.

The [final release audit](Docs/FINAL-AUDIT.md) contains the per-adapter results, repairs and exact Kali verification commands.

## Run on Kali

From the cloned repository on Kali, install TraceX with Python 3.11 or newer.

```sh
python3 -m venv .venv
.venv/bin/python -m pip install .
.venv/bin/tracex --version
.venv/bin/tracex search --username bsky.app --provider bluesky
```

The Bluesky example uses a public organizational handle and requires network access. The [submission guide](SUBMISSION.md) describes the assessment. The [release download](https://github.com/Anonymousd407/TraceX/releases/tag/v0.4.0) provides the assessed ZIP and installable wheel. The source includes the [Bluesky](examples/bluesky-organization.html) and [Wikimedia](examples/wikimedia-declarations.html) example reports. Download an HTML file and open it locally to inspect the collected evidence.

Running `tracex` opens the English command list below the AIDERS TECH wordmark and release coverage. Tables adapt to terminal width. Use `--no-color` before or after a command, or set `NO_COLOR=1`. Piped output uses plain text. For scripting, `providers --json` and `search --json` write a JSON document to stdout. Redirected `--version` prints one line.

## Provider access and verification

Run `tracex configure --list` to see grants, developer portals, scopes and operations. Run `tracex configure youtube` to enter and test a Google API key or `tracex configure twitch --oauth` for an app token. Environment variables override the optional owner-only local settings file. Run `tracex-verify-live --output reports/host-verification` on the connected workstation. It writes one receipt per operation plus a consolidated receipt.

### Google Console on the Kali desktop

```sh
tracex configure youtube --browser auto
```

The command compares HTTPS over HTTP/1.1 and HTTP/2, then opens an isolated Firefox profile. If Firefox exits at startup, it tries Chromium. To choose Chromium directly, run `tracex configure youtube --browser chromium`. For a detected HTTP/2 framing failure with a working HTTP/1.1 connection, the isolated Firefox session uses HTTP/1.1. Compare results on the same host that produced the original browser error. DNS, certificate, connection and HTTP/2 failures have separate diagnostics. Both paths retain certificate verification.

Sign in and complete MFA in Google's window. Select your project, enable **YouTube Data API v3**, open **APIs & Services → Credentials**, create an API key and restrict it to **YouTube Data API v3**. Paste the key into TraceX's hidden terminal prompt. A successful provider check saves it to the owner-only local settings file. Run `tracex configure youtube --validate` to recheck it. Closing the configuration session removes the temporary profile. [Google API key guide](https://docs.cloud.google.com/docs/authentication/api-keys) · [YouTube API setup](https://developers.google.com/youtube/v3/getting-started)

## Investigate

```sh
python main.py --username wikimedia
python main.py --full-name "Wikimedia Deutschland"
python main.py --email contact@example.org
python main.py --phone "+12025550142"
tracex search --username wikimedia
```

Each command considers every implemented adapter that accepts the input type. Configured owner connections run automatically. The terminal and standalone HTML show the eligible adapters, request attempts, skips and evidence-bearing successes. A negative result or a timeout has its own provider outcome. Use `--provider ID` to restrict a case, `--scope social` for the narrower public-social preset, or `--local-only` for an offline case.

* **Username.** The comprehensive plan includes public social profiles, community and developer sources, and authorized owner operations. Numeric IDs, YouTube channel IDs and supplied publication IDs enable the operations that require them. A bare Bluesky alias expands to `.bsky.social`. Automatic Mastodon checks collect public actor metadata when the binding succeeds. Use `--activity` for supported public activity.
* **Full name.** Eleven adapters accept names. To find publicly indexed LinkedIn members, run `tracex configure linkedin-search` once with a [Tavily API key](https://app.tavily.com/), then run `python main.py --full-name "First Last"`. TraceX sends the name to the web index and checks up to ten returned member URLs and titles. Wikidata also supplies published LinkedIn member identifiers without a key. A manual People Search link opens the name in LinkedIn. The separate LinkedIn sign-in operation compares the consenting member’s own display name. Completed, scoped misses are retained as search evidence. Each returned display-name candidate or organization declaration retains its own evidence. Namesakes remain separate.
* **Email.** MX, NS, SPF and DMARC run automatically. Wikidata receives only the domain for candidate discovery, then public item IDs for the claims check. TraceX requires a supported organization class, matching official website host and exact published email before it attributes a social declaration. Configured owner services compare their own contact fields locally. Gravatar requires explicit selection to transmit an email-derived hash.
* **Phone.** TraceX returns local numbering-plan information and checks supplied declarations and configured Facebook Page or Google owner contacts. A supplied Wikidata organization ID enables a local comparison with its published number. A number alone identifies no subscriber or social account.

Supplying a search command starts collection for the selected scope. Use only identifiers and sources you are authorized to investigate. Use `-` to read one identifier from stdin and control shell-history exposure. With `tracex search --kind email`, type the address at the prompt and press Enter to search. The characters stay hidden while you type. Legacy positional input, `--case`, `--authorized` and the `catalog` command remain accepted.

## Finding social accounts from an email

A normal email search sends only the domain to DNS. Five Gmail mail servers are five DNS records. The CLI counts public profiles, owner-connected accounts and supplied associations separately. Use one of the following when the corresponding credential is configured for the consenting owner.

```sh
python main.py --kind email --provider github-owner --open-report
python main.py --kind email --provider linkedin
python main.py --kind email --owner-accounts
python main.py --kind email --provider gravatar
```

The compatibility flags `--owner-accounts` and `--mail-policy` also work with a restricted provider list. Use `tracex configure --list` to inspect owner credentials and supported operations.

Use `--organization-id Q8288` with an approved contact to compare it locally against one Wikidata organization. Only its QID goes to Wikidata. A match can return the platform identifiers that the same item declares. The report counts them separately from profiles seen on-platform. For a public control, Wikimedia Deutschland publishes its general address on its contact page. The phone numbers displayed by that page and Wikidata differed at review. [Organization contact](https://www.wikimedia.de/kontakt/) · [Wikidata item](https://www.wikidata.org/wiki/Q8288)

Mail policy checks report record counts, conflicts and the requested DMARC disposition. The [configuration guide](Docs/PROVIDERS.md) includes token scopes and credential setup.

## Evidence and exports

```sh
tracex search --username bsky.app --provider bluesky --activity \
  --export investigation.json --export investigation.csv --export investigation.pdf
```

Automatic HTML reports appear in `./reports/tracex-<UTC timestamp>-<unique ID>.html`. Use `--reports-dir PATH` to choose a directory or `--open-report` to open the file locally. The HTML includes embedded styling, platform findings, source links, coverage and a collapsible evidence ledger. Supported public organization logos and channel thumbnails are embedded when their official CDN returns a bounded PNG or JPEG. Reports also include offline platform symbols, returned usernames and display names, public bio links, available creation times and dated evidence for each account. Opening the report makes no external requests. Run `tracex report --release-check bluesky` to render the archived organizational lookup with its original collection times.

Each investigation export uses the same case ID, operation outcomes, UTC times, source locators and SHA-256 evidence digests. Output files are owner-only and existing files are preserved. Progress and source URLs go to stderr. Findings and the final summary go to stdout. Exit statuses are 0 for complete, 1 for invalid input or export failure, 2 for partial results and 3 for unavailable sources or a failed live diagnostic.

For supplied associations, pass `--associations declarations.json`. The file has a `case_ref` and an `associations` array with `identifier`, `platform`, `handle` and an opaque `reference` in each entry. Its case reference is used automatically unless you specify a matching `--case`. TraceX marks matching statements as declared evidence. They do not trigger additional lookups.

## Network settings

Search, doctor, network diagnostics and the host verifier accept the following options. Environment settings also apply to investigations through the local API. A command-line option takes precedence.

| Option | Environment variable | Default |
| --- | --- | ---: |
| `--connect-timeout` | `TRACEX_CONNECT_TIMEOUT` | 20 s |
| `--read-timeout` | `TRACEX_READ_TIMEOUT` | 20 s |
| `--request-timeout` | `TRACEX_REQUEST_TIMEOUT` | 25 s per attempt |
| `--investigation-timeout` | `TRACEX_INVESTIGATION_TIMEOUT` | 180 s per investigation |
| `--concurrency` | `TRACEX_CONCURRENCY` | 3 providers, up to 3 active HTTP requests |
| `--retries` | `TRACEX_RETRIES` | 2 additional eligible GET attempts |

The investigation deadline covers the provider queue, origin spacing, network requests and backoff. Optional HTML thumbnails use the remaining collection time. TraceX still writes the report with all completed findings after the deadline. Each request bounds its connect and read timeouts by the per-attempt budget. The verifier processes up to the configured number of independent providers at once and checks each provider's input kinds in order. Eligible transient GETs back off for 0.5 s, then 1 s. Setting retries to 3 adds a final 2 s backoff. Rate-limit responses and service cooldowns stop retries. Telegram Public and X Post retain their bounded two-route timeout fallback.

Run `tracex network-diagnostic` for independent public Telegram and X checks, or select one with `--provider telegram-public` or `--provider x-post`. To investigate the other timed-out services, select their fixed public controls, for example `tracex network-diagnostic --provider youtube-feed --provider lichess`. Use `--json` to capture DNS results, actual HTTP statuses, attempt durations and connection phases. A successful DNS lookup alone cannot verify a provider.

## Verify from a network-enabled Kali terminal

```sh
. .venv/bin/activate
tracex-verify-live --output reports/host-verification
tracex doctor --live --export live-checks.json
tracex doctor --live --provider bluesky --provider telegram-public --provider tiktok-public
tracex search --email postmaster@iana.org --export mail-domain.json
```

The Kali release receipt verifies seven public-profile providers and the email domain DNS adapter. Each `doctor --live` run reports its own outcome. Choose a fresh export filename for each run. [Verification results and receipts](Docs/VERIFICATION.md)

To run the offline regression suite, use `python -m pip install '.[test]'` and `python -m pytest -q`. Tests use synthetic responses. Normal searches contact the selected sources.

The optional legacy local API and dashboard remain available through `tracex serve` at `http://127.0.0.1:8765/`. The [architecture](Docs/ARCHITECTURE.md) documents the shared engine.
