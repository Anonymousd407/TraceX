# TraceX technical assessment

Developed by Shadrack Musa Nzowa for the AidersTech OSINT Aggregation Tool Development assessment in Tanzania. TraceX is his independent project. This report covers version 0.4.0.

## Objective and design

An analyst submits a username, full name, email address or phone number. The planner selects adapters that accept the input and reports any unmet preconditions. The async engine executes eligible operations under separate request and investigation budgets. One case report records independent observations, negative results, skipped operations and partial failures. An additional adapter can use the shared transport, evidence model and exporters without changing the CLI.

## Public evidence

The 27 November 2026 Kali run beginning at 15:08 UTC recorded 30 positive operations across 26 adapters. Its Bluesky username operation retrieved the organizational account for `bsky.app`. The Wikimedia Germany name operation retained two Wikidata declarations, for Facebook and LinkedIn, with revision references. The 28 November targeted run beginning at 19:50 UTC verified the Tavily-backed LinkedIn member name search. Matching public search titles and profile URLs are classified as candidates. Together the retained receipts establish 27 distinct historically verified adapters.

| Measure | Result |
| --- | --- |
| Catalogued platforms / executable adapters | 217 / 59 |
| Offline regression suite | 411 tests passed |
| Source installation | Wheel built from the source distribution and exercised in a separate environment |
| Outputs | Standalone HTML and optional JSON, CSV and PDF |
| Public examples | Two archived organizational reports with original collection times. The README images render the terminal output and the report HTML from these cases. |

## Interpretation

A catalog entry documents a platform. A contract test exercises implementation behavior. A positive host receipt requires a successful remote operation with attributable evidence. These measures answer different questions. Of the 59 adapters, 32 still need a qualifying positive live receipt. Platform permissions and API availability limit coverage. Personal email and phone searches can substantiate an account association only when a supported source or supplied case record provides the link.

The host evidence predates this documentation and packaging check. A reviewer can inspect the published indexes and rerun a public control with `tracex-verify-live --provider bluesky`. [Broad Kali index](../tracex/data/host-health-20261127T151106Z.json) · [Targeted LinkedIn index](../tracex/data/host-health-20261128T195054Z.json) · [Provider matrix](PROVIDERS.md)
