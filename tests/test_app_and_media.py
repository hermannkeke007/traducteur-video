"""Tests unitaires et d'intégration pour le Traducteur Vidéo EN -> FR."""

from __future__ import annotations

import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np
import soundfile as sf
from fastapi import HTTPException

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import app as web_app  # noqa: E402
from core.pipeline import JobOptions, run_translation_pipeline  # noqa: E402
from core.media import (  # noqa: E402
    extract_audio_wav,
    get_ffmpeg_exe,
    get_video_info,
    mix_dubbed_with_background,
    render_final_video,
    time_stretch_wav,
)
from core.subtitles import TranscriptSegment, build_srt_content, write_srt, write_vtt  # noqa: E402
from core.transcriber import _merge_segments, resolve_whisper_model_name  # noqa: E402
from core.translator import get_translation_route  # noqa: E402


class TestSubtitlesAndMerge(unittest.TestCase):
    def test_merge_segments(self) -> None:
        raw = [
            TranscriptSegment(1, 0.0, 1.2, "Hello everyone,"),
            TranscriptSegment(2, 1.3, 2.5, "welcome to this tutorial."),
            TranscriptSegment(3, 4.0, 5.5, "Next topic!"),
        ]
        merged = _merge_segments(raw)
        self.assertEqual(len(merged), 2)
        self.assertEqual(merged[0].text_en, "Hello everyone, welcome to this tutorial.")
        self.assertEqual(merged[0].start, 0.0)
        self.assertEqual(merged[0].end, 2.5)
        self.assertEqual(merged[1].index, 2)

    def test_multilingual_routing_and_whisper_resolution(self) -> None:
        self.assertEqual(resolve_whisper_model_name("base", "en"), "base.en")
        self.assertEqual(resolve_whisper_model_name("base", "es"), "base")
        self.assertEqual(resolve_whisper_model_name("base.en", "auto"), "base")

        self.assertEqual(get_translation_route("fr", "fr"), [])
        self.assertEqual(get_translation_route("en", "fr"), ["Helsinki-NLP/opus-mt-en-fr"])
        self.assertEqual(
            get_translation_route("pt", "fr"),
            ["Helsinki-NLP/opus-mt-ROMANCE-en", "Helsinki-NLP/opus-mt-en-fr"],
        )
        self.assertEqual(
            get_translation_route("zh", "es"),
            ["Helsinki-NLP/opus-mt-zh-en", "Helsinki-NLP/opus-mt-en-es"],
        )

    def test_srt_and_vtt_generation(self) -> None:
        segs = [
            TranscriptSegment(1, 0.5, 2.5, "Hello world.", "Bonjour tout le monde."),
        ]
        srt_fr = build_srt_content(segs, mode="fr")
        self.assertIn("Bonjour tout le monde.", srt_fr)
        srt_bi = build_srt_content(segs, mode="bilingual")
        self.assertIn("Bonjour tout le monde.\nHello world.", srt_bi)

        with tempfile.TemporaryDirectory() as tmp:
            vtt = write_vtt(segs, Path(tmp) / "test.vtt", mode="fr")
            content = vtt.read_text(encoding="utf-8")
            self.assertTrue(content.startswith("WEBVTT"))
            self.assertIn("00:00:00.500 --> 00:00:02.500", content)


class TestMediaPipeline(unittest.TestCase):
    def test_ffmpeg_video_audio_roundtrip(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp)
            sample_mp4 = work / "sample.mp4"
            # Génération d'une courte vidéo de test (2s, 320x240, sinus 440 Hz)
            proc = subprocess.run(
                [
                    get_ffmpeg_exe(),
                    "-hide_banner",
                    "-y",
                    "-f", "lavfi", "-i", "testsrc=duration=2:size=320x240:rate=24",
                    "-f", "lavfi", "-i", "sine=frequency=440:duration=2:sample_rate=22050",
                    "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p",
                    "-c:a", "aac", "-shortest",
                    str(sample_mp4),
                ],
                capture_output=True,
                text=True,
            )
            self.assertEqual(proc.returncode, 0, proc.stderr)

            info = get_video_info(sample_mp4)
            self.assertTrue(info.has_audio)
            self.assertGreater(info.duration, 1.5)
            self.assertEqual(info.width, 320)
            self.assertEqual(info.height, 240)

            wav_16k = extract_audio_wav(sample_mp4, work / "a16.wav", sample_rate=16000)
            self.assertTrue(wav_16k.exists())

            # Test time stretch & mixage
            sr = 22050
            t = np.linspace(0, 1.0, sr, dtype="float32")
            dub = 0.4 * np.sin(2 * np.pi * 330 * t)
            dub_wav = work / "dub.wav"
            sf.write(str(dub_wav), dub, sr, subtype="PCM_16")

            stretched = time_stretch_wav(dub_wav, work / "stretched.wav", speed=1.25, sample_rate=sr)
            s_data, _ = sf.read(str(stretched), dtype="float32")
            self.assertLess(len(s_data), sr)

            bg_wav = extract_audio_wav(sample_mp4, work / "bg.wav", sample_rate=sr)
            mixed = mix_dubbed_with_background(stretched, bg_wav, work / "mixed.wav", background_volume=0.15)
            self.assertTrue(mixed.exists())

            # Test rendu vidéo avec sous-titres incrustés
            segs = [TranscriptSegment(1, 0.1, 1.8, "Test video.", "Vidéo de test.")]
            srt_file = write_srt(segs, work / "fr.srt", mode="fr")
            out_burn = render_final_video(
                input_video=sample_mp4,
                output_video=work / "out_burn.mp4",
                work_dir=work,
                dubbed_audio_wav=mixed,
                subtitle_srt=srt_file,
                burn_subtitles=True,
            )
            self.assertTrue(out_burn.exists())
            out_info = get_video_info(out_burn)
            self.assertTrue(out_info.has_audio)
            self.assertGreater(out_info.duration, 1.4)


class TestPipelineAndWebAPI(unittest.TestCase):
    def test_pipeline_end_to_end_with_mocked_models(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp)
            sample_mp4 = work / "english_demo.mp4"
            proc = subprocess.run(
                [
                    get_ffmpeg_exe(),
                    "-hide_banner",
                    "-y",
                    "-f", "lavfi", "-i", "testsrc=duration=2:size=320x240:rate=24",
                    "-f", "lavfi", "-i", "sine=frequency=440:duration=2:sample_rate=22050",
                    "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p",
                    "-c:a", "aac", "-shortest",
                    str(sample_mp4),
                ],
                capture_output=True,
                text=True,
            )
            self.assertEqual(proc.returncode, 0, proc.stderr)

            def fake_transcribe(audio_wav, source_lang="en", model_size="base", total_duration=0.0, on_progress=None, cancel_check=None):
                return [TranscriptSegment(1, 0.1, 1.8, "Welcome to this demo.")], "en"

            def fake_translate(segments, source_lang="en", target_lang="fr", batch_size=16, on_progress=None, cancel_check=None):
                for s in segments:
                    s.text_fr = "Bienvenido a esta demostración." if target_lang == "es" else "Bienvenue dans cette démonstration."
                return segments

            def fake_dub(segments, output_wav, work_dir, total_duration, voice_id="fr_FR-siwis-medium", on_progress=None, cancel_check=None):
                sr = 22050
                t = np.linspace(0, 1.5, int(sr * 1.5), dtype="float32")
                sf.write(str(output_wav), 0.3 * np.sin(2 * np.pi * 350 * t), sr, subtype="PCM_16")
                return output_wav

            out_dir = work / "sortie_custom"
            with (
                patch("core.pipeline.transcribe_audio", side_effect=fake_transcribe),
                patch("core.pipeline.translate_segments", side_effect=fake_translate),
                patch("core.pipeline.synthesize_dubbed_track", side_effect=fake_dub),
            ):
                res = run_translation_pipeline(
                    input_video=sample_mp4,
                    job_dir=work / "job",
                    options=JobOptions(
                        output_mode="dub_and_burn_subs",
                        source_lang="en",
                        target_lang="es",
                        background_volume=0.15,
                        video_quality="ultra",
                        output_dir=out_dir,
                        output_basename="english_demo",
                    ),
                )

            self.assertIsNotNone(res.output_video)
            self.assertEqual(res.output_video, out_dir.resolve() / "english_demo_es.mp4")
            self.assertEqual(res.srt_target, out_dir.resolve() / "english_demo_es.srt")
            self.assertTrue(res.output_video.exists())
            self.assertTrue(res.srt_target.exists())
            self.assertTrue(res.srt_source.exists())
            self.assertTrue(res.srt_bilingual.exists())
            self.assertTrue(res.vtt_target.exists())
            self.assertIn("Bienvenido a esta demostración.", res.srt_target.read_text(encoding="utf-8"))

    def test_routes_and_voice_preview(self) -> None:
        resp_html = web_app.index()
        self.assertEqual(resp_html.status_code, 200)
        self.assertIn("Traducteur Vidéo", resp_html.body.decode("utf-8"))

        cfg = web_app.get_config()
        self.assertIn("public_mode", cfg)
        self.assertFalse(cfg["public_mode"])
        self.assertIn("default_output_dir", cfg)
        self.assertIn("quality_presets", cfg)
        self.assertEqual(len(cfg["quality_presets"]), 3)
        self.assertGreaterEqual(len(cfg["source_languages"]), 12)
        self.assertGreaterEqual(len(cfg["target_languages"]), 9)
        self.assertGreaterEqual(len(cfg["whisper_models"]), 4)
        self.assertGreaterEqual(len(cfg["voices"]), 20)
        self.assertEqual(len(cfg["output_modes"]), 4)

        preview_resp = web_app.preview_voice("fr_FR-siwis-medium")
        self.assertTrue(Path(preview_resp.path).exists())
        self.assertGreater(Path(preview_resp.path).stat().st_size, 1000)

        with patch("app._is_interactive_default_desktop", return_value=True), patch("app.subprocess.run") as mock_run:
            mock_run.return_value.returncode = 0
            mock_run.return_value.stdout = "C:\\Users\\demo\\Videos\n"
            mock_run.return_value.stderr = ""
            res_browse = web_app.browse_folder(web_app.FolderRequest(path=""))
            self.assertEqual(res_browse["path"], "C:\\Users\\demo\\Videos")
            self.assertFalse(res_browse["isolated_desktop"])

        with patch("app._is_interactive_default_desktop", return_value=False):
            res_iso = web_app.browse_folder(web_app.FolderRequest(path=""))
            self.assertTrue(res_iso["isolated_desktop"])

        with tempfile.TemporaryDirectory() as tmp_dir:
            created = web_app.create_folder(web_app.CreateFolderRequest(parent=tmp_dir, name="MesVideosFR"))
            self.assertTrue(Path(created["path"]).is_dir())
            listed = web_app.list_folders(tmp_dir)
            self.assertEqual(listed["current"], str(Path(tmp_dir).resolve()))
            self.assertEqual([f["name"] for f in listed["folders"]], ["MesVideosFR"])

        with patch("app.PUBLIC_MODE", True):
            with self.assertRaises(HTTPException) as ctx_pub:
                web_app.browse_folder(web_app.FolderRequest(path=""))
            self.assertEqual(ctx_pub.exception.status_code, 403)
            with self.assertRaises(HTTPException) as ctx_pub2:
                web_app.list_folders("")
            self.assertEqual(ctx_pub2.exception.status_code, 403)

        with self.assertRaises(HTTPException) as ctx:
            web_app.get_job("inexistant")
        self.assertEqual(ctx.exception.status_code, 404)

        for asset in ("index.html", "styles.css", "app.js"):
            self.assertTrue((ROOT / "static" / asset).exists(), f"Missing {asset}")


if __name__ == "__main__":
    unittest.main()
