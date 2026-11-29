---
title: Traducteur Vidéo Multilingue
emoji: 🎬
colorFrom: blue
colorTo: indigo
sdk: gradio
app_file: space_app.py
python_version: "3.10"
---

# Traducteur Vidéo Multilingue · 100% Local

Logiciel complet, responsive et autonome (sans API payante) pour transcrire, traduire, sous-titrer et doubler des vidéos localement :

- **12 langues sources (+ détection automatique)** via `faster-whisper` (`tiny`, `base`, `small`, `medium` ; modèle `.en` spécialisé pour l'anglais)
- **9 langues cibles** avec traduction locale `Helsinki-NLP/opus-mt` (directe ou par pivot anglais automatique) : Français, Anglais, Espagnol, Allemand, Italien, Portugais, Néerlandais, Russe, Arabe
- **Doublage vocal neural** via `Piper TTS` (avec **aperçu audio instantané** avant lancement et voix `★ Haute qualité`)
- **Mixage audio 48 kHz** avec conservation atténuée et *ducking* du fond sonore original
- **3 profils de qualité vidéo & audio** : Studio Maximale (`CRF 15`, `320 kbps`), Haute qualité (`CRF 18`, `256 kbps`), Équilibrée (`CRF 21`, `192 kbps`), ou copie vidéo directe (`-c:v copy`) sans incrustation
- **Interface web responsive** : glisser-déposer, sélecteur de dossier de sortie, nommage automatique `<nom>_<lang>.mp4` et `<nom>_<lang>.srt`, lecteur intégré et éditeur de sous-titres avec régénération rapide

---

## Prérequis communs

- **Python** : `3.10`, `3.11` ou `3.12`
- **Git** (pour cloner le dépôt)
- **Espace disque** : ~2 à 4 Go pour l'environnement Python (`torch`, `faster-whisper`, etc.) + ~500 Mo à 2 Go selon les modèles IA téléchargés
- **Connexion Internet** : uniquement lors de l'installation des dépendances et au premier téléchargement de chaque modèle/voix (ensuite tout fonctionne hors ligne)
- **Dépendances Python** : listées dans [`requirements.txt`](requirements.txt) et [`pyproject.toml`](pyproject.toml) (`fastapi`, `uvicorn`, `python-multipart`, `faster-whisper`, `transformers`, `sentencepiece`, `torch`, `piper-tts`, `imageio-ffmpeg`, `numpy`, `soundfile`, `huggingface-hub`, `srt`).

---

## Installation & Lancement selon le système

### 1. Windows (10 / 11)

#### Outils à installer
- [Python 3.10–3.12](https://www.python.org/downloads/windows/) *(cocher **Add Python to PATH** lors de l'installation ; inclut `tkinter` pour la fenêtre Windows **Parcourir**)*
- [Git for Windows](https://git-scm.com/download/win)
- *(Optionnel, recommandé)* [uv](https://docs.astral.sh/uv/) pour une installation plus rapide :
  ```powershell
  powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"
  ```
- *(Optionnel)* `FFmpeg` : déjà embarqué automatiquement par `imageio-ffmpeg`, aucune installation manuelle requise.

#### Étapes jusqu'au lancement
```powershell
git clone https://github.com/hermannkeke007/traducteur-video.git
cd traducteur-video
.\Lancer_Traducteur.bat
```
**Lancement :**
- Double-clique sur **`Lancer_Traducteur.bat`** pour lancer directement.
- Ou double-clique sur **`Installer_Bureau_Win11.bat`** pour installer Python/dépendances si besoin et créer le raccourci **Traducteur Video** directement sur ton **Bureau Windows 11**.
> **Installation guidée 100 % automatique** : si Python n'est pas encore installé sur le PC, le lanceur propose de le télécharger et l'installer automatiquement (via `winget` ou `uv`), puis crée `.venv` et télécharge toutes les dépendances (`requirements.txt`), avant d'ouvrir l'application dans le navigateur. Les lancements suivants sont instantanés.

---

### 2. macOS (Apple Silicon / Intel)

#### Outils à installer (via Homebrew)
```bash
brew install git python@3.11 python-tk@3.11 ffmpeg
```
*(Optionnel : `brew install uv`)*

#### Étapes jusqu'au lancement
```bash
git clone https://github.com/hermannkeke007/traducteur-video.git
cd traducteur-video
chmod +x lancer.sh
./lancer.sh
```
> `./lancer.sh` crée `.venv` et installe automatiquement les dépendances au premier lancement si ce n'est pas encore fait, puis lance l'application.

---

### 3. Linux (Ubuntu / Debian / Fedora / Arch)

> Sur Linux, `libsndfile1` (pour `soundfile`), `python3-tk` (pour le bouton **Parcourir**) et `ffmpeg` doivent être installés au niveau du système.

#### Dépendances système à installer
- **Ubuntu / Debian** :
  ```bash
  sudo apt update
  sudo apt install -y git python3 python3-venv python3-pip python3-tk ffmpeg libsndfile1
  ```
- **Fedora** :
  ```bash
  sudo dnf install -y git python3 python3-tkinter ffmpeg libsndfile
  ```
- **Arch Linux** :
  ```bash
  sudo pacman -S --needed git python tk ffmpeg libsndfile
  ```

#### Étapes jusqu'au lancement
```bash
git clone https://github.com/hermannkeke007/traducteur-video.git
cd traducteur-video
chmod +x lancer.sh
./lancer.sh
```
> `./lancer.sh` crée `.venv` et installe automatiquement les dépendances au premier lancement si ce n'est pas encore fait, puis lance l'application.

---

## Pré-télécharger les modèles par défaut (optionnel)

Par défaut, les modèles se téléchargent automatiquement lors de la première traduction.  
Si tu veux préparer les modèles de base (`Whisper base.en`, traducteur `opus-mt-en-fr`, voix `fr_FR-siwis-medium`) avant la première vidéo :

```bash
python setup_models.py
```

---

## Accès à l'application & Tests

- **Interface web locale** : http://127.0.0.1:8765 (ouverte automatiquement avec `--open`)
- **Tests unitaires** :
  ```bash
  python -m unittest -v tests/test_app_and_media.py
  ```

---

## Déployer sur Hugging Face Spaces (Gradio · ZeroGPU Free)

1. Crée un Space sur https://huggingface.co/new-space en choisissant **Gradio** (*Blank*) et **ZeroGPU Free**.
2. Pousse ce dépôt (qui contient déjà `space_app.py`, `packages.txt`, `requirements.txt` et les métadonnées `sdk: gradio` / `app_file: space_app.py` en tête de ce `README.md`) vers ton Space :
   ```bash
   git remote add hf https://huggingface.co/spaces/<TON_PSEUDO>/<NOM_DU_SPACE>
   git push hf main
   ```
3. Sur ton PC Windows, `Lancer_Traducteur.bat` continue de lancer ton interface web locale (`app.py`) sans aucun changement.

---

Développé par **Hermann KEKE**
