#!/usr/bin/env bash
set -e
cd "$(dirname "$0")"

if [ -x ".venv/bin/python" ]; then
    PY=".venv/bin/python"
else
    echo "Premiere installation : creation de l'environnement et telechargement des dependances..."
    if command -v uv >/dev/null 2>&1; then
        uv sync
        PY=".venv/bin/python"
    elif command -v python3 >/dev/null 2>&1; then
        python3 -m venv .venv
        PY=".venv/bin/python"
        "$PY" -m pip install --upgrade pip
        "$PY" -m pip install -r requirements.txt
    else
        echo "Python 3.10+ introuvable. Installe Python 3 puis relance ce script."
        exit 1
    fi
fi

if ! "$PY" -c "import fastapi, faster_whisper, transformers, piper" >/dev/null 2>&1; then
    echo "Installation des dependances manquantes depuis requirements.txt..."
    "$PY" -m pip install -r requirements.txt
fi

echo "Demarrage de Traducteur Video Multilingue..."
"$PY" app.py --open
