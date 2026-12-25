"""The web page in a real browser, with a made-up microphone and no speech models.

BROWSER picks the browser: chromium (default), firefox or webkit, the engine of Safari.
"""

import datetime
import os
import threading
import time
from urllib.parse import parse_qs, urlsplit

import numpy as np
import pytest
import uvicorn
from playwright.sync_api import expect, sync_playwright
from test_app import tone

import app as server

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

    def transcribe(self, audio):
        self.recordings.append(audio)
        return self.hears


class FakeVoice:
    def speak(self, text, slow):
        return tone(1 if slow else 0.5)


@pytest.fixture(scope="module")
def address():
    """The real server, on any free port."""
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
    page.goto(address)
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
    page.click("#mode-tutorial")
    expect(page.get_by_role("group", name="The relaxed “e”, as in le, Learn")).to_be_visible()


def test_listen(page):
    for button, slow in [("#listen", "false"), ("#listen-slowly", "true")]:
        with page.expect_response(lambda response: "/api/speak" in response.url) as answer:
            page.click(button)
        assert answer.value.ok and answer.value.url.endswith(f"&slow={slow}")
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


def test_a_lesson(page, recogniser):
    page.click("#mode-tutorial")
    expect(page.locator("#lessons")).to_contain_text("as in le")
    expect(page.locator("#step svg")).to_have_count(2)
    expect(page.locator("#actions")).to_be_hidden()

    page.click("#next")
    with page.expect_response(lambda response: "/api/speak" in response.url) as answer:
        page.get_by_role("button", name="les livres").click()
    assert answer.value.ok and answer.value.url.endswith("&slow=true")

    # Guess every pair: the page says which one was really played.
    page.click("#next")
    for left in (2, 1, 0):
        with page.expect_response(lambda response: "/api/speak" in response.url) as answer:
            page.get_by_role("button", name="Play").click()
        played = parse_qs(urlsplit(answer.value.url).query)["text"][0]
        guess = page.locator("#step .pair button").first
        expect(guess).to_be_enabled()
        right = guess.inner_text() == played
        guess.click()
        expect(page.locator("#step [role=status]")).to_contain_text(
            f"{'Yes' if right else 'Not quite'}, it was “{played}”"
        )
        another = page.get_by_role("button", name="Another one")
        expect(another).to_have_count(1 if left else 0)
        if left:
            another.click()

    # Only the sound of the lesson counts.
    page.click("#next")
    recogniser.hears = "le livʁ"
    record(page, 0.5)
    expect(page.locator("#lesson-result")).to_contain_text(
        "In “le” I heard “é” as in “été”. It should be “e”. Keep the tongue"
    )
    recogniser.hears = "livʁ"
    record(page, 0.5)
    expect(page.locator("#lesson-result")).to_contain_text("I did not hear the sound of this lesson")
    recogniser.hears = "lə lifʁ"
    record(page, 0.5)
    expect(page.locator("#lesson-result")).to_contain_text("Well done")
    expect(page.locator("#words .wrong, #words .close")).to_have_count(0)
    expect(page.locator("#score")).to_be_hidden()

    page.click("#next")
    expect(page.locator("#step")).to_contain_text("je, me, te, se, le")
    expect(page.locator("#next")).to_contain_text("Next lesson")

    # Free practice is as it was.
    page.click("#mode-free")
    expect(page.locator("#next")).to_be_hidden()
    expect(page.locator("#text")).to_have_value(PHRASE)
    recogniser.hears = PERFECT
    record(page, 0.5)
    expect(page.locator("#score")).to_have_text("100% · Well done, I found no mistake")
    expect(page.locator("#lesson-result")).to_be_hidden()


def test_every_lesson_opens(page):
    page.click("#mode-tutorial")
    expect(page.locator("#step")).not_to_be_empty()  # the lessons are loaded
    titles = page.locator("#lessons option").all_inner_texts()
    assert len(titles) == len(set(titles)) >= 30
    for title in titles:
        assert page.locator("#lessons option:checked").inner_text() == title
        while "Next:" in page.inner_text("#next"):
            assert page.inner_text("#step").strip()
            page.click("#next")
        assert page.inner_text("#step").strip()
        if title != titles[-1]:
            page.click("#next")
    expect(page.locator("#next")).to_be_hidden()

    # The page opens where the learner stopped, even after a break.
    page.reload()
    page.click("#mode-tutorial")
    expect(page.locator("#lessons option:checked")).to_have_text(titles[-1])


def test_the_first_language_chooses_where_to_start(page):
    page.click("#mode-tutorial")
    expect(page.locator("#step")).not_to_be_empty()
    everything = sorted(page.locator("#lessons option").all_inner_texts())
    opened = page.locator("#lessons option:checked")
    page.select_option("#lessons", label="Liaison, as in les amis")
    page.select_option("#tongue", "Arabic")
    start = page.locator("#lessons optgroup").first
    expect(start).to_have_attribute("label", "Start here if you speak Arabic")
    expect(start).to_contain_text("“p” and “b”")
    expect(opened).to_have_text("The relaxed “e”, as in le")
    assert sorted(page.locator("#lessons option").all_inner_texts()) == everything

    # The next lesson is the next one in the list, also after a reload.
    page.select_option("#lessons", label="“è”, as in mère")
    page.click("#steps button >> text=Remember")
    expect(page.locator("#next")).to_have_text("Next lesson: “u” and “ou”, as in tu and tout")
    page.reload()
    page.click("#mode-tutorial")
    expect(page.locator("#tongue")).to_have_value("Arabic")
    expect(opened).to_have_text("“è”, as in mère")

    page.click("#steps button >> text=Remember")
    page.select_option("#tongue", "")
    expect(page.locator("#lessons optgroup").first).to_have_attribute("label", "Vowels")
    expect(opened).to_have_text("“è”, as in mère")
    expect(page.locator("#next")).to_have_text("Next lesson: “u” and “ou”, as in tu and tout")


def test_the_lesson_cannot_change_during_a_recording(page):
    page.click("#mode-tutorial")
    page.click("#steps button >> text=Say")
    page.click("#record")
    expect(page.locator("#record")).to_have_text("Stop")
    for control in ("#tongue", "#lessons", "#mode-free", "#next"):
        expect(page.locator(control)).to_be_disabled()
    page.wait_for_timeout(500)
    page.click("#record")
    expect(page.locator("#tongue")).to_be_enabled()


def test_a_lesson_that_checks_the_whole_phrase(page, recogniser):
    page.click("#mode-tutorial")
    page.select_option("#lessons", label="Joining two vowels, as in tu as")
    expect(page.locator("#steps button")).to_have_text(["Learn", "Say", "Remember"])
    page.click("#next")
    recogniser.hears = "tuafʁwa"
    record(page, 0.5)
    expect(page.locator("#words .wrong")).to_have_text(["y"])
    expect(page.locator("#score")).to_be_visible()
    expect(page.locator("#lesson-result")).to_be_hidden()


def test_a_lesson_hears_an_extra_sound(page, recogniser):
    page.click("#mode-tutorial")
    page.select_option("#lessons", label="“j” and “ch”, as in Jean and chant")
    page.get_by_role("button", name="Say", exact=True).click()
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
    page.click("#mode-tutorial")
    page.get_by_role("button", name="Guess", exact=True).click()
    guess = page.locator("#step .pair button").first
    expect(guess).to_be_disabled()
    page.get_by_role("button", name="Play").click()
    expect(guess).to_be_enabled()


def test_messages_go_away_but_a_model_error_stays(page, monkeypatch):
    page.click("#mode-tutorial")
    page.get_by_role("button", name="Say", exact=True).click()
    page.route("**/api/speak*", lambda route: route.fulfill(status=500, json={"detail": "No voice"}))
    page.click("#listen")
    expect(page.locator("#message")).to_have_text("No voice")
    page.click("#next")
    expect(page.locator("#message")).to_be_empty()

    monkeypatch.setattr(server.coach, "state", "error")
    monkeypatch.setattr(server.coach, "message", "The speech models could not be loaded.")
    page.reload()
    expect(page.locator("#message")).to_contain_text("could not be loaded")
    page.click("#mode-tutorial")
    expect(page.locator("#step")).not_to_be_empty()
    expect(page.locator("#message")).to_contain_text("could not be loaded")


def test_real_people_say_the_words(page):
    page.click("#mode-tutorial")
    page.select_option("#lessons", label="“an”, as in blanc")
    page.get_by_role("button", name="Hear", exact=True).click()
    word = page.get_by_role("button", name="sang", exact=True)
    heard = set()
    for _ in range(2):
        with page.expect_response(lambda response: "/voices/" in response.url) as answer:
            word.click()
        assert answer.value.ok
        heard.add(answer.value.url.rsplit("/", 1)[1])
        expect(word).to_be_enabled()
        expect(page.locator("#message")).to_be_empty()  # the browser can play it
    assert heard == {"sang-1.mp3", "sang-2.mp3"}

    page.get_by_role("button", name="Guess", exact=True).click()
    for _ in range(3):  # the computer voice comes first
        page.get_by_role("button", name="Play").click()
        page.locator("#step .pair button").first.click()
        page.get_by_role("button", name="Another one").click()
    expect(page.locator("#step")).to_contain_text("A real person this time")
    with page.expect_response(lambda response: "/voices/" in response.url):
        page.get_by_role("button", name="Play").click()
    page.locator("#step .pair button").first.click()
    expect(page.locator("#step [role=status]")).to_contain_text("it was")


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
    expect(page.locator("#message")).to_contain_text("Allow it if your browser asks")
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
    page.click("#mode-tutorial")
    expect(page.locator("#steps button").first).to_be_visible()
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
    expect(page.locator("#message")).to_contain_text("Allow it if your browser asks")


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
    page.click("#mode-tutorial")
    page.select_option("#lessons", label="“i”, as in vie")
    page.get_by_role("button", name="Say", exact=True).click()
    recogniser.hears = "bɔ̃ʒuʁmadam"
    record(page)
    expect(page.locator("#lesson-result")).to_contain_text("too different from the phrase")


def test_a_slow_second_press_on_stop_keeps_the_result(page):
    record(page)
    expect(page.locator("#result")).to_be_visible()
    page.click("#record")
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
    page.click("#mode-tutorial")
    page.select_option("#lessons", label="“ill”, as in fille")
    page.get_by_role("button", name="Say", exact=True).click()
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
    page.click("#mode-tutorial")
    page.select_option("#lessons", label="“é”, as in café")
    page.get_by_role("button", name="Say", exact=True).click()
    page.get_by_role("button", name="le premier janvier").click()
    recogniser.hears = "ləpʁəmjeʒɑ̃vjɛʁ"
    record(page)
    expect(page.locator("#lesson-result")).to_contain_text("“r” at the end of “janvier”")
