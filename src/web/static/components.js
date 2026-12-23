/* ==========================================================================
   APEX TELEMETRY — Reusable UI Components & Human Product Formatters
   Zero build step (native ES module)
   ========================================================================== */

const CHEVRON_SVG = `<svg class="cselect-chevron" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><polyline points="6 9 12 15 18 9"/></svg>`;
const CHECK_SVG = `<svg class="cselect-check" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round"><polyline points="20 6 9 17 4 12"/></svg>`;
const UPLOAD_SVG = `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"/><polyline points="17 8 12 3 7 8"/><line x1="12" y1="3" x2="12" y2="15"/></svg>`;

let openSelectInstance = null;

function closeOpenSelect() {
  if (openSelectInstance) {
    openSelectInstance.close();
  }
}

document.addEventListener("pointerdown", (e) => {
  if (!openSelectInstance) return;
  if (openSelectInstance.wrapper.contains(e.target) || openSelectInstance.menu.contains(e.target)) {
    return;
  }
  openSelectInstance.close();
});

document.addEventListener("keydown", (e) => {
  if (e.key === "Escape" && openSelectInstance) {
    openSelectInstance.close();
  }
});

window.addEventListener("resize", () => {
  if (openSelectInstance) openSelectInstance.positionMenu();
});

window.addEventListener(
  "scroll",
  (e) => {
    if (!openSelectInstance) return;
    if (openSelectInstance.menu.contains(e.target)) return;
    openSelectInstance.positionMenu();
  },
  true
);

/**
 * Custom styled dropdown bound to a native <select> element.
 * Keeps the underlying <select> synchronized for seamless DOM reads/events.
 */
export class CustomSelect {
  constructor(selectEl, options = {}) {
    this.select = selectEl;
    this.compact = Boolean(options.compact);
    this.placeholder = options.placeholder || "Selecionar...";
    this.isOpen = false;
    this.focusedIndex = -1;

    this.wrapper = document.createElement("div");
    this.wrapper.className = `cselect${this.compact ? " cselect--sm" : ""}`;

    this.trigger = document.createElement("button");
    this.trigger.type = "button";
    this.trigger.className = "cselect-trigger";
    this.trigger.setAttribute("aria-haspopup", "listbox");
    this.trigger.setAttribute("aria-expanded", "false");

    this.labelEl = document.createElement("span");
    this.labelEl.className = "cselect-label";

    this.trigger.appendChild(this.labelEl);
    this.trigger.insertAdjacentHTML("beforeend", CHEVRON_SVG);

    this.menu = document.createElement("div");
    this.menu.className = "cselect-menu";
    this.menu.setAttribute("role", "listbox");

    // Wrap select cleanly without destroying its id/value
    this.select.classList.add("sr-only-select");
    this.select.parentNode.insertBefore(this.wrapper, this.select);
    this.wrapper.appendChild(this.select);
    this.wrapper.appendChild(this.trigger);
    document.body.appendChild(this.menu);

    this.trigger.addEventListener("click", (e) => {
      e.preventDefault();
      e.stopPropagation();
      this.toggle();
    });

    this.trigger.addEventListener("keydown", (e) => this._handleKey(e));
    this.select.addEventListener("change", () => this.syncLabel());

    this.refresh();
  }

  toggle() {
    if (this.isOpen) {
      this.close();
    } else {
      this.open();
    }
  }

  open() {
    if (this.select.disabled) return;
    if (openSelectInstance && openSelectInstance !== this) {
      openSelectInstance.close();
    }
    this.refresh();
    this.isOpen = true;
    openSelectInstance = this;
    this.wrapper.classList.add("is-open");
    this.menu.classList.add("is-open");
    this.trigger.setAttribute("aria-expanded", "true");
    this.positionMenu();

    const selectedIdx = this.select.selectedIndex;
    this.focusedIndex = selectedIdx >= 0 ? selectedIdx : 0;
    this._updateFocusClass();

    const selectedBtn = this.menu.querySelector(".cselect-option.is-selected");
    if (selectedBtn) {
      selectedBtn.scrollIntoView({ block: "nearest" });
    }
  }

  close() {
    if (!this.isOpen) return;
    this.isOpen = false;
    if (openSelectInstance === this) {
      openSelectInstance = null;
    }
    this.wrapper.classList.remove("is-open");
    this.menu.classList.remove("is-open");
    this.trigger.setAttribute("aria-expanded", "false");
  }

  positionMenu() {
    const rect = this.trigger.getBoundingClientRect();
    const minW = Math.max(rect.width, 180);
    const maxW = Math.min(window.innerWidth - 16, Math.max(minW, 340));
    this.menu.style.width = `${Math.min(maxW, Math.max(rect.width, 190))}px`;

    const left = Math.max(8, Math.min(rect.left, window.innerWidth - this.menu.offsetWidth - 8));
    this.menu.style.left = `${left}px`;

    const spaceBelow = window.innerHeight - rect.bottom - 12;
    const spaceAbove = rect.top - 12;
    const desiredH = Math.min(260, this.menu.scrollHeight || 220);

    if (spaceBelow < Math.min(desiredH, 160) && spaceAbove > spaceBelow) {
      this.menu.style.top = `${Math.max(8, rect.top - Math.min(desiredH, spaceAbove) - 6)}px`;
      this.menu.style.maxHeight = `${Math.max(120, Math.min(260, spaceAbove))}px`;
    } else {
      this.menu.style.top = `${rect.bottom + 6}px`;
      this.menu.style.maxHeight = `${Math.max(120, Math.min(260, spaceBelow))}px`;
    }
  }

  syncLabel() {
    const opt = this.select.options[this.select.selectedIndex];
    if (opt) {
      this.labelEl.textContent = opt.textContent;
      this.labelEl.classList.toggle("is-placeholder", opt.value === "" && !this.select.options[0]?.textContent);
    } else {
      this.labelEl.textContent = this.placeholder;
      this.labelEl.classList.add("is-placeholder");
    }
  }

  refresh() {
    this.syncLabel();
    this.menu.innerHTML = "";
    const opts = Array.from(this.select.options);

    if (opts.length === 0) {
      const empty = document.createElement("div");
      empty.className = "cselect-option";
      empty.style.cursor = "default";
      empty.textContent = "Nenhuma opção disponível";
      this.menu.appendChild(empty);
      return;
    }

    opts.forEach((opt, idx) => {
      const btn = document.createElement("button");
      btn.type = "button";
      btn.role = "option";
      const isSelected = idx === this.select.selectedIndex;
      btn.className = `cselect-option${isSelected ? " is-selected" : ""}`;
      btn.setAttribute("aria-selected", isSelected ? "true" : "false");

      const text = document.createElement("span");
      text.className = "cselect-option-text";
      text.textContent = opt.textContent;
      btn.appendChild(text);

      if (isSelected) {
        btn.insertAdjacentHTML("beforeend", CHECK_SVG);
      }

      btn.addEventListener("click", (e) => {
        e.preventDefault();
        e.stopPropagation();
        this.setValue(opt.value, true);
        this.close();
        this.trigger.focus();
      });

      this.menu.appendChild(btn);
    });
  }

  setValue(val, emit = false) {
    this.select.value = val;
    this.syncLabel();
    if (emit) {
      this.select.dispatchEvent(new Event("change", { bubbles: true }));
    }
  }

  _updateFocusClass() {
    const items = Array.from(this.menu.querySelectorAll(".cselect-option"));
    items.forEach((el, i) => {
      el.classList.toggle("is-focused", i === this.focusedIndex);
    });
    if (items[this.focusedIndex]) {
      items[this.focusedIndex].scrollIntoView({ block: "nearest" });
    }
  }

  _handleKey(e) {
    const count = this.select.options.length;
    if (e.key === "ArrowDown") {
      e.preventDefault();
      if (!this.isOpen) {
        this.open();
      } else if (count > 0) {
        this.focusedIndex = (this.focusedIndex + 1) % count;
        this._updateFocusClass();
      }
    } else if (e.key === "ArrowUp") {
      e.preventDefault();
      if (!this.isOpen) {
        this.open();
      } else if (count > 0) {
        this.focusedIndex = (this.focusedIndex - 1 + count) % count;
        this._updateFocusClass();
      }
    } else if (e.key === "Enter" || e.key === " ") {
      e.preventDefault();
      if (!this.isOpen) {
        this.open();
      } else if (this.focusedIndex >= 0 && this.select.options[this.focusedIndex]) {
        this.setValue(this.select.options[this.focusedIndex].value, true);
        this.close();
      }
    } else if (e.key === "Escape") {
      this.close();
    }
  }

  destroy() {
    this.close();
    this.menu.remove();
  }
}

/**
 * Custom drag-and-drop image dropzone synced to a hidden <input type="file">.
 */
export class FileDropzone {
  constructor(containerEl, inputEl, options = {}) {
    this.container = containerEl;
    this.input = inputEl;
    this.emptyTitle = options.emptyTitle || "Arraste uma imagem aqui";
    this.emptyHint = options.emptyHint || "ou clique para selecionar do computador";
    this.onFileChange = options.onFileChange || (() => {});
    this._objectUrl = null;
    this._externalPreviewUrl = null;
    this._externalPreviewLabel = null;

    this.container.classList.add("dropzone");
    this.contentEl = document.createElement("div");
    this.contentEl.style.display = "contents";
    this.container.appendChild(this.contentEl);

    this.container.addEventListener("click", (e) => {
      if (e.target.closest(".dropzone-clear")) return;
      this.input.click();
    });

    this.input.addEventListener("change", () => {
      const file = this.input.files?.[0] || null;
      this.applyFile(file, false);
    });

    ["dragenter", "dragover"].forEach((evt) => {
      this.container.addEventListener(evt, (e) => {
        e.preventDefault();
        e.stopPropagation();
        this.container.classList.add("is-dragover");
      });
    });

    ["dragleave", "drop"].forEach((evt) => {
      this.container.addEventListener(evt, (e) => {
        e.preventDefault();
        e.stopPropagation();
        this.container.classList.remove("is-dragover");
      });
    });

    this.container.addEventListener("drop", (e) => {
      const file = e.dataTransfer?.files?.[0] || null;
      if (file && file.type.startsWith("image/")) {
        this.setDroppedFile(file);
      }
    });

    this.render();
  }

  _revokeUrl() {
    if (this._objectUrl) {
      URL.revokeObjectURL(this._objectUrl);
      this._objectUrl = null;
    }
  }

  setDroppedFile(file) {
    if (!file || !file.type.startsWith("image/")) return;
    try {
      const dt = new DataTransfer();
      dt.items.add(file);
      this.input.files = dt.files;
    } catch {
      // Fallback: caller still receives the file in onFileChange
    }
    this.applyFile(file, true);
  }

  applyFile(file) {
    this._revokeUrl();
    this._externalPreviewUrl = null;
    this._externalPreviewLabel = null;
    if (file) {
      this._objectUrl = URL.createObjectURL(file);
    }
    this.render();
    this.onFileChange(file, this._objectUrl);
  }

  setPreviewUrl(url, label = "Imagem atual") {
    this._revokeUrl();
    this.input.value = "";
    this._externalPreviewUrl = url || null;
    this._externalPreviewLabel = label;
    this.render();
  }

  clear(emit = false) {
    this._revokeUrl();
    this._externalPreviewUrl = null;
    this._externalPreviewLabel = null;
    this.input.value = "";
    this.render();
    if (emit) {
      this.onFileChange(null, null);
    }
  }

  render() {
    const file = this.input.files?.[0] || null;
    const previewUrl = this._objectUrl || this._externalPreviewUrl;

    if (file || previewUrl) {
      const title = file ? file.name : this._externalPreviewLabel || "Imagem selecionada";
      const hint = file ? `${(file.size / 1024).toFixed(0)} KB • Clique para trocar` : "Arraste outra imagem para substituir";
      this.contentEl.innerHTML = "";

      if (previewUrl) {
        const img = document.createElement("img");
        img.className = "dropzone-thumb";
        img.src = previewUrl;
        img.alt = title;
        this.contentEl.appendChild(img);
      }

      const copy = document.createElement("div");
      copy.className = "dropzone-copy";
      const t = document.createElement("span");
      t.className = "dropzone-title";
      t.textContent = title;
      const h = document.createElement("span");
      h.className = "dropzone-hint";
      h.textContent = hint;
      copy.append(t, h);
      this.contentEl.appendChild(copy);

      if (file) {
        const clearBtn = document.createElement("button");
        clearBtn.type = "button";
        clearBtn.className = "dropzone-clear";
        clearBtn.title = "Remover arquivo";
        clearBtn.setAttribute("aria-label", "Remover arquivo");
        clearBtn.textContent = "×";
        clearBtn.addEventListener("click", (e) => {
          e.preventDefault();
          e.stopPropagation();
          this.clear(true);
        });
        this.contentEl.appendChild(clearBtn);
      }
      return;
    }

    this.contentEl.innerHTML = `
      <div class="dropzone-icon">${UPLOAD_SVG}</div>
      <div class="dropzone-copy">
        <span class="dropzone-title"></span>
        <span class="dropzone-hint"></span>
      </div>
    `;
    this.contentEl.querySelector(".dropzone-title").textContent = this.emptyTitle;
    this.contentEl.querySelector(".dropzone-hint").textContent = this.emptyHint;
  }
}

/* ==========================================================================
   Human-Friendly Product Formatters (Zero Dev / AI Jargon)
   ========================================================================== */

export function formatDurationHuman(seconds) {
  if (seconds == null || Number.isNaN(Number(seconds))) return "—";
  const total = Math.max(0, Math.round(Number(seconds)));
  if (total === 0) return "—";
  const h = Math.floor(total / 3600);
  const m = Math.floor((total % 3600) / 60);
  const s = total % 60;
  if (h > 0) return `${h}h ${String(m).padStart(2, "0")}m`;
  if (m > 0) return `${m}m ${String(s).padStart(2, "0")}s`;
  return `${s}s`;
}

export function formatRunMode(mode) {
  const key = String(mode || "").toLowerCase();
  if (key === "live") return "Ao Vivo";
  if (key === "manual_entry") return "Manual";
  if (key === "simulation") return "Simulação";
  if (key === "csv_migration" || key === "dataset_migration") return "Importação";
  return "Sessão";
}

export function formatEngineLabel(modelName) {
  const raw = String(modelName || "").toLowerCase();
  if (!raw) return "Padrão";
  if (raw.includes("rapidocr")) return "Leitura Rápida";
  if (raw.includes("easyocr")) return "Alta Precisão";
  if (raw.includes("google")) return "Nuvem";
  if (raw.includes("manual") || raw.includes("star_trial")) return "Evento Especial";
  if (raw.includes("legacy") || raw.includes("import")) return "Base Importada";
  return "Padrão";
}

export function formatRunStatus(status) {
  const key = String(status || "").toLowerCase();
  if (key === "completed") return "Concluída";
  if (key === "running") return "Ativa";
  if (key === "failed") return "Interrompida";
  return "—";
}

export function formatMonitorStateLabel(state) {
  const map = {
    idle: "Em espera",
    starting: "Preparando",
    waiting_window: "Aguardando jogo",
    monitoring: "Ativo",
    extracting: "Lendo corrida",
    error: "Atenção",
  };
  return map[String(state || "idle").toLowerCase()] || "Em espera";
}

export function formatStepName(node) {
  const raw = String(node || "").toLowerCase();
  const map = {
    detect_header: "Localização do placar",
    detect: "Localização do placar",
    crop_rois: "Recorte das áreas da tela",
    crop: "Recorte das áreas da tela",
    detect_player_row: "Identificação da linha do piloto",
    player_row: "Identificação da linha do piloto",
    ocr_track: "Leitura do nome do circuito",
    ocr_table: "Leitura da classificação",
    parse_telemetry: "Validação dos dados da corrida",
    parse: "Validação dos dados da corrida",
    match_track: "Identificação no catálogo",
    retry_full_table: "Revisão completa da tabela",
    fallback: "Verificação adicional",
    validate: "Conferência final",
  };
  return map[raw] || node.replace(/_/g, " ");
}

export function closeAllSelects() {
  closeOpenSelect();
}
