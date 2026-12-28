# French Pronunciation Coach

Learn the sounds of French with 49 short lessons, from single sounds to rhythm, melody, liaison, numbers and fast French. It is for beginners and intermediate learners, and the explanations are in English.

- **A lesson** has up to three steps. **Learn** shows how to make a sound, with pictures of the lips and the tongue for many sounds, and has the spelling rules under "More rules". **Listen** lets you hear two words that differ in one sound, and then guess which one you hear. In **Say** you record one phrase after the other, as often as you like. Choose your first language to begin with the lessons that help its speakers most.
- **A mistake** is red in the phrase you said. Under it you see what you said, what is right, and one short tip. The app shows one mistake at a time, and the others are folded away. A ✓ marks the phrases you have said well, and the lessons with four of them.
- **Listening practice** plays words said by real people, and you choose which one you hear.
- **Phrases** has 100 everyday phrases for ten situations, such as the café, the train and the doctor. You can listen to each one and say it.
- **Check a phrase** lets you type any French phrase and say it. It shows which sound to work on.

Everything runs on your own computer. Your recordings and the phrases you type are never saved or sent anywhere. Other computers cannot open the page. It only remembers your progress (phrases said well and the last lesson) and your first language, in your browser, and your last recording stays in the open page until you reload or close it. On a shared computer, close the page when you finish.

The app is free for private and other non-commercial use. The speech recogniser does not allow commercial use, so a school that charges fees should first ask its makers. You need no account, and there are no adverts or purchases. The [License](#license) section has the details.

## Run it

You need about 3 GB of free disk space and 3 GB of free memory, and on a Mac, macOS 14.5 or newer with an up-to-date browser.

First get the code. On GitHub, press **Code**, then **Download ZIP**, and unpack the file (on Windows, right-click it and choose **Extract All**). A terminal is a window where you type commands. You paste one line and press Enter. Open one in the folder that contains `app.py` (Windows may show it as `app`):

- **Windows:** right-click inside the folder and choose **Open in Terminal**. On Windows 10, type `powershell` in the address bar of the folder window and press Enter.
- **Mac:** right-click the folder and choose **Services**, then **New Terminal at Folder**.
- **Linux:** right-click inside the folder and choose **Open in Terminal**.

If you have [Git](https://git-scm.com/downloads), you can type this in a terminal instead, and stay in it:

```bash
git clone https://github.com/othman-istaiteh/french-pronunciation-coach.git
cd french-pronunciation-coach
```

The first start downloads Python and the packages (up to 450 MB) and the speech models (about 450 MB). Let it finish, because an interrupted download starts again from the beginning. After that the app works offline.

### With uv (macOS, Windows, Linux)

On an Intel Mac or on Windows on ARM, use Docker instead (see below), because some of the packages are not available for them. To check, open **About This Mac** in the Apple menu, or **Settings**, **System**, **About** on Windows.

1. [Install uv](https://docs.astral.sh/uv/getting-started/installation/). It installs the right Python and all the packages for you. On Windows:

   ```powershell
   powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"
   ```

   On a Mac or Linux:

   ```bash
   curl -LsSf https://astral.sh/uv/install.sh | sh
   ```

   If Linux does not find `curl`, install it first (on Ubuntu, `sudo apt install curl`).

   Then close the terminal and open it again in the folder that contains `app.py`, or it will not find `uv`.
2. Start the app:

   ```bash
   uv run app.py
   ```

3. Wait until the terminal says "The speech models are ready", then open <http://localhost:8000>. When you press Record for the first time, the browser asks for the microphone. Allow it. Keep the terminal open while you use the app. The microphone is only on between Record and Stop, for 29 seconds at most.

Next time, open a terminal in the folder and type `uv run app.py` again. You can ignore warnings about `HF_TOKEN` and symlinks.

### With Docker

Install [Docker Desktop](https://docs.docker.com/get-started/get-docker/) and start it first.

```bash
docker compose up --build
```

Then open <http://localhost:8000>. Next time, `docker compose up` is enough. Always use `localhost`, because your progress is saved for that address.

### On an Android phone (test version)

The Android app has the same lessons and checks, and works without internet. It needs Android 8 or newer, about 600 MB of free space and a phone with at least 3 GB of memory. If the page stays empty, update **Android System WebView** in the Play Store. It is not in the Play Store.

1. Sign in to GitHub in the browser of your phone.
2. Open [this list](https://github.com/othman-istaiteh/french-pronunciation-coach/actions/workflows/android.yml?query=event%3Apush+branch%3Amaster+is%3Asuccess), and choose the newest entry. Take the app only from this list, because others show code that nobody has checked yet.
3. Under **Artifacts**, download **phone.apk** (about 250 MB).
4. Open it, and allow the installation when Android asks.

Many Samsung phones block every app that is not from a store, even after you allowed it. Then open **Settings**, **Security and privacy**, **Auto Blocker**, turn it off, install the app, and turn it on again.

To update the app, install the newest one over it. Android refuses this when the two were signed with different keys. Then remove the old one first, but this also deletes your progress. [android/README.md](android/README.md) explains how to build the app yourself.

### Stop it and update it

Press Ctrl+C in the terminal to stop the app. Closing the page in the browser does not stop it.

To update it, run `git pull`, or unpack a new ZIP file into a new folder and delete the old one. With Docker, run `docker compose up --build` once after that. If the new folder has another name, first run `docker compose down -v --rmi local` in the old one, or its files stay on your disk. The speech models are then downloaded again.

### If something goes wrong

- **It says ``Failed to spawn: `app.py` ``:** the terminal is in the wrong folder. Close it, open the folder that contains `app.py`, and open the terminal there. After you unpack a ZIP file, this is often a folder inside a folder of the same name.
- **uv shows an error about `pyproject.toml` or `uv.lock`:** your uv is too old. Install it again as in step 1.
- **Port 8000 is taken:** start the app with `PORT=8001 uv run app.py` (macOS, Linux) or `$env:PORT=8001; uv run app.py` (Windows PowerShell). With Docker, use `PORT=8001 docker compose up` or `$env:PORT=8001; docker compose up`, and open that port in the browser, whatever the app prints. Your progress is saved for each port, so use the same one every time.
- **Windows says that a DLL is missing or could not be loaded:** install the [Microsoft Visual C++ Redistributable](https://aka.ms/vs/17/release/vc_redist.x64.exe) and try again.
- **The models do not download:** some school and work networks block part of Hugging Face. Start the app with `HF_HUB_DISABLE_XET=1 uv run app.py` (macOS, Linux) or `$env:HF_HUB_DISABLE_XET=1; uv run app.py` (Windows PowerShell). With Docker, write `docker compose up` instead of `uv run app.py`.
- **The app worked before, but now the speech models do not load:** a file may be damaged, or the disk full. Delete the folders `models--Cnam-LMSSC--wav2vec2-french-phonemizer-v2` and `models--rhasspy--piper-voices` in the `.cache/huggingface/hub` folder of your home folder, and start the app again with an internet connection. With Docker, run `docker compose down -v` instead.

### Remove it

Stop the app with Ctrl+C, then delete this folder. To make the browser forget your progress and your first language, clear its data for `localhost`, and remove the microphone permission in the site settings. uv keeps a copy of the packages, which `uv cache clean` removes, but do not run it if you use uv for other projects. The same goes for `uv python uninstall 3.12`, which removes the Python that uv installed. The speech models stay in `~/.cache/huggingface` (on Windows `%USERPROFILE%\.cache\huggingface`), which other programs may use too, so delete that folder only if you do not need it for anything else. To remove uv as well, follow [its own steps](https://docs.astral.sh/uv/getting-started/installation/#uninstallation). With Docker, run `docker compose down -v --rmi local` before you delete the folder. Then `docker builder prune` frees the space that the build used, also for your other projects.

## How it works

1. [espeak-ng](https://github.com/espeak-ng/espeak-ng) turns the phrase into the sounds a French speaker would make.
2. A [wav2vec2 model](https://huggingface.co/Cnam-LMSSC/wav2vec2-french-phonemizer-v2) writes down the sounds in your recording. It tends to correct mistakes by itself, so the app takes a second look inside the model. It compares what was written with the mistakes that learners often make in this phrase, such as a silent letter that is said, a link that is missing or not allowed, or “ou” instead of “u”. It also takes back a correction when the inside of the model clearly holds the right sound.
3. The app lines the two up, and explains the main sound to work on.

The result is a guide and not an exam. The recogniser makes mistakes too, especially with background noise. On 763 recordings of French volunteers, more than half of the correct sentences got no correction, but about four in ten got at least one. The app teaches one standard French, close to what you hear on the national news. In the south of France, Belgium, Switzerland and Quebec some sounds are different. They are correct there, but the app may mark them. It is less reliable on single short words, and it can still miss an English “oo” said instead of “u”, a rolled “r”, or “on” said without the nose. It often misses “é” said for the “e” of “le”, “i” said for “é”, and vowels that glide as in English, such as “ay” for “é”. It often misses the “s” of “plus” at the end of a phrase, so the app accepts both ways of saying it where both exist. It can miss a liaison that you left out or added, sometimes hears one that you did not make, and may not notice a short word that is missing, such as “Je” at the start or “le” in “Elle le lave”.

| File | What it does |
| --- | --- |
| `app.py` | Web server |
| `phonetics.py` | Text to sounds, scoring and tips |
| `melody.py` | Draws the line of your voice in the lesson about melody, without judging it |
| `models.py` | Speech recognition and the French voice |
| `readings.json` | Words that espeak-ng reads wrongly, and a spelling that it reads correctly |
| `second_look.npz` | The small checks for the second look, made by `tools/train_second_look.py` |
| `static/` | The web page, with the lessons in `lessons.json`, the everyday phrases in `phrases.json`, the English meanings in `meanings.json` and real voices in `voices/` |

## Tests

```bash
uv run pytest              # fast, no downloads
uv run pytest -m models -s # runs the real speech models and shows what they got wrong
uv run pytest -m browser   # clicks through the page in Chromium, Firefox or WebKit
uv run ruff format         # formats the Python code
```

The browser tests need `uv run playwright install chromium` once. To use another browser, install it the same way and set `BROWSER` to `firefox` or `webkit`.

GitHub runs all of these on every pull request.

The phrases for the second command are in `tests/phrases.csv`, and typical mistakes of English, Arabic and Spanish speakers are in `tests/accents.csv`. Mistakes in the phrases of the lessons are in `tests/mistakes.csv`. To add a case to the first file, add a line with the phrase. To test a mistake, also give a spelling that makes the voice say it wrong, and the sound the app should mark.

## License

The code is under the [MIT License](LICENSE). The lessons, the recordings and `second_look.npz` keep the terms of their sources, listed below, and `second_look.npz` should be treated as non-commercial. The [speech recogniser](https://huggingface.co/Cnam-LMSSC/wav2vec2-french-phonemizer-v2) is for non-commercial use only (CC BY-NC 4.0). The other Python packages have their own open-source licences, mostly MIT, BSD and Apache 2.0. The app also uses [Piper](https://github.com/OHF-Voice/piper1-gpl) and [espeak-ng](https://github.com/espeak-ng/espeak-ng) (both GPL-3.0, which would also apply to a packaged version of the app) with a French voice trained on the [SIWIS dataset](https://datashare.is.ed.ac.uk/handle/10283/2353) (CC BY 4.0). That voice started from one trained on the [Hi-Fi TTS dataset](https://www.openslr.org/109/) by NVIDIA (CC BY 4.0). `second_look.npz` was made from [Common Voice recordings](https://huggingface.co/datasets/Cnam-LMSSC/common_voice_13_french_phoneme) prepared by Cnam-LMSSC (CC BY 4.0) and two voices of Piper: [UPMC](https://huggingface.co/rhasspy/piper-voices/tree/main/fr/fr_FR/upmc/medium) (CC BY-SA 4.0) and [MLS](https://huggingface.co/rhasspy/piper-voices/tree/main/fr/fr_FR/mls/medium), trained on [Multilingual LibriSpeech](https://www.openslr.org/94/) (CC BY 4.0).

Some words, phrases and explanations in the lessons are adapted from [Français interactif](https://www.laits.utexas.edu/fi/) by COERLL, University of Texas at Austin ([CC BY 3.0](https://creativecommons.org/licenses/by/3.0/)).

The real voices in `static/voices/` are from the [Multilingual Spoken Words Corpus](https://huggingface.co/datasets/MLCommons/ml_spoken_words) by MLCommons ([CC BY 4.0](https://creativecommons.org/licenses/by/4.0/)), made from Common Voice recordings. They were trimmed, evened out in volume and converted to MP3. `sources.tsv` lists the original clips. Please do not try to find out who the speakers are.
