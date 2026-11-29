#!/usr/bin/env bash
set -e
cd "$(dirname "$0")"

if [ -x ".venv/bin/python" ]; then
    PY=".venv/bin/python"
else
    echo "=== Configuration initiale de Traducteur Video ==="
    if command -v uv >/dev/null 2>&1; then
        uv sync
        PY=".venv/bin/python"
    elif command -v python3 >/dev/null 2>&1; then
        python3 -m venv .venv
        PY=".venv/bin/python"
        "$PY" -m pip install --upgrade pip
        "$PY" -m pip install -r requirements.txt
    else
        echo "Python 3.10+ n'est pas encore installe sur cet ordinateur."
        read -r -p "Voulez-vous installer automatiquement Python et les dependances via uv ? [O/n] " ans
        if [ "${ans:-O}" != "O" ] && [ "${ans:-O}" != "o" ]; then
            echo "Installation annulee."
            exit 1
        fi
        curl -LsSf https://astral.sh/uv/install.sh | sh
        export PATH="$HOME/.local/bin:$PATH"
        uv python install 3.10
        uv sync
        PY=".venv/bin/python"
    fi
fi

if ! "$PY" -c "import fastapi, faster_whisper, transformers, piper" >/dev/null 2>&1; then
    echo "Installation des dependances manquantes depuis requirements.txt..."
    "$PY" -m pip install -r requirements.txt
fi

echo "Demarrage de Traducteur Video Multilingue..."
"$PY" app.py --open
