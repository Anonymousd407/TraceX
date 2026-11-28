# Single-day assessment release

This plan supersedes the seven-day estimate. One workstation and one release are sufficient for the assessment. External approvals and independent live verification remain contingent on provider access.

| Work block | Deliverable | Exit check |
| --- | --- | --- |
| Core engine | Identifier parsing, case scope, typed provider registry, bounded HTTPS transport and evidence model | Detect all three input types. Demonstrate stable account IDs, masked contact inputs and coverage counts. |
| Providers | Public profile adapters, limited Bluesky activity, GitHub social links, opt-in credentialed sources and local declarations | Run per-adapter positive and malformed-response tests. Run low-volume organizational smoke checks and record actual outcomes. |
| Analyst interfaces | CLI, loopback REST service and investigation dashboard | Open a case, follow real progress, inspect profile and evidence, record a review and export through the shared engine. |
| Regression testing | Offline provider contracts, identifier edge cases, rate limits, timeouts, partial failure, secure exports, API and dashboard interactions | Run the full suite. Keep test responses exclusively under tests. Record any workstation checks that could not complete. |
| Handover | Python wheel, operator instructions, as-built architecture, capability matrix and verification report | Install the wheel in a fresh environment, check the installed command and exercise a local case outside the source directory. |

## Interview demonstration

1. Open the directory and look up JamiiForums. Show its catalog-only status and the separate count of implemented providers.
2. On a network-enabled workstation, run the GitHub organizational lookup from the README. Open the report and point to the account type, native ID, retrieval time and source of any declared social link. If the provider is unavailable, show the genuine failure.
3. Run an authorized phone case with a supplied declaration. Show the calling code, masked number, declaration reference and zero external requests.
4. Inspect a profile and its evidence digest. Show how an operator with independent proof can attach a verified or rejected association and retain the earlier observation.
5. Export the case and show the offline test for a preserved profile after a throttled enrichment. Explain which scenarios were exercised against real servers and which were tested with controlled upstream responses.

Use the [verification report](VERIFICATION.md) for actual results and the [provider matrix](PROVIDERS.md) for current scope.
