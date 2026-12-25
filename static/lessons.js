// The pages: the lessons on the first one, one lesson, the everyday phrases, the listening game and "Check a phrase".
// The address says which one is open (#/lesson/u-ou/say), so the Back button and reloading work.
// The code for listening, recording and results is in app.js, and the pictures of the mouth are in mouths.js.
//
// In lessons.json, "hard_for" names the first languages whose speakers find the lesson hard.
// Lessons without "pairs" have nothing to compare, and those without "sounds" check the whole phrase.
// The situations in phrases.json are shown like the "Say" step of a lesson that checks the whole phrase.
// "melody": true draws the line of the voice, without judging it.
// "guess": false is for pairs that another word gives away, and "praise" is for what the app cannot judge.
// "mixed" says which other word it is when these sounds are heard, and "fast" plays the pairs at the voice's own speed.
// "needs" names sounds that this lesson is about. Without them, the phrase earns no star.
// "silent" corrects a letter said aloud before anything else. "full" is how the full form of a phrase starts, and "words" can be pressed on the first step.

// Where to begin. Then come SECOND, the lessons that are hard for this first language, and the others in the order of the file.
const FIRST = {
  "": ["relaxed-e", "silent-letters", "u-ou", "an", "rhythm", "linking"],
  Arabic: ["silent-letters", "u-ou", "p-b", "e-acute", "an", "relaxed-e"],
  Chinese: ["silent-letters", "p-b", "d-t", "j-ch", "r", "s-z"],
  English: ["silent-letters", "relaxed-e", "u-ou", "an", "r", "rhythm"],
  German: ["silent-letters", "j-ch", "s-z", "rhythm", "an", "linking"],
  Portuguese: ["silent-letters", "relaxed-e", "u-ou", "r", "d-t", "in"],
  Spanish: ["silent-letters", "relaxed-e", "u-ou", "v-f", "s-z", "j-ch"],
};
const SECOND = ["an", "rhythm", "linking", "liaison", "no-liaison", "melody", "verb-endings"]; // they matter in every phrase
const SPEAKERS = 4; // recordings of each word in "real"
const FEWER_SPEAKERS = { // not enough good ones
  douce: 2, loi: 2, monde: 2, plomb: 2, pont: 2, roi: 2, règne: 2, teinte: 2, vent: 2,
  assis: 3, basse: 3, chant: 3, cheveux: 3, cou: 3, feuille: 3, foule: 3, grise: 3, jure: 3, monte: 3, pain: 3, selle: 3,
};
const GAME_ROUNDS = 10;
const FIRST_RULES = 3; // the others are folded away
const GOOD_GUESSES = 0.8; // of all rounds, for the star
let meanings = {}; // French to English
let situations = []; // for the everyday phrases
let opened = null; // the page on screen
const scrolled = {}; // how far down each page was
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
        say(part, "slow");
      }, "word-button sound");
      word.lang = "fr";
      const quoted = element("span", "quoted");
      quoted.append("“", word, "”");
      node.append(quoted, meaning);
    }
  });
  return node;
}

function list(items) {
  const node = element("ul");
  node.append(...items.map((text) => explain("li", text)));
  return node;
}

// Alone, a letter is too short to hear well.
function alphabet() {
  const node = element("div", "alphabet");
  node.append(...Object.entries(lesson.letters).map(([letter, name]) => {
    const key = button("", () => say(`la lettre ${letter}`, "slow"), "sound");
    key.append(element("span", "french", letter), " ", element("span", "meaning", name));
    return key;
  }));
  return node;
}

function wordKeys(words) {
  const node = element("div", "alphabet words");
  node.append(...words.map((word) => frenchButton(word, () => say(word, "slow"), "sound")));
  return node;
}

// A word said by a real person, someone else each time. "sœur" is in voices/soeur-1.mp3 and so on.
// A last "é" is written "ee", so that "préféré" is not "préfère".
const turns = {};
function realVoice(word) {
  const name = word.replace(/é$/, "ee").normalize("NFD").replace(/[\u0300-\u036f]/g, "").toLowerCase().replace("œ", "oe");
  const speakers = FEWER_SPEAKERS[word] ?? SPEAKERS;
  turns[word] = ((turns[word] ?? Math.floor(Math.random() * speakers)) + 1) % speakers;
  return play(`voices/${name}-${turns[word] + 1}.mp3`);
}

// --- Progress ----------------------------------------------------------------
// Kept in this browser only: { tongue, last: { id, step }, best, lessons: { id: { guess, said, missed } } }

let progress = {};

function load() {
  try {
    const saved = JSON.parse(localStorage.getItem("progress"));
    if (saved && typeof saved === "object" && !Array.isArray(saved)) progress = saved;
  } catch { /* no storage: the progress is lost when the page closes */ }
  if (typeof progress.lessons !== "object" || !progress.lessons || Array.isArray(progress.lessons)) progress.lessons = {};
  for (const [id, mine] of Object.entries(progress.lessons)) { // something else may have damaged it
    if (!mine || typeof mine !== "object" || (mine.said && !Array.isArray(mine.said))) delete progress.lessons[id];
  }
}

function save(change) {
  load(); // another tab may have saved something
  change(progress);
  try {
    localStorage.setItem("progress", JSON.stringify(progress));
  } catch { /* as above */ }
}

const hasGuess = (item) => Boolean(item.pairs) && item.guess !== false;
const saidWell = (item, text) => Boolean(progress.lessons[item.id]?.said?.includes(text));

// Stars are only won, never lost: the phrases of a lesson may change, and those said before still count.
function starsOf(item) {
  const { guess, said } = progress.lessons[item.id] || {};
  return [...(hasGuess(item) ? [Boolean(guess)] : []), Boolean(said?.length), new Set(said).size >= item.say.length];
}
const count = (stars) => stars.filter(Boolean).length;

function drawStars(node, stars) {
  node.replaceChildren(...stars.sort((a, b) => b - a).map((won) => element("span", won ? "won" : "", won ? "★" : "☆")));
  node.setAttribute("role", "img");
  node.setAttribute("aria-label", `${count(stars)} of ${stars.length} stars`);
}

// Change the progress of the open lesson. The answer is how many stars that gave.
function earn(change) {
  load(); // another tab may have won something
  const before = count(starsOf(lesson));
  save(({ lessons }) => change(lessons[lesson.id] ??= {}));
  drawStars($("stars"), starsOf(lesson));
  $("sign").classList.toggle("lit", count(starsOf(lesson)) > 0);
  return count(starsOf(lesson)) - before;
}

function drawNewStar(node, stars, text = "", reason = "") {
  node.hidden = !stars && !text;
  node.replaceChildren(...(stars ? [element("span", "", "★".repeat(stars)), stars > 1 ? " Two new stars" : " A new star", reason, "! "] : []), text);
}

// --- The first page ----------------------------------------------------------

const byId = (id) => lessons.find((item) => item.id === id);
const tongueNow = () => ($("tongue").value === "other" ? "" : $("tongue").value);
const firstLessons = () => FIRST[tongueNow()].map(byId);
const isHardFor = (item, tongue) => Boolean(item.hard_for?.includes(tongue));
const inOrder = () => [...new Set([...firstLessons(), ...SECOND.map(byId), ...lessons.filter((item) => isHardFor(item, tongueNow())), ...lessons])];
const following = (item) => inOrder()[inOrder().indexOf(item) + 1];
const address = (item, name = "Learn") => `#/lesson/${item.id}/${name.toLowerCase()}`;

function drawPlate(node, item) {
  node.className = `plate${item.sign.length > 6 ? " long" : ""}${count(starsOf(item)) ? " lit" : ""}`;
  node.textContent = item.sign;
}

function drawHome() {
  const tongue = tongueNow();
  const first = firstLessons();
  const isHard = (item) => !first.includes(item) && isHardFor(item, tongue);
  const hardText = `also often hard for ${tongue} speakers`;
  $("key").textContent = hardText;
  $("key").hidden = !lessons.some(isHard);
  const groups = new Map([[tongue ? `First lessons for ${tongue} speakers` : "First lessons", first]]);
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
        tile.append(element("span", "visually-hidden", ", often hard for you"));
      }
      const cell = element("li");
      cell.append(tile);
      return cell;
    }));
    return [element("h2", "", name), tiles];
  }));

  const all = lessons.flatMap(starsOf);
  const last = byId(progress.last?.id);
  const goOn = last && progress.last.step !== "Remember" && starsOf(last).includes(false);
  const order = inOrder();
  const unfinished = [...order.slice(order.indexOf(last) + 1), ...order].find((item) => starsOf(item).includes(false));
  const next = goOn ? last : unfinished || (last && following(last)) || order[0];
  const steps = stepsOf(next);
  const begun = starsOf(next).includes(true) && starsOf(next).includes(false);
  let at = goOn ? steps.indexOf(progress.last.step) : begun ? steps.indexOf(hasGuess(next) ? "Guess" : "Say") : 0;
  if (steps[at] === "Guess" && progress.lessons[next.id]?.guess) at += 1; // that step is done
  if (steps[at] === "Say" && next.say.every((text) => saidWell(next, text))) at += 1;
  $("continue").textContent = !last && !count(all) ? "Start the first lesson" : `${starsOf(next).includes(false) || goOn ? "Continue" : "Practise again"}: ${next.title}`;
  $("continue").href = address(next, steps[at]);
  $("total").textContent = count(all) ? `You have ${count(all) === all.length ? "all" : `${count(all)} of`} ${all.length} stars${count(all) === all.length ? ". Well done!" : "."}` : "";
  $("about").open = !last && !count(all); // for new visitors, and folded away later
  $("best").textContent = progress.best ? `Your best: ${progress.best} of ${GAME_ROUNDS}` : `${GAME_ROUNDS} rounds with real voices`;
}

$("tongue").onchange = () => {
  save((saved) => {
    saved.tongue = $("tongue").value;
    delete saved.last; // the order of the lessons is another one now
  });
  drawHome();
};

// --- The everyday phrases ----------------------------------------------------

const saidIn = (situation) => situation.say.filter((text) => saidWell(situation, text)).length;
const saidOf = (situation) => `${saidIn(situation) === situation.say.length ? "✓ " : ""}${saidIn(situation)} of ${situation.say.length} said well`;

function drawPhrases() {
  const all = situations.flatMap(({ say }) => say).length;
  $("phrases-total").textContent = `You have said ${situations.map(saidIn).reduce((a, b) => a + b, 0)} of ${all} phrases well.`;
  $("situations").replaceChildren(...situations.map((situation) => {
    const row = link("", `#/phrases/${situation.id}`, "card");
    row.append(element("strong", "", situation.title), " ", element("span", "muted", saidOf(situation)));
    const item = element("li");
    item.append(row);
    return item;
  }));
}

function openSituation() {
  step = "Say";
  $("lesson").querySelector("h1").textContent = lesson.title;
  $("stars").className = "muted";
  $("stars").removeAttribute("role");
  $("stars").removeAttribute("aria-label");
  $("stars").textContent = saidOf(lesson);
  $("step").setAttribute("aria-label", lesson.title);
  draw.Say();
  drawNext();
}

// --- Guessing ----------------------------------------------------------------

const shuffled = (items) => items.map((item) => [Math.random(), item]).sort(([a], [b]) => a - b).map(([, item]) => item);

// Ask the rounds one after the other, then call finish() with what was answered.
function quiz(box, rounds, finish, answers = []) {
  const { pair, real } = rounds[answers.length];
  const kind = real ? "clip" : "sound";
  const playWord = (word, slow) => (real ? realVoice(word) : say(word, lesson?.fast ? "fast" : slow ? "slow" : "normal"));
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
    element("p", "muted", `${answers.length + 1} of ${rounds.length}${real ? " · a real person" : ""}`),
    element("p", "", "Press Play. Which one do you hear?"), listen, row, feedback, end);
  refresh();
}

const tally = (answers) => `You got ${answers.filter(({ right }) => right).length} of ${answers.length}.`;

function openGame() {
  const rounds = lessons.filter(hasGuess).flatMap((item) => (item.real || []).map((pair) => ({ pair, item, real: true })));
  const once = new Map(rounds.map((round) => [[...round.pair].sort().join(), round])); // some pairs are in two lessons
  quiz($("round"), shuffled([...once.values()]).slice(0, GAME_ROUNDS), (end, answers) => {
    const right = answers.filter((answer) => answer.right).length;
    load(); // another tab may have a better score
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
      element("p", "answer", `${tally(answers)}${record ? " That is your new best!" : progress.best ? ` Your best is ${progress.best}.` : ""}`),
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
  $("stars").className = "stars";
  drawStars($("stars"), starsOf(lesson));
  $("steps").replaceChildren(...steps.map((item) => {
    const node = link(item, address(lesson, item));
    node.onclick = (event) => {
      if (!ON_PHONE) return;
      event.preventDefault();
      openStep(item);
    };
    if (item === step) node.setAttribute("aria-current", "step");
    return node;
  }));
  $("step").setAttribute("aria-label", `${lesson.title}, ${step}`);
  draw[step]();
  drawNext();
}

// In the Android app, Back leaves the lesson. In a browser it goes to the step before.
function openStep(name) {
  if (ON_PHONE) location.replace(address(lesson, name));
  else location.hash = address(lesson, name);
}

function drawNext() {
  const steps = stepsOf(lesson);
  const next = !lesson.situation && steps[steps.indexOf(step) + 1];
  const nextSituation = situations[situations.indexOf(lesson) + 1];
  const at = lesson.say.indexOf(lessonPhrase);
  const others = lesson.situation ? [...lesson.say.slice(at + 1), ...lesson.say.slice(0, at)] : good ? lesson.say : lesson.say.slice(at + 1);
  const unsaid = step === "Say" && (lesson.situation || !$("result").hidden) && others.find((text) => !saidWell(lesson, text));
  const go = (text, action) => {
    $("next").textContent = text;
    $("next").onclick = (event) => { if (event.detail < 2) action(); }; // a double click would skip a step
  };
  if (unsaid) go(`Next phrase: ${unsaid}`, () => choose(unsaid));
  else if (next) go(`Next: ${next}`, () => openStep(next));
  else if (lesson.situation && nextSituation) go(`Next: ${nextSituation.title}`, () => { location.hash = `#/phrases/${nextSituation.id}`; });
  else if (lesson.situation) go("All situations", () => { location.hash = "#/phrases"; });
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
    mouths.append(...(lesson.mouths || []).map(([word, sound]) => mouth(word, sound)));
    const tongue = tongueNow();
    const isForMe = (text) => !text.startsWith("If you speak ") || text.startsWith(`If you speak ${tongue},`);
    const rules = list(lesson.learn.filter(isForMe));
    const canPress = lesson.mouths || rules.querySelector(".word-button");
    $("step").replaceChildren(...(lesson.mouths ? [mouths] : []),
      ...(canPress ? [element("p", "muted", "Press an underlined word to hear it.")] : []), rules,
      ...(lesson.words || []).map(wordKeys),
      ...(lesson.letters ? [element("p", "", "Press a letter to hear it."), alphabet()] : []));
  },

  Hear() {
    const rows = (pairs, kind, playWord) => pairs.map((pair) => {
      const row = element("div", "pair");
      row.append(...pair.map((word) => frenchButton(word, () => playWord(word), kind)));
      return row;
    });
    $("step").replaceChildren(
      element("p", "", "Press one word, then the other, and listen for the difference."),
      ...rows(lesson.pairs, "sound", (word) => say(word, lesson.fast ? "fast" : "slow")),
      ...(lesson.real ? [element("p", "", "Now real people. Press a word again to hear someone else."), ...rows(lesson.real, "clip", realVoice)] : []));
  },

  Guess() {
    const rounds = [...lesson.pairs.map((pair) => ({ pair })), ...(lesson.real || []).map((pair) => ({ pair, real: true }))];
    quiz($("step"), rounds, (end, answers) => {
      $("next").classList.add("main");
      const right = answers.filter((answer) => answer.right).length;
      const enough = right >= GOOD_GUESSES * rounds.length;
      const saved = progress.lessons[lesson.id]?.guess;
      const star = element("p", "new-star");
      drawNewStar(star, enough ? earn((mine) => { mine.guess = true; }) : 0);
      end.setAttribute("role", "status");
      const goal = saved || enough ? "" : ` You need ${Math.ceil(GOOD_GUESSES * rounds.length)} for the star.`;
      end.append(element("p", "answer", tally(answers) + goal), star, button("Guess again", () => {
        quiet();
        draw.Guess();
        $("step").focus();
      }, "clip"));
      $("next").scrollIntoView({ block: "nearest" });
    });
  },

  Say() {
    if (!lessonPhrase && lesson.at && !saidWell(lesson, lesson.at)) lessonPhrase = lesson.at; // back from another page
    if (!lesson.say.includes(lessonPhrase)) lessonPhrase = lesson.say.find((text) => !saidWell(lesson, text)) || lesson.say[0];
    if (lesson.situation) lesson.at = lessonPhrase;
    const phrases = element("div", "phrases");
    phrases.append(...lesson.say.map((text) => {
      const node = frenchButton(text, () => choose(text), saidWell(lesson, text) ? "said" : "");
      node.setAttribute("aria-pressed", text === lessonPhrase);
      return node;
    }));
    const intro = "Listen to the phrase, record yourself, then compare the two."
      + (lesson.sounds ? " Only the sound of this lesson is checked." : "");
    $("step").replaceChildren(element("p", "", intro), phrases, ...(lesson.note ? [explain("p", lesson.note)] : []));
  },

  Remember() {
    const more = element("p", "", "These rules cover most words, not all. To hear another word, type it in ");
    more.append(link("Check a phrase", "#/check"), ".");
    const rest = element("details");
    rest.append(element("summary", "", "More rules"), list(lesson.remember.slice(FIRST_RULES)));
    const open = [];
    if (hasGuess(lesson) && !progress.lessons[lesson.id]?.guess) open.push("Guess");
    if (lesson.say.some((text) => !saidWell(lesson, text))) open.push("Say");
    const left = element("p", "muted", "You can still win stars in ");
    open.forEach((name, i) => left.append(i ? " and " : "", link(name, address(lesson, name))));
    left.append(".");
    $("step").replaceChildren(element("p", "", "Good to know:"), list(lesson.remember.slice(0, FIRST_RULES)),
      ...(lesson.remember.length > FIRST_RULES ? [rest] : []), more, ...(open.length ? [left] : []));
  },
};

// What to say about the sound of the lesson, whether the phrase counts as said well, and whether this replaces the tip.
function judge({ score, words, extras, tips, heard: sounds, too_long: tooLong }) {
  const phones = words.flatMap((word) => word.phones);
  if (!lesson.sounds) {
    const perfect = !extras.length && phones.every(({ status }) => status === "good");
    // "chaud" for "cher" is another word, even when the rest of the phrase is right.
    const lost = words.some((word) => word.phones.filter(({ status }) => ["wrong", "missing"].includes(status)).length > word.phones.length / 2);
    for (const { text, phones: heard } of words) {
      const other = lesson.mixed?.[text]?.[heard.map((phone) => phone.heard || "").join("").normalize("NFC")];
      if (other) return [`I heard “${other}”, but the phrase has “${text}”. Listen to it, then record it again.`, false, true];
    }
    if (lesson.silent && extras.length && score >= 45) return [`${extras[0].what} ${inLesson(extras[0].advice)}${UNSURE_NOTE}`, false, true];
    if (lesson.full?.[lessonPhrase] && RegExp(`^${lesson.full[lessonPhrase]}`).test(sounds)) {
      return ["That was the full form, and it is correct too. For the star, say the fast form.", false, true];
    }
    for (const { text, phones: heard } of words) {
      const missing = heard.find(({ phone, status }) => lesson.needs?.[text]?.[phone] && ["wrong", "missing"].includes(status));
      if (missing && score >= 45) return [`${missing.what} ${lesson.needs[text][missing.phone]}`, false, true];
    }
    const well = score >= 70 && !tooLong && !extras.length && !lost;
    if (!well && score >= 70 && !lesson.situation) return ["Listen to it, then record it again.", false];
    return [perfect && lesson.praise ? lesson.praise : "", well];
  }
  const checked = phones.filter(({ phone }) => phone in lesson.sounds);
  const mistakes = checked.filter(({ status }) => status !== "good");
  const missed = mistakes.find(({ unsure }) => !unsure) || mistakes[0];
  const extra = extras.find(({ phone }) => phone in (lesson.extras || {}));
  // "janvier" with its "r" also has another vowel, but the "r" is the mistake to correct.
  const readsTheR = missed?.phone === "e" && extra?.phone === "ʁ";
  if (tooLong) return [`${tips[0].what} ${tips[0].advice}`, false];
  // With a strong accent the whole phrase scores low, but the sound of the lesson may still be clear.
  if (missed && !readsTheR && (score >= 45 || (score >= 25 && missed.heard))) {
    const { said, also, fix } = lesson.sounds[missed.phone];
    const expected = !missed.heard || missed.heard === said || missed.heard === also; // the mistake this lesson is about
    const nearly = score >= 45 && mistakes.every(({ status, phone }) => status === "close" && !phone.endsWith("\u0303")); // "on" for "an" is another word
    return [`${nearly ? "Nearly there, and that counts. " : ""}${missed.what} ${missed.special || !expected || !fix ? missed.advice : fix}${missed.unsure ? UNSURE_NOTE : ""}`, nearly];
  }
  if ((!missed || readsTheR) && extra && score >= 25) return [`${extra.what} ${lesson.extras[extra.phone] || extra.advice}`, false];
  if (!missed && score >= 25 && !checked.some(({ heard }) => heard)) return ["I did not hear the sound of this lesson. Say the phrase again, a little slower.", false];
  if (!missed && score >= 60) return [lesson.praise || "Well done, you got the sound of this lesson! The rest of the phrase was not checked.", true];
  if (!missed && score >= 25) return ["You got the sound of this lesson, but the rest was hard to recognise. Listen and try again.", false];
  return ["That was too different from the phrase. Listen and try again.", false];
}

// The lesson that helps with a mistake.
function lessonAbout({ what, advice, phone: extra }, phones) {
  const at = phones.findIndex((mark) => mark.what === what);
  const { phone } = phones[at] || {};
  if (advice.startsWith("Say them without it")) return byId("no-liaison");
  if (what.includes("the link between")) return byId("liaison");
  if (what.includes("the ending of")) return byId("verb-endings");
  if (advice.includes("silent here") || advice.startsWith("The end of")) return byId("silent-letters");
  if (advice.startsWith("In everyday speech")) return byId("dropped-sounds");
  if (advice.startsWith("Start with its first letter")) return byId("clusters");
  if (advice.startsWith("Let the air flow")) return byId("j-ch");
  if (phone === "y" && phones[at + 1]?.phone === "i") return byId("ui");
  if (phone === "a" && phones[at - 1]?.phone === "w") return byId("oi");
  if (/^[oɔaɛ]$/.test(phone) && phones[at].heard?.endsWith("\u0303")) return byId("nasal-or-not");
  if (phone === "o" || phone === "ɔ") return byId("o");
  if (phone === "n") return byId("l-m-n");
  if (at < 0 && extra === "h") return byId("h");
  if (at < 0 && ["ʃ", "ʒ"].includes(extra)) return byId("d-t");
  return lessons.find(({ id, sounds }) => id !== "liaison" && sounds && phone in sounds);
}

// The learner's voice above the French voice, with the words underneath. There is nothing when one of them could not be measured.
function drawMelody({ melody, words }) {
  $("melody").hidden = !melody;
  if (!melody) return;
  const { learner, french } = melody;
  const went = ({ end }) => (end ? `went ${end} at the end` : "did not clearly go up or down at the end");
  $("melody-text").textContent = `Your voice ${went(learner)}. The French voice ${learner.end === french.end ? (learner.end ? `went ${french.end} too` : "did not either") : went(french)}.`;

  const top = Math.max(6, ...[learner, french].flatMap((voice) => voice.words.flat()).map(Math.abs)) + 1;
  const drawing = (heights, isLast) => {
    let pen = "M";
    const line = heights.map((height, x) => {
      const point = height === null ? "" : `${pen} ${x} ${-height}`;
      pen = height === null ? "M" : "L";
      return point;
    }).join(" ");
    const dot = isLast ? `<path class="tip" d="M ${heights.length - 1} ${-heights.at(-1)} h 0"/>` : "";
    return `<svg viewBox="0 ${-top} ${heights.length - 1 || 1} ${2 * top}" preserveAspectRatio="none"><path class="middle" d="M 0 0 H ${heights.length - 1 || 1}"/><path d="${line}"/>${dot}</svg>`;
  };
  const row = (className, name, voice) => [element("span", "name", name), ...voice.words.map((heights, i) => {
    const cell = element("span", className);
    cell.innerHTML = drawing(heights, i === words.length - 1);
    return cell;
  })];
  const question = lessonPhrase.endsWith("?") ? "\u00a0?" : "";
  $("lines").style.gridTemplateColumns = `repeat(${words.length}, auto)`;
  $("lines").replaceChildren(...row("mine", "Your voice", learner), ...row("theirs", "French voice", french), ...words.map(({ text }, i) => {
    const word = element("span", "", text + (i === words.length - 1 ? question : ""));
    word.lang = "fr";
    return word;
  }));
}

function renderLesson(result) {
  $("lesson-result").hidden = $("star").hidden = true;
  drawMelody(result);
  $("practise").hidden = true;
  if (!lesson || lesson.situation) {
    const [tip] = result.tips;
    const help = tip && lessonAbout(tip, result.words.flatMap((word) => word.phones));
    if (help && result.score >= 25) {
      $("practise").replaceChildren("Practise it in the lesson ", link(help.title, address(help)));
      $("practise").hidden = false;
    }
  }
  if (!lesson) return;
  let text, replacesTip;
  [text, good, replacesTip] = judge(result);
  if (replacesTip) $("tips").replaceChildren();
  if (!good && result.score >= 70 && !lesson.sounds && !lesson.situation) $("score").textContent = "Nearly there, but no star yet";
  const { learner, french } = result.melody || {};
  let fell = false;
  if (text === lesson.praise && /^(?!où|qu|comment|combien|pourquoi).*\?$/i.test(lessonPhrase) && learner?.end === "down" && french.end === "up") {
    fell = true;
    $("score").textContent = "The sounds are right";
    text = "Now the melody. This question goes up at the end, and your voice went down. Listen, then try it once more.";
  }
  if (text && !good && result.starts_in_speech) text += CUT_NOTE;
  $("lesson-result").textContent = text;
  $("lesson-result").hidden = !text;
  const missedBefore = progress.lessons[lesson.id]?.missed === lessonPhrase;
  const isNew = !saidWell(lesson, lessonPhrase);
  if (lesson.situation) {
    if (good && isNew) save(({ lessons: saved }) => {
      const mine = saved[lesson.id] ??= {};
      if (!saidWell(lesson, lessonPhrase)) mine.said = [...(mine.said || []), lessonPhrase];
    });
    $("stars").textContent = saidOf(lesson);
    const phrase = element("span", "", lessonPhrase); // in the list it may be off the screen
    phrase.lang = "fr";
    const unclear = good && result.tips.length; // one wrong sound is good enough to go on, but say so next to the correction
    const tryAgain = `${saidWell(lesson, lessonPhrase) ? ":" : " has no ✓ yet."} Listen, then record it again.`;
    $("lesson-result").replaceChildren("“", phrase, "”", !good ? tryAgain : unclear ? ` ✓ Clear enough to count (${saidOf(lesson)}). To make it better:` : ` ✓ (${saidOf(lesson)})`);
    if (unclear) $("score").textContent = "Good, that counts";
    $("lesson-result").hidden = false;
    drawNewStar($("star"), 0, good && isNew && saidIn(lesson) === lesson.say.length ? `You have said all ${lesson.say.length} phrases well!` : "");
    if (good) $("step").querySelector("[aria-pressed=true]").className = "said";
    drawNext();
    return;
  }
  const stars = earn((mine) => {
    if (good && isNew) mine.said = [...(mine.said || []), lessonPhrase];
    if (!good) mine.missed = lessonPhrase;
    else if (missedBefore) delete mine.missed;
  });
  drawNewStar($("star"), stars, good && missedBefore && !text.startsWith("Nearly there") && (lesson.sounds || !result.tips.length) ? "You missed it before, and this time you got it." : "", fell ? " for the sounds" : "");
  if (stars && count(starsOf(lesson)) === stars) { // the first star lights the sign, which may be off the screen
    const sign = $("sign").cloneNode(true);
    sign.removeAttribute("id");
    sign.dataset.sign = sign.textContent; // drawn by the style sheet, so that it is not read aloud
    sign.textContent = "";
    $("star").prepend(sign);
  }
  if (good) $("step").querySelector("[aria-pressed=true]").className = "said";
  drawNext();
}

// --- Opening a page ----------------------------------------------------------

function openPage() {
  const back = history.state?.seen; // this page was open before, and the learner went back to it
  history.replaceState({ seen: true }, "");
  scrolled[opened] = scrollY;
  leave();
  good = false;
  lessonPhrase = "";
  const [, page, id, name] = location.hash.split("/");
  lesson = (page === "lesson" && byId(id)) || (page === "phrases" && situations.find((item) => item.id === id)) || null;
  const view = lesson ? "lesson" : ["phrases", "game", "check"].includes(page) ? page : "home";
  for (const section of document.querySelectorAll("main > section:not(#result)")) section.hidden = section.id !== view;
  document.body.classList.toggle("teaching", Boolean(lesson?.sounds));
  $("next").hidden = !lesson;
  load();
  if (view === "home") drawHome();
  if (view === "phrases") drawPhrases();
  if (view === "game") openGame();
  $("sign").hidden = $("steps").hidden = Boolean(lesson?.situation);
  if (lesson?.situation) openSituation();
  else if (lesson) openLesson(name);
  if (!lesson) $("record").classList.add("main");
  $("actions").hidden = !(view === "check" || (lesson && step === "Say"));
  for (const node of document.querySelectorAll("header nav a")) {
    if (node.hash === (["phrases", "check"].includes(page) ? `#/${page}` : "#/")) node.setAttribute("aria-current", view === "lesson" || view === "game" ? "true" : "page");
    else node.removeAttribute("aria-current");
  }
  refresh();

  const heading = $(view).querySelector("h1");
  document.title = `${lesson && !lesson.situation ? `${lesson.title}, ${step}` : heading.textContent} · French Pronunciation Coach`;
  const now = lesson ? lesson.id : view;
  if (opened === now) $("step").focus({ preventScroll: true });
  else if (opened) heading.focus({ preventScroll: true });
  if (opened) scrollTo(0, (back && !lesson && scrolled[now]) || 0);
  opened = now;
}

function showTongue() {
  load();
  $("tongue").value = progress.tongue || "";
  if ($("tongue").selectedIndex < 0) $("tongue").value = ""; // a language that is no longer offered
}

async function start() {
  try {
    let book;
    [lessons, meanings, book] = await Promise.all(["lessons", "meanings", "phrases"].map((name) => api(`${name}.json`, "json")));
    for (const [text, meaning] of book.flatMap(({ say }) => say)) meanings[text] = meaning;
    situations = book.map((item) => ({ ...item, situation: true, say: item.say.map(([text]) => text) }));
  } catch (error) {
    show(error.message, true);
    setTimeout(start, 1500);
    return;
  }
  showTongue();
  $("see").innerHTML = frontView(MOUTHS.y.lips) + sideView(MOUTHS.y);
  history.scrollRestoration = "manual"; // the browser would do it before the page is drawn
  addEventListener("hashchange", openPage);
  addEventListener("storage", () => { // changed in another tab
    showTongue();
    if (opened === "home") drawHome();
  });
  openPage();
}
start();
