import json
import unicodedata
from pathlib import Path

import pytest

from phonetics import align, assess, compare, spellings, split_phones, text_to_words

STATIC = Path(__file__).parent.parent / "static"


def check(text, heard):
    return compare(text_to_words(text), heard)


def test_split_phones_keeps_nasals_together():
    assert split_phones("bɔ̃ˈʒuː ʁ") == ["b", "ɔ̃", "ʒ", "u", "ʁ"]


def test_text_to_words():
    assert text_to_words("Un café, s'il vous plaît !") == [
        {"text": "Un", "phones": ["œ̃"]},
        {"text": "café,", "phones": ["k", "a", "f", "e"]},
        {"text": "s'il", "phones": ["s", "i", "l"]},
        {"text": "vous", "phones": ["v", "u"]},
        {"text": "plaît", "phones": ["p", "l", "ɛ"]},
    ]


@pytest.mark.parametrize("text", ["bonjour", "Les amis sont arrivés", "huit grenouilles"])
def test_perfect_attempt(text):
    heard = " ".join("".join(w["phones"]) for w in text_to_words(text))
    result = check(text, heard)
    assert result["score"] == 100 and result["tips"] == []


def test_wrong_vowel_is_marked_and_explained():
    result = check("tu", "tu")  # said "tout"
    assert result["score"] == 50
    assert result["words"][0]["phones"][1] == {"phone": "y", "heard": "u", "status": "wrong", "unsure": True}
    assert "whistle" in result["tips"][0]["advice"]


def test_denasalised_vowel():
    phones = check("bon", "bɔn")["words"][0]["phones"]
    assert [p["status"] for p in phones] == ["good", "wrong"]


def test_missing_and_extra_sounds():
    assert check("bonjour", "bɔ̃ʒu")["words"][0]["phones"][-1]["status"] == "missing"
    assert check("bonjour", "bɔ̃ʒuʁa")["score"] < 100


def test_extra_sounds_are_reported_but_held_ones_are_free():
    assert check("bonjour", "bɔ̃nʒuʁ")["extras"] == ["n"]
    held = check("café", "kaafe")
    assert held["extras"] == [] and held["score"] == 100


def test_close_sound_costs_half():
    assert check("été", "ete")["score"] == 100
    assert check("été", "etɛ")["score"] == 83


def test_silent_e_is_optional():
    assert check("petit", "pti")["score"] == 100


def test_mistakes_line_up():
    assert align(list("lyn"), list("lun")) == [("l", "l"), ("y", "u"), ("n", "n")]
    # "un" said as "une", without the liaison before it
    assert align(["z", "œ̃"], ["y", "n"]) == [("z", None), ("œ̃", "y"), (None, "n")]


@pytest.mark.parametrize(
    "text, right, wrong",
    [
        ("Deux plus deux", ["dø plys dø", "dø ply dø"], ["dø pli dø"]),
        ("J'en veux plus !", ["ʒɑ̃ vø plys", "ʒɑ̃ vø ply"], []),
        ("De plus en plus", ["də plyz ɑ̃ plys", "də plyz ɑ̃ ply"], []),
        ("Plus ou moins", ["plyz u mwɛ̃", "ply u mwɛ̃"], []),
        ("Il y a plus de pain", ["il i a plys də pɛ̃", "il i a ply də pɛ̃"], []),
        ("Je n'en veux plus", ["ʒə nɑ̃ vø ply"], ["ʒə nɑ̃ vø plys"]),
        ("Moi non plus", ["mwa nɔ̃ ply"], ["mwa nɔ̃ plys"]),
        ("Elle est plus grande", ["ɛl ɛ ply ɡʁɑ̃d"], ["ɛl ɛ plys ɡʁɑ̃d"]),
        ("Les fils", ["le fis", "le fil"], []),
        ("quatre livres", ["katʁ livʁ", "kat livʁ"], ["ka livʁ"]),
        ("vingt-quatre livres", ["vɛ̃tkatʁ livʁ", "vɛ̃tkat livʁ"], ["vɛ̃kat livʁ"]),
        ("cent ans", ["sɑ̃t ɑ̃"], ["sɑ̃ ɑ̃"]),
    ],
)
def test_words_with_several_pronunciations(text, right, wrong):
    assert all(assess(text, ipa)["score"] == 100 for ipa in right)
    assert all(assess(text, ipa)["score"] < 100 for ipa in wrong)


def test_the_voice_uses_the_usual_reading():
    assert spellings("Deux plus deux")[0] == "Deux plusse deux"
    assert spellings("Bonjour") == ["Bonjour"]


@pytest.mark.parametrize(
    "text, sounds",
    [
        ("J'ai mal au dos", "ʒe mal o do"),
        ("les os", "lez o"),
        ("un os", "œ̃n ɔs"),
        ("cent ans", "sɑ̃t ɑ̃"),
        ("cent hommes", "sɑ̃t ɔm"),
        ("cent un", "sɑ̃ œ̃"),
        ("cent yeux", "sɑ̃t jø"),
        ("pour cent euros", "puʁ sɑ̃t øʁo"),
        ("Dix pour cent ont répondu", "di puʁ sɑ̃ ɔ̃ ʁepɔ̃dy"),
        ("J'en ai cent aussi", "ʒɑ̃n e sɑ̃ osi"),
        ("deux os", "døz o"),
        ("Tu as un vélo", "ty a œ̃ velo"),
        ("T'as un vélo", "ta œ̃ velo"),
    ],
)
def test_words_that_espeak_reads_wrongly(text, sounds):
    words = text_to_words(text, spellings(text)[0])
    assert " ".join("".join(word["phones"]) for word in words) == unicodedata.normalize("NFD", sounds)


def test_unrelated_speech_scores_low():
    assert check("bonjour", "meʁsi")["score"] < 30


def test_sounds_the_recogniser_often_gets_wrong_are_flagged():
    phones = compare(text_to_words("tu"), "ty")["words"][0]["phones"]
    assert [p["unsure"] for p in phones] == [False, True]


@pytest.mark.parametrize(
    "text, heard", [("Il a gagné", "ilaɡaɲe"), ("Il a gagné", "ilaɡanje"), ("La montagne", "lamɔ̃tanj")]
)
def test_both_ways_of_writing_gn_are_the_same_sound(text, heard):
    assert check(text, heard)["score"] == 100


LESSONS = json.loads((STATIC / "lessons.json").read_text(encoding="utf-8"))


def test_every_lesson_sound_is_in_its_phrases():
    for lesson in LESSONS:
        phones = {p for phrase in lesson["say"] for word in text_to_words(phrase) for p in word["phones"]}
        assert set(lesson.get("sounds", {})) <= phones, lesson["title"]


def test_every_real_word_has_two_recordings():
    """The files are named the way realVoice() in tutorial.js looks for them."""
    wanted = set()
    for word in {word for lesson in LESSONS for pair in lesson.get("real", []) for word in pair}:
        letters = unicodedata.normalize("NFD", word.lower().replace("œ", "oe"))
        name = "".join(letter for letter in letters if not unicodedata.combining(letter))
        wanted |= {f"{name}-1.mp3", f"{name}-2.mp3"}
    assert wanted == {file.name for file in (STATIC / "voices").glob("*.mp3")}
