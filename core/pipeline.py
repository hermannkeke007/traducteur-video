"""Orchestrateur du pipeline complet de traduction vidéo multilingue."""

from __future__ import annotations

import json
import shutil
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

from .config import (
    DEFAULT_OUTPUT_DIR,
    PIPER_VOICES,
    QUALITY_PRESETS,
    SOURCE_LANGUAGES,
    TARGET_LANGUAGES,
)
from .dubber import synthesize_dubbed_track
from .media import (
    extract_audio_wav,
    get_video_info,
    mix_dubbed_with_background,
    render_final_video,
)
from .separator import separate_vocals_and_instrumental
from .subtitles import TranscriptSegment, write_srt, write_vtt
from .transcriber import transcribe_audio
from .translator import translate_segments


@dataclass
class JobOptions:
    output_mode: str = "dub_and_burn_subs"
    source_lang: str = "en"
    target_lang: str = "fr"
    whisper_model: str = "base"
    voice_id: str = "fr_FR-siwis-medium"
    background_volume: float = 0.0
    separate_vocals: bool = False
    subtitle_mode: str = "target"  # "target" (ou "fr") ou "bilingual"
    video_quality: str = "high"  # "ultra" | "high" | "balanced"
    domain_glossary: str = "network_telecom"  # "network_telecom" | "general"
    custom_glossary: list[dict[str, str]] = field(default_factory=list)
    output_dir: Path | None = None
    output_basename: str | None = None


@dataclass
class JobResult:
    job_dir: Path
    output_dir: Path
    output_video: Path | None
    source_lang: str
    target_lang: str
    srt_target: Path
    srt_source: Path
    srt_bilingual: Path
    vtt_target: Path
    segments: list[TranscriptSegment]

    # Alias de compatibilité
    @property
    def srt_fr(self) -> Path:
        return self.srt_target

    @property
    def srt_en(self) -> Path:
        return self.srt_source

    @property
    def vtt_fr(self) -> Path:
        return self.vtt_target


def resolve_background_volume(background_volume: float, separate_vocals: bool) -> float:
    """Retourne le volume effectif du fond sonore (75% par défaut si voix source supprimée)."""
    vol = max(0.0, min(1.0, float(background_volume)))
    if separate_vocals and vol <= 0.0:
        return 0.75
    return vol


def prepare_background_audio(
    input_video: Path,
    job_dir: Path,
    audio_sample_rate: int,
    separate_vocals: bool,
    background_volume: float,
    on_progress: Callable[[float, str], None] | None = None,
    cancel_check: Callable[[], bool] | None = None,
) -> tuple[Path | None, float]:
    """Extrait (et sépare optionnellement) la piste de fond sonore pour le mixage."""
    effective_vol = resolve_background_volume(background_volume, separate_vocals)
    if separate_vocals:
        audio_inst = job_dir / "audio_instrumental.wav"
        if not audio_inst.exists():
            audio_stereo = job_dir / "audio_44k_stereo.wav"
            if not audio_stereo.exists():
                extract_audio_wav(input_video, audio_stereo, sample_rate=44100, channels=2)
            separate_vocals_and_instrumental(
                audio_stereo,
                instrumental_wav=audio_inst,
                on_progress=on_progress,
                cancel_check=cancel_check,
            )
        return audio_inst, effective_vol

    if effective_vol > 0.0:
        audio_bg = job_dir / f"audio_bg_{audio_sample_rate}.wav"
        if not audio_bg.exists():
            extract_audio_wav(input_video, audio_bg, sample_rate=audio_sample_rate)
        return audio_bg, effective_vol

    return None, 0.0


def run_translation_pipeline(
    input_video: Path,
    job_dir: Path,
    options: JobOptions,
    on_stage: Callable[[str, float, str], None] | None = None,
    cancel_check: Callable[[], bool] | None = None,
) -> JobResult:
    """Exécute toutes les étapes de traduction vidéo multilingue."""
    job_dir.mkdir(parents=True, exist_ok=True)

    src_lang = options.source_lang.lower()
    tgt_lang = options.target_lang.lower()
    if src_lang not in SOURCE_LANGUAGES:
        raise ValueError(f"Langue source non supportée : {src_lang}")
    if tgt_lang not in TARGET_LANGUAGES:
        raise ValueError(f"Langue cible non supportée : {tgt_lang}")
    quality = QUALITY_PRESETS.get(options.video_quality, QUALITY_PRESETS["high"])

    def notify(stage: str, pct: float, msg: str) -> None:
        if on_stage:
            on_stage(stage, max(0.0, min(100.0, pct)), msg)

    notify("Analyse", 2.0, "Analyse du fichier vidéo...")
    info = get_video_info(input_video)
    if not info.has_audio:
        raise ValueError("La vidéo sélectionnée ne contient aucune piste audio.")

    # Étape 1 : Extraction audio (2% -> 10%)
    notify("Extraction", 4.0, "Extraction de la piste audio source...")
    audio_16k = job_dir / "audio_16k.wav"
    extract_audio_wav(input_video, audio_16k, sample_rate=16000)

    audio_bg: Path | None = None
    effective_bg_volume = 0.0
    needs_dub = options.output_mode in ("dub_and_burn_subs", "dub_only")
    if needs_dub:
        audio_bg, effective_bg_volume = prepare_background_audio(
            input_video=input_video,
            job_dir=job_dir,
            audio_sample_rate=quality.audio_sample_rate,
            separate_vocals=options.separate_vocals,
            background_volume=options.background_volume,
            on_progress=lambda r, m: notify("Séparation" if options.separate_vocals else "Extraction", 5.0 + r * 5.0, m),
            cancel_check=cancel_check,
        )
    notify("Extraction", 10.0, "Audio extrait avec succès.")

    # Étape 2 : Transcription source (10% -> 45%)
    def on_transcribe(ratio: float, msg: str) -> None:
        notify("Transcription", 10.0 + ratio * 35.0, msg)

    segments, detected_lang = transcribe_audio(
        audio_16k,
        source_lang=src_lang,
        model_size=options.whisper_model,
        total_duration=info.duration,
        domain=options.domain_glossary,
        custom_glossary=options.custom_glossary,
        on_progress=on_transcribe,
        cancel_check=cancel_check,
    )
    if not segments:
        raise ValueError("Aucune parole n'a été détectée dans la vidéo.")

    effective_src = detected_lang if src_lang == "auto" else src_lang
    if effective_src not in SOURCE_LANGUAGES or effective_src == "auto":
        raise ValueError(
            f"La langue détectée '{effective_src}' n'est pas encore supportée en traduction automatique. "
            "Choisis manuellement la langue source dans la liste."
        )

    # Étape 3 : Traduction source -> cible (45% -> 65%)
    def on_translate(ratio: float, msg: str) -> None:
        notify("Traduction", 45.0 + ratio * 20.0, msg)

    translate_segments(
        segments,
        source_lang=effective_src,
        target_lang=tgt_lang,
        domain=options.domain_glossary,
        custom_glossary=options.custom_glossary,
        on_progress=on_translate,
        cancel_check=cancel_check,
    )

    # Sauvegarde des sous-titres (.srt et .vtt)
    target_dir = (options.output_dir or DEFAULT_OUTPUT_DIR).resolve()
    target_dir.mkdir(parents=True, exist_ok=True)
    stem = (options.output_basename or input_video.stem).strip() or "video"
    suffix = f"_{tgt_lang}"
    if stem.lower().endswith(suffix) or stem.lower().endswith(f" {tgt_lang}"):
        out_stem = stem
    else:
        out_stem = f"{stem}{suffix}"

    srt_target = write_srt(segments, target_dir / f"{out_stem}.srt", mode="fr")
    srt_source = write_srt(segments, job_dir / f"sous_titres_{effective_src}.srt", mode="en")
    srt_bi = write_srt(segments, job_dir / "sous_titres_bilingue.srt", mode="bilingual")
    if options.subtitle_mode == "bilingual":
        shutil.copy2(srt_bi, target_dir / f"{out_stem}_bilingue.srt")
    vtt_target = write_vtt(segments, job_dir / f"sous_titres_{tgt_lang}.vtt", mode="fr")

    (job_dir / "transcript.json").write_text(
        json.dumps([s.to_dict() for s in segments], ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    # Étape 4 : Doublage vocal cible (65% -> 85%)
    mixed_dub_wav: Path | None = None
    if needs_dub:
        voice_id = options.voice_id
        if voice_id not in PIPER_VOICES or PIPER_VOICES[voice_id].lang != tgt_lang:
            # Sélection automatique de la première voix de la langue cible si mismatch
            voice_id = next(v.id for v in PIPER_VOICES.values() if v.lang == tgt_lang)

        def on_dub(ratio: float, msg: str) -> None:
            notify("Doublage", 65.0 + ratio * 20.0, msg)

        raw_dub_wav = job_dir / f"dub_{tgt_lang}_raw.wav"
        synthesize_dubbed_track(
            segments=segments,
            output_wav=raw_dub_wav,
            work_dir=job_dir,
            total_duration=info.duration,
            voice_id=voice_id,
            domain=options.domain_glossary,
            custom_glossary=options.custom_glossary,
            on_progress=on_dub,
            cancel_check=cancel_check,
        )
        notify("Mixage", 86.0, f"Mixage haute définition ({quality.audio_sample_rate // 1000} kHz)...")
        mixed_dub_wav = job_dir / f"dub_{tgt_lang}_mixed.wav"
        mix_dubbed_with_background(
            dubbed_wav=raw_dub_wav,
            original_wav=audio_bg,
            output_wav=mixed_dub_wav,
            background_volume=effective_bg_volume,
            target_sample_rate=quality.audio_sample_rate,
        )
    else:
        notify("Sous-titres", 85.0, "Sous-titres générés.")

    # Étape 5 : Assemblage vidéo final (86% -> 100%)
    output_video: Path | None = None
    if options.output_mode != "srt_only":
        if cancel_check and cancel_check():
            raise InterruptedError("Tâche annulée par l'utilisateur.")

        burn_subs = options.output_mode in ("dub_and_burn_subs", "burn_subs_only")
        sub_file = srt_bi if options.subtitle_mode == "bilingual" else srt_target
        notify("Rendu vidéo", 90.0, f"Assemblage vidéo ({quality.label.split('(')[0].strip()})...")
        output_video = target_dir / f"{out_stem}.mp4"
        render_final_video(
            input_video=input_video,
            output_video=output_video,
            work_dir=job_dir,
            dubbed_audio_wav=mixed_dub_wav,
            subtitle_srt=sub_file if burn_subs else srt_target,
            burn_subtitles=burn_subs,
            soft_subtitles=not burn_subs,
            crf=quality.crf,
            preset=quality.preset,
            audio_bitrate=quality.audio_bitrate,
            audio_sample_rate=quality.audio_sample_rate,
        )

    notify("Terminé", 100.0, "Traduction vidéo terminée avec succès !")
    return JobResult(
        job_dir=job_dir,
        output_dir=target_dir,
        output_video=output_video,
        source_lang=effective_src,
        target_lang=tgt_lang,
        srt_target=srt_target,
        srt_source=srt_source,
        srt_bilingual=srt_bi,
        vtt_target=vtt_target,
        segments=segments,
    )
