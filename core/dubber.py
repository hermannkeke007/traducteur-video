"""Doublage vocal français 100% local via Piper TTS."""

from __future__ import annotations

import threading
from pathlib import Path
from typing import TYPE_CHECKING, Callable

import numpy as np
import soundfile as sf

from .config import PIPER_DIR, PIPER_VOICES, TARGET_LANGUAGES
from .glossary import format_for_tts
from .media import time_stretch_wav
from .subtitles import TranscriptSegment

if TYPE_CHECKING:
    from piper.voice import PiperVoice

_VOICE_LOCK = threading.Lock()
_LOADED_VOICES: dict[str, "PiperVoice"] = {}


def ensure_piper_voice(voice_id: str) -> tuple[Path, Path]:
    """Vérifie ou télécharge les fichiers .onnx et .onnx.json d'une voix Piper."""
    from huggingface_hub import hf_hub_download

    if voice_id not in PIPER_VOICES:
        raise ValueError(f"Voix Piper inconnue: {voice_id}")

    voice_info = PIPER_VOICES[voice_id]
    voice_dir = PIPER_DIR / voice_id
    voice_dir.mkdir(parents=True, exist_ok=True)

    onnx_path = voice_dir / f"{voice_id}.onnx"
    json_path = voice_dir / f"{voice_id}.onnx.json"

    if not onnx_path.exists():
        downloaded = Path(
            hf_hub_download(
                repo_id="rhasspy/piper-voices",
                filename=f"{voice_info.hf_subpath}.onnx",
                local_dir=str(voice_dir),
            )
        )
        if downloaded.exists() and downloaded.resolve() != onnx_path.resolve():
            downloaded.replace(onnx_path)

    if not json_path.exists():
        downloaded_json = Path(
            hf_hub_download(
                repo_id="rhasspy/piper-voices",
                filename=f"{voice_info.hf_subpath}.onnx.json",
                local_dir=str(voice_dir),
            )
        )
        if downloaded_json.exists() and downloaded_json.resolve() != json_path.resolve():
            downloaded_json.replace(json_path)

    return onnx_path, json_path


def get_piper_voice(voice_id: str) -> "PiperVoice":
    """Charge (et met en cache) une voix Piper."""
    from piper.voice import PiperVoice

    with _VOICE_LOCK:
        if voice_id not in _LOADED_VOICES:
            onnx_path, json_path = ensure_piper_voice(voice_id)
            _LOADED_VOICES[voice_id] = PiperVoice.load(str(onnx_path), config_path=str(json_path))
        return _LOADED_VOICES[voice_id]


def _synthesize_array(
    voice: "PiperVoice",
    text: str,
    length_scale: float = 1.0,
) -> tuple[np.ndarray, int]:
    """Synthétise un texte français en tableau float32."""
    from piper.voice import SynthesisConfig

    syn_cfg = SynthesisConfig(length_scale=length_scale, normalize_audio=True, volume=1.0)
    chunks = list(voice.synthesize(text, syn_config=syn_cfg))
    if not chunks:
        return np.zeros(0, dtype="float32"), voice.config.sample_rate
    audio = np.concatenate([c.audio_float_array for c in chunks]).astype("float32")
    sr = chunks[0].sample_rate

    # Suppression des silences en bordure pour un calage précis
    active = np.where(np.abs(audio) > 0.004)[0]
    if active.size > 0:
        pad = int(sr * 0.03)
        start_i = max(0, int(active[0]) - pad)
        end_i = min(len(audio), int(active[-1]) + pad)
        audio = audio[start_i:end_i]
    return audio, sr


def generate_voice_preview(voice_id: str) -> Path:
    """Génère (et met en cache) un extrait audio WAV de démonstration pour une voix."""
    if voice_id not in PIPER_VOICES:
        raise ValueError(f"Voix Piper inconnue: {voice_id}")

    voice_info = PIPER_VOICES[voice_id]
    preview_path = PIPER_DIR / voice_id / "preview.wav"
    if preview_path.exists() and preview_path.stat().st_size > 1000:
        return preview_path

    preview_text = TARGET_LANGUAGES[voice_info.lang].preview_text
    voice = get_piper_voice(voice_id)
    audio, sr = _synthesize_array(voice, preview_text, length_scale=1.0)
    preview_path.parent.mkdir(parents=True, exist_ok=True)
    sf.write(str(preview_path), audio, sr, subtype="PCM_16")
    return preview_path


def synthesize_dubbed_track(
    segments: list[TranscriptSegment],
    output_wav: Path,
    work_dir: Path,
    total_duration: float,
    voice_id: str = "fr_FR-siwis-medium",
    domain: str = "network_telecom",
    custom_glossary: list[dict[str, str]] | None = None,
    on_progress: Callable[[float, str], None] | None = None,
    cancel_check: Callable[[], bool] | None = None,
) -> Path:
    """Génère la piste audio de doublage synchronisée sur les timestamps vidéo."""
    if on_progress:
        on_progress(0.0, f"Chargement de la voix de doublage ({voice_id})...")

    voice_lang = PIPER_VOICES[voice_id].lang if voice_id in PIPER_VOICES else "fr"
    voice = get_piper_voice(voice_id)
    sr = voice.config.sample_rate

    if not segments:
        silence_len = max(1, int(total_duration * sr))
        sf.write(str(output_wav), np.zeros(silence_len, dtype="float32"), sr, subtype="PCM_16")
        return output_wav

    max_end = max(total_duration, max(s.end for s in segments) + 1.0)
    timeline = np.zeros(int(max_end * sr) + sr, dtype="float32")
    cursor_sample = 0

    total = len(segments)
    seg_tmp_dir = work_dir / "tts_segments"
    seg_tmp_dir.mkdir(parents=True, exist_ok=True)

    for idx, seg in enumerate(segments):
        if cancel_check and cancel_check():
            raise InterruptedError("Tâche annulée par l'utilisateur.")

        raw_text = (seg.text_fr or seg.text_en).strip()
        text = format_for_tts(
            raw_text,
            target_lang=voice_lang,
            domain=domain,
            custom_entries=custom_glossary,
        )
        if not text:
            continue

        target_start_sample = max(cursor_sample, int(seg.start * sr))
        # On peut déborder légèrement dans la pause précédant le segment suivant
        if idx + 1 < total:
            next_start = segments[idx + 1].start
            available_end = max(seg.end, next_start - 0.06)
        else:
            available_end = max(seg.end + 0.5, total_duration)

        available_dur = max(0.35, available_end - (target_start_sample / sr))

        audio, _ = _synthesize_array(voice, text, length_scale=1.0)
        if audio.size == 0:
            continue

        actual_dur = len(audio) / sr
        if actual_dur > available_dur * 1.04:
            # 1er passage : accélération douce native Piper (length_scale >= 0.78)
            ratio = available_dur / actual_dur
            native_scale = max(0.78, min(1.0, ratio))
            audio, _ = _synthesize_array(voice, text, length_scale=native_scale)
            actual_dur = len(audio) / sr

            # 2e passage si ça dépasse encore : FFmpeg atempo (jusqu'à 1.32x)
            if actual_dur > available_dur * 1.04:
                speed = min(1.32, actual_dur / available_dur)
                raw_wav = seg_tmp_dir / f"seg_{idx:04d}_raw.wav"
                stretched_wav = seg_tmp_dir / f"seg_{idx:04d}_fit.wav"
                sf.write(str(raw_wav), audio, sr, subtype="PCM_16")
                time_stretch_wav(raw_wav, stretched_wav, speed=speed, sample_rate=sr)
                audio, _ = sf.read(str(stretched_wav), dtype="float32")

        end_sample = target_start_sample + len(audio)
        if end_sample > len(timeline):
            extra = np.zeros(end_sample - len(timeline) + sr, dtype="float32")
            timeline = np.concatenate([timeline, extra])

        # Fondu court (10 ms) pour éviter tout clic audio
        fade = min(int(sr * 0.01), len(audio) // 4)
        if fade > 1:
            audio[:fade] *= np.linspace(0.0, 1.0, fade, dtype="float32")
            audio[-fade:] *= np.linspace(1.0, 0.0, fade, dtype="float32")

        timeline[target_start_sample:end_sample] += audio
        cursor_sample = end_sample + int(sr * 0.04)

        if on_progress:
            on_progress((idx + 1) / total, f"Doublage vocal : {idx + 1}/{total} phrases...")

    final_len = max(int(total_duration * sr), cursor_sample)
    timeline = np.clip(timeline[:final_len], -1.0, 1.0)
    sf.write(str(output_wav), timeline, sr, subtype="PCM_16")

    if on_progress:
        on_progress(1.0, "Piste vocale de doublage générée.")
    return output_wav
