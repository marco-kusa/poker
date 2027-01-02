/**
 * Modular pure-SVG casino chip stack renderer with authentic Las Vegas
 * denominations and clay-composite edge-spot styling.
 *
 * Denominations:
 *   $1 (Ivory), $5 (Red), $25 (Green), $100 (Black), $500 (Purple),
 *   $1,000 (Gold), $5,000 (Orange), $25,000 (Teal), $100,000 (Platinum)
 */

export const CASINO_DENOMINATIONS = [
  {
    value: 100000,
    label: "$100K",
    body: "#4a5363",
    rim: "#2c323d",
    spot: "#e8c468",
    inlay: "#d6dbe3",
  },
  {
    value: 25000,
    label: "$25K",
    body: "#14828c",
    rim: "#0a4f57",
    spot: "#f2d68a",
    inlay: "#d7f5f7",
  },
  {
    value: 5000,
    label: "$5K",
    body: "#d95b26",
    rim: "#8f3410",
    spot: "#f7f4ed",
    inlay: "#fde3d7",
  },
  {
    value: 1000,
    label: "$1K",
    body: "#e3aa22",
    rim: "#996c0b",
    spot: "#2c2219",
    inlay: "#fcf0c8",
  },
  {
    value: 500,
    label: "$500",
    body: "#6f328a",
    rim: "#451b59",
    spot: "#f0dcf7",
    inlay: "#e6cff0",
  },
  {
    value: 100,
    label: "$100",
    body: "#232830",
    rim: "#101318",
    spot: "#e5c16c",
    inlay: "#3d4552",
  },
  {
    value: 25,
    label: "$25",
    body: "#1f7d48",
    rim: "#0f4d2a",
    spot: "#f2d991",
    inlay: "#d4f2e0",
  },
  {
    value: 5,
    label: "$5",
    body: "#c92a32",
    rim: "#80151b",
    spot: "#f5f2eb",
    inlay: "#fad9db",
  },
  {
    value: 1,
    label: "$1",
    body: "#eceae2",
    rim: "#b5b0a2",
    spot: "#285399",
    inlay: "#ffffff",
  },
];

/**
 * Break an integer dollar amount into authentic casino chip denominations.
 * When `realistic` is true (used for player stacks), breaks down larger chips
 * into practical working denominations (e.g. $2,000 -> 1×$1K, 1×$500, 4×$100,
 * 3×$25, 5×$5) so a player always has change for real bets like $165.
 * Returns an array of `{ denom, count }` ordered highest-to-lowest denomination.
 */
export function breakDownChips(amount, { realistic = false } = {}) {
  let rem = Math.max(0, Math.floor(Number(amount) || 0));
  if (rem === 0) return [];

  const counts = new Map();
  for (const denom of CASINO_DENOMINATIONS) {
    if (rem >= denom.value) {
      const count = Math.floor(rem / denom.value);
      rem -= count * denom.value;
      counts.set(denom.value, count);
    }
  }

  if (realistic && amount >= 25) {
    // Working denomination floor scales with stack size
    const floorValue =
      amount >= 100000 ? 500 : amount >= 25000 ? 100 : amount >= 10000 ? 25 : 5;

    for (let i = 0; i < CASINO_DENOMINATIONS.length - 1; i++) {
      const cur = CASINO_DENOMINATIONS[i];
      const next = CASINO_DENOMINATIONS[i + 1];
      if (cur.value <= floorValue) break;

      const curCount = counts.get(cur.value) || 0;
      if (curCount <= 0) continue;

      // Sum value currently held in all denominations strictly smaller than `cur`
      let lowerTotal = 0;
      for (let j = i + 1; j < CASINO_DENOMINATIONS.length; j++) {
        const d = CASINO_DENOMINATIONS[j];
        lowerTotal += (counts.get(d.value) || 0) * d.value;
      }

      // If smaller denominations are sparse (< 35% of `cur`), break 1 chip into `next`
      if (lowerTotal < cur.value * 0.35) {
        counts.set(cur.value, curCount - 1);
        const ratio = Math.floor(cur.value / next.value);
        counts.set(next.value, (counts.get(next.value) || 0) + ratio);
      }
    }
  }

  const breakdown = [];
  for (const denom of CASINO_DENOMINATIONS) {
    const count = counts.get(denom.value) || 0;
    if (count > 0) {
      breakdown.push({ denom, count });
    }
  }
  return breakdown;
}

/**
 * Format a human-readable tooltip describing the exact casino chip breakdown.
 */
export function formatChipBreakdownTooltip(amount, { realistic = false } = {}) {
  const groups = breakDownChips(amount, { realistic });
  if (!groups.length) return "$0";
  const parts = groups.map(
    ({ denom, count }) => `${count}×${denom.label}`
  );
  return `$${Math.floor(amount).toLocaleString()} (${parts.join(", ")})`;
}

/**
 * Build visual columns from a chip breakdown, splitting large counts into
 * tidy casino barrels while respecting `maxColumns` and `maxPerColumn`.
 */
function buildVisualColumns(breakdown, { maxColumns, maxPerColumn }) {
  const cols = [];
  for (const { denom, count } of breakdown) {
    if (cols.length >= maxColumns) break;
    let remaining = count;
    // Allow at most 2 columns for the same denomination unless it's the only denom
    const maxColsForDenom = breakdown.length === 1 ? maxColumns : 2;
    let used = 0;
    while (remaining > 0 && cols.length < maxColumns && used < maxColsForDenom) {
      const h = Math.min(remaining, maxPerColumn);
      cols.push({ denom, height: h });
      remaining -= h;
      used += 1;
    }
  }
  return cols;
}

const VARIANT_CONFIG = {
  stack: {
    rx: 10.2,
    ry: 4.2,
    thickness: 3.4,
    colStep: 21.0,
    maxColumns: 5,
    maxPerColumn: 7,
    padX: 3,
    padTop: 3,
    padBottom: 4,
  },
  pot: {
    rx: 10.2,
    ry: 4.2,
    thickness: 3.4,
    colStep: 21.0,
    maxColumns: 5,
    maxPerColumn: 6,
    padX: 3,
    padTop: 3,
    padBottom: 4,
  },
  bet: {
    rx: 7.8,
    ry: 3.2,
    thickness: 2.6,
    colStep: 16.2,
    maxColumns: 3,
    maxPerColumn: 5,
    padX: 2,
    padTop: 2,
    padBottom: 3,
  },
};

function renderSingleChip(cx, cy, rx, ry, thickness, denom, isTop) {
  const spotW = rx * 0.34;
  const sideLeft = (cx - rx).toFixed(2);
  const sideRight = (cx + rx).toFixed(2);
  const yTop = cy.toFixed(2);
  const yBot = (cy + thickness).toFixed(2);
  const rxS = rx.toFixed(2);
  const ryS = ry.toFixed(2);

  // Cylinder side wall + bottom rim
  let svg = `
    <path d="M ${sideLeft} ${yTop} L ${sideLeft} ${yBot} A ${rxS} ${ryS} 0 0 0 ${sideRight} ${yBot} L ${sideRight} ${yTop} Z"
          fill="${denom.rim}"/>
    <!-- Casino edge spots along the visible front rim -->
    <rect x="${(cx - rx * 0.68).toFixed(2)}" y="${(cy + ry * 0.35).toFixed(2)}"
          width="${(spotW * 0.72).toFixed(2)}" height="${thickness.toFixed(2)}" rx="0.6"
          fill="${denom.spot}" fill-opacity="0.92"/>
    <rect x="${(cx - spotW * 0.42).toFixed(2)}" y="${(cy + ry * 0.78).toFixed(2)}"
          width="${(spotW * 0.84).toFixed(2)}" height="${thickness.toFixed(2)}" rx="0.6"
          fill="${denom.spot}" fill-opacity="0.95"/>
    <rect x="${(cx + rx * 0.42).toFixed(2)}" y="${(cy + ry * 0.35).toFixed(2)}"
          width="${(spotW * 0.72).toFixed(2)}" height="${thickness.toFixed(2)}" rx="0.6"
          fill="${denom.spot}" fill-opacity="0.92"/>
    <!-- Chip top face -->
    <ellipse cx="${cx.toFixed(2)}" cy="${yTop}" rx="${rxS}" ry="${ryS}"
             fill="${denom.body}" stroke="${denom.rim}" stroke-width="0.65"/>
  `;

  // Top chip of each column gets the classic casino inlay & dashed edge ring
  if (isTop) {
    svg += `
      <ellipse cx="${cx.toFixed(2)}" cy="${yTop}" rx="${(rx * 0.78).toFixed(2)}" ry="${(ry * 0.78).toFixed(2)}"
               fill="none" stroke="${denom.spot}" stroke-width="0.9"
               stroke-dasharray="${(rx * 0.36).toFixed(2)} ${(rx * 0.44).toFixed(2)}"/>
      <ellipse cx="${cx.toFixed(2)}" cy="${yTop}" rx="${(rx * 0.46).toFixed(2)}" ry="${(ry * 0.46).toFixed(2)}"
               fill="${denom.inlay}" fill-opacity="0.88" stroke="${denom.rim}" stroke-width="0.45"/>
    `;
  }
  return svg;
}

/**
 * Render an inline SVG representing a real-time casino chip stack for `amount`.
 * `variant` is one of `"stack"` (next to a player), `"pot"` (center pot), or `"bet"` (street bet).
 */
export function renderChipStackSVG(amount, { variant = "stack" } = {}) {
  const realistic = variant === "stack";
  const breakdown = breakDownChips(amount, { realistic });
  if (!breakdown.length) return "";

  const cfg = VARIANT_CONFIG[variant] || VARIANT_CONFIG.stack;
  const cols = buildVisualColumns(breakdown, cfg);
  if (!cols.length) return "";

  const maxH = Math.max(...cols.map((c) => c.height));
  const width = Math.ceil(
    cfg.padX * 2 + cfg.rx * 2 + (cols.length - 1) * cfg.colStep
  );
  const height = Math.ceil(
    cfg.padTop + cfg.ry * 2 + (maxH - 1) * cfg.thickness + cfg.thickness + cfg.padBottom
  );
  const baseY = height - cfg.padBottom - cfg.ry - cfg.thickness;

  // Render shadows first, then chips bottom-to-top per column
  let shadows = "";
  let chips = "";
  cols.forEach((col, ci) => {
    const cx = cfg.padX + cfg.rx + ci * cfg.colStep;
    shadows += `<ellipse cx="${cx.toFixed(2)}" cy="${(baseY + cfg.thickness + 1.2).toFixed(2)}" rx="${(cfg.rx + 1.2).toFixed(2)}" ry="${(cfg.ry + 0.8).toFixed(2)}" fill="#000000" fill-opacity="0.38"/>`;
    for (let i = 0; i < col.height; i++) {
      const cy = baseY - i * cfg.thickness;
      const isTop = i === col.height - 1;
      chips += renderSingleChip(cx, cy, cfg.rx, cfg.ry, cfg.thickness, col.denom, isTop);
    }
  });

  const tooltip = formatChipBreakdownTooltip(amount, { realistic });
  return `
    <svg class="chip-stack-svg chip-stack-${variant}" width="${width}" height="${height}"
         viewBox="0 0 ${width} ${height}" xmlns="http://www.w3.org/2000/svg"
         shape-rendering="geometricPrecision" role="img" aria-label="${tooltip}">
      <title>${tooltip}</title>
      ${shadows}
      ${chips}
    </svg>
  `;
}

// Table felt geometry in SVG coordinates (matches 1100x620 table.svg)
const TABLE_W = 1100;
const TABLE_H = 620;
const FELT_CX = 550;
const FELT_CY = 304;
const SPINE_HALF_X = 225;      // Straight spine half-span so all top/bottom straight seats project straight in
const FELT_BOUND_FLAT_X = 240; // Felt stadium straight half-span (with inner margin)
const FELT_BOUND_CAP_R = 166;  // Felt stadium end-cap radius (with inner margin)

function clamp(v, lo, hi) {
  return Math.max(lo, Math.min(hi, v));
}

/**
 * Clamp a point (x, y) in SVG space strictly inside the rounded stadium felt boundary.
 */
function clampInsideFelt(x, y) {
  const spineX = clamp(x, FELT_CX - FELT_BOUND_FLAT_X, FELT_CX + FELT_BOUND_FLAT_X);
  const dx = x - spineX;
  const dy = y - FELT_CY;
  const dist = Math.hypot(dx, dy);
  if (dist > FELT_BOUND_CAP_R) {
    const scale = FELT_BOUND_CAP_R / dist;
    return [spineX + dx * scale, FELT_CY + dy * scale];
  }
  return [x, y];
}

/**
 * Compute uniform, non-overlapping felt positions `[leftPct, topPct]` for any
 * number of seats (2–9):
 *  - Every seat projects inward along the stadium's perpendicular normal toward
 *    the nearest point on the table's central spine (so all top/bottom straight
 *    players get stacks directly in front of them, and curved-end players project
 *    smoothly inward perpendicular to the rail).
 *  - Distance is computed from each seat's actual bounding-box exit point plus
 *    a uniform clearance gap, keeping every stack at the exact same distance
 *    from its player without overlapping player cards or the center board.
 */
export function computeTableStackPositions(
  seatCoordsPct,
  { canvasWidth = TABLE_W, canvasHeight = TABLE_H } = {}
) {
  const w = Math.max(480, canvasWidth || TABLE_W);
  const h = Math.max(270, canvasHeight || TABLE_H);
  const pxToSvgX = TABLE_W / w;
  const pxToSvgY = TABLE_H / h;

  // Real CSS pixel footprints converted into 1100x620 SVG units
  // (cards sit above seat center; compact info box sits below)
  const seatHalfW = 82 * pxToSvgX;
  const seatTopH = 98 * pxToSvgY;
  const seatBotH = 64 * pxToSvgY;
  const stackHalfW = 46 * pxToSvgX;
  const stackHalfH = 20 * pxToSvgY;
  const uniformClearance = 24 * Math.min(pxToSvgX, pxToSvgY);

  // Center community board + pot + status banner exclusion box (matches raised .table-center)
  const boardHalfW = 232 * pxToSvgX;
  const boardL = FELT_CX - boardHalfW;
  const boardR = FELT_CX + boardHalfW;
  const boardT = FELT_CY - 148 * pxToSvgY;
  const boardB = FELT_CY + 76 * pxToSvgY;

  const raw = seatCoordsPct.map(([sxPct, syPct]) => {
    const sx = (sxPct / 100) * TABLE_W;
    const sy = (syPct / 100) * TABLE_H;

    // Inward unit normal from seat toward nearest point on the stadium spine
    const spineX = clamp(sx, FELT_CX - SPINE_HALF_X, FELT_CX + SPINE_HALF_X);
    const vx = spineX - sx;
    const vy = FELT_CY - sy;
    const len = Math.hypot(vx, vy) || 1;
    const nx = vx / len;
    const ny = vy / len;

    // Exact ray exit distance from the seat's card+box AABB along (nx, ny)
    const seatVertH = ny > 0 ? seatBotH : seatTopH;
    const tx = Math.abs(nx) > 1e-4 ? seatHalfW / Math.abs(nx) : 1e9;
    const ty = Math.abs(ny) > 1e-4 ? seatVertH / Math.abs(ny) : 1e9;
    const tExit = Math.min(tx, ty);

    // Uniform edge-to-edge clearance (15% tighter for top-half players)
    const stackExtent = Math.abs(nx) * stackHalfW + Math.abs(ny) * stackHalfH;
    const baseDist = tExit + uniformClearance + stackExtent;
    const dist = sy < FELT_CY ? baseDist * 0.85 : baseDist;

    const cx = sx + nx * dist;
    const cy = sy + ny * dist;
    // Anchor stack bottom at py = cy + stackHalfH and clamp inside felt
    let [px, py] = clampInsideFelt(cx, cy + stackHalfH);

    // Guarantee clearance from center board, pot & status banner
    const stackH = stackHalfH * 2;
    if (
      px + stackHalfW > boardL &&
      px - stackHalfW < boardR &&
      py > boardT &&
      py - stackH < boardB
    ) {
      if (Math.abs(nx) > Math.abs(ny)) {
        px = px < FELT_CX ? boardL - stackHalfW - 6 : boardR + stackHalfW + 6;
      } else {
        py = py > FELT_CY ? boardB + stackH + 6 : boardT - 6;
      }
      [px, py] = clampInsideFelt(px, py);
    }

    return [px, py];
  });

  // Gentle pairwise repulsion so dense tables never overlap neighboring stacks
  const minDist = Math.max(88, stackHalfW * 2 + 4);
  for (let iter = 0; iter < 3; iter++) {
    for (let i = 0; i < raw.length; i++) {
      for (let j = i + 1; j < raw.length; j++) {
        const dx = raw[j][0] - raw[i][0];
        const dy = raw[j][1] - raw[i][1];
        const d = Math.hypot(dx, dy);
        if (d > 0 && d < minDist) {
          const push = (minDist - d) * 0.5;
          const ux = dx / d;
          const uy = dy / d;
          raw[i] = clampInsideFelt(raw[i][0] - ux * push, raw[i][1] - uy * push);
          raw[j] = clampInsideFelt(raw[j][0] + ux * push, raw[j][1] + uy * push);
        }
      }
    }
  }

  return raw.map(([x, y]) => [
    Number(((x / TABLE_W) * 100).toFixed(2)),
    Number(((y / TABLE_H) * 100).toFixed(2)),
  ]);
}

/**
 * Compute a clean felt position `[leftPct, topPct]` for the table Dealer button
 * well clear of the dealer's chip stack, cards, and community board.
 */
export function computeDealerButtonPosition(
  dealerStackPct,
  { canvasWidth = TABLE_W, canvasHeight = TABLE_H, stackWidthPx = 116 } = {}
) {
  const [sxPct, syPct] = dealerStackPct;
  const w = Math.max(480, canvasWidth || TABLE_W);
  const h = Math.max(270, canvasHeight || TABLE_H);
  const pxToSvgX = TABLE_W / w;
  const pxToSvgY = TABLE_H / h;

  const sx = (sxPct / 100) * TABLE_W;
  const sy = (syPct / 100) * TABLE_H;
  const stackCenterY = sy - 16 * pxToSvgY;

  // Measure real chip-stack half-width + button radius (19px) + generous 22px felt gap
  const effectiveStackW = Math.max(64, stackWidthPx || 116);
  const btnRadiusX = 19 * pxToSvgX;
  const btnRadiusY = 19 * pxToSvgY;
  const gapX = 22 * pxToSvgX;
  const offsetX = (effectiveStackW * 0.5) * pxToSvgX + btnRadiusX + gapX;

  // Place toward the open inner side of the felt (left for right-side seats, right for left/center seats)
  const dirX = sx > FELT_CX + 100 ? -1 : 1;
  let [bx, by] = clampInsideFelt(sx + dirX * offsetX, stackCenterY);

  // Also ensure clearance from the center community board box
  const boardHalfW = 204 * pxToSvgX;
  const boardL = FELT_CX - boardHalfW;
  const boardR = FELT_CX + boardHalfW;
  const boardT = FELT_CY - 114 * pxToSvgY;
  const boardB = FELT_CY + 84 * pxToSvgY;
  if (
    bx + btnRadiusX > boardL &&
    bx - btnRadiusX < boardR &&
    by + btnRadiusY > boardT &&
    by - btnRadiusY < boardB
  ) {
    by = by <= FELT_CY ? boardT - btnRadiusY - 8 : boardB + btnRadiusY + 8;
    [bx, by] = clampInsideFelt(bx, by);
  }

  return [
    Number(((bx / TABLE_W) * 100).toFixed(2)),
    Number(((by / TABLE_H) * 100).toFixed(2)),
  ];
}

/**
 * Compute forward-on-felt positions `[leftPct, topPct]` for each player's
 * active street bet — pushed inward from their chip stack toward the center
 * pot while staying strictly clear of the community board, pot, and neighbors.
 */
export function computeTableBetPositions(
  stackCoordsPct,
  { canvasWidth = TABLE_W, canvasHeight = TABLE_H } = {}
) {
  const w = Math.max(480, canvasWidth || TABLE_W);
  const h = Math.max(270, canvasHeight || TABLE_H);
  const pxToSvgX = TABLE_W / w;
  const pxToSvgY = TABLE_H / h;

  const betHalfW = 46 * pxToSvgX;
  const betHalfH = 18 * pxToSvgY;
  const forwardDist = 54 * Math.min(pxToSvgX, pxToSvgY);

  // Center community board + pot exclusion zone (matches .table-center at top: 46.5%)
  const boardHalfW = 234 * pxToSvgX;
  const boardL = FELT_CX - boardHalfW;
  const boardR = FELT_CX + boardHalfW;
  const boardT = FELT_CY - 122 * pxToSvgY;
  const boardB = FELT_CY + 84 * pxToSvgY;

  const raw = stackCoordsPct.map(([sxPct, syPct]) => {
    const sx = (sxPct / 100) * TABLE_W;
    const sy = (syPct / 100) * TABLE_H;
    const stackCenterY = sy - 16 * pxToSvgY;

    // Project inward from the player's stack toward the center of the felt
    const dx = FELT_CX - sx;
    const dy = FELT_CY - stackCenterY;
    const len = Math.hypot(dx, dy) || 1;
    const ux = dx / len;
    const uy = dy / len;

    let bx = sx + ux * forwardDist;
    let by = stackCenterY + uy * forwardDist;

    [bx, by] = clampInsideFelt(bx, by);

    // Keep strictly clear of the community board and pot pill
    if (
      bx + betHalfW > boardL &&
      bx - betHalfW < boardR &&
      by + betHalfH > boardT &&
      by - betHalfH < boardB
    ) {
      const distL = Math.abs(bx - boardL);
      const distR = Math.abs(boardR - bx);
      const distT = Math.abs(by - boardT);
      const distB = Math.abs(boardB - by);
      const m = Math.min(distL, distR, distT, distB);
      if (m === distT) {
        by = boardT - betHalfH - 6;
      } else if (m === distB) {
        by = boardB + betHalfH + 6;
      } else if (m === distL) {
        bx = boardL - betHalfW - 6;
      } else {
        bx = boardR + betHalfW + 6;
      }
      [bx, by] = clampInsideFelt(bx, by);
    }

    return [bx, by];
  });

  // Gentle pairwise repulsion so adjacent street bets never overlap on 8/9-max
  const minDist = Math.max(76, betHalfW * 1.8);
  for (let iter = 0; iter < 3; iter++) {
    for (let i = 0; i < raw.length; i++) {
      for (let j = i + 1; j < raw.length; j++) {
        const dx = raw[j][0] - raw[i][0];
        const dy = raw[j][1] - raw[i][1];
        const d = Math.hypot(dx, dy);
        if (d > 0 && d < minDist) {
          const push = (minDist - d) * 0.5;
          const ux = dx / d;
          const uy = dy / d;
          raw[i] = clampInsideFelt(raw[i][0] - ux * push, raw[i][1] - uy * push);
          raw[j] = clampInsideFelt(raw[j][0] + ux * push, raw[j][1] + uy * push);
        }
      }
    }
  }

  return raw.map(([x, y]) => [
    Number(((x / TABLE_W) * 100).toFixed(2)),
    Number(((y / TABLE_H) * 100).toFixed(2)),
  ]);
}

