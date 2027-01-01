/**
 * Tasteful procedural Web Audio API sound effects for the poker room.
 * Zero external audio files — soft, warm, casino-inspired acoustics.
 */

let audioCtx = null;
let noiseBuffer = null;
let soundEnabled = true;

function getCtx() {
  if (!soundEnabled) return null;
  const Ctor = window.AudioContext || window.webkitAudioContext;
  if (!Ctor) return null;
  if (!audioCtx) {
    try {
      audioCtx = new Ctor();
    } catch (_) {
      return null;
    }
  }
  if (audioCtx.state === "suspended") {
    audioCtx.resume().catch(() => {});
  }
  return audioCtx;
}

function getNoiseBuffer(ctx) {
  if (noiseBuffer && noiseBuffer.sampleRate === ctx.sampleRate) {
    return noiseBuffer;
  }
  const len = Math.floor(ctx.sampleRate * 0.25);
  const buf = ctx.createBuffer(1, len, ctx.sampleRate);
  const data = buf.getChannelData(0);
  for (let i = 0; i < len; i++) {
    data[i] = Math.random() * 2 - 1;
  }
  noiseBuffer = buf;
  return buf;
}

export function setSoundEnabled(enabled) {
  soundEnabled = Boolean(enabled);
}

export function isSoundEnabled() {
  return soundEnabled;
}

export function unlockAudio() {
  if (!soundEnabled) return;
  const ctx = getCtx();
  if (ctx && ctx.state === "suspended") {
    ctx.resume().catch(() => {});
  }
}

/**
 * Single crisp linen-card flick.
 */
function scheduleCardFlick(ctx, startAt, gainAmt = 0.08) {
  const src = ctx.createBufferSource();
  src.buffer = getNoiseBuffer(ctx);

  const filter = ctx.createBiquadFilter();
  filter.type = "bandpass";
  filter.frequency.setValueAtTime(1900, startAt);
  filter.frequency.exponentialRampToValueAtTime(950, startAt + 0.055);
  filter.Q.value = 1.4;

  const gain = ctx.createGain();
  gain.gain.setValueAtTime(0.0001, startAt);
  gain.gain.linearRampToValueAtTime(gainAmt, startAt + 0.008);
  gain.gain.exponentialRampToValueAtTime(0.0001, startAt + 0.06);

  src.connect(filter);
  filter.connect(gain);
  gain.connect(ctx.destination);
  src.start(startAt);
  src.stop(startAt + 0.065);
}

/**
 * Deal N cards with subtle casino spacing.
 */
export function playCardDeal(count = 1) {
  const ctx = getCtx();
  if (!ctx) return;
  const now = ctx.currentTime + 0.01;
  const n = Math.max(1, Math.min(5, count));
  for (let i = 0; i < n; i++) {
    scheduleCardFlick(ctx, now + i * 0.085, 0.075);
  }
}

/**
 * Soft muted double wood/felt tap for Check.
 */
export function playCheck() {
  const ctx = getCtx();
  if (!ctx) return;
  const now = ctx.currentTime + 0.01;
  [0, 0.095].forEach((offset, idx) => {
    const t = now + offset;
    const osc = ctx.createOscillator();
    osc.type = "triangle";
    osc.frequency.setValueAtTime(idx === 0 ? 195 : 165, t);
    osc.frequency.exponentialRampToValueAtTime(72, t + 0.055);

    const gain = ctx.createGain();
    gain.gain.setValueAtTime(0.0001, t);
    gain.gain.linearRampToValueAtTime(idx === 0 ? 0.11 : 0.085, t + 0.005);
    gain.gain.exponentialRampToValueAtTime(0.0001, t + 0.065);

    osc.connect(gain);
    gain.connect(ctx.destination);
    osc.start(t);
    osc.stop(t + 0.07);
  });
}

/**
 * Gentle muted card slide for Fold.
 */
export function playFold() {
  const ctx = getCtx();
  if (!ctx) return;
  const now = ctx.currentTime + 0.01;
  const src = ctx.createBufferSource();
  src.buffer = getNoiseBuffer(ctx);

  const filter = ctx.createBiquadFilter();
  filter.type = "lowpass";
  filter.frequency.setValueAtTime(1100, now);
  filter.frequency.exponentialRampToValueAtTime(320, now + 0.11);

  const gain = ctx.createGain();
  gain.gain.setValueAtTime(0.0001, now);
  gain.gain.linearRampToValueAtTime(0.065, now + 0.018);
  gain.gain.exponentialRampToValueAtTime(0.0001, now + 0.12);

  src.connect(filter);
  filter.connect(gain);
  gain.connect(ctx.destination);
  src.start(now);
  src.stop(now + 0.13);
}

/**
 * Single realistic clay/ceramic poker chip clink.
 */
function scheduleChipClink(ctx, startAt, vol = 0.06, pitchShift = 1.0) {
  // Subtle ceramic partials
  const freqs = [2450 * pitchShift, 3820 * pitchShift, 5400 * pitchShift];
  freqs.forEach((f, idx) => {
    const osc = ctx.createOscillator();
    osc.type = "sine";
    osc.frequency.setValueAtTime(f, startAt);

    const gain = ctx.createGain();
    const peak = vol * (idx === 0 ? 1.0 : idx === 1 ? 0.55 : 0.25);
    gain.gain.setValueAtTime(0.0001, startAt);
    gain.gain.linearRampToValueAtTime(peak, startAt + 0.002);
    gain.gain.exponentialRampToValueAtTime(0.0001, startAt + (idx === 0 ? 0.048 : 0.032));

    osc.connect(gain);
    gain.connect(ctx.destination);
    osc.start(startAt);
    osc.stop(startAt + 0.055);
  });

  // Tiny percussive click transient
  const src = ctx.createBufferSource();
  src.buffer = getNoiseBuffer(ctx);
  const bp = ctx.createBiquadFilter();
  bp.type = "bandpass";
  bp.frequency.value = 3200 * pitchShift;
  bp.Q.value = 2.5;
  const ng = ctx.createGain();
  ng.gain.setValueAtTime(0.0001, startAt);
  ng.gain.linearRampToValueAtTime(vol * 0.75, startAt + 0.002);
  ng.gain.exponentialRampToValueAtTime(0.0001, startAt + 0.018);

  src.connect(bp);
  bp.connect(ng);
  ng.connect(ctx.destination);
  src.start(startAt);
  src.stop(startAt + 0.022);
}

/**
 * Chip sound scaled by action type: "call" | "raise" | "allin".
 */
export function playChipAction(kind = "call") {
  const ctx = getCtx();
  if (!ctx) return;
  const now = ctx.currentTime + 0.01;
  if (kind === "allin") {
    const offsets = [0, 0.038, 0.072, 0.112, 0.155, 0.205];
    offsets.forEach((off, i) => {
      scheduleChipClink(ctx, now + off, 0.062, 0.94 + i * 0.03);
    });
  } else if (kind === "raise") {
    const offsets = [0, 0.048, 0.102];
    offsets.forEach((off, i) => {
      scheduleChipClink(ctx, now + off, 0.058, 0.97 + i * 0.035);
    });
  } else {
    scheduleChipClink(ctx, now, 0.055, 1.0);
    scheduleChipClink(ctx, now + 0.052, 0.045, 1.04);
  }
}

/**
 * Soft chip gather when bets sweep into the pot.
 */
export function playPotSweep() {
  const ctx = getCtx();
  if (!ctx) return;
  const now = ctx.currentTime + 0.01;
  scheduleChipClink(ctx, now, 0.036, 0.92);
  scheduleChipClink(ctx, now + 0.055, 0.032, 0.98);
  scheduleChipClink(ctx, now + 0.115, 0.028, 1.05);
}

/**
 * Understated warm two-note chime when a hand is won.
 */
export function playWin(isHero = false) {
  const ctx = getCtx();
  if (!ctx) return;
  const now = ctx.currentTime + 0.02;
  const notes = isHero ? [523.25, 659.25, 783.99] : [523.25, 659.25];
  notes.forEach((freq, idx) => {
    const t = now + idx * 0.11;
    const osc = ctx.createOscillator();
    osc.type = "sine";
    osc.frequency.setValueAtTime(freq, t);

    const gain = ctx.createGain();
    const peak = isHero ? 0.065 : 0.042;
    gain.gain.setValueAtTime(0.0001, t);
    gain.gain.linearRampToValueAtTime(peak, t + 0.015);
    gain.gain.exponentialRampToValueAtTime(0.0001, t + 0.42);

    osc.connect(gain);
    gain.connect(ctx.destination);
    osc.start(t);
    osc.stop(t + 0.45);
  });
}

/**
 * Delicate soft single ping when it becomes your turn.
 */
export function playYourTurn() {
  const ctx = getCtx();
  if (!ctx) return;
  const now = ctx.currentTime + 0.01;
  const osc = ctx.createOscillator();
  osc.type = "sine";
  osc.frequency.setValueAtTime(698.46, now);

  const gain = ctx.createGain();
  gain.gain.setValueAtTime(0.0001, now);
  gain.gain.linearRampToValueAtTime(0.045, now + 0.01);
  gain.gain.exponentialRampToValueAtTime(0.0001, now + 0.26);

  osc.connect(gain);
  gain.connect(ctx.destination);
  osc.start(now);
  osc.stop(now + 0.28);
}
