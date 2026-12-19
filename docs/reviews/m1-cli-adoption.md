# M1 CLI adoption review

**PASS · 18 December 2026 · Offline verification** · [Roadmap](../roadmap.md#m1-acceptance-evidence) · [CLI guide](../../README.md)

Adopt the reviewed CLI, private file helpers and regression suite as the migration baseline. The candidate builds on `b873495`, which retained the CLI merged at `a7de217`. M1 is ready for an independent pull request. Account behavior and policy decisions remain open.

## Evidence

The clean candidate combined the committed tree with the proposed files only. With installed dependencies, isolated storage, synthetic credentials and network access disabled, all 179 unittest cases passed. Dependency consistency, Python compilation, CLI help and README command parsing passed. Independent simulations compared requests, resulting state, reports and exit codes. The extra simulations are separate from the permanent suite.

All 14 dry-run variants across seven commands made zero Spotify mutations and created no backups. Restore preview also required no login. Other previews can authenticate, read Spotify and update the local genre cache.

## Findings closed offline

| Finding | Adopted correction | Regression evidence |
| --- | --- | --- |
| H1 · Account continuity | Bind operations to the verified account and recheck after renewal. Protect token replacement. | Account switches stopped pagination, classification, creation, backup, submission, later batches or restore verification. Cancellation stopped execution. Only rejected grants prompted a new login during refresh. |
| H2 · Playlist selection | Require complete inventory and validate the owned destination. | Duplicate names, incomplete pages, failed lookups and unknown owners blocked affected writes. |
| H3 · Visibility | Require explicit public intent and confirm creation by reading metadata. | A private request with a public or unknown result received no additions. |
| H4 · Restore destination | Require a distinct, empty, owned private copy and compare ordered contents. | Original ID, nonempty, public and unowned targets blocked population. Missing, extra, reordered or unverifiable contents failed verification. |
| M1 · Ambiguous writes | Retry safe reads and eligible explicit rejections only. | Lost replies after accepted creates, appends, removals and library changes caused no replay. |
| M2 · Partial progress | Count acknowledged, rejected, uncertain and unattempted items separately. | For 201 additions, losing reply two gave 100, 0, 100, 1 respectively. The simulated playlist held 200. Explicit rejection gave 100, 100, 0, 1. |
| M3 · Backup integrity | Validate v1 documents before login and publish complete files exclusively. | Invalid positions, versions, identities and slots failed. Snapshot drift or backup failure blocked the associated write. |
| M4 · Classification | Respect credited genres and exclude expired evidence. Use conservative fallback without usable labels. | Fresh, empty, missing, expired, blocked, unavailable and failed states, legacy cache entries and partial credits were exercised. BWV 1007 matched and Mambo No. 5 stayed out. |
| M5 · Quota handling | Bound short retries, stop new lookups on exhaustion and retain completed evidence. | In-flight work was accounted for. Interrupted classification blocked dependent writes. Restart respected the block and eligible lookups resumed after expiry. |
| M6 · Failure reporting | Propagate CLI errors and distinguish creation from population. | Failed reads, exports, cancellation and uncertain writes exited nonzero. A decade interruption retained 1980 and identified 1981 and later work separately. |
| L1 · Export privacy | Restrict fields and publish private files without overwrite. | Same-second collisions preserved both outputs. Interrupted publication left existing files intact. |
| L2 · Availability | Preserve positions and separate missing playback evidence from explicit restrictions. | Null slots across pages, local files, missing IDs and malformed restrictions produced read-only reports. |
| L3 · Setup | Create a private configuration once and separate PKCE from catalog credentials. | A new file was owner-only under umask 022. Existing configuration survived unchanged. |
| G1 · Inventory drift | Compare complete ordered inventories again before consequential writes and refresh each year. | Same-size page shifts, disappearing targets and new duplicate names stopped unsafe selection. A newly appearing 1981 target was reused. |
| G2 · Snapshot continuity | Keep the original selection across backup reads. Advance only after acknowledged batches. | External changes blocked the next write with or without backup. Three valid batches completed 201 additions. |
| G3 · Playlist identity | Check URI, ID and type together. Use URI-only entries for membership. | Contradictions blocked preview and execution. Repeated organizer runs added no duplicates. |
| G4 · Library inputs | Validate every individual track ID before authentication. | Embedded targets and an invalid ID after 40 valid ones caused zero submissions. |
| G5 · Recovery identity | Keep unresolved slots and distinguish tracks from episodes even with the same ID. | A 108-slot source skipped positions 2, 3 and 5. All 105 supported occurrences matched across five read-back pages. The original stayed intact. |
| G6 · Concurrent cache | Merge under a bounded local lock, retaining newer evidence and longer blocks. | Independent processes shared a cache. Stale writers, a forced exit and a lock timeout preserved published state. |
| G7 · Export accuracy | Filter credentials by field and URL context. | JSON and CSV retained Basic and Bearer music names while excluding synthetic secrets. |
| J1 · Saved entries | Validate whole rows on every page before extracting tracks. | 192 invalid final-page variants across all three organizers stopped before classification, backup and writes. Compatible legacy, current and complementary rows worked. |
| J2 · Search completeness | Advance by raw positions and collect usable distinct results. | Fourteen positions with one null yielded 12 requested CSV rows. Overlap and genuine exhaustion worked. Invalid continuations and required offsets above 1000 failed without partial exports. |
| J3 · Result limits | Validate positive integers before client work. Retain supported unlimited reads. | 66 invalid Python cases and 24 invalid CLI cases stopped early. Positive limits and unlimited playlist reads worked. |

Batch checks covered 0, 1, 99, 100, 101, 200 and 201 playlist items and 39, 40 and 41 library items. Interruption before the second submission preserved 100 acknowledgements and left 101 items unattempted. See the [Python result contracts](../../README.md#migrating-python-callers).

## Accepted limits and follow-up

- Inventory and snapshot checks cannot lock Spotify. A same-name private playlist may be hand-curated. Inspect the target ID. Direct appends can repeat items. Ordinary writes report acknowledgements. Only restoration independently verifies ordered membership.
- A restore cannot recover omitted slots, access to unavailable recordings, original addition dates, collaborators or followers. Older v1 files cannot establish the provenance of a stored URI. Private publication needs hard links and cache coordination requires cooperating local processes. Already admitted requests can finish after a quota stop.
- Keep [live checks](../development-workflow.md#outstanding-live-checks) separately authorized. In particular, the previously reported visibility mismatch and real artist quota behavior remain unverified.
- Leave all [nine feasibility areas](../roadmap.md#m15-feasibility-review) open. The 90-day cache duration, quota scope and permission to retain or restore exports remain provisional.
- At M2, separate transport, identity checks, deterministic selection and CLI reporting. Preserve tested result contracts, review the Python runtime and establish reproducible performance baselines. Explicit destination selection, cross-release matching and general proposal verification remain at M7, M8A and M5A respectively.
