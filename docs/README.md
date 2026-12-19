# SpotifyCleanUp project plan

**M1 complete · M1.5 next · 18 December 2026**

The [M1 adoption review](reviews/m1-cli-adoption.md) records the accepted CLI behavior, offline evidence and outstanding live checks. The [M1.5 feasibility review](roadmap.md#m15-feasibility-review) is next.

SpotifyCleanUp helps people keep a music collection organized and refresh their playlists without losing the choices they made by hand. The first release is a personal tool running on a Mac. M6 introduces the local website. M10 is the [first usable personal release](roadmap.md#m10-release-checks). Remote social features depend on the M14.5 deployment decision.

This directory describes the intended product. The [repository README](../README.md) covers the adopted Python CLI. Its previews, playlist backups, private-copy restoration, availability scans and regression tests form the [starting point for migration](development-workflow.md#starting-point).

## Start here

| Planning area | What to read |
| --- | --- |
| 1. Product scope | [Vision, first release and exclusions](vision.md) |
| 2. Spotify feasibility | [API capabilities, credentials and constraints](spotify-api.md) and [privacy and storage](privacy-and-storage.md) |
| 3. Application design | [Architecture](architecture.md), [technology stack](technology-stack.md) and [data model](data-model.md) |
| 4. User experience | [Navigation and essential screens](user-experience.md) and [Pending Changes](features/change-management.md) |
| 5. Delivery | [M0–M22 roadmap](roadmap.md) and [development workflow](development-workflow.md) |
| 6. Feasibility and future ideas | [M1.5 review](roadmap.md#m15-feasibility-review) and [unscheduled backlog](roadmap.md#backlog-without-a-delivery-date) |
| 7. Documentation | This index, the feature specifications below and the [decision record](decisions/README.md) |

## Feature specifications

| Decision | Specification |
| --- | --- |
| Choose exactly where edits are allowed | [Library, ownership and manual curation](features/library-management.md) |
| Keep the first addition of a single/album pair | [Duplicate detection](features/duplicate-detection.md) |
| Find silent placeholders and review possible substitutes | [Unavailable songs](features/unavailable-songs.md) |
| Explain the treatment of classical music and uncertain genres | [Classification](features/classification.md) |
| Filter by the languages of a recording, subject to feasibility | [Vocal language](features/vocal-language.md) |
| Compare shared recordings and alternate editions without editing playlists | [Playlist comparison](features/playlist-comparison.md) |
| Organize by date or reuse a selection rule | [Smart playlists](features/smart-playlists.md) |
| Request swaps for the oldest eligible entries | [Playlist rotation](features/playlist-rotation.md) |
| Combine contributions from consenting friends | [Group Mix](features/group-mix.md) |
| Preview changes, approve a subset and recover from interruptions | [Change management](features/change-management.md) |

## How to read the plan

**Agreed** identifies the product direction and explicit user choices. **Proposed** identifies a suggested default that can still change. **Needs verification** identifies an API, policy or live-account question. None of these labels indicates that a feature has shipped.

The highest-impact open choice is how to protect hand-picked tracks. The [proposed policy](features/library-management.md#protecting-manual-curation) allows a suggestion on a selected playlist while reserving removal of a hand-picked song for individual approval.

See the [undated backlog](roadmap.md#backlog-without-a-delivery-date) and [open planning questions](roadmap.md#planning-questions-still-open) for choices outside the agreed delivery sequence.

## Keeping the documentation useful

- Update the relevant feature page when a rule or example changes. Keep acceptance examples close to the rule.
- Keep milestone order and completion criteria in the roadmap. Record durable choices and their consequences in [decisions](decisions/README.md).
- Date the Spotify compatibility review and cite official references next to the behavior they describe.
- Keep credentials, actual playlists and identifying account details out of examples. Use invented fixtures.
- Update the root README with runnable instructions when an implementation has been verified.
