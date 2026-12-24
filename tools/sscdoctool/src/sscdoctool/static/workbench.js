"use strict";

(function () {
  const $ = (id) => document.getElementById(id);
  const fileStore = {};
  let lastDupPaths = [];

  function bindDrop(inputId, listId) {
    const inp = $(inputId);
    const dz = document.querySelector(`.dropzone[data-drop="${inputId}"]`);
    if (!inp || !dz) return;
    const render = () => {
      const host = $(listId);
      host.replaceChildren();
      (fileStore[inputId] || []).forEach((f) => {
        const chip = document.createElement("span");
        chip.className = "file-chip";
        chip.textContent = `${f.name} (${(f.size / 1024).toFixed(1)} KB)`;
        host.appendChild(chip);
      });
    };
    inp.addEventListener("change", () => { fileStore[inputId] = Array.from(inp.files || []); render(); });
    dz.addEventListener("dragover", (e) => { e.preventDefault(); dz.classList.add("dragover"); });
    dz.addEventListener("dragleave", () => dz.classList.remove("dragover"));
    dz.addEventListener("drop", (e) => {
      e.preventDefault(); dz.classList.remove("dragover");
      fileStore[inputId] = Array.from(e.dataTransfer.files || []); render();
    });
  }

  function setupPills(containerId, onChange) {
    const el = $(containerId);
    if (!el) return;
    el.querySelectorAll(".pill-tab").forEach((btn) => {
      btn.addEventListener("click", () => {
        el.querySelectorAll(".pill-tab").forEach((b) => b.classList.remove("active"));
        btn.classList.add("active");
        if (onChange) onChange(btn.dataset.val);
      });
    });
  }

  function pillVal(containerId) {
    const active = document.querySelector(`#${containerId} .pill-tab.active`);
    return active ? active.dataset.val : "";
  }

  function renderResult(boxId, data) {
    const box = $(boxId);
    box.replaceChildren();
    box.classList.remove("hidden");

    const topRow = document.createElement("div");
    topRow.className = "row between";
    const h = document.createElement("strong");
    h.textContent = "Sonuç";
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
        const nm = document.createElement("strong"); nm.textContent = f.name;
        const sub = document.createElement("div"); sub.className = "muted"; sub.textContent = `${f.size_human} — ${f.path}`;
        left.appendChild(nm); left.appendChild(sub);

        const right = document.createElement("div"); right.className = "row";
        const lowName = f.name.toLowerCase();
        if (lowName.endsWith(".pdf")) {
          const openBtn = document.createElement("button");
          openBtn.className = "btn btn-xs";
          openBtn.textContent = "PDF Editörde Aç";
          openBtn.addEventListener("click", () => window.sscApi.openPdfResultInStudio(f.download_url, f.name));
          right.appendChild(openBtn);
        } else if (/\.(docx|md|markdown|txt|csv|tsv|json|yaml|yml|toml|html|htm|xml|xlsx)$/.test(lowName)) {
          const openBtn = document.createElement("button");
          openBtn.className = "btn btn-xs";
          openBtn.textContent = "Editörde Aç";
          openBtn.addEventListener("click", () => window.sscApi.openPdfResultInStudio(f.download_url, f.name));
          right.appendChild(openBtn);
        }
        const locBtn = document.createElement("button");
        locBtn.className = "btn btn-xs";
        locBtn.textContent = "Klasörü Aç";
        locBtn.addEventListener("click", () => {
          const fd = new FormData(); fd.append("path", f.path);
          window.sscApi.apiFetch("/api/tools/open-outputs", { method: "POST", body: fd });
        });
        const dl = document.createElement("a");
        dl.className = "btn btn-primary btn-xs";
        dl.href = f.download_url;
        dl.textContent = "İndir";
        right.appendChild(locBtn); right.appendChild(dl);
        item.appendChild(left); item.appendChild(right);
        box.appendChild(item);
      });
    }

    if (data.text) {
      const btnRow = document.createElement("div"); btnRow.className = "row mt-10";
      const cp = document.createElement("button"); cp.className = "btn btn-xs"; cp.textContent = "Metni Kopyala";
      cp.addEventListener("click", () => { navigator.clipboard.writeText(data.text); window.sscApi.toast("Panoya kopyalandı", "success"); });
      const ed = document.createElement("button"); ed.className = "btn btn-xs btn-primary"; ed.textContent = "Belge Editöründe Aç";
      ed.addEventListener("click", () => window.sscApi.openTextInEditor("Cikarilan_Metin.txt", data.text));
      btnRow.appendChild(cp); btnRow.appendChild(ed); box.appendChild(btnRow);

      const pre = document.createElement("pre"); pre.className = "code-out"; pre.textContent = data.text;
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

  async function runBusy(btn, fn) {
    const old = btn.textContent;
    btn.disabled = true; btn.textContent = "İşleniyor…";
    try { await fn(); }
    catch (err) { window.sscApi.toast(err.message || String(err), "error"); }
    finally { btn.disabled = false; btn.textContent = old; }
  }

  window.sscWorkbenchInit = function (sessionInfo) {
    const fb = $("wbFfmpegBadge");
    if (fb) {
      fb.textContent = sessionInfo.ffmpeg ? "FFmpeg Hazır" : "FFmpeg Yok";
      fb.className = "status-pill " + (sessionInfo.ffmpeg ? "clean" : "medium");
    }
    const rc = $("wbRecipeCards");
    if (rc && sessionInfo.recipes) {
      rc.replaceChildren();
      Object.entries(sessionInfo.recipes).forEach(([id, info]) => {
        const card = document.createElement("div"); card.className = "rcp-card";
        const b = document.createElement("span"); b.className = "status-pill"; b.textContent = id;
        const h = document.createElement("h4"); h.textContent = info.name;
        const p = document.createElement("p"); p.className = "muted"; p.textContent = info.description;
        card.appendChild(b); card.appendChild(h); card.appendChild(p);
        card.addEventListener("click", () => { $("wbRcpId").value = id; window.sscApi.toast("Reçete seçildi: " + info.name); });
        rc.appendChild(card);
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

  setupPills("wbPdfPills");
  setupPills("wbImgPills");
  setupPills("wbMediaPills");
  setupPills("wbArcPills");
  setupPills("wbFolderPills", (val) => {
    ["rename", "duplicates", "organize"].forEach((k) => $("wbFSub-" + k).classList.toggle("hidden", k !== val));
  });

  [
    ["wbPdfFiles", "wbPdfFilesList"], ["wbImgFiles", "wbImgFilesList"], ["wbOcrFile", "wbOcrFileList"],
    ["wbMediaFile", "wbMediaFileList"], ["wbDataFile", "wbDataFileList"], ["wbArcFiles", "wbArcFilesList"],
    ["wbRcpFiles", "wbRcpFilesList"],
  ].forEach(([a, b]) => bindDrop(a, b));

  $("btnWbOpenOutputs").addEventListener("click", () => {
    window.sscApi.apiFetch("/api/tools/open-outputs", { method: "POST", body: new FormData() });
  });

  // 1. PDF Batch
  $("btnWbPdfRun").addEventListener("click", (ev) => runBusy(ev.currentTarget, async () => {
    const files = fileStore.wbPdfFiles || [];
    if (!files.length) throw new Error("En az bir dosya seçin.");
    const fd = new FormData();
    fd.append("action", pillVal("wbPdfPills"));
    files.forEach((f) => fd.append("files", f));
    fd.append("ranges", $("wbPdfRanges").value); fd.append("each_page", $("wbPdfEach").checked);
    fd.append("level", $("wbPdfLevel").value); fd.append("fmt", $("wbPdfFmt").value);
    fd.append("dpi", $("wbPdfDpi").value); fd.append("rotate", $("wbPdfRotate").value);
    fd.append("delete_pages", $("wbPdfDelete").value); fd.append("watermark", $("wbPdfWm").value);
    fd.append("page_numbers", $("wbPdfNums").checked); fd.append("password", $("wbPdfPass").value);
    fd.append("as_markdown", $("wbPdfMd").checked);
    const data = await window.sscApi.apiFetch("/api/tools/pdf", { method: "POST", body: fd });
    renderResult("wbPdfResult", data);
    window.sscApi.toast("PDF işlemi tamamlandı!", "success");
  }));

  // 2. Image Studio
  $("btnWbImgRun").addEventListener("click", (ev) => runBusy(ev.currentTarget, async () => {
    const files = fileStore.wbImgFiles || [];
    if (!files.length) throw new Error("En az bir görsel seçin.");
    const fd = new FormData();
    fd.append("action", pillVal("wbImgPills"));
    files.forEach((f) => fd.append("files", f));
    fd.append("target_format", $("wbImgFmt").value); fd.append("quality", $("wbImgQual").value);
    if ($("wbImgKb").value) fd.append("target_kb", $("wbImgKb").value);
    if ($("wbImgW").value) fd.append("width", $("wbImgW").value);
    if ($("wbImgH").value) fd.append("height", $("wbImgH").value);
    if ($("wbImgScale").value) fd.append("scale_percent", $("wbImgScale").value);
    fd.append("rotate", $("wbImgRot").value); fd.append("watermark", $("wbImgWm").value);
    fd.append("direction", $("wbImgDir").value); fd.append("strip_exif", $("wbImgExif").checked);
    fd.append("grayscale", $("wbImgGray").checked); fd.append("flip_horizontal", $("wbImgFlipH").checked);
    fd.append("flip_vertical", $("wbImgFlipV").checked);
    const data = await window.sscApi.apiFetch("/api/tools/image", { method: "POST", body: fd });
    renderResult("wbImgResult", data);
    window.sscApi.toast("Görseller işlendi!", "success");
  }));

  // 3. OCR
  $("btnWbOcrRun").addEventListener("click", (ev) => runBusy(ev.currentTarget, async () => {
    const files = fileStore.wbOcrFile || [];
    if (!files.length) throw new Error("Bir görsel veya PDF seçin.");
    const fd = new FormData(); fd.append("file", files[0]); fd.append("dpi", $("wbOcrDpi").value);
    const data = await window.sscApi.apiFetch("/api/tools/ocr", { method: "POST", body: fd });
    renderResult("wbOcrResult", data);
    window.sscApi.toast("OCR tamamlandı!", "success");
  }));

  // 4. Media
  $("btnWbMediaRun").addEventListener("click", (ev) => runBusy(ev.currentTarget, async () => {
    const files = fileStore.wbMediaFile || [];
    if (!files.length) throw new Error("Ses veya video seçin.");
    const fd = new FormData();
    fd.append("action", pillVal("wbMediaPills")); fd.append("file", files[0]);
    fd.append("target_format", $("wbMedFmt").value); fd.append("crf", $("wbMedCrf").value);
    if ($("wbMedH").value) fd.append("max_height", $("wbMedH").value);
    fd.append("start", $("wbMedStart").value); fd.append("end", $("wbMedEnd").value);
    fd.append("duration", $("wbMedDur").value); fd.append("bitrate", $("wbMedBr").value);
    fd.append("fps", $("wbMedFps").value); fd.append("gif_width", $("wbMedGifW").value);
    fd.append("mute", $("wbMedMute").checked); fd.append("normalize", $("wbMedNorm").checked);
    const data = await window.sscApi.apiFetch("/api/tools/media", { method: "POST", body: fd });
    renderResult("wbMediaResult", data);
    window.sscApi.toast("Medya işlendi!", "success");
  }));

  // 5. Data & Document Converter
  $("btnWbDataRun").addEventListener("click", (ev) => runBusy(ev.currentTarget, async () => {
    const files = fileStore.wbDataFile || [];
    if (!files.length) throw new Error("Dönüştürülecek dosya seçin.");
    const fd = new FormData(); fd.append("file", files[0]); fd.append("target_format", $("wbDataFmt").value);
    const data = await window.sscApi.apiFetch("/api/tools/data", { method: "POST", body: fd });
    renderResult("wbDataResult", data);
    window.sscApi.toast("Dönüştürme tamamlandı!", "success");
  }));

  // 6. Archive
  $("btnWbArcRun").addEventListener("click", (ev) => runBusy(ev.currentTarget, async () => {
    const files = fileStore.wbArcFiles || [];
    if (!files.length) throw new Error("Dosya seçin.");
    const fd = new FormData(); fd.append("action", pillVal("wbArcPills"));
    files.forEach((f) => fd.append("files", f));
    fd.append("fmt", $("wbArcFmt").value); fd.append("password", $("wbArcPass").value);
    const data = await window.sscApi.apiFetch("/api/tools/archive", { method: "POST", body: fd });
    renderResult("wbArcResult", data);
    window.sscApi.toast("Arşiv işlemi tamamlandı!", "success");
  }));

  // 7. Folder Tools
  $("btnWbPickFolder").addEventListener("click", async () => {
    const r = await window.sscApi.apiFetch("/api/tools/pick-folder", { method: "POST" });
    if (r.folder) $("wbFolderPath").value = r.folder;
  });

  async function doRename(dryRun) {
    const folder = $("wbFolderPath").value.trim();
    if (!folder) return window.sscApi.toast("Önce klasör seçin.", "warning");
    try {
      const data = await window.sscApi.apiJson("/api/tools/folder/rename", "POST", {
        folder, dry_run: dryRun, prefix: $("wbRenPrefix").value, suffix: $("wbRenSuffix").value,
        find: $("wbRenFind").value, replace: $("wbRenRep").value, use_regex: $("wbRenRegex").checked,
        add_numbering: $("wbRenNum").checked, add_date: $("wbRenDate").checked, lowercase: $("wbRenLow").checked,
        extension_filter: $("wbRenExt").value || null,
      });
      const box = $("wbFolderResult"); box.replaceChildren(); box.classList.remove("hidden");
      const title = document.createElement("strong");
      title.textContent = `${dryRun ? "Önizleme" : "Uygulandı"}: ${data.result.count} dosya`;
      box.appendChild(title);
      if (data.result.changes.length) {
        const tbl = document.createElement("table"); tbl.className = "preview-tbl";
        data.result.changes.forEach((c) => {
          const tr = document.createElement("tr");
          const td1 = document.createElement("td"); td1.textContent = c.old_name;
          const td2 = document.createElement("td"); td2.textContent = "→";
          const td3 = document.createElement("td"); td3.textContent = c.new_name;
          tr.appendChild(td1); tr.appendChild(td2); tr.appendChild(td3); tbl.appendChild(tr);
        });
        box.appendChild(tbl);
      }
      window.sscApi.toast(dryRun ? "Önizleme hazır" : "Yeniden adlandırıldı!", "success");
    } catch (e) { window.sscApi.toast(e.message, "error"); }
  }
  $("btnWbRenPreview").addEventListener("click", () => doRename(true));
  $("btnWbRenApply").addEventListener("click", () => doRename(false));

  $("btnWbDupScan").addEventListener("click", async () => {
    const folder = $("wbFolderPath").value.trim();
    if (!folder) return window.sscApi.toast("Önce klasör seçin.", "warning");
    try {
      const data = await window.sscApi.apiJson("/api/tools/folder/duplicates", "POST", { folder, recursive: $("wbDupRec").checked });
      const r = data.result;
      lastDupPaths = r.groups.flatMap((g) => g.duplicates);
      const box = $("wbFolderResult"); box.replaceChildren(); box.classList.remove("hidden");
      const head = document.createElement("div"); head.className = "row between";
      const info = document.createElement("strong");
      info.textContent = `Taranan: ${r.scanned_files} | Kopya Grubu: ${r.duplicate_groups} | Kazanılabilir: ${(r.reclaimable_bytes / 1024 / 1024).toFixed(2)} MB`;
      head.appendChild(info);
      if (lastDupPaths.length) {
        const delBtn = document.createElement("button"); delBtn.className = "btn btn-xs btn-danger-ghost";
        delBtn.textContent = `${lastDupPaths.length} Kopyayı Temizle`;
        delBtn.addEventListener("click", async () => {
          const d = await window.sscApi.apiJson("/api/tools/folder/duplicates/delete", "POST", { paths: lastDupPaths });
          window.sscApi.toast(`${d.result.deleted_count} kopya silindi!`, "success");
          $("btnWbDupScan").click();
        });
        head.appendChild(delBtn);
      }
      box.appendChild(head);
      r.groups.forEach((g) => {
        const div = document.createElement("div"); div.className = "output-item";
        const col = document.createElement("div");
        const k = document.createElement("div"); k.className = "status-pill clean"; k.textContent = "Korunacak: " + g.keep;
        col.appendChild(k);
        g.duplicates.forEach((dp) => { const x = document.createElement("div"); x.className = "muted"; x.textContent = "Kopya: " + dp; col.appendChild(x); });
        div.appendChild(col); box.appendChild(div);
      });
    } catch (e) { window.sscApi.toast(e.message, "error"); }
  });

  async function doOrganize(dryRun) {
    const folder = $("wbFolderPath").value.trim();
    if (!folder) return window.sscApi.toast("Klasör seçin.", "warning");
    try {
      const data = await window.sscApi.apiJson("/api/tools/folder/organize", "POST", { folder, mode: $("wbOrgMode").value, dry_run: dryRun });
      const box = $("wbFolderResult"); box.replaceChildren(); box.classList.remove("hidden");
      const h = document.createElement("strong"); h.textContent = `${dryRun ? "Önizleme" : "Düzenlendi"}: ${data.result.count} dosya`;
      box.appendChild(h);
      const tbl = document.createElement("table"); tbl.className = "preview-tbl";
      data.result.moves.forEach((m) => {
        const tr = document.createElement("tr");
        const td1 = document.createElement("td"); td1.textContent = m.filename;
        const td2 = document.createElement("td"); td2.textContent = m.group;
        tr.appendChild(td1); tr.appendChild(td2); tbl.appendChild(tr);
      });
      box.appendChild(tbl);
    } catch (e) { window.sscApi.toast(e.message, "error"); }
  }
  $("btnWbOrgPreview").addEventListener("click", () => doOrganize(true));
  $("btnWbOrgApply").addEventListener("click", () => doOrganize(false));

  // 8. Hash, AES-256 & Diff
  $("btnWbHashRun").addEventListener("click", (ev) => runBusy(ev.currentTarget, async () => {
    const f = $("wbHashFile").files[0]; if (!f) throw new Error("Dosya seçin.");
    const fd = new FormData(); fd.append("file", f); fd.append("expected", $("wbHashExp").value);
    renderResult("wbHashResult", await window.sscApi.apiFetch("/api/tools/security/hash", { method: "POST", body: fd }));
  }));

  async function doCrypto(action, btn) {
    await runBusy(btn, async () => {
      const f = $("wbCryptoFile").files[0], p = $("wbCryptoPass").value;
      if (!f || !p) throw new Error("Dosya ve parola gereklidir.");
      const fd = new FormData(); fd.append("action", action); fd.append("file", f); fd.append("password", p);
      renderResult("wbCryptoResult", await window.sscApi.apiFetch("/api/tools/security/crypto", { method: "POST", body: fd }));
      window.sscApi.toast(action === "encrypt" ? "Şifrelendi!" : "Şifre çözüldü!", "success");
    });
  }
  $("btnWbEnc").addEventListener("click", (ev) => doCrypto("encrypt", ev.currentTarget));
  $("btnWbDec").addEventListener("click", (ev) => doCrypto("decrypt", ev.currentTarget));

  $("btnWbDiffRun").addEventListener("click", (ev) => runBusy(ev.currentTarget, async () => {
    const a = $("wbDiffA").files[0], b = $("wbDiffB").files[0];
    if (!a || !b) throw new Error("İki dosya seçin.");
    const fd = new FormData(); fd.append("file_a", a); fd.append("file_b", b);
    const data = await window.sscApi.apiFetch("/api/tools/security/diff", { method: "POST", body: fd });
    renderResult("wbDiffResult", { text: data.result.diff || "Dosyalar birebir aynı." });
  }));

  // 9. Recipes
  $("btnWbRcpRun").addEventListener("click", (ev) => runBusy(ev.currentTarget, async () => {
    const files = fileStore.wbRcpFiles || []; if (!files.length) throw new Error("Dosya seçin.");
    const fd = new FormData(); fd.append("recipe_id", $("wbRcpId").value);
    files.forEach((f) => fd.append("files", f));
    fd.append("max_width", $("wbRcpW").value); fd.append("watermark", $("wbRcpWm").value);
    renderResult("wbRcpResult", await window.sscApi.apiFetch("/api/tools/recipes", { method: "POST", body: fd }));
    window.sscApi.toast("Reçete tamamlandı!", "success");
  }));
})();
