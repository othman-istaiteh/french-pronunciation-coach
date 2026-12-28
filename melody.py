"""The line of a voice during a phrase, for the lesson about melody. The page draws it, and nothing is judged.

When a voice cannot be followed well, there is no line: a wrong one is worse than none. On 402 recordings
of French volunteers the direction at the end was never the opposite of what the program Praat measured. More than a third
of them got no line, mostly because the last vowel was short, whispered or creaky.
"""

import io
import wave

import numpy as np

import phonetics

SAMPLE_RATE = 16_000
HOP, HALF = 160, 640  # samples: one value every 10 ms, from the 80 ms around it
FRAME = 320  # samples in a frame of the recogniser
HEIGHTS = np.arange(-6, 29, 0.25)  # semitones above 100 Hz, from 71 to 530 Hz
VOWELS = phonetics.VOWELS | set("œə")
NASAL = "\u0303"  # the recogniser writes the tilde of /ɑ̃/ as a symbol of its own
SHORTEST = 8  # values, for the last vowel
HOLD, LONGEST = 12, 50  # frames that the last sound usually takes, and at most
OTHER_VOICE = 10  # values: somebody else is talking, or music plays
POINTS = 16  # for each word


def measure(words: list[list[str]], audio: np.ndarray, recogniser) -> dict | None:
    """A line for each word (its sounds are given), and whether the voice went "up" or "down" at the end.

    The heights are semitones above or below the middle of this voice, and None where it was silent.
    """
    from models import with_silence  # slow to import

    loudness = volume(audio[: len(audio) // HOP * HOP].reshape(-1, HOP))
    background = np.percentile(loudness, 10)
    if background > 0.1 * np.percentile(loudness, 95):  # other people, music or a fan
        return None
    audio = with_silence(audio)
    sounds, _ = recogniser.listen(audio)
    if not (found := find(words, sounds)):
        return None
    spans, last_vowel, last_sound = found
    heights = follow(audio, 2 * background)
    measured = np.flatnonzero(~np.isnan(heights))

    def at(frame):
        return (frame * FRAME - HALF) / HOP

    def between(start, end):
        return measured[(measured >= at(start)) & (measured < at(end))]

    ending = between(last_vowel, spans[-1][1])
    runs = np.split(ending, np.flatnonzero(np.diff(ending) > 5) + 1)
    in_time = at(last_sound + HOLD)  # what starts later is a noise after the phrase
    ending = next((run for run in runs if len(run) >= SHORTEST and run[0] < in_time), None)
    if ending is None or abs(np.diff(heights[ending])).max() > 5:  # a creaky voice jumps
        return None
    outside = (measured < at(spans[0][0])) | (measured > max(in_time, ending[-1] + 5))
    if outside.sum() > OTHER_VOICE:
        return None
    phrase = between(spans[0][0], spans[-1][1])
    phrase = phrase[phrase <= ending[-1]]
    before = phrase[phrase < ending[-1] - 11]
    if len(before) < 15:
        return None

    move = np.median(heights[ending[-9:]]) - np.median(heights[before])
    way = "up" if move > 0 else "down"
    from_the_end = heights[ending] - np.median(heights[ending[-5:]])
    turned = max(from_the_end) if way == "up" else -min(from_the_end)  # it ends high, but was already falling
    middle = np.median(heights[phrase])
    lines = []
    for start, end in spans:
        times = between(start, end)
        times = times[times <= ending[-1]]
        lines.append(draw(heights - middle, times[0], times[-1]) if len(times) else [])
    return {"words": lines, "end": way if abs(move) > 1 and turned < 2 else ""}


def draw(heights: np.ndarray, first: int, last: int) -> list[float | None]:
    points = np.linspace(first, last, POINTS).round().astype(int)
    return [
        None if np.isnan(heights[i]) else round(float(np.nanmean(heights[max(first, i - 2) : min(last, i + 2) + 1])), 1)
        for i in points
    ]


def volume(frames: np.ndarray) -> np.ndarray:
    return np.sqrt((frames**2).mean(axis=1))


def follow(audio: np.ndarray, quiet: float = 0) -> np.ndarray:
    """The height of the voice every 10 ms, and nan where there is no clear tone or the sound is too quiet."""
    count = (len(audio) - 2 * HALF) // HOP
    window = np.hanning(2 * HALF)
    frames = (audio - audio.mean())[np.arange(count)[:, None] * HOP + np.arange(2 * HALF)] * window

    def echo(x):
        """How much a sound looks like itself a little later."""
        return np.fft.irfft(abs(np.fft.rfft(x, 4 * HALF)) ** 2)[..., :HALF]

    fade = echo(window)
    echoes = echo(frames)
    echoes = echoes / (echoes[:, :1] + 1e-9) / (fade / fade[0])
    delays = SAMPLE_RATE / (100 * 2 ** (HEIGHTS / 12))
    whole, part = delays.astype(int), delays % 1
    likely = echoes[:, whole] * (1 - part) + echoes[:, whole + 1] * part
    loudness = volume(frames)
    likely[loudness < max(0.05 * loudness.max(), quiet)] = 0

    # The best way through all moments. A voice glides, so a jump, such as one to the octave, must be worth it.
    jump = 0.03 * abs(HEIGHTS[:, None] - HEIGHTS)
    total, came_from = likely[0], []
    for now in likely[1:]:
        ways = total - jump
        came_from.append(ways.argmax(axis=1))
        total = now + ways.max(axis=1)
    path = [total.argmax()]
    for back in reversed(came_from):
        path.append(back[path[-1]])
    path = np.array(path[::-1])
    clear = (likely[np.arange(count), path] > 0.5) & (HEIGHTS[path] < 27)  # a hiss ends up at the top
    return np.where(clear, HEIGHTS[path], np.nan)


def find(words: list[list[str]], sounds: list[tuple[str, int]]) -> tuple[list[tuple[float, float]], float, int] | None:
    """The frames of each word and the first ones of the last vowel and the last sound, if all of them were heard."""
    heard: list[tuple[str, int]] = []
    for symbol, frame in sounds:
        if symbol == NASAL and heard:
            heard[-1] = (heard[-1][0] + NASAL, heard[-1][1])
        else:
            heard += [(phone, frame) for phone in phonetics.split_phones(symbol)]
    if not heard:
        return None
    edges = [heard[0][1] - 5, *((a + b) / 2 for (_, a), (_, b) in zip(heard, heard[1:])), heard[-1][1] + LONGEST]
    expected = [(phone, word) for word, phones in enumerate(words) for phone in phones]
    times: list[list[float]] = [[] for _ in words]
    last_vowel = None
    i = j = 0
    for want, got in phonetics.align([phone for phone, _ in expected], [phone for phone, _ in heard]):
        if want and got:
            times[expected[i][1]] += edges[j : j + 2]
        if want and want[0] in VOWELS:
            last_vowel = edges[j] if got else None
        i += want is not None
        j += got is not None
    if last_vowel is None or not all(times):
        return None
    return [(min(span), max(span)) for span in times], last_vowel, heard[-1][1]


def read_voice(wav: bytes) -> np.ndarray:
    """The French voice, at the sample rate that the recogniser needs."""
    with wave.open(io.BytesIO(wav)) as file:
        rate, samples = file.getframerate(), np.frombuffer(file.readframes(file.getnframes()), dtype="<i2")
    times = np.arange(int(len(samples) * SAMPLE_RATE / rate)) * rate / SAMPLE_RATE
    return (np.interp(times, np.arange(len(samples)), samples) / 32768).astype(np.float32)
