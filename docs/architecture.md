# Application architecture

[Project plan](README.md) · [Technology stack](technology-stack.md) · [Data model](data-model.md)

**Agreed direction.** Use a modular monolith. The first deployment is one local Python application with a browser interface and a CLI. The layout below describes the target structure. Introduce modules when their milestones need them.

## Responsibilities

```text
spotify_cleanup/
├── config/              Environment and application settings
├── auth/                Account connections, PKCE, grants and renewal
├── spotify/             Web API transport, paging, quotas and response mapping
├── library/             Liked Songs, artists and album information
├── playlists/           Target selection, ownership, entries and versions
├── classification/      Genre evidence, classical rules and explanations
├── duplicates/          Recording identity and earliest-addition selection
├── availability/        Playback evidence, placeholders and replacements
├── rules/               Deterministic selection, exclusion reasons and reusable recipes
├── rotation/            Proposed pairs of outgoing and incoming songs
├── groups/              Invitations, contributions and group decisions
├── changes/             Preview, approval, execution and verification
├── backups/             Permitted exports, recovery and restore previews
├── scheduling/          Triggers for explicitly configured operations
├── storage/             Application state, migrations and temporary caches
├── api/                 FastAPI transport for application operations
├── web/                 Jinja2 templates, HTMX interactions and styles
└── cli/                 Terminal commands and output
```

## How the parts fit

```text
Local browser → Web routes ──┐
Future app    → API routes ──┼→ Shared application operations
CLI           ───────────────┤       ├→ Read library and playlist state
Later scheduler ─────────────┘       ├→ Run feature rules and build a proposal
                                    └→ Review and execute through changes/
                                                 ├→ Spotify client + auth
                                                 └→ Permitted local state
```

- The CLI can call Python operations directly. It should work without running a web server. Web routes and API endpoints call those same operations.
- The Spotify client owns HTTP details. A rule receives ordinary domain objects and returns candidates with reasons. That lets tests run with invented tracks and no live account.
- The changes module owns the decision to write. Each feature can propose operations. Only the executor invokes Spotify mutation methods after approval.
- The storage module separates user settings, short-lived review state and credentials. See [privacy and storage](privacy-and-storage.md) for retention constraints.
- A scheduler triggers an existing operation. It cannot grant permissions, infer consent or skip review.

## Every playlist modification follows one workflow

```text
Select an existing playlist by ID or explicitly choose a new one
    ↓
Read the current Spotify state and validate account, owner and visibility
    ↓
Apply the chosen rules and check recording identity and availability
    ↓
Calculate proposed changes, including protected entries and skipped items
    ↓
Review in Pending Changes and approve the selected changes
    ↓
Prepare permitted recovery information where required
    ↓
Recheck permissions, target and playlist version
    ↓
Apply approved operations in bounded batches
    ↓
Read back the result, verify it and record the outcome
```

A dry run ends at preview. A changed target invalidates approval. An uncertain write is followed by a read before any retry. A group of operations can partially succeed. The UI must report the affected targets separately. Details live in [change management](features/change-management.md).

## Example of a shared operation

For a rotation request, the playlist module supplies ordered entries with their playlist addition dates. The library supplies eligible Liked Songs with their save dates. Rules narrow the pool, duplicate detection removes recordings already present, and rotation proposes pairs. The browser and CLI show the same pairs. A declined pair reaches neither the executor nor Spotify.

## Migration from the CLI

1. Review the existing working tree and preserve reproducible offline tests. Record which details still need a live check.
2. Complete the [M1.5 feasibility review](roadmap.md#m15-feasibility-review) before major implementation. At M2 isolate deterministic rules from request handling and establish the [performance baseline](development-workflow.md#performance-checks).
3. Extract Spotify transport, login and entry mapping from `spotify_client.py`. Preserve the callback path and the classifier's explanatory output. Verify the integration at M3 and define permitted storage at M4.
4. Move proposal logic out of command handlers at M5A. Verify that a preview performs no Spotify writes. Test backup and recovery independently at M5B.
5. Introduce the local web and API routes on top of the same operations at M6. Retire direct CLI write paths only after their replacements are covered.

M8A identification and [M11 comparison](features/playlist-comparison.md) share recording evidence and read-only playlist data. Only M8B adds a duplicate removal path through Pending Changes. M10 organization, M12 recipes and M13 rotation reuse the M2 rules.

The current name-based organizer is a migration concern. The intended product requires explicit target selection even when only one playlist has that name.
