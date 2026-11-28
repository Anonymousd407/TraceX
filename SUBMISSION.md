# TraceX · AidersTech technical assessment

**Open-Source Intelligence Aggregation Tool Development**  
Submitted by Shadrack Musa Nzowa · TraceX 0.4.0, build 8

TraceX takes one username, email address, phone number or public display name. The CLI selects compatible adapters, runs them concurrently and writes one standalone HTML report. Each provider records what it returned, its source and the collection time. Exact handle matches, display-name candidates, published declarations and owner-confirmed associations have distinct meanings.

## Review the collected evidence

Open the two files in `examples/` in any browser. They contain public organizational results from the 27 November Kali host run and retain their original collection timestamps.

- `bluesky-organization.html` shows a profile retrieved directly from Bluesky for the handle `bsky.app`.
- `wikimedia-declarations.html` shows Facebook and LinkedIn identifiers published on the matching Wikimedia Germany item in Wikidata. Those statements provide leads for corroboration.

The registry includes 217 catalog entries and 59 executable adapters. Kali receipts establish positive results for 27 distinct adapters across all runs. The latest run tested only the indexed LinkedIn member search. The package contains the checked evidence digests. The full suite contains 411 regression tests. [Provider operations and access](Docs/PROVIDERS.md) · [Verification history](Docs/VERIFICATION.md)

## Run on Kali

Unzip the attachment and open a terminal in the extracted `TraceX` directory. Use Python 3.11 or newer. Installing dependencies and running live queries require network access.

```sh
sha256sum -c SHA256SUMS
python3 -m venv .venv
.venv/bin/python -m pip install dist/assessment/tracex_osint-0.4.0-8-py3-none-any.whl
.venv/bin/tracex --version
.venv/bin/tracex providers --implemented
.venv/bin/tracex search --username bsky.app --provider bluesky
.venv/bin/tracex search --full-name "Wikimedia Germany" --provider wikidata-social
```

These two live examples use public sources without an API key. Omit `--provider` to run all compatible operations. Reports appear in `reports/`. To rerun the tests, install pytest with `.venv/bin/python -m pip install "pytest>=8"` and run `.venv/bin/python -m pytest -q`.

## Scope and extension

- A personal email can yield domain and mail policy evidence. A social account association needs an explicit public declaration, supplied evidence or a supported owner-authorized connection.
- Phone input yields numbering-plan information. Subscriber identity and current location require evidence beyond a numbering plan.
- Name search can return multiple candidates. LinkedIn member discovery uses a Tavily Search API key configured by the reviewer using `.venv/bin/tracex configure linkedin-search`. Search indexes can omit profiles.
- Missing keys, rate limits, scoped misses and network failures appear in the report. A source can return a different answer on a later date.
- To add a source, implement an adapter in `tracex/providers/`, register its supported inputs in `tracex/registry.py` and add contract tests. Credentials belong in the local credential store or environment. [Architecture](Docs/ARCHITECTURE.md) · [CLI and exports](README.md)
