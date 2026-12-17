# Classification and genre evidence

[Project plan](../README.md) · [Smart playlists](smart-playlists.md) · [Group Mix](group-mix.md)

**Agreed direction.** Preserve the existing classical music rules and explanations. Handle incomplete metadata explicitly before relying on classification for other genres. Review the [policy constraints](../privacy-and-storage.md#decisions-requiring-verification) for each intended use.

## Classical music

1. Consider the credited artists' available genre labels. A qualifying classical label can come from any credited artist.
2. When genre labels are present and none qualifies, preserve the current non-classical result. A partially resolved lineup can still make this provisional.
3. When no genres are available, use the existing conservative catalog-number, key, movement, composer and ensemble rules. Explain the signal used.

An absent response field, a confirmed empty list and a temporarily blocked lookup have different meanings. Track them separately during review. A missing genre must not silently become evidence of a match.

## Vocal language

The proposed [vocal-language filter](vocal-language.md) evaluates the vocals of each recording independently of classical and genre rules. A title can inform classical classification but cannot establish vocal language on its own. See the [English-only preview](vocal-language.md#example-preview-for-english-only) for translated versions, bilingual tracks, instrumentals and incomplete evidence.

## Proposed review experience

Show the source of each classification, for example **Artist genre**, **Title rule**, **User choice** or **Unknown**. A user can choose to include or exclude a song for a specific recipe. Review retention before remembering overrides across runs.

Apply cheap date and eligibility filters before requesting artist information. Deduplicate lookups within the task and honor quota stops. If better evidence changes a later classification, suggest a correction. Preserve existing playlist contents until approval.

## Acceptance examples

- “Mambo No. 5” alone does not count as a numbered classical work.
- “Cello Suite No. 1, BWV 1007” can be explained by its catalog number when artist genres are unavailable.
- A pop cover credited to a string quartet is reviewed when new genre evidence changes an earlier fallback.
- An unknown genre remains visible as a coverage gap in a strict Group Mix request.
