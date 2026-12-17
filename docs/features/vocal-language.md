# Vocal-language filtering

[Roadmap](../roadmap.md) · [API evidence](../spotify-api.md#where-evidence-runs-out) · [Recipes](smart-playlists.md) · [Rotation](playlist-rotation.md)

**Agreed scope.** Language describes the vocals sung or spoken in the specific recording. For example, a listener could request one playlist of 1980–1989 releases from Liked Songs with English vocals only. A German version by the same artist can have a different result. The classical music setting is independent.

**Proposed delivery, subject to feasibility.** At [M1.5](../roadmap.md#m15-feasibility-review), check permitted sources and measure coverage and false matches across versions. M2 defines the shared selection rules. M10 offers the filter if feasible, including manual confirmation when automatic evidence falls short. M12 recipes save supported language choices and the instrumental setting. M13 applies them to incoming replacements. Automatic detection stays disabled until validated.

## Selection and review

1. Start with **Any language**. This preserves the original selection, including instrumentals, and requires no language lookup. Apply the date filter before assessing vocals.
2. With a restriction, require a complete, nonempty set of vocal languages entirely within the selected languages. **English only** requires English throughout. Evidence that some English is present is insufficient.
3. Allow multiple selections. English plus Spanish accepts English alone, Spanish alone or both together. A German verse excludes the recording.
4. List confirmed instrumentals separately. Exclude them from restricted results unless the user explicitly includes them. Missing vocal data cannot establish that a song is instrumental.
5. Keep missing, partial and conflicting evidence under **Needs review**, outside strict matches. Allow the user to confirm this version's languages for the current preview only. Never infer language solely from titles, artist nationality, listening market or another edition.
6. Show match counts, excluded languages, instrumentals and unresolved entries, with a reason for each decision. A shortfall never relaxes the criteria. A filter change or correction refreshes the proposal and invalidates prior approval. Filtering leaves both Liked Songs and existing playlists untouched.

## Example preview for English only

| Recording released in 1980–1989 | Result |
| --- | --- |
| English vocals with a Spanish title | Include |
| German version of the same song | Exclude |
| Spanish vocals with an English title | Exclude |
| English verses and a Spanish chorus | Exclude |
| Instrumental | Exclude by default |
| Missing language or incomplete evidence | Hold for review |

Include both translated versions in the same fixture. Select English and Spanish to admit the bilingual song, then reset to **Any language** and verify that the original date-filtered selection returns.
