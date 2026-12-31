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
 * Returns an array of `{ denom, count }` ordered highest-to-lowest denomination.
 */
export function breakDownChips(amount) {
  let rem = Math.max(0, Math.floor(Number(amount) || 0));
  if (rem === 0) return [];
  const breakdown = [];
  for (const denom of CASINO_DENOMINATIONS) {
    if (rem >= denom.value) {
      const count = Math.floor(rem / denom.value);
      rem -= count * denom.value;
      breakdown.push({ denom, count });
    }
  }
  return breakdown;
}

/**
 * Format a human-readable tooltip describing the exact casino chip breakdown.
 */
export function formatChipBreakdownTooltip(amount) {
  const groups = breakDownChips(amount);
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
    maxColumns: 4,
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
  const breakdown = breakDownChips(amount);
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

  const tooltip = formatChipBreakdownTooltip(amount);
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
 * Compute optimal, non-overlapping felt positions `[leftPct, topPct]` for any
 * number of seats, scaled to the actual rendered table canvas dimensions so
 * chip stacks NEVER overlap player cards, seat boxes, the community board, or
 * each other at any viewport size:
 *  - Central top/bottom players: stacks sit directly in front of them on the felt.
 *  - Side/corner players: stacks sit inward at a 45° angle from their seat box
 *    toward the table, then are pushed clear of both seat & board bounding boxes.
 *  - Clamped strictly inside the felt stadium with pairwise repulsion for dense tables.
 */
export function computeTableStackPositions(
  seatCoordsPct,
  { canvasWidth = TABLE_W, canvasHeight = TABLE_H } = {}
) {
  const w = Math.max(480, canvasWidth || TABLE_W);
  const h = Math.max(270, canvasHeight || TABLE_H);
  // Conversion factors from real CSS pixels to 1100x620 SVG units
  const pxToSvgX = TABLE_W / w;
  const pxToSvgY = TABLE_H / h;

  // Real CSS pixel footprints converted into SVG coordinates
  const seatHalfW = 78 * pxToSvgX;   // 142px box / 130px cards + margin
  const seatHalfH = 104 * pxToSvgY;  // cards + box half-height
  const stackHalfW = 50 * pxToSvgX;  // up to 4 columns of chips
  const stackH = 44 * pxToSvgY;
  const seatBoxOffsetY = 34 * pxToSvgY;
  const gap = 10 * pxToSvgX;

  // Center community board (5x72px + gaps = 392px) + pot + status banner exclusion box
  const boardHalfW = 204 * pxToSvgX;
  const boardL = FELT_CX - boardHalfW;
  const boardR = FELT_CX + boardHalfW;
  const boardT = FELT_CY - 108 * pxToSvgY;
  const boardB = FELT_CY + 96 * pxToSvgY;

  const seatRects = seatCoordsPct.map(([sxPct, syPct]) => {
    const sx = (sxPct / 100) * TABLE_W;
    const sy = (syPct / 100) * TABLE_H;
    return {
      sx,
      sy,
      l: sx - seatHalfW,
      r: sx + seatHalfW,
      t: sy - seatHalfH,
      b: sy + seatHalfH,
    };
  });

  const raw = seatRects.map((sr) => {
    const { sx, sy } = sr;
    const boxY = sy + seatBoxOffsetY;
    const dxCenter = FELT_CX - sx;
    const dyCenter = FELT_CY - sy;

    let px;
    let py;

    if (Math.abs(dxCenter) < 30) {
      // Central players (top-center / bottom-center): directly in front on the felt
      px = sx;
      if (sy > FELT_CY) {
        // Sit right between the status banner bottom and hero's top card edge
        const minY = boardB + stackH + 8 * pxToSvgY;
        const maxY = sr.t - 8 * pxToSvgY;
        py = minY <= maxY ? (minY + maxY) * 0.52 : maxY;
      } else {
        // Sit right between top seat bottom (with bet pill clearance) and pot pill top
        const minY = sr.b + stackH + 14 * pxToSvgY;
        const maxY = boardT - 8 * pxToSvgY;
        py = minY <= maxY ? (minY + maxY) * 0.48 : minY;
      }
    } else if (Math.abs(dyCenter) < 70) {
      // Mid-left / mid-right seats (4-max, 8-max): straight inward onto the felt
      const dirX = dxCenter > 0 ? 1 : -1;
      px = sx + dirX * (seatHalfW + stackHalfW + gap + 6);
      py = sy + 14 * pxToSvgY;
    } else {
      // Corner / off-center seats: step inward at 45 degrees from the player's seat box
      const dirX = dxCenter > 0 ? 1 : -1;
      const dirY = dyCenter > 0 ? 1 : -1;
      const diagOffset = Math.max(118, seatHalfW + stackHalfW + gap);
      px = sx + dirX * diagOffset;
      py = boxY + dirY * diagOffset;
    }

    [px, py] = clampInsideFelt(px, py);

    // Guarantee clearance from own seat's cards & box
    if (
      px + stackHalfW > sr.l - gap &&
      px - stackHalfW < sr.r + gap &&
      py > sr.t - gap &&
      py - stackH < sr.b + gap
    ) {
      if (Math.abs(dxCenter) >= 30) {
        px = dxCenter > 0 ? sr.r + stackHalfW + gap : sr.l - stackHalfW - gap;
      } else {
        py = dyCenter > 0 ? sr.b + stackH + gap : sr.t - gap;
      }
      [px, py] = clampInsideFelt(px, py);
    }

    // Guarantee clearance from center board, pot & status banner
    if (
      px + stackHalfW > boardL &&
      px - stackHalfW < boardR &&
      py > boardT &&
      py - stackH < boardB
    ) {
      if (Math.abs(dxCenter) >= 30) {
        const candidateX =
          px < FELT_CX ? boardL - stackHalfW - 6 : boardR + stackHalfW + 6;
        // Only pull horizontally if it won't push back into the player's own cards
        const clearsSeat =
          dxCenter > 0
            ? candidateX - stackHalfW >= sr.r + 4
            : candidateX + stackHalfW <= sr.l - 4;
        if (clearsSeat) {
          px = candidateX;
        } else {
          py = py > FELT_CY ? boardB + stackH + 6 : boardT - 6;
        }
      } else {
        py = py > FELT_CY ? boardB + stackH + 6 : boardT - 6;
      }
      [px, py] = clampInsideFelt(px, py);
    }

    return [px, py];
  });

  // Pairwise repulsion so stacks never overlap on dense (7–9 player) tables
  const minDist = Math.max(92, stackHalfW * 2 + 6);
  for (let iter = 0; iter < 4; iter++) {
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

