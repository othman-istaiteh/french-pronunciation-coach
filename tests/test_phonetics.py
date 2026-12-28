import itertools
import json
import re
import time
import unicodedata
from pathlib import Path

import pytest

from phonetics import (
    _READINGS,
    _sounds,
    is_foreign,
    align,
    assess,
    compare,
    difference,
    doubts,
    for_voice,
    spellings,
    split_phones,
    text_to_words,
)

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
    sound = result["words"][0]["phones"][1]
    assert (sound["heard"], sound["status"], sound["unsure"]) == ("u", "wrong", False)
    assert result["tips"][0]["what"] == "In “tu” I heard “ou” as in “vous”. It should be “u”."
    assert "small circle" in result["tips"][0]["advice"]


@pytest.mark.parametrize(
    "text, heard, what, advice",
    [
        ("les amis", "leami", "link between “les” and “amis”", "together"),
        ("ils sont là", "ilzɔ̃la", "sounded like “ils ont”", "no buzz"),
        ("Elles ont faim", "ɛlsɔ̃fɛ̃", "sounded like “elles sont”", "Say “z”"),
        ("une chanson", "ynʃɑ̃sɔn", "a normal vowel or an “n”", "through your nose"),
        ("bon", "bɔ̃n", "“n” after the “on” of “bon”", "Stop before"),
        ("le petit chat", "ləpətiʃat", "“t” at the end of “chat”", "silent"),
        ("Elles parlent français", "ɛlpaʁlɑ̃tfʁɑ̃sɛ", "ending of “parlent”", "silent"),
        ("J'aime les haricots", "ʒɛmlezaʁiko", "“z” between “les” and “haricots”", "without it"),
        ("C'est l'heure", "sɛləœʁ", "“le heure”", "“l'heure”"),
        ("la station", "laestasjɔ̃", "before “station”", "with nothing before it"),
        ("Je ne suis pas là", "ʃɥipala", "I did not hear “ne”", "everyday speech"),
        ("Il n'y a rien", "jaʁjɛ̃", "I did not hear “il”", "“y a”"),
        ("Qu'est-ce que tu veux", "kɛstyvø", "the “que” of", "leave it out"),
        ("un pain cher", "œ̃pɛ̃sɛʁ", "It should be “ch”", "Pull your tongue back"),
        ("la soupe", "laʃup", "It should be “s”", "Bring your tongue forward"),
        ("J'avais du lait", "ʒavedylɛ", "It should be “è”", "south of France"),
        ("un cafe", "œ̃kafe", "at the end of “cafe”", "type the accent"),
        ("Il est triste", "ilɛteʁist", "extra “é” in “triste”", "close together"),
        ("Maman chante", "mamaʃɑ̃t", "a normal vowel or an “n”", "through your nose"),
        ("Il est blanc", "ilɛblɔ̃", "I heard “on”", "through your nose"),
        ("Ils disent bonjour", "ildizebɔ̃ʒuʁ", "ending of “disent”", "silent"),
        ("C'est un taxi", "sɛtœ̃tasi", "In “taxi”", "“ks”"),
        ("la ville", "labil", "It should be “v”", "Your lips must not close"),
        ("je mange", "dʒəmɑ̃ʒ", "“d” before the “j”", "from the start"),
        ("Ils prennent", "ilpʁɛ", "“n” at the end of “prennent”", "The “-ent” after it is silent"),
        ("Je ne sais pas", "ʒəsɛpa", "“ne”", "everyday speech"),
        ("Ils prennent", "ilpʁɑ̃n", "In “prennent” I heard “an”", "Keep the air out of your nose"),
        ("Vous avez faim", "vuavefɛ̃", "link between “Vous” and “avez”", "together"),
        ("Ils ont faim", "ilɔ̃fɛ̃", "link between “Ils” and “ont”", "together"),
        ("J'en veux un e-mail demain", "ʒɑ̃vøœ̃imɛlmɛ̃", "In “demain”", "teeth"),
        ("Je crois qu'elles aiment", "ʒəkʁwakɛlɛm", "between “qu'elles” and “aiment”", "together"),
        ("d'autres amis", "dotʁami", "between “d'autres” and “amis”", "together"),
        ("Qu'est-ce que c'est ?", "kɛskəzsɛ", "in “Qu'est-ce que”", "with no “z”"),
        ("N'importe quoi", "ɛ̃pɔʁtkwa", "In “N'importe”", "nnn"),
        ("Ils prennent le train", "ilpʁɑ̃lətʁɛ̃", "“n” at the end of “prennent”", "clearly"),
        ("le livre", "lulivʁ", "I heard “ou”", "Then only round your lips"),
        ("la plage", "laplaj", "I heard “y” as in “yeux”. It should be “j”", "Say “sh”"),
        ("une station de ski", "ynstasjɔ̃dəiski", "before “ski”", "with nothing before it"),
        ("trop de bruit", "tʁodəbʁuji", "I heard “oui”. It should be “ui”", "“u” of “tu”"),
        ("Le livre", "lelivʁ", "It should be “e”.", "round your lips"),
        ("La rose est belle", "laʁuzɛbɛl", "“ou” as in “vous”", "open your mouth"),
        ("J'ai dix ans", "ʒɛdiɑ̃", "link between “dix” and “ans”", "together"),
        ("en avion", "ɔ̃navjɔ̃", "“on” as in “bon”", "say “ah” through your nose"),
        ("un livre", "ynlivʁ", "sounded like “une”", "è"),
        ("la grand-chose", "laɡʁɑ̃dʃoz", "“d” in “grand-chose”", "silent"),
        ("du ski", "dyeski", "before “ski”", "with nothing before it"),
        ("la base", "labas", "It should be “z”", "buzz"),
        ("le livre", "lylivʁ", "“u” as in “tu”. It should be “e”", "open your mouth a little more"),
        ("C'est cher", "sɛtʃɛʁ", "“t” before the “ch” of “cher”", "Let the air flow"),
        ("Il y a du pain", "jadypɛ̃", "I did not hear “il”", "many people say “y a”"),
        ("Je vais à l'école", "ʒəvɛsalekɔl", "“s” at the end of “vais”", "say “z”"),
        ("la vache", "lawaʃ", "“v”", "Do not round your lips"),
        ("Il est malade", "ilɛmalat", "“malade”", "until the end"),
        ("Prenez deux comprimés", "pʁenedekɔ̃pʁime", "“deux”", "round your lips"),
        ("contente de te voir", "kɔ̃tɑ̃tdeteɡwaʁ", "“voir”", ""),
        ("la bouche", "lambuʃ", "“m” before the “b” of “bouche”", "out of your nose"),
        ("la gare", "langaʁ", "“n” before the “g” of “gare”", "out of your nose"),
        ("le bus", "ləmys", "“bus”", "with no “m” first"),
        ("le pain est bon", "ləpɛ̃nɛbɔ̃", "after the “in” of “pain”", "tongue or lips"),
        ("Il faut partir", "fopaʁtiʁ", "I did not hear “il”", "only “faut”"),
        ("Je prends du pain", "ʒəbɑ̃dypɛ̃", "“prends”", "Do not use your voice"),
        ("une question", "ynkɛstʃɔn", "“question”", ""),
        ("Tu as faim", "tafɛ̃", "the “u” of “tu”", "many people say “t'as”"),
        ("un homme", "œ̃hɔm", "link between “un” and “homme”", "The “h” is never said"),
        ("des fleurs", "deflur", "“eu” as in “fleur”", "Then only round your lips"),
    ],
)
def test_the_tip_names_the_mistake(text, heard, what, advice):
    result = check(text, heard)
    assert result["score"] < 100
    [tip] = result["tips"]
    assert what in tip["what"] and advice in tip["advice"]


def test_the_most_frequent_mistake_comes_first():
    [tip] = check("Je vous vois venir", "ʃəbubwabəniʁ")["tips"]
    assert tip["phone"] == "v"


@pytest.mark.parametrize(
    "text, heard",
    [
        ("pas encore", "paɑ̃kɔʁ"),
        ("Je voudrais un café", "ʒəvudʁɛœ̃kafe"),
        ("Ils parlent anglais", "ilpaʁlɑ̃ɡlɛ"),
        ("Mes parents habitent à Lyon", "mepaʁɑ̃abitaljɔ̃"),
        ("J'peux pas venir", "ʃpøpavəniʁ"),
        ("J'sais pas", "ʃɛpa"),
        ("Il y a un problème", "iljaœ̃pʁɔblɛm"),
        ("Il y a un problème", "ilaœ̃pʁɔblɛm"),
        ("C'est bon et beau", "sɛbɔ̃ebo"),
        ("J'ai eu une idée", "ʒeynide"),
        ("Il fait ses études au Canada", "ilfɛsezetydzokanada"),
        ("Il a oublié de crier", "ilaublijedəkʁije"),
        ("Le huitième jour au Danemark", "ləɥitjɛmʒuʁodanmaʁk"),
        ("Il a vécu à Rouen", "ilavekyaʁuɑ̃"),
        ("Il est absent", "ilɛtapsɑ̃"),
        ("Il a neuf ans", "ilanœfvɑ̃"),
        # what the recogniser writes for correct speech
        ("J'ai dix-huit ans", "ʒedisɥitɑ̃"),
        ("quatre-vingt-huit", "katʁvɛ̃tɥit"),
        ("quatre-vingt-onze", "katʁvɛ̃nɔ̃z"),
        ("À l'est", "alɛ"),
        ("Il est au parking", "ilɛtopaʁkin"),
        ("Je suis en Suisse", "ʃɥizɑ̃sɥis"),
        ("Je sais pas", "ʃɛpa"),
        ("Je le dis à Paul", "ʒələdizapɔl"),
        ("Ce pays est grand", "səpɛiɛɡʁɑ̃"),
        ("Votre machine", "votʁmaʃin"),
        ("Je serai là", "ʒəsəʁɛla"),
        ("Le médecin est là", "ləmɛdsɛ̃ɛla"),
        ("Le bonheur", "ləbonœʁ"),
        ("Le tourisme", "lətuʁizm"),
        ("mes notes", "menɔt"),
        ("Il n'y a pas de problème", "ilnjapadəpʁɔblɛm"),
        ("Le premier est arrivé", "ləpʁəmjeɛtaʁive"),
        ("le premier étage", "ləpʁəmjɛʁetaʒ"),
        ("À bientôt", "abjɛ̃tɔ"),
        ("La vie est belle", "lavilɛbɛl"),
        ("Il en reste dix", "ilɑ̃ʁɛstdi"),
        ("Les jeunes aiment la musique", "leʒœnɛmlamyzik"),
        ("Je suis avec vous aujourd'hui", "ʒəsɥizavɛkvuoʒuʁdɥi"),
        ("Il vient avec nous après", "ilvjɛ̃avɛknuapʁɛ"),
        ("des jeans", "dedʒin"),
        ("des suspects", "desyspɛ"),
        ("les aspects", "lezaspɛ"),
        ("un whisky", "œ̃wiski"),
        ("deux whiskys", "døwiski"),
        ("mon hobby", "mɔ̃obi"),
        ("En plus il pleut", "ɑ̃plysilplø"),
        ("vingt-cinq minutes", "vɛ̃tsɛ̃minyt"),
        ("le gros os", "ləɡʁozɔs"),
        ("quatre os", "katʁo"),
        ("Deux plus deux font quatre, n'oublie pas", "døplysdøfɔ̃katʁnublipa"),
        ("Il est vingt heures", "ilɛvɛ̃tœʁ"),
        ("vingt hommes", "vɛ̃tɔm"),
        ("J'crois pas", "ʒkʁwapa"),
        ("J'trouve ça nul", "ʒtʁuvsanyl"),
        ("Un p'tit café", "œ̃ptikafe"),
        ("Assieds-toi", "asjetwa"),
        ("la cheville", "laʃəvij"),
        ("C'est laid", "sɛlɛ"),
        ("un café amer", "œ̃kafeamɛʁ"),
        ("Je ressens", "ʒəʁəsɑ̃"),
        ("des chips", "deʃips"),
        ("un cocktail", "œ̃kɔktɛl"),
        ("Six plus six", "sisplyssis"),
        ("Dix plus dix", "displysdis"),
        ("Ben oui", "bɛ̃wi"),
        ("Eh ben", "ebɛ̃"),
        ("quat' heures", "katœʁ"),
        ("quat' livres", "katlivʁ"),
        ("l'aut' jour", "lotʒuʁ"),
        ("Parce que je suis en retard", "paʁskəʒəsɥiɑ̃ʁətaʁ"),
        ("Tout le monde est arrivé", "tulmɔ̃dɛaʁive"),
        ("Le vingt et un août", "ləvɛ̃teœ̃ut"),
        ("Le premier étage", "ləpʁəmjɛʁetaʒ"),
        ("absent", "apsɑ̃"),
        ("la chose", "laʃoz"),
        ("une rose", "ynʁoz"),
        ("C'est vrai", "sevʁɛ"),
        ("J'sais pas", "ʃepa"),
        ("Bruxelles", "bʁysɛl"),
        ("Le respect", "ləʁɛspɛ"),
        ("Une BD", "ynbede"),
        ("Ils sont dans leur chambre", "ilsɔ̃dɑ̃lœʁʃɑ̃bʁ"),
        ("J'ai beaucoup aimé", "ʒebokuɛme"),
        ("Les roses sont belles", "leʁosɔ̃bɛl"),
        ("T'es où ?", "teu"),
        ("J'en peux plus", "ʒɑ̃pøply"),
        ("un jean", "œ̃dʒin"),
        ("Où est le parking ?", "uɛləpaʁkiŋ"),
        ("une grande dame", "ynɡʁɑ̃dam"),
        ("tout de suite", "tutsɥit"),
        ("fils", "fis"),
        ("un porc-épic", "œ̃pɔʁkepik"),
        ("un gros os", "œ̃ɡʁozɔs"),
        ("mes petits-fils", "mepətifis"),
        ("Je ne dirai rien de plus", "ʒənədiʁeʁjɛ̃dəplys"),
        ("Il doit arriver", "ildwataʁive"),
        ("Des amis anglais", "dezamizɑ̃ɡlɛ"),
        ("Parce que je sais", "paʁskəʃsɛ"),
        ("la semaine prochaine", "lasəmɛnpʁɔʃɛn"),
        ("un dessert", "œ̃desɛʁ"),
        ("Cinq minutes", "sɛ̃minyt"),
        ("On habite chez nous à Paris", "ɔ̃nabitʃenuapaʁi"),
        ("Ils sont beaux et grands", "ilsɔ̃boeɡʁɑ̃"),
        ("Les autres ont faim", "lezotʁɔ̃fɛ̃"),
        ("J'en veux deux aussi", "ʒɑ̃vødøosi"),
    ],
)
def test_everyday_speech_is_accepted(text, heard):
    result = assess(text, heard)
    assert result["score"] == 100 and not result["unchecked"]


@pytest.mark.parametrize(
    "text, heard, word",
    [
        ("La plage est jolie", "laplaɛʒɔli", "plage"),
        ("Il habite avec elle", "ilabiavɛkɛl", "habite"),
        ("Mon cousin est grand", "mɔ̃kuzɛɡʁɑ̃", "cousin"),
        ("J'ai parlé à René", "ʒepaʁlaʁəne", "parlé"),
        ("avec qui", "avɛi", "qui"),
        ("Je sais", "ʃəsɛ", "Je"),
        ("une bouteille", "ynbutej", "bouteille"),
        ("Il fait soleil", "ilfɛsole", "soleil"),
    ],
)
def test_a_missing_or_wrong_sound_is_never_praised(text, heard, word):
    result = assess(text, heard)
    assert result["score"] < 95 and f"“{word}”" in result["tips"][0]["what"]


def test_a_long_sentence_is_quick():
    text = "Est-ce que tu as vu notre voisin avec les fils de votre cousin, et est-ce que tu as plus de cinq pommes ?"
    start = time.perf_counter()
    assess(text, "ɛskətyavynɔtʁəvwazɛ̃avɛklefis")
    assert time.perf_counter() - start < 5


def test_the_voice_does_not_link_everything():
    assert for_voice("Ils parlent anglais") == "Ils parle anglais"
    assert for_voice("Les enfants parlent") == "Les enfants parlent"
    assert for_voice("Il y a un chat") == "Il ya un chat"


def test_denasalised_vowel():
    phones = check("bon", "bɔn")["words"][0]["phones"]
    assert [p["status"] for p in phones] == ["good", "wrong"]


def test_missing_and_extra_sounds():
    assert check("bonjour", "bɔ̃ʒu")["words"][0]["phones"][-1]["status"] == "missing"
    assert check("bonjour", "bɔ̃ʒuʁa")["score"] < 100


def test_extra_sounds_are_reported_but_held_ones_are_free():
    assert check("bonjour", "bɔ̃nʒuʁ")["extras"][0]["phone"] == "n"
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
        ("cent ans", ["sɑ̃t ɑ̃", "sɑ̃ ɑ̃"], ["sɑ̃ dɑ̃"]),
        ("C'est une amie", ["sɛt yn ami", "sɛ yn ami", "sɛl yn ami"], ["sɛ yn amu"]),
        ("les amis", ["lez ami"], ["lel ami"]),
        ("deux ou trois", ["døz u tʁwa", "dø u tʁwa"], []),
        ("nuit et jour", ["nɥit e ʒuʁ", "nɥi e ʒuʁ"], []),
        ("un chat et un chien", ["œ̃ ʃa e œ̃ ʃjɛ̃"], ["œ̃ ʃat e œ̃ ʃjɛ̃"]),
        ("Il suit une ligne", ["il sɥit yn liɲ", "il sɥi yn liɲ"], []),
        ("le contrôle", ["lə kɔ̃tʁol", "lə kɔ̃tʁɔl"], []),
        ("la côte", ["la kot"], ["la kɔt"]),
        ("un élève négligent", ["œ̃n elɛv neɡliʒɑ̃"], ["œ̃n elɛv neɡliʒ"]),
        ("Ils négligent tout", ["il neɡliʒ tu"], []),
        ("Où va-t-on ?", ["u va t ɔ̃", "u va te ɔ̃"], ["u va ɔ̃"]),
        ("quatre-vingt-sept", ["katʁə vɛ̃ sɛt", "katʁə vɛ̃t sɛt"], []),
        ("Je travaille ce week-end", ["ʒə tʁavaj su wikɛnd"], []),
        ("Je pars dès demain", ["ʒə paʁ dɛ dəmɛ̃", "ʒə paʁ de dəmɛ̃"], ["ʒə paʁ də dəmɛ̃"]),
        ("Je change", ["ʒə ʃɑ̃ʒ", "ʃɑ̃ʒ"], ["ʒə sɑ̃ʒ"]),
        ("ce soir", ["sə swaʁ", "swaʁ"], ["se swaʁ"]),
        ("Il habite à Angers", ["il abit a ɑ̃ʒe", "il abit ɑ̃ʒe"], []),
        ("chez Anna", ["ʃez ana", "ʃe ana"], []),
        ("chez elle", ["ʃez ɛl"], ["ʃe ɛl"]),
        ("J'habite à Troyes", ["ʒ abit a tʁwa"], ["ʒ abit a tʁwaj"]),
        ("Ils partent à midi", ["il paʁt a midi"], ["il paʁ a midi"]),
        ("des choses intéressantes", ["de ʃoz ɛ̃teʁesɑ̃t"], ["de ʃo ɛ̃teʁesɑ̃t"]),
        ("les hommes et les femmes", ["lez ɔm e le fam", "lez ɔmz e le fam"], []),
        ("le hasard", ["lə azaʁ"], ["lazaʁ"]),
        ("le onze mars", ["lə ɔ̃z maʁs"], ["lɔ̃z maʁs"]),
        ("les roues", ["le ʁu"], ["le ʁy"]),
        ("Ils jouent au foot", ["il ʒu o fut"], []),
        ("Chut !", ["ʃyt"], []),
        ("J'en ai vingt", ["ʒɑ̃n e vɛ̃", "ʒɑ̃n e vɛ̃t"], ["ʒɑ̃n e vɛ̃k"]),
        ("un joyeux anniversaire", ["œ̃ ʒwajøz anivɛʁsɛʁ", "œ̃ ʒwajø anivɛʁsɛʁ"], []),
        ("un charmant endroit", ["œ̃ ʃaʁmɑ̃t ɑ̃dʁwa"], ["œ̃ ʃaʁmɑ̃k ɑ̃dʁwa"]),
        ("J'en veux un aussi", ["ʒɑ̃ vø œ̃ osi", "ʒɑ̃ vø œ̃n osi"], []),
        ("un ami", ["œ̃n ami"], ["œ̃ ami"]),
        ("un petit accident", ["œ̃ pətit aksidɑ̃"], ["œ̃ pəti aksidɑ̃"]),
        ("Je vais le poster demain", ["ʒə vɛ lə pɔste dəmɛ̃"], []),
        ("ca va", ["sa va"], ["ka va"]),
        ("c'est tres bien", ["sɛ tʁɛ bjɛ̃"], []),
        ("le poulet é prêt", ["lə pulɛ e pʁɛ"], []),
        ("un cas grave", ["œ̃ ka ɡʁav"], ["œ̃ sa ɡʁav"]),
        ("Je crois qu'Hélène est là", ["ʒə kʁwa kelɛn ɛ la"], ["ʒə kʁwa kə mamɑ̃ ɛ la"]),
        ("Il faut qu'habite Paul", ["il fo kabit pɔl"], ["il fo dabit pɔl"]),
        ("le journal d'aujourd'hui", ["lə ʒuʁnal doʒuʁdɥi"], ["lə ʒuʁnal koʒuʁdɥi"]),
        ("Steve et Linda", ["stiv e linda"], ["stiv e lina"]),
        ("Il part samedi", ["il paʁ samødi", "il paʁ samdi"], ["il paʁ samydi"]),
        ("quat' personnes", ["katʁ pɛʁsɔn", "kat pɛʁsɔn"], []),
        ("i' fait froid", ["il fɛ fʁwa", "i fɛ fʁwa"], []),
        ("Peut-être demain", ["pøtɛtʁ dəmɛ̃", "ptɛt dəmɛ̃"], ["putɛt dəmɛ̃"]),
        ("Saint-Antoine", ["sɛ̃tɑ̃twan", "sɛ̃ɑ̃twan"], []),
        ("quatre-vingt-cinq kilos", ["katʁəvɛ̃sɛ̃k kilo"], []),
        ("les hameaux", ["le amo"], []),
        ("Assieds-toi ici", ["asje twa isi", "ase twa isi"], ["ase isi"]),
        ("Dites-lui merci", ["dit lɥi mɛʁsi", "dit ɥi mɛʁsi"], ["di lɥi mɛʁsi"]),
        ("Donne-moi ton nom", ["dɔn mwa tɔ̃ nɔ̃", "dœ̃ mwa tɔ̃ nɔ̃"], ["dɔ̃ mwa tɔ̃ nɔ̃"]),
        ("Y a-t-il du pain ?", ["i a til dy pɛ̃", "e a til dy pɛ̃"], []),
        ("la fille qui a chanté", ["la fij ki a ʃɑ̃te", "la fij ka ʃɑ̃te"], ["la fij ki ʃɑ̃te"]),
        ("les wagons", ["le vaɡɔ̃", "le waɡɔ̃"], ["le baɡɔ̃"]),
        ("un kot", ["œ̃ kɔt"], ["œ̃ ko"]),
        ("une lecon de francais", ["yn ləsɔ̃ də fʁɑ̃sɛ"], ["yn ləkɔ̃ də fʁɑ̃kɛ"]),
        ("un flacon", ["œ̃ flakɔ̃"], []),
        ("bon ami", ["bɔn ami"], ["bu ami"]),
        ("Bon, on y va", ["bɔ̃ ɔ̃n i va"], ["bɔn ɔ̃n i va"]),
        ("obtenir", ["ɔbtəniʁ", "ɔptniʁ"], []),
        ("les jeunes enfants", ["le ʒœnz ɑ̃fɑ̃"], []),
        ("une abbaye", ["yn abei", "yn abaj"], ["yn aba"]),
        ("Au fait, merci", ["o fɛ mɛʁsi", "o fɛt mɛʁsi"], []),
        ("Tu habites où ?", ["ty abit u", "ty abit o"], ["ty abit a"]),
        ("Je bois un café.", ["ʒə bwa œ̃ kafe", "ʒə bwœ̃ kafə"], ["ʒə bwa œ̃ kafi", "ʒə bwa œ̃ kaf"]),
        ("J'ai un frère", ["ʒe œ̃ fʁɛʁ", "ʒœ̃ fʁɛʁ"], ["ʒe fʁɛʁ"]),
        ("Je sais pas trop", ["ʃe pa tʁo", "ʒe pa tʁo", "sɛ pa tʁo"], ["ʃa pa tʁo"]),
        ("C'est bon à savoir", ["sɛ bɔ̃ a savwaʁ", "sɛ bɔn a savwaʁ"], ["sɛ bu a savwaʁ"]),
        ("L'abbaye est belle", ["labɛi ɛ bɛl", "labei ɛ bɛl"], ["labu ɛ bɛl"]),
        ("Le Pentagone", ["lə pɛ̃taɡɔn"], ["lə pɑ̃taɡɔn"]),
        ("Il a donné un livre", ["il a dɔne œ̃ livʁ"], ["il a dɔn œ̃ livʁ"]),
        ("Êtes-vous content ?", ["ɛt vu kɔ̃tɑ̃"], ["ɛt vu kɔ̃t"]),
        ("Est-il urgent ?", ["ɛt il yʁʒɑ̃"], []),
        ("C'est lui le président", ["sɛ lɥi lə pʁezidɑ̃"], []),
        ("Prends-tu le bus ?", ["pʁɑ̃ ty lə bys"], ["pʁɑ̃ ty lə by"]),
        ("Voulez-vous l'addition ?", ["vule vu ladisjɔ̃"], []),
        ("Es-tu fier de moi ?", ["ɛ ty fjɛʁ də mwa"], []),
        ("EN CAS D'URGENCE", ["ɑ̃ ka dyʁʒɑ̃s"], ["ɑ̃ sa dyʁʒɑ̃s"]),
        ("À quelle heure ferment-ils ?", ["a kɛl œʁ fɛʁm til"], []),
        ("Le musée et le café ferment tard", ["lə myze e lə kafe fɛʁm taʁ"], []),
        ("un ferment", ["œ̃ fɛʁmɑ̃"], []),
        ("Je suis à jeun", ["ʒə sɥi a ʒœ̃", "ʒə sɥi a ʒɛ̃"], ["ʒə sɥi a ʒœn"]),
        ("les hormones", ["lez ɔʁmɔn"], ["lez ɔʁmil"]),
        ("C'est hallucinant", ["sɛt alysinɑ̃", "sɛ alysinɑ̃"], []),
        ("le homard", ["lə ɔmaʁ"], ["l ɔmaʁ"]),
        ("le premier avril", ["lə pʁəmjɛʁ avʁil", "lə pʁəmje avʁil"], []),
        ("notre prochain arrêt", ["nɔtʁə pʁɔʃɛn aʁɛ"], []),
        ("un très bon ami", ["œ̃ tʁɛ bɔn ami"], ["œ̃ tʁɛ bɔt ami"]),
        ("le Moyen-Orient", ["lə mwajɛn ɔʁjɑ̃"], []),
        ("un vilain oiseau", ["œ̃ vilɛn wazo"], []),
        ("en août", ["ɑ̃n ut", "ɑ̃n u"], []),
        ("tous deux", ["tu dø"], []),
        ("le poster", ["lə pɔstɛʁ"], []),
        ("EN PLUS", ["ɑ̃ plys"], []),
        ("M. Dupont", ["məsjø dypɔ̃"], []),
        ("Le but est clair", ["lə byt ɛ klɛʁ", "lə by ɛ klɛʁ"], []),
        ("Il fait bon", ["il fɛ bɔ̃", "i fɛ bɔ̃"], []),
        ("Il a faim", ["il a fɛ̃"], ["i a fɛ̃"]),
        ("Saint-Exupéry", ["sɛ̃ ɛɡzypeʁi", "sɛ̃t ɛɡzypeʁi"], []),
        ("Uber", ["ybɛʁ"], []),
        ("une autre table", ["yn ot tabl", "yn o tabl", "yn otʁə tabl"], ["yn otʁə tab"]),
        ("Une table ronde", ["yn tab ʁɔ̃d"], ["yn ta ʁɔ̃d"]),
        ("Ce serait une idée", ["sə səʁɛt yn ide", "sə səʁɛ yn ide"], []),
        ("les gens ont peur", ["le ʒɑ̃z ɔ̃ pœʁ", "le ʒɑ̃ ɔ̃ pœʁ"], []),
        ("le chat aime", ["lə ʃa ɛm"], ["lə ʃat ɛm"]),
        ("la fille", ["la fij"], ["la fi", "la fil"]),
        ("Ma fille travaille", ["ma fij tʁavaj", "ma fi tʁavaj"], ["ma fij tʁava"]),
        ("Elle est gentille", ["ɛl ɛ ʒɑ̃tij", "ɛl ɛ ʒɑ̃ti"], ["ɛl ɛ ʒɑ̃t"]),
        ("Ça fait six euros", ["sa fɛ siz øʁo", "sa fɛ si øʁo"], ["sa fɛ siz aʁo"]),
        ("Il y a du pain", ["i ja dy pɛ̃"], ["ja dy pɛ̃"]),
        ("CPAS", ["sepeaɛs"], ["kpa"]),
        ("ce stylo", ["sə stilo", "stilo"], ["ə stilo"]),
        ("les amis", ["lez ami"], ["let ami"]),
        ("un autre ami", ["œ̃n otʁ ami"], ["œ̃n ot ami"]),
        ("depuis hier", ["dəpɥijɛʁ", "dəpɥizjɛʁ"], []),
        ("un jardin", ["œ̃ ʒaʁdɛ̃"], ["œ̃ ʒadɛ̃"]),
        ("Je mange du pain", ["ʒə mɑ̃ʒ dy pɛ̃"], ["ʒə mʒ dy pɛ̃"]),
        ("Le repas est prêt", ["lə ʁəpa ɛ pʁɛ", "lə ʁəpaz ɛ pʁɛ"], []),
        ("un heureux événement", ["œ̃n øʁøz evɛnmɑ̃"], []),
        ("au cas où", ["o kaz u", "o ka u"], []),
        ("Je collectionne", ["ʒə kɔlɛksjɔn"], []),
        ("la question", ["la kɛstjɔ̃"], []),
        ("le trentième", ["lə tʁɑ̃tjɛm"], []),
        ("ce matin", ["sə matɛ̃"], ["zə matɛ̃"]),
        ("le tourisme", ["lə tuʁism", "lə tuʁizm"], []),
        ("Je vais bronzer", ["ʒə vɛ bʁɔ̃ze"], []),
        ("nous traversons", ["nu tʁavɛʁsɔ̃"], []),
        ("le huit mai", ["lə ɥi mɛ", "lɥi mɛ"], []),
        ("Je vais au marché", ["ʒə vɛ o maʁʃe"], ["ʒə vɛ do maʁʃe"]),
        ("un chat", ["œ̃ ʃa"], ["œ̃ tʃa", "œ̃ ttʃa"]),
        ("Je veux lire une histoire", ["ʒə vø liʁ yn istwaʁ", "ʒə vø liʁz yn istwaʁ"], []),
        ("quatre enfants", ["katʁ ɑ̃fɑ̃"], ["katʁz ɑ̃fɑ̃"]),
        ("à Nantes vendredi", ["a nɑ̃t vɑ̃dʁədi", "a nɑ̃d vɑ̃dʁədi"], ["a nɑ̃d"]),
        ("Quand arrives-tu ?", ["kɑ̃ aʁiv ty", "kɑ̃t aʁiv ty"], []),
        ("Quand il pleut", ["kɑ̃t il plø"], ["kɑ̃ il plø"]),
        ("Le petit aime sa mère", ["lə pəti ɛm sa mɛʁ"], []),
        ("le petit enfant", ["lə pətit ɑ̃fɑ̃"], ["lə pəti ɑ̃fɑ̃"]),
        ("Je vais bien", ["ʒə vɛ bjɛ̃", "ʒə ve bjɛ̃"], ["ʒə vi bjɛ̃"]),
        ("C'est un exemple", ["sɛt œ̃n ɛɡzɑ̃pl", "sɛt œ̃n eɡzɑ̃pl"], []),
        ("un plat succulent", ["œ̃ pla sykylɑ̃"], ["œ̃ pla sykyl"]),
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


def test_every_word_of_the_lessons_has_a_meaning():
    meanings = json.loads((STATIC / "meanings.json").read_text(encoding="utf-8"))
    for lesson in LESSONS:
        pairs = lesson.get("pairs", []) + lesson.get("real", [])
        assert {*lesson["say"], *(word for pair in pairs for word in pair)} <= set(meanings), lesson["title"]


def test_the_letters_of_the_example_words_are_marked():
    meanings = json.loads((STATIC / "meanings.json").read_text(encoding="utf-8"))
    for lesson in LESSONS:
        marked = [word for words in lesson.get("words", []) for word in words]
        words = [re.sub(r"\[(.+)\]", r"\1", word) for word in marked]
        assert not any(letter in word for word in words for letter in "[]"), lesson["title"]  # one part of each word
        assert set(words) <= set(meanings), lesson["title"]
        assert len(set(words)) == len(words), lesson["title"]
        if lesson["id"] not in ("days-months", "prices"):  # their words are to be learned whole
            assert all("[" in word for word in marked), lesson["title"]
    with_words = [lesson["id"] for lesson in LESSONS if "words" in lesson]
    assert {lesson["id"] for lesson in LESSONS if "sounds" in lesson} <= set(with_words)


def test_only_a_few_phrases_are_in_two_lessons():
    phrases = [phrase for lesson in LESSONS for phrase in lesson["say"]]
    twice = {"la maison", "une bonne semaine", "un homme et une femme", "T'as raison"}
    assert {phrase for phrase in phrases if phrases.count(phrase) > 1} == twice


def test_everyday_forms_are_not_corrected():
    for text, heard in [
        ("Chais pas quoi faire", "ʒe pa kwa fɛʁ"),
        ("Chais pas quoi faire", "ʃsɛ pa kwa fɛʁ"),
        ("en juin", "ɑ̃ ʒwɛ̃"),
        ("Mon cousin étudie", "mɔ̃kuzɛ̃letydi"),  # the recogniser fills the gap
    ]:
        assert assess(text, heard)["score"] == 100
    assert assess("Chais pas quoi faire", "sɛ pa kwa fɛʁ")["tips"][0]["unsure"]
    assert assess("Il habite ici", "il abite tisi")["tips"][0]["phone"] == "e"  # not the "t"


def test_un_keeps_its_n_before_a_vowel():
    """The advice for "un garçon", "with no n", would cost the learner the link."""
    assert "“un nami”" in assess("C'est un ami", "sɛtynami")["tips"][0]["advice"]
    assert "“un nôtel”" in assess("un hôtel", "yn otɛl")["tips"][0]["advice"]
    assert "with no “n”" in assess("un garçon", "ynɡaʁsɔ̃")["tips"][0]["advice"]
    assert "with no “n”" in assess("J'en veux un aussi", "ʒɑ̃vøynosi")["tips"][0]["advice"]


def test_the_everyday_phrases():
    situations = json.loads((STATIC / "phrases.json").read_text(encoding="utf-8"))
    phrases = [phrase for situation in situations for phrase, meaning in situation["say"] if meaning]
    assert len(phrases) == len(set(phrases)) == 100
    # The progress of the lessons and the situations is saved under these names.
    names = [item["id"] for item in [*LESSONS, *situations]]
    assert len(names) == len(set(names))


def test_every_lesson_has_its_own_sign():
    for key in ("id", "sign", "title"):
        assert len({lesson[key] for lesson in LESSONS}) == len(LESSONS)
    assert all(("example" in lesson) != ("topic" in lesson) for lesson in LESSONS)


def real_words():
    return {word for lesson in LESSONS for pair in lesson.get("real", []) for word in pair}


def test_every_real_word_has_its_recordings():
    """The files are named the way realVoice() in lessons.js looks for them."""
    page = (STATIC / "lessons.js").read_text(encoding="utf-8")
    fewer = dict(re.findall(r"(\w+): (\d)", re.search(r"FEWER_SPEAKERS = \{(.*?)\}", page, re.DOTALL)[1]))
    speakers = re.search(r"SPEAKERS = (\d)", page)[1]
    assert set(fewer) <= real_words()
    wanted = []
    for word in real_words():
        letters = unicodedata.normalize("NFD", re.sub("é$", "ee", word).lower().replace("œ", "oe"))
        name = "".join(letter for letter in letters if not unicodedata.combining(letter))
        wanted += [f"{name}-{number}.mp3" for number in range(1, int(fewer.get(word, speakers)) + 1)]
    assert sorted(wanted) == sorted(file.name for file in (STATIC / "voices").glob("*.mp3"))
    sources = (STATIC / "voices" / "sources.tsv").read_text(encoding="utf-8").splitlines()[1:]
    assert sorted(wanted) == [line.split("\t")[0] for line in sources]


def test_the_real_voices_stay_small():
    assert sum(file.stat().st_size for file in (STATIC / "voices").iterdir()) < 3_000_000


def test_only_the_sound_of_the_lesson_tells_the_real_words_apart():
    whole_words = {"e-acute", "accents", "numbers", "prices"}  # "quatorze" and "quarante"
    for lesson in LESSONS:
        for pair in lesson.get("real", []):
            first, second = (text_to_words(word)[0]["phones"] for word in pair)
            assert first != second, pair
            for _ in range(2):  # without what is the same at the start, then at the end
                while first and second and first[0] == second[0]:
                    first, second = first[1:], second[1:]
                first, second = first[::-1], second[::-1]
            assert max(len(first), len(second)) <= 2 or lesson["id"] in whole_words, pair


@pytest.mark.parametrize("text, heard", [("demain matin", "dəmɛ̃matɛ̃"), ("la rue", "laʁy"), ("oui", "wi")])
def test_a_phrase_said_twice(text, heard):
    assert assess(text, heard * 2)["tips"][0]["what"] == "I heard more than the phrase."
    assert assess(text, heard)["tips"] == []


def test_words_known_only_in_english_are_left_out_of_the_score():
    result = assess("J'aime le woman", "ʒɛmləbɔ̃ʒuʁ")
    assert result["unchecked"] == ["woman"] and result["score"] == 100
    assert assess("J'aime le woman", "bɔ̃ʒuʁ")["score"] < 50


@pytest.mark.parametrize(
    "text, voice",
    [
        ("Envoie-moi un e-mail demain", "Envoie-moi un imèle demain"),
        ("Il en fait trop", "Il en fait trop"),
        ("C'est bon ici", "C'est bon ici"),
        ("un bon ami", "un bonne ami"),
        ("les jeunes enfants", "les jœunes enfants"),
        ("Je crois qu'elles aiment ça", "Je crois qu'elles aiment ça"),
    ],
)
def test_the_voice_gets_the_right_reading(text, voice):
    assert for_voice(text) == voice


def test_joined_and_split_words_keep_their_names():
    names = [word["text"] for word in text_to_words("Qu'est-ce que c'est que celle-ci")]
    assert names == ["Qu'est-ce que", "c'est", "que", "celle-ci"]


def test_every_reading_changes_something():
    """A spelling that espeak reads like the word itself, or still as English, would be useless."""
    for word, spelling in _READINGS.items():
        before, after = (["".join(w["phones"]) for w in text_to_words(word, s)] for s in (word, spelling))
        assert before != after, word
        assert not any(is_foreign(w) for w in text_to_words(word, spelling)), word


def test_vingt_heures_needs_its_t():
    assert assess("Il est vingt heures", "ilɛvɛ̃œʁ")["tips"][0]["what"].startswith("I did not hear the link")


@pytest.mark.parametrize(
    "text, sounds",
    [
        ("Vas-y", "vazi"),
        ("Voulez-vous un café", "vulevuœ̃kafe"),
        ("En fait c'est bon", "ɑ̃fɛtsɛbɔ̃"),
        ("Il n'en fait pas partie", "ilnɑ̃fɛpapaʁti"),
        ("du porc", "dypɔʁ"),
        ("New York", "nujɔʁk"),
        ("les week-ends", "lewikɛnd"),
        ("avant-hier", "avɑ̃tjɛʁ"),
        ("dans l'est", "dɑ̃lɛst"),
        ("les Champs-Élysées", "leʃɑ̃zelize"),
        ("la chose", "laʃoz"),
        ("de plus en plus", "dəplyzɑ̃plys"),
        ("un jean", "œ̃dʒin"),
        ("Jean est là", "ʒɑ̃ɛla"),
        ("Ben est là", "bɛnɛla"),
        ("L'est de la France", "lɛstdəlafʁɑ̃s"),
        ("notre ami", "nɔtʁami"),
        ("votre maison", "vɔtʁmɛzɔ̃"),
        ("mon ancien ami", "mɔ̃nɑ̃sjɛnami"),
        ("en plein air", "ɑ̃plɛnɛʁ"),
        ("Bon appétit", "bɔnapeti"),
        ("Comment allez-vous", "kɔmɑ̃talevu"),
        ("un héros", "œ̃eʁo"),
        ("j'en peux plus", "ʒɑ̃pøply"),
        ("se fier à", "səfjea"),
        ("quatre-vingt-cinq", "katʁvɛ̃sɛ̃k"),
        ("un bon ami", "œ̃bɔnami"),
        ("t'es où", "tɛu"),
        ("six plus deux", "sisplysdø"),
        ("huit moins un", "yitmwɛ̃zœ̃"),
        ("dix plus un", "displysœ̃"),
        ("vingt hommes", "vɛ̃tɔm"),
        ("la cheville", "laʃəvij"),
        ("une BD", "ynbede"),
        ("un RIB", "œ̃ʁib"),
        ("Georges", "ʒɔʁʒ"),
        ("au McDo", "omakdo"),
        ("le CROUS", "ləkʁus"),
        ("un rdv", "œ̃ʁɑ̃devu"),
        ("mon code PIN", "mɔ̃kɔdpin"),
        ("j'm'appelle", "ʒəmapɛl"),
        ("j'crois", "ʒkʁwa"),
        ("pas d'problème", "padpʁɔblɛm"),
        ("un p'tit café", "œ̃ptikafe"),
        ("quat' ans", "katɑ̃"),
        ("un aut' jour", "œ̃notʒuʁ"),
        ("ben oui", "bɛ̃wi"),
        ("deux fils", "døfis"),
        ("mon fils", "mɔ̃fis"),
        ("un e-mail", "œ̃nimɛl"),
        ("le Moyen Âge", "ləmwajɛnaʒ"),
        ("mieux en mieux", "mjøzɑ̃mjø"),
        ("des os", "dezo"),
        ("cent ans", "sɑ̃tɑ̃"),
        ("allons-nous à", "alɔ̃nua"),
        ("parlent-ils anglais", "paʁltilɑ̃ɡlɛ"),
        ("plus ou moins", "plyzumwɛ̃"),
        ("Le premier et le dernier", "ləpʁəmjeelədɛʁɲe"),
        ("six en tout", "sisɑ̃tu"),
        ("dix à table", "disatabl"),
        ("huit sur dix", "yitsyʁdis"),
        ("le prochain arrêt", "ləpʁoʃɛnaʁɛ"),
        ("un certain âge", "œ̃sɛʁtɛnaʒ"),
        ("une vis", "ynvis"),
        ("la compagnie", "lakɔ̃paɲi"),
        ("nos écoles", "nozekɔl"),
    ],
)
def test_the_first_reading(text, sounds):
    """What the voice is asked to say."""
    assert "".join(p for w in text_to_words(text, spellings(text)[0]) for p in w["phones"]) == sounds


@pytest.mark.parametrize("phrase, heard", [("Bon week-end", "bɔ̃wikɛd"), ("J'ai trouvé un job", "ʒetʁuveœ̃ʒab")])
def test_words_the_recogniser_cannot_write_are_not_judged(phrase, heard):
    result = assess(phrase, heard)
    assert result["score"] == 100 and result["unchecked"] == [phrase.split()[-1]]


def test_parking_ends_with_ng():
    [tip] = assess("Le parking est grand", "ləpaʁkisɛɡʁɑ̃")["tips"]
    assert "as in English “parking”" in tip["advice"]


@pytest.mark.parametrize(
    "text, heard",
    [
        ("Ils démarrent", "ildemaʁ"),
        ("Ils imposent", "ilzɛ̃poz"),
        ("Les voitures roulent vite", "levwatyʁʁulvit"),
        ("Les magasins ferment", "lemaɡazɛ̃fɛʁm"),
    ],
)
def test_silent_ent_is_never_expected(text, heard):
    assert assess(text, heard)["score"] == 100
    assert "ending" in assess(text.removesuffix(" vite"), heard.removesuffix("vit") + "ɑ̃")["tips"][0]["what"]


@pytest.mark.parametrize("text, heard", [("Tu y penses souvent", "typɑ̃ssuvɑ̃"), ("Je vais y aller", "ʒəvɛale")])
def test_y_is_only_swallowed_before_a_form_of_avoir(text, heard):
    assert "“y”" in assess(text, heard)["tips"][0]["what"]


def test_a_singular_noun_is_never_linked():
    assert "between “chat” and “aime”" in assess("Le chat aime le lait", "ləʃatɛmləlɛ")["tips"][0]["what"]


def test_any_symbol_of_the_recogniser_gives_an_answer():
    """It knows more symbols than French has sounds, and they turn up where nobody expects them."""
    symbols = "abdefhijklmnopstuvwyzøŋœɐɑɔəɛɡɥɪɲʁʃʊʌʒʔθð"
    for text in ("Il va venir", "Donne-le", "la semaine", "les amis"):
        sounds = _sounds(text)
        for i, symbol in itertools.product(range(len(sounds)), symbols):
            assess(text, "".join([*sounds[:i], symbol, *sounds[i + 1 :]]))
            assess(text, "".join([*sounds[:i], symbol, *sounds[i:]]))


@pytest.mark.parametrize(
    ("text", "heard", "unsure"),
    [
        ("Tu as raison", "tuaʁɛzɔ̃", False),  # "ou" for "u": French speakers hardly ever get this one
        ("le chat est là", "ləʃatɛla", True),  # an added consonant
        ("C'est ma sœur", "sɛmaœʁ", True),  # a lost consonant
        ("un beau livre", "œ̃volivʁ", False),  # "v" for "b", which many learners mix up
    ],
)
def test_a_tip_that_is_often_wrong_says_so(text, heard, unsure):
    assert assess(text, heard)["tips"][0]["unsure"] is unsure


@pytest.mark.parametrize(
    ("text", "said", "not_said"),
    [
        ("Lundi prochain on part", "pʁoʃɛ̃", "pʁoʃɛn"),
        ("le prochain arrêt", "pʁoʃɛn", "pʁoʃɛ̃"),
        ("J'en veux un aussi", "œ̃", "nosi"),
        ("Jamais plus !", "ply", "plys"),
        ("Thomas est là", "tomaɛla", "zɛ"),
        ("la voiture de son ami", "nami", "zami"),
        ("un des enfants", "dezɑ̃fɑ̃", "deɑ̃fɑ̃"),
        ("Peut-on entrer ?", "pøt", "nɑ̃"),
        ("un homicide", "nomisid", "homisid"),
    ],
)
def test_the_voice_links_only_where_french_does(text, said, not_said):
    sounds = "".join(phone for word in text_to_words(for_voice(text)) for phone in word["phones"]).replace("ɔ", "o")
    assert said in sounds and not_said not in sounds


@pytest.mark.parametrize(
    "text, said",
    [
        ("Il est neuf heures et quart", "ilɛnœvœʁekaʁ"),
        ("De neuf heures à midi", "dənœvœʁamidi"),
        ("Où sont les WC ?", "usɔ̃levese"),
        ("Où sont les WC ?", "usɔ̃ledubləvese"),
        ("Je regarde YouTube", "ʒəʁəɡaʁdjutub"),
        ("Je regarde YouTube", "ʒəʁəɡaʁdjutyb"),
        ("J'aime les bd", "ʒɛmlebede"),
        ("Vous etes en retard", "vuzɛtɑ̃ʁətaʁ"),
        ("À Orly", "aɔʁli"),
        ("La CPAM", "lasepam"),
        ("Peut-on habiter ici ?", "pøtɔ̃abiteisi"),
        ("Peut-on habiter ici ?", "pøtɔ̃nabiteisi"),
        ("Il fait mauvais aujourd'hui", "ilfɛmovɛoʒuʁdyi"),
        ("Il est grand en photo", "ilɛɡʁɑ̃ɑ̃foto"),
        ("Il est grand en photo", "ilɛɡʁɑ̃foto"),
        ("J'habite à Cergy", "ʒabitasɛʁʒi"),
    ],
)
def test_common_speech_that_was_marked(text, said):
    assert assess(text, said)["score"] == 100


@pytest.mark.parametrize(
    "text, said",
    [
        ("J'ai deux fils", "ʒedøfil"),
        ("Mes fils sont grands", "mefilsɔ̃ɡʁɑ̃"),
        ("Il est neuf heures et quart", "ilɛnœfœʁekaʁ"),
    ],
)
def test_common_mistakes_that_got_full_marks(text, said):
    assert assess(text, said)["score"] < 100


def test_the_voice_says_the_v_of_neuf_heures():
    words = text_to_words("neuf heures et quart", for_voice("neuf heures et quart"))
    assert words[0]["phones"][-1] == "v"


@pytest.mark.parametrize("text, blocks", [("un train habituel", False), ("un train haut", True)])
def test_only_some_h_block_a_link(text, blocks):
    said = "".join(sum((word["phones"] for word in text_to_words(text)), []))
    said = said.replace("tʁɛ̃", "tʁɛ̃n")
    assert ("blocks it" in str(assess(text, said))) == blocks


@pytest.mark.parametrize(
    "text, heard, name, changed",
    [
        ("un restaurant italien", "œ̃ʁɛstoʁɑ̃italjɛ̃", "+t vowel", "œ̃ʁɛstoʁɑ̃titaljɛ̃"),
        ("un café et une bière", "œ̃kafeynbjɛʁ", "+t vowel", "œ̃kafetynbjɛʁ"),  # one "é" for the two that meet
        ("Ça fait vingt euros", "safɛvɛ̃tøʁo", "-t vowel", "safɛvɛ̃øʁo"),
        ("T'as compris ?", "takɔ̃pʁi", "+s end", "takɔ̃pʁis"),
        ("les amis", "lezami", "z>s", "lesami"),
        ("C'est important", "sɛtɛ̃pɔʁtɑ̃", "ɛ̃>im", "sɛtimpɔʁtɑ̃"),
        ("la rue", "laʁu", "another sound", "laʁy"),
        ("le soir", "ləswa", "missing or extra", "ləswaʁ"),
    ],
)
def test_what_else_may_have_been_said(text, heard, name, changed):
    heard = split_phones(heard)
    found = ["".join(heard[:start] + said + heard[end:]) for n, start, end, said in doubts(text, heard) if n == name]
    assert unicodedata.normalize("NFD", changed) in found


def test_no_likely_mistakes_where_much_was_different():
    names = {name for name, *_ in doubts("un restaurant italien", split_phones("œ̃ʁɛstlibjɛ̃"))}
    assert names == {"another sound", "missing or extra"}


def test_the_last_letter_of_a_name_may_be_said():
    names = {name for name, *_ in doubts("Je vais à Saint-Tropez", split_phones("ʒəvɛasɛ̃tʁope"))}
    assert "+z end" not in names


@pytest.mark.parametrize(
    "phrase, heard, tip",
    [
        ("un grand hôtel", "œ̃ɡʁɑ̃tɛl", "I did not hear the link between “grand” and “hôtel”."),
        ("un thé et un café", "œ̃tɛtœ̃kafe", "I heard “t” between “et” and “un”."),
        ("un thé et un café", "œ̃tedœ̃kafe", "I heard “t” between “et” and “un”."),
        ("Je cherche mes chaussures", "ʒətʃɛʁtʃmitʃosyʁ", "I heard “t” before the “ch” of “cherche”."),
        ("Je cherche mes chaussures", "ʒətʃɛʁtymetʃosyʁ", "I heard “t” before the “ch” of “cherche”."),
    ],
)
def test_the_tip_is_about_the_mistake_and_not_about_what_it_does_to_the_sounds_around_it(phrase, heard, tip):
    assert assess(phrase, heard)["tips"][0]["what"] == tip


def test_the_vowel_of_important():
    assert "Say “è”, not “i”" in assess("C'est important", "sɛtimpɔʁtɑ̃")["tips"][0]["advice"]


@pytest.mark.parametrize(
    "phrase, right", [("C'est un fait", True), ("Quelqu'un fait du bruit", False), ("Il fait froid", False)]
)
def test_the_t_of_un_fait(phrase, right):
    """The noun is said with or without its "t", the verb always without it."""
    heard = {"C'est un fait": "sɛtœ̃fɛt", "Quelqu'un fait du bruit": "kɛlkœ̃fɛtdybʁɥi", "Il fait froid": "ilfɛtfʁwa"}[
        phrase
    ]
    assert (assess(phrase, heard)["score"] == 100) == right
    assert assess("C'est un fait", "sɛtœ̃fɛ")["score"] == 100


def correction(text, heard):
    """What the page shows: the phrase with the letters of the main mistake in [], what was said and what is right."""
    result = assess(text, heard)
    marks = [mark | {"word": w} for w, word in enumerate(result["words"]) for mark in word["phones"] if "at" in mark]
    mistakes = marks + result["extras"]
    main = next(mistake for mistake in mistakes if mistake["what"] == result["tips"][0]["what"])
    words = [word["text"] for word in result["words"]]
    places = {(mistake["word"], *mistake["at"]) for mistake in mistakes if mistake["same"] == main["same"]}
    for word, start, end in sorted(places, reverse=True):
        words[word] = f"{words[word][:start]}[{words[word][start:end]}]{words[word][end:]}"
    return f"{' '.join(words)}: {main['wrong']} → {main['right']}"


@pytest.mark.parametrize(
    ("text", "heard", "shown"),
    [
        ("la rue", "laʁu", "la r[u]e: ou → u"),
        ("la rue", "laʁo", "la r[u]e: o → u"),
        ("J'ai deux chats", "ʒedʃa", "J'ai d[eu]x chats: nothing → eu"),
        ("un grand hôtel", "œ̃ɡʁɑ̃otɛl", "un gran[d] hôtel: grand | hôtel → grand‿t‿hôtel"),
        ("Les hôtels sont grands", "leʁotɛlsɔ̃ɡʁɑ̃", "Le[s] hôtels sont grands: Les | hôtels → Les‿z‿hôtels"),
        ("un client important", "œ̃klijɑ̃tɛ̃pɔʁtɑ̃", "un clien[t] important: client‿t‿important → client | important"),
        ("C'est l'heure", "sɛləœʁ", "C'est [l'heure]: le heure → l'heure"),
        ("T'as raison", "tyaʁɛzɔ̃", "[T'as] raison: tu as → t'as"),
        ("Tu as raison", "taʁɛzɔ̃", "T[u] as raison: t'as → tu as"),
        ("Je ne veux pas", "ʒəvøpa", "Je [ne] veux pas: nothing → ne"),
        # the same mistake in every place
        ("Il part à Paris", "ilbaʁabaʁi", "Il [p]art à [P]aris: b → p"),
        ("la télé", "latili", "la t[é]l[é]: i → é"),
        ("les enfants", "lezɔ̃fɔ̃", "les [en]f[an]ts: on → en (an)"),
        # the right one of several letters
        ("la semaine", "lasimɛn", "la s[e]maine: i → e (le)"),
        ("la station", "lastakjɔ̃", "la sta[t]ion: k → s"),
        ("madame", "madɛm", "mad[a]me: è → a"),
        ("Elle travaille", "ɛltʁavɛj", "Elle trav[a]ille: è → a"),
        ("Il en reste six", "ilɑ̃ʁɛstsik", "Il en reste si[x]: k → s"),
        ("la clé", "laklɛ", "la cl[é]: è (mère) → é (été)"),
        # a consonant for "y" or "ou", and the other way round
        ("C'est ma fille", "sɛmafil", "C'est ma fi[ll]e: l → y"),
        ("bonjour", "bɔ̃juʁ", "bon[j]our: y → j"),
        ("la rue", "lahy", "la [r]ue: h → r"),
        # sounds that are written together
        ("ce soir", "səsvaʁ", "ce s[oi]r: va → oi (wa)"),
        ("ce soir", "səsɔjʁ", "ce s[oi]r: oy → oi (wa)"),
        ("ce soir", "səsaʁ", "ce s[oi]r: a → oi (wa)"),
        ("C'est lui", "sɛlwi", "C'est l[ui]: oui → ui"),
        ("la cuisine", "lakuzin", "la c[ui]sine: ou → ui"),
        ("C'est un ami", "sɛtynami", "C'est [un] ami: une → un"),
        ("C'est une amie", "sɛtœ̃nami", "C'est [un]e amie: un → une"),
        ("un taxi", "œ̃tasi", "un ta[x]i: s → x (ks)"),
        # a vowel and an "n"
        ("Maman chante", "mamanʃɑ̃t", "Mam[an] chante: anne → an"),
        ("Je suis en retard", "ʒəsyizɛnʁətaʁ", "Je suis [en] retard: ène → en (an)"),
        ("Bonsoir", "bɔnswaʁ", "B[on]soir: onne → on"),
        ("Bonne journée", "bɔ̃ʒuʁne", "B[onn]e journée: on → onne"),
        ("bon", "bɔ̃n", "b[on]: on-n → on"),
        # an added sound, with its neighbour and in its own word
        ("la clé", "laklej", "la cl[é]: éy → é"),
        ("à gauche", "aɡowʃ", "à g[au]che: ow → o"),
        ("Il fait trop chaud", "ilfɛtʃʁoʃo", "Il fait [t]rop chaud: tch → t"),
        ("Il fait trop chaud", "ilfejtʁoʃo", "Il f[ai]t trop chaud: éy → è"),
        ("la vie", "lavɛi", "la v[i]e: è-i → i"),
        ("Il part", "ilmpaʁ", "Il [p]art: mp → p"),
        ("C'est en août", "sɛtɑ̃naut", "C'est en [aoû]t: a-ou → ou"),
        ("la montagne", "lamɔ̃taɡn", "la monta[gn]e: g-n → gn (ny)"),
        ("la station", "laestasjɔ̃", "la [s]tation: é-s → s"),
        # silent letters
        ("C'est trop petit", "sɛtʁopətit", "C'est trop peti[t]: t → silent"),
        ("C'est le prix", "sɛləpʁiks", "C'est le pri[x]: ks → silent"),
        ("Elles parlent français", "ɛlpaʁlɛntfʁɑ̃sɛ", "Elles parl[ent] français: ent → silent"),
        ("Mon frère habite ici", "mɔ̃fʁɛʁhabitisi", "Mon frère [h]abite ici: h → silent"),
        ("sept euros", "sɛptøʁo", "se[p]t euros: p → silent"),
        ("Il va manger", "ilvamɑ̃ʒeʁ", "Il va mange[r]: r → silent"),
    ],
)
def test_what_the_page_shows_of_a_mistake(text, heard, shown):
    assert correction(text, heard) == shown


@pytest.mark.parametrize(
    ("text", "heard", "what", "advice"),
    [
        ("la rue", "laʁi", "I heard “i”", "Your tongue is right. Now make a small circle"),
        ("ce soir", "səsɔjʁ", "I heard “oy”. It should be “oi”, said “wa”", "Say “wa”, in one beat"),
        ("C'est une amie", "sɛtœ̃nami", "This sounded like “un”", "starts with the “u” of “tu”"),
        ("Maman chante", "mamanʃɑ̃t", "“an” as in “sans”", "stop before your tongue touches"),
        ("la clé", "laklej", "extra “y” in “clé”", "There is no “y” there"),
        ("à gauche", "aɡowʃ", "extra “w” in “gauche”", "Keep your lips still"),
        ("Il fait trop chaud", "ilfɛtʃʁoʃo", "extra “ch” in “trop”", "Say a clean “t”"),
        ("la vie", "lavɛi", "extra “è” in “vie”", "Say only “i”, with no “è” before it"),
        ("Il part", "ilmpaʁ", "extra “m” in “part”", "out of your nose"),
        ("Mon frère habite ici", "mɔ̃fʁɛʁhabitisi", "“h” in “habite”", "The “h” is never said"),
        ("C'est trop petit", "sɛtʁopətit", "at the end of “petit”", "Do not say this letter"),
    ],
)
def test_the_tip_fits_the_letters_that_are_shown(text, heard, what, advice):
    [tip] = assess(text, heard)["tips"]
    assert what in tip["what"] and advice in tip["advice"]


def test_every_correction_of_the_lessons_can_be_read():
    """Each sound of each phrase left out, replaced by another one, or with another one before it."""
    for text in {phrase for lesson in LESSONS for phrase in lesson["say"]}:
        words = text_to_words(text)
        sounds = [phone for word in words for phone in word["phones"]]
        for i, said in itertools.product(range(len(sounds)), ("", "t", "n", "ʁ", "i", "ɛ", "ɑ̃", "w", "j")):
            for heard in ([*sounds[:i], said, *sounds[i + 1 :]], [*sounds[:i], said, *sounds[i:]]):
                result = compare(words, "".join(heard))
                marks = [mark for word in result["words"] for mark in word["phones"]]
                for mistake in [mark for mark in marks if "what" in mark] + result["extras"]:
                    wrong, right, (start, end) = mistake["wrong"], mistake["right"], mistake["at"]
                    assert wrong and right and mistake["advice"] and wrong != right and start < end, (text, heard)
                    silent = "silent here" in mistake["advice"] or "never said." in mistake["advice"]
                    assert silent <= (right == "silent") or "|" in wrong + right, (text, heard, mistake)


@pytest.mark.parametrize(
    ("right", "other", "why"),
    [
        ("Jean", "Jeanne", "“Jeanne” ends with a clear “n”. “Jean” does not."),
        ("une livre", "un livre", "“une” starts like “tu” and has an “n”. “un” goes through the nose."),
        ("le dessert", "le désert", "“le dessert” has “s” as in “sac”. “le désert” has “z” as in “zéro”."),
        ("préfère", "préféré", "“préféré” ends with “é” as in “été”. “préfère” does not."),
        ("il entre", "il rentre", "“il rentre” has one more “r” than “il entre”."),
        ("Tu viens.", "Tu viens ?", "“Tu viens ?” goes up at the end."),
        ("je ne sais pas", "je sais pas", "“je ne sais pas” has “ne”. “je sais pas” does not."),
        ("trente euros", "treize euros", "“treize” has “è” and a “z”. “trente” has “an” and a “t”."),
    ],
)
def test_why_two_words_are_not_the_same(right, other, why):
    assert difference(right, other) == why


def test_every_pair_of_the_lessons_has_a_reason():
    for lesson in LESSONS:
        for right, other in lesson.get("pairs", []) + lesson.get("real", []):
            assert difference(right, other) and difference(other, right), (right, other)
