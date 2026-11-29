"""Séparation locale voix / musique & bruitages via UVR-MDX-NET (sherpa-onnx, 100% hors ligne après téléchargement)."""

from __future__ import annotations

import shutil
import threading
from pathlib import Path
from typing import Callable

import numpy as np
import soundfile as sf

from .config import (
    CPU_THREADS,
    UVR_DIR,
    UVR_MODEL_FILENAME,
    UVR_MODEL_REPO,
    UVR_MODEL_SUBPATH,
)

_SEPARATOR_LOCK = threading.Lock()
_SEPARATOR_INSTANCE = None


def ensure_uvr_model(
    on_status: Callable[[str], None] | None = None,
) -> Path:
    """Télécharge le modèle ONNX UVR-MDX-NET dans models/uvr si absent."""
    UVR_DIR.mkdir(parents=True, exist_ok=True)
    target_path = UVR_DIR / UVR_MODEL_FILENAME
    if target_path.exists() and target_path.stat().st_size > 1_000_000:
        return target_path

    if on_status:
        on_status("Téléchargement unique du modèle de séparation voix/musique (UVR-MDX-NET)...")

    from huggingface_hub import hf_hub_download

    downloaded = hf_hub_download(
        repo_id=UVR_MODEL_REPO,
        filename=UVR_MODEL_SUBPATH,
    )
    shutil.copy2(downloaded, target_path)
    return target_path


def _get_separator(on_status: Callable[[str], None] | None = None):
    global _SEPARATOR_INSTANCE
    with _SEPARATOR_LOCK:
        if _SEPARATOR_INSTANCE is not None:
            return _SEPARATOR_INSTANCE

        try:
            import sherpa_onnx
        except ImportError as exc:
            raise RuntimeError(
                "Le module 'sherpa-onnx' est requis pour séparer la voix de la musique. "
                "Installe-le avec : pip install sherpa-onnx"
            ) from exc

        model_path = ensure_uvr_model(on_status=on_status)
        if not model_path.is_file():
            raise RuntimeError(f"Modèle de séparation introuvable : {model_path}")

        config = sherpa_onnx.OfflineSourceSeparationConfig(
            model=sherpa_onnx.OfflineSourceSeparationModelConfig(
                uvr=sherpa_onnx.OfflineSourceSeparationUvrModelConfig(
                    model=str(model_path),
                ),
                num_threads=max(1, min(CPU_THREADS, 4)),
                debug=False,
                provider="cpu",
            )
        )
        if not config.validate():
            raise RuntimeError("Configuration sherpa-onnx UVR invalide.")

        if on_status:
            on_status("Initialisation du moteur local de séparation vocale...")
        _SEPARATOR_INSTANCE = sherpa_onnx.OfflineSourceSeparation(config)
        return _SEPARATOR_INSTANCE


def _to_stereo_float32(samples: np.ndarray) -> np.ndarray:
    """Normalise un tableau audio soundfile (N, C) en stéréo float32 (2, N)."""
    arr = np.asarray(samples, dtype=np.float32)
    if arr.ndim == 1:
        arr = arr[:, None]
    channels = arr.shape[1]
    if channels == 1:
        arr = np.repeat(arr, 2, axis=1)
    elif channels > 2:
        arr = arr[:, :2]
    return np.ascontiguousarray(arr.T, dtype=np.float32)


def _stem_to_soundfile_shape(stem_data: np.ndarray) -> np.ndarray:
    """Convertit une sortie (C, N) de sherpa-onnx vers (N, C) pour soundfile."""
    arr = np.asarray(stem_data, dtype=np.float32)
    if arr.ndim == 2 and arr.shape[0] <= 2 and arr.shape[1] > arr.shape[0]:
        return arr.T
    return arr


def separate_vocals_and_instrumental(
    input_wav: Path,
    instrumental_wav: Path,
    vocals_wav: Path | None = None,
    on_progress: Callable[[float, str], None] | None = None,
    cancel_check: Callable[[], bool] | None = None,
    chunk_seconds: float = 90.0,
) -> Path:
    """Sépare la voix d'origine (vocals) et le fond sonore (musique + bruitages).

    Traite par tranches pour borner l'empreinte RAM sur les vidéos longues.
    Retourne le chemin vers ``instrumental_wav`` (piste sans voix source).
    """
    if on_progress:
        on_progress(0.05, "Préparation de la séparation voix / musique...")

    separator = _get_separator(
        on_status=(lambda m: on_progress(0.1, m)) if on_progress else None
    )

    samples, sample_rate = sf.read(str(input_wav), dtype="float32", always_2d=True)
    stereo = _to_stereo_float32(samples)
    total_samples = stereo.shape[1]
    if total_samples == 0:
        raise RuntimeError("Piste audio vide lors de la séparation voix/musique.")

    chunk_size = max(int(chunk_seconds * sample_rate), sample_rate * 10)
    inst_chunks: list[np.ndarray] = []
    vocal_chunks: list[np.ndarray] = []
    out_sr = sample_rate

    starts = list(range(0, total_samples, chunk_size))
    total_chunks = max(1, len(starts))

    for idx, start in enumerate(starts):
        if cancel_check and cancel_check():
            raise InterruptedError("Séparation audio annulée par l'utilisateur.")

        end = min(total_samples, start + chunk_size)
        part = np.ascontiguousarray(stereo[:, start:end], dtype=np.float32)
        output = separator.process(sample_rate=sample_rate, samples=part)
        out_sr = int(output.sample_rate or sample_rate)

        non_vocals = _stem_to_soundfile_shape(output.stems[0].data)
        inst_chunks.append(non_vocals)
        if vocals_wav is not None and len(output.stems) > 1:
            vocal_chunks.append(_stem_to_soundfile_shape(output.stems[1].data))

        if on_progress:
            ratio = 0.15 + 0.80 * ((idx + 1) / total_chunks)
            on_progress(ratio, f"Suppression de la voix source ({idx + 1}/{total_chunks})...")

    instrumental_wav.parent.mkdir(parents=True, exist_ok=True)
    merged_inst = np.concatenate(inst_chunks, axis=0) if len(inst_chunks) > 1 else inst_chunks[0]
    sf.write(str(instrumental_wav), merged_inst, samplerate=out_sr, subtype="PCM_16")

    if vocals_wav is not None and vocal_chunks:
        vocals_wav.parent.mkdir(parents=True, exist_ok=True)
        merged_vocals = np.concatenate(vocal_chunks, axis=0) if len(vocal_chunks) > 1 else vocal_chunks[0]
        sf.write(str(vocals_wav), merged_vocals, samplerate=out_sr, subtype="PCM_16")

    if on_progress:
        on_progress(1.0, "Fond musical et bruitages isolés sans la voix source.")

    return instrumental_wav
