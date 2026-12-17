# User experience

[Project plan](README.md) · [Pending Changes](features/change-management.md) · [Product scope](vision.md)

**Agreed direction.** Start with a modern, essential interface. The primary task is to select music, understand a recommendation and decide what to change. Pending Changes should always be easy to find.

## First screens

M6 introduces the local website with connection, library navigation and keyboard access to Pending Changes. The remaining personal workflows arrive through the [M10 release](roadmap.md#m10-release-checks).

**Proposed navigation by M10**

```text
Library     Cleanup     Organize     Pending Changes (3)     Settings
```

Open on the library after login. Show the connected account, a playlist picker and Liked Songs. When the user selects a playlist, place its owner, visibility and track count next to the title. Keep one primary action per screen. Show detailed rules and explanations on demand.

| Screen | User's question | Essential interaction |
| --- | --- | --- |
| Connect | Which Spotify account am I using? | Connect, confirm the account, review permissions or disconnect. |
| Library | Which collection am I working on? | Search, sort, choose an exact playlist or open Liked Songs. Show read-only targets clearly. |
| Cleanup | Which entries need attention? | Review duplicate pairs, missing slots and possible replacements. Show evidence alongside each choice. |
| Organize | What should go into this playlist? | Choose a release year or decade and a classical music setting. Preview the resulting songs. |
| Pending Changes | What will be different? | Review by destination, accept or decline, check counts, apply selected operations or cancel. |
| Result | What actually happened? | Separate verified changes, failures and uncertain steps. Offer recovery where supported. |

If the [language option](features/vocal-language.md) is feasible at M10, start at **Any language**. Allow several languages and a separate instrumental choice. Show counts and reasons for matches, excluded languages, instrumentals and **Needs review**. Changing the criteria invalidates approval.

## Example interaction

This M13 rotation example uses fictional titles. The user selected “80s on repeat” and requested a rotation.

```text
80s on repeat                     Private · 40 songs
Suggested swaps                   1 of 2 accepted

Taking a break                    Coming in
Neon Street                       Harbour Lights
Added May 2020                    Liked yesterday · 1986
[Accepted]  [Keep this time]      [Try another]

Last Train                        City Radio
Added July 2021                   Liked last week · 1983
[Accept]    [Keep this time]      [Pin current song]

39 stay · 1 swap · 40 after review
[Cancel]                          [Review 1 swap]
```

Accepting a row edits the draft. The final **Apply selected changes** action appears in Pending Changes. Cancelling leaves Spotify untouched. A user who selects **Keep this time** is declining one suggestion. Pinning protects a song from future suggestions within the supported scope.

## Complete navigation as features arrive

| Area | Destinations |
| --- | --- |
| Overview | Recent operations and tasks that need attention |
| Library | Liked Songs, playlists, artists, and albums |
| Cleanup | Duplicates, unavailable songs and replacements |
| Organize | Years, decades, classical music and supported filters |
| Curate | [Playlist comparison](features/playlist-comparison.md), [reusable recipes](features/smart-playlists.md), [rotation](features/playlist-rotation.md) and eligible refresh settings |
| Group Mix | Groups, invitations, contributions and shared playlists |
| Review | Pending Changes, activity history and supported backups |
| Settings | Account, preferences, automation, privacy and data |

**Agreed navigation.** Keep unreleased features hidden. Introduce **Curate** at M11 with read-only playlist comparison. Add reusable recipes at M12 with user-selected exclusions and protected favourites, then on-demand rotation at M13. Show Group Mix only when participant access and the feature are ready.

## Visual and interaction standards

- Use generous spacing, readable typography, restrained colour and a consistent primary action. Support light and dark appearances. Use album artwork only where permitted, with attribution and Spotify links.
- Start with a desktop layout. At phone widths, stack the current and proposed tracks within one decision. Keep the playlist identity and apply count visible.
- Provide keyboard access, visible focus, meaningful labels, text status in addition to colour and explicit feedback after changes.
- Distinguish current Spotify data from the draft and from verified results. Never imply success while Spotify's reply is uncertain.
- Give empty states a specific reason. Distinguish “No matches”, “Permission required”, “Incomplete scan”, “Playlist changed” and “Waiting for Spotify”. Preserve decisions only when they remain valid.
