"""Makes second_look.npz, the small checks that catch sounds the recogniser corrects by itself.

    uv run --with pyarrow --with soundfile --with scipy python tools/train_second_look.py

It learns from recordings of French volunteers (Common Voice) and, for "an" and "on", from
two computer voices. It takes about 10 minutes and downloads about 270 MB. One speaker in four is kept aside to set how sure a check
must be: it may wrongly change at most 3% of the sounds of real French speakers.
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
from models import NASAL, SECOND_LOOK, SWAPS, Recogniser, Voice, around, download  # noqa: E402
from phonetics import align, text_to_words  # noqa: E402

REPO = "Cnam-LMSSC/common_voice_13_french_phoneme"
REVISION = "94085a496c914df56fd3834986c73085eaa768f4"
FILE = "data/test-00000-of-00002.parquet"
RECORDINGS = 1400
FALSE_ALARMS = 0.03
VOWELS = "aeɛioɔuyøœəɑ"
# Not the voice of the app, so that the tests stay fair.
OTHER_VOICES = ["fr/fr_FR/upmc/medium/fr_FR-upmc-medium.onnx", "fr/fr_FR/upmc/medium/fr_FR-upmc-medium.onnx.json"]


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
    other, before_vowel, texts = [], [], []

    for n, (speaker, text, audio) in enumerate(recordings(path)):
        sounds, frames = recogniser.listen(audio)
        phones, held = with_frames(sounds), int(speaker[:8], 16) % 4 == 0
        texts.append(text)
        for want, got, frame in matches(text, phones):
            if want == got:
                (held_out if held else train)[want].append(around(frames, frame))
        for (vowel, start), (after, end) in zip(phones, phones[1:]):
            if vowel[0] not in VOWELS or pick.random() > 0.3:
                continue
            if after == "s":
                train["s frames"] += [*frames[end : end + 3]]
            elif after not in ("z", "ʃ", "ʒ") and held:
                before_vowel.append(frames[start:end])
            elif after not in ("z", "ʃ", "ʒ"):
                other += [*frames[start:end][:4]]
        if n % 100 == 0:
            print(n, "recordings", flush=True)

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


if __name__ == "__main__":
    main()
