"""Multi-provider summarization engine (Ollama, Gemini, OpenAI, Groq, and 100% Offline Smart Summarizer)."""

from __future__ import annotations

import math
import re
from collections import Counter
from typing import Any, Optional

import httpx

from mytools_common.config import load_config
from mytools_common.text_utils import format_duration, tr_fold

TEMPLATES: dict[str, dict[str, str]] = {
    "meeting": {
        "name": "Toplantı Notu",
        "prompt": (
            "Aşağıdaki toplantı transkriptini Türkçe olarak yapılandırılmış şekilde özetle:\n"
            "## Yönetici Özeti\n(3-4 cümlede toplantının ana özeti)\n"
            "## Alınan Kararlar\n(Madde madde net kararlar)\n"
            "## Aksiyon Maddeleri\n(Kim / Ne yapacak / Varsa tarih)\n"
            "## Öne Çıkan Konu Başlıkları\n(Ana tartışma noktaları)\n"
            "## Açık Sorular & Riskler\n(Varsa bekleyen konular)"
        ),
    },
    "lecture": {
        "name": "Ders / Eğitim Notu",
        "prompt": (
            "Aşağıdaki ders/eğitim kaydını Türkçe çalışma notuna dönüştür:\n"
            "## Konu Özeti\n## Temel Kavramlar & Tanımlar\n## Madde Madde Ders Notları\n## Kendini Test Et (3-5 Çalışma Sorusu)"
        ),
    },
    "video": {
        "name": "Video / Podcast Özeti",
        "prompt": (
            "Aşağıdaki video/podcast transkriptini Türkçe özetle:\n"
            "## Ana Fikir (TL;DR)\n## Öne Çıkan Noktalar\n## Bölümler & Zaman Damgaları\n## Dikkat Çeken Alıntılar / Çıkarımlar"
        ),
    },
    "tldr": {
        "name": "Hızlı Özet (TL;DR)",
        "prompt": "Aşağıdaki metni en kritik 5 madde ve 2 cümlelik özetle Türkçe olarak damıt.",
    },
}

_SENT_SPLIT_RE = re.compile(r"(?<=[.!?])\s+|\n+")
_WORD_RE = re.compile(r"[a-z0-9]{3,}")
_ACTION_KEYWORDS = (
    "yapilacak", "yapacag", "lazim", "gerek", "karar", "hedef", "plan", "hafta",
    "yarin", "teslim", "kontrol", "hazirla", "gonder", "tamamla", "oncelik", "aksiyon",
    "todo", "action", "deadline", "decide", "must", "should", "need to", "will ",
)
_STOPWORDS = {
    "bir", "veya", "ama", "fakat", "ancak", "icin", "gibi", "daha", "cok", "yani", "iste",
    "sey", "bunu", "bunun", "sadece", "olarak", "olan", "oldu", "var", "yok", "evet", "hayir",
    "tamam", "simdi", "burada", "orada", "biz", "siz", "ben", "sen", "onlar", "kadar", "sonra",
    "the", "and", "that", "this", "with", "from", "have", "they", "what", "about", "just",
}


def check_providers() -> dict[str, Any]:
    """Inspect available summarization backends on this machine."""
    cfg = load_config()
    ollama_url = (cfg.get("ollama_url") or "http://127.0.0.1:11434").rstrip("/")
    ollama_models: list[str] = []
    ollama_ok = False
    try:
        r = httpx.get(f"{ollama_url}/api/tags", timeout=0.6)
        if r.status_code == 200:
            ollama_ok = True
            ollama_models = [m.get("name") for m in r.json().get("models", []) if m.get("name")]
    except Exception:
        pass

    return {
        "ollama": {"available": ollama_ok and bool(ollama_models), "running": ollama_ok, "url": ollama_url, "models": ollama_models},
        "gemini": {"available": bool(cfg.get("gemini_api_key")), "model": cfg.get("gemini_model")},
        "openai": {"available": bool(cfg.get("openai_api_key")), "model": cfg.get("openai_model")},
        "groq": {"available": bool(cfg.get("groq_api_key")), "model": cfg.get("groq_model")},
        "offline": {"available": True, "label": "Yerleşik Çevrimdışı Özetleyici (Her zaman hazır)"},
    }


def _offline_smart_summarize(
    text: str,
    segments: list[dict[str, Any]],
    template: str = "meeting",
    title: str = "",
) -> dict[str, Any]:
    """100% offline Turkish-aware extractive summarizer + keyword/chapter/action-item extractor."""
    raw_sentences = [s.strip() for s in _SENT_SPLIT_RE.split(text) if len(s.strip()) >= 18]
    if not raw_sentences and text.strip():
        raw_sentences = [text.strip()]

    # Term frequency & IDF-like sentence scoring
    word_freq: Counter[str] = Counter()
    sent_tokens: list[list[str]] = []
    for sent in raw_sentences:
        toks = [w for w in _WORD_RE.findall(tr_fold(sent)) if w not in _STOPWORDS]
        sent_tokens.append(toks)
        word_freq.update(toks)

    top_keywords = [w for w, _ in word_freq.most_common(10)]
    max_freq = max(word_freq.values()) if word_freq else 1

    scored: list[tuple[int, float, str]] = []
    n = max(1, len(raw_sentences))
    for idx, (sent, toks) in enumerate(zip(raw_sentences, sent_tokens)):
        if not toks:
            continue
        tf_score = sum(word_freq[w] / max_freq for w in set(toks)) / (math.sqrt(len(toks)) + 1.0)
        # Slight boost for opening/closing sentences and decision cues
        pos_boost = 1.15 if idx < max(2, n * 0.12) or idx > n * 0.88 else 1.0
        folded = tr_fold(sent)
        act_boost = 1.25 if any(k in folded for k in _ACTION_KEYWORDS) else 1.0
        scored.append((idx, tf_score * pos_boost * act_boost, sent))

    k_summary = min(max(3, len(raw_sentences) // 4), 8)
    top_scored = sorted(scored, key=lambda x: x[1], reverse=True)[:k_summary]
    key_points = [s for _, _, s in sorted(top_scored, key=lambda x: x[0])]

    # Extract action/decision candidates
    actions = []
    for sent in raw_sentences:
        folded = tr_fold(sent)
        if any(kw in folded for kw in _ACTION_KEYWORDS):
            if sent not in actions:
                actions.append(sent)
    actions = actions[:8]

    # Build time-based chapters from segments
    chapters: list[dict[str, str]] = []
    if segments:
        total_dur = segments[-1].get("end", 0) or 0
        bucket_count = min(6, max(1, int(total_dur // 120) + 1)) if total_dur > 60 else min(3, len(segments))
        step = max(1, len(segments) // max(1, bucket_count))
        for i in range(0, len(segments), step):
            seg = segments[i]
            snippet = seg["text"][:110].strip()
            chapters.append({"time": format_duration(seg["start"]), "summary": snippet})

    # Format clean Markdown according to template
    t_name = TEMPLATES.get(template, TEMPLATES["meeting"])["name"]
    md_parts = [f"# {title or 'Özet'} ({t_name})\n"]
    md_parts.append("## Ana Özet")
    md_parts.append(" ".join(key_points[:3]) if key_points else "Özetlenecek yeterli metin bulunamadı.")

    if key_points:
        md_parts.append("\n## Öne Çıkan Noktalar")
        md_parts.extend(f"- {pt}" for pt in key_points)

    if actions:
        md_parts.append("\n## Tespit Edilen Kararlar & Aksiyonlar")
        md_parts.extend(f"- [ ] {act}" for act in actions)

    if chapters:
        md_parts.append("\n## Zaman Damgalı Bölümler")
        md_parts.extend(f"- **{ch['time']}** — {ch['summary']}" for ch in chapters)

    if top_keywords:
        md_parts.append("\n## Anahtar Kelimeler")
        md_parts.append(", ".join(f"`{kw}`" for kw in top_keywords))

    return {
        "provider_used": "offline-smart",
        "template": template,
        "summary_markdown": "\n".join(md_parts),
        "keywords": top_keywords,
        "action_items": actions,
        "chapters": chapters,
    }


def summarize_transcript(
    text: str,
    *,
    segments: Optional[list[dict[str, Any]]] = None,
    template: str = "meeting",
    provider: str = "auto",
    title: str = "",
    custom_instruction: str = "",
) -> dict[str, Any]:
    """Summarize transcript text using Ollama, Gemini, OpenAI, Groq, or offline smart engine."""
    segs = segments or []
    tpl = TEMPLATES.get(template, TEMPLATES["meeting"])
    timestamped_excerpt = ""
    if segs:
        lines = [f"[{format_duration(s['start'])}] {s['text']}" for s in segs]
        timestamped_excerpt = "\n".join(lines)[:40_000]
    else:
        timestamped_excerpt = text[:40_000]

    extra = f"\nEk Kullanıcı Talimatı: {custom_instruction}\n" if custom_instruction else ""
    prompt = f"{tpl['prompt']}{extra}\n\nBAŞLIK: {title or 'Kayıt'}\n\nTRANSKRİPT:\n{timestamped_excerpt}"

    cfg = load_config()
    chosen = provider.lower()

    # 1. Ollama
    if chosen in ("auto", "ollama"):
        ollama_url = (cfg.get("ollama_url") or "http://127.0.0.1:11434").rstrip("/")
        info = check_providers()["ollama"]
        model = cfg.get("ollama_model") or (info["models"][0] if info["models"] else "")
        if info["available"] and model:
            try:
                resp = httpx.post(
                    f"{ollama_url}/api/generate",
                    json={"model": model, "prompt": prompt, "stream": False},
                    timeout=180.0,
                )
                resp.raise_for_status()
                md = resp.json().get("response", "").strip()
                if md:
                    offline_meta = _offline_smart_summarize(text, segs, template, title)
                    return {
                        "provider_used": f"ollama:{model}",
                        "template": template,
                        "summary_markdown": md,
                        "keywords": offline_meta["keywords"],
                        "action_items": offline_meta["action_items"],
                        "chapters": offline_meta["chapters"],
                    }
            except Exception:
                if chosen == "ollama":
                    raise

    # 2. Gemini
    if chosen in ("auto", "gemini") and cfg.get("gemini_api_key"):
        try:
            model = cfg.get("gemini_model") or "gemini-2.0-flash"
            url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={cfg['gemini_api_key']}"
            resp = httpx.post(url, json={"contents": [{"parts": [{"text": prompt}]}]}, timeout=90.0)
            resp.raise_for_status()
            md = resp.json()["candidates"][0]["content"]["parts"][0]["text"].strip()
            offline_meta = _offline_smart_summarize(text, segs, template, title)
            return {
                "provider_used": f"gemini:{model}",
                "template": template,
                "summary_markdown": md,
                "keywords": offline_meta["keywords"],
                "action_items": offline_meta["action_items"],
                "chapters": offline_meta["chapters"],
            }
        except Exception:
            if chosen == "gemini":
                raise

    # 3. Groq
    if chosen in ("auto", "groq") and cfg.get("groq_api_key"):
        try:
            model = cfg.get("groq_model") or "llama-3.3-70b-versatile"
            resp = httpx.post(
                "https://api.groq.com/openai/v1/chat/completions",
                headers={"Authorization": f"Bearer {cfg['groq_api_key']}"},
                json={"model": model, "messages": [{"role": "user", "content": prompt}]},
                timeout=90.0,
            )
            resp.raise_for_status()
            md = resp.json()["choices"][0]["message"]["content"].strip()
            offline_meta = _offline_smart_summarize(text, segs, template, title)
            return {
                "provider_used": f"groq:{model}",
                "template": template,
                "summary_markdown": md,
                "keywords": offline_meta["keywords"],
                "action_items": offline_meta["action_items"],
                "chapters": offline_meta["chapters"],
            }
        except Exception:
            if chosen == "groq":
                raise

    # 4. OpenAI
    if chosen in ("auto", "openai") and cfg.get("openai_api_key"):
        try:
            base = (cfg.get("openai_base_url") or "https://api.openai.com/v1").rstrip("/")
            model = cfg.get("openai_model") or "gpt-4o-mini"
            resp = httpx.post(
                f"{base}/chat/completions",
                headers={"Authorization": f"Bearer {cfg['openai_api_key']}"},
                json={"model": model, "messages": [{"role": "user", "content": prompt}]},
                timeout=90.0,
            )
            resp.raise_for_status()
            md = resp.json()["choices"][0]["message"]["content"].strip()
            offline_meta = _offline_smart_summarize(text, segs, template, title)
            return {
                "provider_used": f"openai:{model}",
                "template": template,
                "summary_markdown": md,
                "keywords": offline_meta["keywords"],
                "action_items": offline_meta["action_items"],
                "chapters": offline_meta["chapters"],
            }
        except Exception:
            if chosen == "openai":
                raise

    # 5. Offline Smart Fallback
    return _offline_smart_summarize(text, segs, template=template, title=title)
