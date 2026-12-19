# Development workflow

[Project plan](README.md) · [Roadmap](roadmap.md) · [Decisions](decisions/README.md)

## Starting point

The existing CLI is the reference for migration. The branch `spotify-2026-api` merged into `main` at `a7de217` after three milestones.

| Commit | What to preserve or review |
| --- | --- |
| `fe93a96` | Loopback login, PKCE, cancellation and refreshed login handling |
| `317454e` | The 2026 endpoint migration, batch handling and error reporting |
| `af68a8c` | Artist lookup caching, classical rules and the original organizer's duplicate prevention |

The M0 baseline at `b873495` retained that CLI and its 17 classifier tests. M1 adopted the reviewed CLI changes and regression suite as the migration baseline. Preserve preview behavior, account and destination checks, write reports, availability scans, private exports and verified restoration. See the [adoption record](reviews/m1-cli-adoption.md) and [Python result contracts](../README.md#migrating-python-callers).

## Feasibility and performance

Before major implementation, complete the [M1.5 feasibility review](roadmap.md#m15-feasibility-review) for all nine areas. Record technical evidence and permitted use separately. Carry unresolved questions and fallbacks into the affected milestone. Keep the review date for each Spotify source or response separate from the roadmap revision date. Editing the plan does not refresh the evidence.

From M2 onward, compare affected workflows with the [performance baseline](roadmap.md#performance-from-m2-onward) using the [procedure below](#performance-checks). If a milestone affects no measured workflow, record that explicitly in its verification results.

## One milestone at a time

1. Define the user outcome, scope, exclusions and acceptance examples in the relevant feature page.
2. Check the [API map](spotify-api.md), tier, scopes and data lifecycle. Record uncertainties before relying on an endpoint or field.
3. Review the working tree and create a dedicated branch for the milestone when implementation is authorized. Keep changes small enough to test independently.
4. Implement the smallest complete workflow. Separate rules, Spotify transport, application actions and presentation.
5. Exercise the applicable checks below. Record observed results, limitations and any skipped live checks.
6. Review the diff, update the affected documentation and add a decision record if a durable choice changed.
7. Merge after review. Mark the milestone complete only when its completion checks are satisfied.

## Verification levels

| Level | Examples |
| --- | --- |
| Unit | Earliest addition, different editions, null dates, pins, genre fallback, rotation limits and group allocation. |
| API contract | Synthetic current and legacy item shapes, multiple pages, missing fields, authorization denial, token expiration, quota responses and version changes. |
| Application | A dry run performs no Spotify write. A rejected row stays untouched. An ambiguous append never repeats blindly. A failed read cannot cause creation. |
| Browser | Connect with a fixture account, select one of two same-name playlists, decline a change, apply a subset and resolve a stale preview. Check keyboard navigation and narrow layouts. |
| Live | Start with explicitly authorized reads. Use a disposable destination for separately authorized writes, verify privacy and check the resulting playlist in Spotify. |

For offline verification, run `python -m unittest discover -s tests -v` and `python -m pip check` from the repository root in the project environment. At M1 closure, discovery ran 179 tests including the original classifier suite. Record the revision, local changes and test set for each run. Keep credentials and network access out of synthetic tests.

Plan pytest, Playwright, Ruff and Pyright checks as the relevant modules arrive. Test runs should be reproducible without a developer's personal library.

## Performance checks

Start at M2 with reproducible synthetic libraries of ordinary and large sizes. Record the fixture version, generator seed, sizes, test environment and workflow settings. Keep the same inputs and simulated responses for comparisons. Include repeated recordings, gaps in metadata and simulated quota stops.

- At each milestone rerun affected workflows. Verify eligible tracks and exclusion reasons before comparing performance.
- Record elapsed time, request count, retries and quota interruptions for each size. Separate cold and warm runs where caching is permitted. Add time to preview and verification as those steps arrive.
- Compare against the previous baseline. Investigate regressions and document any accepted trade-off. At M19 review the trend from M2 and test larger workloads.

## Outstanding live checks

Live checks require separate authorization. Start with interactive PKCE login, cancellation, refresh, account continuity and read-only scans. Check artist coverage and quota responses without assuming the previously reported block is still active. Revisit the report of a private request appearing public by comparing the requested visibility, API read-back and Spotify interface before adding anything.

Use disposable destinations for authorized playlist removal, decade and classical updates and backup restoration. Compare supported episode and track order and confirm the original stays intact. Saving and removing Liked Songs requires explicit authorization for those library changes. Record account results separately from offline evidence.
