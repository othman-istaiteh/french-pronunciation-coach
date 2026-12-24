# French Pronunciation Coach

Type a French phrase, listen to it, say it, and see which sounds to work on.

The **Tutorial** tab has short lessons on sounds that learners often find hard. Most of them show how to make a sound, let you hear and guess the difference between two words, check you when you say it, and explain how it is written. There are 39, from single sounds to liaison, rhythm and reading, in `static/lessons.json`. Choose your first language to start with the sounds that are often hard for its speakers.

Everything runs on your own computer. Your recordings and the phrases you type are never saved or sent anywhere. The page only remembers your last lesson and your first language, in your browser.

## Run it

You need about 3 GB of free disk space. The first start downloads the speech models (about 450 MB). After that the app works offline.

### With uv (macOS, Windows, Linux)

1. [Install uv](https://docs.astral.sh/uv/getting-started/installation/). It installs the right Python and all the packages for you.
2. Get the code and start the app:

   ```bash
   git clone https://github.com/othman-istaiteh/french-pronunciation-coach.git
   cd french-pronunciation-coach
   uv run app.py
   ```

3. Open <http://localhost:8000> and allow the microphone.

Intel Macs need Docker, because PyTorch no longer supports them directly.

### With Docker

```bash
docker compose up --build
```

Then open <http://localhost:8000>. Use `localhost` and not an IP address, because browsers only allow the microphone there.

If port 8000 is taken, set the `PORT` environment variable, or change the first `8000` in `compose.yaml` when using Docker.

## How it works

1. [espeak-ng](https://github.com/espeak-ng/espeak-ng) turns the phrase into the sounds a French speaker would make.
2. A [wav2vec2 model](https://huggingface.co/Cnam-LMSSC/wav2vec2-french-phonemizer-v2) writes down the sounds in your recording. It tends to correct mistakes by itself, so the app takes a second look inside the model for “ou” said instead of “u”, for “an” and “on” mixed up, and for the “s” of “plus”.
3. The app lines the two up, scores them, and explains the main sound to work on.

The score is a guide and not an exam. The recogniser makes mistakes too, especially with background noise. It is less reliable on single short words, and it can still miss an English “oo” said instead of “u”. It often misses the “s” of “plus” at the end of a phrase, so the app accepts both ways of saying it where both exist. It rarely notices a missing liaison after “vous” or “nous”.

| File | What it does |
| --- | --- |
| `app.py` | Web server |
| `phonetics.py` | Text to sounds, scoring and tips |
| `models.py` | Speech recognition and the French voice |
| `second_look.npz` | The small checks for the second look, made by `tools/train_second_look.py` |
| `static/` | The web page, with the lessons in `lessons.json` and real voices in `voices/` |

## Tests

```bash
uv run pytest              # fast, no downloads
uv run pytest -m models -s # runs the real speech models and shows what they got wrong
uv run pytest -m browser   # clicks through the page in Chromium, Firefox or WebKit
uv run ruff format         # formats the Python code
```

The browser tests need `uv run playwright install chromium` once. To use another browser, install it the same way and set `BROWSER` to `firefox` or `webkit`.

GitHub runs all of these on every pull request, and they must pass before it can be merged.

The phrases for the second command are in `tests/phrases.csv`, and typical mistakes of English, Arabic and Spanish speakers are in `tests/accents.csv`. To add a case to the first file, add a line with the phrase. To test a mistake, also give a spelling that makes the voice say it wrong, and the sound the app should mark.

## License

The code is under the [MIT License](LICENSE). The lessons, the recordings and `second_look.npz` keep the terms of their sources, listed below, and `second_look.npz` should be treated as non-commercial. The [speech recogniser](https://huggingface.co/Cnam-LMSSC/wav2vec2-french-phonemizer-v2) is for non-commercial use only (CC BY-NC 4.0). The app also uses [Piper](https://github.com/OHF-Voice/piper1-gpl) and [espeak-ng](https://github.com/espeak-ng/espeak-ng) (both GPL-3.0, which would also apply to a packaged version of the app) with a French voice trained on the [SIWIS dataset](https://datashare.is.ed.ac.uk/handle/10283/2353) (CC BY 4.0). That voice started from one trained on the [Hi-Fi TTS dataset](https://www.openslr.org/109/) by NVIDIA (CC BY 4.0). `second_look.npz` was made from [Common Voice recordings](https://huggingface.co/datasets/Cnam-LMSSC/common_voice_13_french_phoneme) prepared by Cnam-LMSSC (CC BY 4.0) and the [UPMC voices](https://huggingface.co/rhasspy/piper-voices/tree/main/fr/fr_FR/upmc/medium) of Piper (CC BY-SA 4.0).

Some words, phrases and explanations in the lessons are adapted from [Français interactif](https://www.laits.utexas.edu/fi/) by COERLL, University of Texas at Austin ([CC BY 3.0](https://creativecommons.org/licenses/by/3.0/)).

The real voices in `static/voices/` are from the [Multilingual Spoken Words Corpus](https://huggingface.co/datasets/MLCommons/ml_spoken_words) by MLCommons ([CC BY 4.0](https://creativecommons.org/licenses/by/4.0/)), made from Common Voice recordings. They were trimmed, evened out in volume and converted to MP3. `sources.tsv` lists the original clips.
