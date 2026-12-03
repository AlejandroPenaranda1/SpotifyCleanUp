"""Unit tests for classifier.py. Run with: python -m unittest discover tests"""

import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from classifier import classify, classical_genres  # noqa: E402


def track(name, artists, album="Some Album"):
    """Build a minimal track dict; artists is a list of (id, name)"""
    return {
        "name": name,
        "album": {"name": album},
        "artists": [{"id": artist_id, "name": artist_name} for artist_id, artist_name in artists],
    }


# Genres as Spotify returned them in Dec 2026
GENRES = {
    "bach": ["baroque", "classical", "concerto", "classical piano", "early music", "chamber music"],
    "chopin": ["classical piano", "classical"],
    "lso": ["classical", "orchestral", "ballet", "opera"],
    "einaudi": ["neoclassical", "classical", "contemporary classical"],
    "bocelli": ["classical crossover", "opera"],
    "elo": ["art rock", "soft rock"],
    "yngwie": ["neoclassical", "power metal", "heavy metal", "glam metal"],
    "zimmer": ["soundtrack", "score"],
    "vsq": ["orchestral"],
    "2cellos": ["classical crossover"],
    "csny": ["folk rock", "classic rock"],
    "pop": ["pop"],
}


class GenreRulesTest(unittest.TestCase):
    def test_classical_genres(self):
        self.assertEqual(classical_genres(["classical", "pop"]), ["classical"])
        self.assertEqual(classical_genres(["baroque"]), ["baroque"])

    def test_not_classical_genres(self):
        self.assertEqual(classical_genres(["classic rock"]), [])
        self.assertEqual(classical_genres(["neoclassical"]), [])
        self.assertEqual(classical_genres(["neoclassical metal"]), [])
        self.assertEqual(classical_genres(["classical crossover"]), [])
        self.assertEqual(classical_genres(["orchestral"]), [])
        self.assertEqual(classical_genres(["electronic classical"]), [])
        self.assertEqual(classical_genres(None), [])


class ClassifyWithGenresTest(unittest.TestCase):
    def assertClassical(self, t, expected=True):
        is_classical, reasons = classify(t, GENRES)
        self.assertEqual(is_classical, expected, reasons)
        if expected:
            self.assertTrue(reasons)
        return reasons

    def test_composer_genre(self):
        reasons = self.assertClassical(track("Cello Suite No. 1 in G Major, BWV 1007: I. Prélude", [("bach", "Johann Sebastian Bach")]))
        self.assertIn("Johann Sebastian Bach", reasons[0])

    def test_performer_genre(self):
        self.assertClassical(track("The Nutcracker", [("lso", "London Symphony Orchestra")]))

    def test_contemporary_classical(self):
        self.assertClassical(track("Nuvole Bianche", [("einaudi", "Ludovico Einaudi")]))

    def test_opera_singer(self):
        self.assertClassical(track("Time to Say Goodbye", [("bocelli", "Andrea Bocelli")]))

    def test_any_artist_classical(self):
        self.assertClassical(track("Duet", [("pop", "Pop Star"), ("chopin", "Frédéric Chopin")]))

    def test_rock_orchestra(self):
        self.assertClassical(track("Mr. Blue Sky", [("elo", "Electric Light Orchestra")]), False)

    def test_neoclassical_metal(self):
        self.assertClassical(track("Far Beyond the Sun", [("yngwie", "Yngwie Malmsteen")]), False)

    def test_film_score(self):
        self.assertClassical(track("Time", [("zimmer", "Hans Zimmer")]), False)

    def test_pop_covers_quartet(self):
        # Has genres, so the "String Quartet" name rule is not used
        self.assertClassical(track("Sweet Child O' Mine", [("vsq", "Vitamin String Quartet")]), False)

    def test_crossover(self):
        self.assertClassical(track("Thunderstruck", [("2cellos", "2CELLOS")]), False)

    def test_known_genres_override_title(self):
        self.assertClassical(track("Suite: Judy Blue Eyes", [("csny", "Crosby, Stills, Nash & Young")]), False)


class ClassifyWithoutGenresTest(unittest.TestCase):
    """No genre info -> strict title / album / artist-name patterns"""

    def check(self, name, expected, artist="Unknown Artist", album="Some Album"):
        is_classical, reasons = classify(track(name, [("x", artist)], album), {})
        self.assertEqual(is_classical, expected, f"{name!r}: {reasons}")

    def test_classical_titles(self):
        self.check("Nocturne in E-Flat Major, Op. 9 No. 2", True)
        self.check("Piano Sonata No. 14 in C-Sharp Minor", True)
        self.check("Symphony No. 5 in C Minor: I. Allegro con brio", True)
        self.check("Eine kleine Nachtmusik, K. 525", True)
        self.check("Goldberg Variations, BWV 988: Aria", True)
        self.check("I. Adagio", True)
        self.check("Waltz No. 2", True)
        self.check("Anything", True, album="Piano Concerto No. 2")

    def test_composer_credit(self):
        self.check("Gymnopédie No. 1. Lent et douloureux", True, artist="Erik Satie")
        self.check("Canon in D", True, artist="Johann Pachelbel")

    def test_classical_ensemble_name(self):
        self.check("Boléro", True, artist="Berlin Philharmonic")
        self.check("Hungarian Dance", True, artist="Vienna Chamber Orchestra")

    def test_old_false_positives(self):
        self.check("Mambo No. 5 (A Little Bit of...)", False)
        self.check("Symphony (feat. Zara Larsson)", False)
        self.check("Opus", False)
        self.check("Suite: Judy Blue Eyes", False)
        self.check("Movement", False)
        self.check("Prelude", False)
        self.check("Variations", False)
        self.check("Waltz", False)
        self.check("7 rings", False, artist="Ariana Grande")
        self.check("Sweet Dreams", False, album="Ms. Jackson")
        self.check("Woo Vibes", False)
        self.check("Hip Hop. 2", False)
        self.check("Mr. Blue Sky", False, artist="Electric Light Orchestra")


if __name__ == "__main__":
    unittest.main()
