import * as _cardsInit from "/static/cards.js?v=8";
import * as _chipsInit from "/static/chips.js?v=4";
import * as _soundsInit from "/static/sounds.js?v=4";

let renderCardBack = _cardsInit.renderCardBack;
let renderCardSVG = _cardsInit.renderCardSVG;
let computeDealerButtonPosition = _chipsInit.computeDealerButtonPosition;
let computeTableBetPositions = _chipsInit.computeTableBetPositions;
let computeTableStackPositions = _chipsInit.computeTableStackPositions;
let formatChipBreakdownTooltip = _chipsInit.formatChipBreakdownTooltip;
let renderChipStackSVG = _chipsInit.renderChipStackSVG;
let playCardDeal = _soundsInit.playCardDeal;
let playCheck = _soundsInit.playCheck;
let playChipAction = _soundsInit.playChipAction;
let playFold = _soundsInit.playFold;
let playPotSweep = _soundsInit.playPotSweep;
let playWin = _soundsInit.playWin;
let playYourTurn = _soundsInit.playYourTurn;
let setSoundEnabled = _soundsInit.setSoundEnabled;
let unlockAudio = _soundsInit.unlockAudio;

const ACTION_KEYS = {
  Fold: "F",
  Check: "C",
  Call: "C",
  Bet: "B",
  Raise: "R",
  AllIn: "A",
};

function findShortcutAction(key, options) {
  if (!key || !Array.isArray(options)) return null;
  const k = key.toLowerCase();
  if (k === "x" && options.includes("Check")) return "Check";
  for (const opt of options) {
    const mapped = ACTION_KEYS[opt];
    if (mapped && mapped.toLowerCase() === k) {
      return opt;
    }
  }
  return null;
}

const TOKEN_STORAGE_KEY = "poker_session_token";

function initTabTokenFromUrl() {
  const params = new URLSearchParams(location.search);
  let dirty = false;
  const urlToken = params.get("token");
  if (urlToken) {
    sessionStorage.setItem(TOKEN_STORAGE_KEY, urlToken);
    params.delete("token");
    dirty = true;
  }
  if (params.has("_r")) {
    params.delete("_r");
    dirty = true;
  }
  if (dirty) {
    const qs = params.toString();
    history.replaceState(null, "", `${location.pathname}${qs ? `?${qs}` : ""}`);
  }
  return sessionStorage.getItem(TOKEN_STORAGE_KEY) || null;
}

const OPENED_TABLES_KEY = "poker_opened_tables";

function loadOpenedTables() {
  try {
    const raw = sessionStorage.getItem(OPENED_TABLES_KEY);
    if (!raw) return [];
    const arr = JSON.parse(raw);
    return Array.isArray(arr) ? arr.filter((id) => typeof id === "string" && id) : [];
  } catch {
    return [];
  }
}

function saveOpenedTables(ids) {
  try {
    sessionStorage.setItem(OPENED_TABLES_KEY, JSON.stringify(ids));
  } catch {}
}

function getInitialTabFromUrl() {
  const seg = decodeURIComponent(location.pathname.replace(/^\/+|\/+$/g, ""));
  if (!seg || seg.includes("/")) return "game";
  return seg;
}

const state = {
  ws: null,
  reconnectTimer: null,
  token: initTabTokenFromUrl(),
  user: null, // { username, is_admin }
  viewer: null,
  room: null, // { viewer, is_admin, tables: [...], bankroll: {...}, admin_users?: [...], archived_tables?: [...] }
  tableStates: {}, // table_id -> table state dict
  selectedTab: getInitialTabFromUrl(), // table_id, "game", "tables", "bankroll", "options", or "admin"
  openedTableIds: loadOpenedTables(),
  closedTableIds: new Set(),
  lastGameTableId: null,
  toastTimer: null,
  // Render caches for the currently viewed table (prevents flicker)
  renderedTableId: null,
  lastBoardKeys: ["", "", "", "", ""],
  lastPotsKey: "",
  lastActionKey: "",
  lastSeatPanelKey: "",
  lastHistoryKey: "",
  liveHandExpanded: false,
  expandedPrevHands: new Set(),
  seatNodes: new Map(),
  betNodes: new Map(),
  lastHandId: null,
  lastStreet: null,
  awardedHandId: null,
  seenDeals: new Map(), // table_id -> { handId, boardIndices: Set, holePlayers: Set }
  _potPulseTimer: null,
  // Active turn timer state synced from server
  activeTimer: null,
  timerRafId: null,
  // Bet input tracking for default Enter action
  turnDefaultAmount: 0,
  betAmountModified: false,
  betTypedStreetKey: null,
  betTypedInTurn: false,
  // Display amounts in BB vs $ (persisted)
  displayInBB: localStorage.getItem("poker_display_bb") === "1",
  // Pre-action selections per table: table_id -> { type, handId }
  preActions: new Map(),
  // Keyboard shortcuts popover open state
  shortcutsOpen: false,
  // Track background tables currently awaiting hero's action (for sound & title alerts)
  urgentTableIds: new Set(),
  // Live asset hot-reload state synced from server
  assetVersion: "",
  autoReloadAssets: false,
};

const els = {
  // Auth / Login
  loginScreen: document.getElementById("login-screen"),
  loginForm: document.getElementById("login-form"),
  loginUsername: document.getElementById("login-username"),
  loginPassword: document.getElementById("login-password"),
  loginError: document.getElementById("login-error"),
  appShell: document.getElementById("app-shell"),
  currentUserBadge: document.getElementById("current-user-badge"),
  btnLogout: document.getElementById("btn-logout"),
  btnNavGame: document.getElementById("btn-nav-game"),
  openedTablesCount: document.getElementById("opened-tables-count"),
  btnNavTables: document.getElementById("btn-nav-tables"),
  activeTablesCount: document.getElementById("active-tables-count"),
  btnNavBankroll: document.getElementById("btn-nav-bankroll"),
  btnNavOptions: document.getElementById("btn-nav-options"),
  btnNavAdmin: document.getElementById("btn-nav-admin"),
  // Topbar & Views
  wsStatus: document.getElementById("ws-status"),
  tableTabs: document.getElementById("table-tabs"),
  walletBalance: document.getElementById("wallet-balance"),
  tableView: document.getElementById("table-view"),
  emptyRoomView: document.getElementById("empty-room-view"),
  emptyRoomTitle: document.getElementById("empty-room-title"),
  emptyRoomDesc: document.getElementById("empty-room-desc"),
  btnEmptyBrowseTables: document.getElementById("btn-empty-browse-tables"),
  btnEmptyNewTable: document.getElementById("btn-empty-new-table"),
  btnEmptyHistory: document.getElementById("btn-empty-history"),
  tablesView: document.getElementById("tables-view"),
  btnTablesNewTable: document.getElementById("btn-tables-new-table"),
  btnTablesDeleteAll: document.getElementById("btn-tables-delete-all"),
  tablesLobbyCount: document.getElementById("tables-lobby-count"),
  tablesLobbyList: document.getElementById("tables-lobby-list"),
  bankrollView: document.getElementById("bankroll-view"),
  optionsView: document.getElementById("options-view"),
  adminView: document.getElementById("admin-view"),
  // User Options form
  optionsForm: document.getElementById("user-options-form"),
  optDisplayName: document.getElementById("opt-display-name"),
  optLoginHint: document.getElementById("opt-login-hint"),
  optCardStyle: document.getElementById("opt-card-style"),
  optCardBack: document.getElementById("opt-card-back"),
  optTableTheme: document.getElementById("opt-table-theme"),
  optBgTheme: document.getElementById("opt-bg-theme"),
  optBuyinBb: document.getElementById("opt-buyin-bb"),
  optWinnerStyle: document.getElementById("opt-winner-style"),
  optFourColor: document.getElementById("opt-four-color"),
  optAutoFocus: document.getElementById("opt-auto-focus"),
  optSquaredUi: document.getElementById("opt-squared-ui"),
  optSoundEnabled: document.getElementById("opt-sound-enabled"),
  optApplyAll: document.getElementById("opt-apply-all"),
  actionDock: document.getElementById("action-dock"),
  sidebarTableTitle: document.getElementById("sidebar-table-title"),
  sidebarAdminSection: document.getElementById("sidebar-admin-section"),
  btnRenameTableInline: document.getElementById("btn-rename-table-inline"),
  btnAdminRake: document.getElementById("btn-admin-rake"),
  rakeModal: document.getElementById("rake-modal"),
  rakeModalTitle: document.getElementById("rake-modal-title"),
  rakeModalSubtitle: document.getElementById("rake-modal-subtitle"),
  rakeStatsBody: document.getElementById("rake-stats-body"),
  rakeEditForm: document.getElementById("rake-edit-form"),
  rakeEditPct: document.getElementById("rake-edit-pct"),
  rakeEditCap: document.getElementById("rake-edit-cap"),
  btnRefreshRakeModal: document.getElementById("btn-refresh-rake-modal"),
  btnCloseRakeModal: document.getElementById("btn-close-rake-modal"),
  btnLiveHistory: document.getElementById("btn-live-history"),
  historyPopup: document.getElementById("history-popup"),
  historyPopupHand: document.getElementById("history-popup-hand"),
  btnPopupLiveHistory: document.getElementById("btn-popup-live-history"),
  btnCloseHistoryPopup: document.getElementById("btn-close-history-popup"),
  sidebarChatSection: document.getElementById("sidebar-chat-section"),
  btnToggleChat: document.getElementById("btn-toggle-chat"),
  chatPopupCount: document.getElementById("chat-popup-count"),
  chatLog: document.getElementById("chat-log"),
  chatForm: document.getElementById("chat-form"),
  chatInput: document.getElementById("chat-input"),
  btnClearChat: document.getElementById("btn-clear-chat"),
  handBadge: document.getElementById("hand-badge"),
  streetBadge: document.getElementById("street-badge"),
  btnOpenStyleModal: document.getElementById("btn-open-style-modal"),
  btnRandomStyle: document.getElementById("btn-random-style"),
  tableFourColor: document.getElementById("table-four-color"),
  tableSoundToggle: document.getElementById("table-sound-toggle"),
  tableRevealWrap: document.getElementById("table-reveal-wrap"),
  tableRevealCards: document.getElementById("table-reveal-cards"),
  tableFreezeWrap: document.getElementById("table-freeze-wrap"),
  tableFreezeToggle: document.getElementById("table-freeze-toggle"),
  tableFullGpuWrap: document.getElementById("table-full-gpu-wrap"),
  tableFullGpuToggle: document.getElementById("table-full-gpu-toggle"),
  btnKickBots: document.getElementById("btn-kick-bots"),
  // Style Options modal
  styleModal: document.getElementById("table-style-modal"),
  styleModalCard: document.getElementById("style-modal-card"),
  styleModalDragHandle: document.getElementById("style-modal-drag-handle"),
  btnCloseStyleModal: document.getElementById("btn-close-style-modal"),
  btnDoneStyleModal: document.getElementById("btn-done-style-modal"),
  stylePreviewFront: document.getElementById("style-preview-front"),
  stylePreviewBack: document.getElementById("style-preview-back"),
  styleFrontPills: document.getElementById("style-front-pills"),
  styleBackPills: document.getElementById("style-back-pills"),
  styleTableSwatches: document.getElementById("style-table-swatches"),
  styleBgSwatches: document.getElementById("style-bg-swatches"),
  styleWinnerPills: document.getElementById("style-winner-pills"),
  potsBar: document.getElementById("pots-bar"),
  boardCards: document.getElementById("board-cards"),
  boardCardsSecond: document.getElementById("board-cards-second"),
  statusBanner: document.getElementById("status-banner"),
  adminRevealWarning: document.getElementById("admin-reveal-warning"),
  sitoutFloatingBanner: document.getElementById("sitout-floating-banner"),
  tableFitBox: document.getElementById("table-fit-box"),
  tableCanvas: document.getElementById("table-canvas"),
  tableZoomSlider: document.getElementById("table-zoom-slider"),
  btnZoomOut: document.getElementById("btn-zoom-out"),
  btnZoomIn: document.getElementById("btn-zoom-in"),
  btnZoomReset: document.getElementById("btn-zoom-reset"),
  uiZoomSlider: document.getElementById("ui-zoom-slider"),
  btnUiZoomOut: document.getElementById("btn-ui-zoom-out"),
  btnUiZoomIn: document.getElementById("btn-ui-zoom-in"),
  btnUiZoomReset: document.getElementById("btn-ui-zoom-reset"),
  btnMobileRotateTable: document.getElementById("btn-mobile-rotate-table"),
  stacksLayer: document.getElementById("stacks-layer"),
  betsLayer: document.getElementById("bets-layer"),
  tableDealerBtn: document.getElementById("table-dealer-btn"),
  seatsLayer: document.getElementById("seats-layer"),
  historyLog: document.getElementById("history-log"),
  seatPanel: document.getElementById("seat-panel"),
  heroInfo: document.getElementById("hero-info"),
  betControls: document.getElementById("bet-controls"),
  betSlider: document.getElementById("bet-slider"),
  betCurrencyPrefix: document.getElementById("bet-currency-prefix"),
  betInput: document.getElementById("bet-input"),
  actionButtons: document.getElementById("action-buttons"),
  kpiGrid: document.getElementById("kpi-grid"),
  chartMeta: document.getElementById("chart-meta"),
  earningsChart: document.getElementById("earnings-chart"),
  activeSeatsCount: document.getElementById("active-seats-count"),
  activeSeatsList: document.getElementById("active-seats-list"),
  ledgerList: document.getElementById("ledger-list"),
  myHistoryCount: document.getElementById("my-history-count"),
  myTablesHistoryList: document.getElementById("my-tables-history-list"),
  // Admin view
  adminCreateForm: document.getElementById("admin-create-user-form"),
  adminNewUsername: document.getElementById("admin-new-username"),
  adminNewPassword: document.getElementById("admin-new-password"),
  adminNewBalance: document.getElementById("admin-new-balance"),
  adminNewIsAdmin: document.getElementById("admin-new-isadmin"),
  adminUsersTotalCount: document.getElementById("admin-users-total-count"),
  adminUsersCount: document.getElementById("admin-users-count"),
  adminRakeTablesBadge: document.getElementById("admin-rake-tables-badge"),
  adminRakeOverview: document.getElementById("admin-rake-overview"),
  btnAdminRakeRefresh: document.getElementById("btn-admin-rake-refresh"),
  adminLlmStatus: document.getElementById("admin-llm-status"),
  adminLlmModel: document.getElementById("admin-llm-model"),
  adminLlmDevice: document.getElementById("admin-llm-device"),
  btnAdminLlmLoad: document.getElementById("btn-admin-llm-load"),
  btnAdminLlmUnload: document.getElementById("btn-admin-llm-unload"),
  adminLlmEnabled: document.getElementById("admin-llm-enabled"),
  adminLlmMeta: document.getElementById("admin-llm-meta"),
  adminAssetVersion: document.getElementById("admin-asset-version"),
  btnAdminSoftReload: document.getElementById("btn-admin-soft-reload"),
  btnAdminFullReload: document.getElementById("btn-admin-full-reload"),
  btnAdminRestartEngine: document.getElementById("btn-admin-restart-engine"),
  adminAutoReloadToggle: document.getElementById("admin-auto-reload-toggle"),
  adminUsersList: document.getElementById("admin-users-list"),
  adminBotsCount: document.getElementById("admin-bots-count"),
  btnAdminResetBots: document.getElementById("btn-admin-reset-bots"),
  adminBotsList: document.getElementById("admin-bots-list"),
  adminSimulationsList: document.getElementById("admin-simulations-list"),
  adminHistoryCount: document.getElementById("admin-history-count"),
  btnAdminPurgeAllHistory: document.getElementById("btn-admin-purge-all-history"),
  adminHistoryList: document.getElementById("admin-history-list"),
  // Create Table modal
  tournamentHud: document.getElementById("tournament-hud"),
  createModal: document.getElementById("create-table-modal"),
  createForm: document.getElementById("create-table-form"),
  btnCloseModal: document.getElementById("btn-close-modal"),
  btnCancelModal: document.getElementById("btn-cancel-modal"),
  gameTypePills: document.getElementById("game-type-pills"),
  cashTableFields: document.getElementById("cash-table-fields"),
  tournamentTableFields: document.getElementById("tournament-table-fields"),
  newTableName: document.getElementById("new-table-name"),
  newTableSb: document.getElementById("new-table-sb"),
  newTableBbLabel: document.getElementById("new-table-bb-label"),
  newTableBuyin: document.getElementById("new-table-buyin"),
  newTableMaxBuyin: document.getElementById("new-table-max-buyin"),
  newTableBuyinRange: document.getElementById("new-table-buyin-range"),
  rakePresets: document.getElementById("rake-presets"),
  newTableRakePct: document.getElementById("new-table-rake-pct"),
  newTableRakeCap: document.getElementById("new-table-rake-cap"),
  newTableRakeHint: document.getElementById("new-table-rake-hint"),
  newTableHumanOnly: document.getElementById("new-table-human-only"),
  tableBotPickerField: document.getElementById("table-bot-picker-field"),
  botPickerCount: document.getElementById("bot-picker-count"),
  botPickerGrid: document.getElementById("bot-picker-grid"),
  btnRandomizeBots: document.getElementById("btn-randomize-bots"),
  btnClearBots: document.getElementById("btn-clear-bots"),
  newTableFullGpu: document.getElementById("new-table-full-gpu"),
  tableGpuField: document.getElementById("table-gpu-field"),
  blindPresets: document.getElementById("blind-presets"),
  seatCountPills: document.getElementById("seat-count-pills"),
  tournBuyinPresets: document.getElementById("tourn-buyin-presets"),
  newTournBuyin: document.getElementById("new-tourn-buyin"),
  newTournPoolPreview: document.getElementById("new-tourn-pool-preview"),
  tournChipsPresets: document.getElementById("tourn-chips-presets"),
  newTournChips: document.getElementById("new-tourn-chips"),
  newTournBbDepth: document.getElementById("new-tourn-bb-depth"),
  newTournSb: document.getElementById("new-tourn-sb"),
  newTournBbLabel: document.getElementById("new-tourn-bb-label"),
  newTournLvlMins: document.getElementById("new-tourn-lvl-mins"),
  tournSpeedPresets: document.getElementById("tourn-speed-presets"),
  newTournPayout: document.getElementById("new-tourn-payout"),
  newTournLatereg: document.getElementById("new-tourn-latereg"),
  newTournRebuy: document.getElementById("new-tourn-rebuy"),
  newTournBots: document.getElementById("new-tourn-bots"),
  newTournSeatsSummary: document.getElementById("new-tourn-seats-summary"),
  cashHumanOnlyField: document.getElementById("cash-human-only-field"),
  appDialogModal: document.getElementById("app-dialog-modal"),
  appDialogTitle: document.getElementById("app-dialog-title"),
  appDialogMessage: document.getElementById("app-dialog-message"),
  appDialogInputWrap: document.getElementById("app-dialog-input-wrap"),
  appDialogInput: document.getElementById("app-dialog-input"),
  appDialogForm: document.getElementById("app-dialog-form"),
  appDialogClose: document.getElementById("app-dialog-close"),
  appDialogCancel: document.getElementById("app-dialog-cancel"),
  appDialogOk: document.getElementById("app-dialog-ok"),
  toast: document.getElementById("toast"),
};

// Bind login form immediately so it can never fall back to a native GET /? submit
if (els.loginForm) {
  els.loginForm.addEventListener("submit", async (e) => {
    e.preventDefault();
    if (els.loginError) els.loginError.classList.add("hidden");
    const submitBtn = els.loginForm.querySelector('button[type="submit"]');
    const origText = submitBtn ? submitBtn.textContent : "";
    const username = (els.loginUsername?.value || "").trim();
    const password = els.loginPassword?.value || "";
    if (!username || !password) return;
    if (submitBtn) {
      submitBtn.disabled = true;
      submitBtn.textContent = "Signing in...";
    }
    try {
      const res = await fetch("/api/login", {
        method: "POST",
        credentials: "same-origin",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ username, password }),
      });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) {
        if (els.loginError) {
          els.loginError.textContent = data.detail || "Invalid credentials";
          els.loginError.classList.remove("hidden");
        }
        return;
      }
      if (els.loginPassword) els.loginPassword.value = "";
      enterAuthenticatedApp(data.user, data.token);
    } catch (_) {
      if (els.loginError) {
        els.loginError.textContent = "Unable to reach server";
        els.loginError.classList.remove("hidden");
      }
    } finally {
      if (submitBtn) {
        submitBtn.disabled = false;
        submitBtn.textContent = origText;
      }
    }
  });
}

const TABLE_ZOOM_KEY = "poker_table_zoom";
const DEFAULT_TABLE_ZOOM = 130;
const isMobileViewport = () => window.matchMedia("(max-width: 900px)").matches;
let tableZoomAuto = isMobileViewport();

function getMinTableZoom() {
  return isMobileViewport() ? 25 : 60;
}

function computeAutoFitZoom() {
  const stage = els.tableFitBox?.parentElement;
  const target = els.tableFitBox || els.tableCanvas;
  if (!stage || !target) return DEFAULT_TABLE_ZOOM;
  const availW = stage.clientWidth;
  const availH = stage.clientHeight;
  if (availW <= 0 || availH <= 0) return DEFAULT_TABLE_ZOOM;
  const cs = getComputedStyle(stage);
  const padX = (parseFloat(cs.paddingLeft) || 0) + (parseFloat(cs.paddingRight) || 0);
  const padY = (parseFloat(cs.paddingTop) || 0) + (parseFloat(cs.paddingBottom) || 0);
  const innerW = Math.max(100, availW - padX - 2);
  const innerH = Math.max(100, availH - padY - 2);
  const natW = target.offsetWidth || 1250;
  const natH = target.offsetHeight || 900;
  const rawPct = Math.min(innerW / natW, innerH / natH) * 100;
  const stepped = Math.floor(rawPct * 2) / 2;
  return Math.max(getMinTableZoom(), Math.min(200, stepped));
}

function applyTableZoom(pct, persist = true) {
  const minZ = getMinTableZoom();
  if (els.tableZoomSlider) {
    els.tableZoomSlider.min = String(minZ);
  }
  const num = Number(pct);
  const clamped = Math.max(minZ, Math.min(200, Math.round((Number.isFinite(num) ? num : DEFAULT_TABLE_ZOOM) * 2) / 2));
  const zoomTarget = els.tableFitBox || els.tableCanvas;
  if (zoomTarget) {
    zoomTarget.style.zoom = String(clamped / 100);
  }
  if (els.tableZoomSlider) {
    els.tableZoomSlider.value = String(clamped);
  }
  if (els.btnZoomReset) {
    const label = Number.isInteger(clamped) ? `${clamped}%` : `${clamped.toFixed(1)}%`;
    els.btnZoomReset.textContent = label;
  }
  if (persist) {
    tableZoomAuto = false;
    try {
      localStorage.setItem(TABLE_ZOOM_KEY, String(clamped));
    } catch {}
  }
}

function applyAutoFitZoom() {
  if (!tableZoomAuto) return;
  const stage = els.tableFitBox?.parentElement;
  if (!stage || stage.clientWidth <= 0 || stage.clientHeight <= 0) return;
  applyTableZoom(computeAutoFitZoom(), false);
}

{
  let savedZoom = null;
  if (!isMobileViewport()) {
    try {
      const raw = localStorage.getItem(TABLE_ZOOM_KEY);
      if (raw !== null && raw !== "" && raw !== "auto") {
        const parsed = Number(raw);
        if (Number.isFinite(parsed) && parsed >= 60 && parsed <= 200) savedZoom = parsed;
      }
    } catch {}
  }
  if (savedZoom !== null) {
    tableZoomAuto = false;
    applyTableZoom(savedZoom, false);
  } else if (isMobileViewport()) {
    tableZoomAuto = true;
    applyTableZoom(50, false);
    requestAnimationFrame(applyAutoFitZoom);
  } else {
    tableZoomAuto = false;
    applyTableZoom(DEFAULT_TABLE_ZOOM, false);
  }
}

if (typeof ResizeObserver !== "undefined" && els.tableFitBox?.parentElement) {
  const zoomRo = new ResizeObserver(() => {
    if (tableZoomAuto) applyAutoFitZoom();
  });
  zoomRo.observe(els.tableFitBox.parentElement);
}

if (els.tableZoomSlider) {
  els.tableZoomSlider.addEventListener("input", () => {
    applyTableZoom(els.tableZoomSlider.value, true);
  });
}
if (els.btnZoomOut) {
  els.btnZoomOut.addEventListener("click", () => {
    const cur = Number(els.tableZoomSlider?.value || DEFAULT_TABLE_ZOOM);
    applyTableZoom(cur - 1, true);
  });
}
if (els.btnZoomIn) {
  els.btnZoomIn.addEventListener("click", () => {
    const cur = Number(els.tableZoomSlider?.value || DEFAULT_TABLE_ZOOM);
    applyTableZoom(cur + 1, true);
  });
}
if (els.btnZoomReset) {
  els.btnZoomReset.addEventListener("click", () => {
    if (isMobileViewport()) {
      tableZoomAuto = true;
      applyAutoFitZoom();
    } else {
      tableZoomAuto = false;
      applyTableZoom(DEFAULT_TABLE_ZOOM, true);
    }
  });
}

// Independent zoom control for non-game GUI elements (topbar, sidebar, action dock, views, modals)
const UI_ZOOM_KEY = "poker_ui_zoom";
const DEFAULT_UI_ZOOM = 130;

function applyUiZoom(pct, persist = true) {
  const num = Number(pct);
  const clamped = Math.max(75, Math.min(200, Math.round(Number.isFinite(num) ? num : DEFAULT_UI_ZOOM)));
  document.documentElement.style.setProperty("--ui-zoom", String(clamped / 100));
  if (els.uiZoomSlider) {
    els.uiZoomSlider.value = String(clamped);
  }
  if (els.btnUiZoomReset) {
    els.btnUiZoomReset.textContent = `${clamped}%`;
  }
  if (persist) {
    try {
      localStorage.setItem(UI_ZOOM_KEY, String(clamped));
    } catch {}
  }
  if (tableZoomAuto) {
    requestAnimationFrame(applyAutoFitZoom);
  }
}

{
  let savedUiZoom = isMobileViewport() ? 100 : DEFAULT_UI_ZOOM;
  if (!isMobileViewport()) {
    try {
      const raw = Number(localStorage.getItem(UI_ZOOM_KEY));
      if (Number.isFinite(raw) && raw >= 75 && raw <= 200) savedUiZoom = raw;
    } catch {}
  }
  applyUiZoom(savedUiZoom, false);
}

if (els.uiZoomSlider) {
  els.uiZoomSlider.addEventListener("input", () => {
    applyUiZoom(els.uiZoomSlider.value, true);
  });
}
if (els.btnUiZoomOut) {
  els.btnUiZoomOut.addEventListener("click", () => {
    const cur = Number(els.uiZoomSlider?.value || DEFAULT_UI_ZOOM);
    applyUiZoom(cur - 2, true);
  });
}
if (els.btnUiZoomIn) {
  els.btnUiZoomIn.addEventListener("click", () => {
    const cur = Number(els.uiZoomSlider?.value || DEFAULT_UI_ZOOM);
    applyUiZoom(cur + 2, true);
  });
}
if (els.btnUiZoomReset) {
  els.btnUiZoomReset.addEventListener("click", () => {
    applyUiZoom(DEFAULT_UI_ZOOM, true);
  });
}

// Mobile-only 90° table orientation flip (rotates only the table & game elements for a bigger portrait view)
const MOBILE_ROTATE_KEY = "poker_mobile_table_rotated";

function applyMobileTableRotation(rotated, persist = true) {
  const active = Boolean(rotated) && isMobileViewport();
  if (els.tableFitBox) {
    els.tableFitBox.classList.toggle("is-mobile-rotated", active);
  }
  if (els.btnMobileRotateTable) {
    els.btnMobileRotateTable.classList.toggle("is-active", active);
    els.btnMobileRotateTable.setAttribute("aria-pressed", String(active));
  }
  if (persist) {
    try {
      localStorage.setItem(MOBILE_ROTATE_KEY, rotated ? "1" : "0");
    } catch {}
  }
  if (isMobileViewport()) {
    tableZoomAuto = true;
    requestAnimationFrame(applyAutoFitZoom);
  }
}

{
  let savedRotate = false;
  try {
    savedRotate = localStorage.getItem(MOBILE_ROTATE_KEY) === "1";
  } catch {}
  if (savedRotate && isMobileViewport()) {
    applyMobileTableRotation(true, false);
  }
}

if (els.btnMobileRotateTable) {
  els.btnMobileRotateTable.addEventListener("click", () => {
    const next = !els.tableFitBox?.classList.contains("is-mobile-rotated");
    applyMobileTableRotation(next, true);
  });
}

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

function getTableBigBlind(table) {
  if (!table) return 20;
  if (typeof table.small_blind === "number" && table.small_blind > 0) {
    return table.small_blind * 2;
  }
  const m = String(table.blinds || "").match(/\$?([\d,]+)\s*\/\s*\$?([\d,]+)/);
  if (m) return Math.max(1, Number(m[2].replaceAll(",", "")));
  return 20;
}

function fmtTableChip(n, table) {
  const num = Number(n || 0);
  if (state.displayInBB && table) {
    const bb = getTableBigBlind(table);
    const val = num / bb;
    const rounded = Math.abs(val) >= 100 ? Math.round(val).toString() : val.toFixed(1).replace(/\.0$/, "");
    return `${rounded} BB`;
  }
  if (table && table.game_type === "tournament") {
    const abs = Math.abs(num).toLocaleString();
    return num < 0 ? `-${abs}` : abs;
  }
  return fmtMoney(num);
}

function esc(s) {
  return String(s ?? "")
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;")
    .replaceAll("'", "&#39;");
}

function fmtSigned(n) {
  if (n > 0) return `+$${n.toLocaleString()}`;
  if (n < 0) return `-$${Math.abs(n).toLocaleString()}`;
  return "$0";
}

function displayNameOf(username) {
  if (!username) return "";
  return state.room?.display_names?.[username] || username;
}

function showToast(message, isSuccess = false) {
  els.toast.textContent = message;
  els.toast.classList.toggle("toast-ok", isSuccess);
  els.toast.classList.remove("hidden");
  clearTimeout(state.toastTimer);
  state.toastTimer = setTimeout(() => {
    els.toast.classList.add("hidden");
  }, 3200);
}

let activeDialogResolver = null;

function openAppDialog({
  title = "Confirm",
  message = "",
  confirmText = "Confirm",
  danger = false,
  prompt = false,
  defaultValue = "",
  placeholder = "",
  inputType = "text",
  maxLength = 64,
}) {
  if (!els.appDialogModal) {
    return Promise.resolve(prompt ? window.prompt(message, defaultValue) : window.confirm(message));
  }
  if (activeDialogResolver) {
    activeDialogResolver(prompt ? null : false);
    activeDialogResolver = null;
  }
  const opener = document.activeElement;
  els.appDialogTitle.textContent = title;
  els.appDialogMessage.textContent = message;
  els.appDialogOk.textContent = confirmText;
  els.appDialogOk.className = `btn ${danger ? "btn-danger" : "btn-primary"}`;
  els.appDialogInputWrap.classList.toggle("hidden", !prompt);
  if (prompt) {
    els.appDialogInput.type = inputType;
    els.appDialogInput.maxLength = maxLength;
    els.appDialogInput.placeholder = placeholder;
    els.appDialogInput.value = defaultValue;
  }
  els.appDialogModal.classList.remove("hidden");

  return new Promise((resolve) => {
    const finish = (val) => {
      if (activeDialogResolver !== finish) return;
      activeDialogResolver = null;
      els.appDialogModal.classList.add("hidden");
      if (opener && typeof opener.focus === "function") {
        try { opener.focus(); } catch (_) {}
      }
      resolve(val);
    };
    activeDialogResolver = finish;

    els.appDialogForm.onsubmit = (e) => {
      e.preventDefault();
      finish(prompt ? els.appDialogInput.value : true);
    };
    els.appDialogCancel.onclick = () => finish(prompt ? null : false);
    els.appDialogClose.onclick = () => finish(prompt ? null : false);
    els.appDialogModal.onclick = (e) => {
      if (e.target === els.appDialogModal) finish(prompt ? null : false);
    };

    requestAnimationFrame(() => {
      if (prompt) {
        els.appDialogInput.focus();
        els.appDialogInput.select();
      } else {
        els.appDialogOk.focus();
      }
    });
  });
}

function appConfirm(message, { title = "Confirm Action", confirmText = "Confirm", danger = true } = {}) {
  return openAppDialog({ title, message, confirmText, danger, prompt: false });
}

function appPrompt(message, defaultValue = "", { title = "Enter Value", confirmText = "Save", placeholder = "", inputType = "text", maxLength = 64 } = {}) {
  return openAppDialog({
    title,
    message,
    confirmText,
    danger: false,
    prompt: true,
    defaultValue,
    placeholder,
    inputType,
    maxLength,
  });
}

function sendMsg(payload) {
  if (!state.ws || state.ws.readyState !== WebSocket.OPEN) {
    showToast("Not connected to server");
    return;
  }
  state.ws.send(JSON.stringify(payload));
}

function apiFetch(url, options = {}) {
  const headers = new Headers(options.headers || {});
  if (state.token) {
    headers.set("Authorization", `Bearer ${state.token}`);
  }
  return fetch(url, { ...options, headers });
}

function withTokenUrl(path) {
  if (!state.token) return path;
  const sep = path.includes("?") ? "&" : "?";
  return `${path}${sep}token=${encodeURIComponent(state.token)}`;
}

function showLoginScreen(errorMessage = "") {
  clearTimeout(state.reconnectTimer);
  if (state.ws) {
    try {
      state.ws.close();
    } catch (_) {}
    state.ws = null;
  }
  resetTableCaches();
  state.preActions.clear();
  state.seenDeals.clear();
  state.urgentTableIds.clear();
  state.openedTableIds = [];
  state.closedTableIds.clear();
  state.lastGameTableId = null;
  try {
    sessionStorage.removeItem(OPENED_TABLES_KEY);
  } catch {}
  if (els.createModal) els.createModal.classList.add("hidden");
  if (els.styleModal) els.styleModal.classList.add("hidden");
  state.token = null;
  sessionStorage.removeItem(TOKEN_STORAGE_KEY);
  state.user = null;
  state.viewer = null;
  state.room = null;
  state.tableStates = {};
  els.appShell.classList.add("hidden");
  els.loginScreen.classList.remove("hidden");
  applyUiShape(false);
  if (errorMessage) {
    els.loginError.textContent = errorMessage;
    els.loginError.classList.remove("hidden");
  } else {
    els.loginError.classList.add("hidden");
  }
  requestAnimationFrame(() => els.loginUsername.focus());
}

function enterAuthenticatedApp(user, token = null) {
  if (token) {
    state.token = token;
    sessionStorage.setItem(TOKEN_STORAGE_KEY, token);
  }
  state.user = user;
  state.viewer = user.username;
  els.currentUserBadge.textContent = user.is_admin
    ? `${user.username} (Admin)`
    : user.username;
  els.btnNavAdmin.classList.toggle("hidden", !user.is_admin);
  els.loginScreen.classList.add("hidden");
  els.appShell.classList.remove("hidden");
  connect();
}

function connect() {
  if (!state.user) return;
  clearTimeout(state.reconnectTimer);
  const proto = location.protocol === "https:" ? "wss:" : "ws:";
  const wsUrl = state.token
    ? `${proto}//${location.host}/ws?token=${encodeURIComponent(state.token)}`
    : `${proto}//${location.host}/ws`;
  const ws = new WebSocket(wsUrl);
  state.ws = ws;

  ws.addEventListener("open", () => {
    els.wsStatus.classList.remove("disconnected");
    els.wsStatus.classList.add("connected");
    els.wsStatus.title = "Connected";
  });

  ws.addEventListener("close", (ev) => {
    els.wsStatus.classList.remove("connected");
    els.wsStatus.classList.add("disconnected");
    if (ev.code === 4401) {
      showLoginScreen("Session expired. Please sign in again.");
      return;
    }
    if (state.user) {
      els.wsStatus.title = "Reconnecting...";
      state.reconnectTimer = setTimeout(connect, 1500);
    }
  });

  ws.addEventListener("message", (ev) => {
    const msg = JSON.parse(ev.data);
    if (msg.type === "ROOM_SYNC") {
      const recvWall = Date.now();
      state.room = msg.room;
      state.viewer = msg.room.viewer;
      state.tableStates = msg.table_states || {};
      for (const ts of Object.values(state.tableStates)) {
        if (ts && typeof ts === "object") ts._receivedAt = recvWall;
      }
      if (msg.asset_version) state.assetVersion = String(msg.asset_version);
      if (typeof msg.auto_reload_assets === "boolean") {
        state.autoReloadAssets = msg.auto_reload_assets;
      }
      applyUiShape(Boolean(state.room?.settings?.squared_ui));
      applyWinnerHighlightStyle(state.room?.settings?.winner_highlight_style || "yellow");
      const sndOn = state.room?.settings?.sound_enabled !== false;
      setSoundEnabled(sndOn);
      if (els.tableSoundToggle) els.tableSoundToggle.checked = sndOn;
      syncOpenedTables();
      if (state.selectedTab === "game") {
        if (state.lastGameTableId && state.openedTableIds.includes(state.lastGameTableId)) {
          state.selectedTab = state.lastGameTableId;
        } else if (state.openedTableIds.length > 0) {
          state.selectedTab = state.openedTableIds[0];
        }
      } else if (
        !isNonGameNavTab(state.selectedTab) &&
        !state.tableStates[state.selectedTab]
      ) {
        state.selectedTab = state.openedTableIds[0] || "game";
      }
      renderAll();
    } else if (msg.type === "ROOM_EVENT") {
      state.room = msg.room;
      if (msg.state && typeof msg.state === "object") {
        msg.state._receivedAt = Date.now();
      }
      state.tableStates[msg.table_id] = msg.state;
      // Execute any armed pre-action immediately (works for background tables too)
      maybeExecutePreAction(msg.state);
      syncOpenedTables();
      renderTopTabs();
      if (state.selectedTab === msg.table_id) {
        playSoundForEvent(msg.event);
        renderActiveTable();
      } else if (state.selectedTab === "tables") {
        renderTablesLobby();
      } else if (state.selectedTab === "bankroll") {
        renderBankrollScreen();
      } else if (state.selectedTab === "admin") {
        renderAdminScreen();
      }
    } else if (msg.type === "ENGINE_RESTARTING") {
      showToast("Engine restarting — reconnecting automatically…", true);
    } else if (msg.type === "ASSETS_RELOADED") {
      applyHotAssetReload(msg.asset_version, msg.mode || "soft");
    } else if (msg.type === "TABLE_CREATED") {
      closeCreateTableModal();
      showToast("Table created — open it from Active Tables", true);
      if (state.selectedTab === "tables") {
        renderTablesLobby();
      } else {
        selectTab("tables");
      }
    } else if (msg.type === "TABLE_CLOSING") {
      const tName = msg.table_name || "Table";
      showToast(`⚠ "${tName}" is closing after this hand — all chips will be refunded.`, false);
      renderAll();
    } else if (msg.type === "TABLE_CLOSED" || msg.type === "TABLE_DELETED") {
      const tName = msg.table_name || "Table";
      state.openedTableIds = state.openedTableIds.filter((id) => id !== msg.table_id);
      state.closedTableIds.delete(msg.table_id);
      saveOpenedTables(state.openedTableIds);
      if (state.lastGameTableId === msg.table_id) state.lastGameTableId = null;
      if (msg.type === "TABLE_CLOSED") {
        showToast(`Table "${tName}" has closed — all chips have been returned to your wallet.`, true);
      }
      if (state.selectedTab === msg.table_id) {
        state.selectedTab = state.openedTableIds[0] || "game";
        resetTableCaches();
        renderAll();
      }
    } else if (msg.type === "TOURNAMENT_ARCHIVED") {
      state.openedTableIds = state.openedTableIds.filter((id) => id !== msg.table_id);
      state.closedTableIds.delete(msg.table_id);
      saveOpenedTables(state.openedTableIds);
      if (state.lastGameTableId === msg.table_id) state.lastGameTableId = null;
      const winnerName = msg.winner ? displayNameOf(msg.winner) : "Winner";
      const tName = msg.table_name || "Tournament";
      showToast(`${tName} complete — ${winnerName} wins! Table archived.`, true);
      if (state.selectedTab === msg.table_id) {
        state.selectedTab = state.openedTableIds[0] || "tables";
        resetTableCaches();
      }
      renderAll();
    } else if (msg.type === "ALL_TABLES_CLOSED" || msg.type === "ALL_TABLES_DELETED") {
      const closedIds = new Set(msg.closed_ids || msg.deleted_ids || []);
      const pendingIds = msg.pending_ids || [];
      if (closedIds.size > 0) {
        state.openedTableIds = state.openedTableIds.filter((id) => !closedIds.has(id));
        closedIds.forEach((id) => state.closedTableIds.delete(id));
        saveOpenedTables(state.openedTableIds);
        if (closedIds.has(state.lastGameTableId)) state.lastGameTableId = null;
        if (closedIds.has(state.selectedTab)) {
          state.selectedTab = state.openedTableIds[0] || "game";
          resetTableCaches();
        }
      }
      if (pendingIds.length > 0) {
        showToast(
          `⚠ ${pendingIds.length} table(s) will close after their current hand — all chips will be refunded.`,
          false
        );
      }
      renderAll();
    } else if (msg.type === "TABLE_CHAT" && msg.table_id && msg.message) {
      const tState = state.tableStates[msg.table_id];
      if (tState) {
        if (!Array.isArray(tState.chat_messages)) tState.chat_messages = [];
        tState.chat_messages.push(msg.message);
        if (tState.chat_messages.length > 100) {
          tState.chat_messages = tState.chat_messages.slice(-100);
        }
      }
      if (state.selectedTab === msg.table_id && tState) {
        renderTableChat(tState, { forceScroll: true });
        showSeatChatBubble(msg.message.user, msg.message.text);
      }
    } else if (msg.type === "TABLE_CHAT_CLEARED" && msg.table_id) {
      const tState = state.tableStates[msg.table_id];
      if (tState) tState.chat_messages = [];
      if (state.selectedTab === msg.table_id && tState) {
        renderTableChat(tState);
      }
    } else if (msg.type === "TABLE_RAKE_UPDATED") {
      const capTxt = msg.rake_cap > 0 ? ` (cap ${fmtMoney(msg.rake_cap)})` : " (no cap)";
      showToast(
        msg.rake_pct > 0
          ? `Table rake updated to ${msg.rake_pct}%${capTxt} — applies next hand`
          : "Table rake disabled (0%) — applies next hand",
        true
      );
      if (state.rakeModalTableId === msg.table_id && els.rakeModal && !els.rakeModal.classList.contains("hidden")) {
        loadRakeModalStats(msg.table_id);
      }
    } else if (msg.type === "BOTS_KICKED") {
      if (msg.removed_now > 0) {
        showToast(`Removed ${msg.removed_now} bot(s) — table is now human-only`, true);
      } else if (msg.pending > 0) {
        showToast("Table set to human-only — bots will be removed on the next hand", true);
      } else {
        showToast("Table is now human-only", true);
      }
    } else if (msg.type === "BOT_GPU_UPDATED") {
      if (msg.gpu_pending === true) {
        showToast(`RTX GPU optimization queued for ${msg.bot_name} on the next hand`, true);
      } else if (msg.gpu_pending === false) {
        showToast(`${msg.bot_name} will return to CPU on the next hand`, true);
      } else {
        showToast(`${msg.bot_name} GPU toggle cancelled (staying on ${msg.gpu_enabled ? "GPU" : "CPU"})`, true);
      }
    } else if (msg.type === "BOT_REPLACE_UPDATED") {
      if (msg.pending) {
        showToast(
          `${msg.old_bot} will cash out & be replaced by ${msg.new_bot} on the next hand`,
          true
        );
      } else {
        showToast(`${msg.old_bot} cashed out and was replaced by ${msg.new_bot}`, true);
      }
    } else if (msg.type === "TABLE_GPU_UPDATED") {
      if (msg.full_gpu) {
        showToast(`Full GPU table enabled — bots will switch to RTX GPU on the next hand`, true);
      } else {
        showToast(`Full GPU table disabled — bots will return to CPU on the next hand`, true);
      }
    } else if (msg.type === "ERROR") {
      showToast(msg.message || "Action failed");
      if (state.selectedTab === "tables") {
        renderTablesLobby();
      }
    }
  });
}

function isNonGameNavTab(tabId) {
  return (
    tabId === "tables" ||
    tabId === "bankroll" ||
    tabId === "options" ||
    tabId === "admin"
  );
}

function isGameViewTab(tabId) {
  return !isNonGameNavTab(tabId);
}

function syncOpenedTables() {
  const tables = state.room?.tables || [];
  const validIds = new Set(tables.map((t) => t.id));
  let changed = false;

  const next = state.openedTableIds.filter((id) => validIds.has(id));
  if (next.length !== state.openedTableIds.length) {
    changed = true;
  }

  for (const t of tables) {
    if (
      (t.human_seated || Boolean(t.pending_sit_in)) &&
      !next.includes(t.id) &&
      !state.closedTableIds.has(t.id)
    ) {
      next.push(t.id);
      changed = true;
    }
  }

  if (
    state.selectedTab &&
    state.selectedTab !== "game" &&
    !isNonGameNavTab(state.selectedTab) &&
    validIds.has(state.selectedTab) &&
    !next.includes(state.selectedTab)
  ) {
    state.closedTableIds.delete(state.selectedTab);
    next.push(state.selectedTab);
    changed = true;
  }

  if (changed) {
    state.openedTableIds = next;
    saveOpenedTables(next);
  }
}

function openTableInGame(tableId) {
  if (!tableId) return;
  state.closedTableIds.delete(tableId);
  if (!state.openedTableIds.includes(tableId)) {
    state.openedTableIds.push(tableId);
    saveOpenedTables(state.openedTableIds);
  }
  state.lastGameTableId = tableId;
  selectTab(tableId);
}

function closeOpenedTable(tableId) {
  state.closedTableIds.add(tableId);
  state.openedTableIds = state.openedTableIds.filter((id) => id !== tableId);
  saveOpenedTables(state.openedTableIds);
  if (state.lastGameTableId === tableId) {
    state.lastGameTableId = state.openedTableIds[0] || null;
  }
  if (state.selectedTab === tableId) {
    const nextTab = state.openedTableIds[0] || "game";
    state.selectedTab = nextTab;
    const newPath = nextTab === "game" ? "/" : `/${encodeURIComponent(nextTab)}`;
    if (location.pathname !== newPath) {
      history.replaceState(null, "", newPath);
    }
    resetTableCaches();
  }
  renderAll();
}

function selectGameView() {
  const target =
    (state.lastGameTableId && state.openedTableIds.includes(state.lastGameTableId)
      ? state.lastGameTableId
      : state.openedTableIds[0]) || "game";
  selectTab(target);
}

function selectTab(tabId) {
  if (tabId === "game") {
    const resolved =
      (state.lastGameTableId && state.openedTableIds.includes(state.lastGameTableId)
        ? state.lastGameTableId
        : state.openedTableIds[0]) || "game";
    tabId = resolved;
  }
  if (state.selectedTab === tabId) return;
  state.selectedTab = tabId;
  if (tabId && tabId !== "game" && !isNonGameNavTab(tabId)) {
    state.lastGameTableId = tabId;
    if (!state.openedTableIds.includes(tabId)) {
      state.openedTableIds.push(tabId);
      saveOpenedTables(state.openedTableIds);
    }
  }
  const newPath = !tabId || tabId === "game" ? "/" : `/${encodeURIComponent(tabId)}`;
  if (location.pathname !== newPath) {
    history.replaceState(null, "", newPath);
  }
  if (
    tabId !== "game" &&
    !isNonGameNavTab(tabId) &&
    state.renderedTableId !== tabId
  ) {
    resetTableCaches();
  }
  renderAll();
}

function resetTableCaches() {
  for (const node of state.seatNodes.values()) {
    node.root.remove();
  }
  state.seatNodes.clear();
  for (const bnode of state.betNodes.values()) {
    bnode.root.remove();
  }
  state.betNodes.clear();
  if (els.betsLayer) {
    els.betsLayer.querySelectorAll(".flying-bet-chips, .flying-award-chips, .flying-loss-badge, .flying-fold-badge, .flying-call-badge").forEach((n) => n.remove());
  }
  state.lastHandId = null;
  state.lastStreet = null;
  state.awardedHandId = null;
  els.tableDealerBtn.classList.add("hidden");
  state.lastBoardKeys = ["", "", "", "", ""];
  state.lastPotsKey = "";
  state.lastActionKey = "";
  state.lastSeatPanelKey = "";
  state.lastHistoryKey = "";
  state.expandedPrevHands.clear();
  state.activeTimer = null;
  if (state.timerRafId !== null) {
    cancelAnimationFrame(state.timerRafId);
    state.timerRafId = null;
  }
  if (state._sitOutTimerId) {
    clearInterval(state._sitOutTimerId);
    state._sitOutTimerId = null;
  }
  if (state._seatSitOutTickId) {
    clearInterval(state._seatSitOutTickId);
    state._seatSitOutTickId = null;
  }
  if (state._tournTimerId) {
    clearInterval(state._tournTimerId);
    state._tournTimerId = null;
  }
  for (let i = 0; i < 5; i++) {
    boardSlotWrappers[i].innerHTML = `<div class="board-slot"></div>`;
  }
}

/* ==================== TOP TABS (Joined tables only; scrollable) ==================== */

const tabNodes = new Map(); // table_id -> { btn, dotEl, joiningEl, nameEl, subEl, actEl, popoutEl, closeEl, tableName }

function createTableTabNode(t) {
  const btn = document.createElement("button");
  btn.className = "tab-btn";
  btn.dataset.tab = t.id;

  const dotEl = document.createElement("span");
  dotEl.className = "tab-seated-dot hidden";
  dotEl.title = "Seated";

  const joiningEl = document.createElement("span");
  joiningEl.className = "tab-blinds hidden";
  joiningEl.textContent = "(Joining)";

  const typeEl = document.createElement("span");
  typeEl.className = "tab-type-pill";

  const nameEl = document.createElement("span");
  nameEl.textContent = t.name;

  const subEl = document.createElement("span");
  subEl.className = "tab-blinds";

  const actEl = document.createElement("span");
  actEl.className = "tab-act-pill hidden";
  actEl.textContent = "ACT";

  const closeEl = document.createElement("span");
  closeEl.className = "tab-close";
  closeEl.textContent = "×";
  closeEl.title = `Close ${t.name} tab`;

  const node = {
    btn,
    dotEl,
    joiningEl,
    typeEl,
    nameEl,
    subEl,
    actEl,
    closeEl,
    tableName: t.name,
  };

  btn.addEventListener("click", () => selectTab(t.id));
  closeEl.addEventListener("click", (e) => {
    e.stopPropagation();
    closeOpenedTable(t.id);
  });

  btn.append(dotEl, typeEl, joiningEl, nameEl, subEl, actEl, closeEl);
  els.tableTabs.appendChild(btn);
  return node;
}

function renderTopTabs() {
  if (!state.room) return;

  const bankroll = state.room.bankroll;
  const tables = state.room.tables || [];
  const tableById = new Map(tables.map((t) => [t.id, t]));
  const openedTables = state.openedTableIds
    .map((id) => tableById.get(id))
    .filter(Boolean);

  els.walletBalance.textContent = fmtMoney(bankroll.balance);
  els.activeTablesCount.textContent = String(tables.length);
  if (els.openedTablesCount) {
    els.openedTablesCount.textContent = String(openedTables.length);
  }
  if (els.btnNavGame) {
    els.btnNavGame.classList.toggle("active", isGameViewTab(state.selectedTab));
  }
  els.btnNavTables.classList.toggle("active", state.selectedTab === "tables");
  els.btnNavBankroll.classList.toggle("active", state.selectedTab === "bankroll");
  els.btnNavOptions.classList.toggle("active", state.selectedTab === "options");
  els.btnNavAdmin.classList.toggle("active", state.selectedTab === "admin");
  if (state.user) {
    const label = state.room.display_name || state.user.username;
    els.currentUserBadge.textContent = state.user.is_admin
      ? `${label} (Admin)`
      : label;
  }

  // Show all currently opened tables as tabs (always visible)
  const openedIds = new Set(openedTables.map((t) => t.id));

  for (const [tid, node] of tabNodes.entries()) {
    if (!openedIds.has(tid)) {
      node.btn.remove();
      tabNodes.delete(tid);
    }
  }

  const nextUrgent = new Set();
  let totalHumanTurns = 0;

  for (const t of openedTables) {
    let node = tabNodes.get(t.id);
    if (!node) {
      node = createTableTabNode(t);
      tabNodes.set(t.id, node);
    }

    const isActive = state.selectedTab === t.id;
    const urgent = Boolean(t.is_human_turn && !isActive);
    if (t.is_human_turn) totalHumanTurns += 1;
    if (urgent) {
      nextUrgent.add(t.id);
      if (!state.urgentTableIds.has(t.id)) {
        playYourTurn();
      }
    }

    const isTourn = t.game_type === "tournament";
    node.tableName = t.name;
    node.btn.classList.toggle("active", isActive);
    node.btn.classList.toggle("urgent", urgent);
    node.dotEl.classList.toggle("hidden", !t.human_seated);
    node.typeEl.textContent = isTourn ? "TOURN" : "CASH";
    node.typeEl.className = `tab-type-pill ${isTourn ? "is-tournament" : "is-cash"}`;
    node.joiningEl.classList.toggle("hidden", t.human_seated || !t.pending_sit_in);
    node.nameEl.textContent = t.name;
    node.subEl.textContent =
      t.human_seated && t.human_stack !== null
        ? isTourn
          ? Number(t.human_stack).toLocaleString()
          : fmtMoney(t.human_stack)
        : t.blinds;
    node.actEl.classList.toggle("hidden", !t.is_human_turn);
    node.closeEl.classList.remove("hidden");
    node.closeEl.title = `Close ${t.name} tab`;
  }
  state.urgentTableIds = nextUrgent;

  if (totalHumanTurns > 1) {
    document.title = `(${totalHumanTurns} Turns) Texas Hold'em`;
  } else if (totalHumanTurns === 1) {
    document.title = "(Your Turn) Texas Hold'em";
  } else {
    document.title = "Texas Hold'em — Multi-Table Poker Room";
  }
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
  const seatByName = new Map();
  for (const s of table.seats || []) {
    seatByName.set(s.name, s);
  }

  const base = [];
  const seen = new Set();
  // Preserve exact physical seat order during a hand (prevents seats shifting when a player busts at showdown)
  if (hand && Array.isArray(hand.seat_order) && hand.seat_order.length) {
    for (const name of hand.seat_order) {
      const p = handByName.get(name) || seatByName.get(name);
      if (p && !seen.has(name)) {
        base.push(p);
        seen.add(name);
      }
    }
  }
  for (const s of table.seats || []) {
    if (!seen.has(s.name)) {
      base.push(handByName.get(s.name) || s);
      seen.add(s.name);
    }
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

// Seat coordinates [left%, top%] around the 1100x620 oval (index 0 = hero bottom-center)
const SEAT_LAYOUTS = {
  1: [[50, 93]],
  2: [[50, 93], [50, 0]],
  3: [[50, 93], [13, 17], [87, 17]],
  4: [[50, 93], [9, 46], [50, 0], [91, 46]],
  5: [[50, 93], [12, 74], [13, 17], [87, 17], [88, 74]],
  6: [[50, 93], [12, 74], [13, 17], [50, 0], [87, 17], [88, 74]],
  7: [[50, 93], [19, 88], [9, 41], [27, 6], [73, 6], [91, 41], [81, 88]],
  8: [[50, 93], [20, 90], [8, 46], [19, 11], [50, 0], [81, 11], [92, 46], [80, 90]],
  9: [[50, 94], [23.5, 93], [6, 53], [13, 16], [35, 4], [65, 4], [87, 16], [94, 53], [76.5, 93]],
};

function createBetNode(name) {
  const root = document.createElement("div");
  root.className = "table-bet-pill hidden";
  root.dataset.player = name;
  const chipsEl = document.createElement("span");
  chipsEl.className = "table-bet-chips";
  const metaEl = document.createElement("div");
  metaEl.className = "table-bet-meta";
  const amtEl = document.createElement("span");
  amtEl.className = "table-bet-amt";
  const actEl = document.createElement("span");
  actEl.className = "table-bet-action hidden";
  metaEl.append(amtEl, actEl);
  root.append(chipsEl, metaEl);
  els.betsLayer.appendChild(root);
  return {
    root,
    chipsEl,
    amtEl,
    actEl,
    chipsKey: "",
    lastBet: 0,
    lastLeftPct: 50,
    lastTopPct: 50,
    lastCheckKey: "",
    lastFoldKey: "",
    lastCallKey: "",
  };
}

function spawnCallFeltAnimation(betLeftPct, betTopPct) {
  if (!els.betsLayer) return;
  const el = document.createElement("div");
  el.className = "flying-call-badge";
  el.textContent = "CALL";
  el.style.left = `${betLeftPct}%`;
  el.style.top = `${betTopPct}%`;
  els.betsLayer.appendChild(el);

  const anim = el.animate(
    [
      { transform: "translate(-50%, calc(-50% - 4px)) scale(0.84)", opacity: 0 },
      { transform: "translate(-50%, calc(-50% - 12px)) scale(1.08)", opacity: 1, offset: 0.2 },
      { transform: "translate(-50%, calc(-50% - 15px)) scale(1)", opacity: 0.96, offset: 0.6 },
      { transform: "translate(-50%, calc(-50% - 24px)) scale(0.96)", opacity: 0 },
    ],
    { duration: 1650, easing: "cubic-bezier(0.22, 1, 0.36, 1)", fill: "forwards" }
  );
  anim.onfinish = () => el.remove();
}

function spawnFoldFeltAnimation(betLeftPct, betTopPct, stackLeftPct, stackTopPct) {
  if (!els.betsLayer) return;
  const layerW = els.betsLayer.clientWidth || 1100;
  const layerH = els.betsLayer.clientHeight || 620;
  const fromDx = ((stackLeftPct - betLeftPct) / 100) * layerW * 0.45;
  const fromDy = ((stackTopPct - betTopPct) / 100) * layerH * 0.45;

  const el = document.createElement("div");
  el.className = "flying-fold-badge";
  el.textContent = "FOLD";
  el.style.left = `${betLeftPct}%`;
  el.style.top = `${betTopPct}%`;
  els.betsLayer.appendChild(el);

  const anim = el.animate(
    [
      { transform: `translate(calc(-50% + ${fromDx}px), calc(-50% + ${fromDy}px)) scale(0.84)`, opacity: 0 },
      { transform: "translate(-50%, -50%) scale(1.04)", opacity: 0.96, offset: 0.18 },
      { transform: "translate(-50%, -50%) scale(1)", opacity: 0.92, offset: 0.58 },
      { transform: "translate(-50%, calc(-50% - 8px)) scale(0.95)", opacity: 0 },
    ],
    { duration: 1750, easing: "cubic-bezier(0.22, 1, 0.36, 1)", fill: "forwards" }
  );
  anim.onfinish = () => el.remove();
}

function computeStreetBetActions(hand) {
  const map = new Map();
  if (!hand || !Array.isArray(hand.history)) return map;

  let curStreet = "PreFlop";
  let aggCount = 0;
  let hasPost = false;

  for (const row of hand.history) {
    if (!Array.isArray(row) || row.length < 2) continue;
    if (row[0] === "Hand Id:") continue;
    if (row[0] === "New Street:") {
      curStreet = row[1] || curStreet;
      aggCount = 0;
      hasPost = false;
      map.clear();
      continue;
    }
    if (row.length < 3) continue;
    const pname = row[1];
    const act = row[2];
    const pos = String(row[row.length - 1] || "").trim();

    if (act === "Post") {
      hasPost = true;
      const lbl = pos === "Small Blind" ? "SB" : pos === "Big Blind" ? "BB" : "BLIND";
      map.set(pname, { label: lbl, cls: "bet-act-blind", kind: "bet" });
      if (curStreet === "PreFlop" && aggCount < 1) aggCount = 1;
    } else if (act === "Check") {
      map.set(pname, { label: "CHECK", cls: "bet-act-check", kind: "check" });
    } else if (act === "Fold") {
      map.set(pname, { label: "FOLD", cls: "bet-act-fold", kind: "fold" });
    } else if (act === "Call") {
      map.set(pname, { label: "CALL", cls: "bet-act-call", kind: "bet" });
    } else if (act === "Bet" || act === "Raise" || act === "MinRaise" || act === "AllIn") {
      if (curStreet === "PreFlop" && hasPost && aggCount < 1) aggCount = 1;
      aggCount += 1;
      let label;
      let cls = "bet-act-raise";
      if (act === "AllIn") {
        label = aggCount >= 3 ? `${aggCount}-BET ALL-IN` : "ALL-IN";
        cls = "bet-act-allin";
      } else if (curStreet === "PreFlop") {
        label = aggCount <= 2 ? "RAISE" : `${aggCount}-BET`;
        if (aggCount >= 3) cls = "bet-act-reraise";
      } else {
        if (aggCount === 1) {
          label = "BET";
        } else if (aggCount === 2) {
          label = "RAISE";
        } else {
          label = `${aggCount}-BET`;
          cls = "bet-act-reraise";
        }
      }
      map.set(pname, { label, cls, kind: "bet" });
    }
  }
  return map;
}

function animateBetMergeToPot(leftPct, topPct, amount) {
  if (!els.betsLayer || !amount || amount <= 0) return;
  const layerRect = els.betsLayer.getBoundingClientRect();
  if (!layerRect.width || !layerRect.height) return;

  let targetLeftPct = 50;
  let targetTopPct = 33;
  const potRect = els.potsBar?.getBoundingClientRect();
  if (potRect && potRect.width > 0 && potRect.height > 0) {
    targetLeftPct = ((potRect.left + potRect.width * 0.5 - layerRect.left) / layerRect.width) * 100;
    targetTopPct = ((potRect.top + potRect.height * 0.5 - layerRect.top) / layerRect.height) * 100;
  }

  const flyer = document.createElement("div");
  flyer.className = "flying-bet-chips";
  flyer.style.left = `${leftPct}%`;
  flyer.style.top = `${topPct}%`;
  flyer.innerHTML = `<span class="table-bet-chips">${renderChipStackSVG(amount, { variant: "bet" })}</span>`;
  els.betsLayer.appendChild(flyer);

  const localW = els.betsLayer.clientWidth || layerRect.width;
  const localH = els.betsLayer.clientHeight || layerRect.height;
  const dxPx = ((targetLeftPct - leftPct) / 100) * localW;
  const dyPx = ((targetTopPct - topPct) / 100) * localH;

  const anim = flyer.animate(
    [
      { transform: "translate(-50%, -50%) scale(1)", opacity: 1 },
      { transform: `translate(calc(-50% + ${dxPx * 0.85}px), calc(-50% + ${dyPx * 0.85}px)) scale(0.9)`, opacity: 0.95, offset: 0.78 },
      { transform: `translate(calc(-50% + ${dxPx}px), calc(-50% + ${dyPx}px)) scale(0.6)`, opacity: 0 },
    ],
    {
      duration: 2520,
      easing: "cubic-bezier(0.22, 1, 0.36, 1)",
      fill: "forwards",
    }
  );
  anim.onfinish = () => flyer.remove();
  anim.oncancel = () => flyer.remove();

  // Subtle golden pulse on the pot as the chips arrive
  if (els.potsBar) {
    clearTimeout(state._potPulseTimer);
    state._potPulseTimer = setTimeout(() => {
      els.potsBar.classList.remove("pot-absorb");
      void els.potsBar.offsetWidth;
      els.potsBar.classList.add("pot-absorb");
    }, 1740);
  }
}

function animatePotAwardToStack(
  targetLeftPct,
  targetTopPct,
  amount,
  stackNodeEl,
  delayMs = 0,
  table = null
) {
  if (!els.betsLayer || !amount || amount <= 0) return;
  const layerRect = els.betsLayer.getBoundingClientRect();
  if (!layerRect.width || !layerRect.height) return;

  let startLeftPct = 50;
  let startTopPct = 33;
  const potRect = els.potsBar?.getBoundingClientRect();
  if (potRect && potRect.width > 0 && potRect.height > 0) {
    startLeftPct = ((potRect.left + potRect.width * 0.5 - layerRect.left) / layerRect.width) * 100;
    startTopPct = ((potRect.top + potRect.height * 0.5 - layerRect.top) / layerRect.height) * 100;
  }

  const amtText = `+${fmtTableChip(amount, table)}`;
  const flyer = document.createElement("div");
  flyer.className = "flying-award-chips";
  flyer.style.left = `${startLeftPct}%`;
  flyer.style.top = `${startTopPct}%`;
  flyer.style.opacity = "0";
  flyer.innerHTML = `<span class="table-bet-chips">${renderChipStackSVG(amount, { variant: "pot" })}</span><span class="flying-award-amt">${amtText}</span>`;
  els.betsLayer.appendChild(flyer);

  // Target slightly above the bottom-anchored stack base
  const localW = els.betsLayer.clientWidth || layerRect.width;
  const localH = els.betsLayer.clientHeight || layerRect.height;
  const destTopPct = targetTopPct - (16 / localH) * 100;
  const dxPx = ((targetLeftPct - startLeftPct) / 100) * localW;
  const dyPx = ((destTopPct - startTopPct) / 100) * localH;

  const anim = flyer.animate(
    [
      { transform: "translate(-50%, -50%) scale(0.84)", opacity: 0 },
      { transform: `translate(calc(-50% + ${dxPx * 0.12}px), calc(-50% + ${dyPx * 0.12}px)) scale(1.06)`, opacity: 1, offset: 0.12 },
      { transform: `translate(calc(-50% + ${dxPx}px), calc(-50% + ${dyPx}px)) scale(1)`, opacity: 1 },
    ],
    {
      duration: 2800,
      delay: delayMs,
      easing: "cubic-bezier(0.22, 0.82, 0.3, 1)",
      fill: "forwards",
    }
  );
  anim.oncancel = () => flyer.remove();

  if (stackNodeEl) {
    setTimeout(() => {
      stackNodeEl.classList.remove("stack-receive");
      void stackNodeEl.offsetWidth;
      stackNodeEl.classList.add("stack-receive");
    }, delayMs + 2450);
  }
}

function animatePlayerLoss(
  stackLeftPct,
  stackTopPct,
  lossAmount,
  seatEl,
  delayMs = 0,
  table = null
) {
  if (!els.betsLayer || !lossAmount || lossAmount <= 0) return;
  const layerRect = els.betsLayer.getBoundingClientRect();
  if (!layerRect.width || !layerRect.height) return;

  const localH = els.betsLayer.clientHeight || layerRect.height;
  const badge = document.createElement("div");
  badge.className = "flying-loss-badge";
  badge.style.left = `${stackLeftPct}%`;
  badge.style.top = `${stackTopPct - (18 / localH) * 100}%`;
  badge.style.opacity = "0";
  badge.textContent = `-${fmtTableChip(lossAmount, table)}`;
  els.betsLayer.appendChild(badge);

  const anim = badge.animate(
    [
      { transform: "translate(-50%, -50%) translateY(0px) scale(0.88)", opacity: 0 },
      { transform: "translate(-50%, -50%) translateY(-10px) scale(1.04)", opacity: 1, offset: 0.16 },
      { transform: "translate(-50%, -50%) translateY(-20px) scale(1)", opacity: 1 },
    ],
    {
      duration: 2800,
      delay: delayMs,
      easing: "cubic-bezier(0.22, 0.82, 0.3, 1)",
      fill: "forwards",
    }
  );
  anim.oncancel = () => badge.remove();

  if (seatEl) {
    setTimeout(() => {
      seatEl.classList.remove("seat-loss-flash");
      void seatEl.offsetWidth;
      seatEl.classList.add("seat-loss-flash");
      setTimeout(() => seatEl.classList.remove("seat-loss-flash"), 2700);
    }, delayMs);
  }
}

function createSeatNode(name) {
  const root = document.createElement("div");
  root.className = "seat";
  root.dataset.player = name;
  root.addEventListener("contextmenu", (e) => {
    openPlayerContextMenu(e, name);
  });

  const turnMarkerEl = document.createElement("div");
  turnMarkerEl.className = "seat-turn-marker";
  turnMarkerEl.setAttribute("aria-hidden", "true");
  turnMarkerEl.innerHTML = `
    <svg viewBox="0 0 24 16" width="22" height="15" xmlns="http://www.w3.org/2000/svg">
      <polygon points="2,2 22,2 12,14" fill="#facc15"/>
      <polygon points="6,4 18,4 12,11" fill="#fef08a" opacity="0.65"/>
    </svg>`;

  const cardsEl = document.createElement("div");
  cardsEl.className = "seat-cards";

  const boxEl = document.createElement("div");
  boxEl.className = "seat-box";

  const thinkingDotEl = document.createElement("span");
  thinkingDotEl.className = "seat-thinking-dot hidden";
  thinkingDotEl.title = "Thinking";

  const headerEl = document.createElement("div");
  headerEl.className = "seat-header";
  const nameEl = document.createElement("span");
  nameEl.className = "seat-name";
  const botTagEl = document.createElement("span");
  botTagEl.className = "bot-tag hidden";
  botTagEl.textContent = "BOT";
  const gpuBtnEl = document.createElement("button");
  gpuBtnEl.type = "button";
  gpuBtnEl.className = "gpu-toggle-btn hidden";
  gpuBtnEl.textContent = "GPU";
  gpuBtnEl.addEventListener("click", (e) => {
    e.stopPropagation();
    if (!state.user?.is_admin || !state.selectedTab) return;
    const desired = gpuBtnEl.dataset.nextGpu === "true";
    sendMsg({
      type: "TOGGLE_BOT_GPU",
      table_id: state.selectedTab,
      bot_name: name,
      enabled: desired,
    });
  });
  const discTagEl = document.createElement("span");
  discTagEl.className = "disconnected-tag hidden";
  discTagEl.textContent = "⚠ DC";
  discTagEl.title = "Player disconnected — turn timer is still running";
  headerEl.append(nameEl, botTagEl, discTagEl);

  const metaRowEl = document.createElement("div");
  metaRowEl.className = "seat-meta-row";
  const posEl = document.createElement("span");
  posEl.className = "seat-pos-tag";
  const stackEl = document.createElement("div");
  stackEl.className = "seat-stack";
  metaRowEl.append(posEl, stackEl);

  const badgeEl = document.createElement("div");
  badgeEl.className = "seat-badge is-empty";

  const chipsBoxEl = document.createElement("div");
  chipsBoxEl.className = "seat-chips-box";

  const handRankEl = document.createElement("div");
  handRankEl.className = "hero-hand-badge hidden";

  const orderBadgeEl = document.createElement("div");
  orderBadgeEl.className = "seat-order-badge hidden";

  const hudTipEl = document.createElement("div");
  hudTipEl.className = "seat-hud-tip hidden";

  boxEl.append(
    thinkingDotEl,
    headerEl,
    metaRowEl,
    badgeEl,
    chipsBoxEl,
    handRankEl,
    orderBadgeEl,
    gpuBtnEl,
    hudTipEl
  );

  const belowEl = document.createElement("div");
  belowEl.className = "seat-below";

  const timerTrackEl = document.createElement("div");
  timerTrackEl.className = "seat-timer-track hidden";
  const timerFillEl = document.createElement("div");
  timerFillEl.className = "seat-timer-fill";
  timerTrackEl.appendChild(timerFillEl);

  belowEl.append(timerTrackEl);
  root.append(turnMarkerEl, cardsEl, boxEl, belowEl);
  els.seatsLayer.appendChild(root);

  return {
    root,
    boxEl,
    cardsEl,
    cardsKey: "",
    thinkingDotEl,
    nameEl,
    botTagEl,
    gpuBtnEl,
    discTagEl,
    posEl,
    stackEl,
    badgeEl,
    chipsBoxEl,
    chipsKey: "",
    handRankEl,
    orderBadgeEl,
    hudTipEl,
    timerTrackEl,
    timerFillEl,
  };
}

function getShowdownWinningCards(hand) {
  const set = new Set();
  if (!hand || hand.phase !== "HAND_OVER" || !hand.showdown || !hand.showdown.length) {
    return set;
  }
  const winnerNames = new Set(
    (hand.players || []).filter((p) => p.hand_winnings > 0).map((p) => p.name)
  );
  for (const entry of hand.showdown) {
    if (winnerNames.has(entry.player) && Array.isArray(entry.best_five)) {
      for (const c of entry.best_five) set.add(c);
    }
  }
  return set;
}

function renderSeats(table) {
  const hand = table.hand;
  const handId = hand ? hand.hand_id : "none";
  const winningCardsSet = getShowdownWinningCards(hand);
  const seats = getOrderedSeats(table);
  const layout = SEAT_LAYOUTS[seats.length] || SEAT_LAYOUTS[6];
  const canvasW = els.stacksLayer.clientWidth || 1100;
  const canvasH = els.stacksLayer.clientHeight || 620;
  const stackLayout = computeTableStackPositions(
    seats.map((_, idx) => {
      const [lx, ty] = layout[idx] || [50, 50];
      return [lx, lx === 50 && ty < 4 ? 4 : ty];
    }),
    {
      canvasWidth: canvasW,
      canvasHeight: canvasH,
    }
  );
  const betLayout = computeTableBetPositions(stackLayout, {
    canvasWidth: canvasW,
    canvasHeight: canvasH,
  }).map(([bx, by], idx) => {
    const [lx, ty] = layout[idx] || [50, 50];
    if (ty < 12) return [bx, Math.min(28.5, by + 2.5)];
    if (ty >= 90 && lx === 50) return [bx, Math.min(67.5, by)];
    return [bx, by];
  });
  const inHand = hand !== null;
  const curStreet = hand ? hand.street : null;
  const streetOrHandChanged =
    state.lastHandId !== null &&
    (handId !== state.lastHandId ||
      (curStreet && state.lastStreet && curStreet !== state.lastStreet) ||
      (hand && hand.phase === "HAND_OVER"));
  const activeNames = new Set(seats.map((p) => p.name));

  els.seatsLayer.classList.toggle("table-dense", seats.length >= 7);

  for (const [name, node] of state.seatNodes.entries()) {
    if (!activeNames.has(name)) {
      node.root.remove();
      state.seatNodes.delete(name);
    }
  }
  for (const [name, bnode] of state.betNodes.entries()) {
    if (!activeNames.has(name)) {
      bnode.root.remove();
      state.betNodes.delete(name);
    }
  }

  let dealerSeatNode = null;
  let dealerLeftPct = 50;
  let anyBetSwept = false;
  const awardTargets = [];
  const lossTargets = [];

  // Compute preflop acting order badges (SB, BB, 1, 2, 3...) for every non-dealer active player
  const sittingOutSet = new Set(table.sitting_out_players || []);
  const orderBadgeMap = new Map();
  if (inHand && seats.length > 0) {
    const activeSeats = seats.filter((sp) => !(sp.sitting_out || sittingOutSet.has(sp.name)));
    const bbIdx = activeSeats.findIndex((p) => (p.position || "").trim() === "Big Blind");
    const dealerIdxInSeats = activeSeats.findIndex((p) => Boolean(p.is_dealer));
    let num = 1;
    const startIdx = bbIdx >= 0 ? (bbIdx + 1) % activeSeats.length : (dealerIdxInSeats >= 0 ? (dealerIdxInSeats + 1) % activeSeats.length : 0);
    for (let step = 0; step < activeSeats.length; step++) {
      const sp = activeSeats[(startIdx + step) % activeSeats.length];
      if (sp.is_dealer) continue;
      const posStr = (sp.position || "").trim();
      if (posStr === "Small Blind") {
        orderBadgeMap.set(sp.name, { label: "SB", cls: "order-sb", title: "Small Blind" });
      } else if (posStr === "Big Blind") {
        orderBadgeMap.set(sp.name, { label: "BB", cls: "order-bb", title: "Big Blind" });
      } else {
        orderBadgeMap.set(sp.name, {
          label: String(num),
          cls: "order-num",
          title: posStr ? `${posStr} (Order #${num})` : `Acting Order #${num}`,
        });
        num += 1;
      }
    }
  }
  const disconnectedSet = new Set(table.disconnected_players || []);
  const absentSet = new Set(table.absent_players || []);
  const sitOutUntilByName = new Map();
  for (const s of table.seats || []) {
    if (s && s.sitting_out && typeof s.sit_out_until === "number") {
      sitOutUntilByName.set(s.name, s.sit_out_until);
    }
  }
  const fmtSeatHeld = (untilSec) => {
    const rem = Math.max(0, Math.ceil(untilSec - Date.now() / 1000));
    const m = Math.floor(rem / 60);
    const s = rem % 60;
    return `SITTING OUT · Held ${m}:${String(s).padStart(2, "0")}`;
  };
  let hasLiveSitOutCountdown = false;
  const streetBetActions = computeStreetBetActions(hand);
  let streetAggressorName = null;
  if (inHand && Array.isArray(hand.history)) {
    for (const row of hand.history) {
      if (!Array.isArray(row) || row.length < 2) continue;
      if (row[0] === "New Street:") {
        streetAggressorName = null;
        continue;
      }
      if (
        row.length >= 3 &&
        row[0] !== "Hand Id:" &&
        (row[2] === "Bet" || row[2] === "Raise" || row[2] === "MinRaise" || row[2] === "AllIn")
      ) {
        streetAggressorName = row[1];
      }
    }
  }
  const hasActingPlayer = Boolean(
    inHand &&
      hand.phase === "WAITING_FOR_ACTION" &&
      seats.some((sp) => sp.is_current && !sp.sitting_out && !sittingOutSet.has(sp.name))
  );

  seats.forEach((p, i) => {
    let node = state.seatNodes.get(p.name);
    if (!node) {
      node = createSeatNode(p.name);
      state.seatNodes.set(p.name, node);
    }
    let bnode = state.betNodes.get(p.name);
    if (!bnode) {
      bnode = createBetNode(p.name);
      state.betNodes.set(p.name, bnode);
    }

    const [leftPct, topPct] = layout[i] || [50, 50];
    const [stackLeftPct, stackTopPct] = stackLayout[i] || [50, 50];
    const [betLeftPct, betTopPct] = betLayout[i] || [stackLeftPct, stackTopPct];
    const isHero = p.name === state.viewer;
    const isSittingOut = Boolean(p.sitting_out || sittingOutSet.has(p.name));
    const isDealer = Boolean(p.is_dealer) && !isSittingOut;
    const isActive = Boolean(p.is_current && hand && hand.phase === "WAITING_FOR_ACTION") && !isSittingOut;
    const isWinner = Boolean(hand && hand.phase === "HAND_OVER" && p.hand_winnings > 0) && !isSittingOut;
    const isFolded = Boolean(p.folded) && !isSittingOut;
    const isOpponentLive = Boolean(hasActingPlayer && !isActive && !isFolded && !isSittingOut);
    const isAggressor = Boolean(isOpponentLive && streetAggressorName && p.name === streetAggressorName);
    const isDisconnected = !p.is_bot && disconnectedSet.has(p.name);
    const isAbsent = !p.is_bot && absentSet.has(p.name);

    if (isDealer) {
      dealerSeatNode = node;
      dealerLeftPct = leftPct;
    }

    node.root.style.left = `${leftPct}%`;
    node.root.style.top = `${topPct}%`;
    node.root.className = [
      "seat",
      isHero ? "seat-hero" : "",
      isDealer ? "is-dealer" : "",
      isActive ? "is-active" : "",
      isOpponentLive ? "is-opponent-live" : "",
      isAggressor ? "is-aggressor" : "",
      isWinner ? "is-winner" : "",
      isFolded ? "is-folded" : "",
      isSittingOut ? "is-sitting-out" : "",
      isDisconnected ? "is-disconnected" : "",
    ]
      .filter(Boolean)
      .join(" ");

    const cardStyle = table.card_style || "tarot";
    const cardBackStyle = table.card_back_style || cardStyle;
    const fourColor = Boolean(table.four_color);
    const showdownActive = winningCardsSet.size > 0;
    const winHighlightActive = showdownActive && isWinner;
    const cardShowdownCls = (c) => {
      if (!showdownActive) return "";
      if (winHighlightActive) {
        return winningCardsSet.has(c) ? "card-win-highlight" : "card-win-dim";
      }
      return "card-win-dim";
    };
    let cardsKey = "empty";
    if (inHand && !isSittingOut) {
      if (p.cards && p.cards.length) {
        const hlKey = showdownActive
          ? winHighlightActive
            ? `:win:${[...winningCardsSet].join(",")}`
            : ":lose"
          : "";
        cardsKey = `${handId}:face:${p.cards.join(",")}:${cardStyle}:${fourColor}${hlKey}`;
      } else if (!isFolded) {
        cardsKey = `${handId}:back:${cardBackStyle}`;
      }
    }

    const seen = getSeenDeals(table.table_id, handId);
    if (node.cardsKey !== cardsKey) {
      const isRevealFlip =
        node.cardsKey.startsWith(`${handId}:back:`) && cardsKey.includes(":face:");
      const isHideFlip =
        node.cardsKey.startsWith(`${handId}:face:`) &&
        cardsKey.startsWith(`${handId}:back:`) &&
        Array.isArray(node.lastFaceCards) &&
        node.lastFaceCards.length > 0;
      const alreadyDealtHole = seen.holePlayers.has(p.name);
      const animateDeal =
        !alreadyDealtHole &&
        !isRevealFlip &&
        !isHideFlip &&
        cardsKey !== "empty" &&
        (node.cardsKey === "" ||
          node.cardsKey === "empty" ||
          !node.cardsKey.startsWith(`${handId}:`));
      const baseExtra = animateDeal ? "card-enter" : "";
      if (cardsKey !== "empty") {
        seen.holePlayers.add(p.name);
      }

      if (cardsKey === "empty") {
        node.cardsEl.innerHTML = "";
        node.lastFaceCards = null;
      } else if (isHideFlip) {
        const backMarkup = renderCardBack({ style: cardBackStyle });
        const backSvgMatch = backMarkup.match(/<svg[\s\S]*<\/svg>/i);
        const backSvg = backSvgMatch ? backSvgMatch[0] : backMarkup;
        node.cardsEl.innerHTML = node.lastFaceCards
          .map((c) => {
            const faceMarkup = renderCardSVG(c, { style: cardStyle, fourColor });
            const faceSvgMatch = faceMarkup.match(/<svg[\s\S]*<\/svg>/i);
            const faceSvg = faceSvgMatch ? faceSvgMatch[0] : faceMarkup;
            return `
              <div class="playing-card card-flip-hide" aria-label="Hidden card">
                <div class="card-flip-inner">
                  <div class="card-flip-face card-flip-back">${backSvg}</div>
                  <div class="card-flip-face card-flip-front">${faceSvg}</div>
                </div>
              </div>
            `;
          })
          .join("");
        node.lastFaceCards = null;
      } else if (cardsKey.startsWith(`${handId}:back:`)) {
        node.cardsEl.innerHTML =
          renderCardBack({ style: cardBackStyle, extraClass: baseExtra }) +
          renderCardBack({ style: cardBackStyle, extraClass: baseExtra });
        node.lastFaceCards = null;
      } else if (isRevealFlip) {
        const backMarkup = renderCardBack({ style: cardBackStyle });
        const backSvgMatch = backMarkup.match(/<svg[\s\S]*<\/svg>/i);
        const backSvg = backSvgMatch ? backSvgMatch[0] : backMarkup;
        node.cardsEl.innerHTML = p.cards
          .map((c) => {
            const hlCls = cardShowdownCls(c);
            const faceMarkup = renderCardSVG(c, { style: cardStyle, fourColor });
            const faceSvgMatch = faceMarkup.match(/<svg[\s\S]*<\/svg>/i);
            const faceSvg = faceSvgMatch ? faceSvgMatch[0] : faceMarkup;
            const cls = ["playing-card", "card-flip-reveal", hlCls].filter(Boolean).join(" ");
            return `
              <div class="${cls}" data-card="${c}" aria-label="${c}">
                <div class="card-flip-inner">
                  <div class="card-flip-face card-flip-back">${backSvg}</div>
                  <div class="card-flip-face card-flip-front">${faceSvg}</div>
                </div>
              </div>
            `;
          })
          .join("");
        node.lastFaceCards = [...p.cards];
      } else if (animateDeal) {
        const backMarkup = renderCardBack({ style: cardBackStyle });
        const backSvgMatch = backMarkup.match(/<svg[\s\S]*<\/svg>/i);
        const backSvg = backSvgMatch ? backSvgMatch[0] : backMarkup;
        node.cardsEl.innerHTML = p.cards
          .map((c) => {
            const hlCls = cardShowdownCls(c);
            const faceMarkup = renderCardSVG(c, { style: cardStyle, fourColor });
            const faceSvgMatch = faceMarkup.match(/<svg[\s\S]*<\/svg>/i);
            const faceSvg = faceSvgMatch ? faceSvgMatch[0] : faceMarkup;
            const cls = ["playing-card", "card-hole-deal", hlCls].filter(Boolean).join(" ");
            return `
              <div class="${cls}" data-card="${c}" aria-label="${c}">
                <div class="card-deal-inner">
                  <div class="card-flip-face card-flip-back">${backSvg}</div>
                  <div class="card-flip-face card-flip-front">${faceSvg}</div>
                </div>
              </div>
            `;
          })
          .join("");
        node.lastFaceCards = [...p.cards];
      } else {
        node.cardsEl.innerHTML = p.cards
          .map((c) => {
            const hlCls = cardShowdownCls(c);
            const extraClass = [hlCls].filter(Boolean).join(" ");
            return renderCardSVG(c, { style: cardStyle, fourColor, extraClass });
          })
          .join("");
        node.lastFaceCards = [...p.cards];
      }
      node.cardsKey = cardsKey;
    }

    node.nameEl.textContent = displayNameOf(p.name);
    node.botTagEl.classList.toggle("hidden", !p.is_bot);
    const showGpuToggle = Boolean(state.user?.is_admin && p.is_bot);
    node.gpuBtnEl.classList.toggle("hidden", !showGpuToggle);
    node.gpuBtnEl.classList.toggle("gpu-toggle-left", leftPct > 55);
    if (showGpuToggle) {
      const gpuInfo = (table.bot_gpu && table.bot_gpu[p.name]) || { enabled: false, pending: null };
      const isEnabled = Boolean(gpuInfo.enabled);
      const pending = gpuInfo.pending;
      const effectiveTarget = pending !== null && pending !== undefined ? Boolean(pending) : isEnabled;
      node.gpuBtnEl.dataset.nextGpu = String(!effectiveTarget);
      node.gpuBtnEl.classList.toggle("is-on", isEnabled && (pending === null || pending === undefined));
      node.gpuBtnEl.classList.toggle("is-pending", pending !== null && pending !== undefined);
      node.gpuBtnEl.textContent = "GPU";
      if (pending === true) {
        node.gpuBtnEl.title = "GPU optimization queued for next hand — click to cancel";
      } else if (pending === false) {
        node.gpuBtnEl.title = "Returning to CPU on next hand — click to cancel";
      } else if (isEnabled) {
        node.gpuBtnEl.title = "RTX GPU optimization active — click to switch to CPU next hand";
      } else {
        node.gpuBtnEl.title = table.gpu_available
          ? "Standard CPU — click to enable RTX GPU optimization next hand"
          : "GPU unavailable on server — click to queue GPU if enabled";
      }
    }
    if (isAbsent) {
      node.discTagEl.textContent = "ABSENT";
      node.discTagEl.title = "Player is absent — blinds are posted and turns passively Check/Fold";
      node.discTagEl.className = "disconnected-tag is-absent";
    } else if (isDisconnected) {
      node.discTagEl.textContent = "⚠ DC";
      node.discTagEl.title = "Player disconnected — turn timer is still running";
      node.discTagEl.className = "disconnected-tag";
    } else {
      node.discTagEl.className = "disconnected-tag hidden";
    }
    node.posEl.textContent = p.position || "";
    node.stackEl.textContent = fmtTableChip(p.stack, table);
    node.stackEl.className = `seat-stack${p.stack === 0 ? " zero" : ""}`;
    node.thinkingDotEl.classList.toggle("hidden", !(isActive && p.is_bot));

    const pStat = table.player_stats && table.player_stats[p.name];
    const botBr = p.is_bot && table.bot_bankrolls ? table.bot_bankrolls[p.name] : null;
    const hudParts = [];
    if (pStat && pStat.hands > 0) {
      const afStr = pStat.af !== null && pStat.af !== undefined ? pStat.af : "—";
      hudParts.push(
        `<span><strong>${pStat.hands}</strong>H</span>`,
        `<span>VPIP <strong>${pStat.vpip}%</strong></span>`,
        `<span>PFR <strong>${pStat.pfr}%</strong></span>`,
        `<span>AF <strong>${afStr}</strong></span>`
      );
    }
    if (typeof botBr === "number") {
      hudParts.push(`<span>BR <strong>$${botBr.toLocaleString()}</strong></span>`);
    }
    if (hudParts.length > 0) {
      node.hudTipEl.innerHTML = hudParts.join("");
      node.hudTipEl.classList.remove("hidden");
    } else {
      node.hudTipEl.classList.add("hidden");
    }

    const orderInfo = orderBadgeMap.get(p.name);
    if (orderInfo && !isDealer) {
      node.orderBadgeEl.textContent = orderInfo.label;
      node.orderBadgeEl.title = orderInfo.title;
      node.orderBadgeEl.className = `seat-order-badge ${orderInfo.cls}${leftPct > 55 ? " order-badge-right" : ""}`;
    } else {
      node.orderBadgeEl.className = "seat-order-badge hidden";
    }

    const eqMap = hand && hand.runout_equities ? hand.runout_equities : null;
    const eqVal =
      eqMap && typeof eqMap[p.name] === "number" && !isFolded ? eqMap[p.name] : null;
    const isAllInShow = Boolean(
      inHand &&
        !isFolded &&
        (hand.phase === "RUNOUT" ||
          (hand.phase === "HAND_OVER" && eqVal !== null))
    );
    const showdownEntry =
      inHand && hand.phase === "HAND_OVER" && Array.isArray(hand.showdown)
        ? hand.showdown.find((s) => s.player === p.name)
        : null;
    const isShowdownWinner = Boolean(isWinner && showdownEntry);
    const displayHandName = (showdownEntry && showdownEntry.hand_name) || p.hand_name;
    const showHandRank = Boolean(
      (isHero || table.reveal_cards || isAllInShow || isShowdownWinner) &&
        inHand &&
        !isFolded &&
        (displayHandName || eqVal !== null)
    );
    if (showHandRank) {
      if (eqVal !== null) {
        const eqStr = `${eqVal.toFixed(1).replace(/\.0$/, "")}%`;
        const eqCls = eqVal >= 50 ? "is-fav" : eqVal === 0 ? "is-dead" : "is-dog";
        node.handRankEl.innerHTML = `${
          displayHandName ? `<span class="hand-rank-name">${esc(displayHandName)}</span>` : ""
        }<span class="hand-rank-eq ${eqCls}">${eqStr}</span>`;
      } else {
        node.handRankEl.textContent = displayHandName;
      }
      node.handRankEl.classList.toggle("hand-badge-left", !isHero && leftPct > 65);
      node.handRankEl.classList.toggle("is-admin-peek", !isHero && !isAllInShow && !isShowdownWinner);
      node.handRankEl.classList.toggle("is-allin-eq", eqVal !== null);
      node.handRankEl.classList.toggle("is-showdown-winner", isShowdownWinner);
      node.handRankEl.classList.remove("hidden");
    } else {
      node.handRankEl.classList.add("hidden");
      node.handRankEl.classList.remove("is-showdown-winner");
    }

    const handNet =
      inHand && hand.phase === "HAND_OVER" && typeof p.starting_stack === "number"
        ? Number(p.stack ?? 0) - Number(p.starting_stack)
        : null;

    let badgeText = "";
    let badgeClass = "seat-badge";
    if (isSittingOut) {
      const sitUntil =
        typeof p.sit_out_until === "number"
          ? p.sit_out_until
          : sitOutUntilByName.get(p.name);
      if (typeof sitUntil === "number" && sitUntil > 0) {
        badgeText = fmtSeatHeld(sitUntil);
        node.badgeEl.dataset.sitOutUntil = String(sitUntil);
        node.badgeEl.title = `Sitting out — seat held before removal`;
        hasLiveSitOutCountdown = true;
      } else {
        badgeText = "SITTING OUT";
        delete node.badgeEl.dataset.sitOutUntil;
      }
      badgeClass += " sitting-out";
    } else {
      delete node.badgeEl.dataset.sitOutUntil;
    }
    if (isSittingOut) {
      // handled above
    } else if (isShowdownWinner) {
      badgeText = `★ ${showdownEntry.hand_name || "WINNER"}`;
      badgeClass += " won";
    } else if (isWinner && inHand && hand.phase === "HAND_OVER") {
      badgeText = "WINNER";
      badgeClass += " won";
    } else if (isActive && isHero) {
      badgeText = "Your Turn";
    } else if (isActive && !p.is_bot) {
      badgeText = "Acting…";
    } else if (isFolded) {
      badgeText = "Folded";
      badgeClass += " folded";
    } else if (p.all_in) {
      badgeText = "ALL-IN";
      badgeClass += " allin";
    } else if (p.last_action && !isActive && streetBetActions.has(p.name)) {
      badgeText = p.last_action;
    }

    if (badgeText) {
      node.badgeEl.textContent = badgeText;
      node.badgeEl.className = badgeClass;
    } else {
      node.badgeEl.textContent = "\u00A0";
      node.badgeEl.className = "seat-badge is-empty";
    }

    const stackChipsKey = String(p.stack || 0);
    if (node.chipsKey !== stackChipsKey) {
      node.chipsKey = stackChipsKey;
      if (p.stack > 0) {
        node.chipsBoxEl.innerHTML = renderChipStackSVG(p.stack, { variant: "stack" });
        node.chipsBoxEl.title = `${displayNameOf(p.name)}: ${formatChipBreakdownTooltip(p.stack, { realistic: true })}`;
        node.chipsBoxEl.classList.remove("is-empty");
      } else {
        node.chipsBoxEl.innerHTML = "";
        node.chipsBoxEl.title = "";
        node.chipsBoxEl.classList.add("is-empty");
      }
    }

    const showBet = Boolean(inHand && hand.phase !== "HAND_OVER" && p.curbet > 0);
    const betActInfo = streetBetActions.get(p.name);
    const streetKey = `${handId}:${curStreet || ""}`;
    const actionLeftPct = stackLeftPct + (betLeftPct - stackLeftPct) * 0.25;
    const actionTopPct = stackTopPct + (betTopPct - stackTopPct) * 0.25;
    if (showBet) {
      const prevBet = bnode.lastBet;
      const betKey = String(p.curbet);
      bnode.root.style.left = `${betLeftPct}%`;
      bnode.root.style.top = `${betTopPct}%`;
      bnode.chipsEl.classList.remove("hidden");
      bnode.amtEl.classList.remove("hidden");
      if (bnode.chipsKey !== betKey) {
        bnode.chipsKey = betKey;
        bnode.chipsEl.innerHTML = renderChipStackSVG(p.curbet, { variant: "bet" });
        bnode.root.title = `${displayNameOf(p.name)} bet: ${formatChipBreakdownTooltip(p.curbet)}`;
      }
      bnode.amtEl.textContent = fmtTableChip(p.curbet, table);
      if (betActInfo && betActInfo.kind === "bet") {
        bnode.actEl.textContent = betActInfo.label;
        bnode.actEl.className = `table-bet-action ${betActInfo.cls}`;
      } else if (p.last_action) {
        bnode.actEl.textContent = String(p.last_action).toUpperCase();
        bnode.actEl.className = "table-bet-action";
      } else {
        bnode.actEl.className = "table-bet-action hidden";
      }
      bnode.root.classList.remove("hidden");

      // Slide chips smoothly forward from the player's stack when newly placed or raised
      if (p.curbet > prevBet && canvasW > 0 && canvasH > 0) {
        const fromDx = ((stackLeftPct - betLeftPct) / 100) * canvasW;
        const fromDy = ((stackTopPct - betTopPct) / 100) * canvasH;
        bnode.root.animate(
          [
            { transform: `translate(calc(-50% + ${fromDx}px), calc(-50% + ${fromDy}px)) scale(0.86)`, opacity: 0.75 },
            { transform: "translate(-50%, -50%) scale(1)", opacity: 1 },
          ],
          { duration: 1320, easing: "cubic-bezier(0.22, 1, 0.36, 1)" }
        );
      }

      // Bright yellow fading CALL animation when player calls
      const callKey = `${streetKey}:${p.curbet}`;
      if (betActInfo?.label === "CALL" && bnode.lastCallKey !== callKey) {
        bnode.lastCallKey = callKey;
        spawnCallFeltAnimation(actionLeftPct, actionTopPct);
      }

      bnode.lastBet = p.curbet;
      bnode.lastLeftPct = betLeftPct;
      bnode.lastTopPct = betTopPct;
    } else {
      // When bets clear on street advance or hand end, sweep the chips into the center pot
      if (bnode.lastBet > 0 && (streetOrHandChanged || !inHand || hand.phase === "HAND_OVER")) {
        animateBetMergeToPot(bnode.lastLeftPct, bnode.lastTopPct, bnode.lastBet);
        anyBetSwept = true;
      }
      bnode.lastBet = 0;

      // Persistent CHECK badge on the felt for the current street (positioned close to player)
      if (inHand && hand.phase !== "HAND_OVER" && !isSittingOut && betActInfo?.kind === "check") {
        bnode.root.style.left = `${actionLeftPct}%`;
        bnode.root.style.top = `${actionTopPct}%`;
        bnode.chipsEl.classList.add("hidden");
        bnode.amtEl.classList.add("hidden");
        bnode.actEl.textContent = "CHECK";
        bnode.actEl.className = "table-bet-action bet-act-check is-standalone";
        bnode.root.title = `${displayNameOf(p.name)}: Check`;
        bnode.root.classList.remove("hidden");
        if (bnode.lastCheckKey !== streetKey) {
          bnode.lastCheckKey = streetKey;
          bnode.root.animate(
            [
              { transform: "translate(-50%, -50%) scale(0.76)", opacity: 0 },
              { transform: "translate(-50%, -50%) scale(1.06)", opacity: 1, offset: 0.6 },
              { transform: "translate(-50%, -50%) scale(1)", opacity: 1 },
            ],
            { duration: 480, easing: "cubic-bezier(0.22, 1, 0.36, 1)" }
          );
        }
      } else {
        bnode.root.classList.add("hidden");
      }

      // Transient FOLD animation on the felt that appears and smoothly fades out (positioned close to player)
      if (inHand && !isSittingOut && betActInfo?.kind === "fold" && bnode.lastFoldKey !== streetKey) {
        bnode.lastFoldKey = streetKey;
        spawnFoldFeltAnimation(actionLeftPct, actionTopPct, stackLeftPct, stackTopPct);
      }
    }

    if (inHand && hand.phase === "HAND_OVER" && handNet !== null) {
      if (handNet > 0) {
        awardTargets.push({
          leftPct: stackLeftPct,
          topPct: stackTopPct,
          amount: handNet,
          stackEl: node.chipsBoxEl,
        });
      } else if (handNet < 0) {
        lossTargets.push({
          leftPct: stackLeftPct,
          topPct: stackTopPct,
          loss: Math.abs(handNet),
          seatEl: node.root,
        });
      }
    } else if (isWinner && p.hand_winnings > 0) {
      awardTargets.push({
        leftPct: stackLeftPct,
        topPct: stackTopPct,
        amount: p.hand_winnings,
        stackEl: node.chipsBoxEl,
      });
    }
  });

  // Clear previous hand's win/loss badges once the next hand begins (or table clears)
  if ((!inHand || hand.phase !== "HAND_OVER") && state.awardedHandId !== null && handId !== state.awardedHandId) {
    if (els.betsLayer) {
      els.betsLayer.querySelectorAll(".flying-award-chips, .flying-loss-badge").forEach((n) => n.remove());
    }
    state.awardedHandId = null;
  }

  // At hand end, slowly ship won chips to winners and animate losses on losing players
  if (inHand && hand.phase === "HAND_OVER" && state.awardedHandId !== handId) {
    if (els.betsLayer) {
      els.betsLayer.querySelectorAll(".flying-award-chips, .flying-loss-badge").forEach((n) => n.remove());
    }
    state.awardedHandId = handId;
    const awardDelay = anyBetSwept ? 900 : 250;
    for (const target of awardTargets) {
      animatePotAwardToStack(
        target.leftPct,
        target.topPct,
        target.amount,
        target.stackEl,
        awardDelay,
        table
      );
    }
    for (const target of lossTargets) {
      animatePlayerLoss(
        target.leftPct,
        target.topPct,
        target.loss,
        target.seatEl,
        awardDelay,
        table
      );
    }
  }

  if (state._seatSitOutTickId) {
    clearInterval(state._seatSitOutTickId);
    state._seatSitOutTickId = null;
  }
  if (hasLiveSitOutCountdown && !table.paused) {
    state._seatSitOutTickId = setInterval(() => {
      const elsHeld = els.seatsLayer.querySelectorAll(".seat-badge.sitting-out[data-sit-out-until]");
      if (!elsHeld.length) {
        clearInterval(state._seatSitOutTickId);
        state._seatSitOutTickId = null;
        return;
      }
      elsHeld.forEach((el) => {
        const untilSec = Number(el.dataset.sitOutUntil);
        if (Number.isFinite(untilSec) && untilSec > 0) {
          el.textContent = fmtSeatHeld(untilSec);
        }
      });
    }, 1000);
  }

  state.lastHandId = handId;
  state.lastStreet = curStreet;

  // Anchor the Dealer button outside the external bottom corner of the dealer's player box
  if (dealerSeatNode && dealerSeatNode.boxEl) {
    if (els.tableDealerBtn.parentElement !== dealerSeatNode.boxEl) {
      dealerSeatNode.boxEl.appendChild(els.tableDealerBtn);
    }
    els.tableDealerBtn.style.left = "";
    els.tableDealerBtn.style.top = "";
    els.tableDealerBtn.classList.toggle("dealer-btn-right", dealerLeftPct > 55);
    els.tableDealerBtn.classList.remove("hidden");
  } else {
    els.tableDealerBtn.classList.add("hidden");
  }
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
    const isRit = Boolean(hand && hand.run_it_twice && Array.isArray(hand.board_second) && hand.board_second.length > 0);
  const tableCenterEl = els.boardCards?.parentElement;
  if (tableCenterEl) tableCenterEl.classList.toggle("is-rit", isRit);
  if (els.boardCardsSecond) {
    if (isRit) {
      const ritKey = `${hand.hand_id}:${hand.board_second.join(",")}:${cardStyle}:${fourColor}`;
      if (state.lastSecondBoardKey !== ritKey) {
        state.lastSecondBoardKey = ritKey;
        const cardsHtml = [];
        for (let i = 0; i < 5; i++) {
          const c = hand.board_second[i];
          cardsHtml.push(c ? renderCardSVG(c, { style: cardStyle, fourColor }) : `<div class="board-slot"></div>`);
        }
        els.boardCardsSecond.innerHTML = `<span class="rit-board-tag">Run 2</span>${cardsHtml.join("")}`;
      }
      els.boardCardsSecond.classList.remove("hidden");
    } else {
      state.lastSecondBoardKey = "";
      els.boardCardsSecond.innerHTML = "";
      els.boardCardsSecond.classList.add("hidden");
    }
  }

  if (table.paused) {
      const label = table.admin_frozen ? "FROZEN" : "PAUSED";
      els.statusBanner.textContent = `${label} — ${table.pause_reason || "Frozen by admin"}`;
    } else if (table.game_type === "tournament" && table.tournament?.status === "registering") {
      const req = table.tournament.required_players || table.max_seats || 6;
      const seatedN = (table.seats || []).length;
      const need = Math.max(0, req - seatedN);
      els.statusBanner.textContent = `Tournament Registering — ${seatedN}/${req} players seated (waiting for ${need} more to start)`;
    } else if (table.human_only && (table.seats || []).length < 2) {
      els.statusBanner.textContent = `Human-Only Table — Waiting for players (${(table.seats || []).length}/2 to start)`;
    } else {
      els.statusBanner.textContent = "Dealing next hand...";
    }
    els.statusBanner.classList.remove("hidden");
    return;
  }

  const pots = (hand.pots || []).filter((pot) => pot.value > 0);
  const potsKey = `${table.game_type || "cash"}:${state.displayInBB ? "bb" : "usd"}:${pots.map((p) => p.value).join(",")}`;
  if (potsKey !== state.lastPotsKey) {
    if (!pots.length) {
      els.potsBar.innerHTML = "";
    } else {
      const multiPot = pots.length > 1;
      els.potsBar.innerHTML = pots
        .map((pot, idx) => {
          const chipsSvg = renderChipStackSVG(pot.value, { variant: "pot" });
          const tip = formatChipBreakdownTooltip(pot.value);
          const amtText = fmtTableChip(pot.value, table);
          const label = idx === 0 ? (multiPot ? `MAIN: ${amtText}` : amtText) : `SIDE ${idx}: ${amtText}`;
          return `
            <div class="pot-pill" title="${tip}">
              ${chipsSvg ? `<span class="pot-chips-wrap">${chipsSvg}</span>` : ""}
              <span>${label}</span>
            </div>`;
        })
        .join("");
    }
    state.lastPotsKey = potsKey;
  }

  const cardStyle = table.card_style || "tarot";
  const cardBackStyle = table.card_back_style || cardStyle;
  const fourColor = Boolean(table.four_color);
  const board = hand.board || [];
  const winningCardsSet = getShowdownWinningCards(hand);
  const winHlActive = winningCardsSet.size > 0;
  const seenBoard = getSeenDeals(table.table_id, handId);
  let boardBackSvg = null;
  for (let i = 0; i < 5; i++) {
    const card = board[i];
    const hlTag = winHlActive && card ? (winningCardsSet.has(card) ? ":win" : ":dim") : "";
    const key = card ? `${handId}:${card}:${cardStyle}:${fourColor}${hlTag}` : "empty";
    if (state.lastBoardKeys[i] !== key) {
      if (card) {
        const isNewDeal =
          !seenBoard.boardIndices.has(i) &&
          (state.lastBoardKeys[i] === "empty" ||
            !state.lastBoardKeys[i].startsWith(`${handId}:${card}:`));
        seenBoard.boardIndices.add(i);
        const hlCls = winHlActive
          ? winningCardsSet.has(card)
            ? "card-win-highlight"
            : "card-win-dim"
          : "";
        if (isNewDeal) {
          if (boardBackSvg === null) {
            const bm = renderCardBack({ style: cardBackStyle });
            const bmMatch = bm.match(/<svg[\s\S]*<\/svg>/i);
            boardBackSvg = bmMatch ? bmMatch[0] : bm;
          }
          const fm = renderCardSVG(card, { style: cardStyle, fourColor });
          const fmMatch = fm.match(/<svg[\s\S]*<\/svg>/i);
          const faceSvg = fmMatch ? fmMatch[0] : fm;
          const isFlopCard = i < 3;
          const dealDelayCls = i === 1 ? "deal-delay-1" : i === 2 ? "deal-delay-2" : "";
          const cls = [
            "playing-card",
            "card-board-deal",
            isFlopCard ? "is-flop" : "",
            dealDelayCls,
            hlCls,
          ]
            .filter(Boolean)
            .join(" ");
          boardSlotWrappers[i].innerHTML = `
            <div class="${cls}" data-card="${card}" aria-label="${card}">
              <div class="card-deal-inner">
                <div class="card-flip-face card-flip-back">${boardBackSvg}</div>
                <div class="card-flip-face card-flip-front">${faceSvg}</div>
              </div>
            </div>
          `;
        } else {
          boardSlotWrappers[i].innerHTML = renderCardSVG(card, {
            style: cardStyle,
            fourColor,
            extraClass: hlCls,
          });
        }
      } else {
        boardSlotWrappers[i].innerHTML = `<div class="board-slot"></div>`;
      }
      state.lastBoardKeys[i] = key;
    }
  }

  const isRit = Boolean(hand && hand.run_it_twice && Array.isArray(hand.board_second) && hand.board_second.length > 0);
  const tableCenterEl = els.boardCards?.parentElement;
  if (tableCenterEl) tableCenterEl.classList.toggle("is-rit", isRit);
  if (els.boardCardsSecond) {
    if (isRit) {
      const ritKey = `${hand.hand_id}:${hand.board_second.join(",")}:${cardStyle}:${fourColor}`;
      if (state.lastSecondBoardKey !== ritKey) {
        state.lastSecondBoardKey = ritKey;
        const cardsHtml = [];
        for (let i = 0; i < 5; i++) {
          const c = hand.board_second[i];
          cardsHtml.push(c ? renderCardSVG(c, { style: cardStyle, fourColor }) : `<div class="board-slot"></div>`);
        }
        els.boardCardsSecond.innerHTML = `<span class="rit-board-tag">Run 2</span>${cardsHtml.join("")}`;
      }
      els.boardCardsSecond.classList.remove("hidden");
    } else {
      state.lastSecondBoardKey = "";
      els.boardCardsSecond.innerHTML = "";
      els.boardCardsSecond.classList.add("hidden");
    }
  }

  if (table.paused) {
    const label = table.admin_frozen ? "FROZEN" : "PAUSED";
    els.statusBanner.textContent = `${label} — ${table.pause_reason || "Waiting for player to return"}`;
    els.statusBanner.classList.remove("is-showdown");
    els.statusBanner.classList.remove("hidden");
  } else if (hand.phase === "HAND_OVER") {
    const winners = (hand.players || []).filter((p) => p.hand_winnings > 0);
    if (hand.showdown && hand.showdown.length > 0) {
      const itemsHtml = winners
        .map((w) => {
          const entry = hand.showdown.find((s) => s.player === w.name);
          const rankPill =
            entry && entry.hand_name
              ? `<span class="showdown-win-rank">${esc(entry.hand_name)}</span>`
              : "";
          return `<span class="showdown-win-item"><strong>${esc(displayNameOf(w.name))}</strong> wins <span class="showdown-win-amt">${esc(fmtTableChip(w.hand_winnings, table))}</span>${rankPill}</span>`;
        })
        .join(`<span class="muted">•</span>`);
      const closingSuffix = table.pending_close
        ? ` <span class="muted">•</span> <strong style="color:var(--gold);">Closing table &amp; refunding chips…</strong>`
        : "";
      els.statusBanner.innerHTML = (itemsHtml || "Showdown complete") + closingSuffix;
      els.statusBanner.classList.add("is-showdown");
    } else {
      const summary = winners
        .map((w) => `${displayNameOf(w.name)} wins ${fmtTableChip(w.hand_winnings, table)} (uncontested)`)
        .join(" • ");
      const closingSuffix = table.pending_close ? " — Closing table & refunding chips…" : "";
      els.statusBanner.textContent = (summary || "Hand complete — dealing next hand...") + closingSuffix;
      els.statusBanner.classList.remove("is-showdown");
    }
    els.statusBanner.classList.remove("hidden");
  } else if (table.pending_close) {
    els.statusBanner.textContent = "⚠ TABLE CLOSING AFTER THIS HAND — All chips will be returned to your wallet";
    els.statusBanner.classList.remove("is-showdown");
    els.statusBanner.classList.remove("hidden");
  } else {
    els.statusBanner.classList.remove("is-showdown");
    els.statusBanner.classList.add("hidden");
  }
}

function getStreetClass(street) {
  const s = String(street || "").toLowerCase();
  if (s === "preflop") return "street-preflop";
  if (s === "flop") return "street-flop";
  if (s === "turn") return "street-turn";
  if (s === "river") return "street-river";
  return "";
}

function getActionClass(action) {
  const a = String(action || "").toLowerCase();
  if (a === "fold") return "act-fold";
  if (a === "check") return "act-check";
  if (a === "call") return "act-call";
  if (a === "bet" || a === "raise" || a === "minraise") return "act-raise";
  if (a === "allin" || a === "all-in") return "act-allin";
  if (a === "post") return "act-post";
  return "";
}

function renderHistoryEntriesHtml(entries, isTournament = false) {
  const streetGroups = [];
  let curGroup = null;
  for (const entry of entries || []) {
    if (!entry || entry[0] === "Hand Id:") continue;
    if (entry[0] === "New Street:") {
      curGroup = { street: entry[1], rows: [] };
      streetGroups.push(curGroup);
      continue;
    }
    if (!curGroup) {
      curGroup = { street: entry[0] || "PreFlop", rows: [] };
      streetGroups.push(curGroup);
    }
    curGroup.rows.push(entry);
  }

  return streetGroups
    .reverse()
    .map((grp) => {
      const sCls = getStreetClass(grp.street);
      const headerHtml = `<div class="history-item street-sep ${sCls}">${esc(grp.street)}</div>`;
      const itemsHtml = grp.rows
        .reverse()
        .map((entry) => {
          if (entry.length === 4) {
            const [, name, action] = entry;
            const aCls = getActionClass(action);
            const safeLabel = esc(displayNameOf(name));
            return `
              <div class="history-item">
                <span class="h-player ${name === state.viewer ? "you" : ""}" title="${safeLabel}">${safeLabel}</span>
                <span class="h-action ${aCls}">${esc(action)}</span>
                <span class="h-amt"></span>
              </div>`;
          }
          if (entry.length >= 5) {
            const [, name, action, amt] = entry;
            const aCls = getActionClass(action);
            const amtHtml = amt
              ? `<span class="h-amt-box">${isTournament ? Number(amt).toLocaleString() : `$${esc(amt)}`}</span>`
              : "";
            const safeLabel = esc(displayNameOf(name));
            return `
              <div class="history-item">
                <span class="h-player ${name === state.viewer ? "you" : ""}" title="${safeLabel}">${safeLabel}</span>
                <span class="h-action ${aCls}">${esc(action)}</span>
                <span class="h-amt">${amtHtml}</span>
              </div>`;
          }
          return "";
        })
        .join("");
      return headerHtml + itemsHtml;
    })
    .join("");
}

function getLastStreetFromHand(ph) {
  let street = "PreFlop";
  for (const row of ph.history || []) {
    if (row && row[0] === "New Street:" && row[1]) {
      street = row[1];
    }
  }
  const boardLen = (ph.board || []).length;
  if (boardLen === 5) return "River";
  if (boardLen === 4) return "Turn";
  if (boardLen === 3) return "Flop";
  return street;
}

function renderHistoryCardBadge(c, fourColor, { small = false, folded = false } = {}) {
  const raw = String(c || "");
  if (!raw) return "";
  const suit = raw.slice(-1);
  const rawRank = raw.slice(0, -1);
  const rank = rawRank === "T" ? "10" : rawRank;
  const suitCls =
    suit === "♥"
      ? "suit-heart"
      : suit === "♦"
      ? "suit-diamond"
      : suit === "♣"
      ? "suit-club"
      : "suit-spade";
  const cls = [
    "hist-card",
    suitCls,
    fourColor ? "four-color" : "",
    small ? "hist-card-sm" : "hist-card-board",
    folded ? "is-folded" : "",
  ]
    .filter(Boolean)
    .join(" ");
  return `<span class="${cls}">${esc(rank)}${esc(suit)}</span>`;
}

function renderPrevHandResultsHtml(players, fourColor = false, isTournament = false) {
  const rows = [...(players || [])].sort((a, b) => {
    if (b.net !== a.net) return b.net - a.net;
    return Number(Boolean(a.folded)) - Number(Boolean(b.folded));
  });

  if (!rows.length) {
    return "";
  }

  const fmtNet = (n) => {
    const num = Number(n || 0);
    if (!isTournament) return fmtSigned(num);
    const abs = Math.abs(num).toLocaleString();
    return num > 0 ? `+${abs}` : num < 0 ? `-${abs}` : "0";
  };

  return `
    <div class="prev-results-box">
      <div class="prev-results-title">Players &amp; Hole Cards</div>
      ${rows
        .map((p) => {
          const cls = p.net > 0 ? "pos" : p.net < 0 ? "neg" : "muted";
          const isYou = p.name === state.viewer;
          const label = displayNameOf(p.name);
          const cardsHtml =
            p.cards && p.cards.length
              ? `<span class="prev-hole-cards">${p.cards
                  .map((c) => renderHistoryCardBadge(c, fourColor, { small: true, folded: Boolean(p.folded) }))
                  .join("")}</span>`
              : `<span class="muted">—</span>`;
          return `
            <div class="prev-result-row">
              <span class="r-name ${isYou ? "you" : ""}${p.folded ? " is-folded" : ""}">${esc(label)}</span>
              ${cardsHtml}
              <span class="r-net ${cls}">${fmtNet(p.net)}</span>
            </div>`;
        })
        .join("")}
    </div>`;
}

function renderHistoryBoardHtml(board, fourColor) {
  if (!board || !board.length) return "";
  const cards = board
    .map((c) => renderHistoryCardBadge(c, fourColor, { small: false }))
    .join("");
  return `<div class="prev-board-line">${cards}</div>`;
}

function renderHistoryAndSeatPanel(table) {
  const hand = table.hand;
  const handId = hand ? hand.hand_id : null;
  const fourColor = Boolean(table.four_color);
  els.sidebarTableTitle.textContent = `${table.table_name} (${table.blinds})`;
  const liveHistoryUrl = withTokenUrl(`/table-history/${encodeURIComponent(table.table_id)}`);
  els.btnLiveHistory.href = liveHistoryUrl;
  if (els.btnPopupLiveHistory) els.btnPopupLiveHistory.href = liveHistoryUrl;
  const handNumText = `#${table.hand_number || 0}`;
  els.handBadge.textContent = handNumText;
  if (els.historyPopupHand) els.historyPopupHand.textContent = handNumText;
  const curStreet = hand ? hand.street : "—";
  els.streetBadge.textContent = curStreet;
  els.streetBadge.className = `pill pill-muted street-pill ${getStreetClass(curStreet)}`;

  const history = hand?.history || [];
  const prevHands = (table.recent_hands || []).filter((h) => h.hand_id !== handId).slice(-20);
  const historyKey = `${table.table_id}:${handId}:${history.length}:${prevHands.length}:${prevHands[prevHands.length - 1]?.hand_id || ""}:${fourColor}`;

  if (historyKey !== state.lastHistoryKey) {
    const wasNearTop = els.historyLog.scrollTop < 48;
    state.lastHistoryKey = historyKey;

    let html = "";

    // Current live hand collapsed by default in its own highlighted card so it never shifts size
    const isTournTable = table.game_type === "tournament";
    if (history.length > 0) {
      const actionCount = history.filter(
        (row) => Array.isArray(row) && row[0] !== "Hand Id:" && row[0] !== "New Street:"
      ).length;
      html += `
        <details class="live-hand-card" data-live-hand="1" ${state.liveHandExpanded ? "open" : ""}>
          <summary class="live-hand-head">
            <span class="live-hand-head-left">
              <span class="prev-caret">▸</span>
              <span class="live-hand-pill"><span class="live-hand-dot"></span>LIVE</span>
              <span class="live-hand-title">Hand #${table.hand_number || 0}</span>
            </span>
            <span class="live-hand-meta">${actionCount} ${actionCount === 1 ? "act" : "acts"}</span>
          </summary>
          <div class="live-hand-body">
            ${renderHistoryEntriesHtml(history, isTournTable)}
          </div>
        </details>`;
    }

    // Up to 20 previous completed hands newest-first below a clear divider
    if (prevHands.length > 0) {
      html += `<div class="prev-hands-section-divider"><span>Previous Hands</span></div>`;
      html += [...prevHands]
        .reverse()
        .map((ph) => {
          const isOpen = state.expandedPrevHands.has(ph.hand_id);
          const lastStreet = getLastStreetFromHand(ph);
          const board = ph.board || [];
          const potAmt =
            ph.pot_total || (ph.players || []).reduce((s, p) => s + (p.won || 0), 0);
          const boardHtml = renderHistoryBoardHtml(board, fourColor);
          return `
            <details class="prev-hand-group" data-prev-hand="${ph.hand_id}" ${isOpen ? "open" : ""}>
              <summary>
                <div class="prev-summary-top">
                  <span class="prev-summary-left">
                    <span class="prev-caret">▸</span>
                    <span>Hand #${ph.hand_number}</span>
                    <span class="prev-street-tag ${getStreetClass(lastStreet)}">${lastStreet}</span>
                  </span>
                  <span class="prev-pot">${isTournTable ? potAmt.toLocaleString() : fmtMoney(potAmt)}</span>
                </div>
                ${boardHtml}
              </summary>
              <div class="prev-hand-body">
                ${renderPrevHandResultsHtml(ph.players, fourColor, isTournTable)}
                ${renderHistoryEntriesHtml(ph.history, isTournTable)}
              </div>
            </details>`;
        })
        .join("");
    }

    if (!html) {
      html = `<div class="muted" style="font-size:12px;">Waiting for next hand...</div>`;
    }

    els.historyLog.innerHTML = html;
    const liveDet = els.historyLog.querySelector("details[data-live-hand]");
    if (liveDet) {
      liveDet.addEventListener("toggle", () => {
        state.liveHandExpanded = liveDet.open;
      });
    }
    els.historyLog.querySelectorAll("details[data-prev-hand]").forEach((det) => {
      det.addEventListener("toggle", () => {
        const hid = det.dataset.prevHand;
        if (det.open) state.expandedPrevHands.add(hid);
        else state.expandedPrevHands.delete(hid);
      });
    });

    if (wasNearTop) {
      els.historyLog.scrollTop = 0;
    }
  }

  // Seat panel (Take Seat / Add Chips / Leave Table)
  const wallet = state.room?.bankroll?.balance ?? 0;
  const mySeat =
    (table.hand?.players || []).find((p) => p.name === state.viewer) ||
    (table.seats || []).find((s) => s.name === state.viewer) ||
    null;
  const myStack = table.sitting_out
    ? Number(table.sit_out_stack || 0)
    : mySeat
    ? Number(mySeat.stack || 0)
    : 0;
  const pendingTopUp = Number(table.pending_top_up || 0);
  const maxAdd = Math.min(wallet, Math.max(0, (table.max_buy_in || 0) - myStack - pendingTopUp));
  const seatKey = JSON.stringify({
    tid: table.table_id,
    paused: Boolean(table.paused),
    isSim: Boolean(table.is_simulation),
    simFinished: Boolean(table.simulation_finished),
    seated: table.human_seated,
    humanAbsent: Boolean(table.human_absent),
    tournStatus: table.tournament?.status || null,
    sittingOut: Boolean(table.sitting_out),
    pendingSitOut: Boolean(table.pending_sit_out),
    pendingReturn: Boolean(table.pending_return),
    sitOutUntil: table.sit_out_until ? Math.floor(table.sit_out_until) : null,
    pendingIn: table.pending_sit_in,
    pendingTopUp,
    pendingOut: table.pending_leave,
    ritPref: Boolean(table.run_it_twice_pref),
    maxAdd,
    wallet,
  });
  if (seatKey === state.lastSeatPanelKey) return;
  if (document.activeElement && document.activeElement.id === "topup-input") return;
  state.lastSeatPanelKey = seatKey;

  if (state._sitOutTimerId) {
    clearInterval(state._sitOutTimerId);
    state._sitOutTimerId = null;
  }
  if (state._seatSitOutTickId) {
    clearInterval(state._seatSitOutTickId);
    state._seatSitOutTickId = null;
  }

  if (table.is_simulation) {
    if (els.sitoutFloatingBanner) els.sitoutFloatingBanner.classList.add("hidden");
    const done = Boolean(table.simulation_finished);
    els.seatPanel.innerHTML = `
      <div class="${done ? "pos" : "muted"}" style="font-size:12px; font-weight:${done ? "700" : "400"};">
        ${done ? "Simulation complete — replay or close this table?" : "Simulation running (ephemeral, fake players)…"}
      </div>
      <div style="display:flex; gap:6px; margin-top:4px;">
        ${done ? `<button id="btn-sim-replay" class="btn btn-primary btn-sm" style="flex:1;">▶ Replay</button>` : ""}
        <button id="btn-sim-close" class="btn btn-danger btn-sm" style="flex:1;">✕ Close Table</button>
      </div>
    `;
    const btnReplay = document.getElementById("btn-sim-replay");
    if (btnReplay) {
      btnReplay.onclick = () =>
        sendMsg({ type: "REPLAY_SIMULATION", table_id: table.table_id });
    }
    const btnClose = document.getElementById("btn-sim-close");
    if (btnClose) {
      btnClose.onclick = () =>
        sendMsg({ type: "CLOSE_SIMULATION", table_id: table.table_id });
    }
  } else if (table.human_seated) {
    if (els.sitoutFloatingBanner && (!table.human_seated || !table.sitting_out)) {
      els.sitoutFloatingBanner.classList.add("hidden");
    }
    if (table.pending_leave) {
      els.seatPanel.innerHTML = `
        <div class="muted">Leaving after this hand — your chips will return to your wallet.</div>
      `;
    } else if (table.sitting_out) {
      const untilMs = table.sit_out_until ? table.sit_out_until * 1000 : 0;
      const fmtRem = () => {
        const rem = Math.max(0, Math.ceil((untilMs - Date.now()) / 1000));
        const m = Math.floor(rem / 60);
        const s = rem % 60;
        return `${m}:${String(s).padStart(2, "0")}`;
      };
      els.seatPanel.innerHTML = `
        <div style="font-size:12px; color:var(--gold); font-weight:700;">
          Sitting Out ${table.pending_return ? "(Returning next hand…)" : `— <span id="sitout-countdown">${fmtRem()}</span> left`}
        </div>
        <div class="muted" style="font-size:11px;">Seat &amp; <strong>${fmtMoney(myStack)}</strong> held while game continues.</div>
        <div style="display:flex; gap:6px; margin-top:4px;">
          <button id="btn-sit-back" class="btn btn-primary btn-sm" style="flex:1;" ${table.pending_return ? "disabled" : ""}>${table.pending_return ? "Returning…" : "I'm Back"}</button>
          <button id="btn-leave-table" class="btn btn-danger btn-sm">Leave</button>
        </div>
      `;
      if (!table.pending_return && !table.paused && untilMs > 0) {
        state._sitOutTimerId = setInterval(() => {
          const el = document.getElementById("sitout-countdown");
          const bannerEl = document.getElementById("sitout-banner-cd");
          const txt = fmtRem();
          if (el) el.textContent = txt;
          if (bannerEl) bannerEl.textContent = txt;
          if (!el && !bannerEl) {
            clearInterval(state._sitOutTimerId);
            state._sitOutTimerId = null;
          }
        }, 1000);
      }
      if (els.sitoutFloatingBanner) {
        els.sitoutFloatingBanner.classList.remove("hidden");
        els.sitoutFloatingBanner.innerHTML = table.pending_return
          ? `<span>Returning to the table on the next hand…</span>`
          : `<span>Sitting Out &bull; Seat held for <strong id="sitout-banner-cd">${fmtRem()}</strong></span>
             <button type="button" id="btn-banner-sit-back" class="btn btn-primary btn-xs">I'm Back</button>`;
        const bannerBtn = document.getElementById("btn-banner-sit-back");
        if (bannerBtn) {
          bannerBtn.onclick = () => sendMsg({ type: "SIT_BACK_IN", table_id: table.table_id });
        }
      }
      const btnBack = document.getElementById("btn-sit-back");
      if (btnBack) {
        btnBack.onclick = () => sendMsg({ type: "SIT_BACK_IN", table_id: table.table_id });
      }
      document.getElementById("btn-leave-table").onclick = () => {
        sendMsg({ type: "LEAVE_TABLE", table_id: table.table_id });
      };
    } else {
      const suggestedAdd = Math.min(
        maxAdd,
        Math.max(50, (table.default_buy_in || 0) - myStack - pendingTopUp) || maxAdd
      );
      const topUpNotice =
        pendingTopUp > 0
          ? `<div class="pos" style="font-size:12px;">+${fmtMoney(pendingTopUp)} queued for next hand</div>`
          : "";
      const sitOutNotice = table.pending_sit_out
        ? `<div style="font-size:11.5px; color:var(--gold);">Sitting out after this hand (held 10 min).</div>`
        : "";
      const isTournSeat = table.game_type === "tournament";
      const isTournRegistering = isTournSeat && table.tournament?.status === "registering";
      const isTournAbsent = isTournSeat && Boolean(table.human_absent);
      if (els.sitoutFloatingBanner) {
        els.sitoutFloatingBanner.classList.add("hidden");
      }
      const topUpControls = isTournSeat
        ? isTournAbsent
          ? `<div style="font-size:11.5px; color:var(--gold); font-weight:700;">Absent — blinds are posted and turns passively Check/Fold.</div>`
          : `<div class="muted" style="font-size:11px;">Tournament chips (no sit-out or top-ups). Use Absent to passively Check/Fold.</div>`
        : maxAdd > 0
        ? `
            <div class="muted" style="font-size:11px;">Add chips next hand (up to ${fmtMoney(maxAdd)})</div>
            <div class="buyin-row">
              <input id="topup-input" class="buyin-input" type="number"
                     min="1" max="${maxAdd}" step="50" value="${suggestedAdd}" />
              <button id="btn-add-chips" class="btn btn-primary btn-sm">+ Add</button>
            </div>
          `
        : `<div class="muted" style="font-size:11px;">${
            wallet <= 0 ? "Wallet empty — cannot add chips." : `At table max (${fmtMoney(table.max_buy_in)}).`
          }</div>`;
      const actionRowHtml = isTournSeat
        ? isTournRegistering
          ? `<button id="btn-leave-table" class="btn btn-danger btn-sm" style="flex:1;">Unregister (Refund)</button>`
          : isTournAbsent
          ? `<button id="btn-absent-toggle" class="btn btn-primary btn-sm" style="flex:1;">I'm Back</button>`
          : `<button id="btn-absent-toggle" class="btn btn-ghost btn-sm" style="flex:1;" title="Passively Check or Fold turns while blinds continue to post">Absent</button>`
        : `${
            table.pending_sit_out
              ? `<button id="btn-cancel-sitout" class="btn btn-ghost btn-sm" style="flex:1;">Cancel Sit Out</button>`
              : `<button id="btn-sit-out" class="btn btn-ghost btn-sm" style="flex:1;" title="Sit out for up to 10 minutes while keeping your seat">Sit Out</button>`
          }
          <button id="btn-leave-table" class="btn btn-danger btn-sm">Leave</button>`;
      const ritToggleHtml = !isTournSeat
        ? `<label class="toggle-label" style="font-size:11.5px; margin-top:2px;" title="When all-in before the river, deal two boards and split the pot 50/50 (requires all all-in humans to opt in; bots auto-agree)">
            <input type="checkbox" id="chk-run-it-twice" ${table.run_it_twice_pref ? "checked" : ""} />
            <span>Run It Twice (All-In)</span>
          </label>`
        : "";
      els.seatPanel.innerHTML = `
        <div class="muted">${isTournSeat ? `Registered (${fmtMoney(table.human_buy_in)} entry).` : `Seated with buy-in <strong>${fmtMoney(table.human_buy_in)}</strong>.`}</div>
        ${isTournSeat ? "" : sitOutNotice}
        ${isTournSeat ? "" : topUpNotice}
        ${topUpControls}
        ${ritToggleHtml}
        <div style="display:flex; gap:6px; margin-top:2px;">
          ${actionRowHtml}
        </div>
      `;
      const chkRit = document.getElementById("chk-run-it-twice");
      if (chkRit) {
        chkRit.onchange = () =>
          sendMsg({ type: "SET_RUN_IT_TWICE", table_id: table.table_id, enabled: chkRit.checked });
      }
      const btnAdd = document.getElementById("btn-add-chips");
      if (btnAdd) {
        btnAdd.onclick = () => {
          const amt = Number(document.getElementById("topup-input").value);
          sendMsg({ type: "ADD_CHIPS", table_id: table.table_id, amount: amt });
        };
      }
      const btnSitOut = document.getElementById("btn-sit-out");
      if (btnSitOut) {
        btnSitOut.onclick = () => sendMsg({ type: "SIT_OUT", table_id: table.table_id });
      }
      const btnCancelSitOut = document.getElementById("btn-cancel-sitout");
      if (btnCancelSitOut) {
        btnCancelSitOut.onclick = () => sendMsg({ type: "SIT_BACK_IN", table_id: table.table_id });
      }
      const btnAbsentToggle = document.getElementById("btn-absent-toggle");
      if (btnAbsentToggle) {
        btnAbsentToggle.onclick = () =>
          sendMsg({ type: "SET_ABSENT", table_id: table.table_id, absent: !isTournAbsent });
      }
      const btnLeave = document.getElementById("btn-leave-table");
      if (btnLeave) {
        btnLeave.onclick = () => {
          sendMsg({ type: "LEAVE_TABLE", table_id: table.table_id });
        };
      }
    }
  } else if (table.pending_sit_in !== null) {
    if (els.sitoutFloatingBanner) els.sitoutFloatingBanner.classList.add("hidden");
    els.seatPanel.innerHTML = `
      <div class="muted">Queued with <strong>${fmtMoney(table.pending_sit_in)}</strong> — joining next hand.</div>
      <button id="btn-cancel-sit" class="btn btn-ghost btn-sm">Cancel & Refund</button>
    `;
    document.getElementById("btn-cancel-sit").onclick = () => {
      sendMsg({ type: "LEAVE_TABLE", table_id: table.table_id });
    };
  } else {
    if (els.sitoutFloatingBanner) els.sitoutFloatingBanner.classList.add("hidden");
    const isTourn = table.game_type === "tournament" && table.tournament;
    if (isTourn) {
      const tInfo = table.tournament;
      const buyIn = tInfo.buy_in || 0;
      const canAfford = wallet >= buyIn;
      const closed = tInfo.status !== "registering";
      const statusMsg =
        tInfo.status === "finished"
          ? `Tournament finished — ${esc(tInfo.winner || "")} won!`
          : closed
          ? `Tournament is full and already running.`
          : `Entry: <strong>${fmtMoney(buyIn)}</strong> &rarr; <strong>${Number(tInfo.starting_chips || 5000).toLocaleString()}</strong> chips (${tInfo.players_remaining}/${tInfo.required_players || table.max_seats} registered)`;
      els.seatPanel.innerHTML = `
        <div class="muted" style="font-size:12px;">${statusMsg}</div>
        ${
          !closed
            ? `<button id="btn-sit-in" class="btn btn-primary btn-sm" ${canAfford ? "" : "disabled"}>Register (${fmtMoney(buyIn)})</button>`
            : ""
        }
        ${!closed && !canAfford ? `<div class="neg">Insufficient wallet balance.</div>` : ""}
      `;
      const btnSit = document.getElementById("btn-sit-in");
      if (btnSit && canAfford && !closed) {
        btnSit.onclick = () => {
          sendMsg({ type: "SIT_IN", table_id: table.table_id, buy_in: buyIn });
        };
      }
    } else {
      const maxAffordable = Math.min(table.max_buy_in, wallet);
      const prefBb = state.room?.settings?.default_buyin_bb ?? 100;
      const bbMatch = String(table.blinds || "").match(/\/\$(\d+)/);
      const bbVal = bbMatch ? Number(bbMatch[1]) : 20;
      const desiredByPref = prefBb === 0 ? table.max_buy_in : bbVal * prefBb;
      const defaultVal = Math.max(
        table.min_buy_in,
        Math.min(desiredByPref || table.default_buy_in, maxAffordable)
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
}

/* ==================== ACTION DOCK & BET INPUT UX ==================== */

function getHeroCurbet(table, turn) {
  const me = (table?.hand?.players || []).find((p) => p.name === state.viewer);
  if (me && typeof me.curbet === "number") return me.curbet;
  if (turn && typeof turn.prev_highest === "number" && typeof turn.to_call === "number") {
    return Math.max(0, turn.prev_highest - turn.to_call);
  }
  return 0;
}

function getDefaultAction(turn, table = null) {
  if (!turn) return null;
  const tbl = table || state.tableStates[state.selectedTab];
  const heroCurbet = getHeroCurbet(tbl, turn);
  const maxTotal = heroCurbet + (turn.max_bet_add || 0);
  const val = Number(els.betInput.value);
  const increased =
    state.betAmountModified && Number.isFinite(val) && val > state.turnDefaultAmount;

  if (increased) {
    if (val >= maxTotal && turn.options.includes("AllIn")) {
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
  const heroCurbet = getHeroCurbet(table, turn);
  const defaultAct = getDefaultAction(turn, table);
  const rawAmt = Math.max(0, Math.trunc(Number(els.betInput.value) || 0));
  els.actionButtons.querySelectorAll("button[data-action]").forEach((btn) => {
    const act = btn.dataset.action;
    btn.classList.toggle("btn-default-action", act === defaultAct);
    if (act === "Bet" || act === "Raise") {
      const minLegalTotal = act === "Bet" ? turn.min_bet : heroCurbet + turn.min_raise_add;
      const effAmt = rawAmt >= minLegalTotal ? rawAmt : minLegalTotal;
      const lbl = btn.querySelector(".btn-act-label");
      if (lbl) {
        lbl.textContent = `${act} ${fmtTableChip(effAmt, table)}`;
      }
    }
  });
}

let actionSubmitLockTimer = null;

function submitPlayerAction(action, turn) {
  if (!turn || state.selectedTab === "bankroll") return;
  const table = state.tableStates[state.selectedTab];
  const heroCurbet = getHeroCurbet(table, turn);
  let amount = null;
  if (action === "Bet" || action === "Raise") {
    const minLegalTotal = action === "Bet" ? turn.min_bet : heroCurbet + turn.min_raise_add;
    const rawTotal = Math.trunc(Number(els.betInput.value));
    const targetTotal =
      !Number.isFinite(rawTotal) || rawTotal < minLegalTotal ? minLegalTotal : rawTotal;
    amount = action === "Raise" ? targetTotal - heroCurbet : targetTotal;
  }
  // Prevent accidental double-submits under network latency
  const btns = els.actionButtons ? [...els.actionButtons.querySelectorAll("button[data-action]")] : [];
  if (btns.some((b) => b.dataset.submitting === "1")) return;
  btns.forEach((b) => {
    b.disabled = true;
    b.dataset.submitting = "1";
    if (b.dataset.action === action) b.classList.add("is-submitting");
  });
  clearTimeout(actionSubmitLockTimer);
  actionSubmitLockTimer = setTimeout(() => {
    btns.forEach((b) => {
      b.disabled = false;
      delete b.dataset.submitting;
      b.classList.remove("is-submitting");
    });
  }, 1500);
  sendMsg({ type: "ACTION", table_id: state.selectedTab, action, amount });
}

// Logarithmic bet slider mapping (0..1000 -> [min, max]): fine control at low/mid bets
const SLIDER_STEPS = 1000;
const SLIDER_LOG_K = 18;
const SLIDER_LOG_DENOM = Math.log(1 + SLIDER_LOG_K);

function sliderPosToAmount(pos, minVal, maxVal, step = 10) {
  const span = Math.max(0, maxVal - minVal);
  if (span === 0) return minVal;
  const t = Math.max(0, Math.min(1, Number(pos) / SLIDER_STEPS));
  if (t <= 0) return minVal;
  if (t >= 1) return maxVal;
  const norm = (Math.exp(t * SLIDER_LOG_DENOM) - 1) / SLIDER_LOG_K;
  const raw = minVal + span * norm;
  const rounded = Math.round(raw / step) * step;
  return Math.max(minVal, Math.min(maxVal, rounded));
}

function amountToSliderPos(amount, minVal, maxVal) {
  const span = Math.max(0, maxVal - minVal);
  if (span === 0) return 0;
  const norm = Math.max(0, Math.min(1, (Number(amount) - minVal) / span));
  const t = Math.log(1 + SLIDER_LOG_K * norm) / SLIDER_LOG_DENOM;
  return Math.round(t * SLIDER_STEPS);
}

function syncBetControls(turn, table = null) {
  const tbl = table || state.tableStates[state.selectedTab];
  const heroCurbet = getHeroCurbet(tbl, turn);
  const hasBetOrRaise = turn.options.includes("Bet") || turn.options.includes("Raise");
  if (!hasBetOrRaise) {
    els.betControls.classList.add("hidden");
    state.turnDefaultAmount = heroCurbet + (turn.to_call || 0);
    state.betAmountModified = false;
    state.betTypedInTurn = false;
    return;
  }

  const defaultVal = heroCurbet + (turn.to_call || 0);
  const maxVal = heroCurbet + turn.max_bet_add;

  state.turnDefaultAmount = defaultVal;
  state.betAmountModified = false;
  state.betTypedInTurn = false;

  els.betControls.classList.remove("hidden");
  els.betSlider.min = "0";
  els.betSlider.max = String(SLIDER_STEPS);
  els.betSlider.step = "1";
  els.betSlider.dataset.minAmt = String(defaultVal);
  els.betSlider.dataset.maxAmt = String(maxVal);
  const betStep = Math.max(1, Math.min(10, Number(tbl?.small_blind || 10)));
  if (els.betCurrencyPrefix) {
    els.betCurrencyPrefix.classList.toggle("hidden", tbl?.game_type === "tournament");
  }
  els.betInput.min = String(defaultVal);
  els.betInput.max = String(maxVal);
  els.betInput.step = String(betStep);
  els.betSlider.value = String(amountToSliderPos(defaultVal, defaultVal, maxVal));
  els.betInput.value = String(defaultVal);

  if (state.room?.settings?.auto_focus_bet !== false) {
    requestAnimationFrame(() => {
      els.betInput.focus({ preventScroll: true });
      els.betInput.select();
    });
  }
}

function getPreActionContext(table) {
  const hand = table?.hand;
  const turn = hand?.turn || null;
  const meInHand = (hand?.players || []).find((p) => p.name === state.viewer);
  const canPreAct = Boolean(
    table &&
      table.human_seated &&
      !table.sitting_out &&
      hand &&
      hand.phase === "WAITING_FOR_ACTION" &&
      meInHand &&
      !meInHand.folded &&
      !meInHand.all_in &&
      turn &&
      turn.player !== state.viewer
  );
  const streetHighest = Math.max(
    0,
    ...(hand?.players || []).map((p) => (typeof p.curbet === "number" ? p.curbet : 0))
  );
  const myCurbet = typeof meInHand?.curbet === "number" ? meInHand.curbet : 0;
  const myStack = typeof meInHand?.stack === "number" ? meInHand.stack : 0;
  const facingToCall = Math.max(0, Math.min(myStack, streetHighest - myCurbet));
  return { hand, turn, meInHand, canPreAct, facingToCall, myStack };
}

function pruneStalePreAction(table) {
  if (!table) return;
  const tid = table.table_id;
  const existingPre = state.preActions.get(tid);
  if (!existingPre) return;
  const { hand, facingToCall } = getPreActionContext(table);
  if (
    !hand ||
    hand.phase === "HAND_OVER" ||
    existingPre.handId !== hand.hand_id ||
    existingPre.street !== hand.street
  ) {
    state.preActions.delete(tid);
    return;
  }
  if (existingPre.type === "check" && facingToCall > 0) {
    state.preActions.delete(tid);
  } else if (
    existingPre.type === "call_exact" &&
    (facingToCall === 0 || facingToCall > (existingPre.amount || 0))
  ) {
    state.preActions.delete(tid);
  }
}

function maybeExecutePreAction(table) {
  const hand = table?.hand;
  const turn = hand?.turn;
  if (!table || !hand || !turn || turn.player !== state.viewer || hand.phase !== "WAITING_FOR_ACTION") {
    pruneStalePreAction(table);
    return false;
  }
  const queued = state.preActions.get(table.table_id);
  if (!queued) return false;
  state.preActions.delete(table.table_id);
  if (queued.handId !== hand.hand_id || queued.street !== hand.street) return false;

  const opts = turn.options || [];
  let act = null;
  if (queued.type === "fold") {
    act = opts.includes("Fold") ? "Fold" : null;
  } else if (queued.type === "check_fold") {
    act = opts.includes("Check") ? "Check" : opts.includes("Fold") ? "Fold" : null;
  } else if (queued.type === "check") {
    act = opts.includes("Check") ? "Check" : null;
  } else if (queued.type === "call_exact") {
    if ((turn.to_call || 0) <= (queued.amount || 0)) {
      act = opts.includes("Check")
        ? "Check"
        : opts.includes("Call")
        ? "Call"
        : opts.includes("AllIn")
        ? "AllIn"
        : null;
    }
  } else if (queued.type === "call_any") {
    act = opts.includes("Check")
      ? "Check"
      : opts.includes("Call")
      ? "Call"
      : opts.includes("AllIn")
      ? "AllIn"
      : null;
  }
  if (act) {
    sendMsg({ type: "ACTION", table_id: table.table_id, action: act, amount: null });
    return true;
  }
  return false;
}

function togglePreAction(table, type, amount = 0) {
  const tid = table.table_id;
  const hand = table.hand;
  if (!hand) return;
  const cur = state.preActions.get(tid);
  if (cur && cur.type === type && cur.handId === hand.hand_id && cur.street === hand.street) {
    state.preActions.delete(tid);
  } else {
    state.preActions.set(tid, {
      type,
      amount,
      handId: hand.hand_id,
      street: hand.street,
    });
  }
  state.lastActionKey = "";
  renderActionDock(table);
}

function renderActionDock(table) {
  const tid = table.table_id;

  // Execute queued pre-action immediately when hero's turn arrives (or prune if stale)
  if (maybeExecutePreAction(table)) {
    state.lastActionKey = "";
    return;
  }

  const { hand, turn, meInHand, canPreAct, facingToCall, myStack } = getPreActionContext(table);
  const isHeroAggressor = Boolean(
    table.human_seated &&
      !table.sitting_out &&
      hand &&
      meInHand &&
      !meInHand.folded &&
      ((hand.phase === "WAITING_FOR_ACTION" &&
        (hand.history || []).some(
          (row) =>
            Array.isArray(row) &&
            row.length >= 3 &&
            row[1] === state.viewer &&
            (row[2] === "Bet" || row[2] === "Raise" || row[2] === "MinRaise" || row[2] === "AllIn")
        )) ||
        (hand.phase === "HAND_OVER" && hand.over && meInHand.hand_winnings > 0))
  );
  const showCardsChecked = Boolean(
    hand && Array.isArray(hand.voluntary_show_players) && hand.voluntary_show_players.includes(state.viewer)
  );
  const activePre = state.preActions.get(tid);
  const activePreType = activePre?.type || "";
  const activePreAmount = activePre?.amount || 0;

  const actionKey = JSON.stringify({
    tid,
    seated: table.human_seated,
    sittingOut: table.sitting_out,
    pendingIn: table.pending_sit_in,
    handId: hand?.hand_id || null,
    street: hand?.street || null,
    phase: hand?.phase || null,
    player: turn?.player || null,
    options: turn?.options || null,
    toCall: turn?.to_call || 0,
    minBet: turn?.min_bet || 0,
    minRaise: turn?.min_raise_add || 0,
    maxBet: turn?.max_bet_add || 0,
    canPreAct,
    facingToCall,
    isHeroAggressor,
    showCardsChecked,
    activePreType,
    activePreAmount,
    bbMode: state.displayInBB,
    shortcutsOpen: state.shortcutsOpen,
    timeBank: Math.ceil(Number(table.time_bank ?? 0)),
    paused: Boolean(table.paused),
  });

  // Left bottom bar: table specs + $/BB toggle + keyboard shortcuts (?)
  const isTournDock = table.game_type === "tournament" && table.tournament;
  const specsText = isTournDock
    ? `Tournament &bull; Lvl ${table.tournament.blind_level} (${table.blinds}) &bull; Prize ${fmtMoney(table.tournament.prize_pool)} &bull; ${table.tournament.players_remaining}/${table.tournament.total_entrants} Left`
    : `Cash &bull; No Limit &bull; Blinds ${table.blinds} &bull; ${table.max_seats || 6}-Max`;
  const chipUnitLabel = state.displayInBB ? "BB" : isTournDock ? "CHIPS" : "$";
  const specsHtml = `
    <span class="table-specs-pill">${specsText}</span>
    <button type="button" id="btn-toggle-bb-mode" class="btn btn-ghost btn-xs dock-util-btn${state.displayInBB ? " is-active" : ""}" title="Toggle chip display between ${isTournDock ? "Chips" : "Dollars ($)"} and Big Blinds (BB)">${chipUnitLabel}</button>
    <div class="shortcuts-wrap">
      <button type="button" id="btn-shortcuts-help" class="btn btn-ghost btn-xs dock-util-btn${state.shortcutsOpen ? " is-active" : ""}" title="Keyboard shortcuts" aria-haspopup="true" aria-expanded="${state.shortcutsOpen}">?</button>
      <div class="shortcuts-popover${state.shortcutsOpen ? "" : " hidden"}">
        <div class="shortcuts-title">Action Shortcuts</div>
        <div class="shortcut-row"><span class="kbd">F</span><span>Fold</span></div>
        <div class="shortcut-row"><span class="kbd">C</span><span>Check / Call</span></div>
        <div class="shortcut-row"><span class="kbd">X</span><span>Check</span></div>
        <div class="shortcut-row"><span class="kbd">B</span><span>Bet</span></div>
        <div class="shortcut-row"><span class="kbd">R</span><span>Raise</span></div>
        <div class="shortcut-row"><span class="kbd">A</span><span>All-In</span></div>
        <div class="shortcut-row"><span class="kbd">↵</span><span>Default action</span></div>
      </div>
    </div>`;

  if (actionKey === state.lastActionKey) return;
  state.lastActionKey = actionKey;

  if (!table.human_seated && table.pending_sit_in !== null) {
    els.heroInfo.innerHTML = `${specsHtml}<span class="muted">Joining next hand</span>`;
  } else {
    els.heroInfo.innerHTML = specsHtml;
  }

  const bbBtn = document.getElementById("btn-toggle-bb-mode");
  if (bbBtn) {
    bbBtn.addEventListener("click", () => {
      state.displayInBB = !state.displayInBB;
      localStorage.setItem("poker_display_bb", state.displayInBB ? "1" : "0");
      state.lastPotsKey = "";
      state.lastActionKey = "";
      renderActiveTable();
    });
  }
  const helpBtn = document.getElementById("btn-shortcuts-help");
  if (helpBtn) {
    helpBtn.addEventListener("click", (e) => {
      e.stopPropagation();
      state.shortcutsOpen = !state.shortcutsOpen;
      state.lastActionKey = "";
      renderActionDock(table);
    });
  }

  if (!table.human_seated) {
    els.betControls.classList.add("hidden");
    if (table.pending_sit_in !== null) {
      els.actionButtons.innerHTML = `<span class="muted">Joining next hand...</span>`;
    } else {
      els.actionButtons.innerHTML = "";
    }
    return;
  }

  if (!hand || hand.phase === "HAND_OVER" || !turn || turn.player !== state.viewer) {
    els.betControls.classList.add("hidden");
    const parts = [];
    if (canPreAct) {
      const preOpts =
        facingToCall > 0
          ? [
              { type: "fold", label: "Fold", kbd: "F", cls: "btn-fold", amount: 0 },
              {
                type: "call_exact",
                label:
                  facingToCall >= myStack
                    ? `All-In ${fmtTableChip(facingToCall, table)}`
                    : `Call ${fmtTableChip(facingToCall, table)}`,
                kbd: "C",
                cls: facingToCall >= myStack ? "btn-allin" : "btn-call",
                amount: facingToCall,
              },
              { type: "call_any", label: "Call Any", kbd: "", cls: "btn-call", amount: 0 },
            ]
          : [
              { type: "check_fold", label: "Check / Fold", kbd: "F", cls: "btn-fold", amount: 0 },
              { type: "check", label: "Check", kbd: "X", cls: "btn-check", amount: 0 },
              { type: "call_any", label: "Call Any", kbd: "C", cls: "btn-call", amount: 0 },
            ];
      parts.push(
        ...preOpts.map(
          (o) => `
          <button type="button" class="btn ${o.cls} btn-preselect${activePreType === o.type ? " is-selected" : ""}" data-preact="${o.type}" data-preamt="${o.amount}">
            ${o.kbd ? `<span class="kbd">${o.kbd}</span>` : ""}
            <span class="btn-act-label">${activePreType === o.type ? "✓ " : ""}${o.label}</span>
          </button>`
        )
      );
    }
    if (isHeroAggressor) {
      parts.push(`
        <button type="button" class="btn btn-preact${showCardsChecked ? " is-selected" : ""}" id="btn-show-cards-toggle" title="Reveal your hole cards to the table even if opponents fold">
          <span class="preact-box">${showCardsChecked ? "✓" : ""}</span>
          <span>Show Cards</span>
        </button>`);
    }
    if (parts.length > 0) {
      els.actionButtons.innerHTML = `<div class="pre-actions-bar">${parts.join("")}</div>`;
      els.actionButtons.querySelectorAll("button[data-preact]").forEach((btn) => {
        btn.addEventListener("click", () => {
          const t = btn.dataset.preact;
          const amt = Number(btn.dataset.preamt || 0);
          togglePreAction(table, t, amt);
        });
      });
      const showBtn = document.getElementById("btn-show-cards-toggle");
      if (showBtn) {
        showBtn.addEventListener("click", () => {
          sendMsg({ type: "SET_SHOW_CARDS", table_id: tid, show: !showCardsChecked });
        });
      }
    } else {
      els.actionButtons.innerHTML = "";
    }
    return;
  }

  syncBetControls(turn, table);
  const heroCurbet = getHeroCurbet(table, turn);

  const btnStyle = {
    Fold: "btn-fold",
    Check: "btn-check",
    Call: "btn-call",
    Bet: "btn-bet",
    Raise: "btn-raise",
    AllIn: "btn-allin",
  };

  const timeBankSec = Math.max(0, Math.ceil(Number(table.time_bank ?? 0)));
  const timeBankHtml =
    timeBankSec > 0 && table.turn_timer && !table.paused
      ? `<button type="button" class="btn btn-ghost" id="btn-use-time-bank" title="Add +15s from your reserve Time Bank (${timeBankSec}s left)" style="border-color:rgba(229,193,108,0.55); color:var(--gold);">
          ⏱ +${Math.min(15, timeBankSec)}s <span class="muted" style="font-size:10.5px;">(${timeBankSec}s)</span>
        </button>`
      : "";

  els.actionButtons.innerHTML =
    turn.options
      .map((opt) => {
        let label = opt === "AllIn" ? "All-In" : opt;
        if (opt === "Call" && turn.to_call > 0) label = `Call ${fmtTableChip(turn.to_call, table)}`;
        else if (opt === "Bet") label = `Bet ${fmtTableChip(turn.min_bet || 0, table)}`;
        else if (opt === "Raise") label = `Raise ${fmtTableChip(heroCurbet + (turn.min_raise_add || 0), table)}`;
        const key = ACTION_KEYS[opt] || "";
        return `
          <button class="btn ${btnStyle[opt] || "btn-ghost"}" data-action="${opt}">
            <span class="kbd">${key}</span> <span class="btn-act-label">${label}</span>
          </button>`;
      })
      .join("") + timeBankHtml;

  els.actionButtons.querySelectorAll("button[data-action]").forEach((btn) => {
    btn.addEventListener("click", () => {
      submitPlayerAction(btn.dataset.action, turn);
    });
  });
  const tbBtn = document.getElementById("btn-use-time-bank");
  if (tbBtn) {
    tbBtn.addEventListener("click", () => {
      tbBtn.disabled = true;
      sendMsg({ type: "USE_TIME_BANK", table_id: table.table_id });
    });
  }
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

  if (timer.paused || table.paused) {
    state.activeTimer = null;
    if (state.timerRafId !== null) {
      cancelAnimationFrame(state.timerRafId);
      state.timerRafId = null;
    }
    const frozenPct = Math.max(0, Math.min(100, (timer.remaining / timer.duration) * 100));
    for (const [name, node] of state.seatNodes.entries()) {
      if (name === timer.player) {
        node.timerTrackEl.classList.remove("hidden");
        node.timerFillEl.style.width = `${frozenPct.toFixed(2)}%`;
        node.timerFillEl.classList.remove("warn", "danger");
        node.timerFillEl.classList.add("is-frozen");
      } else {
        node.timerTrackEl.classList.add("hidden");
      }
    }
    return;
  }

  const key = `${table.table_id}:${timer.token}`;
  const receivedAt = typeof table._receivedAt === "number" ? table._receivedAt : Date.now();
  const elapsedSinceRecvMs = Math.max(0, Date.now() - receivedAt);
  const remainingMs = Math.max(0, timer.remaining * 1000 - elapsedSinceRecvMs);
  const deadlineWallMs = Date.now() + remainingMs;

  if (
    !state.activeTimer ||
    state.activeTimer.key !== key ||
    Math.abs(state.activeTimer.deadlineWallMs - deadlineWallMs) > 250
  ) {
    state.activeTimer = {
      key,
      player: timer.player,
      durationMs: timer.duration * 1000,
      deadlineWallMs,
    };
  }

  if (state.timerRafId === null) {
    state.timerRafId = requestAnimationFrame(tickTurnTimer);
  }
}

function tickTurnTimer() {
  const active = state.activeTimer;
  if (!active || !isGameViewTab(state.selectedTab)) {
    state.timerRafId = null;
    return;
  }

  const remainingMs = Math.max(0, active.deadlineWallMs - Date.now());
  const pct = Math.max(0, Math.min(100, (remainingMs / active.durationMs) * 100));

  for (const [name, node] of state.seatNodes.entries()) {
    if (name === active.player) {
      node.timerTrackEl.classList.remove("hidden");
      node.timerFillEl.style.width = `${pct.toFixed(2)}%`;
      node.timerFillEl.classList.remove("is-frozen");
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

function applyTableThemes(table) {
  const bgTheme = table?.bg_theme || "midnight";
  const tableTheme = table?.table_theme || "emerald";
  const winnerStyle =
    table?.winner_highlight_style ||
    state.room?.settings?.winner_highlight_style ||
    "yellow";
  const isTarot = (table?.card_style || "tarot") === "tarot";
  document.documentElement.dataset.bgTheme = bgTheme;
  document.documentElement.dataset.tableTheme = tableTheme;
  applyWinnerHighlightStyle(winnerStyle);
  if (els.tableDealerBtn) {
    els.tableDealerBtn.classList.toggle("is-tarot", isTarot);
  }
}

function syncStyleModalUI(table) {
  if (!table || els.styleModal.classList.contains("hidden")) return;
  const front = table.card_style || "tarot";
  const back = table.card_back_style || front;
  const fourColor = Boolean(table.four_color);
  const bgTheme = table.bg_theme || "midnight";
  const tableTheme = table.table_theme || "emerald";
  const rawWinnerStyle =
    table.winner_highlight_style ||
    state.room?.settings?.winner_highlight_style ||
    "yellow";
  const winnerStyle = rawWinnerStyle === "yellow" ? rawWinnerStyle : "yellow";

  els.styleFrontPills.querySelectorAll("[data-front]").forEach((btn) => {
    btn.classList.toggle("active", btn.dataset.front === front);
  });
  els.styleBackPills.querySelectorAll("[data-back]").forEach((btn) => {
    btn.classList.toggle("active", btn.dataset.back === back);
  });
  els.styleTableSwatches.querySelectorAll("[data-table-theme]").forEach((btn) => {
    btn.classList.toggle("active", btn.dataset.tableTheme === tableTheme);
  });
  els.styleBgSwatches.querySelectorAll("[data-bg-theme]").forEach((btn) => {
    btn.classList.toggle("active", btn.dataset.bgTheme === bgTheme);
  });
  if (els.styleWinnerPills) {
    els.styleWinnerPills.querySelectorAll("[data-winner-style]").forEach((btn) => {
      btn.classList.toggle("active", btn.dataset.winnerStyle === winnerStyle);
    });
  }

  els.stylePreviewFront.innerHTML =
    renderCardSVG("A♠", { style: front, fourColor }) +
    renderCardSVG(front === "tarot" ? "Q♦" : "Q♥", { style: front, fourColor });
  els.stylePreviewBack.innerHTML = renderCardBack({ style: back });
  if (state._winnerPreviewUntil && Date.now() < state._winnerPreviewUntil) {
    els.stylePreviewFront.querySelectorAll(".playing-card").forEach((c) => {
      c.classList.add("card-win-highlight");
    });
    els.stylePreviewBack.querySelectorAll(".playing-card").forEach((c) => {
      c.classList.add("card-win-dim");
    });
  }
}

function triggerWinnerStylePreview(style) {
  applyWinnerHighlightStyle(style);
  if (state._winnerPreviewTimer) {
    clearTimeout(state._winnerPreviewTimer);
    state._winnerPreviewTimer = null;
  }
  state._winnerPreviewUntil = Date.now() + 3200;
  if (els.stylePreviewFront) {
    els.stylePreviewFront.querySelectorAll(".playing-card").forEach((c) => {
      c.classList.remove("card-win-highlight");
      void c.offsetWidth;
      c.classList.add("card-win-highlight");
    });
  }
  if (els.stylePreviewBack) {
    els.stylePreviewBack.querySelectorAll(".playing-card").forEach((c) => {
      c.classList.add("card-win-dim");
    });
  }
  state._winnerPreviewTimer = setTimeout(() => {
    state._winnerPreviewUntil = 0;
    state._winnerPreviewTimer = null;
    if (els.stylePreviewFront) {
      els.stylePreviewFront.querySelectorAll(".playing-card").forEach((c) => {
        c.classList.remove("card-win-highlight");
      });
    }
    if (els.stylePreviewBack) {
      els.stylePreviewBack.querySelectorAll(".playing-card").forEach((c) => {
        c.classList.remove("card-win-dim");
      });
    }
  }, 3200);
}

function openStyleModal() {
  const table = state.tableStates[state.selectedTab];
  if (!table) return;
  els.styleModal.classList.remove("hidden");
  if (els.btnOpenStyleModal) {
    els.btnOpenStyleModal.classList.add("is-active");
    els.btnOpenStyleModal.setAttribute("aria-expanded", "true");
  }
  syncStyleModalUI(table);
}

function closeStyleModal() {
  els.styleModal.classList.add("hidden");
  if (els.btnOpenStyleModal) {
    els.btnOpenStyleModal.classList.remove("is-active");
    els.btnOpenStyleModal.setAttribute("aria-expanded", "false");
  }
}

function renderTournamentHud(table) {
  if (!els.tournamentHud) return;
  if (state._tournTimerId) {
    clearInterval(state._tournTimerId);
    state._tournTimerId = null;
  }
  if (!table || table.game_type !== "tournament" || !table.tournament) {
    els.tournamentHud.classList.add("hidden");
    els.tournamentHud.classList.remove("is-finished");
    return;
  }
  const t = table.tournament;
  els.tournamentHud.classList.remove("hidden");
  if (t.status === "finished") {
    els.tournamentHud.classList.add("is-finished");
    const payoutStr = (t.payouts || []).map((p, i) => `#${i + 1} ${fmtMoney(p)}`).join(" • ");
    els.tournamentHud.innerHTML = `
      <span class="t-lvl">🏆 Champion: ${esc(t.winner || "—")}</span>
      <span class="t-sep">|</span>
      <span>Prize Pool <strong>${fmtMoney(t.prize_pool)}</strong>${payoutStr ? ` (${payoutStr})` : ""}</span>
    `;
    return;
  }
  if (t.status === "registering") {
    els.tournamentHud.classList.remove("is-finished");
    const req = t.required_players || table.max_seats || 6;
    els.tournamentHud.innerHTML = `
      <span class="t-lvl">🏆 REGISTERING</span>
      <span><strong>${t.players_remaining}/${req}</strong> Players</span>
      <span class="t-sep">|</span>
      <span>Entry <strong>${fmtMoney(t.buy_in)}</strong></span>
      <span class="t-sep">|</span>
      <span>Prize <strong>${fmtMoney(t.prize_pool)}</strong></span>
      <span class="t-sep">|</span>
      <span>Blinds ${esc(table.blinds)} (${t.blind_level_minutes}m)</span>
    `;
    return;
  }
  els.tournamentHud.classList.remove("is-finished");
  const fmtCd = () => {
    const rem = Math.max(0, Math.ceil((t.next_level_at || 0) - Date.now() / 1000));
    const m = Math.floor(rem / 60);
    const s = rem % 60;
    return `${String(m).padStart(2, "0")}:${String(s).padStart(2, "0")}`;
  };
  els.tournamentHud.innerHTML = `
    <span class="t-lvl">🏆 LVL ${t.blind_level}</span>
    <span><strong>${esc(table.blinds)}</strong></span>
    <span class="t-sep">|</span>
    <span>Next ${Number(t.next_small_blind).toLocaleString()}/${Number(t.next_big_blind).toLocaleString()} in <span id="tourn-level-cd" class="t-timer">${fmtCd()}</span></span>
    <span class="t-sep">|</span>
    <span>Prize <strong>${fmtMoney(t.prize_pool)}</strong></span>
    <span class="t-sep">|</span>
    <span><strong>${t.players_remaining}/${t.total_entrants}</strong> Left</span>
  `;
  if (!table.paused) {
    state._tournTimerId = setInterval(() => {
      const el = document.getElementById("tourn-level-cd");
      if (!el) {
        clearInterval(state._tournTimerId);
        state._tournTimerId = null;
        return;
      }
      el.textContent = fmtCd();
    }, 1000);
  }
}

function showSeatChatBubble(username, text) {
  if (!username || !text) return;
  const node = state.seatNodes.get(username);
  if (!node || !node.boxEl) return;
  const seatEl = node.boxEl.closest(".seat") || node.boxEl;
  const existing = seatEl.querySelector(".seat-chat-bubble");
  if (existing) existing.remove();
  const bubble = document.createElement("div");
  bubble.className = "seat-chat-bubble";
  const parentRect = seatEl.offsetParent?.getBoundingClientRect();
  const seatRect = seatEl.getBoundingClientRect();
  if (parentRect && parentRect.height > 0) {
    const relCenterY = (seatRect.top + seatRect.height / 2 - parentRect.top) / parentRect.height;
    if (relCenterY < 0.5) {
      bubble.classList.add("is-below");
    }
  }
  bubble.textContent = text;
  seatEl.appendChild(bubble);
  setTimeout(() => bubble.classList.add("is-fading"), 4200);
  setTimeout(() => {
    if (bubble.parentNode) bubble.remove();
  }, 4600);
}

function renderTableChat(table, { forceScroll = false } = {}) {
  if (!table || !els.chatLog) return;
  const tid = table.table_id;
  const msgs = Array.isArray(table.chat_messages) ? table.chat_messages : [];
  const isAdmin = Boolean(state.user?.is_admin);
  if (els.chatPopupCount) {
    els.chatPopupCount.textContent = String(msgs.length);
  }
  if (els.btnClearChat) {
    els.btnClearChat.classList.toggle("hidden", !isAdmin || msgs.length === 0);
  }

  const chatKey = `${tid}:${msgs.length}:${msgs.length ? msgs[msgs.length - 1].id : ""}`;
  if (state.lastChatKey === chatKey && !forceScroll) return;
  state.lastChatKey = chatKey;

  if (!msgs.length) {
    els.chatLog.innerHTML = `<div class="muted" style="font-size:12px; text-align:center; padding:18px 8px;">No messages yet. Say hi to the table!</div>`;
    return;
  }

  const wasNearBottom =
    els.chatLog.scrollHeight - els.chatLog.scrollTop - els.chatLog.clientHeight < 48;

  els.chatLog.innerHTML = msgs
    .map((m) => {
      const isSelf = m.user === state.viewer;
      const senderCls = m.is_admin ? "is-admin" : isSelf ? "is-self" : "";
      const dt = new Date((m.ts || 0) * 1000);
      const timeStr = `${String(dt.getHours()).padStart(2, "0")}:${String(dt.getMinutes()).padStart(2, "0")}`;
      return `
        <div class="chat-msg${isSelf ? " is-self" : ""}">
          <span class="chat-msg-time">${timeStr}</span> <span class="chat-msg-sender ${senderCls}">${esc(m.display_name || m.user)}</span>: <span class="chat-msg-text">${esc(m.text)}</span>
        </div>`;
    })
    .join("");

  if (forceScroll || wasNearBottom) {
    els.chatLog.scrollTop = els.chatLog.scrollHeight;
  }
}

function renderActiveTable() {
  const table = state.tableStates[state.selectedTab];
  if (!table) return;
  state.renderedTableId = state.selectedTab;
  applyTableThemes(table);
  renderTournamentHud(table);
  renderTableChat(table);
  els.tableFourColor.checked = Boolean(table.four_color);
  const isAdmin = Boolean(state.user?.is_admin);
  if (els.sidebarAdminSection) {
    els.sidebarAdminSection.classList.toggle("hidden", !isAdmin);
  }
  els.btnRenameTableInline.classList.toggle("hidden", !isAdmin);
  if (els.btnAdminRake) {
    const showRakeBtn = isAdmin && table.game_type === "cash" && !table.is_simulation;
    els.btnAdminRake.classList.toggle("hidden", !showRakeBtn);
    if (showRakeBtn) {
      const pct = Number(table.rake_pct ?? 0);
      els.btnAdminRake.textContent = pct > 0 ? `Rake (${pct}%)` : "Rake (Off)";
    }
  }
  els.tableRevealWrap.classList.toggle("hidden", !isAdmin);
  els.tableFreezeWrap.classList.toggle("hidden", !isAdmin);
  if (els.tableFullGpuWrap) {
    const showTableGpu = isAdmin && !table.human_only;
    els.tableFullGpuWrap.classList.toggle("hidden", !showTableGpu);
    if (showTableGpu && els.tableFullGpuToggle) {
      const isOn = Boolean(table.full_gpu);
      els.tableFullGpuToggle.checked = isOn;
      els.tableFullGpuWrap.classList.toggle("is-on", isOn);
      els.tableFullGpuWrap.title = table.gpu_available
        ? "Admin: toggle RTX GPU acceleration for all bots at this table on the next hand"
        : "CUDA GPU unavailable on server";
    }
  }
  if (isAdmin) {
    const revealOn = Boolean(table.reveal_cards);
    const freezeOn = Boolean(table.admin_frozen);
    els.tableRevealCards.checked = revealOn;
    els.tableRevealWrap.classList.toggle("is-on", revealOn);
    els.tableFreezeToggle.checked = freezeOn;
    els.tableFreezeWrap.classList.toggle("is-on", freezeOn);
  }
  if (els.btnKickBots) {
    const botCount = Number(table.bot_count || 0);
    const showKick = isAdmin && (botCount > 0 || !table.human_only);
    els.btnKickBots.classList.toggle("hidden", !showKick);
    els.btnKickBots.disabled = Boolean(table.human_only && botCount > 0);
    els.btnKickBots.textContent =
      table.human_only && botCount > 0
        ? `Kicking ${botCount} Bot(s) Next Hand...`
        : botCount > 0
        ? `Kick Bots Next Hand (${botCount})`
        : "Set Human-Only";
  }
  const otherRevealingAdmins = (table.admin_revealing || []).filter(
    (u) => u !== state.viewer
  );
  const adminNotices = [];
  if (table.admin_frozen) {
    adminNotices.push(
      `❄ Table ${table.pause_reason || "frozen by admin"}`
    );
  }
  if (otherRevealingAdmins.length > 0) {
    adminNotices.push(
      `Admin notice: ${otherRevealingAdmins.join(", ")} can currently view all hole cards at this table.`
    );
  }
  if (adminNotices.length > 0) {
    els.adminRevealWarning.textContent = adminNotices.join("  •  ");
    els.adminRevealWarning.classList.remove("hidden");
  } else {
    els.adminRevealWarning.classList.add("hidden");
  }
  syncStyleModalUI(table);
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
            stroke="var(--border-strong)" stroke-dasharray="4 4" stroke-width="1"/>
      <!-- Y labels -->
      <text x="${padL - 6}" y="${padT + 4}" text-anchor="end" font-size="10" fill="var(--text-muted)">${fmtSigned(Math.round(maxY))}</text>
      <text x="${padL - 6}" y="${zeroY.toFixed(1)}" dy="3" text-anchor="end" font-size="10" fill="var(--gold)">$0</text>
      <text x="${padL - 6}" y="${H - padB}" text-anchor="end" font-size="10" fill="var(--text-muted)">${fmtSigned(Math.round(minY))}</text>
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
  const activeSeatsKey = JSON.stringify({
    seats: b.active_seats,
    bal: b.balance,
    tables: (state.room.tables || []).map((t) => [t.id, t.default_buy_in, t.human_absent]),
  });
  if (canRewriteAdminSection(els.activeSeatsList, "bankroll_seats", activeSeatsKey)) {
    if (!b.active_seats.length) {
    els.activeSeatsList.innerHTML = `
      <div class="muted" style="font-size:13px;">You are not seated at any table yet. Pick a table from the top bar or click below:</div>
      <div style="display:flex; flex-wrap:wrap; gap:8px; margin-top:6px;">
        ${state.room.tables
          .map(
            (t) =>
              `<button class="btn btn-primary btn-sm" data-quick-sit="${esc(t.id)}" data-buyin="${t.default_buy_in}">Sit at ${esc(t.name)} (${fmtMoney(t.default_buy_in)})</button>`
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
        const tState = state.tableStates[s.table_id];
        const isTourn = tState?.game_type === "tournament";
        const isTournRunning = isTourn && tState?.tournament?.status !== "registering";
        const isAbsent = isTourn && Boolean(tState?.human_absent);
        const pCls = s.session_net > 0 ? "pos" : s.session_net < 0 ? "neg" : "muted";
        const statusTxt = isAbsent
          ? "Absent (Auto Check/Fold)"
          : s.pending_sit_in
          ? "Joining next hand"
          : s.pending_leave
          ? "Leaving after hand"
          : s.is_human_turn
          ? "YOUR TURN"
          : "Seated";
        const stackStr = isTourn ? Number(s.stack || 0).toLocaleString() : fmtMoney(s.stack);
        const actionBtn = isTournRunning
          ? `<button class="btn ${isAbsent ? "btn-primary" : "btn-ghost"} btn-sm" data-absent="${s.table_id}" data-absent-next="${isAbsent ? "false" : "true"}">${isAbsent ? "I'm Back" : "Absent"}</button>`
          : `<button class="btn btn-danger btn-sm" data-leave="${s.table_id}" ${s.pending_leave ? "disabled" : ""}>${isTourn ? "Unregister" : "Leave"}</button>`;
        return `
          <div class="active-seat-row">
            <div>
              <strong>${esc(s.table_name)}</strong> <span class="muted">(${esc(s.blinds)})</span>
              <div class="muted" style="font-size:11px;">
                Stack: <strong style="color:var(--green)">${stackStr}</strong>
                • ${isTourn ? "Entry" : "Buy-in"}: ${fmtMoney(s.buy_in)}
                ${isTourn ? "" : `• P/L: <strong class="${pCls}">${fmtSigned(s.session_net)}</strong>`}
                • ${statusTxt}
              </div>
            </div>
            <div class="active-seat-actions">
              <button class="btn btn-ghost btn-sm" data-goto="${esc(s.table_id)}">View</button>
              ${actionBtn}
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
    els.activeSeatsList.querySelectorAll("button[data-absent]").forEach((btn) => {
      btn.onclick = () =>
        sendMsg({
          type: "SET_ABSENT",
          table_id: btn.dataset.absent,
          absent: btn.dataset.absentNext === "true",
        });
    });
  }
  }

  const ledger = [...(b.ledger || [])].reverse();
  const ledgerKey = JSON.stringify(ledger.slice(0, 60));
  if (canRewriteAdminSection(els.ledgerList, "bankroll_ledger", ledgerKey)) {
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
              <span>${esc(item.table_name)}</span>
              <span class="neg">${fmtSigned(item.amount)}</span>
              <span class="muted">Wallet ${fmtMoney(item.balance)}</span>
            </div>`;
        }
        if (item.type === "cash_out") {
          return `
            <div class="ledger-row">
              <span class="pill pill-muted">Cash-Out</span>
              <span>${esc(item.table_name)}</span>
              <span class="pos">${fmtSigned(item.amount)}</span>
              <span class="muted">Wallet ${fmtMoney(item.balance)}</span>
            </div>`;
        }
        if (item.type === "admin_adjust") {
          const cls = item.amount >= 0 ? "pos" : "neg";
          return `
            <div class="ledger-row">
              <span class="pill pill-muted">Admin</span>
              <span>${esc(item.table_name)}</span>
              <span class="${cls}">${fmtSigned(item.amount)}</span>
              <span class="muted">Wallet ${fmtMoney(item.balance)}</span>
            </div>`;
        }
        const cls = item.net > 0 ? "pos" : item.net < 0 ? "neg" : "muted";
        return `
          <div class="ledger-row">
            <span class="pill pill-muted">Hand #${item.hand}</span>
            <span>${esc(item.table_name)}</span>
            <span class="${cls}">${fmtSigned(item.net)}</span>
            <span class="muted">Stack ${fmtMoney(item.stack)}</span>
          </div>`;
      })
      .join("");
    }
  }
}

let fullReloadPending = false;

function triggerHardPageReload(version) {
  if (fullReloadPending) return;
  fullReloadPending = true;
  const v = String(version || Date.now());
  showToast("Reloading updated interface...", "ok");
  setTimeout(() => {
    try {
      const u = new URL(location.href);
      u.searchParams.set("_r", v);
      location.replace(u.toString());
    } catch (_) {
      location.reload();
    }
  }, 200);
}

async function applyHotAssetReload(assetVersion, mode = "soft") {
  const v = String(assetVersion || Date.now());
  state.assetVersion = v;
  if (els.adminAssetVersion) {
    els.adminAssetVersion.textContent = `v${v.slice(-6)}`;
  }

  if (mode === "full") {
    triggerHardPageReload(v);
    return;
  }

  try {
    // 1. Hot-swap stylesheet with zero flash
    const oldLink = document.querySelector('link[rel="stylesheet"][href*="/static/styles.css"]');
    if (oldLink) {
      await new Promise((resolve) => {
        const nextLink = document.createElement("link");
        nextLink.rel = "stylesheet";
        nextLink.href = `/static/styles.css?v=${encodeURIComponent(v)}`;
        nextLink.onload = () => {
          oldLink.remove();
          resolve();
        };
        nextLink.onerror = () => {
          nextLink.remove();
          resolve();
        };
        oldLink.insertAdjacentElement("afterend", nextLink);
      });
    }

    // 2. Dynamically re-import cards.js, chips.js, and sounds.js
    const [newCards, newChips, newSounds] = await Promise.all([
      import(`/static/cards.js?v=${encodeURIComponent(v)}`),
      import(`/static/chips.js?v=${encodeURIComponent(v)}`),
      import(`/static/sounds.js?v=${encodeURIComponent(v)}`),
    ]);
    if (newCards.renderCardSVG) renderCardSVG = newCards.renderCardSVG;
    if (newCards.renderCardBack) renderCardBack = newCards.renderCardBack;
    if (newChips.renderChipStackSVG) renderChipStackSVG = newChips.renderChipStackSVG;
    if (newChips.formatChipBreakdownTooltip) {
      formatChipBreakdownTooltip = newChips.formatChipBreakdownTooltip;
    }
    if (newChips.computeTableStackPositions) {
      computeTableStackPositions = newChips.computeTableStackPositions;
    }
    if (newChips.computeTableBetPositions) {
      computeTableBetPositions = newChips.computeTableBetPositions;
    }
    if (newChips.computeDealerButtonPosition) {
      computeDealerButtonPosition = newChips.computeDealerButtonPosition;
    }
    if (newSounds.playCardDeal) playCardDeal = newSounds.playCardDeal;
    if (newSounds.playCheck) playCheck = newSounds.playCheck;
    if (newSounds.playChipAction) playChipAction = newSounds.playChipAction;
    if (newSounds.playFold) playFold = newSounds.playFold;
    if (newSounds.playPotSweep) playPotSweep = newSounds.playPotSweep;
    if (newSounds.playWin) playWin = newSounds.playWin;
    if (newSounds.playYourTurn) playYourTurn = newSounds.playYourTurn;
    if (newSounds.setSoundEnabled) {
      setSoundEnabled = newSounds.setSoundEnabled;
      setSoundEnabled(state.room?.settings?.sound_enabled !== false);
    }
    if (newSounds.unlockAudio) unlockAudio = newSounds.unlockAudio;

    // 3. Invalidate card/chip render caches and re-render in place
    state.lastBoardKeys = ["", "", "", "", ""];
    state.lastPotsKey = "";
    for (const node of state.seatNodes.values()) {
      node.cardsKey = "";
      node.chipsKey = "";
    }
    for (const bnode of state.betNodes.values()) {
      bnode.chipsKey = "";
    }
    renderAll();
    const curTable = state.tableStates[state.selectedTab];
    if (curTable) syncStyleModalUI(curTable);
    showToast("Cards & styles hot-reloaded", "ok");
  } catch (err) {
    console.error("Soft asset reload failed, falling back to full reload", err);
    location.reload();
  }
}

function canRewriteAdminSection(el, keyName, nextKey, force = false) {
  if (!el) return false;
  if (!state.adminRenderKeys) state.adminRenderKeys = {};
  if (!force) {
    if (state.adminRenderKeys[keyName] === nextKey) return false;
    if (el.querySelector("button:hover, a:hover, label:hover, input:hover")) return false;
  }
  state.adminRenderKeys[keyName] = nextKey;
  return true;
}

function renderAdminRakeOverview(ov, { force = false } = {}) {
  if (!els.adminRakeOverview || !ov) return;
  if (els.adminRakeTablesBadge) {
    const aN = Number(ov.active_cash_tables || 0);
    const archN = Number(ov.archived_cash_tables || 0);
    els.adminRakeTablesBadge.textContent = `${aN} active${archN > 0 ? ` · ${archN} archived` : ""} cash`;
  }
  const rakeKey = JSON.stringify({
    total_rake: ov.total_rake,
    active_rake: ov.active_rake,
    archived_rake: ov.archived_rake,
    total_hands: ov.total_hands,
    total_raked_hands: ov.total_raked_hands,
    uptime_bucket: Math.floor((ov.total_uptime_seconds || 0) / 15),
    tables: (ov.tables || []).map((t) => [t.table_id, t.status, t.rake_pct, t.rake_cap, t.total_rake, t.raked_hands, t.total_hands]),
    daily: ov.daily_breakdown,
  });
  if (!canRewriteAdminSection(els.adminRakeOverview, "rake", rakeKey, force)) return;
  const tableRowsHtml = (ov.tables || []).length
    ? ov.tables
        .map((t) => {
          const cfgTxt =
            t.rake_pct > 0
              ? `${t.rake_pct}%${t.rake_cap > 0 ? ` / ${fmtMoney(t.rake_cap)}` : ""}`
              : "Off";
          const statusPill =
            t.status === "active"
              ? `<span class="pill pill-accent" style="font-size:10px;">Active</span>`
              : `<span class="pill pill-muted" style="font-size:10px;">Archived</span>`;
          const inspectBtn =
            t.status === "active"
              ? `<button type="button" class="btn btn-ghost btn-xs" data-admin-inspect-rake="${esc(t.table_id)}">Inspect</button>`
              : `<span class="muted" style="font-size:11px;">—</span>`;
          return `
            <tr>
              <td><strong>${esc(t.table_name)}</strong> <span class="muted" style="font-size:11px;">${esc(t.blinds)}</span></td>
              <td>${statusPill}</td>
              <td>${esc(cfgTxt)}</td>
              <td>${fmtUptime(t.uptime_seconds)}</td>
              <td>${t.raked_hands}/${t.total_hands}</td>
              <td>${fmtDollarDec(t.avg_hourly)}<span class="rake-kpi-unit">/hr</span></td>
              <td class="pos"><strong>${fmtMoney(t.total_rake)}</strong></td>
              <td>${inspectBtn}</td>
            </tr>`;
        })
        .join("")
    : `<tr><td colspan="8" class="muted" style="text-align:center;">No cash tables yet.</td></tr>`;

  const dailyRowsHtml = (ov.daily_breakdown || []).length
    ? ov.daily_breakdown
        .map(
          (d) => `
        <tr>
          <td>${esc(d.date)}</td>
          <td>${d.hands}</td>
          <td class="pos">${fmtMoney(d.rake)}</td>
        </tr>`
        )
        .join("")
    : `<tr><td colspan="3" class="muted" style="text-align:center;">No raked hands recorded yet.</td></tr>`;

  els.adminRakeOverview.innerHTML = `
    <div class="rake-kpi-grid">
      <div class="rake-kpi-card">
        <span class="rake-kpi-label">Total Room Rake</span>
        <span class="rake-kpi-value is-gold">${fmtMoney(ov.total_rake)}</span>
        <span class="rake-kpi-sub">Active: ${fmtMoney(ov.active_rake)} · Archived: ${fmtMoney(ov.archived_rake)}</span>
      </div>
      <div class="rake-kpi-card">
        <span class="rake-kpi-label">Total Table Uptime</span>
        <span class="rake-kpi-value">${fmtUptime(ov.total_uptime_seconds)}</span>
        <span class="rake-kpi-sub">${ov.total_raked_hands} / ${ov.total_hands} hands raked</span>
      </div>
      <div class="rake-kpi-card">
        <span class="rake-kpi-label">Avg Hourly Rake</span>
        <span class="rake-kpi-value" title="$${Number(ov.avg_hourly || 0).toLocaleString()}/hr">${fmtDollarDec(ov.avg_hourly)}<span class="rake-kpi-unit">/hr</span></span>
        <span class="rake-kpi-sub">Last 1h: ${fmtMoney(ov.last_1h_rake)}</span>
      </div>
      <div class="rake-kpi-card">
        <span class="rake-kpi-label">Avg Daily Rake</span>
        <span class="rake-kpi-value" title="$${Number(ov.avg_daily || 0).toLocaleString()}/day">${fmtDollarDec(ov.avg_daily)}<span class="rake-kpi-unit">/day</span></span>
        <span class="rake-kpi-sub">Last 24h: ${fmtMoney(ov.last_24h_rake)}</span>
      </div>
      <div class="rake-kpi-card">
        <span class="rake-kpi-label">Avg / Hand</span>
        <span class="rake-kpi-value">${fmtDollarDec(ov.avg_per_hand)}</span>
        <span class="rake-kpi-sub">Raked hand avg: ${fmtDollarDec(ov.avg_per_raked_hand)}</span>
      </div>
      <div class="rake-kpi-card">
        <span class="rake-kpi-label">Last 7 Days</span>
        <span class="rake-kpi-value">${fmtMoney(ov.last_7d_rake)}</span>
        <span class="rake-kpi-sub">No Flop, No Drop</span>
      </div>
    </div>

    <div style="overflow-x:auto;">
      <div class="rake-section-title">Per-Table Rake Breakdown</div>
      <table class="rake-table">
        <thead>
          <tr>
            <th>Table</th>
            <th>Status</th>
            <th>Config</th>
            <th>Uptime</th>
            <th>Hands</th>
            <th>Avg/Hr</th>
            <th>Total Rake</th>
            <th></th>
          </tr>
        </thead>
        <tbody>${tableRowsHtml}</tbody>
      </table>
    </div>

    <div>
      <div class="rake-section-title">Room Daily Breakdown (UTC)</div>
      <table class="rake-table">
        <thead><tr><th>Date</th><th>Raked Hands</th><th>Rake</th></tr></thead>
        <tbody>${dailyRowsHtml}</tbody>
      </table>
    </div>
  `;

  els.adminRakeOverview.querySelectorAll("[data-admin-inspect-rake]").forEach((btn) => {
    btn.onclick = () => openRakeModal(btn.dataset.adminInspectRake);
  });
}

function renderAdminLlmChat(llm) {
  if (!llm || !els.adminLlmStatus) return;
  const st = llm.status || "unloaded";
  if (st === "loaded") {
    const vramTxt = llm.vram_used_gb != null ? ` · ${llm.vram_used_gb} GB` : "";
    els.adminLlmStatus.textContent = `Loaded (${llm.device}${vramTxt})`;
    els.adminLlmStatus.className = "pill pill-accent";
  } else if (st === "loading") {
    els.adminLlmStatus.textContent = "Loading…";
    els.adminLlmStatus.className = "pill pill-gold";
  } else if (st === "error") {
    els.adminLlmStatus.textContent = "Error";
    els.adminLlmStatus.className = "pill pill-danger";
  } else {
    els.adminLlmStatus.textContent = "Unloaded";
    els.adminLlmStatus.className = "pill pill-muted";
  }

  const libsOk = llm.libraries_available !== false;
  const canEnable = Boolean(llm.can_enable && st === "loaded");

  if (els.adminLlmModel && Array.isArray(llm.available_models)) {
    const modelsKey = llm.available_models.map((m) => `${m.id}:${m.cached ? 1 : 0}`).join("|");
    if (els.adminLlmModel.dataset.populated !== modelsKey) {
      const prevVal = els.adminLlmModel.value;
      els.adminLlmModel.innerHTML = llm.available_models
        .map((m) => `<option value="${esc(m.id)}">${esc(m.label)}${m.cached ? " ✓" : ""}</option>`)
        .join("");
      els.adminLlmModel.dataset.populated = modelsKey;
      els.adminLlmModel.value = prevVal || llm.model_id || llm.available_models[0]?.id || "";
    }
    els.adminLlmModel.disabled = st === "loading" || !libsOk;
  }

  if (els.adminLlmDevice) {
    const devs = Array.isArray(llm.available_devices) ? llm.available_devices : [];
    const devOpts = devs.length
      ? devs.map((d) => ({ id: d.id, label: `${d.id} · ${d.name} (${d.free_gb} GB free)` }))
      : [{ id: "cpu", label: "cpu (No CUDA GPU detected)" }];
    const devKey = devOpts.map((d) => d.id).join("|");
    if (els.adminLlmDevice.dataset.populated !== devKey) {
      els.adminLlmDevice.innerHTML = devOpts
        .map((d) => `<option value="${esc(d.id)}">${esc(d.label)}</option>`)
        .join("");
      els.adminLlmDevice.dataset.populated = devKey;
      els.adminLlmDevice.value = llm.device || devOpts[0].id;
    }
    els.adminLlmDevice.disabled = st === "loading" || !libsOk;
  }

  if (els.btnAdminLlmLoad) {
    els.btnAdminLlmLoad.disabled = st === "loading" || !libsOk;
    els.btnAdminLlmLoad.textContent = st === "loading" ? "Loading…" : st === "loaded" ? "Reload Model" : "Load Model";
  }
  if (els.btnAdminLlmUnload) {
    els.btnAdminLlmUnload.disabled = st !== "loaded";
  }
  if (els.adminLlmEnabled) {
    els.adminLlmEnabled.checked = canEnable && Boolean(llm.enabled);
    els.adminLlmEnabled.disabled = !canEnable;
  }
  if (els.adminLlmMeta) {
    if (!libsOk) {
      els.adminLlmMeta.textContent = "PyTorch / Transformers not installed — bot chat unavailable.";
      els.adminLlmMeta.className = "muted";
    } else if (st === "error") {
      els.adminLlmMeta.textContent = `Load failed (bot chat disabled): ${llm.error || "Unknown error"}`;
      els.adminLlmMeta.className = "neg";
    } else if (st === "loaded") {
      const latTxt = llm.generations_count > 0 ? ` · Avg ${llm.avg_latency_ms} ms (${llm.generations_count} replies)` : " · Ready for table banter";
      const stateTxt = llm.enabled ? "Active" : "Muted";
      els.adminLlmMeta.textContent = `${llm.model_id} on ${llm.device} (${stateTxt})${latTxt}`;
      els.adminLlmMeta.className = "muted";
    } else if (st === "loading") {
      els.adminLlmMeta.textContent = `Loading ${llm.model_id} onto ${llm.device}…`;
      els.adminLlmMeta.className = "muted";
    } else {
      els.adminLlmMeta.textContent = "Model unloaded — 0 GB GPU VRAM used. Load a model to enable bot chat.";
      els.adminLlmMeta.className = "muted";
    }
  }
}

function renderAdminScreen() {
  if (!state.room || !state.user?.is_admin) return;
  if (state.room.admin_llm_chat) {
    renderAdminLlmChat(state.room.admin_llm_chat);
  }
  if (state.room.admin_rake_overview) {
    renderAdminRakeOverview(state.room.admin_rake_overview);
  }
  if (els.adminAssetVersion && state.assetVersion) {
    els.adminAssetVersion.textContent = `v${String(state.assetVersion).slice(-6)}`;
  }
  if (els.adminAutoReloadToggle) {
    els.adminAutoReloadToggle.checked = Boolean(state.autoReloadAssets);
  }
  const users = state.room.admin_users || [];
  const bots = state.room.admin_bots || [];
  if (els.adminUsersTotalCount) {
    els.adminUsersTotalCount.textContent = `${users.length} user(s) • ${bots.length} bot(s)`;
  }
  els.adminUsersCount.textContent = `${users.length} user(s)`;

  const editingUsers =
    document.activeElement &&
    els.adminUsersList.contains(document.activeElement);

  const usersKey = JSON.stringify(users);
  if (!editingUsers && canRewriteAdminSection(els.adminUsersList, "users", usersKey)) {
    els.adminUsersList.innerHTML = users
      .map((u) => {
        const roleCls = u.is_admin ? "admin" : "user";
        const roleLabel = u.is_admin ? "Admin" : "Player";
        const netCls = u.total_net > 0 ? "pos" : u.total_net < 0 ? "neg" : "muted";
        const isSelf = u.username === state.viewer;
        const safeDname = esc(u.display_name || u.username);
        const safeUname = esc(u.username);
        return `
          <div class="admin-user-row">
            <div>
              <strong>${safeUname}</strong>
              <span class="role-pill ${roleCls}">${roleLabel}</span>
              <div class="muted" style="font-size:11px; margin-top:2px;">
                Wallet: <strong class="pos">${fmtMoney(u.balance)}</strong>
                • In Play: ${fmtMoney(u.chips_in_play)}
                • Hands: ${u.hands_played}
                • P/L: <strong class="${netCls}">${fmtSigned(u.total_net)}</strong>
              </div>
            </div>
            <div class="admin-bankroll-edit">
              <input type="text" maxlength="20" value="${safeDname}" data-dname-input="${safeUname}" placeholder="Table name" style="width:128px;" />
              <button class="btn btn-ghost btn-sm" data-save-dname="${safeUname}">Update</button>
            </div>
            <div class="admin-bankroll-edit">
              <input type="number" min="0" step="100" value="${u.balance}" data-bal-input="${safeUname}" />
              <button class="btn btn-primary btn-sm" data-save-bal="${safeUname}">Set</button>
            </div>
            <div style="display:flex; gap:6px;">
              <button class="btn btn-ghost btn-sm" data-reset-pw="${safeUname}">Password</button>
              <button class="btn btn-danger btn-sm" data-del-user="${safeUname}" ${isSelf ? "disabled" : ""}>Delete</button>
            </div>
          </div>
        `;
      })
      .join("");

    els.adminUsersList.querySelectorAll("[data-save-dname]").forEach((btn) => {
      btn.onclick = async () => {
        const uname = btn.dataset.saveDname;
        const inp = els.adminUsersList.querySelector(`[data-dname-input="${uname}"]`);
        const display_name = (inp?.value || "").trim();
        if (!display_name) {
          showToast("Table name cannot be empty");
          return;
        }
        const res = await apiFetch(`/api/admin/users/${encodeURIComponent(uname)}/display-name`, {
          method: "PATCH",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ display_name }),
        });
        if (!res.ok) {
          const err = await res.json().catch(() => ({}));
          showToast(err.detail || "Failed to update player table name");
        } else {
          if (inp) inp.blur();
          showToast(`Table name updated to "${display_name}"`, true);
        }
      };
    });

    els.adminUsersList.querySelectorAll("[data-save-bal]").forEach((btn) => {
      btn.onclick = async () => {
        const uname = btn.dataset.saveBal;
        const inp = els.adminUsersList.querySelector(`[data-bal-input="${uname}"]`);
        const balance = Number(inp.value);
        const res = await apiFetch(`/api/admin/users/${encodeURIComponent(uname)}/bankroll`, {
          method: "PATCH",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ balance }),
        });
        if (!res.ok) {
          const err = await res.json().catch(() => ({}));
          showToast(err.detail || "Failed to update bankroll");
        } else if (inp) {
          inp.blur();
        }
      };
    });

    els.adminUsersList.querySelectorAll("[data-reset-pw]").forEach((btn) => {
      btn.onclick = async () => {
        const uname = btn.dataset.resetPw;
        const pw = await appPrompt(`Enter new password for "${uname}" (min 3 chars):`, "", {
          title: "Reset Password",
          confirmText: "Update Password",
          inputType: "password",
          placeholder: "New password",
        });
        if (!pw) return;
        const res = await apiFetch(`/api/admin/users/${encodeURIComponent(uname)}/password`, {
          method: "PATCH",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ password: pw }),
        });
        if (!res.ok) {
          const err = await res.json().catch(() => ({}));
          showToast(err.detail || "Failed to update password");
        }
      };
    });

    els.adminUsersList.querySelectorAll("[data-del-user]").forEach((btn) => {
      btn.onclick = async () => {
        const uname = btn.dataset.delUser;
        if (!(await appConfirm(`Delete user "${uname}"?`, { title: "Delete User", confirmText: "Delete" }))) return;
        const res = await apiFetch(`/api/admin/users/${encodeURIComponent(uname)}`, {
          method: "DELETE",
        });
        if (!res.ok) {
          const err = await res.json().catch(() => ({}));
          showToast(err.detail || "Failed to delete user");
        }
      };
    });
  }

  // Bot Bankrolls
  if (els.adminBotsCount) {
    els.adminBotsCount.textContent = `${bots.length} bot(s)`;
  }
  const editingBots =
    els.adminBotsList &&
    document.activeElement &&
    els.adminBotsList.contains(document.activeElement);

  const botsKey = JSON.stringify(bots);
  if (els.adminBotsList && !editingBots && canRewriteAdminSection(els.adminBotsList, "bots", botsKey)) {
    els.adminBotsList.innerHTML = bots
      .map((b) => {
        const netCls = b.net > 0 ? "pos" : b.net < 0 ? "neg" : "muted";
        const balCls = b.balance === 0 ? "neg" : "pos";
        const seatedTxt =
          b.seated_tables && b.seated_tables.length
            ? b.seated_tables
                .map(
                  (t) =>
                    `${esc(t.table_name)} (${
                      t.game_type === "tournament"
                        ? Number(t.stack || 0).toLocaleString()
                        : fmtMoney(t.stack)
                    })`
                )
                .join(", ")
            : "Not seated";
        const safeBname = esc(b.name);
        return `
          <div class="admin-user-row">
            <div>
              <strong>${safeBname}</strong>
              <span class="role-pill user">Bot</span>
              <div class="muted" style="font-size:11px; margin-top:2px;">
                Wallet: <strong class="${balCls}">${fmtMoney(b.balance)}</strong>
                • In Play: ${fmtMoney(b.chips_in_play)}
                • Equity: ${fmtMoney(b.total_equity)}
                • P/L: <strong class="${netCls}">${fmtSigned(b.net)}</strong>
              </div>
            </div>
            <div class="muted" style="font-size:11px;">${seatedTxt}</div>
            <div class="admin-bankroll-edit">
              <input type="number" min="0" step="500" value="${b.balance}" data-bot-bal-input="${safeBname}" />
              <button type="button" class="btn btn-primary btn-sm" data-save-bot-bal="${safeBname}">Set</button>
            </div>
            <div></div>
          </div>
        `;
      })
      .join("");
  }

  // Animation Simulations (Admin Only)
  if (els.adminSimulationsList) {
    const sims = state.room.simulations || [];
    const simsKey = JSON.stringify(sims);
    if (canRewriteAdminSection(els.adminSimulationsList, "sims", simsKey)) {
      if (!sims.length) {
        els.adminSimulationsList.innerHTML = `<div class="muted" style="font-size:12px;">No simulation scripts configured.</div>`;
      } else {
        els.adminSimulationsList.innerHTML = sims
          .map(
            (sim) => `
          <div class="admin-user-row">
            <div>
              <strong>${esc(sim.name)}</strong>
              <span class="role-pill user">${sim.max_seats}-Max</span>
              <div class="muted" style="font-size:11px; margin-top:2px;">
                ${esc(sim.description)}
              </div>
            </div>
            <div></div>
            <div></div>
            <div style="display:flex; justify-content:flex-end;">
              <button type="button" class="btn btn-primary btn-sm" data-run-sim="${esc(sim.id)}">▶ Run Simulation</button>
            </div>
          </div>`
          )
          .join("");
        els.adminSimulationsList.querySelectorAll("[data-run-sim]").forEach((btn) => {
          btn.onclick = async () => {
            const simId = btn.dataset.runSim;
            btn.disabled = true;
            try {
              const res = await apiFetch(`/api/admin/simulations/${encodeURIComponent(simId)}/spawn`, {
                method: "POST",
              });
              const data = await res.json().catch(() => ({}));
              if (!res.ok) {
                showToast(data.detail || "Failed to launch simulation");
              } else if (data.table_id) {
                showToast(`Running ${data.name || "simulation"}…`, true);
                openTableInGame(data.table_id);
              }
            } finally {
              btn.disabled = false;
            }
          };
        });
      }
    }
  }

  // Archived / Resumable Table History
  const archived = state.room.archived_tables || [];
  els.adminHistoryCount.textContent = `${archived.length} archived`;
  if (els.btnAdminPurgeAllHistory) {
    els.btnAdminPurgeAllHistory.disabled = archived.length === 0;
  }
  const archivedKey = JSON.stringify(archived);
  if (canRewriteAdminSection(els.adminHistoryList, "archived", archivedKey)) {
    if (!archived.length) {
      els.adminHistoryList.innerHTML = `<div class="muted" style="font-size:12px;">Deleted tables will appear here with their unique ID so you can resume them anytime.</div>`;
    } else {
    els.adminHistoryList.innerHTML = archived
      .map((t) => {
        const dt = new Date(t.archived_at * 1000).toLocaleString();
        const historyUrl = withTokenUrl(`/admin/table-history/${encodeURIComponent(t.id)}`);
        const isTourn = t.game_type === "tournament";
        const typePill = isTourn
          ? `<span class="role-pill tournament-pill">TOURN</span>`
          : `<span class="role-pill cash-pill">CASH</span>`;
        const winnerInfo = t.tournament_winner
          ? ` • Winner: <strong>${esc(displayNameOf(t.tournament_winner))}</strong>`
          : "";
        return `
          <div class="admin-user-row">
            <div>
              <a class="history-link" href="${historyUrl}" target="_blank" rel="noopener" title="Open full table history in a new tab">
                <strong>${esc(t.name)}</strong>
                ${typePill}
                <span class="table-id-code">${esc(t.id)}</span>
                <span class="muted" style="font-size:11px;">↗</span>
              </a>
              <div class="muted" style="font-size:11px; margin-top:2px;">
                Blinds ${esc(t.blinds)} • ${t.max_seats}-Max • ${t.hand_number} hand(s)${winnerInfo}
              </div>
            </div>
            <div class="muted" style="font-size:11px;">
              Archived ${esc(dt)}${t.deleted_by ? ` by ${esc(t.deleted_by)}` : ""}
            </div>
            <div></div>
            <div style="display:flex; gap:6px;">
              <a class="btn btn-ghost btn-sm" href="${historyUrl}" target="_blank" rel="noopener">History ↗</a>
              ${t.tournament_winner ? "" : `<button class="btn btn-primary btn-sm" data-resume-table="${esc(t.id)}">Resume</button>`}
              <button class="btn btn-danger btn-sm" data-purge-table="${esc(t.id)}">Purge</button>
            </div>
          </div>
        `;
      })
      .join("");

    els.adminHistoryList.querySelectorAll("[data-resume-table]").forEach((btn) => {
      btn.onclick = async () => {
        const tid = btn.dataset.resumeTable;
        const res = await apiFetch(`/api/admin/table-history/${encodeURIComponent(tid)}/resume`, {
          method: "POST",
        });
        if (!res.ok) {
          const err = await res.json().catch(() => ({}));
          showToast(err.detail || "Failed to resume table");
          return;
        }
        selectTab(tid);
      };
    });

    els.adminHistoryList.querySelectorAll("[data-purge-table]").forEach((btn) => {
      btn.onclick = async () => {
        const tid = btn.dataset.purgeTable;
        if (!(await appConfirm(`Permanently purge archived table "${tid}" from history?`, { title: "Purge Table History", confirmText: "Purge" }))) return;
        const res = await apiFetch(`/api/admin/table-history/${encodeURIComponent(tid)}`, {
          method: "DELETE",
        });
        if (!res.ok) {
          const err = await res.json().catch(() => ({}));
          showToast(err.detail || "Failed to purge table");
        }
      };
    });
    }
  }
}

function playSoundForEvent(ev) {
  if (!ev || !ev.type) return;
  switch (ev.type) {
    case "HAND_STARTED":
      playCardDeal(2);
      break;
    case "STREET_DEALT":
      playPotSweep();
      setTimeout(() => playCardDeal(ev.new_cards?.length || 1), 160);
      break;
    case "PLAYER_ACTED": {
      const a = ev.action;
      if (a === "Fold") playFold();
      else if (a === "Check") playCheck();
      else if (a === "AllIn") playChipAction("allin");
      else if (a === "Bet" || a === "Raise" || a === "MinRaise") playChipAction("raise");
      else if (a === "Call") playChipAction("call");
      break;
    }
    case "TURN_STARTED":
      if (ev.player === state.viewer) {
        playYourTurn();
      }
      break;
    case "HAND_ENDED": {
      const payouts = ev.payouts || [];
      if (payouts.length > 0) {
        const heroWon = payouts.some((p) => p.player === state.viewer && p.amount > 0);
        setTimeout(() => playWin(heroWon), 250);
      }
      break;
    }
  }
}

function applyUiShape(squared) {
  if (squared) {
    document.documentElement.dataset.uiShape = "square";
  } else {
    delete document.documentElement.dataset.uiShape;
  }
}

function applyWinnerHighlightStyle(style) {
  document.documentElement.dataset.winnerStyle = style || "yellow";
}

function renderOptionsScreen() {
  if (!state.room || !state.user) return;
  const s = state.room.settings || {};
  els.optDisplayName.value = s.display_name || state.user.username;
  els.optLoginHint.textContent = `Login account: ${state.user.username} (unchanged by table display name)`;
  els.optCardStyle.value = s.default_card_style || "tarot";
  els.optCardBack.value = s.default_card_back_style || "tarot";
  els.optTableTheme.value = s.default_table_theme || "emerald";
  els.optBgTheme.value = s.default_bg_theme || "midnight";
  els.optBuyinBb.value = String(s.default_buyin_bb ?? 100);
  if (els.optWinnerStyle) {
    const val = s.winner_highlight_style === "yellow" ? s.winner_highlight_style : "yellow";
    els.optWinnerStyle.value = val;
  }
  els.optFourColor.checked = Boolean(s.default_four_color);
  els.optAutoFocus.checked = s.auto_focus_bet !== false;
  els.optSquaredUi.checked = Boolean(s.squared_ui);
  if (els.optSoundEnabled) els.optSoundEnabled.checked = s.sound_enabled !== false;
  els.optApplyAll.checked = false;
}

function renderTablesLobby() {
  if (!state.room) return;
  const tables = state.room.tables || [];
  const isAdmin = Boolean(state.user?.is_admin);
  els.tablesLobbyCount.textContent = `${tables.length} active`;
  if (els.btnTablesNewTable) {
    els.btnTablesNewTable.classList.remove("hidden");
    if (isAdmin) {
      els.btnTablesNewTable.disabled = false;
      els.btnTablesNewTable.textContent = "+ New Table";
      els.btnTablesNewTable.title = "Create a new cash or tournament table";
    } else {
      const myCreatedCount = tables.filter((t) => t.created_by === state.viewer).length;
      const atLimit = myCreatedCount >= 2;
      els.btnTablesNewTable.disabled = atLimit;
      els.btnTablesNewTable.textContent = `+ New Table (${myCreatedCount}/2)`;
      els.btnTablesNewTable.title = atLimit
        ? "Standard users can have at most 2 active tables at a time"
        : `Create a new table (${2 - myCreatedCount} slot${2 - myCreatedCount === 1 ? "" : "s"} remaining)`;
    }
  }
  if (els.btnTablesDeleteAll) {
    els.btnTablesDeleteAll.classList.toggle("hidden", !isAdmin);
    els.btnTablesDeleteAll.disabled = tables.length === 0;
  }

  const lobbyKey = JSON.stringify({
    tables: tables.map((t) => [
      t.id, t.name, t.game_type, t.blinds, t.max_seats, t.seat_count,
      t.hand_number, t.street, t.human_seated, t.human_stack, t.pending_sit_in,
      t.paused, t.full_gpu, t.human_only, t.pending_close,
    ]),
    opened: state.openedTableIds,
    isAdmin,
  });
  if (canRewriteAdminSection(els.tablesLobbyList, "tables_lobby", lobbyKey)) {
  if (!tables.length) {
    els.tablesLobbyList.innerHTML = `<div class="muted" style="font-size:12px;">No active tables right now. Click "+ New Table" to start one.</div>`;
  } else {
    els.tablesLobbyList.innerHTML = tables
    .map((t) => {
      const isOpened = state.openedTableIds.includes(t.id);
      const isJoining = !t.human_seated && Boolean(t.pending_sit_in);
      const openedBadge = isOpened
        ? `<span class="role-pill opened-pill">Opened</span>`
        : "";
      const statusBadge = t.human_seated
        ? `<span class="role-pill status-joined">Joined</span>`
        : isJoining
        ? `<span class="role-pill user">Joining</span>`
        : t.paused
        ? `<span class="role-pill status-paused">Paused</span>`
        : "";
      const humanOnlyBadge = t.human_only
        ? `<span class="role-pill status-human-only">Human-Only</span>`
        : "";
      const isTournament = t.game_type === "tournament";
      const typeBadge = isTournament
        ? `<span class="role-pill tournament-pill">Tournament</span>`
        : `<span class="role-pill cash-pill">Cash</span>`;
      const fullGpuBadge = t.full_gpu
        ? `<span class="role-pill gpu-table-pill">Full GPU</span>`
        : "";
      const metaLine = isTournament && t.tournament
        ? `Entry ${fmtMoney(t.tournament.buy_in)} • Start ${Number(t.tournament.starting_chips).toLocaleString()} • Lvl ${t.tournament.blind_level} (${esc(t.blinds)}) • ${t.tournament.blind_level_minutes}m levels • Prize ${fmtMoney(t.tournament.prize_pool)} • ${t.tournament.players_remaining}/${t.tournament.total_entrants} left`
        : `Blinds ${esc(t.blinds)} • ${t.max_seats}-Max • ${t.seat_count ?? 0}/${t.max_seats} seated • Buy-in ${fmtMoney(t.min_buy_in)} – ${fmtMoney(t.max_buy_in)} • Hand #${t.hand_number}`;
      return `
        <div class="lobby-table-row">
          <div style="min-width:0;">
            <div>
              <strong>${esc(t.name)}</strong>
              <span class="table-id-code">${esc(t.id)}</span>
              ${typeBadge}
              ${openedBadge}
              ${fullGpuBadge}
              ${humanOnlyBadge}
              ${statusBadge}
            </div>
            <div class="muted lobby-table-meta">
              ${metaLine}
            </div>
          </div>
          <div class="muted" style="font-size:12px; white-space:nowrap;">
            ${t.human_seated && t.human_stack !== null ? `Stack: <strong class="pos">${isTournament ? Number(t.human_stack).toLocaleString() : fmtMoney(t.human_stack)}</strong>` : `${esc(t.street || "Live")}`}
          </div>
          <div style="display:flex; gap:8px; align-items:center; justify-content:flex-end;">
            ${
              isAdmin && !t.human_only
                ? `<label class="toggle-label lobby-gpu-switch" title="${
                    t.gpu_available
                      ? "Admin: enable RTX GPU optimizations for all bots at this table on the next hand"
                      : "CUDA GPU unavailable on server"
                  }">
                    <input type="checkbox" data-lobby-gpu="${esc(t.id)}" ${t.full_gpu ? "checked" : ""} />
                    <span>Full GPU</span>
                  </label>`
                : ""
            }
            <a class="btn btn-ghost btn-sm" href="${withTokenUrl(`/table-history/${encodeURIComponent(t.id)}`)}" target="_blank" rel="noopener" title="Open full hand history for this table with timestamps">History ↗</a>
            ${
              isOpened
                ? `<button class="btn btn-ghost btn-sm" disabled>Open</button>
                   <button class="btn btn-ghost btn-sm" data-lobby-close="${esc(t.id)}" title="Hide this table from your open tabs">Hide</button>`
                : `<button class="btn btn-primary btn-sm" data-lobby-open="${esc(t.id)}">Open</button>`
            }
            ${
              isAdmin
                ? t.pending_close
                  ? `<button class="btn btn-danger btn-sm" disabled title="Waiting for current hand to finish before closing &amp; refunding">Closing…</button>`
                  : `<button class="btn btn-danger btn-sm" data-lobby-del="${esc(t.id)}" data-lobby-name="${esc(t.name)}">Close Table</button>`
                : ""
            }
          </div>
        </div>
      `;
    })
    .join("");

  els.tablesLobbyList.querySelectorAll("[data-lobby-open]").forEach((btn) => {
    btn.onclick = () => openTableInGame(btn.dataset.lobbyOpen);
  });

  els.tablesLobbyList.querySelectorAll("[data-lobby-close]").forEach((btn) => {
    btn.onclick = () => closeOpenedTable(btn.dataset.lobbyClose);
  });

  els.tablesLobbyList.querySelectorAll("[data-lobby-gpu]").forEach((chk) => {
    chk.onchange = () => {
      sendMsg({
        type: "TOGGLE_TABLE_GPU",
        table_id: chk.dataset.lobbyGpu,
        enabled: chk.checked,
      });
    };
  });

  els.tablesLobbyList.querySelectorAll("[data-lobby-del]").forEach((btn) => {
    btn.onclick = async () => {
      const tid = btn.dataset.lobbyDel;
      const tname = btn.dataset.lobbyName || tid;
      if (
        await appConfirm(
          `Close "${tname}"? If a hand is in progress, it will finish first, warn players, return all chips to wallets, and archive the table.`,
          { title: "Close Table", confirmText: "Close Table" }
        )
      ) {
        sendMsg({ type: "CLOSE_TABLE", table_id: tid });
      }
    };
  });
  }
  }

  // Render past/archived tables the current user participated in
  if (els.myTablesHistoryList) {
    const past = state.room.my_archived_tables || [];
    if (els.myHistoryCount) {
      els.myHistoryCount.textContent = `${past.length} archived`;
    }
    if (!past.length) {
      els.myTablesHistoryList.innerHTML = `<div class="muted" style="font-size:12px;">Completed or archived tables you participated in will appear here.</div>`;
    } else {
      els.myTablesHistoryList.innerHTML = past
        .map((t) => {
          const dt = new Date(t.archived_at * 1000).toLocaleString();
          const historyUrl = withTokenUrl(`/table-history/${encodeURIComponent(t.id)}`);
          const isTourn = t.game_type === "tournament";
          const typeBadge = isTourn
            ? `<span class="role-pill tournament-pill">Tournament</span>`
            : `<span class="role-pill cash-pill">Cash</span>`;
          const winnerInfo = t.tournament_winner
            ? ` • Winner: <strong>${esc(displayNameOf(t.tournament_winner))}</strong>`
            : "";
          return `
            <div class="lobby-table-row">
              <div style="min-width:0;">
                <div>
                  <strong>${esc(t.name)}</strong>
                  <span class="table-id-code">${esc(t.id)}</span>
                  ${typeBadge}
                </div>
                <div class="muted lobby-table-meta">
                  Blinds ${esc(t.blinds)} • ${t.max_seats}-Max • ${t.hand_number} hand(s)${winnerInfo}
                </div>
              </div>
              <div class="muted" style="font-size:11.5px; white-space:nowrap;">
                Archived ${esc(dt)}
              </div>
              <div style="display:flex; gap:8px; align-items:center; justify-content:flex-end;">
                <a class="btn btn-ghost btn-sm" href="${historyUrl}" target="_blank" rel="noopener" title="Open full hand history for this table with timestamps">History ↗</a>
              </div>
            </div>
          `;
        })
        .join("");
    }
  }
}

function getSeenDeals(tableId, handId) {
  let entry = state.seenDeals.get(tableId);
  if (!entry || entry.handId !== handId) {
    entry = { handId, boardIndices: new Set(), holePlayers: new Set() };
    state.seenDeals.set(tableId, entry);
  }
  return entry;
}

function renderAll() {
  renderTopTabs();
  const isTables = state.selectedTab === "tables";
  const isBankroll = state.selectedTab === "bankroll";
  const isOptions = state.selectedTab === "options";
  const isAdmin = state.selectedTab === "admin";
  const hasTable =
    isGameViewTab(state.selectedTab) &&
    state.selectedTab !== "game" &&
    Boolean(state.tableStates[state.selectedTab]);
  const isEmpty = isGameViewTab(state.selectedTab) && !hasTable;

  if (!hasTable) {
    if (state._sitOutTimerId) {
      clearInterval(state._sitOutTimerId);
      state._sitOutTimerId = null;
    }
    if (state._seatSitOutTickId) {
      clearInterval(state._seatSitOutTickId);
      state._seatSitOutTickId = null;
    }
    if (state._tournTimerId) {
      clearInterval(state._tournTimerId);
      state._tournTimerId = null;
    }
  }
  if (!hasTable && els.tableView) {
    els.tableView
      .querySelectorAll(
        ".playing-card.card-enter, .playing-card.card-board-deal, .playing-card.card-hole-deal, .playing-card.card-flip-reveal, .playing-card.card-flip-hide"
      )
      .forEach((el) => el.classList.add("deal-settled"));
  }

  els.tableView.classList.toggle("hidden", !hasTable);
  els.emptyRoomView.classList.toggle("hidden", !isEmpty);
  els.actionDock.classList.toggle("hidden", !hasTable);
  els.tablesView.classList.toggle("hidden", !isTables);
  els.bankrollView.classList.toggle("hidden", !isBankroll);
  els.optionsView.classList.toggle("hidden", !isOptions);
  els.adminView.classList.toggle("hidden", !isAdmin);

  if (isEmpty) {
    const activeCount = (state.room?.tables || []).length;
    if (els.emptyRoomTitle) {
      els.emptyRoomTitle.textContent =
        activeCount > 0 ? "No Opened Tables" : "No Active Tables";
    }
    if (els.emptyRoomDesc) {
      els.emptyRoomDesc.textContent =
        activeCount > 0
          ? "Open a table from the Tables view to play or spectate here."
          : "Create a new poker table or resume an archived table from Admin History.";
    }
    if (els.btnEmptyBrowseTables) {
      els.btnEmptyBrowseTables.classList.toggle("hidden", activeCount === 0);
    }
    const myCreatedEmpty = (state.room?.tables || []).filter(
      (t) => t.created_by === state.viewer
    ).length;
    els.btnEmptyNewTable.classList.remove("hidden");
    els.btnEmptyNewTable.disabled = !state.user?.is_admin && myCreatedEmpty >= 2;
    els.btnEmptyHistory.classList.toggle("hidden", !state.user?.is_admin);
  } else if (isTables) {
    renderTablesLobby();
  } else if (isBankroll) {
    renderBankrollScreen();
  } else if (isOptions) {
    renderOptionsScreen();
  } else if (isAdmin) {
    renderAdminScreen();
  } else {
    renderActiveTable();
  }
}

/* ==================== GLOBAL UI LISTENERS ==================== */

async function handleDeleteAllTables() {
  if (!state.user?.is_admin) return;
  const count = (state.room?.tables || []).length;
  if (!count) return;
  if (
    !(await appConfirm(
      `Close ALL ${count} active table(s)? Tables with a hand in progress will finish the current hand first, warn players, return all chips to wallets, and archive.`,
      { title: "Close All Tables", confirmText: "Close All" }
    ))
  ) {
    return;
  }
  const res = await apiFetch("/api/admin/tables", { method: "DELETE" });
  if (!res.ok) {
    const err = await res.json().catch(() => ({}));
    showToast(err.detail || "Failed to close all tables");
  } else {
    const data = await res.json().catch(() => ({}));
    const closedN = (data.closed_ids || []).length;
    const pendingN = (data.pending_ids || []).length;
    if (pendingN > 0 && closedN > 0) {
      showToast(`Closed ${closedN} table(s); ${pendingN} closing after current hand`, true);
    } else if (pendingN > 0) {
      showToast(`${pendingN} table(s) marked to close after current hand`, true);
    } else {
      showToast(`Closed all ${closedN || count} table(s)`, true);
    }
  }
}

if (els.btnNavGame) {
  els.btnNavGame.addEventListener("click", () => selectGameView());
}
els.btnNavTables.addEventListener("click", () => selectTab("tables"));
if (els.btnEmptyBrowseTables) {
  els.btnEmptyBrowseTables.addEventListener("click", () => selectTab("tables"));
}
els.btnNavBankroll.addEventListener("click", () => selectTab("bankroll"));
els.btnNavOptions.addEventListener("click", () => selectTab("options"));
els.btnNavAdmin.addEventListener("click", () => selectTab("admin"));
if (els.btnTablesNewTable) {
  els.btnTablesNewTable.addEventListener("click", openCreateTableModal);
}
if (els.btnTablesDeleteAll) {
  els.btnTablesDeleteAll.addEventListener("click", handleDeleteAllTables);
}
if (els.btnAdminSoftReload) {
  els.btnAdminSoftReload.addEventListener("click", async () => {
    const res = await apiFetch("/api/admin/reload-assets", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ mode: "soft" }),
    });
    if (!res.ok) {
      const err = await res.json().catch(() => ({}));
      showToast(err.detail || "Failed to reload assets");
    }
  });
}

if (els.btnAdminRestartEngine) {
  els.btnAdminRestartEngine.addEventListener("click", async () => {
    const ok = await appConfirm(
      "Restart the backend engine in place? All tables and 24h sessions will be saved and your browser will reconnect automatically without reloading the UI.",
      { title: "Restart Engine", confirmText: "Restart Engine" }
    );
    if (!ok) return;
    els.btnAdminRestartEngine.disabled = true;
    els.btnAdminRestartEngine.textContent = "Restarting…";
    try {
      const res = await apiFetch("/api/admin/restart-engine", { method: "POST" });
      if (!res.ok) {
        const err = await res.json().catch(() => ({}));
        showToast(err.detail || "Failed to restart engine");
      } else {
        showToast("Engine restarting — reconnecting in a moment…", true);
      }
    } catch (_) {
      showToast("Engine restarting — reconnecting in a moment…", true);
    } finally {
      setTimeout(() => {
        if (els.btnAdminRestartEngine) {
          els.btnAdminRestartEngine.disabled = false;
          els.btnAdminRestartEngine.textContent = "Restart Engine";
        }
      }, 3000);
    }
  });
}
if (els.btnAdminFullReload) {
  els.btnAdminFullReload.addEventListener("click", async () => {
    els.btnAdminFullReload.disabled = true;
    try {
      const res = await apiFetch("/api/admin/reload-assets", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ mode: "full" }),
      });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) {
        showToast(data.detail || "Failed to reload UI");
        els.btnAdminFullReload.disabled = false;
        return;
      }
      // Guarantee the initiating admin tab reloads even if WS broadcast was delayed/missed
      triggerHardPageReload(data.asset_version || Date.now());
    } catch (_) {
      showToast("Failed to reach server for UI reload");
      els.btnAdminFullReload.disabled = false;
    }
  });
}

if (els.adminAutoReloadToggle) {
  els.adminAutoReloadToggle.addEventListener("change", async () => {
    const enabled = els.adminAutoReloadToggle.checked;
    const res = await apiFetch("/api/admin/auto-reload", {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ enabled }),
    });
    if (!res.ok) {
      els.adminAutoReloadToggle.checked = !enabled;
      const err = await res.json().catch(() => ({}));
      showToast(err.detail || "Failed to update Auto-Watch");
    } else {
      state.autoReloadAssets = enabled;
      showToast(enabled ? "Auto-Watch Assets enabled" : "Auto-Watch Assets disabled", "ok");
    }
  });
}

if (els.btnAdminPurgeAllHistory) {
  els.btnAdminPurgeAllHistory.addEventListener("click", async () => {
    const count = (state.room?.archived_tables || []).length;
    if (count === 0) return;
    if (!(await appConfirm(`Permanently purge all ${count} archived table(s) from history? This cannot be undone.`, { title: "Purge All History", confirmText: "Purge All" }))) {
      return;
    }
    const res = await apiFetch("/api/admin/table-history", { method: "DELETE" });
    if (!res.ok) {
      const err = await res.json().catch(() => ({}));
      showToast(err.detail || "Failed to purge archived tables");
    } else {
      showToast(`Purged ${count} archived table(s)`, "ok");
    }
  });
}
if (els.btnAdminResetBots) {
  els.btnAdminResetBots.addEventListener("click", async () => {
    if (!(await appConfirm("Reset all bot bankrolls back to $50,000?", { title: "Reset Bot Bankrolls", confirmText: "Reset All", danger: false }))) return;
    const res = await apiFetch("/api/admin/bots/reset-bankrolls", { method: "POST" });
    if (!res.ok) {
      const err = await res.json().catch(() => ({}));
      showToast(err.detail || "Failed to reset bot bankrolls");
    } else {
      showToast("All bot bankrolls reset to $50,000", "ok");
    }
  });
}
if (els.adminBotsList) {
  const saveBotBankroll = async (bname, inp) => {
    const balance = Math.trunc(Number(inp?.value));
    if (!Number.isFinite(balance) || balance < 0) {
      showToast("Bankroll must be a non-negative integer");
      return;
    }
    const res = await apiFetch(`/api/admin/bots/${encodeURIComponent(bname)}/bankroll`, {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ balance }),
    });
    if (!res.ok) {
      const err = await res.json().catch(() => ({}));
      showToast(err.detail || "Failed to update bot bankroll");
    } else {
      if (inp) inp.blur();
      showToast(`${bname} bankroll set to ${fmtMoney(balance)}`, "ok");
    }
  };
  els.adminBotsList.addEventListener("click", (e) => {
    const btn = e.target.closest("[data-save-bot-bal]");
    if (!btn) return;
    const bname = btn.dataset.saveBotBal;
    const inp = els.adminBotsList.querySelector(`[data-bot-bal-input="${bname}"]`);
    saveBotBankroll(bname, inp);
  });
  els.adminBotsList.addEventListener("keydown", (e) => {
    if (e.key !== "Enter") return;
    const inp = e.target.closest("[data-bot-bal-input]");
    if (!inp) return;
    e.preventDefault();
    saveBotBankroll(inp.dataset.botBalInput, inp);
  });
}
if (els.tableTabs) {
  els.tableTabs.addEventListener(
    "wheel",
    (e) => {
      if (Math.abs(e.deltaY) > Math.abs(e.deltaX)) {
        els.tableTabs.scrollLeft += e.deltaY;
        e.preventDefault();
      }
    },
    { passive: false }
  );
}

els.optionsForm.addEventListener("submit", async (e) => {
  e.preventDefault();
  const payload = {
    display_name: els.optDisplayName.value.trim(),
    default_card_style: els.optCardStyle.value,
    default_card_back_style: els.optCardBack.value,
    default_table_theme: els.optTableTheme.value,
    default_bg_theme: els.optBgTheme.value,
    default_buyin_bb: Number(els.optBuyinBb.value),
    winner_highlight_style: els.optWinnerStyle ? els.optWinnerStyle.value : "yellow",
    default_four_color: els.optFourColor.checked,
    auto_focus_bet: els.optAutoFocus.checked,
    squared_ui: els.optSquaredUi.checked,
    sound_enabled: els.optSoundEnabled ? els.optSoundEnabled.checked : true,
    apply_to_all_tables: els.optApplyAll.checked,
  };
  const res = await apiFetch("/api/user/settings", {
    method: "PATCH",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) {
    showToast(data.detail || "Failed to save options");
    return;
  }
  state.lastHistoryKey = "";
  state.lastSeatPanelKey = "";
  applyUiShape(Boolean(data.settings?.squared_ui));
  applyWinnerHighlightStyle(data.settings?.winner_highlight_style || "yellow");
  const sndOn = data.settings?.sound_enabled !== false;
  setSoundEnabled(sndOn);
  if (els.tableSoundToggle) els.tableSoundToggle.checked = sndOn;
  els.optApplyAll.checked = false;
  showToast("Options saved", true);
});

els.btnLogout?.addEventListener("click", async () => {
  await apiFetch("/api/logout", { method: "POST" });
  showLoginScreen();
});

els.adminCreateForm?.addEventListener("submit", async (e) => {
  e.preventDefault();
  const username = els.adminNewUsername.value.trim();
  const password = els.adminNewPassword.value;
  const balance = Number(els.adminNewBalance.value);
  const is_admin = els.adminNewIsAdmin.checked;

  const res = await apiFetch("/api/admin/users", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ username, password, balance, is_admin }),
  });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) {
    showToast(data.detail || "Failed to create user");
    return;
  }
  els.adminNewUsername.value = "";
  els.adminNewPassword.value = "";
  els.adminNewIsAdmin.checked = false;
});

els.btnEmptyNewTable.addEventListener("click", openCreateTableModal);
els.btnEmptyHistory.addEventListener("click", () => selectTab("admin"));

els.btnOpenStyleModal.addEventListener("click", () => {
  if (els.styleModal && !els.styleModal.classList.contains("hidden")) {
    closeStyleModal();
  } else {
    openStyleModal();
  }
});

document.addEventListener("pointerdown", (e) => {
  if (!els.styleModal || els.styleModal.classList.contains("hidden")) return;
  if (els.styleModalCard && els.styleModalCard.contains(e.target)) return;
  if (els.btnOpenStyleModal && els.btnOpenStyleModal.contains(e.target)) return;
  closeStyleModal();
});
if (els.btnRandomStyle) {
  els.btnRandomStyle.addEventListener("click", () => {
    const tableOpts = [...els.styleTableSwatches.querySelectorAll("[data-table-theme]")].map((b) => ({
      id: b.dataset.tableTheme,
      label: b.textContent.trim(),
    }));
    const bgOpts = [...els.styleBgSwatches.querySelectorAll("[data-bg-theme]")].map((b) => ({
      id: b.dataset.bgTheme,
      label: b.textContent.trim(),
    }));
    if (!tableOpts.length || !bgOpts.length) return;

    const curTable = document.documentElement.dataset.tableTheme || "emerald";
    const curBg = document.documentElement.dataset.bgTheme || "midnight";
    const tablePool = tableOpts.filter((o) => o.id !== curTable);
    const bgPool = bgOpts.filter((o) => o.id !== curBg);
    const pickTable = (tablePool.length ? tablePool : tableOpts)[
      Math.floor(Math.random() * (tablePool.length ? tablePool : tableOpts).length)
    ];
    const pickBg = (bgPool.length ? bgPool : bgOpts)[
      Math.floor(Math.random() * (bgPool.length ? bgPool : bgOpts).length)
    ];

    document.documentElement.dataset.tableTheme = pickTable.id;
    document.documentElement.dataset.bgTheme = pickBg.id;

    const targetTableId = state.tableStates[state.selectedTab]
      ? state.selectedTab
      : state.lastGameTableId && state.tableStates[state.lastGameTableId]
      ? state.lastGameTableId
      : null;
    if (targetTableId) {
      sendMsg({
        type: "UPDATE_TABLE_STYLE",
        table_id: targetTableId,
        table_theme: pickTable.id,
        bg_theme: pickBg.id,
      });
    }
    showToast(`Theme: ${pickTable.label} + ${pickBg.label}`, true);
  });
}
els.btnCloseStyleModal.addEventListener("click", closeStyleModal);
els.btnDoneStyleModal.addEventListener("click", closeStyleModal);
els.styleModal.addEventListener("click", (e) => {
  if (e.target === els.styleModal) closeStyleModal();
});

els.styleFrontPills.querySelectorAll("[data-front]").forEach((btn) => {
  btn.addEventListener("click", () => {
    if (!state.tableStates[state.selectedTab]) return;
    sendMsg({
      type: "UPDATE_TABLE_STYLE",
      table_id: state.selectedTab,
      card_style: btn.dataset.front,
    });
  });
});

els.styleBackPills.querySelectorAll("[data-back]").forEach((btn) => {
  btn.addEventListener("click", () => {
    if (!state.tableStates[state.selectedTab]) return;
    sendMsg({
      type: "UPDATE_TABLE_STYLE",
      table_id: state.selectedTab,
      card_back_style: btn.dataset.back,
    });
  });
});

els.styleTableSwatches.querySelectorAll("[data-table-theme]").forEach((btn) => {
  btn.addEventListener("click", () => {
    if (!state.tableStates[state.selectedTab]) return;
    sendMsg({
      type: "UPDATE_TABLE_STYLE",
      table_id: state.selectedTab,
      table_theme: btn.dataset.tableTheme,
    });
  });
});

els.styleBgSwatches.querySelectorAll("[data-bg-theme]").forEach((btn) => {
  btn.addEventListener("click", () => {
    if (!state.tableStates[state.selectedTab]) return;
    sendMsg({
      type: "UPDATE_TABLE_STYLE",
      table_id: state.selectedTab,
      bg_theme: btn.dataset.bgTheme,
    });
  });
});

if (els.styleWinnerPills) {
  els.styleWinnerPills.querySelectorAll("[data-winner-style]").forEach((btn) => {
    btn.addEventListener("click", () => {
      if (!state.tableStates[state.selectedTab]) return;
      const chosen = btn.dataset.winnerStyle;
      els.styleWinnerPills.querySelectorAll("[data-winner-style]").forEach((b) => {
        b.classList.toggle("active", b === btn);
      });
      triggerWinnerStylePreview(chosen);
      sendMsg({
        type: "UPDATE_TABLE_STYLE",
        table_id: state.selectedTab,
        winner_highlight_style: chosen,
      });
    });
  });
}

els.tableFourColor.addEventListener("change", () => {
  if (!state.tableStates[state.selectedTab]) return;
  sendMsg({
    type: "UPDATE_TABLE_STYLE",
    table_id: state.selectedTab,
    four_color: els.tableFourColor.checked,
  });
});

if (els.tableSoundToggle) {
  els.tableSoundToggle.addEventListener("change", async () => {
    const enabled = els.tableSoundToggle.checked;
    setSoundEnabled(enabled);
    if (enabled) unlockAudio();
    await apiFetch("/api/user/settings", {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ sound_enabled: enabled }),
    }).catch(() => {});
  });
}

window.addEventListener("pointerdown", unlockAudio, { once: true });
window.addEventListener("keydown", unlockAudio, { once: true });

els.btnRenameTableInline.addEventListener("click", async () => {
  const table = state.tableStates[state.selectedTab];
  if (!table || !state.user?.is_admin) return;
  const next = await appPrompt("Enter new table title (max 32 chars):", table.table_name, {
    title: "Rename Table",
    confirmText: "Rename",
    maxLength: 32,
  });
  if (next === null) return;
  const name = next.trim();
  if (!name) return;
  const res = await apiFetch(`/api/admin/tables/${encodeURIComponent(table.table_id)}/name`, {
    method: "PATCH",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ name }),
  });
  if (!res.ok) {
    const err = await res.json().catch(() => ({}));
    showToast(err.detail || "Failed to rename table");
  } else {
    showToast("Table renamed", true);
  }
});

els.tableRevealCards.addEventListener("change", () => {
  if (!state.tableStates[state.selectedTab] || !state.user?.is_admin) return;
  sendMsg({
    type: "UPDATE_TABLE_STYLE",
    table_id: state.selectedTab,
    reveal_cards: els.tableRevealCards.checked,
  });
});

els.tableFreezeToggle.addEventListener("change", () => {
  if (!state.tableStates[state.selectedTab] || !state.user?.is_admin) return;
  sendMsg({
    type: "FREEZE_TABLE",
    table_id: state.selectedTab,
    frozen: els.tableFreezeToggle.checked,
  });
});

if (els.tableFullGpuToggle) {
  els.tableFullGpuToggle.addEventListener("change", () => {
    if (!state.tableStates[state.selectedTab] || !state.user?.is_admin) return;
    sendMsg({
      type: "TOGGLE_TABLE_GPU",
      table_id: state.selectedTab,
      enabled: els.tableFullGpuToggle.checked,
    });
  });
}

if (els.btnKickBots) {
  els.btnKickBots.addEventListener("click", async () => {
    const tid = state.selectedTab;
    if (!tid || !state.tableStates[tid] || !state.user?.is_admin) return;
    if (await appConfirm("Kick all bots from this table on the next hand and make it human-only?", { title: "Kick Bots", confirmText: "Kick Bots" })) {
      sendMsg({ type: "KICK_BOTS", table_id: tid });
    }
  });
}

els.betSlider.addEventListener("input", () => {
  const minAmt = Number(els.betSlider.dataset.minAmt || 0);
  const maxAmt = Number(els.betSlider.dataset.maxAmt || 0);
  const step = Number(els.betInput.step || 10);
  const amt = sliderPosToAmount(els.betSlider.value, minAmt, maxAmt, step);
  els.betInput.value = String(amt);
  state.betAmountModified = amt > state.turnDefaultAmount;
  updateDefaultActionHighlight();
});

els.betInput.addEventListener("input", () => {
  const val = Number(els.betInput.value);
  if (Number.isFinite(val)) {
    const minAmt = Number(els.betSlider.dataset.minAmt || 0);
    const maxAmt = Number(els.betSlider.dataset.maxAmt || 0);
    els.betSlider.value = String(amountToSliderPos(val, minAmt, maxAmt));
  }
  state.betAmountModified = Number.isFinite(val) && val > state.turnDefaultAmount;
  updateDefaultActionHighlight();
});

function isTextEntryTarget(el) {
  if (!el || el === els.betInput) return false;
  if (el.isContentEditable) return true;
  const tag = el.tagName;
  if (tag === "TEXTAREA" || tag === "SELECT") return true;
  if (tag === "INPUT") {
    const type = (el.type || "text").toLowerCase();
    return !["checkbox", "radio", "range", "button", "submit", "reset"].includes(type);
  }
  return false;
}

els.betInput.addEventListener("keydown", (e) => {
  if (e.key === "Escape") {
    els.betInput.blur();
  }
});

document.querySelectorAll(".btn-preset").forEach((btn) => {
  btn.addEventListener("click", () => {
    const table = state.tableStates[state.selectedTab];
    const turn = table?.hand?.turn;
    if (!turn) return;
    const heroCurbet = getHeroCurbet(table, turn);
    const isRaise = turn.options.includes("Raise");
    const minVal = isRaise ? heroCurbet + turn.min_raise_add : turn.min_bet;
    const maxVal = heroCurbet + turn.max_bet_add;
    const pot = turn.pot_total || 0;
    const basePot = isRaise ? pot + (turn.to_call || 0) : pot;
    const baseOffset = isRaise ? turn.prev_highest || 0 : 0;

    const step = Math.max(1, Math.min(10, Number(table?.small_blind || 10)));
    let target = minVal;
    const preset = btn.dataset.preset;
    if (preset === "half") target = baseOffset + Math.round((basePot * 0.5) / step) * step;
    else if (preset === "pot") target = baseOffset + Math.round(basePot / step) * step;
    else if (preset === "pot15") target = baseOffset + Math.round((basePot * 1.5) / step) * step;
    else if (preset === "pot2") target = baseOffset + Math.round((basePot * 2.0) / step) * step;
    else if (preset === "max") target = maxVal;

    const clamped = Math.max(minVal, Math.min(maxVal, target));
    const minAmt = Number(els.betSlider.dataset.minAmt || 0);
    const maxAmt = Number(els.betSlider.dataset.maxAmt || maxVal);
    els.betSlider.value = String(amountToSliderPos(clamped, minAmt, maxAmt));
    els.betInput.value = String(clamped);
    state.betAmountModified = clamped > state.turnDefaultAmount;
    updateDefaultActionHighlight();
    els.betInput.focus();
  });
});

function syncBetInputFromKey(nextStr) {
  els.betInput.value = nextStr;
  const val = Number(nextStr);
  if (nextStr !== "" && Number.isFinite(val)) {
    const minAmt = Number(els.betSlider.dataset.minAmt || 0);
    const maxAmt = Number(els.betSlider.dataset.maxAmt || 0);
    els.betSlider.value = String(amountToSliderPos(val, minAmt, maxAmt));
  }
  state.betAmountModified = nextStr !== "" && Number.isFinite(val) && val > state.turnDefaultAmount;
  updateDefaultActionHighlight();
  if (document.activeElement !== els.betInput) {
    els.betInput.focus();
  }
  try {
    const len = els.betInput.value.length;
    els.betInput.setSelectionRange(len, len);
  } catch {
    // input[type=number] does not support setSelectionRange in some browsers
  }
}

document.addEventListener("click", (e) => {
  if (!state.shortcutsOpen) return;
  if (e.target && e.target.closest(".shortcuts-wrap")) return;
  state.shortcutsOpen = false;
  state.lastActionKey = "";
  const tbl = state.tableStates[state.selectedTab];
  if (tbl) renderActionDock(tbl);
});

window.addEventListener(
  "keydown",
  (e) => {
    if (e.key === "Escape") {
      if (els.appDialogModal && !els.appDialogModal.classList.contains("hidden")) {
        els.appDialogCancel?.click();
        return;
      }
      if (els.createModal && !els.createModal.classList.contains("hidden")) {
        closeCreateTableModal();
        return;
      }
      if (els.styleModal && !els.styleModal.classList.contains("hidden")) {
        closeStyleModal();
        return;
      }
      if (state.shortcutsOpen) {
        state.shortcutsOpen = false;
        state.lastActionKey = "";
        const tbl = state.tableStates[state.selectedTab];
        if (tbl) renderActionDock(tbl);
        return;
      }
    }
    if (e.ctrlKey || e.metaKey || e.altKey) return;
    if (!els.loginScreen.classList.contains("hidden")) return;
    if (
      !els.createModal.classList.contains("hidden") ||
      !els.styleModal.classList.contains("hidden") ||
      (els.appDialogModal && !els.appDialogModal.classList.contains("hidden"))
    ) {
      return;
    }
    if (isTextEntryTarget(e.target)) return;
    if (
      state.selectedTab === "tables" ||
      state.selectedTab === "bankroll" ||
      state.selectedTab === "options" ||
      state.selectedTab === "admin"
    ) {
      return;
    }
    const table = state.tableStates[state.selectedTab];
    const turn = table?.hand?.turn;
    if (!turn || turn.player !== state.viewer) {
      // Allow pre-selecting actions via keyboard shortcuts before hero's turn
      const { canPreAct, facingToCall } = getPreActionContext(table);
      if (canPreAct) {
        const k = e.key.toLowerCase();
        if (e.key === "Escape" && state.preActions.has(table.table_id)) {
          e.preventDefault();
          state.preActions.delete(table.table_id);
          state.lastActionKey = "";
          renderActionDock(table);
        } else if (k === "f") {
          e.preventDefault();
          togglePreAction(table, facingToCall > 0 ? "fold" : "check_fold", 0);
        } else if (k === "x" && facingToCall === 0) {
          e.preventDefault();
          togglePreAction(table, "check", 0);
        } else if (k === "c") {
          e.preventDefault();
          togglePreAction(
            table,
            facingToCall > 0 ? "call_exact" : "call_any",
            facingToCall > 0 ? facingToCall : 0
          );
        }
      }
      return;
    }

    const betVisible = els.betControls && !els.betControls.classList.contains("hidden");
    if (betVisible && /^[0-9]$/.test(e.key)) {
      const streetKey = `${table.table_id}:${table.hand?.hand_id || ""}:${table.hand?.street || ""}`;
      if (state.betTypedStreetKey !== streetKey || !state.betTypedInTurn) {
        e.preventDefault();
        state.betTypedStreetKey = streetKey;
        state.betTypedInTurn = true;
        syncBetInputFromKey(e.key);
        return;
      }
      if (document.activeElement !== els.betInput) {
        e.preventDefault();
        syncBetInputFromKey(`${els.betInput.value || ""}${e.key}`);
        return;
      }
      return;
    }
    if (betVisible && e.key === "Backspace" && document.activeElement !== els.betInput) {
      e.preventDefault();
      const cur = String(els.betInput.value || "");
      syncBetInputFromKey(cur.slice(0, -1));
      return;
    }

    if (e.key === "Enter") {
      const tag = e.target?.tagName;
      if (tag === "BUTTON" || tag === "A" || tag === "SUMMARY") return;
      e.preventDefault();
      const defaultAct = getDefaultAction(turn);
      if (defaultAct) submitPlayerAction(defaultAct, turn);
      return;
    }

    const act = findShortcutAction(e.key, turn.options);
    if (act) {
      e.preventDefault();
      submitPlayerAction(act, turn);
    }
  },
  true
);

/* ==================== CREATE TABLE MODAL ==================== */

let selectedSeatCount = 6;

function syncModalBlindDerived(sbValue) {
  const sb = Math.max(1, Math.trunc(Number(sbValue) || 10));
  const bb = sb * 2;
  const minBuy = bb * 20;
  const defBuy = bb * 100;
  const maxBuy = bb * 300;
  els.newTableBbLabel.textContent = `Big Blind: $${bb.toLocaleString()}`;
  els.newTableBuyin.value = String(defBuy);
  els.newTableBuyin.min = String(minBuy);
  els.newTableMaxBuyin.value = String(maxBuy);
  els.newTableMaxBuyin.min = String(minBuy);
  els.newTableBuyinRange.textContent = `Min $${minBuy.toLocaleString()} (20 BB)`;
  if (els.newTableRakeCap) {
    const defCap = bb * 3;
    els.newTableRakeCap.value = String(defCap);
    if (els.newTableRakeHint) {
      const curPct = Number(els.newTableRakePct?.value ?? 5);
      els.newTableRakeHint.textContent = `Default ${curPct}% capped at 3 BB ($${defCap.toLocaleString()}) · $0 cap = uncapped`;
    }
  }
}

const TABLE_NAME_POOL = [
  "Bellagio Room",
  "Monte Carlo",
  "Bobby's Room",
  "Mayfair Club",
  "Velvet Lounge",
  "Venetian Salon",
  "Mirage Suite",
  "Aria Penthouse",
  "Wynn Terrace",
  "Crockfords",
  "Macau VIP",
  "Baden-Baden",
  "Golden Nugget",
  "Bicycle Club",
  "Commerce Salon",
  "Ritz Parlour",
  "Gilded Felt",
  "Crown Room",
  "Emerald Salon",
  "Grand Casino",
  "St. James Club",
  "Silver Fox",
  "Royal Parlour",
  "Obsidian Lounge",
];

function generateDefaultTableName() {
  const used = new Set((state.room?.tables || []).map((t) => String(t.name || "").toLowerCase()));
  const available = TABLE_NAME_POOL.filter((n) => !used.has(n.toLowerCase()));
  if (available.length) {
    return available[Math.floor(Math.random() * available.length)];
  }
  const suffixes = ["II", "III", "IV", "V", "VI"];
  for (const s of suffixes) {
    const cands = TABLE_NAME_POOL.map((n) => `${n} ${s}`).filter((n) => !used.has(n.toLowerCase()));
    if (cands.length) return cands[Math.floor(Math.random() * cands.length)];
  }
  return `Salon ${(state.room?.tables?.length || 0) + 1}`;
}

let selectedGameType = "cash";

function syncTournamentModalDerived() {
  const buyIn = Math.max(0, Math.trunc(Number(els.newTournBuyin?.value) || 0));
  const chips = Math.max(100, Math.trunc(Number(els.newTournChips?.value) || 5000));
  const sb = Math.max(1, Math.trunc(Number(els.newTournSb?.value) || 25));
  const bb = sb * 2;
  if (els.newTournBots) {
    els.newTournBots.max = String(selectedSeatCount);
    const curBots = Math.max(0, Math.min(selectedSeatCount, Math.trunc(Number(els.newTournBots.value) || 0)));
    if (String(curBots) !== els.newTournBots.value && els.newTournBots.value !== "") {
      els.newTournBots.value = String(curBots);
    }
    const humanSlots = Math.max(0, selectedSeatCount - curBots);
    if (els.newTournSeatsSummary) {
      els.newTournSeatsSummary.textContent =
        humanSlots === 0
          ? `${curBots} bots (starts immediately)`
          : `${curBots} bot${curBots === 1 ? "" : "s"} + ${humanSlots} human seat${humanSlots === 1 ? "" : "s"} (starts at ${selectedSeatCount}/${selectedSeatCount})`;
    }
  }
  if (els.newTournPoolPreview) {
    els.newTournPoolPreview.textContent = `Est. Prize Pool: ${fmtMoney(buyIn * selectedSeatCount)}`;
  }
  if (els.newTournBbLabel) {
    els.newTournBbLabel.textContent = `/ ${bb.toLocaleString()}`;
  }
  if (els.newTournBbDepth) {
    els.newTournBbDepth.textContent = `${Math.round(chips / bb)} BB deep`;
  }
}

function syncTableGpuOptionAvailability() {
  if (!els.newTableFullGpu) return;
  const noBots =
    selectedGameType === "tournament"
      ? Math.max(0, Math.trunc(Number(els.newTournBots?.value ?? 0))) === 0
      : Boolean(els.newTableHumanOnly?.checked);
  els.newTableFullGpu.disabled = noBots;
  if (noBots) els.newTableFullGpu.checked = false;
  if (els.tableGpuField) {
    els.tableGpuField.style.opacity = noBots ? "0.5" : "";
  }
}

function setModalGameType(type) {
  selectedGameType = type === "tournament" ? "tournament" : "cash";
  if (els.gameTypePills) {
    els.gameTypePills.querySelectorAll(".choice-pill").forEach((b) => {
      b.classList.toggle("active", b.dataset.gameType === selectedGameType);
    });
  }
  if (els.cashTableFields) {
    els.cashTableFields.classList.toggle("hidden", selectedGameType !== "cash");
  }
  if (els.cashHumanOnlyField) {
    els.cashHumanOnlyField.classList.toggle("hidden", selectedGameType !== "cash");
  }
  if (els.tournamentTableFields) {
    els.tournamentTableFields.classList.toggle("hidden", selectedGameType !== "tournament");
  }
  if (selectedGameType === "tournament") {
    syncTournamentModalDerived();
  }
  syncTableGpuOptionAvailability();
  syncBotPickerLimit();
}

const selectedModalBots = new Set();

function getModalBotTargetCount() {
  if (selectedGameType === "tournament") {
    return Math.max(0, Math.min(selectedSeatCount, Math.trunc(Number(els.newTournBots?.value ?? 0))));
  }
  if (els.newTableHumanOnly?.checked) return 0;
  return selectedSeatCount;
}

function getAvailableBotRoster() {
  const roster = state.room?.bot_roster;
  if (Array.isArray(roster) && roster.length > 0) return roster;
  return [
    "Negreanu", "Ivey", "Jungleman", "Moneymaker", "Hellmuth", "Brunson",
    "Dwan", "Galfond", "Antonius", "Polk", "Seidel", "Esfandiari",
    "Selbst", "Mercier", "Chidwick", "Holz", "Kenney", "Foxen",
    "Haxton", "Bonomo", "Mateos", "Hansen", "Laak", "Koon", "SlickVic",
  ];
}

function randomizeBotSelection() {
  selectedModalBots.clear();
  const target = getModalBotTargetCount();
  const pool = [...getAvailableBotRoster()];
  for (let i = pool.length - 1; i > 0; i--) {
    const j = Math.floor(Math.random() * (i + 1));
    [pool[i], pool[j]] = [pool[j], pool[i]];
  }
  for (let i = 0; i < Math.min(target, pool.length); i++) {
    selectedModalBots.add(pool[i]);
  }
  renderBotPicker();
}

function syncBotPickerLimit() {
  const target = getModalBotTargetCount();
  if (selectedModalBots.size > target) {
    const keep = Array.from(selectedModalBots).slice(0, target);
    selectedModalBots.clear();
    keep.forEach((b) => selectedModalBots.add(b));
  }
  renderBotPicker();
}

function renderBotPicker() {
  if (!els.tableBotPickerField || !els.botPickerGrid) return;
  const target = getModalBotTargetCount();
  els.tableBotPickerField.classList.toggle("hidden", target <= 0);
  if (els.botPickerCount) {
    els.botPickerCount.textContent = `(${selectedModalBots.size} / ${target} selected)`;
  }
  if (target <= 0) return;
  const roster = getAvailableBotRoster();
  els.botPickerGrid.innerHTML = "";
  for (const name of roster) {
    const btn = document.createElement("button");
    btn.type = "button";
    const isSel = selectedModalBots.has(name);
    btn.className = "bot-pick-pill" + (isSel ? " is-selected" : "") + (name === "SlickVic" ? " is-maniac" : "");
    btn.textContent = name === "SlickVic" ? "🔥 SlickVic" : name;
    btn.title = name === "SlickVic" ? "Loose, hyper-aggressive tricky maniac" : `Toggle ${name}`;
    btn.addEventListener("click", () => {
      if (selectedModalBots.has(name)) {
        selectedModalBots.delete(name);
      } else {
        const limit = getModalBotTargetCount();
        if (selectedModalBots.size >= limit) {
          showToast(`Max ${limit} bots for this table — deselect one first`);
          return;
        }
        selectedModalBots.add(name);
      }
      renderBotPicker();
    });
    els.botPickerGrid.appendChild(btn);
  }
}

function openCreateTableModal() {
  if (!state.user) return;
  if (!state.user.is_admin) {
    const myCreated = (state.room?.tables || []).filter(
      (t) => t.created_by === state.viewer
    ).length;
    if (myCreated >= 2) {
      showToast("Standard users can have at most 2 active tables at a time");
      return;
    }
  }
  setModalGameType("cash");
  els.newTableName.value = generateDefaultTableName();
  els.newTableSb.value = "10";
  if (els.newTournBuyin) els.newTournBuyin.value = "100";
  if (els.newTournChips) els.newTournChips.value = "5000";
  if (els.newTournSb) els.newTournSb.value = "25";
  if (els.newTournLvlMins) els.newTournLvlMins.value = "5";
  if (els.newTournPayout) els.newTournPayout.value = "standard";
  if (els.newTournLatereg) els.newTournLatereg.value = "2";
  if (els.newTournRebuy) els.newTournRebuy.checked = false;
  if (els.newTournBots) els.newTournBots.value = "5";
  if (els.newTableHumanOnly) els.newTableHumanOnly.checked = false;
  if (els.newTableFullGpu) els.newTableFullGpu.checked = false;
  selectedSeatCount = 6;
  els.blindPresets.querySelectorAll(".choice-pill").forEach((b) => {
    b.classList.toggle("active", b.dataset.sb === "10");
  });
  els.seatCountPills.querySelectorAll(".choice-pill").forEach((b) => {
    b.classList.toggle("active", b.dataset.seats === "6");
  });
  if (els.tournBuyinPresets) {
    els.tournBuyinPresets.querySelectorAll(".choice-pill").forEach((b) => {
      b.classList.toggle("active", b.dataset.tbuyin === "100");
    });
  }
  if (els.tournChipsPresets) {
    els.tournChipsPresets.querySelectorAll(".choice-pill").forEach((b) => {
      b.classList.toggle("active", b.dataset.tchips === "5000");
    });
  }
  if (els.tournSpeedPresets) {
    els.tournSpeedPresets.querySelectorAll(".choice-pill").forEach((b) => {
      b.classList.toggle("active", b.dataset.tmins === "5");
    });
  }
  syncModalBlindDerived(10);
  syncTournamentModalDerived();
  syncTableGpuOptionAvailability();
  randomizeBotSelection();
  els.createModal.classList.remove("hidden");
  requestAnimationFrame(() => {
    els.newTableName.focus();
    els.newTableName.select();
  });
}

function closeCreateTableModal() {
  els.createModal.classList.add("hidden");
}

els.btnCloseModal.addEventListener("click", closeCreateTableModal);
els.btnCancelModal.addEventListener("click", closeCreateTableModal);
els.createModal.addEventListener("click", (e) => {
  if (e.target === els.createModal) closeCreateTableModal();
});

if (els.gameTypePills) {
  els.gameTypePills.querySelectorAll(".choice-pill").forEach((btn) => {
    btn.addEventListener("click", () => setModalGameType(btn.dataset.gameType));
  });
}
if (els.tournBuyinPresets) {
  els.tournBuyinPresets.querySelectorAll(".choice-pill").forEach((btn) => {
    btn.addEventListener("click", () => {
      if (els.newTournBuyin) els.newTournBuyin.value = btn.dataset.tbuyin;
      els.tournBuyinPresets.querySelectorAll(".choice-pill").forEach((b) => b.classList.toggle("active", b === btn));
      syncTournamentModalDerived();
    });
  });
}
if (els.tournChipsPresets) {
  els.tournChipsPresets.querySelectorAll(".choice-pill").forEach((btn) => {
    btn.addEventListener("click", () => {
      if (els.newTournChips) els.newTournChips.value = btn.dataset.tchips;
      els.tournChipsPresets.querySelectorAll(".choice-pill").forEach((b) => b.classList.toggle("active", b === btn));
      syncTournamentModalDerived();
    });
  });
}
if (els.tournSpeedPresets) {
  els.tournSpeedPresets.querySelectorAll(".choice-pill").forEach((btn) => {
    btn.addEventListener("click", () => {
      if (els.newTournLvlMins) els.newTournLvlMins.value = btn.dataset.tmins;
      els.tournSpeedPresets.querySelectorAll(".choice-pill").forEach((b) => b.classList.toggle("active", b === btn));
    });
  });
}
[els.newTournBuyin, els.newTournChips, els.newTournSb, els.newTournBots].forEach((inp) => {
  if (inp)
    inp.addEventListener("input", () => {
      syncTournamentModalDerived();
      syncTableGpuOptionAvailability();
      syncBotPickerLimit();
    });
});
if (els.newTableHumanOnly) {
  els.newTableHumanOnly.addEventListener("change", () => {
    syncTableGpuOptionAvailability();
    syncBotPickerLimit();
  });
}
if (els.btnRandomizeBots) {
  els.btnRandomizeBots.addEventListener("click", randomizeBotSelection);
}
if (els.btnClearBots) {
  els.btnClearBots.addEventListener("click", () => {
    selectedModalBots.clear();
    renderBotPicker();
  });
}

const playerCtxMenuEl = document.getElementById("player-context-menu");

function closePlayerContextMenu() {
  if (!playerCtxMenuEl) return;
  playerCtxMenuEl.classList.add("hidden");
  playerCtxMenuEl.innerHTML = "";
}

function openPlayerContextMenu(event, playerName) {
  if (!playerCtxMenuEl) return;
  const tid = state.selectedTab;
  const table = tid ? state.tableStates[tid] : null;
  if (!table || table.is_simulation) return;
  const seat = (table.seats || []).find((s) => s.name === playerName);
  if (!seat) return;

  const isAdmin = Boolean(state.user?.is_admin);
  const canReplaceBot =
    isAdmin &&
    seat.is_bot &&
    !(table.game_type === "tournament" && table.tournament?.status !== "registering");

  if (!canReplaceBot) {
    closePlayerContextMenu();
    return;
  }

  event.preventDefault();
  event.stopPropagation();

  const seatedNames = new Set((table.seats || []).map((s) => s.name));
  const pendingMap = table.pending_bot_replacements || {};
  const pendingTarget = Object.prototype.hasOwnProperty.call(pendingMap, playerName)
    ? pendingMap[playerName] || "Random Bot"
    : null;
  const queuedTargets = new Set(
    Object.entries(pendingMap)
      .filter(([k, v]) => k !== playerName && Boolean(v))
      .map(([, v]) => v)
  );
  const availableBots = getAvailableBotRoster().filter(
    (b) => !seatedNames.has(b) && !queuedTargets.has(b)
  );

  playerCtxMenuEl.innerHTML = "";

  const header = document.createElement("div");
  header.className = "player-ctx-header";
  header.innerHTML = `
    <span class="player-ctx-name">${esc(playerName)}</span>
    <span class="player-ctx-tag">${seat.is_bot ? "Bot" : "Player"}</span>
  `;
  playerCtxMenuEl.appendChild(header);

  if (pendingTarget) {
    const pend = document.createElement("div");
    pend.className = "player-ctx-pending";
    pend.textContent = `Queued next hand → ${pendingTarget}`;
    playerCtxMenuEl.appendChild(pend);
  }

  const label = document.createElement("div");
  label.className = "player-ctx-section-label";
  label.textContent = "Replace Bot (Next Hand)";
  playerCtxMenuEl.appendChild(label);

  const list = document.createElement("div");
  list.className = "player-ctx-list";

  const makeItem = (labelText, targetBot, extraClass = "") => {
    const btn = document.createElement("button");
    btn.type = "button";
    btn.className = "player-ctx-item" + (extraClass ? ` ${extraClass}` : "");
    btn.textContent = labelText;
    btn.addEventListener("click", (ev) => {
      ev.stopPropagation();
      sendMsg({
        type: "REPLACE_BOT",
        table_id: tid,
        bot_name: playerName,
        new_bot_name: targetBot,
      });
      closePlayerContextMenu();
    });
    return btn;
  };

  list.appendChild(makeItem("🎲 Random Bot", null));
  for (const bname of availableBots) {
    list.appendChild(
      makeItem(
        bname === "SlickVic" ? "🔥 SlickVic" : bname,
        bname,
        bname === "SlickVic" ? "is-maniac" : ""
      )
    );
  }
  playerCtxMenuEl.appendChild(list);

  playerCtxMenuEl.classList.remove("hidden");
  const rect = playerCtxMenuEl.getBoundingClientRect();
  const pad = 10;
  let left = event.clientX;
  let top = event.clientY;
  if (left + rect.width + pad > window.innerWidth) {
    left = Math.max(pad, window.innerWidth - rect.width - pad);
  }
  if (top + rect.height + pad > window.innerHeight) {
    top = Math.max(pad, window.innerHeight - rect.height - pad);
  }
  playerCtxMenuEl.style.left = `${left}px`;
  playerCtxMenuEl.style.top = `${top}px`;
}

document.addEventListener("click", (e) => {
  if (playerCtxMenuEl && !playerCtxMenuEl.classList.contains("hidden") && !playerCtxMenuEl.contains(e.target)) {
    closePlayerContextMenu();
  }
});
document.addEventListener("keydown", (e) => {
  if (e.key === "Escape") closePlayerContextMenu();
});
window.addEventListener("resize", closePlayerContextMenu);

els.blindPresets.querySelectorAll(".choice-pill").forEach((btn) => {
  btn.addEventListener("click", () => {
    const sb = Number(btn.dataset.sb);
    els.newTableSb.value = String(sb);
    els.blindPresets.querySelectorAll(".choice-pill").forEach((b) => {
      b.classList.toggle("active", b === btn);
    });
    syncModalBlindDerived(sb);
  });
});

els.newTableSb.addEventListener("input", () => {
  const sb = Number(els.newTableSb.value);
  els.blindPresets.querySelectorAll(".choice-pill").forEach((b) => {
    b.classList.toggle("active", Number(b.dataset.sb) === sb);
  });
  if (Number.isFinite(sb) && sb >= 1) {
    syncModalBlindDerived(sb);
  }
});

els.seatCountPills.querySelectorAll(".choice-pill").forEach((btn) => {
  btn.addEventListener("click", () => {
    selectedSeatCount = Number(btn.dataset.seats);
    els.seatCountPills.querySelectorAll(".choice-pill").forEach((b) => {
      b.classList.toggle("active", b === btn);
    });
    syncTournamentModalDerived();
    syncBotPickerLimit();
  });
});

els.createForm.addEventListener("submit", (e) => {
  e.preventDefault();
  const name = els.newTableName.value.trim();
  if (!name) {
    showToast("Please enter a table title");
    return;
  }
  if (selectedGameType === "tournament") {
    const buyIn = Math.trunc(Number(els.newTournBuyin?.value ?? 100));
    const chips = Math.trunc(Number(els.newTournChips?.value ?? 5000));
    const sb = Math.trunc(Number(els.newTournSb?.value ?? 25));
    const lvlMins = Math.trunc(Number(els.newTournLvlMins?.value ?? 5));
    const lateReg = Math.trunc(Number(els.newTournLatereg?.value ?? 2));
    const bots = Math.max(0, Math.min(selectedSeatCount, Math.trunc(Number(els.newTournBots?.value ?? 0))));
    sendMsg({
      type: "CREATE_TABLE",
      name,
      game_type: "tournament",
      small_blind: sb,
      max_seats: selectedSeatCount,
      bot_count: bots,
      selected_bots: bots > 0 ? Array.from(selectedModalBots).slice(0, bots) : [],
      default_buy_in: buyIn,
      starting_chips: chips,
      blind_level_minutes: lvlMins,
      payout_structure: els.newTournPayout?.value || "standard",
      late_reg_levels: lateReg,
      allow_rebuy: Boolean(els.newTournRebuy?.checked),
      human_only: bots === 0,
      full_gpu: bots > 0 && Boolean(els.newTableFullGpu?.checked),
    });
    return;
  }
  const sb = Number(els.newTableSb.value);
  const buyIn = Number(els.newTableBuyin.value);
  const maxBuyIn = Number(els.newTableMaxBuyin.value);
  if (maxBuyIn < buyIn) {
    showToast("Maximum buy-in must be at least the default buy-in");
    return;
  }
  const isHumanOnly = Boolean(els.newTableHumanOnly?.checked);
  const rakePct = Math.max(0, Math.min(20, Number(els.newTableRakePct?.value ?? 5)));
  const rakeCap = Math.max(0, Math.trunc(Number(els.newTableRakeCap?.value ?? sb * 6)));
  sendMsg({
    type: "CREATE_TABLE",
    name,
    game_type: "cash",
    small_blind: sb,
    max_seats: selectedSeatCount,
    selected_bots: !isHumanOnly ? Array.from(selectedModalBots).slice(0, selectedSeatCount) : [],
    default_buy_in: buyIn,
    max_buy_in: maxBuyIn,
    human_only: isHumanOnly,
    full_gpu: !isHumanOnly && Boolean(els.newTableFullGpu?.checked),
    rake_pct: rakePct,
    rake_cap: rakeCap,
  });
});

if (els.rakePresets) {
  els.rakePresets.querySelectorAll("[data-rake-pct]").forEach((btn) => {
    btn.addEventListener("click", () => {
      const pct = btn.dataset.rakePct;
      if (els.newTableRakePct) els.newTableRakePct.value = pct;
      els.rakePresets.querySelectorAll(".choice-pill").forEach((b) => b.classList.remove("active"));
      btn.classList.add("active");
    });
  });
}

function fmtUptime(totalSeconds) {
  const s = Math.max(0, Math.floor(Number(totalSeconds) || 0));
  const days = Math.floor(s / 86400);
  const hrs = Math.floor((s % 86400) / 3600);
  const mins = Math.floor((s % 3600) / 60);
  const secs = s % 60;
  if (days > 0) return `${days}d ${hrs}h ${mins}m`;
  if (hrs > 0) return `${hrs}h ${mins}m ${secs}s`;
  if (mins > 0) return `${mins}m ${secs}s`;
  return `${secs}s`;
}

function fmtDollarDec(val) {
  const n = Number(val || 0);
  if (Math.abs(n) >= 1_000_000) {
    return `$${(n / 1_000_000).toFixed(2).replace(/\.?0+$/, "")}M`;
  }
  if (Math.abs(n) >= 100) {
    return `$${Math.round(n).toLocaleString()}`;
  }
  return `$${n.toLocaleString(undefined, { minimumFractionDigits: n % 1 === 0 ? 0 : 2, maximumFractionDigits: 2 })}`;
}

async function loadRakeModalStats(tableId) {
  if (!tableId || !els.rakeStatsBody) return;
  state.rakeModalTableId = tableId;
  els.rakeStatsBody.innerHTML = `<div class="muted" style="font-size:13px;">Loading rake metrics…</div>`;
  try {
    const res = await apiFetch(`/api/admin/tables/${encodeURIComponent(tableId)}/rake`);
    if (!res.ok) {
      const err = await res.json().catch(() => ({}));
      els.rakeStatsBody.innerHTML = `<div class="neg">${esc(err.detail || "Failed to load rake stats")}</div>`;
      return;
    }
    const { rake: r } = await res.json();
    if (els.rakeModalTitle) els.rakeModalTitle.textContent = `${r.table_name} — Rake Inspector`;
    if (els.rakeModalSubtitle) {
      const cfgStr = r.rake_pct > 0
        ? `${r.rake_pct}%${r.rake_cap > 0 ? ` · Cap ${fmtMoney(r.rake_cap)}` : " · Uncapped"}`
        : "Rake Off (0%)";
      els.rakeModalSubtitle.textContent = `${r.blinds} Cash · ${cfgStr} · Running ${fmtUptime(r.uptime_seconds)}`;
    }
    if (els.rakeEditPct) els.rakeEditPct.value = String(r.rake_pct);
    if (els.rakeEditCap) els.rakeEditCap.value = String(r.rake_cap);

    const dailyRows = (r.daily_breakdown || []).length
      ? r.daily_breakdown
          .map(
            (d) => `
          <tr>
            <td>${esc(d.date)}</td>
            <td>${d.hands}</td>
            <td class="pos">${fmtMoney(d.rake)}</td>
          </tr>`
          )
          .join("")
      : `<tr><td colspan="3" class="muted" style="text-align:center;">No raked hands recorded yet.</td></tr>`;

    const recentRows = (r.recent_rakes || []).length
      ? r.recent_rakes
          .slice(0, 10)
          .map(
            (h) => `
          <tr>
            <td>#${h.hand_number}</td>
            <td>${fmtMoney(h.pot)}</td>
            <td class="pos">${fmtMoney(h.rake)}</td>
          </tr>`
          )
          .join("")
      : `<tr><td colspan="3" class="muted" style="text-align:center;">No raked hands yet.</td></tr>`;

    els.rakeStatsBody.innerHTML = `
      <div class="rake-kpi-grid">
        <div class="rake-kpi-card">
          <span class="rake-kpi-label">Total Rake</span>
          <span class="rake-kpi-value is-gold">${fmtMoney(r.total_rake)}</span>
          <span class="rake-kpi-sub">${r.raked_hands} / ${r.total_hands} hands raked</span>
        </div>
        <div class="rake-kpi-card">
          <span class="rake-kpi-label">Table Uptime</span>
          <span class="rake-kpi-value">${fmtUptime(r.uptime_seconds)}</span>
          <span class="rake-kpi-sub">Since ${new Date(r.created_at * 1000).toLocaleString()}</span>
        </div>
        <div class="rake-kpi-card">
          <span class="rake-kpi-label">Avg Hourly Rake</span>
          <span class="rake-kpi-value" title="$${Number(r.avg_hourly || 0).toLocaleString()}/hr">${fmtDollarDec(r.avg_hourly)}<span class="rake-kpi-unit">/hr</span></span>
          <span class="rake-kpi-sub">Last 1h: ${fmtMoney(r.last_1h_rake)}</span>
        </div>
        <div class="rake-kpi-card">
          <span class="rake-kpi-label">Avg Daily Rake</span>
          <span class="rake-kpi-value" title="$${Number(r.avg_daily || 0).toLocaleString()}/day">${fmtDollarDec(r.avg_daily)}<span class="rake-kpi-unit">/day</span></span>
          <span class="rake-kpi-sub">Last 24h: ${fmtMoney(r.last_24h_rake)}</span>
        </div>
        <div class="rake-kpi-card">
          <span class="rake-kpi-label">Avg / Hand</span>
          <span class="rake-kpi-value">${fmtDollarDec(r.avg_per_hand)}</span>
          <span class="rake-kpi-sub">Raked hand avg: ${fmtDollarDec(r.avg_per_raked_hand)}</span>
        </div>
        <div class="rake-kpi-card">
          <span class="rake-kpi-label">Last 7 Days</span>
          <span class="rake-kpi-value">${fmtMoney(r.last_7d_rake)}</span>
          <span class="rake-kpi-sub">No Flop, No Drop</span>
        </div>
      </div>

      <div>
        <div class="rake-section-title">Daily Breakdown (UTC)</div>
        <table class="rake-table">
          <thead><tr><th>Date</th><th>Raked Hands</th><th>Rake</th></tr></thead>
          <tbody>${dailyRows}</tbody>
        </table>
      </div>

      <div>
        <div class="rake-section-title">Recent Raked Hands</div>
        <table class="rake-table">
          <thead><tr><th>Hand</th><th>Pot</th><th>Rake</th></tr></thead>
          <tbody>${recentRows}</tbody>
        </table>
      </div>
    `;
  } catch (err) {
    els.rakeStatsBody.innerHTML = `<div class="neg">Error loading rake stats</div>`;
  }
}

function openRakeModal(tableId) {
  if (!els.rakeModal || !tableId) return;
  els.rakeModal.classList.remove("hidden");
  loadRakeModalStats(tableId);
}

function closeRakeModal() {
  if (els.rakeModal) els.rakeModal.classList.add("hidden");
  state.rakeModalTableId = null;
}

if (els.btnAdminRake) {
  els.btnAdminRake.addEventListener("click", () => {
    const tid = state.selectedTab;
    if (tid && state.tableStates[tid]) openRakeModal(tid);
  });
}
if (els.btnAdminLlmLoad) {
  els.btnAdminLlmLoad.addEventListener("click", async () => {
    const model_id = els.adminLlmModel?.value || undefined;
    const device = els.adminLlmDevice?.value || undefined;
    if (els.btnAdminLlmLoad) {
      els.btnAdminLlmLoad.disabled = true;
      els.btnAdminLlmLoad.textContent = "Loading…";
    }
    if (els.adminLlmStatus) {
      els.adminLlmStatus.textContent = "Loading…";
      els.adminLlmStatus.className = "pill pill-gold";
    }
    showToast("Loading Bot Chat LLM onto GPU…", true);
    try {
      const res = await apiFetch("/api/admin/llm-chat/load", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ model_id, device }),
      });
      const data = await res.json().catch(() => ({}));
      if (data.llm) {
        if (state.room) state.room.admin_llm_chat = data.llm;
        renderAdminLlmChat(data.llm);
        if (data.llm.status === "loaded") {
          showToast(`Bot Chat LLM loaded on ${data.llm.device}`, true);
        } else if (data.llm.error) {
          showToast(`Failed to load LLM: ${data.llm.error}`);
        }
      }
    } catch (_) {
      showToast("Failed to load Bot Chat LLM");
    }
  });
}
if (els.btnAdminLlmUnload) {
  els.btnAdminLlmUnload.addEventListener("click", async () => {
    try {
      const res = await apiFetch("/api/admin/llm-chat/unload", { method: "POST" });
      const data = await res.json().catch(() => ({}));
      if (data.llm) {
        if (state.room) state.room.admin_llm_chat = data.llm;
        renderAdminLlmChat(data.llm);
        showToast("Bot Chat LLM unloaded — GPU VRAM freed", true);
      }
    } catch (_) {
      showToast("Failed to unload Bot Chat LLM");
    }
  });
}
if (els.adminLlmEnabled) {
  els.adminLlmEnabled.addEventListener("change", async () => {
    try {
      const res = await apiFetch("/api/admin/llm-chat", {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ enabled: els.adminLlmEnabled.checked }),
      });
      const data = await res.json().catch(() => ({}));
      if (data.llm) {
        if (state.room) state.room.admin_llm_chat = data.llm;
        renderAdminLlmChat(data.llm);
      }
    } catch (_) {}
  });
}
if (els.btnAdminRakeRefresh) {
  els.btnAdminRakeRefresh.addEventListener("click", async (e) => {
    e.preventDefault();
    e.stopPropagation();
    try {
      const res = await apiFetch("/api/admin/rake");
      if (res.ok) {
        const data = await res.json();
        if (state.room) state.room.admin_rake_overview = data.rake;
        renderAdminRakeOverview(data.rake, { force: true });
      }
    } catch (_) {}
  });
}
if (els.btnCloseRakeModal) {
  els.btnCloseRakeModal.addEventListener("click", closeRakeModal);
}
if (els.btnRefreshRakeModal) {
  els.btnRefreshRakeModal.addEventListener("click", () => {
    if (state.rakeModalTableId) loadRakeModalStats(state.rakeModalTableId);
  });
}
if (els.rakeModal) {
  els.rakeModal.addEventListener("click", (e) => {
    if (e.target === els.rakeModal) closeRakeModal();
  });
}
if (els.rakeEditForm) {
  els.rakeEditForm.addEventListener("submit", (e) => {
    e.preventDefault();
    const tid = state.rakeModalTableId;
    if (!tid) return;
    const pct = Number(els.rakeEditPct.value);
    const cap = Math.trunc(Number(els.rakeEditCap.value));
    if (!Number.isFinite(pct) || pct < 0 || pct > 20) {
      showToast("Rake % must be between 0 and 20");
      return;
    }
    if (!Number.isFinite(cap) || cap < 0) {
      showToast("Rake cap must be 0 or greater");
      return;
    }
    sendMsg({ type: "SET_TABLE_RAKE", table_id: tid, rake_pct: pct, rake_cap: cap });
  });
}

async function bootstrapAuth() {
  // Check either the tab's sessionStorage token or the persistent 24h HttpOnly session cookie.
  try {
    const res = await apiFetch("/api/me");
    const data = await res.json();
    if (data.authenticated && data.user) {
      enterAuthenticatedApp(data.user, data.token || state.token);
    } else {
      showLoginScreen();
    }
  } catch (_) {
    showLoginScreen("Unable to reach server");
  }
}

function setupSidebarResizer() {
  const resizer = document.getElementById("sidebar-resizer");
  const collapseBtn = document.getElementById("btn-collapse-sidebar");
  const expandBtn = document.getElementById("btn-expand-sidebar");
  const historyPopup = els.historyPopup || document.getElementById("history-popup");
  const toggleHistoryBtn = document.getElementById("btn-toggle-history");
  const closeHistoryPopupBtn = els.btnCloseHistoryPopup || document.getElementById("btn-close-history-popup");
  const workspace = els.tableView;
  if (!resizer || !workspace) return;

  const DEFAULT_WIDTH = 296;
  const MIN_WIDTH = 240;
  const STORAGE_KEY = "poker_sidebar_width";
  const COLLAPSE_KEY = "poker_sidebar_collapsed";

  const maxAllowed = () => Math.max(MIN_WIDTH + 60, Math.min(720, Math.floor(window.innerWidth * 0.55)));
  const clampWidth = (w) => Math.round(Math.max(MIN_WIDTH, Math.min(maxAllowed(), w)));

  let relayoutRaf = 0;
  const scheduleRelayout = () => {
    if (relayoutRaf) return;
    relayoutRaf = requestAnimationFrame(() => {
      relayoutRaf = 0;
      const table = state.tableStates[state.selectedTab];
      if (table) renderSeats(table);
    });
  };

  const setHistoryPopupOpen = (open) => {
    if (!historyPopup) return;
    historyPopup.classList.toggle("is-open", open);
    historyPopup.setAttribute("aria-hidden", String(!open));
    if (toggleHistoryBtn) {
      toggleHistoryBtn.textContent = open ? "Hide" : "History";
      toggleHistoryBtn.title = open ? "Close hand history" : "Open hand history";
      toggleHistoryBtn.setAttribute("aria-expanded", String(open));
      toggleHistoryBtn.classList.toggle("is-active", open);
    }
  };

  if (els.chatForm && els.chatInput) {
    els.chatForm.addEventListener("submit", (e) => {
      e.preventDefault();
      const tid = state.selectedTab;
      const text = els.chatInput.value.trim();
      if (!tid || !state.tableStates[tid] || !text) return;
      sendMsg({ type: "TABLE_CHAT", table_id: tid, text });
      els.chatInput.value = "";
    });
  }
  if (els.sidebarChatSection) {
    els.sidebarChatSection.querySelectorAll("[data-chat-quick]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const tid = state.selectedTab;
        const text = btn.dataset.chatQuick;
        if (!tid || !state.tableStates[tid] || !text) return;
        sendMsg({ type: "TABLE_CHAT", table_id: tid, text });
      });
    });
  }
  if (els.btnClearChat) {
    els.btnClearChat.addEventListener("click", () => {
      const tid = state.selectedTab;
      if (!tid || !state.tableStates[tid]) return;
      sendMsg({ type: "CLEAR_TABLE_CHAT", table_id: tid });
    });
  }
  if (els.btnToggleChat && els.sidebarChatSection) {
    const applyChatCollapsed = (collapsed, persist = true) => {
      els.sidebarChatSection.classList.toggle("is-collapsed", collapsed);
      els.btnToggleChat.setAttribute("aria-expanded", String(!collapsed));
      if (persist) {
        try {
          localStorage.setItem("poker_chat_collapsed", collapsed ? "1" : "0");
        } catch {}
      }
    };
    try {
      if (localStorage.getItem("poker_chat_collapsed") === "1") {
        applyChatCollapsed(true, false);
      }
    } catch {}
    els.btnToggleChat.addEventListener("click", () => {
      const next = !els.sidebarChatSection.classList.contains("is-collapsed");
      applyChatCollapsed(next, true);
    });
  }

  if (toggleHistoryBtn && historyPopup) {
    toggleHistoryBtn.addEventListener("click", () => {
      setHistoryPopupOpen(!historyPopup.classList.contains("is-open"));
    });
  }
  if (closeHistoryPopupBtn && historyPopup) {
    closeHistoryPopupBtn.addEventListener("click", () => setHistoryPopupOpen(false));
  }
  window.addEventListener("keydown", (e) => {
    if (e.key === "Escape" && historyPopup && historyPopup.classList.contains("is-open")) {
      setHistoryPopupOpen(false);
    }
  });

  // Always hidden by default on load
  setHistoryPopupOpen(false);

  const setCollapsed = (collapsed, persist = false) => {
    workspace.classList.toggle("sidebar-collapsed", collapsed);
    if (collapsed) {
      setHistoryPopupOpen(false);
    }
    if (collapseBtn) {
      collapseBtn.textContent = collapsed ? "«" : "»";
      collapseBtn.title = collapsed ? "Expand right panel" : "Collapse right panel";
      collapseBtn.setAttribute("aria-expanded", String(!collapsed));
    }
    if (expandBtn) {
      expandBtn.classList.toggle("hidden", !collapsed || !isMobileViewport());
    }
    if (persist) {
      try {
        localStorage.setItem(COLLAPSE_KEY, collapsed ? "1" : "0");
      } catch (_) {}
    }
    scheduleRelayout();
  };

  const syncExpandLabel = () => {
    if (!expandBtn) return;
    expandBtn.textContent = isMobileViewport() ? "☰ Seat & Menu" : "◀ History";
  };

  if (collapseBtn) {
    collapseBtn.addEventListener("click", () => {
      const next = !workspace.classList.contains("sidebar-collapsed");
      setCollapsed(next, !isMobileViewport());
    });
  }
  if (expandBtn) {
    expandBtn.addEventListener("click", () => setCollapsed(false, !isMobileViewport()));
  }

  // On mobile, tapping anywhere outside the open slide-over drawer closes it immediately
  const sidebarEl = workspace.querySelector(".sidebar");
  document.addEventListener(
    "pointerdown",
    (e) => {
      if (!isMobileViewport() || workspace.classList.contains("sidebar-collapsed")) return;
      if (sidebarEl && sidebarEl.contains(e.target)) return;
      if (expandBtn && expandBtn.contains(e.target)) return;
      setCollapsed(true, false);
    },
    true
  );

  const applyInitialSidebarState = () => {
    syncExpandLabel();
    if (isMobileViewport()) {
      // On mobile, start with the sidebar drawer closed so the poker table gets 100% width
      setCollapsed(true, false);
    } else {
      let savedCollapsed = false;
      try {
        savedCollapsed = localStorage.getItem(COLLAPSE_KEY) === "1";
      } catch (_) {}
      setCollapsed(savedCollapsed, false);
    }
  };
  applyInitialSidebarState();

  const mobileMq = window.matchMedia("(max-width: 900px)");
  if (mobileMq.addEventListener) {
    mobileMq.addEventListener("change", applyInitialSidebarState);
  }

  const applyWidth = (w, persist = false) => {
    const clamped = clampWidth(w);
    workspace.style.setProperty("--sidebar-width", `${clamped}px`);
    if (persist) {
      try {
        localStorage.setItem(STORAGE_KEY, String(clamped));
      } catch (_) {}
    }
    scheduleRelayout();
  };

  try {
    const saved = parseInt(localStorage.getItem(STORAGE_KEY) || "", 10);
    if (Number.isFinite(saved) && saved >= MIN_WIDTH) {
      workspace.style.setProperty("--sidebar-width", `${clampWidth(saved)}px`);
    }
  } catch (_) {}

  let dragging = false;
  let activePointerId = null;

  const stopDrag = (persist) => {
    if (!dragging) return;
    dragging = false;
    resizer.classList.remove("is-resizing");
    document.body.classList.remove("is-resizing-sidebar");
    if (activePointerId !== null) {
      try { resizer.releasePointerCapture(activePointerId); } catch (_) {}
      activePointerId = null;
    }
    if (persist) {
      const current = parseInt(getComputedStyle(workspace).getPropertyValue("--sidebar-width"), 10);
      if (Number.isFinite(current)) {
        try { localStorage.setItem(STORAGE_KEY, String(clampWidth(current))); } catch (_) {}
      }
    }
    scheduleRelayout();
  };

  resizer.addEventListener("pointerdown", (e) => {
    if (e.button !== 0) return;
    e.preventDefault();
    dragging = true;
    activePointerId = e.pointerId;
    resizer.classList.add("is-resizing");
    document.body.classList.add("is-resizing-sidebar");
    try { resizer.setPointerCapture(e.pointerId); } catch (_) {}
  });

  resizer.addEventListener("pointermove", (e) => {
    if (!dragging) return;
    const rect = workspace.getBoundingClientRect();
    applyWidth(rect.right - e.clientX, false);
  });

  resizer.addEventListener("pointerup", () => stopDrag(true));
  resizer.addEventListener("pointercancel", () => stopDrag(true));

  resizer.addEventListener("dblclick", () => {
    applyWidth(DEFAULT_WIDTH, true);
  });

  window.addEventListener("resize", () => {
    const current = parseInt(getComputedStyle(workspace).getPropertyValue("--sidebar-width"), 10);
    if (Number.isFinite(current) && current > maxAllowed()) {
      workspace.style.setProperty("--sidebar-width", `${clampWidth(current)}px`);
    }
  });
}

window.addEventListener("resize", () => {
  const table = state.tableStates[state.selectedTab];
  if (table) renderSeats(table);
});

function setupDraggableStyleModal() {
  const card = els.styleModalCard;
  const handle = els.styleModalDragHandle;
  if (!card || !handle) return;

  let dragging = false;
  let pointerId = null;
  let offsetX = 0;
  let offsetY = 0;

  const getCardZoom = () => {
    const z = parseFloat(getComputedStyle(card).zoom);
    return Number.isFinite(z) && z > 0 ? z : 1;
  };

  const clampPos = (x, y) => {
    const z = getCardZoom();
    const rect = card.getBoundingClientRect();
    const maxX = Math.max(8, window.innerWidth - rect.width - 8) / z;
    const maxY = Math.max(8, window.innerHeight - rect.height - 8) / z;
    const minP = 8 / z;
    return [
      Math.max(minP, Math.min(maxX, x)),
      Math.max(minP, Math.min(maxY, y)),
    ];
  };

  handle.addEventListener("pointerdown", (e) => {
    if (e.button !== 0) return;
    if (e.target && e.target.closest("button")) return;
    e.preventDefault();
    const z = getCardZoom();
    const rect = card.getBoundingClientRect();
    const curLeft = rect.left / z;
    const curTop = rect.top / z;
    card.style.position = "fixed";
    card.style.left = `${curLeft}px`;
    card.style.top = `${curTop}px`;
    card.style.margin = "0";
    dragging = true;
    pointerId = e.pointerId;
    offsetX = e.clientX / z - curLeft;
    offsetY = e.clientY / z - curTop;
    try { handle.setPointerCapture(e.pointerId); } catch (_) {}
  });

  handle.addEventListener("pointermove", (e) => {
    if (!dragging) return;
    const z = getCardZoom();
    const [nx, ny] = clampPos(e.clientX / z - offsetX, e.clientY / z - offsetY);
    card.style.left = `${nx}px`;
    card.style.top = `${ny}px`;
  });

  const endDrag = () => {
    if (!dragging) return;
    dragging = false;
    if (pointerId !== null) {
      try { handle.releasePointerCapture(pointerId); } catch (_) {}
      pointerId = null;
    }
  };

  handle.addEventListener("pointerup", endDrag);
  handle.addEventListener("pointercancel", endDrag);

  window.addEventListener("resize", () => {
    if (card.style.position === "fixed" && !els.styleModal.classList.contains("hidden")) {
      const z = getCardZoom();
      const rect = card.getBoundingClientRect();
      const [nx, ny] = clampPos(rect.left / z, rect.top / z);
      card.style.left = `${nx}px`;
      card.style.top = `${ny}px`;
    }
  });
}

setupSidebarResizer();
setupDraggableStyleModal();
bootstrapAuth();
