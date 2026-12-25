// The lessons. Each one goes through the same steps, one on screen at a time.
// "hard_for" names the first languages whose speakers should start with the lesson.
// Lessons without "pairs" have nothing to compare, and those without "sounds" check the whole phrase.
// "guess": false is for pairs that another word gives away, and "praise" is for what the app cannot judge.
// It shares phrase(), say(), run() and element() with app.js.

const LAST_KEY = "lesson"; // the title of the last lesson opened
const TONGUE_KEY = "tongue"; // the first language of the learner
const LIPS = {
  round: { outer: [27, 24], inner: [10, 8] },
  spread: { outer: [46, 17], inner: [32, 5] },
  "half-open": { outer: [42, 22], inner: [29, 10] },
  open: { outer: [38, 27], inner: [26, 16] },
  "open, round": { outer: [31, 27], inner: [15, 14] },
};
const SPEAKERS = 2; // recordings of each word in "real"
let steps = [];
let step = 0;
let round = 0; // in the Guess step

function button(text, onclick, className = "") {
  const node = element("button", className, text);
  node.type = "button";
  node.onclick = onclick;
  return node;
}

function list(items) {
  const node = element("ul");
  node.append(...items.map((text) => element("li", "", text)));
  return node;
}

function lips(word, shape) {
  const { outer, inner } = LIPS[shape];
  const ellipse = (kind, [rx, ry]) => `<ellipse class="${kind}" cx="50" cy="28" rx="${rx}" ry="${ry}"/>`;
  const figure = element("figure");
  figure.innerHTML = `<svg viewBox="0 0 100 56" aria-hidden="true">${ellipse("lips", outer)}${ellipse("opening", inner)}</svg>`;
  figure.append(element("figcaption", "", `${word}: ${shape} lips`));
  return figure;
}

// A word said by a real person, someone else each time. "sœur" is in voices/soeur-1.mp3 and so on.
const turns = {};
function realVoice(word) {
  const name = word.normalize("NFD").replace(/[\u0300-\u036f]/g, "").toLowerCase().replace("œ", "oe");
  turns[word] = ((turns[word] ?? Math.floor(Math.random() * SPEAKERS)) + 1) % SPEAKERS;
  return play(`voices/${name}-${turns[word] + 1}.mp3`);
}

function remember(key, value) {
  try {
    localStorage.setItem(key, value);
  } catch { /* no storage: the tutorial starts from the beginning each time */ }
}

function recall(key) {
  try {
    return localStorage.getItem(key);
  } catch {
    return null;
  }
}

const isHard = ({ hard_for = [] }) => hard_for.includes($("tongue").value);
const following = () => {
  const order = [...lessons.filter(isHard), ...lessons.filter((item) => !isHard(item))];
  return order[order.indexOf(lesson) + 1];
};

function openLesson(next) {
  quiet();
  show(...status);
  lesson = next;
  $("free").hidden = lesson !== null;
  $("tutorial").hidden = lesson === null;
  hideResult();
  $("actions").hidden = false;
  $("next").hidden = $("credit").hidden = lesson === null;
  document.body.classList.toggle("teaching", Boolean(lesson && lesson.sounds));
  $("mode-free").setAttribute("aria-pressed", lesson === null);
  $("mode-tutorial").setAttribute("aria-pressed", lesson !== null);
  if (!lesson) return;
  lessonPhrase = lesson.say[0];
  steps = ["Learn", ...(lesson.pairs ? ["Hear"] : []), ...(lesson.pairs && lesson.guess !== false ? ["Guess"] : []), "Say", "Remember"];
  remember(LAST_KEY, lesson.title);
  drawLessonList();
  openStep(0);
}

function drawLessonList() {
  const first = `Start here if you speak ${$("tongue").value}`;
  const groupOf = (item) => (isHard(item) ? first : item.group);
  const groups = [...new Set([...lessons.filter(isHard), ...lessons].map(groupOf))];
  $("lessons").replaceChildren(...groups.map((name) => {
    const group = element("optgroup");
    group.label = name;
    group.append(...lessons.filter((item) => groupOf(item) === name).map((item) => {
      const option = element("option", "", item.title);
      option.value = lessons.indexOf(item);
      option.selected = item === lesson;
      return option;
    }));
    return group;
  }));
}

function openStep(next) {
  step = next;
  round = 0;
  quiet();
  show(...status);
  hideResult();
  $("actions").hidden = steps[step] !== "Say";
  $("steps").replaceChildren(...steps.map((name, i) => {
    const node = button(name, () => {
      openStep(i);
      $("steps").children[i].focus();
    });
    if (i === step) node.setAttribute("aria-current", "step");
    return node;
  }));
  drawNext();
  $("step").setAttribute("aria-label", `${lesson.title}, ${steps[step]}`);
  draw[steps[step]]();
  refresh();
}

function drawNext() {
  const last = step === steps.length - 1;
  $("next").hidden = last && !following();
  $("next").textContent = last ? `Next lesson: ${following()?.title}` : `Next: ${steps[step + 1]}`;
}

const draw = {
  Learn() {
    const mouths = element("div", "mouths");
    mouths.append(...(lesson.mouths || []).map(([word, shape]) => lips(word, shape)));
    $("step").replaceChildren(...(lesson.mouths ? [mouths] : []), list(lesson.learn));
  },

  Hear() {
    const rows = (pairs, play) => pairs.map((pair) => {
      const row = element("div", "pair");
      row.lang = "fr";
      row.append(...pair.map((word) => button(word, () => play(word), "sound")));
      return row;
    });
    $("step").replaceChildren(
      element("p", "", "Press one word, then the other, and listen for the difference."),
      ...rows(lesson.pairs, (word) => say(word, true)),
      ...(lesson.real ? [element("p", "", "Now real people. Press a word again to hear someone else."), ...rows(lesson.real, realVoice)] : []));
  },

  Guess() {
    const rounds = [...lesson.pairs, ...(lesson.real || [])];
    const pair = rounds[round];
    const real = round >= lesson.pairs.length;
    const answer = pair[Math.floor(Math.random() * pair.length)];
    const feedback = element("p");
    feedback.setAttribute("role", "status");
    const more = element("p", "more");
    const choices = pair.map((word) => button(word, () => {
      choices.forEach((node) => { node.onclick = () => (real ? realVoice(node.textContent) : say(node.textContent, true)); });
      feedback.className = word === answer ? "good" : "close";
      const said = element("span", "", answer.replace(/\.$/, ""));
      said.lang = "fr";
      feedback.replaceChildren(word === answer ? "Yes, it was “" : "Not quite, it was “", said, "”. Press the words to compare them.");
      if (round + 1 < rounds.length) {
        more.append(button("Another one", () => {
          quiet();
          round += 1;
          draw.Guess();
          refresh();
          $("step").focus();
        }));
      }
    }));
    choices.forEach((node) => { node.disabled = true; }); // until the word was played
    const play = button("Play", async () => {
      if (!await (real ? realVoice(answer) : say(answer, false))) return;
      choices.forEach((node) => { node.className = "sound"; });
      refresh();
    }, "sound play");
    const row = element("div", "pair");
    row.lang = "fr";
    row.append(...choices);
    $("step").replaceChildren(
      element("p", "", real ? "A real person this time. Which one do you hear?" : "Press Play. Which one do you hear?"),
      play, row, feedback, more);
  },

  Say() {
    const phrases = element("div", "choices");
    phrases.lang = "fr";
    phrases.append(...lesson.say.map((text) => {
      const node = button(text, () => {
        lessonPhrase = text;
        forgetResult();
        for (const other of phrases.children) other.setAttribute("aria-pressed", other === node);
      });
      node.setAttribute("aria-pressed", text === lessonPhrase);
      return node;
    }));
    const intro = "Pick a phrase, listen, then record yourself."
      + (lesson.sounds ? " Only the sound of this lesson is checked." : "");
    $("step").replaceChildren(element("p", "", intro), ...(lesson.note ? [element("p", "", lesson.note)] : []), phrases);
  },

  Remember() {
    $("step").replaceChildren(element("p", "", "Good to know:"), list(lesson.remember),
      element("p", "", "These rules cover most words, not all. To check a word, type it in Free practice and press Listen."),
      ...(following() ? [] : [element("p", "", "This was the last lesson. Choose any lesson above to repeat it.")]));
  },
};

function renderLesson({ score, words, extras, tips, too_long: tooLong, starts_in_speech: cut }) {
  const problem = words.some((word) => word.phones.some(({ status }) => status !== "good")) || extras.length > 0;
  $("lesson-result").hidden = !lesson?.sounds && !(lesson?.praise && !problem);
  if (!lesson) return;
  if (!lesson.sounds) {
    $("lesson-result").textContent = lesson.praise || "";
    return;
  }
  const checked = words.flatMap((word) => word.phones).filter(({ phone }) => phone in lesson.sounds);
  const mistakes = checked.filter(({ status }) => status !== "good");
  const missed = mistakes.find(({ unsure }) => !unsure) || mistakes[0];
  const extra = extras.find(({ phone }) => phone in (lesson.extras || {}));
  // "janvier" with its "r" also has another vowel, but the "r" is the mistake to correct.
  const readsTheR = missed?.phone === "e" && extra?.phone === "ʁ";
  // With a strong accent the whole phrase scores low, but the sound of the lesson may still be clear.
  let right = false;
  let text = "That was too different from the phrase. Listen and try again.";
  if (tooLong && score >= 25) {
    text = `${tips[0].what} ${tips[0].advice}`;
  } else if (missed && !readsTheR && (score >= 45 || (score >= 25 && missed.heard))) {
    const { said, also, fix } = lesson.sounds[missed.phone];
    const expected = !missed.heard || missed.heard === said || missed.heard === also; // the mistake this lesson is about
    text = `${missed.what} ${missed.special || !expected || !fix ? missed.advice : fix}${missed.unsure ? UNSURE_NOTE : ""}`;
  } else if ((!missed || readsTheR) && extra && score >= 25) {
    text = `${extra.what} ${lesson.extras[extra.phone] || extra.advice}`;
  } else if (!missed && score >= 25 && !checked.some(({ heard }) => heard)) {
    text = "I did not hear the sound of this lesson. Say the phrase again, a little slower.";
  } else if (!missed && score >= 60) {
    right = true;
    text = lesson.praise || "Well done, you got the sound of this lesson! The rest of the phrase was not checked.";
  } else if (!missed && score >= 25) {
    text = "You got the sound of this lesson, but the rest was hard to recognise. Listen and try again.";
  }
  $("lesson-result").textContent = text + (cut && !right ? CUT_NOTE : "");
}

$("next").onclick = (event) => {
  if (event.detail > 1) return; // a double click would skip a step
  if (step < steps.length - 1) openStep(step + 1);
  else openLesson(following());
  $("step").focus({ preventScroll: true });
  $("lessons").scrollIntoView({ block: "nearest" }); // the name of the lesson stays in view
};
$("lessons").onchange = () => openLesson(lessons[$("lessons").value]);
$("tongue").onchange = () => {
  remember(TONGUE_KEY, $("tongue").value);
  const start = lessons.find(isHard);
  if (start) {
    openLesson(start);
    show(`The lesson is now ${start.title}.`);
  } else {
    drawLessonList();
    drawNext();
  }
};
$("mode-free").onclick = () => { if (lesson) openLesson(null); };
$("mode-tutorial").onclick = () => lesson || run("Opening the lessons…", async () => {
  if (!lessons.length) {
    lessons = await api("lessons.json", "json");
    $("tongue").value = recall(TONGUE_KEY) || "";
    if ($("tongue").selectedIndex < 0) $("tongue").value = ""; // a language that is no longer offered
  }
  const last = recall(LAST_KEY);
  openLesson(lessons.find(({ title }) => title === last) || lessons[0]);
});
