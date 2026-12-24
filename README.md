# myTools — Kişisel Üretkenlik Araçları Paketi

Tamamen **yerel (offline-first)**, gizlilik odaklı ve reklamsız 3 masaüstü + CLI aracı:

| Araç | EXE / Komut | Ne Yapar? |
|---|---|---|
| **sscDocTool** | `sscDocTool.exe` / `sscDocTool-cli.exe` | Hepsi Bir Arada Güvenli PDF Editörü, Çoklu Belge Düzenleyici (`DOCX`, `Markdown`, `TXT`, `CSV`, `JSON`, `YAML`, `XLSX`, `HTML`, Kod) ve Dosya Atölyesi (Toplu PDF, Görsel, Çevrimdışı OCR, Ses/Video FFmpeg, Veri/Belge Dönüştürme, ZIP/7Z Arşiv, Klasör & Kopya Avcısı, Hash/AES-256/Diff, Reçeteler) |
| **MindVault** | `mindvault.exe` | Kişisel Bilgi Arşivi (Notlar, Web Clipper, PDF/DOCX/Klasör İndeksleyici, FTS5 + Anlamsal Arama, Bilgi Grafiği, RAG Soru-Cevap) |
| **BriefCast** | `briefcast.exe` | Ses / Video / Toplantı Özetleyici (Yerel Whisper, YouTube & Mikrofon Kaydı, Ollama/API/Çevrimdışı Özet, MindVault Entegrasyonu) |

---

## İkili Çalışma Modu (EXE Masaüstü Arayüzü + Doğrudan CLI)

- **Çift tıkla** (veya Windows *Birlikte Aç* ile bir belgeye tıkla) → Modern, koyu/açık temalı yerel masaüstü penceresi açılır; pencere kapatıldığında arka planda **hiçbir süreç bırakmadan** tüm bileşenleri (sunucu + izole tarayıcı alt süreçleri) temizce sonlandırır.
- **Komut satırından argümanla çalıştır** → Arayüz açmadan doğrudan terminalde çalışır (`--help` ve `--json` destekli).

```powershell
# dist klasörlerini kullanıcı PATH'ine ekleyerek her terminalden doğrudan çağırın
.\install_cli.ps1
```

---

## 1. sscDocTool (`sscDocTool.exe` + `sscDocTool-cli.exe`)

Eski *PDFStudio* ve *FileCraft* tek bir sertleştirilmiş amiral gemisi uygulamada birleştirildi ve tüm metin/ofis belgelerini açıp düzenleme yeteneğiyle genişletildi:

- **Sıfır Komut Penceresi & Sıfır Arka Plan İzi:** `sscDocTool.exe` saf Windows GUI (`IMAGE_SUBSYSTEM_WINDOWS_GUI`) ve özel ikonla derlenir; çift tıklandığında siyah konsol penceresi açılmaz. Pencere kapatıldığında Win32 Job Object + yaşam döngüsü kalp atışı (`pagehide` / `heartbeat`) mekanizması hem yerel sunucuyu hem izole Edge alt süreçlerini anında sonlandırır. Komut satırı işlemleri için aynı `_internal` klasörünü paylaşan `sscDocTool-cli.exe` yer alır.
- **Belge Stüdyosu — PDF Okuyucu & Editör:**
  - **Doğrudan Yerinde Metin Düzenleme & Bul-Değiştir:** *Metin Düzenle* modunda (veya *Oku* modunda çift tıklayarak) PDF üzerindeki herhangi bir yazıya tıklayıp orijinal punto, renk, yazı tipi ve arka plan grafiğini koruyarak değiştirebilirsiniz (`"Merhaba benim adım Said."` → `"Merhaba Said ben!"`).
  - **Okuma & İşaretleme:** Yüksek DPI render, Normal / Sepya / Gece Okuma modları, yeni Türkçe metin ekleme, vurgulama, serbest kalem çizimi, şekiller/oklar, yapışkan yorum notu, **gerçek kalıcı sansürleme (redaksiyon)**, dijital imza & damga, AcroForm doldurma/düzleştirme, sürükle-bırak sayfa sıralama, filigran/sayfa no, sıkıştırma, çevrimdışı OCR ve **9 adımlı etkileşimli tanıtım turu**.
- **Belge Stüdyosu — Çoklu Metin & Ofis Belgesi Editörü:**
  - `.docx`, `.md`, `.txt`, `.csv`, `.tsv`, `.json`, `.yaml`, `.toml`, `.html`, `.xml`, `.xlsx` ve kod dosyalarını doğrudan açın, bölünmüş canlı önizleme (`<iframe sandbox="">`) ile düzenleyin, JSON/YAML otomatik biçimlendirin, `.docx`/`.xlsx`/`.pdf`/metin olarak kaydedin veya **tek tıkla Türkçe Unicode PDF'e dönüştürüp doğrudan PDF Editöründe açın**.
- **Dosya Atölyesi (Entegre 9 Stüdyo):**
  - **Toplu PDF İşlemleri:** Birleştir, böl, sıkıştır, PDF ↔ Görsel, metin/Markdown çıkarma, döndür/sil, filigran, AES-256 şifreleme/kilit açma, metadata temizleme.
  - **Görsel Stüdyosu:** Toplu format dönüştürme (WebP, JPG, PNG, HEIC, ICO, TIFF, PDF), boyutlandırma, hedef KB sıkıştırma, EXIF/GPS temizleme, kolaj, favicon paketi.
  - **Çevrimdışı OCR:** Görsellerden ve taranmış PDF'lerden RapidOCR (ONNX) ile metin çıkarma ve tek tıkla Belge Editörüne aktarma.
  - **Ses & Video (FFmpeg):** Video sıkıştırma, ses çıkarma (MP3/WAV/FLAC/M4A/OGG + normalize), kırpma, optimize GIF.
  - **Veri & Belge Dönüştürme:** CSV ↔ JSON ↔ XLSX ↔ YAML ↔ TOML ↔ MD ↔ HTML ↔ DOCX ↔ PDF.
  - **Arşiv, Klasör, Güvenlik & Reçeteler:** ZIP/TAR.GZ/7Z, önizlemeli toplu yeniden adlandırma, SHA-256 kopya avcısı, klasör düzenleyici, MD5/SHA-256/SHA-512 hash, AES-256-GCM şifreleme, dosya farkı (diff) ve hazır çok adımlı reçeteler.
- **Güvenlik Mimarisi:** PDF JavaScript motoru barındırmaz; tek kullanımlık `/auth/{token}` el sıkışması + `HttpOnly; SameSite=Strict` çerez (`sscdoctool_sid`) + `X-sscDocTool-CSRF` + localhost `Host`/Same-Origin doğrulama + katı `script-src 'self'` CSP + yerleşik **PDF Güvenlik Denetçisi & Temizleyici** + atomik dosya kaydı.

### Örnek CLI Komutları
```powershell
sscDocTool rapor.pdf                                                       # Komut penceresiz doğrudan PDF editörde açar
sscDocTool notlar.docx                                                     # Komut penceresiz doğrudan belge editöründe açar
sscDocTool-cli replace belge.pdf -f "Merhaba benim adım Said." -r "Merhaba Said ben!" -o yeni.pdf
sscDocTool-cli doc-convert rapor.docx -o rapor.pdf                         # Türkçe Unicode PDF dönüşümü
sscDocTool-cli audit supheli.pdf                                           # JS, otomatik eylem, ek ve metadata tarar
sscDocTool-cli sanitize supheli.pdf -o temiz.pdf --strip-links
sscDocTool-cli redact sozlesme.pdf -q "12345678901" -o sansurlu.pdf
sscDocTool-cli pdf merge a.pdf b.pdf -o birlesik.pdf
sscDocTool-cli image convert foto1.png foto2.jpg --to webp --width 1920 --strip-exif
sscDocTool-cli ocr taranmis.pdf -o metin.txt
sscDocTool-cli media audio toplanti.mp4 -o ses.mp3 --normalize
sscDocTool-cli data convert tablo.csv -o tablo.xlsx
sscDocTool-cli folder duplicates C:\Users\pc\Downloads
sscDocTool-cli security encrypt gizli.pdf -p "parolam"
sscDocTool-cli recipe run web-images *.png -o web_hazir
```

---

## 2. MindVault (`mindvault.exe`)

- **Çok Türlü Bilgi Saklama:** Markdown notlar, Web Clipper (makale metnini temiz çevrimdışı arşivler), PDF/DOCX/TXT/kod klasörü indeksleyici, Chrome/Edge yer imleri HTML içe aktarımı.
- **Akıllı Arama & Keşif:** SQLite FTS5 + Türkçe karakter toleranslı arama + çevrimdışı TF-IDF anlamsal yakınlık, `[[Wiki-Link]]` & geri bağlantılar, etkileşimli Bilgi Grafiği, sürüm geçmişi.
- **Arşivime Sor (RAG):** Kendi notlarınıza dayanarak kaynak göstererek yanıt verir (Ollama, Gemini, OpenAI veya %100 çevrimdışı mod).
- **Obsidian Uyumlu Dışa Aktarım:** YAML frontmatter'lı Markdown klasörü veya tek dosya JSON yedeği.

### Örnek CLI Komutları
```powershell
mindvault add "Proje Fikri" --body "Detaylar [[Mimari]] içinde #fikir" --collection "Projeler"
mindvault clip "https://example.com/makale" --tags "okuma,teknoloji"
mindvault import C:\Belgelerim\Notlar --recursive
mindvault search "mimari tasarim"
mindvault ask "Geçen haftaki toplantıda hangi kararlar alındı?"
mindvault export C:\Yedek\MindVault_MD --format markdown
```

---

## 3. BriefCast (`briefcast.exe`)

- **Girdiler:** Yerel ses/video dosyaları (MP3, WAV, M4A, MP4, MKV, WebM...), YouTube / web video linkleri (`yt-dlp`), tarayıcı içi canlı mikrofon kaydı, hazır `.srt` / `.vtt` / `.txt` dosyaları.
- **Yerel Transkripsiyon:** `faster-whisper` (CTranslate2, VAD filtreli, Türkçe destekli). İlk kullanımda seçilen model `%LOCALAPPDATA%\myTools\models\` klasörüne indirilir.
- **Akıllı Özetleme:** Otomatik olarak **Ollama** (lokal LLM) → **Gemini / Groq / OpenAI API** → **Yerleşik Çevrimdışı Özetleyici** sırasıyla çalışır. Toplantı Notu, Ders Notu, Video/Podcast ve TL;DR şablonları.
- **MindVault Köprüsü:** Tek tıkla (veya `--save-to-vault` ile) özet + zaman damgalı transkript doğrudan MindVault'a kaydedilir.

### Örnek CLI Komutları
```powershell
briefcast transcribe toplanti.mp4 --model small --lang tr --format srt -o toplanti.srt
briefcast summarize toplanti.mp4 --template meeting --save-to-vault -o ozet.md
briefcast youtube "https://www.youtube.com/watch?v=..." --template video --save-to-vault
briefcast providers
briefcast history
```

---

## Geliştirme, Test ve EXE Derleme

```powershell
# 1. Sanal ortam ve bağımlılıklar (Python 3.12)
py -3.12 -m venv .venv
.\.venv\Scripts\pip.exe install -r requirements.txt

# 2. Tüm otomatik testleri çalıştır
.\.venv\Scripts\pytest.exe -v

# 3. Bağımsız .exe dosyalarını derle (anında açılış için --onedir; tek dosya için -OneFile)
.\build_all.ps1
# Çıktılar:
#   dist\sscdoctool\sscDocTool.exe + sscDocTool-cli.exe (+ dist\sscDocTool.lnk)
#   dist\mindvault\mindvault.exe                        (+ dist\MindVault.lnk)
#   dist\briefcast\briefcast.exe                        (+ dist\BriefCast.lnk)

# 4. Her terminalden doğrudan çağırmak için PATH'e ekle
.\install_cli.ps1
```

## Veri ve Ayar Konumları

Kullanıcı veritabanları, indirilen modeller ve kişisel API ayarları **repo dışında** `%LOCALAPPDATA%\myTools\` altında tutulur; GitHub'a asla yüklenmez.
