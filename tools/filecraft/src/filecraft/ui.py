"""Modern single-page desktop Web UI for FileCraft."""

from __future__ import annotations

from mytools_common.ui_theme import SHARED_BASE_CSS


def render_filecraft_html() -> str:
    return f"""<!doctype html>
<html lang="tr">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>FileCraft — Hepsi Bir Arada Dosya İşleyici</title>
<style>
{SHARED_BASE_CSS}
.shell {{ display: grid; grid-template-columns: 248px 1fr; height: 100vh; overflow: hidden; }}
.sidebar {{
  background: var(--bg-elev); border-right: 1px solid var(--border);
  display: flex; flex-direction: column; padding: 18px 12px; gap: 6px; overflow-y: auto;
}}
.brand {{ display: flex; align-items: center; gap: 10px; padding: 4px 10px 16px; border-bottom: 1px solid var(--border); margin-bottom: 8px; }}
.brand-icon {{
  width: 34px; height: 34px; border-radius: 10px;
  background: linear-gradient(135deg, #6366f1, #22d3ee);
  display: grid; place-items: center; font-weight: 800; color: #fff; font-size: 16px;
}}
.brand h1 {{ margin: 0; font-size: 16px; letter-spacing: -0.02em; }}
.brand span {{ font-size: 11px; color: var(--text-muted); display: block; }}
.nav-item {{
  display: flex; align-items: center; gap: 10px; padding: 10px 12px;
  border-radius: var(--radius-sm); cursor: pointer; color: var(--text-muted);
  font-weight: 600; font-size: 13.5px; border: 1px solid transparent; transition: all 0.14s;
  background: transparent; text-align: left; width: 100%;
}}
.nav-item:hover {{ background: var(--bg-hover); color: var(--text); }}
.nav-item.active {{ background: var(--accent-soft); color: var(--accent-hover); border-color: rgba(99,102,241,0.3); }}
.sidebar-footer {{ margin-top: auto; padding-top: 12px; border-top: 1px solid var(--border); display: flex; gap: 8px; }}

.main {{ display: flex; flex-direction: column; height: 100vh; overflow: hidden; }}
.topbar {{
  padding: 14px 24px; border-bottom: 1px solid var(--border);
  display: flex; align-items: center; justify-content: space-between; background: var(--bg-elev);
}}
.topbar h2 {{ margin: 0; font-size: 18px; }}
.topbar p {{ margin: 2px 0 0; font-size: 12.5px; color: var(--text-muted); }}
.content {{ flex: 1; overflow-y: auto; padding: 22px 24px 40px; }}
.panel {{ display: none; max-width: 1040px; margin: 0 auto; }}
.panel.active {{ display: block; }}

.grid-2 {{ display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 14px; }}
.grid-3 {{ display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 14px; }}
.row {{ display: flex; gap: 10px; align-items: center; flex-wrap: wrap; }}
.mt-12 {{ margin-top: 12px; }}
.mt-16 {{ margin-top: 16px; }}

.file-list {{ margin-top: 10px; display: flex; flex-wrap: wrap; gap: 8px; }}
.file-chip {{
  display: inline-flex; align-items: center; gap: 6px; padding: 5px 10px;
  border-radius: 999px; background: var(--bg-hover); border: 1px solid var(--border);
  font-size: 12px; color: var(--text);
}}
.result-box {{
  margin-top: 18px; background: var(--bg-elev); border: 1px solid var(--border-strong);
  border-radius: var(--radius); padding: 16px; display: none;
}}
.result-box.show {{ display: block; }}
.output-item {{
  display: flex; align-items: center; justify-content: space-between; gap: 12px;
  padding: 10px 12px; border-radius: var(--radius-sm); background: var(--bg-card);
  border: 1px solid var(--border); margin-top: 8px;
}}
pre.code-out {{
  background: var(--bg-input); border: 1px solid var(--border); border-radius: var(--radius-sm);
  padding: 12px; overflow: auto; max-height: 360px; font-family: var(--mono);
  font-size: 12.5px; white-space: pre-wrap; margin: 10px 0 0;
}}
.check-row {{ display: flex; align-items: center; gap: 8px; font-size: 13px; cursor: pointer; }}
.check-row input {{ width: auto; }}
table.preview {{ width: 100%; border-collapse: collapse; margin-top: 10px; font-size: 12.5px; }}
table.preview th, table.preview td {{ border-bottom: 1px solid var(--border); padding: 7px 10px; text-align: left; }}
table.preview th {{ color: var(--text-muted); font-weight: 600; }}
.pill-tabs {{ display: flex; flex-wrap: wrap; gap: 6px; margin-bottom: 16px; }}
.pill-tab {{
  padding: 7px 12px; border-radius: 999px; border: 1px solid var(--border);
  background: var(--bg-card); color: var(--text-muted); cursor: pointer; font-size: 12.5px; font-weight: 600;
}}
.pill-tab.active {{ background: var(--accent); border-color: var(--accent); color: #fff; }}
@media (max-width: 900px) {{
  .shell {{ grid-template-columns: 1fr; }}
  .sidebar {{ display: none; }}
  .grid-2, .grid-3 {{ grid-template-columns: 1fr; }}
}}
</style>
</head>
<body>
<div class="shell">
  <aside class="sidebar">
    <div class="brand">
      <div class="brand-icon">FC</div>
      <div><h1>FileCraft</h1><span>Hepsi Bir Arada Dosya İşleyici</span></div>
    </div>
    <button class="nav-item active" data-tab="pdf">📄 PDF Stüdyosu</button>
    <button class="nav-item" data-tab="image">🖼️ Görsel Stüdyosu</button>
    <button class="nav-item" data-tab="ocr">🔍 Çevrimdışı OCR</button>
    <button class="nav-item" data-tab="media">🎬 Ses &amp; Video (FFmpeg)</button>
    <button class="nav-item" data-tab="data">📊 Veri &amp; Belge Dönüştürücü</button>
    <button class="nav-item" data-tab="archive">📦 Arşiv (ZIP / TAR / 7Z)</button>
    <button class="nav-item" data-tab="folder">🗂️ Klasör &amp; Kopya Avcısı</button>
    <button class="nav-item" data-tab="security">🔐 Şifreleme, Hash &amp; Diff</button>
    <button class="nav-item" data-tab="recipes">⚡ Akıllı Reçeteler</button>
    <div class="sidebar-footer">
      <button class="btn btn-sm" style="flex:1" onclick="toggleTheme()">🌓 Tema</button>
      <button class="btn btn-sm" onclick="openOutputRoot()">📂 Çıktılar</button>
    </div>
  </aside>

  <main class="main">
    <header class="topbar">
      <div>
        <h2 id="pageTitle">PDF Stüdyosu</h2>
        <p id="pageSub">Tamamen yerel, sınırsız ve reklamsız dosya işleme araçları</p>
      </div>
      <div class="row">
        <span id="ffmpegBadge" class="badge">FFmpeg kontrol ediliyor...</span>
        <span class="badge">CLI: filecraft --help</span>
      </div>
    </header>

    <section class="content">
      <!-- 1. PDF STUDIO -->
      <div class="panel active" id="tab-pdf">
        <div class="card">
          <div class="pill-tabs" id="pdfActionTabs">
            <button class="pill-tab active" data-val="merge">Birleştir</button>
            <button class="pill-tab" data-val="split">Böl / Sayfa Çıkar</button>
            <button class="pill-tab" data-val="compress">Sıkıştır</button>
            <button class="pill-tab" data-val="to_images">PDF → Görsel</button>
            <button class="pill-tab" data-val="images_to_pdf">Görsel → PDF</button>
            <button class="pill-tab" data-val="extract_text">Metin / MD Çıkar</button>
            <button class="pill-tab" data-val="modify">Döndür / Sayfa Sil</button>
            <button class="pill-tab" data-val="watermark">Filigran &amp; Sayfa No</button>
            <button class="pill-tab" data-val="protect">Şifrele</button>
            <button class="pill-tab" data-val="unlock">Şifre Kaldır</button>
            <button class="pill-tab" data-val="strip_meta">Metadata Temizle</button>
            <button class="pill-tab" data-val="info">Bilgi</button>
          </div>
          <div class="dropzone" onclick="document.getElementById('pdfFiles').click()" data-input="pdfFiles">
            <strong>PDF (veya Görsel→PDF için görsel) dosyalarını buraya bırakın veya tıklayın</strong>
            <div style="color:var(--text-muted);font-size:12.5px;margin-top:4px">Çoklu seçim desteklenir</div>
            <input id="pdfFiles" type="file" multiple hidden>
          </div>
          <div class="file-list" id="pdfFileList"></div>

          <div class="grid-3 mt-16" id="pdfOptions">
            <div><label class="field-label">Sayfa Aralığı (ör. 1-3, 5, 8-end)</label><input id="pdfRanges" type="text" placeholder="Tümü"></div>
            <div><label class="field-label">Sıkıştırma Seviyesi</label>
              <select id="pdfLevel"><option value="low">Düşük (Yüksek Kalite)</option><option value="balanced" selected>Dengeli</option><option value="max">Maksimum Küçültme</option></select>
            </div>
            <div><label class="field-label">Görsel Format / DPI</label>
              <div class="row"><select id="pdfFmt" style="flex:1"><option value="png">PNG</option><option value="jpg">JPG</option><option value="webp">WebP</option></select><input id="pdfDpi" type="number" value="150" style="width:88px"></div>
            </div>
            <div><label class="field-label">Döndürme Açısı</label>
              <select id="pdfRotate"><option value="0">0°</option><option value="90">90°</option><option value="180">180°</option><option value="270">270°</option></select>
            </div>
            <div><label class="field-label">Silinecek Sayfalar</label><input id="pdfDelete" type="text" placeholder="Ör: 2, 4-6"></div>
            <div><label class="field-label">Filigran Metni</label><input id="pdfWatermark" type="text" placeholder="Ör: GİZLİ / TASLAK"></div>
            <div><label class="field-label">PDF Parolası (Şifrele / Aç)</label><input id="pdfPassword" type="password" placeholder="Parola"></div>
            <div class="row" style="align-items:flex-end;padding-bottom:6px">
              <label class="check-row"><input id="pdfEach" type="checkbox"> Her sayfayı ayrı PDF yap</label>
              <label class="check-row"><input id="pdfPageNums" type="checkbox"> Sayfa No ekle</label>
              <label class="check-row"><input id="pdfMd" type="checkbox"> Markdown</label>
            </div>
          </div>

          <div class="row mt-16">
            <button class="btn btn-primary" onclick="runPdf(this)">⚡ PDF İşlemini Çalıştır</button>
          </div>
          <div class="result-box" id="pdfResult"></div>
        </div>
      </div>

      <!-- 2. IMAGE STUDIO -->
      <div class="panel" id="tab-image">
        <div class="card">
          <div class="pill-tabs" id="imgActionTabs">
            <button class="pill-tab active" data-val="process">Dönüştür &amp; Optimize Et</button>
            <button class="pill-tab" data-val="collage">Kolaj / Birleştir</button>
            <button class="pill-tab" data-val="favicon">Favicon Paketi</button>
            <button class="pill-tab" data-val="info">EXIF &amp; Bilgi</button>
          </div>
          <div class="dropzone" onclick="document.getElementById('imgFiles').click()" data-input="imgFiles">
            <strong>Görselleri buraya bırakın (PNG, JPG, WebP, HEIC, BMP, TIFF...)</strong>
            <input id="imgFiles" type="file" multiple accept="image/*,.heic,.heif" hidden>
          </div>
          <div class="file-list" id="imgFileList"></div>

          <div class="grid-3 mt-16">
            <div><label class="field-label">Hedef Format</label>
              <select id="imgFmt"><option value="webp">WebP</option><option value="jpg">JPG</option><option value="png">PNG</option><option value="ico">ICO</option><option value="pdf">PDF</option><option value="tiff">TIFF</option></select>
            </div>
            <div><label class="field-label">Kalite (1-100)</label><input id="imgQuality" type="number" value="85" min="1" max="100"></div>
            <div><label class="field-label">Hedef Boyut (KB - isteğe bağlı)</label><input id="imgTargetKb" type="number" placeholder="Ör: 250"></div>
            <div><label class="field-label">Genişlik (px)</label><input id="imgWidth" type="number" placeholder="Otomatik"></div>
            <div><label class="field-label">Yükseklik (px)</label><input id="imgHeight" type="number" placeholder="Otomatik"></div>
            <div><label class="field-label">Yüzde Ölçek (%)</label><input id="imgScale" type="number" placeholder="Ör: 50"></div>
            <div><label class="field-label">Döndür</label>
              <select id="imgRotate"><option value="0">0°</option><option value="90">90°</option><option value="180">180°</option><option value="270">270°</option></select>
            </div>
            <div><label class="field-label">Filigran Metni</label><input id="imgWatermark" type="text" placeholder="Sağ alt köşe filigranı"></div>
            <div><label class="field-label">Kolaj Yönü</label>
              <select id="imgDir"><option value="vertical">Dikey</option><option value="horizontal">Yatay</option></select>
            </div>
          </div>
          <div class="row mt-12">
            <label class="check-row"><input id="imgStripExif" type="checkbox" checked> EXIF / GPS Konum Verisini Temizle</label>
            <label class="check-row"><input id="imgGray" type="checkbox"> Siyah-Beyaz</label>
            <label class="check-row"><input id="imgFlipH" type="checkbox"> Yatay Çevir</label>
            <label class="check-row"><input id="imgFlipV" type="checkbox"> Dikey Çevir</label>
          </div>
          <div class="row mt-16">
            <button class="btn btn-primary" onclick="runImage(this)">🖼️ Görselleri İşle</button>
          </div>
          <div class="result-box" id="imgResult"></div>
        </div>
      </div>

      <!-- 3. OCR -->
      <div class="panel" id="tab-ocr">
        <div class="card">
          <div class="dropzone" onclick="document.getElementById('ocrFile').click()" data-input="ocrFile">
            <strong>Görsel veya taranmış PDF bırakın (Çevrimdışı ONNX OCR)</strong>
            <input id="ocrFile" type="file" accept="image/*,.pdf" hidden>
          </div>
          <div class="file-list" id="ocrFileList"></div>
          <div class="row mt-16">
            <div style="width:160px"><label class="field-label">PDF Tarama DPI</label><input id="ocrDpi" type="number" value="200"></div>
            <button class="btn btn-primary" style="margin-top:18px" onclick="runOcr(this)">🔍 Metni Çıkar (OCR)</button>
          </div>
          <div class="result-box" id="ocrResult"></div>
        </div>
      </div>

      <!-- 4. MEDIA -->
      <div class="panel" id="tab-media">
        <div class="card">
          <div class="pill-tabs" id="mediaActionTabs">
            <button class="pill-tab active" data-val="video">Video Sıkıştır / Dönüştür</button>
            <button class="pill-tab" data-val="audio">Ses Çıkar / Dönüştür</button>
            <button class="pill-tab" data-val="trim">Kırp (Trim)</button>
            <button class="pill-tab" data-val="gif">Video → GIF</button>
            <button class="pill-tab" data-val="probe">Medya Bilgisi</button>
          </div>
          <div class="dropzone" onclick="document.getElementById('mediaFile').click()" data-input="mediaFile">
            <strong>Video veya ses dosyası seçin (MP4, MKV, MOV, WebM, MP3, WAV, M4A...)</strong>
            <input id="mediaFile" type="file" accept="video/*,audio/*" hidden>
          </div>
          <div class="file-list" id="mediaFileList"></div>

          <div class="grid-3 mt-16">
            <div><label class="field-label">Hedef Format</label>
              <select id="mediaFmt"><option value="mp4">MP4 (Video)</option><option value="webm">WebM (Video)</option><option value="mkv">MKV (Video)</option><option value="mp3">MP3 (Ses)</option><option value="wav">WAV (Ses)</option><option value="m4a">M4A (Ses)</option><option value="flac">FLAC (Ses)</option><option value="ogg">OGG (Ses)</option></select>
            </div>
            <div><label class="field-label">Video CRF Kalite (18=yüksek, 28=küçük)</label><input id="mediaCrf" type="number" value="24" min="14" max="38"></div>
            <div><label class="field-label">Maks. Çözünürlük (Yükseklik)</label>
              <select id="mediaHeight"><option value="">Orijinal</option><option value="1080">1080p</option><option value="720">720p</option><option value="480">480p</option></select>
            </div>
            <div><label class="field-label">Başlangıç (sn veya 00:00:10)</label><input id="mediaStart" type="text" value="0"></div>
            <div><label class="field-label">Bitiş (isteğe bağlı)</label><input id="mediaEnd" type="text" placeholder="Ör: 00:01:30"></div>
            <div><label class="field-label">Süre (isteğe bağlı, sn)</label><input id="mediaDur" type="text" placeholder="Ör: 15"></div>
            <div><label class="field-label">Ses Bitrate</label>
              <select id="mediaBitrate"><option value="128k">128 kbps</option><option value="192k" selected>192 kbps</option><option value="320k">320 kbps</option></select>
            </div>
            <div><label class="field-label">GIF FPS / Genişlik</label>
              <div class="row"><input id="mediaFps" type="number" value="12" style="width:80px"><input id="mediaGifW" type="number" value="480" style="flex:1"></div>
            </div>
            <div class="row" style="align-items:flex-end;padding-bottom:6px">
              <label class="check-row"><input id="mediaMute" type="checkbox"> Sesi Kaldır</label>
              <label class="check-row"><input id="mediaNorm" type="checkbox"> Ses Seviyesi Dengele</label>
            </div>
          </div>
          <div class="row mt-16">
            <button class="btn btn-primary" onclick="runMedia(this)">🎬 Medyayı İşle</button>
          </div>
          <div class="result-box" id="mediaResult"></div>
        </div>
      </div>

      <!-- 5. DATA & DOCUMENTS -->
      <div class="panel" id="tab-data">
        <div class="card">
          <div class="dropzone" onclick="document.getElementById('dataFile').click()" data-input="dataFile">
            <strong>CSV, JSON, XLSX, YAML, TOML, DOCX, Markdown veya TXT dosyası seçin</strong>
            <input id="dataFile" type="file" hidden>
          </div>
          <div class="file-list" id="dataFileList"></div>
          <div class="row mt-16">
            <div style="width:240px">
              <label class="field-label">Hedef Format</label>
              <select id="dataFmt">
                <option value="xlsx">Excel (.xlsx)</option>
                <option value="csv">CSV (.csv)</option>
                <option value="json">JSON (.json)</option>
                <option value="yaml">YAML (.yaml)</option>
                <option value="md">Markdown (.md)</option>
                <option value="html">HTML Rapor (.html)</option>
                <option value="txt">Düz Metin (.txt)</option>
                <option value="pdf">PDF Belge (.pdf)</option>
              </select>
            </div>
            <button class="btn btn-primary" style="margin-top:18px" onclick="runData(this)">🔄 Dönüştür</button>
          </div>
          <div class="result-box" id="dataResult"></div>
        </div>
      </div>

      <!-- 6. ARCHIVE -->
      <div class="panel" id="tab-archive">
        <div class="card">
          <div class="pill-tabs" id="arcActionTabs">
            <button class="pill-tab active" data-val="create">Arşiv Oluştur</button>
            <button class="pill-tab" data-val="list">İçeriği İncele</button>
            <button class="pill-tab" data-val="extract">Arşivi Çıkart</button>
          </div>
          <div class="dropzone" onclick="document.getElementById('arcFiles').click()" data-input="arcFiles">
            <strong>Arşivlenecek dosyaları veya açılacak arşivi bırakın (.zip, .tar.gz, .7z)</strong>
            <input id="arcFiles" type="file" multiple hidden>
          </div>
          <div class="file-list" id="arcFileList"></div>
          <div class="row mt-16">
            <div style="width:180px">
              <label class="field-label">Arşiv Formatı</label>
              <select id="arcFmt"><option value="zip">ZIP (.zip)</option><option value="tar.gz">TAR.GZ (.tar.gz)</option><option value="7z">7-Zip (.7z)</option></select>
            </div>
            <div style="width:220px"><label class="field-label">Parola (isteğe bağlı)</label><input id="arcPass" type="password"></div>
            <button class="btn btn-primary" style="margin-top:18px" onclick="runArchive(this)">📦 Çalıştır</button>
          </div>
          <div class="result-box" id="arcResult"></div>
        </div>
      </div>

      <!-- 7. FOLDER TOOLS -->
      <div class="panel" id="tab-folder">
        <div class="card">
          <label class="field-label">Hedef Klasör Yolu</label>
          <div class="row">
            <input id="folderPath" type="text" placeholder="Ör: C:\\Users\\pc\\Downloads" style="flex:1">
            <button class="btn" onclick="browseFolder('folderPath')">📂 Klasör Seç</button>
          </div>

          <div class="pill-tabs mt-16" id="folderSubTabs">
            <button class="pill-tab active" data-val="rename">Toplu Yeniden Adlandır</button>
            <button class="pill-tab" data-val="duplicates">Kopya Dosya Avcısı</button>
            <button class="pill-tab" data-val="organize">Akıllı Klasör Düzenleyici</button>
          </div>

          <div id="fSub-rename">
            <div class="grid-3">
              <div><label class="field-label">Önek (Prefix)</label><input id="renPrefix" type="text"></div>
              <div><label class="field-label">Sonek (Suffix)</label><input id="renSuffix" type="text"></div>
              <div><label class="field-label">Uzantı Filtresi (ör. jpg,png)</label><input id="renExt" type="text"></div>
              <div><label class="field-label">Bul</label><input id="renFind" type="text"></div>
              <div><label class="field-label">Değiştir</label><input id="renReplace" type="text"></div>
              <div class="row" style="align-items:flex-end;padding-bottom:6px">
                <label class="check-row"><input id="renRegex" type="checkbox"> Regex</label>
                <label class="check-row"><input id="renNum" type="checkbox"> Numaralandır</label>
                <label class="check-row"><input id="renDate" type="checkbox"> Tarih</label>
                <label class="check-row"><input id="renLower" type="checkbox"> Küçük harf</label>
              </div>
            </div>
            <div class="row mt-16">
              <button class="btn" onclick="runRename(true)">👁️ Önizle (Dry-Run)</button>
              <button class="btn btn-primary" onclick="runRename(false)">✅ Uygula</button>
            </div>
          </div>

          <div id="fSub-duplicates" style="display:none">
            <div class="row">
              <label class="check-row"><input id="dupRec" type="checkbox" checked> Alt klasörleri tara</label>
              <button class="btn btn-primary" onclick="runDuplicates()">🔎 Kopyaları Tara (SHA-256)</button>
            </div>
          </div>

          <div id="fSub-organize" style="display:none">
            <div class="row">
              <div style="width:220px"><label class="field-label">Gruplama Kuralı</label>
                <select id="orgMode"><option value="category">Kategoriye Göre (Belgeler, Görseller...)</option><option value="date">Tarihe Göre (YYYY-AA)</option><option value="extension">Uzantıya Göre</option></select>
              </div>
              <button class="btn" style="margin-top:18px" onclick="runOrganize(true)">👁️ Önizle</button>
              <button class="btn btn-primary" style="margin-top:18px" onclick="runOrganize(false)">✅ Klasörü Düzenle</button>
            </div>
          </div>

          <div class="result-box" id="folderResult"></div>
        </div>
      </div>

      <!-- 8. SECURITY, HASH & DIFF -->
      <div class="panel" id="tab-security">
        <div class="grid-2">
          <div class="card">
            <h3 style="margin-top:0">🔑 Dosya Hash &amp; Doğrulama</h3>
            <input id="hashFile" type="file">
            <div class="mt-12"><label class="field-label">Karşılaştırılacak Hash (isteğe bağlı)</label><input id="hashExpected" type="text" placeholder="SHA-256 / MD5 yapıştır"></div>
            <button class="btn btn-primary mt-12" onclick="runHash(this)">Hesapla</button>
            <div class="result-box" id="hashResult"></div>
          </div>
          <div class="card">
            <h3 style="margin-top:0">🛡️ AES-256-GCM Dosya Şifreleme</h3>
            <input id="cryptoFile" type="file">
            <div class="mt-12"><label class="field-label">Parola</label><input id="cryptoPass" type="password"></div>
            <div class="row mt-12">
              <button class="btn btn-primary" onclick="runCrypto('encrypt', this)">🔒 Şifrele (.fcenc)</button>
              <button class="btn" onclick="runCrypto('decrypt', this)">🔓 Şifre Çöz</button>
            </div>
            <div class="result-box" id="cryptoResult"></div>
          </div>
        </div>
        <div class="card mt-16">
          <h3 style="margin-top:0">📝 İki Metin / Kod Dosyasını Karşılaştır (Diff)</h3>
          <div class="grid-2">
            <div><label class="field-label">1. Dosya (Eski)</label><input id="diffA" type="file"></div>
            <div><label class="field-label">2. Dosya (Yeni)</label><input id="diffB" type="file"></div>
          </div>
          <button class="btn btn-primary mt-12" onclick="runDiff(this)">Farkları Göster</button>
          <div class="result-box" id="diffResult"></div>
        </div>
      </div>

      <!-- 9. RECIPES -->
      <div class="panel" id="tab-recipes">
        <div class="card">
          <h3 style="margin-top:0">⚡ Çok Adımlı Hazır Reçeteler</h3>
          <div class="grid-3" id="recipeCards"></div>
          <div class="dropzone mt-16" onclick="document.getElementById('rcpFiles').click()" data-input="rcpFiles">
            <strong>Reçete uygulanacak dosyaları seçin veya bırakın</strong>
            <input id="rcpFiles" type="file" multiple hidden>
          </div>
          <div class="file-list" id="rcpFileList"></div>
          <div class="grid-3 mt-16">
            <div><label class="field-label">Seçili Reçete</label>
              <select id="rcpId"><option value="web-images">Web Görsel Optimizasyonu</option><option value="pdf-delivery">PDF Teslimat Paketi</option><option value="privacy-photos">Gizlilik Dostu Fotoğraf Paketi</option></select>
            </div>
            <div><label class="field-label">Maks. Genişlik (Görsel)</label><input id="rcpWidth" type="number" value="1920"></div>
            <div><label class="field-label">Filigran (PDF Reçetesi)</label><input id="rcpWatermark" type="text" placeholder="İsteğe bağlı"></div>
          </div>
          <button class="btn btn-primary mt-16" onclick="runRecipeUi(this)">⚡ Reçeteyi Çalıştır</button>
          <div class="result-box" id="rcpResult"></div>
        </div>
      </div>
    </section>
  </main>
</div>

<div class="toast-container" id="toasts"></div>

<script>
const TITLES = {{
  pdf: ["PDF Stüdyosu", "Birleştir, böl, sıkıştır, dönüştür, filigran ve şifreleme"],
  image: ["Görsel Stüdyosu", "Toplu dönüşüm, hedef boyut sıkıştırma, EXIF temizleme, kolaj ve favicon"],
  ocr: ["Çevrimdışı OCR", "Görsel ve taranmış PDF'lerden internet gerekmeden metin çıkarın"],
  media: ["Ses & Video (FFmpeg)", "Video sıkıştırma, ses çıkarma, kırpma ve yüksek kaliteli GIF"],
  data: ["Veri & Belge Dönüştürücü", "CSV, JSON, Excel, YAML, Markdown, HTML, DOCX ve PDF arası geçiş"],
  archive: ["Arşiv Stüdyosu", "ZIP, TAR.GZ ve 7Z oluşturma, inceleme ve güvenli çıkarma"],
  folder: ["Klasör & Kopya Avcısı", "Önizlemeli toplu yeniden adlandırma, SHA-256 kopya bulma ve otomatik düzenleme"],
  security: ["Güvenlik, Hash & Diff", "SHA-256 doğrulama, AES-256-GCM şifreleme ve dosya karşılaştırma"],
  recipes: ["Akıllı Reçeteler", "Tek tıkla çok adımlı toplu dosya iş akışları"],
}};

function toast(msg, type='info') {{
  const box = document.getElementById('toasts');
  const el = document.createElement('div');
  el.className = 'toast ' + type;
  el.textContent = msg;
  box.appendChild(el);
  setTimeout(() => el.remove(), 4200);
}}

function toggleTheme() {{ document.body.classList.toggle('light'); }}

async function openOutputRoot(path='') {{
  const fd = new FormData(); fd.append('path', path);
  await fetch('/api/open-folder', {{ method: 'POST', body: fd }});
}}

// Sidebar nav
document.querySelectorAll('.nav-item').forEach(btn => {{
  btn.addEventListener('click', () => {{
    document.querySelectorAll('.nav-item').forEach(b => b.classList.remove('active'));
    document.querySelectorAll('.panel').forEach(p => p.classList.remove('active'));
    btn.classList.add('active');
    const id = btn.dataset.tab;
    document.getElementById('tab-' + id).classList.add('active');
    document.getElementById('pageTitle').textContent = TITLES[id][0];
    document.getElementById('pageSub').textContent = TITLES[id][1];
  }});
}});

// Pill tab helper
function setupPills(containerId, onChange) {{
  const el = document.getElementById(containerId);
  if (!el) return;
  el.querySelectorAll('.pill-tab').forEach(btn => {{
    btn.addEventListener('click', () => {{
      el.querySelectorAll('.pill-tab').forEach(b => b.classList.remove('active'));
      btn.classList.add('active');
      if (onChange) onChange(btn.dataset.val);
    }});
  }});
}}
function getPillVal(containerId) {{
  return document.querySelector('#' + containerId + ' .pill-tab.active')?.dataset.val || '';
}}
setupPills('pdfActionTabs');
setupPills('imgActionTabs');
setupPills('mediaActionTabs');
setupPills('arcActionTabs');
setupPills('folderSubTabs', val => {{
  ['rename','duplicates','organize'].forEach(k => {{
    document.getElementById('fSub-' + k).style.display = k === val ? 'block' : 'none';
  }});
}});

// Drag-and-drop & file chips
const fileStore = {{}};
function bindDropzone(inputId, listId) {{
  const inp = document.getElementById(inputId);
  const dz = document.querySelector(`.dropzone[data-input="${{inputId}}"]`);
  const render = () => {{
    const list = document.getElementById(listId);
    const arr = fileStore[inputId] || [];
    list.innerHTML = arr.map((f, i) => `<span class="file-chip">${{escapeHtml(f.name)}} <span style="color:var(--text-muted)">(${{(f.size/1024).toFixed(1)}} KB)</span></span>`).join('');
  }};
  inp.addEventListener('change', () => {{ fileStore[inputId] = Array.from(inp.files); render(); }});
  dz.addEventListener('dragover', e => {{ e.preventDefault(); dz.classList.add('dragover'); }});
  dz.addEventListener('dragleave', () => dz.classList.remove('dragover'));
  dz.addEventListener('drop', e => {{
    e.preventDefault(); dz.classList.remove('dragover');
    fileStore[inputId] = Array.from(e.dataTransfer.files);
    render();
  }});
}}
[['pdfFiles','pdfFileList'],['imgFiles','imgFileList'],['ocrFile','ocrFileList'],
 ['mediaFile','mediaFileList'],['dataFile','dataFileList'],['arcFiles','arcFileList'],['rcpFiles','rcpFileList']
].forEach(([a,b]) => bindDropzone(a,b));

function escapeHtml(s) {{
  return String(s).replace(/[&<>"']/g, m => ({{'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}}[m]));
}}

function renderResult(boxId, data) {{
  const box = document.getElementById(boxId);
  box.classList.add('show');
  let html = '<div class="row" style="justify-content:space-between"><strong>Sonuç</strong>';
  if (data.zip) {{
    html += `<a class="btn btn-primary btn-sm" href="${{data.zip.download_url}}">📦 Tümünü ZIP İndir (${{data.zip.size_human}})</a>`;
  }}
  html += '</div>';
  if (data.files && data.files.length) {{
    html += data.files.map(f => `
      <div class="output-item">
        <div><strong>${{escapeHtml(f.name)}}</strong><div style="font-size:12px;color:var(--text-muted)">${{f.size_human}} — ${{escapeHtml(f.path)}}</div></div>
        <div class="row">
          <button class="btn btn-sm" onclick="openOutputRoot(${{JSON.stringify(f.path)}})">📂 Konumu Aç</button>
          <a class="btn btn-primary btn-sm" href="${{f.download_url}}">⬇️ İndir</a>
        </div>
      </div>`).join('');
  }}
  if (data.text) {{
    html += `<div class="row mt-12"><button class="btn btn-sm" onclick="navigator.clipboard.writeText(document.getElementById('${{boxId}}_txt').textContent);toast('Panoya kopyalandı','success')">📋 Metni Kopyala</button></div>`;
    html += `<pre class="code-out" id="${{boxId}}_txt">${{escapeHtml(data.text)}}</pre>`;
  }}
  const meta = data.info || data.infos || data.result || data.results;
  if (meta && !data.text) {{
    html += `<pre class="code-out">${{escapeHtml(JSON.stringify(meta, null, 2))}}</pre>`;
  }}
  box.innerHTML = html;
}}

async function withBusy(btn, fn) {{
  const orig = btn.innerHTML;
  btn.disabled = true; btn.innerHTML = '<span class="spinner"></span> İşleniyor...';
  try {{ await fn(); }} catch (err) {{ toast(err.message || String(err), 'error'); }}
  finally {{ btn.disabled = false; btn.innerHTML = orig; }}
}}

async function postForm(url, fd) {{
  const res = await fetch(url, {{ method: 'POST', body: fd }});
  const data = await res.json();
  if (!res.ok) throw new Error(data.detail || 'İşlem başarısız');
  return data;
}}

async function runPdf(btn) {{
  await withBusy(btn, async () => {{
    const files = fileStore['pdfFiles'] || [];
    if (!files.length) throw new Error('Lütfen en az bir dosya seçin.');
    const fd = new FormData();
    fd.append('action', getPillVal('pdfActionTabs'));
    files.forEach(f => fd.append('files', f));
    fd.append('ranges', document.getElementById('pdfRanges').value);
    fd.append('each_page', document.getElementById('pdfEach').checked);
    fd.append('level', document.getElementById('pdfLevel').value);
    fd.append('fmt', document.getElementById('pdfFmt').value);
    fd.append('dpi', document.getElementById('pdfDpi').value);
    fd.append('rotate', document.getElementById('pdfRotate').value);
    fd.append('delete_pages', document.getElementById('pdfDelete').value);
    fd.append('watermark', document.getElementById('pdfWatermark').value);
    fd.append('page_numbers', document.getElementById('pdfPageNums').checked);
    fd.append('password', document.getElementById('pdfPassword').value);
    fd.append('as_markdown', document.getElementById('pdfMd').checked);
    const data = await postForm('/api/pdf/run', fd);
    renderResult('pdfResult', data);
    toast('PDF işlemi tamamlandı!', 'success');
  }});
}}

async function runImage(btn) {{
  await withBusy(btn, async () => {{
    const files = fileStore['imgFiles'] || [];
    if (!files.length) throw new Error('Lütfen en az bir görsel seçin.');
    const fd = new FormData();
    fd.append('action', getPillVal('imgActionTabs'));
    files.forEach(f => fd.append('files', f));
    fd.append('target_format', document.getElementById('imgFmt').value);
    fd.append('quality', document.getElementById('imgQuality').value);
    if (document.getElementById('imgTargetKb').value) fd.append('target_kb', document.getElementById('imgTargetKb').value);
    if (document.getElementById('imgWidth').value) fd.append('width', document.getElementById('imgWidth').value);
    if (document.getElementById('imgHeight').value) fd.append('height', document.getElementById('imgHeight').value);
    if (document.getElementById('imgScale').value) fd.append('scale_percent', document.getElementById('imgScale').value);
    fd.append('rotate', document.getElementById('imgRotate').value);
    fd.append('watermark', document.getElementById('imgWatermark').value);
    fd.append('direction', document.getElementById('imgDir').value);
    fd.append('strip_exif', document.getElementById('imgStripExif').checked);
    fd.append('grayscale', document.getElementById('imgGray').checked);
    fd.append('flip_horizontal', document.getElementById('imgFlipH').checked);
    fd.append('flip_vertical', document.getElementById('imgFlipV').checked);
    const data = await postForm('/api/image/run', fd);
    renderResult('imgResult', data);
    toast('Görsel işlemi tamamlandı!', 'success');
  }});
}}

async function runOcr(btn) {{
  await withBusy(btn, async () => {{
    const files = fileStore['ocrFile'] || [];
    if (!files.length) throw new Error('Lütfen bir görsel veya PDF seçin.');
    const fd = new FormData();
    fd.append('file', files[0]);
    fd.append('dpi', document.getElementById('ocrDpi').value);
    const data = await postForm('/api/ocr/run', fd);
    renderResult('ocrResult', data);
    toast('OCR tamamlandı!', 'success');
  }});
}}

async function runMedia(btn) {{
  await withBusy(btn, async () => {{
    const files = fileStore['mediaFile'] || [];
    if (!files.length) throw new Error('Lütfen bir ses veya video dosyası seçin.');
    const fd = new FormData();
    fd.append('action', getPillVal('mediaActionTabs'));
    fd.append('file', files[0]);
    fd.append('target_format', document.getElementById('mediaFmt').value);
    fd.append('crf', document.getElementById('mediaCrf').value);
    if (document.getElementById('mediaHeight').value) fd.append('max_height', document.getElementById('mediaHeight').value);
    fd.append('start', document.getElementById('mediaStart').value);
    fd.append('end', document.getElementById('mediaEnd').value);
    fd.append('duration', document.getElementById('mediaDur').value);
    fd.append('bitrate', document.getElementById('mediaBitrate').value);
    fd.append('fps', document.getElementById('mediaFps').value);
    fd.append('gif_width', document.getElementById('mediaGifW').value);
    fd.append('mute', document.getElementById('mediaMute').checked);
    fd.append('normalize', document.getElementById('mediaNorm').checked);
    const data = await postForm('/api/media/run', fd);
    renderResult('mediaResult', data);
    toast('Medya işlemi tamamlandı!', 'success');
  }});
}}

async function runData(btn) {{
  await withBusy(btn, async () => {{
    const files = fileStore['dataFile'] || [];
    if (!files.length) throw new Error('Lütfen bir dosya seçin.');
    const fd = new FormData();
    fd.append('file', files[0]);
    fd.append('target_format', document.getElementById('dataFmt').value);
    const data = await postForm('/api/data/convert', fd);
    renderResult('dataResult', data);
    toast('Dönüşüm tamamlandı!', 'success');
  }});
}}

async function runArchive(btn) {{
  await withBusy(btn, async () => {{
    const files = fileStore['arcFiles'] || [];
    if (!files.length) throw new Error('Lütfen dosya seçin.');
    const fd = new FormData();
    fd.append('action', getPillVal('arcActionTabs'));
    files.forEach(f => fd.append('files', f));
    fd.append('fmt', document.getElementById('arcFmt').value);
    fd.append('password', document.getElementById('arcPass').value);
    const data = await postForm('/api/archive/run', fd);
    renderResult('arcResult', data);
    toast('Arşiv işlemi tamamlandı!', 'success');
  }});
}}

async function browseFolder(targetId) {{
  const res = await fetch('/api/pick-folder', {{ method: 'POST' }});
  const data = await res.json();
  if (data.folder) document.getElementById(targetId).value = data.folder;
}}

async function runRename(dryRun) {{
  const folder = document.getElementById('folderPath').value.trim();
  if (!folder) return toast('Lütfen önce klasör seçin.', 'warning');
  const res = await fetch('/api/folder/rename', {{
    method: 'POST', headers: {{'Content-Type':'application/json'}},
    body: JSON.stringify({{
      folder, dry_run: dryRun,
      prefix: document.getElementById('renPrefix').value,
      suffix: document.getElementById('renSuffix').value,
      find: document.getElementById('renFind').value,
      replace: document.getElementById('renReplace').value,
      use_regex: document.getElementById('renRegex').checked,
      add_numbering: document.getElementById('renNum').checked,
      add_date: document.getElementById('renDate').checked,
      lowercase: document.getElementById('renLower').checked,
      extension_filter: document.getElementById('renExt').value || null,
    }})
  }});
  const data = await res.json();
  if (!res.ok) return toast(data.detail || 'Hata', 'error');
  const box = document.getElementById('folderResult');
  box.classList.add('show');
  const rows = data.result.changes.map(c => `<tr><td>${{escapeHtml(c.old_name)}}</td><td>→</td><td><strong>${{escapeHtml(c.new_name)}}</strong></td></tr>`).join('');
  box.innerHTML = `<strong>${{dryRun ? 'Önizleme' : 'Uygulandı'}}: ${{data.result.count}} dosya etkilenecek</strong>` +
    (rows ? `<table class="preview"><thead><tr><th>Eski Ad</th><th></th><th>Yeni Ad</th></tr></thead><tbody>${{rows}}</tbody></table>` : '<p>Değişiklik yok.</p>');
  toast(dryRun ? 'Önizleme hazır' : 'Dosyalar yeniden adlandırıldı!', 'success');
}}

let lastDupPaths = [];
async function runDuplicates() {{
  const folder = document.getElementById('folderPath').value.trim();
  if (!folder) return toast('Lütfen önce klasör seçin.', 'warning');
  const res = await fetch('/api/folder/duplicates', {{
    method: 'POST', headers: {{'Content-Type':'application/json'}},
    body: JSON.stringify({{ folder, recursive: document.getElementById('dupRec').checked }})
  }});
  const data = await res.json();
  if (!res.ok) return toast(data.detail || 'Hata', 'error');
  const r = data.result;
  lastDupPaths = r.groups.flatMap(g => g.duplicates);
  const box = document.getElementById('folderResult');
  box.classList.add('show');
  let html = `<div class="row" style="justify-content:space-between">
    <strong>Taranan: ${{r.scanned_files}} | Kopya Grubu: ${{r.duplicate_groups}} | Kazanılabilir: ${{(r.reclaimable_bytes/1024/1024).toFixed(2)}} MB</strong>
    ${{lastDupPaths.length ? `<button class="btn btn-danger btn-sm" onclick="deleteAllDups()">🗑️ ${{lastDupPaths.length}} Kopyayı Temizle (Orijinali Koru)</button>` : ''}}
  </div>`;
  html += r.groups.map(g => `
    <div class="output-item" style="flex-direction:column;align-items:flex-start">
      <div class="badge badge-success">Korunacak: ${{escapeHtml(g.keep)}}</div>
      ${{g.duplicates.map(d => `<div style="font-size:12.5px;color:var(--danger)">Kopya: ${{escapeHtml(d)}}</div>`).join('')}}
    </div>`).join('') || '<p style="color:var(--success)">Kopya dosya bulunamadı!</p>';
  box.innerHTML = html;
}}

async function deleteAllDups() {{
  if (!lastDupPaths.length || !confirm(`${{lastDupPaths.length}} kopya dosya kalıcı olarak silinsin mi?`)) return;
  const res = await fetch('/api/folder/duplicates/delete', {{
    method: 'POST', headers: {{'Content-Type':'application/json'}},
    body: JSON.stringify({{ paths: lastDupPaths }})
  }});
  const data = await res.json();
  toast(`${{data.result.deleted_count}} kopya dosya silindi!`, 'success');
  runDuplicates();
}}

async function runOrganize(dryRun) {{
  const folder = document.getElementById('folderPath').value.trim();
  if (!folder) return toast('Lütfen klasör seçin.', 'warning');
  const res = await fetch('/api/folder/organize', {{
    method: 'POST', headers: {{'Content-Type':'application/json'}},
    body: JSON.stringify({{ folder, mode: document.getElementById('orgMode').value, dry_run: dryRun }})
  }});
  const data = await res.json();
  if (!res.ok) return toast(data.detail || 'Hata', 'error');
  const box = document.getElementById('folderResult');
  box.classList.add('show');
  const rows = data.result.moves.map(m => `<tr><td>${{escapeHtml(m.filename)}}</td><td><span class="badge">${{escapeHtml(m.group)}}</span></td></tr>`).join('');
  box.innerHTML = `<strong>${{dryRun ? 'Önizleme' : 'Düzenlendi'}}: ${{data.result.count}} dosya</strong>` +
    (rows ? `<table class="preview"><thead><tr><th>Dosya</th><th>Hedef Klasör</th></tr></thead><tbody>${{rows}}</tbody></table>` : '');
  toast(dryRun ? 'Önizleme hazır' : 'Klasör düzenlendi!', 'success');
}}

async function runHash(btn) {{
  await withBusy(btn, async () => {{
    const f = document.getElementById('hashFile').files[0];
    if (!f) throw new Error('Dosya seçin.');
    const fd = new FormData();
    fd.append('file', f);
    fd.append('expected', document.getElementById('hashExpected').value);
    const data = await postForm('/api/security/hash', fd);
    renderResult('hashResult', data);
  }});
}}

async function runCrypto(action, btn) {{
  await withBusy(btn, async () => {{
    const f = document.getElementById('cryptoFile').files[0];
    const p = document.getElementById('cryptoPass').value;
    if (!f || !p) throw new Error('Dosya ve parola gereklidir.');
    const fd = new FormData();
    fd.append('action', action); fd.append('file', f); fd.append('password', p);
    const data = await postForm('/api/security/crypto', fd);
    renderResult('cryptoResult', data);
    toast(action === 'encrypt' ? 'Dosya şifrelendi!' : 'Şifre çözüldü!', 'success');
  }});
}}

async function runDiff(btn) {{
  await withBusy(btn, async () => {{
    const a = document.getElementById('diffA').files[0];
    const b = document.getElementById('diffB').files[0];
    if (!a || !b) throw new Error('İki dosya seçin.');
    const fd = new FormData(); fd.append('file_a', a); fd.append('file_b', b);
    const data = await postForm('/api/security/diff', fd);
    renderResult('diffResult', {{ text: data.result.diff || 'Dosyalar birebir aynı!' }});
  }});
}}

async function runRecipeUi(btn) {{
  await withBusy(btn, async () => {{
    const files = fileStore['rcpFiles'] || [];
    if (!files.length) throw new Error('Dosya seçin.');
    const fd = new FormData();
    fd.append('recipe_id', document.getElementById('rcpId').value);
    files.forEach(f => fd.append('files', f));
    fd.append('max_width', document.getElementById('rcpWidth').value);
    fd.append('watermark', document.getElementById('rcpWatermark').value);
    const data = await postForm('/api/recipes/run', fd);
    renderResult('rcpResult', data);
    toast('Reçete tamamlandı!', 'success');
  }});
}}

// Init health & recipes
fetch('/api/health').then(r => r.json()).then(d => {{
  const b = document.getElementById('ffmpegBadge');
  b.textContent = d.ffmpeg ? '✓ FFmpeg Hazır' : '⚠ FFmpeg Eksik';
  b.className = 'badge ' + (d.ffmpeg ? 'badge-success' : 'badge-warning');
  const rc = document.getElementById('recipeCards');
  if (d.recipes) {{
    rc.innerHTML = Object.entries(d.recipes).map(([id, info]) => `
      <div class="card" style="cursor:pointer" onclick="document.getElementById('rcpId').value='${{id}}';toast('Seçildi: ${{escapeHtml(info.name)}}')">
        <div class="badge">${{id}}</div>
        <h4 style="margin:8px 0 4px">${{escapeHtml(info.name)}}</h4>
        <p style="margin:0;font-size:12.5px;color:var(--text-muted)">${{escapeHtml(info.description)}}</p>
      </div>`).join('');
  }}
}});
</script>
</body>
</html>"""
