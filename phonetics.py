"""French text to IPA, and comparing what was said with what was expected."""

import itertools
import re
import threading
import unicodedata

from piper_tts.phonemize_espeak import EspeakPhonemizer  # espeak-ng, bundled for every OS

_espeak = EspeakPhonemizer()
_espeak_lock = threading.Lock()  # espeak keeps global state

# Different symbols for sounds we do not ask a learner to tell apart: either
# most French speakers merge them, or espeak and the recogniser simply write
# the same sound differently.
SAME = {
    "g": "ɡ",
    "r": "ʁ",
    "ʀ": "ʁ",
    "ɑ": "a",
    "œ̃": "ɛ̃",
    "œ": "ø",
    "ə": "ø",
    "ɥ": "y",
    "j": "i",
    "w": "u",
    "ɪ": "i",
    "ʊ": "u",
}

# Real differences, but ones that rarely stop you being understood.
CLOSE = [{"e", "ɛ"}, {"o", "ɔ"}, {"ɑ̃", "ɔ̃"}]

VOWELS = set("aeiouyøɛɔ")

# sound: (example, how to make it)
TIPS = {
    "a": ("a in “chat”", "Open your mouth wide and keep the sound short."),
    "e": ("é in “été”", "Smile a little and hold it steady. It must not glide into “ay”."),
    "ɛ": ("è in “mère”", "Like the “e” in English “bed”, with the mouth a bit more open than for é."),
    "i": ("i in “lit”", "Like “ee” in “see”, but shorter and with the lips spread."),
    "o": ("eau in “beau”", "Round your lips tightly and hold it steady. It must not glide into “oh-oo”."),
    "ɔ": ("o in “porte”", "Like a short “o” in “hot”, with rounded lips."),
    "u": ("ou in “vous”", "Like “oo” in “food”, with the lips pushed forward."),
    "y": ("u in “tu”", "Say “ee”, keep your tongue still, and round your lips as if to whistle."),
    "ø": ("eu in “deux”", "Say “ay”, keep your tongue still, and round your lips."),
    "œ": ("eu in “fleur”", "Say the “e” of “bed” and round your lips."),
    "ə": ("e in “le”", "A short, relaxed “uh” with rounded lips."),
    "ɑ̃": ("an in “sans”", "Say “ah” through your nose. Do not finish with an “n”."),
    "ɛ̃": ("in in “vin”", "Say the “a” of “cat” through your nose. Do not finish with an “n”."),
    "œ̃": ("un in “brun”", "Say “uh” through your nose. Do not finish with an “n”."),
    "ɔ̃": ("on in “bon”", "Round your lips and say “oh” through your nose. Do not finish with an “n”."),
    "ʁ": ("r in “Paris”", "Keep the tip of your tongue down and make a soft gargle at the back of the throat."),
    "ʒ": ("j in “je”", "Like the “s” in “measure”, with no “d” in front of it."),
    "ʃ": ("ch in “chat”", "Like “sh” in “shoe”, never “tch”."),
    "ɲ": ("gn in “montagne”", "Like the “ny” in “canyon”, as one sound."),
    "ɥ": ("u in “huit”", "Start from the French “u” of “tu” and slide quickly into the next vowel."),
    "j": ("ill in “fille”", "Like the “y” in “yes”."),
    "w": ("ou in “oui”", "Like the “w” in “we”."),
    "l": ("l in “elle”", "Keep the tip of your tongue behind your top teeth, even at the end of a word."),
    "p": ("p in “pain”", "Like an English “p” without the puff of air."),
    "t": ("t in “temps”", "Touch the back of your top teeth, without a puff of air."),
    "k": ("c in “café”", "Like an English “k” without the puff of air."),
    "b": ("b in “beau”", "Let your voice buzz before your lips open."),
    "d": ("d in “dame”", "Touch the back of your top teeth and let your voice buzz."),
    "ɡ": ("g in “gare”", "Like “g” in “go”, with your voice buzzing."),
    "f": ("f in “faim”", "Like an English “f”, with no buzz in the throat."),
    "v": ("v in “vin”", "Like an English “v”. You should feel a buzz in your throat."),
    "s": ("s in “sac”", "A clean hiss, with no buzz in the throat."),
    "z": ("s in “maison”", "Like “z” in “zoo”. You should feel a buzz in your throat."),
    "m": ("m in “main”", "Close your lips and hum."),
    "n": ("n in “nous”", "Touch the back of your top teeth and hum."),
}


def split_phones(ipa: str) -> list[str]:
    """'bɔ̃ʒuʁ' -> ['b', 'ɔ̃', 'ʒ', 'u', 'ʁ'], ignoring stress, length and spaces."""
    # espeak writes the gn of "gagner" as nj and the gn of "montagne" as ɲ.
    ipa = re.sub("n[ˈˌ]?j", "ɲ", ipa)
    phones: list[str] = []
    for char in unicodedata.normalize("NFD", ipa):
        if unicodedata.combining(char):
            if phones:
                phones[-1] += char
        elif char.isalpha() and unicodedata.category(char) != "Lm":
            phones.append(char)
    return phones


# Words said in different ways depending on their meaning, which espeak cannot
# know. Each rule lists respellings that espeak reads correctly, best one first.
# The recogniser tends to miss the s of "plus" even when it is said clearly, so
# the reading without it is always accepted too.
_NUMBER = "(?:un|deux|trois|quatre|cinq|six|sept|huit|neuf|dix|onze|douze|vingt|trente|cent)"
_CONSONANT = "[bcdfgjklmnpqrstvwxz]"
_LINKED_TO_CENT = (
    r"(?:(?!une?\b|unième|onz|et\b|ou\b|à\b|est\b|ont\b|en\b|avec\b|aussi\b|alors\b)[aeiouéèêâîôœ]"
    r"|yeux|homme|heure|habit|histoire|hôtel|hectare|herbe|hiver|huître)"
)
_RESPELL = [
    (rf"\b{_NUMBER} (?P<word>plus)(?= {_NUMBER}\b)", ["plusse", "plus"]),  # deux plus deux
    (r"(?<!\bnon )(?<!\bpas )\b(?P<word>plus)(?=\s*(?:[.,;:!?…]|$))", ["plusse", "plus"]),  # j'en veux plus
    (r"\b(?P<word>plus)(?= ou moins\b)", ["pluze", "plus"]),
    (r"\b(?P<word>plus)(?= (?:que\b|qu'|de\b|d'|des\b))", ["plus", "plusse"]),  # plus de pain
    (r"\b[ldmtsc]es (?P<word>fils)\b", ["fisse", "fils"]),  # sons, or threads
    # quat' livres: in everyday speech the end drops before a consonant
    (rf"\b(?P<word>vingt-quatre)(?= {_CONSONANT})", ["vingt-quatre", "vinte-katte"]),
    (rf"\b(?<!vingt-)(?P<word>quatre)(?= {_CONSONANT})", ["quatre", "quatte"]),
    (rf"\b(?P<word>notre)(?= {_CONSONANT})", ["notre", "notte"]),
    (rf"\b(?P<word>votre)(?= {_CONSONANT})", ["votre", "votte"]),
    (r"\b(?P<word>dos)\b", ["dô"]),  # espeak reads it like the computer word
    # bones: the s is silent in the plural
    (r"\b(?:[ldmtscnv][eo]s|leurs|aux|deux|trois|six|dix|petits|gros|vieux) (?P<word>os)\b", ["eaux"]),
    (r"(?:\btu |\bt')(?P<word>as)\b", ["a", "as"]),  # tu as un vélo: few people link it
    # cent ans, but cent un and dix pour cent
    (rf"(?<!\bpour )\b(?P<word>cent)(?= {_LINKED_TO_CENT})", ["cente"]),
    (r"\bpour (?P<word>cent)(?= (?:ans|années|euros)\b)", ["cente"]),
]
_NEGATIVE = re.compile(r"\b(?:ne\b|n')", re.IGNORECASE)  # "ne ... plus" never has the s


def spellings(text: str) -> list[str]:
    """Every accepted reading of the text, spelled for espeak. The first is the usual one."""
    choices = {}
    for pattern, options in _RESPELL:
        if "plus" in options and _NEGATIVE.search(text):
            continue
        for match in re.finditer(pattern, text, re.IGNORECASE):
            choices.setdefault(match.span("word"), options)
    readings = []
    for picks in itertools.islice(itertools.product(*choices.values()), 16):
        reading = text
        for (start, end), word in sorted(zip(choices, picks), reverse=True):
            reading = reading[:start] + word + reading[end:]
        readings.append(reading)
    return readings


def text_to_words(text: str, spelling: str | None = None) -> list[dict]:
    """Split text into words with their sounds: [{'text': 'un', 'phones': ['œ̃']}]."""
    with _espeak_lock:
        sentences = _espeak.phonemize("fr", spelling or text)
    ipa = " ".join("".join(sentence) for sentence in sentences)
    groups = [phones for phones in map(split_phones, ipa.split()) if phones]
    words = [w for w in text.split() if re.search(r"\w", w)]
    if len(words) != len(groups):  # espeak occasionally joins or splits words
        words = [""] * len(groups)
    return [{"text": w, "phones": p} for w, p in zip(words, groups)]


def _same(phone: str) -> str:
    return SAME.get(phone, phone)


def _status(expected: str, heard: str) -> str:
    a, b = _same(expected), _same(heard)
    if a == b:
        return "good"
    return "close" if {a, b} in CLOSE else "wrong"


def _is_vowel(phone: str) -> bool:
    return _same(phone)[0] in VOWELS


def _swap_cost(expected: str, heard: str) -> float:
    status = _status(expected, heard)
    if status == "wrong":
        # Pair vowels with vowels first, so that mistakes line up sensibly.
        if _is_vowel(expected) != _is_vowel(heard):
            return 1.6
        return 0.9 if _is_vowel(expected) else 1
    return {"good": 0, "close": 0.5}[status]


def _skip_cost(phone: str) -> float:
    return 0.1 if phone == "ə" else 1  # a silent e may be said or dropped


def align(expected: list[str], heard: list[str]) -> list[tuple[str | None, str | None]]:
    """Pair expected and heard sounds at the lowest total cost (edit distance)."""
    rows, cols = len(expected), len(heard)
    cost = [[0.0] * (cols + 1) for _ in range(rows + 1)]
    for i in range(1, rows + 1):
        cost[i][0] = cost[i - 1][0] + _skip_cost(expected[i - 1])
    for j in range(1, cols + 1):
        cost[0][j] = cost[0][j - 1] + _skip_cost(heard[j - 1])
    for i in range(1, rows + 1):
        for j in range(1, cols + 1):
            cost[i][j] = min(
                cost[i - 1][j - 1] + _swap_cost(expected[i - 1], heard[j - 1]),
                cost[i - 1][j] + _skip_cost(expected[i - 1]),
                cost[i][j - 1] + _skip_cost(heard[j - 1]),
            )
    pairs: list[tuple[str | None, str | None]] = []
    i, j = rows, cols
    while i or j:
        if i and j and cost[i][j] == cost[i - 1][j - 1] + _swap_cost(expected[i - 1], heard[j - 1]):
            i, j = i - 1, j - 1
            pairs.append((expected[i], heard[j]))
        elif i and cost[i][j] == cost[i - 1][j] + _skip_cost(expected[i - 1]):
            i -= 1
            pairs.append((expected[i], None))
        else:
            j -= 1
            pairs.append((None, heard[j]))
    return pairs[::-1]


def assess(text: str, heard_ipa: str) -> dict:
    """Compare an attempt with every accepted reading of the text and keep the best."""
    results = [compare(text_to_words(text, spelling), heard_ipa) for spelling in spellings(text)]
    return max(results, key=lambda result: result["score"])


# Sounds the recogniser marks wrongly more often than others: 7 to 17% of the time on
# 124 recordings of French volunteers, against 4% for all sounds together.
UNSURE = {"v", "z", "o", "y", "œ", "ɛ̃", "œ̃"}


def compare(words: list[dict], heard_ipa: str) -> dict:
    """Score an attempt, mark every expected sound, and explain the main mistakes."""
    expected = [phone for word in words for phone in word["phones"]]
    heard = split_phones(heard_ipa)

    marks, extras = [], []
    position = 0  # in the heard sounds
    for want, got in align(expected, heard):
        if got is not None:
            position += 1
        if want is None:
            # A sound heard twice in a row was only held longer.
            held = got in heard[max(0, position - 2) : position - 1] + heard[position : position + 1]
            if got != "ə" and not held:
                extras.append(got)
        elif got is None:
            marks.append({"phone": want, "heard": None, "status": "good" if want == "ə" else "missing"})
        else:
            marks.append({"phone": want, "heard": got, "status": _status(want, got)})

    for mark in marks:
        mark["unsure"] = mark["phone"] in UNSURE

    points = sum({"good": 1, "close": 0.5}.get(m["status"], 0) for m in marks)
    remaining = iter(marks)
    return {
        "score": round(100 * points / max(1, len(marks) + len(extras))),
        "heard": "".join(heard),
        "extras": extras,
        "words": [{"text": w["text"], "phones": [next(remaining) for _ in w["phones"]]} for w in words],
        "tips": _tips(marks),
    }


def _tips(marks: list[dict], limit: int = 1) -> list[dict]:
    """The sound to work on first: clear mistakes come before near misses."""
    tips: dict[str, dict] = {}
    for mark in sorted(marks, key=lambda m: m["status"] == "close"):
        phone = mark["phone"]
        if mark["status"] == "good" or phone in tips or phone not in TIPS:
            continue
        example, advice = TIPS[phone]
        tips[phone] = {k: mark[k] for k in ("phone", "heard", "unsure")} | {"example": example, "advice": advice}
    return list(tips.values())[:limit]
