"""The web page in a real browser, with a made-up microphone and no speech models.

BROWSER picks the browser: chromium (default), firefox or webkit, the engine of Safari.
"""

import datetime
import json
import os
import re
import sys
import threading
import time
import unicodedata
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import numpy as np
import pytest
import uvicorn
from playwright.sync_api import expect, sync_playwright
from test_app import tone

import app as server
import phonetics

LESSONS = Path(__file__).parent.parent / "static/lessons.json"

pytestmark = pytest.mark.browser

PHRASE = "Demain matin"
PERFECT = "dəmɛ̃matɛ̃"
PITCH = 440

# A steady tone in place of the microphone. The browser still records and converts it itself.
MICROPHONE = (
    """(volume) => {
  MediaDevices.prototype.getUserMedia = async () => {
    const context = window.fakeMicrophone = new AudioContext(); // kept, or the browser may drop it
    const tone = context.createOscillator();
    const gain = context.createGain();
    const output = context.createMediaStreamDestination();
    tone.frequency.value = %d;
    gain.gain.value = volume;
    tone.connect(gain).connect(output);
    tone.start();
    await context.resume();
    while (context.currentTime < 0.2) await new Promise((done) => setTimeout(done, 20));
    return output.stream;
  };
}"""
    % PITCH
)


class FakeRecogniser:
    """Keeps the recordings, and hears whatever the test tells it to."""

    def __init__(self):
        self.recordings = []
        self.hears = PERFECT

    def transcribe(self, audio, text=""):
        self.recordings.append(audio)
        return self.hears


class FakeVoice:
    def speak(self, text, speed):
        return tone(1 if speed == "slow" else 0.5)


@pytest.fixture(scope="module")
def address():
    """The real server, on any free port."""
    import models  # noqa: F401  # slow, and otherwise the first check would wait for it

    patch = pytest.MonkeyPatch()
    patch.setattr(server.coach, "load", lambda: None)
    patch.setattr(server.coach, "state", "ready")
    patch.setattr(server.coach, "message", "")
    patch.setattr(server.coach, "voice", FakeVoice())
    running = uvicorn.Server(uvicorn.Config(server.app, port=0, log_level="warning"))
    thread = threading.Thread(target=running.run, daemon=True)
    thread.start()
    deadline = time.monotonic() + 20
    while not running.started:
        assert thread.is_alive() and time.monotonic() < deadline, "the server did not start"
        time.sleep(0.05)
    yield f"http://localhost:{running.servers[0].sockets[0].getsockname()[1]}"
    running.should_exit = True
    thread.join(10)
    patch.undo()


@pytest.fixture(scope="module")
def browser():
    with sync_playwright() as playwright:
        browser = getattr(playwright, os.getenv("BROWSER", "chromium")).launch()
        yield browser
        browser.close()


@pytest.fixture
def recogniser(monkeypatch):
    fake = FakeRecogniser()
    monkeypatch.setattr(server.coach, "recogniser", fake)
    return fake


@pytest.fixture
def page(browser, address, recogniser):
    context = browser.new_context()  # empty storage for every test
    page = context.new_page()
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.goto(address + "/#/check")
    page.evaluate(MICROPHONE, 0.3)
    page.fill("#text", PHRASE)
    yield page
    context.close()
    assert errors == []


def wait_until(page, condition):
    """Playwright's own wait_for_function needs eval, which the page does not allow."""
    end = time.monotonic() + 15
    while not page.evaluate(f"Boolean({condition})"):
        assert time.monotonic() < end, condition
        page.wait_for_timeout(50)


def open_lesson(page, name, step="learn"):
    page.evaluate("(path) => { location.hash = path; }", f"#/lesson/{name}/{step}")
    expect(page.locator("#steps [aria-current]")).to_have_text("Listen" if step == "guess" else step.capitalize())
    expect(page.get_by_role("group", name=f", {step.capitalize()}")).to_have_count(int(step != "say"))


def choose(page, phrase):
    """Another phrase of the open lesson."""
    page.locator("#list").get_by_role("button", name=phrase).click()
    expect(page.locator("#said")).to_have_text(phrase)


def open_phrase(page, phrase):
    page.evaluate("location.hash = '#/phrases'")
    page.locator("#situations").get_by_role("button", name=phrase).first.click()
    expect(page.locator("#said")).to_have_text(phrase)


def said_right(phrase):
    """What the recogniser hears when the phrase is said without a mistake."""
    return "".join(phone for word in phonetics.text_to_words(phrase) for phone in word["phones"])


def record(page, seconds=1.0):
    wait_until(page, "performance.now() - answeredAt > 800")  # just after a result, a press is ignored
    page.click("#record")
    wait_until(page, "document.querySelector('#record').textContent === 'Stop' || document.querySelector('.error')")
    assert page.inner_text("#record") == "Stop", page.inner_text("#message")
    page.wait_for_timeout(seconds * 1000)
    page.click("#record")
    expect(page.locator("#record")).to_have_text("Record")
    expect(page.locator("#record")).to_be_enabled()


def test_recording_a_perfect_try(page, recogniser):
    record(page)
    expect(page.locator("#score")).to_have_text("Well done")
    expect(page.locator("#said")).to_have_text(PHRASE)
    expect(page.locator("#said .wrong")).to_have_count(0)
    expect(page.locator("#fix, #tip, #more")).to_have_count(3)
    assert not any(page.locator(id).is_visible() for id in ("#fix", "#tip", "#more"))
    # The recording can be played back.
    wait_until(page, "document.querySelector('#playback').duration > 0.5")

    # The server received the tone at the right speed, whatever format the browser records in.
    audio = recogniser.recordings[0]
    assert 0.5 < len(audio) / server.SAMPLE_RATE < 5
    strongest = np.abs(np.fft.rfft(audio)).argmax() * server.SAMPLE_RATE / len(audio)
    assert strongest == pytest.approx(PITCH, rel=0.02)


def test_a_mistake_is_red_and_gets_one_tip(page, recogniser):
    recogniser.hears = "təmɛ̃matɔ̃"
    record(page, 0.5)
    expect(page.locator("#words .wrong")).to_have_text(["d", "ɛ̃"])
    # The whole phrase with one mistake in red, and always what was said before what is right.
    expect(page.locator("#said")).to_have_text(PHRASE)
    expect(page.locator("#said .wrong")).to_have_text(["D"])
    expect(page.locator("#fix")).to_have_text("You said t → d")
    expect(page.locator("#tip")).to_have_text("Use your voice. Your throat should buzz.")
    expect(page.locator("#score, #more")).to_have_count(2)
    assert not page.locator("#score").is_visible() and not page.locator("#more").is_visible()
    expect(page.locator("#sounds summary")).to_have_text("More about this result")
    page.click("#sounds summary")
    expect(page.locator("#more")).to_contain_text("In “Demain” I heard “t” as in “temps”.")
    expect(page.locator("#marks li")).to_have_text(  # the other mistake
        "In “matin” I heard “on” as in “bon”. It should be “in” as in “vin”."
    )

    page.fill("#text", "Bonjour")
    expect(page.locator("#result")).to_be_hidden()


def test_a_screen_reader_gets_the_whole_result(page, recogniser):
    recogniser.hears = "ty a vy la ʁu"
    page.fill("#text", "Tu as vu la rue")
    record(page)
    expect(page.locator("#words")).to_contain_text("(In “rue” I heard “ou”")
    parts = [page.locator(f"#{name}").text_content() for name in ("fix", "tip", "practise")]
    assert page.inner_text("#spoken").startswith(". ".join(parts))  # once, in the order on the screen
    places = [page.locator(f"#{name}").bounding_box()["y"] for name in ("now", "fix", "tip", "practise", "actions")]
    assert places == sorted(places)
    expect(page.locator("#words [lang=fr]")).to_have_count(5)
    open_lesson(page, "relaxed-e")
    expect(page.get_by_role("group", name="The relaxed “e”, as in le, Learn")).to_be_visible()


def test_listen(page):
    for button, speed in [("#listen", "normal"), ("#listen-slowly", "slow")]:
        with page.expect_response(lambda response: "/api/speak" in response.url) as answer:
            page.click(button)
        assert answer.value.ok and answer.value.url.endswith(f"&speed={speed}")
        expect(page.locator(button)).to_be_enabled()
        expect(page.locator("#message")).to_have_text("")


def test_choosing_another_phrase_stops_your_recording(page):
    record(page)
    page.evaluate("document.querySelector('#playback').loop = true")
    page.evaluate("document.querySelector('#playback').play()")
    page.fill("#text", "Je voudrais un café")
    expect(page.locator("#result")).to_be_hidden()
    assert page.evaluate("document.querySelector('#playback').paused")


def test_silent_microphone(page):
    page.evaluate(MICROPHONE, 0)
    record(page)
    expect(page.locator("#message.error")).to_contain_text("The recording is silent")
    expect(page.locator("#result")).to_be_hidden()


def test_blocked_microphone(page):
    page.evaluate(
        "() => { MediaDevices.prototype.getUserMedia = async () => { throw new DOMException('no', 'NotAllowedError'); }; }"
    )
    page.click("#record")
    expect(page.locator("#message.error")).to_contain_text("The microphone is blocked")
    expect(page.locator("#record")).to_be_enabled()


def said_well(page, number):
    """How many phrases of the open lesson or situation have a ✓. Only a lesson shows them under the phrase."""
    if "/lesson/" in page.url:
        expect(page.locator("#list .said")).to_have_count(number)
    else:
        assert page.evaluate("lesson.say.filter((text) => saidWell(lesson, text)).length") == number


def progress(page):
    return page.evaluate("JSON.parse(localStorage.getItem('progress'))")


def test_a_lesson(page, recogniser):
    page.click("header >> text=Lessons")
    expect(page.locator("#continue")).to_have_text("Start the first lesson")
    page.click("#continue")
    expect(page.locator("#step figure")).to_have_count(2)
    expect(page.locator("#actions")).to_be_hidden()

    page.click("text=Next: Listen")
    with page.expect_response(lambda response: "/api/speak" in response.url) as answer:
        page.get_by_role("button", name="les livres").click()
    assert answer.value.ok and answer.value.url.endswith("&speed=slow")

    # Guess every pair right: the test looks at which one was really played. Then the next one plays by itself.
    rounds = min(8, page.evaluate("pick(pairsOf(lesson), 99).length"))
    page.click("text=Next: Guess the word")
    guess = page.get_by_role("button", name="Play", exact=True)
    for number in range(1, rounds + 1):
        with page.expect_response(
            lambda response: "/voices/" in response.url or "/api/speak" in response.url
        ) as answer:
            guess.click()
        url = answer.value.url
        expect(page.locator("#step .small")).to_contain_text(f"{number} of {rounds}")
        expect(page.locator("#step .pair button:enabled")).to_have_count(2)
        words = page.locator("#step .pair .french").all_inner_texts()
        if "/api/speak" in url:
            played = words.index(parse_qs(urlsplit(url).query)["text"][0])
        else:
            played = [plain(word) for word in words].index(re.search(r"/voices/(.+)\.mp3", url)[1])
        expect(page.get_by_role("button", name=re.compile("^Next"))).to_have_count(0)  # it would leave the exercise
        guess = page.locator("#step .pair button").nth(played)
    guess.click()
    expect(page.locator("#step .answer")).to_contain_text("That was the last word.")
    expect(page.locator("#step")).not_to_contain_text("You got")

    # Only the sound of the lesson counts.
    page.click("text=Next: Say")
    phrases = page.evaluate("lesson.say")
    expect(page.locator("#now")).to_contain_text("the book")
    expect(page.locator("#count")).to_have_text(f"1 of {len(phrases)}")
    expect(page.locator("#next")).to_be_hidden()
    recogniser.hears = "le livʁ"
    record(page, 0.5)
    expect(page.locator("#more")).to_contain_text("In “le” I heard “é” as in “été”. It should be “e”. Keep the tongue")
    expect(page.locator("#said .wrong")).to_have_text("e")
    expect(page.locator("#fix")).to_have_text("You said é (été) → e (le)")
    said_well(page, 0)
    expect(page.locator("#next")).to_have_text("Next phrase")
    recogniser.hears = "livʁ"
    record(page, 0.5)
    expect(page.locator("#result")).to_contain_text("I did not hear the sound of this lesson")
    expect(page.locator("#score")).to_have_text("Try again")
    recogniser.hears = "lə lifʁ"
    record(page, 0.5)
    expect(page.locator("#result")).to_contain_text("Well done")
    expect(page.locator("#words .wrong, #words .close")).to_have_count(0)
    said_well(page, 1)

    # The others come one after the other. Four are enough for the ✓ of the lesson.
    next_one = page.get_by_role("button", name="Next phrase")
    for number, phrase in enumerate(phrases[1:], 2):
        next_one.click()
        expect(page.locator("#said")).to_have_text(phrase)
        expect(page.locator("#now")).to_be_focused()
        assert page.evaluate("isDone(lesson)") == (number > 4)
        assert page.get_by_role("link", name="Go to the next lesson").is_visible() == (4 < number < len(phrases))
        recogniser.hears = said_right(phrase)
        record(page, 0.5)
        expect(page.locator("#result")).to_contain_text("Well done")
        said_well(page, number)
    expect(page.locator("#finished")).to_be_hidden()  # now the button leads there
    page.click("text=Next lesson")
    expect(page.locator("#lesson h1")).to_contain_text("Silent letters")

    page.click("header >> text=Lessons")
    expect(page.locator("#map a", has_text="✓")).to_have_count(1)
    expect(page.locator("#map a", has_text="✓")).to_contain_text("The relaxed “e”")
    expect(page.locator("#continue")).to_contain_text("Silent letters")

    # Checking a phrase looks at every sound.
    page.click("header >> text=Check a phrase")
    expect(page.locator("#text")).to_have_value(PHRASE)
    recogniser.hears = PERFECT
    record(page, 0.5)
    expect(page.locator("#score")).to_have_text("Well done")
    expect(page.locator("#next")).to_be_hidden()
    assert "%" not in page.inner_text("main") + page.inner_text("#spoken")


def test_a_phrase_said_well_stays_done(page, recogniser):
    open_lesson(page, "relaxed-e", "say")
    for heard in ("lə livʁ", "le livʁ"):
        recogniser.hears = heard
        record(page, 0.5)
        said_well(page, 1)
    expect(page.locator("#fix")).to_have_text("You said é (été) → e (le)")
    page.reload()
    said_well(page, 1)


def test_every_lesson_opens(page):
    page.click("header >> text=Lessons")
    expect(page.locator("#map .plate").first).to_be_visible()
    titles = page.locator("#map li a").evaluate_all("(all) => all.map((node) => node.children[1].textContent)")
    assert len(titles) == len(set(titles)) >= 30
    on_the_map, titles = titles, page.evaluate("inOrder().map(({ title }) => title)")
    assert sorted(titles) == sorted(on_the_map)
    page.click("#continue")
    for number, title in enumerate(titles, 1):
        expect(page.locator("#lesson h1")).to_have_text(title)
        if number % 20 == 0:
            page.reload()  # Safari stops after 200 page changes in a few seconds
            expect(page.locator("#lesson h1")).to_have_text(title)
        for step in page.locator("#steps a").all_inner_texts():
            expect(page.locator("#steps [aria-current]")).to_have_text(step)
            assert page.inner_text("#now" if step == "Say" else "#step").strip()
            if step == "Learn":  # nothing of the old last step is lost
                rules = page.locator("#step details").last
                expect(rules.locator("summary")).to_have_text("More rules")
                expect(rules).not_to_have_attribute("open", "")
                assert rules.locator("li").count() == page.evaluate("lesson.remember.length")
            page.click(f"#steps >> text={'Say' if step != 'Learn' else page.inner_text('#go').split(': ')[1]}")
        if number < len(titles):
            page.evaluate("location.hash = address(following(lesson))")


def test_the_page_opens_where_the_learner_stopped(page):
    open_lesson(page, "liaison", "listen")
    page.reload()
    expect(page.locator("#lesson h1")).to_have_text("Liaison, as in les amis")
    expect(page.locator("#steps [aria-current]")).to_have_text("Listen")
    page.click("text=Next: Guess the word")
    expect(page.locator("#step .play")).to_be_visible()
    page.go_back()
    expect(page.locator("#step .play")).to_have_count(0)
    page.click("text=Next: Guess the word")
    page.click("header >> text=Lessons")
    expect(page.locator("#continue")).to_have_text("Continue: Liaison, as in les amis")
    page.click("#continue")
    expect(page.locator("#step .play")).to_be_visible()


@pytest.mark.parametrize(
    "old, new, text", [("Hear", "Listen", "Press both words"), ("Remember", "Learn", "More rules")]
)
def test_an_old_address_and_the_progress_of_version_1(page, old, new, text):
    """The two steps with these names are gone."""
    before = {"tongue": "German", "last": {"id": "r", "step": old}, "lessons": {"r": {"said": ["la mer", "gone now"]}}}
    page.evaluate("(progress) => localStorage.setItem('progress', JSON.stringify(progress))", before)
    page.goto(page.url.split("#")[0] + "#/")
    page.reload()
    expect(page.locator("#tongue")).to_have_value("German")
    if old == "Hear":
        page.click("text=Continue: “r”, as in rue")
    else:  # that was the end of a lesson, so another one comes next
        expect(page.locator("#continue")).to_have_text("Continue: “d” and “t”, as in dans and temps")
        page.evaluate("location.hash = '#/lesson/r/remember'")
    expect(page.locator("#steps [aria-current]")).to_have_text(new)
    expect(page.locator("#step")).to_contain_text(text)
    assert progress(page)["lessons"] == before["lessons"]


def test_four_phrases_said_in_version_1_still_finish_a_lesson(page):
    page.evaluate('localStorage.setItem(\'progress\', \'{"lessons": {"r": {"said": ["la mer", "b", "c", "d"]}}}\')')
    page.goto(page.url.split("#")[0] + "#/")
    page.reload()
    expect(page.locator("#map a", has_text="✓")).to_have_count(1)


def test_the_list_of_lessons_opens_where_it_was(page):
    page.click("header >> text=Lessons")
    page.locator("#map a").last.click()
    expect(page.locator("#lesson h1")).to_be_visible()
    assert page.evaluate("scrollY") == 0
    page.go_back()
    expect(page.locator("#map a").last).to_be_in_viewport()
    page.click("header >> text=Check a phrase")
    page.click("header >> text=Lessons")
    expect(page.locator("#home h1")).to_be_in_viewport()


@pytest.fixture
def phone(browser, address, recogniser):
    """The page as the Android app shows it."""
    agent = "Mozilla/5.0 (Linux; Android 16; Pixel 5; wv) AppleWebKit/537.36 Chrome/140.0.0.0 Mobile Safari/537.36"
    context = browser.new_context(user_agent=agent, viewport={"width": 393, "height": 760}, has_touch=True)
    page = context.new_page()
    page.goto(address + "/#/")
    page.evaluate(MICROPHONE, 0.3)
    expect(page.locator("#map a").first).to_be_visible()
    yield page
    context.close()


def test_back_leaves_the_lesson_on_a_phone(phone):
    phone.locator("#map a").first.click()
    phone.click("#go button")
    expect(phone.locator("#steps [aria-current]")).to_have_text("Listen")
    phone.click("#go button")
    expect(phone.locator("#step .play")).to_be_visible()
    phone.click("#steps >> text=Say")
    expect(phone.locator("#steps [aria-current]")).to_have_text("Say")
    phone.go_back()
    expect(phone.locator("#home")).to_be_visible()


def test_a_recording_ends_when_the_learner_leaves_the_phone_app(phone):
    phone.click("header >> text=Check a phrase")
    phone.fill("#text", PHRASE)
    phone.click("#record")
    expect(phone.locator("#record")).to_have_text("Stop")
    phone.evaluate("""() => {
        Object.defineProperty(document, "hidden", { value: true, configurable: true });
        document.dispatchEvent(new Event("visibilitychange"));
    }""")
    expect(phone.locator("#message")).to_contain_text("The recording stopped because you left the app")
    expect(phone.locator("#record")).to_have_text("Record")
    expect(phone.locator("#result")).to_be_hidden()


def test_a_phone_records_the_voice_as_it_is_from_the_first_to_the_last_sound(phone, recogniser):
    phone.click("header >> text=Check a phrase")
    phone.fill("#text", PHRASE)
    phone.evaluate("""() => {
        const ask = MediaDevices.prototype.getUserMedia;
        MediaDevices.prototype.getUserMedia = async (wanted) => { window.wanted = wanted; return ask(); };
    }""")
    record(phone, 0.5)
    expect(phone.locator("#score")).to_have_text("Well done")
    assert phone.evaluate("Object.values(wanted.audio)") == [False, False, False]  # no echo, noise or volume control
    assert len(recogniser.recordings[-1]) / 16_000 > 1  # it began before the page said so, and ended a little later


def test_nothing_starts_after_the_learner_left_the_phone_app(phone):
    phone.click("header >> text=Check a phrase")
    phone.fill("#text", PHRASE)
    phone.evaluate("""() => {
        Object.defineProperty(document, "hidden", { value: true, configurable: true });
        window.played = 0;
        HTMLMediaElement.prototype.play = async () => { window.played += 1; };
    }""")
    phone.click("#listen")
    expect(phone.locator("#listen")).to_be_enabled()
    assert phone.evaluate("window.played") == 0
    phone.click("#record")
    expect(phone.locator("#message")).to_contain_text("The recording stopped because you left the app")
    expect(phone.locator("#record")).to_have_text("Record")


def test_the_credits_and_the_licences(phone):
    phone.click("text=Credits and licences")
    expect(phone.locator("h1")).to_have_text("Credits and licences")
    expect(phone.locator("main")).to_contain_text("Cnam-LMSSC")
    assert phone.evaluate("document.documentElement.scrollWidth <= innerWidth")
    phone.click("text=GNU General Public License, version 3")
    expect(phone.locator("body")).to_contain_text("GNU GENERAL PUBLIC LICENSE")
    phone.go_back()
    phone.click("text=Back to the lessons")
    expect(phone.locator("#map a").first).to_be_visible()


def test_a_blocked_microphone_on_a_phone(phone):
    phone.click("header >> text=Check a phrase")
    phone.fill("#text", PHRASE)
    phone.evaluate("""() => {
        MediaDevices.prototype.getUserMedia = async () => { throw new DOMException("", "NotAllowedError"); };
    }""")
    phone.click("#record")
    expect(phone.locator("#message.error")).to_contain_text("Open the settings of your phone")


@pytest.mark.parametrize("hash", ["", "#/nothing", "#/lesson/nothing/say", "#lesson"])
def test_an_unknown_address_shows_the_lessons(page, address, hash):
    page.goto(address + "/" + hash)
    page.reload()
    expect(page.locator("#map a").first).to_be_visible()


@pytest.mark.parametrize(
    "saved", ["[1", "null", "7", '{"lessons": 3}', '{"lessons": {"relaxed-e": 1}, "tongue": "Klingon"}']
)
def test_broken_progress_does_no_harm(page, saved):
    page.evaluate("(saved) => localStorage.setItem('progress', saved)", saved)
    page.click("header >> text=Lessons")
    page.reload()
    expect(page.locator("#map a").first).to_be_visible()
    open_lesson(page, "relaxed-e", "say")
    expect(page.locator(".phrases button").first).to_be_visible()
    said_well(page, 0)


def test_the_first_language_chooses_where_to_start(page):
    page.click("header >> text=Lessons")
    signs = page.locator("#map .plate")
    expect(signs.first).to_be_visible()
    everything = sorted(signs.all_inner_texts())
    expect(page.locator("#key")).to_be_hidden()
    page.select_option("#tongue", "Spanish")
    expect(page.locator("#map ul").first).to_contain_text("vous, fou")
    expect(page.locator("#key")).to_have_text("also often hard for Spanish speakers")
    assert sorted(signs.all_inner_texts()) == everything
    page.reload()
    expect(page.locator("#tongue")).to_have_value("Spanish")
    open_lesson(page, "relaxed-e")
    assert page.evaluate("following(lesson).id") == "u-ou"


def test_leaving_the_page_stops_the_recording(page, recogniser):
    page.evaluate(
        """() => {
          const ask = MediaDevices.prototype.getUserMedia;
          MediaDevices.prototype.getUserMedia = async () => (window.stream = await ask());
        }"""
    )
    open_lesson(page, "relaxed-e", "say")
    page.click("#record")
    expect(page.locator("#record")).to_have_text("Stop")
    expect(page.locator("#list button").first).to_be_disabled()
    page.click("header >> text=Lessons")
    wait_until(page, "window.stream.getTracks()[0].readyState === 'ended'")
    open_lesson(page, "relaxed-e", "say")
    expect(page.locator("#record")).to_have_text("Record")
    expect(page.locator("#record")).to_be_enabled()
    assert recogniser.recordings == []


def test_a_late_answer_does_not_appear_on_another_page(page):
    waiting = []
    page.route("**/api/check*", lambda route: waiting.append(route))
    page.click("#record")
    expect(page.locator("#record")).to_have_text("Stop")
    page.wait_for_timeout(400)
    with page.expect_request("**/api/check*"):  # a slow browser needs a moment to prepare the recording
        page.click("#record")
    expect(page.locator("#message")).to_contain_text("Checking")
    open_lesson(page, "relaxed-e", "say")
    expect(page.locator("#record")).to_be_enabled()
    waiting[0].fulfill(status=500, json={"detail": "Too late"})
    page.wait_for_timeout(300)
    expect(page.locator("#message")).to_be_empty()
    expect(page.locator("#result")).to_be_hidden()


@pytest.mark.parametrize(
    ("phrase", "heard", "lesson"),
    [
        ("la rue", "la ʁu", "u-ou"),
        ("C'est beau", "sɛ bu", "o"),
        ("une bonne idée", "yn bɔ̃ ide", "nasal-or-not"),
        ("C'est petit", "sɛ pətʃi", "d-t"),
        ("le jardin", "lə dʒaʁdɛ̃", "j-ch"),
        ("la station", "la ɛstasjɔ̃", "clusters"),
        ("C'est normal", "sɛ lɔʁmal", "l-m-n"),
        ("Il faut partir", "fo paʁtiʁ", "dropped-sounds"),
    ],
)
def test_a_mistake_leads_to_its_lesson(page, recogniser, phrase, heard, lesson):
    page.fill("#text", phrase)
    recogniser.hears = unicodedata.normalize("NFD", heard)
    record(page, 0.5)
    page.click("#practise a")
    expect(page).to_have_url(re.compile(f"#/lesson/{lesson}/learn$"))


def test_words_in_an_explanation_can_be_heard(page):
    open_lesson(page, "liaison")
    with page.expect_response(lambda response: "/api/speak" in response.url) as answer:
        page.locator("#step .word-button").first.click()
    assert answer.value.ok
    expect(page.locator("#step .quoted + span").first).not_to_be_empty()


def test_letters_with_accents(page):
    page.fill("#text", "caf")
    page.click("#letters >> text=é")
    expect(page.locator("#text")).to_have_value("café")
    expect(page.locator("#text")).to_be_focused()


def plain(word):
    """The name of its recording."""
    word = unicodedata.normalize("NFD", re.sub("é$", "ee", word).lower().replace("œ", "oe"))
    return "".join(letter for letter in word if not unicodedata.combining(letter))


def test_listening_practice(page):
    page.click("header >> text=Lessons")
    page.click("text=Listening practice")
    missed = []
    next_word = page.get_by_role("button", name="Play", exact=True)
    for number in range(1, 11):
        with page.expect_response(lambda response: "/voices/" in response.url) as answer:
            if next_word:  # after a right answer, it comes by itself
                next_word.click()
        next_word = None
        expect(page.locator("#round .small")).to_contain_text(f"{number} of 10")
        assert answer.value.ok
        pair = page.locator("#round .pair button")
        words = page.locator("#round .pair .french").all_inner_texts()
        said = re.search(r"/voices/(.+)\.mp3", answer.value.url)[1]
        if plain(words[0]) != said:  # the first word is pressed, so this one is wrong
            missed.append(words)
        pair.first.click()
        if missed[-1:] == [words]:
            next_word = page.get_by_role("button", name="Next word")
            expect(next_word).to_have_count(int(number < 10))
    result = page.locator("#round")
    expect(result).to_contain_text("That was the last word.")
    expect(result).not_to_contain_text("You got")
    lessons = {lesson["id"]: lesson.get("real", []) for lesson in json.loads(LESSONS.read_text(encoding="utf-8"))}
    links = [link.get_attribute("href").split("/")[2] for link in result.locator("a").all()]
    assert all(any(sorted(words) in map(sorted, lessons[name]) for name in links) for words in missed)
    assert all(any(sorted(words) in map(sorted, lessons[name]) for words in missed) for name in links)
    page.get_by_role("button", name="10 more words").click()
    expect(page.locator("#round .small")).to_contain_text("1 of 10")


@pytest.mark.parametrize(
    ("lesson", "phrase", "heard", "tip"),
    [
        ("alphabet", "Ça s'écrit avec un J", "sa sekʁi avɛk œ̃ ʒe", "I heard “G”, but the phrase has “J”."),
        (
            "prices",
            "Ça fait soixante-dix euros",
            "sa fɛ swasɑ̃t øʁo",
            "I heard “soixante”, but the phrase has “soixante-dix”.",
        ),
        ("days-months", "C'est mercredi", "sɛ maʁdi", "I heard “mardi”, but the phrase has “mercredi”."),
        ("days-months", "C'est en juillet", "sɛt ɑ̃ ʒɥɛ̃", "I heard “juin”, but the phrase has “juillet”."),
        (
            "no-liaison",
            "un restaurant italien",
            "œ̃ ʁɛstoʁɑ̃t italjɛ̃",
            "Say them without it: these two words are not linked.",
        ),
    ],
)
def test_another_letter_or_number_does_not_count(page, recogniser, lesson, phrase, heard, tip):
    open_lesson(page, lesson, "say")
    choose(page, phrase)
    recogniser.hears = unicodedata.normalize("NFD", heard)
    record(page, 0.5)
    expect(page.locator("#more-below")).to_contain_text(tip)
    said_well(page, 0)


def test_every_letter_can_be_heard(page):
    open_lesson(page, "alphabet")
    expect(page.locator(".alphabet button")).to_have_count(26)
    with page.expect_response(lambda response: "/api/speak" in response.url) as answer:
        page.get_by_role("button", name="Y i grec").click()
    assert parse_qs(urlsplit(answer.value.url).query)["text"] == ["la lettre Y"]


def test_a_lesson_that_checks_the_whole_phrase(page, recogniser):
    open_lesson(page, "joining-vowels", "say")
    choose(page, "Tu es là")
    expect(page.locator("#steps a")).to_have_text(["Learn", "Say"])
    recogniser.hears = "tu"  # only half of it
    record(page, 0.5)
    expect(page.locator("#score")).to_have_text("Try again")
    said_well(page, 0)
    recogniser.hears = "tuɛla"  # one mistake in the whole phrase is good enough to go on
    record(page, 0.5)
    expect(page.locator("#words .wrong")).to_have_text(["y"])
    expect(page.locator("#fix")).to_be_visible()
    expect(page.locator("#record")).to_have_class("main")  # but first there is something to correct
    expect(page.locator("#next")).not_to_have_class("main")
    said_well(page, 1)


def test_every_marked_sound_is_explained(page, recogniser):
    recogniser.hears = "təmɛ̃matɔ̃t"
    record(page, 0.5)
    expect(page.locator("#marks li")).to_have_count(2)  # besides the one that the tip is about
    recogniser.hears = "təmɛ̃matɛ̃"
    record(page, 0.5)
    expect(page.locator("#marks")).to_be_hidden()  # the tip already says it


def test_a_lesson_shows_the_same_mistake_in_every_place(page, recogniser):
    open_lesson(page, "p-b", "say")
    page.get_by_role("button", name="Il part à Paris").click()
    recogniser.hears = "ilbaʁabaʁi"
    record(page, 0.5)
    expect(page.locator("#said .wrong")).to_have_text(["p", "P"])
    expect(page.locator("#fix")).to_have_text("You said b → p")
    expect(page.locator("#marks")).to_be_hidden()


def test_a_lesson_lists_the_other_mistakes(page, recogniser):
    open_lesson(page, "silent-letters", "say")
    choose(page, "C'est trop petit")
    recogniser.hears = "sətʁopətit"
    record(page, 0.5)
    expect(page.locator("#fix")).to_have_text("You said t → silent")
    page.click("#sounds summary")
    expect(page.locator("#marks li")).to_have_text("In “C'est” I heard “e” as in “le”. It should be “è” as in “mère”.")


def test_a_lesson_hears_an_extra_sound(page, recogniser):
    open_lesson(page, "j-ch", "say")
    choose(page, "un gros chat")
    recogniser.hears = "œ̃ɡʁotʃa"
    record(page, 0.5)
    expect(page.locator("#more-below")).to_contain_text("I heard “t” before the “ch” of “chat”")


def test_the_keyboard_can_stop_a_recording(page):
    expect(page.locator("#record")).to_be_enabled()  # a button that is still disabled takes no focus
    page.focus("#record")
    page.keyboard.press("Space")
    expect(page.locator("#record")).to_have_text("Stop")
    expect(page.locator("#record")).to_be_focused()
    time.sleep(0.5)
    page.keyboard.press("Space")
    expect(page.locator("#score")).to_have_text("Well done")
    expect(page.locator("#spoken")).to_have_text("Well done")


def test_guess_needs_listening_first(page):
    open_lesson(page, "relaxed-e", "guess")
    guess = page.locator("#step .pair button").first
    expect(guess).to_be_disabled()
    page.get_by_role("button", name="Play", exact=True).click()
    expect(guess).to_be_enabled()


def test_messages_go_away_but_a_model_error_stays(page, monkeypatch):
    open_lesson(page, "relaxed-e", "say")
    page.route("**/api/speak*", lambda route: route.fulfill(status=500, json={"detail": "No voice"}))
    page.click("#listen")
    expect(page.locator("#message")).to_have_text("No voice")
    page.locator("#list button").last.click()
    expect(page.locator("#message")).to_be_empty()

    monkeypatch.setattr(server.coach, "state", "error")
    monkeypatch.setattr(server.coach, "message", "The speech models could not be loaded.")
    page.reload()
    expect(page.locator("#message")).to_contain_text("could not be loaded")
    page.click("header >> text=Lessons")
    expect(page.locator("#message")).to_contain_text("could not be loaded")


def test_real_people_say_the_words(page):
    open_lesson(page, "an", "listen")
    expect(page.locator("#step > .pair")).to_have_count(4)  # those with real voices first
    expect(page.locator("#step > .pair .clip")).to_have_count(2 * page.evaluate("lesson.real.length"))
    more = page.locator("#step details .pair")
    expect(more.first).to_be_hidden()
    page.click("text=More pairs")
    expect(more).to_have_count(page.evaluate("pairsOf(lesson).length") - 4)
    expect(more.first).to_be_visible()
    for name, file in (("an", "sang"), ("accents", "prefere"), ("accents", "preferee"), ("in", "vent")):
        open_lesson(page, name, "listen")
        words = page.locator("#step .clip .french")
        word = [plain(text) for text in words.all_inner_texts()].index(file)
        with page.expect_response(lambda response: "/voices/" in response.url) as answer:
            words.nth(word).click()
        assert answer.value.status in (200, 304)  # Firefox asks again for a file it has: "not modified"
        assert answer.value.url.endswith(f"/voices/{file}.mp3")
        expect(page.locator("#step .clip").first).to_be_enabled()
        expect(page.locator("#message")).to_be_empty()  # the browser can play it

    page.evaluate("() => { Math.random = () => 0.99; }")  # the first pair with its second word
    open_lesson(page, "an", "guess")
    with page.expect_response(lambda response: "/voices/" in response.url):
        page.get_by_role("button", name="Play", exact=True).click()
    expect(page.locator("#step")).to_contain_text("a real person")
    page.locator("#step .pair button").first.click()
    expect(page.locator("#step .answer").first).to_contain_text("It was")


def test_a_recording_that_is_too_long_says_so(page):
    page.clock.install()
    page.click("#record")
    expect(page.locator("#record")).to_have_text("Stop")
    page.wait_for_timeout(1000)
    page.clock.fast_forward(30_000)
    expect(page.locator("#message")).to_contain_text("stopped by itself")
    expect(page.locator("#score")).to_be_visible()


def test_a_microphone_that_is_lost_before_any_speech(page):
    page.route("**/api/check*", lambda route: route.fulfill(status=422, json={"detail": "The recording is silent."}))
    page.click("#record")
    expect(page.locator("#record")).to_have_text("Stop")
    page.wait_for_timeout(300)
    page.evaluate("() => recorder.stream.getAudioTracks()[0].onended()")
    expect(page.locator("#message.error")).to_contain_text("The microphone stopped by itself")


def test_a_slow_computer_is_not_called_dead(page):
    page.evaluate("() => { AbortSignal.timeout = () => AbortSignal.abort(new DOMException('', 'TimeoutError')); }")
    page.click("#listen")
    expect(page.locator("#message.error")).to_contain_text("taking too long")


def test_a_phrase_said_twice_gets_no_score(page):
    tip = {"phone": "", "what": "I heard more than the phrase.", "advice": "Say it once.", "unsure": False}
    answer = {"score": 50, "words": [], "extras": [], "tips": [tip], "too_long": True, "heard": "", "unchecked": []}
    page.route("**/api/check*", lambda route: route.fulfill(status=200, json=answer))
    record(page)
    expect(page.locator("#score")).to_have_text("Try again")
    expect(page.locator("#result")).to_contain_text("Say it once")


def test_an_answer_without_a_result(page):
    page.route("**/api/check*", lambda route: route.fulfill(status=200, body="{}"))
    record(page)
    expect(page.locator("#message.error")).to_have_text("Something went wrong. Please try again.")


def test_a_question_about_the_microphone_that_nobody_answers(page):
    page.evaluate("() => { MediaDevices.prototype.getUserMedia = () => new Promise(() => {}); }")
    page.clock.install()
    page.click("#record")
    expect(page.locator("#message")).to_contain_text("Allow it if you are asked")
    page.clock.fast_forward(61_000)
    expect(page.locator("#message")).to_contain_text("not allowed in time")
    expect(page.locator("#record")).to_be_enabled()


def test_a_long_result_fits_on_a_narrow_screen(page):
    page.set_viewport_size({"width": 320, "height": 640})
    page.fill("#text", "Je voudrais un café et un croissant " + "anticonstitutionnellement" * 3)
    record(page)
    assert page.evaluate("document.documentElement.scrollWidth") <= 320
    assert page.locator("#record").bounding_box()["height"] < 60  # "Record" stays on one line


def test_the_old_result_is_gone_for_screen_readers_too(page):
    record(page)
    expect(page.locator("#spoken")).not_to_be_empty()
    page.fill("#text", "la rue")
    expect(page.locator("#spoken")).to_be_empty()


def test_a_double_click_on_next_only_moves_one_step(page):
    page.set_viewport_size({"width": 375, "height": 700})
    open_lesson(page, "relaxed-e")
    page.locator("#go button").dblclick()
    page.wait_for_timeout(700)
    expect(page.locator("#step > p")).to_have_text("Press both words. Hear the difference.")
    page.mouse.click(2, 2)
    page.locator("#go button").dblclick()
    page.wait_for_timeout(700)
    expect(page.locator("#step .play")).to_be_visible()
    expect(page.locator("#step .pair button:enabled")).to_have_count(0)


def test_holding_enter_on_listen_asks_for_the_voice_once(page):
    asked = []
    page.on("request", lambda request: "/api/speak" in request.url and asked.append(request.url))
    page.focus("#listen")
    for _ in range(10):
        page.keyboard.down("Enter")
        page.wait_for_timeout(40)
    page.keyboard.up("Enter")
    page.wait_for_timeout(300)
    assert len(asked) == 1


def test_the_microphone_hint_waits_for_a_second(page):
    """A screen reader would say it into the microphone, which normally opens at once."""
    page.evaluate("() => { MediaDevices.prototype.getUserMedia = () => new Promise(() => {}); }")
    page.clock.install()
    page.clock.pause_at(datetime.datetime.now() + datetime.timedelta(hours=1))
    page.click("#record")
    expect(page.locator("#record")).to_be_disabled()
    page.clock.run_for(900)
    assert page.inner_text("#message") == ""
    page.clock.run_for(200)
    expect(page.locator("#message")).to_contain_text("Allow it if you are asked")


@pytest.mark.parametrize("answer", ["<html>", "", '{"score": 9'])
def test_a_broken_answer_gets_a_clear_message(page, answer):
    page.route("**/api/check*", lambda route: route.fulfill(status=200, body=answer))
    record(page)
    expect(page.locator("#message.error")).to_contain_text("did not arrive completely")
    expect(page.locator("#record")).to_be_enabled()


def test_a_voice_that_cannot_be_played_says_so(page):
    page.route("**/api/speak*", lambda route: route.fulfill(status=200, body="nothing"))
    page.click("#listen")
    expect(page.locator("#message.error")).to_contain_text("The voice did not play")


def test_enter_plays_the_typed_phrase(page):
    asked = []
    page.on("request", lambda request: asked.append(request.url) if "/api/speak" in request.url else None)
    page.fill("#text", "la rue")
    page.keyboard.press("Enter")
    expect(page.locator("#listen")).to_be_enabled()
    assert len(asked) == 1


def test_the_keyboard_keeps_its_place_when_the_models_load_again(page):
    loading = {"status": 503, "json": {"detail": "Loading the models…"}}
    page.route("**/api/speak*", lambda route: route.fulfill(**loading))
    page.route("**/api/status", lambda route: route.fulfill(json={"state": "loading", "message": "Loading…"}), times=1)
    page.focus("#listen")
    page.keyboard.press("Enter")
    expect(page.locator("#listen")).to_be_disabled()
    expect(page.locator("#listen")).to_be_enabled()
    expect(page.locator("#listen")).to_be_focused()


def test_a_double_click_on_record_starts_and_keeps_recording(page):
    page.dblclick("#record")
    expect(page.locator("#record")).to_have_text("Stop")
    page.wait_for_timeout(600)
    expect(page.locator("#record")).to_have_text("Stop")
    page.click("#record")
    expect(page.locator("#score")).to_have_text("Well done")


def test_a_microphone_that_stops_by_itself(page):
    page.evaluate(
        """() => {
  const ask = MediaDevices.prototype.getUserMedia;
  MediaDevices.prototype.getUserMedia = async () => window.stream = await ask();
}"""
    )
    page.click("#record")
    expect(page.locator("#record")).to_have_text("Stop")
    page.wait_for_timeout(800)
    page.evaluate("window.stream.getAudioTracks()[0].dispatchEvent(new Event('ended'))")
    expect(page.locator("#message")).to_contain_text("The microphone stopped by itself")
    expect(page.locator("#record")).to_have_text("Record")


def test_another_phrase_is_not_called_too_long(page, recogniser):
    open_lesson(page, "i", "say")
    recogniser.hears = "bɔ̃ʒuʁmadam"
    record(page)
    expect(page.locator("#result")).to_contain_text("too different from the phrase")


def test_a_phrase_said_many_times_is_not_called_another_one(page, recogniser):
    page.fill("#text", "Bonjour madame")
    recogniser.hears = "bɔ̃ʒuʁmadam" * 6
    record(page)
    expect(page.locator("#tip")).to_have_text("I heard more than the phrase. Say it once.")
    open_lesson(page, "u-ou", "say")
    choose(page, "la rue")
    recogniser.hears = "laʁy" * 6
    record(page, 0.5)
    expect(page.locator("#result")).to_contain_text("I heard more than the phrase. Say it once.")


def test_no_praise_for_a_phrase_with_an_unchecked_word(page, recogniser):
    page.fill("#text", "Bon week-end")
    recogniser.hears = "bɔ̃vwajaʒ"
    record(page)
    expect(page.locator("#score")).not_to_contain_text("Well done")
    expect(page.locator("#more-below")).to_contain_text("I did not check “week-end”")


@pytest.mark.parametrize(
    "text, problem",
    [("Bonjour 你好", "Please type French letters."), ("Oh" + " !" * 26, "Please use fewer punctuation marks.")],
)
def test_a_text_that_cannot_be_checked_is_refused_before_recording(page, text, problem):
    page.fill("#text", text)
    page.click("#record")
    expect(page.locator("#message")).to_have_text(problem)
    expect(page.locator("#record")).to_have_text("Record")


@pytest.mark.parametrize("size", [(360, 640), (390, 844), (1280, 800)])
def test_the_first_page_says_what_to_do(page, size):
    page.set_viewport_size({"width": size[0], "height": size[1]})
    page.click("header >> text=Lessons")
    expect(page.locator("#continue")).to_be_in_viewport(ratio=1)
    if size[1] > 640:
        expect(page.locator("#map a").first).to_be_in_viewport(ratio=1)
    expect(page.locator("#home")).to_contain_text("Your recordings are never saved or sent.")
    expect(page.locator("#about ul")).to_be_hidden()
    page.click("text=About this app")
    expect(page.locator("#about")).to_contain_text("it can miss a mistake or correct a sound that was right")


def test_every_drawing_of_a_mouth_has_its_own_parts(page):
    """Two drawings with the same id share their clip paths, and the lips are gone when the first one is hidden."""
    for lesson in ("u-ou", "un-une", "oi", "ui"):
        open_lesson(page, lesson, "learn")
        ids = page.evaluate("[...document.querySelectorAll('clipPath')].map(({ id }) => id)")
        assert len(ids) == len(set(ids)) >= 4


def test_a_letter_said_aloud_is_corrected_first(page, recogniser):
    recogniser.hears = "sətʁopətit"
    open_lesson(page, "silent-letters", "say")
    choose(page, "C'est trop petit")
    record(page, 0.5)
    expect(page.locator("#said .wrong")).to_have_text("t")
    expect(page.locator("#fix")).to_have_text("You said t → silent")
    expect(page.locator("#more-below")).to_contain_text("I heard “t” at the end of “petit”.")


def test_another_language(page):
    page.click("header >> text=Lessons")
    usual = page.evaluate("inOrder().map(({ id }) => id)")
    page.select_option("#tongue", label="Another language")
    assert page.evaluate("inOrder().map(({ id }) => id)") == usual
    page.reload()
    expect(page.locator("#tongue")).to_have_value("other")


def test_the_language_changes_in_every_tab(page):
    page.click("header >> text=Lessons")
    other = page.context.new_page()
    other.goto(page.url)
    other.select_option("#tongue", "Arabic")
    expect(page.locator("#map h2").first).to_have_text("First lessons for Arabic speakers")
    other.close()


@pytest.mark.parametrize("lessons", ['{"u-ou": {"said": 5}, "gn": null}', "[]"])
def test_damaged_progress_does_not_empty_the_page(page, lessons):
    page.evaluate("(text) => localStorage.setItem('progress', text)", f'{{"lessons": {lessons}}}')
    page.goto(page.url.split("#")[0] + "#/")
    page.reload()
    expect(page.locator("#continue")).to_have_text("Start the first lesson")


def test_a_slow_second_press_on_stop_keeps_the_result(page):
    record(page)
    expect(page.locator("#result")).to_be_visible()
    page.evaluate("() => { answeredAt = performance.now(); document.querySelector('#record').click(); }")
    page.wait_for_timeout(300)
    expect(page.locator("#record")).to_have_text("Record")
    expect(page.locator("#result")).to_be_visible()


def test_a_restart_during_a_recording(page, monkeypatch):
    page.click("#record")
    expect(page.locator("#record")).to_have_text("Stop")
    page.wait_for_timeout(500)
    monkeypatch.setattr(server.coach, "state", "loading")
    page.click("#record")
    expect(page.locator("#record")).to_be_disabled()
    page.wait_for_timeout(500)
    monkeypatch.setattr(server.coach, "state", "ready")
    expect(page.locator("#message")).to_contain_text("your recording was not checked")
    expect(page.locator("#record")).to_be_enabled()


def test_a_lesson_does_not_praise_a_wrong_sound(page, recogniser):
    open_lesson(page, "ill", "say")
    choose(page, "C'est ma fille")
    recogniser.hears = "sɛmafi"  # the mistake of this lesson, so its own advice
    record(page)
    expect(page.locator("#result")).to_contain_text("Make a clear “y” here")
    recogniser.hears = "sɛmafij"
    record(page)
    expect(page.locator("#result")).to_contain_text("Well done")
    recogniser.hears = "sulufij"  # the sound is right, but hardly anything else
    record(page)
    expect(page.locator("#result")).not_to_contain_text("Well done")


def test_an_unsure_tip_says_so(page, recogniser):
    page.fill("#text", "le chat est là")
    recogniser.hears = "ləʃatɛla"
    record(page)
    expect(page.locator("#more-below")).to_contain_text("The app is sometimes wrong")


def test_a_lesson_names_the_r_that_was_read_aloud(page, recogniser):
    open_lesson(page, "e-acute", "say")
    choose(page, "le premier janvier")
    recogniser.hears = "ləpʁəmjeʒɑ̃vjɛʁ"
    record(page)
    expect(page.locator("#more-below")).to_contain_text("“r” at the end of “janvier”")


def test_the_mouth_pictures_show_the_tongue_in_every_lesson_that_has_them(page):
    lessons = json.loads(LESSONS.read_text(encoding="utf-8"))
    with_pictures = [lesson for lesson in lessons if "mouths" in lesson]
    assert len(with_pictures) == 27
    for lesson in with_pictures:
        page.goto(f"{page.url.split('#')[0]}#/lesson/{lesson['id']}/learn")
        expect(page.locator("#lesson h1")).to_have_text(lesson["title"])
        expect(page.locator("figure .side")).to_have_count(len(lesson["mouths"]))
        expect(page.locator("figcaption").first).to_contain_text("Tongue:")
        for (marked, _), caption in zip(lesson["mouths"], page.locator("figcaption").all_inner_texts()):
            letters = re.search(r"\[(.+)\]", marked)[1]
            assert f"“{letters}” in {re.sub(r'[][]', '', marked)}" in caption
        assert "undefined" not in page.locator(".mouths").inner_html()
        assert "NaN" not in page.locator(".mouths").inner_html()


@pytest.mark.parametrize("lesson, buzzing", [("s-z", 1), ("d-t", 0), ("p-b", 1), ("v-f", 0), ("k-g", 1), ("j-ch", 1)])
def test_the_pictures_show_which_consonant_buzzes(page, lesson, buzzing):
    open_lesson(page, lesson)
    for index in (0, 1):
        figure = page.locator("figure").nth(index)
        expect(figure).to_contain_text("Throat: buzzes" if index == buzzing else "Throat: no buzz")
        expect(figure.locator(".buzz")).to_have_count(int(index == buzzing))
        expect(figure.locator(".ring")).to_have_count(1)
        expect(figure.locator("figcaption .ringed")).to_have_count(1)  # the line that the ring belongs to


def test_the_pictures_show_the_ways_out_for_the_air(page):
    open_lesson(page, "nasal-or-not")
    for index, (text, arrows) in enumerate([("nose and the mouth", 2), ("only through the mouth", 1), ("the nose", 1)]):
        expect(page.locator("figure").nth(index)).to_contain_text(text)
        expect(page.locator("figure").nth(index).locator(".air-tip")).to_have_count(arrows)
    expect(page.locator(".buzz")).to_have_count(0)  # on the “nn” alone, it would say that the vowels do not buzz


def test_small_round_lips_leave_a_hole_from_the_side(page):
    open_lesson(page, "u-ou")
    upper, lower = page.locator("figure").nth(1).locator(".side .lips").all()
    assert upper.bounding_box()["y"] + upper.bounding_box()["height"] < lower.bounding_box()["y"]


@pytest.mark.parametrize("lesson", ["oi", "ui", "ill", "clusters"])
def test_two_pictures_show_a_movement(page, lesson):
    open_lesson(page, lesson)
    first, then = page.locator("figure").all()
    expect(first).to_contain_text("First “")
    expect(first.locator(".before, .arrow")).to_have_count(0)
    expect(then).to_contain_text("Then “")
    expect(then).to_contain_text("Move:")
    expect(then).to_contain_text("Dashed line: where it was before")
    expect(then.locator(".side .before")).to_have_count(1)  # where the tongue was
    expect(then.locator(".arrow").first).to_be_visible()
    expect(then.locator("svg:not(.side) .before")).to_have_count(int(lesson in ("oi", "ui")))  # where the lips were


def test_a_silent_letter_that_is_said_does_not_count(page, recogniser):
    open_lesson(page, "silent-letters", "say")
    choose(page, "C'est trop petit")
    recogniser.hears = "sɛtʁopətit"
    record(page, 0.5)
    expect(page.locator("#more-below")).to_contain_text("silent here")
    said_well(page, 0)
    recogniser.hears = "sɛtʁopəti"
    record(page, 0.5)
    said_well(page, 1)


def test_continue_offers_a_lesson_that_is_not_finished(page):
    done = "Object.fromEntries(lessons.map((item) => [item.id, { said: item.say }]))"
    page.evaluate(
        f"localStorage.setItem('progress', JSON.stringify({{ last: {{ id: 'u-ou', step: 'Remember' }}, lessons: {{ ...{done}, gn: {{}} }} }}))"
    )
    page.goto(page.url.split("#")[0] + "#/")
    page.reload()
    expect(page.locator("#continue")).to_have_text("Continue: “gn”, as in montagne")
    page.evaluate(
        f"localStorage.setItem('progress', JSON.stringify({{ last: {{ id: 'gn', step: 'Remember' }}, lessons: {done} }}))"
    )
    page.reload()
    expect(page.locator("#continue")).to_contain_text("Practise again")


def test_first_lessons_exist_for_every_language(page):
    page.goto(page.url.split("#")[0] + "#/")
    for language in page.locator("#tongue option").evaluate_all("(all) => all.map((node) => node.value)"):
        page.select_option("#tongue", language)
        expect(page.locator("#map h2").first).to_have_text(
            f"First lessons for {language} speakers" if language not in ("", "other") else "First lessons"
        )
        expect(page.locator("#map ul").first.locator("li")).to_have_count(6)
        # A liaison is a letter that comes back and is then linked, so linking comes first.
        links = page.locator("#map a").evaluate_all("(all) => all.map((node) => node.hash)")
        assert links.index("#/lesson/linking/learn") < links.index("#/lesson/liaison/learn")


def test_the_words_under_the_mouth_pictures_can_be_heard(page):
    open_lesson(page, "in")
    for word, source in (("vin", "/voices/vin.mp3"), ("vent", "/voices/vent.mp3")):
        with page.expect_response(lambda response, source=source: source in response.url) as answer:
            page.click(f"figcaption >> text={word}")
        assert answer.value.ok


def test_a_word_left_out_does_not_count(page, recogniser):
    open_lesson(page, "joining-vowels", "say")
    choose(page, "J'ai eu mal")
    recogniser.hears = "ʒemal"
    record(page, 0.5)
    said_well(page, 0)
    recogniser.hears = "ʒeymal"
    record(page, 0.5)
    said_well(page, 1)


def test_progress_from_another_tab_is_kept(page, recogniser):
    open_lesson(page, "relaxed-e", "say")
    page.evaluate(
        "localStorage.setItem('progress', JSON.stringify({ lessons: { 'relaxed-e': { said: ['le livre'] } } }))"
    )
    choose(page, "ce matin")
    recogniser.hears = "sə matɛ̃"
    record(page, 0.5)
    assert progress(page)["lessons"]["relaxed-e"]["said"] == ["le livre", "ce matin"]


def test_continue_after_another_language_or_a_finished_step(page):
    def saved(progress):
        page.evaluate("(progress) => localStorage.setItem('progress', JSON.stringify(progress))", progress)
        page.goto(page.url.split("#")[0] + "#/")
        page.reload()

    saved({"last": {"id": "relaxed-e", "step": "Guess"}, "lessons": {"relaxed-e": {"said": ["le livre"]}}})
    expect(page.locator("#continue")).to_have_attribute("href", "#/lesson/relaxed-e/guess")
    page.select_option("#tongue", "Arabic")
    expect(page.locator("#continue")).to_have_text("Continue: Silent letters, as in petit")


def test_advice_for_another_language_is_not_shown(page):
    page.click("header >> text=Lessons")
    page.select_option("#tongue", "Spanish")
    open_lesson(page, "r")
    expect(page.locator("#step")).to_contain_text("If you speak Spanish")
    expect(page.locator("#step")).not_to_contain_text("If you speak Arabic")
    page.click("header >> text=Lessons")
    page.select_option("#tongue", "other")
    open_lesson(page, "r")
    expect(page.locator("#step")).not_to_contain_text("If you speak")


def test_a_lesson_does_not_ask_to_type_an_accent(page, recogniser):
    open_lesson(page, "linking", "say")
    choose(page, "Elle habite ici")
    recogniser.hears = "ɛlabite isi"
    record(page, 0.5)
    expect(page.locator("#more-below")).to_contain_text("The “e” is silent.")
    expect(page.locator("#more-below")).not_to_contain_text("type the accent")


CONTRAST = """(id) => {
  const light = (color) => {
    const [r, g, b] = color.match(/[\\d.]+/g).map((x) => x / 255).map((x) => (x <= 0.04045 ? x / 12.92 : ((x + 0.055) / 1.055) ** 2.4));
    return 0.2126 * r + 0.7152 * g + 0.0722 * b + 0.05;
  };
  const style = getComputedStyle(document.getElementById(id));
  const [a, b] = [light(style.color), light(style.backgroundColor)];
  return Math.max(a, b) / Math.min(a, b);
}"""


@pytest.mark.parametrize("colors", ["light", "dark"])
def test_stop_can_be_read_after_a_good_try(page, recogniser, colors):
    page.emulate_media(color_scheme=colors)
    open_lesson(page, "relaxed-e", "say")
    recogniser.hears = "lə livʁ"
    record(page, 0.5)
    expect(page.locator("#score")).to_have_text("Well done")
    wait_until(page, "performance.now() - answeredAt > 800")
    page.click("#record")
    expect(page.locator("#record")).to_have_text("Stop")
    assert page.evaluate(CONTRAST, "record") >= 4.5


@pytest.mark.parametrize("letters", ["", "0.08em"])  # some systems have wider ones
@pytest.mark.parametrize("size", [(320, 568), (360, 640), (1280, 560)])
def test_record_stays_on_the_screen_below_the_score(page, recogniser, size, letters):
    page.set_viewport_size({"width": size[0], "height": size[1]})
    page.evaluate("(space) => { document.body.style.letterSpacing = space; }", letters)
    open_lesson(page, "silent-letters", "say")
    choose(page, "C'est trop petit")
    recogniser.hears = "sɛ tʁo pəti"
    record(page, 0.5)
    score, buttons = page.locator("#score").bounding_box(), page.locator("#actions").bounding_box()
    assert 0 <= buttons["y"] and buttons["y"] + buttons["height"] <= size[1] + 1
    assert buttons["height"] < 80  # one row
    assert score["y"] >= buttons["y"] + buttons["height"] or score["y"] + score["height"] <= buttons["y"]


def test_continue_skips_all_that_is_done(page):
    phrases = {lesson["id"]: lesson["say"] for lesson in json.loads(LESSONS.read_text(encoding="utf-8"))}

    def offered(last, **mine):
        saved = {"last": {"id": "relaxed-e", "step": last}, "lessons": {"relaxed-e": mine}}
        page.evaluate("(progress) => localStorage.setItem('progress', JSON.stringify(progress))", saved)
        page.goto(page.url.split("#")[0] + "#/")
        page.reload()
        expect(page.locator("#continue")).to_have_attribute("href", re.compile("#/lesson/"))
        return page.get_attribute("#continue", "href")

    everything = phrases["relaxed-e"]
    assert "relaxed-e" not in offered("Say", said=everything)
    assert offered("Say", said=everything[:1]) == "#/lesson/relaxed-e/say"
    others = {name: {"said": said} for name, said in phrases.items()}
    others["ui"] = {"said": phrases["ui"][:3]}  # one more is needed
    page.evaluate(
        "(lessons) => localStorage.setItem('progress', JSON.stringify({ last: { id: 'r', step: 'Remember' }, lessons }))",
        others,
    )
    page.reload()
    expect(page.locator("#continue")).to_have_attribute("href", "#/lesson/ui/say")


def test_the_everyday_phrases(page, recogniser):
    page.click("header >> text=Lessons")
    page.click("header >> text=Phrases")
    expect(page.locator("#situations h2")).to_have_count(10)
    expect(page.locator("#situations button")).to_have_count(
        100
    )  # the phrases themselves, not only what they are about
    page.click("text=C'est trop cher")
    expect(page.locator("#lesson h1")).to_have_text("Shopping")
    expect(page.locator("#steps")).to_be_hidden()
    expect(page.locator("header [aria-current]")).to_have_text("Phrases")
    expect(page.locator("#said")).to_have_text("C'est trop cher")
    with page.expect_response(lambda response: "/api/speak" in response.url) as answer:
        page.click("#listen")
    assert parse_qs(urlsplit(answer.value.url).query)["text"] == ["C'est trop cher"]
    expect(page.locator("#record")).to_be_enabled()
    recogniser.hears = "sɛ tʁo sɛʁ"  # "ch" said as "s"
    record(page, 0.5)
    expect(page.locator("#more-below")).to_contain_text("It should be “ch”")
    expect(page.locator("#practise a")).to_have_text(
        "Practise this sound in the lesson “j” and “ch”, as in Jean and chant"
    )
    said_well(page, 1)  # one wrong sound is good enough for the ✓
    expect(page.locator("#fix")).to_have_text("You said s → ch")
    page.click("text=Next phrase")
    expect(page.locator("#said")).to_have_text("Je peux l'essayer ?")
    recogniser.hears = "madam"
    record(page, 0.5)
    expect(page.locator("#score")).to_have_text("Try again")
    said_well(page, 1)
    page.click("text=Next phrase")
    expect(page.locator("#said")).to_have_text("Vous l'avez en bleu ?")
    page.click("text=All phrases")
    page.click("text=C'est trop cher")  # also one with a ✓ can be chosen again
    expect(page.locator("#said")).to_have_text("C'est trop cher")
    recogniser.hears = "sɛ tʁo ʃo"  # chaud
    record(page, 0.5)
    expect(page.locator("#fix")).to_be_visible()
    page.click("text=All phrases")
    page.click("text=Je peux l'essayer ?")
    page.click("header >> text=Lessons")
    page.go_back()
    expect(page.locator("#said")).to_have_text("Je peux l'essayer ?")
    recogniser.hears = "ʒə pø lesɛje"
    record(page, 0.5)
    said_well(page, 2)
    expect(page.locator("#score")).to_have_text("Well done")
    page.click("header >> text=Phrases")
    expect(page.locator("#situations .said")).to_have_count(2)
    page.click("header >> text=Lessons")
    expect(page.locator("#continue")).to_contain_text("Start")  # the lessons have not begun


def test_the_last_phrase_of_a_situation(page, recogniser):
    page.evaluate("location.hash = '#/phrases/friends'")
    expect(page.locator("#lesson h1")).to_have_text("Talking with friends")
    page.evaluate(
        "localStorage.setItem('progress', JSON.stringify({ lessons: { friends: { said: situations.at(-1).say.slice(1) } } }))"
    )
    page.reload()
    page.evaluate(MICROPHONE, 0.3)
    recogniser.hears = "kɛs kə ty fɛ"
    record(page, 0.5)
    said_well(page, 10)
    page.click("#next >> text=All situations")
    expect(page.locator("#situations .said")).to_have_count(10)


def test_every_situation_opens_on_a_small_screen(page):
    page.set_viewport_size({"width": 320, "height": 568})
    page.click("header >> text=Phrases")
    expect(page.locator("#situations button").first).to_be_visible()
    assert page.evaluate("document.documentElement.scrollWidth") <= 320
    for path in page.evaluate("situations.map(({ id }) => `#/phrases/${id}`)"):
        page.evaluate("(path) => { location.hash = path; }", path)
        expect(page.locator("#count")).to_have_text("1 of 10")
        assert page.evaluate("document.documentElement.scrollWidth") <= 320


@pytest.mark.parametrize(
    "name, phrase, heard, advice",
    [
        ("linking", "avec elle", "ave ɛl", "start “elle” with it: “a-vè-kèl”"),
        ("linking", "Elle habite ici", "ɛl abi isi", "start “ici” with it: “a-bi-ti-ci”"),
        ("linking", "chaque année", "ʃa ane", "start “année” with it: “cha-ka-né”"),
        ("days-months", "C'est en juillet", "sɛt ɑ̃ ʒulje", "Start with the “u” of “tu”"),
        ("verb-endings", "Vous allez manger", "vuzali mɑ̃ʒi", "The “-ez” sounds like “é”"),
        ("verb-endings", "Ils partent demain", "il paʁ dəmɛ̃", "Say the “t”: “part”"),
        ("verb-endings", "Ils prennent le train", "il pʁɛ̃ lə tʁɛ̃", "Say the “n”: “prenn”"),
        ("fast-french", "Chais pas quoi faire", "ʒə sɛ pa kwa fɛʁ", "That was the full form, and it is correct too."),
    ],
)
def test_a_phrase_without_the_sound_that_the_lesson_is_about_does_not_count(
    page, recogniser, name, phrase, heard, advice
):
    recogniser.hears = heard
    open_lesson(page, name, "say")
    choose(page, phrase)
    record(page, 0.5)
    expect(page.locator("main")).to_contain_text(advice)
    said_well(page, 0)


def test_the_days_and_months_can_be_heard(page):
    open_lesson(page, "days-months", "learn")
    expect(page.locator(".alphabet button")).to_have_count(19)
    with page.expect_request("**/api/speak?*") as request:
        page.locator(".alphabet button", has_text="en août").click()
    assert request.value.url.endswith("&speed=slow")


def test_fast_french_is_played_fast(page):
    open_lesson(page, "fast-french", "listen")
    with page.expect_request("**/api/speak?*") as request:
        page.locator(".pair button").first.click()
    assert request.value.url.endswith("&speed=fast")

    page.evaluate("() => { Math.random = () => 0.99; }")  # the second word is played, so the first one is wrong
    open_lesson(page, "fast-french", "guess")
    page.get_by_role("button", name="Play", exact=True).click()
    page.locator("#step .pair button").first.click()
    with page.expect_request("**/api/speak?*") as request:  # to compare them after the answer
        page.get_by_role("button", name="Listen:").last.click()
    assert request.value.url.endswith("&speed=fast")


def test_a_wrong_guess_says_why_and_can_be_heard_again(page):
    page.evaluate("() => { Math.random = () => 0.99; }")  # the second word of the first pair is played
    open_lesson(page, "u-ou", "guess")
    first, second = page.evaluate("pairsOf(byId('u-ou'))[0].pair")
    page.get_by_role("button", name="Play", exact=True).click()
    choices = page.locator("#step .pair button")
    expect(choices.first).to_be_enabled()
    choices.first.click()
    expect(page.locator("#step .answer")).to_have_text(f"You chose {first}. It was {second}.")
    expect(page.locator("#step")).to_contain_text(
        re.compile("has “ou” as in “vous”.* has “u” as in “tu”|has “u”.* has “ou”")
    )
    expect(page.get_by_role("button", name=re.compile("^Next"))).to_have_count(1)
    expect(page.get_by_role("button", name="Next word")).to_be_focused()
    reason = page.locator("#step p[role=status]", has_text="has “")
    assert reason.bounding_box()["y"] < page.get_by_role("button", name="Next word").bounding_box()["y"]
    expect(page.locator("#step .pair .french:visible")).to_have_text([first, second])
    for word in (first, second):  # to compare them, not to choose again
        with page.expect_request(re.compile("/api/speak|/voices/")):
            page.get_by_role("button", name=f"Listen: {word}").click()
        expect(page.get_by_role("button", name=f"Listen: {word}")).to_be_enabled()
    expect(page.locator("#step .small").first).to_contain_text("1 of")
    with page.expect_request(re.compile("/api/speak|/voices/")):  # the next one plays at once
        page.get_by_role("button", name="Next word").click()
    expect(page.locator("#step .small").first).to_contain_text("2 of")


def sounds(word):
    return "".join(phone for part in phonetics.text_to_words(word) for phone in part["phones"])


def test_listening_practice_asks_nothing_twice(page):
    page.click("header >> text=Lessons")
    page.click("text=Listening practice")
    pairs = page.evaluate(
        "lessons.filter(hasGuess).flatMap(pairsOf).filter(({ real }) => real).map(({ pair }) => pair)"
    )
    # "sang" and "cent" are two words, but only one to the ear.
    keys = page.evaluate(
        "(pairs) => pairs.map((pair) => pair.map((word) => SAME_SOUND[word] ?? word).sort().join())", pairs
    )
    heard = [frozenset(map(sounds, pair)) for pair in pairs]
    assert len(set(zip(keys, heard))) == len(set(keys)) == len(set(heard))
    page.evaluate("() => { quiz = (box, questions) => { window.asked = questions.map(({ pair }) => pair); }; }")
    for _ in range(40):
        asked = page.evaluate("() => { openGame(); return window.asked; }")
        assert len({frozenset(map(sounds, pair)) for pair in asked}) == len(asked) == 10


def test_a_round_has_at_most_eight_words_and_all_can_come(page):
    page.click("header >> text=Lessons")
    for lesson in page.evaluate("lessons.filter(hasGuess).map(({ id }) => id)"):
        asked, rounds = page.evaluate(
            """(id) => {
              const all = Array.from({ length: 60 }, () => pick(pairsOf(byId(id)), LESSON_ROUNDS));
              return [new Set(all.flat().map(({ pair }) => pair.join())).size, Math.max(...all.map((one) => one.length))];
            }""",
            lesson,
        )
        assert rounds <= 8
        assert asked == page.evaluate("(id) => new Set(pairsOf(byId(id)).map(({ pair }) => pair.join())).size", lesson)


def test_the_pairs_that_were_not_asked_yet_come_first(page):
    open_lesson(page, "u-ou", "guess")
    asked = page.evaluate(
        """() => {
          const questions = [..."abcdefghijkl"].map((letter) => ({ pair: [letter, "x"] }));
          return [1, 2, 3].map(() => pick(questions, LESSON_ROUNDS).map(({ pair }) => pair[0]));
        }"""
    )
    assert [len(set(letters)) for letters in asked] == [8, 8, 8]
    assert set(asked[0] + asked[1][:4]) == set("abcdefghijkl")
    assert set(asked[1][4:] + asked[2]) == set("abcdefghijkl")


def test_the_app_doubts_only_once(page, recogniser):
    recogniser.hears = "ɛl abite isi"
    open_lesson(page, "linking", "say")
    choose(page, "Elle habite ici")
    record(page, 0.5)
    expect(page.locator("#more-below")).to_contain_text("The app is sometimes wrong about this sound.")
    expect(page.locator("#caution")).not_to_contain_text("can also be wrong")


def test_the_app_does_not_expect_a_rising_voice_in_every_question(page, recogniser, monkeypatch):
    melody_is(monkeypatch, DOWN, UP)
    recogniser.hears = "uɛlaɡaʁ"
    open_lesson(page, "melody", "say")
    choose(page, "Où est la gare ?")
    record(page, 0.5)
    expect(page.locator("#result")).to_contain_text("I do not judge")


def test_a_failed_phrase_leads_to_the_ones_after_it(page, recogniser):
    recogniser.hears = "bɔ̃"
    open_lesson(page, "melody", "say")
    record(page, 0.5)
    page.click("#next")
    expect(page.locator("#said")).to_have_text(page.evaluate("lesson.say[1]"))
    page.locator("#list button").last.click()
    record(page, 0.5)
    expect(page.locator("#next")).to_have_text("Next lesson")


@pytest.mark.parametrize("language", ["", "Arabic", "Chinese", "English", "German", "Portuguese", "Spanish"])
def test_the_order_of_the_lessons(page, language):
    page.click("header >> text=Lessons")
    page.select_option("#tongue", language)
    order = page.evaluate("inOrder().map(({ id }) => id)")
    hard = page.evaluate("(tongue) => lessons.filter((item) => isHardFor(item, tongue)).map(({ id }) => id)", language)
    assert sorted(order) == sorted(page.evaluate("lessons.map(({ id }) => id)"))
    assert {"an", "rhythm", "linking", "liaison", "no-liaison", "melody", "verb-endings"} <= set(order[:13])
    # A liaison is a special case of linking, and without the next lesson people link too much.
    assert order.index("linking") < order.index("liaison") == order.index("no-liaison") - 1
    assert order.index("nasal-or-not") > max(order.index("an"), order.index("on"))
    assert set(hard) <= set(order[: 13 + len(hard)])


def melody_is(monkeypatch, *answers):
    """What the server measures, for the learner first and then for the French voice."""
    answers = iter(answers)
    monkeypatch.setattr(server.melody, "measure", lambda words, audio, recogniser: next(answers))


UP = {"words": [[0.0, None, 0.5], [-1.0, 0.0, 5.0]], "end": "up"}
DOWN = {"words": [[1.0, 0.5, 0.0], [0.0, -2.0, -6.0]], "end": "down"}
MIXED = {"words": [[], [0.0, 1.0, 0.0]], "end": ""}


@pytest.mark.parametrize(
    "learner, french, sentence",
    [
        (UP, UP, "Your voice went up at the end. The French voice went up too."),
        (DOWN, UP, "Your voice went down at the end. The French voice went up at the end."),
        (MIXED, MIXED, "Your voice did not clearly go up or down at the end. The French voice did not either."),
    ],
)
def test_the_melody_is_drawn_and_said_in_words(page, recogniser, monkeypatch, learner, french, sentence):
    melody_is(monkeypatch, learner, french)
    recogniser.hears = "tyvjɛ̃"
    open_lesson(page, "melody", "say")
    page.set_viewport_size({"width": 320, "height": 600})
    record(page, 0.5)
    expect(page.locator("#melody-text")).to_have_text(sentence)
    expect(page.locator("#spoken")).to_contain_text(sentence)
    expect(page.locator("#lines")).to_have_attribute("aria-hidden", "true")
    expect(page.locator("#lines .mine svg")).to_have_count(2)
    expect(page.locator("#lines [lang=fr]")).to_have_text(["Tu", "viens\u00a0?"])
    mine, theirs = (page.locator(f"#lines .{name}").last.bounding_box() for name in ("mine", "theirs"))
    assert mine["y"] < theirs["y"] and mine["x"] == theirs["x"]
    assert page.evaluate("document.documentElement.scrollWidth") <= 320
    ends = [
        page.locator(f"#lines .{name} path:not(.middle, .tip)").last.get_attribute("d") for name in ("mine", "theirs")
    ]
    assert [float(end.split()[-1]) for end in ends] == [-voice["words"][1][2] for voice in (learner, french)]
    # The phrase counts, as without a line.
    fell = learner is DOWN
    expect(page.locator("#score")).to_have_text("The sounds are right" if fell else "Well done")
    expect(page.locator("#result")).to_contain_text("your voice went down" if fell else "I do not judge")
    said_well(page, 1)


def test_there_is_no_line_when_the_voice_was_not_measured(page, recogniser, monkeypatch):
    melody_is(monkeypatch, UP, UP, None)
    recogniser.hears = "tyvjɛ̃"
    open_lesson(page, "melody", "say")
    record(page, 0.5)
    expect(page.locator("#melody")).to_be_visible()
    record(page, 0.5)
    expect(page.locator("#result")).to_be_visible()
    expect(page.locator("#melody")).to_be_hidden()
    expect(page.locator("#spoken")).not_to_contain_text("Your voice")


def test_other_lessons_have_no_line(page, recogniser, monkeypatch):
    recogniser.hears = "ləkanada"
    open_lesson(page, "rhythm", "say")
    choose(page, "le Canada")
    with page.expect_request("**/api/check*") as request:
        record(page, 0.5)
    assert "lines" not in request.value.url
    expect(page.locator("#result")).to_contain_text("cannot check the rhythm")
    expect(page.locator("#melody")).to_be_hidden()


SIZES = [(360, 640), (390, 844), (1280, 800)]


@pytest.mark.parametrize("size", SIZES)
def test_the_phrase_and_record_are_always_in_sight(page, recogniser, size):
    """For every phrase, when it opens and after a result. Record does not move."""
    page.set_viewport_size({"width": size[0], "height": size[1]})
    seen = """(ids) => ids.map((id) => {
      const { top, bottom } = document.getElementById(id).getBoundingClientRect();
      return top >= 0 && bottom <= innerHeight + 0.5;
    })"""
    both = ["now", "record"]
    page.evaluate("location.hash = '#/phrases'")
    phrases = page.locator("#situations button")
    expect(phrases).to_have_count(100)
    for number in range(100):
        if number % 20 == 0:
            page.reload()  # Safari allows only 100 changes of the address in ten seconds
            expect(phrases).to_have_count(100)
        name = phrases.nth(number).locator(".french").inner_text()
        phrases.nth(number).click()
        expect(page.locator("#said")).to_have_text(name)
        assert page.evaluate(seen, both) == [True, True], name
        page.click("text=All phrases")
    results = {}
    for name, phrase in page.evaluate(
        "[...lessons, ...situations].flatMap(({ id, say }) => say.map((text) => [id, text]))"
    ):
        heard = said_right(phrase)
        wrong = heard.replace("y", "u").replace("ʁ", "l").replace("ɛ", "i").replace("ɑ̃", "ɔ̃").replace("ə", "e")
        for sounds_heard in (heard, wrong):
            answer = phonetics.assess(phrase, sounds_heard)
            results.setdefault(name, []).append([phrase, answer | {"heard": sounds_heard, "unchecked": []}])
    for number, (name, answers) in enumerate(results.items()):
        if number % 40 == 0:
            page.reload()
            expect(page.locator("main")).to_be_visible()
            page.wait_for_function("lessons.length && situations.length")
        kind = "lesson" if page.evaluate("(id) => Boolean(byId(id))", name) else "phrases"
        page.evaluate("(path) => { location.hash = path; }", f"#/{kind}/{name}" + ("/say" if kind == "lesson" else ""))
        expect(page.locator("#said")).to_be_visible()
        for phrase, answer in answers:
            before, after, visible = page.evaluate(
                """([phrase, answer, seen, both]) => {
                  const place = () => $("record").getBoundingClientRect().top;
                  const inSight = new Function(`return ${seen}`);
                  choose(phrase);
                  const before = place();
                  render(answer);
                  renderLesson(answer);
                  return [before, place(), both.map((id) => {
                    const { top, bottom } = $(id).getBoundingClientRect();
                    return top >= 0 && bottom <= innerHeight + 0.5;
                  })];
                }""",
                [phrase, answer, seen, both],
            )
            assert visible == [True, True], phrase
            assert before == after, (phrase, page.inner_text("#result"))


@pytest.mark.parametrize("size", SIZES)
def test_record_does_not_move_with_a_typed_phrase(page, recogniser, size):
    page.set_viewport_size({"width": size[0], "height": size[1]})
    for phrase, heard in (("Un bon vin blanc", "œ̃bovɛ̃bɑ̃"), ("Je voudrais un café et un croissant", "ʒə")):
        page.fill("#text", phrase)
        place = "$('record').getBoundingClientRect().top + scrollY"
        before = page.evaluate(place)
        page.click("#record")
        expect(page.locator("#message")).to_have_text("Speak now, then press Stop.")
        assert page.evaluate(place) == before
        page.wait_for_timeout(500)
        page.click("#record")
        recogniser.hears = heard
        expect(page.locator("#result")).to_be_visible()
        assert page.evaluate(place) == before
        expect(page.locator("#now")).to_be_in_viewport(ratio=1)
        expect(page.locator("#record")).to_be_in_viewport(ratio=1)
        page.wait_for_timeout(800)  # just after a result, a press is ignored


def test_there_is_one_next_step_on_every_screen(page, recogniser):
    page.set_viewport_size({"width": 390, "height": 844})

    def check(main):
        expect(page.locator(".main:visible")).to_have_text([main] if main else [])
        assert page.get_by_role("button", name=re.compile("^Next")).count() <= 1
        text = page.inner_text("body") + page.inner_text("#spoken")
        assert not re.search(r"%|You got|\bpoints?\b|\bscore\b|\bgame\b", text)
        assert (
            "game"
            not in " ".join(
                page.locator("[aria-label]").evaluate_all("(all) => all.map((node) => node.ariaLabel || '')")
            ).lower()
        )

    page.click("header >> text=Lessons")
    check("Start the first lesson")
    page.click("#continue")
    check("Next: Listen")
    page.click("#go button")
    check("Next: Guess the word")
    page.evaluate("() => { Math.random = () => 0.99; }")
    page.click("#go button")
    expect(page.locator("#step .play")).to_be_visible()
    while not page.get_by_text("That was the last word.").is_visible():
        if page.locator("#step .play.main").is_visible():
            check("Play")
            page.click("#step .play")
        else:
            check("Next word")
            page.click("text=Next word")
        expect(page.locator("#step .pair button:enabled")).to_have_count(2)
        check("")
        page.locator("#step .pair button").first.click()
    check("Next: Say")
    page.click("text=Next: Say")
    check("Record")
    recogniser.hears = "le livʁ"
    record(page, 0.5)
    check("Record")
    recogniser.hears = "lə livʁ"
    record(page, 0.5)
    check("Next phrase")
    page.click("#next")
    check("Record")
    open_phrase(page, "C'est trop cher")
    check("Record")
    recogniser.hears = "sɛ tʁo sɛʁ"
    record(page, 0.5)
    check("Record")
    recogniser.hears = "sɛ tʁo ʃɛʁ"
    record(page, 0.5)
    check("Next phrase")
    page.click("header >> text=Phrases")
    check("")
    page.click("header >> text=Check a phrase")
    check("Record")


def test_a_finished_lesson_leads_to_the_next_one(page, recogniser):
    """Without saying all of it. The main button still offers the next phrase."""
    page.evaluate("save((saved) => { saved.lessons.r = { said: ['a', 'b', 'c'] }; })")
    open_lesson(page, "r", "say")
    first = page.inner_text("#said")
    expect(page.locator("#finished")).to_be_hidden()
    recogniser.hears = said_right(first)
    record(page, 0.5)
    expect(page.locator("#next")).to_have_text("Next phrase")
    expect(page.locator("#next")).to_have_class("main")
    page.click("text=Go to the next lesson")
    expect(page.locator("#lesson h1")).to_have_text(page.evaluate("following(byId('r')).title"))
    expect(page.locator("#steps [aria-current]")).to_have_text("Learn")
    expect(page.locator("#finished")).to_be_hidden()


def test_a_missing_sound(page, recogniser):
    recogniser.hears = "dəmɛ̃mat"
    record(page, 0.5)
    expect(page.locator("#fix")).to_have_text("You did not say in")
    expect(page.locator("#fix .good")).to_have_attribute("lang", "fr")


def test_one_mistake_is_listed_once(page, recogniser):
    page.fill("#text", "Je pars demain matin")
    recogniser.hears = "ʒəpaʁdəmɛnmatin"
    record(page, 0.5)
    page.click("#sounds summary")
    expect(page.locator("#marks li")).to_have_count(1)
    expect(page.locator("#marks li")).to_contain_text("In “matin” I did not hear “in” as in “vin”.")


def test_another_step_of_the_lesson_keeps_the_phrase(page):
    open_lesson(page, "u-ou", "say")
    page.locator("#list button").nth(8).click()
    phrase = page.inner_text("#said")
    page.click("#steps >> text=Learn")
    page.click("#steps >> text=Say")
    expect(page.locator("#said")).to_have_text(phrase)
    expect(page.locator("#count")).to_contain_text("9 of")


def test_play_keeps_its_place(page):
    """The two words must not move when the learner is about to choose one."""
    page.evaluate("byId('u-ou').real = []")  # the app's own voice
    open_lesson(page, "u-ou", "guess")
    parts = page.locator("#step .play, #step .pair button")
    places = [part.bounding_box() for part in parts.all()]
    page.click("#step .play")
    expect(page.locator("#step .pair button:enabled")).to_have_count(2)
    assert places == [part.bounding_box() for part in parts.all()]


def test_listening_practice_comes_after_the_first_lessons(page):
    page.click("header >> text=Lessons")
    for language in ("Arabic", "Spanish"):
        page.select_option("#tongue", language)
        order = page.locator("#map h2, #practice").all_inner_texts()
        assert order[0].startswith("First lessons") and order[1].startswith("Listening practice")


def test_the_groups_of_example_words_have_a_heading(page):
    """Where the blue letters alone do not tell what the difference is."""
    open_lesson(page, "silent-letters", "learn")
    expect(page.locator(".words > p")).to_have_text(["Not said", "Said"])
    for lesson in page.evaluate(
        "lessons.filter(({ heads }) => heads).map(({ heads, words }) => [heads.length, words.length])"
    ):
        assert lesson[0] == lesson[1]
    for keys in page.locator(
        ".words"
    ).all():  # words in one row have boxes of the same height, with a real voice or not
        boxes = [key.bounding_box() for key in keys.locator("button").all()]
        assert len({round(box["height"]) for box in boxes if box["y"] == boxes[0]["y"]}) == 1


def test_the_example_words_for_each_sound(page):
    page.click("header >> text=Lessons")
    page.evaluate("byId('u-ou').words = [['t[u]', 'r[u]e'], ['v[ou]s', 'j[ou]r']]")
    open_lesson(page, "u-ou")
    groups = page.locator("#step .words")
    expect(groups).to_have_count(2)
    expect(groups.nth(1).locator("b")).to_have_text(["ou", "ou"])
    expect(groups.nth(1).locator(".french")).to_have_text(["vous", "jour"])
    with page.expect_request("**/api/speak?*") as request:
        groups.first.get_by_role("button", name=re.compile("^tu ")).click()
    assert parse_qs(urlsplit(request.value.url).query)["text"] == ["tu"]
    with page.expect_request("**/voices/jour*"):  # a real person where there is one
        page.locator("#step .words .clip").click()
    places = [page.locator(f"#step {part}").first.bounding_box()["y"] for part in ("figure", "ul", ".words", "details")]
    assert places == sorted(places)


def test_the_same_mistake_in_two_places_is_one_correction(page, recogniser):
    page.fill("#text", "Il part à Paris")
    recogniser.hears = "ilbaʁabaʁi"
    record(page, 0.5)
    expect(page.locator("#said .wrong")).to_have_text(["p", "P"])
    expect(page.locator("#fix")).to_have_text("You said b → p")
    expect(page.locator("#sounds summary")).to_have_text("More about this result")


def test_my_voice_can_be_heard(page):
    record(page)
    page.click("text=Hear my voice")
    wait_until(page, "$('playback').currentTime > 0.1")
    page.click("#listen")
    assert page.evaluate("$('playback').paused")


def test_a_lesson_and_a_phrase_with_the_keyboard_only(page, recogniser):
    """The focus is always on something that can be seen, and never back at the top."""
    # Safari on a Mac goes to links and buttons only with Option and Tab.
    tab = "Alt+Tab" if os.getenv("BROWSER") == "webkit" and sys.platform == "darwin" else "Tab"

    def press(text):
        for _ in range(40):
            page.keyboard.press(tab)
            if page.evaluate("document.activeElement.textContent.trim()") == text:
                break
        assert page.evaluate("document.activeElement.textContent.trim()") == text
        page.keyboard.press("Enter")

    def focus_is_visible():
        assert page.evaluate(
            "document.activeElement !== document.body && document.activeElement.matches(':focus-visible')"
        )

    page.click("header >> text=Lessons")
    page.evaluate("() => { Math.random = () => 0.99; }")
    press("Start the first lesson")
    expect(page.locator("#lesson h1")).to_be_focused()
    press("Next: Listen")
    expect(page.locator("#step")).to_be_focused()
    press("Next: Guess the word")
    expect(page.locator("#step")).to_be_focused()
    press("Play")
    last = page.get_by_text("That was the last word.")
    while not last.is_visible():
        expect(page.locator("#step .pair button:enabled")).to_have_count(2)
        page.keyboard.press(tab)
        while page.evaluate("!document.activeElement.closest('.pair')"):
            page.keyboard.press(tab)
        page.keyboard.press("Enter")
        focus_is_visible()
        if not last.is_visible():
            page.keyboard.press("Enter")  # "Next word" has the focus
            focus_is_visible()
    page.keyboard.press("Enter")
    expect(page.locator("#now")).to_be_focused()
    recogniser.hears = "lə livʁ"
    press("Record")
    expect(page.locator("#record")).to_have_text("Stop")
    page.wait_for_timeout(500)
    page.keyboard.press("Enter")
    expect(page.locator("#score")).to_have_text("Well done")
    expect(page.locator("#record")).to_be_focused()
    press("Next phrase")
    expect(page.locator("#count")).to_contain_text("2 of")
    expect(page.locator("#now")).to_be_focused()
    focus_is_visible()
