"""
Classical music classifier.

One place for every rule. `classify(track, artist_genres)` returns
(is_classical, reasons) so the debug commands can show exactly why.

Decision order:
1. Artist genres (most reliable): if any credited artist has a classical
   genre, the track is classical.
2. If at least one credited artist has genres but none is classical, the
   track is NOT classical (e.g. "Electric Light Orchestra": art rock).
3. Only when Spotify has no genres for any credited artist, fall back to
   strict title / album / artist-name patterns (catalog numbers, keys,
   "Symphony No. 5", "I. Allegro", "... Symphony Orchestra").
"""

import re
from typing import Any, Dict, List, Optional, Tuple

# Genre labels that mean classical on their own (Spotify genres are lowercase).
CLASSICAL_GENRES = {
    "classical", "classical piano", "contemporary classical", "baroque",
    "early music", "chamber music", "opera", "concerto", "romantic era",
    "classical era", "impressionism", "choral", "art song", "lieder",
    "renaissance", "medieval", "requiem", "oratorio", "string quartet",
    "symphony",
}

# Genres containing "classical" that are NOT classical music.
NOT_CLASSICAL_GENRES = {"classical crossover"}

# A genre mentioning these is never treated as classical
# (e.g. "neoclassical metal", "classical rock").
NON_CLASSICAL_WORDS = re.compile(
    r"\b(metal|rock|punk|pop|hip hop|rap|trap|edm|electronic|electronica|house|techno|trance|dubstep)\b")

CLASSICAL_WORD = re.compile(r"\bclassical\b")  # not "neoclassical"

# --- Fallback patterns (used only when no genre information exists) -------
CATALOG_NUMBER = re.compile(
    r"\b(?:(?:bwv|hwv|rv|kv|k\.|woo|op\.|opus|d\.)\s?\d+[a-z]?\b|hob\.\s?[ivx]+\b)",
    re.IGNORECASE)

KEY_SIGNATURE = re.compile(
    r"\bin [a-g](?:[- ]?(?:flat|sharp|♭|♯))?[- ](?:major|minor|dur|moll)\b",
    re.IGNORECASE)

NUMBERED_FORM = re.compile(
    r"\b(?:symphon(?:y|ie)|concerto|sonata|sonatina|quartet|quintet|trio|"
    r"nocturne|[eé]tude|prelude|pr[eé]lude|fugue|mazurka|polonaise|waltz|valse|"
    r"ballade|impromptu|partita|suite|cantata|serenade|divertimento|overture|"
    r"scherzo|variations?|rhapsody|requiem|mass)\b[^,;()]*?\bno\.?\s?\d+",
    re.IGNORECASE)

MOVEMENT = re.compile(
    r"(?:^|:\s*)[ivx]+\.\s+(?:allegr(?:o|etto)|adagi(?:o|etto)|andante|andantino|"
    r"largo|larghetto|presto|vivace|moderato|lento|grave|scherzo|menuetto|"
    r"minuet|rondo|finale|aria|recitativo|chorale?)\b",
    re.IGNORECASE)

ENSEMBLE_NAME = re.compile(
    r"\b(?:symphony orchestra|philharmonic|philharmoniker|philharmonia|"
    r"chamber orchestra|string quartet|staatskapelle|gewandhaus|concertgebouw|"
    r"baroque orchestra|kammerorchester|sinfonieorchester|consort)\b",
    re.IGNORECASE)

# Composers as Spotify credits them; classical recordings credit the composer.
COMPOSERS = {
    "johann sebastian bach", "wolfgang amadeus mozart", "ludwig van beethoven",
    "frédéric chopin", "franz schubert", "johannes brahms", "pyotr ilyich tchaikovsky",
    "antonio vivaldi", "george frideric handel", "joseph haydn", "felix mendelssohn",
    "robert schumann", "clara schumann", "franz liszt", "claude debussy", "maurice ravel",
    "erik satie", "johann pachelbel", "giuseppe verdi", "giacomo puccini",
    "richard wagner", "gustav mahler", "antonín dvořák", "edvard grieg",
    "sergei rachmaninoff", "sergei prokofiev", "dmitri shostakovich", "igor stravinsky",
    "camille saint-saëns", "gabriel fauré", "georges bizet", "niccolò paganini",
    "gioachino rossini", "henry purcell", "claudio monteverdi", "domenico scarlatti",
    "georg philipp telemann", "jean-philippe rameau", "arcangelo corelli",
    "tomaso albinoni", "christoph willibald gluck", "carl maria von weber",
    "hector berlioz", "anton bruckner", "richard strauss", "johann strauss ii",
    "jean sibelius", "edward elgar", "gustav holst", "ralph vaughan williams",
    "samuel barber", "aaron copland", "leonard bernstein", "george gershwin",
    "modest mussorgsky", "nikolai rimsky-korsakov", "alexander borodin",
    "bedřich smetana", "leoš janáček", "béla bartók", "sergei prokofiev",
    "philip glass", "steve reich", "arvo pärt", "john cage", "olivier messiaen",
    "francis poulenc", "isaac albéniz", "manuel de falla", "joaquín rodrigo",
    "heitor villa-lobos", "jules massenet", "léo delibes", "jacques offenbach",
    "gaetano donizetti", "vincenzo bellini", "pietro mascagni", "ruggero leoncavallo",
    "alessandro marcello", "giovanni battista pergolesi", "carl orff",
}

NON_CLASSICAL_ENSEMBLES = re.compile(
    r"\b(?:electric light orchestra|jazz orchestra|big band|swing orchestra|"
    r"rock orchestra)\b", re.IGNORECASE)


def classical_genres(genres: List[str]) -> List[str]:
    """The genres from the list that indicate classical music"""
    matches = []
    for genre in genres or []:
        g = genre.lower().strip()
        if g in NOT_CLASSICAL_GENRES or NON_CLASSICAL_WORDS.search(g):
            continue
        if g in CLASSICAL_GENRES or CLASSICAL_WORD.search(g):
            matches.append(genre)
    return matches


def _pattern_reasons(label: str, text: str) -> List[str]:
    reasons = []
    for name, pattern in (("catalog number", CATALOG_NUMBER),
                          ("key signature", KEY_SIGNATURE),
                          ("numbered classical form", NUMBERED_FORM),
                          ("movement marking", MOVEMENT)):
        match = pattern.search(text or "")
        if match:
            reasons.append(f"{label} has {name} '{match.group(0).strip()}'")
    return reasons


def classify(track: Dict[str, Any],
             artist_genres: Dict[str, Optional[List[str]]]) -> Tuple[bool, List[str]]:
    """Decide whether a track is classical.

    artist_genres maps artist ID -> list of genres (None or missing = unknown).
    Returns (is_classical, reasons).
    """
    artists = track.get("artists") or []

    # 1 + 2: artist genres
    any_genres_known = False
    reasons = []
    for artist in artists:
        genres = artist_genres.get(artist.get("id")) or []
        if genres:
            any_genres_known = True
        matches = classical_genres(genres)
        if matches:
            reasons.append(f"Artist '{artist.get('name')}' has classical genre(s): {', '.join(matches)}")
    if reasons:
        return True, reasons
    if any_genres_known:
        return False, []

    # 3: no genre info at all -> strict text patterns
    reasons += _pattern_reasons("Track name", track.get("name", ""))
    reasons += _pattern_reasons("Album name", (track.get("album") or {}).get("name", ""))
    for artist in artists:
        name = artist.get("name", "")
        if name.lower() in COMPOSERS:
            reasons.append(f"Artist '{name}' is a classical composer")
        if ENSEMBLE_NAME.search(name) and not NON_CLASSICAL_ENSEMBLES.search(name):
            reasons.append(f"Artist '{name}' is a classical ensemble")

    return bool(reasons), reasons
