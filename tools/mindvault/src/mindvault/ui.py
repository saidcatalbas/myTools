"""Modern 3-pane Personal Knowledge Archive Desktop UI for MindVault."""

from __future__ import annotations

from mytools_common.ui_theme import SHARED_BASE_CSS


def render_mindvault_html() -> str:
    return f"""<!doctype html>
<html lang="tr">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>MindVault — Kişisel Bilgi Arşivi</title>
<style>
{SHARED_BASE_CSS}
.layout {{ display: grid; grid-template-columns: 230px 310px 1fr; height: 100vh; overflow: hidden; }}
.col-nav {{
  background: var(--bg-elev); border-right: 1px solid var(--border);
  display: flex; flex-direction: column; padding: 14px 10px; gap: 6px; overflow-y: auto;
}}
.brand {{ display: flex; align-items: center; gap: 10px; padding: 4px 8px 14px; border-bottom: 1px solid var(--border); margin-bottom: 6px; }}
.brand-icon {{
  width: 34px; height: 34px; border-radius: 10px;
  background: linear-gradient(135deg, #10b981, #6366f1);
  display: grid; place-items: center; font-weight: 800; color: #fff;
}}
.brand h1 {{ margin: 0; font-size: 16px; }}
.brand span {{ font-size: 11px; color: var(--text-muted); display: block; }}
.sec-title {{ font-size: 11px; text-transform: uppercase; letter-spacing: 0.06em; color: var(--text-dim); padding: 10px 10px 4px; font-weight: 700; }}
.nav-btn {{
  display: flex; align-items: center; justify-content: space-between; width: 100%;
  padding: 8px 10px; border-radius: var(--radius-sm); border: 1px solid transparent;
  background: transparent; color: var(--text-muted); cursor: pointer; font-size: 13px; font-weight: 600; text-align: left;
}}
.nav-btn:hover {{ background: var(--bg-hover); color: var(--text); }}
.nav-btn.active {{ background: var(--accent-soft); color: var(--accent-hover); border-color: rgba(99,102,241,0.3); }}
.tag-cloud {{ display: flex; flex-wrap: wrap; gap: 6px; padding: 4px 8px; }}
.tag-pill {{
  font-size: 11.5px; padding: 3px 8px; border-radius: 999px; background: var(--bg-card);
  border: 1px solid var(--border); color: var(--text-muted); cursor: pointer;
}}
.tag-pill:hover, .tag-pill.active {{ border-color: var(--accent); color: var(--accent-hover); background: var(--accent-soft); }}

.col-list {{
  background: var(--bg); border-right: 1px solid var(--border);
  display: flex; flex-direction: column; height: 100vh; overflow: hidden;
}}
.list-header {{ padding: 12px; border-bottom: 1px solid var(--border); display: flex; flex-direction: column; gap: 8px; }}
.items-scroll {{ flex: 1; overflow-y: auto; padding: 8px; display: flex; flex-direction: column; gap: 6px; }}
.item-card {{
  padding: 11px 12px; border-radius: var(--radius-sm); background: var(--bg-card);
  border: 1px solid var(--border); cursor: pointer; transition: all 0.14s;
}}
.item-card:hover {{ border-color: var(--border-strong); background: var(--bg-hover); }}
.item-card.active {{ border-color: var(--accent); background: var(--accent-soft); }}
.item-card h4 {{ margin: 0 0 4px; font-size: 13.5px; display: flex; align-items: center; gap: 6px; }}
.item-card p {{ margin: 0; font-size: 12px; color: var(--text-muted); display: -webkit-box; -webkit-line-clamp: 2; -webkit-box-orient: vertical; overflow: hidden; }}
.item-meta {{ margin-top: 6px; display: flex; align-items: center; justify-content: space-between; font-size: 11px; color: var(--text-dim); }}

.col-main {{ display: flex; flex-direction: column; height: 100vh; overflow: hidden; background: var(--bg); }}
.toolbar {{
  padding: 10px 18px; border-bottom: 1px solid var(--border); background: var(--bg-elev);
  display: flex; align-items: center; justify-content: space-between; gap: 10px; flex-wrap: wrap;
}}
.row {{ display: flex; gap: 8px; align-items: center; flex-wrap: wrap; }}
.workspace {{ flex: 1; overflow-y: auto; padding: 18px 22px; }}
.editor-grid {{ display: grid; grid-template-columns: 1fr 1fr; gap: 16px; height: calc(100vh - 260px); min-height: 360px; }}
.editor-grid.preview-only {{ grid-template-columns: 1fr; }}
.editor-area {{
  height: 100%; font-family: var(--mono); font-size: 13px; line-height: 1.65;
  padding: 14px; resize: none;
}}
.preview-pane {{
  height: 100%; overflow-y: auto; padding: 16px 20px; border-radius: var(--radius-sm);
  border: 1px solid var(--border); background: var(--bg-card); line-height: 1.7;
}}
.preview-pane pre {{ background: var(--bg-input); padding: 12px; border-radius: 8px; overflow-x: auto; }}
.preview-pane code {{ font-family: var(--mono); font-size: 12.5px; }}
.preview-pane blockquote {{ border-left: 3px solid var(--accent); margin: 10px 0; padding: 4px 12px; color: var(--text-muted); }}
.preview-pane a {{ color: var(--accent-hover); }}

.modal-backdrop {{
  position: fixed; inset: 0; background: rgba(0,0,0,0.65); z-index: 1000;
  display: none; align-items: center; justify-content: center; padding: 20px;
}}
.modal-backdrop.show {{ display: flex; }}
.modal {{
  width: 100%; max-width: 680px; max-height: 88vh; overflow-y: auto;
  background: var(--bg-elev); border: 1px solid var(--border-strong); border-radius: var(--radius);
  padding: 20px; box-shadow: var(--shadow);
}}
canvas#graphCanvas {{ width: 100%; height: 520px; background: var(--bg-input); border: 1px solid var(--border); border-radius: var(--radius); cursor: grab; }}
mark {{ background: rgba(245,158,11,0.35); color: var(--text); padding: 0 2px; border-radius: 3px; }}
@media (max-width: 1024px) {{
  .layout {{ grid-template-columns: 200px 260px 1fr; }}
  .editor-grid {{ grid-template-columns: 1fr; }}
}}
</style>
</head>
<body>
<div class="layout">
  <!-- LEFT NAV -->
  <aside class="col-nav">
    <div class="brand">
      <div class="brand-icon">MV</div>
      <div><h1>MindVault</h1><span>Kişisel Bilgi Arşivi</span></div>
    </div>
    <button class="btn btn-primary" onclick="newItem()">＋ Yeni Not</button>
    <div class="row" style="margin-top:4px">
      <button class="btn btn-sm" style="flex:1" onclick="openModal('clipModal')">🌐 Web Clip</button>
      <button class="btn btn-sm" style="flex:1" onclick="openModal('importModal')">📥 İçe Aktar</button>
    </div>

    <div class="sec-title">Görünümler</div>
    <button class="nav-btn active" id="nav-all" onclick="setFilter({{}})"><span>📚 Tüm Kayıtlar</span><span id="cnt-all">0</span></button>
    <button class="nav-btn" onclick="setFilter({{favorite:true}})"><span>⭐ Favoriler</span></button>
    <button class="nav-btn" onclick="setFilter({{item_type:'note'}})"><span>📝 Notlar</span></button>
    <button class="nav-btn" onclick="setFilter({{item_type:'bookmark'}})"><span>🔗 Web &amp; Makaleler</span></button>
    <button class="nav-btn" onclick="setFilter({{item_type:'document'}})"><span>📄 PDF &amp; Belgeler</span></button>
    <button class="nav-btn" onclick="setFilter({{item_type:'snippet'}})"><span>💻 Kod Parçacıkları</span></button>
    <button class="nav-btn" onclick="setFilter({{item_type:'meeting'}})"><span>🎙️ Toplantı / Özetler</span></button>

    <div class="sec-title">Keşif &amp; AI</div>
    <button class="nav-btn" onclick="openAskView()"><span>🤖 Arşivime Sor (RAG)</span></button>
    <button class="nav-btn" onclick="openGraphView()"><span>🕸️ Bilgi Grafiği</span></button>

    <div class="sec-title">Koleksiyonlar</div>
    <div id="collectionsNav"></div>

    <div class="sec-title">Etiketler</div>
    <div class="tag-cloud" id="tagsNav"></div>

    <div style="margin-top:auto;padding-top:10px;border-top:1px solid var(--border)" class="row">
      <button class="btn btn-sm" style="flex:1" onclick="openModal('exportModal')">📤 Dışa Aktar</button>
      <button class="btn btn-sm" onclick="document.body.classList.toggle('light')">🌓</button>
    </div>
  </aside>

  <!-- MIDDLE LIST -->
  <section class="col-list">
    <div class="list-header">
      <input id="searchBox" type="text" placeholder="🔎 Arşivde ara (FTS5 + anlamsal)..." oninput="debouncedLoad()">
      <div class="row" style="justify-content:space-between;font-size:12px;color:var(--text-muted)">
        <span id="filterLabel">Tüm kayıtlar</span>
        <span id="listCount">0 kayıt</span>
      </div>
    </div>
    <div class="items-scroll" id="itemsList"></div>
  </section>

  <!-- RIGHT EDITOR / GRAPH / ASK -->
  <main class="col-main">
    <div class="toolbar">
      <div class="row">
        <span id="currentIdBadge" class="badge">Yeni Kayıt</span>
        <button class="btn btn-sm" id="btnPin" onclick="toggleFlag('pinned')">📌 Sabitle</button>
        <button class="btn btn-sm" id="btnFav" onclick="toggleFlag('favorite')">⭐ Favori</button>
        <button class="btn btn-sm" onclick="toggleSplit()">👁️ Bölünmüş / Önizleme</button>
      </div>
      <div class="row">
        <button class="btn btn-sm btn-primary" onclick="saveCurrent()">💾 Kaydet (Ctrl+S)</button>
        <button class="btn btn-sm btn-danger" id="btnDelete" onclick="deleteCurrent()" style="display:none">🗑️ Sil</button>
      </div>
    </div>

    <!-- EDITOR VIEW -->
    <div class="workspace" id="view-editor">
      <div style="display:grid;grid-template-columns:2fr 1fr 1fr;gap:10px;margin-bottom:10px">
        <div><label class="field-label">Başlık</label><input id="edTitle" type="text" placeholder="Kayıt başlığı ([[Başlık]] ile diğer notlara bağlayabilirsiniz)"></div>
        <div><label class="field-label">Koleksiyon</label><input id="edCol" type="text" value="Genel"></div>
        <div><label class="field-label">Tür</label>
          <select id="edType"><option value="note">📝 Not</option><option value="bookmark">🔗 Web / Link</option><option value="document">📄 Belge</option><option value="snippet">💻 Kod Snippet</option><option value="meeting">🎙️ Toplantı Özeti</option></select>
        </div>
      </div>
      <div style="display:grid;grid-template-columns:1fr 1fr;gap:10px;margin-bottom:12px">
        <div><label class="field-label">Etiketler (virgülle ayırın)</label><input id="edTags" type="text" placeholder="proje, fikir, kaynak"></div>
        <div><label class="field-label">Kaynak URL (isteğe bağlı)</label><input id="edUrl" type="url" placeholder="https://..."></div>
      </div>

      <div class="editor-grid" id="editorGrid">
        <textarea id="edContent" class="editor-area" placeholder="Markdown yazın... #etiket ve [[Diğer Not Başlığı]] desteklenir."></textarea>
        <div class="preview-pane" id="edPreview"><span style="color:var(--text-dim)">Önizleme burada görünür...</span></div>
      </div>

      <div style="display:grid;grid-template-columns:1fr 1fr;gap:14px;margin-top:14px" id="extraMeta" >
        <div class="card" style="padding:12px">
          <strong style="font-size:12.5px">🔗 Benzer Kayıtlar &amp; Geri Bağlantılar</strong>
          <div id="relatedBox" class="row" style="margin-top:8px"></div>
        </div>
        <div class="card" style="padding:12px">
          <strong style="font-size:12.5px">🕘 Sürüm Geçmişi</strong>
          <div id="versionsBox" style="margin-top:8px;font-size:12px;color:var(--text-muted)">Henüz geçmiş yok.</div>
        </div>
      </div>
    </div>

    <!-- GRAPH VIEW -->
    <div class="workspace" id="view-graph" style="display:none">
      <div class="row" style="justify-content:space-between;margin-bottom:10px">
        <div><h3 style="margin:0">🕸️ İnteraktif Bilgi Grafiği</h3><span style="font-size:12.5px;color:var(--text-muted)">Düğümlere tıklayarak ilgili kaydı açın. Düz çizgiler [[wiki-link]], kesikli çizgiler ortak etiket bağlantılarıdır.</span></div>
        <button class="btn btn-sm" onclick="showEditorView()">← Editöre Dön</button>
      </div>
      <canvas id="graphCanvas" width="960" height="520"></canvas>
    </div>

    <!-- ASK VAULT (RAG) VIEW -->
    <div class="workspace" id="view-ask" style="display:none">
      <div class="row" style="justify-content:space-between;margin-bottom:12px">
        <div><h3 style="margin:0">🤖 Arşivime Sor (RAG)</h3><span style="font-size:12.5px;color:var(--text-muted)">Kendi notlarınız, PDF'leriniz ve toplantı özetleriniz üzerinden kaynaklı yanıt alın.</span></div>
        <button class="btn btn-sm" onclick="showEditorView()">← Editöre Dön</button>
      </div>
      <div class="card">
        <div class="row">
          <input id="askInput" type="text" placeholder="Ör: Geçen haftaki proje notlarında hangi öncelikler vardı?" style="flex:1" onkeydown="if(event.key==='Enter')runAsk()">
          <select id="askProvider" style="width:170px">
            <option value="auto">Otomatik (Ollama/API/Lokal)</option>
            <option value="ollama">Ollama (Lokal LLM)</option>
            <option value="gemini">Gemini API</option>
            <option value="openai">OpenAI API</option>
            <option value="offline">Sadece Çevrimdışı</option>
          </select>
          <button class="btn btn-primary" onclick="runAsk(this)">Sor</button>
        </div>
        <div id="askAnswer" style="margin-top:16px"></div>
      </div>
    </div>
  </main>
</div>

<!-- WEB CLIPPER MODAL -->
<div class="modal-backdrop" id="clipModal" onclick="if(event.target===this)closeModal('clipModal')">
  <div class="modal">
    <h3 style="margin-top:0">🌐 Web Sayfası Arşivle (Web Clipper)</h3>
    <p style="font-size:12.5px;color:var(--text-muted)">Makale metnini temiz Markdown olarak çeker ve çevrimdışı saklar.</p>
    <label class="field-label">URL</label><input id="clipUrl" type="url" placeholder="https://...">
    <div style="display:grid;grid-template-columns:1fr 1fr;gap:10px;margin-top:10px">
      <div><label class="field-label">Koleksiyon</label><input id="clipCol" type="text" value="Web Arşivi"></div>
      <div><label class="field-label">Etiketler</label><input id="clipTags" type="text" placeholder="okuma, araştırma"></div>
    </div>
    <div class="row" style="justify-content:flex-end;margin-top:16px">
      <button class="btn" onclick="closeModal('clipModal')">İptal</button>
      <button class="btn btn-primary" onclick="doClip(this)">Arşivle</button>
    </div>
  </div>
</div>

<!-- IMPORT MODAL -->
<div class="modal-backdrop" id="importModal" onclick="if(event.target===this)closeModal('importModal')">
  <div class="modal">
    <h3 style="margin-top:0">📥 Dosya veya Klasör İçe Aktar</h3>
    <p style="font-size:12.5px;color:var(--text-muted)">PDF, DOCX, Markdown, TXT, kod dosyaları veya tarayıcı yer imleri HTML'i tam metin aranabilir olarak indekslenir.</p>
    <label class="field-label">Dosyalar Seç</label>
    <input id="impFiles" type="file" multiple>
    <div style="display:grid;grid-template-columns:1fr 1fr;gap:10px;margin-top:10px">
      <div><label class="field-label">Koleksiyon</label><input id="impCol" type="text" value="Belgeler"></div>
      <div><label class="field-label">Etiketler</label><input id="impTags" type="text" placeholder="belge"></div>
    </div>
    <button class="btn btn-primary" style="margin-top:12px" onclick="doImportFiles(this)">Seçili Dosyaları İçe Aktar</button>

    <hr style="border:none;border-top:1px solid var(--border);margin:18px 0">
    <label class="field-label">Veya Tüm Klasörü Topluca İndeksle</label>
    <div class="row">
      <input id="impFolder" type="text" placeholder="C:\\Belgelerim\\Notlar" style="flex:1">
      <button class="btn" onclick="pickImportFolder()">📂 Seç</button>
      <button class="btn btn-primary" onclick="doImportFolder(this)">Klasörü İçe Aktar</button>
    </div>
    <div class="row" style="justify-content:flex-end;margin-top:14px"><button class="btn" onclick="closeModal('importModal')">Kapat</button></div>
  </div>
</div>

<!-- EXPORT MODAL -->
<div class="modal-backdrop" id="exportModal" onclick="if(event.target===this)closeModal('exportModal')">
  <div class="modal">
    <h3 style="margin-top:0">📤 Arşivi Dışa Aktar / Yedekle</h3>
    <div class="row" style="margin-bottom:14px">
      <a class="btn btn-primary" href="/api/export/json">⬇️ Tam JSON Yedeği İndir</a>
    </div>
    <label class="field-label">Obsidian Uyumlu Markdown Klasörüne Aktar</label>
    <div class="row">
      <input id="expDir" type="text" placeholder="C:\\Yedek\\MindVault_MD" style="flex:1">
      <button class="btn" onclick="pickExportFolder()">📂 Seç</button>
      <button class="btn btn-primary" onclick="doExportMd()">Aktar</button>
    </div>
    <div class="row" style="justify-content:flex-end;margin-top:14px"><button class="btn" onclick="closeModal('exportModal')">Kapat</button></div>
  </div>
</div>

<div class="toast-container" id="toasts"></div>

<script>
let currentFilter = {{}};
let currentItem = null;
let flagState = {{ pinned: false, favorite: false }};
let searchTimer = null;

const TYPE_ICONS = {{ note:'📝', bookmark:'🔗', document:'📄', snippet:'💻', meeting:'🎙️' }};
function esc(s) {{ return String(s||'').replace(/[&<>"']/g, m => ({{'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}}[m])); }}
function toast(msg, type='info') {{
  const d = document.createElement('div'); d.className = 'toast ' + type; d.textContent = msg;
  document.getElementById('toasts').appendChild(d); setTimeout(() => d.remove(), 3800);
}}
function openModal(id) {{ document.getElementById(id).classList.add('show'); }}
function closeModal(id) {{ document.getElementById(id).classList.remove('show'); }}

function showEditorView() {{
  document.getElementById('view-editor').style.display = 'block';
  document.getElementById('view-graph').style.display = 'none';
  document.getElementById('view-ask').style.display = 'none';
}}
function openAskView() {{
  document.getElementById('view-editor').style.display = 'none';
  document.getElementById('view-graph').style.display = 'none';
  document.getElementById('view-ask').style.display = 'block';
}}
async function openGraphView() {{
  document.getElementById('view-editor').style.display = 'none';
  document.getElementById('view-ask').style.display = 'none';
  document.getElementById('view-graph').style.display = 'block';
  const data = await (await fetch('/api/graph')).json();
  drawGraph(data);
}}

function setFilter(f) {{
  currentFilter = f;
  showEditorView();
  const label = f.tag ? '#' + f.tag : (f.collection || f.item_type || (f.favorite ? 'Favoriler' : 'Tüm kayıtlar'));
  document.getElementById('filterLabel').textContent = label;
  loadItems();
}}

function debouncedLoad() {{
  clearTimeout(searchTimer);
  searchTimer = setTimeout(loadItems, 180);
}}

async function loadStats() {{
  const s = await (await fetch('/api/stats')).json();
  document.getElementById('cnt-all').textContent = s.total_items;
  document.getElementById('collectionsNav').innerHTML = s.collections.map(c =>
    `<button class="nav-btn" onclick='setFilter({{collection:${{JSON.stringify(c.name)}}}})'><span>📁 ${{esc(c.name)}}</span><span>${{c.count}}</span></button>`
  ).join('');
  document.getElementById('tagsNav').innerHTML = s.tags.map(t =>
    `<span class="tag-pill" onclick='setFilter({{tag:${{JSON.stringify(t.name)}}}})'>#${{esc(t.name)}} (${{t.count}})</span>`
  ).join('');
}}

async function loadItems() {{
  const params = new URLSearchParams();
  const q = document.getElementById('searchBox').value.trim();
  if (q) params.set('q', q);
  if (currentFilter.item_type) params.set('item_type', currentFilter.item_type);
  if (currentFilter.collection) params.set('collection', currentFilter.collection);
  if (currentFilter.tag) params.set('tag', currentFilter.tag);
  if (currentFilter.favorite) params.set('favorite', 'true');

  const data = await (await fetch('/api/items?' + params.toString())).json();
  document.getElementById('listCount').textContent = data.count + ' kayıt';
  const list = document.getElementById('itemsList');
  list.innerHTML = data.items.map(i => `
    <div class="item-card ${{currentItem && currentItem.id === i.id ? 'active' : ''}}" onclick="openItem(${{i.id}})">
      <h4>${{i.pinned ? '📌 ' : ''}}${{TYPE_ICONS[i.item_type] || '📝'}} ${{esc(i.title)}}</h4>
      <p>${{i.snippet ? i.snippet : esc((i.summary || i.content || '').slice(0, 140))}}</p>
      <div class="item-meta">
        <span>${{esc(i.collection)}}</span>
        <span>${{i.tags.slice(0,3).map(t => '#' + esc(t)).join(' ')}}</span>
      </div>
    </div>
  `).join('') || '<div style="padding:20px;text-align:center;color:var(--text-dim)">Henüz kayıt yok. "Yeni Not" ile başlayın!</div>';
}}

function newItem() {{
  showEditorView();
  currentItem = null;
  flagState = {{ pinned: false, favorite: false }};
  document.getElementById('currentIdBadge').textContent = 'Yeni Kayıt';
  document.getElementById('edTitle').value = '';
  document.getElementById('edCol').value = currentFilter.collection || 'Genel';
  document.getElementById('edType').value = currentFilter.item_type || 'note';
  document.getElementById('edTags').value = currentFilter.tag || '';
  document.getElementById('edUrl').value = '';
  document.getElementById('edContent').value = '';
  document.getElementById('edPreview').innerHTML = '<span style="color:var(--text-dim)">Önizleme burada görünür...</span>';
  document.getElementById('relatedBox').innerHTML = '';
  document.getElementById('versionsBox').textContent = 'Henüz geçmiş yok.';
  document.getElementById('btnDelete').style.display = 'none';
  updateFlagButtons();
  document.getElementById('edTitle').focus();
}}

async function openItem(id) {{
  showEditorView();
  const res = await fetch('/api/items/' + id);
  if (!res.ok) return toast('Kayıt açılamadı', 'error');
  const data = await res.json();
  const it = data.item;
  currentItem = it;
  flagState = {{ pinned: !!it.pinned, favorite: !!it.favorite }};
  document.getElementById('currentIdBadge').textContent = '#' + it.id + ' • ' + it.updated_at;
  document.getElementById('edTitle').value = it.title;
  document.getElementById('edCol').value = it.collection;
  document.getElementById('edType').value = it.item_type;
  document.getElementById('edTags').value = (it.tags || []).join(', ');
  document.getElementById('edUrl').value = it.source_url || '';
  document.getElementById('edContent').value = it.content || '';
  document.getElementById('edPreview').innerHTML = data.rendered_html || '';
  document.getElementById('btnDelete').style.display = 'inline-flex';
  updateFlagButtons();

  const rel = [...(it.backlinks || []).map(b => ({{...b, kind:'Geri Bağlantı'}})), ...(data.related || []).map(r => ({{...r, kind:'Benzer'}}))];
  document.getElementById('relatedBox').innerHTML = rel.map(r =>
    `<button class="btn btn-sm" onclick="openItem(${{r.id}})">${{r.kind==='Geri Bağlantı'?'↩️':'✨'}} ${{esc(r.title)}}</button>`
  ).join('') || '<span style="font-size:12px;color:var(--text-dim)">Henüz ilişkili kayıt yok.</span>';

  document.getElementById('versionsBox').innerHTML = (it.versions || []).map(v =>
    `<div class="row" style="justify-content:space-between;margin-top:4px"><span>${{v.saved_at}} (${{v.char_count}} krk)</span><button class="btn btn-sm" onclick="restoreVer(${{it.id}},${{v.id}})">Geri Yükle</button></div>`
  ).join('') || 'Henüz geçmiş yok.';
  loadItems();
}}

function updateFlagButtons() {{
  document.getElementById('btnPin').style.borderColor = flagState.pinned ? 'var(--accent)' : '';
  document.getElementById('btnFav').style.borderColor = flagState.favorite ? 'var(--warning)' : '';
}}
function toggleFlag(k) {{ flagState[k] = !flagState[k]; updateFlagButtons(); if (currentItem) saveCurrent(); }}
function toggleSplit() {{
  const g = document.getElementById('editorGrid');
  const ta = document.getElementById('edContent');
  if (ta.style.display === 'none') {{ ta.style.display = 'block'; g.classList.remove('preview-only'); }}
  else {{ ta.style.display = 'none'; g.classList.add('preview-only'); }}
}}

async function saveCurrent() {{
  const title = document.getElementById('edTitle').value.trim();
  if (!title) return toast('Lütfen başlık girin.', 'warning');
  const payload = {{
    title,
    collection: document.getElementById('edCol').value.trim() || 'Genel',
    item_type: document.getElementById('edType').value,
    tags: document.getElementById('edTags').value.split(',').map(s => s.trim()).filter(Boolean),
    source_url: document.getElementById('edUrl').value.trim(),
    content: document.getElementById('edContent').value,
    pinned: flagState.pinned,
    favorite: flagState.favorite,
  }};
  const url = currentItem ? `/api/items/${{currentItem.id}}` : '/api/items';
  const method = currentItem ? 'PUT' : 'POST';
  const res = await fetch(url, {{ method, headers: {{'Content-Type':'application/json'}}, body: JSON.stringify(payload) }});
  const data = await res.json();
  if (!res.ok) return toast(data.detail || 'Kaydedilemedi', 'error');
  toast('Kaydedildi!', 'success');
  await loadStats();
  await openItem(data.item.id);
}}

async function deleteCurrent() {{
  if (!currentItem || !confirm(`"${{currentItem.title}}" kalıcı olarak silinsin mi?`)) return;
  await fetch('/api/items/' + currentItem.id, {{ method: 'DELETE' }});
  toast('Silindi', 'success');
  newItem();
  loadStats();
  loadItems();
}}

async function restoreVer(itemId, verId) {{
  await fetch(`/api/items/${{itemId}}/restore/${{verId}}`, {{ method: 'POST' }});
  toast('Eski sürüm geri yüklendi!', 'success');
  openItem(itemId);
}}

async function doClip(btn) {{
  const url = document.getElementById('clipUrl').value.trim();
  if (!url) return toast('URL girin.', 'warning');
  btn.disabled = true; btn.textContent = 'Çekiliyor...';
  try {{
    const res = await fetch('/api/clip', {{
      method: 'POST', headers: {{'Content-Type':'application/json'}},
      body: JSON.stringify({{
        url,
        collection: document.getElementById('clipCol').value || 'Web Arşivi',
        tags: document.getElementById('clipTags').value.split(',').map(s=>s.trim()).filter(Boolean),
      }})
    }});
    const data = await res.json();
    if (!res.ok) throw new Error(data.detail);
    closeModal('clipModal');
    toast('Web sayfası arşivlendi!', 'success');
    await loadStats(); await openItem(data.item.id);
  }} catch (e) {{ toast(e.message, 'error'); }}
  finally {{ btn.disabled = false; btn.textContent = 'Arşivle'; }}
}}

async function doImportFiles(btn) {{
  const files = document.getElementById('impFiles').files;
  if (!files.length) return toast('Dosya seçin.', 'warning');
  const fd = new FormData();
  Array.from(files).forEach(f => fd.append('files', f));
  fd.append('collection', document.getElementById('impCol').value || 'Belgeler');
  fd.append('tags', document.getElementById('impTags').value);
  btn.disabled = true;
  try {{
    const data = await (await fetch('/api/import/file', {{ method: 'POST', body: fd }})).json();
    toast(`${{data.imported.length}} dosya içe aktarıldı!`, 'success');
    closeModal('importModal'); loadStats(); loadItems();
  }} finally {{ btn.disabled = false; }}
}}

async function pickImportFolder() {{
  const d = await (await fetch('/api/pick-folder', {{ method: 'POST' }})).json();
  if (d.folder) document.getElementById('impFolder').value = d.folder;
}}
async function pickExportFolder() {{
  const d = await (await fetch('/api/pick-folder', {{ method: 'POST' }})).json();
  if (d.folder) document.getElementById('expDir').value = d.folder;
}}
async function doImportFolder(btn) {{
  const folder = document.getElementById('impFolder').value.trim();
  if (!folder) return toast('Klasör seçin.', 'warning');
  btn.disabled = true;
  try {{
    const res = await fetch('/api/import/folder', {{
      method: 'POST', headers: {{'Content-Type':'application/json'}},
      body: JSON.stringify({{ folder, collection: document.getElementById('impCol').value || null }})
    }});
    const data = await res.json();
    if (!res.ok) throw new Error(data.detail);
    toast(`${{data.imported_count}} dosya klasörden indekslendi!`, 'success');
    closeModal('importModal'); loadStats(); loadItems();
  }} catch (e) {{ toast(e.message, 'error'); }}
  finally {{ btn.disabled = false; }}
}}

async function doExportMd() {{
  const output_dir = document.getElementById('expDir').value.trim();
  if (!output_dir) return toast('Hedef klasör seçin.', 'warning');
  const res = await fetch('/api/export/markdown', {{
    method: 'POST', headers: {{'Content-Type':'application/json'}},
    body: JSON.stringify({{ output_dir }})
  }});
  const d = await res.json();
  if (!res.ok) return toast(d.detail, 'error');
  toast(`${{d.exported_count}} kayıt Markdown olarak dışa aktarıldı!`, 'success');
  closeModal('exportModal');
}}

async function runAsk(btn) {{
  const q = document.getElementById('askInput').value.trim();
  if (!q) return;
  const out = document.getElementById('askAnswer');
  out.innerHTML = '<span class="spinner"></span> Arşiv taranıyor...';
  const res = await fetch('/api/ask', {{
    method: 'POST', headers: {{'Content-Type':'application/json'}},
    body: JSON.stringify({{ question: q, provider: document.getElementById('askProvider').value }})
  }});
  const d = await res.json();
  if (!res.ok) return out.innerHTML = `<span style="color:var(--danger)">${{esc(d.detail)}}</span>`;
  const srcs = (d.sources || []).map(s => `<button class="btn btn-sm" onclick="openItem(${{s.id}})">#${{s.id}} ${{esc(s.title)}}</button>`).join(' ');
  out.innerHTML = `<div class="badge" style="margin-bottom:10px">Motor: ${{esc(d.provider_used)}}</div>
    <pre style="white-space:pre-wrap;font-family:inherit;line-height:1.7;margin:0">${{esc(d.answer)}}</pre>
    <div style="margin-top:14px"><strong>Kaynak Kayıtlar:</strong><div class="row" style="margin-top:6px">${{srcs}}</div></div>`;
}}

// Lightweight interactive force-directed Knowledge Graph on HTML5 Canvas
let graphNodes = [];
function drawGraph(data) {{
  const canvas = document.getElementById('graphCanvas');
  const ctx = canvas.getContext('2d');
  const W = canvas.width = canvas.clientWidth || 920;
  const H = canvas.height = 520;
  const nodes = data.nodes.map((n, idx) => {{
    const angle = (idx / Math.max(1, data.nodes.length)) * Math.PI * 2;
    const rad = Math.min(W, H) * 0.32;
    return {{ ...n, x: W/2 + Math.cos(angle)*rad, y: H/2 + Math.sin(angle)*rad, vx: 0, vy: 0 }};
  }});
  const map = Object.fromEntries(nodes.map(n => [n.id, n]));
  graphNodes = nodes;

  for (let step = 0; step < 90; step++) {{
    for (let i = 0; i < nodes.length; i++) {{
      for (let j = i + 1; j < nodes.length; j++) {{
        const dx = nodes[j].x - nodes[i].x || 0.1;
        const dy = nodes[j].y - nodes[i].y || 0.1;
        const d = Math.hypot(dx, dy) || 1;
        const f = 1800 / (d * d);
        nodes[i].vx -= (dx/d)*f; nodes[i].vy -= (dy/d)*f;
        nodes[j].vx += (dx/d)*f; nodes[j].vy += (dy/d)*f;
      }}
    }}
    for (const e of data.edges) {{
      const a = map[e.source], b = map[e.target];
      if (!a || !b) continue;
      const dx = b.x - a.x, dy = b.y - a.y;
      const d = Math.hypot(dx, dy) || 1;
      const f = (d - 120) * 0.04;
      a.vx += (dx/d)*f; a.vy += (dy/d)*f;
      b.vx -= (dx/d)*f; b.vy -= (dy/d)*f;
    }}
    for (const n of nodes) {{
      n.vx += (W/2 - n.x) * 0.004; n.vy += (H/2 - n.y) * 0.004;
      n.x = Math.max(40, Math.min(W-40, n.x + n.vx * 0.4));
      n.y = Math.max(40, Math.min(H-40, n.y + n.vy * 0.4));
      n.vx *= 0.8; n.vy *= 0.8;
    }}
  }}

  ctx.clearRect(0, 0, W, H);
  for (const e of data.edges) {{
    const a = map[e.source], b = map[e.target];
    if (!a || !b) continue;
    ctx.beginPath();
    ctx.setLineDash(e.kind === 'tag' ? [4, 4] : []);
    ctx.strokeStyle = e.kind === 'link' ? '#818cf8' : 'rgba(148,163,184,0.35)';
    ctx.lineWidth = e.kind === 'link' ? 2 : 1;
    ctx.moveTo(a.x, a.y); ctx.lineTo(b.x, b.y); ctx.stroke();
  }}
  ctx.setLineDash([]);
  const colors = {{ note:'#6366f1', bookmark:'#06b6d4', document:'#10b981', snippet:'#f59e0b', meeting:'#ec4899' }};
  for (const n of nodes) {{
    ctx.beginPath(); ctx.arc(n.x, n.y, 10, 0, Math.PI*2);
    ctx.fillStyle = colors[n.type] || '#6366f1'; ctx.fill();
    ctx.fillStyle = '#e8edf7'; ctx.font = '12px Segoe UI'; ctx.textAlign = 'center';
    ctx.fillText(n.title.slice(0, 26), n.x, n.y + 24);
  }}
  canvas.onclick = ev => {{
    const r = canvas.getBoundingClientRect();
    const mx = (ev.clientX - r.left) * (W / r.width), my = (ev.clientY - r.top) * (H / r.height);
    const hit = graphNodes.find(n => Math.hypot(n.x - mx, n.y - my) < 16);
    if (hit) openItem(hit.id);
  }};
}}

// Ctrl+S shortcut
document.addEventListener('keydown', e => {{
  if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 's') {{ e.preventDefault(); saveCurrent(); }}
}});

loadStats();
loadItems();
</script>
</body>
</html>"""
