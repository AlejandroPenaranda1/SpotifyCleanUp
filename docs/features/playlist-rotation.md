# Playlist rotation

[Project plan](../README.md) · [Smart playlists](smart-playlists.md) · [Protection](library-management.md#protecting-manual-curation)

**Agreed first version.** Rotation starts only when the user requests it for a selected playlist. It recommends swaps. The user can accept or decline each pair and inspect the combined result before applying it.

## How a suggestion is built

1. Choose a playlist and **Suggest rotation**. Specify how many songs to change. Reuse an existing rule such as 1980–1989 or choose criteria for this request.
2. Read every playlist entry and its addition date. Keep pins and protected favourites out of the outgoing selection. Order eligible entries by the date they entered this playlist, oldest first. A missing date goes to separate review. Never infer that an old song is disliked or rarely played.
3. Find incoming songs absent from the entire original playlist. **Proposed default** starts with recently saved Liked Songs, newest saves first. Offer older favourites as a fallback only if the user allows them.
4. At M13, apply the shared M2 rules to each incoming candidate, including the selected decade, genre, exclusions and any supported [vocal-language and instrumental settings](vocal-language.md) from an M12 recipe. Never relax a filter to fill a slot. Exclude confirmed playback problems, duplicate recordings and other proposed additions. An album copy of a single already in the playlist adds no variety.
5. Pair each eligible outgoing song with one incoming song. Cap the proposal at the number of eligible replacements. An unmatched outgoing song stays.
6. Show both titles, artists, dates and the rule that qualified the replacement. Offer **Accept swap**, **Keep this time**, **Try another** and **Pin**. Only approved pairs enter the final selection in [Pending Changes](change-management.md).

## Example

A 40-song playlist has an 80s rule. The user requests three swaps. The very oldest track is pinned and two recently liked 80s recordings qualify.

| Song taking a break | Suggested replacement | Decision |
| --- | --- | --- |
| Neon Street, in the playlist since 2020 | Harbour Lights, released in 1986 and liked yesterday | Accept |
| Last Train, in the playlist since 2021 | City Radio, released in 1983 and liked last week | Keep this time |

The proposal changes one song. The other 39 remain, the resulting playlist has 40 songs and Liked Songs is unchanged. The names and dates in this example are fictional.

## Safety and ordering

- **Proposed.** Keep manually curated and unknown-origin entries out of bulk removal. Allow individual review. Pinned tracks are always excluded.
- To preserve the listening order, preview the desired position for each replacement. If the available operation cannot safely preserve it, show the alternative or leave the pair pending.
- Verify the addition before removing its outgoing partner. If the second step fails, the playlist can temporarily have one extra song. Show the actual state and offer a fresh corrective proposal. Never assume both writes succeeded together.
- A changed playlist version invalidates the plan. Cancelling all pairs writes nothing.

## Later options

The choice between newly liked songs only and an optional fallback remains open. M14 assesses reminders or scheduled proposals. Unattended writes need a separate decision.

Percentages, configurable cooldowns, scheduled proposals and authorized automatic refreshes are future decisions. Check [Spotify policy and storage](../privacy-and-storage.md) before retaining rotation history or introducing unattended access. The first release of rotation always runs on request.
