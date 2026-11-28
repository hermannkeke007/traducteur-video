# Traducteur Vidéo Multilingue · 100% Local

Logiciel complet, responsive et autonome (sans API payante) pour traduire, sous-titrer et doubler des vidéos localement sur Windows :

- **12 langues sources (+ détection automatique)** avec `faster-whisper` (`tiny`, `base`, `small`, `medium` ; modèle `.en` spécialisé pour l'anglais)
- **9 langues cibles** avec traduction locale `Helsinki-NLP/opus-mt` (directe ou par pivot anglais automatique) : Français, Anglais, Espagnol, Allemand, Italien, Portugais, Néerlandais, Russe, Arabe
- **Doublage vocal neural** via `Piper TTS` (avec **aperçu audio instantané** avant lancement et voix `★ Haute qualité`)
- **Mixage audio 48 kHz** avec conservation atténuée et *ducking* du fond sonore original
- **3 profils de qualité vidéo & audio** : Studio Maximale (`CRF 15`, `320 kbps`), Haute qualité (`CRF 18`, `256 kbps`), Équilibrée (`CRF 21`, `192 kbps`), ou copie vidéo directe (`-c:v copy`) sans incrustation
- **Interface web responsive** : glisser-déposer, choix du dossier de sortie (fenêtre Windows native via `Lancer_Traducteur.bat`), nommage automatique `<nom>_<lang>.mp4` et `<nom>_<lang>.srt`, lecteur intégré et éditeur de sous-titres avec régénération rapide

## Prérequis & Lancement rapide (Windows)

1. Installer les dépendances Python (ex. via `uv sync` ou dans `..\pyvideotrans\.venv`).
2. Double-cliquer sur **`Lancer_Traducteur.bat`** ou exécuter :

```powershell
python app.py --open
```

Puis ouvrir `http://127.0.0.1:8765` si le navigateur ne s'ouvre pas automatiquement.
Les modèles locaux sont téléchargés automatiquement dans `models/` lors de la première utilisation de chaque langue/voix.
