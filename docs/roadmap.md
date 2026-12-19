# SpotifyCleanUp delivery roadmap

**M1 complete · M1.5 next · 18 December 2026** · [Project plan](README.md) · [Development workflow](development-workflow.md)

M0 closed after documentation verification. M1 adopted the CLI after offline review. Neither milestone had a measured performance workflow. The first baseline is due at M2.

**Agreed sequence.** M1.5 assesses feasibility before major implementation. M6 introduces the local web interface. M10 delivers the first usable personal application. The checks from M1.5 onward describe planned work. A proposed option can be deferred without moving the release boundary.

## Phase 1 — Foundation

| Milestone | Outcome | Completion check |
| --- | --- | --- |
| M0 | Planning and architecture | Document scope, API constraints, stack, module boundaries, user experience, delivery sequence and open decisions. |
| M1 | Review the CLI, prototype and audit findings | Compare the working tree with the merged CLI. Test target selection, privacy and visibility, uncertain writes, quota stops, exit codes, exports and recovery offline. Record changes to adopt and outstanding account checks. |
| M1.5 | [Spotify feasibility review](#m15-feasibility-review) | Before major implementation, assess all nine areas below. Record the evidence, limits, allowed subset and fallback for each affected workflow. |
| M2 | Modular Python application and shared selection rules | Separate Spotify requests from independently testable application logic. Preserve agreed CLI behavior and introduce project tooling and repeatable checks. Identical inputs and criteria produce the same eligible tracks and reasons for exclusions. Establish the first [performance baseline](#performance-from-m2-onward). |
| M3 | Spotify integration, sign-in and compatibility | Verify PKCE, cancellation, refresh, minimum scopes, account identity, complete pagination and quota behavior against current documentation and test responses. Resolve outstanding live checks where authorized. |
| M4 | Database and configuration | Migrate permitted settings. Test expiry, disconnect and account isolation. Document what stays in memory, what is deleted and what is never retained. |
| M5A | [Pending Changes](features/change-management.md) | Dry run and review use the same proposal. Apply only approved rows. Reject stale or ambiguous targets, prevent double submission and verify the result with a fresh read. |
| M5B | [Independent backup and recovery verification](features/change-management.md#recovery) | Explain unavailable export or recovery options before approval. Test failed backups, partial batches and lost replies. A requested backup failure blocks the write. Preserve missing slots in backups and report skipped entries on restore. Separate confirmed, remaining and uncertain changes. Verify permitted restores as new private copies preserving supported order and repeats. Document unsupported recovery paths. |

## M1 acceptance evidence

The [adoption record](reviews/m1-cli-adoption.md) closes 23 findings against the CLI in `b873495`. All 179 offline tests passed in a clean candidate. Independent simulations checked account and destination changes, visibility, interrupted writes and exit codes, quota stops, private exports, ordered recovery, saved-entry validation, search pagination and limits. All 14 preview variants across seven commands made zero Spotify mutations and created no backups.

Separate authorization is still required to check actual login and refresh, playlist visibility, removal, Liked Songs writes, decade and classical updates, artist quotas, availability, backup and restoration [on an account](development-workflow.md#outstanding-live-checks). M1 leaves policy and retention decisions open.

## M1.5 feasibility review

Use the [API map](spotify-api.md) and [privacy review](privacy-and-storage.md) as starting points. **Agreed assessment, open outcomes.** For each area, distinguish technical capability from permitted use. Keep the evidence review date separate from the roadmap revision date. Include the applicable tier, official source, evidence from tests or authorized account checks, coverage or limitations, remaining uncertainty, product decision and fallback.

| Area | Question and evidence to collect | Fallback if evidence is insufficient |
| --- | --- | --- |
| Artist genres | How often are genres present, empty, missing or blocked? Measure each case separately. | Explain classification evidence and keep uncertain matches out of strict filters. |
| Vocal language | Can a permitted source reliably identify all languages sung or spoken in the exact recording? Measure coverage and false matches across translated, bilingual and instrumental versions. | Offer manual confirmation for this preview. Hold unknowns for review and leave automatic detection disabled until validated. |
| API quotas | How many requests do typical scans and previews use? Simulate quota stops offline and check what happens to remaining work. | Filter by date first, deduplicate requests and flag incomplete results. |
| Recording identity | How consistently do ISRC, credits, duration and version labels distinguish single and album releases? | Show uncertain pairs for review with no removal selected. |
| Precise playlist removal | Can one repeated occurrence be removed while preserving every other occurrence and its order? | Block ambiguous removal and leave the playlist intact. |
| Storage and recovery | Which caches, backups, exports, pins and recovery records are allowed? Establish retention periods and deletion controls. | Limit retention and disable unsupported export or restore paths. |
| Automation | Which scheduled reads, proposals and writes are permitted and practical when the Mac sleeps or goes offline? | Keep refresh on demand. Consider a reminder that opens review. |
| Group Mix | What can participants independently authorize, filter, approve and share across accounts? | Evaluate direct song selection. Defer remote sharing if unresolved. |
| Commercial feasibility | What access, approvals, business requirements, quota capacity and operating costs would wider distribution involve? | Keep the personal release independent of commercialization. Reassess at M22. |

Rate each capability **supported**, **constrained**, **unsupported** or **unverified**. For a constraint, specify the usable subset. For an unresolved dependency, identify the affected milestone and the next check. Defer only the affected behavior and recheck evidence before enabling it.

## Performance from M2 onward

Start at M2 with fixed synthetic libraries of ordinary and large sizes. At every milestone rerun affected workflows against the same inputs. If no measured workflow is affected, say so in the milestone results. For each run, record library size, elapsed time, request count, retries and quota interruptions. Separate cold and warm cache runs where caching is permitted. Add time to preview and verification as those workflows arrive. Investigate regressions against the previous baseline and document any accepted trade-off. See the [measurement procedure](development-workflow.md#performance-checks).

## Phase 2 — Personal application

| Milestone | Outcome | Completion check |
| --- | --- | --- |
| M6 | Local web interface | Serve essential responsive screens through FastAPI. Connect an account, navigate the library and reach Pending Changes by keyboard. |
| M7 | [Library and playlist management](features/library-management.md) | Select the exact playlist ID before editing. Distinguish identical names, separate Liked Songs and identify read-only sources. Test protection choices. |
| M8A | [Identify duplicate recordings](features/duplicate-detection.md) | Run a read-only comparison and verify that no Spotify write method is invoked. For a supported single and album pair, recommend keeping the earliest addition in the selected collection. Leave ties, missing dates, insufficient evidence and conflicting editions undecided. |
| M8B | [Reviewed duplicate removal](features/duplicate-detection.md#reviewed-removal) | Apply only individually approved, safely addressable removals through Pending Changes. Test repeated occurrences, protected tracks, stale versions, decline and separate confirmation for Liked Songs. Verify that switching accounts invalidates approval and blocks removal. Verify other collections stay unchanged. |
| M9 | [Unavailable entries](features/unavailable-songs.md) | Preserve placeholder positions and distinguish account restrictions from missing evidence. A failed replacement leaves the original intact. |
| M10 | [Year, decade and classical organization](features/classification.md) and first usable personal release | Reuse M2 selection rules. Explain inclusions and exclusions, handle missing dates and genres, and verify an unchanged repeat adds nothing. Subject to M1.5, offer the proposed [vocal-language filter](features/vocal-language.md) with manual review. Complete the release checks below. |

## M10 release checks

- Connect locally, select one of two identically named playlists and preview changes. Require explicit manual approval. Verify that only approved rows reached the selected playlist and check the resulting membership and order.
- Decline an individual change and cancel a full review. Neither action writes to Spotify. A playlist edit leaves Liked Songs untouched.
- Change the playlist after preview. Require a fresh review. Interrupt a batch and identify the remaining work. Simulate a lost reply and verify recovery never repeats a successful append.
- For the proposed language option, preview 1980–1989 in English only. Check both versions of a translated song, bilingual vocals, an instrumental and a track with no language data. Reset to **Any language** and verify the original selection returns. If the option is deferred, record the reason and verify the unrestricted path.
- Record offline results separately from any authorized live checks. Manual approval remains mandatory.

## Phase 3 — Playlist curation

| Milestone | Outcome | Completion check |
| --- | --- | --- |
| M11 | [Playlist comparison](features/playlist-comparison.md) | Introduce Curate at M11. Compare two selected playlists without editing them. Show shared recordings, tracks unique to each, alternate editions, uncertain matches and an explained overlap percentage. |
| M12 | [Smart playlists and recipes](features/smart-playlists.md) | Add recipes to Curate. Save and reuse basic M2 criteria for release dates, dates saved to Liked Songs and supported vocal-language choices. Include user-selected exclusions and protected favourites. Select a destination explicitly and show shortfalls without relaxing criteria. |
| M13 | [On-demand rotation](features/playlist-rotation.md) | Add rotation to Curate. Recommend the oldest eligible entries first. Respect pins and protected favourites. Apply any supported language criteria to distinct incoming songs. Apply only accepted pairs. |
| M14 | Assisted and scheduled refresh review | Validate policy, authorization, expiry and offline behavior. Start with a reminder or proposal. Unattended writes require a separate decision. |
| M14.5 | Deployment decision before remote features | Compare local and hosted options for remote callbacks, availability, account isolation, privacy, quotas, reliability and cost. Document a viable path before remote work or defer remote features and retain the personal app. |

## Phase 4 — Social features

Remote work depends on a viable M14.5 decision and the permitted scope of Group Mix under M1.5.

| Milestone | Outcome | Completion check |
| --- | --- | --- |
| M15 | Independent authorization | Verify eligibility, consent, account isolation, remote callbacks and disconnection before inviting friends. |
| M16 | Groups and invitations | A participant can join, decline or withdraw. Only approved contributions are visible to the group. |
| M17 | [Group Mix](features/group-mix.md) | Test genre and decade filters, balanced contributions, overlap, missing genre data and insufficient candidates. Verify what library filtering is permitted. |
| M18 | Collaborative preferences and voting | Preview the effect of votes and exclusions. Resolve conflicts before host approval. Evaluate optional related suggestions separately. |

## Phase 5 — Expansion decisions

| Milestone | Outcome | Completion check |
| --- | --- | --- |
| M19 | Performance and usability review | Compare results since M2, test larger synthetic workloads, measure preview time and request counts, and resolve the most disruptive review and accessibility issues. |
| M20 | Reassess deployment | Revisit the M14.5 local Mac and hosted options using measured demand, actual reliability, costs, privacy constraints and quota usage. Decide whether to retain or change the deployment. |
| M21 | Desktop or mobile application | Identify a concrete need the responsive website cannot meet before committing to another client. |
| M22 | Broader availability | Revisit the M1.5 commercial assessment with current access tier and approval requirements, business prerequisites, policy compliance, usage and support costs. Record a go/no-go decision. |

## Backlog without a delivery date

- **Forgotten Music** would find Liked Songs absent from the user's owned playlists. An incomplete scan cannot establish absence.
- **Advanced rule builder** would support complex combinations, conditional exceptions, artist limits and cross-playlist exclusions. Basic exclusions and protected favourites belong to M12.
- **Natural-language filtering** would translate a written request into visible, editable rules. Review privacy and permitted processing before choosing an implementation.

**Time Machine** is an example of the existing [saved-date filter](features/smart-playlists.md#saved-date-example). Choose Liked Songs saved from 1 June to 31 August 2023 to revisit that summer. It needs no separate feature.

## Planning questions still open

- Should hand-picked and unknown-origin songs require individual approval even when the playlist is eligible for bulk rotation? [Proposed protection rules](features/library-management.md#protecting-manual-curation)
- Should newly liked songs be the sole replacement source or the first choice with an optional fallback? [Rotation](features/playlist-rotation.md)
- Which user-directed exports, recovery data and scheduled operations are permitted? [Privacy review](privacy-and-storage.md)
- Can the group workflow filter individual Liked Songs as proposed, and what evidence counts as a genre match? [Group Mix](features/group-mix.md)

## Appendix — Vocal language

The [vocal-language specification](features/vocal-language.md) covers the proposed option, recording-specific evidence, multilingual selection, instrumentals and the M10 example. Automatic coverage and permitted sources remain open at M1.5.

## Appendix — Playlist comparison

The [playlist comparison specification](features/playlist-comparison.md) separates the agreed read-only M11 feature from the proposed matching procedure, overlap formula and edge cases.
