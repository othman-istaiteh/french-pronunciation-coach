// Pictures of the mouth for the lessons: the lips from the front, and the tongue from the side.

// Half the width of the lips, their height above and below the corners, the same for the opening, and how round the corners are.
const LIPS = {
  "a small circle": { outer: [21, 18, 19], inner: [6, 4, 5], corners: 0.6 },
  round: { outer: [24, 20, 22], inner: [10, 7, 9], corners: 0.6 },
  spread: { outer: [47, 13, 17], inner: [36, 3, 6], corners: 0 },
  "spread, a little open": { outer: [45, 15, 20], inner: [34, 5, 9], corners: 0.03 },
  "slightly spread": { outer: [44, 18, 24], inner: [32, 8, 13], corners: 0.08 },
  "slightly open": { outer: [39, 15, 19], inner: [27, 4, 7], corners: 0.1 },
  "more open": { outer: [42, 17, 22], inner: [30, 7, 11], corners: 0.15 },
  open: { outer: [39, 21, 29], inner: [28, 11, 19], corners: 0.3 },
  closed: { outer: [40, 14, 16], inner: [37, 0.7, 0.7], corners: 0 },
  "pushed forward": { outer: [28, 23, 25], inner: [17, 8, 9], corners: 0.6 },
  "the bottom one touches the top teeth": { outer: [42, 15, 13], inner: [31, 7, 3], corners: 0.05, bite: true },
  "open, relaxed": { outer: [35, 22, 29], inner: [23, 12, 19], corners: 0.4 },
  "open, round": { outer: [28, 23, 26], inner: [15, 12, 15], corners: 0.6 },
};

// lips: a shape above, or none when they do not matter. jaw: how far it drops.
// top: points along the top of the tongue, from the tip to the root, seen from the side with the face to the left.
// ring: the point that matters, with onLips when the lips make the sound. arrows: the ways out for the air that are drawn.
const MOUTHS = {
  i: { lips: "spread", jaw: 0, top: [[69, 91], [81, 70], [101, 59], [126, 75], [146, 111]], tongue: "high, at the front" },
  y: { lips: "a small circle", jaw: 0, top: [[69, 91], [81, 70], [101, 59], [126, 75], [146, 111]], tongue: "high, at the front" },
  u: { lips: "a small circle", jaw: 1, top: [[86, 101], [102, 91], [127, 64], [144, 74], [156, 110]], tongue: "high, at the back" },
  e: { lips: "spread, a little open", jaw: 4, top: [[69, 95], [83, 80], [103, 73], [127, 86], [147, 114]], tongue: "a little above the middle, at the front" },
  "ø": { lips: "round", jaw: 4, top: [[69, 95], [83, 80], [103, 73], [127, 86], [147, 114]], tongue: "a little above the middle, at the front" },
  "ɛ": { lips: "more open", jaw: 11, top: [[69, 102], [84, 92], [104, 87], [128, 96], [149, 118]], tongue: "a little below the middle, at the front" },
  "œ": { lips: "open, round", jaw: 11, top: [[69, 102], [84, 92], [104, 87], [128, 96], [149, 118]], tongue: "a little below the middle, at the front" },
  a: { lips: "open", jaw: 17, top: [[70, 110], [88, 104], [110, 101], [132, 104], [152, 120]], tongue: "low" },
  o: { lips: "round", jaw: 5, top: [[84, 104], [99, 95], [120, 80], [140, 85], [155, 112]], tongue: "a little above the middle, at the back" },
  "ɔ": { lips: "open, round", jaw: 11, top: [[82, 109], [98, 102], [120, 91], [141, 93], [156, 115]], tongue: "a little below the middle, at the back" },
  "ɑ̃": { lips: "open, relaxed", jaw: 16, top: [[86, 115], [100, 113], [122, 106], [146, 99], [163, 118]], tongue: "low, at the back" },
  "ɔ̃": { lips: "round", jaw: 5, top: [[84, 104], [99, 96], [120, 84], [141, 89], [157, 113]], tongue: "a little above the middle, at the back" },
  "ɛ̃": { lips: "slightly spread", jaw: 13, top: [[70, 105], [86, 97], [107, 92], [131, 98], [153, 118]], tongue: "a little below the middle, at the front" },
  "ʁ": { lips: "", jaw: 7, top: [[70, 102], [90, 100], [118, 93], [144, 84], [166, 107]], tongue: "the very back almost touches, farther back than for “k”, the tip stays down", ring: [156, 89], air: "flows out", throat: "buzzes" },
  t: { lips: "", jaw: 2, top: [[64, 80], [70, 70], [96, 79], [126, 87], [149, 115]], tongue: "the tip touches the back of the top teeth", ring: [66, 76], throat: "no buzz" },
  l: { lips: "slightly open", jaw: 5, top: [[64, 77], [70, 70], [92, 84], [126, 89], [149, 115]], tongue: "the tip touches the back of the top teeth", ring: [67, 75], air: "flows out at the sides of the tongue", throat: "buzzes" },
  s: { lips: "slightly open", jaw: 1, top: [[69, 92], [73, 76], [96, 78], [126, 86], [149, 114]], tongue: "the front almost touches the top of the mouth, just behind the top teeth", ring: [70, 74], air: "flows out", throat: "no buzz" },
  "ʃ": { lips: "pushed forward", jaw: 2, top: [[80, 86], [82, 70], [95, 56.5], [115, 65], [150, 113]], tongue: "almost touches the top, farther back than for “s”", ring: [89, 60], air: "flows out", throat: "no buzz" },
  "ɲ": { lips: "slightly open", jaw: 3, top: [[69, 95], [79, 70], [98, 48], [120, 54], [147, 110]], tongue: "the middle presses the top of the mouth", ring: [105, 52], throat: "buzzes" },
  k: { lips: "", jaw: 5, top: [[72, 101], [90, 96], [111, 77], [128, 53], [143, 60], [157, 108]], tongue: "the back touches the top of the mouth", ring: [135, 57], throat: "no buzz" },
  p: { lips: "closed", jaw: 2, top: [[69, 98], [84, 89], [104, 83], [128, 91], [149, 115]], tongue: "relaxed", ring: [50, 81], onLips: true, throat: "no buzz" },
  f: { lips: "the bottom one touches the top teeth", jaw: 4, top: [[72, 102], [87, 92], [106, 86], [129, 93], [149, 116]], tongue: "relaxed", ring: [57, 83], onLips: true, air: "flows out", throat: "no buzz" },
  j: { lips: "spread", jaw: 0, top: [[69, 92], [80, 67], [101, 53.5], [126, 70], [146, 110]], tongue: "very high, the tip stays down" },
};

for (const sound of ["ɑ̃", "ɔ̃", "ɛ̃"]) Object.assign(MOUTHS[sound], { air: "through the nose and the mouth", arrows: ["nose", "mouth"] });
for (const sound of ["ʁ", "s", "ʃ", "f"]) MOUTHS[sound].arrows = ["mouth"];
const nasal = { air: "only through the nose", arrows: ["nose"], throat: "buzzes" };
Object.assign(MOUTHS["ɲ"], nasal);
MOUTHS.n = { ...MOUTHS.t, lips: "slightly open", ...nasal };
MOUTHS["n after a vowel"] = { ...MOUTHS.n, throat: "" }; // beside vowels, which show no buzz either
MOUTHS.m = { ...MOUTHS.p, ...nasal };
const voiced = { d: "t", b: "p", g: "k", v: "f", z: "s", "ʒ": "ʃ" };
for (const [sound, partner] of Object.entries(voiced)) MOUTHS[sound] = { ...MOUTHS[partner], throat: "buzzes" };
MOUTHS.w = MOUTHS.u;
MOUTHS["ɥ"] = MOUTHS.y;
MOUTHS["ʁ after t"] = { ...MOUTHS["ʁ"], arrows: [], throat: "almost no buzz" };
MOUTHS["a without the nose"] = { ...MOUTHS.a, air: "only through the mouth", arrows: ["mouth"] };

// From one sound to the next. arrows: from x, y to x, y, seen from the side. lips: the same from the front.
const MOVES = {
  "w→a": { text: "the lips open and the tongue drops", arrows: [[129, 67, 122, 94]], lips: [[0, -5, 0, -20], [0, 7, 0, 27]] },
  "ɥ→i": { text: "the lips spread, the tongue stays", arrows: [], lips: [[-25, 0, -45, 0], [25, 0, 45, 0]] },
  "i→j": { text: "the middle of the tongue goes even higher", arrows: [[101, 78, 101, 54]] },
  "t→ʁ after t": { text: "the tip drops and the back goes up, with no vowel between", arrows: [[70, 76, 76, 96], [130, 106, 143, 90]] },
};

// In lessons.json "[ch]ant" marks the letters that make the sound. "w…" is the start of a movement, and "w→a" its end.
function mouth(marked, sounds) {
  const word = marked.replace(/[[\]]/g, "");
  const letters = marked.match(/\[(.+)\]/)[1];
  const move = MOVES[sounds];
  const [from, to] = move ? sounds.split("→") : [null, sounds.replace("…", "")];
  const { lips, tongue, air, throat, ring, onLips } = MOUTHS[to];
  const figure = element("figure");
  figure.innerHTML = (lips && frontView(lips, move?.lips && MOUTHS[from].lips, move?.lips)) + sideView(MOUTHS[to], move && MOUTHS[from], move?.arrows);
  const caption = element("figcaption");
  const real = lessons.some((item) => item.real?.flat().includes(word));
  const name = button(word, () => (real ? realVoice(word) : say(word, "slow")), `word-button ${real ? "clip" : "sound"}`);
  name.lang = "fr";
  const line = (label, text, marked) => (text ? [element("span", marked ? "ringed" : "", `${label}: ${text}`)] : []);
  caption.append(move ? "Then " : sounds.endsWith("…") ? "First " : "", `“${letters}” in `, name,
    ...(move ? line("Move", move.text, ring) : [...line("Lips", lips, onLips), ...line("Tongue", tongue, ring && !onLips), ...line("Air", air)]),
    ...line("Throat", throat), ...(move ? line("Dashed line", "where it was before") : []));
  figure.append(caption);
  return figure;
}

// The edge of the lips or of the opening, from the left corner over the top and back below. "bow" is the dip in the upper lip.
function mouthEdge([w, up, down], corners, bow) {
  return `M ${-w} 0 C ${-w} ${-up * corners}, ${-w * 0.42} ${-up * (1 + bow / 2)}, ${-w * 0.2} ${-up}
    Q 0 ${-up * (1 - bow)}, ${w * 0.2} ${-up} C ${w * 0.42} ${-up * (1 + bow / 2)}, ${w} ${-up * corners}, ${w} 0
    C ${w} ${down * corners}, ${w * 0.6} ${down}, 0 ${down} C ${-w * 0.6} ${down}, ${-w} ${down * corners}, ${-w} 0 Z`;
}

let views = 0; // two drawings with the same id would share their clip paths, also when one of them is hidden

// before: the lips a moment ago, drawn as a dashed line.
function frontView(shape, before, moves = []) {
  const old = before && mouthEdge(LIPS[before].outer, LIPS[before].corners, 0.28);
  const { outer, inner, corners, bite } = LIPS[shape];
  const [w, up, down] = inner;
  const edge = mouthEdge(outer, corners, 0.28);
  const id = `mouth-${++views}`;
  const shine = (down + outer[2]) / 2;
  const teeth = bite ? down - 2 : 0.18 * (up + down) - up;
  return `<svg viewBox="-60 -32 120 66" aria-hidden="true">
    <clipPath id="${id}-top"><rect x="-60" y="-40" width="120" height="40"/></clipPath>
    <clipPath id="${id}-opening"><path d="${mouthEdge(inner, corners, 0.1)}"/></clipPath>
    <path class="lips" d="${edge}"/>
    <path class="upper-lip" clip-path="url(#${id}-top)" d="${edge}"/>
    <path class="shine" d="M ${-outer[0] * 0.38} ${shine} Q 0 ${shine + 3.5}, ${outer[0] * 0.38} ${shine}"/>
    <g clip-path="url(#${id}-opening)">
      <rect class="opening" x="-60" y="-40" width="120" height="80"/>
      <ellipse class="tongue" cy="${down + 3}" rx="${w * 0.72}" ry="${(up + down) * 0.42}"/>
      <path class="teeth" d="M ${-w} ${-up - 2} H ${w} V ${teeth} Q 0 ${teeth + (up + down) * 0.32}, ${-w} ${teeth} Z"/>
    </g>
    ${before ? `<path class="before-edge" d="${old}"/><path class="before" d="${old}"/>${moves.map((move) => arrow(...move)).join("")}` : ""}
  </svg>`;
}

function arrow(x1, y1, x2, y2) {
  const turn = Math.atan2(y2 - y1, x2 - x1) * 180 / Math.PI;
  const d = `M ${-Math.hypot(x2 - x1, y2 - y1)} 0 H -1 M -8 -6 L 0 0 L -8 6`;
  return `<g transform="translate(${x2} ${y2}) rotate(${turn})"><path class="arrow-edge" d="${d}"/><path class="arrow" d="${d}"/></g>`;
}

// A smooth line through the points.
function curve(points) {
  let d = "";
  for (let i = 0; i < points.length - 1; i++) {
    const [a, b, c, e] = [points[i - 1] || points[i], points[i], points[i + 1], points[i + 2] || points[i + 1]];
    d += ` C ${b[0] + (c[0] - a[0]) / 6} ${b[1] + (c[1] - a[1]) / 6}, ${c[0] - (e[0] - b[0]) / 6} ${c[1] - (e[1] - b[1]) / 6}, ${c[0]} ${c[1]}`;
  }
  return d;
}

// before: the mouth a moment ago. Its tongue is drawn as a dashed line.
function sideView({ lips, jaw: j, top: tongue, ring, throat, arrows = [] }, before, moves = []) {
  const nose = arrows.includes("nose");
  const bite = LIPS[lips]?.bite;
  const out = /round|circle|forward/.test(lips) ? 12 : lips.startsWith("spread") ? 1 : 3; // how far the lips are pushed forward
  const gap = lips === "closed" ? (7 + j) / 2 : lips === "a small circle" ? 1 : lips === "round" ? 2 : 0; // round lips are nearly closed
  const X = 50 - out, upper = bite ? 75 : 78 + gap;
  const L = bite ? X + 7 : X, low = bite ? 84 : 85 + j - gap; // the lower lip, which goes under the top teeth for "f"
  const root = tongue.at(-1);
  const body = [...tongue, [root[0], 136], [root[0] - 14, 148]];
  return `<svg class="side" viewBox="14 14 182 158" aria-hidden="true">
  <path class="skin" d="M 62 0 C 58 14, 50 22, 38 36 C 30 45, 24 50, 26 56 C 28 61, 36 60, 44 60 C 45 64, 44 68, ${X + 2} ${upper - 9} C ${X - 5} ${upper - 5}, ${X - 4} ${upper}, ${X + 3} ${upper} L 62 ${upper + 2} L 62 ${low - 2} L ${L + 5} ${low} C ${L - 3} ${low}, ${L - 3} ${low + 8}, ${L + 5} ${low + 11} C 52 ${low + 16}, 49 ${low + 20}, 44 ${low + 27} C 40 ${low + 42}, 50 ${low + 52}, 64 ${low + 54} C 80 ${low + 57}, 88 162, 90 172 L 196 172 L 196 0 Z"/>
  <path class="hole" d="M 32 56 C 40 46, 48 34, 66 28 C 100 20, 150 22, 168 40 C 176 56, 176 80, 176 100 L 176 172 L 146 172 C 150 160, 146 150, 130 144 L 100 ${132 + j / 2} L 70 ${114 + j} L 58 ${88 + j} L ${L} ${low} L ${X} ${upper} L 58 76 L 66 71 C 72 60, 86 52, 104 51 C 122 51, 134 54, 142 58 L 142 48 C 110 42, 70 46, 44 58 Z"/>
  <path class="tongue" d="M ${tongue[0]} ${curve(body)} C 116 ${150 + j / 4}, 84 ${132 + j / 2}, 70 ${116 + j} C 66 ${112 + j}, ${tongue[0][0] - 7} ${tongue[0][1] + 6}, ${tongue[0]} Z"/>
  <path class="palate" d="M 44 59 C 70 46, 112 42, 142 47 ${nose ? "C 158 56, 163 74, 160 93 C 157 97, 152 95, 152 90 C 151 74, 146 64, 136 59" : "C 156 48, 168 50, 176 58 C 177 66, 168 68, 163 68 C 162 76, 161 82, 159 86 C 156 89, 152 87, 153 82 C 153 72, 150 62, 136 57"} C 120 50, 98 49, 84 55 C 74 60, 69 67, 65 74 L 56 73 Z"/>
  <path class="teeth" d="M 56 71 L 65 71 C 65 78, 62 83, 59 84 C 57 82, 56 76, 56 71 Z"/>
  <path class="teeth" d="M 57 ${101 + j} L 66 ${101 + j} C 66 ${94 + j}, 64 ${89 + j}, 61 ${87 + j} C 58 ${89 + j}, 57 ${95 + j}, 57 ${101 + j} Z"/>
  <path class="lips" d="M ${X + 3} ${upper - 10} C ${X - 6} ${upper - 6}, ${X - 5} ${upper + 1}, ${X + 3} ${upper + 1} C ${X + 7} ${upper + 1}, 55 ${upper}, 55 ${upper - 5} C 54 ${upper - 9}, ${X + 7} ${upper - 10}, ${X + 3} ${upper - 10} Z"/>
  <path class="lips" d="M ${L + 5} ${low - 1} C ${L - 4} ${low - 1}, ${L - 4} ${low + 8}, ${L + 5} ${low + 11} C ${L + 9} ${low + 12}, ${L - X + 57} ${low + 10}, ${L - X + 57} ${low + 5} C ${L - X + 57} ${low}, ${L + 9} ${low - 1}, ${L + 5} ${low - 1} Z"/>
  ${nose ? '<path class="air" d="M 168 118 C 172 84, 172 52, 156 38 C 126 28, 82 30, 58 42 L 34 60"/><path class="air-tip" d="M 26 67 L 30 54 L 39 62 Z"/>' : ""}
  ${arrows.includes("mouth") ? `<path class="air" d="${mouthAir(tongue, X, (upper + low) / 2)}"/><path class="air-tip" d="M ${Math.max(X - 25, 17)} ${(upper + low) / 2} l 11 -7 v 14 Z"/>` : ""}
  ${before ? `<path class="before" d="M ${before.top[0]} ${curve(before.top)}"/>` : ""}
  <text x="${Math.min(Math.max(tongue[2][0] - 2, 106), 118)}" y="${Math.max(tongue[2][1] + 30, 116)}">tongue</text>
  ${ring ? `<circle class="ring-edge" cx="${ring[0]}" cy="${ring[1]}" r="11"/><circle class="ring" cx="${ring[0]}" cy="${ring[1]}" r="11"/>` : ""}
  ${moves.map((move) => arrow(...move)).join("")}
  ${throat === "buzzes" ? '<path class="buzz" d="M 77 150 q -5 6 -1 13 M 67 147 q -8 9 -1 19 M 57 144 q -11 12 -2 25"/>' : ""}</svg>`;
}

// The way of the air over the tongue and between the lips.
function mouthAir(tongue, x, y) {
  const over = tongue.slice(1).reverse().map(([a, b]) => [a, b - 6]);
  return `M 170 128 ${curve([[170, 128], ...over, [62, y], [x - 14, y]])}`;
}
