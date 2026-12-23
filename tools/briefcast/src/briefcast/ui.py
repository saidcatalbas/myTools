"""Modern Audio / Video / Meeting Summarizer Desktop UI for BriefCast."""

from __future__ import annotations

from mytools_common.ui_theme import SHARED_BASE_CSS


def render_briefcast_html() -> str:
    return f"""<!doctype html>
<html lang="tr">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>BriefCast — Ses / Video / Toplantı Özetleyici</title>
<style>
{SHARED_BASE_CSS}
.shell {{ display: grid; grid-template-columns: 280px 1fr; height: 100vh; overflow: hidden; }}
.sidebar {{
  background: var(--bg-elev); border-right: 1px solid var(--border);
  display: flex; flex-direction: column; padding: 16px 12px; gap: 10px; overflow: hidden;
}}
.brand {{ display: flex; align-items: center; gap: 10px; padding-bottom: 14px; border-bottom: 1px solid var(--border); }}
.brand-icon {{
  width: 36px; height: 36px; border-radius: 10px;
  background: linear-gradient(135deg, #ec4899, #6366f1);
  display: grid; place-items: center; font-weight: 800; color: #fff;
}}
.brand h1 {{ margin: 0; font-size: 16px; }}
.brand span {{ font-size: 11px; color: var(--text-muted); display: block; }}
.history-list {{ flex: 1; overflow-y: auto; display: flex; flex-direction: column; gap: 6px; }}
.hist-item {{
  padding: 10px 12px; border-radius: var(--radius-sm); background: var(--bg-card);
  border: 1px solid var(--border); cursor: pointer; transition: all 0.14s;
}}
.hist-item:hover, .hist-item.active {{ border-color: var(--accent); background: var(--accent-soft); }}
.hist-item h4 {{ margin: 0 0 4px; font-size: 13px; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }}
.hist-item .meta {{ font-size: 11px; color: var(--text-muted); display: flex; justify-content: space-between; }}

.main {{ display: flex; flex-direction: column; height: 100vh; overflow: hidden; }}
.topbar {{
  padding: 12px 22px; border-bottom: 1px solid var(--border); background: var(--bg-elev);
  display: flex; align-items: center; justify-content: space-between; gap: 10px;
}}
.content {{ flex: 1; overflow-y: auto; padding: 20px 24px 40px; }}
.row {{ display: flex; gap: 10px; align-items: center; flex-wrap: wrap; }}
.grid-2 {{ display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 14px; }}
.grid-4 {{ display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 12px; }}

.mode-tabs {{ display: flex; gap: 8px; margin-bottom: 14px; }}
.mode-tab {{
  padding: 8px 14px; border-radius: 999px; border: 1px solid var(--border);
  background: var(--bg-card); color: var(--text-muted); cursor: pointer; font-weight: 600; font-size: 13px;
}}
.mode-tab.active {{ background: var(--accent); border-color: var(--accent); color: #fff; }}

.progress-wrap {{ margin-top: 14px; display: none; }}
.progress-wrap.show {{ display: block; }}
.progress-bar {{ height: 10px; border-radius: 99px; background: var(--bg-input); overflow: hidden; border: 1px solid var(--border); }}
.progress-fill {{ height: 100%; width: 0%; background: linear-gradient(90deg, #6366f1, #ec4899); transition: width 0.25s ease; }}

.result-grid {{ display: grid; grid-template-columns: 1.15fr 0.85fr; gap: 16px; margin-top: 18px; }}
.summary-box {{
  background: var(--bg-card); border: 1px solid var(--border); border-radius: var(--radius);
  padding: 18px 20px; line-height: 1.7; max-height: 640px; overflow-y: auto;
}}
.summary-box h1, .summary-box h2 {{ margin-top: 14px; border-bottom: 1px solid var(--border); padding-bottom: 4px; }}
.transcript-box {{
  background: var(--bg-card); border: 1px solid var(--border); border-radius: var(--radius);
  padding: 14px; display: flex; flex-direction: column; max-height: 640px;
}}
.segments-scroll {{ flex: 1; overflow-y: auto; margin-top: 10px; display: flex; flex-direction: column; gap: 6px; }}
.seg-row {{
  display: grid; grid-template-columns: 58px 1fr; gap: 10px; padding: 7px 10px;
  border-radius: var(--radius-sm); cursor: pointer; border: 1px solid transparent;
}}
.seg-row:hover {{ background: var(--bg-hover); border-color: var(--border); }}
.seg-time {{ font-family: var(--mono); font-size: 12px; color: var(--accent-hover); font-weight: 700; }}

.rec-dot {{ width: 10px; height: 10px; border-radius: 50%; background: #ef4444; display: inline-block; animation: pulse 1s infinite; }}
@keyframes pulse {{ 0%,100% {{ opacity: 1; }} 50% {{ opacity: 0.25; }} }}

.modal-backdrop {{
  position: fixed; inset: 0; background: rgba(0,0,0,0.65); z-index: 1000;
  display: none; align-items: center; justify-content: center; padding: 20px;
}}
.modal-backdrop.show {{ display: flex; }}
.modal {{ width: 100%; max-width: 600px; background: var(--bg-elev); border: 1px solid var(--border-strong); border-radius: var(--radius); padding: 20px; }}
@media (max-width: 1000px) {{
  .shell {{ grid-template-columns: 1fr; }}
  .sidebar {{ display: none; }}
  .grid-4, .result-grid {{ grid-template-columns: 1fr; }}
}}
</style>
</head>
<body>
<div class="shell">
  <aside class="sidebar">
    <div class="brand">
      <div class="brand-icon">BC</div>
      <div><h1>BriefCast</h1><span>Ses / Video / Toplantı Özetleyici</span></div>
    </div>
    <button class="btn btn-primary" onclick="showNewWorkspace()">＋ Yeni Özetleme</button>
    <div style="font-size:11px;text-transform:uppercase;color:var(--text-dim);font-weight:700;margin-top:6px">Geçmiş Oturumlar</div>
    <div class="history-list" id="historyList"></div>
    <div class="row" style="padding-top:10px;border-top:1px solid var(--border)">
      <button class="btn btn-sm" style="flex:1" onclick="openSettings()">⚙️ Motor &amp; API Ayarları</button>
      <button class="btn btn-sm" onclick="document.body.classList.toggle('light')">🌓</button>
    </div>
  </aside>

  <main class="main">
    <header class="topbar">
      <div>
        <strong style="font-size:16px">Transkripsiyon &amp; Akıllı Özet Stüdyosu</strong>
        <div style="font-size:12px;color:var(--text-muted)">Yerel Whisper + Ollama / API / Çevrimdışı Özetleme + Tek Tıkla MindVault</div>
      </div>
      <div class="row" id="providerBadges"></div>
    </header>

    <section class="content">
      <!-- INPUT CARD -->
      <div class="card" id="ingestCard">
        <div class="mode-tabs">
          <button class="mode-tab active" onclick="setMode('file', this)">📁 Ses / Video / Altyazı Dosyası</button>
          <button class="mode-tab" onclick="setMode('youtube', this)">▶️ YouTube / Web Linki</button>
          <button class="mode-tab" onclick="setMode('mic', this)">🎙️ Canlı Mikrofon Kaydı</button>
        </div>

        <div id="mode-file">
          <div class="dropzone" onclick="document.getElementById('mediaInput').click()" id="bcDrop">
            <strong>MP3, WAV, M4A, MP4, MKV, WebM veya hazır SRT/VTT/TXT dosyası bırakın</strong>
            <div id="selectedFileName" style="margin-top:6px;color:var(--accent-hover);font-weight:600"></div>
            <input id="mediaInput" type="file" accept="audio/*,video/*,.srt,.vtt,.txt,.md" hidden>
          </div>
        </div>

        <div id="mode-youtube" style="display:none">
          <label class="field-label">YouTube veya Video URL'si</label>
          <input id="ytUrl" type="url" placeholder="https://www.youtube.com/watch?v=...">
          <label class="row" style="margin-top:8px;font-size:13px;cursor:pointer">
            <input id="ytSubs" type="checkbox" checked style="width:auto"> Mevcut altyazı varsa hızlıca kullan (yoksa sesi indirip Whisper çalıştır)
          </label>
        </div>

        <div id="mode-mic" style="display:none">
          <div class="card" style="background:var(--bg-input);text-align:center">
            <div id="micStatus" style="margin-bottom:12px;color:var(--text-muted)">Mikrofon kaydı başlatmaya hazır</div>
            <div class="row" style="justify-content:center">
              <button class="btn btn-primary" id="btnStartRec" onclick="startMic()">🎙️ Kaydı Başlat</button>
              <button class="btn btn-danger" id="btnStopRec" onclick="stopMic()" disabled>⏹️ Durdur &amp; Hazırla</button>
            </div>
            <audio id="micPreview" controls style="margin-top:12px;width:100%;max-width:420px;display:none"></audio>
          </div>
        </div>

        <div class="grid-4" style="margin-top:16px">
          <div><label class="field-label">Özet Şablonu</label>
            <select id="bcTemplate">
              <option value="meeting">Toplantı Notu (Kararlar + Aksiyonlar)</option>
              <option value="lecture">Ders / Eğitim Notu</option>
              <option value="video">Video / Podcast Özeti</option>
              <option value="tldr">Hızlı Özet (TL;DR)</option>
            </select>
          </div>
          <div><label class="field-label">Özetleme Motoru</label>
            <select id="bcProvider">
              <option value="auto">Otomatik (Ollama → API → Çevrimdışı)</option>
              <option value="ollama">Ollama (Lokal LLM)</option>
              <option value="gemini">Gemini API</option>
              <option value="groq">Groq API</option>
              <option value="openai">OpenAI API</option>
              <option value="offline">Çevrimdışı Akıllı Motor</option>
            </select>
          </div>
          <div><label class="field-label">Whisper Modeli</label>
            <select id="bcModel">
              <option value="tiny">Tiny (En hızlı)</option>
              <option value="base">Base (Hızlı)</option>
              <option value="small" selected>Small (Türkçe Önerilen)</option>
              <option value="medium">Medium (Yüksek Doğruluk)</option>
              <option value="large-v3-turbo">Large-v3-Turbo</option>
            </select>
          </div>
          <div><label class="field-label">Konuşma Dili</label>
            <select id="bcLang">
              <option value="auto">Otomatik Algıla</option>
              <option value="tr">Türkçe (tr)</option>
              <option value="en">İngilizce (en)</option>
              <option value="de">Almanca (de)</option>
            </select>
          </div>
        </div>

        <div class="row" style="margin-top:14px;justify-content:space-between">
          <div class="row" style="flex:1">
            <input id="bcInstr" type="text" placeholder="Ek talimat (isteğe bağlı, ör. 'Özellikle bütçe rakamlarını vurgula')" style="flex:1;min-width:260px">
            <label class="row" style="font-size:13px;cursor:pointer"><input id="bcVault" type="checkbox" style="width:auto"> MindVault'a otomatik kaydet</label>
          </div>
          <button class="btn btn-primary" id="btnStartJob" onclick="startProcess()">⚡ Yazıya Dök &amp; Özetle</button>
        </div>

        <div class="progress-wrap" id="progWrap">
          <div class="row" style="justify-content:space-between;font-size:12.5px;margin-bottom:6px">
            <span id="progMsg">İşleniyor...</span><strong id="progPct">0%</strong>
          </div>
          <div class="progress-bar"><div class="progress-fill" id="progFill"></div></div>
        </div>
      </div>

      <!-- RESULT WORKSPACE -->
      <div id="resultArea" style="display:none;margin-top:18px">
        <div class="card">
          <div class="row" style="justify-content:space-between">
            <div>
              <h3 id="resTitle" style="margin:0"></h3>
              <div id="resMeta" style="font-size:12px;color:var(--text-muted);margin-top:4px"></div>
            </div>
            <div class="row">
              <button class="btn btn-primary btn-sm" onclick="sendCurrentToVault()">🧠 MindVault'a Kaydet</button>
              <a class="btn btn-sm" id="dlMd">⬇️ .md</a>
              <a class="btn btn-sm" id="dlSrt">⬇️ .srt</a>
              <a class="btn btn-sm" id="dlVtt">⬇️ .vtt</a>
              <a class="btn btn-sm" id="dlTxt">⬇️ .txt</a>
              <button class="btn btn-danger btn-sm" onclick="deleteCurrentSession()">🗑️</button>
            </div>
          </div>
          <audio id="sessionPlayer" controls style="width:100%;margin-top:12px;display:none"></audio>
        </div>

        <div class="result-grid">
          <div class="summary-box">
            <div class="row" style="justify-content:space-between;margin-bottom:10px">
              <strong>✨ Yapılandırılmış Özet</strong>
              <button class="btn btn-sm" onclick="copySummary()">📋 Özeti Kopyala</button>
            </div>
            <div id="resSummary"></div>
          </div>
          <div class="transcript-box">
            <div class="row" style="justify-content:space-between">
              <strong>📜 Zaman Damgalı Transkript</strong>
              <input id="segFilter" type="text" placeholder="Transkriptte ara..." style="width:170px;padding:5px 9px;font-size:12px" oninput="renderSegments()">
            </div>
            <div class="segments-scroll" id="segmentsList"></div>
          </div>
        </div>
      </div>
    </section>
  </main>
</div>

<!-- SETTINGS MODAL -->
<div class="modal-backdrop" id="cfgModal" onclick="if(event.target===this)this.classList.remove('show')">
  <div class="modal">
    <h3 style="margin-top:0">⚙️ Özetleme Motorları &amp; API Ayarları</h3>
    <p style="font-size:12.5px;color:var(--text-muted)">Ayarlar yalnızca bilgisayarınızda (<code>%LOCALAPPDATA%\\myTools\\config.json</code>) saklanır, GitHub'a asla yüklenmez.</p>
    <div class="grid-2">
      <div><label class="field-label">Ollama URL (Lokal)</label><input id="cfgOllamaUrl" type="text"></div>
      <div><label class="field-label">Ollama Model (boş=otomatik)</label><input id="cfgOllamaModel" type="text" placeholder="Ör: qwen2.5:7b, llama3.1"></div>
      <div><label class="field-label">Gemini API Anahtarı</label><input id="cfgGeminiKey" type="password" placeholder="Değiştirmek için girin"></div>
      <div><label class="field-label">Gemini Model</label><input id="cfgGeminiModel" type="text"></div>
      <div><label class="field-label">Groq API Anahtarı</label><input id="cfgGroqKey" type="password" placeholder="Değiştirmek için girin"></div>
      <div><label class="field-label">Groq Model</label><input id="cfgGroqModel" type="text"></div>
      <div><label class="field-label">OpenAI API Anahtarı</label><input id="cfgOpenaiKey" type="password" placeholder="Değiştirmek için girin"></div>
      <div><label class="field-label">OpenAI Model</label><input id="cfgOpenaiModel" type="text"></div>
    </div>
    <div class="row" style="justify-content:flex-end;margin-top:16px">
      <button class="btn" onclick="document.getElementById('cfgModal').classList.remove('show')">Kapat</button>
      <button class="btn btn-primary" onclick="saveSettings()">Kaydet</button>
    </div>
  </div>
</div>

<div class="toast-container" id="toasts"></div>

<script>
let activeMode = 'file';
let selectedFile = null;
let recordedBlob = null;
let mediaRecorder = null;
let recChunks = [];
let currentSession = null;

function esc(s) {{ return String(s||'').replace(/[&<>"']/g, m => ({{'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}}[m])); }}
function fmtDur(sec) {{
  const s = Math.max(0, Math.floor(sec || 0));
  const h = Math.floor(s/3600), m = Math.floor((s%3600)/60), r = s%60;
  return h ? `${{String(h).padStart(2,'0')}}:${{String(m).padStart(2,'0')}}:${{String(r).padStart(2,'0')}}`
           : `${{String(m).padStart(2,'0')}}:${{String(r).padStart(2,'0')}}`;
}}
function toast(msg, type='info') {{
  const d = document.createElement('div'); d.className = 'toast ' + type; d.textContent = msg;
  document.getElementById('toasts').appendChild(d); setTimeout(() => d.remove(), 4000);
}}

function setMode(m, btn) {{
  activeMode = m;
  document.querySelectorAll('.mode-tab').forEach(b => b.classList.remove('active'));
  btn.classList.add('active');
  ['file','youtube','mic'].forEach(k => document.getElementById('mode-' + k).style.display = k === m ? 'block' : 'none');
}}

function showNewWorkspace() {{
  currentSession = null;
  document.getElementById('resultArea').style.display = 'none';
  document.getElementById('ingestCard').scrollIntoView({{ behavior: 'smooth' }});
}}

const mi = document.getElementById('mediaInput');
mi.addEventListener('change', () => {{
  selectedFile = mi.files[0] || null;
  document.getElementById('selectedFileName').textContent = selectedFile ? `${{selectedFile.name}} (${{(selectedFile.size/1024/1024).toFixed(2)}} MB)` : '';
}});
const dz = document.getElementById('bcDrop');
dz.addEventListener('dragover', e => {{ e.preventDefault(); dz.classList.add('dragover'); }});
dz.addEventListener('dragleave', () => dz.classList.remove('dragover'));
dz.addEventListener('drop', e => {{
  e.preventDefault(); dz.classList.remove('dragover');
  selectedFile = e.dataTransfer.files[0] || null;
  document.getElementById('selectedFileName').textContent = selectedFile ? selectedFile.name : '';
}});

async function startMic() {{
  try {{
    const stream = await navigator.mediaDevices.getUserMedia({{ audio: true }});
    recChunks = [];
    mediaRecorder = new MediaRecorder(stream);
    mediaRecorder.ondataavailable = e => {{ if (e.data.size) recChunks.push(e.data); }};
    mediaRecorder.onstop = () => {{
      recordedBlob = new Blob(recChunks, {{ type: 'audio/webm' }});
      const p = document.getElementById('micPreview');
      p.src = URL.createObjectURL(recordedBlob); p.style.display = 'inline-block';
      document.getElementById('micStatus').textContent = 'Kayıt hazır! "Yazıya Dök & Özetle" butonuna tıklayın.';
      stream.getTracks().forEach(t => t.stop());
    }};
    mediaRecorder.start();
    document.getElementById('btnStartRec').disabled = true;
    document.getElementById('btnStopRec').disabled = false;
    document.getElementById('micStatus').innerHTML = '<span class="rec-dot"></span> Kaydediliyor...';
  }} catch (err) {{ toast('Mikrofon erişilemedi: ' + err.message, 'error'); }}
}}
function stopMic() {{
  if (mediaRecorder && mediaRecorder.state !== 'inactive') mediaRecorder.stop();
  document.getElementById('btnStartRec').disabled = false;
  document.getElementById('btnStopRec').disabled = true;
}}

async function startProcess() {{
  const btn = document.getElementById('btnStartJob');
  const pw = document.getElementById('progWrap');
  try {{
    let jobId = null;
    if (activeMode === 'youtube') {{
      const url = document.getElementById('ytUrl').value.trim();
      if (!url) return toast('YouTube linki girin.', 'warning');
      const res = await fetch('/api/process/youtube', {{
        method: 'POST', headers: {{'Content-Type':'application/json'}},
        body: JSON.stringify({{
          url,
          template: document.getElementById('bcTemplate').value,
          provider: document.getElementById('bcProvider').value,
          model_size: document.getElementById('bcModel').value,
          language: document.getElementById('bcLang').value,
          prefer_subtitles: document.getElementById('ytSubs').checked,
          custom_instruction: document.getElementById('bcInstr').value,
          save_to_vault: document.getElementById('bcVault').checked,
        }})
      }});
      const d = await res.json();
      if (!res.ok) throw new Error(d.detail);
      jobId = d.job_id;
    }} else {{
      const fileToSend = activeMode === 'mic'
        ? (recordedBlob ? new File([recordedBlob], `mikrofon_${{Date.now()}}.webm`, {{ type: 'audio/webm' }}) : null)
        : selectedFile;
      if (!fileToSend) return toast('Lütfen önce dosya seçin veya mikrofon kaydı alın.', 'warning');
      const fd = new FormData();
      fd.append('file', fileToSend);
      fd.append('template', document.getElementById('bcTemplate').value);
      fd.append('provider', document.getElementById('bcProvider').value);
      fd.append('model_size', document.getElementById('bcModel').value);
      fd.append('language', document.getElementById('bcLang').value);
      fd.append('custom_instruction', document.getElementById('bcInstr').value);
      fd.append('save_to_vault', document.getElementById('bcVault').checked);
      const res = await fetch('/api/process/file', {{ method: 'POST', body: fd }});
      const d = await res.json();
      if (!res.ok) throw new Error(d.detail);
      jobId = d.job_id;
    }}

    btn.disabled = true;
    pw.classList.add('show');
    pollJob(jobId);
  }} catch (err) {{
    toast(err.message, 'error');
    btn.disabled = false;
  }}
}}

async function pollJob(jobId) {{
  const res = await fetch('/api/jobs/' + jobId);
  const job = await res.json();
  document.getElementById('progMsg').textContent = job.message || 'İşleniyor...';
  document.getElementById('progPct').textContent = (job.progress || 0) + '%';
  document.getElementById('progFill').style.width = (job.progress || 0) + '%';

  if (job.status === 'done') {{
    document.getElementById('btnStartJob').disabled = false;
    toast('Özetleme tamamlandı!', 'success');
    await loadHistory();
    await openSession(job.session.id);
    setTimeout(() => document.getElementById('progWrap').classList.remove('show'), 1500);
  }} else if (job.status === 'error') {{
    document.getElementById('btnStartJob').disabled = false;
    toast('Hata: ' + job.error, 'error');
  }} else {{
    setTimeout(() => pollJob(jobId), 700);
  }}
}}

async function loadHistory() {{
  const d = await (await fetch('/api/sessions')).json();
  const list = document.getElementById('historyList');
  list.innerHTML = d.sessions.map(s => `
    <div class="hist-item ${{currentSession && currentSession.id === s.id ? 'active' : ''}}" onclick="openSession(${{s.id}})">
      <h4>${{esc(s.title)}}</h4>
      <div class="meta"><span>${{fmtDur(s.duration_sec)}} • ${{esc(s.template)}}</span><span>${{esc(s.provider_used.split(':')[0])}}</span></div>
    </div>`).join('') || '<div style="font-size:12px;color:var(--text-dim);padding:10px">Henüz kayıt yok.</div>';
}}

async function openSession(id) {{
  const res = await fetch('/api/sessions/' + id);
  if (!res.ok) return;
  const s = (await res.json()).session;
  currentSession = s;
  document.getElementById('resultArea').style.display = 'block';
  document.getElementById('resTitle').textContent = s.title;
  document.getElementById('resMeta').textContent = `Süre: ${{fmtDur(s.duration_sec)}} • Dil: ${{s.language || '-'}} • Motor: ${{s.provider_used}} • ${{s.created_at}}`;
  document.getElementById('resSummary').innerHTML = s.summary_html || '';
  document.getElementById('dlMd').href = `/api/sessions/${{s.id}}/export/md`;
  document.getElementById('dlSrt').href = `/api/sessions/${{s.id}}/export/srt`;
  document.getElementById('dlVtt').href = `/api/sessions/${{s.id}}/export/vtt`;
  document.getElementById('dlTxt').href = `/api/sessions/${{s.id}}/export/txt`;

  const player = document.getElementById('sessionPlayer');
  if (s.has_media) {{ player.src = `/api/sessions/${{s.id}}/media`; player.style.display = 'block'; }}
  else {{ player.style.display = 'none'; player.removeAttribute('src'); }}

  renderSegments();
  loadHistory();
}}

function renderSegments() {{
  if (!currentSession) return;
  const q = document.getElementById('segFilter').value.trim().toLowerCase();
  const segs = (currentSession.segments || []).filter(s => !q || s.text.toLowerCase().includes(q));
  document.getElementById('segmentsList').innerHTML = segs.map(s => `
    <div class="seg-row" onclick="seekTo(${{s.start}})">
      <span class="seg-time">${{fmtDur(s.start)}}</span>
      <span>${{esc(s.text)}}</span>
    </div>`).join('') || '<div style="color:var(--text-dim);padding:12px">Eşleşen satır yok.</div>';
}}

function seekTo(sec) {{
  const player = document.getElementById('sessionPlayer');
  if (player.style.display !== 'none') {{ player.currentTime = sec; player.play(); }}
}}

function copySummary() {{
  if (!currentSession) return;
  navigator.clipboard.writeText(currentSession.summary_markdown || '');
  toast('Markdown özet kopyalandı!', 'success');
}}

async function sendCurrentToVault() {{
  if (!currentSession) return;
  const res = await fetch(`/api/sessions/${{currentSession.id}}/send-to-vault`, {{ method: 'POST' }});
  const d = await res.json();
  if (!res.ok) return toast(d.detail || 'Kaydedilemedi', 'error');
  toast(`MindVault'a kaydedildi (#${{d.vault_item_id}})!`, 'success');
}}

async function deleteCurrentSession() {{
  if (!currentSession || !confirm('Bu oturum silinsin mi?')) return;
  await fetch('/api/sessions/' + currentSession.id, {{ method: 'DELETE' }});
  toast('Silindi', 'success');
  showNewWorkspace();
  loadHistory();
}}

async function openSettings() {{
  const d = await (await fetch('/api/config')).json();
  const c = d.config;
  document.getElementById('cfgOllamaUrl').value = c.ollama_url || '';
  document.getElementById('cfgOllamaModel').value = c.ollama_model || '';
  document.getElementById('cfgGeminiModel').value = c.gemini_model || '';
  document.getElementById('cfgGroqModel').value = c.groq_model || '';
  document.getElementById('cfgOpenaiModel').value = c.openai_model || '';
  document.getElementById('cfgGeminiKey').value = '';
  document.getElementById('cfgGroqKey').value = '';
  document.getElementById('cfgOpenaiKey').value = '';
  document.getElementById('cfgModal').classList.add('show');
}}

async function saveSettings() {{
  const payload = {{
    ollama_url: document.getElementById('cfgOllamaUrl').value.trim(),
    ollama_model: document.getElementById('cfgOllamaModel').value.trim(),
    gemini_api_key: document.getElementById('cfgGeminiKey').value.trim(),
    gemini_model: document.getElementById('cfgGeminiModel').value.trim(),
    groq_api_key: document.getElementById('cfgGroqKey').value.trim(),
    groq_model: document.getElementById('cfgGroqModel').value.trim(),
    openai_api_key: document.getElementById('cfgOpenaiKey').value.trim(),
    openai_model: document.getElementById('cfgOpenaiModel').value.trim(),
  }};
  await fetch('/api/config', {{ method: 'POST', headers: {{'Content-Type':'application/json'}}, body: JSON.stringify(payload) }});
  toast('Ayarlar kaydedildi!', 'success');
  document.getElementById('cfgModal').classList.remove('show');
  loadHealth();
}}

async function loadHealth() {{
  const h = await (await fetch('/api/health')).json();
  const p = h.providers;
  const badges = [
    `<span class="badge ${{h.ffmpeg?'badge-success':'badge-warning'}}">${{h.ffmpeg?'✓ FFmpeg':'⚠ FFmpeg Yok'}}</span>`,
    `<span class="badge ${{p.ollama.available?'badge-success':''}}">${{p.ollama.available?'✓ Ollama ('+p.ollama.models[0]+')':'Ollama Kapalı'}}</span>`,
    `<span class="badge badge-success">✓ Çevrimdışı Özet</span>`,
  ];
  document.getElementById('providerBadges').innerHTML = badges.join('');
}}

loadHealth();
loadHistory();
</script>
</body>
</html>"""
