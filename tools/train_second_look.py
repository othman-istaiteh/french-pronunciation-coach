"""Makes second_look.npz, the small checks that catch sounds the recogniser corrects by itself.

    uv run --with pyarrow --with soundfile --with scipy python tools/train_second_look.py

It learns from recordings of French volunteers (Common Voice) and from computer voices that make mistakes.
It takes one to two hours, needs 8 GB of memory and downloads about 350 MB. One speaker in four
is kept aside to set how sure a check must be before it may change what was heard.

There are two kinds of checks. Four small ones look at a single sound: "an" and "on", "u" and "ou", the s of "plus".
They may wrongly change at most 3% of the sounds of real French speakers. The large one knows all sounds. With the
phrase that should be said, it compares what was heard with what else may have been said (doubts() in phonetics.py).
"""

import io
import random
import re
import sys
from collections import defaultdict
from math import gcd
from pathlib import Path

import numpy as np
import pyarrow.parquet as pq
import soundfile as sf
import torch
from huggingface_hub import hf_hub_download
from piper_tts import PiperVoice, SynthesisConfig
from scipy.signal import resample_poly

sys.path.insert(0, str(Path(__file__).parents[1]))
from models import (  # noqa: E402
    NASAL,
    SECOND_LOOK,
    SOUNDS,
    SWAPS,
    Recogniser,
    Voice,
    around,
    download,
    how_well_they_fit,
    sound_numbers,
    with_silence,
)
from phonetics import align, assess, doubts, for_voice, split_phones, text_to_words  # noqa: E402

REPO = "Cnam-LMSSC/common_voice_13_french_phoneme"
REVISION = "94085a496c914df56fd3834986c73085eaa768f4"
FILE = "data/test-00000-of-00002.parquet"
RECORDINGS = 5000
FOR_SMALL_CHECKS = 1400  # of these
FALSE_ALARMS = 0.03
# How much better the expected sound must fit before a mistake is taken back. In the pairs of words of the lessons, said
# by three computer voices, 5.4 was the most that a wrong word got.
TAKE_BACK = {"another sound": 6, "missing or extra": 3}
VOWELS = "aeɛioɔuyøœəɑ"
# Not the voice of the app, so that the tests stay fair.
OTHER_VOICES = ["fr/fr_FR/upmc/medium/fr_FR-upmc-medium.onnx", "fr/fr_FR/upmc/medium/fr_FR-upmc-medium.onnx.json"]
MANY_VOICES = ["fr/fr_FR/mls/medium/fr_FR-mls-medium.onnx", "fr/fr_FR/mls/medium/fr_FR-mls-medium.onnx.json"]
WITH_MISTAKES = 3200  # phrases said by them
# What the computer voices say instead of a sound. A sound that is listed twice is chosen twice as often.
WRONG = {
    "ə": "e e e ɔ ø ɛ i u -", "e": "i i ɛ ej ej ə a", "ɛ": "e i a ej œ", "y": "u u u i ju", "u": "y y o ow",
    "ø": "u e ɛ ə œ", "œ": "u ɛ ə ɔ", "o": "u ɔ ow ow ɔ", "ɔ": "o u a ow", "a": "ə ə ɛ ɔ ɑ̃", "i": "e ɛ ɛi y ɪ",
    "ɛ̃": "ɛn in im ɑ̃ ɛ", "ɑ̃": "an ɔ̃ ɔ̃ am ɛ̃ a", "ɔ̃": "ɔn ɑ̃ ɑ̃ ɔm o", "œ̃": "yn œn ɛ̃ ɑ̃ y", "z": "s s s -",
    "s": "z ʃ", "ʒ": "ʃ dʒ dʒ j z", "ʃ": "tʃ tʃ s ʒ", "ʁ": "ɡ l w -", "ɥ": "w w y u", "w": "v u", "j": "i ʒ",
    "t": "d -", "d": "t", "p": "b", "b": "p v", "k": "ɡ", "ɡ": "k ʒ", "v": "b f w", "f": "v p", "l": "ʁ n -",
    "m": "n", "n": "m ɲ -", "ɲ": "n ni",
}  # fmt: skip


def recordings(path):
    """Short ones, in a random but fixed order: speaker, text and 16 kHz audio."""
    order, table = random.Random(0), pq.ParquetFile(path)
    found = 0
    for group in order.sample(range(table.num_row_groups), table.num_row_groups):
        rows = table.read_row_group(group).to_pylist()
        for row in order.sample(rows, len(rows)):
            audio, rate = sf.read(io.BytesIO(row["audio"]["bytes"]), dtype="float32", always_2d=True)
            text = row["sentence"].replace("’", "'")
            if not 1.5 < len(audio) / rate < 6 or re.search(r"\d", text):
                continue
            factor = gcd(rate, 16_000)
            yield (
                row["client_id"],
                text,
                resample_poly(audio.mean(axis=1), 16_000 // factor, rate // factor).astype("f4"),
            )
            found += 1
            if found == RECORDINGS:
                return


def fit(no, yes):
    """Logistic regression. Returns the weights and bias for the unscaled features."""
    x = torch.tensor(np.concatenate([no, yes]))
    y = torch.cat([torch.zeros(len(no)), torch.ones(len(yes))])
    mean, spread = x.mean(0), x.std(0) + 1e-5
    x = (x - mean) / spread
    weights, bias = torch.zeros(x.shape[1], requires_grad=True), torch.zeros(1, requires_grad=True)
    optimiser = torch.optim.LBFGS([weights, bias], max_iter=60)
    balance = torch.tensor(len(no) / len(yes))

    def loss():
        optimiser.zero_grad()
        value = torch.nn.functional.binary_cross_entropy_with_logits(x @ weights + bias, y, pos_weight=balance)
        value = value + 0.02 * (weights**2).sum()
        value.backward()
        return value

    optimiser.step(loss)
    weights = (weights / spread).detach()
    return weights.numpy(), (bias - mean @ weights).item()


def main():
    path = hf_hub_download(REPO, FILE, repo_type="dataset", revision=REVISION)
    recogniser, pick = Recogniser(second_look=None), random.Random(0)
    train, held_out = defaultdict(list), defaultdict(list)  # sound -> features
    other, before_vowel, texts, more_texts = [], [], [], []
    lines, kept_aside = [], []  # recordings for the large check

    for n, (speaker, text, audio) in enumerate(recordings(path)):
        sounds, frames = recogniser.listen(audio)
        phones, held = with_frames(sounds), int(speaker[:8], 16) % 4 == 0
        heard = split_phones("".join(symbol for symbol, _ in sounds).replace("|", " "))
        if held:
            kept_aside.append((text, sounds, frames.astype("f2")))
        elif len(heard) > 3:
            lines.append((frames.astype("f2"), sound_numbers(heard)))
            more_texts.append(text)
        if n % 100 == 0:
            print(n, "recordings", flush=True)
        if n >= FOR_SMALL_CHECKS:
            continue
        texts.append(text)
        for want, got, frame in matches(text, phones):
            if want == got:
                (held_out if held else train)[want].append(around(frames, frame))
        for (vowel, start), (after, end) in zip(phones, phones[1:]):
            if vowel[0] not in VOWELS or pick.random() > 0.3:
                continue
            if after == "s":
                train["s frames"] += [*frames[end : end + 3].copy()]
            elif after not in ("z", "ʃ", "ʒ") and held:
                before_vowel.append(frames[start:end].copy())
            elif after not in ("z", "ʃ", "ʒ"):
                other += [*frames[start:end][:4].copy()]

    # French speakers do not mix up "an" and "on", so a computer voice does it for them.
    for sound, instead in SWAPS[:2]:
        for features, label in mixed_up(recogniser, texts, sound, instead):
            train[label] += [features] * 2

    checks = {}
    for heard, said in SWAPS:
        weights, bias = fit(train[heard], train[said])
        limit = np.quantile(np.array(held_out[heard]) @ weights + bias, 1 - FALSE_ALARMS)
        found = np.mean(np.array(held_out[said]) @ weights + bias > limit)
        print(f"/{heard}/ or /{said}/: tells {found:.0%} apart, {len(held_out[said])} examples")
        checks[heard + said] = np.array([bias - limit, *weights], dtype="f4")

    weights, bias = fit(other, train["s frames"])
    limit = np.quantile([(part @ weights + bias).max() for part in before_vowel], 1 - FALSE_ALARMS)
    checks["plus"] = np.array([bias - limit, *weights], dtype="f4")

    lines += said_with_mistakes(recogniser, more_texts)
    checks |= fit_sounds(lines)
    recogniser.checks = {name: array.astype("f4") for name, array in checks.items()}
    limits = set_limits(recogniser, kept_aside)
    print({name: round(float(limit), 1) for name, limit in limits.items()})
    checks |= {"doubts": np.array([*limits]), "limits": np.array([*limits.values()], dtype="f4")}
    np.savez_compressed(SECOND_LOOK, **checks)
    print("saved", SECOND_LOOK)


def with_frames(sounds):
    phones = []
    for symbol, frame in sounds:
        if symbol.isalpha():
            phones.append((symbol, frame))
        elif symbol == NASAL and phones:
            phones[-1] = (phones[-1][0] + NASAL, phones[-1][1])
    return phones


def matches(text, phones):
    """Expected sound, heard sound and its frame, for every sound that was heard."""
    expected = [phone for word in text_to_words(text) for phone in word["phones"]]
    frames = iter(phones)
    for want, got in align(expected, [phone for phone, _ in phones]):
        if got is not None:
            yield want, got, next(frames)[1]


def mixed_up(recogniser, texts, sound, instead, sentences=30):
    model, config = download(Voice.REPO, Voice.REVISION, OTHER_VOICES)
    voice = PiperVoice.load(model, config_path=config)
    done = 0
    for text in texts:
        ipa = "".join("".join(part) for part in voice.phonemize(text))
        if sound not in ipa or len(text) > 45:
            continue
        for speaker in (0, 1):
            for said in (sound, instead):
                chunks = voice.synthesize(f"[[{ipa.replace(sound, said)}]]", SynthesisConfig(speaker_id=speaker))
                audio = np.concatenate([chunk.audio_float_array for chunk in chunks])
                audio = resample_poly(audio, 320, 441).astype("f4")  # 22.05 to 16 kHz
                heard, frames = recogniser.listen(audio)
                for want, _, frame in matches(text, with_frames(heard)):
                    if want == sound:
                        yield around(frames, frame), said
        done += 1
        if done == sentences:
            return


def said_with_mistakes(recogniser, texts):
    """Features and sounds of phrases with many mistakes, said by 125 computer voices."""
    model, config = download(Voice.REPO, Voice.REVISION, MANY_VOICES)
    voice, pick = PiperVoice.load(model, config_path=config), random.Random(1)
    # The checks only use the first layers.
    recogniser.model.wav2vec2.encoder.layers = recogniser.model.wav2vec2.encoder.layers[
        : max(Recogniser.MIDDLE_LAYERS) + 1
    ]
    texts = list(dict.fromkeys(text for text in texts if len(text) < 60))
    for n in range(WITH_MISTAKES):
        ipa = "".join("".join(part) for part in voice.phonemize(for_voice(texts[n % len(texts)])))
        words = add_mistakes([phones for word in ipa.split() if (phones := split_phones(word))], pick)
        style = SynthesisConfig(
            speaker_id=pick.randrange(125), length_scale=pick.uniform(1, 1.6), noise_scale=0.333, noise_w_scale=0.333
        )
        chunks = voice.synthesize(f"[[{' '.join(map(''.join, words))}]]", style)
        audio = resample_poly(np.concatenate([chunk.audio_float_array for chunk in chunks]), 320, 441).astype("f4")
        _, frames = recogniser.listen(with_silence(audio))
        yield frames.astype("f2"), sound_numbers([phone for word in words for phone in word])
        if n % 100 == 0:
            print(n, "phrases with mistakes", flush=True)


def add_mistakes(words, pick):
    """Swap sounds, and add sounds where learners add them: at the end of a word, in a link, between consonants."""
    result = []
    for w, word in enumerate(words):
        following, said = words[w + 1] if w + 1 < len(words) else None, []
        for i, phone in enumerate(word):
            wrong = WRONG.get(phone, phone).split() if pick.random() < 0.12 else [phone]
            said += split_phones(pick.choice(wrong).replace("-", ""))
            if i + 1 < len(word) and not is_vowel(phone) and not is_vowel(word[i + 1]) and pick.random() < 0.06:
                said.append("ə")
        if is_vowel(word[-1]):
            link = following and is_vowel(following[0])
            if pick.random() < (0.45 if link else 0.1 if following else 0.3):
                said.append(pick.choice("ttttzzznnnshjw" if link else "ttttsssszpnʁd"))
        elif len(word) > 1 and pick.random() < 0.08:
            said = [*said, "ə"] if pick.random() < 0.5 else said[:-1]
        if is_vowel(word[0]) and pick.random() < 0.08:
            said.insert(0, "h")
        if said:
            result.append(said)
    return result


def is_vowel(phone):
    return phone[0] in VOWELS


def fit_sounds(lines, size=128, rounds=12, batch=24):
    """A small network that says which sound is in a frame, from the middle layers. It learns from whole lines (CTC)."""
    torch.manual_seed(0)
    pick = np.random.default_rng(0)
    sample = np.concatenate([frames[::5] for frames, _ in lines]).astype("f4")
    mean, spread = torch.tensor(sample.mean(0)), torch.tensor(sample.std(0) + 1e-5)
    hidden, sounds = torch.nn.Linear(len(mean), size), torch.nn.Linear(size, len(SOUNDS))
    weights = [*hidden.parameters(), *sounds.parameters()]
    optimiser = torch.optim.AdamW(weights, lr=3e-3, weight_decay=0.05)
    steps = rounds * (len(lines) // batch) + 1
    speed = torch.optim.lr_scheduler.OneCycleLR(optimiser, 4e-3, total_steps=steps, pct_start=0.15)
    drop = torch.nn.functional.dropout
    for n in range(rounds):
        order = pick.permutation(len(lines))
        # Lines of about the same length together.
        parts = np.array_split(order, max(1, len(lines) // (batch * 20)))
        order = np.concatenate([sorted(part, key=lambda i: len(lines[i][0])) for part in parts])
        batches = [order[i : i + batch] for i in range(0, len(order) - batch + 1, batch)]
        pick.shuffle(batches)
        total = 0
        for chosen in batches:
            frames = [(torch.tensor(lines[i][0].astype("f4")) - mean) / spread for i in chosen]
            x = drop(torch.nn.utils.rnn.pad_sequence(frames), 0.2)
            likely = torch.log_softmax(sounds(drop(torch.relu(hidden(x)), 0.2)), -1)
            said = [lines[i][1] for i in chosen]
            loss = torch.nn.functional.ctc_loss(
                likely, torch.tensor(sum(said, [])), [*map(len, frames)], [*map(len, said)], zero_infinity=True
            )
            optimiser.zero_grad()
            loss.backward()
            optimiser.step()
            speed.step()
            total += loss.item()
        print(f"round {n + 1} of {rounds}: {total / len(batches):.3f}", flush=True)
    into, out = (hidden.weight / spread).detach(), sounds.weight.detach()
    arrays = {"hidden": into.T, "hidden bias": hidden.bias.detach() - into @ mean, "sounds": out.T}
    arrays["sounds bias"] = sounds.bias.detach()
    return {name: array.numpy().astype("f2" if array.dim() > 1 else "f4") for name, array in arrays.items()}


def set_limits(recogniser, recordings):
    """How much better than what was heard a mistake must fit. So much that these recordings get no new mark."""
    limits = {}
    for text, sounds, frames in recordings:
        frames = frames.astype("f4")
        heard = split_phones("".join(recogniser._look_again(sounds, frames)).replace("|", " "))
        found = [doubt for doubt in doubts(text, heard) if doubt[0] not in TAKE_BACK]
        lines = [heard] + [heard[:start] + said + heard[end:] for _, start, end, said in found]
        first, *others = how_well_they_fit(recogniser.sounds_in(frames), [*map(sound_numbers, lines)])
        for (name, *_), line, fit in zip(found, lines[1:], others):
            limit = limits.setdefault(name, 1)
            if fit - first > limit and marks(text, line) > marks(text, heard):
                limits[name] = fit - first
    return dict(sorted(limits.items())) | TAKE_BACK


def marks(text, heard):
    """How many sounds the app would correct."""
    result = assess(text, " ".join(heard))
    wrong = [phone for word in result["words"] for phone in word["phones"] if phone["status"] not in ("good", "")]
    return len(wrong) + len(result["extras"])


if __name__ == "__main__":
    main()
