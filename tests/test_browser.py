"""The web page in a real browser, with a made-up microphone and no speech models.

BROWSER picks the browser: chromium (default), firefox or webkit, the engine of Safari.
"""

import datetime
import json
import os
import re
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
    expect(page.locator("#steps [aria-current]")).to_have_text(step.capitalize())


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
    expect(page.locator("#score")).to_have_text("100% · Well done, I found no mistake")
    expect(page.locator("#tips li")).to_have_count(0)
    # The recording can be played back.
    wait_until(page, "document.querySelector('#playback').duration > 0.5")

    # The server received the tone at the right speed, whatever format the browser records in.
    audio = recogniser.recordings[0]
    assert 0.5 < len(audio) / server.SAMPLE_RATE < 5
    strongest = np.abs(np.fft.rfft(audio)).argmax() * server.SAMPLE_RATE / len(audio)
    assert strongest == pytest.approx(PITCH, rel=0.02)


def test_a_mistake_gets_one_tip(page, recogniser):
    recogniser.hears = "təmɛ̃matɔ̃"
    record(page, 0.5)
    expect(page.locator("#words .wrong")).to_have_text(["d", "ɛ̃"])
    expect(page.locator("#tips li")).to_have_count(1)

    page.fill("#text", "Bonjour")
    expect(page.locator("#result")).to_be_hidden()


def test_a_screen_reader_gets_the_whole_result(page, recogniser):
    recogniser.hears = "ty a vy la ʁu"
    page.fill("#text", "Tu as vu la rue")
    record(page)
    expect(page.locator("#words")).to_contain_text("(In “rue” I heard “ou”")
    expect(page.locator("#spoken")).to_contain_text(page.locator("#score").inner_text())
    expect(page.locator("#spoken")).to_contain_text(page.locator("#tips li").inner_text())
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
    page.click("#examples button >> nth=0")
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


def progress(page):
    return page.evaluate("JSON.parse(localStorage.getItem('progress'))")


def test_a_lesson(page, recogniser):
    page.click("header >> text=Lessons")
    expect(page.locator("#continue")).to_have_text("Start the first lesson")
    page.click("#continue")
    expect(page.locator("#step figure")).to_have_count(2)
    expect(page.locator("#actions")).to_be_hidden()
    expect(page.locator("#sign")).not_to_have_class(re.compile("lit"))

    page.click("#next")
    with page.expect_response(lambda response: "/api/speak" in response.url) as answer:
        page.get_by_role("button", name="les livres").click()
    assert answer.value.ok and answer.value.url.endswith("&speed=slow")

    # Guess every pair right: the test looks at which one was really played.
    page.click("#next")
    for left in (4, 3, 2, 1, 0):
        sound = "/api/speak" if left else "/voices/"  # the last pair is said by a real person
        with page.expect_response(lambda response, sound=sound: sound in response.url) as answer:
            page.get_by_role("button", name="Play", exact=True).click()
        url = answer.value.url
        played = parse_qs(urlsplit(url).query)["text"][0] if left else re.search(r"/voices/(.+)-\d", url)[1]
        guess = page.locator("#step .pair button", has=page.get_by_text(played, exact=True))
        expect(guess).to_be_enabled()
        guess.click()
        expect(page.locator("#step p.answer").first).to_contain_text(f"Yes, it was “{played}”")
        another = page.get_by_role("button", name="Another one")
        expect(another).to_have_count(1 if left else 0)
        if left:
            another.click()
    expect(page.locator("#step")).to_contain_text("You got 5 of 5.")
    expect(page.locator("#step")).to_contain_text("A new star!")
    expect(page.locator("#stars")).to_have_attribute("aria-label", "1 of 3 stars")
    expect(page.locator("#sign")).to_have_class(re.compile("lit"))

    # Only the sound of the lesson counts.
    page.click("#next")
    expect(page.locator("#step")).to_contain_text("the book")
    recogniser.hears = "le livʁ"
    record(page, 0.5)
    expect(page.locator("#lesson-result")).to_contain_text(
        "In “le” I heard “é” as in “été”. It should be “e”. Keep the tongue"
    )
    expect(page.locator("#star")).to_be_hidden()
    expect(page.locator("#next")).to_have_text("Next phrase: ce matin")
    recogniser.hears = "livʁ"
    record(page, 0.5)
    expect(page.locator("#lesson-result")).to_contain_text("I did not hear the sound of this lesson")
    recogniser.hears = "lə lifʁ"
    record(page, 0.5)
    expect(page.locator("#lesson-result")).to_contain_text("Well done")
    expect(page.locator("#star")).to_contain_text("A new star! You missed it before")
    expect(page.locator("#words .wrong, #words .close")).to_have_count(0)
    expect(page.locator("#score")).to_be_hidden()

    # The other phrases, one after the other, give the last star.
    for phrase, heard in [
        ("ce matin", "sə matɛ̃"),
        ("le petit frère", "lə pəti fʁɛʁ"),
        ("Je te vois demain", "ʒə tə vwa dəmɛ̃"),
    ]:
        expect(page.locator("#next")).to_have_text(f"Next phrase: {phrase}")
        page.click("#next")
        expect(page.locator("#step [aria-pressed=true]")).to_contain_text(phrase)
        recogniser.hears = heard
        record(page, 0.5)
        expect(page.locator("#lesson-result")).to_contain_text("Well done")
    expect(page.locator("#stars")).to_have_attribute("aria-label", "3 of 3 stars")

    page.click("#next")
    expect(page.locator("#step")).to_contain_text("je, me, te, se, le")
    expect(page.locator("#next")).to_contain_text("Next lesson")

    page.click("header >> text=Lessons")
    expect(page.locator("#total")).to_have_text("You have 3 of 139 stars.")
    expect(page.locator("#map .lit")).to_have_text(["e"])
    expect(page.locator("#continue")).to_contain_text("Silent letters")

    # Checking a phrase looks at every sound.
    page.click("header >> text=Check a phrase")
    expect(page.locator("#next")).to_be_hidden()
    expect(page.locator("#text")).to_have_value(PHRASE)
    recogniser.hears = PERFECT
    record(page, 0.5)
    expect(page.locator("#score")).to_have_text("100% · Well done, I found no mistake")
    expect(page.locator("#lesson-result")).to_be_hidden()


def test_a_star_is_never_lost(page, recogniser):
    open_lesson(page, "relaxed-e", "say")
    recogniser.hears = "lə livʁ"
    record(page, 0.5)
    expect(page.locator("#star")).to_have_text("★ A new star! ")
    recogniser.hears = "le livʁ"
    record(page, 0.5)
    expect(page.locator("#stars")).to_have_attribute("aria-label", "1 of 3 stars")
    recogniser.hears = "lə livʁ"
    record(page, 0.5)
    expect(page.locator("#star")).to_have_text("You missed it before, and this time you got it.")
    page.reload()
    expect(page.locator("#stars")).to_have_attribute("aria-label", "1 of 3 stars")


def test_every_lesson_opens(page):
    page.click("header >> text=Lessons")
    expect(page.locator("#map .plate").first).to_be_visible()
    titles = page.locator("#map a").evaluate_all("(all) => all.map((node) => node.children[1].textContent)")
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
            assert page.inner_text("#step").strip()
            if step != "Remember":
                page.click("#next")
        page.click("#next")
    expect(page.locator("#home")).to_be_visible()


def test_the_page_opens_where_the_learner_stopped(page):
    open_lesson(page, "liaison", "hear")
    page.reload()
    expect(page.locator("#lesson h1")).to_have_text("Liaison, as in les amis")
    expect(page.locator("#steps [aria-current]")).to_have_text("Hear")
    page.click("#next")
    expect(page.locator("#steps [aria-current]")).to_have_text("Guess")
    page.go_back()
    expect(page.locator("#steps [aria-current]")).to_have_text("Hear")
    page.click("header >> text=Lessons")
    expect(page.locator("#continue")).to_have_text("Continue: Liaison, as in les amis")
    page.click("#continue")
    expect(page.locator("#steps [aria-current]")).to_have_text("Hear")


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
    phone.click("#next")
    expect(phone.locator("#steps [aria-current]")).to_have_text("Hear")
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
    expect(phone.locator("#score")).to_contain_text("100%")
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
    expect(page.locator("#stars")).to_have_attribute("aria-label", "0 of 3 stars")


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
    open_lesson(page, "relaxed-e", "remember")
    expect(page.locator("#next")).to_have_text("Next lesson: “u” and “ou”, as in tu and tout")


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
    expect(page.locator("#next")).to_be_disabled()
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


def test_the_listening_game(page):
    page.click("header >> text=Lessons")
    page.click("#play-game")
    missed = []
    for number in range(1, 11):
        expect(page.locator("#round .muted")).to_contain_text(f"{number} of 10")
        with page.expect_response(lambda response: "/voices/" in response.url) as answer:
            page.get_by_role("button", name="Play", exact=True).click()
        assert answer.value.ok
        pair = page.locator("#round .pair button")
        words = [pair.nth(i).inner_text().split("\n")[0].strip() for i in (0, 1)]
        said = re.search(r"/voices/(.+)-\d", answer.value.url)[1]
        if plain(words[0]) != said:  # the first word is pressed, so this one is wrong
            missed.append(words)
        pair.first.click()
        if number < 10:
            page.get_by_role("button", name="Another one").click()
    result = page.locator("#round [role=status]").last
    expect(result).to_contain_text("of 10")
    right = int(re.search(r"You got (\d+)", result.inner_text())[1])
    assert (progress(page) or {}).get("best", 0) == right  # nothing is saved for 0
    assert right == 10 - len(missed)
    lessons = {lesson["id"]: lesson.get("real", []) for lesson in json.loads(LESSONS.read_text(encoding="utf-8"))}
    links = [link.get_attribute("href").split("/")[2] for link in result.locator("a").all()]
    assert all(any(sorted(words) in map(sorted, lessons[name]) for name in links) for words in missed)
    assert all(any(sorted(words) in map(sorted, lessons[name]) for words in missed) for name in links)
    page.get_by_role("button", name="Play again").click()
    expect(page.locator("#round .muted")).to_contain_text("1 of 10")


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
        ("no-liaison", "un restaurant italien", "œ̃ ʁɛstoʁɑ̃t italjɛ̃", "Listen to it, then record it again."),
    ],
)
def test_no_star_for_another_letter_or_number(page, recogniser, lesson, phrase, heard, tip):
    open_lesson(page, lesson, "say")
    page.get_by_role("button", name=phrase).click()
    recogniser.hears = unicodedata.normalize("NFD", heard)
    record(page, 0.5)
    expect(page.locator("#lesson-result")).to_contain_text(tip)
    expect(page.locator("#star")).to_be_hidden()
    expect(page.locator("#stars")).to_have_attribute("aria-label", re.compile("^0 of"))


def test_every_letter_can_be_heard(page):
    open_lesson(page, "alphabet")
    expect(page.locator(".alphabet button")).to_have_count(26)
    with page.expect_response(lambda response: "/api/speak" in response.url) as answer:
        page.get_by_role("button", name="Y i grec").click()
    assert parse_qs(urlsplit(answer.value.url).query)["text"] == ["la lettre Y"]


def test_a_lesson_that_checks_the_whole_phrase(page, recogniser):
    open_lesson(page, "joining-vowels", "say")
    expect(page.locator("#steps a")).to_have_text(["Learn", "Say", "Remember"])
    recogniser.hears = "tu"  # only half of it
    record(page, 0.5)
    expect(page.locator("#score")).to_have_text("Listen and try again")
    expect(page.locator("#lesson-result")).to_be_hidden()
    expect(page.locator("#stars")).to_have_attribute("aria-label", "0 of 2 stars")
    recogniser.hears = "tuafʁwa"  # one mistake in the whole phrase is good enough to go on
    record(page, 0.5)
    expect(page.locator("#words .wrong")).to_have_text(["y"])
    expect(page.locator("#score")).to_have_text("Good, nearly there")
    expect(page.locator("#stars")).to_have_attribute("aria-label", "1 of 2 stars")


def test_every_marked_sound_is_explained(page, recogniser):
    recogniser.hears = "təmɛ̃matɔ̃"
    record(page, 0.5)
    expect(page.locator("#marks li")).to_have_count(2)
    recogniser.hears = "təmɛ̃matɛ̃"
    record(page, 0.5)
    expect(page.locator("#marks")).to_be_hidden()  # the tip already says it


def test_a_lesson_hears_an_extra_sound(page, recogniser):
    open_lesson(page, "j-ch", "say")
    page.get_by_role("button", name="un gros chat").click()
    recogniser.hears = "œ̃ɡʁotʃa"
    record(page, 0.5)
    expect(page.locator("#lesson-result")).to_contain_text("I heard “t” before the “ch” of “chat”")


def test_the_keyboard_can_stop_a_recording(page):
    expect(page.locator("#record")).to_be_enabled()  # a button that is still disabled takes no focus
    page.focus("#record")
    page.keyboard.press("Space")
    expect(page.locator("#record")).to_have_text("Stop")
    expect(page.locator("#record")).to_be_focused()
    time.sleep(0.5)
    page.keyboard.press("Space")
    expect(page.locator("#score")).to_have_text("100% · Well done, I found no mistake")
    expect(page.locator("#spoken")).to_have_text("100% · Well done, I found no mistake")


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
    page.click("#next")
    expect(page.locator("#message")).to_be_empty()

    monkeypatch.setattr(server.coach, "state", "error")
    monkeypatch.setattr(server.coach, "message", "The speech models could not be loaded.")
    page.reload()
    expect(page.locator("#message")).to_contain_text("could not be loaded")
    page.click("header >> text=Lessons")
    expect(page.locator("#message")).to_contain_text("could not be loaded")


def test_real_people_say_the_words(page):
    open_lesson(page, "an", "hear")
    word = page.get_by_role("button", name="sang blood", exact=True)
    heard = set()
    for _ in range(4):
        with page.expect_response(lambda response: "/voices/" in response.url) as answer:
            word.click()
        assert answer.value.ok
        heard.add(answer.value.url.rsplit("/", 1)[1])
        expect(page.locator("#next")).to_be_enabled()  # a press while a sound starts does nothing
        expect(page.locator("#message")).to_be_empty()  # the browser can play it
    assert heard == {f"sang-{number}.mp3" for number in range(1, 5)}

    open_lesson(page, "accents", "hear")  # two words with the same letters
    for name, file in (("préfère prefers", "prefere-"), ("préféré favourite", "preferee-")):
        with page.expect_response(lambda response: "/voices/" in response.url) as answer:
            page.get_by_role("button", name=name, exact=True).click()
        assert answer.value.ok and f"/{file}" in answer.value.url
        expect(page.locator("#next")).to_be_enabled()

    open_lesson(page, "in", "hear")  # a word with fewer recordings than the others
    word = page.get_by_role("button", name="vent wind", exact=True)
    heard = []
    for _ in range(4):
        with page.expect_response(lambda response: "/voices/" in response.url) as answer:
            word.click()
        assert answer.value.status in (200, 304)  # Firefox asks again for a file it has: "not modified"
        heard.append(answer.value.url.rsplit("/", 1)[1])
        expect(page.locator("#next")).to_be_enabled()  # a press while a sound starts does nothing
        expect(page.locator("#message")).to_be_empty()
    assert sorted(heard) == ["vent-1.mp3", "vent-1.mp3", "vent-2.mp3", "vent-2.mp3"]

    open_lesson(page, "an", "guess")
    for _ in range(3):  # the computer voice comes first
        page.get_by_role("button", name="Play", exact=True).click()
        page.locator("#step .pair button").first.click()
        page.get_by_role("button", name="Another one").click()
    expect(page.locator("#step")).to_contain_text("a real person")
    with page.expect_response(lambda response: "/voices/" in response.url):
        page.get_by_role("button", name="Play", exact=True).click()
    page.locator("#step .pair button").first.click()
    expect(page.locator("#step [role=status]").first).to_contain_text("it was")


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
    expect(page.locator("#score")).to_have_text("No score this time")
    expect(page.locator("#tips")).to_contain_text("Say it once")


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
    for step in ("Hear", "Guess", "Say"):
        page.locator("#next").dblclick()
        expect(page.locator("#steps [aria-current]")).to_have_text(step)
        page.wait_for_timeout(700)
        assert page.inner_text("#record") == "Record"
        page.mouse.click(2, 2)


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
    expect(page.locator("#score")).to_have_text("100% · Well done, I found no mistake")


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
    expect(page.locator("#lesson-result")).to_contain_text("too different from the phrase")


def test_a_phrase_said_many_times_is_not_called_another_one(page, recogniser):
    page.fill("#text", "Bonjour madame")
    recogniser.hears = "bɔ̃ʒuʁmadam" * 6
    record(page)
    expect(page.locator("#tips")).to_have_text("I heard more than the phrase. Say it once.")
    open_lesson(page, "u-ou", "say")
    recogniser.hears = "laʁy" * 6
    record(page, 0.5)
    expect(page.locator("#lesson-result")).to_contain_text("I heard more than the phrase. Say it once.")


def test_no_praise_for_a_phrase_with_an_unchecked_word(page, recogniser):
    page.fill("#text", "Bon week-end")
    recogniser.hears = "bɔ̃vwajaʒ"
    record(page)
    expect(page.locator("#score")).not_to_contain_text("Well done")
    expect(page.locator("#tips")).to_contain_text("I did not check “week-end”")


@pytest.mark.parametrize(
    "text, problem",
    [("Bonjour 你好", "Please type French letters."), ("Oh" + " !" * 26, "Please use fewer punctuation marks.")],
)
def test_a_text_that_cannot_be_checked_is_refused_before_recording(page, text, problem):
    page.fill("#text", text)
    page.click("#record")
    expect(page.locator("#message")).to_have_text(problem)
    expect(page.locator("#record")).to_have_text("Record")


def test_the_first_page_explains_the_app_to_new_visitors(page):
    page.click("header >> text=Lessons")
    expect(page.locator("#lead")).to_contain_text("tells you which sound to work on")
    expect(page.locator("#about ol li")).to_have_count(3)
    expect(page.locator("#about")).to_contain_text("never saved or sent anywhere")
    expect(page.locator("#see svg")).to_have_count(2)
    page.click("#continue")
    expect(page.locator("#lesson")).to_be_visible()
    page.click("header >> text=Lessons")
    expect(page.locator("#lead")).to_be_visible()
    expect(page.locator("#about ol")).to_be_hidden()  # folded away, but still there
    page.click("#about summary")
    expect(page.locator("#about ol")).to_be_visible()


def test_a_changed_phrase_does_not_take_a_star_away(page):
    page.evaluate(
        "save(({ lessons: saved }) => { saved.clusters = { guess: true, said: [...byId('clusters').say.slice(1), 'une station de ski'] }; })"
    )
    page.click("header >> text=Lessons")
    assert page.evaluate("starsOf(byId('clusters'))") == [True, True, True]


def test_every_drawing_of_a_mouth_has_its_own_parts(page):
    """Two drawings with the same id share their clip paths, and the lips are gone when the first one is hidden."""
    for lesson in ("u-ou", "un-une", "oi", "ui"):
        open_lesson(page, lesson, "learn")
        ids = page.evaluate("[...document.querySelectorAll('clipPath')].map(({ id }) => id)")
        assert len(ids) == len(set(ids)) > 4


def test_a_letter_said_aloud_is_corrected_first(page, recogniser):
    recogniser.hears = "sətʁopətit"
    open_lesson(page, "silent-letters", "say")
    record(page, 0.5)
    expect(page.locator("#score")).to_have_text("Nearly there, but no star yet")
    expect(page.locator("#lesson-result")).to_contain_text("I heard “t” at the end of “petit”.")
    expect(page.locator("#tips li")).to_have_count(0)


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
    page.get_by_role("button", name="C'est ma fille").click()
    recogniser.hears = "sɛmafi"  # the mistake of this lesson, so its own advice
    record(page)
    expect(page.locator("#lesson-result")).to_contain_text("Make a clear “y” here")
    recogniser.hears = "sɛmafij"
    record(page)
    expect(page.locator("#lesson-result")).to_contain_text("Well done")
    recogniser.hears = "sulufij"  # the sound is right, but hardly anything else
    record(page)
    expect(page.locator("#lesson-result")).not_to_contain_text("Well done")


def test_an_unsure_tip_says_so(page, recogniser):
    page.fill("#text", "le chat est là")
    recogniser.hears = "ləʃatɛla"
    record(page)
    expect(page.locator("#tips")).to_contain_text("The app is sometimes wrong")


def test_a_lesson_names_the_r_that_was_read_aloud(page, recogniser):
    open_lesson(page, "e-acute", "say")
    page.get_by_role("button", name="le premier janvier").click()
    recogniser.hears = "ləpʁəmjeʒɑ̃vjɛʁ"
    record(page)
    expect(page.locator("#lesson-result")).to_contain_text("“r” at the end of “janvier”")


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


def test_a_silent_letter_that_is_said_wins_no_star(page, recogniser):
    open_lesson(page, "silent-letters", "say")
    recogniser.hears = "sɛtʁopətit"
    record(page, 0.5)
    expect(page.locator("#lesson-result")).to_contain_text("silent here")
    expect(page.locator("#star")).to_be_hidden()
    expect(page.locator("#stars")).to_have_attribute("aria-label", "0 of 3 stars")
    recogniser.hears = "sɛtʁopəti"
    record(page, 0.5)
    expect(page.locator("#star")).to_contain_text("A new star! You missed it before")


def test_continue_offers_a_lesson_with_stars_left(page):
    done = "Object.fromEntries(lessons.map((item) => [item.id, { guess: true, said: item.say }]))"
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
    expect(page.locator("#total")).to_contain_text("You have all")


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
    for word, source in (("vin", "/voices/vin-"), ("vent", "/voices/vent-")):
        with page.expect_response(lambda response, source=source: source in response.url) as answer:
            page.click(f"figcaption >> text={word}")
        assert answer.value.ok


def test_a_word_left_out_wins_no_star(page, recogniser):
    open_lesson(page, "joining-vowels", "say")
    page.click("text=J'ai eu mal")
    recogniser.hears = "ʒemal"
    record(page, 0.5)
    expect(page.locator("#star")).to_be_hidden()
    recogniser.hears = "ʒeymal"
    record(page, 0.5)
    expect(page.locator("#star")).to_contain_text("A new star!")


def test_stars_from_another_tab_are_not_new(page, recogniser):
    open_lesson(page, "relaxed-e", "say")
    page.evaluate(
        "localStorage.setItem('progress', JSON.stringify({ lessons: { 'relaxed-e': { said: ['le livre'] } } }))"
    )
    recogniser.hears = "le livʁ"
    record(page, 0.5)
    expect(page.locator("#lesson-result")).to_be_visible()
    expect(page.locator("#star")).to_be_hidden()
    expect(page.locator("#stars")).to_have_attribute("aria-label", "1 of 3 stars")


def test_continue_after_another_language_or_a_finished_step(page):
    def saved(progress):
        page.evaluate("(progress) => localStorage.setItem('progress', JSON.stringify(progress))", progress)
        page.goto(page.url.split("#")[0] + "#/")
        page.reload()

    saved({"last": {"id": "relaxed-e", "step": "Guess"}, "lessons": {"relaxed-e": {"guess": True}}})
    expect(page.locator("#continue")).to_have_attribute("href", "#/lesson/relaxed-e/say")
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
    page.click("text=Elle habite ici")
    recogniser.hears = "ɛlabite isi"
    record(page, 0.5)
    expect(page.locator("#result")).to_contain_text("The “e” is silent.")
    expect(page.locator("#result")).not_to_contain_text("type the accent")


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
    expect(page.locator("#star")).to_contain_text("A new star!")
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
    recogniser.hears = "sɛ tʁɔp pəti"
    record(page, 0.5)
    score, buttons = page.locator("#score").bounding_box(), page.locator("#actions").bounding_box()
    assert 0 <= buttons["y"] and buttons["y"] + buttons["height"] <= size[1] + 1
    assert buttons["height"] < 80  # one row
    assert score["y"] >= buttons["y"] + buttons["height"] or score["y"] + score["height"] <= buttons["y"]


def test_the_phrases_of_a_lesson_fit_above_record_on_a_small_phone(page):
    page.set_viewport_size({"width": 360, "height": 640})
    for lesson in ("u-ou", "days-months", "c-g"):
        open_lesson(page, lesson, "say")
        last, buttons = page.locator(".phrases button").last.bounding_box(), page.locator("#actions").bounding_box()
        assert last["y"] + last["height"] <= buttons["y"]


def test_praise_after_a_miss_is_for_the_same_phrase(page, recogniser):
    again = "You missed it before, and this time you got it."
    open_lesson(page, "e-acute", "say")
    page.click("text=la clé")
    recogniser.hears = "la kli"
    record(page, 0.5)
    recogniser.hears = "la klɛ"  # close is good enough, but not worth this praise
    record(page, 0.5)
    expect(page.locator("#lesson-result")).to_contain_text("Nearly there")
    expect(page.locator("#star")).not_to_contain_text(again)
    recogniser.hears = "la kli"
    record(page, 0.5)
    recogniser.hears = "la kle"
    record(page, 0.5)
    expect(page.locator("#star")).to_contain_text(again)
    recogniser.hears = "la kli"
    record(page, 0.5)
    page.click("text=la télé")
    recogniser.hears = "la tele"
    record(page, 0.5)
    expect(page.locator("#lesson-result")).to_be_visible()
    expect(page.locator("#star")).not_to_contain_text(again)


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
    assert offered("Say", said=everything) == "#/lesson/relaxed-e/remember"
    assert offered("Say", said=everything[:1], guess=True) == "#/lesson/relaxed-e/say"
    assert "relaxed-e" not in offered("Learn", said=everything, guess=True)
    others = {name: {"guess": True, "said": said} for name, said in phrases.items()}
    others["ui"] = {"said": phrases["ui"]}  # only one star is left
    page.evaluate(
        "(lessons) => localStorage.setItem('progress', JSON.stringify({ last: { id: 'r', step: 'Remember' }, lessons }))",
        others,
    )
    page.reload()
    expect(page.locator("#continue")).to_have_attribute("href", "#/lesson/ui/guess")


def test_the_last_page_of_a_lesson(page):
    open_lesson(page, "silent-letters", "remember")
    left = page.locator("#step .muted", has_text="You can still win stars in")
    expect(left.locator("a")).to_have_text(["Guess", "Say"])
    more = page.locator("#step details li").first
    expect(more).to_be_hidden()
    page.click("text=More rules")
    expect(more).to_be_visible()


def test_only_the_first_star_shows_the_lit_sign(page, recogniser):
    open_lesson(page, "relaxed-e", "say")
    recogniser.hears = "lə livʁ"
    record(page, 0.5)
    expect(page.locator("#star .plate")).to_be_visible()
    page.evaluate("localStorage.setItem('progress', JSON.stringify({ lessons: { 'relaxed-e': { guess: true } } }))")
    page.reload()
    page.evaluate(MICROPHONE, 0.3)
    record(page, 0.5)
    expect(page.locator("#star")).to_contain_text("A new star!")
    expect(page.locator("#star .plate")).to_have_count(0)


def test_the_everyday_phrases(page, recogniser):
    page.click("header >> text=Lessons")
    page.click("#home >> text=Everyday phrases")
    expect(page.locator("#phrases-total")).to_have_text("You have said 0 of 100 phrases well.")
    expect(page.locator("#situations a")).to_have_count(10)
    page.click("text=Shopping")
    expect(page.locator("#lesson h1")).to_have_text("Shopping")
    expect(page.locator("#steps")).to_be_hidden()
    expect(page.locator("header [aria-current]")).to_have_text("Phrases")
    page.click("text=C'est trop cher")
    with page.expect_response(lambda response: "/api/speak" in response.url) as answer:
        page.click("#listen")
    assert parse_qs(urlsplit(answer.value.url).query)["text"] == ["C'est trop cher"]
    expect(page.locator("#record")).to_be_enabled()
    recogniser.hears = "sɛ tʁo sɛʁ"  # "ch" said as "s"
    record(page, 0.5)
    expect(page.locator("#tips")).to_contain_text("It should be “ch”")
    expect(page.locator("#practise a")).to_have_text("“j” and “ch”, as in Jean and chant")
    expect(page.locator("#stars")).to_have_text("1 of 10 said well")  # one wrong sound is good enough to go on
    expect(page.locator("#score")).to_have_text("Good, that counts")
    expect(page.locator("#lesson-result")).to_have_text(
        "“C'est trop cher” ✓ Clear enough to count (1 of 10 said well). To make it better:"
    )
    page.click("text=Next phrase: Je peux l'essayer ?")
    recogniser.hears = "madam"
    record(page, 0.5)
    expect(page.locator("#lesson-result")).to_contain_text("“Je peux l'essayer ?” has no ✓ yet.")
    expect(page.locator("#next")).to_have_text("Next phrase: Vous l'avez en bleu ?")
    page.click("text=C'est trop cher")
    recogniser.hears = "sɛ tʁo ʃo"  # chaud
    record(page, 0.5)
    expect(page.locator("#lesson-result")).to_have_text("“C'est trop cher”: Listen, then record it again.")
    page.click("text=Je peux l'essayer ?")
    page.click("header >> text=Lessons")
    page.go_back()
    expect(page.locator("[aria-pressed=true]")).to_contain_text("Je peux l'essayer ?")
    recogniser.hears = "ʒə pø lesɛje"
    record(page, 0.5)
    expect(page.locator("#stars")).to_have_text("2 of 10 said well")
    expect(page.locator("#lesson-result")).to_have_text("“Je peux l'essayer ?” ✓ (2 of 10 said well)")
    page.click("header >> text=Phrases")
    expect(page.locator("#situations a").nth(4)).to_have_text("Shopping 2 of 10 said well")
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
    expect(page.locator("#star")).to_have_text("You have said all 10 phrases well!")
    page.click("text=All situations")
    expect(page.locator("#situations a").last).to_contain_text("✓ 10 of 10")
    expect(page.locator("#phrases-total")).to_have_text("You have said 10 of 100 phrases well.")


def test_every_situation_opens_on_a_small_screen(page):
    page.set_viewport_size({"width": 320, "height": 568})
    page.click("header >> text=Phrases")
    expect(page.locator("#situations a")).to_have_count(10)
    for path in page.locator("#situations a").evaluate_all("(all) => all.map((node) => node.hash)"):
        page.evaluate("(path) => { location.hash = path; }", path)
        expect(page.locator(".phrases button")).to_have_count(10)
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
def test_no_star_without_the_sound_that_the_lesson_is_about(page, recogniser, name, phrase, heard, advice):
    recogniser.hears = heard
    open_lesson(page, name, "say")
    page.get_by_role("button", name=phrase).click()
    record(page, 0.5)
    expect(page.locator("#lesson-result")).to_contain_text(advice)
    expect(page.locator("#star")).to_be_hidden()
    expect(page.locator("#tips li")).to_have_count(0)  # one advice, not two


def test_the_days_and_months_can_be_heard(page):
    open_lesson(page, "days-months", "learn")
    expect(page.locator(".alphabet button")).to_have_count(19)
    with page.expect_request("**/api/speak?*") as request:
        page.locator(".alphabet button", has_text="en août").click()
    assert request.value.url.endswith("&speed=slow")


def test_fast_french_is_played_fast(page):
    open_lesson(page, "fast-french", "hear")
    with page.expect_request("**/api/speak?*") as request:
        page.locator(".pair button").last.click()
    assert request.value.url.endswith("&speed=fast")

    open_lesson(page, "fast-french", "guess")
    page.get_by_role("button", name="Play", exact=True).click()
    page.locator("#step .pair button").first.click()
    with page.expect_request("**/api/speak?*") as request:  # to compare them after the answer
        page.locator("#step .pair button").last.click()
    assert request.value.url.endswith("&speed=fast")


def test_no_pair_comes_twice_in_the_game(page):
    page.click("header >> text=Lessons")
    page.click("#play-game")
    pairs = page.evaluate(
        "lessons.filter(hasGuess).flatMap(({ real }) => real || []).map((pair) => [...pair].sort().join())"
    )
    assert len(set(pairs)) < len(pairs)  # some are in two lessons
    page.evaluate(
        "() => { quiz = (box, rounds) => { window.asked = rounds.map(({ pair }) => [...pair].sort().join()); }; }"
    )
    for _ in range(40):
        asked = page.evaluate("() => { openGame(); return window.asked; }")
        assert len(asked) == len(set(asked)) == 10


def test_the_app_doubts_only_once(page, recogniser):
    recogniser.hears = "ɛl abite isi"
    open_lesson(page, "linking", "say")
    page.get_by_role("button", name="Elle habite ici").click()
    record(page, 0.5)
    expect(page.locator("#tips")).to_contain_text("The app is sometimes wrong about this sound.")
    expect(page.locator("#caution")).not_to_contain_text("can also be wrong")


def test_the_app_does_not_expect_a_rising_voice_in_every_question(page, recogniser, monkeypatch):
    melody_is(monkeypatch, DOWN, UP)
    recogniser.hears = "uɛlaɡaʁ"
    open_lesson(page, "melody", "say")
    page.get_by_role("button", name="Où est la gare ?").click()
    record(page, 0.5)
    expect(page.locator("#lesson-result")).to_contain_text("I do not judge")


def test_a_failed_phrase_leads_to_the_ones_after_it(page, recogniser):
    recogniser.hears = "bɔ̃"
    open_lesson(page, "melody", "say")
    record(page, 0.5)
    expect(page.locator("#next")).to_have_text("Next phrase: Vous aimez le café ?")
    page.locator(".phrases button").last.click()
    record(page, 0.5)
    expect(page.locator("#next")).to_have_text("Next: Remember")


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
    # The stars are the same as without a line.
    fell = learner is DOWN
    expect(page.locator("#score")).to_have_text("The sounds are right" if fell else "Well done, I found no mistake")
    expect(page.locator("#lesson-result")).to_contain_text("your voice went down" if fell else "I do not judge")
    expect(page.locator("#star")).to_contain_text("A new star for the sounds!" if fell else "A new star!")
    expect(page.locator("#stars")).to_have_attribute("aria-label", "1 of 3 stars")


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
    with page.expect_request("**/api/check*") as request:
        record(page, 0.5)
    assert "lines" not in request.value.url
    expect(page.locator("#lesson-result")).to_contain_text("Now the rhythm")
    expect(page.locator("#melody")).to_be_hidden()
