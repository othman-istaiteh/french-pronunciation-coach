"""Where the second look searches, without the models."""

from models import after_plu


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
