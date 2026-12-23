"""Ask-Your-Vault (RAG Q&A) supporting Ollama, Gemini, OpenAI, Groq, and 100% offline cited mode."""

from __future__ import annotations

from typing import Any, Optional

import httpx

from mytools_common.config import load_config

from .store import VaultStore


def _detect_ollama_model(base_url: str, preferred: str = "") -> Optional[str]:
    try:
        r = httpx.get(f"{base_url.rstrip('/')}/api/tags", timeout=2.0)
        if r.status_code == 200:
            models = [m.get("name") for m in r.json().get("models", []) if m.get("name")]
            if preferred and preferred in models:
                return preferred
            return models[0] if models else None
    except Exception:
        return None
    return None


def ask_vault(
    store: VaultStore,
    question: str,
    *,
    provider: str = "auto",
    top_k: int = 5,
) -> dict[str, Any]:
    """Answer a user question grounded in retrieved MindVault notes."""
    hits = store.search(question, limit=top_k)
    sources = [
        {
            "id": h["id"],
            "title": h["title"],
            "type": h["item_type"],
            "collection": h["collection"],
            "excerpt": (h["summary"] or h["content"] or "")[:360],
        }
        for h in hits
    ]
    if not hits:
        return {
            "question": question,
            "provider_used": "offline",
            "answer": "Arşivinizde bu soruyla eşleşen bir kayıt bulunamadı. Farklı anahtar kelimelerle aramayı deneyebilirsiniz.",
            "sources": [],
        }

    context_blocks = []
    for idx, h in enumerate(hits, 1):
        context_blocks.append(f"[Kaynak {idx}: {h['title']} (#{h['id']})]\n{(h['content'] or '')[:2200]}")
    context_text = "\n\n---\n\n".join(context_blocks)
    prompt = (
        "Sen kullanıcının kişisel bilgi arşivine dayalı çalışan bir asistansın. "
        "Yalnızca aşağıdaki arşiv kayıtlarına dayanarak Türkçe, net ve maddeli bir yanıt ver. "
        "Kullandığın her bilginin yanında [Kaynak X] şeklinde referans belirt.\n\n"
        f"ARŞİV KAYITLARI:\n{context_text}\n\nSORU: {question}"
    )

    cfg = load_config()
    chosen = provider.lower()

    # Try Ollama
    if chosen in ("auto", "ollama"):
        ollama_url = cfg.get("ollama_url") or "http://127.0.0.1:11434"
        model = _detect_ollama_model(ollama_url, cfg.get("ollama_model", ""))
        if model:
            try:
                resp = httpx.post(
                    f"{ollama_url.rstrip('/')}/api/generate",
                    json={"model": model, "prompt": prompt, "stream": False},
                    timeout=90.0,
                )
                resp.raise_for_status()
                return {
                    "question": question,
                    "provider_used": f"ollama:{model}",
                    "answer": resp.json().get("response", "").strip(),
                    "sources": sources,
                }
            except Exception:
                if chosen == "ollama":
                    raise

    # Try Gemini
    if chosen in ("auto", "gemini") and cfg.get("gemini_api_key"):
        try:
            model = cfg.get("gemini_model") or "gemini-2.0-flash"
            url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={cfg['gemini_api_key']}"
            resp = httpx.post(url, json={"contents": [{"parts": [{"text": prompt}]}]}, timeout=60.0)
            resp.raise_for_status()
            ans = resp.json()["candidates"][0]["content"]["parts"][0]["text"].strip()
            return {"question": question, "provider_used": f"gemini:{model}", "answer": ans, "sources": sources}
        except Exception:
            if chosen == "gemini":
                raise

    # Try OpenAI / Groq
    if chosen in ("auto", "openai") and cfg.get("openai_api_key"):
        try:
            base = (cfg.get("openai_base_url") or "https://api.openai.com/v1").rstrip("/")
            model = cfg.get("openai_model") or "gpt-4o-mini"
            resp = httpx.post(
                f"{base}/chat/completions",
                headers={"Authorization": f"Bearer {cfg['openai_api_key']}"},
                json={"model": model, "messages": [{"role": "user", "content": prompt}]},
                timeout=60.0,
            )
            resp.raise_for_status()
            ans = resp.json()["choices"][0]["message"]["content"].strip()
            return {"question": question, "provider_used": f"openai:{model}", "answer": ans, "sources": sources}
        except Exception:
            if chosen == "openai":
                raise

    # 100% Offline Cited Extractive Fallback
    lines = ["Arşivinizde sorunuzla en ilgili bulunan kayıtlar:\n"]
    for idx, src in enumerate(sources, 1):
        lines.append(f"**{idx}. {src['title']}** *(Koleksiyon: {src['collection']}, #{src['id']})*")
        lines.append(f"> {src['excerpt'].strip()}...\n")
    lines.append("_İpucu: Ollama çalıştırarak veya Ayarlar'dan API anahtarı ekleyerek yapay zeka sentezli cevaplar da alabilirsiniz._")
    return {
        "question": question,
        "provider_used": "offline-extractive",
        "answer": "\n".join(lines),
        "sources": sources,
    }
