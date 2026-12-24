// The lessons. Each one goes through the same five steps, one on screen at a time.
// It shares phrase(), say(), run() and element() with app.js.

const STEPS = ["Learn", "Hear", "Guess", "Say", "Remember"];
const LIPS = {
  round: { outer: [27, 24], inner: [10, 8] },
  spread: { outer: [46, 17], inner: [32, 5] },
};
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

function openLesson(next) {
  lesson = next;
  $("free").hidden = lesson !== null;
  $("tutorial").hidden = lesson === null;
  $("result").hidden = true;
  $("actions").hidden = false;
  $("next").hidden = lesson === null;
  document.body.classList.toggle("teaching", lesson !== null);
  $("mode-free").setAttribute("aria-pressed", lesson === null);
  $("mode-tutorial").setAttribute("aria-pressed", lesson !== null);
  if (!lesson) return;
  lessonPhrase = lesson.say[0];
  drawLessonList();
  openStep(0);
}

function drawLessonList() {
  const groups = [...new Set(lessons.map(({ group }) => group))];
  $("lessons").replaceChildren(...groups.map((name) => {
    const group = element("optgroup");
    group.label = name;
    group.append(...lessons.filter((item) => item.group === name).map((item) => {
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
  voice.pause();
  $("result").hidden = true;
  $("actions").hidden = STEPS[step] !== "Say";
  $("steps").replaceChildren(...STEPS.map((name, i) => {
    const node = button(name, () => openStep(i));
    if (i === step) node.setAttribute("aria-current", "step");
    return node;
  }));
  $("next").hidden = step === STEPS.length - 1;
  $("next").textContent = `Next: ${STEPS[step + 1]}`;
  draw[STEPS[step]]();
  refresh();
}

const draw = {
  Learn() {
    const mouths = element("div", "mouths");
    mouths.append(...lesson.mouths.map(([word, shape]) => lips(word, shape)));
    $("step").replaceChildren(mouths, list(lesson.learn));
  },

  Hear() {
    const rows = lesson.pairs.map((pair) => {
      const row = element("div", "pair");
      row.lang = "fr";
      row.append(...pair.map((word) => button(word, () => say(word, true), "sound")));
      return row;
    });
    $("step").replaceChildren(element("p", "", "Press the two words in turn and listen for the difference."), ...rows);
  },

  Guess() {
    const pair = lesson.pairs[round];
    const answer = pair[Math.floor(Math.random() * pair.length)];
    const feedback = element("p");
    feedback.setAttribute("role", "status");
    const more = element("p");
    const choices = pair.map((word) => button(word, () => {
      choices.forEach((node) => { node.onclick = () => say(node.textContent, true); });
      feedback.className = word === answer ? "good" : "close";
      feedback.textContent = (word === answer ? "Yes, " : "Not quite, ")
        + `it was “${answer}”. Press the words to compare them.`;
      if (round + 1 < lesson.pairs.length) {
        more.append(button("Another one", () => { round += 1; draw.Guess(); refresh(); }));
      }
    }, "sound"));
    const row = element("div", "pair");
    row.lang = "fr";
    row.append(...choices);
    $("step").replaceChildren(
      element("p", "", "Press Play. Which one do you hear?"),
      button("Play", () => say(answer, false), "sound play"), row, feedback, more);
  },

  Say() {
    const phrases = element("div", "choices");
    phrases.lang = "fr";
    phrases.append(...lesson.say.map((text) => {
      const node = button(text, () => {
        lessonPhrase = text;
        $("result").hidden = true;
        draw.Say();
      });
      node.setAttribute("aria-pressed", text === lessonPhrase);
      return node;
    }));
    $("step").replaceChildren(element("p", "", "Pick a phrase, listen, then record yourself. Only the sound of this lesson is checked."), phrases);
  },

  Remember() {
    $("step").replaceChildren(element("p", "", "How it is written:"), list(lesson.remember));
  },
};

function renderLesson({ score, words }) {
  $("lesson-result").hidden = lesson === null;
  if (!lesson) return;
  const missed = words.flatMap((word) => word.phones
    .filter(({ phone, status }) => phone in lesson.mistakes && status !== "good")
    .map((sound) => ({ ...sound, word: word.text })))[0];
  if (score < 45) {
    $("lesson-result").textContent = "That was too far from the phrase. Listen and try again.";
  } else if (!missed) {
    $("lesson-result").textContent = "You got the sound of this lesson. Well done!";
  } else if (missed.heard === lesson.mistakes[missed.phone]) {
    $("lesson-result").textContent = `In “${missed.word}” I heard /${missed.heard}/ instead of /${missed.phone}/. ${lesson.fix}`;
  } else {
    $("lesson-result").textContent = `Listen to “${missed.word}” again. `
      + (missed.heard ? `I heard /${missed.heard}/ instead of /${missed.phone}/.` : `I did not hear its /${missed.phone}/.`);
  }
}

$("next").onclick = () => {
  openStep(step + 1);
  $("step").focus();
};
$("lessons").onchange = () => openLesson(lessons[$("lessons").value]);
$("mode-free").onclick = () => openLesson(null);
$("mode-tutorial").onclick = () => run("Opening the lessons…", async () => {
  if (!lessons.length) lessons = await (await api("lessons.json")).json();
  openLesson(lessons[0]);
});
