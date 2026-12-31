import { renderCardBack, renderCardSVG } from "/static/cards.js";

const ACTION_KEYS = {
  Fold: "1",
  Check: "2",
  Call: "3",
  Bet: "4",
  Raise: "5",
  AllIn: "6",
};

const state = {
  ws: null,
  viewer: "Player0",
  table: null,
  fourColor: false,
  toastTimer: null,
  // Render caches to avoid unnecessary DOM teardown / flicker
  lastBoardKeys: ["", "", "", "", ""],
  lastPotsKey: "",
  lastActionKey: "",
  lastHistoryCount: -1,
  lastHandId: null,
  seatNodes: new Map(), // playerName -> { root, cardsEl, cardsKey, dealerEl, nameEl, posEl, stackEl, badgeEl, timerTrackEl, timerFillEl, betEl, betAmtEl }
  // Active turn timer state synced from server
  activeTimer: null, // { player, durationMs, deadlineMs, token }
  timerRafId: null,
  // Bet input tracking for default Enter action (Call/Check vs Bet/Raise)
  turnDefaultAmount: 0,
  betAmountModified: false,
};

// DOM elements
const els = {
  wsStatus: document.getElementById("ws-status"),
  handBadge: document.getElementById("hand-badge"),
  streetBadge: document.getElementById("street-badge"),
  sessionSummary: document.getElementById("session-summary"),
  fourColorToggle: document.getElementById("four-color-toggle"),
  btnNewSession: document.getElementById("btn-new-session"),
  potsBar: document.getElementById("pots-bar"),
  boardCards: document.getElementById("board-cards"),
  statusBanner: document.getElementById("status-banner"),
  seatsLayer: document.getElementById("seats-layer"),
  historyLog: document.getElementById("history-log"),
  sessionChips: document.getElementById("session-chips"),
  heroInfo: document.getElementById("hero-info"),
  betControls: document.getElementById("bet-controls"),
  betSlider: document.getElementById("bet-slider"),
  betInput: document.getElementById("bet-input"),
  actionButtons: document.getElementById("action-buttons"),
  toast: document.getElementById("toast"),
};

// Initialize 5 persistent board card slot wrappers once
const boardSlotWrappers = [];
for (let i = 0; i < 5; i++) {
  const wrap = document.createElement("div");
  wrap.className = "board-slot-wrap";
  wrap.innerHTML = `<div class="board-slot"></div>`;
  els.boardCards.appendChild(wrap);
  boardSlotWrappers.push(wrap);
}

function showToast(message) {
  els.toast.textContent = message;
  els.toast.classList.remove("hidden");
  clearTimeout(state.toastTimer);
  state.toastTimer = setTimeout(() => {
    els.toast.classList.add("hidden");
  }, 3200);
}

function sendMsg(payload) {
  if (!state.ws || state.ws.readyState !== WebSocket.OPEN) {
    showToast("Not connected to server");
    return;
  }
  state.ws.send(JSON.stringify(payload));
}

function connect() {
  const proto = location.protocol === "https:" ? "wss:" : "ws:";
  const ws = new WebSocket(`${proto}//${location.host}/ws`);
  state.ws = ws;

  ws.addEventListener("open", () => {
    els.wsStatus.classList.remove("disconnected");
    els.wsStatus.classList.add("connected");
    els.wsStatus.title = "Connected";
  });

  ws.addEventListener("close", () => {
    els.wsStatus.classList.remove("connected");
    els.wsStatus.classList.add("disconnected");
    els.wsStatus.title = "Reconnecting...";
    setTimeout(connect, 1500);
  });

  ws.addEventListener("message", (ev) => {
    const msg = JSON.parse(ev.data);
    if (msg.type === "STATE_SYNC" || msg.type === "EVENT") {
      if (msg.viewer) state.viewer = msg.viewer;
      state.table = msg.state;
      render();
    } else if (msg.type === "ERROR") {
      showToast(msg.message || "Invalid action");
    }
  });
}

function getOrderedSeats(table) {
  const hand = table.hand;
  const handByName = new Map();
  if (hand && hand.players) {
    for (const p of hand.players) {
      handByName.set(p.name, p);
    }
  }

  const base = [];
  const seen = new Set();
  for (const s of table.seats || []) {
    base.push(handByName.get(s.name) || s);
    seen.add(s.name);
  }
  if (hand && hand.players) {
    for (const p of hand.players) {
      if (!seen.has(p.name)) {
        base.push(p);
        seen.add(p.name);
      }
    }
  }

  const heroIdx = base.findIndex((p) => p.name === state.viewer);
  if (heroIdx > 0) {
    return [...base.slice(heroIdx), ...base.slice(0, heroIdx)];
  }
  return base;
}

function getSeatSlotIndices(count) {
  const maps = {
    1: [0],
    2: [0, 3],
    3: [0, 2, 4],
    4: [0, 1, 3, 5],
    5: [0, 1, 2, 4, 5],
    6: [0, 1, 2, 3, 4, 5],
  };
  return maps[count] || [0, 1, 2, 3, 4, 5];
}

function createSeatNode(name) {
  const root = document.createElement("div");
  root.className = "seat";
  root.dataset.player = name;

  const cardsEl = document.createElement("div");
  cardsEl.className = "seat-cards";

  const boxEl = document.createElement("div");
  boxEl.className = "seat-box";

  const dealerEl = document.createElement("img");
  dealerEl.className = "dealer-puck hidden";
  dealerEl.src = "/static/assets/dealer.svg";
  dealerEl.alt = "Dealer";
  dealerEl.title = "Dealer";

  const headerEl = document.createElement("div");
  headerEl.className = "seat-header";
  const nameEl = document.createElement("span");
  nameEl.className = "seat-name";
  headerEl.appendChild(nameEl);

  const posEl = document.createElement("span");
  posEl.className = "seat-pos-tag";

  const stackEl = document.createElement("div");
  stackEl.className = "seat-stack";

  const badgeEl = document.createElement("div");
  badgeEl.className = "seat-badge hidden";

  boxEl.append(dealerEl, headerEl, posEl, stackEl, badgeEl);

  const timerTrackEl = document.createElement("div");
  timerTrackEl.className = "seat-timer-track hidden";
  const timerFillEl = document.createElement("div");
  timerFillEl.className = "seat-timer-fill";
  timerTrackEl.appendChild(timerFillEl);

  const betEl = document.createElement("div");
  betEl.className = "seat-bet-chip hidden";
  const betIcon = document.createElement("img");
  betIcon.src = "/static/assets/chip.svg";
  betIcon.alt = "";
  const betAmtEl = document.createElement("span");
  betEl.append(betIcon, betAmtEl);

  root.append(cardsEl, boxEl, timerTrackEl, betEl);
  els.seatsLayer.appendChild(root);

  return {
    root,
    cardsEl,
    cardsKey: "",
    dealerEl,
    nameEl,
    posEl,
    stackEl,
    badgeEl,
    timerTrackEl,
    timerFillEl,
    betEl,
    betAmtEl,
  };
}

function renderSeats(table) {
  const hand = table.hand;
  const handId = hand ? hand.hand_id : "none";
  const seats = getOrderedSeats(table);
  const slots = getSeatSlotIndices(seats.length);
  const inHand = hand !== null;
  const activeNames = new Set(seats.map((p) => p.name));

  // Remove seats for players no longer at the table
  for (const [name, node] of state.seatNodes.entries()) {
    if (!activeNames.has(name)) {
      node.root.remove();
      state.seatNodes.delete(name);
    }
  }

  seats.forEach((p, i) => {
    let node = state.seatNodes.get(p.name);
    if (!node) {
      node = createSeatNode(p.name);
      state.seatNodes.set(p.name, node);
    }

    const slot = slots[i] ?? i;
    const isHero = p.name === state.viewer;
    const isActive = Boolean(p.is_current && hand && hand.phase === "WAITING_FOR_ACTION");
    const isWinner = Boolean(hand && hand.phase === "HAND_OVER" && p.hand_winnings > 0);
    const isFolded = Boolean(p.folded);

    node.root.className = [
      "seat",
      `seat-pos-${slot}`,
      isHero ? "seat-hero" : "",
      isActive ? "is-active" : "",
      isWinner ? "is-winner" : "",
      isFolded ? "is-folded" : "",
    ]
      .filter(Boolean)
      .join(" ");

    // Only update seat cards DOM when cards/visibility/hand/color-mode actually changes
    let cardsKey = "empty";
    if (inHand) {
      if (p.cards && p.cards.length) {
        cardsKey = `${handId}:face:${p.cards.join(",")}:${state.fourColor}`;
      } else if (!isFolded) {
        cardsKey = `${handId}:back`;
      }
    }

    if (node.cardsKey !== cardsKey) {
      const animate =
        cardsKey !== "empty" &&
        (node.cardsKey === "" ||
          node.cardsKey === "empty" ||
          !node.cardsKey.startsWith(`${handId}:`) ||
          (node.cardsKey.endsWith(":back") && cardsKey.includes(":face:")));
      const extraClass = animate ? "card-enter" : "";

      if (cardsKey === "empty") {
        node.cardsEl.innerHTML = "";
      } else if (cardsKey.endsWith(":back")) {
        node.cardsEl.innerHTML = renderCardBack({ extraClass }) + renderCardBack({ extraClass });
      } else {
        node.cardsEl.innerHTML = p.cards
          .map((c) => renderCardSVG(c, { fourColor: state.fourColor, extraClass }))
          .join("");
      }
      node.cardsKey = cardsKey;
    }

    // Update text & badges in place (no DOM rebuild, no flicker)
    node.nameEl.textContent = `${p.name}${isHero ? " (YOU)" : ""}`;
    node.posEl.textContent = p.position || "";
    node.stackEl.textContent = `$${p.stack}`;
    node.stackEl.className = `seat-stack${p.stack === 0 ? " zero" : ""}`;
    node.dealerEl.classList.toggle("hidden", !p.is_dealer);

    let badgeText = "";
    let badgeClass = "seat-badge";
    if (isWinner) {
      badgeText = `WON +$${p.hand_winnings}`;
      badgeClass += " won";
    } else if (isActive) {
      badgeText = p.is_bot ? "Thinking..." : "Your Turn";
      if (p.is_bot) badgeClass += " thinking";
    } else if (isFolded) {
      badgeText = "Folded";
      badgeClass += " folded";
    } else if (p.all_in) {
      badgeText = "ALL-IN";
      badgeClass += " allin";
    } else if (p.last_action) {
      badgeText = p.last_action;
    }

    if (badgeText) {
      node.badgeEl.textContent = badgeText;
      node.badgeEl.className = badgeClass;
    } else {
      node.badgeEl.className = "seat-badge hidden";
    }

    if (inHand && p.curbet > 0 && !isFolded) {
      node.betAmtEl.textContent = `$${p.curbet}`;
      node.betEl.classList.remove("hidden");
    } else {
      node.betEl.classList.add("hidden");
    }
  });
}

function renderBoardAndPots(table) {
  const hand = table.hand;
  const handId = hand ? hand.hand_id : "none";

  if (!hand) {
    if (state.lastPotsKey !== "") {
      els.potsBar.innerHTML = "";
      state.lastPotsKey = "";
    }
    for (let i = 0; i < 5; i++) {
      if (state.lastBoardKeys[i] !== "empty") {
        boardSlotWrappers[i].innerHTML = `<div class="board-slot"></div>`;
        state.lastBoardKeys[i] = "empty";
      }
    }
    els.statusBanner.textContent = "Welcome to the table — click Deal Hand to begin";
    els.statusBanner.classList.remove("hidden");
    return;
  }

  // Pots — only update when pot amounts change
  const pots = (hand.pots || []).filter((pot, idx) => pot.value > 0 || idx === 0);
  const potsKey = pots.map((p) => p.value).join(",");
  if (potsKey !== state.lastPotsKey) {
    els.potsBar.innerHTML = pots
      .map(
        (pot, idx) => `
        <div class="pot-pill">
          <img src="/static/assets/chip.svg" alt="" />
          <span>${idx === 0 ? "POT" : `SIDE ${idx}`}: $${pot.value}</span>
        </div>`
      )
      .join("");
    state.lastPotsKey = potsKey;
  }

  // Community cards — only update slots that changed (animate newly dealt cards only)
  const board = hand.board || [];
  for (let i = 0; i < 5; i++) {
    const card = board[i];
    const key = card ? `${handId}:${card}:${state.fourColor}` : "empty";
    if (state.lastBoardKeys[i] !== key) {
      if (card) {
        const isNewDeal =
          state.lastBoardKeys[i] === "empty" ||
          !state.lastBoardKeys[i].startsWith(`${handId}:${card}:`);
        boardSlotWrappers[i].innerHTML = renderCardSVG(card, {
          fourColor: state.fourColor,
          extraClass: isNewDeal ? "card-enter" : "",
        });
      } else {
        boardSlotWrappers[i].innerHTML = `<div class="board-slot"></div>`;
      }
      state.lastBoardKeys[i] = key;
    }
  }

  // Status banner
  if (table.status === "session_over") {
    const reason =
      table.session_over_reason === "won_table"
        ? "🏆 You won the table!"
        : "You busted out — click New Table to play again.";
    els.statusBanner.textContent = reason;
    els.statusBanner.classList.remove("hidden");
  } else if (hand.phase === "HAND_OVER") {
    const winners = (hand.players || []).filter((p) => p.hand_winnings > 0);
    if (hand.showdown && hand.showdown.length > 0) {
      const summary = winners
        .map((w) => {
          const entry = hand.showdown.find((s) => s.player === w.name);
          return `${w.name} wins $${w.hand_winnings}${entry ? ` (${entry.hand_name})` : ""}`;
        })
        .join(" • ");
      els.statusBanner.textContent = `SHOWDOWN — ${summary}`;
    } else {
      const summary = winners
        .map((w) => `${w.name} wins $${w.hand_winnings} (uncontested)`)
        .join(" • ");
      els.statusBanner.textContent = summary || "Hand complete";
    }
    els.statusBanner.classList.remove("hidden");
  } else {
    els.statusBanner.classList.add("hidden");
  }
}

function renderHistoryAndSession(table) {
  const hand = table.hand;
  const handId = hand ? hand.hand_id : null;
  els.handBadge.textContent = table.hand_number ? `Hand #${table.hand_number}` : "Ready";
  els.streetBadge.textContent = hand ? hand.street : "—";

  const history = hand?.history || [];
  if (handId !== state.lastHandId || history.length !== state.lastHistoryCount) {
    state.lastHandId = handId;
    state.lastHistoryCount = history.length;

    if (!history.length) {
      els.historyLog.innerHTML = `<div class="muted" style="font-size:12px;">No actions yet.</div>`;
    } else {
      els.historyLog.innerHTML = history
        .map((entry) => {
          if (entry[0] === "Hand Id:") return "";
          if (entry[0] === "New Street:") {
            return `<div class="history-item street-sep">${entry[1]}</div>`;
          }
          if (entry.length === 4) {
            const [, name, action] = entry;
            const isYou = name === state.viewer;
            return `
              <div class="history-item">
                <span class="h-player ${isYou ? "you" : ""}">${name}</span>
                <span class="h-action">${action}</span>
              </div>`;
          }
          if (entry.length >= 5) {
            const [, name, action, amt] = entry;
            const isYou = name === state.viewer;
            return `
              <div class="history-item">
                <span class="h-player ${isYou ? "you" : ""}">${name}</span>
                <span class="h-action">${action}</span>
                <span class="h-amt">${amt ? `$${amt}` : ""}</span>
              </div>`;
          }
          return "";
        })
        .join("");
      els.historyLog.scrollTop = els.historyLog.scrollHeight;
    }
  }

  const results = table.session_results || [];
  const totalNet = results.reduce((acc, r) => acc + r.net, 0);
  const netSign = totalNet > 0 ? "+" : "";
  const netColor = totalNet > 0 ? "var(--green)" : totalNet < 0 ? "var(--red)" : "var(--text-muted)";
  els.sessionSummary.innerHTML = results.length
    ? `Session (${results.length}): <span style="color:${netColor}">${netSign}$${totalNet}</span>`
    : `Session: <span class="muted">$0</span>`;

  els.sessionChips.innerHTML = results.length
    ? results
        .slice(-16)
        .map((r) => {
          const cls = r.net > 0 ? "pos" : r.net < 0 ? "neg" : "zero";
          const sign = r.net > 0 ? "+" : "";
          return `<span class="session-chip ${cls}">H${r.hand}: ${sign}$${r.net}</span>`;
        })
        .join("")
    : `<span class="muted" style="font-size:12px;">Completed hands appear here.</span>`;
}

function getDefaultAction(turn) {
  if (!turn) return null;
  const val = Number(els.betInput.value);
  const increased =
    state.betAmountModified && Number.isFinite(val) && val > state.turnDefaultAmount;

  if (increased) {
    if (val >= turn.max_bet_add && turn.options.includes("AllIn")) {
      return "AllIn";
    }
    if (turn.options.includes("Raise")) return "Raise";
    if (turn.options.includes("Bet")) return "Bet";
    if (turn.options.includes("AllIn")) return "AllIn";
  }

  if (turn.options.includes("Call")) return "Call";
  if (turn.options.includes("Check")) return "Check";
  if (turn.options.includes("Raise")) return "Raise";
  if (turn.options.includes("Bet")) return "Bet";
  return turn.options[0] || null;
}

function updateDefaultActionHighlight() {
  const turn = state.table?.hand?.turn;
  if (!turn || turn.player !== state.viewer) return;
  const defaultAct = getDefaultAction(turn);
  els.actionButtons.querySelectorAll("button[data-action]").forEach((btn) => {
    btn.classList.toggle("btn-default-action", btn.dataset.action === defaultAct);
  });
}

function submitPlayerAction(action, turn) {
  if (!turn) return;
  let amount = null;
  if (action === "Bet" || action === "Raise") {
    const minLegal = action === "Bet" ? turn.min_bet : turn.min_raise_add;
    const raw = Number(els.betInput.value);
    // If the user clicked Bet/Raise directly without typing above the default, use the legal minimum
    amount =
      !state.betAmountModified && raw < minLegal
        ? minLegal
        : Math.trunc(raw);
  }
  sendMsg({ type: "ACTION", action, amount });
}

function syncBetControls(turn) {
  const hasBetOrRaise = turn.options.includes("Bet") || turn.options.includes("Raise");
  if (!hasBetOrRaise) {
    els.betControls.classList.add("hidden");
    state.turnDefaultAmount = turn.to_call || 0;
    state.betAmountModified = false;
    return;
  }

  const defaultVal = turn.to_call > 0 ? turn.to_call : 0;
  const maxVal = turn.max_bet_add;

  state.turnDefaultAmount = defaultVal;
  state.betAmountModified = false;

  els.betControls.classList.remove("hidden");
  els.betSlider.min = String(defaultVal);
  els.betSlider.max = String(maxVal);
  els.betInput.min = String(defaultVal);
  els.betInput.max = String(maxVal);
  els.betSlider.value = String(defaultVal);
  els.betInput.value = String(defaultVal);

  // Focus and select the bet input so the player can immediately type a number or press Enter
  requestAnimationFrame(() => {
    els.betInput.focus();
    els.betInput.select();
  });
}

function renderActionDock(table) {
  const hand = table.hand;
  const turn = hand?.turn || null;

  const actionKey = JSON.stringify({
    status: table.status,
    handId: hand?.hand_id || null,
    phase: hand?.phase || null,
    player: turn?.player || null,
    options: turn?.options || null,
    toCall: turn?.to_call || 0,
    minBet: turn?.min_bet || 0,
    minRaise: turn?.min_raise_add || 0,
    maxBet: turn?.max_bet_add || 0,
  });

  // Hero status info updates cleanly every time
  if (table.status === "session_over") {
    els.heroInfo.innerHTML = `<span class="muted">Session finished.</span>`;
  } else if (!hand || hand.phase === "HAND_OVER") {
    const label = hand ? "Next Hand" : "Deal Hand";
    els.heroInfo.innerHTML = `<span class="muted">Press <strong>Enter</strong> or click <strong>${label}</strong>.</span>`;
  } else {
    const hero = (hand.players || []).find((p) => p.name === state.viewer);
    if (hero) {
      const rankPill = hero.hand_name ? `<span class="hand-rank-pill">${hero.hand_name}</span>` : "";
      const toCallHtml =
        turn && turn.player === state.viewer && turn.to_call > 0
          ? `<span>To Call: <strong style="color:var(--gold)">$${turn.to_call}</strong></span>`
          : "";
      els.heroInfo.innerHTML = `
        ${rankPill}
        <span>Stack: <strong style="color:var(--green)">$${hero.stack}</strong></span>
        ${toCallHtml}
      `;
    }
  }

  // Only rebuild buttons/slider when the actionable turn state actually changes
  if (actionKey === state.lastActionKey) {
    return;
  }
  state.lastActionKey = actionKey;

  if (table.status === "session_over") {
    els.betControls.classList.add("hidden");
    els.actionButtons.innerHTML = `<button id="btn-reset-cta" class="btn btn-primary btn-lg">Start New Table</button>`;
    document.getElementById("btn-reset-cta").onclick = () => sendMsg({ type: "NEW_SESSION" });
    return;
  }

  if (!hand || hand.phase === "HAND_OVER") {
    els.betControls.classList.add("hidden");
    const label = hand ? "Next Hand" : "Deal Hand";
    els.actionButtons.innerHTML = `<button id="btn-deal" class="btn btn-primary btn-lg">${label}</button>`;
    document.getElementById("btn-deal").onclick = () => sendMsg({ type: "START_HAND" });
    return;
  }

  if (!turn || turn.player !== state.viewer) {
    els.betControls.classList.add("hidden");
    const actingName = turn ? turn.player : "Table";
    els.actionButtons.innerHTML = `<span class="muted">Waiting for <strong>${actingName}</strong>...</span>`;
    return;
  }

  syncBetControls(turn);

  const btnStyle = {
    Fold: "btn-fold",
    Check: "btn-check",
    Call: "btn-call",
    Bet: "btn-bet",
    Raise: "btn-raise",
    AllIn: "btn-allin",
  };

  els.actionButtons.innerHTML = turn.options
    .map((opt) => {
      let label = opt === "AllIn" ? "All-In" : opt;
      if (opt === "Call" && turn.to_call > 0) {
        label = `Call $${turn.to_call}`;
      }
      const key = ACTION_KEYS[opt] || "";
      return `
        <button class="btn ${btnStyle[opt] || "btn-ghost"}" data-action="${opt}">
          <span class="kbd">${key}</span> ${label}
        </button>`;
    })
    .join("");

  els.actionButtons.querySelectorAll("button[data-action]").forEach((btn) => {
    btn.addEventListener("click", () => {
      submitPlayerAction(btn.dataset.action, turn);
    });
  });
  updateDefaultActionHighlight();
}

function syncTurnTimer(table) {
  const timer = table?.turn_timer || null;
  if (!timer || !timer.duration) {
    state.activeTimer = null;
    if (state.timerRafId !== null) {
      cancelAnimationFrame(state.timerRafId);
      state.timerRafId = null;
    }
    for (const node of state.seatNodes.values()) {
      node.timerTrackEl.classList.add("hidden");
    }
    return;
  }

  // Only reset local deadline when a new turn token arrives so duplicate events don't stutter the bar
  if (!state.activeTimer || state.activeTimer.token !== timer.token) {
    state.activeTimer = {
      player: timer.player,
      durationMs: timer.duration * 1000,
      deadlineMs: performance.now() + timer.remaining * 1000,
      token: timer.token,
    };
  }

  if (state.timerRafId === null) {
    state.timerRafId = requestAnimationFrame(tickTurnTimer);
  }
}

function tickTurnTimer(now) {
  const active = state.activeTimer;
  if (!active) {
    state.timerRafId = null;
    return;
  }

  const remainingMs = Math.max(0, active.deadlineMs - now);
  const pct = Math.max(0, Math.min(100, (remainingMs / active.durationMs) * 100));

  for (const [name, node] of state.seatNodes.entries()) {
    if (name === active.player) {
      node.timerTrackEl.classList.remove("hidden");
      node.timerFillEl.style.width = `${pct.toFixed(2)}%`;
      node.timerFillEl.classList.toggle("warn", pct <= 40 && pct > 20);
      node.timerFillEl.classList.toggle("danger", pct <= 20);
    } else {
      node.timerTrackEl.classList.add("hidden");
    }
  }

  if (remainingMs > 0) {
    state.timerRafId = requestAnimationFrame(tickTurnTimer);
  } else {
    state.timerRafId = null;
  }
}

function render() {
  if (!state.table) return;
  renderSeats(state.table);
  renderBoardAndPots(state.table);
  renderHistoryAndSession(state.table);
  renderActionDock(state.table);
  syncTurnTimer(state.table);
}

// Event Listeners
els.fourColorToggle.addEventListener("change", () => {
  state.fourColor = els.fourColorToggle.checked;
  render();
});

els.btnNewSession.addEventListener("click", () => {
  sendMsg({ type: "NEW_SESSION" });
});

els.betSlider.addEventListener("input", () => {
  els.betInput.value = els.betSlider.value;
  state.betAmountModified = Number(els.betSlider.value) > state.turnDefaultAmount;
  updateDefaultActionHighlight();
});

els.betInput.addEventListener("input", () => {
  const val = Number(els.betInput.value);
  if (Number.isFinite(val)) {
    els.betSlider.value = String(val);
  }
  state.betAmountModified = Number.isFinite(val) && val > state.turnDefaultAmount;
  updateDefaultActionHighlight();
});

els.betInput.addEventListener("keydown", (e) => {
  if (e.key === "Enter") {
    e.preventDefault();
    const turn = state.table?.hand?.turn;
    if (!turn || turn.player !== state.viewer) return;
    const defaultAct = getDefaultAction(turn);
    if (defaultAct) {
      submitPlayerAction(defaultAct, turn);
    }
  } else if (e.key === "Escape") {
    els.betInput.blur();
  }
});

document.querySelectorAll(".btn-preset").forEach((btn) => {
  btn.addEventListener("click", () => {
    const turn = state.table?.hand?.turn;
    if (!turn) return;
    const minVal = turn.options.includes("Bet") ? turn.min_bet : turn.min_raise_add;
    const maxVal = turn.max_bet_add;
    const pot = turn.pot_total || 0;

    let target = minVal;
    const preset = btn.dataset.preset;
    if (preset === "half") target = Math.round((pot * 0.5) / 10) * 10;
    else if (preset === "pot") target = Math.round(pot / 10) * 10;
    else if (preset === "max") target = maxVal;

    const clamped = Math.max(minVal, Math.min(maxVal, target));
    els.betSlider.value = String(clamped);
    els.betInput.value = String(clamped);
    state.betAmountModified = clamped > state.turnDefaultAmount;
    updateDefaultActionHighlight();
    els.betInput.focus();
  });
});

// Keyboard shortcuts matching CLI (1-6) + Enter for default action / Next Hand
document.addEventListener("keydown", (e) => {
  if (e.target && (e.target.tagName === "INPUT" || e.target.tagName === "TEXTAREA")) {
    return;
  }
  const table = state.table;
  if (!table) return;

  if (e.key === "Enter") {
    if (!table.hand || table.hand.phase === "HAND_OVER") {
      if (table.status !== "session_over") {
        sendMsg({ type: "START_HAND" });
      }
      return;
    }
    const turn = table.hand?.turn;
    if (turn && turn.player === state.viewer) {
      const defaultAct = getDefaultAction(turn);
      if (defaultAct) {
        submitPlayerAction(defaultAct, turn);
      }
    }
    return;
  }

  const turn = table.hand?.turn;
  if (!turn || turn.player !== state.viewer) return;

  const matched = Object.entries(ACTION_KEYS).find(([, key]) => key === e.key);
  if (matched && turn.options.includes(matched[0])) {
    submitPlayerAction(matched[0], turn);
  }
});

connect();
