"""Traduction locale multilingue via MarianMT (directe ou par pivot anglais)."""

from __future__ import annotations

import threading
from typing import TYPE_CHECKING, Any, Callable

from .config import DIRECT_MARIAN_MODELS, TRANSLATION_DIR
from .glossary import normalize_technical_terms
from .subtitles import TranscriptSegment

if TYPE_CHECKING:
    from transformers import MarianMTModel, MarianTokenizer

_TRANSLATOR_LOCK = threading.Lock()
_LOADED_TRANSLATORS: dict[str, tuple[Any, Any]] = {}


def get_translation_route(source_lang: str, target_lang: str) -> list[str]:
    """Retourne la liste des modèles MarianMT à chaîner pour (source_lang -> target_lang)."""
    src = source_lang.lower()
    tgt = target_lang.lower()
    if src == tgt:
        return []
    if (src, tgt) in DIRECT_MARIAN_MODELS:
        return [DIRECT_MARIAN_MODELS[(src, tgt)]]

    to_en = DIRECT_MARIAN_MODELS.get((src, "en"))
    from_en = DIRECT_MARIAN_MODELS.get(("en", tgt))
    if to_en and from_en:
        return [to_en, from_en]

    raise ValueError(f"Paire de traduction non supportée : {src} -> {tgt}")


def get_translator(model_id: str = "Helsinki-NLP/opus-mt-en-fr") -> tuple["MarianTokenizer", "MarianMTModel"]:
    """Charge et met en cache un modèle MarianMT (max 2 en mémoire pour préserver la RAM)."""
    import torch  # noqa: F401
    from transformers import MarianMTModel, MarianTokenizer

    with _TRANSLATOR_LOCK:
        if model_id not in _LOADED_TRANSLATORS:
            if len(_LOADED_TRANSLATORS) >= 2:
                oldest_key = next(iter(_LOADED_TRANSLATORS))
                del _LOADED_TRANSLATORS[oldest_key]
            tokenizer = MarianTokenizer.from_pretrained(
                model_id,
                cache_dir=str(TRANSLATION_DIR),
            )
            model = MarianMTModel.from_pretrained(
                model_id,
                cache_dir=str(TRANSLATION_DIR),
            )
            model.eval()
            _LOADED_TRANSLATORS[model_id] = (tokenizer, model)
        return _LOADED_TRANSLATORS[model_id]


def _translate_texts_with_model(
    texts: list[str],
    model_id: str,
    batch_size: int,
    on_batch_done: Callable[[int, int], None] | None = None,
    cancel_check: Callable[[], bool] | None = None,
) -> list[str]:
    import torch

    tokenizer, model = get_translator(model_id)
    results: list[str] = []
    total = len(texts)

    for start_idx in range(0, total, batch_size):
        if cancel_check and cancel_check():
            raise InterruptedError("Tâche annulée par l'utilisateur.")

        batch = texts[start_idx : start_idx + batch_size]
        inputs = tokenizer(
            batch,
            return_tensors="pt",
            padding=True,
            truncation=True,
            max_length=256,
        )
        with torch.no_grad():
            generated = model.generate(
                **inputs,
                max_new_tokens=256,
                num_beams=4,
                early_stopping=True,
            )
        decoded = tokenizer.batch_decode(generated, skip_special_tokens=True)
        results.extend(" ".join(t.strip().split()) for t in decoded)

        if on_batch_done:
            on_batch_done(min(total, start_idx + len(batch)), total)

    return results


def translate_segments(
    segments: list[TranscriptSegment],
    source_lang: str = "en",
    target_lang: str = "fr",
    batch_size: int = 16,
    domain: str = "network_telecom",
    custom_glossary: list[dict[str, str]] | None = None,
    on_progress: Callable[[float, str], None] | None = None,
    cancel_check: Callable[[], bool] | None = None,
) -> list[TranscriptSegment]:
    """Traduit les segments de source_lang vers target_lang (direct ou via pivot EN)."""
    if not segments:
        return segments

    route = get_translation_route(source_lang, target_lang)
    if not route:
        for seg in segments:
            seg.text_fr = normalize_technical_terms(
                seg.text_en,
                domain=domain,
                custom_entries=custom_glossary,
                apply_translation=True,
            )
        if on_progress:
            on_progress(1.0, "Même langue source et cible : texte conservé.")
        return segments

    total_steps = len(route)
    current_texts = [seg.text_en for seg in segments]

    for step_idx, model_id in enumerate(route):
        if on_progress:
            on_progress(
                step_idx / total_steps,
                f"Chargement du traducteur {model_id.split('/')[-1]}...",
            )

        def _on_batch(done: int, total: int) -> None:
            if on_progress:
                ratio = (step_idx + (done / max(total, 1))) / total_steps
                on_progress(
                    ratio,
                    f"Traduction ({source_lang.upper()} → {target_lang.upper()}) : {done}/{total} phrases...",
                )

        current_texts = _translate_texts_with_model(
            current_texts,
            model_id=model_id,
            batch_size=batch_size,
            on_batch_done=_on_batch,
            cancel_check=cancel_check,
        )

    for seg, translated in zip(segments, current_texts):
        seg.text_fr = normalize_technical_terms(
            translated,
            domain=domain,
            custom_entries=custom_glossary,
            apply_translation=True,
        )

    if on_progress:
        on_progress(1.0, f"Traduction terminée ({len(segments)} phrases).")
    return segments
