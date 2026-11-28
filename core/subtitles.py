"""Utilitaires de génération et formatage des sous-titres (SRT & WebVTT)."""

from __future__ import annotations

import textwrap
from dataclasses import asdict, dataclass
from datetime import timedelta
from pathlib import Path

import srt


@dataclass
class TranscriptSegment:
    """Représente un segment horodaté source / traduit."""

    index: int
    start: float
    end: float
    text_en: str = ""
    text_fr: str = ""

    def to_dict(self) -> dict:
        return asdict(self)


def wrap_subtitle_text(text: str, max_width: int = 44) -> str:
    """Découpe proprement un texte en 1 à 2 lignes lisibles."""
    cleaned = " ".join(text.strip().split())
    if not cleaned:
        return ""
    lines = textwrap.wrap(cleaned, width=max_width)
    if len(lines) <= 2:
        return "\n".join(lines)
    # Si plus de 2 lignes, on élargit légèrement pour éviter les sous-titres trop hauts
    lines = textwrap.wrap(cleaned, width=max(max_width + 14, len(cleaned) // 2 + 4))
    return "\n".join(lines[:3])


def build_srt_content(
    segments: list[TranscriptSegment],
    mode: str = "fr",
    wrap: bool = True,
) -> str:
    """Construit le contenu SRT ('fr', 'en', ou 'bilingual')."""
    subs: list[srt.Subtitle] = []
    for idx, seg in enumerate(segments, start=1):
        if mode == "en":
            content = seg.text_en.strip()
        elif mode == "bilingual":
            fr = seg.text_fr.strip()
            en = seg.text_en.strip()
            content = f"{fr}\n{en}" if fr and en else (fr or en)
        else:
            content = seg.text_fr.strip() or seg.text_en.strip()

        if wrap and mode != "bilingual":
            content = wrap_subtitle_text(content)

        start_td = timedelta(seconds=max(0.0, seg.start))
        end_td = timedelta(seconds=max(seg.start + 0.2, seg.end))
        subs.append(srt.Subtitle(index=idx, start=start_td, end=end_td, content=content))

    return srt.compose(subs)


def write_srt(
    segments: list[TranscriptSegment],
    output_path: Path,
    mode: str = "fr",
    wrap: bool = True,
) -> Path:
    """Écrit un fichier .srt encodé en UTF-8."""
    content = build_srt_content(segments, mode=mode, wrap=wrap)
    output_path.write_text(content, encoding="utf-8")
    return output_path


def _format_vtt_ts(seconds: float) -> str:
    ms_total = max(0, int(round(seconds * 1000)))
    hours, rem = divmod(ms_total, 3_600_000)
    minutes, rem = divmod(rem, 60_000)
    secs, ms = divmod(rem, 1_000)
    return f"{hours:02d}:{minutes:02d}:{secs:02d}.{ms:03d}"


def write_vtt(
    segments: list[TranscriptSegment],
    output_path: Path,
    mode: str = "fr",
) -> Path:
    """Écrit un fichier .vtt pour le lecteur vidéo du navigateur."""
    lines = ["WEBVTT", ""]
    for idx, seg in enumerate(segments, start=1):
        text = seg.text_en.strip() if mode == "en" else (seg.text_fr.strip() or seg.text_en.strip())
        if not text:
            continue
        lines.append(str(idx))
        lines.append(f"{_format_vtt_ts(seg.start)} --> {_format_vtt_ts(max(seg.start + 0.2, seg.end))}")
        lines.append(wrap_subtitle_text(text))
        lines.append("")
    output_path.write_text("\n".join(lines), encoding="utf-8")
    return output_path
