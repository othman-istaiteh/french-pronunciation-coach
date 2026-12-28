"""Installs the app on a phone or emulator that adb can see, and uses it.

    uv run --with websockets android/try_on_phone.py APP.apk [--no-page]

The app's own voice says phrases, the app checks them, and the same smaller recogniser on this computer must hear the
same. Then the page inside the app records with the microphone. --no-page leaves that out, for an emulator of an old
Android, whose browser part is too old for the page. On real phones it is updated.
"""

import json
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

HERE = Path(__file__).parent
sys.path[:0] = [str(HERE.parent), str(HERE / "python")]

import numpy as np  # noqa: E402

from app import read_wav  # noqa: E402
from melody import read_voice  # noqa: E402

APP = "coach.french.pronunciation"
PORT = 8347
PHRASES = ["Bonjour madame", "Je voudrais un café", "Tu as vu la rue ?", "Un bon vin blanc", "Il n'y a plus de lait"]


def adb(*command, binary=False):
    output = subprocess.run(["adb", *command], check=True, capture_output=True).stdout
    return output if binary else output.decode(errors="replace")


def ask(path, data=None):
    with urllib.request.urlopen(f"http://127.0.0.1:{PORT}{path}", data, timeout=120) as answer:
        return answer.read()


def wait_for(what, seconds=180):
    end = time.time() + seconds
    while True:
        try:
            if found := what():
                return found
        except (OSError, urllib.error.URLError):
            pass  # not started yet
        if time.time() > end:
            raise TimeoutError(what.__name__)
        time.sleep(1)


def install(apk):
    subprocess.run(["adb", "uninstall", APP], capture_output=True)
    adb("install", apk)
    adb("shell", "pm", "grant", APP, "android.permission.RECORD_AUDIO")
    subprocess.run(["adb", "logcat", "-c"], capture_output=True)  # some emulators refuse it
    adb("forward", f"tcp:{PORT}", f"tcp:{PORT}")


def models_ready():
    status = json.loads(ask("/api/status"))
    assert status["state"] != "error", status["message"]
    return status["state"] == "ready"


def say_and_check():
    import phone

    scores = []  # the voice says a phrase a little differently each time, so one of them may be low
    here = phone.Recogniser(HERE / "made" / "assets" / "models")
    for phrase in PHRASES:
        text = urllib.parse.quote(phrase)
        start = time.time()
        audio = read_voice(ask(f"/api/speak?text={text}"))
        spoken = time.time()
        wav = as_wav(audio)
        result = json.loads(ask(f"/api/check?text={text}", wav))
        print(
            f"{phrase}: {len(audio) / 16_000:.1f} s of speech, said in {spoken - start:.1f} s, checked in "
            f"{time.time() - spoken:.1f} s, score {result['score']}, heard /{result['heard']}/",
            flush=True,
        )
        scores.append(result["score"])
        assert result["heard"].replace(" ", "") == phonemes(here.transcribe(read_wav(wav), phrase))
    assert sum(scores) / len(scores) >= 85


def phonemes(heard):
    from phonetics import split_phones

    return "".join(split_phones(heard))


def as_wav(audio):
    import io
    import wave

    out = io.BytesIO()
    with wave.open(out, "wb") as wav:
        wav.setparams((1, 2, 16_000, 0, "NONE", ""))
        wav.writeframes((np.clip(audio, -1, 1) * 32767).astype("<i2").tobytes())
    return out.getvalue()


def use_the_page():
    """Presses Record and Stop in the page. Only a debug build lets a computer do this."""
    from websockets.sync.client import connect

    process = adb("shell", "pidof", APP).strip()
    adb("forward", "tcp:9222", f"localabstract:webview_devtools_remote_{process}")
    with urllib.request.urlopen("http://127.0.0.1:9222/json") as pages:
        page = json.load(pages)[0]
    with connect(page["webSocketDebuggerUrl"], origin=None) as browser:

        def evaluate(code):
            browser.send(
                json.dumps(
                    {
                        "id": 1,
                        "method": "Runtime.evaluate",
                        "params": {"expression": code, "awaitPromise": True, "userGesture": True},
                    }
                )
            )
            while "result" not in (answer := json.loads(browser.recv(timeout=60))):
                pass
            assert "exceptionDetails" not in answer["result"], answer
            return answer["result"]["result"].get("value")

        def lessons_shown():
            return evaluate("document.querySelectorAll('#map a').length > 40")

        def recording():
            return evaluate("document.querySelector('#record').classList.contains('recording')")

        def answered():
            return evaluate(
                "!document.querySelector('#record').classList.contains('recording')"
                " && !document.querySelector('#record').disabled && document.querySelector('#message').textContent"
            )

        def fits():
            return evaluate("document.documentElement.scrollWidth <= innerWidth")

        wait_for(lessons_shown, 30)
        print(
            "The page measures",
            evaluate("`${innerWidth} x ${innerHeight}, text ${getComputedStyle(document.body).fontSize}`"),
        )
        assert evaluate("ON_PHONE") and fits()
        picture("lessons")
        evaluate("location.hash = '#/check'; document.querySelector('#text').value = 'Bonjour madame'")
        time.sleep(1)
        evaluate("document.querySelector('#record').click()")
        wait_for(recording, 30)
        picture("recording")
        time.sleep(2)
        evaluate("document.querySelector('#record').click()")
        print("After a recording the page says:", wait_for(answered, 60))
        assert fits()
        picture("result")


def picture(name):
    Path(f"{name}.png").write_bytes(adb("exec-out", "screencap", "-p", binary=True))


def main():
    apk, page = sys.argv[1], "--no-page" not in sys.argv
    install(apk)
    start = time.time()
    adb("shell", "am", "start", "-W", "-n", f"{APP}/.MainActivity")
    try:
        wait_for(models_ready)
        print(f"Ready {time.time() - start:.0f} s after the first start")
        say_and_check()
        if page:
            use_the_page()
        memory = adb("shell", "dumpsys", "meminfo", APP)
        print("\n".join(line for line in memory.splitlines() if "TOTAL" in line))
    except BaseException:
        picture("failed")
        print(
            adb("logcat", "-d", "*:S", "python.stdout:V", "python.stderr:V", "Coach:V", "AndroidRuntime:E", "DEBUG:V")
        )
        print("Everything else:", adb("logcat", "-d", "-t", "200", "*:W"), sep="\n")
        raise


if __name__ == "__main__":
    main()
