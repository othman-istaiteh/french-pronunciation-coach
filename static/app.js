const $ = (id) => document.getElementById(id);
const SAMPLE_RATE = 16000;
const MAX_SECONDS = 20;

let ready = false;
let busy = false;
let recorder = null;
let microphone = "";
let playbackUrl = null;
let lessons = [];
let lesson = null; // the open one, or null in free practice
let lessonPhrase = "";
const voice = new Audio();

function show(message, isError = false) {
  $("message").textContent = message;
  $("message").classList.toggle("error", isError);
}

function refresh() {
  const recording = recorder !== null;
  $("listen").disabled = $("listen-slowly").disabled = !ready || busy || recording;
  $("record").disabled = !ready || busy;
  $("record").textContent = recording ? "Stop" : "Record";
  $("record").classList.toggle("recording", recording);
  $("text").disabled = busy || recording;
  for (const button of document.querySelectorAll("#modes button, .choices button")) button.disabled = busy || recording;
  for (const button of document.querySelectorAll("#lesson-words button")) button.disabled = !ready || busy || recording;
}

// Run one task at a time and show anything that goes wrong.
async function run(message, task) {
  busy = true;
  show(message);
  refresh();
  try {
    await task();
    show("");
  } catch (error) {
    show(error.message, true);
  } finally {
    busy = false;
    refresh();
  }
}

async function api(path, options) {
  let response;
  try {
    response = await fetch(path, options);
  } catch {
    throw new Error("The app is not responding. Is it still running?");
  }
  if (response.ok) return response;
  const body = await response.json().catch(() => ({}));
  throw new Error(typeof body.detail === "string" ? body.detail : "Something went wrong. Please try again.");
}

const phrase = () => (lesson ? lessonPhrase : $("text").value);
const query = (text) => "?text=" + encodeURIComponent(text);

// --- Listening ---------------------------------------------------------------

const say = (text, slow) => run("Preparing the voice…", async () => {
  const blob = await (await api("/api/speak" + query(text) + "&slow=" + slow)).blob();
  URL.revokeObjectURL(voice.src);
  voice.src = URL.createObjectURL(blob);
  await voice.play();
});
$("listen").onclick = () => say(phrase(), false);
$("listen-slowly").onclick = () => say(phrase(), true);

// --- Recording ---------------------------------------------------------------

$("record").onclick = () => {
  if (recorder) recorder.stop();
  else run("Waiting for the microphone…", startRecording).then(() => {
    if (recorder) show(`Recording with ${microphone}. Say the phrase, then press Stop.`);
  });
};

async function startRecording() {
  if (!phrase().trim()) throw new Error("Type a French word or phrase first.");
  if (!navigator.mediaDevices) throw new Error("Open the app at http://localhost to use the microphone.");
  voice.pause();
  $("playback").pause();

  let stream;
  try {
    stream = await navigator.mediaDevices.getUserMedia({ audio: true });
  } catch (error) {
    throw new Error(error.name === "NotFoundError"
      ? "No microphone was found."
      : "The microphone is blocked. Allow it in your browser and system settings, then try again.");
  }
  microphone = stream.getAudioTracks()[0].label || "your microphone";
  $("result").hidden = true;

  const chunks = [];
  const current = new MediaRecorder(stream);
  const timer = setTimeout(() => current.stop(), MAX_SECONDS * 1000);
  current.ondataavailable = (event) => chunks.push(event.data);
  current.onstop = () => {
    clearTimeout(timer);
    stream.getTracks().forEach((track) => track.stop());
    recorder = null;
    run("Checking your pronunciation…", async () => {
      try {
        await check(new Blob(chunks, { type: current.mimeType }));
      } catch (error) {
        throw new Error(`${error.message} (Microphone used: ${microphone})`);
      }
    });
  };
  current.start();
  recorder = current;
}

async function check(recording) {
  const body = await toWav(recording);
  const response = await api("/api/check" + query(phrase()), {
    method: "POST",
    headers: { "Content-Type": "audio/wav" },
    body,
  });
  const result = await response.json();
  render(result);
  renderLesson(result);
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

function verdict({ score, words, extras }) {
  // One wrong sound can change the meaning (dessus, dessous), whatever the score.
  const mistake = extras.length > 0 || words.some((word) => word.phones.some((p) => p.status === "wrong" || p.status === "missing"));
  if (score >= 90 && !mistake) return "Excellent";
  if (score >= 70) return "Good, nearly there";
  if (score >= 45) return "Getting there";
  return "Listen and try again";
}

function render(result) {
  $("score").textContent = `${result.score}% · ${verdict(result)}`;

  $("words").replaceChildren(...result.words.map((word) => {
    const box = element("div", "word");
    const phones = element("span", "phones");
    for (const { phone, heard, status } of word.phones) {
      const span = element("span", status, phone);
      span.title = heard ? `heard ${heard}` : "not heard";
      phones.append(span);
    }
    box.append(element("span", "", word.text), phones);
    return box;
  }));

  $("heard").textContent = `/${result.heard}/`;
  $("extras").textContent = result.extras.length
    ? `, with extra sounds: ${result.extras.map((phone) => `/${phone}/`).join(", ")}`
    : "";

  $("tips").replaceChildren(...result.tips.map((tip) => {
    const item = element("li");
    const heard = tip.heard ? `I heard /${tip.heard}/ instead. ` : "I did not hear it. ";
    item.append(element("strong", "", `/${tip.phone}/, ${tip.example}. `), heard + tip.advice,
      tip.unsure ? " The app is less sure about this sound." : "");
    return item;
  }));

  $("result").hidden = false;
}

// --- Tutorial ----------------------------------------------------------------

const DONE_KEY = "lessons";

function donePhrases() {
  try {
    return JSON.parse(localStorage.getItem(DONE_KEY)) || [];
  } catch {
    return [];
  }
}

function choice(text, onclick, pressed) {
  const button = element("button", "", text);
  button.type = "button";
  button.onclick = onclick;
  if (pressed !== undefined) button.setAttribute("aria-pressed", pressed);
  return button;
}

function openLesson(next, chosen = next && next.phrases[0]) {
  lesson = next;
  lessonPhrase = chosen || "";
  $("free").hidden = lesson !== null;
  $("tutorial").hidden = lesson === null;
  $("mode-free").setAttribute("aria-pressed", lesson === null);
  $("mode-tutorial").setAttribute("aria-pressed", lesson !== null);
  $("result").hidden = true;
  if (lesson) drawLesson();
}

function drawLesson() {
  const done = donePhrases();
  $("lessons").replaceChildren(...lessons.map((item) => choice(item.title, () => openLesson(item), item === lesson)));
  $("lesson-title").textContent = lesson.title;
  $("lesson-tip").textContent = lesson.tip;
  $("lesson-words").replaceChildren(...lesson.words.map((pair) => {
    const row = element("div");
    row.append(...pair.map((word) => choice(word, () => say(word, true))));
    return row;
  }));
  $("lesson-phrases").replaceChildren(...lesson.phrases.map((text) =>
    choice(done.includes(text) ? `${text} ✓` : text, () => openLesson(lesson, text), text === lessonPhrase)));
  refresh();
}

// In a lesson, only its own sounds decide whether a phrase is done.
function renderLesson({ score, words }) {
  $("lesson-result").hidden = lesson === null;
  if (!lesson) return;
  const sounds = words.flatMap((word) => word.phones.map((p) => ({ ...p, word: word.text })));
  const missed = sounds.find(({ phone, status }) => phone in lesson.mistakes && status !== "good");
  if (score < 45) {
    $("lesson-result").textContent = "That was too far from the phrase. Press Listen and try again.";
  } else if (missed) {
    $("lesson-result").textContent = `Try /${missed.phone}/ in “${missed.word}” again. `
      + (missed.heard ? `I heard /${missed.heard}/.` : "I did not hear it.");
  } else {
    $("lesson-result").textContent = "You got the sound of this lesson. Well done!";
    try {
      localStorage.setItem(DONE_KEY, JSON.stringify([...new Set([...donePhrases(), lessonPhrase])]));
    } catch { /* no storage: the tick is not kept */ }
    drawLesson();
  }
}

$("mode-free").onclick = () => openLesson(null);
$("mode-tutorial").onclick = () => run("Opening the lessons…", async () => {
  if (!lessons.length) lessons = await (await api("lessons.json")).json();
  openLesson(lessons[0]);
});

// --- Start-up ----------------------------------------------------------------

$("text").oninput = () => { $("result").hidden = true; };
for (const button of $("examples").children) {
  button.onclick = () => {
    $("text").value = button.textContent;
    $("result").hidden = true;
  };
}

async function waitUntilReady() {
  try {
    const { state, message } = await (await api("/api/status")).json();
    show(message, state === "error");
    ready = state === "ready";
    refresh();
    if (state !== "loading") return;
  } catch (error) {
    show(error.message, true);
  }
  setTimeout(waitUntilReady, 1500);
}
waitUntilReady();
