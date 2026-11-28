"""Télécharge et vérifie les modèles locaux par défaut (Whisper, MarianMT, Piper)."""

from __future__ import annotations

import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.dubber import get_piper_voice, synthesize_dubbed_track  # noqa: E402
from core.media import get_ffmpeg_exe  # noqa: E402
from core.pipeline import JobOptions, run_translation_pipeline  # noqa: E402
from core.subtitles import TranscriptSegment  # noqa: E402
from core.transcriber import get_whisper_model  # noqa: E402
from core.translator import get_translator, translate_segments  # noqa: E402


def _create_english_demo_video(output_mp4: Path, tmp_dir: Path) -> bool:
    """Tente de générer une vidéo de démonstration avec parole anglaise via SAPI Windows."""
    wav_path = tmp_dir / "en_speech.wav"
    ps_script = (
        "Add-Type -AssemblyName System.Speech; "
        "$s = New-Object System.Speech.Synthesis.SpeechSynthesizer; "
        f"$s.SetOutputToWaveFile('{str(wav_path)}'); "
        "$s.Speak('Hello everyone. Welcome to this local video translator. It works completely offline.'); "
        "$s.Dispose()"
    )
    proc_tts = subprocess.run(
        ["powershell", "-NoProfile", "-Command", ps_script],
        capture_output=True,
        text=True,
    )
    if proc_tts.returncode != 0 or not wav_path.exists():
        return False

    proc_vid = subprocess.run(
        [
            get_ffmpeg_exe(),
            "-hide_banner", "-y",
            "-f", "lavfi", "-i", "testsrc=duration=6:size=640x360:rate=24",
            "-i", str(wav_path),
            "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p",
            "-c:a", "aac", "-shortest",
            str(output_mp4),
        ],
        capture_output=True,
        text=True,
    )
    return proc_vid.returncode == 0 and output_mp4.exists()


def main() -> None:
    print("1/4 Téléchargement / chargement de Whisper base.en...")
    get_whisper_model("base.en")
    print("   OK.")

    print("2/4 Téléchargement / chargement du traducteur MarianMT EN -> FR...")
    get_translator()
    sample = [TranscriptSegment(1, 0.0, 2.5, "Hello everyone, welcome to this software.")]
    translate_segments(sample)
    print(f"   Test traduction : '{sample[0].text_en}' -> '{sample[0].text_fr}'")

    print("3/4 Téléchargement / chargement de la voix Piper fr_FR-siwis-medium...")
    get_piper_voice("fr_FR-siwis-medium")
    with tempfile.TemporaryDirectory() as tmp:
        tmp_path = Path(tmp)
        test_wav = tmp_path / "piper_test.wav"
        synthesize_dubbed_track(
            sample,
            output_wav=test_wav,
            work_dir=tmp_path,
            total_duration=3.0,
            voice_id="fr_FR-siwis-medium",
        )
        print(f"   OK ({test_wav.stat().st_size} octets générés).")

        print("4/4 Test bout-en-bout sur une vidéo parlée anglaise...")
        demo_mp4 = tmp_path / "demo_en.mp4"
        if _create_english_demo_video(demo_mp4, tmp_path):
            res = run_translation_pipeline(
                input_video=demo_mp4,
                job_dir=tmp_path / "job_out",
                options=JobOptions(output_mode="dub_and_burn_subs"),
                on_stage=lambda st, pct, msg: print(f"   [{pct:5.1f}%] {st}: {msg}"),
            )
            print("   Sous-titres générés :")
            for seg in res.segments:
                print(f"     EN: {seg.text_en}")
                print(f"     FR: {seg.text_fr}")
            assert res.output_video and res.output_video.exists()
            print(f"   Vidéo finale OK : {res.output_video.stat().st_size} octets")
        else:
            print("   Synthèse SAPI indisponible pour la démo auto, les 3 modèles sont prêts.")


if __name__ == "__main__":
    main()
