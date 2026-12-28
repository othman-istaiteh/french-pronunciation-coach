"""French text to IPA, and comparing what was said with what was expected."""

import itertools
import json
import os
import re
import unicodedata
from collections import Counter
from functools import lru_cache
from pathlib import Path

os.environ["ORT_DISABLE_TELEMETRY"] = "1"  # piper_tts starts ONNX Runtime, which reports to Microsoft otherwise

# espeak-ng, bundled for every OS. It keeps global state, so the voice and this file share the lock.
from piper_tts.phonemize_espeak import ESPEAK_LOCK as _espeak_lock
from piper_tts.phonemize_espeak import EspeakPhonemizer

_espeak = EspeakPhonemizer()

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
    "ŋ": "ɲ",
}

# Real differences, but ones that rarely stop you being understood.
CLOSE = [{"e", "ɛ"}, {"o", "ɔ"}, {"ɑ̃", "ɔ̃"}]

VOWELS = set("aeiouyøɛɔɑ")
GLIDES = [{"i", "j"}, {"u", "w"}, {"y", "ɥ"}]

# sound: (example, how to make it)
TIPS = {
    "a": ("a in “chat”", "Open your mouth wide and keep the sound short."),
    "e": ("é in “été”", "Smile a little and do not move your lips. It must not become “ay”."),
    "ɛ": ("è in “mère”", "Like the “e” in English “bed”, with the mouth a bit more open than for é."),
    "i": ("i in “lit”", "Like “ee” in “see”, but shorter and with the lips spread."),
    "o": (
        "o in “vélo”",
        "Round your lips, a little more open than for “ou”, and do not move them. It must not become “oh-oo”.",
    ),
    "ɔ": ("o in “porte”", "Say “o” as in “vélo”, then open your lips a little more. Keep it short."),
    "u": ("ou in “vous”", "Like “oo” in “food”, with the lips pushed forward and the tongue pulled back."),
    "y": ("u in “tu”", "Say “ee”, do not move your tongue, and push your lips into a small circle."),
    "ø": ("eu in “deux”", "Say “é” as in “été”, do not move your tongue, and round your lips."),
    "œ": ("eu in “fleur”", "Say “è” as in “mère” and round your lips."),
    "ə": ("e in “le”", "Say “é”, round your lips a little, and keep it short and light."),
    "ɑ̃": ("an in “sans”", "Pull your tongue back and say “ah” through your nose. Do not finish with an “n”."),
    "ɛ̃": ("in in “vin”", "Say “è” through your nose, with your lips slightly spread. Do not finish with an “n”."),
    "œ̃": ("un in “lundi”", "Say it like the “in” of “vin”: “è” through your nose, with no “n”."),
    "ɔ̃": ("on in “bon”", "Round your lips and say “oh” through your nose. Do not finish with an “n”."),
    "ʁ": (
        "r in “Paris”",
        "Keep the tip of your tongue down and make a light, soft sound at the back, with your voice.",
    ),
    "ʒ": ("j in “je”", "Say “sh” with your lips forward, then add your voice, with no “d” in front of it."),
    "ʃ": ("ch in “chat”", "Like “sh” in “shoe”, never “tch”."),
    "ɲ": (
        "gn in “montagne”",
        "Press the middle of your tongue against the top of your mouth and let your voice out through your nose.",
    ),
    "ɥ": ("u in “huit”", "Start from the French “u” of “tu” and slide quickly into the next vowel."),
    "j": ("y in “yeux”", "Like the “y” in “yes”."),
    "w": ("ou in “oui”", "Like the “w” in “we”."),
    "l": ("l in “elle”", "Keep the tip of your tongue behind your top teeth, even at the end of a word."),
    "p": ("p in “pain”", "Close your lips and open them softly, without strong air or buzz."),
    "t": ("t in “temps”", "Touch the back of your top teeth, without strong air."),
    "k": ("c in “café”", "Like an English “k” without the strong air."),
    "b": ("b in “beau”", "Use your voice: your throat should buzz just before your lips open."),
    "d": ("d in “dame”", "Touch the back of your top teeth and let your voice buzz."),
    "ɡ": ("g in “gare”", "Like “g” in “go”, with your voice buzzing."),
    "f": ("f in “faim”", "Put your top teeth on your bottom lip and let the air pass, with no buzz in the throat."),
    "v": (
        "v in “vin”",
        "Put your top teeth on your bottom lip and use your voice. You should feel a buzz in your throat.",
    ),
    "s": ("s in “sac”", "A clean, long “sss”. Your throat does not buzz."),
    "z": ("z in “zéro”", "Like “z” in “zoo”. You should feel a buzz in your throat."),
    "m": ("m in “main”", "Close your lips and say “mmm”."),
    "ŋ": ("ng in “parking”", "End with “ng”, as in English “parking”."),
    "n": ("n in “nous”", "Touch the back of your top teeth and say “nnn”."),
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
    r"(?:(?!une?\b|oui\b|unième|onz|et\b|ou\b|à\b|est\b|ont\b|en\b|avec\b|aussi\b|alors\b)[aeiouéèêâîôœ]"
    r"|yeux|hier|homme|heure|heureu|habit|honn|humain|humid|humeur|humour|hôpita|horaire|horrib|histor|huile|hésit|hérit|harmon|histoire|hôtel|hectare|herbe|hiver|huître"
    r"|h(?:al(?:eine|luc|t[èé]r)|ebdo|éroï|ermé|ilar|indou|ispan|om(?:ici|o|éo)|or(?:mon|tens)))"
)
_END = r"(?=\s*(?:[.,;:!?…]|$))"
# Words that espeak reads wrongly, and a spelling that it reads correctly.
_READINGS = json.loads(Path(__file__).with_name("readings.json").read_text(encoding="utf-8"))
_MISREAD = rf"\b(?<!e-)(?P<word>{'|'.join(sorted(_READINGS, key=len, reverse=True))})(?=s?\b)"
_ALONE = r"(?= (?:à|aux?|en|dans|sur|sous|par|avec|chez|contre|et|ici|qui|pour(?! cent))\b)"
_NO_NOUN = r"(?= (?:est|et|ou|à|en|a|avril|août|octobre)\b)"
_RESPELL = [
    (r"\w[^\Ws](?P<word>t)(?=ionn)", ["ç"]),  # je collectionne
    (r"\b(?:tren|quaran|cinquan|soixan|cen)(?P<word>t)(?=ièmes?\b)", ["tt"]),
    (r"\w*[vp]er(?P<word>sons)\b", ["çons"]),  # nous traversons
    (r"\b(?P<word>bronzer)\b", ["bronzé"]),
    (r"\b(?P<word>ca)\b", ["ça"]),  # typed without the special letters
    (r"\b(?P<word>tres)\b", ["très"]),
    (r"\bfran(?P<word>c)(?=ais|ois)", ["ç"]),
    (r"\b(?:gar|le|fa|gla|ma|cale)(?P<word>c)(?=ons?\b)", ["ç"]),
    (r"\b(?:re|aper|con|per)(?P<word>c)(?=ue?s?\b)", ["ç"]),
    (r"(?<![\w'-])(?P<word>é)(?![\w'-])", ["hé"]),  # espeak reads out its name
    (r"\b(?P<word>etes)\b", ["êtes"]),
    (r"\b(?:le|au|du) (?P<word>mans)\b", ["ment"]),
    (r"\bau cas (?P<word>où)\b", ["où", "hou"]),
    (r"\w[bcdfghjlmnprstvw]?ou(?P<word>es|ent)\b", ["e"]),  # les roues, ils jouent: espeak forgets the vowel
    (r"\b(?P<word>ao[uû]t)\b", ["août", "ou"]),
    (r"\b(?P<word>abbaye)(?=s?\b)", ["abéi", "abaille"]),  # the recogniser always writes /abaj/
    (r"\b(?P<word>exact)\b", ["exact", "exa"]),
    (r"\b(?P<word>penta)(?=gon|thl)", ["pinta"]),
    (r"\b(?P<word>persil)\b", ["persi", "persil"]),
    (r"\b(?P<word>vingt)(?=\W*$)", ["vingt", "vinte"]),  # Belgium, Switzerland and eastern France
    (r"\b(?P<word>nombril)\b", ["nombri", "nombril"]),
    (r"\b(?P<word>ananas)\b", ["ananas", "ananasse"]),
    (r"\b(?P<word>mœurs)\b", ["mœurse", "mœurs"]),
    (r"\b(?:un|le|du|au|ce|mon|ton|son|de|en) (?P<word>but)\b", ["bute", "bu"]),
    (r"\b(?<!un )(?P<word>bon)(?= (?:à|au|aux|en)\b)", ["bon", "bonne"]),  # c'est bon à savoir
    (r"\bobt(?P<word>e)(?=n(?:ir|u))", ["eu", "e"]),
    (r"\b(?P<word>tous)(?= (?:ceux|deux|trois|quatre)\b)", ["tou"]),
    (r"\b(?:v[ao]\w*|p[eo]u\w+|d[oe][iv]\w+|faut|pour|de|sans) (?:le|les) (?P<word>poster)\b", ["poster", "postère"]),
    (r"\b(?:un|le|du|au|ce|mon|ton|son|des|les|mes) (?P<word>poster)(?=s?\b)", ["postère"]),
    (r"(?P<word>\b(?-i:M)\.)(?= \w)", ["monsieur"]),
    (r"\b(?P<word>(?-i:RER))\b", ["èreuère"]),
    (r"\b(?P<word>je suis)\b", ["je suis", "chuis", "suis"]),
    (r"\b(?P<word>peut-être)\b", ["peut-être", "ptête", "ptêtre"]),
    (r"(?P<word>\bp't-être)\b", ["ptête", "ptêtre"]),
    (r"\b(?P<word>je sais)\b", ["je sais", "chais", "jais", "sais"]),
    (r"\bj'en peux (?P<word>plus)\b", ["plus"]),
    (rf"\b(?:va|vas|aime|parle|peux|peut|reste) (?P<word>plus){_END}", ["plus", "plusse"]),  # without "ne"
    (rf"\b(?P<word>six)(?= (?:plus|moins) {_NUMBER}\b)", ["sisse"]),
    (rf"\b(?P<word>dix)(?= (?:plus|moins) {_NUMBER}\b)", ["disse"]),
    (rf"\b(?P<word>huit)(?= (?:plus|moins) {_NUMBER}\b)", ["huite"]),
    (r"\b(?P<word>vingt)(?= (?:homme|heure|habit|histoire|hôtel|hectare|hiver|huître)s?\b)", ["vinte"]),
    (
        r"\b(?:un|le|mon|ton|son|ce|en|des|les|mes|tes|ses|nos|vos|petit|vieux|beau|nouveau|du) (?P<word>(?-i:jean))\b",
        ["djine"],
    ),
    (r"\b(?<!ils )(?<!elles )(?P<word>négligent)\b", ["négligeant"]),
    # six, dix and huit on their own keep their last sound
    (rf"\b(?P<word>six){_ALONE}", ["sisse"]),
    (rf"\b(?P<word>dix){_ALONE}", ["disse"]),
    (rf"\b(?P<word>huit){_ALONE}", ["huite"]),
    (r"\b(?P<word>george)\b", ["djordje", "georges"]),
    (r"\b(?P<word>premier)(?= (?:avril|août|octobre)\b)", ["premier", "premié"]),
    (rf"\b(?P<word>premier){_NO_NOUN}", ["premié"]),
    (rf"\b(?P<word>excellent)(?= {_LINKED})", ["excellente", "excellent"]),
    (r"\b(?P<word>accent)(?= aigu\b)", ["accente", "accent"]),
    (rf"\b(?P<word>dernier){_NO_NOUN}", ["dernié"]),
    (r"\b(?:une|la|des|les) (?P<word>vis)\b", ["visse"]),
    (r"\b(?P<word>ferment)(?=-(?:ils|elles)\b)", ["ferme-t"]),
    (r"(?<!\bun )(?<!\ble )(?<!\bdu )(?<!\bce )(?<!\bde )\b(?P<word>ferment)\b", ["ferme"]),  # not the noun
    (r"\b(?P<word>(?-i:CAS))\b", ["ka"]),  # EN CAS D'URGENCE: espeak reads "ça"
    (r"\b(?P<word>reims)\b", ["rince"]),
    (r"(?:^|[,;:.!?] )en (?P<word>plus)\b", ["plusse", "plus"]),
    # Here the recogniser has habits of its own, so what it writes for correct speech is accepted too.
    (r"\b(?:\w+-)*(?P<word>dix)(?=-huit)", ["dix", "disse"]),
    (r"\bquatre-(?P<word>vingt-onze)\b", ["vin-onze", "vinte-onze", "vin-nonze"]),
    (r"\b(?:dans|à|de|vers|pour) (?P<word>l'est)\b", ["leste", "l'est"]),
    (r"\b(?P<word>jobs?)\b", ["djobe"]),
    (r"\b(?P<word>week-ends?)\b", ["week-end"]),
    (rf"\b(?P<word>six){_END}", ["six", "si"]),
    (rf"\b(?P<word>dix){_END}", ["dix", "di"]),
    (r"\b(?P<word>cheville)\b", ["cheviille"]),
    (r"\b(?:un|le|ce|du|au) (?P<word>héros)\b", ["héro"]),
    (r"\b(?P<word>saint-exupéry)\b", ["saint-tégzupéri", "saint-exupéri"]),
    (r"\b(?P<word>bruxelles)\b", ["brusselle", "Bruxelles"]),
    (r"(?P<word>(?-i:BD))\b", ["bédé"]),
    (r"\b(?:une?|la|les|des|ma|ta|sa|mes|tes|ses|de|en|cette) (?P<word>bd)\b", ["bédé"]),  # alone, "bd" is "boulevard"
    (r"\b(?P<word>wc)\b", ["vécé", "vècé", "double vécé", "double vècé"]),  # it hears "è" here
    (r"\b(?P<word>youtube)\b", ["youtube", "youtoube"]),
    # The voice needs the first spelling, and the recogniser often writes the second.
    (r"\b(?P<word>marrakech)\b", ["marrakèche", "marrakèque"]),
    (r"\b(?P<word>copenhague)\b", ["copenague", "copenhague"]),
    (r"\b(?P<word>damas)\b", ["damasse", "damas"]),
    (r"\b(?P<word>fès)\b", ["fesse", "fès"]),
    (r"\b(?P<word>(?-i:CPAM))\b", ["cépame", "cépéaème"]),
    (r"\b(?P<word>hameau)(?=x?\b)", ["hammeau"]),
    (r"\b(?P<word>mcdo)\b", ["macdô"]),
    (r"\b(?P<word>(?-i:Mc))(?=(?-i:[A-Z]))", ["mac"]),
    (r"e-(?P<word>huitième)(?=s?\b)", ["huitiaime", "huitième"]),
    (r"\b(?P<word>cayenne)\b", ["caïenne", "cayenne"]),
    (r"\b(?P<word>mayenne)\b", ["maïenne", "mayenne"]),
    (r"\b(?P<word>bayonne)\b", ["baïonne", "bayonne"]),
    (r"\b(?P<word>tkt)\b", ["t'inquiète"]),
    (r"\b(?P<word>rdv)\b", ["rendez-vous"]),
    (r"\b(?P<word>bcp)\b", ["beaucoup"]),
    (r"\b(?P<word>appt)\b", ["appartement"]),
    (r"(?P<word>\bn°)", ["numéro"]),
    (r"\b(?P<word>(?-i:CAF))\b", ["caffe"]),
    (r"\b(?P<word>(?-i:RIB))\b", ["ribe"]),
    (r"\b(?P<word>(?-i:SIM))\b", ["sime"]),
    (r"\bcode (?P<word>pin)\b", ["pine"]),
    (r"\b(?P<word>(?-i:PACS))\b", ["paxe"]),
    (r"\b(?P<word>(?-i:CROUS))\b", ["crousse"]),
    (r"\b(?P<word>dites-lui)\b", ["dites-lui", "dittui"]),
    (r"\b(?P<word>dites-leur)\b", ["dites-leur", "ditteur"]),
    (r"\b(?P<word>assieds-toi)\b", ["assié-toi", "assé-toi"]),
    (r"\b(?P<word>donne-moi)\b", ["donne-moi", "d'un-moi", "deu-moi"]),
    (r"\b(?P<word>y)(?= a-t-)", ["y", "hé"]),
    (r"\b(?P<word>qui a)\b", ["qui a", "qu'a"]),
    (r"\b(?P<word>wagon)(?=s?\b)", ["vagon", "wouagon"]),
    # the link in Saint-Antoine, which the recogniser often does not write
    (r"\b(?P<word>saint-)(?=(?!ou|exup)h?[aeiouéèêâîôœ])", ["saint-t'", "sein-"]),
    (r"(?P<word>(?-i:CDI))\b", ["cédéi"]),
    (r"(?P<word>(?-i:CDD))\b", ["cédédé"]),
    (r"\b[bcdfghjklmnpqrstvwxyz]+(?P<word>o)(?=ses?\b)", ["ô"]),  # chose, rose
    # everyday short forms
    (rf"\b(?P<word>j')(?={_CONSONANT}')", ["je "]),  # j'm'appelle
    (r"\b(?P<word>j')(?=[bcdfgkpqtv][lr]|tr)", ["j"]),  # j'crois
    (r"\b(?P<word>d')(?=[bcdfgkpqtv][lr])", ["d"]),  # pas d'problème
    (r"\b(?P<word>p't)(?=ite?s?\b)", ["pt"]),
    (r"\b(?P<word>quat')", ["quatte"]),
    (r"(?P<word>\baut')", ["autte"]),
    (r"\b(?P<word>(?-i:ben))\b", ["bain"]),
    (r"^(?P<word>ben)(?= (?:oui|non|si|alors|voilà)\b|,)", ["bain"]),
    (r"\b(?P<word>qu'hier)\b", ["qu'ière"]),
    (r"\b(?P<word>qu'hiver)\b", ["qu'ivère"]),
    (r"\b(?P<word>qu'hélas)\b", ["qu'élasse"]),
    # espeak reads this h as in "le héros": les hormones, un homicide, c'est hallucinant
    (
        r"\b(?P<word>h)(?=al(?:eine|luc|og|t[èé]r)|ebdo|éro[ïi]|erm[aéi]|erp|exag|ibern|ilar|indou|ippi[qs]|iérogly"
        r"|ispan|olo[cg]|om(?:ici|o|éo)|onor|or(?:mon|od|tens|tic))",
        ["", "h"],
    ),
    (r"\bqu'(?P<word>h)(?=[aeiouyàâéèêîïôûœ])", [""]),  # espeak reads "qu'habite" as English
    (r"\b(?:qu|d|jusqu)'(?P<word>aujourd'hui)\b", ["aujourdui"]),
    (r"^(?P<word>l'est)(?= (?:de|du|des)\b)", ["leste", "l'est"]),
    (rf"\b(?:en|de) (?P<word>plus)(?= (?!en\b){_VOWEL})", ["plusse", "plus"]),
    (r"\ble (?P<word>plus)(?= est\b)", ["plusse", "plus"]),
    (rf"\b(?P<word>t'es)(?= {_VOWEL})", ["tè", "t'es"]),
    (r"(?<=[sxtdzn] )(?P<word>où)\b", ["hou"]),  # t'es où: no link
    (rf"\b{_NUMBER} (?P<word>plus)(?= {_NUMBER}\b)", ["plusse", "plus"]),  # deux plus deux
    (
        r"(?<!\bnon )(?<!\bpas )(?<!\bjamais )\b(?P<word>plus)(?=\s*(?:[.,;:!?…]|$))",
        ["plusse", "plus"],
    ),  # j'en veux plus
    (r"\b(?P<word>plus)(?= ou moins\b)", ["pluze", "plus"]),
    (r"\b(?P<word>plus)(?= (?:que\b|qu'))", ["plusse", "plus"]),  # il travaille plus que moi
    (r"\b(?P<word>plus)(?= (?:de\b|d'|des\b))", ["plus", "plusse"]),  # plus de pain
    (r"\b(?:[ldc]es) (?P<word>fils)\b", ["fisse", "fils"]),  # sons, or threads
    (r"\b(?P<word>fils)\b", ["fisse"]),
    (rf"\bquatre-(?P<word>vingt-cinq)(?= {_CONSONANT})", ["vin-cinq", "vin-cin", "vinte-cinq"]),
    (rf"\bquatre-(?P<word>vingt-quatre)(?= {_CONSONANT})", ["vin-quatre", "vin-katte", "vinte-quatre"]),
    (rf"\b(?P<word>vingt-cinq)(?= {_CONSONANT})", ["vingt-cinq", "vinte-cin"]),
    (rf"\b(?<!vingt-)(?P<word>cinq)(?= {_CONSONANT})", ["cinq", "cin"]),
    # quat' livres: in everyday speech the end drops before a consonant
    (rf"\b(?P<word>vingt-quatre)(?= {_CONSONANT})", ["vingt-quatre", "vinte-katte"]),
    (rf"\b(?<!vingt-)(?P<word>quatre)(?= {_CONSONANT})", ["quatre", "quatte"]),
    (r"\b(?P<word>notre)\b", ["nottre"]),
    (r"\b(?P<word>votre)\b", ["vottre"]),
    (r"\b(?P<word>e-?mail)(?=s?\b)", ["imèle"]),
    (r"\b(?P<word>new)(?=[ -]york\b)", ["nou"]),
    (r"\bnew[ -](?P<word>york)\b", ["yorque"]),
    (r"\bse (?P<word>fier)\b", ["fié"]),
    (r"\b(?P<word>porc)(?=s?\b(?!-))", ["por"]),
    (r"\b(?P<word>j'sais)\b", ["j'sais", "chais", "jais", "sais"]),
    (r"\b(?P<word>j'suis)\b", ["j'suis", "chuis", "suis"]),
    # espeak spells out the "y" at the end of a phrase: vas-y, allez-y
    (r"\w[sz]-(?P<word>y)(?=\s*(?:[^\w\s]|$))", ["zi"]),
    # no "t" from 81 to 99, but the recogniser often writes one
    (r"\bquatre-(?P<word>vingt)(?=-\w)", ["vin", "vinte"]),
    # no liaison after a turned question: voulez-vous un café
    (rf"\w-(?P<word>vous)(?= {_VOWEL})", ["vou", "vous"]),
    (rf"\w-(?P<word>nous)(?= {_VOWEL})", ["nou", "nous"]),
    (rf"\w-(?P<word>ils)(?= {_VOWEL})", ["il", "ils"]),
    (rf"\w-(?P<word>elles)(?= {_VOWEL})", ["elle", "elles"]),
    # un bon ami sounds like une bonne amie
    (
        r"\b(?:un|le|mon|ton|son|notre|votre|leur|quel|ce|du|au|en|aucun) (?:(?:très|si|aussi) )?"
        rf"(?P<word>bon)(?= (?:{_LINKED}|à rien))",
        ["bonne", "bon"],
    ),
    (rf"\b(?P<word>vilain)(?= {_LINKED})", ["vilaine", "vilain"]),
    (rf"\b(?P<word>divin)(?= {_LINKED})", ["divine", "divin"]),
    (
        rf"(?:^|[,;:.!?] |\b(?:et|souhaite|alors) )(?P<word>bon)(?= (?!(?:ils?|elles?|on|allez|écoute\w*)\b){_LINKED})",
        ["bonne", "bon"],
    ),
    (rf"\ben (?P<word>plein)(?= {_LINKED})", ["pleine", "plein"]),
    (rf"\b(?P<word>ancien)(?= {_LINKED})", ["ancienne", "ancien"]),
    (rf"\b(?:le|un|au|du|mon|ton|son|notre|votre|leur|ce) (?P<word>prochain)(?= {_LINKED})", ["prochaine", "prochain"]),
    (rf"\b(?P<word>certain)(?= {_LINKED})", ["certaine", "certain"]),
    (r"\b(?P<word>moyen)(?=[ -](?:âge|orient)\b)", ["moyenne", "moyen"]),
    (r"\b(?:au|du|de ce|(?<!['’])un) (?P<word>fait)\b", ["fait", "faite"]),
    (r"(?:^|[,;:.!?] |\b(?:est|mais|et|car|que) )en (?P<word>fait)\b", ["faite", "fait"]),
    (r"\b(?<!il )(?<!elle )(?<!on )(?<!qui )(?<!ça )(?<!')en (?P<word>fait)\b", ["fait", "faite"]),
    (r"\bchamps-(?P<word>élysées)\b", ["zélysées", "élysées"]),
    (rf"\b(?P<word>mais)(?= {_LINKED})", ["mais", "maize"]),
    (r"\b(?P<word>avant-hier)\b", ["avan-tière", "avant-hier"]),
    (r"\bmieux (?P<word>en)(?= mieux\b)", ["zan", "en"]),
    (r"\b(?P<word>comment)(?= allez\b)", ["commente", "comment"]),
    (r"\b(?P<word>quand)(?= (?!est-ce)\w+-)", ["quan", "quand"]),  # quand arrives-tu
    # bones: the s is silent in the plural
    (r"\b(?:un|le|ce|du|au|mon|ton|son) (?:très )?(?:gros|vieux) (?P<word>os)\b", ["osse"]),
    (r"\b(?:quatre|cinq|sept|huit|neuf|beaucoup d') ?(?P<word>os)\b", ["eaux"]),
    (r"\b(?:[ldmtscnv][eo]s|leurs|aux|deux|trois|six|dix|petits|gros|vieux) (?P<word>os)\b", ["eaux"]),
    (r"(?:\btu |\bt')(?P<word>as)\b", ["a", "as"]),  # tu as un vélo: few people link it
    # cent ans, but cent un and dix pour cent
    (rf"(?<!\bpour )\b(?P<word>cent)(?= {_LINKED})", ["cente"]),
    (r"\bpour (?P<word>cent)(?= (?:ans|années|euros)\b)", ["cente"]),
]
# "ne ... plus" never has the s, but "rien de plus" does
_NEGATIVE = re.compile(r"\b(?:ne\b|n')[^,.;:!?]*(?<!\bde )(?<!\ben )(?<!\ble )(?<!\bpas )$", re.IGNORECASE)


# No link after a singular noun: le repas | est prêt
_SINGULAR = re.compile(
    r"\b((?:(?:un|le|la|du|au|ce|cet|mon|ton|son|notre|votre) |l')"
    r"(?!(?:des|aux|petit|grand|gros|mauvais|excellent|long|second|vieux|deux|trois|six|dix|vingt|tout|plus|moins|très|mieux"
    r"|faux|parfait|doux|bas|épais|fort|haut|cas|temps|sept|huit|\w+eux(?! (?:est|et|ou|a|à|en|avait|était)\b))\b)"
    rf"\w+[sxztd]) (?={_VOWEL})",
    re.IGNORECASE,
)


# After these words espeak expects a verb ("il content", "vous le bus": "ils content", "je bus") or a noun ("le son"),
# and says the next word wrongly or without its link. A "(" makes it start afresh.
_AFRESH = re.compile(
    rf"-(?:je|tu|ils?|elles?|on(?! {_VOWEL}| h)|nous|vous|lui) "  # êtes-vous content, prends-tu le bus
    r"|\b(?:c'est|est|sont|pour|avec|chez|sur|à|sans|entre|comme|de) (?:lui|elle|nous|vous|elles|eux) (?=l(?:es?|a) |l')"
    rf"|\bde (?=son {_LINKED})",  # la voiture de son ami
    re.IGNORECASE,
)


# For the voice only, because the recogniser often writes this n: j'en veux un | aussi, bon | et pas cher
_NO_N = re.compile(
    r"\b(un|bon|bien|rien|plein|certain|chacun|aucun) (?=(?:et|est|ou)\b)"
    r"|(\w-on|\bThomas|\bNicolas|\bLucas|\bFrançois|\bDubois|\bDupont|\bBordeaux|\bCalais|\bOrléans|\bVersailles)"
    rf" (?={_VOWEL}|h)"
    rf"|\b(un) (?=(?:à|au|aux|ici|avec)\b|aussi{_END})"
    r"|\b(\w+(?:ais|ois)) (?=et\b)"
    r"|(?<!le )(?<!un )(?<!au )(?<!du )(?<!mon )(?<!ton )(?<!son )(?<!ce )(?<!notre )(?<!votre )(?<!leur )"
    rf"\b(prochain) (?={_VOWEL})"
    r"|\b(?:grand|gros|mauvais|petit|vieux)s? (?=(?:aujourd'hui|en|encore|hier)\b)",  # il est grand | en photo
    re.IGNORECASE,
)


def spellings(text: str) -> list[str]:
    """Every accepted reading of the text, spelled for espeak. The first is the usual one."""
    choices = {}

    def add(match: re.Match, options: list[str]) -> None:
        start, end = match.span("word")
        if all(end <= other_start or start >= other_end for other_start, other_end in choices):
            choices[start, end] = options

    for pattern, options in _RESPELL:
        for match in re.finditer(pattern, text, re.IGNORECASE):
            if "plus" in options and _NEGATIVE.search(text[: match.start("word")]):
                continue
            add(match, options)
    for match in re.finditer(_MISREAD, text, re.IGNORECASE):
        add(match, [_READINGS.get(match["word"].lower(), match["word"])])
    if text.isupper():  # espeak spells out short capital words next to small letters
        choices = {span: [option.upper() for option in options] for span, options in choices.items()}
    readings = []
    for picks in itertools.islice(itertools.product(*choices.values()), 16):
        reading = text
        for (start, end), word in sorted(zip(choices, picks), reverse=True):
            reading = reading[:start] + word + reading[end:]
        reading = _SINGULAR.sub(r"\1 (", reading)  # espeak never links across a "("
        reading = _AFRESH.sub(lambda match: match[0] + "(", reading)
        # The recogniser often writes these links when nobody said them, so both readings are accepted.
        readings += [_drop_rare_links(reading), _drop_rare_links(reading, only_doubled=True)]
    return list(dict.fromkeys(readings))


def _drop_rare_links(text: str, only_doubled: bool = False) -> str:
    """'ils parlent anglais' -> 'ils parle anglais': espeak links these endings, but hardly anyone does.

    In "ils partent à midi" that link would be a second "t", and hide a missing first one: only_doubled drops those."""
    # Without its "s", espeak would say the "f" of "neuf heures et quart".
    text = re.sub(rf"\b(neuf heures) (?={_VOWEL}|h)", r"\1 (", text, flags=re.IGNORECASE)
    if not re.search(rf"(?:ent|es) {_VOWEL}", text, re.IGNORECASE):
        return text
    words = text_to_words(text, text)
    for i, word in enumerate(words):
        phones, plain = word["phones"], _letters(word["text"])
        silent = plain.endswith(("ent", "es")) and len(phones) > 1 and not _is_vowel(phones[-2])
        if only_doubled and silent:
            silent = phones[-1] == phones[-2]
        if silent and phones[-1] in ("t", "z") and _link(words, i, len(phones) - 1) == "optional":
            cut = 2 if plain.endswith("nt") else 1  # in the same letters: "ILS attende ICI" is spelled out
            text = re.sub(
                rf"\b{re.escape(plain)}(?= {_VOWEL})", lambda match: match[0][:-cut], text, flags=re.IGNORECASE
            )
    return text


def for_voice(text: str) -> str:
    """The usual reading, spelled so that the voice says every sound clearly."""
    reading = _NO_N.sub(lambda match: match[0] + "(", spellings(text)[0])
    reading = re.sub(r"\b(il|elle|on) y a\b", r"\1 ya", reading, flags=re.IGNORECASE)
    return re.sub(r"\b(tu|qui|j'y|y) a (?=(?:une?|en)\b)", r"\1 ah ", reading, flags=re.IGNORECASE)


@lru_cache(maxsize=1000)
def _sounds(word: str) -> list[str]:
    with _espeak_lock:
        return split_phones("".join("".join(sentence) for sentence in _espeak.phonemize("fr", word)))


@lru_cache(maxsize=20_000)
def _distance(phones: tuple[str, ...], others: tuple[str, ...]) -> int:
    return sum(a != b for a, b in align(phones, others))


def _match(words: list[str], groups: list[list[str]]) -> list[tuple[str, list[str]]]:
    """The sounds of each word. espeak joins some words ("parce que") and splits others ("celle-ci")."""
    best = {(0, 0): (0, [])}  # (words used, groups used): (cost, pairs)
    for i, j in itertools.product(range(len(words)), range(len(groups))):
        if (i, j) not in best:
            continue
        cost, pairs = best[i, j]
        for more_words, more_groups in [(1, 1), (2, 1), (3, 1), (4, 1), (1, 2), (1, 3), (1, 4)]:
            end = (i + more_words, j + more_groups)
            if end[0] > len(words) or end[1] > len(groups):
                continue
            part, phones = words[i : end[0]], sum(groups[j : end[1]], [])
            alone = [phone for word in part for phone in _sounds(word)]
            total = cost + _distance(tuple(phones), tuple(alone)) + 0.1 * (more_words + more_groups - 2)
            if end not in best or total < best[end][0]:
                best[end] = (total, [*pairs, (" ".join(part), phones)])
    everything = (0, [(" ".join(words), sum(groups, []))])
    return best.get((len(words), len(groups)), everything)[1]


def text_to_words(text: str, spelling: str | None = None) -> list[dict]:
    """Split text into words with their sounds: [{'text': 'un', 'phones': ['œ̃']}]."""
    with _espeak_lock:
        sentences = _espeak.phonemize("fr", spelling or text)
    ipa = " ".join("".join(sentence) for sentence in sentences)
    groups = [phones for phones in map(split_phones, ipa.split()) if phones]
    words = [w for w in text.split() if re.search(r"\w", w)]
    pairs = zip(words, groups)
    if len(words) != len(groups) or "-" in text:
        pairs = _match(words, groups)
    result = [{"text": word, "phones": phones} for word, phones in pairs]
    for word in result:
        if word["phones"][-1:] == ["ɲ"] and re.search("ings?$", _letters(word["text"])):
            word["phones"] = [*word["phones"][:-1], "ŋ"]  # parking
    return result


def _same(phone: str) -> str:
    return SAME.get(phone, phone)


def _status(expected: str, heard: str) -> str:
    a, b = _same(expected), _same(heard)
    if a == b:
        return "good"
    return "close" if {a, b} in CLOSE else "wrong"


def _is_vowel(phone: str) -> bool:
    return _same(phone)[0] in VOWELS


def _makes_a_syllable(phone: str) -> bool:
    """Not the y sound at the end of "soleil"."""
    return phone[0] in VOWELS or phone[0] in "œə"


def _stands_for(phone: str, heard: str | None) -> bool:
    """Whether this sound was said for the right one. A vowel for a consonant only means that it was not recognised."""
    if not heard or heard not in TIPS and heard not in ("h", "θ", "ð"):
        return False
    if phone == "j" and _makes_a_syllable(heard):
        return heard in "iyue"
    return phone in "jwɥ" or heard in "jwɥnm" or _is_vowel(phone) == _is_vowel(heard)


@lru_cache(maxsize=5_000)
def _swap_cost(expected: str, heard: str) -> float:
    status = _status(expected, heard)
    if {_same(expected), _same(heard)} == {"y", "u"}:
        return 0.8  # the most common mistake of all
    if {expected, heard} == {"i", "j"}:
        return 0.05  # "fi" for "fille": the "i" was said, and the "y" is missing
    if status == "wrong":
        # Pair vowels with vowels first, so that mistakes line up sensibly.
        if _is_vowel(expected) != _is_vowel(heard):
            return 1.6
        if _BUZZ.get(expected) == heard or _BUZZ.get(heard) == expected:
            return 0.9  # "bends" for "prends": the "b" stands for the "p", not for the lost "r"
        return 0.9 if _is_vowel(expected) else 1
    return {"good": 0, "close": 0.5}[status]


def _skip_cost(phone: str, silent_e: float = 0.1) -> float:
    return silent_e if phone == "ə" else 1  # a silent e may be said or dropped


def align(expected: list[str], heard: list[str]) -> list[tuple[str | None, str | None]]:
    """Pair expected and heard sounds at the lowest total cost (edit distance)."""
    rows, cols = len(expected), len(heard)
    cost = [[0.0] * (cols + 1) for _ in range(rows + 1)]
    for i in range(1, rows + 1):
        cost[i][0] = cost[i - 1][0] + _skip_cost(expected[i - 1])
    for j in range(1, cols + 1):
        cost[0][j] = cost[0][j - 1] + _skip_cost(heard[j - 1], 0.2)
    for i in range(1, rows + 1):
        for j in range(1, cols + 1):
            cost[i][j] = min(
                cost[i - 1][j - 1] + _swap_cost(expected[i - 1], heard[j - 1]),
                cost[i - 1][j] + _skip_cost(expected[i - 1]),
                cost[i][j - 1] + _skip_cost(heard[j - 1], 0.2),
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
    best = max(results, key=lambda result: result["score"])
    marks = [mark for word in best["words"] for mark in word["phones"]]
    is_said = best["score"] >= 25 or all(mark["status"] == "good" for mark in marks)  # and not another phrase
    best["too_long"] = is_said and len(best["extras"]) >= max(2, 0.75 * len(marks))  # said twice, or with other words
    if best["too_long"]:
        best["tips"] = [
            {
                "phone": "",
                "what": "I heard more than the phrase.",
                "advice": "Say it once.",
                "wrong": "",
                "right": "",
                "unsure": False,
            }
        ]
    return best


# Mistakes that the recogniser tends to write as if the sound was right. Many others were tried (tools/train_second_look.py):
# they found nothing in tests/mistakes.csv once they were strict enough for French speakers.
_LIKELY = {"y": "i", "o": "u", "ɛ̃": "im", "z": "s", "ʒ": "dʒ", "ʃ": "tʃ"}
_ADDED = {"vowel": "t", "consonant": "n", "end": "tszn"}  # silent letters that are said, by what follows the word


def doubts(text: str, heard: list[str]) -> list[tuple[str, int, int, list[str]]]:
    """Places where something else may have been said than what the recogniser wrote.

    Each has a name, the places in the heard sounds where it starts and ends, and what may have been said there.
    Where the recogniser wrote a mistake, that is the expected sound ("another sound", "missing or extra").
    Where all is right, it is a mistake that learners often make: another sound ("z>s"), a silent letter or a
    glide that is added, or a link that is left out. The last two are named after what follows: "+t vowel", "-t vowel".
    """
    words = assess(text, " ".join(heard))["words"]
    expected = [(mark["phone"], w, i) for w, word in enumerate(words) for i, mark in enumerate(word["phones"])]
    found, places, right = [], {}, []
    remaining = iter(expected)
    for want, got in align([phone for phone, _, _ in expected], heard):
        here = len(right)
        if want is not None:
            places[next(remaining)[1:]] = here
        if got is not None:
            right.append(want is not None and _status(want, got) != "wrong")
        if want != got:
            name = "another sound" if want and got else "missing or extra"
            found.append((name, here, len(right), [want] if want else []))
    if sum(right) < 0.8 * len(expected):
        return found  # too much is different to look for small mistakes

    # The recogniser writes the two vowels of "café et" as one, so that is no gap.
    gaps = [i for _, i, end, said in found if i == end and said not in (heard[i - 1 : i], heard[i : i + 1])]
    mistakes = []

    def add(name: str, start: int, end: int, said: list[str]):
        around = [i for i in (start - 2, start - 1, end, end + 1) if 0 <= i < len(right)]
        if all(right[i] for i in around) and not any(start - 1 <= gap <= end + 1 for gap in gaps):
            mistakes.append((name, start, end, said))

    for phone, w, i in expected:
        here = places[w, i]
        if phone in _LIKELY and heard[here : here + 1] == [phone] and right[here]:
            said = split_phones(_LIKELY[phone])
            add(f"{phone}>{_LIKELY[phone]}", here, here + 1, said)
    for w, word in enumerate(words):
        if not word["phones"]:
            continue
        after = next((other["phones"][0]["phone"] for other in words[w + 1 :] if other["phones"]), None)
        follows = "end" if after is None else "vowel" if _is_vowel(after) else "consonant"
        last, letters = word["phones"][-1]["phone"], _letters(word["text"])
        here = places[w, len(word["phones"]) - 1]
        if _is_vowel(last):
            written = letters[-2:] if letters[-1:] in ("s", "x") else letters[-1:]
            sounds = [sound for sound in _ADDED[follows] if set(written) & set(_SILENT.get(sound, sound))]
            if _is_name(words, w):
                sounds = []  # the "z" of Saint-Tropez is silent, but not that of every name
            for sound in sounds + ["j", "w"] * (follows == "vowel"):
                add(f"+{sound} {follows}", here + 1, here + 1, [sound])
        elif follows == "vowel" and last == "t" and heard[here : here + 1] == ["t"]:
            if len(word["phones"]) > 1 and _is_vowel(word["phones"][-2]["phone"]):
                add("-t vowel", here, here + 1, [])
    return found + mistakes


# When a lesson has several mistakes to choose from, these sounds come last: the recogniser
# marked them more often than others on 904 recordings of French volunteers.
UNSURE = {"y", "ø", "ɔ", "ɛ̃", "œ̃", "ɑ̃", "ʃ", "ɲ"}


_UNHEARD = re.compile(  # the recogniser cannot write these well, such as the "é" of the letter names
    r"\b(?:jobs?|week-ends?|foot(?:ball)?|managers?|brunchs?|reims|(?:sept|non)ante|(?-i:SNCF|CDI|CV|RER|SMS|DRH|GSM))\b",
    re.IGNORECASE,
)


def is_foreign(word: dict) -> bool:
    """espeak read this word as English, or the recogniser cannot write it, so its sounds cannot be judged."""
    return bool(_UNHEARD.search(word["text"])) or any(phone not in TIPS for phone in word["phones"])


def compare(words: list[dict], heard_ipa: str) -> dict:
    """Score an attempt, mark every expected sound, and explain the main mistake."""
    expected = [(phone, word, i) for word, w in enumerate(words) for i, phone in enumerate(w["phones"])]
    heard = split_phones(heard_ipa)

    marks, extras, steps = [], [], []  # the steps are both, in the order in which they were said
    position = 0  # in the heard sounds
    pairs = align([phone for phone, _, _ in expected], heard)
    belongs = [want is not None for want, got in pairs if got is not None]  # for every heard sound
    for number, (want, got) in enumerate(pairs):
        if got is not None:
            position += 1
        if want is None:
            # A sound heard twice in a row was only held longer.
            around = [i for i in (position - 2, position) if 0 <= i < len(heard) and belongs[i]]
            neighbours = [heard[i] for i in around]
            # crier: /kʁie/ or /kʁije/, neuf ans: /nœfvɑ̃/
            held = any(got == other or {got, other} in GLIDES or (got, other) == ("f", "v") for other in neighbours)
            here = len(marks)
            near = {expected[i][1] for i in (here - 1, here) if 0 <= i < len(expected)}
            if (
                any(is_foreign(words[word]) for word in near)
                or (got == "e" and any("-t-" in words[word]["text"] for word in near))  # où va-t-on
                or _adds_own_link(words, expected, here, got)
                or _fills_a_gap(words, expected, here, got)
            ):
                continue
            followed_by_vowel = position < len(heard) and _is_vowel(heard[position])
            if got in ("ø", "œ") and _is_a_silent_e(words, expected, here):
                continue  # samedi, said with its "e"
            if got == "s" and any(_letters(words[word]["text"]) == "chais" for word in near):
                continue  # ch'sais pas
            if _puts_it_back(words, expected, here, got):
                continue
            if held or (got == "ə" and not (followed_by_vowel and _breaks_elision(words, expected, here))):
                continue
            extras.append({"phone": got, **_explain_extra(words, expected, here, got)})
            steps.append((extras[-1], here))
            continue
        _, word, i = expected[len(marks)]
        status = _status(want, got) if got else "missing"
        skipped = want == "ə" or (want == "i" and _swallows_its_y(words, word))
        following = expected[len(marks) + 1][0] if len(marks) + 1 < len(expected) else None
        # The recogniser writes "eu une" with a single "u", and "roses sont" with a single "s".
        if following and len(marks) + 2 < len(expected) and pairs[number + 1][1] is None:
            if following == "ə" or _link(words, *expected[len(marks) + 1][1:]) == "optional":
                following = expected[len(marks) + 2][0]  # c'soir: a single "s", grand | en photo: a single "an"
        if want == "ə" and following and _is_vowel(following) and _needs_its_e(words, word):
            skipped = False  # le hasard, not l'hasard
        merged = (
            (want, following) == ("a", "ɑ̃")
            or want in (following, _BUZZ.get(following))
            or (marks and marks[-1]["heard"] and want == marks[-1]["phone"])
        )
        if not got and (merged or skipped or _link(words, word, i) == "optional"):
            status = "good"
        if is_foreign(words[word]):
            marks.append({"phone": want, "heard": got, "status": "", "unsure": False})
            steps.append((marks[-1], len(marks) - 1))
            continue
        if got and _BUZZ.get(want) == got and position < len(heard) and heard[position] in _BUZZ.values():
            status = "good"  # Nantes vendredi: the "t" takes the voice of the "v"
        if _BUZZ.get(got) == want and position < len(heard) and heard[position] in _BUZZ:
            status = "good"  # absent: "apsent", tout de suite: "toutsuite"
        if got in ("l", "ʁ") and _link(words, word, i) == "optional" and words[word]["text"].lower() != "cent":
            status = "good"  # c'est | une amie: the recogniser fills the gap, as in _fills_a_gap()
        if (want, got) == ("z", "t") and _link(words, word, i) == "optional":
            status = "good"  # pris | une: another way to fill the gap
        if (
            want == "ə"
            and i == len(words[word]["phones"]) - 1
            and word + 1 < len(words)
            and is_foreign(words[word + 1])
        ):
            status = "good"  # ce week-end
        if (want, got) == ("e", "ə") and _letters(words[word]["text"]) == "café":
            if i == len(words[word]["phones"]) - 1:
                status = "good"  # je bois un café: the recogniser often writes the last "é" as "e"
        if (
            got is None
            and _is_vowel(want)
            and words[word]["phones"][i + 1 :] in ([], ["z"])
            and _next_word(words, word) == "un"
            and sum(map(_makes_a_syllable, words[word]["phones"])) == 1  # but not "il a donne un livre"
        ):
            after = next((g for w, g in pairs[number + 1 :] if w and _is_nasal(w)), None)
            if after and _is_nasal(after):
                status = "good"  # j'ai un frère: the recogniser joins the two vowels
        if (want, got) == ("u", "o") and word == len(words) - 1 and _letters(words[word]["text"]) == "où":
            status = "good"  # tu habites où ?: the recogniser often writes "o" at the end
        if (want, got) == ("w", "ɥ") and _letters(words[word]["text"]) == "oui":
            status = "good"
        if want == "y" and got in ("w", "u") and _letters(words[word]["text"]) == "juin":
            status = "good"  # common, and not a mistake
        if (want, got) == ("ʃ", "ʒ") and _letters(words[word]["text"]) == "chais":
            status = "good"  # j'sais
        if (want, got) == ("ʃ", "s") and _letters(words[word]["text"]) == "chais":
            status = "close"  # "ch" and "s" have become one sound here, and correct voices were corrected
        if (want, got) == ("y", "w") and _letters(words[word]["text"]).replace("’", "'") in ("juillet", "aujourd'hui"):
            status = "close"
        if (want, got) == ("n", "ɲ") and _letters(words[word]["text"]).replace("’", "'") == "n'y":
            status = "good"  # il n'y a: "il nya"
        if (want, got) == ("s", "z") and _letters(words[word]["text"]).endswith(("sme", "smes")):
            status = "good"  # tourisme
        if want == "j" and got is None and marks and marks[-1]["heard"] == "i":
            before_consonant = following is not None and not _is_vowel(following)
            if before_consonant or _letters(words[word]["text"]).startswith("gentille"):
                status = "good"  # ma fille travaille: the recogniser often loses this y
        if want == "ŋ" and got == "n":
            status = "good"  # the recogniser hardly knows this sound
        if want == "l" and got is None and following and (not _is_vowel(following) or _next_word(words, word) == "y"):
            if _letters(words[word]["text"]) in ("il", "ils", "qu'il", "qu'ils", "s'il"):
                status = "good"  # i' fait froid
        if got is None and _drops_its_end(words, word, i):
            status = "good"  # une aut' table
        after = pairs[number + 1 : number + 3]
        if got is None and len(after) == 2 and after[0] in (("ʁ", None), ("l", None)) and after[1][1]:
            if after[1][0] in (want, _BUZZ.get(want)) and _drops_its_end(words, word, i + 1):
                status = "good"  # aut' table, with a single "t"
        if status == "close" and _both_are_french(_letters(words[word]["text"]), words[word]["phones"], i, got):
            status = "good"
        said_e = pairs[number + 1 : number + 2] and pairs[number + 1][0] == "ə" and pairs[number + 1][1]
        if (want, got) == ("ʒ", "ʃ") and not said_e and _loses_its_voice(words, word):
            status = "good"
        said = "".join(g or "" for w, g in pairs[max(0, number - 4) : number + 1])
        if want == "s" and not got and i == 0 and said.endswith("ʃ") and _follows_je_ne(words, word):
            status = "good"  # chuis pas, chais pas: only the "ne" is missing
        mark = {
            "phone": want,
            "heard": got,
            "status": status,
            "unsure": want in UNSURE and (want, got) != ("y", "u"),
            "name": _is_name(words, word),
        }
        if status != "good":
            mark |= _explain(words, word, i, got)
        steps.append((mark, len(marks)))
        marks.append(mark)

    first = _first(marks, extras)  # before the texts are made to fit the letters, so that they cannot change it
    _show(words, expected, steps)
    foreign = [_plain(word) for word in words if is_foreign(word)]
    judged = sum(m["status"] != "" for m in marks)
    points = sum({"good": 1, "close": 0.5}.get(m["status"], 0) for m in marks)
    remaining = iter(marks)
    return {
        "score": round(100 * points / max(1, judged + len(extras))),
        "unchecked": foreign,  # words that the app cannot judge
        "heard": "".join(heard),
        "extras": extras,
        "words": [{"text": w["text"], "phones": [next(remaining) for _ in w["phones"]]} for w in words],
        "tips": [
            {key: first[key] for key in ("phone", "what", "advice", "wrong", "right")}
            | {"unsure": _is_often_imagined(first)}
        ]
        if first
        else [],
    }


# Feedback in plain words. "what" says what was heard, "advice" says what to do next,
# and "special" means that this advice fits better than the general one of a lesson.

_BUZZ = {"p": "b", "t": "d", "k": "ɡ", "f": "v", "s": "z", "ʃ": "ʒ"}  # without voice, with voice
_BETTER = {  # advice for one particular mistake: (expected, heard)
    **{
        (quiet, loud): "Do not use your voice for this one letter. Your throat should not buzz here."
        for quiet, loud in _BUZZ.items()
    },
    **{(loud, quiet): "Use your voice. Your throat should buzz." for quiet, loud in _BUZZ.items()},
    ("v", "w"): "Put your top teeth on your bottom lip. Do not round your lips.",
    ("v", "b"): "Put your top teeth on your bottom lip, and let it buzz. Your lips must not close.",
    ("b", "v"): "Close both lips fully, then open them. Your teeth do not touch your lip.",
    ("b", "m"): "Close your lips and keep the air out of your nose, with no “m” first.",
    ("d", "n"): "Keep the air out of your nose, with no “n” first.",
    ("ʒ", "z"): "Pull your tongue back and push your lips forward. Keep your voice on.",
    ("ʒ", "s"): "Pull your tongue back and push your lips forward. Keep your voice on.",
    ("ʃ", "s"): "Pull your tongue back and push your lips forward.",
    ("s", "ʃ"): "Bring your tongue forward, behind your teeth, and do not push your lips out.",
    ("u", "y"): "Your lips are right. Pull your tongue back.",
    ("y", "i"): "Your tongue is right. Now make a small circle with your lips.",
    ("ɑ̃", "ɔ̃"): "Open your mouth and relax your lips. Then say “ah” through your nose, with no “n” at the end.",
    ("p", "f"): "Close both lips, then open them. Your teeth do not touch your lip.",
    ("ɡ", "ʁ"): "Stop the air fully with the back of your tongue, then open.",
    ("e", "ɛ"): "Close your mouth a little more than for “è”, and do not move it.",
    ("e", "ə"): "Spread your lips, as in a smile, and do not move them.",
    ("e", "i"): "Open your mouth a little more than for “i”, and do not move it.",
    ("o", "u"): "Keep your lips round, but open your mouth a little more than for “ou”, and do not move it.",
    ("ɔ", "u"): "Keep your lips round, but open your mouth clearly more than for “ou”.",
    ("ɛ", "a"): "Close your mouth a little.",
    ("ɛ", "i"): "Open your mouth more, as for the “e” in “bed”.",
    ("d", "ʒ"): "Say a clean “d”, with no “j” after it. Go straight to the next sound.",
    ("t", "ʃ"): "Say a clean “t”, with no “ch” after it. Go straight to the next sound.",
}
_LETTERS = {"k": "k", "w": "w", "θ": "th", "ð": "th"}  # where the example of TIPS is spelled differently
_SILENT = {"t": "td", "d": "d", "s": "sxz", "z": "sxz", "p": "p", "ʁ": "r", "k": "cgk", "ɡ": "g", "l": "l", "f": "f"}
_STARTS_WITH_VOWEL = re.compile("[aeiouyhàâäéèêëîïôöûüœæ]", re.IGNORECASE)
# After these words the link is a must. After others, such as "est" or "pas", French speakers may leave it out.
_ADJECTIVES = set(  # before a noun
    "autres petit petits petites grand grands grandes gros bons bonnes beaux belles vieux jeunes jœunes nouveaux nouvelles "
    "premiers premières derniers dernières mauvais mauvaises chers chères mêmes différents différentes".split()
)
_MUST_LINK = _ADJECTIVES | set(
    "les des ces mes tes ses nos vos leurs aux nous vous ils elles deux trois six dix vingt quelques plusieurs "
    "certains quels quelles chez dans sans sous en très quand tout certaines toutes".split()
)
_NO_LINK_NEEDED = set("et ou à au aux aussi ici avec".split())  # beaux et grands, chez nous à Paris
_ONE_THING = set("un le mon ton son ce du au".split())
_NOT_COUNTED = set("avril août octobre encore aujourd'hui en après avant hier".split())
_PREPOSITIONS = set("avec chez pour sans entre de à contre sur devant derrière".split())
_AFTER_LE = set("aime arrive attend écoute entend essaie habite oublie est a avait était".split())
_NUMBERS_WITHOUT_Z = set("quatre cinq sept huit neuf vingt cent mille".split())  # quatre-z-enfants
_VERBS_IN_T = set(  # ce serait une bonne idée, Marie le fait encore
    "sont serait seraient était étaient doit doivent peut pourrait fait faisait met dit disait prend voit veut".split()
)
_BEFORE_NOUNS = set(  # un court instant
    "brillant charmant court important puissant saint étonnant méchant récent différent éminent fort".split()
)
_VERBS = set("est ont a avait avaient était étaient".split())  # les autres ont faim


def _letters(word: str) -> str:
    return re.sub(r"[^\w'’-]", "", word).lower()


def _plain(word: dict) -> str:
    return word["text"].strip(' .,;:!?…«»"()')


def _letter(phone: str) -> str:
    phone = phone if phone in TIPS else SAME.get(phone, phone)
    return _LETTERS.get(phone) or TIPS.get(phone, (phone,))[0].split(" in ")[0]


def _sound(phone: str, text: str) -> str:
    """'“ou” as in “vous”', but only '“ou”' when the word itself is "vous"."""
    if phone not in TIPS:
        return f"“{_letter(phone)}”"
    letters, example = TIPS[phone][0].split(" in ")
    if example == f"“{text.lower()}”":
        return f"“{letters}”"
    return f"“{letters}” as in {example}"


def _is_nasal(phone: str) -> bool:
    return phone.endswith("\u0303")


def _next_word(words: list[dict], word: int) -> str:
    return _letters(words[word + 1]["text"]) if word + 1 < len(words) else ""


def _drops_its_end(words: list[dict], word: int, i: int) -> bool:
    """Whether this is the "r" or "l" of "autre jour" or "table ronde", which people often leave out."""
    phones = words[word]["phones"]
    if (
        not 0 < i < len(phones)
        or phones[i] not in ("l", "ʁ")
        or phones[i + 1 :] not in ([], ["ə"])
        or word + 1 == len(words)
    ):
        return False
    ends = re.search("(?:[bcdfgptv]|ch|qu)[lr]e(?:s|nt)?$", _letters(words[word]["text"]))
    return bool(ends) and not _is_vowel(phones[i - 1]) and not _is_vowel(words[word + 1]["phones"][0])


def _link(words: list[dict], word: int, i: int) -> str | None:
    """Whether this sound is a liaison: the z of "les amis" is a "must", that of "pas encore" is "optional"."""
    phones, text = words[word]["phones"], re.split("['’]", _letters(words[word]["text"]))[-1]  # qu'elles: elles
    if i < len(phones) - 1 or i == 0 or word == len(words) - 1:
        return None
    following = _letters(words[word + 1]["text"])
    if not _STARTS_WITH_VOWEL.match(following) or text in ("sept", "huit"):  # their "t" is always said
        return None
    if phones[i] != phones[i - 1] and _sounds(text)[-1:] == [phones[i]] and text not in ("six", "dix"):
        return None  # ils partent à midi: this "t" belongs to the word
    if text in ("un", "aucun") and following in _NO_LINK_NEEDED | _NOT_COUNTED | {"est", "a"}:
        return "optional"  # j'en veux un aussi, le vingt et un avril
    if phones[i] == "n" and text.endswith("n") and _is_nasal(phones[i - 1]):
        return "must" if text in ("un", "mon", "ton", "son", "on", "en", "aucun") else "optional"
    if text in ("beaucoup", "trop") and phones[i] == "p":
        return "optional"
    if phones[i] == "z" and following in ("euro", "euros"):
        return "optional"  # the recogniser often misses this one
    if text in _ADJECTIVES | {"deux", "trois", "six", "dix"} and following in _NOT_COUNTED:
        return "optional"  # le deux avril, j'en veux deux encore, il fait mauvais aujourd'hui
    if not (phones[i] == "z" and text.endswith(("s", "x", "z")) or phones[i] == "t" and text.endswith(("t", "d"))):
        return None
    before = _letters(words[word - 1]["text"]) if word else ""
    if text in ("nous", "vous") and before in _PREPOSITIONS:
        return "optional"  # chez nous aussi
    if text == "chez" and following not in ("eux", "elle", "elles", "un", "une"):
        return "optional"  # chez Anna
    if text == "quand" and not re.match("(ils?|elles?|on|une?|est-ce)( |-|$)", words[word + 1]["text"].lower()):
        return "optional"  # quand arrives-tu
    if before == "le" and following in _AFTER_LE:
        return "optional"  # le petit aime sa mère
    before_verb = text in ("nous", "vous", "ils", "elles")
    verb = following in _VERBS or following.endswith("ent") and text.endswith(("s", "x"))  # les jeunes aiment
    if following in _NO_LINK_NEEDED or (verb and not before_verb):
        return "optional"
    return "must" if text in _MUST_LINK else "optional"


def _blocks_the_link(word: str) -> bool:
    """Whether this word starts like "haricot", and not like "habiter"."""
    word = _letters(word)
    return word.startswith("h") and _sounds(spellings(f"les {word}")[0])[2:3] != ["z"]


def _needs_its_e(words: list[dict], word: int) -> bool:
    """The "e" of "le" in "le haricot" and "le onze": it is never dropped before a vowel sound."""
    text, following = _letters(words[word]["text"]), "".join(w["text"] for w in words[word + 1 : word + 2])
    return text in ("le", "ce", "de", "que") and re.match("h(?!ui)|onz", following) is not None


def _adds_own_link(words: list[dict], expected: list[tuple], here: int, heard: str) -> bool:
    """Whether the "t" of "il doit arriver" was said: a link that is optional, so espeak leaves it out."""
    if not 0 < here < len(expected) or expected[here - 1][1] == expected[here][1]:
        return False
    text, following = _letters(words[expected[here - 1][1]]["text"]), _letters(words[expected[here][1]]["text"])
    first = max(0, expected[here - 1][1] - 2)
    *subject, before = [""] + [_letters(word["text"]) for word in words[first : expected[here - 1][1]]]
    if heard == "z" and following in ("et", "ont") and before not in _ONE_THING and text.endswith(("s", "x")):
        return True  # les gens ont peur, amis et ennemis
    if heard == "z" and before in _ONE_THING and text.endswith(("s", "x")):
        return True  # le repas est: the recogniser writes this "z" when nobody said it
    if (
        before in _ONE_THING
        and text not in _VERBS_IN_T | _BEFORE_NOUNS
        and subject[-1:]
        not in (
            ["je"],
            ["tu"],
            ["il"],
            ["elle"],
            ["on"],
            ["nous"],
            ["vous"],
            ["ne"],
        )
    ):
        return False  # never after a singular noun, as in "le chat aime", but after a verb, as in "je le dis à"
    ending = {"z": ("s", "x", "z"), "t": ("t", "d", "s")}.get(heard)
    linked = re.match(_LINKED, following) or following in (_NO_LINK_NEEDED | {"un", "une", "en", "y"}) - {"et", "ou"}
    linked = linked or f"{text} {following}" in ("tout ou", "deux ou", "trois ou", "tôt ou", "nuit et")
    return bool(ending and text.endswith(ending) and text != "et" and linked)


def _fills_a_gap(words: list[dict], expected: list[tuple], here: int, heard: str) -> bool:
    """The recogniser often writes a consonant between two vowels that meet: "vie est" as "ville est"."""
    if not 0 < here < len(expected) or expected[here - 1][1] == expected[here][1]:
        return False
    before, after = expected[here - 1][0], expected[here][0]
    previous = _letters(words[expected[here - 1][1]]["text"])
    if heard == "z" and _is_vowel(after) and previous[-1] not in "sxz" and previous not in _NUMBERS_WITHOUT_Z:
        return True  # it writes "lire une" as "lire-z-une"
    if heard == "l" and _is_nasal(before) and _makes_a_syllable(after):
        return True  # mon cousin étudie
    if not (_makes_a_syllable(before) and _makes_a_syllable(after)) or _is_nasal(before):
        return False
    noise = ("l", "ʁ", "z") if before == "i" else ("l", "ʁ")
    return heard in noise and previous[-1] in "aeiouyàâéèêîôùû"


def _explain(words: list[dict], word: int, i: int, heard: str | None) -> dict:
    """What went wrong with an expected sound."""
    phones, text = words[word]["phones"], _plain(words[word])
    phone, special, first, pair = phones[i], None, False, None
    added_t = phone == "e" and text.lower() == "et" and heard in ("t", "d")
    added_t = added_t and _STARTS_WITH_VOWEL.match(_next_word(words, word))
    heard = heard if heard in TIPS else SAME.get(heard, heard)  # the recogniser sometimes writes ɑ or ʊ
    heard = heard if _stands_for(phone, heard) else None
    if heard in ("l", "ʁ", "h") and _link(words, word, i):
        heard = None  # les | hôtels: the recogniser fills the gap, as in _fills_a_gap()
    place = f"In “{text}”"
    what = f"{place} I did not hear {_sound(phone, text)}."
    if heard:
        what = f"{place} I heard {_sound(heard, text)}. It should be {_sound(phone, text)}."
    if added_t:  # "thé et-t-un": the "é" is not lost, it runs into the one before
        following = _plain(words[word + 1])
        what, special = f"I heard “t” between “{text}” and “{following}”.", _NO_LINK
        pair = f"{text}‿t‿{following}", f"{text} | {following}"
    elif text.lower() == "un" and heard == "y":
        what, special, first = "This sounded like “une”. Here it is “un”.", TIPS[phone][1], True
        if phones[i + 1 : i + 2] == ["n"] and _link(words, word, i + 1) == "must":  # but not "un | aussi"
            following = _plain(words[word + 1])
            linked = re.sub("^h", "", following, flags=re.I)
            special = f"Say it like the “in” of “vin”, then start “{following}” with the “n”: “un n{linked}”."
    elif (
        _is_nasal(phone)
        and heard
        and not _is_nasal(heard)
        and phones[i + 1 : i + 2] == ["n"]
        and _link(words, word, i + 1)
    ):
        what = f"{place} I did not hear {_sound(phone, text)}. It sounded like a normal vowel."
        following = _plain(words[word + 1])
        special = f"Let the air go through your nose during the vowel, then start “{following}” with the “n”."
    elif _is_nasal(phone) and heard and not _is_nasal(heard):
        what = f"{place} I did not hear {_sound(phone, text)}. It sounded like a normal vowel or an “n”."
        special = "Hold the sound and let air out through your nose. Do not close your tongue or lips at the end."
        if (phone, heard) == ("ɛ̃", "i"):  # "important" as in English
            special = (
                "Say “è”, not “i”, and let air out through your nose. Do not close your tongue or lips at the end."
            )
    elif heard and _is_nasal(heard) and phones[i + 1 : i + 2] in (["n"], ["m"]) and not _is_nasal(phone):
        special = f"Keep the air out of your nose during the vowel, and say the “{phones[i + 1]}” clearly after it."
    elif phone == "ə" and text.lower() == "monsieur":
        special = "It is not said as it is written: say “meu-sieu”, with no “n” and no “r”."
    elif (
        (phone, heard) == ("s", "z")
        and i == 0
        and text.lower() == "sont"
        and word
        and _letters(words[word - 1]["text"]) in ("ils", "elles")
    ):
        they = _letters(words[word - 1]["text"])
        what = f"This sounded like “{they} ont” (they have). Here it is “{they} sont” (they are)."
        special = "Say a clean “sss”, with no buzz in your throat."
    elif (phone, heard) == ("z", "s") and text.lower() in ("ils", "elles") and _next_word(words, word) == "ont":
        they = text.lower()
        what = f"This sounded like “{they} sont” (they are). Here it is “{they} ont” (they have)."
        special = "Say “z”, with a buzz in your throat."
    elif phone in ("ø", "ə") and heard == "y":
        special = "Almost. Keep your lips round and open your mouth a little more."
    elif phone in ("ø", "ə") and heard in ("u", "o", "ɔ"):
        special = "Say “é” and hold it. Then only round your lips."
    elif phone == "œ" and heard in ("u", "o", "ɔ"):
        special = "Say “è” and hold it. Then only round your lips."
    elif phone == "ə" and not heard:
        what = f"I did not hear the “e” of “{text}”."
        special = f"Do not shorten “{text}” here. Say the “e”, then start “{_plain(words[word + 1])}”."
    elif phone == "n" and _link(words, word, i) and _letters(words[word + 1]["text"]).startswith("h"):
        following = _plain(words[word + 1])
        what = f"I did not hear the link between “{text}” and “{following}”."
        special = f"The “h” is never said. Start “{following}” with the “n”."
        pair = f"{text} | {following}", f"{text}‿n‿{following}"
    elif (phone, heard) == ("z", "s") and _link(words, word, i) == "optional":
        silent = "Here it is “z”" if text.lower().endswith(("six", "dix")) else "This letter is usually silent"
        what = f"I heard “s” at the end of “{text}”. {silent}."
        special = f"If you link it to “{_plain(words[word + 1])}”, say “z”."
        if text.lower() == "plus":
            what = "I heard “s” at the end of “plus”. Before a vowel it is “z”."
            special = f"Say “{_plain(words[word + 1])}” as if it started with “z”."
    elif _BUZZ.get(heard) == phone and i == len(phones) - 1:
        special = "Keep your voice on until the end of the sound. You should feel your throat buzz."
    elif not heard and _link(words, word, i):
        following = _plain(words[word + 1])
        what = f"I did not hear the link between “{text}” and “{following}”."
        special = f"Say them together, with no pause: “{_letter(phone)}” starts the second word."
        pair = f"{text} | {following}", f"{text}‿{_letter(phone)}‿{following}"
    elif not heard and i == len(phones) - 1 and i > 1 and not _is_vowel(phone) and not _letters(text).endswith("ent"):
        what = f"I did not hear {_sound(phone, text)} at the end of “{text}”."
        if re.search("[^aeiouyéèêœ]es?$", _letters(text)):
            special = f"The “e” at the end is there to make you say the “{_letter(phone)}”. {TIPS[phone][1]}"
    elif not heard and phone in "il" and _letters(text) in ("il", "ils") and _next_word(words, word) in ("y", "n'y"):
        what = "I did not hear “il”."
        special = "In everyday speech many people say “y a”, but this phrase has the full form."
        pair = "nothing", "il"
    elif not heard and phone in "il" and _letters(text) == "il" and _next_word(words, word) == "faut":
        what = "I did not hear “il”."
        special = "In everyday speech many people say only “faut”, but this phrase has the full form."
        pair = "nothing", "il"
    elif not heard and phone == "y" and text.lower() == "tu" and _STARTS_WITH_VOWEL.match(_next_word(words, word)):
        what, short = "I did not hear the “u” of “tu”.", f"t'{_next_word(words, word)}"
        special = f"In everyday speech many people say “{short}”, but this phrase has the full form."
        pair = short, f"tu {_next_word(words, word)}"
    elif not heard and phone == "n" and i == 0 and re.match(r"(ne$|n'(?!importe|est-ce))", _letters(text)):
        what = "I did not hear “ne”."
        special = "In everyday speech many people leave “ne” out, but it is part of this phrase."
        pair = "nothing", "ne"
    elif not heard and phone == "k" and i > 1 and text.lower().endswith("st-ce que"):
        what = f"I did not hear the “que” of “{text}”."
        special = "In everyday speech some people leave it out, but it is part of this phrase."
        pair = "nothing", "que"
    elif (phone, heard) == ("ɛ", "e") and re.search("ai(?:s|t|ent)$", _letters(text)):
        special = (
            "Open your mouth a little more. In the south of France many people say “é” here, and that is correct there."
        )
    elif not heard and _letters(text).endswith("ent") and i == len(phones) - 1 and not _is_vowel(phone):
        what = f"I did not hear “{_letter(phone)}” at the end of “{text}”."
        special = "Say this consonant clearly. The “-ent” after it is silent."
        first = True  # "ils prennent" said as "il prend" also has another vowel, but this is the point
    return {
        "what": what,
        "advice": special or _BETTER.get((phone, heard)) or TIPS[phone][1],
        "special": bool(special) or (phone, heard) in _BETTER,
        "first": first,
        "pair": pair,
    }


# What the page shows of a mistake: the letters in red ("at"), what was said ("wrong") and what is right.
# Sounds that are written together, such as "oi", are shown as one, and an added sound together with its neighbour.

# How a sound, or two sounds together, can be spelled.
_WRITTEN = {
    "a": "e(?=mm|nn)|[aàâ]",
    "e": "é|e[rz](?!\\w)|ai|a(?=y)|et|es$|e",
    "ɛ": "è|ê|aî|ai|a(?=y)|e(?=il)|ei|ë|(?<!^c)et$|e",
    "i": "[iîïy]",
    "o": "eau|au|ô|o",
    "ɔ": "o|au|u(?=m)",
    "u": "ao[uû]|o[uùû]",
    "y": "[uû]|eu",
    "ø": "œu|eu|ue|œ",
    "œ": "œu|eu|ue|œ",
    "ə": "e|(?<=m)on(?=s)",
    "ɑ̃": "[ae][nm]",
    "ɛ̃": "(?:ai|ei|[iye])[nm]",
    "œ̃": "u[nm]",
    "ɔ̃": "o[nm]",
    "ʁ": "rr?",
    "ʒ": "j|g",
    "ʃ": "ch",
    "ɲ": "gn|ni",
    "ŋ": "ng",
    "ɥ": "u",
    "j": "ill|ll|il|[iïy]",
    "w": "ou|w",
    "l": "ll?",
    "p": "pp?",
    "t": "tt?|d$",
    "k": "qu|c(?=c[eiyéè])|cc?|k|q",
    "b": "bb?",
    "d": "dd?",
    "ɡ": "gu(?=[eiéè])|g(?=g[eéè])|gg?",
    "f": "ff?|ph",
    "v": "v|f$|w",
    "s": "ss|sc(?=[ei])|ç|c|x|t(?=i)|s",
    "z": "z|s|x",
    "m": "mm?",
    "n": "nn?",
    "wa": "o[iîy]",
    "wɛ̃": "oin",
    "yi": "u[iî]",
    "ɥi": "u[iî]",
    "ks": "x",
    "ɡz": "x",
}
_OFTEN_SILENT = set("ehstxdpz")
# The letters that a sound reads aloud when they should be silent.
_LETTER_OF = _SILENT | {
    "n": "n",
    "m": "m",
    "b": "b",
    "h": "h",
    "i": "i",
    "e": "e",
    "ɛ": "e",
}
_ENDING = ("ɑ̃", "e", "ɛ", "n", "t")  # how people say the "-ent" of a verb


@lru_cache(maxsize=2_000)
def _places(text: str, phones: tuple[str, ...]) -> list[tuple[int, int] | None]:
    """Where each sound of a word is written: the way from left to right that leaves out the fewest letters."""

    def left_out(start: int, end: int) -> float:
        return sum(0.2 if char in _OFTEN_SILENT or not char.isalpha() else 1 for char in text[start:end])

    best = [{0: (0, [])}, *({} for _ in phones)]  # for each number of sounds: end of the last letters -> (cost, places)
    for i in range(len(phones)):
        for end, (cost, places) in best[i].items():
            ways = [(i + 1, end, cost + 3, [None])]  # this sound is not found
            for count in (1, 2):
                spelling = _WRITTEN.get("".join(phones[i : i + count]), "(?!)")
                for match in re.finditer(f"(?=({spelling}))", text) if i + count <= len(phones) else ():
                    if match.start() >= end:
                        ways.append(
                            (i + count, match.end(1), cost + left_out(end, match.start()), [match.span(1)] * count)
                        )
            for sounds, new_end, total, more in ways:
                if new_end not in best[sounds] or total < best[sounds][new_end][0]:
                    best[sounds][new_end] = (total, places + more)
    return min((cost + left_out(end, len(text)), places) for end, (cost, places) in best[-1].items())[1]


def _span(word: dict) -> tuple[int, int]:
    """The word without the punctuation around it."""
    letters = [i for i, char in enumerate(word["text"]) if char.isalnum()]
    return (letters[0], letters[-1] + 1) if letters else (0, len(word["text"]))


def _place(words: list[dict], word: int, i: int) -> tuple[int, int] | None:
    start, end = _span(words[word])
    found = _places(words[word]["text"][start:end].lower(), tuple(words[word]["phones"]))[i]
    if not found and i and i == len(words[word]["phones"]) - 1:
        return end - 1, end  # the "n" of "mon ami", which is also in "on"
    return found and (start + found[0], start + found[1])


def _show(words: list[dict], expected: list[tuple], steps: list[tuple[dict, int]]) -> None:
    """Complete every mistake with what the page shows of it. A step is a mark or an extra, and an expected sound."""
    for unit in _units(words, expected, steps):
        mistakes = [item for item, _ in unit if "what" in item]
        shown = _show_unit(words, expected, unit) if mistakes else {}
        for item in mistakes:
            item |= shown
            item |= _say_better(words, expected, unit, item)
        for item in mistakes:
            del item["pair"]
            item.pop("joins", None)


def _is_extra(item: dict) -> bool:
    return "status" not in item


def _units(words: list[dict], expected: list[tuple], steps: list[tuple[dict, int]]) -> list[list[tuple[dict, int]]]:
    """The steps in groups that are shown as one."""
    units, waiting = [], []
    alone = [step for step in steps if step[0].get("pair")]  # a link, or a small word that is missing
    others = [step for step in steps if not step[0].get("pair")]
    marks = {here: item for item, here in others if not _is_extra(item)}
    # Added sounds one after the other stay together: the "ks" of "prix".
    for added, group in itertools.groupby(others, key=lambda step: _is_extra(step[0]) and step[1] + 1):
        group = list(group)
        while added and group:
            count = 1 if group[0][0]["joins"] == "before" else len(group)  # the "n" of "an + n", but not a "t" after it
            now, group = group[:count], group[count:]
            side = _side(words, expected, marks, [item for item, _ in now], now[0][1])
            if side == "before":
                units[-1] += now
            elif side == "after":
                waiting += now
            else:
                units.append(now)
        for item, here in group:
            if units and here - 1 in marks and _is_one(words, expected, marks, here - 1):
                units[-1] += [*waiting, (item, here)]
            else:
                units.append([*waiting, (item, here)])
            waiting = []
    return units + [[step] for step in alone]


def _is_one(words: list[dict], expected: list[tuple], marks: dict[int, dict], here: int) -> bool:
    """Whether this sound and the next are shown as one: "oi", "une", and the "onn" of "bonne" when it was like "bon"."""
    phone, word, i = expected[here]
    if expected[here + 1][1] != word:
        return False
    place, heard = _place(words, word, i), marks[here]["heard"] or ""
    if place and place == _place(words, word, i + 1) and not _is_nasal(phone):
        return True
    if phone == "œ̃" and _same(heard) == "y" or phone == "y" and _is_nasal(heard):
        return expected[here + 1][0] == "n"
    through_the_nose = not _is_nasal(phone) and _is_nasal(heard)
    return through_the_nose and expected[here + 1][0] in ("n", "m") and not marks[here + 1]["heard"]


# "mb" for "b" and "tch" for "ch"; "éy" for "é" and "tch" for "t".
_BEFORE_IT = {
    "m": "pb",
    "n": "tdkɡ",
    "ŋ": "kɡ",
    "ɲ": "ɡɲ",
    "ɡ": "ɲ",
    "t": "ʃʒ",
    "d": "ʒʃ",
}
_AFTER_IT = {"j": "eɛi", "w": "oɔu", "ʃ": "td", "ʒ": "td"}


def _side(words: list[dict], expected: list[tuple], marks: dict[int, dict], added: list[dict], here: int) -> str:
    """Whether added sounds are shown with the sound "before" or "after" them, or are a letter that is "silent"."""
    before = expected[here - 1][0] if here - 1 in marks else ""
    after = expected[here][0] if here in marks else ""
    first, last = added[0]["phone"], added[-1]["phone"]
    said = before and (marks[here - 1]["heard"] or before)
    if said and said in _AFTER_IT.get(first, "") and first in "jw":
        return "before"
    joins = next((item["joins"] for item in added if item["joins"]), None)
    if joins == "before" and before or joins == "after" and after:
        return joins
    if _silent_letters(words, expected, [item["phone"] for item in added], here):
        return "silent"
    if after and after in _BEFORE_IT.get(last, ""):
        return "after"
    if before and before in _AFTER_IT.get(first, ""):
        return "before"
    same_word = before and after and expected[here - 1][1] == expected[here][1]
    in_front = "y" if same_word and _place(words, *expected[here][1:]) == _place(words, *expected[here - 1][1:]) else ""
    if after and (last == "h" or _is_vowel(last) and _is_vowel(after) or same_word and after in "jwɥ" + in_front):
        return "after"
    return "before" if before else "after" if after else ""


def _silent_letters(words: list[dict], expected: list[tuple], sounds: list[str], here: int) -> tuple | None:
    """The word and the letters that these added sounds read aloud, when no other sound is written with them."""
    gaps = []
    before, after = (expected[i] if 0 <= i < len(expected) else None for i in (here - 1, here))
    ends = _place(words, *after[1:]) if after else None
    if before and (place := _place(words, *before[1:])):
        together = after and after[1] == before[1]
        if ends or not together:
            start = place[1] - (before[0] in ("e", "ɛ") and place[1] - place[0] > 1)  # the "r" of "manger"
            gaps.append((before[1], start, ends[0] if together else _span(words[before[1]])[1]))
    if ends and not (before and after[1] == before[1]):
        gaps.append((after[1], _span(words[after[1]])[0], ends[0]))
    for word, start, end in gaps:
        letters = "".join(f"[{_LETTER_OF[sound]}]" if sound in _LETTER_OF else "(?!)" for sound in sounds)
        if set(sounds) <= set(_ENDING):
            letters = f"ent$|{letters}"
        elif sounds in (["k", "s"], ["ɡ", "z"]):
            letters = "x"
        if match := re.search(letters, words[word]["text"][start:end].lower()):
            return word, [start + match.start(), start + match.end()]
    return None


def _show_unit(words: list[dict], expected: list[tuple], unit: list[tuple[dict, int]]) -> dict:
    item, here = unit[0]
    if item.get("pair"):
        return _show_pair(words, expected, item, here)
    marks = [(mark, *expected[i]) for mark, i in unit if not _is_extra(mark)]
    said = [sound for item, _ in unit if (sound := _said(item))]
    if not marks:
        found = _silent_letters(words, expected, said, here)
        word, at = found or (expected[max(0, here - 1)][1], None)
        wrong = "ent" if at and at[1] - at[0] == 3 and len(said) > 1 else _spell(said)
        right = "silent" if found else "nothing"
        return {"wrong": wrong, "right": right, "at": at or [*_span(words[word])], "word": word, "same": wrong + right}
    word = marks[0][2]
    places = [place for *_, i in marks if (place := _place(words, word, i))]
    at = [min(a for a, _ in places), max(b for _, b in places)] if places else [*_span(words[word])]
    wanted = [phone for _, phone, _, _ in marks]
    wrong, right = _names(said, wanted)
    same, letters = f"{wrong} → {right}", words[word]["text"][at[0] : at[1]].lower()
    if len(wanted) == 1 and _is_nasal(wanted[0]) and places and letters != right:
        right = f"{letters} ({right})"  # content: "en (an)"
    return {"wrong": wrong, "right": right, "at": at, "word": word, "same": same}


def _show_pair(words: list[dict], expected: list[tuple], item: dict, here: int) -> dict:
    """A link, or a small word that is missing, for which the explanation has said what to show."""
    wrong, right = item["pair"]
    is_link = "‿" in wrong + right
    word = expected[here - 1 if is_link and _is_extra(item) else here][1]
    start, end = _span(words[word])
    at = [end - 1, end] if is_link else [start, end]
    if not is_link and not _is_extra(item):
        letters = re.search(rf"\b{right}\b", words[word]["text"].lower())
        at = [*(letters.span() if letters else _place(words, *expected[here][1:]) or at)]
    return {"wrong": wrong, "right": right, "at": at, "word": word, "same": f"{wrong} → {right}"}


def _said(item: dict) -> str | None:
    """The sound that was heard, or the right one where the recogniser only writes it in another way."""
    if _is_extra(item):
        return item["phone"]
    heard = item["heard"] if item["heard"] in TIPS else SAME.get(item["heard"], item["heard"])
    if item["status"] in ("good", "") and (not heard or _is_vowel(item["phone"]) and heard not in "jw"):
        return item["phone"] if heard or item["phone"] != "ə" else None
    return heard if _stands_for(item["phone"], heard) else None


_NAMES = {  # where the letters of a sound do not say how it sounds, or the sound does not say how it is written
    "wa": "oi (wa)",
    "wɛ̃": "oin",
    "œ̃n": "un",
    "ks": "x (ks)",
    "ɡz": "x (gz)",
    "ɲ": "gn (ny)",
    "ə": "e (le)",
    "w": "ou",
}


def _names(said: list[str], wanted: list[str]) -> tuple[str, str]:
    """What was said and what is right, in letters."""
    if len(said) == len(wanted) == 1 and (
        {*said, *wanted} <= {"e", "ɛ", "ə"} or _letter(said[0]) == _letter(wanted[0])
    ):
        wrong, right = (re.sub(" in “(.*)”", r" (\1)", TIPS[sound][0]) for sound in said + wanted)
        return wrong, right  # with an example: "é (été) → è (mère)"
    right = _NAMES.get("".join(wanted)) or _spell(wanted)
    if said and wanted[0] == "y" and _is_nasal(said[0]):
        return "un", right
    return "e (le)" if said == ["ə"] else _spell(said) if said else "nothing", right


def _spell(sounds: list[str]) -> str:
    """Sounds in letters, as French writes them: "onne" and not "on", and "è-i" where "èi" would be hard to read."""
    text = _letter(sounds[0])
    for number, (before, sound) in enumerate(itertools.pairwise(sounds), 2):
        letter = _letter(sound)
        is_open = _is_vowel(before) and before not in "jw" and not _is_nasal(before)
        if sound in ("n", "m") and is_open and number == len(sounds):
            text += f"{letter if text[-1] in 'ao' else ''}{letter}e"
        elif {before, sound} & {"j", "w", "ɥ"} or sound == "i" and before in ("u", "y"):
            text += letter
        else:
            text += ("-" if _is_vowel(before) or sound == "h" or before == "ɡ" and sound in "neɛiy" else "") + letter
    return text.replace("wi", "oui")


def _say_better(words: list[dict], expected: list[tuple], unit: list[tuple[dict, int]], item: dict) -> dict:
    """Texts that fit what is shown, where those of the single sounds do not."""
    if item["pair"]:
        said = item["pair"][0]
        return {} if item["advice"] else dict(zip(("what", "advice"), _with_a_vowel(said, item["pair"][1])))
    text, wrong, right = _plain(words[item["word"]]), item["wrong"], item["right"].split(" (")[0]
    wanted = "".join(expected[i][0] for mark, i in unit if not _is_extra(mark))
    heard = "I heard nothing" if wrong == "nothing" else f"I heard “{wrong}”"
    added = [extra["phone"] for extra, _ in unit if _is_extra(extra)]
    if not _is_extra(item):
        if wanted == "wa":
            advice = "Say “wa”, in one beat: round your lips as for “ou”, then open your mouth."
            return {"what": f"In “{text}” {heard}. It should be “oi”, said “wa”.", "advice": advice}
        if wanted in ("yi", "ɥi"):
            advice = "Say the “u” of “tu”, then slide into “i”, in one beat."
            return {"what": f"In “{text}” {heard}. It should be “ui”.", "advice": advice}
        if wanted == "yn" and wrong == "un":
            advice = "“une” starts with the “u” of “tu”: say “ee” and round your lips. Then say the “n”."
            return {"what": f"This sounded like “un”. Here it is “{text}”.", "advice": advice}
        if wanted in ("ks", "ɡz") and len(wrong) == 1:
            return {"advice": f"The “x” has two sounds here. Say “{_spell(list(wanted))}”."}
        if _is_nasal(wanted) and set(added) & {"n", "m"} and item["heard"] not in ("i", "y"):
            closes = "lips close" if "m" in added else "tongue touches"
            return {
                "advice": f"Say it through your nose, and stop before your {closes}. There is no “{added[-1]}” at the end."
            }
        return {}
    sound, is_first = _spell(added), _is_extra(unit[0][0])
    side = "silent" if right == "silent" else "after" if is_first else "before"
    if item["advice"] and (item["joins"] == side or not item["joins"] and side != "silent"):
        return {}  # the explanation is about the letters that are shown
    if right == "silent":
        advice = "The “h” is never said." if sound == "h" else _SAY_NOTHING
        return {"what": f"I heard “{sound}” in “{text}”.", "advice": advice}
    what = f"I heard an extra “{sound}” in “{text}”."
    if not is_first and sound in ("y", "w"):
        still = "mouth" if sound == "y" else "lips"
        return {"what": what, "advice": f"Keep your {still} still to the end. There is no “{sound}” there."}
    if is_first and added[-1] in "mnŋ" and wanted[:1] in tuple(_BEFORE_IT[added[-1]]):
        return {"what": what, "advice": "Keep the air out of your nose before this sound."}
    if not is_first and sound in ("ch", "j"):
        return {"what": what, "advice": f"Say a clean “{right}”, with no “{sound}” after it."}
    if not wanted:
        return {"what": what, "advice": f"Leave out this “{sound}”."}
    where = "before" if is_first else "after" if _is_extra(unit[-1][0]) else "in"
    return {"what": what, "advice": f"Say only “{right}”, with no “{sound}” {where} it."}


# Why two words of a lesson are not the same, where more than one sound is different and no rule below fits.
_REASONS = {
    ("cuisine", "cousine"): "“cuisine” has “ui” as in “nuit”. “cousine” has “ou” as in “vous”.",
    ("puits", "poids"): "“puits” has “ui” as in “nuit”. “poids” has “oi” as in “trois”.",
    ("achète", "acheté"): "“acheté” ends with “é”. “achète” ends with “t”.",
    ("A", "R"): "“R” is said “air”. “A” is only “a”.",
    ("six", "seize"): "“six” has “i” and ends with “s”. “seize” has “è” and ends with “z”.",
    ("deux", "douze"): "“douze” has “ou” and ends with “z”. “deux” has “eu”.",
    ("treize", "trente"): "“treize” has “è” and a “z”. “trente” has “an” and a “t”.",
    ("trois", "treize"): "“treize” ends with “z”. “trois” ends with “wa”.",
    ("quatorze", "quarante"): "“quatorze” ends with “z”. “quarante” ends with “t”.",
    ("juin", "juillet"): "“juin” ends like “vin”. “juillet” ends with “yè”.",
    ("novembre", "décembre"): "“novembre” starts with “no”. “décembre” starts with “dé”.",
    ("mardi", "mercredi"): "“mercredi” has “cr” in the middle. “mardi” does not.",
    ("lundi", "jeudi"): "“lundi” starts with “lun”. “jeudi” starts with “jeu”.",
    ("décembre", "septembre"): "“décembre” starts with “dé”. “septembre” starts with “sept”.",
    ("mars", "mai"): "In “mars” you hear “r” and “s”. In “mai” you do not.",
    ("je sais", "chais"): "In “chais”, the “j” and the “s” of “je sais” are one sound, “ch”.",
    ("je suis", "chuis"): "In “chuis”, the “j” and the “s” of “je suis” are one sound, “ch”.",
}


def difference(right: str, other: str) -> str:
    """Why two words that a learner mixed up are not the same. Empty when more than one thing is different."""
    ours, others = ([p for word in text_to_words(text) for p in word["phones"]] for text in (right, other))
    if ours == others:
        return _melody_apart(right, other)
    apart = [(a, b) for a, b in align(ours, others) if a != b]
    if len(apart) > 1:
        if reason := _reason(right, other) or _nasal_apart(right, other, ours, others):
            return reason
        # "désert" and "dessert": the vowels are nearly the same, so it is about the "s".
        apart = [(a, b) for a, b in apart if not (a and b and _status(a, b) != "wrong") and {a, b} != {"ə", None}]
    if len(apart) != 1 or any(phone and phone not in TIPS for phone in apart[0]):
        return ""
    a, b = apart[0]
    if a and b:
        return f"“{right}” has {_sound(a, right)}. “{other}” has {_sound(b, other)}."
    more, less = (right, other) if a else (other, right)
    if (a or b) in (others if a else ours):  # heard in both, but not in the same places
        if (ours if a else others)[-1] == (a or b) != (others if a else ours)[-1]:  # préféré, préfère
            return f"“{more}” ends with {_sound(a or b, more)}. “{less}” does not."
        return f"“{more}” has one more “{_letter(a or b)}” than “{less}”."  # il rentre, il entre
    return f"In “{more}” you hear {_sound(a or b, more)}. In “{less}” you do not."


def _melody_apart(right: str, other: str) -> str:
    asks = [text for text in (right, other) if text.endswith("?")]
    return f"“{asks[0]}” goes up at the end." if len(asks) == 1 else ""


def _reason(right: str, other: str) -> str:
    """The reason for the words that are not in both, also when one of them has a word more."""
    ours, others = (re.findall(r"[\w']+", text.lower()) for text in (right, other))
    while ours and others and ours[-1] == others[-1]:
        ours, others = ours[:-1], others[:-1]
    while ours and others and ours[0] == others[0]:
        ours, others = ours[1:], others[1:]
    if len(ours) + len(others) == 1:
        more, less = (right, other) if ours else (other, right)
        return f"“{more}” has “{(ours + others)[0]}”. “{less}” does not."
    pair = tuple(" ".join(words) for words in (ours, others))
    return next((why for words, why in _REASONS.items() if {*map(str.lower, words)} == {*pair}), "")


def _nasal_apart(right: str, other: str, ours: list[str], others: list[str]) -> str:
    """bon and bonne, un livre and une livre"""
    if _is_nasal(others[-1]) or others[0] == "œ̃":
        right, other, ours, others = other, right, others, ours
    if ours[1:] == others[2:] and (ours[0], *others[:2]) == ("œ̃", "y", "n"):
        return "“une” starts like “tu” and has an “n”. “un” goes through the nose."
    if _is_nasal(ours[-1]) and others[-1] == "n" and len(others) == len(ours) + 1 and ours[:-1] == others[:-2]:
        return f"“{other}” ends with a clear “n”. “{right}” does not."
    return ""


def _both_are_french(text: str, phones: list[str], i: int, heard: str) -> bool:
    """Before the last syllable, French speakers say "joli" with either "o", and "dessert" with "é" or "è"."""
    if re.match("(?:[ld]['’])?(?:pays|abbaye)", text) and {phones[i], heard} == {"e", "ɛ"}:
        return True
    if not any(map(_makes_a_syllable, phones[i + 1 :])):
        if re.search("(oque|ogue)s?$|^[nv]otre$", text) and {phones[i], heard} == {"o", "ɔ"}:
            return True  # the recogniser mixes them up here
        if i == len(phones) - 1 and (phones[i], heard) == ("o", "ɔ"):
            return True  # no French word ends in "ɔ", so the recogniser is wrong here
        if phones[i + 1 : i + 2] in (["l"], ["m"], ["n"]) and {phones[i], heard} == {"o", "ɔ"}:
            return True  # the recogniser writes "ɔ" for a correct "contrôle" or "fantôme"
        if text in (
            "les",
            "des",
            "dès",
            "ces",
            "mes",
            "tes",
            "ses",
            "est",
            "c'est",
            "t'es",
            "es",
            "sais",
            "chais",
            "vais",
            "j'sais",
            "jesais",
            "j'vais",
            "eh",
        ):
            return {phones[i], heard} == {"e", "ɛ"}
        if text.endswith("ai") and i == len(phones) - 1:
            return {phones[i], heard} == {"e", "ɛ"}  # je serai, le quai
        if text in ("premier", "dernier"):
            return heard == "ɛ"  # premier étage
        if (phones[i], heard) == ("o", "ɔ") and not re.search("au|ô", text):
            return True  # notes: espeak expects a closed "o" in many plurals
        return phones[i + 1 : i + 2] == ["z"] and {phones[i], heard} == {"o", "ɔ"}  # rose
    after = phones[i + 1 : i + 3]
    if (phones[i], heard) == ("e", "ɛ") and (
        len(after) == 2 and not any(map(_makes_a_syllable, after)) or "ə" in after
    ):
        return True  # médecin, événement
    if (
        (phones[i], heard) == ("e", "ɛ")
        and text.startswith("ess")
        or (phones[i], heard) == ("ɛ", "e")
        and after[0] in "sktɡ"
    ):
        return True  # essayer, destin, section, maîtrise
    return {phones[i], heard} == {"o", "ɔ"} or (
        (phones[i], heard) == ("ɛ", "e") and _is_vowel("".join(phones[i + 2 : i + 3]) or "-")
    )


def _loses_its_voice(words: list[dict], word: int) -> bool:
    """In everyday speech, the "j" of "j'peux" or "je sais" sounds like "ch"."""
    text, phones = _letters(words[word]["text"]).replace("’", "'"), words[word]["phones"]
    if text == "je" and word + 1 < len(words):
        verb = word + 2 if _next_word(words, word) == "ne" and word + 2 < len(words) else word + 1
        phones = [phones[0], *words[verb]["phones"]]
    return text.startswith(("j'", "je")) and len(phones) > 1 and phones[1] in "ptksf"


def _follows_je_ne(words: list[dict], word: int) -> bool:
    return [_letters(w["text"]) for w in words[max(0, word - 2) : word]] == ["je", "ne"]


_SPELLED = {"k": "[cqku]", "ɡ": "[gu]", "f": "[fh]", "s": "[sçcx]", "z": "[zs]", "ʃ": "[ch]", "ʒ": "[gj]", "ʁ": "r"}


def _is_a_silent_e(words: list[dict], expected: list[tuple], here: int) -> bool:
    """Whether the spelling has an "e" at this place, as in "samedi" and "porte"."""
    if not 0 < here:
        return False
    before, word, _ = expected[here - 1]
    after = expected[here] if here < len(expected) and expected[here][1] == word else None
    if _is_vowel(before) or (after and _is_vowel(after[0])):
        return False
    then = _SPELLED.get(after[0], after[0]) if after else "s?$"
    return bool(re.search(f"{_SPELLED.get(before, before)}e{then}", _letters(words[word]["text"])))


def _puts_it_back(words: list[dict], expected: list[tuple], here: int, heard: str) -> bool:
    """The recogniser writes the "r" of "quat' cousins" and the "l" of "i' fait" when nobody said them."""
    if not here or (here < len(expected) and expected[here][1] == expected[here - 1][1]):
        return False
    text = _letters(words[expected[here - 1][1]]["text"]).replace("’", "'")
    return (heard == "ʁ" and re.search("[tdpbv]'$", text) is not None) or (heard == "l" and text == "i'")


def _is_name(words: list[dict], word: int) -> bool:
    """A capital letter inside a sentence."""
    text, before = _plain(words[word]), words[word - 1]["text"][-1:] if word else "."
    return text.istitle() and before not in ".!?…:"


def _swallows_its_y(words: list[dict], word: int) -> bool:
    """In everyday speech, "il y a" sounds like "ya", and "il n'y a" like "il nya"."""
    text, before = (_letters(words[i]["text"]).replace("’", "'") if i >= 0 else "" for i in (word, word - 1))
    following = _letters(words[word + 1]["text"]) if word + 1 < len(words) else ""
    return (
        text in ("y", "n'y")
        and re.search(r"(^|il|elle|on|ça)$", before)
        and re.match(r"(a|av.*|aur.*|ait|e[uû]t|en)$", following)
    )


def _starts_with_two_consonants(word: dict) -> bool:
    return len(word["phones"]) > 2 and not any(map(_is_vowel, word["phones"][:2]))


def _breaks_elision(words: list[dict], expected: list[tuple], here: int) -> bool:
    """Whether an "e" was said at this place of "l'heure", as if it were "le heure"."""
    if here == len(expected) or expected[here][2] != 1:
        return False
    return bool(re.match(r"(?:[ldjnmtsc]|qu)'[aeiouyhàâéèêîïôûœ]", _letters(words[expected[here][1]]["text"])))


_PULL_TOGETHER = "Say the consonants close together, with no extra vowel."
_NO_LINK = "Say them without it: these two words are not linked."
_SAY_NOTHING = "Do not say this letter. It is silent here."
_NASAL_FIRST = {("m", "b"), ("n", "d"), ("ŋ", "ɡ"), ("n", "ɡ"), ("ɲ", "ɡ")}


def _explain_extra(words: list[dict], expected: list[tuple], here: int, heard: str) -> dict:
    """What to say about a sound that was heard before expected sound number `here`, but does not belong there.

    Without an "advice", only the sound itself can be named, which _show() does. "joins" says to which side it belongs."""
    before = expected[here - 1] if here else None
    after = expected[here] if here < len(expected) else None
    phone, word, _ = before or after
    text = _plain(words[word])
    letter, ends = _letter(heard), after is None or after[1] != word
    what, advice, joins, pair = f"I heard an extra “{letter}” in “{text}”.", "", None, None
    tail = re.search(r"[^aeiouyàâäéèêëîïôöûüœæ]*(?:es)?$", _letters(text)).group()
    if heard == "ə":
        start, rest = re.split("['’]", _plain(words[after[1]]), maxsplit=1)
        pair = f"{start.lower()}e {rest}", f"{start}'{rest}"
        what, advice = _with_a_vowel(*pair)
    elif heard == "y" and re.match("t['’]", text.lower()) and _breaks_elision(words, expected, here):
        pair = f"tu {text[2:]}", text.lower()  # t'as
    elif phone == "e" and before and ends and heard in ("i", "j"):
        advice, joins = "Keep your mouth still to the end. There is no “y” there.", "before"
    elif before and ends and heard == "n" and after and _blocks_the_link(words[after[1]]["text"]):
        following = _plain(words[after[1]])
        what = f"I heard a link between “{text}” and “{following}”."
        advice = f"There is no link here: start “{following}” with “{_letter(after[0])}”. The “h” blocks it."
        pair = f"{text}‿{letter}‿{following}", f"{text} | {following}"
    elif before and _is_nasal(phone) and heard in ("n", "m", "ɲ", "ŋ"):
        what = f"I heard “{letter}” after the “{_letter(phone)}” of “{text}”."
        advice, joins = f"Stop before your tongue or lips close. There is no “{letter}” at the end.", "before"
    elif after and (heard, after[0]) in _NASAL_FIRST:
        what = f"I heard “{letter}” before the “{_letter(after[0])}” of “{_plain(words[after[1]])}”."
        advice, joins = "Keep the air out of your nose before this sound.", "after"
    elif before and ends and after and (heard, after[0]) in {("d", "ʒ"), ("t", "ʃ")}:
        following = _plain(words[after[1]])
        what = f"I heard “{letter}” before the “{_letter(after[0])}” of “{following}”."
        advice, joins = f"Let the air flow from the start, without a “{letter}”.", "after"
        if set(tail) & set(_SILENT[heard]) and "'" not in text.replace("’", "'"):
            what = f"I heard “{letter}” between “{text}” and “{following}”."
            advice = f"The end of “{text}” is silent, and “{following}” starts without a “{letter}”."
            joins = "silent"
    elif (
        before
        and ends
        and _letters(text).endswith("ent")
        and heard in ("ɑ̃", "t", "n", "e", "ɛ")
        and not _is_nasal(phone)
    ):
        what, advice = f"I heard the ending of “{text}”.", "Do not say “-ent”. It is silent here."
        joins = "silent"
    elif before and ends and heard in ("z", "n", "t") and after and _is_vowel(after[0]):
        following = _plain(words[after[1]])
        what, advice = f"I heard “{letter}” between “{text}” and “{following}”.", _NO_LINK
        pair = f"{text}‿{letter}‿{following}", f"{text} | {following}"
    elif before and ends and set(tail) & set(_SILENT.get(heard, "")):
        what, advice = f"I heard “{letter}” at the end of “{text}”.", _SAY_NOTHING
        joins = "silent"
    elif heard == "d" and "d-ch" in _letters(text):
        what, advice, joins = f"I heard “d” in “{text}”.", _SAY_NOTHING, "silent"  # grand-chose
    elif after and (heard, after[0]) in {("d", "ʒ"), ("t", "ʃ"), ("d", "ʃ"), ("t", "ʒ")}:
        what = f"I heard “{letter}” before the “{_letter(after[0])}” of “{_plain(words[after[1]])}”."
        advice, joins = f"Let the air flow from the start, without a “{letter}”.", "after"
    elif _is_vowel(heard) and after and ends and _starts_with_two_consonants(words[after[1]]):
        what = f"I heard “{letter}” before “{_plain(words[after[1]])}”."
        advice, joins = "Start with its first letter, with nothing before it.", "after"
    elif _is_vowel(heard) and before and after and not _is_vowel(after[0]) and not _is_vowel(phone):
        advice = _PULL_TOGETHER
    if (
        heard in ("e", "ɛ")
        and before
        and ends
        and re.search("[^aeiouyé]e$", _letters(text))
        and advice in ("", _PULL_TOGETHER)
    ):
        what = f"I heard “é” at the end of “{text}”."
        advice = "If the word is written with “é”, as in “café”, type the accent. If not, the “e” is silent."
        joins = "silent"
    return {"what": what, "advice": advice, "joins": joins, "pair": pair}


def _with_a_vowel(said: str, right: str) -> tuple[str, str]:
    """What to say about "le heure" and "tu as", where the phrase has "l'heure" and "t'as"."""
    return f"I heard “{said}”.", f"There is no vowel here: say “{right}” as one word."


def _is_a_small_e(problem: dict) -> bool:
    """ "dé" for "de" is a mistake, but another word is worth more. Not in "le", which would become "les"."""
    small = problem["phone"] == "ə" and problem.get("heard") in ("e", "ɛ")
    return small and not problem["what"].lower().startswith("in “le”")


def _is_often_imagined(problem: dict) -> bool:
    """French volunteers get these as often as foreigners do: 16 and 12 times in 100 sentences.

    They are an added sound, a lost consonant, and a consonant that nobody mixes up with the right one.
    Other mistakes are marked 22 times in 100 sentences for the volunteers, and 60 times for foreigners.
    """
    phone, heard = problem["phone"], problem.get("heard")
    if _is_extra(problem):
        return True
    if phone == "a" and not problem["special"]:
        return True
    if (phone, heard, problem["status"]) == ("ʃ", "s", "close"):
        return True  # chais pas
    return not _is_vowel(phone) and phone not in "jwɥʁ" and (phone, heard) not in _BETTER


def _first(marks: list[dict], extras: list[dict]) -> dict | None:
    """The one thing to work on first: a clear mistake before a near miss, then the one made most often."""
    problems = [m for m in marks if m["status"] not in ("good", "")] + extras
    if not problems:
        return None
    often = Counter(p["advice"] for p in problems)
    # "un grand | hôtel": the vowel after a missing link is often lost too, and "tch" said twice is no accident.
    links = [
        m
        for m, after in itertools.pairwise(marks)
        if "the link between" in m.get("what", "") and after["status"] == "missing"
    ]
    twice = [p for p in problems if p["advice"].startswith("Let the air flow") and often[p["advice"]] > 1]
    return min(
        problems,
        key=lambda p: (
            not (p.get("first") or p in links or p in twice),
            (p["phone"], p.get("heard")) != ("ʃ", "s"),  # "sa" for "chat" is another word
            p.get("name", False),  # espeak often guesses how a name is said
            {p["phone"], p.get("heard")} != {"y", "u"},  # native speakers hardly ever get this one
            p.get("status") == "close",
            _is_a_small_e(p),
            _is_often_imagined(p),
            not p["advice"],
            _is_extra(p) and not _is_vowel(p["phone"]),  # "habité ici" gets an extra "t" and "é"
            -often[p["advice"]],
            p.get("unsure", False),
        ),
    )
