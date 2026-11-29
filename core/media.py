"""Opérations audio/vidéo basées sur FFmpeg local."""

from __future__ import annotations

import re
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path

import imageio_ffmpeg
import numpy as np
import soundfile as sf


def get_ffmpeg_exe() -> str:
    """Retourne le chemin vers ffmpeg (système ou embarqué par imageio-ffmpeg)."""
    system_ffmpeg = shutil.which("ffmpeg")
    if system_ffmpeg:
        return system_ffmpeg
    return imageio_ffmpeg.get_ffmpeg_exe()


@dataclass
class VideoInfo:
    duration: float
    has_audio: bool
    width: int | None = None
    height: int | None = None


def _run_ffmpeg(args: list[str], cwd: Path | None = None) -> subprocess.CompletedProcess:
    cmd = [get_ffmpeg_exe(), "-hide_banner", "-y", *args]
    return subprocess.run(
        cmd,
        cwd=str(cwd) if cwd else None,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )


def get_video_info(video_path: Path) -> VideoInfo:
    """Inspecte la durée, les dimensions et la présence d'une piste audio."""
    proc = subprocess.run(
        [get_ffmpeg_exe(), "-hide_banner", "-i", str(video_path)],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    stderr = proc.stderr or ""
    duration = 0.0
    m_dur = re.search(r"Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)", stderr)
    if m_dur:
        h, m, s = int(m_dur.group(1)), int(m_dur.group(2)), float(m_dur.group(3))
        duration = h * 3600 + m * 60 + s

    has_audio = bool(re.search(r"Stream #\d+:\d+.*Audio:", stderr))
    width, height = None, None
    m_res = re.search(r"Stream #\d+:\d+.*Video:.*?,\s*(\d{2,5})x(\d{2,5})", stderr)
    if m_res:
        width, height = int(m_res.group(1)), int(m_res.group(2))

    return VideoInfo(duration=duration, has_audio=has_audio, width=width, height=height)


def extract_audio_wav(
    video_path: Path,
    output_wav: Path,
    sample_rate: int = 16000,
    channels: int = 1,
) -> Path:
    """Extrait l'audio WAV PCM 16-bit (mono par défaut, ou stéréo pour UVR)."""
    res = _run_ffmpeg([
        "-i", str(video_path),
        "-vn",
        "-ac", str(max(1, int(channels))),
        "-ar", str(sample_rate),
        "-c:a", "pcm_s16le",
        str(output_wav),
    ])
    if res.returncode != 0 or not output_wav.exists():
        raise RuntimeError(f"Échec extraction audio FFmpeg: {res.stderr[-600:]}")
    return output_wav


def _build_atempo_chain(speed: float) -> str:
    """Construit une chaîne de filtres atempo valide (chaque filtre dans [0.5, 2.0])."""
    factors: list[float] = []
    remaining = speed
    while remaining > 2.0:
        factors.append(2.0)
        remaining /= 2.0
    while remaining < 0.5:
        factors.append(0.5)
        remaining /= 0.5
    factors.append(remaining)
    return ",".join(f"atempo={f:.4f}" for f in factors)


def time_stretch_wav(input_wav: Path, output_wav: Path, speed: float, sample_rate: int = 22050) -> Path:
    """Accélère ou ralentit un WAV sans changer la hauteur de la voix."""
    if abs(speed - 1.0) < 0.02:
        shutil.copy2(input_wav, output_wav)
        return output_wav

    filter_str = _build_atempo_chain(speed)
    res = _run_ffmpeg([
        "-i", str(input_wav),
        "-filter:a", filter_str,
        "-ac", "1",
        "-ar", str(sample_rate),
        "-c:a", "pcm_s16le",
        str(output_wav),
    ])
    if res.returncode != 0 or not output_wav.exists():
        raise RuntimeError(f"Échec ajustement vitesse audio: {res.stderr[-400:]}")
    return output_wav


def mix_dubbed_with_background(
    dubbed_wav: Path,
    original_wav: Path | None,
    output_wav: Path,
    background_volume: float = 0.15,
    target_sample_rate: int = 48000,
) -> Path:
    """Mixe la voix doublée avec l'audio original atténué (48 kHz + ducking léger)."""
    dub_data, sr = sf.read(str(dubbed_wav), dtype="float32")
    if dub_data.ndim > 1:
        dub_data = dub_data.mean(axis=1)

    if sr != target_sample_rate:
        dub_resampled = dubbed_wav.with_name(f"{dubbed_wav.stem}_{target_sample_rate}.wav")
        _run_ffmpeg([
            "-i", str(dubbed_wav),
            "-ac", "1",
            "-ar", str(target_sample_rate),
            "-c:a", "pcm_s16le",
            str(dub_resampled),
        ])
        dub_data, sr = sf.read(str(dub_resampled), dtype="float32")

    if original_wav is None or not original_wav.exists() or background_volume <= 0.0:
        peak = float(np.max(np.abs(dub_data))) if dub_data.size else 0.0
        if peak > 0.98:
            dub_data = dub_data * (0.95 / peak)
        sf.write(str(output_wav), dub_data, sr, subtype="PCM_16")
        return output_wav

    bg_data, bg_sr = sf.read(str(original_wav), dtype="float32")
    if bg_data.ndim > 1:
        bg_data = bg_data.mean(axis=1)

    if bg_sr != sr:
        resampled = original_wav.with_name(f"{original_wav.stem}_{sr}.wav")
        _run_ffmpeg(["-i", str(original_wav), "-ac", "1", "-ar", str(sr), "-c:a", "pcm_s16le", str(resampled)])
        bg_data, _ = sf.read(str(resampled), dtype="float32")

    target_len = max(len(dub_data), len(bg_data))
    dub_padded = np.zeros(target_len, dtype="float32")
    dub_padded[: len(dub_data)] = dub_data

    bg_padded = np.zeros(target_len, dtype="float32")
    bg_padded[: len(bg_data)] = bg_data

    # Ducking doux : quand la voix FR parle, on réduit encore un peu le fond sonore
    speech_active = np.abs(dub_padded) > 0.015
    # Lissage sur ~150 ms pour éviter les coupures brusques
    win = max(1, int(sr * 0.15))
    envelope = np.convolve(speech_active.astype("float32"), np.ones(win, dtype="float32") / win, mode="same")
    envelope = np.clip(envelope * 2.5, 0.0, 1.0)
    bg_gain = background_volume * (1.0 - 0.55 * envelope)

    mixed = dub_padded + bg_padded * bg_gain
    peak = float(np.max(np.abs(mixed))) if mixed.size else 0.0
    if peak > 0.98:
        mixed = mixed * (0.95 / peak)

    sf.write(str(output_wav), mixed, sr, subtype="PCM_16")
    return output_wav


def render_final_video(
    input_video: Path,
    output_video: Path,
    work_dir: Path,
    dubbed_audio_wav: Path | None = None,
    subtitle_srt: Path | None = None,
    burn_subtitles: bool = True,
    soft_subtitles: bool = False,
    crf: int = 18,
    preset: str = "medium",
    audio_bitrate: str = "256k",
    audio_sample_rate: int = 48000,
) -> Path:
    """Assemble la vidéo finale avec audio doublé et/ou sous-titres haute qualité."""
    args: list[str] = ["-i", str(input_video)]
    has_dub = dubbed_audio_wav is not None and dubbed_audio_wav.exists()
    if has_dub:
        args.extend(["-i", str(dubbed_audio_wav)])

    srt_rel: str | None = None
    if subtitle_srt is not None and subtitle_srt.exists():
        # Copie dans work_dir avec nom simple pour éviter tout problème d'échappement Windows dans libass
        local_srt = work_dir / "render_subs.srt"
        if subtitle_srt.resolve() != local_srt.resolve():
            shutil.copy2(subtitle_srt, local_srt)
        srt_rel = local_srt.name

    if soft_subtitles and srt_rel and not burn_subtitles:
        args.extend(["-i", srt_rel])

    # Mapping flux
    if has_dub:
        args.extend(["-map", "0:v:0", "-map", "1:a:0"])
        if soft_subtitles and srt_rel and not burn_subtitles:
            args.extend(["-map", "2:0"])
    else:
        args.extend(["-map", "0:v:0", "-map", "0:a?"])
        if soft_subtitles and srt_rel and not burn_subtitles:
            args.extend(["-map", "1:0"])

    # Vidéo : copie directe si pas d'incrustation, sinon ré-encodage haute qualité H.264
    if burn_subtitles and srt_rel:
        style = (
            "FontName=Arial,FontSize=21,PrimaryColour=&H00FFFFFF,"
            "OutlineColour=&H00000000,BackColour=&H80000000,"
            "BorderStyle=1,Outline=2,Shadow=1,MarginV=24"
        )
        args.extend([
            "-vf", f"subtitles={srt_rel}:force_style='{style}'",
            "-c:v", "libx264",
            "-preset", preset,
            "-crf", str(crf),
            "-pix_fmt", "yuv420p",
        ])
    else:
        args.extend(["-c:v", "copy"])

    # Audio
    if has_dub:
        args.extend(["-c:a", "aac", "-b:a", audio_bitrate, "-ar", str(audio_sample_rate)])
    else:
        args.extend(["-c:a", "copy"])

    if soft_subtitles and srt_rel and not burn_subtitles:
        args.extend(["-c:s", "mov_text", "-metadata:s:s:0", "language=fre"])

    args.extend(["-movflags", "+faststart", "-shortest", str(output_video)])

    res = _run_ffmpeg(args, cwd=work_dir)
    if res.returncode != 0 or not output_video.exists():
        # Si -c:v copy échoue (ex: input WebM VP9 vers MP4), on retente en H.264
        if "-c:v" in args and args[args.index("-c:v") + 1] == "copy":
            idx = args.index("-c:v")
            args[idx + 1 : idx + 2] = ["libx264", "-preset", preset, "-crf", str(crf), "-pix_fmt", "yuv420p"]
            if "-c:a" in args and args[args.index("-c:a") + 1] == "copy":
                aidx = args.index("-c:a")
                args[aidx + 1 : aidx + 2] = ["aac", "-b:a", audio_bitrate, "-ar", str(audio_sample_rate)]
            res = _run_ffmpeg(args, cwd=work_dir)
        if res.returncode != 0 or not output_video.exists():
            raise RuntimeError(f"Échec assemblage vidéo FFmpeg: {res.stderr[-700:]}")
    return output_video
