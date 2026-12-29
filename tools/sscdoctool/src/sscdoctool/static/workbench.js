"use strict";

(function () {
  const $ = (id) => document.getElementById(id);
  const fileStore = {};
  let lastDupPaths = [];

  // Natural alphanumeric Turkish-aware comparator (sayfa_2.pdf before sayfa_10.pdf)
  const trNatural = new Intl.Collator("tr", { numeric: true, sensitivity: "base" });
  function sortFilesNatural(arr, desc = false) {
    return arr.slice().sort((a, b) => (desc ? -1 : 1) * trNatural.compare(a.name, b.name));
  }

  function formatBytes(n) {
    if (n < 1024) return n + " B";
    if (n < 1024 * 1024) return (n / 1024).toFixed(1) + " KB";
    return (n / (1024 * 1024)).toFixed(2) + " MB";
  }

  function createGripIcon() {
    const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
    svg.setAttribute("class", "ic");
    svg.setAttribute("viewBox", "0 0 24 24");
    [[9, 6], [9, 12], [9, 18], [15, 6], [15, 12], [15, 18]].forEach(([cx, cy]) => {
      const c = document.createElementNS("http://www.w3.org/2000/svg", "circle");
      c.setAttribute("cx", String(cx));
      c.setAttribute("cy", String(cy));
      c.setAttribute("r", "1");
      c.setAttribute("fill", "currentColor");
      svg.appendChild(c);
    });
    return svg;
  }

  function bindDrop(inputId, listId, opts = {}) {
    const inp = $(inputId);
    const dz = document.querySelector(`.dropzone[data-drop="${inputId}"]`);
    const host = $(listId);
    if (!inp || !dz || !host) return;
    const multiple = Boolean(opts.multiple);
    const reorderable = Boolean(opts.reorderable);
    let dragFromIdx = null;

    function render() {
      const items = fileStore[inputId] || [];
      host.replaceChildren();

      if (!items.length) {
        const empty = document.createElement("div");
        empty.className = "fq-empty";
        empty.textContent = reorderable
          ? "Henüz dosya eklenmedi. Eklenen dosyalar ada göre doğal sıralanır; sırayı sürükleyerek veya ok düğmeleriyle değiştirebilirsiniz."
          : "Henüz dosya seçilmedi.";
        host.appendChild(empty);
        return;
      }

      const bar = document.createElement("div");
      bar.className = "fq-toolbar";
      const totalBytes = items.reduce((acc, f) => acc + (f.size || 0), 0);
      const countEl = document.createElement("span");
      countEl.className = "fq-count";
      countEl.textContent = `${items.length} dosya · ${formatBytes(totalBytes)}`;
      bar.appendChild(countEl);

      const acts = document.createElement("div");
      acts.className = "fq-actions";
      if (reorderable && items.length > 1) {
        const btnAsc = document.createElement("button");
        btnAsc.type = "button";
        btnAsc.className = "btn btn-xs btn-ghost";
        btnAsc.textContent = "A→Z Sırala";
        btnAsc.title = "Doğal ad sırası (1, 2, 10)";
        btnAsc.addEventListener("click", () => {
          fileStore[inputId] = sortFilesNatural(fileStore[inputId], false);
          render();
        });

        const btnDesc = document.createElement("button");
        btnDesc.type = "button";
        btnDesc.className = "btn btn-xs btn-ghost";
        btnDesc.textContent = "Z→A";
        btnDesc.addEventListener("click", () => {
          fileStore[inputId] = sortFilesNatural(fileStore[inputId], true);
          render();
        });

        const btnRev = document.createElement("button");
        btnRev.type = "button";
        btnRev.className = "btn btn-xs btn-ghost";
        btnRev.textContent = "Ters Çevir";
        btnRev.addEventListener("click", () => {
          fileStore[inputId] = fileStore[inputId].slice().reverse();
          render();
        });
        acts.appendChild(btnAsc);
        acts.appendChild(btnDesc);
        acts.appendChild(btnRev);
      }
      const btnClear = document.createElement("button");
      btnClear.type = "button";
      btnClear.className = "btn btn-xs btn-danger-ghost";
      btnClear.textContent = "Temizle";
      btnClear.addEventListener("click", () => {
        fileStore[inputId] = [];
        inp.value = "";
        render();
      });
      acts.appendChild(btnClear);
      bar.appendChild(acts);
      host.appendChild(bar);

      const ul = document.createElement("ul");
      ul.className = "fq-list";

      items.forEach((f, idx) => {
        const li = document.createElement("li");
        li.className = "fq-row";
        if (reorderable && items.length > 1) {
          li.draggable = true;
          li.addEventListener("dragstart", (ev) => {
            dragFromIdx = idx;
            li.classList.add("dragging");
            if (ev.dataTransfer) {
              ev.dataTransfer.effectAllowed = "move";
              ev.dataTransfer.setData("text/plain", String(idx));
            }
          });
          li.addEventListener("dragend", () => {
            dragFromIdx = null;
            li.classList.remove("dragging");
            ul.querySelectorAll(".drag-over-top, .drag-over-bottom").forEach((el) =>
              el.classList.remove("drag-over-top", "drag-over-bottom")
            );
          });
          li.addEventListener("dragover", (ev) => {
            ev.preventDefault();
            if (dragFromIdx === null || dragFromIdx === idx) return;
            const rect = li.getBoundingClientRect();
            const isTop = ev.clientY < rect.top + rect.height / 2;
            li.classList.toggle("drag-over-top", isTop);
            li.classList.toggle("drag-over-bottom", !isTop);
          });
          li.addEventListener("dragleave", () => {
            li.classList.remove("drag-over-top", "drag-over-bottom");
          });
          li.addEventListener("drop", (ev) => {
            ev.preventDefault();
            const isTop = li.classList.contains("drag-over-top");
            li.classList.remove("drag-over-top", "drag-over-bottom");
            if (dragFromIdx === null || dragFromIdx === idx) return;
            const list = fileStore[inputId].slice();
            const [moved] = list.splice(dragFromIdx, 1);
            let target = dragFromIdx < idx ? idx - 1 : idx;
            if (!isTop) target += 1;
            list.splice(target, 0, moved);
            fileStore[inputId] = list;
            render();
          });
        }

        const grip = document.createElement("span");
        grip.className = "fq-grip";
        if (reorderable && items.length > 1) grip.appendChild(createGripIcon());

        const num = document.createElement("span");
        num.className = "fq-idx";
        num.textContent = String(idx + 1).padStart(2, "0");

        const nm = document.createElement("span");
        nm.className = "fq-name";
        nm.textContent = f.name;
        nm.title = f.name;

        const sz = document.createElement("span");
        sz.className = "fq-size";
        sz.textContent = formatBytes(f.size || 0);

        const btns = document.createElement("div");
        btns.className = "fq-btns";

        if (reorderable && items.length > 1) {
          const up = document.createElement("button");
          up.type = "button";
          up.className = "btn btn-icon-sm";
          up.textContent = "↑";
          up.title = "Yukarı taşı";
          up.disabled = idx === 0;
          up.addEventListener("click", () => {
            if (idx <= 0) return;
            const list = fileStore[inputId].slice();
            [list[idx - 1], list[idx]] = [list[idx], list[idx - 1]];
            fileStore[inputId] = list;
            render();
          });

          const dn = document.createElement("button");
          dn.type = "button";
          dn.className = "btn btn-icon-sm";
          dn.textContent = "↓";
          dn.title = "Aşağı taşı";
          dn.disabled = idx === items.length - 1;
          dn.addEventListener("click", () => {
            if (idx >= items.length - 1) return;
            const list = fileStore[inputId].slice();
            [list[idx], list[idx + 1]] = [list[idx + 1], list[idx]];
            fileStore[inputId] = list;
            render();
          });
          btns.appendChild(up);
          btns.appendChild(dn);
        }

        const rm = document.createElement("button");
        rm.type = "button";
        rm.className = "btn btn-icon-sm btn-danger-ghost";
        rm.textContent = "×";
        rm.title = "Listeden çıkar";
        rm.addEventListener("click", () => {
          fileStore[inputId] = fileStore[inputId].filter((_, i) => i !== idx);
          render();
        });
        btns.appendChild(rm);

        li.appendChild(grip);
        li.appendChild(num);
        li.appendChild(nm);
        li.appendChild(sz);
        li.appendChild(btns);
        ul.appendChild(li);
      });
      host.appendChild(ul);
    }

    function addIncoming(fileList) {
      const incoming = Array.from(fileList || []);
      if (!incoming.length) return;
      if (!multiple) {
        fileStore[inputId] = [incoming[0]];
      } else {
        const sortedIncoming = sortFilesNatural(incoming, false);
        const existing = fileStore[inputId] || [];
        if (!existing.length) {
          fileStore[inputId] = sortedIncoming;
        } else {
          // Append new files naturally sorted while preserving user's manual order for existing items
          fileStore[inputId] = existing.concat(sortedIncoming);
        }
      }
      render();
    }

    inp.addEventListener("change", () => {
      addIncoming(inp.files);
      inp.value = "";
    });
    dz.addEventListener("dragover", (e) => {
      e.preventDefault();
      dz.classList.add("dragover");
    });
    dz.addEventListener("dragleave", () => dz.classList.remove("dragover"));
    dz.addEventListener("drop", (e) => {
      e.preventDefault();
      dz.classList.remove("dragover");
      addIncoming(e.dataTransfer ? e.dataTransfer.files : []);
    });

    render();
  }

  function setupTabs(containerId, onChange) {
    const el = $(containerId);
    if (!el) return;
    el.querySelectorAll(".action-tab").forEach((btn) => {
      btn.addEventListener("click", () => {
        el.querySelectorAll(".action-tab").forEach((b) => b.classList.remove("active"));
        btn.classList.add("active");
        if (onChange) onChange(btn.dataset.val);
      });
    });
  }

  function tabVal(containerId) {
    const active = document.querySelector(`#${containerId} .action-tab.active`);
    return active ? active.dataset.val : "";
  }

  function setError(errId, msg) {
    const el = $(errId);
    if (!el) return;
    if (!msg) {
      el.textContent = "";
      el.classList.add("hidden");
    } else {
      el.textContent = String(msg);
      el.classList.remove("hidden");
    }
  }

  function renderResult(boxId, data) {
    const box = $(boxId);
    box.replaceChildren();
    box.classList.remove("hidden");

    const topRow = document.createElement("div");
    topRow.className = "row between mb-10";
    const h = document.createElement("span");
    h.className = "eyebrow";
    h.textContent = "Çıktı";
    topRow.appendChild(h);
    if (data.zip) {
      const a = document.createElement("a");
      a.className = "btn btn-primary btn-xs";
      a.href = data.zip.download_url;
      a.textContent = `Tümünü ZIP İndir (${data.zip.size_human})`;
      topRow.appendChild(a);
    }
    box.appendChild(topRow);

    if (data.files && data.files.length) {
      data.files.forEach((f) => {
        const item = document.createElement("div");
        item.className = "output-item";
        const left = document.createElement("div");
        const nm = document.createElement("strong");
        nm.textContent = f.name;
        const sub = document.createElement("div");
        sub.className = "muted mono";
        sub.textContent = `${f.size_human} · ${f.path}`;
        left.appendChild(nm);
        left.appendChild(sub);

        const right = document.createElement("div");
        right.className = "row";
        const lowName = f.name.toLowerCase();
        if (lowName.endsWith(".pdf")) {
          const openBtn = document.createElement("button");
          openBtn.type = "button";
          openBtn.className = "btn btn-xs";
          openBtn.textContent = "PDF Editörde Aç";
          openBtn.addEventListener("click", () => window.sscApi.openPdfResultInStudio(f.download_url, f.name));
          right.appendChild(openBtn);
        } else if (/\.(docx|md|markdown|txt|csv|tsv|json|yaml|yml|toml|html|htm|xml|xlsx)$/.test(lowName)) {
          const openBtn = document.createElement("button");
          openBtn.type = "button";
          openBtn.className = "btn btn-xs";
          openBtn.textContent = "Editörde Aç";
          openBtn.addEventListener("click", () => window.sscApi.openPdfResultInStudio(f.download_url, f.name));
          right.appendChild(openBtn);
        }
        const locBtn = document.createElement("button");
        locBtn.type = "button";
        locBtn.className = "btn btn-xs btn-ghost";
        locBtn.textContent = "Klasör";
        locBtn.addEventListener("click", () => {
          const fd = new FormData();
          fd.append("path", f.path);
          window.sscApi.apiFetch("/api/tools/open-outputs", { method: "POST", body: fd });
        });
        const dl = document.createElement("a");
        dl.className = "btn btn-primary btn-xs";
        dl.href = f.download_url;
        dl.textContent = "İndir";
        right.appendChild(locBtn);
        right.appendChild(dl);
        item.appendChild(left);
        item.appendChild(right);
        box.appendChild(item);
      });
    }

    if (data.text) {
      const btnRow = document.createElement("div");
      btnRow.className = "row mt-10";
      const cp = document.createElement("button");
      cp.type = "button";
      cp.className = "btn btn-xs";
      cp.textContent = "Metni Kopyala";
      cp.addEventListener("click", () => {
        navigator.clipboard.writeText(data.text);
        window.sscApi.toast("Panoya kopyalandı", "success");
      });
      const ed = document.createElement("button");
      ed.type = "button";
      ed.className = "btn btn-xs btn-primary";
      ed.textContent = "Belge Editöründe Aç";
      ed.addEventListener("click", () => window.sscApi.openTextInEditor("Cikarilan_Metin.txt", data.text));
      btnRow.appendChild(cp);
      btnRow.appendChild(ed);
      box.appendChild(btnRow);

      const pre = document.createElement("pre");
      pre.className = "code-out";
      pre.textContent = data.text;
      box.appendChild(pre);
    }

    const meta = data.info || data.infos || data.result || data.results;
    if (meta && !data.text) {
      const pre = document.createElement("pre");
      pre.className = "code-out";
      pre.textContent = JSON.stringify(meta, null, 2);
      box.appendChild(pre);
    }
  }

  async function runBusy(btn, errId, fn) {
    const old = btn.textContent;
    setError(errId, "");
    btn.disabled = true;
    btn.textContent = "İşleniyor…";
    try {
      await fn();
    } catch (err) {
      const msg = err.message || String(err);
      setError(errId, msg);
      window.sscApi.toast(msg, "error");
    } finally {
      btn.disabled = false;
      btn.textContent = old;
    }
  }

  window.sscWorkbenchInit = function (sessionInfo) {
    const fb = $("wbFfmpegBadge");
    if (fb) {
      fb.textContent = sessionInfo.ffmpeg ? "FFmpeg hazır" : "FFmpeg yok";
      fb.className = "status-inline " + (sessionInfo.ffmpeg ? "clean" : "medium");
    }
    const rc = $("wbRecipeCards");
    if (rc && sessionInfo.recipes) {
      rc.replaceChildren();
      const entries = Object.entries(sessionInfo.recipes);
      entries.forEach(([id, info], i) => {
        const row = document.createElement("button");
        row.type = "button";
        row.className = "rcp-row" + (i === 0 ? " selected" : "");
        const left = document.createElement("div");
        const h = document.createElement("strong");
        h.textContent = info.name;
        const p = document.createElement("p");
        p.textContent = info.description;
        left.appendChild(h);
        left.appendChild(p);
        const rid = document.createElement("span");
        rid.className = "rcp-id";
        rid.textContent = id;
        row.appendChild(left);
        row.appendChild(rid);
        row.addEventListener("click", () => {
          rc.querySelectorAll(".rcp-row").forEach((r) => r.classList.remove("selected"));
          row.classList.add("selected");
          $("wbRcpId").value = id;
        });
        rc.appendChild(row);
      });
    }
  };

  // Sidebar navigation
  document.querySelectorAll(".wb-nav").forEach((btn) => {
    btn.addEventListener("click", () => {
      document.querySelectorAll(".wb-nav").forEach((b) => b.classList.remove("active"));
      document.querySelectorAll(".wb-panel").forEach((p) => p.classList.remove("active"));
      btn.classList.add("active");
      $("wb-" + btn.dataset.wb).classList.add("active");
    });
  });

  setupTabs("wbPdfPills");
  setupTabs("wbImgPills");
  setupTabs("wbMediaPills");
  setupTabs("wbArcPills");
  setupTabs("wbFolderPills", (val) => {
    ["rename", "duplicates", "organize"].forEach((k) => $("wbFSub-" + k).classList.toggle("hidden", k !== val));
  });

  bindDrop("wbPdfFiles", "wbPdfFilesList", { multiple: true, reorderable: true });
  bindDrop("wbImgFiles", "wbImgFilesList", { multiple: true, reorderable: true });
  bindDrop("wbOcrFile", "wbOcrFileList", { multiple: false, reorderable: false });
  bindDrop("wbMediaFile", "wbMediaFileList", { multiple: false, reorderable: false });
  bindDrop("wbDataFile", "wbDataFileList", { multiple: false, reorderable: false });
  bindDrop("wbArcFiles", "wbArcFilesList", { multiple: true, reorderable: true });
  bindDrop("wbRcpFiles", "wbRcpFilesList", { multiple: true, reorderable: true });

  $("btnWbOpenOutputs").addEventListener("click", () => {
    window.sscApi.apiFetch("/api/tools/open-outputs", { method: "POST", body: new FormData() });
  });

  // 1. PDF Batch (Preserves exact natural/manual queue order!)
  $("btnWbPdfRun").addEventListener("click", (ev) => runBusy(ev.currentTarget, "wbPdfError", async () => {
    const files = fileStore.wbPdfFiles || [];
    if (!files.length) throw new Error("En az bir dosya ekleyin.");
    const action = tabVal("wbPdfPills");
    if (action === "merge" && files.length < 2) throw new Error("Birleştirme için en az 2 PDF dosyası ekleyin.");
    const fd = new FormData();
    fd.append("action", action);
    files.forEach((f) => fd.append("files", f));
    fd.append("ranges", $("wbPdfRanges").value);
    fd.append("each_page", $("wbPdfEach").checked);
    fd.append("level", $("wbPdfLevel").value);
    fd.append("fmt", $("wbPdfFmt").value);
    fd.append("dpi", $("wbPdfDpi").value);
    fd.append("rotate", $("wbPdfRotate").value);
    fd.append("delete_pages", $("wbPdfDelete").value);
    fd.append("watermark", $("wbPdfWm").value);
    fd.append("page_numbers", $("wbPdfNums").checked);
    fd.append("password", $("wbPdfPass").value);
    fd.append("as_markdown", $("wbPdfMd").checked);
    const data = await window.sscApi.apiFetch("/api/tools/pdf", { method: "POST", body: fd });
    renderResult("wbPdfResult", data);
    window.sscApi.toast("PDF işlemi tamamlandı", "success");
  }));

  // 2. Image Studio
  $("btnWbImgRun").addEventListener("click", (ev) => runBusy(ev.currentTarget, "wbImgError", async () => {
    const files = fileStore.wbImgFiles || [];
    if (!files.length) throw new Error("En az bir görsel seçin.");
    const fd = new FormData();
    fd.append("action", tabVal("wbImgPills"));
    files.forEach((f) => fd.append("files", f));
    fd.append("target_format", $("wbImgFmt").value);
    fd.append("quality", $("wbImgQual").value);
    if ($("wbImgKb").value) fd.append("target_kb", $("wbImgKb").value);
    if ($("wbImgW").value) fd.append("width", $("wbImgW").value);
    if ($("wbImgH").value) fd.append("height", $("wbImgH").value);
    if ($("wbImgScale").value) fd.append("scale_percent", $("wbImgScale").value);
    fd.append("rotate", $("wbImgRot").value);
    fd.append("watermark", $("wbImgWm").value);
    fd.append("direction", $("wbImgDir").value);
    fd.append("strip_exif", $("wbImgExif").checked);
    fd.append("grayscale", $("wbImgGray").checked);
    fd.append("flip_horizontal", $("wbImgFlipH").checked);
    fd.append("flip_vertical", $("wbImgFlipV").checked);
    const data = await window.sscApi.apiFetch("/api/tools/image", { method: "POST", body: fd });
    renderResult("wbImgResult", data);
    window.sscApi.toast("Görseller işlendi", "success");
  }));

  // 3. OCR
  $("btnWbOcrRun").addEventListener("click", (ev) => runBusy(ev.currentTarget, "wbOcrError", async () => {
    const files = fileStore.wbOcrFile || [];
    if (!files.length) throw new Error("Bir görsel veya PDF seçin.");
    const fd = new FormData();
    fd.append("file", files[0]);
    fd.append("dpi", $("wbOcrDpi").value);
    const data = await window.sscApi.apiFetch("/api/tools/ocr", { method: "POST", body: fd });
    renderResult("wbOcrResult", data);
    window.sscApi.toast("OCR tamamlandı", "success");
  }));

  // 4. Media
  $("btnWbMediaRun").addEventListener("click", (ev) => runBusy(ev.currentTarget, "wbMediaError", async () => {
    const files = fileStore.wbMediaFile || [];
    if (!files.length) throw new Error("Ses veya video dosyası seçin.");
    const fd = new FormData();
    fd.append("action", tabVal("wbMediaPills"));
    fd.append("file", files[0]);
    fd.append("target_format", $("wbMedFmt").value);
    fd.append("crf", $("wbMedCrf").value);
    if ($("wbMedH").value) fd.append("max_height", $("wbMedH").value);
    fd.append("start", $("wbMedStart").value);
    fd.append("end", $("wbMedEnd").value);
    fd.append("duration", $("wbMedDur").value);
    fd.append("bitrate", $("wbMedBr").value);
    fd.append("fps", $("wbMedFps").value);
    fd.append("gif_width", $("wbMedGifW").value);
    fd.append("mute", $("wbMedMute").checked);
    fd.append("normalize", $("wbMedNorm").checked);
    const data = await window.sscApi.apiFetch("/api/tools/media", { method: "POST", body: fd });
    renderResult("wbMediaResult", data);
    window.sscApi.toast("Medya işlendi", "success");
  }));

  // 5. Data & Document Converter
  $("btnWbDataRun").addEventListener("click", (ev) => runBusy(ev.currentTarget, "wbDataError", async () => {
    const files = fileStore.wbDataFile || [];
    if (!files.length) throw new Error("Dönüştürülecek dosya seçin.");
    const fd = new FormData();
    fd.append("file", files[0]);
    fd.append("target_format", $("wbDataFmt").value);
    const data = await window.sscApi.apiFetch("/api/tools/data", { method: "POST", body: fd });
    renderResult("wbDataResult", data);
    window.sscApi.toast("Dönüştürme tamamlandı", "success");
  }));

  // 6. Archive
  $("btnWbArcRun").addEventListener("click", (ev) => runBusy(ev.currentTarget, "wbArcError", async () => {
    const files = fileStore.wbArcFiles || [];
    if (!files.length) throw new Error("Dosya seçin.");
    const fd = new FormData();
    fd.append("action", tabVal("wbArcPills"));
    files.forEach((f) => fd.append("files", f));
    fd.append("fmt", $("wbArcFmt").value);
    fd.append("password", $("wbArcPass").value);
    const data = await window.sscApi.apiFetch("/api/tools/archive", { method: "POST", body: fd });
    renderResult("wbArcResult", data);
    window.sscApi.toast("Arşiv işlemi tamamlandı", "success");
  }));

  // 7. Folder Tools
  $("btnWbPickFolder").addEventListener("click", async () => {
    const r = await window.sscApi.apiFetch("/api/tools/pick-folder", { method: "POST" });
    if (r.folder) $("wbFolderPath").value = r.folder;
  });

  async function doRename(dryRun) {
    setError("wbFolderError", "");
    const folder = $("wbFolderPath").value.trim();
    if (!folder) { setError("wbFolderError", "Önce hedef klasörü seçin."); return; }
    try {
      const data = await window.sscApi.apiJson("/api/tools/folder/rename", "POST", {
        folder, dry_run: dryRun, prefix: $("wbRenPrefix").value, suffix: $("wbRenSuffix").value,
        find: $("wbRenFind").value, replace: $("wbRenRep").value, use_regex: $("wbRenRegex").checked,
        add_numbering: $("wbRenNum").checked, add_date: $("wbRenDate").checked, lowercase: $("wbRenLow").checked,
        extension_filter: $("wbRenExt").value || null,
      });
      const box = $("wbFolderResult");
      box.replaceChildren();
      box.classList.remove("hidden");
      const title = document.createElement("strong");
      title.textContent = `${dryRun ? "Önizleme" : "Uygulandı"}: ${data.result.count} dosya`;
      box.appendChild(title);
      if (data.result.changes.length) {
        const tbl = document.createElement("table");
        tbl.className = "preview-tbl";
        data.result.changes.forEach((c) => {
          const tr = document.createElement("tr");
          const td1 = document.createElement("td"); td1.textContent = c.old_name;
          const td2 = document.createElement("td"); td2.textContent = "→";
          const td3 = document.createElement("td"); td3.textContent = c.new_name;
          tr.appendChild(td1); tr.appendChild(td2); tr.appendChild(td3);
          tbl.appendChild(tr);
        });
        box.appendChild(tbl);
      }
      window.sscApi.toast(dryRun ? "Önizleme hazır" : "Yeniden adlandırıldı", "success");
    } catch (e) { setError("wbFolderError", e.message); window.sscApi.toast(e.message, "error"); }
  }
  $("btnWbRenPreview").addEventListener("click", () => doRename(true));
  $("btnWbRenApply").addEventListener("click", () => doRename(false));

  $("btnWbDupScan").addEventListener("click", async () => {
    setError("wbFolderError", "");
    const folder = $("wbFolderPath").value.trim();
    if (!folder) { setError("wbFolderError", "Önce hedef klasörü seçin."); return; }
    try {
      const data = await window.sscApi.apiJson("/api/tools/folder/duplicates", "POST", { folder, recursive: $("wbDupRec").checked });
      const r = data.result;
      lastDupPaths = r.groups.flatMap((g) => g.duplicates);
      const box = $("wbFolderResult");
      box.replaceChildren();
      box.classList.remove("hidden");
      const head = document.createElement("div");
      head.className = "row between mb-10";
      const info = document.createElement("strong");
      info.className = "mono";
      info.textContent = `Taranan: ${r.scanned_files} · Kopya Grubu: ${r.duplicate_groups} · Kazanılabilir: ${(r.reclaimable_bytes / 1024 / 1024).toFixed(2)} MB`;
      head.appendChild(info);
      if (lastDupPaths.length) {
        const delBtn = document.createElement("button");
        delBtn.type = "button";
        delBtn.className = "btn btn-xs btn-danger-ghost";
        delBtn.textContent = `${lastDupPaths.length} Kopyayı Sil`;
        delBtn.addEventListener("click", async () => {
          const d = await window.sscApi.apiJson("/api/tools/folder/duplicates/delete", "POST", { paths: lastDupPaths });
          window.sscApi.toast(`${d.result.deleted_count} kopya silindi`, "success");
          $("btnWbDupScan").click();
        });
        head.appendChild(delBtn);
      }
      box.appendChild(head);
      r.groups.forEach((g) => {
        const div = document.createElement("div");
        div.className = "output-item";
        const col = document.createElement("div");
        const k = document.createElement("div");
        k.className = "status-inline clean";
        k.textContent = "Korunacak: " + g.keep;
        col.appendChild(k);
        g.duplicates.forEach((dp) => {
          const x = document.createElement("div");
          x.className = "muted mono";
          x.textContent = "Kopya: " + dp;
          col.appendChild(x);
        });
        div.appendChild(col);
        box.appendChild(div);
      });
    } catch (e) { setError("wbFolderError", e.message); window.sscApi.toast(e.message, "error"); }
  });

  async function doOrganize(dryRun) {
    setError("wbFolderError", "");
    const folder = $("wbFolderPath").value.trim();
    if (!folder) { setError("wbFolderError", "Önce hedef klasörü seçin."); return; }
    try {
      const data = await window.sscApi.apiJson("/api/tools/folder/organize", "POST", { folder, mode: $("wbOrgMode").value, dry_run: dryRun });
      const box = $("wbFolderResult");
      box.replaceChildren();
      box.classList.remove("hidden");
      const h = document.createElement("strong");
      h.textContent = `${dryRun ? "Önizleme" : "Düzenlendi"}: ${data.result.count} dosya`;
      box.appendChild(h);
      const tbl = document.createElement("table");
      tbl.className = "preview-tbl";
      data.result.moves.forEach((m) => {
        const tr = document.createElement("tr");
        const td1 = document.createElement("td"); td1.textContent = m.filename;
        const td2 = document.createElement("td"); td2.textContent = m.group;
        tr.appendChild(td1); tr.appendChild(td2);
        tbl.appendChild(tr);
      });
      box.appendChild(tbl);
    } catch (e) { setError("wbFolderError", e.message); window.sscApi.toast(e.message, "error"); }
  }
  $("btnWbOrgPreview").addEventListener("click", () => doOrganize(true));
  $("btnWbOrgApply").addEventListener("click", () => doOrganize(false));

  // 8. Hash, AES-256 & Diff
  $("btnWbHashRun").addEventListener("click", (ev) => runBusy(ev.currentTarget, "", async () => {
    const f = $("wbHashFile").files[0];
    if (!f) throw new Error("Dosya seçin.");
    const fd = new FormData();
    fd.append("file", f);
    fd.append("expected", $("wbHashExp").value);
    renderResult("wbHashResult", await window.sscApi.apiFetch("/api/tools/security/hash", { method: "POST", body: fd }));
  }));

  async function doCrypto(action, btn) {
    await runBusy(btn, "", async () => {
      const f = $("wbCryptoFile").files[0], p = $("wbCryptoPass").value;
      if (!f || !p) throw new Error("Dosya ve parola gereklidir.");
      const fd = new FormData();
      fd.append("action", action);
      fd.append("file", f);
      fd.append("password", p);
      renderResult("wbCryptoResult", await window.sscApi.apiFetch("/api/tools/security/crypto", { method: "POST", body: fd }));
      window.sscApi.toast(action === "encrypt" ? "Şifrelendi" : "Şifre çözüldü", "success");
    });
  }
  $("btnWbEnc").addEventListener("click", (ev) => doCrypto("encrypt", ev.currentTarget));
  $("btnWbDec").addEventListener("click", (ev) => doCrypto("decrypt", ev.currentTarget));

  $("btnWbDiffRun").addEventListener("click", (ev) => runBusy(ev.currentTarget, "", async () => {
    const a = $("wbDiffA").files[0], b = $("wbDiffB").files[0];
    if (!a || !b) throw new Error("Karşılaştırma için iki dosya seçin.");
    const fd = new FormData();
    fd.append("file_a", a);
    fd.append("file_b", b);
    const data = await window.sscApi.apiFetch("/api/tools/security/diff", { method: "POST", body: fd });
    renderResult("wbDiffResult", { text: data.result.diff || "Dosyalar birebir aynı." });
  }));

  // 9. Recipes
  $("btnWbRcpRun").addEventListener("click", (ev) => runBusy(ev.currentTarget, "wbRcpError", async () => {
    const files = fileStore.wbRcpFiles || [];
    if (!files.length) throw new Error("Dosya ekleyin.");
    const fd = new FormData();
    fd.append("recipe_id", $("wbRcpId").value);
    files.forEach((f) => fd.append("files", f));
    fd.append("max_width", $("wbRcpW").value);
    fd.append("watermark", $("wbRcpWm").value);
    renderResult("wbRcpResult", await window.sscApi.apiFetch("/api/tools/recipes", { method: "POST", body: fd }));
    window.sscApi.toast("İş akışı tamamlandı", "success");
  }));
})();
