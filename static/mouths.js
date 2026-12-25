// Pictures of the mouth for the lessons: the lips from the front, and the tongue from the side.

// Half the width of the lips, their height above and below the corners, the same for the opening, and how round the corners are.
const LIPS = {
  round: { outer: [23, 20, 21], inner: [8, 6, 7], corners: 0.6 },
  spread: { outer: [47, 13, 17], inner: [36, 3, 6], corners: 0 },
  "slightly spread": { outer: [45, 15, 20], inner: [33, 5, 9], corners: 0.05 },
  "half-open": { outer: [42, 17, 22], inner: [30, 7, 11], corners: 0.15 },
  open: { outer: [39, 21, 29], inner: [28, 11, 19], corners: 0.3 },
  closed: { outer: [40, 14, 16], inner: [37, 0.7, 0.7], corners: 0 },
  "pushed forward": { outer: [28, 23, 25], inner: [17, 8, 9], corners: 0.6 },
  "the bottom one touches the top teeth": { outer: [42, 15, 13], inner: [31, 7, 3], corners: 0.05, bite: true },
  "open, round": { outer: [28, 23, 26], inner: [15, 12, 15], corners: 0.6 },
};

// lips: a shape above, or none when they do not matter. jaw: how far it drops. nose: air also goes through the nose.
// top: points along the top of the tongue, from the tip to the root, seen from the side with the face to the left.
const MOUTHS = {
  i: { lips: "spread", jaw: 0, top: [[69, 91], [81, 70], [101, 59], [126, 75], [146, 111]], tongue: "high, at the front" },
  y: { lips: "round", jaw: 0, top: [[69, 91], [81, 70], [101, 59], [126, 75], [146, 111]], tongue: "high, at the front" },
  u: { lips: "round", jaw: 1, top: [[86, 101], [102, 91], [126, 67], [144, 76], [156, 110]], tongue: "high, at the back" },
  e: { lips: "spread", jaw: 4, top: [[69, 95], [83, 80], [103, 74], [127, 86], [147, 114]], tongue: "quite high, at the front" },
  "ø": { lips: "round", jaw: 4, top: [[69, 95], [83, 80], [103, 74], [127, 86], [147, 114]], tongue: "quite high, at the front" },
  "ɛ": { lips: "half-open", jaw: 10, top: [[69, 101], [84, 90], [104, 85], [128, 94], [149, 117]], tongue: "quite low, at the front" },
  "œ": { lips: "open, round", jaw: 10, top: [[69, 101], [84, 90], [104, 85], [128, 94], [149, 117]], tongue: "quite low, at the front" },
  a: { lips: "open", jaw: 17, top: [[70, 110], [88, 104], [110, 101], [132, 104], [152, 120]], tongue: "low" },
  o: { lips: "round", jaw: 5, top: [[84, 104], [99, 95], [120, 80], [140, 85], [155, 112]], tongue: "quite high, at the back" },
  "ɔ": { lips: "open, round", jaw: 11, top: [[82, 109], [98, 102], [120, 91], [141, 93], [156, 115]], tongue: "quite low, at the back" },
  "ɑ̃": { lips: "open", jaw: 15, nose: "also through the nose", top: [[82, 112], [98, 108], [120, 102], [142, 101], [158, 119]], tongue: "low, at the back" },
  "ɔ̃": { lips: "round", jaw: 5, nose: "also through the nose", top: [[84, 104], [99, 96], [120, 84], [141, 88], [156, 113]], tongue: "quite high, at the back" },
  "ɛ̃": { lips: "slightly spread", jaw: 11, nose: "also through the nose", top: [[69, 102], [84, 92], [104, 88], [128, 96], [150, 117]], tongue: "quite low, at the front" },
  "ʁ": { lips: "", jaw: 7, top: [[70, 102], [90, 99], [118, 91], [145, 81], [163, 108]], tongue: "the back goes up, the tip stays down" },
  t: { lips: "", jaw: 2, top: [[64, 78], [76, 78], [98, 86], [126, 91], [149, 115]], tongue: "the tip touches the top teeth" },
  "ɲ": { lips: "", jaw: 3, nose: "only through the nose", top: [[69, 95], [79, 70], [98, 48], [120, 54], [147, 110]], tongue: "the middle presses the top of the mouth" },
  p: { lips: "closed", jaw: 2, top: [[69, 98], [84, 89], [104, 83], [128, 91], [149, 115]], tongue: "relaxed" },
  f: { lips: "the bottom one touches the top teeth", jaw: 4, top: [[72, 102], [87, 92], [106, 86], [129, 93], [149, 116]], tongue: "relaxed" },
  "ʃ": { lips: "pushed forward", jaw: 2, top: [[70, 88], [77, 73], [90, 63], [112, 68], [134, 85], [150, 113]], tongue: "close to the top of the mouth, without touching it" },
  k: { lips: "", jaw: 5, top: [[72, 101], [90, 96], [111, 77], [128, 53], [143, 60], [157, 108]], tongue: "the back touches the top of the mouth" },
};

function mouth(word, sound) {
  const { lips, tongue, nose } = MOUTHS[sound];
  const figure = element("figure");
  figure.innerHTML = (lips && frontView(lips)) + sideView(sound);
  const caption = element("figcaption");
  const real = lessons.some((item) => item.real?.flat().includes(word));
  const name = button(word, () => (real ? realVoice(word) : say(word, true)), `word-button ${real ? "clip" : "sound"}`);
  name.lang = "fr";
  caption.append(name, ...(lips ? [element("span", "", `Lips: ${lips}`)] : []), element("span", "", `Tongue: ${tongue}`),
    ...(nose ? [element("span", "", `Air: ${nose}`)] : []));
  figure.append(caption);
  return figure;
}

// The edge of the lips or of the opening, from the left corner over the top and back below. "bow" is the dip in the upper lip.
function mouthEdge([w, up, down], corners, bow) {
  return `M ${-w} 0 C ${-w} ${-up * corners}, ${-w * 0.42} ${-up * (1 + bow / 2)}, ${-w * 0.2} ${-up}
    Q 0 ${-up * (1 - bow)}, ${w * 0.2} ${-up} C ${w * 0.42} ${-up * (1 + bow / 2)}, ${w} ${-up * corners}, ${w} 0
    C ${w} ${down * corners}, ${w * 0.6} ${down}, 0 ${down} C ${-w * 0.6} ${down}, ${-w} ${down * corners}, ${-w} 0 Z`;
}

function frontView(shape) {
  const { outer, inner, corners, bite } = LIPS[shape];
  const [w, up, down] = inner;
  const edge = mouthEdge(outer, corners, 0.28);
  const id = shape.replace(/\W/g, "");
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
  </svg>`;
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

function sideView(sound) {
  const { lips, jaw: j, top: tongue, nose } = MOUTHS[sound];
  const bite = LIPS[lips]?.bite;
  const out = lips.includes("round") || lips === "pushed forward" ? 12 : lips === "spread" ? 1 : 3; // how far the lips are pushed forward
  const gap = lips === "closed" ? (7 + j) / 2 : lips === "round" ? 3 : 0; // round lips are nearly closed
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
  <text x="${Math.min(Math.max(tongue[2][0] - 2, 106), 118)}" y="${Math.max(tongue[2][1] + 30, 116)}">tongue</text></svg>`;
}
