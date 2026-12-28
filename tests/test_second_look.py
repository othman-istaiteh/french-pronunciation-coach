"""Where the second look searches, without the models."""

import itertools

import numpy as np

from models import SOUNDS, after_plu, how_well_they_fit, sound_numbers


def places(text):
    sounds = [(symbol, 10 * n) for n, symbol in enumerate(text)]
    return after_plu(sounds)


def test_an_s_can_come_between_plu_and_the_next_sound():
    assert places("ply|də") == [(3, slice(20, 40))]


def test_nothing_to_look_for_when_an_s_or_z_was_heard():
    assert places("plysə") == places("plyzɑ") == []


def test_the_end_of_the_recording_is_left_alone():
    assert places("vøply") == []


def test_other_words_are_left_alone():
    assert places("pla|də") == places("tyva") == []


def test_how_well_a_line_of_sounds_fits_counts_every_way_to_spread_it():
    likely = np.random.default_rng(0).random((5, 4))
    lines = [[1], [1, 2], [2, 2], [3, 1, 2], []]

    def one_by_one(line):
        total = 0
        for path in itertools.product(range(4), repeat=5):
            if [sound for sound, _ in itertools.groupby(path) if sound] == line:
                total += np.prod(likely[range(5), path])
        return np.log(total)

    assert np.allclose(how_well_they_fit(likely, lines), [one_by_one(line) for line in lines])


def test_sound_numbers():
    assert [SOUNDS[n] for n in sound_numbers(["œ̃", "p", "ə", "ɲ", "θ"])] == ["ɛ̃", "p", "ø", "n", "j"]
