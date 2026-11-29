"""Transcription multilingue locale via faster-whisper."""

from __future__ import annotations

import threading
from pathlib import Path
from typing import TYPE_CHECKING, Callable

from .config import CPU_THREADS, WHISPER_DIR
from .glossary import get_whisper_initial_prompt, normalize_technical_terms
from .subtitles import TranscriptSegment

if TYPE_CHECKING:
    from faster_whisper import WhisperModel

_MODEL_LOCK = threading.Lock()
_LOADED_MODELS: dict[str, "WhisperModel"] = {}


def resolve_whisper_model_name(model_size: str, source_lang: str) -> str:
    """Utilise le modèle .en spécialisé quand la source est l'anglais, sinon le modèle multilingue."""
    base_name = model_size[:-3] if model_size.endswith(".en") else model_size
    if source_lang == "en":
        return f"{base_name}.en"
    return base_name


def get_whisper_model(model_size: str = "base.en") -> "WhisperModel":
    """Charge (et met en cache) le modèle faster-whisper sur CPU."""
    from faster_whisper import WhisperModel

    with _MODEL_LOCK:
        if model_size not in _LOADED_MODELS:
            _LOADED_MODELS[model_size] = WhisperModel(
                model_size,
                device="cpu",
                compute_type="int8",
                cpu_threads=CPU_THREADS,
                download_root=str(WHISPER_DIR),
            )
        return _LOADED_MODELS[model_size]


def _merge_segments(raw_segments: list[TranscriptSegment]) -> list[TranscriptSegment]:
    """Regroupe les fragments courts qui forment une même phrase naturelle."""
    if not raw_segments:
        return []

    merged: list[TranscriptSegment] = [raw_segments[0]]
    for seg in raw_segments[1:]:
        prev = merged[-1]
        gap = seg.start - prev.end
        combined_dur = seg.end - prev.start
        combined_len = len(prev.text_en) + 1 + len(seg.text_en)
        ends_sentence = prev.text_en.rstrip().endswith((".", "!", "?", "。", "！", "？"))

        if (
            not ends_sentence
            and gap <= 0.40
            and combined_dur <= 7.5
            and combined_len <= 135
        ):
            merged[-1] = TranscriptSegment(
                index=prev.index,
                start=prev.start,
                end=seg.end,
                text_en=f"{prev.text_en.rstrip()} {seg.text_en.lstrip()}".strip(),
            )
        else:
            merged.append(seg)

    for i, seg in enumerate(merged, start=1):
        seg.index = i
    return merged


def transcribe_audio(
    audio_wav: Path,
    source_lang: str = "en",
    model_size: str = "base",
    total_duration: float = 0.0,
    domain: str = "network_telecom",
    custom_glossary: list[dict[str, str]] | None = None,
    on_progress: Callable[[float, str], None] | None = None,
    cancel_check: Callable[[], bool] | None = None,
) -> tuple[list[TranscriptSegment], str]:
    """Transcrit l'audio source en segments horodatés et retourne (segments, langue_détectée)."""
    actual_model = resolve_whisper_model_name(model_size, source_lang)
    if on_progress:
        on_progress(0.0, f"Chargement du modèle Whisper ({actual_model})...")

    model = get_whisper_model(actual_model)
    whisper_lang = None if source_lang == "auto" else source_lang
    prompt_hint = get_whisper_initial_prompt(
        "en" if source_lang == "auto" else source_lang,
        domain=domain,
        custom_entries=custom_glossary,
    )

    segments_iter, info = model.transcribe(
        str(audio_wav),
        language=whisper_lang,
        task="transcribe",
        beam_size=5,
        initial_prompt=prompt_hint,
        vad_filter=True,
        vad_parameters={"min_silence_duration_ms": 400, "speech_pad_ms": 150},
    )

    detected_lang = getattr(info, "language", None) or (
        "en" if source_lang == "auto" else source_lang
    )
    duration = total_duration or getattr(info, "duration", 0.0) or 1.0
    raw_segments: list[TranscriptSegment] = []

    for idx, seg in enumerate(segments_iter, start=1):
        if cancel_check and cancel_check():
            raise InterruptedError("Tâche annulée par l'utilisateur.")

        text = normalize_technical_terms(
            " ".join(seg.text.strip().split()),
            domain=domain,
            custom_entries=custom_glossary,
        )
        if not text:
            continue

        raw_segments.append(
            TranscriptSegment(
                index=idx,
                start=float(seg.start),
                end=float(seg.end),
                text_en=text,
            )
        )
        if on_progress:
            ratio = min(1.0, float(seg.end) / max(duration, 0.1))
            on_progress(ratio, f"Transcription ({detected_lang}) : {len(raw_segments)} segments détectés...")

    merged = _merge_segments(raw_segments)
    if on_progress:
        on_progress(1.0, f"Transcription terminée ({len(merged)} phrases · langue : {detected_lang}).")
    return merged, detected_lang


def transcribe_english(
    audio_wav: Path,
    model_size: str = "base.en",
    total_duration: float = 0.0,
    on_progress: Callable[[float, str], None] | None = None,
    cancel_check: Callable[[], bool] | None = None,
) -> list[TranscriptSegment]:
    """Compatibilité ascendante pour la transcription anglaise directe."""
    segments, _ = transcribe_audio(
        audio_wav=audio_wav,
        source_lang="en",
        model_size=model_size,
        total_duration=total_duration,
        on_progress=on_progress,
        cancel_check=cancel_check,
    )
    return segments
