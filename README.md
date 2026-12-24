# myTools — Kişisel Üretkenlik Araçları Paketi

Tamamen **yerel (offline-first)**, gizlilik odaklı ve reklamsız 4 masaüstü + CLI aracı:

| Araç | EXE / Komut | Ne Yapar? |
|---|---|---|
| **PDFStudio** | `pdfstudio.exe` | Güvenli Kişisel PDF Okuyucu & Editör (Okuma, Türkçe Metin/Değiştirme, Vurgula, Kalem, Şekil, Kalıcı Sansürleme, Dijital İmza, Form Doldurma, Sayfa Sıralama, OCR, PDF Tehdit Denetçisi & Temizleyici, Windows *Birlikte Aç*) |
| **FileCraft** | `filecraft.exe` | Hepsi Bir Arada Dosya İşleyici (PDF, Görsel, OCR, Video/Ses, Veri, Arşiv, Klasör/Kopya Avcısı, AES-256, Reçeteler) |
| **MindVault** | `mindvault.exe` | Kişisel Bilgi Arşivi (Notlar, Web Clipper, PDF/DOCX/Klasör İndeksleyici, FTS5 + Anlamsal Arama, Bilgi Grafiği, RAG Soru-Cevap) |
| **BriefCast** | `briefcast.exe` | Ses / Video / Toplantı Özetleyici (Yerel Whisper, YouTube & Mikrofon Kaydı, Ollama/API/Çevrimdışı Özet, MindVault Entegrasyonu) |

---

## İkili Çalışma Modu (EXE Masaüstü Arayüzü + Doğrudan CLI)

Her üç araç da tek bir bağımsız `.exe` dosyası olarak derlenir:
- **Çift tıkla** (veya argümansız çalıştır) → Modern, koyu/açık temalı yerel masaüstü uygulama penceresi açılır.
- **Komut satırından argümanla çalıştır** → Arayüz açmadan doğrudan terminalde çalışır (`--help` ve `--json` destekli).

```powershell
# İsteğe bağlı: dist klasörünü PATH'e ekleyerek her terminalden doğrudan çağırın
.\install_cli.ps1
```

---

## 1. FileCraft (`filecraft.exe`)

- **PDF Stüdyosu:** Birleştir, böl/sayfa çıkar, sıkıştır (`low`/`balanced`/`max`), PDF ↔ Görsel, metin/Markdown çıkarma, sayfa döndürme/silme, filigran + sayfa numarası, AES-256 şifreleme/kilit açma, metadata temizleme.
- **Görsel Stüdyosu:** Toplu format dönüştürme (WebP, JPG, PNG, HEIC, ICO, TIFF, PDF), yeniden boyutlandırma, hedef boyut (KB) sıkıştırma, EXIF/GPS temizleme, filtreler, filigran, kolaj, favicon paketi.
- **Çevrimdışı OCR:** Görsellerden ve taranmış PDF'lerden RapidOCR (ONNX) ile harici program gerekmeden metin çıkarma.
- **Ses & Video (FFmpeg):** Video sıkıştırma (CRF / 1080p-720p-480p), videodan ses çıkarma (MP3/WAV/FLAC/M4A/OGG + ses dengeleme), kırpma (trim), video → palet optimizasyonlu GIF.
- **Veri & Belge:** CSV ↔ JSON ↔ Excel (`.xlsx`) ↔ YAML ↔ TOML ↔ Markdown Tablo ↔ HTML; Markdown → HTML/PDF; DOCX → TXT/MD.
- **Arşiv & Klasör & Güvenlik:** ZIP/TAR.GZ/7Z, önizlemeli toplu yeniden adlandırma, SHA-256 kopya dosya avcısı, kategori/tarih bazlı klasör düzenleyici, MD5/SHA-256/SHA-512 hash doğrulama, AES-256-GCM dosya şifreleme, dosya farkı (diff), hazır çok adımlı reçeteler.

### Örnek CLI Komutları
```powershell
filecraft pdf merge a.pdf b.pdf -o birlesik.pdf
filecraft pdf compress rapor.pdf -o rapor_kucuk.pdf --level max
filecraft image convert foto1.png foto2.jpg --to webp --width 1920 --strip-exif
filecraft ocr taranmis.pdf -o metin.txt
filecraft media audio toplanti.mp4 -o ses.mp3 --normalize
filecraft data convert tablo.csv -o tablo.xlsx
filecraft folder duplicates C:\Users\pc\Downloads
filecraft folder rename C:\Foto --prefix tatil_ --numbering --apply
filecraft security encrypt gizli.pdf -p "parolam"
filecraft recipe run web-images *.png -o web_hazir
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

## 4. PDFStudio (`pdfstudio.exe`)

Günlük tüm PDF okuma, düzenleme, imzalama ve güvenlik ihtiyaçları için sıfırdan sertleştirilmiş kişisel PDF editörü:

- **Okuma & Gezinme:** Yüksek DPI render, Normal / Sepya / Gece Okuma modları, canlı sayfa önizlemeleri, İçindekiler (Outline) ağacı, tam metin arama (sayfa üzerinde sarı vurgulama), çoklu sekme ve **Windows "Birlikte Aç" / sürükle-bırak (`pdfstudio dosya.pdf`)** desteği.
- **Doğrudan Sayfa Üzerinde Düzenleme:** Türkçe Unicode fontlarla metin ekleme, mevcut metni kapatıp değiştirme, vurgulama, serbest kalem çizimi, şekiller (dikdörtgen, ok, çizgi, elips), yapışkan yorum notları, **gerçek kalıcı sansürleme (redaksiyon)**, çizilebilir/kayıtlı dijital imza & damga, 25 adımlı Geri Al/Yinele (`Ctrl+Z`/`Ctrl+Y`).
- **Formlar & Sayfa Yönetimi:** Doldurulabilir AcroForm algılama/doldurma/düzleştirme; sürükle-bırak sayfa sıralama, döndürme, çoğaltma, boş sayfa ekleme, başka PDF ile birleştirme, sayfa ayırma, filigran/üst-alt bilgi/sayfa no, sıkıştırma ve çevrimdışı OCR.
- **Güvenlik Mimarisi:** PDF JavaScript motoru barındırmaz (JS exploit koruması); tek kullanımlık oturum anahtarı + `HttpOnly; SameSite=Strict` çerez + `X-PDFStudio-CSRF` + localhost `Host`/Same-Origin doğrulama + katı `script-src 'self'` CSP; atomik dosya kaydı; yerleşik **PDF Güvenlik Denetçisi & Temizleyici** ve AES-256 şifreleme.

### Örnek CLI Komutları
```powershell
pdfstudio rapor.pdf                                    # Doğrudan editörde açar
pdfstudio audit supheli.pdf                            # JS, otomatik eylem, ek ve metadata tarar
pdfstudio sanitize supheli.pdf -o temiz.pdf --strip-links
pdfstudio redact sozlesme.pdf -q "12345678901" -o sansurlu.pdf
pdfstudio protect gizli.pdf -o sifreli.pdf -p "GucluParola"
pdfstudio compress buyuk.pdf -o kucuk.pdf --level max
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
#   dist\filecraft\filecraft.exe  (+ dist\FileCraft.lnk)
#   dist\mindvault\mindvault.exe  (+ dist\MindVault.lnk)
#   dist\briefcast\briefcast.exe  (+ dist\BriefCast.lnk)

# 4. Her terminalden doğrudan çağırmak için PATH'e ekle
.\install_cli.ps1
```

## Veri ve Ayar Konumları

Kullanıcı veritabanları, indirilen modeller ve kişisel API ayarları **repo dışında** `%LOCALAPPDATA%\myTools\` altında tutulur; GitHub'a asla yüklenmez.
