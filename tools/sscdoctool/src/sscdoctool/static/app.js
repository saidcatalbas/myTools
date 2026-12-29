"use strict";

(function () {
  const state = {
    csrf: "",
    view: "studio", // studio | workbench
    docs: [],
    activeDocId: null,
    activeDoc: null, // doc_category: 'pdf' | 'text'
    page: 1,
    zoom: 1.3,
    tool: "select",
    renderTick: 0,
    searchMatches: [],
    textLines: [],
    editingLine: null,
    signatures: [],
    systemFonts: [],
    selectedSigDataUrl: null,
    audit: null,
    tourDone: false,
    drawing: false,
    startPt: null,
    currPt: null,
    inkStrokes: [],
    promptCallback: null,
    tdocSyncTimer: null,
  };

  const TOOL_HINTS = {
    select: "",
    "edit-text": "Düzenlemek istediğiniz mevcut metne doğrudan tıklayın",
    text: "Yeni metin eklemek istediğiniz noktaya tıklayın",
    highlight: "Vurgulamak istediğiniz alanın üzerine sürükleyin",
    ink: "Sayfa üzerinde serbest kalem çizimi yapın",
    shape: "Şekil çizmek için sürükleyin",
    note: "Yapışkan yorum notu bırakmak için tıklayın",
    redact: "DİKKAT: Seçilen alandaki metin/görsel PDF'ten KALICI olarak yok edilir",
    signature: "İmzayı yerleştirmek için sayfa üzerinde alan çizin",
  };

  const $ = (id) => document.getElementById(id);

  function toast(msg, type = "info") {
    const el = document.createElement("div");
    el.className = "toast " + type;
    el.textContent = String(msg);
    $("toasts").appendChild(el);
    setTimeout(() => el.remove(), 3600);
  }

  async function apiFetch(url, opts = {}) {
    const headers = Object.assign({}, opts.headers || {});
    if (state.csrf) headers["X-sscDocTool-CSRF"] = state.csrf;
    const res = await fetch(url, Object.assign({}, opts, { headers, credentials: "same-origin" }));
    const contentType = res.headers.get("content-type") || "";
    if (!res.ok) {
      let detail = "İşlem başarısız (" + res.status + ")";
      if (contentType.includes("application/json")) {
        const j = await res.json().catch(() => null);
        if (j && j.detail) detail = j.detail;
      }
      throw new Error(detail);
    }
    if (contentType.includes("application/json")) return res.json();
    return res;
  }

  function apiJson(url, method, bodyObj) {
    return apiFetch(url, {
      method,
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(bodyObj),
    });
  }

  // Expose safe bridge for workbench.js
  window.sscApi = {
    apiFetch,
    apiJson,
    toast,
    openTextInEditor: async (title, content) => {
      const res = await apiJson("/api/tdocs/new", "POST", { title, kind: "txt", content });
      upsertDocInfo(res.doc);
      setAppView("studio");
      await selectDoc(res.doc.doc_id);
    },
    openPdfResultInStudio: async (tokenUrl, name) => {
      const resp = await apiFetch(tokenUrl);
      const blob = await resp.blob();
      const fd = new FormData();
      fd.append("file", new File([blob], name || "belge.pdf", { type: "application/pdf" }));
      const res = await apiFetch("/api/docs/upload", { method: "POST", body: fd });
      upsertDocInfo(res.doc);
      setAppView("studio");
      await selectDoc(res.doc.doc_id);
    },
  };

  function openModal(id) { $(id).classList.remove("hidden"); }
  function closeModal(id) { $(id).classList.add("hidden"); }

  function askTextModal(title, hint, initialVal, cb) {
    $("inputModalTitle").textContent = title;
    $("inputModalHint").textContent = hint || "";
    $("inputModalValue").value = initialVal || "";
    state.promptCallback = cb;
    openModal("inputModal");
    setTimeout(() => $("inputModalValue").focus(), 40);
  }

  // -------------------------------------------------------------------------
  // Zero-Orphan Lifecycle Heartbeat (Guarantees 0 background processes on X!)
  // -------------------------------------------------------------------------
  function startLifecycleHeartbeat() {
    const ping = () => {
      if (!state.csrf) return;
      fetch("/api/lifecycle/ping", {
        method: "POST",
        credentials: "same-origin",
        headers: { "X-sscDocTool-CSRF": state.csrf },
      }).catch(() => {});
    };
    ping();
    setInterval(ping, 1500);

    const signalClosing = () => {
      try {
        if (navigator.sendBeacon) navigator.sendBeacon("/api/lifecycle/closing");
        else fetch("/api/lifecycle/closing", { method: "POST", keepalive: true, credentials: "same-origin" }).catch(() => {});
      } catch (_) {}
    };
    window.addEventListener("pagehide", signalClosing);
    window.addEventListener("beforeunload", signalClosing);
  }

  // -------------------------------------------------------------------------
  // App View Switcher (Belge Stüdyosu <-> Dosya Atölyesi)
  // -------------------------------------------------------------------------
  function setAppView(viewName) {
    state.view = viewName;
    document.querySelectorAll(".app-mode-btn").forEach((b) => b.classList.toggle("active", b.dataset.view === viewName));
    $("view-studio").classList.toggle("active", viewName === "studio");
    $("view-workbench").classList.toggle("active", viewName === "workbench");
  }

  // -------------------------------------------------------------------------
  // Session Boot & Unified Document Tabs (PDF + Text/DOCX/MD/CSV/JSON/XLSX)
  // -------------------------------------------------------------------------
  async function boot() {
    try {
      const info = await apiFetch("/api/session/info");
      state.csrf = info.csrf_token;
      state.tourDone = Boolean(info.tour_done);
      state.docs = info.docs || [];
      state.signatures = info.signatures || [];
      state.systemFonts = info.system_fonts || [];
      if (state.signatures.length) state.selectedSigDataUrl = state.signatures[0].data_url;
      populateFontSelect($("optFontFamily"), { includeAuto: false, defaultLabel: "Varsayılan (Segoe UI)" });

      startLifecycleHeartbeat();
      if (window.sscWorkbenchInit) window.sscWorkbenchInit(info);

      renderTabs();
      renderSavedSignatures();

      if (info.initial_doc_id) await selectDoc(info.initial_doc_id);
      else if (state.docs.length) await selectDoc(state.docs[0].doc_id);
      else updateStudioState();
    } catch (err) {
      toast(err.message, "error");
    }
  }

  function renderTabs() {
    const host = $("docTabs");
    host.replaceChildren();
    state.docs.forEach((d) => {
      const tab = document.createElement("div");
      tab.className = "doc-tab" + (d.doc_id === state.activeDocId ? " active" : "");
      if (d.dirty) {
        const dot = document.createElement("span");
        dot.className = "tab-dot";
        tab.appendChild(dot);
      }
      const badge = document.createElement("span");
      badge.className = "tab-kind";
      badge.textContent = d.doc_category === "text" ? (d.kind || "txt") : "pdf";
      tab.appendChild(badge);

      const title = document.createElement("span");
      title.className = "tab-title";
      title.textContent = d.name;
      title.title = d.source_path || d.name;
      const closeBtn = document.createElement("button");
      closeBtn.className = "tab-close";
      closeBtn.textContent = "×";
      closeBtn.addEventListener("click", async (ev) => {
        ev.stopPropagation();
        await closeDoc(d.doc_id);
      });
      tab.appendChild(title);
      tab.appendChild(closeBtn);
      tab.addEventListener("click", () => {
        setAppView("studio");
        selectDoc(d.doc_id);
      });
      host.appendChild(tab);
    });
  }

  function updateStudioState() {
    const doc = state.activeDoc;
    const isPdf = Boolean(doc && doc.doc_category !== "text");
    const isText = Boolean(doc && doc.doc_category === "text");
    const locked = Boolean(isPdf && doc.locked);

    $("pdfEditorBar").classList.toggle("hidden", !isPdf);
    $("textDocBar").classList.toggle("hidden", !isText);
    $("workspaceRoot").classList.toggle("rail-collapsed", !isPdf);

    $("welcomeScreen").classList.toggle("hidden", Boolean(doc));
    $("lockedScreen").classList.toggle("hidden", !locked);
    $("viewerShell").classList.toggle("hidden", !isPdf || locked);
    $("textEditorShell").classList.toggle("hidden", !isText);

    $("btnSave").disabled = !doc || locked;
    $("btnSaveAs").disabled = !doc || locked;

    const disablePdf = !isPdf || locked;
    [
      "btnForms", "btnWatermark", "btnCompress", "btnOcrText", "btnSecurity",
      "btnRotatePage", "btnDupPage", "btnBlankPage", "btnExtractPage", "btnDelPage",
      "btnReplacePage", "btnReplaceAll"
    ].forEach((id) => { $(id).disabled = disablePdf; });

    $("btnUndo").disabled = disablePdf || !doc.can_undo;
    $("btnRedo").disabled = disablePdf || !doc.can_redo;

    if (isPdf && !locked) {
      const fc = doc.forms_count || 0;
      const fb = $("formsBadge");
      fb.textContent = String(fc);
      fb.hidden = fc === 0;
    } else {
      $("formsBadge").hidden = true;
      $("secBadge").textContent = "-";
      $("secBadge").className = "status-pill";
    }
  }

  function upsertDocInfo(doc) {
    if (!doc.doc_category) doc.doc_category = doc.doc_id.startsWith("txt_") ? "text" : "pdf";
    const idx = state.docs.findIndex((x) => x.doc_id === doc.doc_id);
    if (idx >= 0) state.docs[idx] = doc;
    else state.docs.push(doc);
    if (state.activeDocId === doc.doc_id) state.activeDoc = doc;
    renderTabs();
    updateStudioState();
  }

  async function selectDoc(docId) {
    closeInlineEditor();
    const existing = state.docs.find((x) => x.doc_id === docId);
    const isText = existing ? existing.doc_category === "text" : docId.startsWith("txt_");
    try {
      if (isText) {
        const res = await apiFetch("/api/tdocs/" + encodeURIComponent(docId));
        state.activeDocId = docId;
        state.activeDoc = res.doc;
        upsertDocInfo(res.doc);
        renderTextEditor(res.doc);
        return;
      }

      const res = await apiFetch("/api/docs/" + encodeURIComponent(docId));
      state.activeDocId = docId;
      state.activeDoc = res.doc;
      state.searchMatches = [];
      state.page = 1;
      upsertDocInfo(res.doc);

      if (res.doc.locked) {
        $("lockedDocName").textContent = res.doc.name;
        $("unlockPassInput").value = "";
        return;
      }

      renderOutline();
      renderThumbnails();
      await loadPage(1);
      await refreshSecurityBadge();
    } catch (err) {
      toast(err.message, "error");
    }
  }

  async function closeDoc(docId) {
    closeInlineEditor();
    const d = state.docs.find((x) => x.doc_id === docId);
    const endpoint = d && d.doc_category === "text" ? "/api/tdocs/" : "/api/docs/";
    try {
      await apiFetch(endpoint + encodeURIComponent(docId), { method: "DELETE" });
      state.docs = state.docs.filter((x) => x.doc_id !== docId);
      if (state.activeDocId === docId) {
        state.activeDocId = null;
        state.activeDoc = null;
        if (state.docs.length) await selectDoc(state.docs[0].doc_id);
        else {
          $("thumbList").replaceChildren();
          $("outlineList").replaceChildren();
          updateStudioState();
        }
      }
      renderTabs();
    } catch (err) {
      toast(err.message, "error");
    }
  }

  // -------------------------------------------------------------------------
  // Multi-Format Text / DOCX / Markdown / CSV / JSON / XLSX Editor
  // -------------------------------------------------------------------------
  function renderTextEditor(doc) {
    $("tdocKindBadge").textContent = (doc.kind || "txt").toUpperCase();
    $("tdocStatsLabel").textContent = `${doc.line_count} satır · ${doc.word_count} kelime · ${doc.char_count} karakter`;
    $("tdocTextarea").value = doc.content || "";
    $("tdocPreviewFrame").srcdoc = doc.preview_html || "";
  }

  function scheduleTextSync() {
    if (!state.activeDoc || state.activeDoc.doc_category !== "text") return;
    clearTimeout(state.tdocSyncTimer);
    const docId = state.activeDocId;
    const content = $("tdocTextarea").value;
    state.tdocSyncTimer = setTimeout(async () => {
      try {
        const res = await apiJson("/api/tdocs/" + encodeURIComponent(docId), "PUT", { content });
        upsertDocInfo(res.doc);
        $("tdocStatsLabel").textContent = `${res.doc.line_count} satır · ${res.doc.word_count} kelime · ${res.doc.char_count} karakter`;
        $("tdocPreviewFrame").srcdoc = res.doc.preview_html || "";
      } catch (_) {}
    }, 280);
  }

  async function flushTextSyncNow() {
    if (!state.activeDoc || state.activeDoc.doc_category !== "text") return;
    clearTimeout(state.tdocSyncTimer);
    const res = await apiJson("/api/tdocs/" + encodeURIComponent(state.activeDocId), "PUT", {
      content: $("tdocTextarea").value,
    });
    upsertDocInfo(res.doc);
  }

  // -------------------------------------------------------------------------
  // PDF Page Rendering, Inline Text Editor, Thumbnails & Outline
  // -------------------------------------------------------------------------
  async function refreshAfterMutation(updatedDoc, reloadThumbs = false) {
    closeInlineEditor();
    upsertDocInfo(updatedDoc);
    if (state.page > updatedDoc.page_count) state.page = Math.max(1, updatedDoc.page_count);
    state.renderTick += 1;
    await loadPage(state.page);
    if (reloadThumbs) renderThumbnails();
    else updateSingleThumb(state.page);
  }

  async function loadPage(pno) {
    if (!state.activeDoc || state.activeDoc.doc_category === "text" || state.activeDoc.locked) return;
    closeInlineEditor();
    const total = state.activeDoc.page_count;
    const clamped = Math.max(1, Math.min(total, Number(pno) || 1));
    state.page = clamped;
    $("pageJumpInput").value = String(clamped);
    $("pageJumpInput").max = String(total);
    $("pageTotalLabel").textContent = "/ " + total;
    $("zoomLabel").textContent = Math.round(state.zoom * 100) + "%";

    const img = $("pageImage");
    const url = `/api/docs/${encodeURIComponent(state.activeDocId)}/pages/${clamped}/render?zoom=${state.zoom.toFixed(2)}&t=${Date.now()}_${state.renderTick}`;
    await new Promise((resolve) => {
      img.onload = () => { syncOverlaySize(); renderSearchHighlights(); resolve(); };
      img.onerror = () => resolve();
      img.src = url;
    });

    document.querySelectorAll(".thumb-item").forEach((el) => {
      el.classList.toggle("active", Number(el.dataset.page) === clamped);
    });
    await loadTextLines();
  }

  async function loadTextLines() {
    if (!state.activeDocId || !state.activeDoc || state.activeDoc.doc_category === "text" || state.activeDoc.locked) return;
    try {
      const res = await apiFetch(`/api/docs/${encodeURIComponent(state.activeDocId)}/pages/${state.page}/text-lines`);
      state.textLines = res.lines || [];
      renderTextLinesOverlay();
    } catch (_) {
      state.textLines = [];
      $("textLinesLayer").replaceChildren();
    }
  }

  function renderTextLinesOverlay() {
    const layer = $("textLinesLayer");
    layer.replaceChildren();
    layer.className = "text-lines-layer";
    if (state.tool === "edit-text") layer.classList.add("active-edit");
    else if (state.tool === "select") layer.classList.add("select-dblclick");

    state.textLines.forEach((ln) => {
      const box = document.createElement("div");
      box.className = "text-line-box";
      box.style.left = (ln.x0_pct * 100) + "%";
      box.style.top = (ln.y0_pct * 100) + "%";
      box.style.width = Math.max(1.2, (ln.x1_pct - ln.x0_pct) * 100) + "%";
      box.style.height = Math.max(1.2, (ln.y1_pct - ln.y0_pct) * 100) + "%";
      box.title = state.tool === "edit-text" ? "Düzenlemek için tıklayın" : "Düzenlemek için çift tıklayın";
      box.addEventListener("click", (ev) => {
        if (state.tool !== "edit-text") return;
        ev.stopPropagation();
        openInlineEditor(ln, box);
      });
      box.addEventListener("dblclick", (ev) => {
        if (state.tool !== "select" && state.tool !== "edit-text") return;
        ev.stopPropagation();
        if (state.tool === "select") setTool("edit-text");
        openInlineEditor(ln, box);
      });
      layer.appendChild(box);
    });
  }

  function populateFontSelect(selectEl, opts = {}) {
    if (!selectEl) return;
    selectEl.replaceChildren();
    if (opts.includeAuto) {
      const autoOpt = document.createElement("option");
      autoOpt.value = "auto";
      autoOpt.textContent = opts.autoLabel || "Otomatik (PDF Fontu)";
      selectEl.appendChild(autoOpt);
    } else if (opts.defaultLabel) {
      const defOpt = document.createElement("option");
      defOpt.value = "";
      defOpt.textContent = opts.defaultLabel;
      selectEl.appendChild(defOpt);
    }
    const fonts = state.systemFonts || [];
    const popular = fonts.filter((f) => f.popular);
    const others = fonts.filter((f) => !f.popular);
    const addGroup = (label, list) => {
      if (!list.length) return;
      const grp = document.createElement("optgroup");
      grp.label = label;
      list.forEach((f) => {
        const opt = document.createElement("option");
        opt.value = f.family;
        opt.textContent = f.turkish ? f.family : `${f.family} (Sınırlı TR)`;
        grp.appendChild(opt);
      });
      selectEl.appendChild(grp);
    };
    addGroup(`Yaygın Türkçe Fontlar (${popular.length})`, popular);
    addGroup(`Sistemdeki Diğer Fontlar (${others.length})`, others);
  }

  function updateInlinePreviewStyle() {
    const ta = $("ieTextarea");
    const ln = state.editingLine;
    if (!ta || !ln) return;
    const sel = $("ieFamily").value;
    const fam = sel === "auto" ? (ln.matched_family || ln.font_display || "Segoe UI") : sel;
    ta.style.fontFamily = `"${fam.replace(/"/g, "")}", "Segoe UI", sans-serif`;
    ta.style.fontWeight = $("ieBold").checked ? "700" : "400";
    ta.style.fontStyle = $("ieItalic").checked ? "italic" : "normal";
  }

  function openInlineEditor(ln, boxEl) {
    state.editingLine = ln;
    document.querySelectorAll(".text-line-box.editing-now").forEach((el) => el.classList.remove("editing-now"));
    if (boxEl) boxEl.classList.add("editing-now");
    const ed = $("inlineEditor");
    const stage = $("pageStage");
    const sw = stage.clientWidth || 700, sh = stage.clientHeight || 900;
    let leftPx = ln.x0_pct * sw;
    let topPx = ln.y1_pct * sh + 8;
    if (leftPx + 450 > sw) leftPx = Math.max(8, sw - 460);
    if (topPx + 155 > sh) topPx = Math.max(8, ln.y0_pct * sh - 145);
    ed.style.left = Math.round(leftPx) + "px";
    ed.style.top = Math.round(topPx) + "px";
    $("ieTextarea").value = ln.text;
    $("ieSize").value = String(ln.font_size || 12);
    $("ieColor").value = ln.color || "#111111";
    $("ieBold").checked = Boolean(ln.bold);
    $("ieItalic").checked = Boolean(ln.italic);
    const autoLabel = "Otomatik · " + (ln.match_label || ln.font_display || "PDF Fontu");
    populateFontSelect($("ieFamily"), { includeAuto: true, autoLabel });
    $("ieFamily").value = "auto";
    const rawInfo = ln.font_name ? `${ln.font_name} → ${ln.match_label || ln.matched_family}` : (ln.match_label || "Standart Font");
    $("ieDetectedFont").textContent = `Algılanan: ${rawInfo}`;
    updateInlinePreviewStyle();
    ed.classList.remove("hidden");
    setTimeout(() => { const ta = $("ieTextarea"); ta.focus(); ta.select(); }, 25);
  }

  function closeInlineEditor() {
    state.editingLine = null;
    $("inlineEditor").classList.add("hidden");
    document.querySelectorAll(".text-line-box.editing-now").forEach((el) => el.classList.remove("editing-now"));
  }

  async function commitInlineEdit(deleteOnly = false) {
    const ln = state.editingLine;
    if (!ln || !state.activeDocId) return;
    const fam = $("ieFamily").value;
    try {
      const res = await apiJson(
        `/api/docs/${encodeURIComponent(state.activeDocId)}/pages/${state.page}/edit-text`,
        "POST",
        {
          x0_pct: ln.x0_pct, y0_pct: ln.y0_pct, x1_pct: ln.x1_pct, y1_pct: ln.y1_pct,
          origin_x_pct: ln.origin_x_pct, origin_y_pct: ln.origin_y_pct,
          new_text: deleteOnly ? "" : $("ieTextarea").value,
          font_size: Number($("ieSize").value || ln.font_size || 12),
          color: $("ieColor").value || ln.color || "#111111",
          bold: $("ieBold").checked, italic: $("ieItalic").checked,
          serif: Boolean(ln.serif), mono: Boolean(ln.mono),
          font_family: fam === "auto" ? null : fam,
          pdf_font_name: ln.font_name || "",
          original_bold: Boolean(ln.bold),
          original_italic: Boolean(ln.italic),
        }
      );
      await refreshAfterMutation(res.doc, false);
      const used = res.doc && res.doc.font_used && res.doc.font_used.matched_name ? ` (${res.doc.font_used.matched_name})` : "";
      toast(deleteOnly ? "Metin silindi" : `Metin güncellendi${used}`, "success");
    } catch (err) { toast(err.message, "error"); }
  }

  function syncOverlaySize() {
    const img = $("pageImage");
    const canvas = $("editCanvas");
    canvas.width = img.naturalWidth || img.clientWidth || 1;
    canvas.height = img.naturalHeight || img.clientHeight || 1;
    canvas.getContext("2d").clearRect(0, 0, canvas.width, canvas.height);
  }

  function renderThumbnails() {
    const host = $("thumbList");
    host.replaceChildren();
    if (!state.activeDoc || state.activeDoc.doc_category === "text" || state.activeDoc.locked) return;
    let dragSrcPage = null;
    for (let p = 1; p <= state.activeDoc.page_count; p++) {
      const card = document.createElement("div");
      card.className = "thumb-item" + (p === state.page ? " active" : "");
      card.dataset.page = String(p);
      card.draggable = true;
      const img = document.createElement("img");
      img.loading = "lazy";
      img.alt = "Sayfa " + p;
      img.src = `/api/docs/${encodeURIComponent(state.activeDocId)}/pages/${p}/render?thumb=true&t=${state.renderTick}`;
      const lbl = document.createElement("span");
      lbl.className = "thumb-label";
      lbl.textContent = "Sayfa " + p;
      card.appendChild(img);
      card.appendChild(lbl);
      card.addEventListener("click", () => loadPage(p));
      card.addEventListener("dragstart", () => { dragSrcPage = p; });
      card.addEventListener("dragover", (ev) => { ev.preventDefault(); card.classList.add("drag-over"); });
      card.addEventListener("dragleave", () => card.classList.remove("drag-over"));
      card.addEventListener("drop", async (ev) => {
        ev.preventDefault();
        card.classList.remove("drag-over");
        if (!dragSrcPage || dragSrcPage === p) return;
        const order = Array.from({ length: state.activeDoc.page_count }, (_, i) => i + 1);
        order.splice(order.indexOf(dragSrcPage), 1);
        order.splice(order.indexOf(p), 0, dragSrcPage);
        try {
          const res = await apiJson(`/api/docs/${encodeURIComponent(state.activeDocId)}/pages/reorder`, "POST", { order });
          state.page = order.indexOf(dragSrcPage) + 1;
          await refreshAfterMutation(res.doc, true);
          toast("Sayfa sırası güncellendi", "success");
        } catch (err) { toast(err.message, "error"); }
      });
      host.appendChild(card);
    }
  }

  function updateSingleThumb(pno) {
    const el = document.querySelector(`.thumb-item[data-page="${pno}"] img`);
    if (el && state.activeDocId) {
      el.src = `/api/docs/${encodeURIComponent(state.activeDocId)}/pages/${pno}/render?thumb=true&t=${Date.now()}_${state.renderTick}`;
    }
  }

  function renderOutline() {
    const host = $("outlineList");
    host.replaceChildren();
    const toc = (state.activeDoc && state.activeDoc.toc) || [];
    if (!toc.length) {
      const p = document.createElement("div");
      p.className = "hint-line";
      p.textContent = "Bu belgede içindekiler bulunmuyor.";
      host.appendChild(p);
      return;
    }
    toc.forEach((item) => {
      const btn = document.createElement("button");
      btn.className = "outline-btn";
      btn.textContent = (item.level > 1 ? "— " : "") + item.title + "  (s." + item.page + ")";
      btn.addEventListener("click", () => loadPage(item.page));
      host.appendChild(btn);
    });
  }

  function renderSearchHighlights() {
    const overlay = $("searchOverlay");
    overlay.replaceChildren();
    state.searchMatches.filter((m) => m.page === state.page).forEach((m) => {
      const box = document.createElement("div");
      box.className = "search-box";
      box.style.left = (m.x0_pct * 100) + "%";
      box.style.top = (m.y0_pct * 100) + "%";
      box.style.width = ((m.x1_pct - m.x0_pct) * 100) + "%";
      box.style.height = ((m.y1_pct - m.y0_pct) * 100) + "%";
      overlay.appendChild(box);
    });
  }

  // -------------------------------------------------------------------------
  // PDF Canvas Tools
  // -------------------------------------------------------------------------
  function setTool(toolName) {
    closeInlineEditor();
    state.tool = toolName;
    document.querySelectorAll(".tool-btn").forEach((b) => b.classList.toggle("active", b.dataset.tool === toolName));
    const hint = TOOL_HINTS[toolName] || "";
    $("activeToolHint").textContent = hint;
    $("toolBanner").classList.toggle("hidden", !hint);

    const showProps = ["text", "highlight", "ink", "shape"].includes(toolName);
    $("propPill").classList.toggle("hidden", !showProps);
    $("propFontWrap").classList.toggle("hidden", toolName !== "text");
    $("propShapeWrap").classList.toggle("hidden", toolName !== "shape");
    $("propStrokeWrap").classList.toggle("hidden", toolName !== "ink" && toolName !== "shape");

    const canvas = $("editCanvas");
    canvas.className = "";
    if (["text", "highlight", "ink", "shape", "note", "redact", "signature"].includes(toolName)) {
      canvas.classList.add("canvas-interactive");
      canvas.classList.add(toolName === "text" || toolName === "note" ? "cursor-text" : "cursor-cross");
    }
    renderTextLinesOverlay();
    if (toolName === "signature" && !state.selectedSigDataUrl) openModal("sigModal");
  }

  function getCanvasNormPt(ev) {
    const rect = $("editCanvas").getBoundingClientRect();
    return {
      x: Math.max(0, Math.min(1, (ev.clientX - rect.left) / Math.max(1, rect.width))),
      y: Math.max(0, Math.min(1, (ev.clientY - rect.top) / Math.max(1, rect.height))),
    };
  }

  function redrawPreview() {
    const canvas = $("editCanvas");
    const ctx = canvas.getContext("2d");
    const w = canvas.width, h = canvas.height;
    ctx.clearRect(0, 0, w, h);

    if (state.tool === "ink" && state.inkStrokes.length) {
      ctx.strokeStyle = $("optColor").value;
      ctx.lineWidth = Number($("optStroke").value) * state.zoom;
      ctx.lineCap = "round"; ctx.lineJoin = "round";
      state.inkStrokes.forEach((stroke) => {
        if (stroke.length < 2) return;
        ctx.beginPath();
        ctx.moveTo(stroke[0][0] * w, stroke[0][1] * h);
        for (let i = 1; i < stroke.length; i++) ctx.lineTo(stroke[i][0] * w, stroke[i][1] * h);
        ctx.stroke();
      });
      return;
    }
    if (!state.startPt || !state.currPt) return;
    const x0 = state.startPt.x * w, y0 = state.startPt.y * h;
    const x1 = state.currPt.x * w, y1 = state.currPt.y * h;
    const rx = Math.min(x0, x1), ry = Math.min(y0, y1), rw = Math.abs(x1 - x0), rh = Math.abs(y1 - y0);

    if (state.tool === "highlight") {
      ctx.fillStyle = "rgba(234, 179, 8, 0.36)"; ctx.fillRect(rx, ry, rw, rh);
    } else if (state.tool === "redact") {
      ctx.fillStyle = "rgba(0,0,0,0.74)"; ctx.strokeStyle = "#c95252"; ctx.lineWidth = 1.5;
      ctx.fillRect(rx, ry, rw, rh); ctx.strokeRect(rx, ry, rw, rh);
    } else if (state.tool === "signature") {
      ctx.fillStyle = "rgba(201, 151, 44, 0.12)"; ctx.strokeStyle = "#c9972c"; ctx.setLineDash([5, 4]); ctx.lineWidth = 1.5;
      ctx.fillRect(rx, ry, rw, rh); ctx.strokeRect(rx, ry, rw, rh); ctx.setLineDash([]);
    } else if (state.tool === "shape") {
      const sh = $("optShape").value;
      ctx.strokeStyle = $("optColor").value; ctx.lineWidth = Number($("optStroke").value) * state.zoom;
      ctx.beginPath();
      if (sh === "rect") ctx.strokeRect(rx, ry, rw, rh);
      else if (sh === "ellipse") { ctx.ellipse(rx + rw / 2, ry + rh / 2, rw / 2, rh / 2, 0, 0, Math.PI * 2); ctx.stroke(); }
      else { ctx.moveTo(x0, y0); ctx.lineTo(x1, y1); ctx.stroke(); }
    }
  }

  function setupEditCanvas() {
    const canvas = $("editCanvas");
    canvas.addEventListener("pointerdown", (ev) => {
      if (!state.activeDoc || state.activeDoc.doc_category === "text" || state.activeDoc.locked) return;
      canvas.setPointerCapture(ev.pointerId);
      const pt = getCanvasNormPt(ev);
      state.drawing = true; state.startPt = pt; state.currPt = pt;
      if (state.tool === "ink") state.inkStrokes = [[[pt.x, pt.y]]];
      redrawPreview();
    });
    canvas.addEventListener("pointermove", (ev) => {
      if (!state.drawing) return;
      const pt = getCanvasNormPt(ev);
      state.currPt = pt;
      if (state.tool === "ink" && state.inkStrokes.length) state.inkStrokes[state.inkStrokes.length - 1].push([pt.x, pt.y]);
      redrawPreview();
    });
    canvas.addEventListener("pointerup", async (ev) => {
      if (!state.drawing) return;
      state.drawing = false;
      const endPt = getCanvasNormPt(ev), startPt = state.startPt;
      const base = `/api/docs/${encodeURIComponent(state.activeDocId)}/pages/${state.page}`;
      try {
        if (state.tool === "text") {
          askTextModal("Sayfaya Yeni Metin Ekle", "Türkçe karakterler ve seçili sistem yazı tipiyle eklenir.", "", async (txt) => {
            if (!txt.trim()) return;
            const res = await apiJson(`${base}/text`, "POST", {
              x_pct: startPt.x, y_pct: startPt.y, text: txt,
              font_size: Number($("optFontSize").value),
              color: $("optColor").value,
              bold: $("optBold").checked,
              italic: $("optItalic").checked,
              font_family: $("optFontFamily").value || null,
            });
            await refreshAfterMutation(res.doc);
            toast("Metin eklendi", "success");
          });
        } else if (state.tool === "note") {
          askTextModal("Yapışkan Yorum Notu", "Standart PDF yorumu olarak kaydedilir.", "", async (txt) => {
            if (!txt.trim()) return;
            const res = await apiJson(`${base}/note`, "POST", { x_pct: startPt.x, y_pct: startPt.y, note_text: txt, title: "sscDocTool Notu" });
            await refreshAfterMutation(res.doc);
          });
        } else if (state.tool === "highlight" && Math.abs(endPt.x - startPt.x) >= 0.01) {
          const res = await apiJson(`${base}/highlight`, "POST", {
            x0_pct: startPt.x, y0_pct: startPt.y, x1_pct: endPt.x, y1_pct: endPt.y,
            color: $("optColor").value === "#141413" ? "#eab308" : $("optColor").value, opacity: 0.36,
          });
          await refreshAfterMutation(res.doc);
        } else if (state.tool === "shape" && Math.hypot(endPt.x - startPt.x, endPt.y - startPt.y) >= 0.01) {
          const res = await apiJson(`${base}/shape`, "POST", {
            shape: $("optShape").value, x0_pct: startPt.x, y0_pct: startPt.y, x1_pct: endPt.x, y1_pct: endPt.y,
            color: $("optColor").value, stroke_width: Number($("optStroke").value),
          });
          await refreshAfterMutation(res.doc);
        } else if (state.tool === "ink") {
          if (state.inkStrokes.length && state.inkStrokes[0].length > 1) {
            const res = await apiJson(`${base}/ink`, "POST", {
              strokes: state.inkStrokes, color: $("optColor").value, stroke_width: Number($("optStroke").value),
            });
            await refreshAfterMutation(res.doc);
          }
          state.inkStrokes = [];
        } else if (state.tool === "redact" && Math.abs(endPt.x - startPt.x) >= 0.008 && Math.abs(endPt.y - startPt.y) >= 0.006) {
          askTextModal("Kalıcı Sansürleme (Redaksiyon)", "Seçilen alandaki metin ve pikseller PDF'ten KALICI olarak yok edilir.", "", async (rep) => {
            const res = await apiJson(`${base}/redact`, "POST", {
              x0_pct: startPt.x, y0_pct: startPt.y, x1_pct: endPt.x, y1_pct: endPt.y,
              fill_color: "#000000", replacement_text: rep || "",
            });
            await refreshAfterMutation(res.doc);
            toast("Alan kalıcı olarak sansürlendi", "success");
          });
        } else if (state.tool === "signature") {
          if (!state.selectedSigDataUrl) { openModal("sigModal"); return; }
          const res = await apiJson(`${base}/signature`, "POST", {
            data_url: state.selectedSigDataUrl, x0_pct: startPt.x, y0_pct: startPt.y, x1_pct: endPt.x, y1_pct: endPt.y,
          });
          await refreshAfterMutation(res.doc);
          toast("İmza yerleştirildi", "success");
        }
      } catch (err) { toast(err.message, "error"); }
      finally { state.startPt = null; state.currPt = null; syncOverlaySize(); }
    });
  }

  // -------------------------------------------------------------------------
  // Security Audit & Signature Pad
  // -------------------------------------------------------------------------
  async function refreshSecurityBadge() {
    if (!state.activeDocId || !state.activeDoc || state.activeDoc.doc_category === "text" || state.activeDoc.locked) return;
    try {
      const audit = await apiFetch(`/api/docs/${encodeURIComponent(state.activeDocId)}/security/audit`);
      state.audit = audit;
      const badge = $("secBadge");
      const labels = { clean: "Temiz", low: "Düşük", medium: "Orta", high: "Risk", locked: "Kilitli" };
      badge.textContent = labels[audit.risk_level] || audit.risk_level;
      badge.className = "status-inline " + audit.risk_level;
    } catch (_) {}
  }

  function renderSecurityModal() {
    const body = $("secAuditBody");
    body.replaceChildren();
    const a = state.audit;
    if (!a) return;
    const note = document.createElement("p"); note.className = "muted"; note.textContent = a.safe_viewer_note || "";
    body.appendChild(note);
    if (!a.findings || !a.findings.length) {
      const ok = document.createElement("div"); ok.className = "finding-row sev-info";
      ok.textContent = "Temiz: Aktif JavaScript, gizli ek veya metadata sızıntısı tespit edilmedi.";
      body.appendChild(ok);
    } else {
      a.findings.forEach((f) => {
        const row = document.createElement("div"); row.className = "finding-row sev-" + f.severity;
        const st = document.createElement("strong"); st.textContent = `[${f.severity.toUpperCase()}] ${f.category}: `;
        const sp = document.createElement("span"); sp.textContent = f.detail;
        row.appendChild(st); row.appendChild(sp); body.appendChild(row);
      });
    }
    const meta = (state.activeDoc && state.activeDoc.metadata) || {};
    $("metaTitle").value = meta.title || ""; $("metaAuthor").value = meta.author || "";
    $("metaSubject").value = meta.subject || ""; $("metaKeywords").value = meta.keywords || "";
  }

  function setupSignaturePad() {
    const pad = $("sigPadCanvas"), ctx = pad.getContext("2d");
    let down = false;
    ctx.strokeStyle = "#0f172a"; ctx.lineWidth = 2.6; ctx.lineCap = "round"; ctx.lineJoin = "round";
    const getPos = (ev) => { const r = pad.getBoundingClientRect(); return { x: (ev.clientX - r.left) * (pad.width / r.width), y: (ev.clientY - r.top) * (pad.height / r.height) }; };
    pad.addEventListener("pointerdown", (ev) => { down = true; pad.setPointerCapture(ev.pointerId); const p = getPos(ev); ctx.beginPath(); ctx.moveTo(p.x, p.y); });
    pad.addEventListener("pointermove", (ev) => { if (!down) return; const p = getPos(ev); ctx.lineTo(p.x, p.y); ctx.stroke(); });
    pad.addEventListener("pointerup", () => { down = false; });
    $("btnClearSig").addEventListener("click", () => ctx.clearRect(0, 0, pad.width, pad.height));
    $("btnSaveSig").addEventListener("click", async () => {
      try {
        const name = $("sigNameInput").value.trim() || ("Imza_" + (state.signatures.length + 1));
        const res = await apiJson("/api/signatures", "POST", { name, data_url: pad.toDataURL("image/png") });
        state.signatures.push(res.signature); state.selectedSigDataUrl = res.signature.data_url;
        renderSavedSignatures(); setTool("signature"); closeModal("sigModal");
        toast("İmza kaydedildi!", "success");
      } catch (err) { toast(err.message, "error"); }
    });
    $("sigUploadInput").addEventListener("change", (ev) => {
      const f = ev.target.files[0]; if (!f) return;
      const r = new FileReader();
      r.onload = async () => {
        try {
          const res = await apiJson("/api/signatures", "POST", { name: f.name.replace(/\.[^.]+$/, ""), data_url: String(r.result) });
          state.signatures.push(res.signature); state.selectedSigDataUrl = res.signature.data_url;
          renderSavedSignatures(); setTool("signature"); closeModal("sigModal");
        } catch (err) { toast(err.message, "error"); }
      };
      r.readAsDataURL(f); ev.target.value = "";
    });
  }

  function renderSavedSignatures() {
    const host = $("savedSigsList");
    host.replaceChildren();
    if (!state.signatures.length) {
      const p = document.createElement("div"); p.className = "hint-line"; p.textContent = "Henüz kayıtlı imza yok.";
      host.appendChild(p); return;
    }
    state.signatures.forEach((sig) => {
      const card = document.createElement("div");
      card.className = "sig-card" + (sig.data_url === state.selectedSigDataUrl ? " selected" : "");
      const img = document.createElement("img"); img.src = sig.data_url; img.alt = sig.name;
      const meta = document.createElement("div"); meta.className = "sig-meta";
      const sp = document.createElement("span"); sp.textContent = sig.name;
      const del = document.createElement("button"); del.className = "btn btn-xs btn-danger-ghost"; del.textContent = "Sil";
      del.addEventListener("click", async (ev) => {
        ev.stopPropagation();
        await apiFetch("/api/signatures/" + encodeURIComponent(sig.id), { method: "DELETE" });
        state.signatures = state.signatures.filter((s) => s.id !== sig.id);
        if (state.selectedSigDataUrl === sig.data_url) state.selectedSigDataUrl = null;
        renderSavedSignatures();
      });
      meta.appendChild(sp); meta.appendChild(del); card.appendChild(img); card.appendChild(meta);
      card.addEventListener("click", () => { state.selectedSigDataUrl = sig.data_url; renderSavedSignatures(); setTool("signature"); closeModal("sigModal"); });
      host.appendChild(card);
    });
  }

  // -------------------------------------------------------------------------
  // Events
  // -------------------------------------------------------------------------
  function bindEvents() {
    document.querySelectorAll(".app-mode-btn").forEach((b) => b.addEventListener("click", () => setAppView(b.dataset.view)));
    $("btnWelcomeWorkbench").addEventListener("click", () => setAppView("workbench"));

    $("btnMoreMenu").addEventListener("click", (ev) => { ev.stopPropagation(); $("moreMenu").classList.toggle("hidden"); });
    document.addEventListener("click", () => $("moreMenu").classList.add("hidden"));

    // Inline PDF text editor
    $("btnIeApply").addEventListener("click", () => commitInlineEdit(false));
    $("btnIeDelete").addEventListener("click", () => commitInlineEdit(true));
    $("btnIeCancel").addEventListener("click", closeInlineEditor);
    $("ieFamily").addEventListener("change", updateInlinePreviewStyle);
    $("ieBold").addEventListener("change", updateInlinePreviewStyle);
    $("ieItalic").addEventListener("change", updateInlinePreviewStyle);
    $("ieTextarea").addEventListener("keydown", (ev) => {
      if (ev.key === "Escape") { ev.preventDefault(); closeInlineEditor(); }
      else if (ev.key === "Enter" && !ev.shiftKey) { ev.preventDefault(); commitInlineEdit(false); }
    });

    // Multi-format Text / DOCX editor controls
    $("tdocTextarea").addEventListener("input", scheduleTextSync);
    $("btnTdocTogglePreview").addEventListener("click", () => $("textSplitGrid").classList.toggle("no-preview"));
    $("btnTdocFormat").addEventListener("click", async () => {
      await flushTextSyncNow();
      try {
        const res = await apiFetch(`/api/tdocs/${encodeURIComponent(state.activeDocId)}/format`, { method: "POST" });
        upsertDocInfo(res.doc); renderTextEditor(res.doc); toast("Belge biçimlendirildi!", "success");
      } catch (err) { toast(err.message, "error"); }
    });
    $("btnTdocReplaceAll").addEventListener("click", () => {
      const f = $("tdocFindInput").value, r = $("tdocRepInput").value;
      if (!f) return;
      const ta = $("tdocTextarea");
      const parts = ta.value.split(f);
      if (parts.length <= 1) return toast("Eşleşme bulunamadı", "warning");
      ta.value = parts.join(r);
      scheduleTextSync();
      toast(`${parts.length - 1} eşleşme değiştirildi`, "success");
    });
    $("btnTdocOpenAsPdf").addEventListener("click", async () => {
      await flushTextSyncNow();
      try {
        const res = await apiFetch(`/api/tdocs/${encodeURIComponent(state.activeDocId)}/to-pdf`, { method: "POST" });
        upsertDocInfo(res.doc);
        await selectDoc(res.doc.doc_id);
        toast("PDF'e çevrildi ve PDF Editörde açıldı!", "success");
      } catch (err) { toast(err.message, "error"); }
    });
    $("btnTdocExport").addEventListener("click", async () => {
      await flushTextSyncNow();
      const fmt = $("tdocExportFmt").value;
      try {
        const res = await apiFetch(`/api/tdocs/${encodeURIComponent(state.activeDocId)}/export/${encodeURIComponent(fmt)}`, { method: "POST" });
        const blob = await res.blob();
        const a = document.createElement("a");
        a.href = URL.createObjectURL(blob);
        a.download = (state.activeDoc.name.replace(/\.[^.]+$/, "") || "belge") + "." + fmt;
        a.click(); URL.revokeObjectURL(a.href);
        toast("Dışa aktarıldı: ." + fmt, "success");
      } catch (err) { toast(err.message, "error"); }
    });

    document.querySelectorAll("[data-close]").forEach((btn) => btn.addEventListener("click", () => closeModal(btn.dataset.close)));
    $("btnInputModalOk").addEventListener("click", async () => {
      const val = $("inputModalValue").value, cb = state.promptCallback;
      state.promptCallback = null; closeModal("inputModal");
      if (cb) { try { await cb(val); } catch (err) { toast(err.message, "error"); } }
    });

    document.querySelectorAll(".rail-tab").forEach((btn) => {
      btn.addEventListener("click", () => {
        document.querySelectorAll(".rail-tab").forEach((b) => b.classList.remove("active"));
        document.querySelectorAll(".rail-pane").forEach((p) => p.classList.remove("active"));
        btn.classList.add("active"); $("rail-" + btn.dataset.rail).classList.add("active");
      });
    });
    $("btnToggleRail").addEventListener("click", () => $("workspaceRoot").classList.toggle("rail-collapsed"));

    document.querySelectorAll(".tool-btn").forEach((btn) => {
      btn.addEventListener("click", () => { setTool(btn.dataset.tool); if (btn.dataset.tool === "signature") openModal("sigModal"); });
    });

    $("btnTheme").addEventListener("click", () => document.body.classList.toggle("light"));
    $("readModeSwitch").querySelectorAll(".mode-opt").forEach((btn) => {
      btn.addEventListener("click", () => {
        $("readModeSwitch").querySelectorAll(".mode-opt").forEach((b) => b.classList.remove("active"));
        btn.classList.add("active");
        const st = $("pageStage"); st.classList.remove("mode-night", "mode-sepia");
        if (btn.dataset.mode === "night") st.classList.add("mode-night");
        else if (btn.dataset.mode === "sepia") st.classList.add("mode-sepia");
      });
    });

    const doOpenNative = async () => {
      try {
        const res = await apiFetch("/api/docs/open-dialog", { method: "POST" });
        if (res.opened && res.opened.length) {
          res.opened.forEach(upsertDocInfo);
          setAppView("studio");
          await selectDoc(res.opened[res.opened.length - 1].doc_id);
        }
      } catch (err) { toast(err.message, "error"); }
    };
    $("btnOpenDialog").addEventListener("click", doOpenNative);
    $("btnWelcomeOpen").addEventListener("click", doOpenNative);

    $("btnNewBlank").addEventListener("click", async () => {
      const res = await apiJson("/api/docs/blank", "POST", { title: "Yeni_Belge.pdf", pages: 1 });
      upsertDocInfo(res.doc); setAppView("studio"); await selectDoc(res.doc.doc_id);
    });
    $("btnNewDocx").addEventListener("click", async () => {
      const res = await apiJson("/api/tdocs/new", "POST", { title: "Yeni_Belge.md", kind: "md", content: "# Yeni Belge\n\nMetninizi buraya yazabilir, doğrudan Word (.docx) veya PDF olarak kaydedebilirsiniz.\n" });
      upsertDocInfo(res.doc); setAppView("studio"); await selectDoc(res.doc.doc_id);
    });

    const uploadAny = async (file) => {
      const fd = new FormData(); fd.append("file", file);
      const res = await apiFetch("/api/docs/upload", { method: "POST", body: fd });
      upsertDocInfo(res.doc); setAppView("studio"); await selectDoc(res.doc.doc_id);
      toast("Açıldı: " + res.doc.name, "success");
    };
    $("fileUploadInput").addEventListener("change", async (ev) => {
      const f = ev.target.files[0]; if (f) { try { await uploadAny(f); } catch (err) { toast(err.message, "error"); } }
      ev.target.value = "";
    });
    $("imgToPdfInput").addEventListener("change", async (ev) => {
      const trNat = new Intl.Collator("tr", { numeric: true, sensitivity: "base" });
      const files = Array.from(ev.target.files || []).sort((a, b) => trNat.compare(a.name, b.name));
      if (!files.length) return;
      const fd = new FormData(); files.forEach((f) => fd.append("files", f)); fd.append("title", "Gorseller.pdf");
      try {
        const res = await apiFetch("/api/docs/from-images", { method: "POST", body: fd });
        upsertDocInfo(res.doc); setAppView("studio"); await selectDoc(res.doc.doc_id);
      } catch (err) { toast(err.message, "error"); }
      ev.target.value = "";
    });

    const stage = $("dropStage");
    stage.addEventListener("dragover", (ev) => { if (ev.dataTransfer && ev.dataTransfer.types.includes("Files")) { ev.preventDefault(); stage.classList.add("drag-active"); } });
    stage.addEventListener("dragleave", () => stage.classList.remove("drag-active"));
    stage.addEventListener("drop", async (ev) => {
      stage.classList.remove("drag-active");
      if (!ev.dataTransfer || !ev.dataTransfer.files.length) return;
      ev.preventDefault();
      for (const f of Array.from(ev.dataTransfer.files)) {
        try { await uploadAny(f); } catch (err) { toast(err.message, "error"); }
      }
    });

    $("btnUnlock").addEventListener("click", async () => {
      try {
        const res = await apiJson(`/api/docs/${encodeURIComponent(state.activeDocId)}/unlock`, "POST", { password: $("unlockPassInput").value });
        upsertDocInfo(res.doc); await selectDoc(state.activeDocId); toast("PDF kilidi açıldı!", "success");
      } catch (err) { toast(err.message, "error"); }
    });

    const doSave = async (saveAs) => {
      if (!state.activeDocId || !state.activeDoc) return;
      try {
        if (state.activeDoc.doc_category === "text") {
          await flushTextSyncNow();
          const res = await apiJson(`/api/tdocs/${encodeURIComponent(state.activeDocId)}/save`, "POST", { save_as: saveAs });
          if (res.cancelled) return;
          upsertDocInfo(res.tdoc); toast("Kaydedildi: " + res.path, "success");
        } else {
          const res = await apiJson(`/api/docs/${encodeURIComponent(state.activeDocId)}/save`, "POST", { save_as: saveAs });
          if (res.cancelled) return;
          upsertDocInfo(res.doc); toast("Kaydedildi: " + res.path, "success");
        }
      } catch (err) { toast(err.message, "error"); }
    };
    $("btnSave").addEventListener("click", () => doSave(false));
    $("btnSaveAs").addEventListener("click", () => doSave(true));

    $("btnUndo").addEventListener("click", async () => { const r = await apiFetch(`/api/docs/${encodeURIComponent(state.activeDocId)}/undo`, { method: "POST" }); if (r.ok) await refreshAfterMutation(r.doc, true); });
    $("btnRedo").addEventListener("click", async () => { const r = await apiFetch(`/api/docs/${encodeURIComponent(state.activeDocId)}/redo`, { method: "POST" }); if (r.ok) await refreshAfterMutation(r.doc, true); });

    $("btnPrevPage").addEventListener("click", () => loadPage(state.page - 1));
    $("btnNextPage").addEventListener("click", () => loadPage(state.page + 1));
    $("pageJumpInput").addEventListener("change", (ev) => loadPage(Number(ev.target.value)));
    $("btnZoomIn").addEventListener("click", () => { state.zoom = Math.min(3.0, +(state.zoom + 0.2).toFixed(2)); loadPage(state.page); });
    $("btnZoomOut").addEventListener("click", () => { state.zoom = Math.max(0.5, +(state.zoom - 0.2).toFixed(2)); loadPage(state.page); });
    $("btnFitWidth").addEventListener("click", () => {
      if (!state.activeDoc || !state.activeDoc.pages) return;
      const pInfo = state.activeDoc.pages[state.page - 1];
      state.zoom = Math.max(0.5, Math.min(2.8, +(($("canvasScroll").clientWidth - 72) / Math.max(200, pInfo.width)).toFixed(2)));
      loadPage(state.page);
    });

    $("btnRotatePage").addEventListener("click", async () => { const r = await apiJson(`/api/docs/${encodeURIComponent(state.activeDocId)}/pages/${state.page}/rotate`, "POST", { delta: 90 }); await refreshAfterMutation(r.doc, false); });
    $("btnDupPage").addEventListener("click", async () => { const r = await apiFetch(`/api/docs/${encodeURIComponent(state.activeDocId)}/pages/${state.page}/duplicate`, { method: "POST" }); await refreshAfterMutation(r.doc, true); });
    $("btnBlankPage").addEventListener("click", async () => { const r = await apiFetch(`/api/docs/${encodeURIComponent(state.activeDocId)}/pages/${state.page}/insert-blank`, { method: "POST" }); state.page += 1; await refreshAfterMutation(r.doc, true); });
    $("btnDelPage").addEventListener("click", async () => { try { const r = await apiFetch(`/api/docs/${encodeURIComponent(state.activeDocId)}/pages/${state.page}`, { method: "DELETE" }); await refreshAfterMutation(r.doc, true); } catch (e) { toast(e.message, "error"); } });
    $("mergePdfInput").addEventListener("change", async (ev) => {
      const f = ev.target.files[0]; if (!f || !state.activeDocId) return;
      const fd = new FormData(); fd.append("file", f); fd.append("insert_at", String(state.page));
      try { const r = await apiFetch(`/api/docs/${encodeURIComponent(state.activeDocId)}/merge-upload`, { method: "POST", body: fd }); await refreshAfterMutation(r.doc, true); toast("PDF eklendi!", "success"); } catch (e) { toast(e.message, "error"); }
      ev.target.value = "";
    });
    $("btnExtractPage").addEventListener("click", async () => {
      const r = await apiFetch(`/api/docs/${encodeURIComponent(state.activeDocId)}/extract`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ pages: [state.page] }) });
      const blob = await r.blob(); const a = document.createElement("a"); a.href = URL.createObjectURL(blob); a.download = `sayfa_${state.page}.pdf`; a.click(); URL.revokeObjectURL(a.href);
    });

    const doSearch = async () => {
      if (!state.activeDocId) return;
      const q = $("searchInput").value.trim();
      const res = await apiFetch(`/api/docs/${encodeURIComponent(state.activeDocId)}/search?q=${encodeURIComponent(q)}`);
      state.searchMatches = res.matches || [];
      $("searchStatus").textContent = q ? `${res.total_matches} eşleşme bulundu` : "";
      const host = $("searchResults"); host.replaceChildren();
      const byPage = new Map();
      state.searchMatches.forEach((m) => byPage.set(m.page, (byPage.get(m.page) || 0) + 1));
      byPage.forEach((cnt, pno) => { const b = document.createElement("button"); b.className = "search-hit"; b.textContent = `Sayfa ${pno} — ${cnt} eşleşme`; b.addEventListener("click", () => loadPage(pno)); host.appendChild(b); });
      renderSearchHighlights();
      if (state.searchMatches.length && state.searchMatches[0].page !== state.page) await loadPage(state.searchMatches[0].page);
    };
    const doFindReplace = async (singlePage) => {
      const f = $("searchInput").value, rep = $("replaceInput").value;
      if (!f) return toast("Önce aranacak metni girin.", "warning");
      try {
        const res = await apiJson(`/api/docs/${encodeURIComponent(state.activeDocId)}/find-replace`, "POST", {
          find_text: f, replace_text: rep, page_num: singlePage ? state.page : null, case_sensitive: $("chkCaseSensitive").checked,
        });
        state.searchMatches = [];
        if (res.replaced_count > 0) { await refreshAfterMutation(res.doc, !singlePage); toast(`${res.replaced_count} metin değiştirildi`, "success"); }
        else toast("Eşleşen metin bulunamadı.", "warning");
      } catch (err) { toast(err.message, "error"); }
    };
    $("btnSearch").addEventListener("click", doSearch);
    $("searchInput").addEventListener("keydown", (ev) => { if (ev.key === "Enter") doSearch(); });
    $("btnReplacePage").addEventListener("click", () => doFindReplace(true));
    $("btnReplaceAll").addEventListener("click", () => doFindReplace(false));

    $("btnSecurity").addEventListener("click", async () => { await refreshSecurityBadge(); renderSecurityModal(); openModal("securityModal"); });
    $("btnRunSanitize").addEventListener("click", async () => {
      const r = await apiJson(`/api/docs/${encodeURIComponent(state.activeDocId)}/security/sanitize`, "POST", { strip_links: $("chkStripLinks").checked });
      state.audit = r.post_audit; await refreshAfterMutation(r.doc); await refreshSecurityBadge(); renderSecurityModal(); toast("Belge temizlendi!", "success");
    });
    $("btnProtectSave").addEventListener("click", async () => {
      const pw = $("protectPassInput").value; if (!pw) return toast("Parola girin.", "warning");
      const r = await apiJson(`/api/docs/${encodeURIComponent(state.activeDocId)}/save`, "POST", { save_as: true, password: pw });
      if (!r.cancelled) { $("protectPassInput").value = ""; toast("AES-256 şifreli PDF kaydedildi!", "success"); }
    });
    $("btnSaveMeta").addEventListener("click", async () => {
      const r = await apiJson(`/api/docs/${encodeURIComponent(state.activeDocId)}/metadata`, "POST", {
        title: $("metaTitle").value, author: $("metaAuthor").value, subject: $("metaSubject").value, keywords: $("metaKeywords").value,
      });
      upsertDocInfo(r.doc); await refreshSecurityBadge(); toast("Metadata güncellendi", "success");
    });

    $("btnForms").addEventListener("click", async () => {
      const res = await apiFetch(`/api/docs/${encodeURIComponent(state.activeDocId)}/forms`);
      const box = $("formsFieldsContainer"); box.replaceChildren();
      if (!res.fields.length) { const p = document.createElement("p"); p.className = "muted"; p.textContent = "Doldurulabilir form alanı bulunmuyor."; box.appendChild(p); }
      else res.fields.forEach((f) => {
        const row = document.createElement("div"); row.className = "form-row";
        const lbl = document.createElement("label"); lbl.className = "lbl"; lbl.textContent = `${f.label} (s.${f.page})`;
        const inp = document.createElement("input");
        if (f.type === "CheckBox") { inp.type = "checkbox"; inp.checked = Boolean(f.value); }
        else { inp.type = "text"; inp.value = f.value ? String(f.value) : ""; }
        inp.dataset.fieldName = f.name; row.appendChild(lbl); row.appendChild(inp); box.appendChild(row);
      });
      openModal("formsModal");
    });
    $("btnApplyForms").addEventListener("click", async () => {
      const values = {};
      $("formsFieldsContainer").querySelectorAll("[data-field-name]").forEach((el) => { values[el.dataset.fieldName] = el.type === "checkbox" ? el.checked : el.value; });
      const res = await apiJson(`/api/docs/${encodeURIComponent(state.activeDocId)}/forms`, "POST", { values, flatten: $("chkFlattenForms").checked });
      await refreshAfterMutation(res.doc, true); closeModal("formsModal"); toast(`${res.updated_fields} form alanı güncellendi!`, "success");
    });

    $("btnWatermark").addEventListener("click", () => openModal("watermarkModal"));
    $("btnApplyWm").addEventListener("click", async () => {
      const r = await apiJson(`/api/docs/${encodeURIComponent(state.activeDocId)}/watermark`, "POST", {
        watermark: $("wmText").value, opacity: Number($("wmOpacity").value || 0.2),
        header_text: $("wmHeader").value, footer_text: $("wmFooter").value, page_numbers: $("wmPageNums").checked,
      });
      await refreshAfterMutation(r.doc, true); closeModal("watermarkModal"); toast("Filigran uygulandı!", "success");
    });

    $("btnCompress").addEventListener("click", () => openModal("compressModal"));
    $("btnRunCompress").addEventListener("click", async () => {
      const r = await apiJson(`/api/docs/${encodeURIComponent(state.activeDocId)}/compress`, "POST", { level: $("compLevel").value });
      await refreshAfterMutation(r.doc, false); toast(`Sıkıştırıldı! %${r.saved_percent} tasarruf`, "success"); closeModal("compressModal");
    });
    $("btnExportPngZip").addEventListener("click", async () => {
      const fd = new FormData(); fd.append("dpi", "150");
      const r = await apiFetch(`/api/docs/${encodeURIComponent(state.activeDocId)}/export-images`, { method: "POST", body: fd });
      const blob = await r.blob(); const a = document.createElement("a"); a.href = URL.createObjectURL(blob); a.download = "pdf_sayfalar.zip"; a.click(); URL.revokeObjectURL(a.href);
    });

    $("btnOcrText").addEventListener("click", async () => {
      openModal("textModal");
      const r = await apiFetch(`/api/docs/${encodeURIComponent(state.activeDocId)}/text?page=${state.page}`);
      $("extractedTextArea").value = r.text || "(Seçilebilir metin yok; çevrimdışı OCR deneyebilirsiniz.)";
    });
    $("btnTextCurrent").addEventListener("click", async () => { $("extractedTextArea").value = (await apiFetch(`/api/docs/${encodeURIComponent(state.activeDocId)}/text?page=${state.page}`)).text || ""; });
    $("btnTextAll").addEventListener("click", async () => { $("extractedTextArea").value = (await apiFetch(`/api/docs/${encodeURIComponent(state.activeDocId)}/text`)).text || ""; });
    $("btnRunPageOcr").addEventListener("click", async () => {
      $("extractedTextArea").value = "Çevrimdışı OCR çalışıyor…";
      try { const r = await apiFetch(`/api/docs/${encodeURIComponent(state.activeDocId)}/pages/${state.page}/ocr`, { method: "POST" }); $("extractedTextArea").value = r.text || "(Metin bulunamadı)"; }
      catch (e) { $("extractedTextArea").value = "OCR hatası: " + e.message; }
    });
    $("btnOpenExtractedAsDoc").addEventListener("click", async () => {
      const txt = $("extractedTextArea").value;
      closeModal("textModal");
      await window.sscApi.openTextInEditor("Cikarilan_Metin.md", txt);
    });
    $("btnCopyExtracted").addEventListener("click", () => { navigator.clipboard.writeText($("extractedTextArea").value); toast("Panoya kopyalandı", "success"); });

    document.addEventListener("keydown", (ev) => {
      if (tourState.active) {
        if (ev.key === "Escape") { ev.preventDefault(); endTour(true); return; }
        if (ev.key === "ArrowRight" || ev.key === "Enter") { ev.preventDefault(); nextTourStep(); return; }
        if (ev.key === "ArrowLeft") { ev.preventDefault(); prevTourStep(); return; }
        return;
      }
      if ((ev.ctrlKey || ev.metaKey) && ev.key.toLowerCase() === "s") { ev.preventDefault(); doSave(ev.shiftKey); return; }
      if ((ev.ctrlKey || ev.metaKey) && ev.key.toLowerCase() === "o") { ev.preventDefault(); doOpenNative(); return; }
      if (ev.target && ["INPUT", "TEXTAREA", "SELECT"].includes(ev.target.tagName)) {
        if (ev.key === "Escape") { closeInlineEditor(); document.querySelectorAll(".modal-bg:not(.hidden)").forEach((m) => m.classList.add("hidden")); }
        return;
      }
      if ((ev.ctrlKey || ev.metaKey) && ev.key.toLowerCase() === "z") { ev.preventDefault(); $("btnUndo").click(); }
      else if ((ev.ctrlKey || ev.metaKey) && ev.key.toLowerCase() === "y") { ev.preventDefault(); $("btnRedo").click(); }
      else if ((ev.ctrlKey || ev.metaKey) && ev.key.toLowerCase() === "f") {
        ev.preventDefault(); setAppView("studio"); $("workspaceRoot").classList.remove("rail-collapsed");
        document.querySelector('.rail-tab[data-rail="search"]').click(); $("searchInput").focus();
      } else if (ev.key === "ArrowRight" || ev.key === "PageDown") { if (state.activeDoc && state.activeDoc.doc_category === "pdf") loadPage(state.page + 1); }
      else if (ev.key === "ArrowLeft" || ev.key === "PageUp") { if (state.activeDoc && state.activeDoc.doc_category === "pdf") loadPage(state.page - 1); }
      else if (ev.key === "Escape") { closeInlineEditor(); setTool("select"); }
    });
  }

  // -------------------------------------------------------------------------
  // 9-Step Interactive Spotlight Walkthrough Tour
  // -------------------------------------------------------------------------
  const TOUR_STEPS = [
    { selector: ".brand", title: "sscDocTool'a Hoş Geldiniz", desc: "PDF okuyucu/editör, Word/Markdown/Veri belge editörü ve tüm dosya/görsel/medya araçları artık tek bir güvenli yerel uygulamada.", kbd: "Gezinme: ← / → ok tuşları · Çıkış: Esc", onEnter: () => setAppView("studio") },
    { selector: "#appModeSwitch", title: "İki Güçlü Çalışma Modu", desc: "'Belge Stüdyosu' ile PDF, Word (.docx), Markdown, TXT, CSV, JSON ve Excel belgelerini doğrudan açıp düzenleyin; 'Dosya Atölyesi' ile tüm dönüştürme, görsel, OCR, video/ses, arşiv ve kopya avcısı araçlarına geçin." },
    { selector: '[data-tool="edit-text"]', title: "Mevcut PDF Metnini Doğrudan Düzenleyin", desc: "Herhangi bir yazıya tıklayıp orijinal punto, renk ve arka planı bozmadan yerinde değiştirin. 'Oku' modundayken metne çift tıklamak da yeterlidir.", kbd: "Örnek: 'Merhaba benim adım Said.' → 'Merhaba Said ben!'", onEnter: () => setTool("edit-text") },
    { selector: ".seg-group", title: "Çizim, Kalıcı Sansürleme ve Dijital İmza", desc: "Vurgulayın, serbest çizin, ok/şekil ekleyin, imzanızı yerleştirin veya 'Sansürle' aracıyla gizli bilgileri kopyalanamaz şekilde kalıcı yok edin.", kbd: "Geri Al: Ctrl+Z · Yinele: Ctrl+Y", onEnter: () => setTool("select") },
    { selector: "#leftRail", title: "Sayfa Sıralama, İçindekiler ve Bul & Değiştir", desc: "Sayfaları sürükle-bırakla sıralayın veya 'Bul & Değiştir' sekmesinden tüm belgede tek tıkla metin değiştirin.", kbd: "Bul & Değiştir: Ctrl+F", onEnter: () => { $("workspaceRoot").classList.remove("rail-collapsed"); document.querySelector('.rail-tab[data-rail="search"]').click(); } },
    { selector: "#btnSecurity", title: "Yerleşik PDF Güvenlik Kalkanı", desc: "sscDocTool gömülü PDF JavaScript'ini asla çalıştırmaz. Güvenlik panelinden şüpheli betikleri, gizli ekleri ve metadata izlerini temizleyip AES-256 ile şifreleyebilirsiniz.", onEnter: () => document.querySelector('.rail-tab[data-rail="pages"]').click() },
    { selector: ".floating-dock", title: "Yüzen Okuma Çubuğu", desc: "Sayfa atlayın, yakınlaştırın ve göz yormayan Sepya / Gece okuma modlarına anında geçin." },
    { selector: '[data-view="workbench"]', title: "Tüm Dosya Atölyesi Elinizin Altında", desc: "Görsel sıkıştırma/dönüştürme, FFmpeg video/ses, CSV↔Excel↔JSON↔Word↔PDF dönüştürücü, ZIP/7Z, SHA-256 kopya bulucu ve AES-256 dosya şifreleme burada." },
    { selector: "#btnSave", title: "Güvenli Kayıt & Sıfır Arka Plan", desc: "Ctrl+S ile atomik kaydedin. Pencereyi kapattığınızda sscDocTool tüm bileşenleriyle birlikte tamamen kapanır. Şimdi deneme belgesinde 'Merhaba benim adım Said.' yazısına çift tıklayıp deneyin!", kbd: "Kaydet: Ctrl+S · Farklı Kaydet: Ctrl+Shift+S" },
  ];

  const tourState = { active: false, step: 0 };

  async function startTour(loadSampleIfEmpty = true) {
    setAppView("studio");
    if (loadSampleIfEmpty && !state.activeDoc) {
      try {
        const res = await apiFetch("/api/docs/sample-tour", { method: "POST" });
        upsertDocInfo(res.doc);
        await selectDoc(res.doc.doc_id);
      } catch (err) { toast(err.message, "error"); }
    }
    tourState.active = true;
    tourState.step = 0;
    $("tourLayer").classList.remove("hidden");
    renderTourStep();
  }

  function endTour(markDone = true) {
    tourState.active = false;
    $("tourLayer").classList.add("hidden");
    $("tourSpotlight").classList.add("hidden");
    if (markDone) {
      state.tourDone = true;
      apiFetch("/api/session/tour-done", { method: "POST" }).catch(() => {});
    }
  }

  function nextTourStep() {
    if (tourState.step >= TOUR_STEPS.length - 1) {
      endTour(true);
      toast("Tanıtım turu tamamlandı! İstediğiniz zaman '?' simgesinden tekrar açabilirsiniz.", "success");
      return;
    }
    tourState.step += 1;
    renderTourStep();
  }

  function prevTourStep() {
    if (tourState.step > 0) { tourState.step -= 1; renderTourStep(); }
  }

  function renderTourStep() {
    const step = TOUR_STEPS[tourState.step];
    if (!step) return;
    if (typeof step.onEnter === "function") { try { step.onEnter(); } catch (_) {} }
    $("tourStepBadge").textContent = `${String(tourState.step + 1).padStart(2, "0")} / ${String(TOUR_STEPS.length).padStart(2, "0")}`;
    $("tourTitle").textContent = step.title;
    $("tourDesc").textContent = step.desc;
    const kbd = $("tourKbd");
    if (step.kbd) { kbd.textContent = step.kbd; kbd.classList.remove("hidden"); } else kbd.classList.add("hidden");
    $("btnTourPrev").disabled = tourState.step === 0;
    $("btnTourNext").textContent = tourState.step === TOUR_STEPS.length - 1 ? "Başla" : "İleri";
    const dots = $("tourDots"); dots.replaceChildren();
    TOUR_STEPS.forEach((_, idx) => { const d = document.createElement("span"); d.className = "tour-dot" + (idx === tourState.step ? " active" : ""); dots.appendChild(d); });
    positionTourTarget(step.selector);
  }

  function positionTourTarget(selector) {
    const target = selector ? document.querySelector(selector) : null;
    const spot = $("tourSpotlight"), backdrop = $("tourBackdrop"), card = $("tourCard");
    const vw = window.innerWidth, vh = window.innerHeight, cardW = 360, cardH = 230;
    let rect = null;
    if (target) { const r = target.getBoundingClientRect(); if (r.width > 4 && r.height > 4) rect = r; }
    if (rect) {
      const pad = 6;
      const sx = Math.max(4, rect.left - pad), sy = Math.max(4, rect.top - pad);
      const sw = Math.min(vw - sx - 4, rect.width + pad * 2), sh = Math.min(vh - sy - 4, rect.height + pad * 2);
      spot.style.left = sx + "px"; spot.style.top = sy + "px"; spot.style.width = sw + "px"; spot.style.height = sh + "px";
      spot.classList.remove("hidden"); backdrop.classList.add("hidden");
      let cx = sx, cy = sy + sh + 14;
      if (cy + cardH > vh - 14) {
        if (sy - cardH - 14 > 14) cy = sy - cardH - 14;
        else { cy = Math.max(16, Math.min(vh - cardH - 16, sy + 12)); cx = (sx + sw + 16 + cardW < vw) ? (sx + sw + 16) : Math.max(14, sx - cardW - 16); }
      }
      card.style.left = Math.round(Math.max(14, Math.min(vw - cardW - 14, cx))) + "px";
      card.style.top = Math.round(cy) + "px";
    } else {
      spot.classList.add("hidden"); backdrop.classList.remove("hidden");
      card.style.left = Math.round((vw - cardW) / 2) + "px"; card.style.top = Math.round((vh - cardH) / 2) + "px";
    }
  }

  function setupTourControls() {
    $("btnStartTour").addEventListener("click", () => startTour(true));
    $("btnMenuTour").addEventListener("click", () => startTour(true));
    $("btnWelcomeTour").addEventListener("click", () => startTour(true));
    $("btnTourNext").addEventListener("click", nextTourStep);
    $("btnTourPrev").addEventListener("click", prevTourStep);
    $("btnTourSkip").addEventListener("click", () => endTour(true));
    window.addEventListener("resize", () => { if (tourState.active) positionTourTarget(TOUR_STEPS[tourState.step].selector); });
  }

  bindEvents();
  setupEditCanvas();
  setupSignaturePad();
  setupTourControls();
  boot().then(() => {
    if (!state.tourDone && !state.activeDoc) setTimeout(() => startTour(true), 350);
  });
})();
