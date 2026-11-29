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
from core.pipeline import (  # noqa: E402
    JobOptions,
    prepare_background_audio,
    resolve_background_volume,
    run_translation_pipeline,
)
from core.separator import (  # noqa: E402
    _stem_to_soundfile_shape,
    _to_stereo_float32,
    separate_vocals_and_instrumental,
)
from core.dubber import get_piper_voice  # noqa: E402
from core.glossary import (  # noqa: E402
    format_for_tts,
    get_whisper_initial_prompt,
    load_custom_glossary,
    normalize_technical_terms,
    parse_custom_glossary_json,
    sanitize_custom_glossary,
    save_custom_glossary,
)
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

            def fake_transcribe(audio_wav, source_lang="en", model_size="base", total_duration=0.0, domain="network_telecom", custom_glossary=None, on_progress=None, cancel_check=None):
                return [TranscriptSegment(1, 0.1, 1.8, "Welcome to this demo.")], "en"

            def fake_translate(segments, source_lang="en", target_lang="fr", batch_size=16, domain="network_telecom", custom_glossary=None, on_progress=None, cancel_check=None):
                for s in segments:
                    s.text_fr = "Bienvenido a esta demostración." if target_lang == "es" else "Bienvenue dans cette démonstration."
                return segments

            def fake_dub(segments, output_wav, work_dir, total_duration, voice_id="fr_FR-siwis-medium", domain="network_telecom", custom_glossary=None, on_progress=None, cancel_check=None):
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
        html_text = resp_html.body.decode("utf-8")
        self.assertIn("Traducteur Vidéo", html_text)
        self.assertIn("Developed by", html_text)
        self.assertIn("Hermann KEKE", html_text)

        cfg = web_app.get_config()
        self.assertIn("public_mode", cfg)
        self.assertFalse(cfg["public_mode"])
        self.assertIn("default_output_dir", cfg)
        self.assertIn("quality_presets", cfg)
        self.assertIn("domain_glossaries", cfg)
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

        fav = web_app.favicon()
        self.assertTrue(Path(fav.path).exists())
        self.assertTrue((ROOT / "static" / "logo.png").read_bytes().startswith(b"\x89PNG"))
        self.assertTrue((ROOT / "static" / "app.ico").read_bytes().startswith(b"\x00\x00\x01\x00"))

        for asset in ("index.html", "styles.css", "app.js", "logo.png", "app.ico"):
            self.assertTrue((ROOT / "static" / asset).exists(), f"Missing {asset}")

    def test_mpeg_ts_video_support(self) -> None:
        self.assertEqual(web_app._sanitize_upload_filename("emission_tv.ts"), "emission_tv.ts")
        self.assertEqual(web_app._sanitize_upload_filename("capture.m2ts"), "capture.m2ts")

        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp)
            sample_ts = work / "sample.ts"
            proc = subprocess.run(
                [
                    get_ffmpeg_exe(),
                    "-hide_banner",
                    "-y",
                    "-f", "lavfi", "-i", "testsrc=duration=1.5:size=320x240:rate=24",
                    "-f", "lavfi", "-i", "sine=frequency=440:duration=1.5:sample_rate=22050",
                    "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p",
                    "-c:a", "aac", "-f", "mpegts", "-shortest",
                    str(sample_ts),
                ],
                capture_output=True,
                text=True,
            )
            self.assertEqual(proc.returncode, 0, proc.stderr)
            info = get_video_info(sample_ts)
            self.assertTrue(info.has_audio)
            wav = extract_audio_wav(sample_ts, work / "ts_16k.wav", sample_rate=16000)
            self.assertTrue(wav.exists())
            out_mp4 = render_final_video(
                input_video=sample_ts,
                output_video=work / "sample_fr.mp4",
                work_dir=work,
                dubbed_audio_wav=wav,
                burn_subtitles=False,
            )
            self.assertTrue(out_mp4.exists())


class TestSecurityHardening(unittest.TestCase):
    def test_sanitize_upload_filename_blocks_traversal_and_bad_extensions(self) -> None:
        self.assertEqual(web_app._sanitize_upload_filename("../../etc/passwd.mp4"), "passwd.mp4")
        self.assertEqual(web_app._sanitize_upload_filename(r"C:\evil\..\clip;rm.mp4"), "clip_rm.mp4")
        self.assertEqual(web_app._sanitize_upload_filename("..--hidden.mkv"), "hidden.mkv")

        for bad in ("payload.exe", "index.html", "script.py", "noext"):
            with self.assertRaises(HTTPException) as ctx:
                web_app._sanitize_upload_filename(bad)
            self.assertEqual(ctx.exception.status_code, 400)

    def test_upload_size_limit_rejects_oversized_and_cleans_up(self) -> None:
        import io
        from starlette.datastructures import UploadFile

        with tempfile.TemporaryDirectory() as tmp:
            dest = Path(tmp) / "big.mp4"
            upload = UploadFile(file=io.BytesIO(b"A" * 2048), filename="big.mp4")
            with self.assertRaises(HTTPException) as ctx:
                web_app._save_upload_limited(upload, dest, max_bytes=1024)
            self.assertEqual(ctx.exception.status_code, 413)
            self.assertFalse(dest.exists())

    def test_public_mode_blocks_fs_endpoints_and_hides_paths(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            job = web_app.JobState(
                job_id="abc123",
                filename="demo.mp4",
                input_path=Path(tmp) / "demo.mp4",
                job_dir=Path(tmp),
                options=JobOptions(output_dir=Path(tmp)),
            )
            with patch("app.PUBLIC_MODE", True):
                data = job.to_dict()
                self.assertIsNone(data["output_dir"])
                self.assertIsNone(data["output_video_path"])
                self.assertIsNone(data["output_srt_path"])

                for fn in (
                    lambda: web_app.list_jobs(),
                    lambda: web_app.list_folders(tmp),
                    lambda: web_app.create_folder(web_app.CreateFolderRequest(parent=tmp, name="test")),
                    lambda: web_app.browse_folder(web_app.FolderRequest(path=tmp)),
                    lambda: web_app.open_folder(web_app.FolderRequest(path=tmp)),
                ):
                    with self.assertRaises(HTTPException) as ctx:
                        fn()
                    self.assertEqual(ctx.exception.status_code, 403)

    def test_rerender_rejects_invalid_segment_timestamps(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            job_dir = Path(tmp)
            dummy_res = web_app.JobResult(
                job_dir=job_dir,
                output_dir=job_dir,
                output_video=None,
                source_lang="en",
                target_lang="fr",
                srt_target=job_dir / "t.srt",
                srt_source=job_dir / "s.srt",
                srt_bilingual=job_dir / "b.srt",
                vtt_target=job_dir / "t.vtt",
                segments=[],
            )
            job = web_app.JobState(
                job_id="sec999",
                filename="demo.mp4",
                input_path=job_dir / "demo.mp4",
                job_dir=job_dir,
                options=JobOptions(),
                status="completed",
                result=dummy_res,
            )
            with web_app._JOBS_LOCK:
                web_app._JOBS["sec999"] = job
            try:
                bad_req = web_app.RerenderRequest(
                    segments=[
                        web_app.SegmentUpdateItem(index=1, start=5.0, end=2.0, text_en="a", text_fr="b")
                    ]
                )
                with self.assertRaises(HTTPException) as ctx:
                    web_app.rerender_job("sec999", bad_req)
                self.assertEqual(ctx.exception.status_code, 400)
            finally:
                with web_app._JOBS_LOCK:
                    web_app._JOBS.pop("sec999", None)


class TestNetworkTelecomGlossary(unittest.TestCase):
    def test_normalization_and_tts_pronunciation(self) -> None:
        self.assertIn("OSPF", get_whisper_initial_prompt("en", "network_telecom") or "")
        self.assertIsNone(get_whisper_initial_prompt("en", "general"))

        norm = normalize_technical_terms("Configure ospf, eigrp, bgp and ipv4 on vlan 10")
        self.assertEqual(norm, "Configure OSPF, EIGRP, BGP and IPv4 on VLAN 10")

        tts_fr = format_for_tts("Configurer OSPF, EIGRP, BGP, VLAN 10, IPv4 et 100 Mbps.", target_lang="fr")
        self.assertEqual(
            tts_fr,
            "Configurer O S P F, euh I G R P, B G P, vé lane 10, I P vé 4 et 100 mégabits par seconde.",
        )

        # Vérifie avec la vraie voix Piper que OSPF n'est plus lu en un mot ("ɔspf")
        voice = get_piper_voice("fr_FR-siwis-medium")
        phonemes_raw = voice.phonemize("OSPF")[0]
        phonemes_tts = voice.phonemize(format_for_tts("OSPF", target_lang="fr"))[0]
        self.assertNotEqual(phonemes_raw, phonemes_tts)
        self.assertIn(" ", "".join(phonemes_tts))

        # En mode général, le texte reste intact
        self.assertEqual(format_for_tts("OSPF", target_lang="fr", domain="general"), "OSPF")


class TestBatchQueue(unittest.TestCase):
    def test_batch_creation_status_and_cancel(self) -> None:
        import io
        from starlette.datastructures import UploadFile

        with tempfile.TemporaryDirectory() as tmp:
            out_dir = Path(tmp) / "out"
            uploads = [
                UploadFile(file=io.BytesIO(b"fake1"), filename="cours_1.mp4"),
                UploadFile(file=io.BytesIO(b"fake2"), filename="cours_2.ts"),
            ]

            with patch("app._enqueue_job") as mock_enqueue, patch("app.JOBS_DIR", Path(tmp) / "jobs"):
                (Path(tmp) / "jobs").mkdir(parents=True, exist_ok=True)
                coro = web_app.create_batch(
                    videos=uploads,
                    output_mode="dub_and_burn_subs",
                    source_lang="en",
                    target_lang="fr",
                    whisper_model="base",
                    voice_id="fr_FR-siwis-medium",
                    background_volume=0.0,
                    subtitle_mode="target",
                    video_quality="high",
                    domain_glossary="network_telecom",
                    output_dir=str(out_dir),
                )
                try:
                    coro.send(None)
                except StopIteration as stop:
                    res = stop.value

                batch_id = res["batch_id"]
                self.assertEqual(len(res["job_ids"]), 2)
                self.assertEqual(mock_enqueue.call_count, 2)

                status = web_app.get_batch(batch_id)
                self.assertEqual(status["total"], 2)
                self.assertEqual(status["queued"], 2)
                self.assertEqual(status["status"], "running")

                web_app.cancel_batch(batch_id)
                after_cancel = web_app.get_batch(batch_id)
                self.assertEqual(after_cancel["cancelled"], 2)
                self.assertEqual(after_cancel["status"], "cancelled")


class TestAudioSeparation(unittest.TestCase):
    def test_channel_helpers_and_chunked_separation(self) -> None:
        mono = np.ones((100, 1), dtype=np.float32) * 0.25
        stereo = _to_stereo_float32(mono)
        self.assertEqual(stereo.shape, (2, 100))
        self.assertTrue(np.allclose(stereo, 0.25))

        quad = np.zeros((50, 4), dtype=np.float32)
        self.assertEqual(_to_stereo_float32(quad).shape, (2, 50))
        self.assertEqual(_stem_to_soundfile_shape(stereo).shape, (100, 2))

        class _FakeStem:
            def __init__(self, data: np.ndarray) -> None:
                self.data = data

        class _FakeOut:
            def __init__(self, inst: np.ndarray, voc: np.ndarray, sr: int) -> None:
                self.stems = [_FakeStem(inst), _FakeStem(voc)]
                self.sample_rate = sr

        class _FakeSeparator:
            def process(self, sample_rate: int, samples: np.ndarray) -> _FakeOut:
                # Séparation factice : non_vocals = 0.2 * signal, vocals = 0.8 * signal
                return _FakeOut(samples * 0.2, samples * 0.8, sample_rate)

        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp)
            in_wav = work / "mix.wav"
            inst_wav = work / "inst.wav"
            voc_wav = work / "voc.wav"
            sr = 44100
            t = np.linspace(0, 0.5, int(sr * 0.5), dtype=np.float32)
            sf.write(str(in_wav), 0.5 * np.sin(2 * np.pi * 440 * t), sr)

            progress_events: list[float] = []
            with patch("core.separator._get_separator", return_value=_FakeSeparator()):
                result = separate_vocals_and_instrumental(
                    in_wav,
                    instrumental_wav=inst_wav,
                    vocals_wav=voc_wav,
                    on_progress=lambda r, _m: progress_events.append(r),
                )

            self.assertEqual(result, inst_wav)
            self.assertTrue(inst_wav.exists())
            self.assertTrue(voc_wav.exists())
            self.assertEqual(progress_events[-1], 1.0)
            inst_data, inst_sr = sf.read(str(inst_wav), dtype="float32")
            voc_data, _ = sf.read(str(voc_wav), dtype="float32")
            self.assertEqual(inst_sr, sr)
            self.assertEqual(inst_data.ndim, 2)
            self.assertLess(np.max(np.abs(inst_data)), np.max(np.abs(voc_data)))

    def test_prepare_background_audio_and_api_flags(self) -> None:
        self.assertEqual(resolve_background_volume(0.0, True), 0.75)
        self.assertEqual(resolve_background_volume(0.4, True), 0.4)
        self.assertEqual(resolve_background_volume(0.0, False), 0.0)

        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp)
            sample_mp4 = work / "clip.mp4"
            proc = subprocess.run(
                [
                    get_ffmpeg_exe(),
                    "-hide_banner",
                    "-y",
                    "-f", "lavfi", "-i", "color=c=black:s=320x240:d=1.0",
                    "-f", "lavfi", "-i", "sine=frequency=520:duration=1.0:sample_rate=44100",
                    "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p",
                    "-c:a", "aac", "-shortest",
                    str(sample_mp4),
                ],
                capture_output=True,
                text=True,
            )
            self.assertEqual(proc.returncode, 0, proc.stderr)

            def _fake_sep(in_wav: Path, instrumental_wav: Path, **_kw) -> Path:
                data, sr = sf.read(str(in_wav), dtype="float32", always_2d=True)
                self.assertEqual(sr, 44100)
                self.assertEqual(data.shape[1], 2)
                sf.write(str(instrumental_wav), data * 0.25, sr, subtype="PCM_16")
                return instrumental_wav

            with patch("core.pipeline.separate_vocals_and_instrumental", side_effect=_fake_sep) as m_sep:
                bg_wav, eff_vol = prepare_background_audio(
                    input_video=sample_mp4,
                    job_dir=work,
                    audio_sample_rate=48000,
                    separate_vocals=True,
                    background_volume=0.0,
                )
                self.assertEqual(eff_vol, 0.75)
                self.assertIsNotNone(bg_wav)
                self.assertTrue(bg_wav.exists())
                self.assertEqual(m_sep.call_count, 1)

                # Deuxième appel : réutilise audio_instrumental.wav en cache sans re-séparer
                bg_wav2, eff_vol2 = prepare_background_audio(
                    input_video=sample_mp4,
                    job_dir=work,
                    audio_sample_rate=48000,
                    separate_vocals=True,
                    background_volume=0.40,
                )
                self.assertEqual(bg_wav2, bg_wav)
                self.assertEqual(eff_vol2, 0.40)
                self.assertEqual(m_sep.call_count, 1)

        import io
        from starlette.datastructures import UploadFile

        with tempfile.TemporaryDirectory() as tmp:
            with patch("app._enqueue_job"), patch("app.JOBS_DIR", Path(tmp) / "jobs"):
                (Path(tmp) / "jobs").mkdir(parents=True, exist_ok=True)
                coro = web_app.create_batch(
                    videos=[UploadFile(file=io.BytesIO(b"fake"), filename="cours.mp4")],
                    output_mode="dub_and_burn_subs",
                    source_lang="en",
                    target_lang="fr",
                    whisper_model="base",
                    voice_id="fr_FR-siwis-medium",
                    background_volume=0.0,
                    separate_vocals=True,
                    subtitle_mode="target",
                    video_quality="high",
                    domain_glossary="network_telecom",
                    output_dir=str(Path(tmp) / "out"),
                )
                try:
                    coro.send(None)
                except StopIteration as stop:
                    res = stop.value
                job_info = web_app.get_job(res["job_ids"][0])
                self.assertTrue(job_info["options"]["separate_vocals"])
                self.assertEqual(job_info["options"]["background_volume"], 0.75)


class TestCustomGlossary(unittest.TestCase):
    def test_custom_glossary_rules_whisper_translation_tts_and_persistence(self) -> None:
        custom = [
            {"term": "kubernetes", "translation": "kubernetes", "pronunciation": "kou beur né tisse"},
            {"term": "NGINX", "translation": "", "pronunciation": "ène jinks"},
            {"term": "Spanning Tree", "translation": "Arbre recouvrant", "pronunciation": ""},
            {"term": "  Kubernetes ", "translation": "Kubernetes", "pronunciation": "koubeurnétisse"},
        ]
        cleaned = sanitize_custom_glossary(custom)
        self.assertEqual(len(cleaned), 3)
        self.assertEqual(cleaned[0]["pronunciation"], "koubeurnétisse")

        with tempfile.TemporaryDirectory() as tmp:
            gpath = Path(tmp) / "custom_glossary.json"
            saved = save_custom_glossary(custom, path=gpath)
            loaded = load_custom_glossary(path=gpath)
            self.assertEqual(saved, loaded)
            self.assertEqual(len(loaded), 3)

        # Prompt Whisper inclut les termes perso même en mode général
        prompt_gen = get_whisper_initial_prompt("en", domain="general", custom_entries=cleaned)
        self.assertIsNotNone(prompt_gen)
        self.assertIn("Kubernetes", prompt_gen)
        self.assertIn("NGINX", prompt_gen)

        # Normalisation source : garde le terme source (apply_translation=False)
        src_norm = normalize_technical_terms(
            "Configure spanning tree and nginx on kubernetes.",
            domain="general",
            custom_entries=cleaned,
            apply_translation=False,
        )
        self.assertEqual(src_norm, "Configure Spanning Tree and NGINX on Kubernetes.")

        # Normalisation cible : applique la traduction forcée (apply_translation=True)
        tgt_norm = normalize_technical_terms(
            "Configurer spanning tree et nginx sur kubernetes.",
            domain="general",
            custom_entries=cleaned,
            apply_translation=True,
        )
        self.assertEqual(tgt_norm, "Configurer Arbre recouvrant et NGINX sur Kubernetes.")

        # TTS : la prononciation perso prend priorité sur l'épellation automatique [A-Z]{2,5}
        tts_text = format_for_tts(
            "Déployer NGINX et Kubernetes avec BGP.",
            target_lang="fr",
            domain="network_telecom",
            custom_entries=cleaned,
        )
        self.assertEqual(tts_text, "Déployer ène jinks et koubeurnétisse avec B G P.")

    def test_custom_glossary_api_endpoints_and_public_mode(self) -> None:
        import json as _json
        import io
        from fastapi import HTTPException
        from starlette.datastructures import UploadFile

        with tempfile.TemporaryDirectory() as tmp:
            gpath = Path(tmp) / "custom_glossary.json"
            with patch("core.glossary.CUSTOM_GLOSSARY_PATH", gpath), patch("app.PUBLIC_MODE", False):
                payload = web_app.CustomGlossaryPayload(
                    entries=[
                        web_app.CustomGlossaryItem(
                            term="FortiGate",
                            translation="FortiGate",
                            pronunciation="for ti guète",
                        )
                    ]
                )
                saved = web_app.update_custom_glossary(payload)
                self.assertTrue(saved["persistent"])
                self.assertEqual(len(saved["entries"]), 1)
                fetched = web_app.get_custom_glossary()
                self.assertEqual(fetched["entries"][0]["term"], "FortiGate")

            with patch("app.PUBLIC_MODE", True):
                self.assertEqual(web_app.get_custom_glossary()["entries"], [])
                with self.assertRaises(HTTPException) as ctx:
                    web_app.update_custom_glossary(web_app.CustomGlossaryPayload(entries=[]))
                self.assertEqual(ctx.exception.status_code, 403)

            with self.assertRaises(ValueError):
                parse_custom_glossary_json("{not valid json")

            with patch("app._enqueue_job"), patch("app.JOBS_DIR", Path(tmp) / "jobs"):
                (Path(tmp) / "jobs").mkdir(parents=True, exist_ok=True)
                coro = web_app.create_batch(
                    videos=[UploadFile(file=io.BytesIO(b"fake"), filename="cours.mp4")],
                    output_mode="dub_and_burn_subs",
                    source_lang="en",
                    target_lang="fr",
                    whisper_model="base",
                    voice_id="fr_FR-siwis-medium",
                    background_volume=0.0,
                    separate_vocals=False,
                    subtitle_mode="target",
                    video_quality="high",
                    domain_glossary="network_telecom",
                    custom_glossary=_json.dumps([
                        {"term": "Arista", "translation": "", "pronunciation": "a ris ta"}
                    ]),
                    output_dir=str(Path(tmp) / "out"),
                )
                try:
                    coro.send(None)
                except StopIteration as stop:
                    res = stop.value
                job_info = web_app.get_job(res["job_ids"][0])
                self.assertEqual(job_info["options"]["custom_glossary"][0]["term"], "Arista")
                self.assertEqual(job_info["options"]["custom_glossary"][0]["pronunciation"], "a ris ta")


if __name__ == "__main__":
    unittest.main()
