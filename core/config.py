"""Configuration centrale et catalogue des langues et modèles locaux."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
MODELS_DIR = BASE_DIR / "models"
PIPER_DIR = MODELS_DIR / "piper"
WHISPER_DIR = MODELS_DIR / "whisper"
TRANSLATION_DIR = MODELS_DIR / "translation"
UVR_DIR = MODELS_DIR / "uvr"
JOBS_DIR = BASE_DIR / "jobs"
DEFAULT_OUTPUT_DIR = BASE_DIR / "sortie_fr"
CUSTOM_GLOSSARY_PATH = BASE_DIR / "custom_glossary.json"

for _d in (MODELS_DIR, PIPER_DIR, WHISPER_DIR, TRANSLATION_DIR, UVR_DIR, JOBS_DIR, DEFAULT_OUTPUT_DIR):
    _d.mkdir(parents=True, exist_ok=True)

UVR_MODEL_REPO = "mortimerme/repocollect"
UVR_MODEL_FILENAME = "UVR-MDX-NET-Inst_HQ_4.onnx"
UVR_MODEL_SUBPATH = f"onnx/{UVR_MODEL_FILENAME}"


@dataclass(frozen=True)
class LanguageInfo:
    code: str
    label: str
    preview_text: str = ""


SOURCE_LANGUAGES: dict[str, LanguageInfo] = {
    "auto": LanguageInfo("auto", "Détection automatique"),
    "en": LanguageInfo("en", "Anglais (EN)"),
    "fr": LanguageInfo("fr", "Français (FR)"),
    "es": LanguageInfo("es", "Espagnol (ES)"),
    "de": LanguageInfo("de", "Allemand (DE)"),
    "it": LanguageInfo("it", "Italien (IT)"),
    "pt": LanguageInfo("pt", "Portugais (PT)"),
    "nl": LanguageInfo("nl", "Néerlandais (NL)"),
    "ru": LanguageInfo("ru", "Russe (RU)"),
    "ar": LanguageInfo("ar", "Arabe (AR)"),
    "ja": LanguageInfo("ja", "Japonais (JA)"),
    "zh": LanguageInfo("zh", "Chinois (ZH)"),
    "ko": LanguageInfo("ko", "Coréen (KO)"),
}

TARGET_LANGUAGES: dict[str, LanguageInfo] = {
    "fr": LanguageInfo(
        "fr",
        "Français (FR)",
        "Bonjour ! Voici un aperçu de cette voix française pour le doublage de votre vidéo.",
    ),
    "en": LanguageInfo(
        "en",
        "Anglais (EN)",
        "Hello! Here is a preview of this English voice for dubbing your video.",
    ),
    "es": LanguageInfo(
        "es",
        "Espagnol (ES)",
        "Hola. Aquí tienes una muestra de esta voz en español para doblar tu video.",
    ),
    "de": LanguageInfo(
        "de",
        "Allemand (DE)",
        "Hallo! Hier ist eine Hörprobe dieser deutschen Stimme für die Synchronisation Ihres Videos.",
    ),
    "it": LanguageInfo(
        "it",
        "Italien (IT)",
        "Ciao! Ecco un'anteprima di questa voce italiana per il doppiaggio del tuo video.",
    ),
    "pt": LanguageInfo(
        "pt",
        "Portugais (PT)",
        "Olá! Aqui está uma prévia desta voz em português para a dublagem do seu vídeo.",
    ),
    "nl": LanguageInfo(
        "nl",
        "Néerlandais (NL)",
        "Hallo! Dit is een voorbeeld van deze Nederlandse stem voor het nasynchroniseren van je video.",
    ),
    "ru": LanguageInfo(
        "ru",
        "Russe (RU)",
        "Привет! Это пример русского голоса для озвучивания вашего видео.",
    ),
    "ar": LanguageInfo(
        "ar",
        "Arabe (AR)",
        "مرحبا! هذا نموذج لهذا الصوت العربي لدبلجة الفيديو الخاص بك.",
    ),
}


@dataclass(frozen=True)
class PiperVoice:
    id: str
    lang: str
    label: str
    gender: str
    quality: str
    hf_subpath: str  # chemin relatif dans rhasspy/piper-voices


PIPER_VOICES: dict[str, PiperVoice] = {
    # Français
    "fr_FR-siwis-medium": PiperVoice(
        id="fr_FR-siwis-medium",
        lang="fr",
        label="Siwis (Féminine · Naturelle & claire)",
        gender="F",
        quality="medium",
        hf_subpath="fr/fr_FR/siwis/medium/fr_FR-siwis-medium",
    ),
    "fr_FR-tom-medium": PiperVoice(
        id="fr_FR-tom-medium",
        lang="fr",
        label="Tom (Masculine · Posée)",
        gender="M",
        quality="medium",
        hf_subpath="fr/fr_FR/tom/medium/fr_FR-tom-medium",
    ),
    "fr_FR-upmc-medium": PiperVoice(
        id="fr_FR-upmc-medium",
        lang="fr",
        label="UPMC (Neutre · Studio)",
        gender="M/F",
        quality="medium",
        hf_subpath="fr/fr_FR/upmc/medium/fr_FR-upmc-medium",
    ),
    "fr_FR-gilles-low": PiperVoice(
        id="fr_FR-gilles-low",
        lang="fr",
        label="Gilles (Masculine · Ultra-rapide)",
        gender="M",
        quality="low",
        hf_subpath="fr/fr_FR/gilles/low/fr_FR-gilles-low",
    ),
    # Anglais
    "en_US-lessac-high": PiperVoice(
        id="en_US-lessac-high",
        lang="en",
        label="Lessac US ★ Haute qualité (Féminine)",
        gender="F",
        quality="high",
        hf_subpath="en/en_US/lessac/high/en_US-lessac-high",
    ),
    "en_US-ryan-high": PiperVoice(
        id="en_US-ryan-high",
        lang="en",
        label="Ryan US ★ Haute qualité (Masculine)",
        gender="M",
        quality="high",
        hf_subpath="en/en_US/ryan/high/en_US-ryan-high",
    ),
    "en_GB-cori-high": PiperVoice(
        id="en_GB-cori-high",
        lang="en",
        label="Cori UK ★ Haute qualité (Féminine britannique)",
        gender="F",
        quality="high",
        hf_subpath="en/en_GB/cori/high/en_GB-cori-high",
    ),
    "en_US-lessac-medium": PiperVoice(
        id="en_US-lessac-medium",
        lang="en",
        label="Lessac US (Féminine · Rapide)",
        gender="F",
        quality="medium",
        hf_subpath="en/en_US/lessac/medium/en_US-lessac-medium",
    ),
    "en_GB-alan-medium": PiperVoice(
        id="en_GB-alan-medium",
        lang="en",
        label="Alan UK (Masculine · Britannique)",
        gender="M",
        quality="medium",
        hf_subpath="en/en_GB/alan/medium/en_GB-alan-medium",
    ),
    # Espagnol
    "es_MX-claude-high": PiperVoice(
        id="es_MX-claude-high",
        lang="es",
        label="Claude MX ★ Haute qualité (Amérique latine)",
        gender="F",
        quality="high",
        hf_subpath="es/es_MX/claude/high/es_MX-claude-high",
    ),
    "es_ES-davefx-medium": PiperVoice(
        id="es_ES-davefx-medium",
        lang="es",
        label="Davefx ES (Masculine · Espagne)",
        gender="M",
        quality="medium",
        hf_subpath="es/es_ES/davefx/medium/es_ES-davefx-medium",
    ),
    "es_ES-sharvard-medium": PiperVoice(
        id="es_ES-sharvard-medium",
        lang="es",
        label="Sharvard ES (Mixte · Espagne)",
        gender="M/F",
        quality="medium",
        hf_subpath="es/es_ES/sharvard/medium/es_ES-sharvard-medium",
    ),
    # Allemand
    "de_DE-thorsten-high": PiperVoice(
        id="de_DE-thorsten-high",
        lang="de",
        label="Thorsten ★ Haute qualité (Masculine)",
        gender="M",
        quality="high",
        hf_subpath="de/de_DE/thorsten/high/de_DE-thorsten-high",
    ),
    "de_DE-kerstin-medium": PiperVoice(
        id="de_DE-kerstin-medium",
        lang="de",
        label="Kerstin (Féminine · Claire)",
        gender="F",
        quality="medium",
        hf_subpath="de/de_DE/kerstin/medium/de_DE-kerstin-medium",
    ),
    # Italien
    "it_IT-serena-high": PiperVoice(
        id="it_IT-serena-high",
        lang="it",
        label="Serena ★ Haute qualité (Féminine)",
        gender="F",
        quality="high",
        hf_subpath="it/it_IT/serena/high/it_IT-serena-high",
    ),
    "it_IT-paola-medium": PiperVoice(
        id="it_IT-paola-medium",
        lang="it",
        label="Paola (Féminine · Claire)",
        gender="F",
        quality="medium",
        hf_subpath="it/it_IT/paola/medium/it_IT-paola-medium",
    ),
    # Portugais
    "pt_BR-faber-medium": PiperVoice(
        id="pt_BR-faber-medium",
        lang="pt",
        label="Faber BR (Masculine · Brésil)",
        gender="M",
        quality="medium",
        hf_subpath="pt/pt_BR/faber/medium/pt_BR-faber-medium",
    ),
    "pt_BR-cadu-medium": PiperVoice(
        id="pt_BR-cadu-medium",
        lang="pt",
        label="Cadu BR (Masculine · Brésil)",
        gender="M",
        quality="medium",
        hf_subpath="pt/pt_BR/cadu/medium/pt_BR-cadu-medium",
    ),
    # Néerlandais
    "nl_NL-pim-medium": PiperVoice(
        id="nl_NL-pim-medium",
        lang="nl",
        label="Pim NL (Masculine · Pays-Bas)",
        gender="M",
        quality="medium",
        hf_subpath="nl/nl_NL/pim/medium/nl_NL-pim-medium",
    ),
    "nl_BE-nathalie-medium": PiperVoice(
        id="nl_BE-nathalie-medium",
        lang="nl",
        label="Nathalie BE (Féminine · Belgique)",
        gender="F",
        quality="medium",
        hf_subpath="nl/nl_BE/nathalie/medium/nl_BE-nathalie-medium",
    ),
    # Russe
    "ru_RU-irina-medium": PiperVoice(
        id="ru_RU-irina-medium",
        lang="ru",
        label="Irina (Féminine · Claire)",
        gender="F",
        quality="medium",
        hf_subpath="ru/ru_RU/irina/medium/ru_RU-irina-medium",
    ),
    "ru_RU-dmitri-medium": PiperVoice(
        id="ru_RU-dmitri-medium",
        lang="ru",
        label="Dmitri (Masculine · Posée)",
        gender="M",
        quality="medium",
        hf_subpath="ru/ru_RU/dmitri/medium/ru_RU-dmitri-medium",
    ),
    # Arabe
    "ar_JO-kareem-medium": PiperVoice(
        id="ar_JO-kareem-medium",
        lang="ar",
        label="Kareem (Masculine · Arabe standard)",
        gender="M",
        quality="medium",
        hf_subpath="ar/ar_JO/kareem/medium/ar_JO-kareem-medium",
    ),
}

WHISPER_MODELS: dict[str, str] = {
    "tiny": "Tiny (~75 Mo · Très rapide)",
    "base": "Base (~145 Mo · Recommandé CPU)",
    "small": "Small (~480 Mo · Haute précision)",
    "medium": "Medium (~1.5 Go · Précision maximale, plus lent sur CPU)",
}


@dataclass(frozen=True)
class QualityPreset:
    id: str
    label: str
    crf: int
    preset: str
    audio_bitrate: str
    audio_sample_rate: int


QUALITY_PRESETS: dict[str, QualityPreset] = {
    "ultra": QualityPreset(
        id="ultra",
        label="Studio Maximale (H.264 CRF 15 · Audio 48 kHz / 320 kbps)",
        crf=15,
        preset="slow",
        audio_bitrate="320k",
        audio_sample_rate=48000,
    ),
    "high": QualityPreset(
        id="high",
        label="Haute qualité (H.264 CRF 18 · Audio 48 kHz / 256 kbps · Recommandé)",
        crf=18,
        preset="medium",
        audio_bitrate="256k",
        audio_sample_rate=48000,
    ),
    "balanced": QualityPreset(
        id="balanced",
        label="Équilibrée / Rapide (H.264 CRF 21 · Audio 48 kHz / 192 kbps)",
        crf=21,
        preset="veryfast",
        audio_bitrate="192k",
        audio_sample_rate=48000,
    ),
}

# Paires directes Helsinki-NLP vérifiées sur HuggingFace.
# Toute autre paire passe automatiquement par un pivot via l'anglais (src -> en -> tgt).
DIRECT_MARIAN_MODELS: dict[tuple[str, str], str] = {
    ("en", "fr"): "Helsinki-NLP/opus-mt-en-fr",
    ("en", "es"): "Helsinki-NLP/opus-mt-en-es",
    ("en", "de"): "Helsinki-NLP/opus-mt-en-de",
    ("en", "it"): "Helsinki-NLP/opus-mt-en-it",
    ("en", "pt"): "Helsinki-NLP/opus-mt-tc-big-en-pt",
    ("en", "nl"): "Helsinki-NLP/opus-mt-en-nl",
    ("en", "ru"): "Helsinki-NLP/opus-mt-en-ru",
    ("en", "ar"): "Helsinki-NLP/opus-mt-en-ar",
    ("fr", "en"): "Helsinki-NLP/opus-mt-fr-en",
    ("fr", "es"): "Helsinki-NLP/opus-mt-fr-es",
    ("fr", "de"): "Helsinki-NLP/opus-mt-fr-de",
    ("fr", "ru"): "Helsinki-NLP/opus-mt-fr-ru",
    ("fr", "ar"): "Helsinki-NLP/opus-mt-fr-ar",
    ("es", "en"): "Helsinki-NLP/opus-mt-es-en",
    ("es", "fr"): "Helsinki-NLP/opus-mt-es-fr",
    ("es", "de"): "Helsinki-NLP/opus-mt-es-de",
    ("es", "it"): "Helsinki-NLP/opus-mt-es-it",
    ("es", "nl"): "Helsinki-NLP/opus-mt-es-nl",
    ("es", "ru"): "Helsinki-NLP/opus-mt-es-ru",
    ("es", "ar"): "Helsinki-NLP/opus-mt-es-ar",
    ("de", "en"): "Helsinki-NLP/opus-mt-de-en",
    ("de", "fr"): "Helsinki-NLP/opus-mt-de-fr",
    ("de", "es"): "Helsinki-NLP/opus-mt-de-es",
    ("de", "it"): "Helsinki-NLP/opus-mt-de-it",
    ("de", "nl"): "Helsinki-NLP/opus-mt-de-nl",
    ("de", "ar"): "Helsinki-NLP/opus-mt-de-ar",
    ("it", "en"): "Helsinki-NLP/opus-mt-it-en",
    ("it", "fr"): "Helsinki-NLP/opus-mt-it-fr",
    ("it", "es"): "Helsinki-NLP/opus-mt-it-es",
    ("it", "de"): "Helsinki-NLP/opus-mt-it-de",
    ("it", "ar"): "Helsinki-NLP/opus-mt-it-ar",
    ("pt", "en"): "Helsinki-NLP/opus-mt-ROMANCE-en",
    ("nl", "en"): "Helsinki-NLP/opus-mt-nl-en",
    ("nl", "fr"): "Helsinki-NLP/opus-mt-nl-fr",
    ("nl", "es"): "Helsinki-NLP/opus-mt-nl-es",
    ("ru", "en"): "Helsinki-NLP/opus-mt-ru-en",
    ("ru", "fr"): "Helsinki-NLP/opus-mt-ru-fr",
    ("ru", "es"): "Helsinki-NLP/opus-mt-ru-es",
    ("ru", "ar"): "Helsinki-NLP/opus-mt-ru-ar",
    ("ar", "en"): "Helsinki-NLP/opus-mt-ar-en",
    ("ar", "fr"): "Helsinki-NLP/opus-mt-ar-fr",
    ("ar", "es"): "Helsinki-NLP/opus-mt-ar-es",
    ("ar", "de"): "Helsinki-NLP/opus-mt-ar-de",
    ("ar", "it"): "Helsinki-NLP/opus-mt-ar-it",
    ("ar", "ru"): "Helsinki-NLP/opus-mt-ar-ru",
    ("ja", "en"): "Helsinki-NLP/opus-mt-ja-en",
    ("ja", "fr"): "Helsinki-NLP/opus-mt-ja-fr",
    ("ja", "es"): "Helsinki-NLP/opus-mt-ja-es",
    ("ja", "de"): "Helsinki-NLP/opus-mt-ja-de",
    ("ja", "it"): "Helsinki-NLP/opus-mt-ja-it",
    ("ja", "pt"): "Helsinki-NLP/opus-mt-ja-pt",
    ("ja", "nl"): "Helsinki-NLP/opus-mt-ja-nl",
    ("ja", "ru"): "Helsinki-NLP/opus-mt-ja-ru",
    ("ja", "ar"): "Helsinki-NLP/opus-mt-ja-ar",
    ("zh", "en"): "Helsinki-NLP/opus-mt-zh-en",
    ("zh", "de"): "Helsinki-NLP/opus-mt-zh-de",
    ("zh", "it"): "Helsinki-NLP/opus-mt-zh-it",
    ("zh", "nl"): "Helsinki-NLP/opus-mt-zh-nl",
    ("ko", "en"): "Helsinki-NLP/opus-mt-ko-en",
    ("ko", "fr"): "Helsinki-NLP/opus-mt-ko-fr",
    ("ko", "es"): "Helsinki-NLP/opus-mt-ko-es",
    ("ko", "de"): "Helsinki-NLP/opus-mt-ko-de",
    ("ko", "ru"): "Helsinki-NLP/opus-mt-ko-ru",
}

CPU_THREADS = max(1, min(os.cpu_count() or 4, 8))
DEFAULT_PORT = int(os.environ.get("PORT", "8765"))
PUBLIC_MODE = os.environ.get("PUBLIC_MODE", "").strip().lower() in ("1", "true", "yes")
MAX_UPLOAD_MB = int(os.environ.get("MAX_UPLOAD_MB", "500" if PUBLIC_MODE else "4096"))
ALLOWED_MEDIA_EXTENSIONS = {
    ".mp4", ".mkv", ".mov", ".avi", ".webm", ".m4v", ".ts", ".mts", ".m2ts",
    ".flv", ".wmv", ".mpg", ".mpeg", ".mp3", ".wav", ".aac", ".ogg",
}
