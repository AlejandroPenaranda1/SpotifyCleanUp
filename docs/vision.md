# Product vision and scope

[Project plan](README.md) · [Roadmap](roadmap.md)

**Agreed direction.** Start with a useful personal library manager. A person should be able to find a problem, understand a suggested fix, and decide exactly which changes reach Spotify.

## Four jobs

| Job | Example | Outcome |
| --- | --- | --- |
| Organize | “Make a playlist of my 1980s tracks.” | A preview based on release year, with classical music handled according to the chosen rule. |
| Clean | “I liked the single and then the same recording on the album.” | Keep the earliest save by default. Review the later entry before removing it. |
| Curate | “My 80s playlist feels stale.” | Suggest swaps for older entries while keeping favourites and the playlist size intact. |
| Connect | “Give each friend a few picks in our funk playlist.” | A later group workflow uses individually authorized contributions and an explicit genre. |

## First personal release

- Connect a Spotify account locally. Browse Liked Songs, playlists and relevant album and artist information.
- Select an owned playlist by ID before proposing edits. Start a separate action for changes to Liked Songs.
- Find single/album duplicates, missing slots and restricted tracks. Explain the evidence and offer replacements only where justified.
- Organize a chosen set of songs by year, decade or classical classification.
- Review proposed edits in Pending Changes, approve or decline individual items, verify results and offer recovery where supported.

M6 introduces the local web interface. M10 delivers the [first usable personal release](roadmap.md#m10-release-checks) with explicit approval, verification, decline and interruption checks. The proposed [vocal-language filter](features/vocal-language.md) depends on M1.5 feasibility. The release can proceed with unrestricted language selection.

## Later releases

Curate opens at M11 with [read-only playlist comparison](features/playlist-comparison.md). M12 adds reusable recipes and M13 adds on-demand rotation. M14 assesses scheduled proposals. Decide how to support remote access at M14.5 before pursuing group authorization, invitations, Group Mix or voting. Use measured demand and device needs to revisit deployment at M20 and a dedicated client at M21. A responsive local website can remain the final product if it meets the need.

## Boundaries

Playback, downloading audio, cross-service music transfers, a social network, billing and native mobile distribution are outside the first release. No feature should depend on full listening histories or hidden taste profiles.

## Product checks

- Can I see which account and playlist will change, even if two playlists share the same name?
- Can I keep a track I chose by hand, decline a swap or cancel an entire review with no Spotify write?
- Can I tell what happened after an interrupted operation, including which changes remain uncertain?
- Can I use the personal workflows without a hosted service or inviting friends?

These questions guide acceptance tests. The [roadmap](roadmap.md) assigns them to milestones.
