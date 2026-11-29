"""Point d'entrée Gradio pour Hugging Face Spaces (SDK Gradio + ZeroGPU Free)."""

from __future__ import annotations

try:
    import spaces  # Doit être importé avant torch/transformers sur ZeroGPU
except ImportError:
    spaces = None

import os
import re
import shutil
import uuid
from pathlib import Path

os.environ.setdefault("GRADIO_ANALYTICS_ENABLED", "False")
import gradio as gr

from core.config import (
    ALLOWED_MEDIA_EXTENSIONS,
    JOBS_DIR,
    MAX_UPLOAD_MB,
    PIPER_VOICES,
    QUALITY_PRESETS,
    SOURCE_LANGUAGES,
    TARGET_LANGUAGES,
    WHISPER_MODELS,
)
from core.dubber import generate_voice_preview
from core.glossary import DOMAIN_GLOSSARIES, sanitize_custom_glossary
from core.pipeline import JobOptions, run_translation_pipeline

OUTPUT_MODES = [
    ("Doublage vocal + sous-titres incrustés", "dub_and_burn_subs"),
    ("Doublage vocal uniquement (+ fichier .srt)", "dub_only"),
    ("Sous-titres incrustés uniquement (voix originale conservée)", "burn_subs_only"),
    ("Fichiers sous-titres .srt uniquement (rapide)", "srt_only"),
]


def _voices_for_lang(lang_code: str) -> list[tuple[str, str]]:
    matching = [(v.label, v.id) for v in PIPER_VOICES.values() if v.lang == lang_code]
    return matching or [(v.label, v.id) for v in PIPER_VOICES.values()]


def on_target_lang_change(target_lang: str):
    choices = _voices_for_lang(target_lang)
    default_voice = choices[0][1] if choices else None
    return gr.update(choices=choices, value=default_voice)


def preview_voice_gradio(voice_id: str):
    if not voice_id or voice_id not in PIPER_VOICES:
        raise gr.Error("Voix sélectionnée invalide.")
    wav_path = generate_voice_preview(voice_id)
    return str(wav_path)


def _execute_translation(
    video_files: str | list[str] | None,
    source_lang: str,
    target_lang: str,
    output_mode: str,
    video_quality: str,
    whisper_model: str,
    voice_id: str,
    background_volume: str | float,
    subtitle_mode: str,
    domain_glossary: str,
    custom_glossary=None,
    progress=gr.Progress(),
):
    if not video_files:
        raise gr.Error("Sélectionne ou dépose d'abord une ou plusieurs vidéos.")

    paths = [video_files] if isinstance(video_files, str) else list(video_files)
    if not paths:
        raise gr.Error("Sélectionne ou dépose d'abord une ou plusieurs vidéos.")

    raw_rows = custom_glossary.values.tolist() if hasattr(custom_glossary, "values") else (custom_glossary or [])
    parsed_entries = []
    for row in raw_rows:
        if isinstance(row, (list, tuple)) and row:
            parsed_entries.append({
                "term": str(row[0]) if len(row) > 0 and row[0] is not None else "",
                "translation": str(row[1]) if len(row) > 1 and row[1] is not None else "",
                "pronunciation": str(row[2]) if len(row) > 2 and row[2] is not None else "",
            })
        elif isinstance(row, dict):
            parsed_entries.append(row)
    custom_entries = sanitize_custom_glossary(parsed_entries)

    bg_raw = str(background_volume or "0.0")
    if bg_raw.startswith("separate:"):
        separate_vocals = True
        bg_val = float(bg_raw.split(":", 1)[1] or 0.75)
    else:
        separate_vocals = False
        bg_val = float(bg_raw)

    all_downloads: list[str] = []
    all_rows: list[list] = []
    first_video_out: str | None = None
    total = len(paths)

    for idx, video_path in enumerate(paths, start=1):
        src_path = Path(video_path)
        if not src_path.exists():
            raise gr.Error(f"Le fichier vidéo '{src_path.name}' est introuvable.")

        ext = src_path.suffix.lower()
        if ext not in ALLOWED_MEDIA_EXTENSIONS:
            raise gr.Error(f"Format non autorisé pour '{src_path.name}'.")
        if src_path.stat().st_size > MAX_UPLOAD_MB * 1024 * 1024:
            raise gr.Error(f"Fichier '{src_path.name}' trop volumineux (limite : {MAX_UPLOAD_MB} Mo).")

        safe_stem = re.sub(r"[^A-Za-z0-9._ -]", "_", src_path.stem).strip(" .-")[:80] or "video"
        job_id = uuid.uuid4().hex[:10]
        job_dir = JOBS_DIR / job_id
        out_dir = job_dir / "output"
        job_dir.mkdir(parents=True, exist_ok=True)
        out_dir.mkdir(parents=True, exist_ok=True)

        local_input = job_dir / f"{safe_stem}{ext}"
        shutil.copy2(src_path, local_input)

        def on_stage(stage: str, pct: float, msg: str, _idx: int = idx, _name: str = src_path.name) -> None:
            overall = ((_idx - 1) + (pct / 100.0)) / total
            prefix = f"[{_idx}/{total} · {_name}] " if total > 1 else ""
            progress(overall, desc=f"{prefix}[{stage}] {msg}")

        options = JobOptions(
            output_mode=output_mode,
            source_lang=source_lang,
            target_lang=target_lang,
            whisper_model=whisper_model,
            voice_id=voice_id,
            background_volume=bg_val,
            separate_vocals=separate_vocals,
            subtitle_mode=subtitle_mode,
            video_quality=video_quality,
            domain_glossary=domain_glossary,
            custom_glossary=custom_entries,
            output_dir=out_dir,
            output_basename=safe_stem,
        )

        res = run_translation_pipeline(
            input_video=local_input,
            job_dir=job_dir,
            options=options,
            on_stage=on_stage,
        )

        if res.output_video and res.output_video.exists():
            vid_str = str(res.output_video)
            all_downloads.append(vid_str)
            if first_video_out is None:
                first_video_out = vid_str
        for p in (res.srt_target, res.srt_bilingual, res.srt_source):
            if p and p.exists():
                all_downloads.append(str(p))

        for s in res.segments:
            label_idx = f"{idx}.{s.index}" if total > 1 else s.index
            all_rows.append([label_idx, f"{s.start:.1f}s → {s.end:.1f}s", s.text_en, s.text_fr])

    status_text = f"Terminé : {total} vidéo(s) traitée(s) · {len(all_rows)} phrases traduites."
    return first_video_out, all_downloads, all_rows, status_text


run_translation_task = _execute_translation


def build_demo() -> gr.Blocks:
    initial_voices = _voices_for_lang("fr")
    with gr.Blocks(title="Traducteur Vidéo Multilingue · 100% Local") as demo:
        gr.Markdown(
            """
            # Traducteur Vidéo Multilingue
            Transcription (`faster-whisper`), traduction (`MarianMT`), doublage vocal (`Piper TTS`) et sous-titres (`FFmpeg`) — **100 % open-source**.
            """
        )

        with gr.Row():
            with gr.Column(scale=5):
                video_in = gr.File(
                    label="1. Vidéo(s) source (MP4, MKV, MOV, AVI, WebM, TS · Lot accepté)",
                    file_count="multiple",
                    file_types=[
                        ".mp4", ".mkv", ".mov", ".avi", ".webm", ".m4v",
                        ".ts", ".mts", ".m2ts", ".flv", ".wmv", ".mpg", ".mpeg",
                    ],
                    type="filepath",
                )
                with gr.Row():
                    src_dd = gr.Dropdown(
                        label="Langue source",
                        choices=[(l.label, l.code) for l in SOURCE_LANGUAGES.values()],
                        value="en",
                    )
                    tgt_dd = gr.Dropdown(
                        label="Traduire vers",
                        choices=[(l.label, l.code) for l in TARGET_LANGUAGES.values()],
                        value="fr",
                    )

                with gr.Row():
                    mode_dd = gr.Dropdown(
                        label="Type de résultat",
                        choices=OUTPUT_MODES,
                        value="dub_and_burn_subs",
                    )
                    quality_dd = gr.Dropdown(
                        label="Qualité vidéo & audio",
                        choices=[(q.label, q.id) for q in QUALITY_PRESETS.values()],
                        value="high",
                    )

                with gr.Row():
                    whisper_dd = gr.Dropdown(
                        label="Qualité reconnaissance (Whisper)",
                        choices=[(v, k) for k, v in WHISPER_MODELS.items()],
                        value="base",
                    )
                    voice_dd = gr.Dropdown(
                        label="Voix de doublage",
                        choices=initial_voices,
                        value=initial_voices[0][1],
                    )

                with gr.Row():
                    preview_btn = gr.Button("🔊 Tester la voix sélectionnée", variant="secondary")
                    preview_audio = gr.Audio(label="Aperçu vocal", type="filepath", autoplay=True)

                with gr.Row():
                    bg_dd = gr.Dropdown(
                        label="Fond sonore original",
                        choices=[
                            ("Muet (voix doublée seule · Recommandé)", "0.0"),
                            ("Musique & bruitages seuls (voix source supprimée · IA)", "separate:0.75"),
                            ("Musique & bruitages discrets (voix source supprimée · IA)", "separate:0.40"),
                            ("Original discret brut (15 % · avec voix source)", "0.15"),
                            ("Original présent brut (30 % · avec voix source)", "0.30"),
                        ],
                        value="0.0",
                    )
                    sub_mode_dd = gr.Dropdown(
                        label="Sous-titres incrustés",
                        choices=[
                            ("Langue cible uniquement", "target"),
                            ("Bilingue (Cible + Source)", "bilingual"),
                        ],
                        value="target",
                    )

                glossary_dd = gr.Dropdown(
                    label="Vocabulaire / Prononciation technique",
                    choices=[(v, k) for k, v in DOMAIN_GLOSSARIES.items()],
                    value="network_telecom",
                )

                with gr.Accordion("📖 Mon Dictionnaire personnalisé (optionnel)", open=False):
                    custom_gloss_df = gr.Dataframe(
                        headers=["Mot / Sigle", "Traduction forcée (opt.)", "Prononciation vocale (opt.)"],
                        datatype=["str", "str", "str"],
                        value=[],
                        row_count=(1, "dynamic"),
                        col_count=(3, "fixed"),
                        interactive=True,
                        label="Ajoute tes acronymes ou noms propres (une règle par ligne)",
                    )

                run_btn = gr.Button("Lancer la traduction", variant="primary")

            with gr.Column(scale=7):
                status_box = gr.Textbox(label="Statut", value="En attente d'une vidéo...", interactive=False)
                video_out = gr.Video(label="2. Vidéo traduite")
                files_out = gr.Files(label="Fichiers à télécharger (.mp4, .srt)")
                subs_table = gr.Dataframe(
                    headers=["#", "Temps", "Original", "Traduction"],
                    datatype=["str", "str", "str", "str"],
                    label="Sous-titres générés",
                    wrap=True,
                )

        tgt_dd.change(fn=on_target_lang_change, inputs=[tgt_dd], outputs=[voice_dd])
        preview_btn.click(fn=preview_voice_gradio, inputs=[voice_dd], outputs=[preview_audio])
        run_btn.click(
            fn=run_translation_task,
            inputs=[
                video_in,
                src_dd,
                tgt_dd,
                mode_dd,
                quality_dd,
                whisper_dd,
                voice_dd,
                bg_dd,
                sub_mode_dd,
                glossary_dd,
                custom_gloss_df,
            ],
            outputs=[video_out, files_out, subs_table, status_box],
        )

        gr.Markdown(
            "<p style='text-align:center;opacity:0.85;margin-top:16px;'>Developed by <strong>Hermann KEKE</strong></p>"
        )

    return demo


demo = build_demo()

if __name__ == "__main__":
    demo.queue().launch()
