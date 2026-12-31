/**
 * Crisp inline SVG vector playing card renderer for all 52 cards.
 * Supports 4 per-table deck styles ("classic", "vintage", "modern", "noir")
 * and an independent per-table 4-color tournament option.
 */

export const CARD_STYLES = [
  { id: "classic", label: "Classic Casino" },
  { id: "vintage", label: "Vintage Parchment" },
  { id: "modern", label: "Modern Jumbo" },
  { id: "noir", label: "Noir Gold" },
];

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

function getSuitColor(suit, fourColor, style) {
  if (style === "noir") {
    if (fourColor) {
      if (suit === "♥") return "#fb5865";
      if (suit === "♦") return "#58a6ff";
      if (suit === "♣") return "#3ddc84";
      return "#f0e6cc";
    }
    return suit === "♥" || suit === "♦" ? "#fb5865" : "#f0e6cc";
  }

  if (fourColor) {
    if (suit === "♥") return "#c82333";
    if (suit === "♦") return "#1b62c6";
    if (suit === "♣") return "#1b873f";
    return "#1a1d24";
  }
  if (style === "vintage") {
    return suit === "♥" || suit === "♦" ? "#9e2328" : "#221e1a";
  }
  return suit === "♥" || suit === "♦" ? "#c82333" : "#1a1d24";
}

function getCardTheme(style) {
  if (style === "vintage") {
    return {
      bgTop: "#fbf3e0",
      bgBottom: "#ecddc0",
      stroke: "#bfa980",
      innerBorder: `<rect x="6" y="6" width="88" height="128" rx="6" fill="none" stroke="#c5ad7e" stroke-opacity="0.55" stroke-width="1"/>`,
      font: "Georgia, 'Times New Roman', serif",
      crownColor: "#b8872a",
    };
  }
  if (style === "noir") {
    return {
      bgTop: "#222733",
      bgBottom: "#141821",
      stroke: "#d4af57",
      innerBorder: `<rect x="5" y="5" width="90" height="130" rx="6.5" fill="none" stroke="#d4af57" stroke-opacity="0.3" stroke-width="0.9"/>`,
      font: "system-ui, -apple-system, sans-serif",
      crownColor: "#e8c468",
    };
  }
  if (style === "modern") {
    return {
      bgTop: "#ffffff",
      bgBottom: "#f5f7fa",
      stroke: "#cbd5e1",
      innerBorder: "",
      font: "system-ui, -apple-system, sans-serif",
      crownColor: "#d9a93d",
    };
  }
  // classic
  return {
    bgTop: "#ffffff",
    bgBottom: "#f3f1ea",
    stroke: "#cfc9bc",
    innerBorder: "",
    font: "system-ui, -apple-system, sans-serif",
    crownColor: "#d9a93d",
  };
}

function renderCenterArt(rank, suit, color, style, theme) {
  const path = SUIT_PATHS[suit] || SUIT_PATHS["♠"];

  if (style === "modern") {
    // Jumbo high-readability tournament center emblem
    return `
      <g transform="translate(56, 82) scale(2.55)">
        <path d="${path}" fill="${color}"/>
      </g>
    `;
  }

  if (rank === "A") {
    const scale = suit === "♠" ? 2.15 : 1.9;
    return `
      <g transform="translate(50, 70)">
        ${suit === "♠" ? `<circle cx="0" cy="0" r="24" fill="none" stroke="${color}" stroke-opacity="0.18" stroke-width="1.2" stroke-dasharray="3 2"/>` : ""}
        <path d="${path}" fill="${color}" transform="scale(${scale})"/>
      </g>
    `;
  }

  if (rank === "J" || rank === "Q" || rank === "K") {
    const crown =
      rank === "K"
        ? `<path d="M37,48 L41,37 L46,44 L50,35 L54,44 L59,37 L63,48 Z" fill="${theme.crownColor}" stroke="${color}" stroke-width="1"/>`
        : rank === "Q"
        ? `<path d="M38,48 L41,39 L46,45 L50,37 L54,45 L59,39 L62,48 Z" fill="${theme.crownColor}" stroke="${color}" stroke-width="1"/>
           <circle cx="50" cy="35" r="1.8" fill="${theme.crownColor}"/>`
        : `<path d="M40,48 L44,39 L50,44 L56,39 L60,48 Z" fill="${theme.crownColor}" stroke="${color}" stroke-width="1"/>`;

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

export function renderCardSVG(
  cardStr,
  { fourColor = false, style = "classic", extraClass = "" } = {}
) {
  if (!cardStr || cardStr.length < 2) {
    return renderCardBack({ style, extraClass });
  }
  const rank = cardStr[0];
  const suit = cardStr.slice(1);
  const displayRank = rank === "T" ? "10" : rank;
  const color = getSuitColor(suit, fourColor, style);
  const theme = getCardTheme(style);
  const suitPath = SUIT_PATHS[suit] || SUIT_PATHS["♠"];
  const gradId = `cf_${style}`;

  if (style === "modern") {
    const jumboFont = displayRank === "10" ? 24 : 28;
    return `
      <div class="playing-card ${extraClass}" data-card="${cardStr}" aria-label="${displayRank}${suit}">
        <svg viewBox="0 0 100 140" xmlns="http://www.w3.org/2000/svg" role="img">
          <defs>
            <linearGradient id="${gradId}" x1="0" y1="0" x2="0" y2="1">
              <stop offset="0%" stop-color="${theme.bgTop}"/>
              <stop offset="100%" stop-color="${theme.bgBottom}"/>
            </linearGradient>
          </defs>
          <rect x="1" y="1" width="98" height="138" rx="9" fill="url(#${gradId})" stroke="${theme.stroke}" stroke-width="1.5"/>
          <text x="12" y="34" text-anchor="start" font-family="${theme.font}"
                font-size="${jumboFont}" font-weight="900" fill="${color}" letter-spacing="-1">${displayRank}</text>
          <g transform="translate(23, 52) scale(0.9)">
            <path d="${suitPath}" fill="${color}"/>
          </g>
          ${renderCenterArt(rank, suit, color, style, theme)}
        </svg>
      </div>
    `;
  }

  const rankFontSize = displayRank === "10" ? 14 : 16;
  return `
    <div class="playing-card ${extraClass}" data-card="${cardStr}" aria-label="${displayRank}${suit}">
      <svg viewBox="0 0 100 140" xmlns="http://www.w3.org/2000/svg" role="img">
        <defs>
          <linearGradient id="${gradId}" x1="0" y1="0" x2="0" y2="1">
            <stop offset="0%" stop-color="${theme.bgTop}"/>
            <stop offset="100%" stop-color="${theme.bgBottom}"/>
          </linearGradient>
        </defs>
        <rect x="1" y="1" width="98" height="138" rx="9" fill="url(#${gradId})" stroke="${theme.stroke}" stroke-width="1.5"/>
        ${theme.innerBorder}
        <!-- Top-left index -->
        <text x="14" y="22" text-anchor="middle" font-family="${theme.font}"
              font-size="${rankFontSize}" font-weight="800" fill="${color}" letter-spacing="-0.5">${displayRank}</text>
        <g transform="translate(14, 33) scale(0.55)">
          <path d="${suitPath}" fill="${color}"/>
        </g>
        <!-- Bottom-right index -->
        <g transform="rotate(180, 50, 70)">
          <text x="14" y="22" text-anchor="middle" font-family="${theme.font}"
                font-size="${rankFontSize}" font-weight="800" fill="${color}" letter-spacing="-0.5">${displayRank}</text>
          <g transform="translate(14, 33) scale(0.55)">
            <path d="${suitPath}" fill="${color}"/>
          </g>
        </g>
        ${renderCenterArt(rank, suit, color, style, theme)}
      </svg>
    </div>
  `;
}

export function renderCardBack({ style = "classic", extraClass = "" } = {}) {
  const palettes = {
    classic: { rim: "#f8f6f0", bg1: "#1c3461", bg2: "#0f1e3d", accent: "#d9b25f" },
    vintage: { rim: "#f5ebd6", bg1: "#6e1d26", bg2: "#421016", accent: "#e0be75" },
    modern: { rim: "#f1f5f9", bg1: "#253042", bg2: "#131924", accent: "#60a5fa" },
    noir: { rim: "#1c202a", bg1: "#12151d", bg2: "#090b10", accent: "#e5c16c" },
  };
  const pal = palettes[style] || palettes.classic;
  const uid = `cb_${style}`;
  return `
    <div class="playing-card card-back ${extraClass}" aria-label="Hidden card">
      <svg viewBox="0 0 100 140" xmlns="http://www.w3.org/2000/svg" role="img">
        <defs>
          <linearGradient id="${uid}_bg" x1="0" y1="0" x2="100" y2="140" gradientUnits="userSpaceOnUse">
            <stop offset="0%" stop-color="${pal.bg1}"/>
            <stop offset="100%" stop-color="${pal.bg2}"/>
          </linearGradient>
          <pattern id="${uid}_pat" width="12" height="12" patternUnits="userSpaceOnUse">
            <path d="M6 0L12 6L6 12L0 6Z" stroke="${pal.accent}" stroke-opacity="0.32" stroke-width="0.9" fill="none"/>
            <circle cx="6" cy="6" r="1.1" fill="${pal.accent}" fill-opacity="0.35"/>
          </pattern>
        </defs>
        <rect x="1" y="1" width="98" height="138" rx="9" fill="${pal.rim}" stroke="${pal.accent}" stroke-opacity="0.45" stroke-width="1.5"/>
        <rect x="7" y="7" width="86" height="126" rx="5" fill="url(#${uid}_bg)" stroke="${pal.accent}" stroke-width="1.4"/>
        <rect x="11" y="11" width="78" height="118" rx="3" fill="url(#${uid}_pat)" stroke="${pal.accent}" stroke-opacity="0.45" stroke-width="0.8"/>
        <circle cx="50" cy="70" r="17" fill="${pal.bg2}" stroke="${pal.accent}" stroke-width="1.5"/>
        <path d="M50 59 L55 70 L50 81 L45 70 Z" fill="${pal.accent}" fill-opacity="0.88"/>
      </svg>
    </div>
  `;
}
