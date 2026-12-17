# Duplicate detection

[Project plan](../README.md) · [Library and protection](library-management.md) · [Pending Changes](change-management.md)

**Agreed first rule.** When the same recording appears on a single and an album, recommend keeping the one the user added first. Either release can win. The user reviews the later entry before any removal.

## Delivery checkpoints

**M8A is read-only.** Return matches, supporting evidence, addition dates and unresolved candidates. Recommend the earliest addition where the evidence supports it. Leave ties, missing dates and conflicting editions undecided. [M11 comparison](playlist-comparison.md) reuses the recording evidence without selecting removals.

Use a simulated Spotify client that records calls and fails on any write attempt. For confirmed pairs, unresolved candidates and repeated occurrences, assert that M8A never invokes a Spotify write method.

**M8B** handles [reviewed removal](#reviewed-removal) separately.

## Decide within the chosen collection

| Where the user is cleaning | Date used to choose the keeper | Possible change |
| --- | --- | --- |
| Liked Songs | When each edition was saved to Liked Songs | Unsave the later edition only after explicit library approval. |
| A selected playlist | When each occurrence entered that playlist | Remove the later occurrence only from this playlist. |

Use the [addition timestamps](../data-model.md#distinguish-the-three-dates). The release year, album preference and current playlist order have no bearing on which entry the user added first.

## Proposed matching standard

1. Limit the first cross-release rule to one single and one album. Preserve the source URIs, edition names and dates.
2. Look for the same nonempty ISRC, compatible artist credits, duration and version information. ISRC identifies a recording. The [IFPI guidance](https://isrc.ifpi.org/why-use-isrc/when-to-assign) explains when changed recordings need separate identifiers.
3. Conflicting versions, missing evidence or matching titles alone are insufficient. Display uncertain pairs separately with no preselected removal. An exact repeated URI is a separate occurrence problem.
4. For a supported pair, recommend keeping the earliest addition. If timestamps tie or either is missing, let the user choose. If the earlier entry appears unplayable, explain the conflict and offer to review both.
5. Apply [manual protections](library-management.md#protecting-manual-curation). Allow **Keep first**, **Keep other**, **Keep both** or **Decide later**. Revalidate the chosen entries before an approved removal.

Alternative recordings, radio edits, live performances, covers, remasters, acoustic versions, explicit/clean variants and compilations remain outside this first rule. Do not silently normalize away version labels.

## Reviewed removal

At M8B, send each individually approved removal through [Pending Changes](change-management.md). Recheck protections, identity, permissions and playlist version. A stale version requires fresh review. If the operation cannot target just the chosen occurrence of a repeated URI, block it and leave the playlist intact. Unsaving from Liked Songs needs separate confirmation.

Approve a removal under account A, then switch to account B before execution. Verify the switch invalidates the approval and blocks execution without invoking any Spotify write method. Switching back to A must require a fresh review and approval. Repeat for both a playlist and Liked Songs.

Test decline, protected entries, repeated occurrences and stale versions. Read back the result and verify that the other occurrences remain in order and other collections stay unchanged.

## Worked example

Both editions below have matching recording evidence. The two destinations legitimately produce different answers.

| Edition | Saved to Liked Songs | Added to “Evening drive” |
| --- | --- | --- |
| Single | 3 March 2022 | 4 July 2025 |
| Album | 20 June 2023 | 2 January 2024 |

In Liked Songs, keep the single. In “Evening drive”, keep the album. Acting on either suggestion leaves the other collection untouched.

## Acceptance checks

Reverse the dates and the default keeper must reverse. Remove a date and no edition is preselected for removal. A live version with the same title stays separate. Declining a suggestion leaves both editions intact. A group of more than two ambiguous editions goes to manual review.
