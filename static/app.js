const $ = (id) => document.getElementById(id);
const SAMPLE_RATE = 16000;
const MAX_SECONDS = 20;

let ready = false;
let busy = false;
let recorder = null;
let microphone = "";
let playbackUrl = null;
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
  for (const button of $("examples").children) button.disabled = busy || recording;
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

const query = () => "?text=" + encodeURIComponent($("text").value);

// --- Listening ---------------------------------------------------------------

const listen = (slow) => run("Preparing the voice…", async () => {
  const blob = await (await api("/api/speak" + query() + "&slow=" + slow)).blob();
  URL.revokeObjectURL(voice.src);
  voice.src = URL.createObjectURL(blob);
  await voice.play();
});
$("listen").onclick = () => listen(false);
$("listen-slowly").onclick = () => listen(true);

// --- Recording ---------------------------------------------------------------

$("record").onclick = () => {
  if (recorder) recorder.stop();
  else run("Waiting for the microphone…", startRecording).then(() => {
    if (recorder) show(`Recording with ${microphone}. Say the phrase, then press Stop.`);
  });
};

async function startRecording() {
  if (!$("text").value.trim()) throw new Error("Type a French word or phrase first.");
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
  const response = await api("/api/check" + query(), {
    method: "POST",
    headers: { "Content-Type": "audio/wav" },
    body,
  });
  const result = await response.json();
  render(result);
  renderTries($("text").value, result);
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
    item.append(element("strong", "", `/${tip.phone}/, ${tip.example}. `), heard + tip.advice);
    return item;
  }));

  $("result").hidden = false;
}

// --- Several tries -----------------------------------------------------------
// One mark can be a slip or a mistake by the app. The same mark in two of the
// last three tries is much more likely to be real.

const TRIES = 3;
const STORAGE_KEY = "tries";
const MAX_PHRASES = 50;
const OFTEN_MISSED = { "y": "an English “oo”", "ɑ̃": "“on” said instead of “an”" };

// Add this attempt to the ones for the same phrase and return the latest few.
function remember(text, sounds) {
  let saved = [];
  try {
    saved = JSON.parse(localStorage.getItem(STORAGE_KEY)) || [];
  } catch { /* no storage: only this attempt counts */ }
  const expected = (attempt) => attempt.map(([phone]) => phone).join(" ");
  const attempt = sounds.map(({ phone, status }) => [phone, status !== "good"]);
  const key = text.trim().toLowerCase();
  const earlier = (saved.find(([phrase]) => phrase === key) || [key, []])[1];
  const tries = [...earlier.filter((old) => expected(old) === expected(attempt)), attempt].slice(-TRIES);
  try {
    const others = saved.filter(([phrase]) => phrase !== key);
    localStorage.setItem(STORAGE_KEY, JSON.stringify([...others, [key, tries]].slice(-MAX_PHRASES)));
  } catch { /* same */ }
  return tries;
}

function renderTries(text, { score, words }) {
  $("tries-list").replaceChildren();
  if (score < 45) {
    $("tries-summary").textContent = "This try is not counted, because it was too far from the phrase.";
    return;
  }
  const sounds = words.flatMap((word) => word.phones.map((p) => ({ ...p, word: word.text })));
  const tries = remember(text, sounds);
  const marked = sounds
    .map((sound, i) => ({ ...sound, times: tries.filter((attempt) => attempt[i][1]).length }))
    .filter((sound) => sound.times > 0)
    .sort((a, b) => b.times - a.times);

  // A perfect try comes first: do not bring up older mistakes.
  if (sounds.every(({ status }) => status === "good")) {
    $("tries-summary").textContent = "Every sound was right this time. Well done!";
    return;
  }

  const left = TRIES - tries.length;
  $("tries-summary").textContent = left > 0
    ? `Try ${tries.length} of ${TRIES}. Record the phrase ${left === 1 ? "once" : "twice"} more to see which marks repeat.`
    : `Your last ${TRIES} tries:`;

  const lines = tries.length === 1 ? [] : marked.map(({ word, phone, times, unsure, status }) => {
    const item = element("li", times > 1 ? "repeated" : "");
    item.append(element("strong", "", `/${phone}/ in “${word}”`),
      status === "good" ? " was right this time."
      : times > 1
        ? ` was marked in ${times} of ${tries.length} tries. Work on this one.`
        : " was marked once. It may be a slip or a mistake by the app.",
      unsure && status !== "good" ? " The app is less sure about this sound." : "");
    return item;
  });
  for (const [sound, mistake] of Object.entries(OFTEN_MISSED)) {
    if (sounds.some(({ phone, status }) => phone === sound && status === "good")) {
      lines.push(element("li", "", `A green /${sound}/ is not proof: the app can miss ${mistake}. Compare your recording with Listen.`));
    }
  }
  $("tries-list").replaceChildren(...lines);
}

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
