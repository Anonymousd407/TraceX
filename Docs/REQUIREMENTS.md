# TraceX requirements

**TraceX — Modular OSINT Aggregation Platform**  
Assessment for AidersTech, Tanzania · Architecture baseline · 27 November 2026

## What AidersTech is asking us to prove

An investigator starts with one identifier and receives an attributed account of the public footprints that supported sources can return. The official brief calls for multiple social platforms, an extensible search mechanism and punctual delivery. It leaves the language and framework open. The CLI, dashboard, evidence model, tests and privacy controls come from the TraceX project brief.

“All associated digital footprints” has a practical limit. A provider can expose a public account, hide it, change its handle or decline a request. A report is complete when it accounts for every selected source and every finding within the declared search scope. TraceX must tell the examiner what was searched, what was returned and which questions remain open.

## First release

Worldwide platform coverage is a product objective with an open-ended inventory. The [catalog](PLATFORM-CATALOG.csv) records named platforms independently of their adapter delivery dates. Both interfaces must distinguish catalog entries, tested operations and sources actually queried in this case. Region and language must never be prerequisites for listing a service.

One analyst works on one authorized subject at a time. Public social discovery starts with Bluesky, Telegram channels and TikTok creators. The [current capability matrix](PROVIDERS.md) lists credentialed platforms and the searchable account types. Bluesky can also contribute a small sample of public posts. TikTok can contribute a profile when its owner connects an authorized account through an approved app. GitHub supplies developer profiles and declared social links as an additional source. Email and phone can recover declared account handles from a case record. The analyst can approve those handles for a separate social-profile lookup. Gravatar is an optional email source. Phone numbers stay local.

| Starting point | Authorized operation | What the analyst may conclude |
| --- | --- | --- |
| Username | Preview exact platform candidates, including a Bluesky handle, an account at one configured Mastodon instance and optionally a GitHub login. Accept a qualified handle directly. For a bare alias, show the proposed namespaces before dispatch. A connected TikTok account can be compared with the supplied username. | Each matching response establishes a platform profile at collection time. A shared spelling alone leaves common ownership unresolved. |
| Public display name | Locate exact display-name candidates in bounded public search results on supported platforms. | Namesakes remain distinct and require corroboration. |
| Email | Validate locally and match exactly against a record supplied for this case. Optionally send the service-specific email hash to Gravatar after explicit approval. | A local statement attributes the listed account to the subject. A Gravatar response adds a separate observation about its public profile. |
| Phone | Parse an international number, or a national number with an explicit region such as `TZ`. Match the resulting E.164 value only against this case's supplied record. | A match yields declared accounts and their provenance. With no record, report local validation and the coverage gap. Numbering-plan validity says nothing about the subscriber. |

## Functional requirements

| ID | Required behavior |
| --- | --- |
| F1 | Accept one typed identifier through the CLI or dashboard. Preserve significant characters, reject ambiguous or invalid input with a correction and show a masked preview of sensitive values. |
| F2 | Capture a case reference, operator authorization and selected scope before dispatch. Keep synthetic fixtures in the test suite only. Expose contact processing with zero remote providers. Show the recipient and any provider-specific transformation. |
| F3 | Run the applicable providers, record unsupported or unconfigured sources, and preserve completed observations when a sibling source fails. A failed live provider always retains its live status. |
| F4 | Collect a minimal attributed extract, observation time, source locator, acquisition mode and provider version. Distinguish a platform-returned profile, a profile-declared link and a subject-supplied statement. |
| F5 | Normalize findings and deduplicate by platform account ID within a case. Preserve each distinct supporting observation and never merge different platforms on the strength of a username. |
| F6 | Assess profile discovery and subject association separately. Explain the evidence behind each association label. Support a reviewed verification or rejection with a reviewer, time and evidence reference. |
| F7 | Export versioned JSON, CSV and PDF case reports. The CLI summary and dashboard must agree on outcomes, findings, evidence and reasons. |
| F8 | Accept new platforms and aliases in the worldwide catalog without code changes. Support adding a reviewed lookup through one adapter, one registry entry and contract tests. Both interfaces show catalog status and available capabilities. |

## Non-functional requirements

| ID | Quality | Design target |
| --- | --- | --- |
| N1 | Reliability | Enforce transport and overall deadlines. Represent throttling, denial, upstream change and absence separately. Never replace an outage with a negative finding. |
| N2 | Performance | Overlap independent origins. Allow one outstanding request per origin, up to three globally. End live collection within 15 seconds, including queueing. |
| N3 | Privacy and security | Keep inputs and reports in memory by default. Restrict any explicit export, suppress identifying logs, keep keys server-side and send each provider only its approved input. |
| N4 | Reproducibility | Pin tested dependencies, version adapters and report schemas, and ship deterministic synthetic fixtures. Preserve enough provenance to audit a conclusion even after a profile changes. |
| N5 | Usability | Use English throughout. The CLI works in a plain terminal. The local dashboard supports keyboard navigation, visible labels and text statuses. Both interfaces explain partial results. |
| N6 | Maintainability and portability | Deliver a single Python package for a Linux workstation. Keep provider mappings, transport policy and reporting separate. Require no external database or paid subscription for the main demonstration. |

## Release acceptance

These are proposed pass conditions for the implementation. Each can be demonstrated with fabricated data in a network-disabled test environment.

| Test | Pass condition | Covers |
| --- | --- | --- |
| A1 · Input boundaries | Both interfaces accept the same three input types. Tests cover an explicit TZ national number and its international equivalent, missing region, email plus tag, custom-domain handle and malformed input. Invalid inputs make zero remote calls. | F1, N5 |
| A2 · Scope and disclosure | Missing authorization and an unapproved Gravatar hash disclosure each produce zero requests to the disallowed destination. Identifier validation and case declarations make zero network or DNS calls. | F2, N3 |
| A3 · Discovery and coverage | With fixtures, one approved alias produces separate Bluesky and Mastodon profiles. A Bluesky feed page containing an original post and a repost yields only the original post reference. A declared Instagram link stays labeled as unqueried. A matching connected TikTok fixture yields a profile, while a different connected username yields no match to the subject. Email and phone each recover a declared handle. Without a record, a phone lookup makes zero remote calls. Missing credentials produce a visible skip. | F3, F4 |
| A4 · Attribution and identity | Two observations with one platform ID yield one profile with both references. The same alias with different platform IDs yields two candidates. A self-declared link remains attributed to its source. Only a case-bound review with independent evidence can set a verified association. | F4–F6 |
| A5 · Partial failure | Inject a documented miss, denial, 429, timeout, malformed success body and 5xx. Every source gets the expected distinct outcome or reason. An enrichment failure preserves its parent profile. | F3, N1 |
| A6 · Scheduling | An instrumented transport shows overlapping calls to different origins, no simultaneous calls to one origin and no call during its signalled cooldown. A stalled run produces a partial report by 15 seconds plus 1 second test tolerance. | N1, N2 |
| A7 · Reports and privacy | Freeze the clock and IDs. Both interfaces show the same fixture findings as the schema-valid export. Recompute the digest of every retained extract. A sentinel phone, email, email hash and token are absent from logs and default exports. | F4, F7, N3, N4 |
| A8 · Extension and delivery | Add a regional platform with no adapter and find it by name in the directory. It makes zero requests and contributes zero to the count of queried platforms. Register a test-only adapter without changing the runner, CLI, dashboard or report schema. A reviewer can follow the setup guide, run the offline suite and reproduce the demo. | F8, N4–N6 |

Bulk lists, contact uploads to platforms, private account access, account-recovery probing, breach datasets, restriction bypasses and automated expansion from one subject to their contacts are outside the assessment. Team hosting and continuous monitoring are separate deployment decisions.

The [architecture](ARCHITECTURE.md) defines the evidence rules. The [technical research](TECHNICAL-RESEARCH.md) records the source limitations. The [roadmap](IMPLEMENTATION-ROADMAP.md) assigns the tests to delivery milestones.
