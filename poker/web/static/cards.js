/**
 * Crisp inline SVG vector playing card renderer for all 52 cards.
 * Supports classic 2-color and tournament 4-color decks.
 */

const SUIT_PATHS = {
  "♠": "M0,-10 C2,-6 9,-2 9,3 C9,7 5.5,9 2.5,7.5 C1.5,7 1,6.3 0.7,5.8 L2.6,10.5 L-2.6,10.5 L-0.7,5.8 C-1,6.3 -1.5,7 -2.5,7.5 C-5.5,9 -9,7 -9,3 C-9,-2 -2,-6 0,-10 Z",
  "♥": "M0,9.5 C-1.5,7.5 -9.5,2.5 -9.5,-3 C-9.5,-7 -6.5,-9.5 -3.3,-9.5 C-1.2,-9.5 0,-8 0,-6.6 C0,-8 1.2,-9.5 3.3,-9.5 C6.5,-9.5 9.5,-7 9.5,-3 C9.5,2.5 1.5,7.5 0,9.5 Z",
  "♦": "M0,-10.2 L8.2,0 L0,10.2 L-8.2,0 Z",
  "♣": "M0,-9.5 C2.8,-9.5 4.8,-7.5 4.8,-4.9 C4.8,-3.5 4.1,-2.3 3.1,-1.5 C4.2,-2 5.4,-2.1 6.5,-1.5 C8.6,-0.3 9.4,2.4 8.2,4.5 C7,6.6 4.3,7.3 2.2,6.1 C1.6,5.8 1.1,5.3 0.8,4.7 L2.5,10.2 L-2.5,10.2 L-0.8,4.7 C-1.1,5.3 -1.6,5.8 -2.2,6.1 C-4.3,7.3 -7,6.6 -8.2,4.5 C-9.4,2.4 -8.6,-0.3 -6.5,-1.5 C-5.4,-2.1 -4.2,-2 -3.1,-1.5 C-4.1,-2.3 -4.8,-3.5 -4.8,-4.9 C-4.8,-7.5 -2.8,-9.5 0,-9.5 Z",
};

const PIP_LAYOUTS = {
  "2": [[50, 32, false], [50, 108, true]],
  "3": [[50, 30, false], [50, 70, false], [50, 110, true]],
  "4": [[34, 32, false], [66, 32, false], [34, 108, true], [66, 108, true]],
  "5": [[34, 32, false], [66, 32, false], [50, 70, false], [34, 108, true], [66, 108, true]],
  "6": [[34, 30, false], [66, 30, false], [34, 70, false], [66, 70, false], [34, 110, true], [66, 110, true]],
  "7": [[34, 30, false], [66, 30, false], [50, 50, false], [34, 70, false], [66, 70, false], [34, 110, true], [66, 110, true]],
  "8": [[34, 30, false], [66, 30, false], [50, 50, false], [34, 70, false], [66, 70, false], [50, 90, true], [34, 110, true], [66, 110, true]],
  "9": [[34, 28, false], [66, 28, false], [34, 56, false], [66, 56, false], [50, 70, false], [34, 84, true], [66, 84, true], [34, 112, true], [66, 112, true]],
  "T": [[34, 28, false], [66, 28, false], [50, 42, false], [34, 56, false], [66, 56, false], [34, 84, true], [66, 84, true], [50, 98, true], [34, 112, true], [66, 112, true]],
};

function getSuitColor(suit, fourColor) {
  if (fourColor) {
    if (suit === "♥") return "#c82333";
    if (suit === "♦") return "#1b62c6";
    if (suit === "♣") return "#1b873f";
    return "#1a1d24";
  }
  return suit === "♥" || suit === "♦" ? "#c82333" : "#1a1d24";
}

function renderCenterArt(rank, suit, color) {
  const path = SUIT_PATHS[suit] || SUIT_PATHS["♠"];

  if (rank === "A") {
    const scale = suit === "♠" ? 2.15 : 1.9;
    return `
      <g transform="translate(50, 70)">
        ${suit === "♠" ? `<circle cx="0" cy="0" r="24" fill="none" stroke="${color}" stroke-opacity="0.14" stroke-width="1.2" stroke-dasharray="3 2"/>` : ""}
        <path d="${path}" fill="${color}" transform="scale(${scale})"/>
      </g>
    `;
  }

  if (rank === "J" || rank === "Q" || rank === "K") {
    const crown =
      rank === "K"
        ? `<path d="M37,48 L41,37 L46,44 L50,35 L54,44 L59,37 L63,48 Z" fill="#d9a93d" stroke="${color}" stroke-width="1"/>`
        : rank === "Q"
        ? `<path d="M38,48 L41,39 L46,45 L50,37 L54,45 L59,39 L62,48 Z" fill="#d9a93d" stroke="${color}" stroke-width="1"/>
           <circle cx="50" cy="35" r="1.8" fill="#d9a93d"/>`
        : `<path d="M40,48 L44,39 L50,44 L56,39 L60,48 Z" fill="#d9a93d" stroke="${color}" stroke-width="1"/>`;

    return `
      <rect x="24" y="25" width="52" height="90" rx="4" fill="${color}" fill-opacity="0.06" stroke="#d4af57" stroke-width="1.2"/>
      <rect x="27" y="28" width="46" height="84" rx="2.5" fill="none" stroke="${color}" stroke-opacity="0.22" stroke-width="0.8"/>
      ${crown}
      <g transform="translate(50, 72) scale(1.35)">
        <path d="${path}" fill="${color}"/>
      </g>
      <text x="50" y="104" text-anchor="middle" font-family="Georgia, serif" font-size="16" font-weight="700" fill="${color}" opacity="0.85">${rank}</text>
    `;
  }

  const pips = PIP_LAYOUTS[rank] || [];
  return pips
    .map(([x, y, flip]) => {
      const rot = flip ? " rotate(180)" : "";
      return `<g transform="translate(${x}, ${y})${rot} scale(0.88)"><path d="${path}" fill="${color}"/></g>`;
    })
    .join("");
}

export function renderCardSVG(cardStr, { fourColor = false, extraClass = "" } = {}) {
  if (!cardStr || cardStr.length < 2) {
    return renderCardBack({ extraClass });
  }
  const rank = cardStr[0];
  const suit = cardStr.slice(1);
  const displayRank = rank === "T" ? "10" : rank;
  const color = getSuitColor(suit, fourColor);
  const suitPath = SUIT_PATHS[suit] || SUIT_PATHS["♠"];
  const rankFontSize = displayRank === "10" ? 14 : 16;

  return `
    <div class="playing-card ${extraClass}" data-card="${cardStr}" aria-label="${displayRank}${suit}">
      <svg viewBox="0 0 100 140" xmlns="http://www.w3.org/2000/svg" role="img">
        <defs>
          <linearGradient id="cardFace" x1="0" y1="0" x2="0" y2="1">
            <stop offset="0%" stop-color="#ffffff"/>
            <stop offset="100%" stop-color="#f3f1ea"/>
          </linearGradient>
        </defs>
        <rect x="1" y="1" width="98" height="138" rx="9" fill="url(#cardFace)" stroke="#cfc9bc" stroke-width="1.5"/>
        <!-- Top-left index -->
        <text x="13" y="21" text-anchor="middle" font-family="system-ui, -apple-system, sans-serif"
              font-size="${rankFontSize}" font-weight="800" fill="${color}" letter-spacing="-0.5">${displayRank}</text>
        <g transform="translate(13, 32) scale(0.55)">
          <path d="${suitPath}" fill="${color}"/>
        </g>
        <!-- Bottom-right index -->
        <g transform="rotate(180, 50, 70)">
          <text x="13" y="21" text-anchor="middle" font-family="system-ui, -apple-system, sans-serif"
                font-size="${rankFontSize}" font-weight="800" fill="${color}" letter-spacing="-0.5">${displayRank}</text>
          <g transform="translate(13, 32) scale(0.55)">
            <path d="${suitPath}" fill="${color}"/>
          </g>
        </g>
        ${renderCenterArt(rank, suit, color)}
      </svg>
    </div>
  `;
}

export function renderCardBack({ extraClass = "" } = {}) {
  return `
    <div class="playing-card card-back ${extraClass}" aria-label="Hidden card">
      <img src="/static/assets/card-back.svg" alt="" draggable="false"/>
    </div>
  `;
}
