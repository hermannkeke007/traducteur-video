"""Serveur FastAPI et interface web locale du Traducteur Vidéo EN -> FR."""

from __future__ import annotations

import argparse
import ctypes
import math
import os
import queue
import re
import shutil
import socket
import string
import subprocess
import sys
import threading
import time
import uuid
import webbrowser
from dataclasses import dataclass, field
from pathlib import Path

import uvicorn
from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, HTMLResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from core.config import (
    ALLOWED_MEDIA_EXTENSIONS,
    BASE_DIR,
    DEFAULT_OUTPUT_DIR,
    DEFAULT_PORT,
    JOBS_DIR,
    MAX_UPLOAD_MB,
    PIPER_VOICES,
    PUBLIC_MODE,
    QUALITY_PRESETS,
    SOURCE_LANGUAGES,
    TARGET_LANGUAGES,
    WHISPER_MODELS,
)
from core.dubber import generate_voice_preview, synthesize_dubbed_track
from core.glossary import (
    DOMAIN_GLOSSARIES,
    load_custom_glossary,
    parse_custom_glossary_json,
    save_custom_glossary,
)
from core.media import get_video_info, mix_dubbed_with_background, render_final_video
from core.pipeline import (
    JobOptions,
    JobResult,
    prepare_background_audio,
    resolve_background_volume,
    run_translation_pipeline,
)
from core.subtitles import TranscriptSegment, write_srt, write_vtt

STATIC_DIR = BASE_DIR / "static"

app = FastAPI(title="Traducteur Vidéo EN → FR", version="1.0.0")
app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")


@app.middleware("http")
async def add_security_headers(request: Request, call_next):
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Referrer-Policy"] = "same-origin"
    response.headers["Permissions-Policy"] = "geolocation=(), camera=(), microphone=()"
    return response


@dataclass
class JobState:
    job_id: str
    filename: str
    input_path: Path
    job_dir: Path
    options: JobOptions
    status: str = "queued"  # queued | running | completed | failed | cancelled
    stage: str = "En file d'attente"
    progress: float = 0.0
    message: str = "Préparation de la tâche..."
    logs: list[str] = field(default_factory=list)
    error: str | None = None
    cancelled: bool = False
    result: JobResult | None = None

    def add_log(self, msg: str) -> None:
        if not self.logs or self.logs[-1] != msg:
            self.logs.append(msg)
            if len(self.logs) > 80:
                self.logs = self.logs[-80:]

    def to_dict(self) -> dict:
        files: dict[str, str] = {}
        segments: list[dict] = []
        if self.result:
            if self.result.output_video and self.result.output_video.exists():
                files["video"] = f"/api/jobs/{self.job_id}/file/video"
            if self.result.srt_fr.exists():
                files["srt_fr"] = f"/api/jobs/{self.job_id}/file/srt_fr"
            if self.result.srt_en.exists():
                files["srt_en"] = f"/api/jobs/{self.job_id}/file/srt_en"
            if self.result.srt_bilingual.exists():
                files["srt_bilingual"] = f"/api/jobs/{self.job_id}/file/srt_bilingual"
            if self.result.vtt_fr.exists():
                files["vtt_fr"] = f"/api/jobs/{self.job_id}/file/vtt_fr"
            segments = [s.to_dict() for s in self.result.segments]

        return {
            "job_id": self.job_id,
            "filename": self.filename,
            "status": self.status,
            "stage": self.stage,
            "progress": round(self.progress, 1),
            "message": self.message,
            "logs": self.logs,
            "error": self.error,
            "output_dir": None if PUBLIC_MODE else (
                str(self.result.output_dir) if self.result else str(self.options.output_dir or DEFAULT_OUTPUT_DIR)
            ),
            "output_video_path": None if PUBLIC_MODE else (
                str(self.result.output_video) if (self.result and self.result.output_video) else None
            ),
            "output_srt_path": None if PUBLIC_MODE else (
                str(self.result.srt_target) if self.result else None
            ),
            "source_lang": self.result.source_lang if self.result else self.options.source_lang,
            "target_lang": self.result.target_lang if self.result else self.options.target_lang,
            "options": {
                "output_mode": self.options.output_mode,
                "source_lang": self.options.source_lang,
                "target_lang": self.options.target_lang,
                "whisper_model": self.options.whisper_model,
                "voice_id": self.options.voice_id,
                "background_volume": self.options.background_volume,
                "separate_vocals": self.options.separate_vocals,
                "subtitle_mode": self.options.subtitle_mode,
                "video_quality": self.options.video_quality,
                "domain_glossary": self.options.domain_glossary,
                "custom_glossary": self.options.custom_glossary,
            },
            "files": files,
            "segments": segments,
        }


_JOBS_LOCK = threading.Lock()
_JOBS: dict[str, JobState] = {}
_BATCHES: dict[str, list[str]] = {}
_JOB_QUEUE: queue.Queue[str] = queue.Queue()
_WORKER_STARTED = False
_WORKER_LOCK = threading.Lock()


def _run_job_worker(job: JobState) -> None:
    if job.cancelled:
        job.status = "cancelled"
        job.stage = "Annulé"
        job.message = "Traitement annulé."
        job.add_log("Traitement annulé avant démarrage.")
        return

    job.status = "running"
    job.add_log(f"Démarrage du traitement : {job.filename}")

    def on_stage(stage: str, pct: float, msg: str) -> None:
        job.stage = stage
        job.progress = pct
        job.message = msg
        job.add_log(f"[{stage}] {msg}")

    try:
        result = run_translation_pipeline(
            input_video=job.input_path,
            job_dir=job.job_dir,
            options=job.options,
            on_stage=on_stage,
            cancel_check=lambda: job.cancelled,
        )
        job.result = result
        job.status = "completed"
        job.stage = "Terminé"
        job.progress = 100.0
        job.message = "Vidéo traduite prête !"
    except InterruptedError:
        job.status = "cancelled"
        job.stage = "Annulé"
        job.message = "Traitement annulé."
        job.add_log("Traitement annulé par l'utilisateur.")
    except Exception as exc:
        job.status = "failed"
        job.stage = "Erreur"
        job.error = str(exc)
        job.message = f"Erreur : {exc}"
        job.add_log(f"[ERREUR] {exc}")


@app.get("/", response_class=HTMLResponse)
def index() -> HTMLResponse:
    return HTMLResponse((STATIC_DIR / "index.html").read_text(encoding="utf-8"))


@app.get("/favicon.ico", include_in_schema=False)
def favicon() -> FileResponse:
    return FileResponse(
        path=str(STATIC_DIR / "app.ico"),
        media_type="image/x-icon",
        headers={"Cache-Control": "no-cache"},
    )


@app.get("/api/config")
def get_config() -> dict:
    return {
        "public_mode": PUBLIC_MODE,
        "default_output_dir": str(DEFAULT_OUTPUT_DIR),
        "source_languages": [
            {"code": l.code, "label": l.label} for l in SOURCE_LANGUAGES.values()
        ],
        "target_languages": [
            {"code": l.code, "label": l.label} for l in TARGET_LANGUAGES.values()
        ],
        "whisper_models": [
            {"id": k, "label": v} for k, v in WHISPER_MODELS.items()
        ],
        "quality_presets": [
            {"id": q.id, "label": q.label} for q in QUALITY_PRESETS.values()
        ],
        "domain_glossaries": [
            {"id": k, "label": v} for k, v in DOMAIN_GLOSSARIES.items()
        ],
        "custom_glossary": [] if PUBLIC_MODE else load_custom_glossary(),
        "voices": [
            {
                "id": v.id,
                "lang": v.lang,
                "label": v.label,
                "gender": v.gender,
                "quality": v.quality,
            }
            for v in PIPER_VOICES.values()
        ],
        "output_modes": [
            {"id": "dub_and_burn_subs", "label": "Doublage vocal + sous-titres incrustés"},
            {"id": "dub_only", "label": "Doublage vocal uniquement (+ fichier .srt)"},
            {"id": "burn_subs_only", "label": "Sous-titres incrustés uniquement (voix originale conservée)"},
            {"id": "srt_only", "label": "Fichiers sous-titres .srt uniquement (rapide)"},
        ],
    }


@app.get("/api/voices/{voice_id}/preview")
def preview_voice(voice_id: str) -> FileResponse:
    if voice_id not in PIPER_VOICES:
        raise HTTPException(status_code=404, detail="Voix inconnue.")
    try:
        wav_path = generate_voice_preview(voice_id)
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Impossible de générer l'aperçu vocal : {exc}") from exc
    return FileResponse(path=str(wav_path), media_type="audio/wav", filename=f"{voice_id}_apercu.wav")


class CustomGlossaryItem(BaseModel):
    term: str
    translation: str = ""
    pronunciation: str = ""


class CustomGlossaryPayload(BaseModel):
    entries: list[CustomGlossaryItem]


@app.get("/api/glossary")
def get_custom_glossary() -> dict:
    return {
        "entries": [] if PUBLIC_MODE else load_custom_glossary(),
        "persistent": not PUBLIC_MODE,
    }


@app.put("/api/glossary")
def update_custom_glossary(payload: CustomGlossaryPayload) -> dict:
    if PUBLIC_MODE:
        raise HTTPException(
            status_code=403,
            detail="Le dictionnaire serveur est désactivé en mode public.",
        )
    if len(payload.entries) > 200:
        raise HTTPException(status_code=400, detail="Maximum 200 termes autorisés.")
    cleaned = save_custom_glossary([e.model_dump() for e in payload.entries])
    return {"entries": cleaned, "persistent": True}


class FolderRequest(BaseModel):
    path: str = ""


class CreateFolderRequest(BaseModel):
    parent: str
    name: str


def _build_windows_startupinfo():
    if os.name != "nt":
        return None
    si = subprocess.STARTUPINFO()
    si.dwFlags |= subprocess.STARTF_USESHOWWINDOW
    si.wShowWindow = 5  # SW_SHOW
    return si


def _is_interactive_default_desktop() -> bool:
    """Retourne True si le processus tourne sur le bureau visible Windows 'Default'."""
    if os.name != "nt":
        return True
    try:
        u = ctypes.windll.user32
        k = ctypes.windll.kernel32
        buf = ctypes.create_unicode_buffer(256)
        sz = ctypes.c_uint()
        ok = u.GetUserObjectInformationW(u.GetThreadDesktop(k.GetCurrentThreadId()), 2, buf, 512, ctypes.byref(sz))
        if not ok:
            return True
        return buf.value.strip().lower() == "default"
    except Exception:
        return True


def _safe_is_dir(path: Path) -> bool:
    try:
        return path.exists() and path.is_dir()
    except OSError:
        return False


def _get_shortcuts() -> list[dict[str, str]]:
    home = Path.home()
    candidates = [
        ("Sortie par défaut", DEFAULT_OUTPUT_DIR),
        ("Vidéos", home / "Videos"),
        ("Documents", home / "Documents"),
        ("Bureau", home / "Desktop"),
        ("Téléchargements", home / "Downloads"),
    ]
    shortcuts = [{"label": label, "path": str(p)} for label, p in candidates if _safe_is_dir(p)]
    if os.name == "nt":
        for letter in string.ascii_uppercase:
            drive = Path(f"{letter}:\\")
            if _safe_is_dir(drive):
                shortcuts.append({"label": f"Disque {letter}:", "path": str(drive)})
    return shortcuts


@app.get("/api/folders")
def list_folders(path: str = "") -> dict:
    if PUBLIC_MODE:
        raise HTTPException(status_code=403, detail="Exploration des dossiers désactivée en mode public.")
    target = Path(path.strip()).expanduser() if path.strip() else DEFAULT_OUTPUT_DIR
    if not _safe_is_dir(target):
        target = DEFAULT_OUTPUT_DIR if _safe_is_dir(DEFAULT_OUTPUT_DIR) else Path.home()
    target = target.resolve()

    folders: list[dict[str, str]] = []
    try:
        for entry in sorted(target.iterdir(), key=lambda p: p.name.lower()):
            if entry.name.startswith((".", "$")) or not _safe_is_dir(entry):
                continue
            folders.append({"name": entry.name, "path": str(entry)})
    except OSError:
        pass

    parent = str(target.parent) if target.parent != target else ""
    return {
        "current": str(target),
        "parent": parent,
        "shortcuts": _get_shortcuts(),
        "folders": folders,
    }


@app.post("/api/folders/create")
def create_folder(payload: CreateFolderRequest) -> dict:
    if PUBLIC_MODE:
        raise HTTPException(status_code=403, detail="Création de dossier désactivée en mode public.")
    name = payload.name.strip().strip("\\/")
    if not name or name in (".", "..") or any(c in name for c in '<>:"|?*'):
        raise HTTPException(status_code=400, detail="Nom de dossier invalide.")
    parent = Path(payload.parent.strip() or str(DEFAULT_OUTPUT_DIR)).resolve()
    if not _safe_is_dir(parent):
        raise HTTPException(status_code=400, detail="Dossier parent introuvable.")
    new_dir = parent / name
    try:
        new_dir.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        raise HTTPException(status_code=400, detail=f"Impossible de créer le dossier : {exc}") from exc
    return {"path": str(new_dir)}


@app.post("/api/browse-folder")
def browse_folder(payload: FolderRequest | None = None) -> dict:
    if PUBLIC_MODE:
        raise HTTPException(status_code=403, detail="Sélecteur local désactivé en mode public.")
    if not _is_interactive_default_desktop():
        return {"path": "", "isolated_desktop": True}

    raw = (payload.path if payload else "").strip()
    candidate = Path(raw).expanduser() if raw else DEFAULT_OUTPUT_DIR
    if not candidate.exists() or not candidate.is_dir():
        candidate = DEFAULT_OUTPUT_DIR if DEFAULT_OUTPUT_DIR.exists() else Path.home()
    initial = str(candidate.resolve())

    py_exe = Path(sys.executable)
    gui_exe = py_exe.with_name("pythonw.exe")
    runner = str(gui_exe if gui_exe.exists() else py_exe)

    script = (
        "import os, tkinter as tk; from tkinter import filedialog; "
        "r = tk.Tk(); "
        "r.attributes('-toolwindow', True); "
        "r.attributes('-alpha', 0.0); "
        "r.attributes('-topmost', True); "
        "r.geometry('1x1+300+300'); "
        "r.lift(); r.focus_force(); r.update(); "
        f"p = filedialog.askdirectory(parent=r, initialdir={initial!r}, title=\"Choisir le dossier d'arrivée\"); "
        "print(os.path.normpath(p) if p else ''); "
        "r.destroy()"
    )
    proc = subprocess.run(
        [runner, "-c", script],
        capture_output=True,
        text=True,
        timeout=180,
        startupinfo=_build_windows_startupinfo(),
    )
    if proc.returncode != 0:
        raise HTTPException(
            status_code=500,
            detail=f"Impossible d'ouvrir l'explorateur Windows : {(proc.stderr or '').strip()}",
        )
    lines = [line.strip() for line in (proc.stdout or "").splitlines() if line.strip()]
    return {"path": lines[-1] if lines else "", "isolated_desktop": False}


@app.post("/api/open-folder")
def open_folder(payload: FolderRequest) -> dict:
    if PUBLIC_MODE:
        raise HTTPException(status_code=403, detail="Ouverture de dossier désactivée en mode public.")
    target = Path(payload.path.strip() or str(DEFAULT_OUTPUT_DIR)).resolve()
    target.mkdir(parents=True, exist_ok=True)
    if os.name == "nt":
        os.startfile(str(target))  # type: ignore[attr-defined]
    elif sys.platform == "darwin":
        subprocess.Popen(["open", str(target)])
    else:
        subprocess.Popen(["xdg-open", str(target)])
    return {"ok": True, "path": str(target)}


def _sanitize_upload_filename(raw_name: str | None) -> str:
    """Nettoie un nom de fichier uploadé et vérifie son extension média."""
    base = (raw_name or "video.mp4").replace("\\", "/").split("/")[-1]
    p = Path(base)
    ext = p.suffix.lower()
    if ext not in ALLOWED_MEDIA_EXTENSIONS:
        raise HTTPException(
            status_code=400,
            detail=f"Extension non autorisée ({ext or 'aucune'}). Formats acceptés : MP4, MKV, MOV, AVI, WebM, TS.",
        )
    stem = re.sub(r"[^A-Za-z0-9._ -]", "_", p.stem).strip(" .-")
    if not stem:
        stem = "video"
    stem = stem[:80]
    return f"{stem}{ext}"


def _save_upload_limited(upload: UploadFile, dest: Path, max_bytes: int) -> None:
    """Copie un fichier uploadé par blocs en appliquant une taille maximale stricte."""
    written = 0
    chunk_size = 1024 * 1024
    try:
        with dest.open("wb") as out:
            while True:
                chunk = upload.file.read(chunk_size)
                if not chunk:
                    break
                written += len(chunk)
                if written > max_bytes:
                    raise HTTPException(
                        status_code=413,
                        detail=f"Fichier trop volumineux (limite : {MAX_UPLOAD_MB} Mo).",
                    )
                out.write(chunk)
    except Exception:
        dest.unlink(missing_ok=True)
        raise


def _cleanup_old_jobs(max_age_seconds: int = 7200) -> None:
    """Supprime les dossiers temporaires trop anciens en mode serveur public."""
    if not PUBLIC_MODE:
        return
    now = time.time()
    for child in JOBS_DIR.iterdir():
        if child.is_dir():
            try:
                if now - child.stat().st_mtime > max_age_seconds:
                    shutil.rmtree(child, ignore_errors=True)
            except OSError:
                pass


def _queue_worker_loop() -> None:
    while True:
        job_id = _JOB_QUEUE.get()
        try:
            with _JOBS_LOCK:
                job = _JOBS.get(job_id)
            if job is not None:
                _run_job_worker(job)
        finally:
            _JOB_QUEUE.task_done()


def _ensure_queue_worker() -> None:
    global _WORKER_STARTED
    with _WORKER_LOCK:
        if not _WORKER_STARTED:
            threading.Thread(target=_queue_worker_loop, daemon=True).start()
            _WORKER_STARTED = True


def _enqueue_job(job: JobState) -> None:
    _ensure_queue_worker()
    _JOB_QUEUE.put(job.job_id)


def _validate_job_inputs(
    output_mode: str,
    source_lang: str,
    target_lang: str,
    whisper_model: str,
    voice_id: str,
    background_volume: float,
    video_quality: str,
    domain_glossary: str,
    output_dir: str,
) -> tuple[str, Path]:
    base_whisper = whisper_model[:-3] if whisper_model.endswith(".en") else whisper_model
    if base_whisper not in WHISPER_MODELS:
        raise HTTPException(status_code=400, detail="Modèle Whisper invalide.")
    if source_lang not in SOURCE_LANGUAGES:
        raise HTTPException(status_code=400, detail="Langue source invalide.")
    if target_lang not in TARGET_LANGUAGES:
        raise HTTPException(status_code=400, detail="Langue cible invalide.")
    if voice_id not in PIPER_VOICES:
        raise HTTPException(status_code=400, detail="Voix de doublage invalide.")
    if video_quality not in QUALITY_PRESETS:
        raise HTTPException(status_code=400, detail="Profil de qualité invalide.")
    if domain_glossary not in DOMAIN_GLOSSARIES:
        raise HTTPException(status_code=400, detail="Glossaire invalide.")
    if output_mode not in ("dub_and_burn_subs", "dub_only", "burn_subs_only", "srt_only"):
        raise HTTPException(status_code=400, detail="Mode de sortie invalide.")
    if not math.isfinite(background_volume):
        raise HTTPException(status_code=400, detail="Volume de fond sonore invalide.")

    if PUBLIC_MODE:
        target_output_dir = DEFAULT_OUTPUT_DIR
    else:
        target_output_dir = Path(output_dir.strip()).expanduser() if output_dir.strip() else DEFAULT_OUTPUT_DIR
        try:
            target_output_dir.mkdir(parents=True, exist_ok=True)
        except Exception as exc:
            raise HTTPException(status_code=400, detail=f"Dossier de sortie invalide : {exc}") from exc

    return base_whisper, target_output_dir


def _resolve_custom_glossary_param(raw_json: str) -> list[dict[str, str]]:
    if isinstance(raw_json, str) and raw_json.strip():
        try:
            return parse_custom_glossary_json(raw_json)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
    return [] if PUBLIC_MODE else load_custom_glossary()


def _create_and_queue_single_job(
    video: UploadFile,
    output_mode: str,
    source_lang: str,
    target_lang: str,
    base_whisper: str,
    voice_id: str,
    background_volume: float,
    subtitle_mode: str,
    video_quality: str,
    domain_glossary: str,
    target_output_dir: Path,
    separate_vocals: bool = False,
    custom_entries: list[dict[str, str]] | None = None,
) -> JobState:
    safe_name = _sanitize_upload_filename(video.filename)
    job_id = uuid.uuid4().hex[:10]
    job_dir = JOBS_DIR / job_id
    job_dir.mkdir(parents=True, exist_ok=True)

    final_output_dir = (job_dir / "output") if PUBLIC_MODE else target_output_dir
    final_output_dir.mkdir(parents=True, exist_ok=True)

    input_path = job_dir / f"input_{safe_name}"
    _save_upload_limited(video, input_path, max_bytes=MAX_UPLOAD_MB * 1024 * 1024)

    is_sep = separate_vocals if isinstance(separate_vocals, bool) else False
    options = JobOptions(
        output_mode=output_mode,
        source_lang=source_lang,
        target_lang=target_lang,
        whisper_model=base_whisper,
        voice_id=voice_id,
        background_volume=resolve_background_volume(background_volume, is_sep),
        separate_vocals=is_sep,
        subtitle_mode=subtitle_mode if subtitle_mode in ("target", "fr", "bilingual") else "target",
        video_quality=video_quality,
        domain_glossary=domain_glossary,
        custom_glossary=list(custom_entries or []),
        output_dir=final_output_dir,
        output_basename=Path(safe_name).stem,
    )
    job = JobState(
        job_id=job_id,
        filename=safe_name,
        input_path=input_path,
        job_dir=job_dir,
        options=options,
    )
    with _JOBS_LOCK:
        _JOBS[job_id] = job
    _enqueue_job(job)
    return job


@app.post("/api/jobs")
async def create_job(
    video: UploadFile = File(...),
    output_mode: str = Form("dub_and_burn_subs"),
    source_lang: str = Form("en"),
    target_lang: str = Form("fr"),
    whisper_model: str = Form("base"),
    voice_id: str = Form("fr_FR-siwis-medium"),
    background_volume: float = Form(0.0),
    separate_vocals: bool = Form(False),
    subtitle_mode: str = Form("target"),
    video_quality: str = Form("high"),
    domain_glossary: str = Form("network_telecom"),
    custom_glossary: str = Form(""),
    output_dir: str = Form(""),
) -> dict:
    base_whisper, target_output_dir = _validate_job_inputs(
        output_mode, source_lang, target_lang, whisper_model,
        voice_id, background_volume, video_quality, domain_glossary, output_dir,
    )
    custom_entries = _resolve_custom_glossary_param(custom_glossary)
    _cleanup_old_jobs()
    job = _create_and_queue_single_job(
        video, output_mode, source_lang, target_lang, base_whisper,
        voice_id, background_volume, subtitle_mode, video_quality,
        domain_glossary, target_output_dir,
        separate_vocals=separate_vocals,
        custom_entries=custom_entries,
    )
    return {"job_id": job.job_id}


@app.post("/api/batches")
async def create_batch(
    videos: list[UploadFile] = File(...),
    output_mode: str = Form("dub_and_burn_subs"),
    source_lang: str = Form("en"),
    target_lang: str = Form("fr"),
    whisper_model: str = Form("base"),
    voice_id: str = Form("fr_FR-siwis-medium"),
    background_volume: float = Form(0.0),
    separate_vocals: bool = Form(False),
    subtitle_mode: str = Form("target"),
    video_quality: str = Form("high"),
    domain_glossary: str = Form("network_telecom"),
    custom_glossary: str = Form(""),
    output_dir: str = Form(""),
) -> dict:
    max_files = 20 if PUBLIC_MODE else 100
    if not videos:
        raise HTTPException(status_code=400, detail="Aucune vidéo sélectionnée.")
    if len(videos) > max_files:
        raise HTTPException(status_code=400, detail=f"Maximum {max_files} vidéos par lot.")

    base_whisper, target_output_dir = _validate_job_inputs(
        output_mode, source_lang, target_lang, whisper_model,
        voice_id, background_volume, video_quality, domain_glossary, output_dir,
    )
    custom_entries = _resolve_custom_glossary_param(custom_glossary)
    _cleanup_old_jobs()

    batch_id = uuid.uuid4().hex[:10]
    created_jobs: list[JobState] = []
    for vid in videos:
        job = _create_and_queue_single_job(
            vid, output_mode, source_lang, target_lang, base_whisper,
            voice_id, background_volume, subtitle_mode, video_quality,
            domain_glossary, target_output_dir,
            separate_vocals=separate_vocals,
            custom_entries=custom_entries,
        )
        created_jobs.append(job)

    with _JOBS_LOCK:
        _BATCHES[batch_id] = [j.job_id for j in created_jobs]

    return {"batch_id": batch_id, "job_ids": [j.job_id for j in created_jobs]}


@app.get("/api/batches/{batch_id}")
def get_batch(batch_id: str) -> dict:
    with _JOBS_LOCK:
        job_ids = _BATCHES.get(batch_id)
        if job_ids is None:
            raise HTTPException(status_code=404, detail="Lot introuvable.")
        jobs = [_JOBS[jid] for jid in job_ids if jid in _JOBS]

    total = len(jobs)
    completed = sum(1 for j in jobs if j.status == "completed")
    failed = sum(1 for j in jobs if j.status == "failed")
    cancelled = sum(1 for j in jobs if j.status == "cancelled")
    running = sum(1 for j in jobs if j.status == "running")
    queued = sum(1 for j in jobs if j.status == "queued")
    done_count = completed + failed + cancelled
    overall_progress = round(sum(j.progress for j in jobs) / max(total, 1), 1)

    if running > 0 or queued > 0:
        batch_status = "running"
    elif failed > 0 and completed == 0:
        batch_status = "failed"
    elif cancelled == total and total > 0:
        batch_status = "cancelled"
    else:
        batch_status = "completed"

    active_job = next((j for j in jobs if j.status == "running"), None) or next(
        (j for j in jobs if j.status == "queued"), None
    )
    return {
        "batch_id": batch_id,
        "status": batch_status,
        "total": total,
        "completed": completed,
        "failed": failed,
        "cancelled": cancelled,
        "running": running,
        "queued": queued,
        "done_count": done_count,
        "overall_progress": overall_progress,
        "active_filename": active_job.filename if active_job else "",
        "active_stage": active_job.stage if active_job else ("Terminé" if completed else "Erreur"),
        "active_message": active_job.message if active_job else f"{completed}/{total} vidéo(s) terminée(s).",
        "jobs": [j.to_dict() for j in jobs],
    }


@app.post("/api/batches/{batch_id}/cancel")
def cancel_batch(batch_id: str) -> dict:
    with _JOBS_LOCK:
        job_ids = _BATCHES.get(batch_id)
        if job_ids is None:
            raise HTTPException(status_code=404, detail="Lot introuvable.")
        for jid in job_ids:
            job = _JOBS.get(jid)
            if job:
                job.cancelled = True
                if job.status == "queued":
                    job.status = "cancelled"
                    job.stage = "Annulé"
                    job.message = "Traitement annulé."
    return {"ok": True}


@app.get("/api/jobs")
def list_jobs() -> list[dict]:
    if PUBLIC_MODE:
        raise HTTPException(status_code=403, detail="Liste des tâches désactivée en mode public.")
    with _JOBS_LOCK:
        jobs = list(_JOBS.values())
    return [
        {
            "job_id": j.job_id,
            "filename": j.filename,
            "status": j.status,
            "stage": j.stage,
            "progress": round(j.progress, 1),
        }
        for j in reversed(jobs[-10:])
    ]


@app.get("/api/jobs/{job_id}")
def get_job(job_id: str) -> dict:
    with _JOBS_LOCK:
        job = _JOBS.get(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Tâche introuvable.")
    return job.to_dict()


@app.post("/api/jobs/{job_id}/cancel")
def cancel_job(job_id: str) -> dict:
    with _JOBS_LOCK:
        job = _JOBS.get(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Tâche introuvable.")
    job.cancelled = True
    if job.status == "queued":
        job.status = "cancelled"
        job.stage = "Annulé"
        job.message = "Traitement annulé."
    return {"ok": True}


class SegmentUpdateItem(BaseModel):
    index: int
    start: float
    end: float
    text_en: str
    text_fr: str


class RerenderRequest(BaseModel):
    segments: list[SegmentUpdateItem]


@app.post("/api/jobs/{job_id}/rerender")
def rerender_job(job_id: str, payload: RerenderRequest) -> dict:
    """Met à jour les sous-titres FR édités et régénère le doublage / la vidéo sans ré-transcrire."""
    with _JOBS_LOCK:
        job = _JOBS.get(job_id)
    if not job or not job.result:
        raise HTTPException(status_code=404, detail="Tâche terminée introuvable.")
    if job.status == "running":
        raise HTTPException(status_code=409, detail="Une opération est déjà en cours sur cette tâche.")
    if len(payload.segments) > 5000:
        raise HTTPException(status_code=400, detail="Trop de segments fournis.")

    updated: list[TranscriptSegment] = []
    for s in payload.segments:
        if not (math.isfinite(s.start) and math.isfinite(s.end)) or s.start < 0.0 or s.end < s.start or s.end > 86400.0:
            raise HTTPException(status_code=400, detail="Horodatage de segment invalide.")
        updated.append(
            TranscriptSegment(
                index=s.index,
                start=s.start,
                end=s.end,
                text_en=s.text_en[:1000],
                text_fr=s.text_fr[:1000],
            )
        )
    job.result.segments = updated
    job.status = "running"
    job.cancelled = False
    job.stage = "Mise à jour"
    job.progress = 60.0
    job.message = "Régénération avec les sous-titres modifiés..."
    job.add_log("Mise à jour demandée après édition des sous-titres.")

    def worker() -> None:
        try:
            res = job.result
            assert res is not None
            write_srt(updated, res.srt_fr, mode="fr")
            write_srt(updated, res.srt_bilingual, mode="bilingual")
            write_vtt(updated, res.vtt_fr, mode="fr")

            info = get_video_info(job.input_path)
            quality = QUALITY_PRESETS.get(job.options.video_quality, QUALITY_PRESETS["high"])
            needs_dub = job.options.output_mode in ("dub_and_burn_subs", "dub_only")
            mixed_dub: Path | None = None
            if needs_dub:
                raw_dub = job.job_dir / "dub_fr_raw.wav"
                synthesize_dubbed_track(
                    segments=updated,
                    output_wav=raw_dub,
                    work_dir=job.job_dir,
                    total_duration=info.duration,
                    voice_id=job.options.voice_id,
                    domain=job.options.domain_glossary,
                    custom_glossary=job.options.custom_glossary,
                    on_progress=lambda r, m: _update_job_progress(job, "Doublage", 65.0 + r * 20.0, m),
                    cancel_check=lambda: job.cancelled,
                )
                audio_bg, effective_bg_volume = prepare_background_audio(
                    input_video=job.input_path,
                    job_dir=job.job_dir,
                    audio_sample_rate=quality.audio_sample_rate,
                    separate_vocals=job.options.separate_vocals,
                    background_volume=job.options.background_volume,
                    on_progress=lambda r, m: _update_job_progress(job, "Séparation", 85.0 + r * 2.0, m),
                    cancel_check=lambda: job.cancelled,
                )
                mixed_dub = job.job_dir / "dub_fr_mixed.wav"
                mix_dubbed_with_background(
                    raw_dub,
                    audio_bg,
                    mixed_dub,
                    background_volume=effective_bg_volume,
                    target_sample_rate=quality.audio_sample_rate,
                )

            if job.options.output_mode != "srt_only":
                burn_subs = job.options.output_mode in ("dub_and_burn_subs", "burn_subs_only")
                sub_file = res.srt_bilingual if job.options.subtitle_mode == "bilingual" else res.srt_fr
                _update_job_progress(job, "Rendu vidéo", 90.0, "Ré-assemblage haute qualité de la vidéo...")
                out_vid = res.output_video or (res.output_dir / f"{res.srt_fr.stem}.mp4")
                render_final_video(
                    input_video=job.input_path,
                    output_video=out_vid,
                    work_dir=job.job_dir,
                    dubbed_audio_wav=mixed_dub,
                    subtitle_srt=sub_file if burn_subs else res.srt_fr,
                    burn_subtitles=burn_subs,
                    soft_subtitles=not burn_subs,
                    crf=quality.crf,
                    preset=quality.preset,
                    audio_bitrate=quality.audio_bitrate,
                    audio_sample_rate=quality.audio_sample_rate,
                )
                res.output_video = out_vid

            job.status = "completed"
            job.stage = "Terminé"
            job.progress = 100.0
            job.message = "Vidéo mise à jour avec succès !"
            job.add_log("Mise à jour terminée.")
        except Exception as exc:
            job.status = "failed"
            job.stage = "Erreur"
            job.error = str(exc)
            job.message = f"Erreur lors de la mise à jour : {exc}"
            job.add_log(f"[ERREUR] {exc}")

    threading.Thread(target=worker, daemon=True).start()
    return {"ok": True}


def _update_job_progress(job: JobState, stage: str, pct: float, msg: str) -> None:
    job.stage = stage
    job.progress = pct
    job.message = msg
    job.add_log(f"[{stage}] {msg}")


@app.get("/api/jobs/{job_id}/file/{kind}")
def get_job_file(job_id: str, kind: str, download: bool = False) -> FileResponse:
    with _JOBS_LOCK:
        job = _JOBS.get(job_id)
    if not job or not job.result:
        raise HTTPException(status_code=404, detail="Fichier introuvable.")

    res = job.result
    tgt = res.target_lang
    src = res.source_lang
    vid_dl_name = res.output_video.name if res.output_video else f"{Path(job.filename).stem}_{tgt}.mp4"
    mapping: dict[str, tuple[Path | None, str, str]] = {
        "video": (res.output_video, "video/mp4", vid_dl_name),
        "srt_fr": (res.srt_target, "application/x-subrip; charset=utf-8", res.srt_target.name),
        "srt_en": (res.srt_source, "application/x-subrip; charset=utf-8", f"{Path(job.filename).stem}_{src}.srt"),
        "srt_bilingual": (
            res.srt_bilingual,
            "application/x-subrip; charset=utf-8",
            f"{Path(job.filename).stem}_{tgt}_{src}.srt",
        ),
        "vtt_fr": (res.vtt_target, "text/vtt; charset=utf-8", f"{Path(job.filename).stem}_{tgt}.vtt"),
    }
    if kind not in mapping:
        raise HTTPException(status_code=404, detail="Type de fichier inconnu.")

    path, media_type, dl_name = mapping[kind]
    if path is None or not path.exists():
        raise HTTPException(status_code=404, detail="Fichier non généré.")

    if download:
        return FileResponse(path=str(path), media_type=media_type, filename=dl_name)
    return FileResponse(path=str(path), media_type=media_type)


def _is_port_in_use(host: str, port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.settimeout(0.4)
        return s.connect_ex((host, port)) == 0


def main() -> None:
    parser = argparse.ArgumentParser(description="Serveur Traducteur Vidéo Multilingue")
    parser.add_argument("--host", default="0.0.0.0" if PUBLIC_MODE else "127.0.0.1")
    parser.add_argument("--port", type=int, default=DEFAULT_PORT)
    parser.add_argument("--open", action="store_true", help="Ouvre automatiquement le navigateur")
    args = parser.parse_args()

    url = f"http://{args.host}:{args.port}"
    if not PUBLIC_MODE and _is_port_in_use(args.host, args.port):
        print(f"Traducteur Vidéo est déjà actif sur {url}")
        if args.open:
            webbrowser.open(url)
        return

    print(f"Traducteur Vidéo Multilingue démarré sur {url}")
    if args.open:
        threading.Timer(1.2, lambda: webbrowser.open(url)).start()

    uvicorn.run(app, host=args.host, port=args.port, log_level="info")


if __name__ == "__main__":
    main()
