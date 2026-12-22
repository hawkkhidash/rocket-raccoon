# ROCKET RACCOON — Personal Desktop AI Assistant

A lightweight, sci-fi Windows desktop AI assistant built with Python, PySide6, OpenAI-compatible cloud inference, offline Vosk speech recognition, Windows SAPI text-to-speech, SQLite memory, and permission-controlled Windows & file automation.

Designed to run smoothly on standard Windows 10/11 laptops (e.g., Intel Core i5 10th Gen, 8GB RAM, integrated graphics, no dedicated GPU).

---

## Features

- **Modular AI Brain (`core/ai_engine.py`)**:
- Works with **OpenAI**, **Google Gemini**, **OpenRouter**, **Groq**, **Ollama (Local)**, or any **OpenAI-compatible** endpoint. Gemini uses Google's OpenAI-compatible API endpoint.
  - API keys encrypted locally via **Windows DPAPI** (`database/secrets.bin`) or loaded from `.env` / `ROCKET_API_KEY` — never stored in SQLite memory, settings JSON, or logs.
  - **Graceful Offline Mode**: Launches cleanly without an API key or internet connection, clearly shows `OFFLINE (LOCAL)`, and still handles local commands (apps, storage, CPU/RAM, battery, volume, screenshots, folder creation, listing files).
- **Rocket Personality Engine (`core/personality.py`)**:
  - Confident, witty, slightly mischievous, loyal, and context-aware (crisp and clear during destructive confirmations or errors).
  - Configurable humor level (`subtle`, `balanced`, `spicy`).
- **Two-Way Voice System (`voice/`)**:
  - **Speech-to-Text**: Local **Vosk** small English model (~40MB optional download in Settings — never bundled inside the `.exe`). Supports Push-to-Talk, live partial transcripts, microphone selection, and optional **Wake-Word (`Hey Rocket`)**.
  - **Text-to-Speech**: Lightweight **Windows SAPI** (`win32com`) with voice selection, speaking rate (`-10` to `10`), volume (`0` to `100`), auto-speak toggle, and instant **Stop Speaking** interrupt.
- **Windows PC & App Control (`tools/`)**:
  - Discover & launch installed Windows apps (Start Menu shortcuts, Registry App Paths, `.exe` paths, aliases), close user apps safely, open websites, open Windows Settings pages, check CPU/RAM/Battery/Disk space, control system volume (`pycaw`) and media playback.
- **Permission-Controlled File Engine (`tools/file_manager.py`)**:
  - Restricted by default to `Desktop`, `Documents`, `Downloads`, `Pictures`, `Videos`, and `Music` (configurable in Settings).
  - Blocks protected Windows system folders (`C:\Windows`, `Program Files`, `ProgramData`) and browser/credential stores.
  - Search by filename/extension/content (`.txt`, `.md`, `.pdf`, `.docx`), find duplicate files (size + SHA-256), organize folders with preview + explicit confirmation, Recycle Bin delete by default, and high-risk confirmation for permanent deletion.
- **Screen Awareness (`tools/screenshot.py`)**:
  - Strictly on-demand when you click **Look at Screen** or ask *"Rocket, look at my screen"* (never captures in the background). Sends an authorized screenshot to your configured vision-capable model.
- **Persistent SQLite Memory (`core/memory.py`)**:
  - Stores conversations, user preferences, app aliases, and a full security/automation audit log. View, add, edit, and delete memories in Settings.

---

## Download Windows Setup (Easiest — No Python Required)

Download and run the standalone Windows 10/11 installer:

- **[Download RocketRaccoon-Setup.exe (Latest Release)](https://github.com/hawkkhidash/rocket-raccoon/releases/latest/download/RocketRaccoon-Setup.exe)**
- View all releases: [GitHub Releases](https://github.com/hawkkhidash/rocket-raccoon/releases)

> The setup wizard installs cleanly into `%LOCALAPPDATA%\RocketRaccoon` (no admin prompt needed), creates Start Menu & optional Desktop shortcuts, and includes a standard Windows uninstaller.

---

## Quick Installation from Source (Windows 10/11)

### Option 1: Automated Setup Script (Recommended)
1. Open PowerShell in the `rocket_racoon` folder and run:
   ```powershell
   powershell -ExecutionPolicy Bypass -File .\installer\install.ps1
   ```
   This checks for Python 3.11+ (installing it if missing), creates `.venv`, installs dependencies, copies `.env.example` to `.env`, and creates a **Rocket Raccoon** Desktop shortcut.
2. Launch Rocket without opening a terminal by double-clicking **`RocketRaccoon.vbs`** (or the Desktop shortcut).

### Option 2: Manual Setup
```powershell
python -m venv .venv
.\.venv\Scripts\pip.exe install -r requirements.txt
copy .env.example .env
.\.venv\Scripts\python.exe main.py
```

---

## Configuring Your AI API Key

You have two options:
1. **Via the Desktop UI (Recommended)**:
   - Open Rocket Raccoon -> **Settings** -> **AI Brain**.
   - Paste an API key in Settings → AI Brain, click **Test AI Connection**, and click **Save & Apply Settings**. Common OpenAI, Google Gemini, Groq, and OpenRouter key formats are detected automatically; Gemini uses a current default model and endpoint.
   - Your key is encrypted using **Windows DPAPI** tied to your Windows user account.
2. **Via `.env` file**:
   - Copy `.env.example` to `.env` and set `ROCKET_API_KEY=your_key_here`.

---

## Enabling Offline Voice (Vosk Speech Recognition)

To keep the installer small, speech models are downloaded on demand:
1. Go to **Settings** -> **Voice & Speech**.
2. Download **More Accurate Model (~128MB)** for better English recognition, or **Small Model (~40MB)** to use less memory.
3. The selected model is activated automatically after download. Audio is processed locally and is not sent to an API.

---

## Building the Portable Windows Executable (`.exe`)

Run the PyInstaller build script inside your virtual environment:
```powershell
.\.venv\Scripts\python.exe .\installer\build.py
```
This outputs a portable Windows application at:
```
dist\RocketRaccoon\RocketRaccoon.exe
```
Double-clicking `RocketRaccoon.bat` or `RocketRaccoon.vbs` automatically uses `dist\RocketRaccoon\RocketRaccoon.exe` once built.

---

## Running Automated Tests

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```
