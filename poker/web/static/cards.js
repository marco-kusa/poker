/**
 * Crisp inline SVG vector playing card renderer for all 52 cards.
 * Features double-headed classic French court card illustrations (J, Q, K),
 * an ornate Ace of Spades medallion, and 6 per-table deck styles:
 *   "classic" (Classic French), "vintage" (Vintage Parchment),
 *   "modern" (Modern Jumbo), "noir" (Noir Gold),
 *   "deco" (Art Deco), "minimal" (Swiss Minimal)
 * all supporting independent 4-color tournament suits.
 */

export const CARD_STYLES = [
  { id: "classic", label: "Classic French" },
  { id: "classic_jumbo", label: "Classic French Jumbo" },
  { id: "vintage", label: "Vintage Parchment" },
  { id: "modern", label: "Modern Jumbo" },
  { id: "noir", label: "Noir Gold" },
  { id: "deco", label: "Art Deco" },
  { id: "minimal", label: "Swiss Minimal" },
  { id: "tarot", label: "Jodorowsky's Tarot" },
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

  if (style === "minimal") {
    if (fourColor) {
      if (suit === "♥") return "#d61f33";
      if (suit === "♦") return "#0f62fe";
      if (suit === "♣") return "#0e8a45";
      return "#111827";
    }
    return suit === "♥" || suit === "♦" ? "#d61f33" : "#111827";
  }

  if (style === "tarot") {
    if (fourColor) {
      if (suit === "♥") return "#c82b24";
      if (suit === "♦") return "#1f4d99";
      if (suit === "♣") return "#1d7843";
      return "#141210";
    }
    return suit === "♥" || suit === "♦" ? "#c82b24" : "#141210";
  }

  if (style === "deco") {
    if (fourColor) {
      if (suit === "♥") return "#b51f2f";
      if (suit === "♦") return "#1a56b8";
      if (suit === "♣") return "#137a46";
      return "#161a22";
    }
    return suit === "♥" || suit === "♦" ? "#b51f2f" : "#161a22";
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
      bgTop: "#fbf2dc",
      bgBottom: "#ead8b6",
      stroke: "#b89f72",
      innerBorder: `<rect x="5.5" y="5.5" width="89" height="129" rx="6" fill="none" stroke="#bfa474" stroke-opacity="0.55" stroke-width="1"/>`,
      font: "Georgia, 'Times New Roman', serif",
      courtFrame: "#b08b49",
      courtBg: "#f5e7c9",
      gold: "#c69231",
      crimson: "#9c262b",
      royalBlue: "#263f6b",
      skin: "#f0d3b0",
      hair: "#4a3322",
      ink: "#261c14",
    };
  }
  if (style === "noir") {
    return {
      bgTop: "#222733",
      bgBottom: "#131720",
      stroke: "#d4af57",
      innerBorder: `<rect x="5" y="5" width="90" height="130" rx="6.5" fill="none" stroke="#d4af57" stroke-opacity="0.32" stroke-width="0.9"/>`,
      font: "Georgia, 'Times New Roman', serif",
      courtFrame: "#d4af57",
      courtBg: "#1a1f2b",
      gold: "#e8c468",
      crimson: "#c83b4a",
      royalBlue: "#2f5799",
      skin: "#dfc4a2",
      hair: "#c9a86a",
      ink: "#0f1219",
    };
  }
  if (style === "tarot") {
    return {
      bgTop: "#f7edd5",
      bgBottom: "#e8d5ab",
      stroke: "#141210",
      innerBorder: "",
      font: "Georgia, 'Times New Roman', serif",
      courtFrame: "#141210",
      courtBg: "#f2e4c2",
      gold: "#e0a81e",
      crimson: "#c82b24",
      royalBlue: "#1f4d99",
      emerald: "#1d7843",
      ink: "#141210",
      skin: "#f2cfab",
    };
  }
  if (style === "deco") {
    return {
      bgTop: "#fcf8ef",
      bgBottom: "#efe4cc",
      stroke: "#c5a059",
      innerBorder: "",
      font: "'Futura', 'Century Gothic', 'Trebuchet MS', system-ui, sans-serif",
      courtFrame: "#c5a059",
      courtBg: "#f6ecd6",
      gold: "#c99a3b",
      crimson: "#b51f2f",
      royalBlue: "#1a3c6e",
      skin: "#f3d5b5",
      hair: "#3c281c",
      ink: "#161a22",
    };
  }
  if (style === "minimal") {
    return {
      bgTop: "#ffffff",
      bgBottom: "#f8fafc",
      stroke: "#d1d9e4",
      innerBorder: "",
      font: "'Helvetica Neue', 'Inter', Arial, system-ui, sans-serif",
      courtFrame: "#d1d9e4",
      courtBg: "#f8fafc",
      gold: "#d4a745",
      crimson: "#d61f33",
      royalBlue: "#0f62fe",
      skin: "#f6d7b8",
      hair: "#1f2937",
      ink: "#111827",
    };
  }
  if (style === "modern") {
    return {
      bgTop: "#ffffff",
      bgBottom: "#f5f7fa",
      stroke: "#cbd5e1",
      innerBorder: "",
      font: "system-ui, -apple-system, sans-serif",
      courtFrame: "#cbd5e1",
      courtBg: "#f8fafc",
      gold: "#d9a93d",
      crimson: "#c82333",
      royalBlue: "#1d4ed8",
      skin: "#f6d7b8",
      hair: "#3c2a1e",
      ink: "#1a1d24",
    };
  }
  // classic (Classic French / Parisian deck)
  return {
    bgTop: "#ffffff",
    bgBottom: "#f5f2ea",
    stroke: "#ccc5b6",
    innerBorder: "",
    font: "Georgia, 'Times New Roman', serif",
    courtFrame: "#c9a34e",
    courtBg: "#fdfbf6",
    gold: "#dfb03e",
    crimson: "#b82028",
    royalBlue: "#1d3d7a",
    skin: "#f7d9b9",
    hair: "#4c3220",
    ink: "#1c1f26",
  };
}

/**
 * Render one half (top) of a double-headed classic French court illustration.
 * Clipped cleanly to the court inner frame and mirrored 180° for the bottom half.
 */
function renderFrenchCourtHalf(rank, suit, suitColor, t) {
  const isRed = suit === "♥" || suit === "♦";
  const primaryRobe = isRed ? t.crimson : t.royalBlue;
  const secondaryRobe = isRed ? t.royalBlue : t.crimson;
  const suitPath = SUIT_PATHS[suit] || SUIT_PATHS["♠"];

  if (rank === "K") {
    // Classic French King: jeweled 5-point crown, wavy hair & royal beard, brocade robe, upright sword/axe
    const weapon =
      suit === "♦"
        ? `<!-- Battle axe for King of Diamonds -->
           <line x1="68" y1="24" x2="68" y2="66" stroke="${t.gold}" stroke-width="2.2"/>
           <path d="M68,28 Q76,26 75,36 Q74,42 68,40 Z" fill="#9fb0c4" stroke="${t.ink}" stroke-width="0.7"/>`
        : `<!-- Upright French royal sword -->
           <line x1="69" y1="24" x2="69" y2="62" stroke="#b9c6d6" stroke-width="2.1"/>
           <line x1="64" y1="53" x2="74" y2="53" stroke="${t.gold}" stroke-width="2.2" stroke-linecap="round"/>
           <circle cx="69" cy="59" r="2.2" fill="${t.gold}"/>`;

    return `
      <!-- Royal shoulders & brocade mantle -->
      <path d="M23,71 L25,52 Q36,46 50,48 Q64,46 75,52 L77,71 Z" fill="${primaryRobe}" stroke="${t.ink}" stroke-width="0.8"/>
      <path d="M35,49 L50,71 L65,49 Z" fill="${secondaryRobe}" stroke="${t.gold}" stroke-width="0.9"/>
      <!-- Gold heraldic sash & tunic buttons -->
      <path d="M27,54 L58,71 L46,71 L25,59 Z" fill="${t.gold}" fill-opacity="0.9"/>
      <circle cx="50" cy="56" r="1.5" fill="${t.gold}"/>
      <circle cx="50" cy="62" r="1.5" fill="${t.gold}"/>
      <!-- White ermine collar -->
      <path d="M38,48 Q50,53 62,48 L59,44 Q50,48 41,44 Z" fill="#ffffff" stroke="${t.ink}" stroke-width="0.6"/>
      <!-- Hair & curls -->
      <path d="M37,33 Q34,42 39,47 L61,47 Q66,42 63,33 Z" fill="${t.hair}"/>
      <!-- Face -->
      <ellipse cx="50" cy="37" rx="9.5" ry="10.5" fill="${t.skin}" stroke="${t.ink}" stroke-width="0.7"/>
      <!-- Classic French royal beard & mustache -->
      <path d="M41,39 Q41,48 50,49 Q59,48 59,39 Q55,44 50,44 Q45,44 41,39 Z" fill="${t.hair}" stroke="${t.ink}" stroke-width="0.5"/>
      <path d="M44,40 Q50,38.5 56,40" stroke="${t.hair}" stroke-width="1.4" fill="none" stroke-linecap="round"/>
      <!-- Eyes & brows -->
      <circle cx="46.5" cy="35.5" r="1.05" fill="${t.ink}"/>
      <circle cx="53.5" cy="35.5" r="1.05" fill="${t.ink}"/>
      <path d="M44.5,33.2 Q46.5,32.2 48.5,33.2 M51.5,33.2 Q53.5,32.2 55.5,33.2" stroke="${t.ink}" stroke-width="0.7" fill="none"/>
      <!-- Jeweled 5-point French crown -->
      <path d="M38,29 L39,20 L44.5,25 L50,18.5 L55.5,25 L61,20 L62,29 Z" fill="${t.gold}" stroke="${t.ink}" stroke-width="0.8"/>
      <rect x="38" y="27.5" width="24" height="3.2" rx="1" fill="${t.crimson}" stroke="${t.ink}" stroke-width="0.6"/>
      <circle cx="44" cy="29.1" r="0.9" fill="#ffffff"/>
      <circle cx="50" cy="29.1" r="1.0" fill="${t.gold}"/>
      <circle cx="56" cy="29.1" r="0.9" fill="#ffffff"/>
      ${weapon}
      <!-- Corner suit emblem inside frame -->
      <g transform="translate(30, 31) scale(0.55)">
        <path d="${suitPath}" fill="${suitColor}"/>
      </g>
    `;
  }

  if (rank === "Q") {
    // Classic French Queen: Valois veil/coif, coronet, fitted gown with gold trim, holding a rose
    return `
      <!-- Flowing royal gown -->
      <path d="M24,71 L28,51 Q39,46 50,47 Q61,46 72,51 L76,71 Z" fill="${primaryRobe}" stroke="${t.ink}" stroke-width="0.8"/>
      <path d="M39,48 L50,71 L61,48 Z" fill="${t.gold}" fill-opacity="0.88" stroke="${t.ink}" stroke-width="0.6"/>
      <path d="M43,52 L50,67 L57,52 Z" fill="${secondaryRobe}"/>
      <!-- Pearl necklace & lace neckline -->
      <path d="M40,47 Q50,52 60,47" stroke="#ffffff" stroke-width="1.8" stroke-dasharray="1.6 1.4" fill="none"/>
      <!-- French veil / gable hood -->
      <path d="M36,30 Q33,44 37,50 L63,50 Q67,44 64,30 Q50,24 36,30 Z" fill="${secondaryRobe}" stroke="${t.gold}" stroke-width="0.9"/>
      <!-- Hair framing face -->
      <path d="M39,32 Q38,41 42,45 L58,45 Q62,41 61,32 Z" fill="${t.hair}"/>
      <!-- Face -->
      <ellipse cx="50" cy="36.5" rx="8.8" ry="9.8" fill="${t.skin}" stroke="${t.ink}" stroke-width="0.7"/>
      <!-- Eyes, brows, soft rose lips -->
      <circle cx="46.8" cy="35.5" r="1.0" fill="${t.ink}"/>
      <circle cx="53.2" cy="35.5" r="1.0" fill="${t.ink}"/>
      <path d="M45,33.3 Q46.8,32.5 48.6,33.3 M51.4,33.3 Q53.2,32.5 55,33.3" stroke="${t.ink}" stroke-width="0.65" fill="none"/>
      <path d="M47.8,41.2 Q50,42.7 52.2,41.2" stroke="${t.crimson}" stroke-width="1.2" fill="none" stroke-linecap="round"/>
      <!-- Delicate French Queen coronet -->
      <path d="M40,28 L41.5,21 L46,25 L50,19.5 L54,25 L58.5,21 L60,28 Z" fill="${t.gold}" stroke="${t.ink}" stroke-width="0.75"/>
      <circle cx="50" cy="19.5" r="1.3" fill="${t.crimson}"/>
      <!-- Traditional Tudor / French rose held in hand -->
      <line x1="68" y1="45" x2="66" y2="62" stroke="#2d7a47" stroke-width="1.6"/>
      <circle cx="68.5" cy="43" r="4.2" fill="${t.crimson}" stroke="${t.ink}" stroke-width="0.6"/>
      <circle cx="68.5" cy="43" r="1.7" fill="${t.gold}"/>
      <!-- Corner suit emblem inside frame -->
      <g transform="translate(30, 31) scale(0.55)">
        <path d="${suitPath}" fill="${suitColor}"/>
      </g>
    `;
  }

  // Jack (Valet): feathered French cap, checkered/striped doublet, halberd
  return `
    <!-- Doublet / tunic -->
    <path d="M24,71 L27,51 Q38,46 50,47 Q62,46 73,51 L76,71 Z" fill="${primaryRobe}" stroke="${t.ink}" stroke-width="0.8"/>
    <path d="M50,47 L73,51 L76,71 L50,71 Z" fill="${secondaryRobe}" stroke="${t.ink}" stroke-width="0.7"/>
    <!-- Gold diagonal baldric -->
    <path d="M30,49 L62,71 L52,71 L26,53 Z" fill="${t.gold}" stroke="${t.ink}" stroke-width="0.6"/>
    <!-- White ruff collar -->
    <path d="M40,47 Q50,51 60,47 L58,44 Q50,47 42,44 Z" fill="#ffffff" stroke="${t.ink}" stroke-width="0.6"/>
    <!-- Page-boy hair -->
    <path d="M38,32 Q35,41 39,45 L61,45 Q65,41 62,32 Z" fill="${t.hair}"/>
    <!-- Youthful clean-shaven face -->
    <ellipse cx="50" cy="36.8" rx="8.8" ry="9.5" fill="${t.skin}" stroke="${t.ink}" stroke-width="0.7"/>
    <circle cx="46.8" cy="35.6" r="1.0" fill="${t.ink}"/>
    <circle cx="53.2" cy="35.6" r="1.0" fill="${t.ink}"/>
    <path d="M45,33.4 Q46.8,32.6 48.6,33.4 M51.4,33.4 Q53.2,32.6 55,33.4" stroke="${t.ink}" stroke-width="0.65" fill="none"/>
    <path d="M47.8,41.4 Q50,42.5 52.2,41.4" stroke="${t.ink}" stroke-width="0.9" fill="none" stroke-linecap="round"/>
    <!-- Classic French Valet feathered beret cap -->
    <path d="M37,29 Q39,20 52,20 Q63,20 63,29 Z" fill="${secondaryRobe}" stroke="${t.ink}" stroke-width="0.8"/>
    <rect x="37" y="27.5" width="26" height="2.8" rx="1" fill="${t.gold}" stroke="${t.ink}" stroke-width="0.6"/>
    <path d="M58,23 Q67,17 70,24 Q65,24 60,26 Z" fill="${t.gold}" stroke="${t.ink}" stroke-width="0.5"/>
    <!-- Halberd spear -->
    <line x1="69" y1="24" x2="69" y2="66" stroke="${t.gold}" stroke-width="2"/>
    <path d="M69,24 L72,31 L66,31 Z" fill="#b9c6d6" stroke="${t.ink}" stroke-width="0.6"/>
    <path d="M69,33 Q75,35 73,41 L69,39 Z" fill="#9fb0c4" stroke="${t.ink}" stroke-width="0.6"/>
    <!-- Corner suit emblem inside frame -->
    <g transform="translate(30, 31) scale(0.55)">
      <path d="${suitPath}" fill="${suitColor}"/>
    </g>
  `;
}

function renderCourtCardArt(rank, suit, color, style, theme) {
  if (style === "modern") {
    const suitPath = SUIT_PATHS[suit] || SUIT_PATHS["♠"];
    return `
      <g transform="translate(56, 84) scale(2.45)">
        <path d="${suitPath}" fill="${color}"/>
      </g>
      <path d="M44,44 L47,36 L52,41 L56,34 L60,41 L65,36 L68,44 Z" fill="${theme.gold}" stroke="${color}" stroke-width="0.9"/>
    `;
  }

  const clipId = `court_${style}_${rank}_${suit.codePointAt(0)}`;
  const half = renderFrenchCourtHalf(rank, suit, color, theme);
  return `
    <defs>
      <clipPath id="${clipId}_top">
        <rect x="22" y="18" width="56" height="52"/>
      </clipPath>
      <clipPath id="${clipId}_bot">
        <rect x="22" y="70" width="56" height="52"/>
      </clipPath>
    </defs>
    <!-- Ornate court inner frame -->
    <rect x="21.5" y="17.5" width="57" height="105" rx="3.5" fill="${theme.courtBg}" stroke="${theme.courtFrame}" stroke-width="1.3"/>
    <!-- Top mirrored portrait -->
    <g clip-path="url(#${clipId}_top)">
      ${half}
    </g>
    <!-- Bottom 180-degree mirrored portrait -->
    <g clip-path="url(#${clipId}_bot)">
      <g transform="rotate(180, 50, 70)">
        ${half}
      </g>
    </g>
    <!-- Subtle French center divider sash & frame border -->
    <line x1="22" y1="70" x2="78" y2="70" stroke="${theme.courtFrame}" stroke-width="1.1" stroke-opacity="0.75"/>
    <rect x="21.5" y="17.5" width="57" height="105" rx="3.5" fill="none" stroke="${theme.courtFrame}" stroke-width="1.3"/>
  `;
}

function renderCenterArt(rank, suit, color, style, theme) {
  const path = SUIT_PATHS[suit] || SUIT_PATHS["♠"];

  if (rank === "J" || rank === "Q" || rank === "K") {
    return renderCourtCardArt(rank, suit, color, style, theme);
  }

  if (style === "modern") {
    return `
      <g transform="translate(56, 82) scale(2.55)">
        <path d="${path}" fill="${color}"/>
      </g>
    `;
  }

  if (rank === "A") {
    if (suit === "♠") {
      // Classic ornate French Ace of Spades filigree medallion
      return `
        <g transform="translate(50, 70)">
          <circle cx="0" cy="0" r="28" fill="none" stroke="${theme.gold}" stroke-opacity="0.55" stroke-width="1.1" stroke-dasharray="3 2.2"/>
          <circle cx="0" cy="0" r="22.5" fill="none" stroke="${color}" stroke-opacity="0.22" stroke-width="0.9"/>
          <path d="M-12,-24 L-7,-30 L0,-26 L7,-30 L12,-24" fill="none" stroke="${theme.gold}" stroke-width="1.2" stroke-linecap="round"/>
          <path d="M-12,24 L-7,30 L0,26 L7,30 L12,24" fill="none" stroke="${theme.gold}" stroke-width="1.2" stroke-linecap="round"/>
          <path d="${path}" fill="${color}" transform="scale(2.15)"/>
          <path d="M0,-6 L3,1 L0,6 L-3,1 Z" fill="${theme.gold}" fill-opacity="0.75"/>
        </g>
      `;
    }
    return `
      <g transform="translate(50, 70)">
        <path d="${path}" fill="${color}" transform="scale(1.95)"/>
      </g>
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

/**
 * Render one half (top) of a double-headed 1920s Art Deco court portrait (K, Q, J).
 * Sculpted geometric planes, Gatsby crowns/tiaras/caps, and strictly vertical/horizontal
 * architectural accents — clipped to the stepped court frame and mirrored 180°.
 */
function renderArtDecoCourtHalf(rank, suit, suitColor, t) {
  const isRed = suit === "♥" || suit === "♦";
  const primary = isRed ? t.crimson : t.royalBlue;
  const secondary = isRed ? t.royalBlue : t.crimson;
  const suitPath = SUIT_PATHS[suit] || SUIT_PATHS["♠"];
  const g = t.gold;

  // Symmetrical vertical Art Deco fluted backdrop columns
  const backdrop = `
    <g stroke="${g}" stroke-opacity="0.22" stroke-width="0.75">
      <line x1="27" y1="19" x2="27" y2="70"/>
      <line x1="31" y1="19" x2="31" y2="70"/>
      <line x1="69" y1="19" x2="69" y2="70"/>
      <line x1="73" y1="19" x2="73" y2="70"/>
    </g>
    <path d="M35,19 L35,23 L65,23 L65,19" fill="none" stroke="${g}" stroke-opacity="0.38" stroke-width="0.8"/>
  `;

  if (rank === "K") {
    return `
      ${backdrop}
      <!-- Architectural Art Deco shoulders & geometric stepped mantle -->
      <path d="M23,70 L25,52 L35,48 L50,49 L65,48 L75,52 L77,70 Z" fill="${primary}" stroke="${t.ink}" stroke-width="0.8"/>
      <!-- Stepped gold Art Deco geometric lapels & tuxedo V -->
      <polygon points="36,48 50,70 64,48" fill="${secondary}" stroke="${g}" stroke-width="0.9"/>
      <polygon points="41,49 50,65 59,49" fill="${t.bgTop}" stroke="${g}" stroke-width="0.7"/>
      <path d="M31,50 L31,70 M34,50 L34,70 M66,50 L66,70 M69,50 L69,70" stroke="${g}" stroke-width="0.85" stroke-opacity="0.75"/>
      <!-- Crisp gold diamond clasp & studs -->
      <polygon points="50,53 52.5,56.5 50,60 47.5,56.5" fill="${g}" stroke="${t.ink}" stroke-width="0.5"/>
      <circle cx="50" cy="65" r="1.3" fill="${g}"/>
      <!-- Sleek geometric hair -->
      <path d="M38,32 L38,44 L42,47 L58,47 L62,44 L62,32 Z" fill="${t.ink}"/>
      <!-- Sculpted angular Art Deco face -->
      <polygon points="41,31 59,31 58,43 50,48.5 42,43" fill="${t.skin}" stroke="${t.ink}" stroke-width="0.7"/>
      <!-- Geometric trimmed Art Deco beard & mustache -->
      <polygon points="42,41.5 45.5,44.5 50,45 54.5,44.5 58,41.5 56.5,46 50,49 43.5,46" fill="${t.ink}"/>
      <path d="M44.5,41.2 L50,40 L55.5,41.2" stroke="${t.ink}" stroke-width="1.3" fill="none" stroke-linecap="square"/>
      <!-- Sharp Art Deco eyes, straight nose bridge & brows -->
      <rect x="45.2" y="35.3" width="2.2" height="1.5" rx="0.5" fill="${t.ink}"/>
      <rect x="52.6" y="35.3" width="2.2" height="1.5" rx="0.5" fill="${t.ink}"/>
      <path d="M44,33.4 L48.2,33.4 M51.8,33.4 L56,33.4" stroke="${t.ink}" stroke-width="0.85"/>
      <line x1="50" y1="34.5" x2="50" y2="38.8" stroke="${t.ink}" stroke-opacity="0.45" stroke-width="0.65"/>
      <!-- Chrysler-inspired stepped 5-spire Art Deco Crown -->
      <path d="M38,30.5 L38,26 L41,26 L41,23 L45,23 L45,20.5 L48,20.5 L48,18.5 L52,18.5 L52,20.5 L55,20.5 L55,23 L59,23 L59,26 L62,26 L62,30.5 Z"
            fill="${g}" stroke="${t.ink}" stroke-width="0.75"/>
      <rect x="38" y="28.5" width="24" height="2.6" fill="${primary}" stroke="${t.ink}" stroke-width="0.55"/>
      <polygon points="50,22 52,25 50,28 48,25" fill="${primary}" stroke="${t.ink}" stroke-width="0.45"/>
      <!-- Straight vertical Art Deco gilded scepter/sword -->
      <line x1="70.5" y1="23" x2="70.5" y2="68" stroke="${g}" stroke-width="2.1"/>
      <polygon points="70.5,20 73,24.5 70.5,28 68,24.5" fill="${t.bgTop}" stroke="${t.ink}" stroke-width="0.65"/>
      <rect x="66.5" y="51" width="8" height="2.2" fill="${g}" stroke="${t.ink}" stroke-width="0.5"/>
      <!-- Inner corner suit emblem -->
      <g transform="translate(29.5, 30.5) scale(0.52)">
        <path d="${suitPath}" fill="${suitColor}"/>
      </g>
    `;
  }

  if (rank === "Q") {
    return `
      ${backdrop}
      <!-- 1920s Gatsby beaded evening gown -->
      <path d="M24,70 L27,52 L38,48 L50,49 L62,48 L73,52 L76,70 Z" fill="${primary}" stroke="${t.ink}" stroke-width="0.8"/>
      <!-- Stepped Art Deco gold V-bodice & vertical bead lines -->
      <polygon points="39,48.5 50,67 61,48.5" fill="${g}" fill-opacity="0.92" stroke="${t.ink}" stroke-width="0.6"/>
      <polygon points="43.5,51.5 50,62.5 56.5,51.5" fill="${secondary}"/>
      <path d="M32,51 L32,70 M68,51 L68,70" stroke="${g}" stroke-width="0.8" stroke-dasharray="2 1.8"/>
      <!-- Draped 1920s pearl necklace -->
      <path d="M40,48.5 Q50,55.5 60,48.5" stroke="#ffffff" stroke-width="1.6" stroke-dasharray="1.5 1.3" fill="none"/>
      <!-- Iconic 1920s Gatsby bob hairstyle with sculpted waves -->
      <path d="M37,31 Q35,41 38.5,46.5 L42,46.5 L42,35 L58,35 L58,46.5 L61.5,46.5 Q65,41 63,31 Q50,24 37,31 Z" fill="${t.ink}"/>
      <!-- Pearl drop earrings -->
      <circle cx="40" cy="43" r="1.4" fill="#ffffff" stroke="${g}" stroke-width="0.5"/>
      <circle cx="60" cy="43" r="1.4" fill="#ffffff" stroke="${g}" stroke-width="0.5"/>
      <!-- Sculpted graceful face -->
      <path d="M41.5,32 L58.5,32 L57.5,42 Q50,47.5 42.5,42 Z" fill="${t.skin}" stroke="${t.ink}" stroke-width="0.7"/>
      <!-- Arched 1920s brows, eyes & ruby Cupid's-bow lips -->
      <circle cx="46.5" cy="36" r="1.05" fill="${t.ink}"/>
      <circle cx="53.5" cy="36" r="1.05" fill="${t.ink}"/>
      <path d="M44.5,33.6 Q46.5,32.4 48.6,33.6 M51.4,33.6 Q53.5,32.4 55.5,33.6" stroke="${t.ink}" stroke-width="0.7" fill="none"/>
      <path d="M47.6,41.6 Q50,43.2 52.4,41.6 Q50,40.8 47.6,41.6 Z" fill="${t.crimson}"/>
      <!-- Gilded Art Deco bandeau headband & stepped diamond tiara -->
      <rect x="38.5" y="28.5" width="23" height="2.8" fill="${g}" stroke="${t.ink}" stroke-width="0.6"/>
      <path d="M44,28.5 L44,24.5 L47.5,24.5 L47.5,20.5 L52.5,20.5 L52.5,24.5 L56,24.5 L56,28.5 Z"
            fill="${g}" stroke="${t.ink}" stroke-width="0.65"/>
      <polygon points="50,22 51.8,25 50,28 48.2,25" fill="${t.crimson}"/>
      <!-- Vertical Art Deco stylized geometric lotus/rose stem -->
      <line x1="70" y1="44" x2="70" y2="67" stroke="${g}" stroke-width="1.6"/>
      <polygon points="70,35 74.5,40.5 70,45 65.5,40.5" fill="${t.crimson}" stroke="${t.ink}" stroke-width="0.6"/>
      <polygon points="70,37.8 72,40.5 70,43 68,40.5" fill="${g}"/>
      <!-- Inner corner suit emblem -->
      <g transform="translate(29.5, 30.5) scale(0.52)">
        <path d="${suitPath}" fill="${suitColor}"/>
      </g>
    `;
  }

  // Jack (Art Deco Valet / Gentleman-Knight)
  return `
    ${backdrop}
    <!-- Split-tone architectural Art Deco doublet -->
    <path d="M24,70 L26,52 L38,48 L50,48.5 L62,48 L74,52 L76,70 Z" fill="${primary}" stroke="${t.ink}" stroke-width="0.8"/>
    <path d="M50,48.5 L62,48 L74,52 L76,70 L50,70 Z" fill="${secondary}" stroke="${t.ink}" stroke-width="0.7"/>
    <!-- Vertical Art Deco gold center placket & side stripes -->
    <rect x="47.5" y="48.5" width="5" height="21.5" fill="${g}" stroke="${t.ink}" stroke-width="0.55"/>
    <line x1="33" y1="50" x2="33" y2="70" stroke="${g}" stroke-width="1.1"/>
    <line x1="67" y1="50" x2="67" y2="70" stroke="${g}" stroke-width="1.1"/>
    <!-- Crisp high white collar & diamond clasp -->
    <rect x="42" y="46" width="16" height="3.2" fill="#ffffff" stroke="${t.ink}" stroke-width="0.6"/>
    <polygon points="50,49.5 52.5,52.5 50,55.5 47.5,52.5" fill="${primary}" stroke="${t.ink}" stroke-width="0.5"/>
    <!-- Sleek side-parted 1920s hair -->
    <path d="M39,31 L39,42 L42,45 L58,45 L61,42 L61,31 Z" fill="${t.ink}"/>
    <!-- Clean-shaven sculpted angular jawline -->
    <polygon points="41.5,31.5 58.5,31.5 57.5,42 50,46.8 42.5,42" fill="${t.skin}" stroke="${t.ink}" stroke-width="0.7"/>
    <rect x="45.5" y="35.6" width="2.1" height="1.4" rx="0.5" fill="${t.ink}"/>
    <rect x="52.4" y="35.6" width="2.1" height="1.4" rx="0.5" fill="${t.ink}"/>
    <path d="M44.3,33.6 L48.3,33.6 M51.7,33.6 L55.7,33.6" stroke="${t.ink}" stroke-width="0.8"/>
    <path d="M47.8,41.6 L52.2,41.6" stroke="${t.ink}" stroke-width="0.95" stroke-linecap="round"/>
    <!-- Geometric Art Deco crested cap with vertical gold plume -->
    <path d="M38,30.5 L40,22.5 L60,22.5 L62,30.5 Z" fill="${secondary}" stroke="${t.ink}" stroke-width="0.75"/>
    <rect x="38" y="28.2" width="24" height="2.6" fill="${g}" stroke="${t.ink}" stroke-width="0.55"/>
    <!-- Vertical geometric gold plume -->
    <polygon points="50,18.5 53,23 50,27.5 47,23" fill="${g}" stroke="${t.ink}" stroke-width="0.55"/>
    <!-- Straight vertical Art Deco lance/halberd -->
    <line x1="70.5" y1="22" x2="70.5" y2="68" stroke="${g}" stroke-width="2"/>
    <polygon points="70.5,19.5 74,27 70.5,31 67,27" fill="#cbd5e1" stroke="${t.ink}" stroke-width="0.65"/>
    <rect x="68" y="31.5" width="5" height="2" fill="${g}" stroke="${t.ink}" stroke-width="0.45"/>
    <!-- Inner corner suit emblem -->
    <g transform="translate(29.5, 30.5) scale(0.52)">
      <path d="${suitPath}" fill="${suitColor}"/>
    </g>
  `;
}

function renderArtDecoCard(rank, displayRank, suit, color, theme) {
  const suitPath = SUIT_PATHS[suit] || SUIT_PATHS["♠"];
  const rankSize = displayRank === "10" ? 13.5 : 15.5;
  const g = theme.gold;

  // Crisp symmetrical rectilinear Art Deco stepped border (zero diagonals)
  const decoFrame = `
    <path d="M22,6 L78,6 L78,12 L94,12 L94,128 L78,128 L78,134 L22,134 L22,128 L6,128 L6,12 L22,12 Z"
          fill="none" stroke="${g}" stroke-width="0.95" stroke-opacity="0.78"/>
    <path d="M26,9.5 L74,9.5 M26,130.5 L74,130.5" stroke="${g}" stroke-width="0.7" stroke-opacity="0.55"/>
  `;

  let centerArt = "";
  if (rank === "J" || rank === "Q" || rank === "K") {
    const clipId = `deco_court_${rank}_${suit.codePointAt(0)}`;
    const half = renderArtDecoCourtHalf(rank, suit, color, theme);
    centerArt = `
      <defs>
        <clipPath id="${clipId}_top">
          <rect x="22" y="18" width="56" height="52"/>
        </clipPath>
        <clipPath id="${clipId}_bot">
          <rect x="22" y="70" width="56" height="52"/>
        </clipPath>
      </defs>
      <!-- Symmetrical rectilinear stepped Art Deco court frame -->
      <rect x="21.5" y="17.5" width="57" height="105" fill="${theme.courtBg}" stroke="${g}" stroke-width="1.35"/>
      <rect x="23.5" y="19.5" width="53" height="101" fill="none" stroke="${g}" stroke-opacity="0.4" stroke-width="0.65"/>
      <!-- Top portrait -->
      <g clip-path="url(#${clipId}_top)">
        ${half}
      </g>
      <!-- Bottom 180-degree mirrored portrait -->
      <g clip-path="url(#${clipId}_bot)">
        <g transform="rotate(180, 50, 70)">
          ${half}
        </g>
      </g>
      <!-- Symmetrical horizontal Art Deco center divider bar -->
      <line x1="21.5" y1="70" x2="78.5" y2="70" stroke="${g}" stroke-width="1.35"/>
      <rect x="46" y="68.2" width="8" height="3.6" fill="${theme.bgTop}" stroke="${g}" stroke-width="0.9"/>
      <rect x="21.5" y="17.5" width="57" height="105" fill="none" stroke="${g}" stroke-width="1.35"/>
    `;
  } else if (rank === "A") {
    const aceFrame =
      suit === "♠"
        ? `<rect x="23" y="22" width="54" height="96" fill="none" stroke="${g}" stroke-width="1.15" stroke-opacity="0.72"/>
           <rect x="27" y="26" width="46" height="88" fill="none" stroke="${g}" stroke-width="0.75" stroke-opacity="0.48"/>
           <path d="M50,26 L50,41 M50,99 L50,114 M27,70 L35,70 M65,70 L73,70" stroke="${g}" stroke-width="0.95" stroke-opacity="0.65"/>`
        : `<rect x="25" y="26" width="50" height="88" fill="none" stroke="${g}" stroke-width="0.95" stroke-opacity="0.58"/>
           <path d="M35,26 L35,32 L65,32 L65,26 M35,114 L35,108 L65,108 L65,114" fill="none" stroke="${g}" stroke-width="0.75" stroke-opacity="0.55"/>`;
    centerArt = `
      ${aceFrame}
      <g transform="translate(50, 70) scale(${suit === "♠" ? 2.25 : 2.0})">
        <path d="${suitPath}" fill="${color}"/>
      </g>
      ${suit === "♠" ? `<polygon points="50,64 53,70 50,76 47,70" fill="${g}"/>` : ""}
    `;
  } else {
    const pips = PIP_LAYOUTS[rank] || [];
    centerArt = `
      <rect x="23" y="18" width="54" height="104" fill="none" stroke="${g}" stroke-width="0.75" stroke-opacity="0.42"/>
      ${pips
        .map(([x, y, flip]) => {
          const rot = flip ? " rotate(180)" : "";
          return `<g transform="translate(${x}, ${y})${rot} scale(0.84)"><path d="${suitPath}" fill="${color}"/></g>`;
        })
        .join("")}
    `;
  }

  return `
    ${decoFrame}
    <!-- Top-left Art Deco index -->
    <text x="12.5" y="24" text-anchor="middle" font-family="${theme.font}"
          font-size="${rankSize}" font-weight="800" fill="${color}" letter-spacing="-0.4">${displayRank}</text>
    <g transform="translate(12.5, 34.5) scale(0.52)">
      <path d="${suitPath}" fill="${color}"/>
    </g>
    <!-- Bottom-right Art Deco index -->
    <g transform="rotate(180, 50, 70)">
      <text x="12.5" y="24" text-anchor="middle" font-family="${theme.font}"
            font-size="${rankSize}" font-weight="800" fill="${color}" letter-spacing="-0.4">${displayRank}</text>
      <g transform="translate(12.5, 34.5) scale(0.52)">
        <path d="${suitPath}" fill="${color}"/>
      </g>
    </g>
    ${centerArt}
  `;
}

function renderSwissMinimalCard(rank, displayRank, suit, color, theme) {
  const suitPath = SUIT_PATHS[suit] || SUIT_PATHS["♠"];
  const topFont = displayRank === "10" ? 24 : 27;
  const isCourt = rank === "J" || rank === "Q" || rank === "K";
  const courtNames = { J: "JACK", Q: "QUEEN", K: "KING" };

  let lowerBody = "";
  if (isCourt) {
    // High-contrast color-blocked Swiss editorial panel for instant court recognition
    const courtGlyph =
      rank === "K"
        ? `<path d="M41,72 L43.5,65 L47.5,69 L50,63.5 L52.5,69 L56.5,65 L59,72 Z" fill="#ffffff"/>`
        : rank === "Q"
          ? `<path d="M42,72 L45,66 L50,69.5 L55,66 L58,72 Z" fill="#ffffff"/>
             <circle cx="50" cy="64" r="1.5" fill="#ffffff"/>`
          : `<polygon points="50,64 56,70 50,73 44,70" fill="#ffffff"/>`;

    lowerBody = `
      <rect x="9" y="54" width="82" height="77" rx="5" fill="${color}"/>
      ${courtGlyph}
      <g transform="translate(50, 96) scale(1.75)">
        <path d="${suitPath}" fill="#ffffff"/>
      </g>
      <text x="50" y="124" text-anchor="middle" font-family="${theme.font}"
            font-size="8.5" font-weight="800" fill="#ffffff" fill-opacity="0.9" letter-spacing="2.2">${courtNames[rank]}</text>
    `;
  } else if (rank === "A") {
    lowerBody = `
      <circle cx="50" cy="91" r="28" fill="none" stroke="${color}" stroke-width="1.4" stroke-opacity="0.22"/>
      <g transform="translate(50, 91) scale(2.15)">
        <path d="${suitPath}" fill="${color}"/>
      </g>
    `;
  } else {
    // Ultra-clean large central suit with crisp hairline architectural frame
    lowerBody = `
      <rect x="13" y="56" width="74" height="71" rx="4" fill="none" stroke="${color}" stroke-width="0.9" stroke-opacity="0.16"/>
      <g transform="translate(50, 91.5) scale(2.1)">
        <path d="${suitPath}" fill="${color}"/>
      </g>
    `;
  }

  return `
    <!-- Editorial top header: oversized rank + sharp suit separated by a Swiss rule -->
    <text x="12" y="37" text-anchor="start" font-family="${theme.font}"
          font-size="${topFont}" font-weight="800" fill="${color}" letter-spacing="-1.2">${displayRank}</text>
    <g transform="translate(76, 27.5) scale(1.02)">
      <path d="${suitPath}" fill="${color}"/>
    </g>
    <line x1="11" y1="47" x2="89" y2="47" stroke="${color}" stroke-width="1.15" stroke-opacity="0.22"/>
    ${lowerBody}
  `;
}

// Full-card vectorized Tarot de Marseille SVGs rendered verbatim (no extra frame/indices overlaid).
const TAROT_FULL_CARDS = {
  "2♠": "/static/assets/tarot/2S.svg",
  "3♠": "/static/assets/tarot/3S.svg",
  "4♠": "/static/assets/tarot/4S.svg",
  "5♠": "/static/assets/tarot/5S.svg",
  "6♠": "/static/assets/tarot/6S.svg?v=2",
  "7♠": "/static/assets/tarot/7S.svg",
  "8♠": "/static/assets/tarot/8S.svg",
  "9♠": "/static/assets/tarot/9S.svg",
  "T♠": "/static/assets/tarot/TS.svg",
  "J♠": "/static/assets/tarot/JS.svg",
  "Q♠": "/static/assets/tarot/QS.svg",
  "K♠": "/static/assets/tarot/KS.svg",
  "A♠": "/static/assets/tarot/AS.svg?v=2",
  "A♦": "/static/assets/tarot/AD.svg",
  "2♦": "/static/assets/tarot/2D.svg",
  "3♦": "/static/assets/tarot/3D.svg",
  "4♦": "/static/assets/tarot/4D.svg",
  "5♦": "/static/assets/tarot/5D.svg",
  "6♦": "/static/assets/tarot/6D.svg",
  "7♦": "/static/assets/tarot/7D.svg",
  "8♦": "/static/assets/tarot/8D.svg",
  "9♦": "/static/assets/tarot/9D.svg",
  "T♦": "/static/assets/tarot/TD.svg",
  "J♦": "/static/assets/tarot/JD.svg?v=2",
  "Q♦": "/static/assets/tarot/QD.svg?v=2",
  "K♦": "/static/assets/tarot/KD.svg?v=2",
  "A♣": "/static/assets/tarot/AC.svg",
  "2♣": "/static/assets/tarot/2C.svg",
  "3♣": "/static/assets/tarot/3C.svg",
  "4♣": "/static/assets/tarot/4C.svg",
  "5♣": "/static/assets/tarot/5C.svg",
  "6♣": "/static/assets/tarot/6C.svg",
  "7♣": "/static/assets/tarot/7C.svg",
  "8♣": "/static/assets/tarot/8C.svg",
  "9♣": "/static/assets/tarot/9C.svg",
  "T♣": "/static/assets/tarot/TC.svg",
  "J♣": "/static/assets/tarot/JC.svg",
  "Q♣": "/static/assets/tarot/QC.svg",
  "K♣": "/static/assets/tarot/KC.svg",
  "A♥": "/static/assets/tarot/AH.svg",
  "2♥": "/static/assets/tarot/2H.svg",
  "3♥": "/static/assets/tarot/3H.svg",
  "4♥": "/static/assets/tarot/4H.svg",
  "5♥": "/static/assets/tarot/5H.svg",
  "6♥": "/static/assets/tarot/6H.svg",
  "7♥": "/static/assets/tarot/7H.svg",
  "8♥": "/static/assets/tarot/8H.svg",
  "9♥": "/static/assets/tarot/9H.svg",
  "T♥": "/static/assets/tarot/TH.svg",
  "J♥": "/static/assets/tarot/JH.svg",
  "Q♥": "/static/assets/tarot/QH.svg",
  "K♥": "/static/assets/tarot/KH.svg",
};

// 4-color deck overrides for full-card Tarot SVGs (blue Diamonds, green Clubs).
const TAROT_FULL_CARDS_4C = {
  "A♦": "/static/assets/tarot/4c/AD.svg",
  "2♦": "/static/assets/tarot/4c/2D.svg",
  "3♦": "/static/assets/tarot/4c/3D.svg",
  "4♦": "/static/assets/tarot/4c/4D.svg",
  "5♦": "/static/assets/tarot/4c/5D.svg",
  "6♦": "/static/assets/tarot/4c/6D.svg",
  "7♦": "/static/assets/tarot/4c/7D.svg",
  "8♦": "/static/assets/tarot/4c/8D.svg",
  "9♦": "/static/assets/tarot/4c/9D.svg",
  "T♦": "/static/assets/tarot/4c/TD.svg",
  "J♦": "/static/assets/tarot/4c/JD.svg",
  "Q♦": "/static/assets/tarot/4c/QD.svg",
  "K♦": "/static/assets/tarot/4c/KD.svg?v=2",
  "A♣": "/static/assets/tarot/4c/AC.svg",
  "2♣": "/static/assets/tarot/4c/2C.svg",
  "3♣": "/static/assets/tarot/4c/3C.svg",
  "4♣": "/static/assets/tarot/4c/4C.svg",
  "5♣": "/static/assets/tarot/4c/5C.svg",
  "6♣": "/static/assets/tarot/4c/6C.svg",
  "7♣": "/static/assets/tarot/4c/7C.svg",
  "8♣": "/static/assets/tarot/4c/8C.svg",
  "9♣": "/static/assets/tarot/4c/9C.svg",
  "T♣": "/static/assets/tarot/4c/TC.svg",
  "J♣": "/static/assets/tarot/4c/JC.svg",
  "Q♣": "/static/assets/tarot/4c/QC.svg",
  "K♣": "/static/assets/tarot/4c/KC.svg",
};

// Figure-only vectorized Tarot artwork rendered inside the Marseille frame + indices.
const TAROT_CUSTOM_ART = {};

/**
 * Jodorowsky's Tarot (Tarot de Marseille / Jodorowsky–Camoin woodcut aesthetic):
 * Warm parchment stock, bold black woodcut ink outlines, primary vermilion/cobalt/
 * ochre/emerald pigments, radiant Marseille Ace medallion, and woodcut court figures
 * (designed so custom vectorized face cards can drop straight into `renderTarotCourtHalf`).
 */
function renderTarotCourtHalf(rank, suit, color, theme) {
  const suitPath = SUIT_PATHS[suit] || SUIT_PATHS["♠"];
  const ink = theme.ink || "#141210";
  const red = theme.crimson || "#c82b24";
  const blue = theme.royalBlue || "#1f4d99";
  const gold = theme.gold || "#e0a81e";
  const green = theme.emerald || "#1d7843";
  const skin = theme.skin || "#f2cfab";

  const rays = `
    <g stroke="${gold}" stroke-width="1.2" opacity="0.85">
      <line x1="50" y1="30" x2="50" y2="21"/>
      <line x1="50" y1="30" x2="38" y2="23"/>
      <line x1="50" y1="30" x2="62" y2="23"/>
      <line x1="50" y1="30" x2="32" y2="30"/>
      <line x1="50" y1="30" x2="68" y2="30"/>
    </g>
    <circle cx="50" cy="36" r="13.5" fill="${gold}" fill-opacity="0.22" stroke="${ink}" stroke-width="0.9" stroke-dasharray="2 1.5"/>
  `;

  if (rank === "K") {
    return `
      ${rays}
      <path d="M27,70 L31,51 Q50,45 69,51 L73,70 Z" fill="${red}" stroke="${ink}" stroke-width="1.35"/>
      <path d="M35,70 L38,53 L50,59 L62,53 L65,70 Z" fill="${blue}" stroke="${ink}" stroke-width="1.2"/>
      <path d="M45,56 L50,69 L55,56 Z" fill="${gold}" stroke="${ink}" stroke-width="1"/>
      <path d="M41,50 L50,55 L59,50 L56,47 L44,47 Z" fill="${gold}" stroke="${ink}" stroke-width="1"/>
      <ellipse cx="50" cy="39" rx="7.6" ry="8.4" fill="${skin}" stroke="${ink}" stroke-width="1.25"/>
      <path d="M42.5,38 C40,42 41,47 44,48 L45,42 Z M57.5,38 C60,42 59,47 56,48 L55,42 Z" fill="${blue}" stroke="${ink}" stroke-width="1"/>
      <path d="M44,43 Q50,50 56,43 Q50,47 44,43 Z" fill="${blue}" stroke="${ink}" stroke-width="1"/>
      <circle cx="47.3" cy="38" r="1.05" fill="${ink}"/>
      <circle cx="52.7" cy="38" r="1.05" fill="${ink}"/>
      <path d="M49.5,39.5 L49.5,41.6 L50.8,41.6" fill="none" stroke="${ink}" stroke-width="0.9"/>
      <path d="M41.5,33 L40,25 L45.5,29 L50,23 L54.5,29 L60,25 L58.5,33 Z" fill="${gold}" stroke="${ink}" stroke-width="1.2"/>
      <circle cx="50" cy="23" r="1.4" fill="${red}" stroke="${ink}" stroke-width="0.8"/>
      <line x1="65" y1="68" x2="65" y2="33" stroke="${ink}" stroke-width="2.2"/>
      <line x1="65" y1="66" x2="65" y2="34" stroke="${gold}" stroke-width="1"/>
      <line x1="60.5" y1="49" x2="69.5" y2="49" stroke="${ink}" stroke-width="2"/>
      <g transform="translate(34, 42) scale(0.55)">
        <path d="${suitPath}" fill="${color}" stroke="${ink}" stroke-width="1.3"/>
      </g>
    `;
  }

  if (rank === "Q") {
    return `
      ${rays}
      <path d="M28,70 L33,51 Q50,46 67,51 L72,70 Z" fill="${blue}" stroke="${ink}" stroke-width="1.35"/>
      <path d="M36,70 L40,52 L50,60 L60,52 L64,70 Z" fill="${red}" stroke="${ink}" stroke-width="1.2"/>
      <path d="M44,54 L50,67 L56,54 Z" fill="${gold}" stroke="${ink}" stroke-width="1"/>
      <path d="M42,35 C37,40 36,49 38,53 L43,49 Z M58,35 C63,40 64,49 62,53 L57,49 Z" fill="${green}" stroke="${ink}" stroke-width="1.15"/>
      <ellipse cx="50" cy="39.5" rx="7.2" ry="8" fill="${skin}" stroke="${ink}" stroke-width="1.25"/>
      <circle cx="47.4" cy="38.5" r="1.05" fill="${ink}"/>
      <circle cx="52.6" cy="38.5" r="1.05" fill="${ink}"/>
      <path d="M48,43 Q50,44.6 52,43" fill="none" stroke="${red}" stroke-width="1"/>
      <path d="M42,33.5 L42.5,26.5 L46.5,30 L50,24.5 L53.5,30 L57.5,26.5 L58,33.5 Z" fill="${gold}" stroke="${ink}" stroke-width="1.2"/>
      <circle cx="50" cy="24.5" r="1.3" fill="${blue}" stroke="${ink}" stroke-width="0.8"/>
      <path d="M62,54 L68,54 L66.5,60 L63.5,60 Z" fill="${gold}" stroke="${ink}" stroke-width="1.1"/>
      <line x1="65" y1="60" x2="65" y2="66" stroke="${ink}" stroke-width="1.6"/>
      <line x1="62" y1="66" x2="68" y2="66" stroke="${ink}" stroke-width="1.6"/>
      <g transform="translate(35, 42) scale(0.55)">
        <path d="${suitPath}" fill="${color}" stroke="${ink}" stroke-width="1.3"/>
      </g>
    `;
  }

  return `
    ${rays}
    <path d="M29,70 L34,51 Q50,46 66,51 L71,70 Z" fill="${green}" stroke="${ink}" stroke-width="1.35"/>
    <path d="M38,70 L41,53 L50,62 L59,53 L62,70 Z" fill="${gold}" stroke="${ink}" stroke-width="1.15"/>
    <line x1="50" y1="53" x2="50" y2="70" stroke="${ink}" stroke-width="1.2"/>
    <path d="M42,49 L50,55 L58,49 Z" fill="${red}" stroke="${ink}" stroke-width="1.05"/>
    <ellipse cx="50" cy="39.5" rx="7.2" ry="8" fill="${skin}" stroke="${ink}" stroke-width="1.25"/>
    <path d="M42.5,37 C40.5,41 41.5,46 44,47 Z M57.5,37 C59.5,41 58.5,46 56,47 Z" fill="${gold}" stroke="${ink}" stroke-width="1"/>
    <circle cx="47.4" cy="38.5" r="1.05" fill="${ink}"/>
    <circle cx="52.6" cy="38.5" r="1.05" fill="${ink}"/>
    <path d="M48.2,43.2 Q50,44.4 51.8,43.2" fill="none" stroke="${ink}" stroke-width="0.95"/>
    <path d="M40.5,34 Q50,25.5 59.5,34 L57.5,35.5 L42.5,35.5 Z" fill="${red}" stroke="${ink}" stroke-width="1.2"/>
    <path d="M55,29 C61,24 65,25 63,31" fill="none" stroke="${gold}" stroke-width="2" stroke-linecap="round"/>
    <path d="M55,29 C61,24 65,25 63,31" fill="none" stroke="${ink}" stroke-width="0.8" stroke-linecap="round"/>
    <line x1="65" y1="68" x2="62" y2="38" stroke="${ink}" stroke-width="2.4" stroke-linecap="round"/>
    <line x1="65" y1="67" x2="62" y2="39" stroke="${gold}" stroke-width="1.1" stroke-linecap="round"/>
    <g transform="translate(35, 42) scale(0.55)">
      <path d="${suitPath}" fill="${color}" stroke="${ink}" stroke-width="1.3"/>
    </g>
  `;
}

function renderTarotCard(rank, displayRank, suit, color, theme) {
  const suitPath = SUIT_PATHS[suit] || SUIT_PATHS["♠"];
  const ink = theme.ink || "#141210";
  const gold = theme.gold || "#e0a81e";
  const red = theme.crimson || "#c82b24";
  const blue = theme.royalBlue || "#1f4d99";
  const green = theme.emerald || "#1d7843";
  const rankFontSize = displayRank === "10" ? 13 : 15;

  const tarotFrame = `
    <rect x="4.2" y="4.2" width="91.6" height="131.6" rx="5.5" fill="none" stroke="${ink}" stroke-width="1.35"/>
    <rect x="6.6" y="6.6" width="86.8" height="126.8" rx="3.5" fill="none" stroke="${ink}" stroke-width="0.7"/>
    <line x1="25" y1="10.2" x2="75" y2="10.2" stroke="${gold}" stroke-width="1.4"/>
    <line x1="25" y1="129.8" x2="75" y2="129.8" stroke="${gold}" stroke-width="1.4"/>
    <circle cx="50" cy="10.2" r="2.1" fill="${red}" stroke="${ink}" stroke-width="0.8"/>
    <circle cx="50" cy="129.8" r="2.1" fill="${red}" stroke="${ink}" stroke-width="0.8"/>
  `;

  const indices = `
    <text x="12.5" y="21.5" text-anchor="middle" font-family="${theme.font}"
          font-size="${rankFontSize}" font-weight="800" fill="${color}" letter-spacing="-0.6">${displayRank}</text>
    <g transform="translate(12.5, 31.5) scale(0.5)">
      <path d="${suitPath}" fill="${color}" stroke="${ink}" stroke-width="1.1"/>
    </g>
    <g transform="rotate(180, 50, 70)">
      <text x="12.5" y="21.5" text-anchor="middle" font-family="${theme.font}"
            font-size="${rankFontSize}" font-weight="800" fill="${color}" letter-spacing="-0.6">${displayRank}</text>
      <g transform="translate(12.5, 31.5) scale(0.5)">
        <path d="${suitPath}" fill="${color}" stroke="${ink}" stroke-width="1.1"/>
      </g>
    </g>
  `;

  const customArtUrl = TAROT_CUSTOM_ART[`${rank}${suit}`];
  if (customArtUrl) {
    return `
      ${tarotFrame}
      <image href="${customArtUrl}" x="18" y="13.5" width="64" height="113" preserveAspectRatio="xMidYMid meet"/>
      ${indices}
    `;
  }

  if (rank === "A") {
    return `
      ${tarotFrame}
      ${indices}
      <g transform="translate(50, 70)">
        <circle cx="0" cy="0" r="27" fill="${gold}" fill-opacity="0.16" stroke="${ink}" stroke-width="1.2"/>
        <circle cx="0" cy="0" r="23" fill="none" stroke="${blue}" stroke-width="1" stroke-dasharray="3 2"/>
        <g stroke="${gold}" stroke-width="1.4">
          <line x1="0" y1="-26" x2="0" y2="-19"/>
          <line x1="0" y1="26" x2="0" y2="19"/>
          <line x1="-26" y1="0" x2="-19" y2="0"/>
          <line x1="26" y1="0" x2="19" y2="0"/>
          <line x1="-18.5" y1="-18.5" x2="-13.5" y2="-13.5"/>
          <line x1="18.5" y1="-18.5" x2="13.5" y2="-13.5"/>
          <line x1="-18.5" y1="18.5" x2="-13.5" y2="13.5"/>
          <line x1="18.5" y1="18.5" x2="13.5" y2="13.5"/>
        </g>
        <path d="M-16,-11 Q-22,0 -16,11" fill="none" stroke="${green}" stroke-width="1.8" stroke-linecap="round"/>
        <path d="M16,-11 Q22,0 16,11" fill="none" stroke="${green}" stroke-width="1.8" stroke-linecap="round"/>
        <g transform="scale(1.85)">
          <path d="${suitPath}" fill="${color}" stroke="${ink}" stroke-width="0.95"/>
        </g>
      </g>
    `;
  }

  if (rank === "J" || rank === "Q" || rank === "K") {
    const clipId = `tarot_court_${rank}_${suit.codePointAt(0)}`;
    const half = renderTarotCourtHalf(rank, suit, color, theme);
    return `
      ${tarotFrame}
      ${indices}
      <defs>
        <clipPath id="${clipId}_top"><rect x="23" y="18" width="54" height="52"/></clipPath>
        <clipPath id="${clipId}_bot"><rect x="23" y="70" width="54" height="52"/></clipPath>
      </defs>
      <rect x="23" y="18" width="54" height="104" rx="2" fill="${theme.courtBg}" stroke="${ink}" stroke-width="1.35"/>
      <g clip-path="url(#${clipId}_top)">${half}</g>
      <g clip-path="url(#${clipId}_bot)">
        <g transform="rotate(180, 50, 70)">${half}</g>
      </g>
      <line x1="23" y1="70" x2="77" y2="70" stroke="${ink}" stroke-width="1.2"/>
      <rect x="23" y="18" width="54" height="104" rx="2" fill="none" stroke="${ink}" stroke-width="1.35"/>
    `;
  }

  const layout = PIP_LAYOUTS[rank] || [];
  const pipScale = rank === "T" || rank === "9" ? 0.72 : 0.82;
  const pips = layout
    .map(([x, y, flip]) => {
      const rot = flip ? " rotate(180)" : "";
      return `<g transform="translate(${x}, ${y})${rot} scale(${pipScale})"><path d="${suitPath}" fill="${color}" stroke="${ink}" stroke-width="1.05"/></g>`;
    })
    .join("");

  return `
    ${tarotFrame}
    ${indices}
    <g transform="translate(50, 70)" opacity="0.22">
      <circle cx="0" cy="0" r="16" fill="none" stroke="${blue}" stroke-width="1"/>
      <path d="M0,-16 L4,-4 L16,0 L4,4 L0,16 L-4,4 L-16,0 L-4,-4 Z" fill="${gold}" stroke="${ink}" stroke-width="0.7"/>
    </g>
    ${pips}
  `;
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

  if (style === "tarot") {
    const key = `${rank}${suit}`;
    const fullUrl = (fourColor && TAROT_FULL_CARDS_4C[key]) || TAROT_FULL_CARDS[key];
    if (fullUrl) {
      return `
        <div class="playing-card ${extraClass}" data-card="${cardStr}" aria-label="${displayRank}${suit}">
          <svg viewBox="0 0 100 140" xmlns="http://www.w3.org/2000/svg" role="img" shape-rendering="geometricPrecision" text-rendering="geometricPrecision">
            <defs>
              <clipPath id="tarot_full_clip">
                <rect x="1" y="1" width="98" height="138" rx="9"/>
              </clipPath>
            </defs>
            <rect x="1" y="1" width="98" height="138" rx="9" fill="#faf6ea"/>
            <image href="${fullUrl}" x="1" y="1" width="98" height="138" preserveAspectRatio="xMidYMid slice" clip-path="url(#tarot_full_clip)"/>
            <rect x="1" y="1" width="98" height="138" rx="9" fill="none" stroke="rgba(20,18,16,0.35)" stroke-width="1.2"/>
          </svg>
        </div>
      `;
    }
    return `
      <div class="playing-card ${extraClass}" data-card="${cardStr}" aria-label="${displayRank}${suit}">
        <svg viewBox="0 0 100 140" xmlns="http://www.w3.org/2000/svg" role="img" shape-rendering="geometricPrecision" text-rendering="geometricPrecision">
          <defs>
            <linearGradient id="${gradId}" x1="0" y1="0" x2="0" y2="1">
              <stop offset="0%" stop-color="${theme.bgTop}"/>
              <stop offset="100%" stop-color="${theme.bgBottom}"/>
            </linearGradient>
          </defs>
          <rect x="1" y="1" width="98" height="138" rx="9" fill="url(#${gradId})" stroke="${theme.stroke}" stroke-width="1.6"/>
          ${renderTarotCard(rank, displayRank, suit, color, theme)}
        </svg>
      </div>
    `;
  }

  if (style === "deco") {
    return `
      <div class="playing-card ${extraClass}" data-card="${cardStr}" aria-label="${displayRank}${suit}">
        <svg viewBox="0 0 100 140" xmlns="http://www.w3.org/2000/svg" role="img" shape-rendering="geometricPrecision" text-rendering="geometricPrecision">
          <defs>
            <linearGradient id="${gradId}" x1="0" y1="0" x2="0" y2="1">
              <stop offset="0%" stop-color="${theme.bgTop}"/>
              <stop offset="100%" stop-color="${theme.bgBottom}"/>
            </linearGradient>
          </defs>
          <rect x="1" y="1" width="98" height="138" rx="9" fill="url(#${gradId})" stroke="${theme.stroke}" stroke-width="1.5"/>
          ${renderArtDecoCard(rank, displayRank, suit, color, theme)}
        </svg>
      </div>
    `;
  }

  if (style === "minimal") {
    return `
      <div class="playing-card ${extraClass}" data-card="${cardStr}" aria-label="${displayRank}${suit}">
        <svg viewBox="0 0 100 140" xmlns="http://www.w3.org/2000/svg" role="img" shape-rendering="geometricPrecision" text-rendering="geometricPrecision">
          <defs>
            <linearGradient id="${gradId}" x1="0" y1="0" x2="0" y2="1">
              <stop offset="0%" stop-color="${theme.bgTop}"/>
              <stop offset="100%" stop-color="${theme.bgBottom}"/>
            </linearGradient>
          </defs>
          <rect x="1" y="1" width="98" height="138" rx="9" fill="url(#${gradId})" stroke="${theme.stroke}" stroke-width="1.4"/>
          ${renderSwissMinimalCard(rank, displayRank, suit, color, theme)}
        </svg>
      </div>
    `;
  }

  if (style === "modern") {
    const jumboFont = displayRank === "10" ? 24 : 28;
    return `
      <div class="playing-card ${extraClass}" data-card="${cardStr}" aria-label="${displayRank}${suit}">
        <svg viewBox="0 0 100 140" xmlns="http://www.w3.org/2000/svg" role="img" shape-rendering="geometricPrecision" text-rendering="geometricPrecision">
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

  if (style === "classic_jumbo") {
    const rankFontSize = displayRank === "10" ? 18.5 : 21;
    const rankLetterSpacing = displayRank === "10" ? "-1.7" : "-0.5";
    return `
      <div class="playing-card ${extraClass}" data-card="${cardStr}" aria-label="${displayRank}${suit}">
        <svg viewBox="0 0 100 140" xmlns="http://www.w3.org/2000/svg" role="img" shape-rendering="geometricPrecision" text-rendering="geometricPrecision">
          <defs>
            <linearGradient id="${gradId}" x1="0" y1="0" x2="0" y2="1">
              <stop offset="0%" stop-color="${theme.bgTop}"/>
              <stop offset="100%" stop-color="${theme.bgBottom}"/>
            </linearGradient>
          </defs>
          <rect x="1" y="1" width="98" height="138" rx="9" fill="url(#${gradId})" stroke="${theme.stroke}" stroke-width="1.5"/>
          <!-- Top-left jumbo classic serif index -->
          <text x="14.5" y="25.5" text-anchor="middle" font-family="${theme.font}"
                font-size="${rankFontSize}" font-weight="800" fill="${color}" letter-spacing="${rankLetterSpacing}">${displayRank}</text>
          <g transform="translate(14.5, 40) scale(0.76)">
            <path d="${suitPath}" fill="${color}"/>
          </g>
          <!-- Bottom-right jumbo classic serif index -->
          <g transform="rotate(180, 50, 70)">
            <text x="14.5" y="25.5" text-anchor="middle" font-family="${theme.font}"
                  font-size="${rankFontSize}" font-weight="800" fill="${color}" letter-spacing="${rankLetterSpacing}">${displayRank}</text>
            <g transform="translate(14.5, 40) scale(0.76)">
              <path d="${suitPath}" fill="${color}"/>
            </g>
          </g>
          <!-- Proportionally scaled Classic French center artwork -->
          <g transform="translate(50, 70) scale(0.74) translate(-50, -70)">
            ${renderCenterArt(rank, suit, color, "classic", theme)}
          </g>
        </svg>
      </div>
    `;
  }

  const rankFontSize = displayRank === "10" ? 13 : 15;
  return `
    <div class="playing-card ${extraClass}" data-card="${cardStr}" aria-label="${displayRank}${suit}">
      <svg viewBox="0 0 100 140" xmlns="http://www.w3.org/2000/svg" role="img" shape-rendering="geometricPrecision" text-rendering="geometricPrecision">
        <defs>
          <linearGradient id="${gradId}" x1="0" y1="0" x2="0" y2="1">
            <stop offset="0%" stop-color="${theme.bgTop}"/>
            <stop offset="100%" stop-color="${theme.bgBottom}"/>
          </linearGradient>
        </defs>
        <rect x="1" y="1" width="98" height="138" rx="9" fill="url(#${gradId})" stroke="${theme.stroke}" stroke-width="1.5"/>
        ${theme.innerBorder}
        <!-- Top-left index -->
        <text x="11.5" y="21" text-anchor="middle" font-family="${theme.font}"
              font-size="${rankFontSize}" font-weight="800" fill="${color}" letter-spacing="-0.6">${displayRank}</text>
        <g transform="translate(11.5, 31) scale(0.52)">
          <path d="${suitPath}" fill="${color}"/>
        </g>
        <!-- Bottom-right index -->
        <g transform="rotate(180, 50, 70)">
          <text x="11.5" y="21" text-anchor="middle" font-family="${theme.font}"
                font-size="${rankFontSize}" font-weight="800" fill="${color}" letter-spacing="-0.6">${displayRank}</text>
          <g transform="translate(11.5, 31) scale(0.52)">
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
    deco: { rim: "#faf5e8", bg1: "#114234", bg2: "#072119", accent: "#d4af57" },
    minimal: { rim: "#ffffff", bg1: "#c82333", bg2: "#991624", accent: "#ffffff" },
    tarot: { rim: "#f6ecd4", bg1: "#18356b", bg2: "#0d1f42", accent: "#e0a81e" },
  };
  const pal = palettes[style] || palettes.classic;
  const uid = `cb_${style}`;

  // Bold, high-contrast Marseille Tarot card backs (crisp pure inline SVG that scales cleanly at any size)
  if (style === "tarot") {
    // Le Soleil — Cobalt & Gold Marseille Sun
    return `
      <div class="playing-card card-back ${extraClass}" aria-label="Hidden card">
        <svg viewBox="0 0 100 140" xmlns="http://www.w3.org/2000/svg" role="img" shape-rendering="geometricPrecision">
          <rect x="1" y="1" width="98" height="138" rx="9" fill="#f7f0e2" stroke="#181611" stroke-width="1.8"/>
          <rect x="7" y="7" width="86" height="126" rx="4.5" fill="#1d4486" stroke="#181611" stroke-width="1.6"/>
          <rect x="12" y="12" width="76" height="116" rx="2" fill="none" stroke="#eab308" stroke-width="1.5"/>
          <circle cx="19" cy="19" r="2.8" fill="#eab308" stroke="#181611" stroke-width="1"/>
          <circle cx="81" cy="19" r="2.8" fill="#eab308" stroke="#181611" stroke-width="1"/>
          <circle cx="19" cy="121" r="2.8" fill="#eab308" stroke="#181611" stroke-width="1"/>
          <circle cx="81" cy="121" r="2.8" fill="#eab308" stroke="#181611" stroke-width="1"/>
          <g transform="translate(50,70)">
            <path d="M0,-33 L6,-12 L23,-23 L12,-6 L33,0 L12,6 L23,23 L6,12 L0,33 L-6,12 L-23,23 L-12,6 L-33,0 L-12,-6 L-23,-23 L-6,-12 Z"
                  fill="#eab308" stroke="#181611" stroke-width="1.6" stroke-linejoin="round"/>
            <circle cx="0" cy="0" r="13.5" fill="#d93829" stroke="#181611" stroke-width="1.6"/>
            <circle cx="0" cy="0" r="7" fill="#f7f0e2" stroke="#181611" stroke-width="1.4"/>
            <circle cx="0" cy="0" r="2.6" fill="#1d4486"/>
          </g>
        </svg>
      </div>
    `;
  }

  if (style === "tarot_moon") {
    // La Lune — Midnight Indigo, Crescent & Star
    return `
      <div class="playing-card card-back ${extraClass}" aria-label="Hidden card">
        <svg viewBox="0 0 100 140" xmlns="http://www.w3.org/2000/svg" role="img" shape-rendering="geometricPrecision">
          <rect x="1" y="1" width="98" height="138" rx="9" fill="#f7f0e2" stroke="#181611" stroke-width="1.8"/>
          <rect x="7" y="7" width="86" height="126" rx="4.5" fill="#122140" stroke="#181611" stroke-width="1.6"/>
          <rect x="12" y="12" width="76" height="116" rx="2" fill="none" stroke="#93c5fd" stroke-width="1.4"/>
          <path d="M50,21 L52.5,27 L59,29.5 L52.5,32 L50,38 L47.5,32 L41,29.5 L47.5,27 Z" fill="#eab308" stroke="#181611" stroke-width="1"/>
          <path d="M50,102 L52.5,108 L59,110.5 L52.5,113 L50,119 L47.5,113 L41,110.5 L47.5,108 Z" fill="#eab308" stroke="#181611" stroke-width="1"/>
          <g transform="translate(50,70)">
            <circle cx="0" cy="0" r="24" fill="#1e3a6d" stroke="#eab308" stroke-width="1.6"/>
            <path d="M6,-16 A16,16 0 1,0 6,16 A12.5,12.5 0 1,1 6,-16 Z" fill="#eab308" stroke="#181611" stroke-width="1.5" stroke-linejoin="round"/>
            <path d="M8,-9 L10.2,-2.2 L17,0 L10.2,2.2 L8,9 L5.8,2.2 L-1,0 L5.8,-2.2 Z" fill="#f7f0e2" stroke="#181611" stroke-width="1.2"/>
          </g>
        </svg>
      </div>
    `;
  }

  if (style === "tarot_chalice") {
    // Coupes — Crimson & Gold Sacred Diamond Medallion
    return `
      <div class="playing-card card-back ${extraClass}" aria-label="Hidden card">
        <svg viewBox="0 0 100 140" xmlns="http://www.w3.org/2000/svg" role="img" shape-rendering="geometricPrecision">
          <rect x="1" y="1" width="98" height="138" rx="9" fill="#f7f0e2" stroke="#181611" stroke-width="1.8"/>
          <rect x="7" y="7" width="86" height="126" rx="4.5" fill="#8f1d1d" stroke="#181611" stroke-width="1.6"/>
          <rect x="12" y="12" width="76" height="116" rx="2" fill="none" stroke="#eab308" stroke-width="1.5"/>
          <polygon points="50,18 57,28 50,38 43,28" fill="#eab308" stroke="#181611" stroke-width="1.3"/>
          <polygon points="50,102 57,112 50,122 43,112" fill="#eab308" stroke="#181611" stroke-width="1.3"/>
          <g transform="translate(50,70)">
            <polygon points="0,-29 25,0 0,29 -25,0" fill="#eab308" stroke="#181611" stroke-width="1.7" stroke-linejoin="round"/>
            <polygon points="0,-19 16,0 0,19 -16,0" fill="#f7f0e2" stroke="#181611" stroke-width="1.5"/>
            <polygon points="0,-10 8.5,0 0,10 -8.5,0" fill="#d93829" stroke="#181611" stroke-width="1.3"/>
            <circle cx="0" cy="0" r="3" fill="#eab308"/>
          </g>
        </svg>
      </div>
    `;
  }

  if (style === "tarot_swords") {
    // Épées — Forest Emerald, Crossed Blades & Rose
    return `
      <div class="playing-card card-back ${extraClass}" aria-label="Hidden card">
        <svg viewBox="0 0 100 140" xmlns="http://www.w3.org/2000/svg" role="img" shape-rendering="geometricPrecision">
          <rect x="1" y="1" width="98" height="138" rx="9" fill="#f7f0e2" stroke="#181611" stroke-width="1.8"/>
          <rect x="7" y="7" width="86" height="126" rx="4.5" fill="#144d3a" stroke="#181611" stroke-width="1.6"/>
          <rect x="12" y="12" width="76" height="116" rx="2" fill="none" stroke="#eab308" stroke-width="1.5"/>
          <g transform="translate(50,70)">
            <g transform="rotate(36)">
              <rect x="-2.4" y="-36" width="4.8" height="72" rx="2" fill="#93c5fd" stroke="#181611" stroke-width="1.4"/>
              <rect x="-9" y="14" width="18" height="4" rx="1.5" fill="#eab308" stroke="#181611" stroke-width="1.2"/>
              <rect x="-9" y="-18" width="18" height="4" rx="1.5" fill="#eab308" stroke="#181611" stroke-width="1.2"/>
            </g>
            <g transform="rotate(-36)">
              <rect x="-2.4" y="-36" width="4.8" height="72" rx="2" fill="#93c5fd" stroke="#181611" stroke-width="1.4"/>
              <rect x="-9" y="14" width="18" height="4" rx="1.5" fill="#eab308" stroke="#181611" stroke-width="1.2"/>
              <rect x="-9" y="-18" width="18" height="4" rx="1.5" fill="#eab308" stroke="#181611" stroke-width="1.2"/>
            </g>
            <circle cx="0" cy="0" r="12" fill="#d93829" stroke="#181611" stroke-width="1.6"/>
            <circle cx="0" cy="0" r="5.5" fill="#eab308" stroke="#181611" stroke-width="1.3"/>
          </g>
        </svg>
      </div>
    `;
  }

  if (style === "tarot_wheel") {
    // La Roue de Fortune — Imperial Amethyst & Gold Wheel
    return `
      <div class="playing-card card-back ${extraClass}" aria-label="Hidden card">
        <svg viewBox="0 0 100 140" xmlns="http://www.w3.org/2000/svg" role="img" shape-rendering="geometricPrecision">
          <rect x="1" y="1" width="98" height="138" rx="9" fill="#f7f0e2" stroke="#181611" stroke-width="1.8"/>
          <rect x="7" y="7" width="86" height="126" rx="4.5" fill="#4c1d4b" stroke="#181611" stroke-width="1.6"/>
          <rect x="12" y="12" width="76" height="116" rx="2" fill="none" stroke="#eab308" stroke-width="1.5"/>
          <circle cx="19" cy="19" r="2.8" fill="#93c5fd" stroke="#181611" stroke-width="1"/>
          <circle cx="81" cy="19" r="2.8" fill="#93c5fd" stroke="#181611" stroke-width="1"/>
          <circle cx="19" cy="121" r="2.8" fill="#93c5fd" stroke="#181611" stroke-width="1"/>
          <circle cx="81" cy="121" r="2.8" fill="#93c5fd" stroke="#181611" stroke-width="1"/>
          <g transform="translate(50,70)">
            <circle cx="0" cy="0" r="26" fill="#eab308" stroke="#181611" stroke-width="1.7"/>
            <circle cx="0" cy="0" r="20" fill="#2d1030" stroke="#181611" stroke-width="1.4"/>
            <line x1="0" y1="-20" x2="0" y2="20" stroke="#eab308" stroke-width="2.2"/>
            <line x1="-20" y1="0" x2="20" y2="0" stroke="#eab308" stroke-width="2.2"/>
            <line x1="-14" y1="-14" x2="14" y2="14" stroke="#93c5fd" stroke-width="1.8"/>
            <line x1="14" y1="-14" x2="-14" y2="14" stroke="#93c5fd" stroke-width="1.8"/>
            <circle cx="0" cy="0" r="8" fill="#d93829" stroke="#181611" stroke-width="1.5"/>
            <circle cx="0" cy="0" r="3.2" fill="#f7f0e2"/>
          </g>
        </svg>
      </div>
    `;
  }

  if (style === "deco") {
    return `
      <div class="playing-card card-back ${extraClass}" aria-label="Hidden card">
        <svg viewBox="0 0 100 140" xmlns="http://www.w3.org/2000/svg" role="img" shape-rendering="geometricPrecision" text-rendering="geometricPrecision">
          <defs>
            <linearGradient id="${uid}_bg" x1="0" y1="0" x2="100" y2="140" gradientUnits="userSpaceOnUse">
              <stop offset="0%" stop-color="${pal.bg1}"/>
              <stop offset="100%" stop-color="${pal.bg2}"/>
            </linearGradient>
            <pattern id="${uid}_fan" width="20" height="16" patternUnits="userSpaceOnUse">
              <path d="M0,16 A10,10 0 0,1 20,16 M10,16 L10,6 M10,16 L3,9 M10,16 L17,9"
                    stroke="${pal.accent}" stroke-opacity="0.34" stroke-width="0.85" fill="none"/>
            </pattern>
          </defs>
          <rect x="1" y="1" width="98" height="138" rx="9" fill="${pal.rim}" stroke="${pal.accent}" stroke-opacity="0.55" stroke-width="1.5"/>
          <rect x="7" y="7" width="86" height="126" rx="4" fill="url(#${uid}_bg)" stroke="${pal.accent}" stroke-width="1.4"/>
          <rect x="11" y="11" width="78" height="118" rx="2" fill="url(#${uid}_fan)" stroke="${pal.accent}" stroke-opacity="0.55" stroke-width="0.9"/>
          <polygon points="50,48 66,70 50,92 34,70" fill="${pal.bg2}" stroke="${pal.accent}" stroke-width="1.4"/>
          <polygon points="50,55 60,70 50,85 40,70" fill="none" stroke="${pal.accent}" stroke-opacity="0.7" stroke-width="0.9"/>
          <polygon points="50,63 54.5,70 50,77 45.5,70" fill="${pal.accent}"/>
        </svg>
      </div>
    `;
  }

  if (style === "minimal") {
    return `
      <div class="playing-card card-back ${extraClass}" aria-label="Hidden card">
        <svg viewBox="0 0 100 140" xmlns="http://www.w3.org/2000/svg" role="img" shape-rendering="geometricPrecision" text-rendering="geometricPrecision">
          <defs>
            <linearGradient id="${uid}_bg" x1="0" y1="0" x2="0" y2="140" gradientUnits="userSpaceOnUse">
              <stop offset="0%" stop-color="${pal.bg1}"/>
              <stop offset="100%" stop-color="${pal.bg2}"/>
            </linearGradient>
            <pattern id="${uid}_grid" width="10" height="10" patternUnits="userSpaceOnUse" patternTransform="rotate(45)">
              <line x1="0" y1="0" x2="0" y2="10" stroke="#ffffff" stroke-opacity="0.16" stroke-width="1.2"/>
            </pattern>
          </defs>
          <rect x="1" y="1" width="98" height="138" rx="9" fill="${pal.rim}" stroke="#d1d9e4" stroke-width="1.4"/>
          <rect x="8" y="8" width="84" height="124" rx="5" fill="url(#${uid}_bg)"/>
          <rect x="8" y="8" width="84" height="124" rx="5" fill="url(#${uid}_grid)"/>
          <rect x="36" y="56" width="28" height="28" rx="2" fill="none" stroke="#ffffff" stroke-width="1.8" transform="rotate(45 50 70)"/>
          <rect x="46.5" y="62" width="7" height="16" rx="1" fill="#ffffff"/>
          <rect x="42" y="66.5" width="16" height="7" rx="1" fill="#ffffff"/>
        </svg>
      </div>
    `;
  }
  return `
    <div class="playing-card card-back ${extraClass}" aria-label="Hidden card">
      <svg viewBox="0 0 100 140" xmlns="http://www.w3.org/2000/svg" role="img" shape-rendering="geometricPrecision" text-rendering="geometricPrecision">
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
