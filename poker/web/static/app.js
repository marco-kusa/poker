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
  room: null, // { viewer, tables: [...], bankroll: {...} }
  tableStates: {}, // table_id -> table state dict
  selectedTab: "main", // table_id or "bankroll"
  fourColor: false,
  toastTimer: null,
  // Render caches for the currently viewed table (prevents flicker)
  renderedTableId: null,
  lastBoardKeys: ["", "", "", "", ""],
  lastPotsKey: "",
  lastActionKey: "",
  lastSeatPanelKey: "",
  lastHistoryCount: -1,
  lastHandId: null,
  seatNodes: new Map(),
  // Active turn timer state synced from server
  activeTimer: null,
  timerRafId: null,
  // Bet input tracking for default Enter action
  turnDefaultAmount: 0,
  betAmountModified: false,
};

const els = {
  wsStatus: document.getElementById("ws-status"),
  tableTabs: document.getElementById("table-tabs"),
  walletPill: document.getElementById("wallet-pill"),
  walletBalance: document.getElementById("wallet-balance"),
  fourColorToggle: document.getElementById("four-color-toggle"),
  tableView: document.getElementById("table-view"),
  bankrollView: document.getElementById("bankroll-view"),
  actionDock: document.getElementById("action-dock"),
  sidebarTableTitle: document.getElementById("sidebar-table-title"),
  handBadge: document.getElementById("hand-badge"),
  streetBadge: document.getElementById("street-badge"),
  potsBar: document.getElementById("pots-bar"),
  boardCards: document.getElementById("board-cards"),
  statusBanner: document.getElementById("status-banner"),
  seatsLayer: document.getElementById("seats-layer"),
  historyLog: document.getElementById("history-log"),
  seatPanel: document.getElementById("seat-panel"),
  heroInfo: document.getElementById("hero-info"),
  betControls: document.getElementById("bet-controls"),
  betSlider: document.getElementById("bet-slider"),
  betInput: document.getElementById("bet-input"),
  actionButtons: document.getElementById("action-buttons"),
  btnResetBankroll: document.getElementById("btn-reset-bankroll"),
  kpiGrid: document.getElementById("kpi-grid"),
  chartMeta: document.getElementById("chart-meta"),
  earningsChart: document.getElementById("earnings-chart"),
  activeSeatsCount: document.getElementById("active-seats-count"),
  activeSeatsList: document.getElementById("active-seats-list"),
  ledgerList: document.getElementById("ledger-list"),
  toast: document.getElementById("toast"),
};

// Initialize 5 persistent board card slots
const boardSlotWrappers = [];
for (let i = 0; i < 5; i++) {
  const wrap = document.createElement("div");
  wrap.className = "board-slot-wrap";
  wrap.innerHTML = `<div class="board-slot"></div>`;
  els.boardCards.appendChild(wrap);
  boardSlotWrappers.push(wrap);
}

function fmtMoney(n) {
  const abs = Math.abs(n).toLocaleString();
  return n < 0 ? `-$${abs}` : `$${abs}`;
}

function fmtSigned(n) {
  if (n > 0) return `+$${n.toLocaleString()}`;
  if (n < 0) return `-$${Math.abs(n).toLocaleString()}`;
  return "$0";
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
    if (msg.type === "ROOM_SYNC") {
      state.room = msg.room;
      state.viewer = msg.room.viewer || "Player0";
      state.tableStates = msg.table_states || {};
      if (
        state.selectedTab !== "bankroll" &&
        !state.tableStates[state.selectedTab] &&
        state.room.tables.length > 0
      ) {
        state.selectedTab = state.room.tables[0].id;
      }
      renderAll();
    } else if (msg.type === "ROOM_EVENT") {
      state.room = msg.room;
      state.tableStates[msg.table_id] = msg.state;
      renderTopTabs();
      if (state.selectedTab === msg.table_id) {
        renderActiveTable();
      } else if (state.selectedTab === "bankroll") {
        renderBankrollScreen();
      }
    } else if (msg.type === "ERROR") {
      showToast(msg.message || "Action failed");
    }
  });
}

function selectTab(tabId) {
  if (state.selectedTab === tabId) return;
  state.selectedTab = tabId;
  // Reset table render caches when switching tables so new table renders cleanly
  if (tabId !== "bankroll" && state.renderedTableId !== tabId) {
    resetTableCaches();
  }
  renderAll();
}

function resetTableCaches() {
  for (const node of state.seatNodes.values()) {
    node.root.remove();
  }
  state.seatNodes.clear();
  state.lastBoardKeys = ["", "", "", "", ""];
  state.lastPotsKey = "";
  state.lastActionKey = "";
  state.lastSeatPanelKey = "";
  state.lastHistoryCount = -1;
  state.lastHandId = null;
  state.activeTimer = null;
  if (state.timerRafId !== null) {
    cancelAnimationFrame(state.timerRafId);
    state.timerRafId = null;
  }
  for (let i = 0; i < 5; i++) {
    boardSlotWrappers[i].innerHTML = `<div class="board-slot"></div>`;
  }
}

/* ==================== TOP TABS ==================== */

function renderTopTabs() {
  if (!state.room) return;
  const bankroll = state.room.bankroll;
  els.walletBalance.textContent = fmtMoney(bankroll.balance);

  const tableButtons = state.room.tables
    .map((t) => {
      const isActive = state.selectedTab === t.id;
      const urgent = t.is_human_turn && !isActive;
      const seatedHtml = t.human_seated
        ? `<span class="tab-seated-dot" title="Seated"></span>`
        : t.pending_sit_in
        ? `<span class="tab-blinds">(Joining)</span>`
        : "";
      const actHtml = t.is_human_turn ? `<span class="tab-act-pill">ACT</span>` : "";
      const stackHtml =
        t.human_seated && t.human_stack !== null
          ? `<span class="tab-blinds">${fmtMoney(t.human_stack)}</span>`
          : `<span class="tab-blinds">${t.blinds}</span>`;

      return `
        <button class="tab-btn ${isActive ? "active" : ""} ${urgent ? "urgent" : ""}" data-tab="${t.id}">
          ${seatedHtml}
          <span>${t.name}</span>
          ${stackHtml}
          ${actHtml}
        </button>`;
    })
    .join("");

  const bankrollActive = state.selectedTab === "bankroll";
  const netCls = bankroll.total_net > 0 ? "pos" : bankroll.total_net < 0 ? "neg" : "";
  const bankrollBtn = `
    <button class="tab-btn ${bankrollActive ? "active" : ""}" data-tab="bankroll">
      <span>Bankroll</span>
      <span class="tab-blinds ${netCls}">${fmtSigned(bankroll.total_net)}</span>
    </button>`;

  els.tableTabs.innerHTML = tableButtons + bankrollBtn;
  els.tableTabs.querySelectorAll("button[data-tab]").forEach((btn) => {
    btn.addEventListener("click", () => selectTab(btn.dataset.tab));
  });
}

/* ==================== LIVE TABLE RENDERING ==================== */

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

  const headerEl = document.createElement("div");
  headerEl.className = "seat-header";
  const nameEl = document.createElement("span");
  nameEl.className = "seat-name";
  const botTagEl = document.createElement("span");
  botTagEl.className = "bot-tag hidden";
  botTagEl.textContent = "BOT";
  headerEl.append(nameEl, botTagEl);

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
    botTagEl,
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

    node.nameEl.textContent = `${p.name}${isHero ? " (YOU)" : ""}`;
    node.botTagEl.classList.toggle("hidden", !p.is_bot);
    node.posEl.textContent = p.position || "";
    node.stackEl.textContent = fmtMoney(p.stack);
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
    els.statusBanner.textContent = "Dealing next hand...";
    els.statusBanner.classList.remove("hidden");
    return;
  }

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

  if (hand.phase === "HAND_OVER") {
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
      els.statusBanner.textContent = summary || "Hand complete — dealing next hand...";
    }
    els.statusBanner.classList.remove("hidden");
  } else {
    els.statusBanner.classList.add("hidden");
  }
}

function renderHistoryAndSeatPanel(table) {
  const hand = table.hand;
  const handId = hand ? hand.hand_id : null;
  els.sidebarTableTitle.textContent = `${table.table_name} (${table.blinds})`;
  els.handBadge.textContent = `#${table.hand_number || 0}`;
  els.streetBadge.textContent = hand ? hand.street : "—";

  const history = hand?.history || [];
  if (handId !== state.lastHandId || history.length !== state.lastHistoryCount) {
    state.lastHandId = handId;
    state.lastHistoryCount = history.length;

    if (!history.length) {
      els.historyLog.innerHTML = `<div class="muted" style="font-size:12px;">Waiting for next hand...</div>`;
    } else {
      els.historyLog.innerHTML = history
        .map((entry) => {
          if (entry[0] === "Hand Id:") return "";
          if (entry[0] === "New Street:") {
            return `<div class="history-item street-sep">${entry[1]}</div>`;
          }
          if (entry.length === 4) {
            const [, name, action] = entry;
            return `
              <div class="history-item">
                <span class="h-player ${name === state.viewer ? "you" : ""}">${name}</span>
                <span class="h-action">${action}</span>
              </div>`;
          }
          if (entry.length >= 5) {
            const [, name, action, amt] = entry;
            return `
              <div class="history-item">
                <span class="h-player ${name === state.viewer ? "you" : ""}">${name}</span>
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

  // Seat panel (Take Seat / Leave Table)
  const wallet = state.room?.bankroll?.balance ?? 0;
  const seatKey = JSON.stringify({
    tid: table.table_id,
    seated: table.human_seated,
    pendingIn: table.pending_sit_in,
    pendingOut: table.pending_leave,
    wallet,
  });
  if (seatKey === state.lastSeatPanelKey) return;
  state.lastSeatPanelKey = seatKey;

  if (table.human_seated) {
    if (table.pending_leave) {
      els.seatPanel.innerHTML = `
        <div class="muted">Leaving after this hand — your chips will return to your wallet.</div>
      `;
    } else {
      els.seatPanel.innerHTML = `
        <div class="muted">Seated with buy-in <strong>${fmtMoney(table.human_buy_in)}</strong>.</div>
        <button id="btn-leave-table" class="btn btn-danger btn-sm">Leave Table & Cash Out</button>
      `;
      document.getElementById("btn-leave-table").onclick = () => {
        sendMsg({ type: "LEAVE_TABLE", table_id: table.table_id });
      };
    }
  } else if (table.pending_sit_in !== null) {
    els.seatPanel.innerHTML = `
      <div class="muted">Queued with <strong>${fmtMoney(table.pending_sit_in)}</strong> — joining next hand.</div>
      <button id="btn-cancel-sit" class="btn btn-ghost btn-sm">Cancel & Refund</button>
    `;
    document.getElementById("btn-cancel-sit").onclick = () => {
      sendMsg({ type: "LEAVE_TABLE", table_id: table.table_id });
    };
  } else {
    const maxAffordable = Math.min(table.max_buy_in, wallet);
    const defaultVal = Math.max(
      table.min_buy_in,
      Math.min(table.default_buy_in, maxAffordable)
    );
    const canAfford = wallet >= table.min_buy_in;
    els.seatPanel.innerHTML = `
      <div class="muted">Buy-in (${fmtMoney(table.min_buy_in)} – ${fmtMoney(table.max_buy_in)})</div>
      <div class="buyin-row">
        <input id="buyin-input" class="buyin-input" type="number"
               min="${table.min_buy_in}" max="${maxAffordable}" step="50"
               value="${canAfford ? defaultVal : table.min_buy_in}" ${canAfford ? "" : "disabled"} />
        <button id="btn-sit-in" class="btn btn-primary btn-sm" ${canAfford ? "" : "disabled"}>Take Seat</button>
      </div>
      ${canAfford ? "" : `<div class="neg">Insufficient wallet balance.</div>`}
    `;
    const btnSit = document.getElementById("btn-sit-in");
    if (btnSit && canAfford) {
      btnSit.onclick = () => {
        const amt = Number(document.getElementById("buyin-input").value);
        sendMsg({ type: "SIT_IN", table_id: table.table_id, buy_in: amt });
      };
    }
  }
}

/* ==================== ACTION DOCK & BET INPUT UX ==================== */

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
  const table = state.tableStates[state.selectedTab];
  const turn = table?.hand?.turn;
  if (!turn || turn.player !== state.viewer) return;
  const defaultAct = getDefaultAction(turn);
  els.actionButtons.querySelectorAll("button[data-action]").forEach((btn) => {
    btn.classList.toggle("btn-default-action", btn.dataset.action === defaultAct);
  });
}

function submitPlayerAction(action, turn) {
  if (!turn || state.selectedTab === "bankroll") return;
  let amount = null;
  if (action === "Bet" || action === "Raise") {
    const minLegal = action === "Bet" ? turn.min_bet : turn.min_raise_add;
    const raw = Number(els.betInput.value);
    amount = !state.betAmountModified && raw < minLegal ? minLegal : Math.trunc(raw);
  }
  sendMsg({ type: "ACTION", table_id: state.selectedTab, action, amount });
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

  requestAnimationFrame(() => {
    els.betInput.focus();
    els.betInput.select();
  });
}

function renderActionDock(table) {
  const hand = table.hand;
  const turn = hand?.turn || null;

  const actionKey = JSON.stringify({
    tid: table.table_id,
    seated: table.human_seated,
    pendingIn: table.pending_sit_in,
    handId: hand?.hand_id || null,
    phase: hand?.phase || null,
    player: turn?.player || null,
    options: turn?.options || null,
    toCall: turn?.to_call || 0,
    minBet: turn?.min_bet || 0,
    minRaise: turn?.min_raise_add || 0,
    maxBet: turn?.max_bet_add || 0,
  });

  // Left hero info
  if (!table.human_seated && table.pending_sit_in === null) {
    els.heroInfo.innerHTML = `<span class="muted">Spectating <strong>${table.table_name}</strong> (${table.blinds}) — autonomous bots are playing live.</span>`;
  } else if (table.pending_sit_in !== null) {
    els.heroInfo.innerHTML = `<span class="muted">Seated with <strong>${fmtMoney(table.pending_sit_in)}</strong> — you will be dealt into the next hand.</span>`;
  } else {
    const hero = (hand?.players || []).find((p) => p.name === state.viewer);
    if (hero) {
      const rankPill = hero.hand_name ? `<span class="hand-rank-pill">${hero.hand_name}</span>` : "";
      const toCallHtml =
        turn && turn.player === state.viewer && turn.to_call > 0
          ? `<span>To Call: <strong style="color:var(--gold)">$${turn.to_call}</strong></span>`
          : "";
      els.heroInfo.innerHTML = `
        ${rankPill}
        <span>Stack: <strong style="color:var(--green)">${fmtMoney(hero.stack)}</strong></span>
        ${toCallHtml}
      `;
    } else {
      els.heroInfo.innerHTML = `<span class="muted">Seated at <strong>${table.table_name}</strong>.</span>`;
    }
  }

  if (actionKey === state.lastActionKey) return;
  state.lastActionKey = actionKey;

  if (!table.human_seated) {
    els.betControls.classList.add("hidden");
    if (table.pending_sit_in !== null) {
      els.actionButtons.innerHTML = `<span class="muted">Joining next hand...</span>`;
    } else {
      els.actionButtons.innerHTML = `<button id="btn-dock-sit" class="btn btn-primary">Take Seat (${fmtMoney(table.default_buy_in)})</button>`;
      document.getElementById("btn-dock-sit").onclick = () => {
        sendMsg({ type: "SIT_IN", table_id: table.table_id, buy_in: table.default_buy_in });
      };
    }
    return;
  }

  if (!hand || hand.phase === "HAND_OVER") {
    els.betControls.classList.add("hidden");
    els.actionButtons.innerHTML = `<span class="muted">Next hand dealing automatically...</span>`;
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
      if (opt === "Call" && turn.to_call > 0) label = `Call $${turn.to_call}`;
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

/* ==================== TURN TIMER BAR ==================== */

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

  const key = `${table.table_id}:${timer.token}`;
  if (!state.activeTimer || state.activeTimer.key !== key) {
    state.activeTimer = {
      key,
      player: timer.player,
      durationMs: timer.duration * 1000,
      deadlineMs: performance.now() + timer.remaining * 1000,
    };
  }

  if (state.timerRafId === null) {
    state.timerRafId = requestAnimationFrame(tickTurnTimer);
  }
}

function tickTurnTimer(now) {
  const active = state.activeTimer;
  if (!active || state.selectedTab === "bankroll") {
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

function renderActiveTable() {
  const table = state.tableStates[state.selectedTab];
  if (!table) return;
  state.renderedTableId = state.selectedTab;
  renderSeats(table);
  renderBoardAndPots(table);
  renderHistoryAndSeatPanel(table);
  renderActionDock(table);
  syncTurnTimer(table);
}

/* ==================== BANKROLL & EARNINGS SCREEN ==================== */

function renderEarningsChartSVG(curve) {
  const pts = curve && curve.length ? curve : [{ hand: 0, net: 0 }];
  const W = 560;
  const H = 185;
  const padL = 52;
  const padR = 16;
  const padT = 16;
  const padB = 26;
  const plotW = W - padL - padR;
  const plotH = H - padT - padB;

  const nets = pts.map((p) => p.net);
  let minY = Math.min(0, ...nets);
  let maxY = Math.max(0, ...nets);
  if (minY === maxY) {
    minY -= 100;
    maxY += 100;
  } else {
    const pad = (maxY - minY) * 0.12;
    minY -= pad;
    maxY += pad;
  }

  const maxX = Math.max(1, pts.length - 1);
  const mapX = (i) => padL + (i / maxX) * plotW;
  const mapY = (v) => padT + ((maxY - v) / (maxY - minY)) * plotH;
  const zeroY = mapY(0);

  const coords = pts.map((p, i) => `${mapX(i).toFixed(1)},${mapY(p.net).toFixed(1)}`);
  const linePath = `M ${coords.join(" L ")}`;
  const areaPath = `${linePath} L ${mapX(pts.length - 1).toFixed(1)},${zeroY.toFixed(1)} L ${mapX(0).toFixed(1)},${zeroY.toFixed(1)} Z`;

  const lastNet = pts[pts.length - 1].net;
  const stroke = lastNet >= 0 ? "#2ecc71" : "#e74c3c";
  const fill = lastNet >= 0 ? "rgba(46, 204, 113, 0.16)" : "rgba(231, 76, 60, 0.16)";

  return `
    <svg viewBox="0 0 ${W} ${H}" width="100%" height="185" xmlns="http://www.w3.org/2000/svg">
      <!-- Zero baseline -->
      <line x1="${padL}" y1="${zeroY.toFixed(1)}" x2="${W - padR}" y2="${zeroY.toFixed(1)}"
            stroke="rgba(255,255,255,0.22)" stroke-dasharray="4 4" stroke-width="1"/>
      <!-- Y labels -->
      <text x="${padL - 6}" y="${padT + 4}" text-anchor="end" font-size="10" fill="#8b98ab">${fmtSigned(Math.round(maxY))}</text>
      <text x="${padL - 6}" y="${zeroY.toFixed(1)}" dy="3" text-anchor="end" font-size="10" fill="#e5c16c">$0</text>
      <text x="${padL - 6}" y="${H - padB}" text-anchor="end" font-size="10" fill="#8b98ab">${fmtSigned(Math.round(minY))}</text>
      <!-- Area & line -->
      ${pts.length > 1 ? `<path d="${areaPath}" fill="${fill}"/>` : ""}
      ${pts.length > 1 ? `<path d="${linePath}" fill="none" stroke="${stroke}" stroke-width="2.4" stroke-linejoin="round"/>` : ""}
      <circle cx="${mapX(pts.length - 1).toFixed(1)}" cy="${mapY(lastNet).toFixed(1)}" r="4" fill="${stroke}"/>
    </svg>
  `;
}

function renderBankrollScreen() {
  if (!state.room) return;
  const b = state.room.bankroll;
  const netCls = b.total_net > 0 ? "pos" : b.total_net < 0 ? "neg" : "";

  els.kpiGrid.innerHTML = `
    <div class="kpi-card">
      <div class="kpi-label">Available Wallet</div>
      <div class="kpi-value pos">${fmtMoney(b.balance)}</div>
      <div class="kpi-sub">Ready to buy in at any table</div>
    </div>
    <div class="kpi-card">
      <div class="kpi-label">Chips in Play</div>
      <div class="kpi-value" style="color:var(--gold)">${fmtMoney(b.chips_in_play)}</div>
      <div class="kpi-sub">Across ${b.active_seats.length} active table(s)</div>
    </div>
    <div class="kpi-card">
      <div class="kpi-label">Total Net Worth</div>
      <div class="kpi-value">${fmtMoney(b.total_equity)}</div>
      <div class="kpi-sub">Wallet + chips on tables</div>
    </div>
    <div class="kpi-card">
      <div class="kpi-label">Lifetime Profit / Loss</div>
      <div class="kpi-value ${netCls}">${fmtSigned(b.total_net)}</div>
      <div class="kpi-sub">${b.hands_played} hands • ${b.win_rate}% win rate</div>
    </div>
  `;

  els.chartMeta.textContent = `${b.hands_played} hand(s) played`;
  els.earningsChart.innerHTML = renderEarningsChartSVG(b.equity_curve);

  els.activeSeatsCount.textContent = `${b.active_seats.length} seated`;
  if (!b.active_seats.length) {
    els.activeSeatsList.innerHTML = `
      <div class="muted" style="font-size:13px;">You are not seated at any table yet. Pick a table from the top bar or click below:</div>
      <div style="display:flex; flex-wrap:wrap; gap:8px; margin-top:6px;">
        ${state.room.tables
          .map(
            (t) =>
              `<button class="btn btn-primary btn-sm" data-quick-sit="${t.id}" data-buyin="${t.default_buy_in}">Sit at ${t.name} (${fmtMoney(t.default_buy_in)})</button>`
          )
          .join("")}
      </div>
    `;
    els.activeSeatsList.querySelectorAll("button[data-quick-sit]").forEach((btn) => {
      btn.onclick = () => {
        const tid = btn.dataset.quickSit;
        sendMsg({ type: "SIT_IN", table_id: tid, buy_in: Number(btn.dataset.buyin) });
        selectTab(tid);
      };
    });
  } else {
    els.activeSeatsList.innerHTML = b.active_seats
      .map((s) => {
        const pCls = s.session_net > 0 ? "pos" : s.session_net < 0 ? "neg" : "muted";
        const statusTxt = s.pending_sit_in
          ? "Joining next hand"
          : s.pending_leave
          ? "Leaving after hand"
          : s.is_human_turn
          ? "YOUR TURN"
          : "Seated";
        return `
          <div class="active-seat-row">
            <div>
              <strong>${s.table_name}</strong> <span class="muted">(${s.blinds})</span>
              <div class="muted" style="font-size:11px;">
                Stack: <strong style="color:var(--green)">${fmtMoney(s.stack)}</strong>
                • Buy-in: ${fmtMoney(s.buy_in)}
                • P/L: <strong class="${pCls}">${fmtSigned(s.session_net)}</strong>
                • ${statusTxt}
              </div>
            </div>
            <div class="active-seat-actions">
              <button class="btn btn-ghost btn-sm" data-goto="${s.table_id}">View</button>
              <button class="btn btn-danger btn-sm" data-leave="${s.table_id}" ${s.pending_leave ? "disabled" : ""}>Leave</button>
            </div>
          </div>
        `;
      })
      .join("");

    els.activeSeatsList.querySelectorAll("button[data-goto]").forEach((btn) => {
      btn.onclick = () => selectTab(btn.dataset.goto);
    });
    els.activeSeatsList.querySelectorAll("button[data-leave]").forEach((btn) => {
      btn.onclick = () => sendMsg({ type: "LEAVE_TABLE", table_id: btn.dataset.leave });
    });
  }

  const ledger = [...(b.ledger || [])].reverse();
  if (!ledger.length) {
    els.ledgerList.innerHTML = `<div class="muted" style="font-size:12px;">No buy-ins, cash-outs, or hands recorded yet.</div>`;
  } else {
    els.ledgerList.innerHTML = ledger
      .slice(0, 40)
      .map((item) => {
        if (item.type === "buy_in") {
          return `
            <div class="ledger-row">
              <span class="pill pill-muted">Buy-In</span>
              <span>${item.table_name}</span>
              <span class="neg">${fmtSigned(item.amount)}</span>
              <span class="muted">Wallet ${fmtMoney(item.balance)}</span>
            </div>`;
        }
        if (item.type === "cash_out") {
          return `
            <div class="ledger-row">
              <span class="pill pill-muted">Cash-Out</span>
              <span>${item.table_name}</span>
              <span class="pos">${fmtSigned(item.amount)}</span>
              <span class="muted">Wallet ${fmtMoney(item.balance)}</span>
            </div>`;
        }
        const cls = item.net > 0 ? "pos" : item.net < 0 ? "neg" : "muted";
        return `
          <div class="ledger-row">
            <span class="pill pill-muted">Hand #${item.hand}</span>
            <span>${item.table_name}</span>
            <span class="${cls}">${fmtSigned(item.net)}</span>
            <span class="muted">Stack ${fmtMoney(item.stack)}</span>
          </div>`;
      })
      .join("");
  }
}

function renderAll() {
  renderTopTabs();
  const isBankroll = state.selectedTab === "bankroll";
  els.tableView.classList.toggle("hidden", isBankroll);
  els.actionDock.classList.toggle("hidden", isBankroll);
  els.bankrollView.classList.toggle("hidden", !isBankroll);

  if (isBankroll) {
    renderBankrollScreen();
  } else {
    renderActiveTable();
  }
}

/* ==================== GLOBAL UI LISTENERS ==================== */

els.walletPill.addEventListener("click", () => selectTab("bankroll"));

els.fourColorToggle.addEventListener("change", () => {
  state.fourColor = els.fourColorToggle.checked;
  if (state.selectedTab !== "bankroll") {
    renderActiveTable();
  }
});

els.btnResetBankroll.addEventListener("click", () => {
  sendMsg({ type: "RESET_BANKROLL" });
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
    const table = state.tableStates[state.selectedTab];
    const turn = table?.hand?.turn;
    if (!turn || turn.player !== state.viewer) return;
    const defaultAct = getDefaultAction(turn);
    if (defaultAct) submitPlayerAction(defaultAct, turn);
  } else if (e.key === "Escape") {
    els.betInput.blur();
  }
});

document.querySelectorAll(".btn-preset").forEach((btn) => {
  btn.addEventListener("click", () => {
    const table = state.tableStates[state.selectedTab];
    const turn = table?.hand?.turn;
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

document.addEventListener("keydown", (e) => {
  if (e.target && (e.target.tagName === "INPUT" || e.target.tagName === "TEXTAREA")) {
    return;
  }
  if (state.selectedTab === "bankroll") return;
  const table = state.tableStates[state.selectedTab];
  const turn = table?.hand?.turn;
  if (!turn || turn.player !== state.viewer) return;

  if (e.key === "Enter") {
    const defaultAct = getDefaultAction(turn);
    if (defaultAct) submitPlayerAction(defaultAct, turn);
    return;
  }

  const matched = Object.entries(ACTION_KEYS).find(([, key]) => key === e.key);
  if (matched && turn.options.includes(matched[0])) {
    submitPlayerAction(matched[0], turn);
  }
});

connect();
