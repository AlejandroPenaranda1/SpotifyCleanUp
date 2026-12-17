# Playlist comparison

[Roadmap](../roadmap.md) · [Recording identity](duplicate-detection.md) · [Library](library-management.md) · [Playlist entries](../data-model.md#identity-rules)

**Agreed for M11.** Open **Curate**, choose two accessible playlists by ID and compare them read-only. Show shared recordings, tracks unique to each side, alternate editions, uncertain matches and an explained overlap percentage. Comparison grants no permission to merge, add or remove tracks.

## Proposed first version

Show each playlist's name, owner, ID and entry count. Preserve every occurrence and position for inspection.

1. Read both playlists completely and check their versions again. If a read fails or a version changes, mark the comparison incomplete, withhold unique counts and the percentage, and offer to refresh.
2. Match exact Spotify track IDs first. For different IDs, reuse M8A evidence for supported single and album pairs. Display both editions and the evidence linking them. A matching title alone cannot establish identity.
3. Group confirmed recordings into shared, unique to A and unique to B. Keep ambiguous candidates, local files, missing items and unsupported items visible outside the confirmed totals. Do not count an unresolved pair as two unique tracks.
4. Report comparable recording counts and excluded entry counts on each side. Label results with exclusions **Partial** and explain that they cover only the comparable sets.

## Proposed overlap calculation

Divide the number of distinct shared recordings by the number of distinct recordings in the union of the two comparable sets and multiply by 100. Count each shared recording once in the union. Show the numerator and denominator alongside the percentage. An empty union displays **No comparable recordings**.

| Example | Expected result |
| --- | --- |
| Each playlist has three distinct recordings and two are shared. | Two shared, one unique to each side, four in the union and 50% overlap. |
| A repeats a shared recording three times. | All positions remain visible and the percentage stays the same. |
| The playlists have verified single and album editions of one recording. | One shared recording with two editions. |
| Two tracks have the same title and conflicting evidence. | No automatic match. Show unresolved candidates and disclose exclusions. |
| A playlist changes during loading. | Withhold the percentage and unique counts until a complete refresh. |
| Both playlists are empty. | No comparable recordings. |
