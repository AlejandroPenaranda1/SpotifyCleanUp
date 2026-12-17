# Smart playlists and reusable rules

[Project plan](../README.md) · [Classification](classification.md) · [Rotation](playlist-rotation.md)

**Agreed direction.** Let people define which songs belong in a playlist, save useful selection rules and run them again on demand. A recipe describes the selection. The user still chooses where it applies.

## Shared selection rules

**Agreed sequence.** M2 defines deterministic rules. The same tracks, evidence and criteria must produce the same eligible tracks and reasons for exclusions. M10 uses them for year, decade and classical organization. M12 adds reusable recipes in **Curate**, including a choice of date basis, basic user-selected exclusions and protected favourites. M13 applies them to incoming rotation candidates.

## Basic recipe choices

| Choice | Example |
| --- | --- |
| Source | Liked Songs or an explicitly selected accessible playlist |
| Date basis | Album release year or date saved to Liked Songs |
| Range | 1980 through 1989, inclusive |
| Categories | Exclude classical music, or select a genre with adequate evidence |
| Vocal language, if feasible | [Any language](vocal-language.md) by default, or selected languages with a separate option for instrumentals |
| Exclusions | Omit songs the user selects from the candidate pool |
| Protected favourites | Keep selected songs in the destination when suggesting changes |
| Size | Up to 40 distinct recordings |
| Action | Create a new playlist, propose additions to a selected playlist or request rotation from M13 |

**Proposed order.** Filter by date, user-selected exclusions and availability first. Apply supported category and language rules, resolve duplicate recordings, enforce the size limit and compare with the selected target. Report a shortfall without relaxing criteria. Save the language settings with the recipe. Recording confirmations apply only to the current preview.

An exclusion prevents a proposed addition. It never removes an existing entry. A protected favourite stays in its selected destination even when it falls outside the recipe. Follow the [storage limits](../privacy-and-storage.md) for track references and ask the user to confirm any session-only choices again on reuse.

**Backlog.** The advanced rule builder covers complex combinations, conditional exceptions, artist limits and cross-playlist exclusions. [Natural-language filtering](../roadmap.md#backlog-without-a-delivery-date) is also unscheduled.

Year organization produces a playlist for a year. A decade can produce one list per year, while a range produces one combined playlist. Show the intended destinations and let the user approve each. Resolve names to user-selected IDs before updating anything.

## Saved-date example

To revisit summer 2023, choose Liked Songs and filter by **date saved** from 1 June through 31 August 2023 inclusive. A 1986 release saved in July 2023 qualifies. A July 2023 release saved in September does not. This covers the Time Machine idea through the existing date choice.

## Example recipe

“80s favourites” uses Liked Songs, the 1980–1989 edition range and a limit of 40. An album released in 1986 but liked yesterday qualifies. A 2014 reissue of an older recording requires review if the original year is unknown. A duplicate release already represented in the target does not create an additional slot.

Running a recipe in add-only mode proposes missing entries. No song is removed simply because it falls outside an updated rule. [Rotation](playlist-rotation.md) handles explicit swap requests separately.

## Acceptance checks

Re-running an unchanged recipe against an unchanged result proposes zero additions. Missing years remain visible in the review. A recipe cannot change its destination based on a matching name. A changed rule requires a refreshed proposal. Exclude one otherwise eligible track and protect a favourite outside the date range. Verify that the proposal omits the excluded track and leaves the favourite in place.
