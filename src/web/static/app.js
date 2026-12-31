import {
  CustomSelect,
  FileDropzone,
  closeAllSelects,
  formatDurationHuman,
  formatEngineLabel,
  formatMonitorStateLabel,
  formatRunMode,
  formatRunStatus,
  formatStepName,
} from "/static/components.js?v=2.2";

const state = {
  currentView: "landing",
  currentTab: "dashboard",
  tracks: [],
  cars: [],
  races: [],
  difficultyProfiles: [],
  monitorProvider: "rapidocr",
  monitorPollTimer: null,
  lastFrameTs: 0,
  lastInspectorImg: null,
  lastInspectorResult: null,
  inspectorUploadedFile: null,
  inspectorPreviewUrl: null,
  dynamicLinkSelects: [],
  heroAnimId: null,
};

const TAB_TITLES = {
  dashboard: "Visão Geral",
  monitor: "Box / Pit Wall",
  tracks: "Circuitos",
  garage: "Garagem",
  races: "Histórico",
  inspector: "Análise de Captura",
};

const DEFAULT_CATEGORIES = [
  "Corrida de Estrada",
  "Corrida de Terra",
  "Corrida de Cross Country",
  "Touge e Corrida de Rua",
  "Evento de Pulseira",
];

// ================= UTILITIES =================
function esc(value) {
  return String(value ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

function showToast(msg, isError = false) {
  const el = document.getElementById("toast");
  el.textContent = msg;
  el.style.borderColor = isError ? "rgba(244, 63, 94, 0.55)" : "rgba(16, 185, 129, 0.45)";
  el.classList.remove("hidden");
  clearTimeout(showToast._timer);
  showToast._timer = setTimeout(() => el.classList.add("hidden"), 3400);
}

function classBadge(cls) {
  if (!cls || cls === "N/A") return '<span class="muted">—</span>';
  return `<span class="cls-badge cls-${esc(cls)}">${esc(cls)}</span>`;
}

function trackStatusBadge(status) {
  const map = {
    won: ["Vencida", "badge-won"],
    completed: ["Concluída", "badge-completed"],
    unlocked: ["Disponível", "badge-unlocked"],
    locked: ["Bloqueada", "badge-locked"],
  };
  const [label, css] = map[status] || ["—", "badge-locked"];
  return `<span class="badge ${css}">${label}</span>`;
}

function categoryCss(raceType) {
  const s = String(raceType || "").toLowerCase();
  if (s.includes("estrada")) return "cat-road";
  if (s.includes("terra")) return "cat-dirt";
  if (s.includes("cross")) return "cat-cc";
  if (s.includes("touge") || s.includes("rua")) return "cat-street";
  if (s.includes("pulseira") || s.includes("evento")) return "cat-event";
  return "";
}

function formatDateShort(raw) {
  if (!raw) return "—";
  const str = String(raw).trim();
  // YYYY-MM-DD HH:MM:SS -> DD/MM HH:MM
  const m = str.match(/^(\d{4})-(\d{2})-(\d{2})[ T](\d{2}:\d{2})/);
  if (m) return `${m[3]}/${m[2]} ${m[4]}`;
  return str.slice(0, 16);
}

function animateTicker(el, target, suffix = "", duration = 480) {
  const end = Number(target) || 0;
  const isFloat = !Number.isInteger(end);
  const start = performance.now();
  function tick(now) {
    const t = Math.min(1, (now - start) / duration);
    const eased = 1 - Math.pow(1 - t, 3);
    const val = end * eased;
    el.textContent = (isFloat ? val.toFixed(1) : Math.round(val)) + suffix;
    if (t < 1) requestAnimationFrame(tick);
  }
  requestAnimationFrame(tick);
}

// ================= INITIALIZE CUSTOM CONTROLS =================
const selects = {
  trackCategory: new CustomSelect(document.getElementById("track-category-filter"), { placeholder: "Todas as categorias" }),
  trackStatus: new CustomSelect(document.getElementById("track-status-filter")),
  garageClass: new CustomSelect(document.getElementById("garage-class-filter")),
  raceSource: new CustomSelect(document.getElementById("race-source-filter")),
  inspectorImage: new CustomSelect(document.getElementById("inspector-image-select"), { placeholder: "Selecionar captura..." }),
  inspectorProvider: new CustomSelect(document.getElementById("inspector-provider")),
  simProvider: new CustomSelect(document.getElementById("sim-provider")),
  modalCategory: new CustomSelect(document.getElementById("tf-race-type-select")),
  reTrack: new CustomSelect(document.getElementById("re-track-select"), { placeholder: "Selecionar circuito..." }),
  reClass: new CustomSelect(document.getElementById("re-class-select")),
  reDiff: new CustomSelect(document.getElementById("re-diff-select"), { placeholder: "Selecionar dificuldade..." }),
  cfClass: new CustomSelect(document.getElementById("cf-class-select")),
  cfMerge: new CustomSelect(document.getElementById("cf-merge-select"), { placeholder: "Selecionar carro..." }),
};

const carDropzone = new FileDropzone(
  document.getElementById("cf-image-dropzone"),
  document.getElementById("cf-image-file"),
  {
    emptyTitle: "Arraste a foto do carro",
    emptyHint: "ou clique para selecionar do computador",
  }
);

const inspectorDropzone = new FileDropzone(
  document.getElementById("inspector-dropzone"),
  document.getElementById("inspector-file-upload"),
  {
    emptyTitle: "Arraste ou clique aqui",
    emptyHint: "PNG, JPG ou WEBP",
    onFileChange: (file, objectUrl) => {
      if (file && objectUrl) {
        state.inspectorUploadedFile = file;
        previewInspectorSource(objectUrl, file.name);
      } else {
        state.inspectorUploadedFile = null;
        const sel = document.getElementById("inspector-image-select");
        const opt = sel.options[sel.selectedIndex];
        if (opt?.dataset.url) {
          previewInspectorSource(opt.dataset.url, opt.textContent);
        } else {
          clearInspectorCanvas();
        }
      }
    },
  }
);

const trackDropzone = new FileDropzone(
  document.getElementById("tf-layout-dropzone"),
  document.getElementById("tf-layout-file"),
  {
    emptyTitle: "Arraste o traçado do circuito",
    emptyHint: "ou clique para escolher uma imagem",
  }
);

// ================= HERO 3D ISOMETRIC TRACK CANVAS =================
const heroCanvas = document.getElementById("hero-3d-canvas");
const heroCtx = heroCanvas.getContext("2d");
const heroPointer = { x: 0, y: 0 };

const CIRCUIT_POINTS = [
  [-0.78, 0.34],
  [-0.58, 0.46],
  [-0.18, 0.48],
  [0.24, 0.38],
  [0.64, 0.2],
  [0.82, -0.06],
  [0.68, -0.34],
  [0.34, -0.44],
  [0.02, -0.22],
  [-0.22, -0.42],
  [-0.6, -0.38],
  [-0.86, -0.14],
  [-0.78, 0.12],
];

function sampleClosedSpline(points, steps = 220) {
  const n = points.length;
  const out = [];
  for (let i = 0; i < steps; i++) {
    const u = (i / steps) * n;
    const idx = Math.floor(u);
    const t = u - idx;
    const p0 = points[(idx - 1 + n) % n];
    const p1 = points[idx % n];
    const p2 = points[(idx + 1) % n];
    const p3 = points[(idx + 2) % n];
    const t2 = t * t;
    const t3 = t2 * t;
    const x =
      0.5 *
      (2 * p1[0] +
        (-p0[0] + p2[0]) * t +
        (2 * p0[0] - 5 * p1[0] + 4 * p2[0] - p3[0]) * t2 +
        (-p0[0] + 3 * p1[0] - 3 * p2[0] + p3[0]) * t3);
    const y =
      0.5 *
      (2 * p1[1] +
        (-p0[1] + p2[1]) * t +
        (2 * p0[1] - 5 * p1[1] + 4 * p2[1] - p3[1]) * t2 +
        (-p0[1] + 3 * p1[1] - 3 * p2[1] + p3[1]) * t3);
    out.push([x, y]);
  }
  return out;
}

const SPLINE_POINTS = sampleClosedSpline(CIRCUIT_POINTS, 220);

function resizeHeroCanvas() {
  const rect = heroCanvas.getBoundingClientRect();
  if (rect.width === 0 || rect.height === 0) return;
  const dpr = Math.min(window.devicePixelRatio || 1, 2);
  heroCanvas.width = Math.round(rect.width * dpr);
  heroCanvas.height = Math.round(rect.height * dpr);
  heroCtx.setTransform(dpr, 0, 0, dpr, 0, 0);
}

heroCanvas.addEventListener("pointermove", (e) => {
  const rect = heroCanvas.getBoundingClientRect();
  heroPointer.x = (e.clientX - rect.left) / rect.width - 0.5;
  heroPointer.y = (e.clientY - rect.top) / rect.height - 0.5;
});
heroCanvas.addEventListener("pointerleave", () => {
  heroPointer.x = 0;
  heroPointer.y = 0;
});

function projectIso(x, y, z, w, h, yaw) {
  const rx = x * Math.cos(yaw) - y * Math.sin(yaw);
  const ry = x * Math.sin(yaw) + y * Math.cos(yaw);
  const scale = Math.min(w, h) * 0.44;
  return [
    w * 0.5 + rx * scale,
    h * 0.46 + ry * scale * 0.56 - z * scale * 0.45,
  ];
}

function drawHeroFrame(now) {
  if (state.currentView !== "landing" || document.hidden) {
    state.heroAnimId = null;
    return;
  }

  const w = heroCanvas.clientWidth;
  const h = heroCanvas.clientHeight;
  if (w > 0 && h > 0) {
    heroCtx.clearRect(0, 0, w, h);

    const yaw = -0.22 + heroPointer.x * 0.16 + Math.sin(now * 0.00025) * 0.04;
    const elev = 0.14 + heroPointer.y * -0.05;

    // Subtle isometric grid
    heroCtx.strokeStyle = "rgba(255, 255, 255, 0.045)";
    heroCtx.lineWidth = 1;
    for (let g = -1.2; g <= 1.21; g += 0.3) {
      const a = projectIso(g, -1.0, 0, w, h, yaw);
      const b = projectIso(g, 1.0, 0, w, h, yaw);
      heroCtx.beginPath();
      heroCtx.moveTo(a[0], a[1]);
      heroCtx.lineTo(b[0], b[1]);
      heroCtx.stroke();

      const c = projectIso(-1.2, g * 0.83, 0, w, h, yaw);
      const d = projectIso(1.2, g * 0.83, 0, w, h, yaw);
      heroCtx.beginPath();
      heroCtx.moveTo(c[0], c[1]);
      heroCtx.lineTo(d[0], d[1]);
      heroCtx.stroke();
    }

    // Track ground shadow
    heroCtx.beginPath();
    SPLINE_POINTS.forEach(([px, py], i) => {
      const [sx, sy] = projectIso(px, py, 0, w, h, yaw);
      if (i === 0) heroCtx.moveTo(sx, sy);
      else heroCtx.lineTo(sx, sy);
    });
    heroCtx.closePath();
    heroCtx.strokeStyle = "rgba(0, 0, 0, 0.55)";
    heroCtx.lineWidth = 10;
    heroCtx.stroke();

    // Vertical support ticks (subtle architectural depth)
    heroCtx.strokeStyle = "rgba(255, 255, 255, 0.08)";
    heroCtx.lineWidth = 1;
    for (let i = 0; i < SPLINE_POINTS.length; i += 14) {
      const [px, py] = SPLINE_POINTS[i];
      const [bx, by] = projectIso(px, py, 0, w, h, yaw);
      const [tx, ty] = projectIso(px, py, elev, w, h, yaw);
      heroCtx.beginPath();
      heroCtx.moveTo(bx, by);
      heroCtx.lineTo(tx, ty);
      heroCtx.stroke();
    }

    // Elevated main circuit ribbon
    heroCtx.beginPath();
    SPLINE_POINTS.forEach(([px, py], i) => {
      const [tx, ty] = projectIso(px, py, elev, w, h, yaw);
      if (i === 0) heroCtx.moveTo(tx, ty);
      else heroCtx.lineTo(tx, ty);
    });
    heroCtx.closePath();
    heroCtx.strokeStyle = "rgba(248, 250, 252, 0.72)";
    heroCtx.lineWidth = 3;
    heroCtx.stroke();

    // Highlighted racing sector
    const headIdx = Math.floor((now * 0.032) % SPLINE_POINTS.length);
    const tailLen = 36;
    heroCtx.beginPath();
    for (let k = tailLen; k >= 0; k--) {
      const idx = (headIdx - k + SPLINE_POINTS.length) % SPLINE_POINTS.length;
      const [px, py] = SPLINE_POINTS[idx];
      const [tx, ty] = projectIso(px, py, elev, w, h, yaw);
      if (k === tailLen) heroCtx.moveTo(tx, ty);
      else heroCtx.lineTo(tx, ty);
    }
    heroCtx.strokeStyle = "#e11d48";
    heroCtx.lineWidth = 4;
    heroCtx.lineCap = "round";
    heroCtx.stroke();

    // Telemetry car beacon
    const [hx, hy] = SPLINE_POINTS[headIdx];
    const [bx, by] = projectIso(hx, hy, elev, w, h, yaw);
    heroCtx.beginPath();
    heroCtx.arc(bx, by, 10, 0, Math.PI * 2);
    heroCtx.fillStyle = "rgba(225, 29, 72, 0.25)";
    heroCtx.fill();
    heroCtx.beginPath();
    heroCtx.arc(bx, by, 4.2, 0, Math.PI * 2);
    heroCtx.fillStyle = "#f8fafc";
    heroCtx.fill();

    // Update subtle sector HUD
    const sector = Math.floor((headIdx / SPLINE_POINTS.length) * 3) + 1;
    const sectorEl = document.getElementById("hero-sector-label");
    if (sectorEl) sectorEl.textContent = `SETOR 0${sector} • TELEMETRIA PRONTA`;
    const clockEl = document.getElementById("hero-lap-clock");
    if (clockEl) {
      const ms = (now * 0.9) % 102380;
      const mins = Math.floor(ms / 60000);
      const secs = Math.floor((ms % 60000) / 1000);
      const rem = Math.floor(ms % 1000);
      clockEl.textContent = `${String(mins).padStart(2, "0")}:${String(secs).padStart(2, "0")}.${String(rem).padStart(3, "0")}`;
    }
  }

  state.heroAnimId = requestAnimationFrame(drawHeroFrame);
}

function startHeroAnimation() {
  if (state.currentView !== "landing" || document.hidden) return;
  resizeHeroCanvas();
  if (!state.heroAnimId) {
    state.heroAnimId = requestAnimationFrame(drawHeroFrame);
  }
}

function stopHeroAnimation() {
  if (state.heroAnimId) {
    cancelAnimationFrame(state.heroAnimId);
    state.heroAnimId = null;
  }
}

window.addEventListener("resize", () => {
  if (state.currentView === "landing") resizeHeroCanvas();
});

document.addEventListener("visibilitychange", () => {
  if (document.hidden) stopHeroAnimation();
  else startHeroAnimation();
});

// ================= VIEW SWITCHING & HAMBURGER DRAWER =================
const viewLanding = document.getElementById("view-landing");
const viewApp = document.getElementById("view-app");
const navDrawer = document.getElementById("nav-drawer");
const drawerBackdrop = document.getElementById("drawer-backdrop");
const hamburgerBtn = document.getElementById("btn-hamburger");

function openDrawer() {
  navDrawer.classList.add("open");
  drawerBackdrop.classList.add("open");
  navDrawer.setAttribute("aria-hidden", "false");
  drawerBackdrop.setAttribute("aria-hidden", "false");
  hamburgerBtn.setAttribute("aria-expanded", "true");
}

function closeDrawer() {
  if (navDrawer.contains(document.activeElement)) {
    hamburgerBtn.focus();
  }
  navDrawer.classList.remove("open");
  drawerBackdrop.classList.remove("open");
  navDrawer.setAttribute("aria-hidden", "true");
  drawerBackdrop.setAttribute("aria-hidden", "true");
  hamburgerBtn.setAttribute("aria-expanded", "false");
}

function showLanding() {
  closeDrawer();
  closeAllSelects();
  state.currentView = "landing";
  viewApp.classList.add("view-hidden");
  viewLanding.classList.remove("view-hidden");
  window.scrollTo({ top: 0, behavior: "auto" });
  startHeroAnimation();
}

function enterApp(tabName = "dashboard") {
  closeDrawer();
  closeAllSelects();
  stopHeroAnimation();
  state.currentView = "app";
  viewLanding.classList.add("view-hidden");
  viewApp.classList.remove("view-hidden");
  window.scrollTo({ top: 0, behavior: "auto" });
  switchTab(tabName);
}

function switchTab(tabName) {
  closeDrawer();
  closeAllSelects();
  state.currentTab = tabName;

  document.querySelectorAll("#main-nav .nav-item[data-tab]").forEach((btn) => {
    btn.classList.toggle("active", btn.dataset.tab === tabName);
  });
  document.querySelectorAll(".tab-panel").forEach((panel) => {
    panel.classList.toggle("active", panel.id === `tab-${tabName}`);
  });
  document.getElementById("page-title").textContent = TAB_TITLES[tabName] || "Visão Geral";

  if (tabName === "dashboard") loadDashboard();
  if (tabName === "monitor") refreshMonitorStatus();
  if (tabName === "tracks") loadTracks();
  if (tabName === "garage") loadGarage();
  if (tabName === "races") loadRaces();
  if (tabName === "inspector") {
    loadInspectorImages();
    loadSimulationRuns();
  }
}

// Landing CTAs
document.getElementById("btn-enter-app").addEventListener("click", () => enterApp("dashboard"));
document.getElementById("landing-top-enter").addEventListener("click", () => enterApp("dashboard"));
document.getElementById("btn-enter-pitwall").addEventListener("click", () => enterApp("monitor"));
document.getElementById("landing-top-pitwall").addEventListener("click", () => enterApp("monitor"));
document.querySelectorAll(".feature-card[data-jump]").forEach((card) => {
  card.addEventListener("click", () => enterApp(card.dataset.jump));
});

// App topbar & drawer controls
document.getElementById("btn-hamburger").addEventListener("click", openDrawer);
document.getElementById("btn-drawer-close").addEventListener("click", closeDrawer);
drawerBackdrop.addEventListener("click", closeDrawer);
document.getElementById("btn-brand-home").addEventListener("click", showLanding);
document.getElementById("topbar-live-pill").addEventListener("click", () => switchTab("monitor"));

document.querySelectorAll("#main-nav .nav-item").forEach((btn) => {
  btn.addEventListener("click", () => {
    if (btn.dataset.action === "landing") {
      showLanding();
    } else if (btn.dataset.tab) {
      switchTab(btn.dataset.tab);
    }
  });
});

document.addEventListener("keydown", (e) => {
  if (e.key === "Escape") {
    closeDrawer();
    document.getElementById("track-modal").classList.add("hidden");
    document.getElementById("shot-modal").classList.add("hidden");
    document.getElementById("race-edit-modal").classList.add("hidden");
    document.getElementById("car-detail-modal").classList.add("hidden");
    document.getElementById("car-form-modal").classList.add("hidden");
  }
});

// ================= DASHBOARD / VISÃO GERAL =================
async function loadDashboard() {
  const res = await fetch("/api/dashboard");
  if (!res.ok) return;
  const data = await res.json();
  const k = data.kpis;

  // Populate landing metrics simultaneously
  document.getElementById("landing-kpi-races").textContent = k.total_races;
  document.getElementById("landing-kpi-winrate").textContent = `${k.win_rate_pct}%`;
  document.getElementById("landing-kpi-tracks").textContent = k.total_tracks;
  document.getElementById("landing-kpi-cars").textContent = k.distinct_cars;

  document.getElementById("kpi-grid").innerHTML = `
    <div class="panel-card kpi-card">
      <div class="kpi-label">Corridas registradas</div>
      <div class="kpi-value tabular" data-ticker="${k.total_races}">0</div>
      <div class="kpi-sub">${k.total_podiums} pódios no total</div>
    </div>
    <div class="panel-card kpi-card">
      <div class="kpi-label">Vitórias</div>
      <div class="kpi-value tabular" data-ticker="${k.total_wins}">0</div>
      <div class="kpi-sub">${k.win_rate_pct}% de aproveitamento</div>
    </div>
    <div class="panel-card kpi-card">
      <div class="kpi-label">Circuitos</div>
      <div class="kpi-value tabular" data-ticker="${k.total_tracks}">0</div>
      <div class="kpi-sub">${k.won_tracks} vencidos • ${k.tracks_with_layout} com traçado</div>
    </div>
    <div class="panel-card kpi-card">
      <div class="kpi-label">Garagem</div>
      <div class="kpi-value tabular" data-ticker="${k.distinct_cars}">0</div>
      <div class="kpi-sub">carros utilizados</div>
    </div>
    <div class="panel-card kpi-card">
      <div class="kpi-label">Pendências</div>
      <div class="kpi-value tabular" style="color:${k.pending_reviews > 0 ? "var(--amber)" : "var(--emerald)"}" data-ticker="${k.pending_reviews}">0</div>
      <div class="kpi-sub">${k.pending_reviews > 0 ? "aguardando vínculo" : "tudo organizado"}</div>
    </div>
  `;

  document.querySelectorAll("[data-ticker]").forEach((el) => {
    animateTicker(el, el.dataset.ticker);
  });

  document.getElementById("category-progress").innerHTML = data.progress_by_category
    .map(
      (c) => `
      <div>
        <div class="progress-head">
          <strong>${esc(c.category)}</strong>
          <span class="progress-meta tabular">${c.won} vit. • ${c.completed}/${c.total}</span>
        </div>
        <div class="progress-bar">
          <div class="progress-fill ${categoryCss(c.category)}" style="width:${c.completion_pct}%"></div>
        </div>
      </div>`
    )
    .join("");

  document.getElementById("wristband-progress").innerHTML = data.progress_by_wristband
    .slice(0, 8)
    .map((w) => {
      const pct = w.total ? Math.round((w.completed / w.total) * 100) : 0;
      return `
      <div>
        <div class="progress-head">
          <strong>${esc(w.wristband)}</strong>
          <span class="progress-meta tabular">${w.won} vit. • ${w.completed}/${w.total}</span>
        </div>
        <div class="progress-bar">
          <div class="progress-fill" style="width:${pct}%"></div>
        </div>
      </div>`;
    })
    .join("");

  document.getElementById("cars-tbody").innerHTML = data.car_stats
    .map(
      (c) => `
      <tr>
        <td class="cell-ellipsis" title="${esc(c.car_name)}"><strong>${esc(c.car_name)}</strong></td>
        <td class="cell-nowrap">${classBadge(c.car_class)} <span class="muted font-mono">${esc(c.pi ?? "")}</span></td>
        <td class="text-right font-mono tabular">${c.races}</td>
        <td class="text-right font-mono tabular">${c.wins}</td>
        <td class="text-right font-mono tabular">${c.avg_position ?? "—"}</td>
      </tr>`
    )
    .join("");

  document.getElementById("runs-tbody").innerHTML = data.recent_runs
    .map((r) => {
      const statusPill = r.status === "completed" ? "is-ok" : r.status === "failed" ? "is-err" : "is-wait";
      return `
      <tr>
        <td class="font-mono muted">#${r.id}</td>
        <td class="cell-ellipsis">${esc(formatRunMode(r.mode))}</td>
        <td class="cell-ellipsis muted">${esc(formatEngineLabel(r.model_name))}</td>
        <td class="cell-nowrap font-mono tabular">${esc(formatDurationHuman(r.duration_seconds))}</td>
        <td class="cell-nowrap"><span class="status-pill ${statusPill}">${esc(formatRunStatus(r.status))}</span></td>
      </tr>`;
    })
    .join("");
}

// ================= BOX / PIT WALL =================
const monThresholdInput = document.getElementById("mon-threshold");

document.querySelectorAll(".segmented-btn[data-mon-mode]").forEach((btn) => {
  btn.addEventListener("click", () => {
    state.monitorProvider = btn.dataset.monMode;
    document.querySelectorAll(".segmented-btn[data-mon-mode]").forEach((b) => {
      b.classList.toggle("active", b === btn);
    });
  });
});

monThresholdInput.addEventListener("input", () => {
  const pct = Math.round(parseFloat(monThresholdInput.value) * 100);
  document.getElementById("mon-threshold-val").textContent = `${pct}%`;
  document.getElementById("mon-score-thr").textContent = `${pct}%`;
  document.getElementById("mon-score-marker").style.left = `${Math.min(100, pct)}%`;
});

function activityIconSvg(level) {
  if (level === "ok") {
    return `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.5"><polyline points="20 6 9 17 4 12"/></svg>`;
  }
  if (level === "warn") {
    return `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2"><path d="M12 9v4"/><circle cx="12" cy="17" r="0.8" fill="currentColor"/><path d="M10.3 3.9L1.8 18a2 2 0 0 0 1.7 3h17a2 2 0 0 0 1.7-3L13.7 3.9a2 2 0 0 0-3.4 0z"/></svg>`;
  }
  if (level === "error") {
    return `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2"><circle cx="12" cy="12" r="9"/><line x1="15" y1="9" x2="9" y2="15"/><line x1="9" y1="9" x2="15" y2="15"/></svg>`;
  }
  return `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><circle cx="12" cy="12" r="9"/><line x1="12" y1="11" x2="12" y2="16"/><circle cx="12" cy="8" r="0.7" fill="currentColor"/></svg>`;
}

function renderMonitorState(st) {
  const running = Boolean(st.running);
  const label = formatMonitorStateLabel(st.state);

  const pillClass =
    st.state === "error"
      ? "status-pill is-err"
      : running && st.state === "waiting_window"
      ? "status-pill is-wait"
      : running
      ? "status-pill is-live"
      : "status-pill";

  const topPill = document.getElementById("topbar-live-pill");
  const drawerPill = document.getElementById("drawer-state-pill");
  const monBadge = document.getElementById("monitor-state-badge");
  const drawerDot = document.getElementById("drawer-live-dot");
  const controlCard = document.getElementById("monitor-control-card");

  topPill.className = pillClass;
  topPill.textContent = running ? `Box ativo • ${label}` : "Box em espera";
  drawerPill.className = pillClass;
  drawerPill.textContent = label;
  monBadge.className = pillClass;
  monBadge.textContent = label;
  drawerDot.classList.toggle("live", running);
  controlCard.classList.toggle("is-active-border", running);

  document.getElementById("drawer-saved-count").textContent = st.records_saved ?? 0;
  document.getElementById("mon-saved").textContent = st.records_saved ?? 0;
  document.getElementById("mon-frames").textContent = st.frames_checked ?? 0;
  const dm = st.detector_metrics || {};
  const rewEl = document.getElementById("mon-reward-score");
  if (rewEl) {
    const scoreVal = Number(dm.reward_score ?? 0);
    rewEl.textContent = `${scoreVal > 0 ? "+" : ""}${scoreVal.toFixed(0)}`;
    rewEl.style.color = scoreVal > 0 ? "var(--emerald)" : scoreVal < 0 ? "var(--danger)" : "var(--text-primary)";
  }
  const rejEl = document.getElementById("mon-struct-rej");
  if (rejEl) rejEl.textContent = Number(dm.structural_rejections ?? 0) + Number(dm.false_positives ?? 0);
  const effEl = document.getElementById("mon-eff-thr");
  if (effEl) effEl.textContent = `${Math.round(Number(dm.effective_threshold ?? st.detection_threshold ?? 0.55) * 100)}%`;
  document.getElementById("btn-mon-start").disabled = running;
  document.getElementById("btn-mon-stop").disabled = !running;

  const thrPct = Math.round(Number(st.detection_threshold ?? monThresholdInput.value) * 100);
  const scorePct = Math.max(0, Math.min(100, Math.round(Number(st.last_match_score ?? 0) * 100)));
  document.getElementById("mon-score-val").textContent = `${scorePct}%`;
  document.getElementById("mon-score-thr").textContent = `${thrPct}%`;
  document.getElementById("mon-score-fill").style.width = `${scorePct}%`;
  document.getElementById("mon-score-marker").style.left = `${thrPct}%`;

  if (st.has_frame && st.last_frame_ts !== state.lastFrameTs) {
    state.lastFrameTs = st.last_frame_ts;
    const img = document.getElementById("mon-preview-img");
    const empty = document.getElementById("mon-preview-empty");
    img.src = `/api/monitor/last-frame?t=${Date.now()}`;
    img.style.display = "block";
    empty.style.display = "none";
    document.getElementById("mon-preview-meta").textContent = `Atualizado • semelhança ${scorePct}%`;
  }

  const logs = st.logs || [];
  if (logs.length > 0) {
    const feed = document.getElementById("mon-activity-feed");
    feed.innerHTML = [...logs]
      .reverse()
      .map(
        (l) => `
        <div class="activity-item">
          <span class="activity-icon level-${esc(l.level)}" aria-hidden="true">${activityIconSvg(l.level)}</span>
          <span class="activity-msg">${esc(l.message)}</span>
          <span class="activity-time">${esc(l.ts)}</span>
        </div>`
      )
      .join("");
  }

  const rec = st.last_record;
  if (rec) {
    document.getElementById("mon-last-record").innerHTML = `
      <div class="kv-grid">
        <div class="kv-item"><span class="kv-label">Circuito</span><span class="kv-value">${esc(rec.track_name)}</span></div>
        <div class="kv-item"><span class="kv-label">Posição</span><span class="kv-value font-mono">${rec.position_int ?? rec.position_raw ?? "—"}º</span></div>
        <div class="kv-item"><span class="kv-label">Carro</span><span class="kv-value">${esc(rec.car_name)}</span></div>
        <div class="kv-item"><span class="kv-label">Classe / PI</span><span class="kv-value">${classBadge(rec.car_class)} <span class="font-mono">${esc(rec.pi ?? "—")}</span></span></div>
        <div class="kv-item"><span class="kv-label">Tempo final</span><span class="kv-value font-mono">${esc(rec.final_time || "—")}</span></div>
        <div class="kv-item"><span class="kv-label">Registro</span><span class="kv-value font-mono">#${rec.id}</span></div>
      </div>`;
  }

  if (running && !state.monitorPollTimer) {
    state.monitorPollTimer = setInterval(refreshMonitorStatus, 1400);
  } else if (!running && state.monitorPollTimer) {
    clearInterval(state.monitorPollTimer);
    state.monitorPollTimer = null;
  }
}

async function refreshMonitorStatus() {
  try {
    const res = await fetch("/api/monitor/status");
    if (!res.ok) return;
    renderMonitorState(await res.json());
  } catch {
    // Ignore transient reload error
  }
}

document.getElementById("btn-mon-start").addEventListener("click", async () => {
  const payload = {
    window_title: document.getElementById("mon-window-title").value.trim() || "Xbox",
    ocr_provider: state.monitorProvider,
    detection_threshold: parseFloat(monThresholdInput.value),
    use_extraction_graph: document.getElementById("mon-use-graph").checked,
  };
  const res = await fetch("/api/monitor/start", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  if (!res.ok) {
    const err = await res.json();
    showToast(err.detail || "Não foi possível iniciar a captura.", true);
    return;
  }
  showToast("Box / Pit Wall iniciado!");
  renderMonitorState(await res.json());
});

document.getElementById("btn-mon-stop").addEventListener("click", async () => {
  const res = await fetch("/api/monitor/stop", { method: "POST" });
  if (res.ok) {
    showToast("Captura encerrada.");
    renderMonitorState(await res.json());
  }
});

document.getElementById("btn-mon-snapshot").addEventListener("click", async () => {
  const btn = document.getElementById("btn-mon-snapshot");
  btn.disabled = true;
  try {
    const fd = new FormData();
    fd.append("window_title", document.getElementById("mon-window-title").value.trim() || "Xbox");
    fd.append("ocr_provider", state.monitorProvider);
    const res = await fetch("/api/monitor/snapshot-to-inspector", { method: "POST", body: fd });
    if (!res.ok) {
      const err = await res.json();
      showToast(err.detail || "Janela do jogo não encontrada.", true);
      return;
    }
    const data = await res.json();
    switchTab("inspector");
    renderInspectorPayload(data, data.image_url);
    showToast("Tela capturada e carregada na Análise de Captura.");
  } finally {
    btn.disabled = false;
  }
});

// ================= CIRCUITOS (TRACKS) =================
async function loadTracks() {
  const params = new URLSearchParams();
  const q = document.getElementById("track-search").value.trim();
  const cat = document.getElementById("track-category-filter").value;
  const st = document.getElementById("track-status-filter").value;
  if (q) params.set("q", q);
  if (cat) params.set("race_type", cat);
  if (st && st !== "all") params.set("status", st);

  const res = await fetch(`/api/tracks?${params.toString()}`);
  const data = await res.json();
  state.tracks = data.tracks;

  const catSel = document.getElementById("track-category-filter");
  if (catSel.options.length <= 1) {
    data.categories.forEach((c) => {
      const opt = document.createElement("option");
      opt.value = c;
      opt.textContent = c;
      catSel.appendChild(opt);
    });
    selects.trackCategory.refresh();
  }

  const grid = document.getElementById("tracks-grid");
  if (data.tracks.length === 0) {
    grid.innerHTML = `<div class="panel-card muted" style="grid-column:1/-1;text-align:center;padding:36px">Nenhum circuito encontrado com os filtros atuais.</div>`;
    return;
  }

  grid.innerHTML = data.tracks
    .map(
      (t) => `
      <article class="panel-card track-card">
        <div class="track-thumb">
          ${t.layout_url ? `<img src="${esc(t.layout_url)}" alt="${esc(t.name)}" loading="lazy" />` : "Sem imagem de traçado"}
        </div>
        <div class="track-body">
          <div class="track-title-row">
            <h3 class="track-title">${esc(t.name)}</h3>
            ${trackStatusBadge(t.status)}
          </div>
          <div class="track-cat-pill ${categoryCss(t.race_type)}">${esc(t.race_type || "Categoria não definida")}</div>
          <div class="track-meta tabular">${esc(t.wristband || "—")} • ${t.distance_km != null ? `${t.distance_km.toFixed(1)} km` : "—"}</div>
          <div class="track-footer">
            <span class="text-subtle" style="font-size:12px">${t.layout_url ? "Traçado salvo" : "Aguardando traçado"}</span>
            <button type="button" class="btn btn-ghost btn-sm" data-edit-track="${esc(t.slug)}">Editar</button>
          </div>
        </div>
      </article>`
    )
    .join("");
}

document.getElementById("tracks-grid").addEventListener("click", (e) => {
  const editBtn = e.target.closest("[data-edit-track]");
  if (editBtn) openEditTrack(editBtn.dataset.editTrack);
});

const raceTypeSelect = document.getElementById("tf-race-type-select");
const customCatWrap = document.getElementById("tf-race-type-custom-wrap");
const customCatInput = document.getElementById("tf-race-type-custom");

raceTypeSelect.addEventListener("change", () => {
  const isCustom = raceTypeSelect.value === "__custom__";
  customCatWrap.classList.toggle("hidden", !isCustom);
  if (isCustom) customCatInput.focus();
});

function ensureCategoryOption(value) {
  if (!value) return;
  const exists = Array.from(raceTypeSelect.options).some((o) => o.value === value);
  if (!exists) {
    const opt = document.createElement("option");
    opt.value = value;
    opt.textContent = value;
    const customOpt = raceTypeSelect.querySelector('option[value="__custom__"]');
    raceTypeSelect.insertBefore(opt, customOpt);
  }
  selects.modalCategory.refresh();
}

function openCreateTrack() {
  document.getElementById("track-modal-title").textContent = "Novo Circuito";
  document.getElementById("tf-mode").value = "create";
  document.getElementById("tf-slug").value = "";
  document.getElementById("tf-name").value = "";
  document.getElementById("tf-wristband").value = "";
  document.getElementById("tf-distance").value = "";
  customCatInput.value = "";
  customCatWrap.classList.add("hidden");
  selects.modalCategory.setValue(DEFAULT_CATEGORIES[0], false);
  trackDropzone.clear();
  document.getElementById("tf-unlocked").checked = true;
  document.getElementById("tf-completed").checked = false;
  document.getElementById("tf-won").checked = false;
  document.getElementById("track-modal").classList.remove("hidden");
}

function openEditTrack(slug) {
  const t = state.tracks.find((x) => x.slug === slug);
  if (!t) return;
  document.getElementById("track-modal-title").textContent = `Editar — ${t.name}`;
  document.getElementById("tf-mode").value = "edit";
  document.getElementById("tf-slug").value = t.slug;
  document.getElementById("tf-name").value = t.name;
  document.getElementById("tf-wristband").value = t.wristband || "";
  document.getElementById("tf-distance").value = t.distance_km ?? "";
  customCatInput.value = "";
  customCatWrap.classList.add("hidden");

  if (t.race_type) {
    ensureCategoryOption(t.race_type);
    selects.modalCategory.setValue(t.race_type, false);
  } else {
    selects.modalCategory.setValue(DEFAULT_CATEGORIES[0], false);
  }

  if (t.layout_url) {
    trackDropzone.setPreviewUrl(t.layout_url, "Traçado atual");
  } else {
    trackDropzone.clear();
  }

  document.getElementById("tf-unlocked").checked = Boolean(t.is_unlocked);
  document.getElementById("tf-completed").checked = Boolean(t.completed);
  document.getElementById("tf-won").checked = Boolean(t.won);
  document.getElementById("track-modal").classList.remove("hidden");
}

function closeTrackModal() {
  document.getElementById("track-modal").classList.add("hidden");
  closeAllSelects();
}

document.getElementById("btn-new-track").addEventListener("click", openCreateTrack);
document.getElementById("track-modal-close").addEventListener("click", closeTrackModal);
document.getElementById("track-modal-cancel").addEventListener("click", closeTrackModal);
document.getElementById("track-modal-backdrop").addEventListener("click", closeTrackModal);
document.getElementById("track-search").addEventListener("input", loadTracks);
document.getElementById("track-category-filter").addEventListener("change", loadTracks);
document.getElementById("track-status-filter").addEventListener("change", loadTracks);

document.getElementById("track-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  const mode = document.getElementById("tf-mode").value;
  const distVal = document.getElementById("tf-distance").value;
  const selectedCat = raceTypeSelect.value === "__custom__" ? customCatInput.value.trim() : raceTypeSelect.value;

  const payload = {
    name: document.getElementById("tf-name").value.trim(),
    race_type: selectedCat || null,
    wristband: document.getElementById("tf-wristband").value.trim() || null,
    distance_km: distVal === "" ? null : parseFloat(distVal),
    is_unlocked: document.getElementById("tf-unlocked").checked,
    completed: document.getElementById("tf-completed").checked,
    won: document.getElementById("tf-won").checked,
  };

  let res;
  if (mode === "create") {
    res = await fetch("/api/tracks", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
  } else {
    const slug = document.getElementById("tf-slug").value;
    res = await fetch(`/api/tracks/${encodeURIComponent(slug)}`, {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
  }

  if (!res.ok) {
    showToast("Não foi possível salvar o circuito.", true);
    return;
  }

  const saved = await res.json();
  const fileInput = document.getElementById("tf-layout-file");
  if (fileInput.files.length > 0) {
    const fd = new FormData();
    fd.append("file", fileInput.files[0]);
    await fetch(`/api/tracks/${encodeURIComponent(saved.slug)}/layout`, {
      method: "POST",
      body: fd,
    });
  }

  closeTrackModal();
  showToast(`Circuito "${saved.name}" salvo!`);
  loadTracks();
});

// ================= GARAGEM (CARS) =================
const CAR_PLACEHOLDER_SVG = `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5"><path d="M5 17h14M6 17v2a1 1 0 0 1-1 1H4a1 1 0 0 1-1-1v-6l2-5h14l2 5v6a1 1 0 0 1-1 1h-1a1 1 0 0 1-1-1v-2"/><circle cx="7.5" cy="14" r="1.2"/><circle cx="16.5" cy="14" r="1.2"/></svg>`;

async function loadGarage() {
  const params = new URLSearchParams();
  const q = document.getElementById("garage-search").value.trim();
  const cls = document.getElementById("garage-class-filter").value;
  const onlyDups = document.getElementById("garage-only-dups").checked;
  if (q) params.set("q", q);
  if (cls && cls !== "ALL") params.set("car_class", cls);

  const res = await fetch(`/api/cars?${params.toString()}`);
  if (!res.ok) return;
  const data = await res.json();
  state.cars = data.cars || [];

  const list = onlyDups ? state.cars.filter((c) => (c.possible_duplicates || []).length > 0) : state.cars;
  const grid = document.getElementById("garage-grid");
  if (list.length === 0) {
    grid.innerHTML = `<div class="panel-card muted" style="grid-column:1/-1;text-align:center;padding:36px">${onlyDups ? "Nenhuma possível duplicata encontrada!" : "Nenhum carro encontrado."}</div>`;
    return;
  }

  grid.innerHTML = list
    .map(
      (c) => `
      <button type="button" class="panel-card car-card" data-car-slug="${esc(c.slug)}">
        <div class="car-thumb">
          ${c.image_url ? `<img src="${esc(c.image_url)}" alt="${esc(c.name)}" loading="lazy" />` : `<div class="car-thumb-placeholder">${CAR_PLACEHOLDER_SVG}<span>Sem foto</span></div>`}
          <span class="car-rank-badge">#${c.usage_rank}</span>
          ${(c.possible_duplicates || []).length > 0 ? `<span class="car-dup-dot">Duplicata?</span>` : ""}
        </div>
        <div class="car-body">
          <div class="car-title-row">
            <h3 class="car-title">${esc(c.name)}</h3>
            <span>${classBadge(c.car_class)} <span class="muted font-mono" style="font-size:12px">${esc(c.pi ?? "")}</span></span>
          </div>
          <div class="car-meta-row tabular">
            <span>${c.races} corrida${c.races === 1 ? "" : "s"} • ${c.wins} vit.</span>
            <span class="font-mono">${c.avg_speed_kmh != null ? `${c.avg_speed_kmh} km/h` : "—"}</span>
          </div>
        </div>
      </button>`
    )
    .join("");
}

document.getElementById("garage-grid").addEventListener("click", (e) => {
  const card = e.target.closest("[data-car-slug]");
  if (card) openCarDetail(card.dataset.carSlug);
});
document.getElementById("garage-search").addEventListener("input", loadGarage);
document.getElementById("garage-class-filter").addEventListener("change", loadGarage);
document.getElementById("garage-only-dups").addEventListener("change", loadGarage);

function openCarDetail(slug) {
  const c = state.cars.find((x) => x.slug === slug);
  if (!c) return;
  document.getElementById("car-detail-title").textContent = c.name;

  const dupsHtml =
    (c.possible_duplicates || []).length > 0
      ? `<div class="dup-banner">
          <span>Possível duplicata: <strong>${esc(c.possible_duplicates.map((d) => d.name).join(", "))}</strong></span>
          <button type="button" class="btn btn-secondary btn-sm" id="btn-detail-merge">Unificar</button>
        </div>`
      : "";

  const recentHtml = (c.recent_races || []).length
    ? c.recent_races
        .map(
          (r) => `
          <div class="car-recent-item">
            <span class="cell-ellipsis"><strong>${esc(r.track || "—")}</strong></span>
            <span class="car-recent-meta font-mono tabular">
              <span>${r.position_int != null ? `${r.position_int}º` : "—"}</span>
              <span>${esc(r.final_time || "—")}</span>
              <span>${r.avg_speed_kmh != null ? `${r.avg_speed_kmh} km/h` : ""}</span>
            </span>
          </div>`
        )
        .join("")
    : `<p class="muted" style="font-size:13px">Nenhuma corrida registrada com este carro ainda.</p>`;

  document.getElementById("car-detail-body").innerHTML = `
    <div class="car-detail-hero">
      ${c.image_url ? `<img src="${esc(c.image_url)}" alt="${esc(c.name)}" />` : `<div class="car-thumb-placeholder">${CAR_PLACEHOLDER_SVG}<span>Adicione uma foto em Editar</span></div>`}
      <span class="car-rank-badge">Rank #${c.usage_rank}</span>
    </div>

    <div style="display:flex;align-items:center;justify-content:space-between;gap:12px;flex-wrap:wrap">
      <div>
        <div style="font-size:19px;font-weight:700" class="font-display">${esc(c.name)}</div>
        <div class="muted" style="font-size:12.5px">${c.notes ? esc(c.notes) : "Sem observações cadastradas"}</div>
      </div>
      <div style="display:flex;align-items:center;gap:8px">
        ${classBadge(c.car_class)}
        <span class="font-mono" style="font-size:15px;font-weight:600">${esc(c.pi ?? "—")}</span>
      </div>
    </div>

    ${dupsHtml}

    <div class="car-stats-grid">
      <div class="kv-item"><span class="kv-label">Corridas</span><span class="kv-value font-mono tabular">${c.races}</span></div>
      <div class="kv-item"><span class="kv-label">Vitórias</span><span class="kv-value font-mono tabular">${c.wins} (${c.win_rate_pct}%)</span></div>
      <div class="kv-item"><span class="kv-label">Pódios</span><span class="kv-value font-mono tabular">${c.podiums}</span></div>
      <div class="kv-item"><span class="kv-label">Posição média</span><span class="kv-value font-mono tabular">${c.avg_position != null ? `${c.avg_position}º` : "—"}</span></div>
      <div class="kv-item"><span class="kv-label">Velocidade média</span><span class="kv-value font-mono tabular">${c.avg_speed_kmh != null ? `${c.avg_speed_kmh} km/h` : "—"}</span></div>
      <div class="kv-item"><span class="kv-label">Tempo em pista</span><span class="kv-value font-mono tabular">${esc(formatDurationHuman(c.total_time_seconds))}</span></div>
    </div>

    <div>
      <div class="card-header" style="margin-bottom:8px"><h2>Últimas corridas</h2></div>
      <div class="car-recent-list">${recentHtml}</div>
    </div>

    <div class="modal-footer">
      <button type="button" class="btn btn-ghost" id="btn-detail-close-2">Fechar</button>
      <button type="button" class="btn btn-primary" id="btn-detail-edit">Editar Carro</button>
    </div>
  `;

  document.getElementById("btn-detail-close-2").addEventListener("click", closeCarDetail);
  document.getElementById("btn-detail-edit").addEventListener("click", () => {
    closeCarDetail();
    openEditCar(slug);
  });
  const mergeQuick = document.getElementById("btn-detail-merge");
  if (mergeQuick) {
    mergeQuick.addEventListener("click", () => {
      closeCarDetail();
      openEditCar(slug, c.possible_duplicates[0].slug);
    });
  }

  document.getElementById("car-detail-modal").classList.remove("hidden");
}

function closeCarDetail() {
  document.getElementById("car-detail-modal").classList.add("hidden");
}
document.getElementById("car-detail-close").addEventListener("click", closeCarDetail);
document.getElementById("car-detail-backdrop").addEventListener("click", closeCarDetail);

function openCreateCar() {
  document.getElementById("car-form-title").textContent = "Novo Carro";
  document.getElementById("cf-mode").value = "create";
  document.getElementById("cf-slug").value = "";
  document.getElementById("cf-name").value = "";
  document.getElementById("cf-pi").value = "";
  document.getElementById("cf-notes").value = "";
  selects.cfClass.setValue("A", false);
  carDropzone.clear();
  document.getElementById("cf-merge-wrap").classList.add("hidden");
  document.getElementById("car-form-modal").classList.remove("hidden");
}

function openEditCar(slug, preselectMergeSlug = "") {
  const c = state.cars.find((x) => x.slug === slug);
  if (!c) return;
  document.getElementById("car-form-title").textContent = `Editar — ${c.name}`;
  document.getElementById("cf-mode").value = "edit";
  document.getElementById("cf-slug").value = c.slug;
  document.getElementById("cf-name").value = c.name;
  document.getElementById("cf-pi").value = c.pi ?? "";
  document.getElementById("cf-notes").value = c.notes || "";
  selects.cfClass.setValue(c.car_class || "A", false);

  if (c.image_url) {
    carDropzone.setPreviewUrl(c.image_url, "Foto atual");
  } else {
    carDropzone.clear();
  }

  const others = state.cars.filter((x) => x.slug !== slug);
  const mergeSel = document.getElementById("cf-merge-select");
  mergeSel.innerHTML = others.map((o) => `<option value="${esc(o.slug)}">${esc(o.name)} (${o.races} corr.)</option>`).join("");
  selects.cfMerge.refresh();
  if (preselectMergeSlug && others.some((o) => o.slug === preselectMergeSlug)) {
    selects.cfMerge.setValue(preselectMergeSlug, false);
  }
  document.getElementById("cf-merge-wrap").classList.toggle("hidden", others.length === 0);
  document.getElementById("car-form-modal").classList.remove("hidden");
}

function closeCarForm() {
  document.getElementById("car-form-modal").classList.add("hidden");
  closeAllSelects();
}
document.getElementById("btn-new-car").addEventListener("click", openCreateCar);
document.getElementById("car-form-close").addEventListener("click", closeCarForm);
document.getElementById("car-form-cancel").addEventListener("click", closeCarForm);
document.getElementById("car-form-backdrop").addEventListener("click", closeCarForm);

document.getElementById("btn-cf-merge").addEventListener("click", async () => {
  const targetSlug = document.getElementById("cf-slug").value;
  const sourceSlug = document.getElementById("cf-merge-select").value;
  if (!targetSlug || !sourceSlug) return;
  const res = await fetch(`/api/cars/${encodeURIComponent(targetSlug)}/merge`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ source_slug: sourceSlug }),
  });
  if (!res.ok) {
    const err = await res.json();
    showToast(err.detail || "Não foi possível unificar os carros.", true);
    return;
  }
  const data = await res.json();
  closeCarForm();
  showToast(`Unificado "${data.merged_from}" (${data.moved_records} corrida(s) movida(s)).`);
  loadGarage();
  loadDashboard();
});

document.getElementById("car-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  const mode = document.getElementById("cf-mode").value;
  const piVal = document.getElementById("cf-pi").value;
  const payload = {
    name: document.getElementById("cf-name").value.trim(),
    car_class: document.getElementById("cf-class-select").value || null,
    pi: piVal === "" ? null : parseInt(piVal, 10),
    notes: document.getElementById("cf-notes").value.trim() || null,
  };

  let res;
  if (mode === "create") {
    res = await fetch("/api/cars", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
  } else {
    const slug = document.getElementById("cf-slug").value;
    res = await fetch(`/api/cars/${encodeURIComponent(slug)}`, {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
  }

  if (!res.ok) {
    const err = await res.json();
    showToast(err.detail || "Não foi possível salvar o carro.", true);
    return;
  }

  const saved = await res.json();
  const fileInput = document.getElementById("cf-image-file");
  if (fileInput.files.length > 0) {
    const fd = new FormData();
    fd.append("file", fileInput.files[0]);
    await fetch(`/api/cars/${encodeURIComponent(saved.slug)}/image`, { method: "POST", body: fd });
  }

  closeCarForm();
  showToast(`Carro "${saved.name}" salvo!`);
  loadGarage();
  loadDashboard();
});

// ================= HISTÓRICO (RACES) =================
function cleanupDynamicLinkSelects() {
  state.dynamicLinkSelects.forEach((s) => s.destroy());
  state.dynamicLinkSelects = [];
}

function difficultyBadge(label) {
  if (!label) return '<span class="muted">—</span>';
  const low = String(label).toLowerCase();
  const isExpert = low.includes("experiente");
  const short = isExpert ? "Experiente" : low.includes("muito talento") ? "M. Talento" : label;
  return `<span class="diff-pill${isExpert ? " is-expert" : ""}">${esc(short)}</span>`;
}

async function ensureDifficultyProfiles() {
  if (state.difficultyProfiles.length > 0) return;
  const res = await fetch("/api/difficulty-profiles");
  if (res.ok) {
    state.difficultyProfiles = (await res.json()).profiles || [];
  }
}

async function loadRaces() {
  cleanupDynamicLinkSelects();
  if (state.tracks.length === 0) {
    const tr = await fetch("/api/tracks");
    state.tracks = (await tr.json()).tracks;
  }
  await ensureDifficultyProfiles();

  const source = document.getElementById("race-source-filter").value;
  const q = document.getElementById("race-search").value.trim();
  const onlyPending = document.getElementById("race-only-pending").checked;

  const params = new URLSearchParams({ source });
  if (q) params.set("q", q);
  if (onlyPending) params.set("only_pending", "true");

  const res = await fetch(`/api/races?${params.toString()}`);
  const data = await res.json();
  state.races = data.races || [];
  document.getElementById("races-count").textContent = `${state.races.length} registro(s)`;

  const trackOptions = state.tracks
    .map((t) => `<option value="${esc(t.slug)}">${esc(t.name)}</option>`)
    .join("");

  const tbody = document.getElementById("races-tbody");
  if (state.races.length === 0) {
    tbody.innerHTML = `<tr><td colspan="9" class="muted" style="text-align:center;padding:28px">Nenhum registro encontrado.</td></tr>`;
    return;
  }

  tbody.innerHTML = state.races
    .map((r) => {
      const trackCell = r.needs_track_review
        ? `<span class="badge badge-pending">Pendente</span> ${esc(r.track_name)}`
        : `<strong>${esc(r.canonical_track_name || r.track_name)}</strong>`;

      const lapPill = r.is_circuit && r.laps_count && r.laps_count > 1 ? `<span class="lap-pill">${r.laps_count}v</span>` : "";
      const speedCell =
        r.avg_speed_kmh != null
          ? `${r.avg_speed_kmh} km/h${lapPill}`
          : r.is_circuit
          ? `<span class="text-subtle" title="Adicione a melhor volta em Editar">—</span>`
          : "—";

      const actionButtons = [];
      if (source === "live") {
        actionButtons.push(`<button type="button" class="btn btn-ghost btn-sm" data-edit-race="${r.id}">Editar</button>`);
      }
      if (source === "live" && r.needs_track_review) {
        actionButtons.push(
          `<select id="link-sel-${r.id}" data-link-select="${r.id}">${trackOptions}</select>`,
          `<button type="button" class="btn btn-primary btn-sm" data-link-btn="${r.id}">Vincular</button>`
        );
      } else if (r.screenshot_url && r.screenshot_exists) {
        actionButtons.push(
          `<button type="button" class="btn btn-ghost btn-sm" data-shot-url="${esc(r.screenshot_url)}" data-shot-title="${esc(r.canonical_track_name || r.track_name)}">Imagem</button>`
        );
      }

      return `
        <tr>
          <td class="cell-nowrap muted font-mono">${esc(formatDateShort(r.captured_at))}</td>
          <td>${trackCell}</td>
          <td class="cell-nowrap font-mono tabular">${r.position_int != null ? `${r.position_int}º` : esc(r.position_raw || "—")}</td>
          <td class="cell-ellipsis" style="max-width:190px" title="${esc(r.canonical_car_name || r.car_name)}">${esc(r.canonical_car_name || r.car_name)}</td>
          <td class="cell-nowrap">${classBadge(r.car_class)} <span class="muted font-mono">${esc(r.pi ?? "")}</span></td>
          <td class="cell-nowrap font-mono tabular">${esc(r.final_time || "—")}</td>
          <td class="cell-nowrap muted font-mono tabular">${speedCell}</td>
          <td class="cell-nowrap">${difficultyBadge(r.drivatar_difficulty)}</td>
          <td class="cell-nowrap"><div class="row-actions">${actionButtons.join("") || '<span class="muted">—</span>'}</div></td>
        </tr>`;
    })
    .join("");

  // Upgrade every dynamically rendered pending-race selector to CustomSelect
  tbody.querySelectorAll("select[data-link-select]").forEach((sel) => {
    state.dynamicLinkSelects.push(new CustomSelect(sel, { compact: true }));
  });
}

async function openEditRace(recordId) {
  const r = state.races.find((x) => String(x.id) === String(recordId));
  if (!r) return;
  await ensureDifficultyProfiles();
  if (state.tracks.length === 0) {
    state.tracks = (await (await fetch("/api/tracks")).json()).tracks;
  }

  const trSel = document.getElementById("re-track-select");
  trSel.innerHTML = state.tracks.map((t) => `<option value="${esc(t.slug)}">${esc(t.name)}</option>`).join("");
  selects.reTrack.refresh();
  if (r.track_slug) selects.reTrack.setValue(r.track_slug, false);

  const dfSel = document.getElementById("re-diff-select");
  dfSel.innerHTML = state.difficultyProfiles
    .map((p) => `<option value="${p.id}">${esc(p.name)}</option>`)
    .join("");
  selects.reDiff.refresh();
  if (r.difficulty_profile_id) selects.reDiff.setValue(String(r.difficulty_profile_id), false);

  document.getElementById("re-id").value = r.id;
  document.getElementById("race-edit-title").textContent = `Editar Corrida #${r.id}`;
  document.getElementById("re-position").value = r.position_int ?? "";
  document.getElementById("re-car-name").value = r.canonical_car_name || r.car_name || "";
  selects.reClass.setValue(r.car_class || "A", false);
  document.getElementById("re-pi").value = r.pi ?? "";
  document.getElementById("re-final-time").value = r.final_time || "";
  document.getElementById("re-best-lap").value = r.best_lap_time || "";
  document.getElementById("re-laps").value = r.laps_count ?? "";
  document.getElementById("re-learn-alias").checked = Boolean(r.needs_track_review);

  document.getElementById("race-edit-modal").classList.remove("hidden");
}

function closeRaceEdit() {
  document.getElementById("race-edit-modal").classList.add("hidden");
  closeAllSelects();
}
document.getElementById("race-edit-close").addEventListener("click", closeRaceEdit);
document.getElementById("race-edit-cancel").addEventListener("click", closeRaceEdit);
document.getElementById("race-edit-backdrop").addEventListener("click", closeRaceEdit);

document.getElementById("race-edit-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  const id = document.getElementById("re-id").value;
  const posVal = document.getElementById("re-position").value;
  const piVal = document.getElementById("re-pi").value;
  const lapsVal = document.getElementById("re-laps").value;
  const diffVal = document.getElementById("re-diff-select").value;

  const payload = {
    track_slug: document.getElementById("re-track-select").value || null,
    position_int: posVal === "" ? null : parseInt(posVal, 10),
    car_name: document.getElementById("re-car-name").value.trim() || null,
    car_class: document.getElementById("re-class-select").value || null,
    pi: piVal === "" ? null : parseInt(piVal, 10),
    final_time: document.getElementById("re-final-time").value.trim() || null,
    best_lap_time: document.getElementById("re-best-lap").value.trim(),
    laps_count: lapsVal === "" ? null : parseInt(lapsVal, 10),
    difficulty_profile_id: diffVal === "" ? null : parseInt(diffVal, 10),
    learn_track_alias: document.getElementById("re-learn-alias").checked,
  };

  const res = await fetch(`/api/races/${id}`, {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  if (!res.ok) {
    const err = await res.json();
    showToast(err.detail || "Não foi possível salvar a corrida.", true);
    return;
  }
  closeRaceEdit();
  showToast(`Corrida #${id} atualizada!`);
  loadRaces();
  loadDashboard();
});

document.getElementById("races-tbody").addEventListener("click", async (e) => {
  const editBtn = e.target.closest("[data-edit-race]");
  if (editBtn) {
    openEditRace(editBtn.dataset.editRace);
    return;
  }

  const linkBtn = e.target.closest("[data-link-btn]");
  if (linkBtn) {
    const id = linkBtn.dataset.linkBtn;
    const slug = document.getElementById(`link-sel-${id}`).value;
    const res = await fetch(`/api/races/${id}/link-track`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ slug, learn_alias: true }),
    });
    if (res.ok) {
      showToast("Corrida vinculada ao circuito!");
      loadRaces();
    } else {
      showToast("Não foi possível vincular a corrida.", true);
    }
    return;
  }

  const shotBtn = e.target.closest("[data-shot-url]");
  if (shotBtn) {
    document.getElementById("shot-modal-title").textContent = shotBtn.dataset.shotTitle;
    document.getElementById("shot-modal-img").src = shotBtn.dataset.shotUrl;
    document.getElementById("shot-modal").classList.remove("hidden");
  }
});

document.getElementById("shot-modal-close").addEventListener("click", () => {
  document.getElementById("shot-modal").classList.add("hidden");
});
document.getElementById("shot-modal-backdrop").addEventListener("click", () => {
  document.getElementById("shot-modal").classList.add("hidden");
});

document.getElementById("race-source-filter").addEventListener("change", loadRaces);
document.getElementById("race-search").addEventListener("input", loadRaces);
document.getElementById("race-only-pending").addEventListener("change", loadRaces);

// ================= ANÁLISE DE CAPTURA (INSPECTOR) =================
function clearInspectorCanvas() {
  const canvas = document.getElementById("roi-canvas");
  const empty = document.getElementById("canvas-empty");
  state.lastInspectorImg = null;
  state.lastInspectorResult = null;
  canvas.style.display = "none";
  empty.style.display = "block";
  document.getElementById("canvas-dims").textContent = "";
  document.getElementById("inspector-meta").textContent = "";
}

function previewInspectorSource(src, label = "") {
  if (!src) {
    clearInspectorCanvas();
    return;
  }
  state.lastInspectorResult = null;
  const img = new Image();
  img.onload = () => {
    state.lastInspectorImg = img;
    state.inspectorPreviewUrl = src;
    drawInspectorCanvas();
    document.getElementById("canvas-dims").textContent = `${img.naturalWidth} × ${img.naturalHeight} px`;
    document.getElementById("inspector-meta").textContent = label ? `Prévia: ${label}` : "";
    document.getElementById("inspector-results").innerHTML =
      `<p class="muted">Prévia carregada. Clique em <strong>Analisar Captura</strong> para ler os dados desta imagem.</p>`;
  };
  img.src = src;
}

async function loadInspectorImages() {
  const sel = document.getElementById("inspector-image-select");
  if (sel.options.length > 0) return;

  const res = await fetch("/api/inspector/images");
  const data = await res.json();
  const groupLabel = (g) => (g === "live" ? "Ao Vivo" : "Referência");
  sel.innerHTML = data.images
    .map(
      (img) =>
        `<option value="${esc(img.rel_path)}" data-url="${esc(img.url)}">${groupLabel(img.group)} — ${esc(img.name)}</option>`
    )
    .join("");
  selects.inspectorImage.refresh();

  // Immediately preview the first image upon entering Análise de Captura
  if (sel.options.length > 0 && !state.inspectorUploadedFile && !state.lastInspectorImg) {
    const first = sel.options[0];
    previewInspectorSource(first.dataset.url, first.textContent);
  }
}

document.getElementById("inspector-image-select").addEventListener("change", () => {
  const sel = document.getElementById("inspector-image-select");
  const opt = sel.options[sel.selectedIndex];
  inspectorDropzone.clear(false);
  state.inspectorUploadedFile = null;
  if (opt?.dataset.url) {
    previewInspectorSource(opt.dataset.url, opt.textContent);
  }
});

// Allow dropping images directly onto the Canvas preview stage
const roiStage = document.getElementById("roi-stage");
["dragenter", "dragover"].forEach((evt) => {
  roiStage.addEventListener(evt, (e) => {
    e.preventDefault();
    e.stopPropagation();
    roiStage.classList.add("is-dragover");
  });
});
["dragleave", "drop"].forEach((evt) => {
  roiStage.addEventListener(evt, (e) => {
    e.preventDefault();
    e.stopPropagation();
    roiStage.classList.remove("is-dragover");
  });
});
roiStage.addEventListener("drop", (e) => {
  const file = e.dataTransfer?.files?.[0] || null;
  if (file && file.type.startsWith("image/")) {
    inspectorDropzone.setDroppedFile(file);
  }
});

function drawInspectorCanvas() {
  const canvas = document.getElementById("roi-canvas");
  const empty = document.getElementById("canvas-empty");
  const img = state.lastInspectorImg;
  if (!img) {
    canvas.style.display = "none";
    empty.style.display = "block";
    return;
  }

  canvas.style.display = "block";
  empty.style.display = "none";
  canvas.width = img.naturalWidth;
  canvas.height = img.naturalHeight;
  const ctx = canvas.getContext("2d");
  ctx.drawImage(img, 0, 0);

  const result = state.lastInspectorResult;
  const rois = result?.rois;
  if (!rois) return;

  document.getElementById("canvas-dims").textContent = `${rois.frame_width} × ${rois.frame_height} px`;

  const drawBox = (box, color, label, lineWidth = 4) => {
    if (!box) return;
    const [x, y, w, h] = box;
    ctx.save();
    ctx.strokeStyle = color;
    ctx.lineWidth = lineWidth;
    ctx.strokeRect(x, y, w, h);
    ctx.fillStyle = color;
    ctx.font = "600 17px Inter, Segoe UI, sans-serif";
    const textW = ctx.measureText(label).width + 16;
    const labelY = Math.max(26, y - 4);
    ctx.fillRect(x, labelY - 24, textW, 24);
    ctx.fillStyle = "#08090c";
    ctx.fillText(label, x + 8, labelY - 6);
    ctx.restore();
  };

  if (document.getElementById("toggle-table").checked) drawBox(rois.table_roi, "#10b981", "Classificação", 4);
  if (document.getElementById("toggle-track").checked) drawBox(rois.track_roi, "#38bdf8", "Circuito", 4);
  if (document.getElementById("toggle-anchor").checked) drawBox(rois.anchor, "#eab308", "Cabeçalho", 3);
  if (document.getElementById("toggle-player").checked && rois.player_row_roi) {
    drawBox(rois.player_row_roi, "#e11d48", "Linha do Piloto", 5);
  }
}

["toggle-anchor", "toggle-track", "toggle-table", "toggle-player"].forEach((id) => {
  document.getElementById(id).addEventListener("change", drawInspectorCanvas);
});

function renderInspectorPayload(data, fallbackSrc) {
  const firstKey = Object.keys(data.results)[0];
  state.lastInspectorResult = data.results[firstKey];

  const img = new Image();
  img.onload = () => {
    state.lastInspectorImg = img;
    drawInspectorCanvas();
  };
  img.src = data.image_url || fallbackSrc;

  document.getElementById("inspector-meta").textContent = `${data.image_name} • ${data.frame_width}×${data.frame_height}`;
  document.getElementById("inspector-results").innerHTML = Object.entries(data.results)
    .map(([name, r]) => {
      const t = r.telemetry || {};
      const stepsHtml = (r.trace || [])
        .map(
          (n) => `
          <div class="cot-step">
            <span class="cot-step-left">
              <span class="cot-dot status-${esc(n.status)}"></span>
              <span>${esc(formatStepName(n.node))}</span>
            </span>
            <span class="muted font-mono tabular">${(n.duration_ms / 1000).toFixed(2)}s</span>
          </div>`
        )
        .join("");

      const rawCount = (r.raw_ocr?.track_texts?.length || 0) + (r.raw_ocr?.table_texts?.length || 0);
      return `
      <div class="provider-block">
        <div class="provider-head">
          <h3>${esc(formatEngineLabel(name))}</h3>
          <span class="status-pill is-ok">${(r.total_duration_ms / 1000).toFixed(2)}s</span>
        </div>

        <div class="kv-grid">
          <div class="kv-item"><span class="kv-label">Circuito</span><span class="kv-value">${esc(r.track_match?.canonical_name || t.pista || "—")}</span></div>
          <div class="kv-item"><span class="kv-label">Tempo final</span><span class="kv-value font-mono">${esc(t.tempo || "—")}</span></div>
          <div class="kv-item"><span class="kv-label">Carro</span><span class="kv-value">${esc(t.carro || "—")}</span></div>
          <div class="kv-item"><span class="kv-label">Classe / PI</span><span class="kv-value">${classBadge(t.classe)} <span class="font-mono">${esc(t.pi || "—")}</span></span></div>
          <div class="kv-item"><span class="kv-label">Posição</span><span class="kv-value font-mono">${esc(t.posicao || "—")}</span></div>
          <div class="kv-item"><span class="kv-label">Qualidade</span><span class="kv-value">${r.used_fallback ? "Revisão automática" : "Leitura direta"}</span></div>
        </div>

        <details class="cot-card" open>
          <summary>Etapas da análise (${(r.trace || []).length})</summary>
          <div class="cot-steps">${stepsHtml}</div>
        </details>

        <details class="raw-ocr-details">
          <summary>Ver texto bruto reconhecido (${rawCount} linhas)</summary>
          <pre>${esc(JSON.stringify(r.raw_ocr, null, 2))}</pre>
        </details>
      </div>`;
    })
    .join("");
}

document.getElementById("btn-run-inspector").addEventListener("click", async () => {
  const btn = document.getElementById("btn-run-inspector");
  const fileInput = document.getElementById("inspector-file-upload");
  const sel = document.getElementById("inspector-image-select");
  const prov = document.getElementById("inspector-provider").value;

  const fd = new FormData();
  let previewSrc = null;

  if (state.inspectorUploadedFile) {
    fd.append("file", state.inspectorUploadedFile);
    previewSrc = state.inspectorPreviewUrl;
  } else if (fileInput.files.length > 0) {
    fd.append("file", fileInput.files[0]);
    previewSrc = URL.createObjectURL(fileInput.files[0]);
  } else if (sel.value) {
    fd.append("image_rel_path", sel.value);
    previewSrc = sel.options[sel.selectedIndex]?.dataset.url || null;
  } else {
    showToast("Selecione ou envie uma imagem primeiro.", true);
    return;
  }

  fd.append("ocr_provider", prov === "both" ? "rapidocr" : prov);
  fd.append("compare_both", prov === "both" ? "true" : "false");

  btn.disabled = true;
  btn.textContent = "Analisando...";
  document.getElementById("inspector-results").innerHTML = `<p class="muted">Lendo informações da imagem...</p>`;

  try {
    const res = await fetch("/api/inspector/run", { method: "POST", body: fd });
    if (!res.ok) {
      const err = await res.json();
      showToast(err.detail || "Não foi possível analisar a imagem.", true);
      return;
    }
    renderInspectorPayload(await res.json(), previewSrc);
  } finally {
    btn.disabled = false;
    btn.textContent = "Analisar Captura";
  }
});

// ================= TESTES EM LOTE (SIMULATIONS) =================
async function loadSimulationRuns() {
  const res = await fetch("/api/simulations/runs");
  if (!res.ok) return;
  const data = await res.json();
  const s = data.state;
  const statusEl = document.getElementById("sim-status");
  if (s.running) {
    statusEl.textContent = "Teste em andamento na base separada...";
  } else if (s.last_error) {
    statusEl.textContent = `Atenção: ${s.last_error}`;
  } else if (s.last_run_id) {
    statusEl.textContent = `Último teste concluído (#${s.last_run_id}).`;
  } else {
    statusEl.textContent = "Nenhuma corrida real é alterada durante o teste.";
  }

  document.getElementById("sim-runs-tbody").innerHTML = data.runs
    .map((r) => {
      const statusPill = r.status === "completed" ? "is-ok" : r.status === "failed" ? "is-err" : "is-wait";
      return `
      <tr>
        <td class="font-mono muted">#${r.id}</td>
        <td class="cell-ellipsis">${esc(formatEngineLabel(r.model_name))}</td>
        <td class="cell-nowrap"><span class="status-pill ${statusPill}">${esc(formatRunStatus(r.status))}</span></td>
        <td class="font-mono tabular">${esc(formatDurationHuman(r.duration_seconds))}</td>
        <td class="font-mono tabular">${r.metrics?.images_total ?? "—"}</td>
        <td class="font-mono tabular">${r.metrics?.valid_records_saved ?? "—"}</td>
        <td class="font-mono tabular">${r.metrics?.avg_match_score != null ? `${Math.round(r.metrics.avg_match_score * 100)}%` : "—"}</td>
      </tr>`;
    })
    .join("");
}

document.getElementById("btn-run-sim").addEventListener("click", async () => {
  const ocr_provider = document.getElementById("sim-provider").value;
  const res = await fetch("/api/simulations/run", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ ocr_provider, use_extraction_graph: true, detection_threshold: 0.55 }),
  });
  if (res.ok) {
    showToast("Teste em lote iniciado na base separada.");
    loadSimulationRuns();
    setTimeout(loadSimulationRuns, 4000);
  } else {
    const err = await res.json();
    showToast(err.detail || "Não foi possível iniciar o teste.", true);
  }
});

// ================= BOOTSTRAP =================
startHeroAnimation();
loadDashboard();
refreshMonitorStatus();
