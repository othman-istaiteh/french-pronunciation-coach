// The pages: the lessons on the first one, one lesson, the listening game and "Check a phrase".
// The address says which one is open (#/lesson/u-ou/say), so the Back button and reloading work.
// It shares phrase(), say(), run() and element() with app.js.
//
// In lessons.json, "hard_for" names the first languages whose speakers find the lesson hard.
// Lessons without "pairs" have nothing to compare, and those without "sounds" check the whole phrase.
// "guess": false is for pairs that another word gives away, and "praise" is for what the app cannot judge.

// Where to begin. The other lessons follow in the order of the file.
const FIRST = {
  "": ["relaxed-e", "silent-letters", "u-ou", "e-acute", "nasal-or-not", "liaison"],
  Arabic: ["silent-letters", "u-ou", "p-b", "e-acute", "nasal-or-not", "clusters"],
  Chinese: ["silent-letters", "p-b", "d-t", "j-ch", "r", "in"],
  English: ["silent-letters", "relaxed-e", "u-ou", "e-acute", "r", "nasal-or-not"],
  German: ["silent-letters", "j-ch", "s-z", "ui", "nasal-or-not", "liaison"],
  Portuguese: ["silent-letters", "relaxed-e", "u-ou", "r", "d-t", "in"],
  Spanish: ["silent-letters", "relaxed-e", "u-ou", "v-f", "s-z", "j-ch"],
};
const LIPS = {
  round: { outer: [27, 24], inner: [10, 8] },
  spread: { outer: [46, 17], inner: [32, 5] },
  "half-open": { outer: [42, 22], inner: [29, 10] },
  open: { outer: [38, 27], inner: [26, 16] },
  "open, round": { outer: [31, 27], inner: [15, 14] },
};
const SPEAKERS = 2; // recordings of each word in "real"
const GAME_ROUNDS = 10;
const GOOD_GUESSES = 0.8; // of all rounds, for the star
let meanings = {}; // French to English
let opened = null; // the page on screen
let step = "";
let good = false; // whether the last recording was

function button(text, onclick, className = "") {
  const node = element("button", className, text);
  node.type = "button";
  node.onclick = onclick;
  return node;
}

function link(text, address, className = "") {
  const node = element("a", className, text);
  node.href = address;
  return node;
}

// A button with a French word or phrase and what it means.
function frenchButton(text, onclick, className) {
  const node = button("", onclick, className);
  const french = element("span", "french", text);
  french.lang = "fr";
  node.append(french, " ", element("span", "meaning", meanings[text]));
  return node;
}

// The French words in an explanation can be pressed. Pressing one also shows what it means.
function explain(tag, text) {
  const node = element(tag);
  text.split(/“([^”]+)”/).forEach((part, i) => {
    if (i % 2 === 0) node.append(part);
    else if (!meanings[part]) node.append(`“${part}”`);
    else {
      const meaning = element("span", "", ` (${meanings[part]})`);
      meaning.hidden = true;
      const word = button(part, () => {
        meaning.hidden = false;
        say(part, true);
      }, "word-button sound");
      word.lang = "fr";
      node.append("“", word, "”", meaning);
    }
  });
  return node;
}

function list(items) {
  const node = element("ul");
  node.append(...items.map((text) => explain("li", text)));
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

// --- Progress ----------------------------------------------------------------
// Kept in this browser only: { tongue, last: { id, step }, best, lessons: { id: { guess, said, missed } } }

let progress = {};

function load() {
  try {
    const saved = JSON.parse(localStorage.getItem("progress"));
    if (saved && typeof saved === "object") progress = saved;
  } catch { /* no storage: the progress is lost when the page closes */ }
  if (typeof progress.lessons !== "object" || !progress.lessons) progress.lessons = {};
}

function save(change) {
  load(); // another tab may have saved something
  change(progress);
  try {
    localStorage.setItem("progress", JSON.stringify(progress));
  } catch { /* as above */ }
}

const hasGuess = (item) => Boolean(item.pairs) && item.guess !== false;
const saidWell = (item, text) => [progress.lessons[item.id]?.said].flat().includes(text);

// Stars are only won, never lost.
function starsOf(item) {
  const said = item.say.filter((text) => saidWell(item, text)).length;
  return [...(hasGuess(item) ? [Boolean(progress.lessons[item.id]?.guess)] : []), said > 0, said === item.say.length];
}
const count = (stars) => stars.filter(Boolean).length;

function drawStars(node, stars) {
  node.replaceChildren(...stars.sort((a, b) => b - a).map((won) => element("span", won ? "won" : "", won ? "★" : "☆")));
  node.setAttribute("role", "img");
  node.setAttribute("aria-label", `${count(stars)} of ${stars.length} stars`);
}

// Change the progress of the open lesson. The answer is how many stars that gave.
function earn(change) {
  const before = count(starsOf(lesson));
  save(({ lessons }) => change(lessons[lesson.id] ??= {}));
  drawStars($("stars"), starsOf(lesson));
  $("sign").classList.toggle("lit", count(starsOf(lesson)) > 0);
  return count(starsOf(lesson)) - before;
}

function drawNewStar(node, stars, text = "") {
  node.hidden = !stars && !text;
  node.replaceChildren(...(stars ? [element("span", "", "★".repeat(stars)), stars > 1 ? " Two new stars! " : " A new star! "] : []), text);
}

// --- The first page ----------------------------------------------------------

const byId = (id) => lessons.find((item) => item.id === id);
const firstLessons = () => FIRST[$("tongue").value].map(byId);
const inOrder = () => [...new Set([...firstLessons(), ...lessons])];
const following = (item) => inOrder()[inOrder().indexOf(item) + 1];
const address = (item, name = "Learn") => `#/lesson/${item.id}/${name.toLowerCase()}`;

function drawPlate(node, item) {
  node.className = `plate${item.sign.length > 6 ? " long" : ""}${count(starsOf(item)) ? " lit" : ""}`;
  node.textContent = item.sign;
}

function drawHome() {
  const tongue = $("tongue").value;
  const first = firstLessons();
  const isHard = (item) => !first.includes(item) && item.hard_for?.includes(tongue);
  const hardText = `often hard for ${tongue} speakers`;
  $("key").textContent = hardText;
  $("key").hidden = !lessons.some(isHard);
  const groups = new Map([["Your first lessons", first]]);
  for (const item of lessons) if (!first.includes(item)) groups.set(item.group, [...(groups.get(item.group) || []), item]);
  $("map").replaceChildren(...[...groups].flatMap(([name, items]) => {
    const tiles = element("ul");
    tiles.append(...items.map((item) => {
      const tile = link("", address(item));
      const plate = element("span");
      plate.lang = "fr";
      drawPlate(plate, item);
      plate.setAttribute("aria-hidden", "true");
      const stars = element("span", "stars");
      drawStars(stars, starsOf(item));
      const label = element("span", "", item.topic || item.example);
      if (item.example) label.lang = "fr";
      label.setAttribute("aria-hidden", "true");
      tile.append(plate, element("span", "visually-hidden", item.title), label, element("br"), stars);
      if (isHard(item)) {
        plate.classList.add("hard");
        tile.append(element("span", "visually-hidden", `, ${hardText}`));
      }
      const cell = element("li");
      cell.append(tile);
      return cell;
    }));
    return [element("h2", "", name), tiles];
  }));

  const all = lessons.flatMap(starsOf);
  const last = byId(progress.last?.id);
  const goOn = last && progress.last.step !== "Remember";
  const next = goOn ? last : (last && following(last)) || inOrder().find((item) => starsOf(item).includes(false)) || lessons[0];
  $("continue").textContent = `${last ? "Continue" : "Start"}: ${next.title}`;
  $("continue").href = address(next, goOn ? progress.last.step : "Learn");
  $("total").textContent = count(all) ? `You have ${count(all)} of ${all.length} stars.` : "Each sign lights up with your first star.";
  $("best").textContent = progress.best ? `Your best: ${progress.best} of ${GAME_ROUNDS}` : `${GAME_ROUNDS} rounds with real voices`;
}

$("tongue").onchange = () => {
  save((saved) => { saved.tongue = $("tongue").value; });
  drawHome();
};

// --- Guessing ----------------------------------------------------------------

const shuffled = (items) => items.map((item) => [Math.random(), item]).sort(([a], [b]) => a - b).map(([, item]) => item);

// Ask the rounds one after the other, then call finish() with what was answered.
function quiz(box, rounds, finish, answers = []) {
  const { pair, real } = rounds[answers.length];
  const kind = real ? "clip" : "sound";
  const playWord = (word, slow) => (real ? realVoice(word) : say(word, slow));
  const answer = pair[Math.floor(Math.random() * pair.length)];
  const feedback = element("p", "answer");
  feedback.setAttribute("role", "status");
  const end = element("div");
  const choices = pair.map((word) => frenchButton(word, () => {
    choices.forEach((node, i) => { node.onclick = () => playWord(pair[i], true); });
    const right = word === answer;
    answers = [...answers, { ...rounds[answers.length], answer, right }];
    feedback.classList.add(right ? "good" : "close");
    const said = element("span", "", answer.replace(/\.$/, ""));
    said.lang = "fr";
    feedback.replaceChildren(right ? "Yes, it was “" : "Not quite, it was “", said, "”.", element("span", "meaning", "Press the words to compare them."));
    if (answers.length === rounds.length) finish(end, answers);
    else {
      end.append(button("Another one", () => {
        quiet();
        quiz(box, rounds, finish, answers);
        box.focus();
      }, "main clip"));
    }
  }));
  choices.forEach((node) => { node.disabled = true; }); // until the word was played
  const listen = button("Play", async () => {
    if (!await playWord(answer, false)) return;
    choices.forEach((node) => { node.className = kind; });
    refresh();
  }, `${kind} play main`);
  const row = element("div", "pair");
  row.append(...choices);
  box.replaceChildren(
    element("p", "count", `${answers.length + 1} of ${rounds.length}${real ? " · a real person" : ""}`),
    element("p", "", "Press Play. Which one do you hear?"), listen, row, feedback, end);
  refresh();
}

const tally = (answers) => `You got ${answers.filter(({ right }) => right).length} of ${answers.length}.`;

function openGame() {
  const rounds = lessons.filter(hasGuess).flatMap((item) => (item.real || []).map((pair) => ({ pair, item, real: true })));
  quiz($("round"), shuffled(rounds).slice(0, GAME_ROUNDS), (end, answers) => {
    const right = answers.filter((answer) => answer.right).length;
    const record = right > (progress.best || 0);
    if (record) save((saved) => { saved.best = right; });
    const missed = [...new Set(answers.filter((answer) => !answer.right).map(({ item }) => item))];
    const links = element("ul");
    links.append(...missed.map((item) => {
      const row = element("li");
      row.append(link(item.title, address(item)));
      return row;
    }));
    end.setAttribute("role", "status");
    end.append(
      element("p", "answer", `${tally(answers)}${record ? " That is your new best!" : ` Your best is ${progress.best || 0}.`}`),
      ...(missed.length ? [element("p", "", "These lessons help with the ones you missed:"), links] : []),
      button("Play again", () => {
        quiet();
        openGame();
        $("round").focus();
      }, "main clip"));
  });
}

// --- A lesson ----------------------------------------------------------------

const stepsOf = (item) => ["Learn", ...(item.pairs ? ["Hear"] : []), ...(hasGuess(item) ? ["Guess"] : []), "Say", "Remember"];

function openLesson(name) {
  const steps = stepsOf(lesson);
  step = steps.find((item) => item.toLowerCase() === name) || steps[0];
  save((saved) => { saved.last = { id: lesson.id, step }; });
  document.querySelector("#lesson h1").textContent = lesson.title;
  drawPlate($("sign"), lesson);
  drawStars($("stars"), starsOf(lesson));
  $("steps").replaceChildren(...steps.map((item) => {
    const node = link(item, address(lesson, item));
    if (item === step) node.setAttribute("aria-current", "step");
    return node;
  }));
  $("step").setAttribute("aria-label", `${lesson.title}, ${step}`);
  draw[step]();
  drawNext();
}

function drawNext() {
  const steps = stepsOf(lesson);
  const next = steps[steps.indexOf(step) + 1];
  const unsaid = step === "Say" && good && lesson.say.find((text) => !saidWell(lesson, text));
  const go = (text, action) => {
    $("next").textContent = text;
    $("next").onclick = (event) => { if (event.detail < 2) action(); }; // a double click would skip a step
  };
  if (unsaid) go(`Next phrase: ${unsaid}`, () => choose(unsaid));
  else if (next) go(`Next: ${next}`, () => { location.hash = address(lesson, next); });
  else if (following(lesson)) go(`Next lesson: ${following(lesson).title}`, () => { location.hash = address(following(lesson)); });
  else go("All lessons", () => { location.hash = "#/"; });
  $("next").classList.toggle("main", good || !["Guess", "Say"].includes(step)); // those have a main button of their own
  $("record").classList.toggle("main", !lesson || !good);
}

function choose(text) {
  lessonPhrase = text;
  good = false;
  forgetResult();
  draw.Say();
  drawNext();
  refresh();
  $("step").querySelector("[aria-pressed=true]").focus();
}

const draw = {
  Learn() {
    const mouths = element("div", "mouths");
    mouths.append(...(lesson.mouths || []).map(([word, shape]) => lips(word, shape)));
    $("step").replaceChildren(...(lesson.mouths ? [mouths] : []), list(lesson.learn),
      element("p", "count", "Press an underlined word to hear it."));
    if (!$("step").querySelector(".word-button")) $("step").lastChild.remove();
  },

  Hear() {
    const rows = (pairs, kind, playWord) => pairs.map((pair) => {
      const row = element("div", "pair");
      row.append(...pair.map((word) => frenchButton(word, () => playWord(word), kind)));
      return row;
    });
    $("step").replaceChildren(
      element("p", "", "Press one word, then the other, and listen for the difference."),
      ...rows(lesson.pairs, "sound", (word) => say(word, true)),
      ...(lesson.real ? [element("p", "", "Now real people. Press a word again to hear someone else."), ...rows(lesson.real, "clip", realVoice)] : []));
  },

  Guess() {
    const rounds = [...lesson.pairs.map((pair) => ({ pair })), ...(lesson.real || []).map((pair) => ({ pair, real: true }))];
    quiz($("step"), rounds, (end, answers) => {
      $("next").classList.add("main");
      const right = answers.filter((answer) => answer.right).length;
      const enough = right >= GOOD_GUESSES * rounds.length;
      const star = element("p", "new-star");
      drawNewStar(star, enough ? earn((mine) => { mine.guess = true; }) : 0);
      end.setAttribute("role", "status");
      end.append(element("p", "answer", tally(answers)), star, button("Guess again", () => {
        quiet();
        draw.Guess();
        $("step").focus();
      }, "clip"));
    });
  },

  Say() {
    if (!lesson.say.includes(lessonPhrase)) lessonPhrase = lesson.say.find((text) => !saidWell(lesson, text)) || lesson.say[0];
    const phrases = element("div", "phrases");
    phrases.append(...lesson.say.map((text) => {
      const node = frenchButton(text, () => choose(text), saidWell(lesson, text) ? "said" : "");
      node.setAttribute("aria-pressed", text === lessonPhrase);
      return node;
    }));
    const intro = "Listen to the phrase, then record yourself."
      + (lesson.sounds ? " Only the sound of this lesson is checked." : "");
    $("step").replaceChildren(element("p", "", intro), ...(lesson.note ? [explain("p", lesson.note)] : []), phrases);
  },

  Remember() {
    const more = element("p", "", "These rules cover most words, not all. To hear a word, type it in ");
    more.append(link("Check a phrase", "#/check"), ".");
    $("step").replaceChildren(element("p", "", "Good to know:"), list(lesson.remember), more);
  },
};

// What to say about the sound of the lesson, and whether the phrase counts as said well.
function judge({ score, words, extras, tips, too_long: tooLong }) {
  const phones = words.flatMap((word) => word.phones);
  if (!lesson.sounds) {
    const perfect = !extras.length && phones.every(({ status }) => status === "good");
    return [perfect && lesson.praise ? lesson.praise : "", score >= 70 && !tooLong];
  }
  const checked = phones.filter(({ phone }) => phone in lesson.sounds);
  const mistakes = checked.filter(({ status }) => status !== "good");
  const missed = mistakes.find(({ unsure }) => !unsure) || mistakes[0];
  const extra = extras.find(({ phone }) => phone in (lesson.extras || {}));
  // "janvier" with its "r" also has another vowel, but the "r" is the mistake to correct.
  const readsTheR = missed?.phone === "e" && extra?.phone === "ʁ";
  if (tooLong && score >= 25) return [`${tips[0].what} ${tips[0].advice}`, false];
  // With a strong accent the whole phrase scores low, but the sound of the lesson may still be clear.
  if (missed && !readsTheR && (score >= 45 || (score >= 25 && missed.heard))) {
    const { said, also, fix } = lesson.sounds[missed.phone];
    const expected = !missed.heard || missed.heard === said || missed.heard === also; // the mistake this lesson is about
    const nearly = score >= 45 && mistakes.every(({ status }) => status === "close");
    return [`${nearly ? "Nearly there, and that counts. " : ""}${missed.what} ${missed.special || !expected || !fix ? missed.advice : fix}${missed.unsure ? UNSURE_NOTE : ""}`, nearly];
  }
  if ((!missed || readsTheR) && extra && score >= 25) return [`${extra.what} ${lesson.extras[extra.phone] || extra.advice}`, false];
  if (!missed && score >= 25 && !checked.some(({ heard }) => heard)) return ["I did not hear the sound of this lesson. Say the phrase again, a little slower.", false];
  if (!missed && score >= 60) return [lesson.praise || "Well done, you got the sound of this lesson! The rest of the phrase was not checked.", true];
  if (!missed && score >= 25) return ["You got the sound of this lesson, but the rest was hard to recognise. Listen and try again.", false];
  return ["That was too different from the phrase. Listen and try again.", false];
}

function renderLesson(result) {
  $("lesson-result").hidden = $("star").hidden = true;
  $("practise").hidden = true;
  if (!lesson) {
    // The lesson about the mistake. A tip about how two words join has no single sound to practise.
    const [tip] = result.tips;
    const mark = tip && result.words.flatMap((word) => word.phones).find(({ what }) => what === tip.what);
    const help = mark && !mark.special && lessons.find(({ id, sounds }) => id !== "liaison" && sounds && mark.phone in sounds);
    if (help && result.score >= 25) {
      $("practise").replaceChildren("Practise it in the lesson ", link(help.title, address(help)));
      $("practise").hidden = false;
    }
    return;
  }
  let text;
  [text, good] = judge(result);
  if (text && !good && result.starts_in_speech) text += CUT_NOTE;
  $("lesson-result").textContent = text;
  $("lesson-result").hidden = !text;
  const missedBefore = progress.lessons[lesson.id]?.missed;
  const isNew = !saidWell(lesson, lessonPhrase);
  const stars = earn((mine) => {
    if (good && isNew) mine.said = [...(mine.said || []), lessonPhrase];
    mine.missed = !good;
  });
  drawNewStar($("star"), stars, good && missedBefore ? "You missed it before, and this time you got it." : "");
  if (good) $("step").querySelector("[aria-pressed=true]").className = "said";
  drawNext();
}

// --- Opening a page ----------------------------------------------------------

function openPage() {
  leave();
  good = false;
  const [, page, id, name] = location.hash.split("/");
  lesson = (page === "lesson" && byId(id)) || null;
  const view = lesson ? "lesson" : ["game", "check"].includes(page) ? page : "home";
  for (const section of document.querySelectorAll("main > section:not(#result)")) section.hidden = section.id !== view;
  document.body.classList.toggle("teaching", Boolean(lesson?.sounds));
  $("next").hidden = !lesson;
  load();
  if (view === "home") drawHome();
  if (view === "game") openGame();
  if (lesson) openLesson(name);
  else $("record").classList.add("main");
  $("actions").hidden = !(view === "check" || (lesson && step === "Say"));
  for (const node of document.querySelectorAll("header nav a")) {
    if (node.hash === (view === "check" ? "#/check" : "#/")) node.setAttribute("aria-current", view === "lesson" || view === "game" ? "true" : "page");
    else node.removeAttribute("aria-current");
  }
  refresh();

  const heading = $(view).querySelector("h1");
  document.title = `${lesson ? `${lesson.title}, ${step}` : heading.textContent} · French Pronunciation Coach`;
  const now = lesson ? lesson.id : view;
  if (opened === now) $("step").focus({ preventScroll: true });
  else if (opened) heading.focus({ preventScroll: true });
  if (opened) scrollTo(0, 0);
  opened = now;
}

async function start() {
  try {
    [lessons, meanings] = await Promise.all([api("lessons.json", "json"), api("meanings.json", "json")]);
  } catch (error) {
    show(error.message, true);
    setTimeout(start, 1500);
    return;
  }
  load();
  $("tongue").value = progress.tongue || "";
  if ($("tongue").selectedIndex < 0) $("tongue").value = ""; // a language that is no longer offered
  addEventListener("hashchange", openPage);
  openPage();
}
start();
