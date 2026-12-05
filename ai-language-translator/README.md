# AI Language Translator (Flask)

![Python](https://img.shields.io/badge/Python-3.11-3776AB?style=flat-square&logo=python&logoColor=white)
![Flask](https://img.shields.io/badge/Flask-Web%20App-000000?style=flat-square&logo=flask)

## Project Overview
A lightweight multilingual web translator built with **Python Flask**, `deep-translator` (`GoogleTranslator`), and **Google Text-to-Speech (`gTTS`)**. Users can auto-detect source languages, translate text across 17 languages, and listen to spoken audio output directly in the browser.

## Problem Statement
Users working across multilingual text often need a fast interface that combines automatic source-language detection, translation, and instant audio pronunciation in one tool.

## Project Objectives
- Support translation across 17 languages (including English, Hindi, Telugu, Tamil, Kannada, Malayalam, Gujarati, Bengali, Punjabi, Marathi, Urdu, French, Spanish, German, Chinese, Japanese, and Russian) with auto-detection.
- Generate spoken pronunciation audio via `/speak` using `gTTS`.
- Provide a clean web UI ready for local execution or Render deployment.

## Technologies Used
- **Backend:** Python, Flask
- **Translation & Speech:** `deep-translator`, `gTTS`
- **Frontend:** HTML5, CSS3, Jinja2 Templates, Vanilla JavaScript

## Features & Functionalities
- `GET /` — Renders the translation interface with language selectors.
- `POST /translate` — Validates input text and translates between `source` (including `auto`) and `target` languages.
- `POST /speak` — Synthesizes translated text to MP3 audio via `gTTS` (with `zh-cn` → `zh-CN` mapping) and streams it to the browser audio player.

## Installation & Execution Instructions
```bash
pip install -r requirements.txt
python app.py
```
Then open `http://localhost:5000` in your browser.

## Future Improvements
- Stream generated `gTTS` audio from an in-memory `io.BytesIO` buffer instead of writing `voice.mp3` to disk (for concurrency safety).
- Add copy-to-clipboard and translation history features.
