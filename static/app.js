const $ = (id) => document.getElementById(id);
const SAMPLE_RATE = 16000;
const MAX_SECONDS = 29; // the server accepts 30
const PATIENCE = 60000; // milliseconds to wait for an answer
const MAX_MARKS = 25; // as on the server
const ON_PHONE = navigator.userAgent.includes("; wv)"); // inside the Android app, not in a browser
const away = () => ON_PHONE && document.hidden; // another app is in front

let ready = false;
let status = ["", false]; // what the server says about the models: message, is it an error
let busy = false;
let place = 0; // goes up when another page opens, so that work for the old one can stop
let recorder = null;
let answeredAt = -Infinity; // when the last result appeared
let notChecked = false; // the app was restarted during a recording
let microphone = "";
let playbackUrl = null;
let lessons = [];
let lesson = null; // the open one, or null in free practice
let lessonPhrase = "";
let spoken = []; // the words of the last result
const MAX_SHOWN = 3; // mistakes at a time
const voice = new Audio();

function show(message, isError = false) {
  $("message").classList.toggle("error", isError);
  if ($("message").textContent === message) return; // a screen reader would say it again
  $("message").textContent = message;
  if (isError || recorder) $("message").scrollIntoView({ block: "nearest" });
}

function hideResult() {
  $("result").hidden = true;
  $("spoken").textContent = "";
}

// Forget everything that belongs to the page that is being closed, also a recording.
function leave() {
  place += 1;
  busy = false;
  if (recorder) {
    recorder.onstop = null;
    recorder.stop();
    recorder.stream.getTracks().forEach((track) => track.stop());
    recorder = null;
    $("message").removeAttribute("aria-live");
  }
  quiet();
  hideResult();
  show(...status);
}

function refresh() {
  const recording = recorder !== null;
  // The pressed button keeps the focus, or a screen reader says its name again over the voice.
  const held = busy && !recording ? document.activeElement : null;
  $("record").disabled = !ready || busy;
  $("record").textContent = recording ? "Stop" : "Record";
  $("record").classList.toggle("recording", recording);
  $("text").disabled = busy || recording;
  for (const button of document.querySelectorAll("#next, #letters button, .choices button, .phrases button")) button.disabled = busy || recording;
  for (const button of document.querySelectorAll(".clip")) button.disabled = (busy && button !== held) || recording;
  for (const button of document.querySelectorAll(".sound, #listen, #listen-slowly")) button.disabled = !ready || (busy && button !== held) || recording;
}

// Run one task at a time and show anything that goes wrong. The answer is whether it worked,
// and nothing happens any more when the page was closed in the meantime.
let focused = document.body; // disabling a button takes the focus away from it
function giveFocusBack() {
  if (document.activeElement === document.body && focused.isConnected) focused.focus({ preventScroll: true });
}

async function run(message, task) {
  if (busy) return false;
  if (document.activeElement !== document.body) focused = document.activeElement;
  const here = place;
  busy = true;
  show(message);
  refresh();
  try {
    await task();
    if (here === place) show(...status);
    return here === place;
  } catch (error) {
    await new Promise((done) => setTimeout(done, 100)); // so a screen reader says the same error again
    if (here === place) show(error.message, true);
    return false;
  } finally {
    if (here === place) busy = false;
    refresh();
    if (here === place) giveFocusBack();
  }
}

async function api(path, read, options) {
  let response;
  try {
    response = await fetch(path, { ...options, signal: AbortSignal.timeout(PATIENCE) });
  } catch (error) {
    if (error.name === "TimeoutError") throw new Error("This is taking too long. Your device may be busy. Please try again.");
    throw new Error(ON_PHONE ? "The app is not responding. Close it and open it again."
      : "The app is not responding. Check that the window where you started it is still open, or start the app again.");
  }
  if (response.ok) {
    try {
      return await response[read]();
    } catch {
      throw new Error("The answer did not arrive completely. Please try again.");
    }
  }
  if (response.status === 503 && ready) { // the app was restarted
    ready = false;
    notChecked = path.startsWith("/api/check");
    setTimeout(waitUntilReady, 1500);
  }
  if (path.startsWith("voices/")) throw new Error("This voice could not be loaded. Please try another word.");
  const body = await response.json().catch(() => ({}));
  const error = new Error(typeof body.detail === "string" ? body.detail : "Something went wrong. Please try again.");
  error.unclear = response.status === 422; // the recording cannot be used
  throw error;
}

const phrase = () => (lesson ? lessonPhrase : $("text").value);
const query = (text) => "?text=" + encodeURIComponent(text);

// Holding Enter is one press.
document.addEventListener("keydown", (event) => {
  if (event.repeat && event.key === "Enter" && event.target.closest("button")) event.preventDefault();
});

// The second click of a double click must not press something that moved under it.
let firstClicked = null;
document.addEventListener("click", (event) => {
  if (event.detail < 2) firstClicked = event.target;
  else if (event.target !== firstClicked) {
    event.preventDefault();
    event.stopPropagation();
  }
}, true);

function quiet() {
  voice.pause();
  $("playback").pause();
}

// --- Listening ---------------------------------------------------------------

const say = (text, speed) => play("/api/speak" + query(text) + "&speed=" + speed);
const play = (path) => run("", async () => {
  quiet();
  const here = place;
  const hint = setTimeout(() => { if (here === place) show("Preparing the voice…"); }, 1000); // a screen reader would talk over it
  const blob = await api(path, "blob").finally(() => clearTimeout(hint));
  if (here !== place || away()) return;
  URL.revokeObjectURL(voice.src);
  voice.src = URL.createObjectURL(blob);
  await voice.play().catch(() => { throw new Error("The voice did not play. Please try again."); });
});
$("listen").onclick = () => say(phrase(), "normal");
$("text").onkeydown = (event) => {
  if (event.key !== "Enter" || event.repeat || event.isComposing) return;
  if (matchMedia("(pointer: coarse)").matches) { // the keyboard on the screen would stay in front of the buttons
    $("text").blur();
    focused = document.body;
  }
  $("listen").click();
};
$("listen-slowly").onclick = () => say(phrase(), "slow");

// --- Recording ---------------------------------------------------------------

$("record").onclick = (event) => {
  if (event.detail > 1) return; // the second click of a double click would stop the recording at once
  if (!recorder && performance.now() - answeredAt < 800) return; // a second press on Stop
  if (recorder) stopRecording(recorder);
  else run("", startRecording).then((worked) => {
    if (!worked || !recorder) return;
    $("message").setAttribute("aria-live", "off"); // a screen reader would talk into the microphone
    show(`Recording with ${microphone}. Say “${phrase().trim()}”, then press Stop.`);
  });
};

// The microphone of a phone wakes up slowly, and a finger is fast. Both can cut the first or the last sound.
const WAKE_UP = ON_PHONE ? 400 : 0;
const LAST_SOUND = ON_PHONE ? 300 : 0;
const pause = (time) => new Promise((done) => setTimeout(done, time));

async function stopRecording(current) {
  if (LAST_SOUND) await pause(LAST_SOUND);
  if (current.state !== "inactive") current.stop(); // it may have ended by itself
}

const MICROPHONE_BUSY = "The microphone does not start. Close other programs that may use it, such as a video call, then press Record again.";
const LEFT = "The recording stopped because you left the app. Press Record again.";
const NO_ANSWER = "The microphone was not allowed in time. Press Record again, and allow it when you are asked.";

// A phone otherwise prepares the voice for a call, and that can remove the quiet sounds that are checked here.
const AS_IT_IS = { echoCancellation: false, noiseSuppression: false, autoGainControl: false };

async function askForMicrophone() {
  const question = navigator.mediaDevices.getUserMedia({ audio: ON_PHONE ? AS_IT_IS : true });
  // Only when the browser really asks: a screen reader would talk into an open microphone.
  const here = place;
  const hint = setTimeout(() => here === place && show("Waiting for the microphone. Allow it if you are asked."), 1000);
  let timer;
  const noAnswer = new Promise((_, reject) => {
    timer = setTimeout(() => {
      question.then((late) => late.getTracks().forEach((track) => track.stop()), () => {});
      reject(new Error(NO_ANSWER));
    }, PATIENCE);
  });
  return Promise.race([question, noAnswer]).finally(() => {
    clearTimeout(hint);
    clearTimeout(timer);
  });
}

async function startRecording() {
  if (!phrase().trim()) throw new Error("Type a French word or phrase first.");
  if (/\d|\b[IVX]{2,}e?\b/.test(phrase())) throw new Error("Please write numbers as words, for example “vingt”.");
  if (!/\p{L}/u.test(phrase())) throw new Error("Type a French word or phrase first.");
  if (/(?!\p{Script=Latin})\p{L}/u.test(phrase())) throw new Error("Please type French letters.");
  if (phrase().match(/[^\p{L}\p{M}\d\s_]/gu)?.length > MAX_MARKS) throw new Error("Please use fewer punctuation marks.");
  if (!navigator.mediaDevices) throw new Error(ON_PHONE ? "The microphone does not work here. Update the app “Android System WebView” in the Play Store, then try again."
    : "The microphone only works on the computer that runs the app, at http://localhost.");
  quiet();

  const here = place;
  let stream;
  try {
    stream = await askForMicrophone();
  } catch (error) {
    if (error.name === "NotFoundError") throw new Error("No microphone was found. Connect one, then press Record again.");
    if (["NotReadableError", "AbortError"].includes(error.name)) throw new Error(MICROPHONE_BUSY);
    if (error.message === NO_ANSWER) throw error;
    throw new Error(ON_PHONE ? "The microphone is blocked. Open the settings of your phone, then Apps, French Coach and Permissions, and allow the microphone. Then press Record again."
      : "The microphone is blocked. Allow it in your browser and system settings, then try again.");
  }
  if (here !== place || away()) {
    stream.getTracks().forEach((track) => track.stop());
    if (here !== place) return;
    throw new Error(LEFT);
  }
  quiet(); // the old recording may have been started while waiting
  microphone = stream.getAudioTracks()[0].label || "your microphone";
  hideResult();

  const chunks = [];
  let current;
  try {
    current = new MediaRecorder(stream, { audioBitsPerSecond: 128_000 }); // phones may use much less
    current.start();
  } catch {
    stream.getTracks().forEach((track) => track.stop());
    throw new Error(MICROPHONE_BUSY);
  }
  let cut = false;
  let lost = false;
  stream.getAudioTracks()[0].onended = () => { // unplugged, or no longer allowed
    lost = true;
    if (current.state !== "inactive") current.stop();
  };
  const timer = setTimeout(() => {
    if (recorder !== current) return;
    cut = true;
    current.stop();
  }, MAX_SECONDS * 1000);
  current.ondataavailable = (event) => chunks.push(event.data);
  current.onstop = () => {
    clearTimeout(timer);
    stream.getTracks().forEach((track) => track.stop());
    recorder = null;
    $("message").removeAttribute("aria-live");
    run("Checking your pronunciation…", async () => {
      try {
        await check(new Blob(chunks, { type: current.mimeType }));
      } catch (error) {
        if (lost && error.unclear) throw new Error("The microphone stopped by itself. Check that it is connected and allowed, then record again.");
        throw error.unclear ? new Error(`${error.message} (Microphone used: ${microphone})`) : error;
      }
    }).then((worked) => {
      if (worked && lost) show("The microphone stopped by itself, so the end may be missing. Check that it is connected, then record again.", true);
      else if (worked && cut) show(`The recording stopped by itself, so the end may be missing. It can be at most ${MAX_SECONDS} seconds long.`);
    });
  };
  recorder = current;
  if (WAKE_UP) await pause(WAKE_UP); // it records already, but only now the page says so
}

addEventListener("resize", () => { // the phone was turned
  if (recorder) $("record").scrollIntoView({ block: "nearest" });
});

if (ON_PHONE) document.addEventListener("visibilitychange", () => {
  if (!document.hidden) return;
  quiet();
  if (!recorder) return;
  leave();
  show(LEFT);
  refresh();
});

async function check(recording) {
  const here = place;
  const body = await toWav(recording);
  const result = await api("/api/check" + query(phrase()) + (lesson?.melody ? "&lines=true" : ""), "json", {
    method: "POST",
    headers: { "Content-Type": "audio/wav" },
    body,
  });
  if (here !== place) return;
  if (!result?.words) throw new Error("Something went wrong. Please try again.");
  render(result);
  answeredAt = performance.now();
  renderLesson(result);
  $("spoken").textContent = ["score", "fix", "tip", "practise", "melody-text", "caution"]
    .filter((id) => $(id).getClientRects().length).map((id) => $(id).textContent).join(". ");
  if (lesson) $("next").scrollIntoView({ block: "nearest" });
  const fits = $("result").offsetHeight < innerHeight - 170; // Record keeps 84 pixels above or below
  $("result").scrollIntoView({ block: innerHeight < 500 || !fits ? "start" : "nearest" });
  URL.revokeObjectURL(playbackUrl);
  playbackUrl = URL.createObjectURL(body);
  $("playback").src = playbackUrl;
}

// Each browser records in its own format. Convert here, so the server only
// ever sees 16 kHz mono WAV and nobody has to install ffmpeg.
async function toWav(blob) {
  const context = new OfflineAudioContext(1, 1, SAMPLE_RATE);
  let audio;
  try {
    audio = await context.decodeAudioData(await blob.arrayBuffer()); // also resamples
  } catch {
    throw new Error("That recording was empty. Please try again.");
  }
  const samples = new Float32Array(audio.length);
  for (let c = 0; c < audio.numberOfChannels; c++) {
    audio.getChannelData(c).forEach((value, i) => { samples[i] += value / audio.numberOfChannels; });
  }

  const view = new DataView(new ArrayBuffer(44 + samples.length * 2));
  const ascii = (at, word) => [...word].forEach((ch, i) => view.setUint8(at + i, ch.charCodeAt(0)));
  ascii(0, "RIFF");
  view.setUint32(4, 36 + samples.length * 2, true);
  ascii(8, "WAVEfmt ");
  view.setUint32(16, 16, true);              // header size
  view.setUint16(20, 1, true);               // PCM
  view.setUint16(22, 1, true);               // channels
  view.setUint32(24, SAMPLE_RATE, true);
  view.setUint32(28, SAMPLE_RATE * 2, true); // bytes per second
  view.setUint16(32, 2, true);               // bytes per sample
  view.setUint16(34, 16, true);              // bits per sample
  ascii(36, "data");
  view.setUint32(40, samples.length * 2, true);
  samples.forEach((value, i) => {
    view.setInt16(44 + i * 2, Math.max(-1, Math.min(1, value)) * 32767, true);
  });
  return new Blob([view], { type: "audio/wav" });
}

// --- Results -----------------------------------------------------------------

function element(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text) node.textContent = text;
  return node;
}

const CUT_NOTE = "Your recording starts in the middle of speech or noise. Press Record, wait a moment, then speak.";
const UNSURE_NOTE = " The app is sometimes wrong about this sound.";

const inLesson = (advice) => advice.replace(/^If the word is written.* If not, the/, "The"); // nothing can be typed there

function verdict({ score, words, extras, tips, unchecked }) {
  // One wrong sound can change the meaning (dessus, dessous), whatever the score.
  const mistakes = extras.length + words.flatMap((word) => word.phones).filter((p) => p.status === "wrong" || p.status === "missing").length;
  if (score >= 90 && !mistakes) return unchecked.length ? "No mistake in what I checked" : tips.length ? "Very good" : "Well done, I found no mistake";
  if (score >= 70 && (mistakes < 3 || score >= 85)) return "Good, nearly there";
  if (score >= 45) return "Partly right";
  return "Listen and try again";
}

// The first sentence of an advice, or two when the first is very short. "More" has all of it.
function shortened(advice) {
  const [first, second = ""] = advice.split(/(?<=[.!?]”?)\s+(?=[A-Z“])/);
  return first.length < 30 || /^(If|Do not|It is not)/.test(first) ? `${first} ${second}`.trim() : first;
}

const mistakesIn = ({ words, extras }) => [...words.flatMap((word) => word.phones).filter(({ status }) => status === "wrong" || status === "missing"), ...extras];

// The phrase with the wrong letters in red, then what was said and what is right, and one short tip.
function showResult(headline, marks, tip, explained = "") {
  const shown = marks.filter((mark, i) => mark.at && marks.findIndex(({ word, wrong, right }) => word === mark.word && wrong === mark.wrong && right === mark.right) === i).slice(0, MAX_SHOWN);
  $("score").textContent = headline;
  drawPhrase(shown);
  $("fix").hidden = !shown.length;
  const named = shown.filter((mark, i) => shown.findIndex(({ wrong, right }) => wrong === mark.wrong && right === mark.right) === i);
  $("fix").replaceChildren("You said ", ...named.flatMap(({ wrong, right, advice }, i) => {
    const said = element("span", "wrong", wrong || "nothing");
    const better = element("span", "good", right || (advice.includes("silent") ? "silent" : "nothing"));
    if (wrong) said.lang = "fr";
    if (right) better.lang = "fr";
    return [i ? ", " : "", said, " → ", better];
  }));
  $("tip").textContent = tip;
  $("tip").hidden = !tip;
  $("more").textContent = explained;
  $("more").hidden = !explained;
}

function drawPhrase(marks) {
  const text = phrase();
  const starts = [];
  let from = 0;
  for (const word of spoken) {
    const at = text.indexOf(word, from);
    starts.push(at);
    if (at >= 0) from = at + word.length;
  }
  const red = marks.filter(({ word }) => starts[word] >= 0).map(({ word, at }) => [starts[word] + at[0], starts[word] + at[1]]).sort(([a], [b]) => a - b);
  const parts = [];
  let end = 0;
  for (const [a, b] of red) {
    if (a < end) continue;
    parts.push(text.slice(end, a), element("span", "wrong", text.slice(a, b)));
    end = b;
  }
  $("said").replaceChildren(...parts, text.slice(end));
}

function render(result) {
  $("sounds").open = false;
  spoken = result.words.map(({ text }) => text);
  result.words.forEach((word, i) => word.phones.forEach((mark) => { mark.word = i; }));

  $("words").replaceChildren(...result.words.map((word) => {
    const box = element("div", "word");
    const phones = element("span", "phones");
    for (const { phone, status, what } of word.phones) {
      const checked = !lesson?.sounds || phone in lesson.sounds;
      const span = element("span", checked ? status : "", phone);
      phones.append(span);
      if (checked && what) {
        span.title = what;
        phones.append(element("span", "visually-hidden", ` (${what}) `));
      }
    }
    const text = element("span", "", word.text);
    text.lang = "fr";
    box.append(text, phones);
    return box;
  }));

  // The coloured sounds explain themselves only to a mouse or a screen reader, so list them too.
  const marks = lesson?.sounds ? [] : [...new Set(result.words.flatMap((word) => word.phones.map(({ what }) => what)).filter(Boolean))];
  $("marks").replaceChildren(...marks.map((what) => element("li", "", what)));
  $("marks").hidden = marks.length < 2; // the explanation above already has one

  $("heard").textContent = `/${result.heard}/`;
  $("extras").textContent = result.extras.length
    ? `, with extra sounds: ${result.extras.map(({ phone }) => `/${phone}/`).join(", ")}`
    : "";

  if (!lesson) {
    const headline = result.too_long ? "No score this time" : `${result.score}% · ${verdict(result)}`;
    const [tip] = result.tips;
    if (result.too_long) showResult(headline, [], `${tip.what} ${tip.advice}`);
    else if (result.score < 25) showResult(headline, [], "That was too different from the phrase.");
    else {
      const all = [...result.words.flatMap((word) => word.phones), ...result.extras];
      const main = tip && all.find(({ what }) => what === tip.what);
      showResult(headline, main ? [main, ...mistakesIn(result)] : [], tip ? shortened(tip.advice) : "", tip && `${tip.what} ${tip.advice}${tip.unsure ? UNSURE_NOTE : ""}`);
    }
  }
  const notes = [];
  if (result.starts_in_speech && result.tips.length) notes.push(CUT_NOTE);
  if (result.unchecked.length) notes.push(`I did not check ${result.unchecked.map((word) => `“${word}”`).join(", ")}, because I cannot judge its sounds.`);
  $("caution").textContent = notes.join(" ");
  $("caution").hidden = !notes.length;
  $("result").hidden = false;
}

// --- Start-up ----------------------------------------------------------------

// The result belongs to the phrase that was said, so it goes away with it.
function forgetResult() {
  quiet();
  if (ready) show("");
  hideResult();
}

$("playback").onplay = () => {
  if (busy || recorder) $("playback").pause();
  else voice.pause();
};
$("text").oninput = forgetResult;
$("text").onpaste = (event) => {
  const { value, selectionStart, selectionEnd, maxLength } = $("text");
  const length = value.length - (selectionEnd - selectionStart) + event.clipboardData.getData("text").length;
  if (length > maxLength) setTimeout(() => ready && show(`Only the first ${maxLength} characters fit here.`));
};
$("letters").append(...[..."éèêëàâçîïôœùû"].map((letter) => {
  const node = element("button", "", letter);
  node.type = "button";
  node.onclick = () => {
    const field = $("text");
    if (field.value.length < field.maxLength) field.setRangeText(letter, field.selectionStart, field.selectionEnd, "end");
    field.focus();
    forgetResult();
  };
  return node;
}));
for (const button of $("examples").children) {
  button.onclick = () => {
    $("text").value = button.textContent;
    forgetResult();
  };
}

async function waitUntilReady() {
  try {
    const { state, message } = await api("/api/status", "json");
    const waited = (status[0] !== "" || notChecked) && state === "ready";
    status = [message, state === "error"];
    show(...(waited ? [notChecked ? "The app was restarted, so your recording was not checked. Please record again." : "Ready.", false] : status));
    if (waited) notChecked = false;
    ready = state === "ready";
    refresh();
    if (waited) giveFocusBack();
    if (ready) return;
  } catch (error) {
    show(error.message, true);
  }
  setTimeout(waitUntilReady, 1500);
}
waitUntilReady();
