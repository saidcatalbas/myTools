"use strict";

(function () {
  const state = {
    csrf: "",
    docs: [],
    activeDocId: null,
    activeDoc: null,
    page: 1,
    zoom: 1.3,
    tool: "select",
    renderTick: 0,
    searchMatches: [],
    signatures: [],
    selectedSigDataUrl: null,
    audit: null,
    // Drawing interaction state
    drawing: false,
    startPt: null,
    currPt: null,
    inkStrokes: [],
    // Modal prompt callback
    promptCallback: null,
  };

  const TOOL_HINTS = {
    select: "Okuma modu — sayfayı inceleyin veya yakınlaştırın",
    text: "Metin eklemek istediğiniz noktaya tıklayın",
    replace: "Değiştirmek istediğiniz metnin üzerine kutu çizin",
    highlight: "Vurgulamak istediğiniz alanın üzerine sürükleyin",
    ink: "Sayfa üzerinde serbest çizim yapın",
    shape: "Şekil çizmek için sürükleyin",
    note: "Yorum notu bırakmak için tıklayın",
    redact: "DİKKAT: Seçilen alandaki metin/görsel KALICI olarak yok edilir!",
    signature: "İmzayı yerleştirmek için sayfa üzerinde sürükleyerek alan çizin",
  };

  const $ = (id) => document.getElementById(id);

  function toast(msg, type = "info") {
    const el = document.createElement("div");
    el.className = "toast " + type;
    el.textContent = String(msg);
    $("toasts").appendChild(el);
    setTimeout(() => el.remove(), 3800);
  }

  async function apiFetch(url, opts = {}) {
    const headers = Object.assign({}, opts.headers || {});
    if (state.csrf) headers["X-PDFStudio-CSRF"] = state.csrf;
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
  // Session Boot & Document Tabs
  // -------------------------------------------------------------------------
  async function boot() {
    try {
      const info = await apiFetch("/api/session/info");
      state.csrf = info.csrf_token;
      state.docs = info.docs || [];
      state.signatures = info.signatures || [];
      if (state.signatures.length) state.selectedSigDataUrl = state.signatures[0].data_url;
      renderTabs();
      renderSavedSignatures();

      if (info.initial_doc_id) {
        await selectDoc(info.initial_doc_id);
      } else if (state.docs.length) {
        await selectDoc(state.docs[0].doc_id);
      } else {
        updateEmptyState();
      }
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
      const title = document.createElement("span");
      title.className = "tab-title";
      title.textContent = (d.dirty ? "● " : "") + d.name;
      title.title = d.source_path || d.name;
      const closeBtn = document.createElement("button");
      closeBtn.className = "tab-close";
      closeBtn.textContent = "✕";
      closeBtn.addEventListener("click", async (ev) => {
        ev.stopPropagation();
        await closeDoc(d.doc_id);
      });
      tab.appendChild(title);
      tab.appendChild(closeBtn);
      tab.addEventListener("click", () => selectDoc(d.doc_id));
      host.appendChild(tab);
    });
  }

  function updateEmptyState() {
    const hasDoc = Boolean(state.activeDoc);
    const locked = hasDoc && state.activeDoc.locked;
    $("welcomeScreen").classList.toggle("hidden", hasDoc);
    $("lockedScreen").classList.toggle("hidden", !locked);
    $("viewerShell").classList.toggle("hidden", !hasDoc || locked);

    const disableEdit = !hasDoc || locked;
    ["btnSave", "btnSaveAs", "btnForms", "btnWatermark", "btnCompress", "btnOcrText",
     "btnSecurity", "btnRotatePage", "btnDupPage", "btnBlankPage", "btnExtractPage", "btnDelPage"
    ].forEach((id) => { $(id).disabled = disableEdit; });

    $("btnUndo").disabled = disableEdit || !state.activeDoc.can_undo;
    $("btnRedo").disabled = disableEdit || !state.activeDoc.can_redo;

    if (hasDoc && !locked) {
      const fc = state.activeDoc.forms_count || 0;
      const fb = $("formsBadge");
      fb.textContent = String(fc);
      fb.hidden = fc === 0;
    } else {
      $("formsBadge").hidden = true;
      $("secBadge").textContent = "-";
      $("secBadge").className = "mini-badge";
    }
  }

  function upsertDocInfo(doc) {
    const idx = state.docs.findIndex((x) => x.doc_id === doc.doc_id);
    if (idx >= 0) state.docs[idx] = doc;
    else state.docs.push(doc);
    if (state.activeDocId === doc.doc_id) state.activeDoc = doc;
    renderTabs();
    updateEmptyState();
  }

  async function selectDoc(docId) {
    try {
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
    try {
      await apiFetch("/api/docs/" + encodeURIComponent(docId), { method: "DELETE" });
      state.docs = state.docs.filter((d) => d.doc_id !== docId);
      if (state.activeDocId === docId) {
        state.activeDocId = null;
        state.activeDoc = null;
        if (state.docs.length) await selectDoc(state.docs[0].doc_id);
        else {
          $("thumbList").replaceChildren();
          $("outlineList").replaceChildren();
          updateEmptyState();
        }
      }
      renderTabs();
    } catch (err) {
      toast(err.message, "error");
    }
  }

  async function refreshAfterMutation(updatedDoc, reloadThumbs = false) {
    upsertDocInfo(updatedDoc);
    if (state.page > updatedDoc.page_count) state.page = Math.max(1, updatedDoc.page_count);
    state.renderTick += 1;
    await loadPage(state.page);
    if (reloadThumbs) renderThumbnails();
    else updateSingleThumb(state.page);
  }

  // -------------------------------------------------------------------------
  // Page Rendering, Thumbnails, Drag-Reorder & Outline
  // -------------------------------------------------------------------------
  async function loadPage(pno) {
    if (!state.activeDoc || state.activeDoc.locked) return;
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
      img.onload = () => {
        syncOverlaySize();
        renderSearchHighlights();
        resolve();
      };
      img.onerror = () => resolve();
      img.src = url;
    });

    document.querySelectorAll(".thumb-item").forEach((el) => {
      el.classList.toggle("active", Number(el.dataset.page) === clamped);
    });
  }

  function syncOverlaySize() {
    const img = $("pageImage");
    const canvas = $("editCanvas");
    const w = img.naturalWidth || img.clientWidth || 1;
    const h = img.naturalHeight || img.clientHeight || 1;
    canvas.width = w;
    canvas.height = h;
    const ctx = canvas.getContext("2d");
    ctx.clearRect(0, 0, w, h);
  }

  function renderThumbnails() {
    const host = $("thumbList");
    host.replaceChildren();
    if (!state.activeDoc || state.activeDoc.locked) return;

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
        const fromIdx = order.indexOf(dragSrcPage);
        const toIdx = order.indexOf(p);
        order.splice(fromIdx, 1);
        order.splice(toIdx, 0, dragSrcPage);
        try {
          const res = await apiJson(`/api/docs/${encodeURIComponent(state.activeDocId)}/pages/reorder`, "POST", { order });
          state.page = toIdx + 1;
          await refreshAfterMutation(res.doc, true);
          toast("Sayfa sırası güncellendi", "success");
        } catch (err) {
          toast(err.message, "error");
        }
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
      p.textContent = "Bu belgede içindekiler (bookmark) bulunmuyor.";
      host.appendChild(p);
      return;
    }
    toc.forEach((item) => {
      const btn = document.createElement("button");
      btn.className = "outline-btn";
      const indent = Math.max(0, (item.level - 1) * 12);
      btn.textContent = " ".repeat(Math.min(6, Math.floor(indent / 4))) + item.title + "  (s." + item.page + ")";
      btn.addEventListener("click", () => loadPage(item.page));
      host.appendChild(btn);
    });
  }

  function renderSearchHighlights() {
    const overlay = $("searchOverlay");
    overlay.replaceChildren();
    const pageHits = state.searchMatches.filter((m) => m.page === state.page);
    pageHits.forEach((m) => {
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
  // Interactive Canvas Tools
  // -------------------------------------------------------------------------
  function setTool(toolName) {
    state.tool = toolName;
    document.querySelectorAll(".tool-btn").forEach((b) => b.classList.toggle("active", b.dataset.tool === toolName));
    $("activeToolHint").textContent = TOOL_HINTS[toolName] || "";
    const canvas = $("editCanvas");
    canvas.className = "";
    if (toolName === "text" || toolName === "note") canvas.classList.add("cursor-text");
    else if (toolName !== "select") canvas.classList.add("cursor-cross");

    if (toolName === "signature" && !state.selectedSigDataUrl) {
      openModal("sigModal");
    }
  }

  function getCanvasNormPt(ev) {
    const canvas = $("editCanvas");
    const rect = canvas.getBoundingClientRect();
    const x = Math.max(0, Math.min(1, (ev.clientX - rect.left) / Math.max(1, rect.width)));
    const y = Math.max(0, Math.min(1, (ev.clientY - rect.top) / Math.max(1, rect.height)));
    return { x, y };
  }

  function redrawPreview() {
    const canvas = $("editCanvas");
    const ctx = canvas.getContext("2d");
    const w = canvas.width;
    const h = canvas.height;
    ctx.clearRect(0, 0, w, h);

    if (state.tool === "ink" && state.inkStrokes.length) {
      ctx.strokeStyle = $("optColor").value;
      ctx.lineWidth = Number($("optStroke").value) * state.zoom;
      ctx.lineCap = "round";
      ctx.lineJoin = "round";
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
    const x0 = state.startPt.x * w;
    const y0 = state.startPt.y * h;
    const x1 = state.currPt.x * w;
    const y1 = state.currPt.y * h;
    const rx = Math.min(x0, x1);
    const ry = Math.min(y0, y1);
    const rw = Math.abs(x1 - x0);
    const rh = Math.abs(y1 - y0);

    if (state.tool === "highlight") {
      ctx.fillStyle = "rgba(253, 224, 71, 0.42)";
      ctx.fillRect(rx, ry, rw, rh);
    } else if (state.tool === "redact") {
      ctx.fillStyle = "rgba(0, 0, 0, 0.72)";
      ctx.strokeStyle = "#ef4444";
      ctx.lineWidth = 2;
      ctx.fillRect(rx, ry, rw, rh);
      ctx.strokeRect(rx, ry, rw, rh);
    } else if (state.tool === "replace") {
      ctx.fillStyle = "rgba(255, 255, 255, 0.85)";
      ctx.strokeStyle = "#6366f1";
      ctx.lineWidth = 2;
      ctx.fillRect(rx, ry, rw, rh);
      ctx.strokeRect(rx, ry, rw, rh);
    } else if (state.tool === "signature") {
      ctx.fillStyle = "rgba(99, 102, 241, 0.14)";
      ctx.strokeStyle = "#6366f1";
      ctx.setLineDash([6, 4]);
      ctx.lineWidth = 2;
      ctx.fillRect(rx, ry, rw, rh);
      ctx.strokeRect(rx, ry, rw, rh);
      ctx.setLineDash([]);
    } else if (state.tool === "shape") {
      const sh = $("optShape").value;
      ctx.strokeStyle = $("optColor").value;
      ctx.lineWidth = Number($("optStroke").value) * state.zoom;
      ctx.beginPath();
      if (sh === "rect") ctx.strokeRect(rx, ry, rw, rh);
      else if (sh === "ellipse") {
        ctx.ellipse(rx + rw / 2, ry + rh / 2, rw / 2, rh / 2, 0, 0, Math.PI * 2);
        ctx.stroke();
      } else {
        ctx.moveTo(x0, y0);
        ctx.lineTo(x1, y1);
        ctx.stroke();
      }
    }
  }

  function setupEditCanvas() {
    const canvas = $("editCanvas");
    canvas.addEventListener("pointerdown", (ev) => {
      if (!state.activeDoc || state.activeDoc.locked || state.tool === "select") return;
      canvas.setPointerCapture(ev.pointerId);
      const pt = getCanvasNormPt(ev);
      state.drawing = true;
      state.startPt = pt;
      state.currPt = pt;
      if (state.tool === "ink") {
        state.inkStrokes = [[[pt.x, pt.y]]];
      }
      redrawPreview();
    });

    canvas.addEventListener("pointermove", (ev) => {
      if (!state.drawing) return;
      const pt = getCanvasNormPt(ev);
      state.currPt = pt;
      if (state.tool === "ink" && state.inkStrokes.length) {
        state.inkStrokes[state.inkStrokes.length - 1].push([pt.x, pt.y]);
      }
      redrawPreview();
    });

    canvas.addEventListener("pointerup", async (ev) => {
      if (!state.drawing) return;
      state.drawing = false;
      const endPt = getCanvasNormPt(ev);
      const startPt = state.startPt;
      const base = `/api/docs/${encodeURIComponent(state.activeDocId)}/pages/${state.page}`;

      try {
        if (state.tool === "text") {
          askTextModal("Sayfaya Metin Ekle", "Türkçe karakterler desteklenir. Çok satırlı metin yazabilirsiniz.", "", async (txt) => {
            if (!txt.trim()) return;
            const res = await apiJson(`${base}/text`, "POST", {
              x_pct: startPt.x,
              y_pct: startPt.y,
              text: txt,
              font_size: Number($("optFontSize").value),
              color: $("optColor").value,
              bold: $("optBold").checked,
            });
            await refreshAfterMutation(res.doc);
            toast("Metin eklendi", "success");
          });
        } else if (state.tool === "note") {
          askTextModal("Yapışkan Yorum Notu Ekle", "Bu not standart PDF yorumu olarak kaydedilir.", "", async (txt) => {
            if (!txt.trim()) return;
            const res = await apiJson(`${base}/note`, "POST", {
              x_pct: startPt.x, y_pct: startPt.y, note_text: txt, title: "PDFStudio Notu",
            });
            await refreshAfterMutation(res.doc);
            toast("Yorum notu eklendi", "success");
          });
        } else if (state.tool === "replace") {
          const x0 = Math.min(startPt.x, endPt.x);
          const y0 = Math.min(startPt.y, endPt.y);
          const w = Math.abs(endPt.x - startPt.x);
          const h = Math.abs(endPt.y - startPt.y);
          if (w < 0.01 || h < 0.008) { syncOverlaySize(); return; }
          askTextModal("Metni Kapat & Değiştir", "Seçili alan temizlenir ve yazdığınız yeni metin üzerine yerleştirilir.", "", async (txt) => {
            const res = await apiJson(`${base}/text`, "POST", {
              x_pct: x0, y_pct: y0, width_pct: w, height_pct: h,
              text: txt || " ",
              font_size: Number($("optFontSize").value),
              color: $("optColor").value,
              bold: $("optBold").checked,
              bg_whiteout: true,
            });
            await refreshAfterMutation(res.doc);
            toast("Metin güncellendi", "success");
          });
        } else if (state.tool === "highlight") {
          if (Math.abs(endPt.x - startPt.x) < 0.01) { syncOverlaySize(); return; }
          const res = await apiJson(`${base}/highlight`, "POST", {
            x0_pct: startPt.x, y0_pct: startPt.y, x1_pct: endPt.x, y1_pct: endPt.y,
            color: "#fde047", opacity: 0.38,
          });
          await refreshAfterMutation(res.doc);
        } else if (state.tool === "shape") {
          if (Math.hypot(endPt.x - startPt.x, endPt.y - startPt.y) < 0.01) { syncOverlaySize(); return; }
          const res = await apiJson(`${base}/shape`, "POST", {
            shape: $("optShape").value,
            x0_pct: startPt.x, y0_pct: startPt.y, x1_pct: endPt.x, y1_pct: endPt.y,
            color: $("optColor").value,
            stroke_width: Number($("optStroke").value),
          });
          await refreshAfterMutation(res.doc);
        } else if (state.tool === "ink") {
          if (state.inkStrokes.length && state.inkStrokes[0].length > 1) {
            const res = await apiJson(`${base}/ink`, "POST", {
              strokes: state.inkStrokes,
              color: $("optColor").value,
              stroke_width: Number($("optStroke").value),
            });
            await refreshAfterMutation(res.doc);
          }
          state.inkStrokes = [];
        } else if (state.tool === "redact") {
          if (Math.abs(endPt.x - startPt.x) < 0.008 || Math.abs(endPt.y - startPt.y) < 0.006) { syncOverlaySize(); return; }
          askTextModal(
            "Kalıcı Sansürleme (Redaksiyon)",
            "Seçilen alandaki metin ve görseller PDF dosyasından KALICI olarak silinir (kopyalanamaz). İsterseniz üzerine yer tutucu yazı yazabilirsiniz (boş bırakılabilir).",
            "",
            async (repText) => {
              const res = await apiJson(`${base}/redact`, "POST", {
                x0_pct: startPt.x, y0_pct: startPt.y, x1_pct: endPt.x, y1_pct: endPt.y,
                fill_color: "#000000", replacement_text: repText || "",
              });
              await refreshAfterMutation(res.doc);
              toast("Alan kalıcı olarak sansürlendi", "success");
            }
          );
        } else if (state.tool === "signature") {
          if (!state.selectedSigDataUrl) {
            openModal("sigModal");
            syncOverlaySize();
            return;
          }
          const res = await apiJson(`${base}/signature`, "POST", {
            data_url: state.selectedSigDataUrl,
            x0_pct: startPt.x, y0_pct: startPt.y, x1_pct: endPt.x, y1_pct: endPt.y,
          });
          await refreshAfterMutation(res.doc);
          toast("İmza yerleştirildi", "success");
        }
      } catch (err) {
        toast(err.message, "error");
      } finally {
        state.startPt = null;
        state.currPt = null;
        syncOverlaySize();
      }
    });
  }

  // -------------------------------------------------------------------------
  // Security Audit & Sanitizer
  // -------------------------------------------------------------------------
  async function refreshSecurityBadge() {
    if (!state.activeDocId || state.activeDoc.locked) return;
    try {
      const audit = await apiFetch(`/api/docs/${encodeURIComponent(state.activeDocId)}/security/audit`);
      state.audit = audit;
      const badge = $("secBadge");
      const labels = { clean: "Temiz", low: "Düşük", medium: "Orta", high: "Risk!", locked: "Kilitli" };
      badge.textContent = labels[audit.risk_level] || audit.risk_level;
      badge.className = "mini-badge " + audit.risk_level;
    } catch (_) {}
  }

  function renderSecurityModal() {
    const body = $("secAuditBody");
    body.replaceChildren();
    const a = state.audit;
    if (!a) return;

    const note = document.createElement("p");
    note.className = "muted";
    note.textContent = a.safe_viewer_note || "";
    body.appendChild(note);

    if (!a.findings || !a.findings.length) {
      const ok = document.createElement("div");
      ok.className = "finding-row sev-info";
      ok.textContent = "✓ Harika! Bu PDF belgesinde aktif JavaScript, gizli ek veya metadata sızıntısı bulunamadı.";
      body.appendChild(ok);
    } else {
      a.findings.forEach((f) => {
        const row = document.createElement("div");
        row.className = "finding-row sev-" + f.severity;
        const strong = document.createElement("strong");
        strong.textContent = `[${f.severity.toUpperCase()}] ${f.category}: `;
        const span = document.createElement("span");
        span.textContent = f.detail;
        row.appendChild(strong);
        row.appendChild(span);
        body.appendChild(row);
      });
    }

    const meta = (state.activeDoc && state.activeDoc.metadata) || {};
    $("metaTitle").value = meta.title || "";
    $("metaAuthor").value = meta.author || "";
    $("metaSubject").value = meta.subject || "";
    $("metaKeywords").value = meta.keywords || "";
  }

  // -------------------------------------------------------------------------
  // Signature Pad
  // -------------------------------------------------------------------------
  function setupSignaturePad() {
    const pad = $("sigPadCanvas");
    const ctx = pad.getContext("2d");
    let down = false;
    ctx.strokeStyle = "#0f172a";
    ctx.lineWidth = 2.6;
    ctx.lineCap = "round";
    ctx.lineJoin = "round";

    const getPos = (ev) => {
      const r = pad.getBoundingClientRect();
      return { x: (ev.clientX - r.left) * (pad.width / r.width), y: (ev.clientY - r.top) * (pad.height / r.height) };
    };
    pad.addEventListener("pointerdown", (ev) => {
      down = true;
      pad.setPointerCapture(ev.pointerId);
      const p = getPos(ev);
      ctx.beginPath();
      ctx.moveTo(p.x, p.y);
    });
    pad.addEventListener("pointermove", (ev) => {
      if (!down) return;
      const p = getPos(ev);
      ctx.lineTo(p.x, p.y);
      ctx.stroke();
    });
    pad.addEventListener("pointerup", () => { down = false; });

    $("btnClearSig").addEventListener("click", () => ctx.clearRect(0, 0, pad.width, pad.height));
    $("btnSaveSig").addEventListener("click", async () => {
      try {
        const dataUrl = pad.toDataURL("image/png");
        const name = $("sigNameInput").value.trim() || ("Imza_" + (state.signatures.length + 1));
        const res = await apiJson("/api/signatures", "POST", { name, data_url: dataUrl });
        state.signatures.push(res.signature);
        state.selectedSigDataUrl = res.signature.data_url;
        renderSavedSignatures();
        setTool("signature");
        closeModal("sigModal");
        toast("İmza kaydedildi! PDF üzerinde sürükleyerek yerleştirin.", "success");
      } catch (err) {
        toast(err.message, "error");
      }
    });

    $("sigUploadInput").addEventListener("change", (ev) => {
      const f = ev.target.files[0];
      if (!f) return;
      const reader = new FileReader();
      reader.onload = async () => {
        try {
          const res = await apiJson("/api/signatures", "POST", { name: f.name.replace(/\.[^.]+$/, ""), data_url: String(reader.result) });
          state.signatures.push(res.signature);
          state.selectedSigDataUrl = res.signature.data_url;
          renderSavedSignatures();
          setTool("signature");
          closeModal("sigModal");
          toast("Görsel/damga kaydedildi! PDF üzerinde sürükleyerek yerleştirin.", "success");
        } catch (err) {
          toast(err.message, "error");
        }
      };
      reader.readAsDataURL(f);
      ev.target.value = "";
    });
  }

  function renderSavedSignatures() {
    const host = $("savedSigsList");
    host.replaceChildren();
    if (!state.signatures.length) {
      const p = document.createElement("div");
      p.className = "hint-line";
      p.textContent = "Henüz kayıtlı imza yok.";
      host.appendChild(p);
      return;
    }
    state.signatures.forEach((sig) => {
      const card = document.createElement("div");
      card.className = "sig-card" + (sig.data_url === state.selectedSigDataUrl ? " selected" : "");
      const img = document.createElement("img");
      img.src = sig.data_url;
      img.alt = sig.name;
      const meta = document.createElement("div");
      meta.className = "sig-meta";
      const sp = document.createElement("span");
      sp.textContent = sig.name;
      const del = document.createElement("button");
      del.className = "btn btn-xs btn-danger";
      del.textContent = "Sil";
      del.addEventListener("click", async (ev) => {
        ev.stopPropagation();
        await apiFetch("/api/signatures/" + encodeURIComponent(sig.id), { method: "DELETE" });
        state.signatures = state.signatures.filter((s) => s.id !== sig.id);
        if (state.selectedSigDataUrl === sig.data_url) state.selectedSigDataUrl = null;
        renderSavedSignatures();
      });
      meta.appendChild(sp);
      meta.appendChild(del);
      card.appendChild(img);
      card.appendChild(meta);
      card.addEventListener("click", () => {
        state.selectedSigDataUrl = sig.data_url;
        renderSavedSignatures();
        setTool("signature");
        closeModal("sigModal");
        toast("İmza seçildi — sayfada sürükleyerek yerleştirin.", "info");
      });
      host.appendChild(card);
    });
  }

  // -------------------------------------------------------------------------
  // Event Bindings
  // -------------------------------------------------------------------------
  function bindEvents() {
    // Modal close buttons
    document.querySelectorAll("[data-close]").forEach((btn) => {
      btn.addEventListener("click", () => closeModal(btn.dataset.close));
    });
    $("btnInputModalOk").addEventListener("click", async () => {
      const val = $("inputModalValue").value;
      const cb = state.promptCallback;
      state.promptCallback = null;
      closeModal("inputModal");
      if (cb) {
        try { await cb(val); } catch (err) { toast(err.message, "error"); }
      }
    });

    // Rail tabs
    document.querySelectorAll(".rail-tab").forEach((btn) => {
      btn.addEventListener("click", () => {
        document.querySelectorAll(".rail-tab").forEach((b) => b.classList.remove("active"));
        document.querySelectorAll(".rail-pane").forEach((p) => p.classList.remove("active"));
        btn.classList.add("active");
        $("rail-" + btn.dataset.rail).classList.add("active");
      });
    });

    // Tools
    document.querySelectorAll(".tool-btn").forEach((btn) => {
      btn.addEventListener("click", () => {
        setTool(btn.dataset.tool);
        if (btn.dataset.tool === "signature") openModal("sigModal");
      });
    });

    // Theme & reading modes
    $("btnTheme").addEventListener("click", () => document.body.classList.toggle("light"));
    $("readModeSelect").addEventListener("change", (ev) => {
      const stage = $("pageStage");
      stage.classList.remove("mode-night", "mode-sepia");
      if (ev.target.value === "night") stage.classList.add("mode-night");
      else if (ev.target.value === "sepia") stage.classList.add("mode-sepia");
    });

    // Open / New / Upload / Drag-Drop
    const doOpenNative = async () => {
      try {
        const res = await apiFetch("/api/docs/open-dialog", { method: "POST" });
        if (res.opened && res.opened.length) {
          res.opened.forEach(upsertDocInfo);
          await selectDoc(res.opened[res.opened.length - 1].doc_id);
        }
      } catch (err) { toast(err.message, "error"); }
    };
    $("btnOpenDialog").addEventListener("click", doOpenNative);
    $("btnWelcomeOpen").addEventListener("click", doOpenNative);

    const doNewBlank = async () => {
      const res = await apiJson("/api/docs/blank", "POST", { title: "Yeni_Belge.pdf", pages: 1 });
      upsertDocInfo(res.doc);
      await selectDoc(res.doc.doc_id);
    };
    $("btnNewBlank").addEventListener("click", doNewBlank);
    $("btnWelcomeNew").addEventListener("click", doNewBlank);

    const uploadPdfFile = async (file) => {
      const fd = new FormData();
      fd.append("file", file);
      const res = await apiFetch("/api/docs/upload", { method: "POST", body: fd });
      upsertDocInfo(res.doc);
      await selectDoc(res.doc.doc_id);
      toast("Açıldı: " + res.doc.name, "success");
    };
    $("fileUploadInput").addEventListener("change", async (ev) => {
      const f = ev.target.files[0];
      if (f) { try { await uploadPdfFile(f); } catch (err) { toast(err.message, "error"); } }
      ev.target.value = "";
    });

    $("imgToPdfInput").addEventListener("change", async (ev) => {
      const files = Array.from(ev.target.files || []);
      if (!files.length) return;
      const fd = new FormData();
      files.forEach((f) => fd.append("files", f));
      fd.append("title", "Gorseller.pdf");
      try {
        const res = await apiFetch("/api/docs/from-images", { method: "POST", body: fd });
        upsertDocInfo(res.doc);
        await selectDoc(res.doc.doc_id);
        toast("Görsellerden PDF oluşturuldu!", "success");
      } catch (err) { toast(err.message, "error"); }
      ev.target.value = "";
    });

    // Global drag & drop onto stage
    const stage = $("dropStage");
    stage.addEventListener("dragover", (ev) => {
      if (ev.dataTransfer && ev.dataTransfer.types.includes("Files")) {
        ev.preventDefault();
        stage.classList.add("drag-active");
      }
    });
    stage.addEventListener("dragleave", () => stage.classList.remove("drag-active"));
    stage.addEventListener("drop", async (ev) => {
      stage.classList.remove("drag-active");
      if (!ev.dataTransfer || !ev.dataTransfer.files.length) return;
      ev.preventDefault();
      for (const f of Array.from(ev.dataTransfer.files)) {
        if (f.name.toLowerCase().endsWith(".pdf")) {
          try { await uploadPdfFile(f); } catch (err) { toast(err.message, "error"); }
        }
      }
    });

    // Unlock locked PDF
    $("btnUnlock").addEventListener("click", async () => {
      try {
        const res = await apiJson(`/api/docs/${encodeURIComponent(state.activeDocId)}/unlock`, "POST", {
          password: $("unlockPassInput").value,
        });
        upsertDocInfo(res.doc);
        await selectDoc(state.activeDocId);
        toast("PDF kilidi açıldı!", "success");
      } catch (err) { toast(err.message, "error"); }
    });

    // Save / Save As
    const doSave = async (saveAs) => {
      if (!state.activeDocId) return;
      try {
        const res = await apiJson(`/api/docs/${encodeURIComponent(state.activeDocId)}/save`, "POST", { save_as: saveAs });
        if (res.cancelled) return;
        upsertDocInfo(res.doc);
        toast("Kaydedildi: " + res.path, "success");
      } catch (err) { toast(err.message, "error"); }
    };
    $("btnSave").addEventListener("click", () => doSave(false));
    $("btnSaveAs").addEventListener("click", () => doSave(true));

    // Undo / Redo
    $("btnUndo").addEventListener("click", async () => {
      const res = await apiFetch(`/api/docs/${encodeURIComponent(state.activeDocId)}/undo`, { method: "POST" });
      if (res.ok) await refreshAfterMutation(res.doc, true);
    });
    $("btnRedo").addEventListener("click", async () => {
      const res = await apiFetch(`/api/docs/${encodeURIComponent(state.activeDocId)}/redo`, { method: "POST" });
      if (res.ok) await refreshAfterMutation(res.doc, true);
    });

    // Navigation & Zoom
    $("btnPrevPage").addEventListener("click", () => loadPage(state.page - 1));
    $("btnNextPage").addEventListener("click", () => loadPage(state.page + 1));
    $("pageJumpInput").addEventListener("change", (ev) => loadPage(Number(ev.target.value)));
    $("btnZoomIn").addEventListener("click", () => { state.zoom = Math.min(3.0, +(state.zoom + 0.2).toFixed(2)); loadPage(state.page); });
    $("btnZoomOut").addEventListener("click", () => { state.zoom = Math.max(0.5, +(state.zoom - 0.2).toFixed(2)); loadPage(state.page); });
    $("btnFitWidth").addEventListener("click", () => {
      if (!state.activeDoc || !state.activeDoc.pages.length) return;
      const pInfo = state.activeDoc.pages[state.page - 1];
      const avail = $("canvasScroll").clientWidth - 64;
      state.zoom = Math.max(0.5, Math.min(2.8, +(avail / Math.max(200, pInfo.width)).toFixed(2)));
      loadPage(state.page);
    });

    // Page ops
    $("btnRotatePage").addEventListener("click", async () => {
      const res = await apiJson(`/api/docs/${encodeURIComponent(state.activeDocId)}/pages/${state.page}/rotate`, "POST", { delta: 90 });
      await refreshAfterMutation(res.doc, false);
    });
    $("btnDupPage").addEventListener("click", async () => {
      const res = await apiFetch(`/api/docs/${encodeURIComponent(state.activeDocId)}/pages/${state.page}/duplicate`, { method: "POST" });
      await refreshAfterMutation(res.doc, true);
      toast("Sayfa çoğaltıldı", "success");
    });
    $("btnBlankPage").addEventListener("click", async () => {
      const res = await apiFetch(`/api/docs/${encodeURIComponent(state.activeDocId)}/pages/${state.page}/insert-blank`, { method: "POST" });
      state.page += 1;
      await refreshAfterMutation(res.doc, true);
      toast("Boş sayfa eklendi", "success");
    });
    $("btnDelPage").addEventListener("click", async () => {
      try {
        const res = await apiFetch(`/api/docs/${encodeURIComponent(state.activeDocId)}/pages/${state.page}`, { method: "DELETE" });
        await refreshAfterMutation(res.doc, true);
        toast("Sayfa silindi", "success");
      } catch (err) { toast(err.message, "error"); }
    });
    $("mergePdfInput").addEventListener("change", async (ev) => {
      const f = ev.target.files[0];
      if (!f || !state.activeDocId) return;
      const fd = new FormData();
      fd.append("file", f);
      fd.append("insert_at", String(state.page));
      try {
        const res = await apiFetch(`/api/docs/${encodeURIComponent(state.activeDocId)}/merge-upload`, { method: "POST", body: fd });
        await refreshAfterMutation(res.doc, true);
        toast("PDF sayfaları eklendi!", "success");
      } catch (err) { toast(err.message, "error"); }
      ev.target.value = "";
    });
    $("btnExtractPage").addEventListener("click", async () => {
      try {
        const res = await apiFetch(`/api/docs/${encodeURIComponent(state.activeDocId)}/extract`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ pages: [state.page] }),
        });
        const blob = await res.blob();
        const a = document.createElement("a");
        a.href = URL.createObjectURL(blob);
        a.download = `sayfa_${state.page}.pdf`;
        a.click();
        URL.revokeObjectURL(a.href);
      } catch (err) { toast(err.message, "error"); }
    });

    // Search
    const doSearch = async () => {
      if (!state.activeDocId) return;
      const q = $("searchInput").value.trim();
      const res = await apiFetch(`/api/docs/${encodeURIComponent(state.activeDocId)}/search?q=${encodeURIComponent(q)}`);
      state.searchMatches = res.matches || [];
      $("searchStatus").textContent = q ? `${res.total_matches} eşleşme bulundu` : "";
      const host = $("searchResults");
      host.replaceChildren();
      const byPage = new Map();
      state.searchMatches.forEach((m) => byPage.set(m.page, (byPage.get(m.page) || 0) + 1));
      byPage.forEach((cnt, pno) => {
        const b = document.createElement("button");
        b.className = "search-hit";
        b.textContent = `Sayfa ${pno} — ${cnt} eşleşme`;
        b.addEventListener("click", () => loadPage(pno));
        host.appendChild(b);
      });
      renderSearchHighlights();
      if (state.searchMatches.length && state.searchMatches[0].page !== state.page) {
        await loadPage(state.searchMatches[0].page);
      }
    };
    $("btnSearch").addEventListener("click", doSearch);
    $("searchInput").addEventListener("keydown", (ev) => { if (ev.key === "Enter") doSearch(); });

    // Security modal actions
    $("btnSecurity").addEventListener("click", async () => {
      await refreshSecurityBadge();
      renderSecurityModal();
      openModal("securityModal");
    });
    $("btnRunSanitize").addEventListener("click", async () => {
      try {
        const res = await apiJson(`/api/docs/${encodeURIComponent(state.activeDocId)}/security/sanitize`, "POST", {
          strip_links: $("chkStripLinks").checked,
        });
        state.audit = res.post_audit;
        await refreshAfterMutation(res.doc);
        await refreshSecurityBadge();
        renderSecurityModal();
        toast("Belge aktif içerik ve metadata izlerinden temizlendi!", "success");
      } catch (err) { toast(err.message, "error"); }
    });
    $("btnProtectSave").addEventListener("click", async () => {
      const pw = $("protectPassInput").value;
      if (!pw) return toast("Lütfen güçlü bir parola girin.", "warning");
      try {
        const res = await apiJson(`/api/docs/${encodeURIComponent(state.activeDocId)}/save`, "POST", { save_as: true, password: pw });
        if (res.cancelled) return;
        $("protectPassInput").value = "";
        toast("AES-256 şifreli PDF kaydedildi: " + res.path, "success");
      } catch (err) { toast(err.message, "error"); }
    });
    $("btnSaveMeta").addEventListener("click", async () => {
      const res = await apiJson(`/api/docs/${encodeURIComponent(state.activeDocId)}/metadata`, "POST", {
        title: $("metaTitle").value,
        author: $("metaAuthor").value,
        subject: $("metaSubject").value,
        keywords: $("metaKeywords").value,
      });
      upsertDocInfo(res.doc);
      await refreshSecurityBadge();
      toast("Metadata güncellendi", "success");
    });

    // Forms modal
    $("btnForms").addEventListener("click", async () => {
      const res = await apiFetch(`/api/docs/${encodeURIComponent(state.activeDocId)}/forms`);
      const box = $("formsFieldsContainer");
      box.replaceChildren();
      if (!res.fields.length) {
        const p = document.createElement("p");
        p.className = "muted";
        p.textContent = "Bu PDF içinde doldurulabilir form alanı (AcroForm) bulunmuyor.";
        box.appendChild(p);
      } else {
        res.fields.forEach((f) => {
          const row = document.createElement("div");
          row.className = "form-row";
          const lbl = document.createElement("label");
          lbl.className = "lbl";
          lbl.textContent = `${f.label} (s.${f.page})`;
          let inp;
          if (f.type === "CheckBox") {
            inp = document.createElement("input");
            inp.type = "checkbox";
            inp.checked = Boolean(f.value);
          } else {
            inp = document.createElement("input");
            inp.type = "text";
            inp.value = f.value ? String(f.value) : "";
          }
          inp.dataset.fieldName = f.name;
          row.appendChild(lbl);
          row.appendChild(inp);
          box.appendChild(row);
        });
      }
      openModal("formsModal");
    });
    $("btnApplyForms").addEventListener("click", async () => {
      const values = {};
      $("formsFieldsContainer").querySelectorAll("[data-field-name]").forEach((el) => {
        values[el.dataset.fieldName] = el.type === "checkbox" ? el.checked : el.value;
      });
      const res = await apiJson(`/api/docs/${encodeURIComponent(state.activeDocId)}/forms`, "POST", {
        values, flatten: $("chkFlattenForms").checked,
      });
      await refreshAfterMutation(res.doc, true);
      closeModal("formsModal");
      toast(`${res.updated_fields} form alanı güncellendi!`, "success");
    });

    // Watermark modal
    $("btnWatermark").addEventListener("click", () => openModal("watermarkModal"));
    $("btnApplyWm").addEventListener("click", async () => {
      const res = await apiJson(`/api/docs/${encodeURIComponent(state.activeDocId)}/watermark`, "POST", {
        watermark: $("wmText").value,
        opacity: Number($("wmOpacity").value || 0.2),
        header_text: $("wmHeader").value,
        footer_text: $("wmFooter").value,
        page_numbers: $("wmPageNums").checked,
      });
      await refreshAfterMutation(res.doc, true);
      closeModal("watermarkModal");
      toast("Filigran / numaralandırma uygulandı!", "success");
    });

    // Compress & PNG zip modal
    $("btnCompress").addEventListener("click", () => openModal("compressModal"));
    $("btnRunCompress").addEventListener("click", async () => {
      const res = await apiJson(`/api/docs/${encodeURIComponent(state.activeDocId)}/compress`, "POST", {
        level: $("compLevel").value,
      });
      await refreshAfterMutation(res.doc, false);
      toast(`Sıkıştırıldı! %${res.saved_percent} tasarruf (${(res.after_bytes / 1024).toFixed(0)} KB)`, "success");
      closeModal("compressModal");
    });
    $("btnExportPngZip").addEventListener("click", async () => {
      const fd = new FormData();
      fd.append("dpi", "150");
      const res = await apiFetch(`/api/docs/${encodeURIComponent(state.activeDocId)}/export-images`, { method: "POST", body: fd });
      const blob = await res.blob();
      const a = document.createElement("a");
      a.href = URL.createObjectURL(blob);
      a.download = "pdf_sayfalar_png.zip";
      a.click();
      URL.revokeObjectURL(a.href);
    });

    // Text & OCR modal
    $("btnOcrText").addEventListener("click", async () => {
      openModal("textModal");
      const res = await apiFetch(`/api/docs/${encodeURIComponent(state.activeDocId)}/text?page=${state.page}`);
      $("extractedTextArea").value = res.text || "(Bu sayfada seçilebilir metin yok; çevrimdışı OCR deneyebilirsiniz.)";
    });
    $("btnTextCurrent").addEventListener("click", async () => {
      const res = await apiFetch(`/api/docs/${encodeURIComponent(state.activeDocId)}/text?page=${state.page}`);
      $("extractedTextArea").value = res.text || "";
    });
    $("btnTextAll").addEventListener("click", async () => {
      const res = await apiFetch(`/api/docs/${encodeURIComponent(state.activeDocId)}/text`);
      $("extractedTextArea").value = res.text || "";
    });
    $("btnRunPageOcr").addEventListener("click", async () => {
      $("extractedTextArea").value = "Çevrimdışı OCR çalışıyor, lütfen bekleyin...";
      try {
        const res = await apiFetch(`/api/docs/${encodeURIComponent(state.activeDocId)}/pages/${state.page}/ocr`, { method: "POST" });
        $("extractedTextArea").value = res.text || "(Metin tespit edilemedi)";
        toast(`OCR tamamlandı (${res.line_count} satır)`, "success");
      } catch (err) {
        $("extractedTextArea").value = "OCR hatası: " + err.message;
      }
    });
    $("btnCopyExtracted").addEventListener("click", () => {
      navigator.clipboard.writeText($("extractedTextArea").value);
      toast("Metin panoya kopyalandı", "success");
    });

    // Keyboard shortcuts
    document.addEventListener("keydown", (ev) => {
      if (ev.target && ["INPUT", "TEXTAREA", "SELECT"].includes(ev.target.tagName)) {
        if (ev.key === "Escape") document.querySelectorAll(".modal-bg:not(.hidden)").forEach((m) => m.classList.add("hidden"));
        return;
      }
      if ((ev.ctrlKey || ev.metaKey) && ev.key.toLowerCase() === "s") {
        ev.preventDefault();
        doSave(ev.shiftKey);
      } else if ((ev.ctrlKey || ev.metaKey) && ev.key.toLowerCase() === "o") {
        ev.preventDefault();
        doOpenNative();
      } else if ((ev.ctrlKey || ev.metaKey) && ev.key.toLowerCase() === "z") {
        ev.preventDefault();
        $("btnUndo").click();
      } else if ((ev.ctrlKey || ev.metaKey) && ev.key.toLowerCase() === "y") {
        ev.preventDefault();
        $("btnRedo").click();
      } else if ((ev.ctrlKey || ev.metaKey) && ev.key.toLowerCase() === "f") {
        ev.preventDefault();
        document.querySelector('.rail-tab[data-rail="search"]').click();
        $("searchInput").focus();
      } else if (ev.key === "ArrowRight" || ev.key === "PageDown") {
        if (state.activeDoc) loadPage(state.page + 1);
      } else if (ev.key === "ArrowLeft" || ev.key === "PageUp") {
        if (state.activeDoc) loadPage(state.page - 1);
      } else if (ev.key === "Escape") {
        setTool("select");
      }
    });
  }

  bindEvents();
  setupEditCanvas();
  setupSignaturePad();
  boot();
})();
