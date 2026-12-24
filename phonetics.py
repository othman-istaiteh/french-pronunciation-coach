"""French text to IPA, and comparing what was said with what was expected."""

import itertools
import re
import threading
import unicodedata
from collections import Counter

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

VOWELS = set("aeiouyøɛɔɑ")
GLIDES = [{"i", "j"}, {"u", "w"}, {"y", "ɥ"}]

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
    "œ̃": ("un in “brun”", "Say it like the “in” of “vin”: the “a” of “cat” through your nose, with no “n”."),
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
    "z": ("z in “zéro”", "Like “z” in “zoo”. You should feel a buzz in your throat."),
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
_VOWEL = "[aeiouyàéèêâîôœ]"
_LINKED = (
    r"(?:(?!une?\b|unième|onz|et\b|ou\b|à\b|est\b|ont\b|en\b|avec\b|aussi\b|alors\b)[aeiouéèêâîôœ]"
    r"|yeux|homme|heure|habit|histoire|hôtel|hectare|herbe|hiver|huître)"
)
_RESPELL = [
    (rf"\b{_NUMBER} (?P<word>plus)(?= {_NUMBER}\b)", ["plusse", "plus"]),  # deux plus deux
    (r"(?<!\bnon )(?<!\bpas )\b(?P<word>plus)(?=\s*(?:[.,;:!?…]|$))", ["plusse", "plus"]),  # j'en veux plus
    (r"\b(?P<word>plus)(?= ou moins\b)", ["pluze", "plus"]),
    (r"\b(?P<word>plus)(?= (?:que\b|qu'|de\b|d'|des\b))", ["plus", "plusse"]),  # plus de pain
    (rf"\b(?:[ldmtsc]es|nos|vos|leurs|{_NUMBER}) (?P<word>fils)\b", ["fisse", "fils"]),  # sons, or threads
    # quat' livres: in everyday speech the end drops before a consonant
    (rf"\b(?P<word>vingt-quatre)(?= {_CONSONANT})", ["vingt-quatre", "vinte-katte"]),
    (rf"\b(?<!vingt-)(?P<word>quatre)(?= {_CONSONANT})", ["quatre", "quatte"]),
    (rf"\b(?P<word>notre)(?= {_CONSONANT})", ["notre", "notte"]),
    (rf"\b(?P<word>votre)(?= {_CONSONANT})", ["votre", "votte"]),
    (r"\b(?P<word>mail)(?=s?\b)", ["mèl"]),  # espeak reads it as an English word
    (r"\b(?P<word>e-?mail)(?=s?\b)", ["imèle"]),
    (r"\b(?P<word>new)(?=[ -]york\b)", ["nou"]),
    (r"\bnew[ -](?P<word>york)\b", ["yorque"]),
    (r"\b(?P<word>facebook)\b", ["fessbouque"]),
    (r"\b(?P<word>football)\b", ["foutebol"]),
    (r"\b(?P<word>footballeur)(?=s?\b)", ["foutebolleur"]),
    (r"\b(?P<word>design)\b", ["dizaïne"]),
    (r"\b(?P<word>jury)(?=s?\b)", ["juri"]),
    (r"\b(?P<word>danemark)\b", ["danemarque"]),
    (r"\b(?P<word>vécut)\b", ["vécu"]),
    (r"\b(?P<word>huitième)(?=s?\b)", ["huitiaime"]),
    (r"\b(?P<word>égyptien)(?=s?\b)", ["égipsien"]),
    (r"\b(?P<word>égyptienne)(?=s?\b)", ["égipsienne"]),
    (r"\b(?P<word>abbaye)(?=s?\b)", ["abéi"]),
    (r"\b(?P<word>reims)\b", ["rince"]),
    (r"\b(?P<word>rouen)\b", ["rouan"]),
    (r"\b(?P<word>[ée]li[sz]abeth)\b", ["élizabette"]),
    (r"\b(?P<word>marketing)\b", ["marquétingue"]),
    (r"\b(?P<word>parking)(?=s?\b)", ["parquingue"]),
    (r"\b(?P<word>hamburger)(?=s?\b)", ["hambourgueur"]),
    (r"\b(?P<word>week-ends)\b", ["week-end"]),
    (r"\b(?P<word>porc)(?=s?\b)", ["por"]),
    (r"\b(?P<word>j'sais)\b", ["j'sais", "chais"]),
    (r"\b(?P<word>j'suis)\b", ["j'suis", "chuis"]),
    # espeak spells out the "y" at the end of a phrase: vas-y, allez-y
    (r"\w[sz]-(?P<word>y)(?=\s*(?:[^\w\s]|$))", ["zi"]),
    # no "t" from 81 to 99
    (r"\bquatre-(?P<word>vingt)(?=-\w)", ["vin"]),
    # no liaison after a turned question: voulez-vous un café
    (rf"\w-(?P<word>vous)(?= {_VOWEL})", ["vou", "vous"]),
    (rf"\w-(?P<word>nous)(?= {_VOWEL})", ["nou", "nous"]),
    (rf"\w-(?P<word>ils)(?= {_VOWEL})", ["il", "ils"]),
    (rf"\w-(?P<word>elles)(?= {_VOWEL})", ["elle", "elles"]),
    # un bon ami sounds like une bonne amie
    (rf"\b(?P<word>bon)(?= {_LINKED})", ["bonne", "bon"]),
    (rf"\b(?P<word>plein)(?= {_LINKED})", ["pleine", "plein"]),
    (rf"\b(?P<word>ancien)(?= {_LINKED})", ["ancienne", "ancien"]),
    (r"\b(?P<word>moyen)(?= âge\b)", ["moyenne", "moyen"]),
    (r"\ben (?P<word>fait)\b", ["faite", "fait"]),
    (r"\b(?:dans|à|de|vers|pour) (?P<word>l'est)\b", ["leste"]),
    (r"\bchamps-(?P<word>élysées)\b", ["zélysées", "élysées"]),
    (rf"\b(?P<word>mais)(?= {_LINKED})", ["mais", "maize"]),
    (r"\b(?P<word>avant-hier)\b", ["avan-tière", "avant-hier"]),
    (r"\bmieux (?P<word>en)(?= mieux\b)", ["zan", "en"]),
    (r"\b(?P<word>comment)(?= allez\b)", ["commente", "comment"]),
    (r"\b(?P<word>dos)\b", ["dô"]),  # espeak reads it like the computer word
    # bones: the s is silent in the plural
    (r"\b(?:[ldmtscnv][eo]s|leurs|aux|deux|trois|six|dix|petits|gros|vieux) (?P<word>os)\b", ["eaux"]),
    (r"(?:\btu |\bt')(?P<word>as)\b", ["a", "as"]),  # tu as un vélo: few people link it
    # cent ans, but cent un and dix pour cent
    (rf"(?<!\bpour )\b(?P<word>cent)(?= {_LINKED})", ["cente"]),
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
    for picks in itertools.islice(itertools.product(*choices.values()), 64):
        reading = text
        for (start, end), word in sorted(zip(choices, picks), reverse=True):
            reading = reading[:start] + word + reading[end:]
        # The recogniser often writes these links when nobody said them, so both readings are accepted.
        readings += [_drop_rare_links(reading), reading]
    return list(dict.fromkeys(readings))


def _drop_rare_links(text: str) -> str:
    """'ils parlent anglais' -> 'ils parle anglais': espeak links these endings, but hardly anyone does."""
    if not re.search(rf"(?:ent|es) {_VOWEL}", text, re.IGNORECASE):
        return text
    words = text_to_words(text, text)
    for i, word in enumerate(words):
        phones, plain = word["phones"], _letters(word["text"])
        silent = plain.endswith(("ent", "es")) and len(phones) > 1 and not _is_vowel(phones[-2])
        if silent and phones[-1] in ("t", "z") and _link(words, i, len(phones) - 1) == "optional":
            text = re.sub(
                rf"\b{re.escape(plain)}(?= {_VOWEL})", re.sub("(?:nt|s)$", "", plain), text, flags=re.IGNORECASE
            )
    return text


def for_voice(text: str) -> str:
    """The usual reading, spelled so that the voice says every sound clearly."""
    reading = spellings(text)[0]
    reading = re.sub(r"\b(il|elle|on) y a\b", r"\1 ya", reading, flags=re.IGNORECASE)
    return re.sub(r"\b(tu|qui|j'y|y) a (?=(?:une?|en)\b)", r"\1 ah ", reading, flags=re.IGNORECASE)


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


# Sounds the recogniser marks wrongly more often than others: 7 to 10% of the time on
# 904 recordings of French volunteers, against 4% for all sounds together.
UNSURE = {"y", "ø", "ɔ", "ɛ̃", "œ̃", "ɑ̃", "ʃ", "ɲ"}


def _is_foreign(word: dict) -> bool:
    """espeak read this word as English, so its sounds cannot be judged."""
    return any(phone not in TIPS for phone in word["phones"])


def compare(words: list[dict], heard_ipa: str) -> dict:
    """Score an attempt, mark every expected sound, and explain the main mistake."""
    expected = [(phone, word, i) for word, w in enumerate(words) for i, phone in enumerate(w["phones"])]
    heard = split_phones(heard_ipa)

    marks, extras = [], []
    position = 0  # in the heard sounds
    for want, got in align([phone for phone, _, _ in expected], heard):
        if got is not None:
            position += 1
        if want is None:
            # A sound heard twice in a row was only held longer.
            neighbours = heard[max(0, position - 2) : position - 1] + heard[position : position + 1]
            held = any(got == other or {got, other} in GLIDES for other in neighbours)  # crier: /kʁie/ or /kʁije/
            here = len(marks)
            near = {expected[i][1] for i in (here - 1, here) if 0 <= i < len(expected)}
            if any(_is_foreign(words[word]) for word in near):
                continue
            followed_by_vowel = position < len(heard) and _is_vowel(heard[position])
            if held or (got == "ə" and not (followed_by_vowel and _breaks_elision(words, expected, here))):
                continue
            extras.append({"phone": got, **_explain_extra(words, expected, here, got)})
            continue
        _, word, i = expected[len(marks)]
        status = _status(want, got) if got else "missing"
        skipped = want == "ə" or _letters(words[word]["text"]) == "y"  # il y a: "ya" in everyday speech
        around = [
            phone
            for phone, _, _ in expected[max(0, len(marks) - 1) : len(marks)] + expected[len(marks) + 1 : len(marks) + 2]
        ]
        merged = _is_vowel(want) and want in around  # the recogniser writes "eu une" with a single "u"
        if not got and (merged or skipped or _link(words, word, i) == "optional"):
            status = "good"
        if _is_foreign(words[word]):
            status = "good"
        if (want, got) == ("ʒ", "ʃ") and _loses_its_voice(words, word):
            status = "good"
        mark = {"phone": want, "heard": got, "status": status, "unsure": want in UNSURE}
        marks.append(mark if status == "good" else mark | _explain(words, word, i, got))

    points = sum({"good": 1, "close": 0.5}.get(m["status"], 0) for m in marks)
    remaining = iter(marks)
    return {
        "score": round(100 * points / max(1, len(marks) + len(extras))),
        "heard": "".join(heard),
        "extras": extras,
        "words": [{"text": w["text"], "phones": [next(remaining) for _ in w["phones"]]} for w in words],
        "tips": _tips(marks, extras),
    }


# Feedback in plain words. "what" says what was heard, "advice" says what to do next,
# and "special" means that this advice fits better than the general one of a lesson.

_BUZZ = {"p": "b", "t": "d", "k": "ɡ", "f": "v", "s": "z", "ʃ": "ʒ"}  # without voice, with voice
_BETTER = {  # advice for one particular mistake: (expected, heard)
    **{(quiet, loud): "Use no voice here. Your throat should not buzz." for quiet, loud in _BUZZ.items()},
    **{
        (loud, quiet): "Start your voice before the sound. You should feel your throat buzz."
        for quiet, loud in _BUZZ.items()
    },
    ("v", "b"): "Put your top teeth on your bottom lip and let the air pass. Your lips must not close.",
    ("p", "f"): "Close both lips, then open them. Your teeth do not touch your lip.",
    ("e", "i"): "Open your mouth a little more than for “i”, and hold it steady.",
    ("ɛ", "i"): "Open your mouth more, as for the “e” in “bed”.",
}
_LETTERS = {"k": "k", "j": "y", "w": "w"}  # where the example of TIPS is spelled differently
_SILENT = {"t": "td", "d": "d", "s": "sxzc", "z": "sxz", "p": "p", "ʁ": "r", "k": "cgk", "ɡ": "g", "l": "l", "f": "f"}
_STARTS_WITH_VOWEL = re.compile("[aeiouyhàâäéèêëîïôöûüœæ]", re.IGNORECASE)
# After these words the link is a must. After others, such as "est" or "pas", French speakers may leave it out.
_MUST_LINK = set(
    "les des ces mes tes ses nos vos leurs aux nous vous ils elles deux trois six dix vingt quelques plusieurs "
    "certains quels quelles autres petit petits petites grand grands grandes gros bons bonnes beaux belles vieux "
    "chez dans sans sous en très quand tout".split()
)


def _letters(word: str) -> str:
    return re.sub(r"[^\w'’-]", "", word).lower()


def _letter(phone: str) -> str:
    return _LETTERS.get(phone) or TIPS.get(phone, (phone,))[0].split(" in ")[0]


def _sound(phone: str) -> str:
    """'“ou” as in “vous”'"""
    letters, example = TIPS[phone][0].split(" in ")
    return f"“{letters}” as in {example}"


def _is_nasal(phone: str) -> bool:
    return phone.endswith("\u0303")


def _link(words: list[dict], word: int, i: int) -> str | None:
    """Whether this sound is a liaison: the z of "les amis" is a "must", that of "pas encore" is "optional"."""
    phones, text = words[word]["phones"], _letters(words[word]["text"])
    if i < len(phones) - 1 or i == 0 or word == len(words) - 1:
        return None
    following = _letters(words[word + 1]["text"])
    if not _STARTS_WITH_VOWEL.match(following) or text in ("sept", "huit"):  # their "t" is always said
        return None
    if phones[i] == "n" and text.endswith("n") and _is_nasal(phones[i - 1]):
        return "must" if text in ("un", "mon", "ton", "son", "on", "en", "aucun") else "optional"
    if text in ("deux", "trois") and following in ("avril", "août", "octobre"):
        return "optional"  # le deux avril
    if phones[i] == "z" and text.endswith(("s", "x", "z")) or phones[i] == "t" and text.endswith(("t", "d")):
        return "must" if text in _MUST_LINK else "optional"
    return None


def _explain(words: list[dict], word: int, i: int, heard: str | None) -> dict:
    """What went wrong with an expected sound."""
    phones, text = words[word]["phones"], words[word]["text"].strip(' .,;:!?…«»"')
    phone, special = phones[i], None
    if heard and (heard not in TIPS or _is_vowel(heard) != _is_vowel(phone) and heard not in "nm"):
        heard = None  # a vowel for a consonant only means that the sound was not recognised
    if phone not in TIPS:
        return {"what": f"I did not hear “{text}” well.", "advice": "Listen and try again.", "special": False}
    place = f"In “{text}”" if text else "Here"
    what = f"{place} I did not hear {_sound(phone)}."
    if heard:
        what = f"{place} I heard {_sound(heard)}. It should be {_sound(phone)}."
    if _is_nasal(phone) and heard and not _is_nasal(heard):
        what = f"{place} I did not hear {_sound(phone)}. It sounded like a normal vowel or an “n”."
        special = "Let the air go through your nose during the vowel, and stop before your tongue or lips close."
    elif phone in ("ø", "œ") and heard in ("u", "o", "ɔ"):
        special = f"Your lips are right. Move your tongue forward, as for “{'é' if phone == 'ø' else 'è'}”."
    elif not heard and _link(words, word, i):
        following = words[word + 1]["text"].strip(' .,;:!?…«»"')
        what = f"I did not hear the link between “{text}” and “{following}”."
        special = f"Say them in one go, with no pause: “{_letter(phone)}” starts the second word."
    elif not heard and phone == "n" and i == 0 and re.match(r"(ne$|n')", _letters(text)):
        what = "I did not hear “ne”."
        special = "In everyday speech many people leave it out, but it is part of this phrase."
    elif not heard and _letters(text).endswith("ent") and i == len(phones) - 1 and not _is_vowel(phone):
        what = f"I did not hear “{_letter(phone)}” at the end of “{text}”."
        special = "Without it, it can sound like only one person."
    return {
        "what": what,
        "advice": special or _BETTER.get((phone, heard)) or TIPS[phone][1],
        "special": bool(special) or (phone, heard) in _BETTER,
    }


def _loses_its_voice(words: list[dict], word: int) -> bool:
    """In everyday speech, the "j" of "j'peux" or "je sais" sounds like "ch"."""
    text, phones = _letters(words[word]["text"]).replace("’", "'"), words[word]["phones"]
    if text == "je" and word + 1 < len(words):
        phones = [phones[0], *words[word + 1]["phones"]]
    return text.startswith(("j'", "je")) and len(phones) > 1 and phones[1] in "ptksf"


def _starts_with_two_consonants(word: dict) -> bool:
    return len(word["phones"]) > 2 and not any(map(_is_vowel, word["phones"][:2]))


def _breaks_elision(words: list[dict], expected: list[tuple], here: int) -> bool:
    """Whether an "e" was said at this place of "l'heure", as if it were "le heure"."""
    if here == len(expected) or expected[here][2] != 1:
        return False
    return bool(re.match(r"(?:[ldjnmtsc]|qu)'[aeiouyhàâéèêîïôûœ]", _letters(words[expected[here][1]]["text"])))


def _explain_extra(words: list[dict], expected: list[tuple], here: int, heard: str) -> dict:
    """What to say about a sound that was heard before expected sound number `here`, but does not belong there."""
    before = expected[here - 1] if here else None
    after = expected[here] if here < len(expected) else None
    phone, word, _ = before or after
    text = words[word]["text"].strip(' .,;:!?…«»"')
    letter, ends = _letter(heard), after is None or after[1] != word
    what, advice = f"I heard an extra “{letter}” in “{text}”.", "Listen again and leave it out."
    tail = re.search(r"[^aeiouyàâäéèêëîïôöûüœæ]*(?:es)?$", _letters(text)).group()
    if heard == "ə":
        start, rest = re.split("['’]", words[after[1]]["text"].strip(' .,;:!?…«»"'), maxsplit=1)
        what, advice = (
            f"I heard “{start.lower()}e {rest}”.",
            f"The “e” disappears here: say “{start}'{rest}” as one word.",
        )
    elif before and _is_nasal(phone) and heard in ("n", "m", "ɲ", "ŋ"):
        what = f"I heard “{letter}” after the “{_letter(phone)}” of “{text}”."
        advice = "Stop before your tongue or lips close."
    elif (
        before
        and ends
        and _letters(text).endswith("ent")
        and heard in ("ɑ̃", "t", "n", "e", "ɛ")
        and not _is_nasal(phone)
    ):
        what, advice = f"I heard the ending of “{text}”.", "“-ent” is silent here."
    elif before and ends and heard in ("z", "n", "t") and after and _is_vowel(after[0]):
        following = words[after[1]]["text"].strip(' .,;:!?…«»"')
        what, advice = f"I heard “{letter}” between “{text}” and “{following}”.", "Say them without it here."
    elif before and ends and set(tail) & set(_SILENT.get(heard, "")):
        what, advice = f"I heard “{letter}” at the end of “{text}”.", "That letter is silent here."
    elif after and (heard, after[0]) in {("d", "ʒ"), ("t", "ʃ")}:
        what = f"I heard “{letter}” before the “{_letter(after[0])}” of “{words[after[1]]['text']}”."
        advice = f"Let the air flow from the start, without a “{letter}”."
    elif _is_vowel(heard) and after and ends and _starts_with_two_consonants(words[after[1]]):
        what = f"I heard “{letter}” before “{words[after[1]]['text']}”."
        advice = "Start with the consonant itself, with no vowel before it."
    elif _is_vowel(heard) and before and after and not _is_vowel(after[0]) and not _is_vowel(phone):
        advice = "Say the consonants close together, with nothing before or between them."
    return {"what": what, "advice": advice}


def _tips(marks: list[dict], extras: list[dict]) -> list[dict]:
    """The one thing to work on first: a clear mistake before a near miss, then the one made most often."""
    problems = [m for m in marks if m["status"] != "good"] + [e | {"status": "extra", "unsure": False} for e in extras]
    if not problems:
        return []
    often = Counter(p["advice"] for p in problems)
    first = min(problems, key=lambda p: (p["status"] == "close", -often[p["advice"]], p["unsure"]))
    return [{key: first[key] for key in ("phone", "what", "advice", "unsure")}]
