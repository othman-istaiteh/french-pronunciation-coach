# The Android app

The same lessons, phrases and checks as on a computer, in one app that works offline. It needs Android 8 or newer, a 64-bit phone, and an up-to-date Android System WebView, which Google Play keeps up to date.

Nothing is written twice: `prepare.py` collects the page and the Python code from the folder above. The app runs them inside the phone, and shows the page.

| File | What it does |
| --- | --- |
| `prepare.py` | Collects everything in `made/`, and makes the smaller recogniser |
| `python/start.py` | Starts the server of the app on the phone |
| `python/phone.py` | The smaller recogniser and the voice, without PyTorch |
| `stand_ins/` | The two compiled parts that piper-tts and the app need, for Android: ONNX Runtime and espeak-ng |
| `app/src/main/cpp/` | Builds espeak-ng for Android |
| `app/src/main/java/` | The window with the page, and the permission for the microphone |
| `try_on_phone.py` | Installs the app on a phone or an emulator and uses it |

## Build it

You need [uv](https://docs.astral.sh/uv/), Java 21, Python 3.13, [Gradle](https://gradle.org/releases/) 9.9 and the Android SDK (`ANDROID_HOME`) with platform 36, build tools 36.0.0, NDK 28.2.13676358 and CMake 3.31.6.

```bash
uv run --group android android/prepare.py
cd android
gradle :app:assembleDebug
```

The app is then `app/build/outputs/apk/debug/app-debug.apk`. GitHub builds it too, and tries it in an emulator, for every pull request.

## The key

A phone only updates the app when the new version is signed with the same key. GitHub takes the key from a secret of the repository called `ANDROID_KEY`, which holds the key file (`debug.keystore`) in base64. Without this secret, for example in a fork, every build gets a new key. Then the old app has to be removed before the new one can be installed. Never add the key to the code.

To use the same key on your computer, put its path in `ANDROID_KEY_FILE` before you run Gradle.

## Licences

The program in the package is under the GPL-3.0, because it contains espeak-ng and Piper. The recogniser is a separate file with its own terms. It is a changed copy (saved with fewer bits) of [the one from Cnam-LMSSC](https://huggingface.co/Cnam-LMSSC/wav2vec2-french-phonemizer-v2), for non-commercial use only (CC BY-NC 4.0). So the app must stay free and without adverts. The espeak-ng code comes from the package [espeak-rs-sys](https://crates.io/crates/espeak-rs-sys). [Chaquopy](https://chaquo.com/chaquopy/) and ONNX Runtime have the MIT licence. The main README lists the sources of the voice, the lessons and the recordings.
