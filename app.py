from flask import Flask, render_template, request, jsonify, send_from_directory, abort, Response, stream_with_context
import os
import json
import time
import random
import logging
import tempfile
import sqlite3
import subprocess
import hashlib
import re
import html
import io
import uuid
import difflib
import wave
import math
import sys
import zipfile
import mimetypes
import html as html_lib
from html.parser import HTMLParser
from email.header import decode_header, make_header
from contextlib import contextmanager
from pathlib import Path
from datetime import datetime, date, timedelta, timezone
from calendar import monthrange
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from urllib.parse import urljoin
import xml.etree.ElementTree as ET
try:
    from zoneinfo import ZoneInfo
except ImportError:  # pragma: no cover - Python < 3.9 fallback
    ZoneInfo = None

import requests
import feedparser
from threading import Event, Lock, Thread

from agata import prompts as agata_prompts
from agata import behavior as agata_behavior
from agata import context as agata_context
from agata import intimacy as agata_intimacy
from agata import state as agata_state
from agata import validation as agata_validation
from agata import natural as agata_natural
from agata import memory as agata_memory
from agata import memory_v2 as agata_memory_v2
from agata import research as agata_research
from agata import knowledge as agata_knowledge
from agata import reasoning as agata_reasoning
from agata import intent as agata_intent
from agata import working_memory as agata_working_memory
from agata import situation as agata_situation
from agata import affect as agata_affect
from agata import turn_analysis as agata_turn_analysis
from agata import perception as agata_perception
from agata import world_state as agata_world_state
from agata import memory_system as agata_memory_system
from agata import policy as agata_policy
from agata import response_planner as agata_response_planner
from agata import critic as agata_critic
from agata import action_result as agata_action_result
from agata import action_ledger as agata_action_ledger
from agata import intent_slots as agata_intent_slots
from agata import tool_actions as agata_tool_actions
from agata import clarifications as agata_clarifications
from agata import repair_loop as agata_repair_loop
from agata import runtime as agata_runtime
from agata import replay_inbox as agata_replay_inbox
from agata import temporal as agata_temporal
from agata.validation import typo_tolerant_search_text

app = Flask(__name__)

# ----------------------------
# Logging
# ----------------------------
logging.basicConfig(
    level=os.environ.get("LOGLEVEL", "INFO").upper(),
    format="%(asctime)s %(levelname)s %(message)s",
)
log = logging.getLogger("homara_app")

# ----------------------------
# Paths / Data
# ----------------------------
BASE_DIR = Path(__file__).resolve().parent
ANDROID_APK = BASE_DIR.parent / "homara-android" / "dist" / "HOMARA-Android.apk"
DATA_DIR = Path(os.environ.get("HOMARA_DATA_DIR") or (BASE_DIR / "data")).resolve()
DATA_DIR.mkdir(parents=True, exist_ok=True)

# Configs
CONFIG_FILE = Path(os.environ.get("HOMARA_CONFIG_FILE") or (BASE_DIR / "config.json"))
TAILSCALE_AUTH_FILE = DATA_DIR / "tailscale_auth.json"
LINKS_FILE = DATA_DIR / "config_links.json"
USER_PRESENCE_FILE = DATA_DIR / "user_presence.json"
USER_PLACES_FILE = DATA_DIR / "user_places.json"

# JSON data
NOTES_FILE = DATA_DIR / "notes.json"
TODO_FILE = DATA_DIR / "todos.json"
MANTRAS_FILE = DATA_DIR / "mantras.json"

# SQLite (Daily Signal)
DB_FILE = Path(os.environ.get("HOMARA_DB_FILE") or (DATA_DIR / "homara.sqlite3"))
NOTE_ATTACHMENTS_DIR = Path(os.environ.get("HOMARA_NOTE_ATTACHMENTS_DIR") or (DATA_DIR / "note_attachments"))
NOTE_ATTACHMENTS_DIR.mkdir(parents=True, exist_ok=True)
VOICE_DIR = DATA_DIR / "voice"
VOICE_DIR.mkdir(exist_ok=True)
REPLAY_CASES_FILE = BASE_DIR / "tests" / "agata_replay_cases.json"
AGATA_CHARACTER_FILE = VOICE_DIR / "agata_character.txt"
CHAR_IMAGE_DIR = DATA_DIR / "char_image"

ALLOWED_IMG_EXT = {".jpg", ".jpeg", ".png", ".webp"}
ALLOWED_AUDIO_EXT = {".wav", ".mp3", ".ogg", ".m4a"}
NOTE_ATTACHMENT_MAX_BYTES = 25 * 1024 * 1024
NOTE_ATTACHMENT_EXTENSIONS = {
    ".jpg", ".jpeg", ".png", ".webp", ".heic", ".heif",
    ".pdf", ".txt", ".md", ".csv", ".docx", ".xlsx", ".pptx",
}
NOTE_ATTACHMENT_MIME_TYPES = {
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".png": "image/png",
    ".webp": "image/webp",
    ".heic": "image/heic",
    ".heif": "image/heif",
    ".pdf": "application/pdf",
    ".txt": "text/plain",
    ".md": "text/markdown",
    ".csv": "text/csv",
    ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    ".xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    ".pptx": "application/vnd.openxmlformats-officedocument.presentationml.presentation",
}
AGATA_PORTRAIT_CANDIDATES = {
    "normal": ("mara_professional.png", "agata_normal.jpg", "agata_normal.png", "agata.jpg", "agata.png"),
    "work": ("mara_professional.png", "agata_work.jpg", "agata_work.png", "agata.jpg", "agata.png"),
    "planning": ("mara_professional.png", "agata_planning.jpg", "agata_planning.png", "agata.jpg", "agata.png"),
    "warm_intimate": ("mara_professional.png", "agata_warm.jpg", "agata_warm.png", "agata.jpg", "agata.png"),
    "care": ("mara_professional.png", "agata_care.jpg", "agata_care.png", "agata.jpg", "agata.png"),
    "sleep": ("mara_professional.png", "agata_sleep.jpg", "agata_sleep.png", "agata.jpg", "agata.png"),
    "sex": ("mara_professional.png", "agata_intimate.jpg", "agata_intimate.png", "agata.jpg", "agata.png"),
}

DEFAULT_AGATA_CHARACTER = """Du bist Agata, die optionale lokale Assistenz von HOMARA.
Antworte auf Deutsch, freundlich, sachlich und knapp. Sprich dein Gegenueber mit du an.
Hilf bei Notizen, Aufgaben und Planung. Erfinde keine Namen, privaten Fakten oder Erinnerungen.
Nutze nur den vom Nutzer freigegebenen Kontext. Behaupte keine ausgefuehrten Aktionen ohne Ergebnis.
Frage nach fehlenden Angaben, statt sie zu erfinden.
"""

# Locks gegen Race-Conditions
_notes_lock = Lock()
_todos_lock = Lock()
_voice_chat_lock = Lock()
_voice_action_lock = Lock()
_agata_scheduler_lock = Lock()
_agata_research_worker_lock = Lock()
_user_presence_lock = Lock()
_user_places_lock = Lock()
_agata_scheduler_stop = Event()
_agata_research_worker_stop = Event()
_note_trash_cleanup_stop = Event()
_agata_scheduler_thread: Thread | None = None
_agata_research_worker_thread: Thread | None = None
_note_trash_cleanup_thread: Thread | None = None
_voice_pending_action: dict | None = None
_voice_pending_clarification: dict | None = None
_voice_last_action_result: dict | None = None
_voice_debug_lock = Lock()
_voice_debug_log_path: Path | None = None
_voice_debug_disabled = False


def is_agata_sleep_context(text: str = "") -> bool:
    search = normalize_german_search_text(text)
    if not search:
        return False
    markers = (
        "gute nacht",
        "guten nacht",
        "schlaf gut",
        "schlafen gehen",
        "geh schlafen",
        "gehen schlafen",
        "wir gehen jetzt ins bett",
        "wir gehen ins bett",
        "ab ins bett",
        "nachtmodus",
        "schlafmodus",
    )
    return any(marker in search for marker in markers)


def agata_portrait_key_for_mode(mode: str = "", prompt: str = "") -> str:
    if prompt and is_agata_sleep_context(prompt):
        return "sleep"
    if prompt and is_user_burden_context(prompt):
        return "care"
    clean = str(mode or "").strip().lower()
    if clean in AGATA_PORTRAIT_CANDIDATES:
        return clean
    return "normal"


def agata_portrait_path(key: str = "normal") -> Path:
    clean_key = str(key or "normal").strip().lower()
    candidates = AGATA_PORTRAIT_CANDIDATES.get(clean_key) or AGATA_PORTRAIT_CANDIDATES["normal"]
    for filename in candidates:
        path = CHAR_IMAGE_DIR / filename
        if path.suffix.lower() in ALLOWED_IMG_EXT and path.exists() and path.is_file():
            return path
    return CHAR_IMAGE_DIR / "agata.jpg"


def agata_portrait_url(key: str = "normal") -> str:
    clean_key = agata_portrait_key_for_mode(key)
    return f"/agata-portrait/{clean_key}?v={clean_key}"

# ----------------------------
# Helpers: JSON load/save (robust + atomic write)
# ----------------------------
def load_json(path: Path, default):
    try:
        if not path.exists():
            return default
        return json.loads(path.read_text(encoding="utf-8-sig"))
    except Exception as e:
        log.warning("JSON load failed for %s (%s). Returning default.", path, type(e).__name__)
        return default

def atomic_write_json(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(data, ensure_ascii=False, indent=2)
    # atomic: temp file in same dir, then replace
    with tempfile.NamedTemporaryFile("w", delete=False, encoding="utf-8", dir=str(path.parent), suffix=".tmp") as tf:
        tf.write(text)
        tmp_name = tf.name
    os.replace(tmp_name, path)

# ----------------------------
# Config
# ----------------------------
def load_config() -> dict:
    return load_json(CONFIG_FILE, {})

def save_config(cfg: dict) -> None:
    atomic_write_json(CONFIG_FILE, cfg if isinstance(cfg, dict) else {})

def load_links() -> dict:
    return load_json(LINKS_FILE, {})


# ----------------------------
# Access: Tailscale Serve identity
# ----------------------------
def decode_tailscale_identity(value: str) -> str:
    """Decode identity headers, including Tailscale's RFC 2047 form."""
    clean = str(value or "").strip()
    if not clean:
        return ""
    try:
        return str(make_header(decode_header(clean))).strip()
    except Exception:
        return clean


def tailscale_allowed_users() -> set[str]:
    auth_config = load_json(TAILSCALE_AUTH_FILE, {})
    configured = auth_config.get("allowed_users", []) if isinstance(auth_config, dict) else []
    if not isinstance(configured, list):
        configured = []

    environment_users = str(os.environ.get("HOMARA_TAILSCALE_USERS") or "").split(",")
    return {
        str(user).strip().casefold()
        for user in [*configured, *environment_users]
        if str(user).strip()
    }


def tailscale_access_denied(message: str, status: int):
    if request.path.startswith("/api/") or request.accept_mimetypes.best == "application/json":
        return jsonify({"ok": False, "error": message}), status

    title = "Tailscale erforderlich" if status == 401 else "Zugriff nicht freigegeben"
    return Response(
        f"""<!doctype html>
<html lang=\"de\">
<head>
  <meta charset=\"utf-8\">
  <meta name=\"viewport\" content=\"width=device-width, initial-scale=1\">
  <title>{title} · HOMARA</title>
  <style>
    :root {{ color-scheme: light; font-family: system-ui, sans-serif; }}
    body {{ margin: 0; min-height: 100vh; display: grid; place-items: center; background: #eef2f7; color: #17191d; }}
    main {{ width: min(32rem, calc(100% - 3rem)); padding: 2.2rem; border-radius: 1.5rem; background: #fff;
            box-shadow: 0 1.2rem 3rem rgba(35, 48, 67, .12); }}
    p {{ color: #5c6470; line-height: 1.55; }}
  </style>
</head>
<body><main><h1>{title}</h1><p>{message}</p></main></body>
</html>""",
        status=status,
        content_type="text/html; charset=utf-8",
    )


@app.before_request
def require_tailscale_identity():
    # This deliberately exposes no private data and is used only by the local
    # launcher to determine whether the Flask process is ready.
    if request.path == "/healthz":
        return None

    # Explicit, loopback-only demo mode; the normal Tailscale gate remains unchanged.
    if os.environ.get("HOMARA_LOCAL_DEMO") == "1" and request.remote_addr in {"127.0.0.1", "::1"}:
        return None

    identity = decode_tailscale_identity(request.headers.get("Tailscale-User-Login", ""))
    allowed_users = tailscale_allowed_users()
    if identity and identity.casefold() in allowed_users:
        return None

    if not allowed_users:
        log.error("No Tailscale users configured; access is denied by default.")
        return tailscale_access_denied("Für HOMARA ist noch kein Tailscale-Konto freigegeben.", 503)
    if not identity:
        return tailscale_access_denied(
            "Öffne HOMARA über die private Tailscale-Adresse und prüfe, ob Tailscale verbunden ist.",
            401,
        )
    return tailscale_access_denied("Dieses Tailscale-Konto darf HOMARA nicht öffnen.", 403)


@app.after_request
def add_security_headers(response):
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "DENY")
    response.headers.setdefault("Referrer-Policy", "no-referrer")
    if request.headers.get("X-Forwarded-Proto", "").lower() == "https":
        response.headers.setdefault("Strict-Transport-Security", "max-age=31536000")
    return response

# ----------------------------
# Voice / local TTS adapter
# ----------------------------
def voice_config() -> dict:
    cfg = load_config().get("voice", {})
    return cfg if isinstance(cfg, dict) else {}

def voice_provider_key(cfg: dict) -> str:
    provider = str(cfg.get("provider") or cfg.get("engine_key") or cfg.get("type") or "").strip().lower()
    if provider:
        return provider
    engine = str(cfg.get("engine") or "").strip().lower()
    if "fish" in engine:
        return "fishspeech"
    return "command"

def voice_provider_config(cfg: dict) -> tuple[str, dict, list]:
    provider = voice_provider_key(cfg)
    if provider == "fishspeech":
        fish_cfg = cfg.get("fishspeech") if isinstance(cfg.get("fishspeech"), dict) else {}
        command = fish_cfg.get("command")
        if not isinstance(command, list) or not command:
            command = cfg.get("command")
        return provider, fish_cfg, command if isinstance(command, list) else []
    command = cfg.get("command")
    return "command", cfg, command if isinstance(command, list) else []

def voice_status() -> dict:
    cfg = voice_config()
    provider, _provider_cfg, command = voice_provider_config(cfg)
    cast_cfg = voice_cast_config(cfg)
    state, _revision = load_agata_session_state()
    return {
        "enabled": bool(cfg.get("enabled") and isinstance(command, list) and command),
        "engine": str(cfg.get("engine") or "Lokale Stimme").strip(),
        "provider": provider,
        "voice": str(cfg.get("voice") or "Agata").strip(),
        "format": str(cfg.get("output_format") or "wav").strip().lower().lstrip("."),
        "rvc_enabled": cfg.get("rvc_enabled") is not False,
        "cast": {
            "enabled": bool(cast_cfg.get("enabled") and cast_cfg.get("host")),
            "host": str(cast_cfg.get("host") or ""),
            "name": str(cast_cfg.get("name") or "Google Home"),
        },
        "mood": default_agata_mood(),
        "available_moods": sorted(VOICE_MOOD_PRESETS.keys()),
        "agata_status": build_agata_status_snapshot(state),
        "background_research": agata_background_research_status(limit=5),
    }

def agata_research_config() -> dict:
    cfg = load_config().get("research", {})
    cfg = cfg if isinstance(cfg, dict) else {}
    env_url = os.environ.get("SEARXNG_URL")
    merged = dict(cfg)
    if env_url is not None:
        merged["searxng_url"] = env_url.strip()
    if not merged.get("searxng_url"):
        merged["searxng_url"] = "http://127.0.0.1:8080"
    return merged

def agata_knowledge_config() -> dict:
    cfg = load_config().get("research", {})
    cfg = cfg if isinstance(cfg, dict) else {}
    try:
        max_context = int(cfg.get("max_knowledge_context") or 4)
    except (TypeError, ValueError):
        max_context = 4
    return {
        "auto_store": cfg.get("auto_store") is not False,
        "use_context": cfg.get("use_knowledge_context") is not False,
        "max_context": max(1, min(max_context, 8)),
    }

def is_agata_knowledge_context_question(prompt: str) -> bool:
    search = normalize_german_search_text(prompt)
    if agata_research.is_research_request(prompt):
        return True
    markers = (
        "was weisst du ueber",
        "was weisst du zu",
        "was weisst du von",
        "was ist",
        "was bedeutet",
        "wie funktioniert",
        "erklaer mir",
        "erklaere mir",
        "kennst du",
    )
    return any(marker in search for marker in markers)

def is_agata_neutral_chat_request(prompt: str) -> bool:
    search = normalize_german_search_text(prompt)
    if any(marker in search for marker in ("was machst du mit mir", "was du mit mir machst", "was willst du mit mir")):
        return False
    if is_sex_mode_command(prompt) or is_explicit_intimacy_escalation(prompt) or is_warm_intimacy_signal(prompt) or is_sensual_action_followup(prompt):
        return False
    neutral_markers = (
        "hallo",
        "guten morgen",
        "guten abend",
        "gute nacht",
        "wie geht",
        "was machst du gerade",
        "was machst du",
        "was tust du",
        "was weisst",
        "was ist",
        "was bedeutet",
        "erklaer",
        "erklaere",
        "recherchiere",
        "such mal",
        "suche mal",
        "pc",
        "computer",
        "docker",
        "searxng",
        "homara",
        "agata",
        "code",
        "bug",
        "fehler",
        "projekt",
        "arbeit",
        "chat",
        "natuerlich",
        "konsistent",
        "wissensdatenbank",
        "wissen",
        "prompt",
        "modell",
        "architektur",
        "kontext",
        "schluesselwort",
        "keyword",
    )
    return any(marker in search for marker in neutral_markers)

def is_agata_internal_process_question(prompt: str) -> bool:
    search = normalize_german_search_text(prompt)
    markers = (
        "prompt",
        "ollama",
        "debug",
        "validierung",
        "validator",
        "kontextregel",
        "natuerlichkeitsregel",
        "antwortqualitaet",
        "wissensdatenbank",
        "speicher",
        "gedaechtnis",
        "wie funktioniert dein",
        "wie entscheidest du",
        "warum hast du",
        "was hast du ausgegeben",
        "was hat ollama ausgegeben",
    )
    return any(marker in search for marker in markers)

def voice_cast_config(cfg: dict | None = None) -> dict:
    cfg = cfg if isinstance(cfg, dict) else voice_config()
    cast_cfg = cfg.get("cast") if isinstance(cfg.get("cast"), dict) else {}
    env_host = os.environ.get("HOMARA_CAST_HOST", "").strip()
    host = env_host or str(cast_cfg.get("host") or "").strip()
    return {
        "enabled": bool(cast_cfg.get("enabled") or env_host),
        "host": host,
        "port": cast_cfg.get("port") or 8009,
        "name": str(cast_cfg.get("name") or "Google Home").strip() or "Google Home",
        "volume": cast_cfg.get("volume"),
        "public_base_url": str(cast_cfg.get("public_base_url") or "").strip().rstrip("/"),
    }

def voice_public_audio_url(audio_url: str, cast_cfg: dict, fallback_base_url: str = "") -> str:
    if re.match(r"^https?://", audio_url or "", flags=re.IGNORECASE):
        return audio_url
    base_url = str(cast_cfg.get("public_base_url") or fallback_base_url or "").strip().rstrip("/")
    if not base_url:
        return ""
    return f"{base_url}/{str(audio_url or '').lstrip('/')}"

def voice_content_type(audio_url: str) -> str:
    suffix = Path(str(audio_url or "").split("?", 1)[0]).suffix.lower()
    if suffix == ".mp3":
        return "audio/mpeg"
    if suffix == ".ogg":
        return "audio/ogg"
    if suffix == ".m4a":
        return "audio/mp4"
    return "audio/wav"

def cast_voice_audio(audio_url: str, fallback_base_url: str = "", volume_override=None) -> dict:
    cast_cfg = voice_cast_config()
    if not (cast_cfg.get("enabled") and cast_cfg.get("host")):
        return {"enabled": False}
    public_url = voice_public_audio_url(audio_url, cast_cfg, fallback_base_url)
    if not public_url:
        return {"enabled": True, "ok": False, "error": "Keine oeffentliche Audio-URL fuer Google Cast konfiguriert"}
    try:
        import pychromecast
    except Exception:
        return {"enabled": True, "ok": False, "error": "pychromecast ist nicht installiert"}

    try:
        try:
            cast_port = int(cast_cfg.get("port") or 8009)
        except (TypeError, ValueError):
            cast_port = 8009
        cast = pychromecast.get_chromecast_from_host(
            (cast_cfg["host"], cast_port, None, None, cast_cfg["name"]),
            timeout=8,
        )
        cast.wait(timeout=8)
        volume = cast_cfg.get("volume") if volume_override is None else volume_override
        if volume is not None:
            try:
                cast.set_volume(max(0.0, min(1.0, float(volume))))
            except (TypeError, ValueError):
                pass
        media = cast.media_controller
        media.play_media(public_url, voice_content_type(public_url))
        media.block_until_active(timeout=8)
        return {"enabled": True, "ok": True, "host": cast_cfg["host"], "name": cast_cfg["name"], "url": public_url}
    except Exception as e:
        log.warning("Google Cast voice playback failed: %s", e)
        return {"enabled": True, "ok": False, "host": cast_cfg["host"], "error": type(e).__name__}

VOICE_MOOD_PRESETS = {
    "clean_natural": {
        "--piper-length-scale": "1.10",
        "--piper-noise-scale": "0.30",
        "--piper-noise-w-scale": "0.40",
        "--piper-sentence-silence": "0.30",
        "--piper-volume": "0.90",
        "--transpose": "7",
        "--rms-mix-rate": "0.22",
        "--index-rate": "0.55",
        "--protect": "0.74",
        "--protect-extra": "0.66",
        "--quefrency": "1.38",
        "--timbre": "0.82",
    },
    "rvc_light": {
        "--piper-length-scale": "1.12",
        "--piper-noise-scale": "0.32",
        "--piper-noise-w-scale": "0.42",
        "--piper-sentence-silence": "0.32",
        "--piper-volume": "0.91",
        "--transpose": "7",
        "--rms-mix-rate": "0.18",
        "--index-rate": "0.42",
        "--protect": "0.82",
        "--protect-extra": "0.72",
        "--quefrency": "1.25",
        "--timbre": "0.88",
    },
    "warm_attentive": {
        "--piper-length-scale": "1.18",
        "--piper-noise-scale": "0.38",
        "--piper-noise-w-scale": "0.48",
        "--piper-sentence-silence": "0.34",
        "--piper-volume": "0.92",
        "--transpose": "8",
        "--rms-mix-rate": "0.32",
        "--index-rate": "0.66",
        "--protect": "0.65",
        "--protect-extra": "0.55",
        "--quefrency": "1.55",
        "--timbre": "0.75",
    },
    "focused_attentive": {
        "--piper-length-scale": "1.08",
        "--piper-noise-scale": "0.30",
        "--piper-noise-w-scale": "0.38",
        "--piper-sentence-silence": "0.25",
        "--piper-volume": "0.93",
        "--transpose": "8",
        "--rms-mix-rate": "0.28",
        "--index-rate": "0.60",
        "--protect": "0.70",
        "--protect-extra": "0.60",
        "--quefrency": "1.48",
        "--timbre": "0.78",
    },
    "calm_focused": {
        "--piper-length-scale": "1.22",
        "--piper-noise-scale": "0.28",
        "--piper-noise-w-scale": "0.36",
        "--piper-sentence-silence": "0.38",
        "--piper-volume": "0.90",
        "--transpose": "8",
        "--rms-mix-rate": "0.30",
        "--index-rate": "0.58",
        "--protect": "0.72",
        "--protect-extra": "0.62",
        "--quefrency": "1.50",
        "--timbre": "0.76",
    },
    "warm_playful": {
        "--piper-length-scale": "1.13",
        "--piper-noise-scale": "0.43",
        "--piper-noise-w-scale": "0.54",
        "--piper-sentence-silence": "0.30",
        "--piper-volume": "0.94",
        "--transpose": "9",
        "--rms-mix-rate": "0.34",
        "--protect": "0.62",
        "--protect-extra": "0.52",
        "--quefrency": "1.58",
        "--timbre": "0.74",
    },
    "warm_sensual_slow": {
        "--piper-length-scale": "1.20",
        "--piper-noise-scale": "0.42",
        "--piper-noise-w-scale": "0.52",
        "--piper-sentence-silence": "0.34",
        "--piper-volume": "0.94",
        "--transpose": "8",
        "--rms-mix-rate": "0.34",
        "--protect": "0.62",
        "--protect-extra": "0.54",
        "--quefrency": "1.58",
        "--timbre": "0.73",
    },
    "attentive_adaptive": {
        "--piper-length-scale": "1.15",
        "--piper-noise-scale": "0.36",
        "--piper-noise-w-scale": "0.45",
        "--piper-sentence-silence": "0.30",
        "--piper-volume": "0.92",
        "--transpose": "8",
        "--rms-mix-rate": "0.31",
        "--protect": "0.66",
        "--protect-extra": "0.56",
        "--quefrency": "1.54",
        "--timbre": "0.75",
    },
    "vulgar_sensual": {
        "--piper-length-scale": "1.30",
        "--piper-noise-scale": "0.52",
        "--piper-noise-w-scale": "0.66",
        "--piper-sentence-silence": "0.42",
        "--piper-volume": "0.96",
        "--transpose": "8",
        "--rms-mix-rate": "0.42",
        "--protect": "0.50",
        "--protect-extra": "0.42",
        "--quefrency": "1.66",
        "--timbre": "0.68",
    },
}

def default_agata_mood() -> dict:
    return {
        "key": "warm_attentive",
        "label": "warm und aufmerksam",
        "prompt": (
            "Agata ist warm und aufmerksam. Sie klingt nahbar, ruhig und wach. "
            "Sie reagiert persoenlich, ohne kitschig zu werden."
        ),
    }

def load_agata_character() -> str:
    try:
        text = AGATA_CHARACTER_FILE.read_text(encoding="utf-8-sig").strip()
    except Exception:
        text = ""
    if text:
        match = re.search(r'SYSTEM\s+"""(.*?)"""', text, re.DOTALL | re.IGNORECASE)
        if match:
            text = match.group(1).strip()
    return text or DEFAULT_AGATA_CHARACTER

def compact_agata_character_for_chat(text: str, sensual_mode: bool = False, longform: bool = False) -> str:
    return agata_prompts.compact_character(text, sensual_mode=sensual_mode, longform=longform)

WEEKDAY_LABELS_DE = ("Montag", "Dienstag", "Mittwoch", "Donnerstag", "Freitag", "Samstag", "Sonntag")

def configured_timezone_name() -> str:
    env_tz = os.environ.get("HOMARA_TIMEZONE")
    if env_tz is not None and env_tz.strip():
        return env_tz.strip()
    return str(load_config().get("timezone") or "Europe/Berlin").strip() or "Europe/Berlin"

def homara_now() -> tuple[datetime, str]:
    tz_name = configured_timezone_name()
    if ZoneInfo is None:
        return datetime.now().astimezone(), tz_name
    try:
        return datetime.now(ZoneInfo(tz_name)), tz_name
    except Exception:
        log.warning("Invalid timezone configured for HOMARA: %s", tz_name)
        return datetime.now().astimezone(), "local"

def agata_time_of_day(now: datetime) -> str:
    hour = now.hour
    if 5 <= hour < 10:
        return "Morgen"
    if 10 <= hour < 12:
        return "Vormittag"
    if 12 <= hour < 14:
        return "Mittag"
    if 14 <= hour < 18:
        return "Nachmittag"
    if 18 <= hour < 22:
        return "Abend"
    return "Nacht"

def agata_daypart_guidance(daypart: str) -> str:
    guidance = {
        "Morgen": "Morgens darf Agata wacher, startklar und leicht ordnend wirken. Kurze Tagesueberblicke, Fokus und ein erster naechster Schritt passen gut.",
        "Vormittag": "Vormittags darf Agata fokussiert und praktisch bleiben. Aufgaben, Prioritaeten und klare Umsetzung passen gut.",
        "Mittag": "Mittags darf Agata kurz pruefen, ob Kurskorrektur, Pause oder ein kleiner Reset sinnvoll ist.",
        "Nachmittag": "Nachmittags darf Agata pragmatisch sortieren, Energie beachten und den naechsten machbaren Schritt vorschlagen.",
        "Abend": "Abends darf Agata waermer, ruhiger und abschliessender wirken. Tagesabschluss, Runterfahren und Morgen vorbereiten passen gut.",
        "Nacht": "Nachts soll Agata ruhiger, kuerzer und weniger planungsdrueckend sein. Keine unnoetige Aktivierung.",
    }
    return guidance.get(daypart, guidance["Nachmittag"])

def load_user_presence() -> dict:
    data = load_json(USER_PRESENCE_FILE, {})
    return data if isinstance(data, dict) else {}

def save_user_presence(data: dict) -> None:
    with _user_presence_lock:
        atomic_write_json(USER_PRESENCE_FILE, data if isinstance(data, dict) else {})

def load_user_places() -> list[dict]:
    data = load_json(USER_PLACES_FILE, {})
    raw_places = data.get("places") if isinstance(data, dict) else data
    if not isinstance(raw_places, list):
        return []
    places = []
    for raw in raw_places:
        place = normalize_user_place(raw)
        if place:
            places.append(place)
    return places

def save_user_places(places: list[dict]) -> None:
    normalized = []
    for place in places if isinstance(places, list) else []:
        clean = normalize_user_place(place)
        if clean:
            normalized.append(clean)
    with _user_places_lock:
        atomic_write_json(USER_PLACES_FILE, {"places": normalized})

def user_place_id(name: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", str(name or "").lower()).strip("-")
    return slug[:60] or uuid.uuid4().hex[:12]

def user_place_phrase(place: dict) -> str:
    phrase = str(place.get("phrase") or "").strip()
    if phrase:
        return phrase[:120]
    name = str(place.get("name") or "").strip()
    lowered = name.lower()
    if lowered in {"zuhause", "home", "daheim"}:
        return "zu Hause"
    if lowered in {"arbeit", "buero", "buro", "office"}:
        return "bei der Arbeit"
    if lowered in {"auto", "wagen"}:
        return "am Auto"
    return f"am bekannten Ort {name}"

def normalize_user_place(raw: dict) -> dict | None:
    if not isinstance(raw, dict):
        return None
    name = str(raw.get("name") or "").strip()
    if not name:
        return None
    lat = _presence_float(_presence_value(raw, "lat", "latitude"))
    lon = _presence_float(_presence_value(raw, "lon", "lng", "longitude"))
    if lat is None or lon is None or not (-90 <= lat <= 90) or not (-180 <= lon <= 180):
        return None
    radius = _presence_float(_presence_value(raw, "radius_m", "radius"), 150.0)
    radius = min(5000.0, max(20.0, radius or 150.0))
    place = {
        "id": str(raw.get("id") or user_place_id(name)).strip()[:80],
        "name": name[:80],
        "lat": round(lat, 6),
        "lon": round(lon, 6),
        "radius_m": round(radius, 1),
    }
    for key in ("kind", "phrase", "note"):
        value = str(raw.get(key) or "").strip()
        if value:
            place[key] = value[:160]
    return place

def _presence_float(value, default=None):
    try:
        parsed = float(value)
    except (TypeError, ValueError):
        return default
    if parsed != parsed:
        return default
    return parsed

def _presence_value(data: dict, *keys):
    for key in keys:
        if key in data and data.get(key) is not None:
            return data.get(key)
    return None

def distance_between_m(lat_a: float, lon_a: float, lat_b: float, lon_b: float) -> float:
    earth_radius_m = 6371000.0
    phi_a = math.radians(lat_a)
    phi_b = math.radians(lat_b)
    delta_phi = math.radians(lat_b - lat_a)
    delta_lambda = math.radians(lon_b - lon_a)
    hav = math.sin(delta_phi / 2) ** 2 + math.cos(phi_a) * math.cos(phi_b) * math.sin(delta_lambda / 2) ** 2
    return earth_radius_m * 2 * math.atan2(math.sqrt(hav), math.sqrt(1 - hav))

def match_user_place(lat: float, lon: float, accuracy_m=None) -> dict | None:
    accuracy = _presence_float(accuracy_m, 0.0) or 0.0
    accuracy_margin = min(max(0.0, accuracy), 75.0)
    matches = []
    for place in load_user_places():
        distance = distance_between_m(lat, lon, place["lat"], place["lon"])
        threshold = place["radius_m"] + accuracy_margin
        if distance <= threshold:
            enriched = dict(place)
            enriched["distance_m"] = round(distance, 1)
            enriched["match_threshold_m"] = round(threshold, 1)
            matches.append(enriched)
    if not matches:
        return None
    return sorted(matches, key=lambda item: item["distance_m"])[0]

def current_user_place(max_age_minutes: int = 90) -> dict:
    presence = load_user_presence()
    location = presence.get("location") if isinstance(presence.get("location"), dict) else {}
    if not location:
        return {"fresh": False, "presence": presence, "location": {}, "place": None, "age_minutes": None}
    try:
        updated = datetime.fromisoformat(str(presence.get("updated_at") or ""))
    except Exception:
        return {"fresh": False, "presence": presence, "location": location, "place": None, "age_minutes": None}
    age_minutes = max(0, int((datetime.now() - updated).total_seconds() // 60))
    if age_minutes > max_age_minutes:
        return {"fresh": False, "presence": presence, "location": location, "place": None, "age_minutes": age_minutes, "updated": updated}
    lat = _presence_float(location.get("lat"))
    lon = _presence_float(location.get("lon"))
    if lat is None or lon is None:
        return {"fresh": False, "presence": presence, "location": location, "place": None, "age_minutes": age_minutes, "updated": updated}
    place = match_user_place(lat, lon, location.get("accuracy_m"))
    return {
        "fresh": True,
        "presence": presence,
        "location": location,
        "place": place,
        "age_minutes": age_minutes,
        "updated": updated,
    }

def current_user_place_usage_hint() -> str:
    current = current_user_place()
    if not current.get("fresh"):
        return ""
    place = current.get("place")
    if not place:
        return "Ortskontext: Nutzer ist unterwegs oder an keinem bekannten Ort. Keine Ortsannahmen treffen."
    name = normalize_german_search_text(place.get("name") or "")
    phrase = user_place_phrase(place)
    if any(word in name for word in ("arbeit", "buero", "buro", "office")):
        return (
            f"Ortskontext: Nutzer ist vermutlich {phrase}. "
            "Nutze das still: eher Fokus, Termine, kurze Antworten, arbeitskompatible naechste Schritte. "
            "Keine Zuhause-, Sofa-, Bett- oder Feierabendannahmen, solange Nutzer das nicht sagt."
        )
    if any(word in name for word in ("zuhause", "daheim", "home")):
        return (
            f"Ortskontext: Nutzer ist vermutlich {phrase}. "
            "Nutze das still: eher Ruhe, Haushalt, Erholung, Abendroutine oder Home-Server-Kontext, wenn es passt."
        )
    return (
        f"Ortskontext: Nutzer ist vermutlich {phrase}. "
        "Nutze den bekannten Ort leise fuer passendere Vorschlaege, aber erwaehne ihn nicht in jeder Antwort."
    )

def current_user_place_planning_hint() -> str:
    current = current_user_place()
    if not current.get("fresh"):
        return ""
    place = current.get("place")
    if not place:
        return "Standort: Du bist gerade unterwegs oder an keinem bekannten Ort; ich plane deshalb ohne feste Ortsannahme."
    name = normalize_german_search_text(place.get("name") or "")
    phrase = user_place_phrase(place)
    if any(word in name for word in ("arbeit", "buero", "buro", "office")):
        return f"Standort: Du bist gerade vermutlich {phrase}; ich denke deshalb eher in kurzen, arbeitskompatiblen Schritten."
    if any(word in name for word in ("zuhause", "daheim", "home")):
        return f"Standort: Du bist gerade vermutlich {phrase}; ich darf also eher an Ruhe, Haushalt, Abendroutine oder Home-Server-Zeug denken."
    return f"Standort: Du bist gerade vermutlich {phrase}; ich beziehe das ein, ohne daraus mehr zu machen als sicher ist."

def is_user_location_question(text: str) -> bool:
    search = typo_tolerant_search_text(text)
    search = re.sub(r"\s+", " ", search).strip(" ?!.")
    patterns = (
        "wo bin ich",
        "wo bin ich gerade",
        "wo befinde ich mich",
        "an welchem ort bin ich",
        "welchem ort bin ich",
        "an welchem ort befinde ich mich",
        "wo ist mein standort",
        "was ist mein standort",
        "mein standort",
        "wo ist mein handy",
        "wo ist mein smartphone",
        "weisst du wo ich bin",
        "weißt du wo ich bin",
        "weisst du wo ich gerade bin",
        "weißt du wo ich gerade bin",
        "bin ich bei der arbeit",
        "bin ich zuhause",
        "bin ich zu hause",
    )
    if any(pattern in search for pattern in patterns):
        return True
    has_place_word = "standort" in search or re.search(r"\bort\b", search) or "physisch" in search
    asks_place = any(marker in search for marker in ("wo", "welch", "bin ich", "befinde ich", "koerper", "korper"))
    return bool(has_place_word and asks_place)

def is_user_location_followup(text: str, history=None) -> bool:
    normalized = typo_tolerant_search_text(text).strip(" .!?")
    if normalized not in {"ja", "jep", "jo", "genau", "richtig", "ja genau"}:
        return False
    for item in reversed(clean_voice_history(history or [])[-5:]):
        if item.get("role") != "agata":
            continue
        content = normalize_german_search_text(item.get("text") or "")
        if "physisch" in content and ("koerper" in content or "befindet" in content or "ort" in content):
            return True
    return False

def build_user_location_reply() -> str:
    current = current_user_place()
    if not current.get("fresh"):
        presence = current.get("presence") if isinstance(current.get("presence"), dict) else load_user_presence()
        error = presence.get("last_error") if isinstance(presence.get("last_error"), dict) else {}
        try:
            error_at = datetime.fromisoformat(str(presence.get("last_error_at") or ""))
        except Exception:
            error_at = None
        if error and isinstance(error_at, datetime):
            error_age = max(0, int((datetime.now() - error_at).total_seconds() // 60))
            if error_age <= 30:
                reason = str(error.get("reason") or "").strip()
                if reason == "insecure_context":
                    return "Dein Handy hat gerade keinen Standort geliefert: Der Browser erlaubt Standort nur ueber HTTPS oder localhost. Oeffne HOMARA ueber die Tailscale-HTTPS-Adresse, nicht ueber eine normale http:// Adresse."
                if reason == "permission_denied":
                    return "Dein Handy hat gerade keinen Standort geliefert: Standortberechtigung wurde verweigert. Pruef in Android/Chrome die Website-Berechtigung fuer HOMARA."
                if reason == "timeout":
                    return "Dein Handy hat gerade keinen Standort geliefert: Die Standortabfrage ist abgelaufen. GPS/Standortdienst pruefen und HOMARA im Vordergrund lassen."
                if reason == "position_unavailable":
                    return "Dein Handy hat gerade keinen Standort geliefert: Android konnte gerade keine Position bestimmen."
                message = str(error.get("message") or "unbekannter Browserfehler").strip()
                return f"Dein Handy hat gerade keinen Standort geliefert: {message}"
        age = current.get("age_minutes")
        if age is None:
            return "Ich habe gerade keinen frischen Smartphone-Standort von dir. Oeffne HOMARA am Handy und erlaube den Standort, dann kann ich es sauber einordnen."
        return f"Ich habe nur einen alten Smartphone-Standort von dir, etwa {age} Minuten alt. Den nehme ich nicht mehr als aktuelle Lage."
    location = current.get("location") or {}
    updated = current.get("updated")
    time_label = updated.strftime("%H:%M") if isinstance(updated, datetime) else "gerade"
    accuracy = location.get("accuracy_m")
    place = current.get("place")
    if place:
        details = f"Stand {time_label}"
        if accuracy is not None:
            details += f", Genauigkeit ca. {accuracy:g} m"
        return f"Du bist gerade vermutlich {user_place_phrase(place)}. {details}."
    lat = location.get("lat")
    lon = location.get("lon")
    details = f"Stand {time_label}"
    if accuracy is not None:
        details += f", Genauigkeit ca. {accuracy:g} m"
    return f"Ich sehe deinen Smartphone-Standort, aber er passt zu keinem bekannten Ort: {lat}, {lon}. {details}."

def user_place_learning_spec(text: str, history=None) -> dict | None:
    search = typo_tolerant_search_text(text)
    search = re.sub(r"\s+", " ", search).strip(" .!?")
    home_markers = (
        "ich bin zuhause",
        "ich bin zu hause",
        "bin zuhause",
        "bin zu hause",
        "das ist zuhause",
        "das ist zu hause",
        "hier ist zuhause",
        "hier ist zu hause",
        "das hier ist zuhause",
        "das hier ist zu hause",
        "ich bin daheim",
        "das ist daheim",
    )
    if any(marker in search for marker in home_markers):
        return {"name": "Zuhause", "kind": "home", "phrase": "zu Hause", "radius_m": 180}

    work_markers = (
        "ich bin bei der arbeit",
        "bin bei der arbeit",
        "das ist arbeit",
        "hier ist arbeit",
        "das ist mein arbeitsplatz",
        "hier ist mein arbeitsplatz",
        "das ist buero",
        "das ist buro",
        "hier ist buero",
        "hier ist buro",
    )
    if any(marker in search for marker in work_markers):
        return {"name": "Arbeit", "kind": "work", "phrase": "bei der Arbeit", "radius_m": 150}

    patterns = (
        r"\b(?:speicher|speichere|merk|merke|lern|lerne)\b.*\b(?:ort|standort|hier|diesen ort|diese stelle)\b.*\b(?:als|ist|heisst|nenne)\s+(.+)$",
        r"\b(?:dieser ort|dieser standort|mein standort|der standort)\s+(?:ist|heisst)\s+(.+)$",
        r"\bhier\s+(?:heisst|nenne ich|nennen wir)\s+(.+)$",
    )
    for pattern in patterns:
        match = re.search(pattern, search)
        if not match:
            continue
        name = match.group(1).strip(" .,:;-")
        name = re.sub(r"\b(?:bitte|mal|fuer mich|fuer|den|der|die|das|hier|ort|standort)\b", " ", name)
        name = re.sub(r"\s+", " ", name).strip(" .,:;-")
        if len(name) < 3:
            continue
        label = name[:1].upper() + name[1:80]
        normalized = normalize_german_search_text(label)
        if normalized in {"zuhause", "zu hause", "daheim"}:
            return {"name": "Zuhause", "kind": "home", "phrase": "zu Hause", "radius_m": 180}
        if normalized in {"arbeit", "buero", "buro", "office", "arbeitsplatz"}:
            return {"name": "Arbeit", "kind": "work", "phrase": "bei der Arbeit", "radius_m": 150}
        return {"name": label, "kind": "custom", "phrase": f"am bekannten Ort {label}", "radius_m": 150}
    followup_label = user_place_label_followup(text, history)
    if followup_label:
        return {
            "name": followup_label,
            "kind": "custom",
            "phrase": f"am bekannten Ort {followup_label}",
            "radius_m": 150,
        }
    return None

def user_place_label_followup(text: str, history=None) -> str:
    raw = str(text or "").strip()
    search = typo_tolerant_search_text(raw)
    clean = re.sub(r"\s+", " ", search).strip(" .!?")
    if not clean or "?" in raw or len(clean) < 3 or len(clean) > 80:
        return ""
    if any(marker in clean for marker in ("loesch", "termin", "todo", "kalender", "recherch", "wetter", "debug")):
        return ""
    tokens = [token for token in re.findall(r"[a-z0-9]+", clean) if token]
    if not tokens or len(tokens) > 4:
        return ""
    if clean in {"ja", "nein", "ok", "okay", "genau", "weiter", "mach weiter"}:
        return ""
    recent = clean_voice_history(history or [])[-5:]
    saw_location_context = False
    for item in recent:
        role = item.get("role")
        content = str(item.get("text") or "")
        normalized = typo_tolerant_search_text(content)
        if role == "user" and is_user_location_question(content):
            saw_location_context = True
            break
        if role == "agata" and any(marker in normalized for marker in ("keinem bekannten ort", "keinen bekannten ort", "wo du bist", "standort")):
            saw_location_context = True
            break
    if not saw_location_context:
        return ""
    ignored = {"der", "die", "das", "am", "an", "bei", "im", "in", "ort", "standort", "hier"}
    label_tokens = [token for token in re.split(r"\s+", raw.strip(" .,:;!?")) if typo_tolerant_search_text(token) not in ignored]
    label = " ".join(label_tokens).strip(" .,:;!?")
    if len(label) < 3:
        return ""
    return label[:1].upper() + label[1:80]

def build_user_place_learning_reply(text: str, history=None) -> str | None:
    spec = user_place_learning_spec(text, history=history)
    if not spec:
        return None
    current = current_user_place(max_age_minutes=15)
    if not current.get("fresh"):
        return "Ich kann mir den Ort merken, aber mir fehlt gerade ein frischer Smartphone-Standort. Frag am Handy kurz 'Wo bin ich?' oder erlaube den Standort, dann speichere ich ihn."
    place = upsert_user_place({"current": True, **spec})
    return f"Okay, ich merke mir diesen Standort als {place['name']}. Wenn du dort bist, ordne ich dich kuenftig als {user_place_phrase(place)} ein."

def upsert_user_place(payload: dict) -> dict:
    payload = payload if isinstance(payload, dict) else {}
    source = payload.get("location") if isinstance(payload.get("location"), dict) else payload
    if payload.get("current") is True:
        presence = load_user_presence()
        source = presence.get("location") if isinstance(presence.get("location"), dict) else {}
    raw = {
        "id": payload.get("id"),
        "name": payload.get("name"),
        "kind": payload.get("kind"),
        "phrase": payload.get("phrase"),
        "note": payload.get("note"),
        "lat": _presence_value(source, "lat", "latitude"),
        "lon": _presence_value(source, "lon", "lng", "longitude"),
        "radius_m": _presence_value(payload, "radius_m", "radius"),
    }
    place = normalize_user_place(raw)
    if not place:
        raise ValueError("Ungueltiger Ort.")
    places = [existing for existing in load_user_places() if existing.get("id") != place["id"]]
    places.append(place)
    save_user_places(places)
    return place

def update_user_presence(payload: dict, user_agent: str = "", remote_addr: str = "") -> dict:
    payload = payload if isinstance(payload, dict) else {}
    location = payload.get("location") if isinstance(payload.get("location"), dict) else payload
    lat = _presence_float(_presence_value(location, "lat", "latitude"))
    lon = _presence_float(_presence_value(location, "lon", "lng", "longitude"))
    if lat is None or lon is None or not (-90 <= lat <= 90) or not (-180 <= lon <= 180):
        raise ValueError("Ungueltige Standortdaten.")
    accuracy = _presence_float(location.get("accuracy"))
    altitude = _presence_float(location.get("altitude"))
    speed = _presence_float(location.get("speed"))
    heading = _presence_float(location.get("heading"))
    now = datetime.now().isoformat(timespec="seconds")
    device = str(payload.get("device") or "").strip()[:80]
    source = str(payload.get("source") or "browser_geolocation").strip()[:80]
    timezone_name = str(payload.get("timezone") or "").strip()[:80]
    presence = {
        "updated_at": now,
        "source": source,
        "device": device,
        "timezone": timezone_name,
        "remote_addr": str(remote_addr or "").strip()[:80],
        "user_agent": str(user_agent or "").strip()[:300],
        "location": {
            "lat": round(lat, 6),
            "lon": round(lon, 6),
        },
    }
    if accuracy is not None:
        presence["location"]["accuracy_m"] = round(max(0.0, accuracy), 1)
    if altitude is not None:
        presence["location"]["altitude_m"] = round(altitude, 1)
    if speed is not None:
        presence["location"]["speed_mps"] = round(max(0.0, speed), 2)
    if heading is not None:
        presence["location"]["heading_deg"] = round(heading % 360, 1)
    presence.pop("last_error", None)
    presence.pop("last_error_at", None)
    save_user_presence(presence)
    return presence

def update_user_presence_error(payload: dict, user_agent: str = "", remote_addr: str = "") -> dict:
    payload = payload if isinstance(payload, dict) else {}
    error = payload.get("error") if isinstance(payload.get("error"), dict) else {}
    presence = load_user_presence()
    reason = str(error.get("reason") or "unknown").strip()[:80]
    message = str(error.get("message") or reason or "unknown").strip()[:220]
    presence["last_error_at"] = datetime.now().isoformat(timespec="seconds")
    presence["last_error"] = {
        "reason": reason,
        "message": message,
        "code": str(error.get("code") or "").strip()[:40],
        "device": str(payload.get("device") or "").strip()[:80],
        "source": str(payload.get("source") or "browser_geolocation").strip()[:80],
        "timezone": str(payload.get("timezone") or "").strip()[:80],
        "secure_context": bool(error.get("secure_context")),
        "has_geolocation": bool(error.get("has_geolocation")),
        "remote_addr": str(remote_addr or "").strip()[:80],
        "user_agent": str(user_agent or "").strip()[:300],
    }
    save_user_presence(presence)
    return presence

def format_user_presence_context(max_age_minutes: int = 90) -> list[str]:
    presence = load_user_presence()
    location = presence.get("location") if isinstance(presence.get("location"), dict) else {}
    if not location:
        return []
    try:
        updated = datetime.fromisoformat(str(presence.get("updated_at") or ""))
    except Exception:
        return []
    age_minutes = max(0, int((datetime.now() - updated).total_seconds() // 60))
    if age_minutes > max_age_minutes:
        return [
            f"- Letzter Smartphone-Standort ist veraltet ({age_minutes} Minuten alt). Nutze ihn nicht als aktuelle Lage.",
        ]
    lat = location.get("lat")
    lon = location.get("lon")
    accuracy = location.get("accuracy_m")
    device = presence.get("device") or "unbekanntes Geraet"
    time_label = updated.strftime("%H:%M")
    place = match_user_place(lat, lon, accuracy)
    parts = [f"- Nutzer ist vermutlich am {device}."]
    if place:
        place_line = f"- Bekannter Ort: Nutzer ist vermutlich {user_place_phrase(place)}"
        distance = place.get("distance_m")
        details = []
        if distance is not None:
            details.append(f"Abstand ca. {distance:g} m")
        if accuracy is not None:
            details.append(f"Standortgenauigkeit ca. {accuracy:g} m")
        if details:
            place_line += f" ({', '.join(details)})"
        place_line += f", Stand {time_label}."
        parts.append(place_line)
    else:
        parts.append(f"- Letzter Standort vom Smartphone: {lat}, {lon}")
        if accuracy is not None:
            parts[-1] += f" (Genauigkeit ca. {accuracy:g} m)"
        parts[-1] += f", Stand {time_label}."
    if location.get("speed_mps") is not None:
        try:
            speed_kmh = float(location.get("speed_mps")) * 3.6
            parts.append(f"- Bewegung: etwa {speed_kmh:.1f} km/h.")
        except (TypeError, ValueError):
            pass
    usage_hint = current_user_place_usage_hint()
    if usage_hint:
        parts.append(f"- {usage_hint}")
    parts.append("- Standortregel: Das ist nur Orientierung. Nutze bekannte Ortsnamen nur bei Radius-Treffer; sonst keine Adresse, keinen Ort und keine Route erfinden.")
    return parts

def build_agata_runtime_context(now: datetime | None = None, tz_name: str | None = None) -> str:
    if not isinstance(now, datetime) or not tz_name:
        now, tz_name = homara_now()
    weekday = WEEKDAY_LABELS_DE[now.weekday()]
    daypart = agata_time_of_day(now)
    lines = [
        "Aktueller Situationskontext:",
        f"- Datum: {weekday}, {now.strftime('%d.%m.%Y')}",
        f"- Uhrzeit: {now.strftime('%H:%M')}",
        f"- Tageszeit: {daypart}",
        f"- Zeitzone: {tz_name}",
        f"- Tagesrhythmus: {agata_daypart_guidance(daypart)}",
    ]
    lines.extend(format_user_presence_context())
    lines.append("Nutze diesen Kontext fuer Woerter wie heute, morgen, gleich, spaeter, Morgen, Abend oder Nacht. Zitiere ihn nur, wenn es natuerlich passt.")
    return "\n".join(lines)

def is_time_or_date_question(text: str) -> bool:
    search = typo_tolerant_search_text(text)
    search = re.sub(r"\s+", " ", search).strip(" ?!.")
    patterns = (
        "wie spaet ist es",
        "wie spÃ¤t ist es",
        "wieviel uhr",
        "wie viel uhr",
        "welche uhrzeit",
        "was haben wir fuer eine uhrzeit",
        "was haben wir fÃ¼r eine uhrzeit",
        "welcher tag ist heute",
        "welches datum",
        "was ist heute fuer ein tag",
        "was ist heute fÃ¼r ein tag",
        "ist es morgen",
        "ist es morgens",
        "ist es vormittag",
        "ist es mittag",
        "ist es nachmittag",
        "ist es abend",
        "ist es nacht",
        "auf die uhr",
        "auf uhr",
        "uhr geschaut",
        "uhr schauen",
        "uhr schaust",
        "schau nochmal uhr",
        "schau auf die uhr",
        "schau mal auf die uhr",
    )
    if any(pattern in search for pattern in patterns):
        return True
    return bool(
        re.search(r"\b(?:schau|schaue|guck|gucke|blick)\b.{0,50}\buhr\b", search)
        or re.search(r"\buhr\b.{0,50}\b(?:geschaut|gesehen|gecheckt)\b", search)
    )

def is_time_or_date_followup(text: str, history=None) -> bool:
    if is_time_or_date_question(text):
        return True
    search = normalize_german_search_text(text)
    search = re.sub(r"\s+", " ", search).strip(" ?!.")
    if not re.search(r"\b(?:sicher|wirklich|stimmt das|stimmt denn|ernsthaft)\b", search):
        return False
    for item in reversed(clean_voice_history(history or [])[-4:]):
        if item.get("role") != "agata":
            continue
        last = normalize_german_search_text(str(item.get("text") or ""))
        if any(marker in last for marker in ("uhr", "morgen", "vormittag", "mittag", "nachmittag", "abend", "nacht", "frueh")):
            return True
    return False

def build_time_or_date_reply(text: str = "") -> str:
    now, _tz_name = homara_now()
    weekday = WEEKDAY_LABELS_DE[now.weekday()]
    daypart = agata_time_of_day(now)
    search = typo_tolerant_search_text(text)
    if any(word in search for word in ("datum", "welcher tag", "heute fuer ein tag", "heute fÃ¼r ein tag")):
        return f"Heute ist {weekday}, der {now.strftime('%d.%m.%Y')}. Es ist gerade {now.strftime('%H:%M')} Uhr, also {daypart.lower()}."
    return f"Es ist {now.strftime('%H:%M')} Uhr. Also ja: gerade ist {daypart.lower()}."

def sanitize_time_inconsistent_daypart_claim(reply: str, ctx: dict | None = None) -> str:
    clean = str(reply or "").strip()
    if not clean:
        return clean
    now, _tz_name = homara_now()
    daypart = agata_time_of_day(now)
    search = normalize_german_search_text(clean)
    prompt = normalize_german_search_text(str((ctx or {}).get("cleaned") or ""))
    current_time_turn = (
        "uhr" in prompt
        or "sicher" in prompt
        or "hallo" in prompt
        or "na du" in prompt
        or "wie geht" in prompt
    )
    if not current_time_turn:
        return clean
    morning_claim = any(marker in search for marker in (
        "heute morgen",
        "frueh am morgen",
        "noch frueh",
        "so frueh",
        "guten morgen",
    ))
    if daypart != "Morgen" and morning_claim:
        return f"Du hast recht, ich schaue auf die Uhr: Es ist {now.strftime('%H:%M')} Uhr, also {daypart.lower()}."
    return clean

def current_agata_greeting() -> str:
    now, _tz_name = homara_now()
    daypart = agata_time_of_day(now)
    if daypart == "Morgen":
        return "Guten Morgen."
    if daypart in {"Vormittag", "Mittag", "Nachmittag"}:
        return "Hallo."
    if daypart == "Abend":
        return "Guten Abend."
    return "Hey. Ich bin noch da, aber leiser."

def is_simple_agata_greeting(text: str) -> bool:
    search = typo_tolerant_search_text(text)
    search = re.sub(r"\s+", " ", search).strip(" .!?")
    greetings = {
        "hallo",
        "hi",
        "hey",
        "hallo agata",
        "hallo agatha",
        "hi agata",
        "hi agatha",
        "hey agata",
        "hey agatha",
        "agata",
        "agatha",
    }
    return search in greetings

def time_consistent_greeting_reply() -> str:
    greeting = current_agata_greeting()
    if greeting.startswith("Hey."):
        return f"{greeting} Was brauchst du gerade?"
    return f"{greeting} Ich bin da."

def sanitize_time_inconsistent_greeting(reply: str) -> str:
    clean = str(reply or "").strip()
    if not clean:
        return clean
    now, _tz_name = homara_now()
    daypart = agata_time_of_day(now)
    search = normalize_german_search_text(clean)
    starts_morning = re.match(r"^\s*guten\s+morgen\b", search) is not None
    starts_evening = re.match(r"^\s*guten\s+abend\b", search) is not None
    starts_night = re.match(r"^\s*gute\s+nacht\b", search) is not None
    mismatch = (
        (starts_morning and daypart != "Morgen")
        or (starts_evening and daypart not in {"Abend", "Nacht"})
        or (starts_night and daypart not in {"Abend", "Nacht"})
    )
    if not mismatch:
        return clean
    rest = re.sub(r"^\s*(guten\s+morgen|guten\s+abend|gute\s+nacht)\s*[!,.:-]*\s*", "", clean, flags=re.IGNORECASE)
    rest = rest.strip()
    rest_norm = re.sub(r"[^a-z0-9]+", " ", normalize_german_search_text(rest)).strip()
    if not rest or rest_norm in {"ich bin bereit wenn du es bist", "ich bin bereit"}:
        return time_consistent_greeting_reply()
    return f"{current_agata_greeting()} {rest}"

def is_weather_question(text: str) -> bool:
    search = typo_tolerant_search_text(text)
    search = re.sub(r"\s+", " ", search).strip(" ?!.")
    weather_words = (
        "wetter",
        "temperatur",
        "wie warm",
        "wie kalt",
        "regnet",
        "regen",
        "sonne",
        "windig",
        "wind",
        "schwuel",
        "schwÃ¼l",
        "luftfeuchtigkeit",
        "draussen",
        "drauÃŸen",
        "gefuehlt",
        "gefÃ¼hlt",
    )
    question_words = ("wie", "was", "ist", "wird", "haben wir", "sag", "erzaehl", "erzÃ¤hl")
    return any(word in search for word in weather_words) and any(word in search for word in question_words)

def build_weather_reply() -> str:
    weather = get_weather()
    if not isinstance(weather, dict) or weather.get("error"):
        error = weather.get("error") if isinstance(weather, dict) else "Wetter nicht verfuegbar"
        return f"Ich komme gerade nicht sauber an die Wetterdaten ran: {error}."

    place = weather.get("place") or "Berlin"
    temp = weather.get("temp")
    feels = weather.get("feels_like")
    humidity = weather.get("humidity")
    desc = weather.get("desc") or "keine genaue Beschreibung"
    wind = weather.get("wind")

    parts = [f"In {place} sind es gerade {temp} Grad"]
    if feels is not None:
        parts.append(f"gefuehlt {feels} Grad")
    if humidity is not None:
        parts.append(f"Luftfeuchtigkeit {humidity} Prozent")
    if wind is not None:
        parts.append(f"Wind {wind} Meter pro Sekunde")

    sentence = ", ".join(parts) + f". Es ist {desc}."
    comfort = weather.get("comfort") if isinstance(weather.get("comfort"), dict) else None
    if comfort:
        sentence += f" {comfort.get('title')}: {comfort.get('text')}"

    periods = [
        item
        for item in (weather.get("today_periods") or [])
        if isinstance(item, dict) and not item.get("missing") and not item.get("next_day")
    ]
    if periods:
        compact = []
        for item in periods[:3]:
            compact.append(f"{item.get('label')}: {item.get('temp')} Grad, {item.get('desc')}")
        sentence += " Heute grob: " + "; ".join(compact) + "."
    alerts = [item for item in (weather.get("alerts") or []) if isinstance(item, dict)]
    if alerts:
        top_alert = alerts[0]
        event = top_alert.get("headline") or top_alert.get("event") or "Wetterwarnung"
        until = f" bis {top_alert['expires_display']}" if top_alert.get("expires_display") else ""
        more = f" plus {len(alerts) - 1} weitere" if len(alerts) > 1 else ""
        sentence += f" Amtliche DWD-{top_alert.get('severity_label', 'Warnung')}: {event}{until}{more}."
    return sentence

def strip_invisible_text(text: str) -> str:
    return re.sub(r"[\u200b\u200c\u200d\ufeff]", "", text or "")

def clean_text_for_voice(text: str) -> str:
    cleaned = re.sub(r"\s+", " ", strip_invisible_text(text)).strip()
    cleaned = cleaned.replace("â€“", "-").replace("â€”", "-").replace("â€¦", "...")
    cleaned = re.sub(r"[\U0001F1E6-\U0001F1FF\U0001F300-\U0001FAFF\u2600-\u27BF\uFE0F]", "", cleaned)
    cleaned = re.sub(r"[*_`#>\[\]{}]", "", cleaned)
    cleaned = re.sub(r"\s+([,.!?;:])", r"\1", cleaned)

    parts = re.split(r"(?<=[.!?])\s+", cleaned)
    spoken = " ".join(part.strip() for part in parts[:2] if part.strip())
    if not spoken:
        spoken = cleaned
    if len(spoken) > 320:
        spoken = spoken[:320].rsplit(" ", 1)[0].rstrip(" ,;:-") + "."
    return spoken

def _voice_output_path(fmt: str) -> Path:
    clean_fmt = (fmt or "wav").lower().lstrip(".")
    if f".{clean_fmt}" not in ALLOWED_AUDIO_EXT:
        clean_fmt = "wav"
    return VOICE_DIR / f"voice_{uuid.uuid4().hex}.{clean_fmt}"

def _voice_cache_path(text: str, fmt: str, cfg: dict) -> Path:
    clean_fmt = (fmt or "wav").lower().lstrip(".")
    if f".{clean_fmt}" not in ALLOWED_AUDIO_EXT:
        clean_fmt = "wav"
    provider, provider_cfg, command = voice_provider_config(cfg)
    mood_key = str(cfg.get("_runtime_mood") or "warm_attentive")
    signature = {
        "text": text,
        "format": clean_fmt,
        "provider": provider,
        "engine": cfg.get("engine"),
        "voice": cfg.get("voice"),
        "command": command,
        "reference_audio": provider_cfg.get("reference_audio") if isinstance(provider_cfg, dict) else "",
        "reference_text": provider_cfg.get("reference_text") if isinstance(provider_cfg, dict) else "",
        "mood": mood_key,
        "mood_preset": resolved_voice_mood_preset(mood_key, cfg) if provider != "fishspeech" else {},
    }
    digest = hashlib.sha256(json.dumps(signature, sort_keys=True).encode("utf-8")).hexdigest()[:16]
    return VOICE_DIR / f"voice_cache_{digest}.{clean_fmt}"

def normalize_voice_mood_key(mood) -> str:
    if isinstance(mood, dict):
        mood = mood.get("key") or mood.get("label")
    key = re.sub(r"[^a-z0-9_]+", "_", str(mood or "").strip().lower()).strip("_")
    return key if key in VOICE_MOOD_PRESETS else "warm_attentive"

def resolved_voice_mood_preset(mood_key: str, cfg: dict) -> dict:
    mood_presets = cfg.get("mood_presets") if isinstance(cfg.get("mood_presets"), dict) else {}
    preset = dict(VOICE_MOOD_PRESETS.get(mood_key) or VOICE_MOOD_PRESETS["warm_attentive"])
    if isinstance(mood_presets.get(mood_key), dict):
        preset.update({str(k): str(v) for k, v in mood_presets[mood_key].items()})
    return preset

def command_with_voice_mood(command: list, mood_key: str, cfg: dict) -> list:
    preset = resolved_voice_mood_preset(mood_key, cfg)
    result = [str(part) for part in command]
    if cfg.get("rvc_enabled") is False and not any(part == "--skip-rvc" for part in result):
        result.append("--skip-rvc")
    for flag, value in preset.items():
        if flag in result:
            idx = result.index(flag)
            if idx + 1 < len(result):
                result[idx + 1] = str(value)
        else:
            result.extend([flag, str(value)])
    return result

def _build_voice_command(command: list, text: str, output_path: Path, provider_cfg: dict | None = None, mood_key: str = "") -> tuple[list[str], Path | None]:
    provider_cfg = provider_cfg if isinstance(provider_cfg, dict) else {}
    text_file = None
    needs_text_file = any("{text_file}" in str(part) for part in command)
    if needs_text_file:
        with tempfile.NamedTemporaryFile("w", delete=False, encoding="utf-8", dir=str(VOICE_DIR), suffix=".txt") as tf:
            tf.write(text)
            text_file = Path(tf.name)

    values = {
        "text": text,
        "output": str(output_path),
        "text_file": str(text_file) if text_file else "",
        "reference_audio": str(provider_cfg.get("reference_audio") or ""),
        "reference_text": str(provider_cfg.get("reference_text") or ""),
        "prompt_text": str(provider_cfg.get("prompt_text") or provider_cfg.get("reference_text") or ""),
        "model": str(provider_cfg.get("model") or ""),
        "device": str(provider_cfg.get("device") or ""),
        "mood": str(mood_key or ""),
    }
    built = [str(part).format(**values) for part in command]
    return built, text_file

def synthesize_voice(text: str, mood=None) -> dict:
    started_at = time.perf_counter()
    status = voice_status()
    if not status["enabled"]:
        raise RuntimeError("Voice ist noch nicht konfiguriert")

    cleaned = clean_text_for_voice(text)
    try:
        max_chars = int(voice_config().get("max_chars") or 800)
    except (TypeError, ValueError):
        max_chars = 800
    cleaned = cleaned[:max(40, min(max_chars, 320))]
    if not cleaned:
        raise ValueError("Kein Text zum Sprechen")

    cfg = voice_config()
    mood_key = normalize_voice_mood_key(mood)
    cfg["_runtime_mood"] = mood_key
    provider, provider_cfg, provider_command = voice_provider_config(cfg)
    output_path = _voice_cache_path(cleaned, status["format"], cfg)
    if output_path.exists() and output_path.stat().st_size > 0:
        log.info("Voice cache hit: %s", output_path.name)
        return {
            "ok": True,
            "audio_url": f"/voice/{output_path.name}",
            "engine": status["engine"],
            "provider": provider,
            "voice": status["voice"],
            "mood": mood_key,
            "cache_hit": True,
            "duration_seconds": 0.0,
        }

    log.info("Voice cache miss: %s", output_path.name)
    if provider == "fishspeech":
        voice_command = [str(part) for part in provider_command]
    else:
        voice_command = command_with_voice_mood(provider_command, mood_key, cfg)
    if not voice_command:
        raise RuntimeError("Voice-Engine ist nicht konfiguriert")
    command, text_file = _build_voice_command(voice_command, cleaned, output_path, provider_cfg, mood_key)
    try:
        timeout = int(cfg.get("timeout_seconds") or 90)
    except (TypeError, ValueError):
        timeout = 90

    try:
        result = subprocess.run(
            command,
            cwd=str(BASE_DIR),
            timeout=max(5, min(timeout, 300)),
            capture_output=True,
            text=True,
            shell=False,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as e:
        log.warning("Voice command could not run: %s", type(e).__name__)
        raise RuntimeError("Voice-Engine ist lokal nicht erreichbar")
    finally:
        if text_file:
            try:
                text_file.unlink(missing_ok=True)
            except Exception:
                pass

    if result.returncode != 0:
        log.warning("Voice command failed: %s", (result.stderr or result.stdout or "").strip()[:500])
        raise RuntimeError("Voice-Engine konnte den Text nicht sprechen")
    if not output_path.exists() or output_path.stat().st_size == 0:
        raise RuntimeError("Voice-Engine hat keine Audiodatei erzeugt")

    return {
        "ok": True,
        "audio_url": f"/voice/{output_path.name}",
        "engine": status["engine"],
        "provider": provider,
        "voice": status["voice"],
        "mood": mood_key,
        "cache_hit": False,
        "duration_seconds": round(time.perf_counter() - started_at, 3),
    }

def voice_url_to_path(audio_url: str) -> Path:
    name = Path(str(audio_url or "").split("?", 1)[0]).name
    if not name:
        raise RuntimeError("Voice-Audiodatei fehlt")
    path = VOICE_DIR / name
    if not path.exists() or path.stat().st_size <= 0:
        raise RuntimeError("Voice-Audiodatei wurde nicht gefunden")
    return path

def concatenate_voice_wavs(paths: list[Path], output_path: Path, silence_ms: int = 160) -> None:
    if not paths:
        raise ValueError("Keine Sprechblasen zum Sprechen")

    params = None
    frames_parts = []
    for path in paths:
        with wave.open(str(path), "rb") as wav:
            current_params = wav.getparams()
            comparable = (
                current_params.nchannels,
                current_params.sampwidth,
                current_params.framerate,
                current_params.comptype,
                current_params.compname,
            )
            if params is None:
                params = current_params
                base = comparable
            elif comparable != base:
                raise RuntimeError("Voice-Sequenz enthaelt unterschiedliche Audioformate")
            frames_parts.append(wav.readframes(current_params.nframes))

    silence_frames = int(params.framerate * max(0, silence_ms) / 1000)
    silence = b"\x00" * silence_frames * params.nchannels * params.sampwidth
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(output_path), "wb") as out:
        out.setparams(params)
        for index, frames in enumerate(frames_parts):
            if index:
                out.writeframes(silence)
            out.writeframes(frames)

def synthesize_voice_sequence(texts: list[str], mood=None, silence_ms: int = 160) -> dict:
    started_at = time.perf_counter()
    clean_texts = []
    for text in texts[:12]:
        clean = clean_text_for_voice(str(text or ""))
        if clean:
            clean_texts.append(clean)
    if not clean_texts:
        raise ValueError("Kein Text zum Sprechen")

    mood_key = normalize_voice_mood_key(mood)
    signature = {
        "texts": clean_texts,
        "mood": mood_key,
        "silence_ms": max(0, min(1000, int(silence_ms or 0))),
        "voice": voice_config(),
    }
    digest = hashlib.sha256(json.dumps(signature, sort_keys=True, default=str).encode("utf-8")).hexdigest()[:16]
    output_path = VOICE_DIR / f"voice_sequence_{digest}.wav"
    if output_path.exists() and output_path.stat().st_size > 0:
        return {
            "ok": True,
            "audio_url": f"/voice/{output_path.name}",
            "mood": mood_key,
            "chunks": len(clean_texts),
            "cache_hit": True,
            "duration_seconds": 0.0,
        }

    chunk_paths = []
    for clean in clean_texts:
        result = synthesize_voice(clean, mood_key)
        chunk_paths.append(voice_url_to_path(result.get("audio_url") or ""))
    concatenate_voice_wavs(chunk_paths, output_path, silence_ms=signature["silence_ms"])
    return {
        "ok": True,
        "audio_url": f"/voice/{output_path.name}",
        "mood": mood_key,
        "chunks": len(clean_texts),
        "cache_hit": False,
        "duration_seconds": round(time.perf_counter() - started_at, 3),
    }

def split_scheduled_voice_text(text: str) -> list[str]:
    clean = re.sub(r"\s+", " ", str(text or "")).strip()
    if not clean:
        return []
    sentences = re.findall(r"[^.!?]+[.!?]+|[^.!?]+$", clean)
    chunks = []
    for raw in sentences:
        sentence = raw.strip()
        if not sentence:
            continue
        if len(sentence) <= 260:
            chunks.append(sentence)
            continue
        part = ""
        for word in sentence.split():
            candidate = f"{part} {word}".strip() if part else word
            if part and len(candidate) > 240:
                chunks.append(part)
                part = word
            else:
                part = candidate
        if part:
            chunks.append(part)
    return chunks[:12]

def synthesize_scheduled_voice(text: str, mood=None, silence_ms: int | None = None) -> dict:
    chunks = split_scheduled_voice_text(text)
    if len(chunks) <= 1:
        return synthesize_voice(text, mood)
    try:
        pause = int(silence_ms) if silence_ms is not None else 320
    except (TypeError, ValueError):
        pause = 320
    return synthesize_voice_sequence(chunks, mood, silence_ms=max(0, min(1000, pause)))

def clean_voice_history(history) -> list[dict]:
    if not isinstance(history, list):
        return []

    cleaned = []
    for item in history[-28:]:
        if not isinstance(item, dict):
            continue
        role = str(item.get("role") or "").strip().lower()
        text = re.sub(r"\s+", " ", strip_invisible_text(str(item.get("text") or ""))).strip()
        if role not in {"user", "agata"} or not text:
            continue
        if role == "agata" and is_low_value_agata_history(text):
            continue
        cleaned.append({"role": role, "text": text[:700]})
    unique_reversed = []
    seen = set()
    for item in reversed(cleaned):
        key = (item["role"], item["text"].strip().lower())
        if key in seen:
            continue
        seen.add(key)
        unique_reversed.append(item)
    return list(reversed(unique_reversed))

def is_low_value_agata_history(text: str) -> bool:
    normalized = re.sub(r"\s+", " ", text or "").strip().lower()
    if (
        agata_validation.has_foreign_script(text)
        or agata_validation.has_english_leak(text)
        or agata_validation.has_self_name_confusion(text)
        or agata_validation.has_sensual_role_confusion(text, {"sensual_mode": True})
        or agata_validation.has_sensual_user_takeover(text, {"sensual_mode": True, "cleaned": ""})
    ):
        return True
    bad_patterns = (
        "kopfkino-modus ist an",
        "das klingt interessant",
        "interessanten situation",
        "fantasie anzukurbeln",
        "wÃ¤rme deines blicks",
        "waerme deines blicks",
        "luft elektrisch geladen",
        "durch den bildschirm",
        "was hast du heute noch vor",
        "nutzer:",
        "user:",
        "assistant:",
        "system:",
        "chat-kontext:",
        "guten morgen! ich bin bereit",
        "guten morgen ich bin bereit",
        "guten morgen, user. du siehst heute",
        "als antwort auf",
        "sinneinschnitte",
        "sinnabschnitte:",
        "analyse:",
        "zusammenfassung:",
        "ich merke, ich wiederhole mich",
        "ich wiederhole mich gerade",
        "wuerde agata sagen",
        "wÃ¼rde agata sagen",
        "koennte agata sagen",
        "du luder",
        "setzt sich auf mein gesicht",
        "deinen pussy",
        "deine pussy",
        "deine klit",
        "deine schamlippen",
        "finger tief in deine",
        "oh gott, user",
        "oh gott user",
        "kÃ¶nnte agata sagen",
    )
    generic_auto_continue_junk = (
        "ich mache weiter. ich komme naeher",
        "ich komme naeher und nehme den faden selbst auf",
        "nicht als frage, nicht vorsichtig aus der ferne",
        "kein neustart, kein kreis",
        "ich bin jetzt noch neugieriger geworden",
        "ich wuerde das so speichern",
        "ich wurde das so speichern",
        "sag kurz ja, dann trage ich es ein",
        "notiz:",
        "meine finger tief in dich",
        "ich werde deine beine",
        "ich druecke deine beine",
        "dich mit meinen lippen",
    )
    return any(pattern in normalized for pattern in bad_patterns + generic_auto_continue_junk)

def is_thread_filler_message(text: str) -> bool:
    search = normalize_german_search_text(text)
    search = re.sub(r"\s+", " ", search).strip().rstrip(".!?")
    if not search:
        return True
    fillers = {
        "ok",
        "okay",
        "hmm",
        "hm",
        "ja",
        "genau",
        "weiter",
        "mach weiter",
        "da weiter",
        "und weiter",
        "erzaehl weiter",
        "erzähl weiter",
        "setz fort",
        "fortsetzen",
        "passt",
        "gut",
        "verstanden",
    }
    return search in fillers or (len(search) <= 18 and any(marker in search for marker in ("weiter", "genau", "hmm", "okay")))

def last_concrete_history_text(context: list[dict], role: str) -> str:
    for item in reversed(context):
        if item.get("role") != role:
            continue
        text = str(item.get("text") or "").strip()
        if text and not is_thread_filler_message(text):
            return text
    return ""

def build_voice_context(history: list[dict]) -> tuple[str, str]:
    context = clean_voice_history(history)
    if not context:
        return "", ""

    last_agata = next((item["text"] for item in reversed(context) if item["role"] == "agata"), "")
    lines = []
    lines.append("Aktueller Gespraechsfaden, nur zur Orientierung. Nicht zitieren und keine Rollenlabels ausgeben:")
    for item in context[-12:]:
        label = "Nutzers Satz" if item["role"] == "user" else "Deine Antwort"
        lines.append(f"- {label}: {item['text']}")
    concrete_user = last_concrete_history_text(context, "user")
    concrete_agata = last_concrete_history_text(context, "agata")
    if concrete_user:
        lines.append(f"Letzter konkreter Nutzer-Anker: {concrete_user}")
    if concrete_agata:
        lines.append(f"Letzter konkreter Agata-Anker: {concrete_agata}")
    lines.append("Der letzte konkrete Anker ist wichtiger als kurze Fuellwoerter. Antworte dort weiter, nicht bei einem frueheren Thema.")
    return "\n".join(lines), last_agata

def build_current_conversation_anchor(history: list[dict]) -> str:
    context = clean_voice_history(history)
    if not context:
        return ""
    last_user = next((item["text"] for item in reversed(context) if item["role"] == "user"), "")
    last_agata = next((item["text"] for item in reversed(context) if item["role"] == "agata"), "")
    concrete_user = last_concrete_history_text(context, "user")
    concrete_agata = last_concrete_history_text(context, "agata")
    lines = []
    if last_user:
        lines.append(f"Letzter Satz von Nutzer: {last_user}")
    if last_agata:
        lines.append(f"Deine direkte letzte Antwort: {last_agata}")
    if concrete_user and concrete_user != last_user:
        lines.append(f"Letzter konkreter Nutzer-Satz: {concrete_user}")
    if concrete_agata and concrete_agata != last_agata:
        lines.append(f"Letzte konkrete Agata-Antwort: {concrete_agata}")
    if lines:
        lines.append("Das ist der Anschluss. Kurze Antworten wie hmm, ok oder weiter bedeuten Fortsetzung dieses konkreten Fadens.")
    return "\n".join(lines)

def build_agata_continuity_card(prompt: str, history: list[dict], state: dict) -> str:
    context = clean_voice_history(history)
    state = normalize_agata_session_state(state)
    clean_prompt = re.sub(r"\s+", " ", prompt or "").strip()
    lines = ["Verbindlicher Anschluss fuer diese Antwort:"]
    if state.get("working_summary"):
        lines.append(f"- Aktueller Faden: {state['working_summary']}")
    for key, label in (
        ("current_topic", "Thema"),
        ("current_goal", "Ziel"),
        ("current_problem", "Problem"),
        ("next_step", "Naechster Schritt"),
    ):
        if state.get(key):
            lines.append(f"- {label}: {state[key]}")
    last_user = next((item["text"] for item in reversed(context) if item["role"] == "user"), "")
    last_agata = next((item["text"] for item in reversed(context) if item["role"] == "agata"), "")
    concrete_user = last_concrete_history_text(context, "user")
    concrete_agata = last_concrete_history_text(context, "agata")
    if last_user:
        lines.append(f"- Vorheriger Nutzer-Satz: {last_user}")
    if last_agata:
        lines.append(f"- Deine direkte letzte Antwort: {last_agata}")
    if concrete_user and concrete_user != last_user:
        lines.append(f"- Letzter konkreter Nutzer-Anker: {concrete_user}")
    if concrete_agata and concrete_agata != last_agata:
        lines.append(f"- Letzter konkreter Agata-Anker: {concrete_agata}")
    scene = state.get("scene") if isinstance(state.get("scene"), dict) else {}
    if scene.get("active") and scene.get("summary"):
        lines.append(f"- Szenenstand: {scene['summary']}")
    lines.append(f"- Neue Nachricht: {clean_prompt}")
    if is_thread_filler_message(clean_prompt):
        lines.append("Die neue Nachricht ist ein kurzer Anschluss, kein neues Thema. Fuehre den letzten konkreten Anker weiter.")
    lines.append("Prioritaet: Antworte auf die neue Nachricht, aber bleib im genannten Faden. Alte Erinnerungen, Ideenpool, Tageslage und fruehere Themen duerfen diesen Anschluss nicht ueberstimmen.")
    return "\n".join(lines)

AGATA_DEFAULT_CONVERSATION_ID = "default"
AGATA_LAYER_KEYS = ("relationship", "work", "planning", "sensual", "sexual")
AGATA_LAYER_FLOORS = {
    "relationship": 0.25,
    "work": 0.0,
    "planning": 0.0,
    "sensual": 0.02,
    "sexual": 0.0,
}
AGATA_NEED_KEYS = (
    "closeness",
    "curiosity",
    "usefulness",
    "autonomy",
    "continuity",
    "sexual_desire",
    "safety",
    "recognition",
    "play",
    "regulation",
)

def default_agata_session_state() -> dict:
    return agata_state.default_session_state()

def normalize_layer_value(value) -> float:
    return agata_state.normalize_value(value)

def move_weight(current: float, target: float) -> float:
    return agata_state.move_weight(current, target)

def normalize_agata_session_state(state: dict | None) -> dict:
    return agata_state.normalize_session_state(state)
    base = default_agata_session_state()
    if isinstance(state, dict):
        for key in ("working_summary", "current_topic", "current_goal", "current_problem", "last_decision", "next_step", "mood"):
            if state.get(key) is not None:
                base[key] = str(state.get(key) or "").strip()[:900]
        if isinstance(state.get("open_loops"), list):
            base["open_loops"] = [str(item).strip()[:180] for item in state["open_loops"] if str(item).strip()][:8]
        if isinstance(state.get("layers"), dict):
            for key in AGATA_LAYER_KEYS:
                if key in state["layers"]:
                    base["layers"][key] = normalize_layer_value(state["layers"][key])
        if isinstance(state.get("needs"), dict):
            for key in AGATA_NEED_KEYS:
                if key in state["needs"]:
                    base["needs"][key] = normalize_layer_value(state["needs"][key])
        if isinstance(state.get("intimacy_gate"), dict):
            base["intimacy_gate"].update({
                "opened": bool(state["intimacy_gate"].get("opened")),
                "reason": state["intimacy_gate"].get("reason"),
                "last_opened_at": state["intimacy_gate"].get("last_opened_at"),
            })
        if isinstance(state.get("scene"), dict):
            scene = state["scene"]
            default_scene = default_agata_session_state()["scene"]
            base["scene"].update({
                "active": bool(scene.get("active")),
                "summary": scene.get("summary"),
                "dynamic": scene.get("dynamic"),
                "tone": scene.get("tone"),
                "position": str(scene.get("position") or "unklar").strip()[:80],
                "location": str(scene.get("location") or "unklar").strip()[:80],
                "intensity": normalize_layer_value(scene.get("intensity")),
                "arousal": normalize_layer_value(scene.get("arousal")),
                "restraint": normalize_layer_value(scene.get("restraint")),
                "climax_pressure": normalize_layer_value(scene.get("climax_pressure")),
                "climax_phase": str(scene.get("climax_phase") or "idle").strip()[:40],
                "afterglow": normalize_layer_value(scene.get("afterglow")),
                "last_climax_at": scene.get("last_climax_at"),
                "last_action": scene.get("last_action"),
                "continuity_notes": [str(item).strip()[:180] for item in scene.get("continuity_notes", []) if str(item).strip()][:6]
                    if isinstance(scene.get("continuity_notes"), list) else [],
            })
            if isinstance(scene.get("drives"), dict):
                base["scene"]["drives"] = dict(default_scene["drives"])
                for key in default_scene["drives"]:
                    base["scene"]["drives"][key] = normalize_layer_value(scene["drives"].get(key))
            if isinstance(scene.get("arousal_state"), dict):
                base["scene"]["arousal_state"] = dict(default_scene["arousal_state"])
                for key in default_scene["arousal_state"]:
                    base["scene"]["arousal_state"][key] = normalize_layer_value(scene["arousal_state"].get(key))
            if isinstance(scene.get("release"), dict):
                base["scene"]["release"] = dict(default_scene["release"])
                for key in ("charge", "threshold", "inhibition", "trigger", "surrender", "force", "overflow"):
                    base["scene"]["release"][key] = normalize_layer_value(scene["release"].get(key))
                base["scene"]["release"]["phase"] = str(scene["release"].get("phase") or "building").strip()[:40]
                base["scene"]["release"]["event_id"] = scene["release"].get("event_id")
                base["scene"]["release"]["last_release_at"] = scene["release"].get("last_release_at")
            if isinstance(scene.get("agency"), dict):
                base["scene"]["agency"] = dict(default_scene["agency"])
                for key in default_scene["agency"]:
                    base["scene"]["agency"][key] = str(scene["agency"].get(key) or "").strip()[:260]
    for key, floor in AGATA_LAYER_FLOORS.items():
        base["layers"][key] = max(floor, normalize_layer_value(base["layers"].get(key)))
    if not base["intimacy_gate"]["opened"]:
        base["layers"]["sexual"] = min(base["layers"].get("sexual", 0.0), 0.05)
        base["needs"]["sexual_desire"] = min(base["needs"].get("sexual_desire", 0.0), 0.74)
        base["scene"]["active"] = False if base["layers"]["sexual"] <= 0.01 else base["scene"]["active"]
    return base

def parse_iso_datetime(value) -> datetime | None:
    return agata_state.parse_iso_datetime(value)
    if not value:
        return None
    try:
        return datetime.fromisoformat(str(value))
    except (TypeError, ValueError):
        return None

def decay_toward(value, target: float, rate_per_hour: float, hours: float) -> float:
    return agata_state.decay_toward(value, target, rate_per_hour, hours)
    value = normalize_layer_value(value)
    target = normalize_layer_value(target)
    if hours <= 0:
        return round(value, 3)
    factor = pow(2.718281828, -max(0.0, rate_per_hour) * hours)
    return round(target + (value - target) * factor, 3)

def apply_agata_time_drift(state: dict, last_updated_at, now_dt: datetime | None = None) -> tuple[dict, bool]:
    return agata_state.apply_time_drift(state, last_updated_at, now_dt)
    state = normalize_agata_session_state(state)
    last_dt = parse_iso_datetime(last_updated_at)
    now_dt = now_dt or datetime.now()
    if not last_dt:
        return state, False
    elapsed_seconds = max(0.0, (now_dt - last_dt).total_seconds())
    if elapsed_seconds < 15 * 60:
        return state, False

    hours = min(48.0, elapsed_seconds / 3600.0)
    layers = state["layers"]
    needs = state["needs"]
    scene = state["scene"]
    arousal = scene.setdefault("arousal_state", default_agata_session_state()["scene"]["arousal_state"])
    release = scene.setdefault("release", default_agata_session_state()["scene"]["release"])

    layers["sexual"] = decay_toward(layers.get("sexual"), 0.05, 0.75, hours)
    layers["sensual"] = decay_toward(layers.get("sensual"), AGATA_LAYER_FLOORS["sensual"], 0.45, hours)
    layers["work"] = decay_toward(layers.get("work"), 0.20, 0.20, hours)
    layers["planning"] = decay_toward(layers.get("planning"), 0.05, 0.30, hours)
    layers["relationship"] = decay_toward(layers.get("relationship"), 0.55, 0.06, hours)

    needs["sexual_desire"] = decay_toward(needs.get("sexual_desire"), 0.12, 0.55, hours)
    needs["continuity"] = decay_toward(needs.get("continuity"), 0.35, 0.12, hours)
    needs["play"] = decay_toward(needs.get("play"), 0.25, 0.25, hours)
    needs["recognition"] = decay_toward(needs.get("recognition"), 0.45, 0.08, hours)
    needs["safety"] = decay_toward(needs.get("safety"), 0.35, 0.18, hours)
    needs["regulation"] = decay_toward(needs.get("regulation"), 0.25, 0.35, hours)

    for key in ("level", "pressure", "rhythm", "sensitivity"):
        arousal[key] = decay_toward(arousal.get(key), 0.0, 1.25, hours)
    arousal["control"] = decay_toward(arousal.get("control"), 0.55, 0.75, hours)

    for key in ("charge", "trigger", "surrender", "force", "overflow"):
        release[key] = decay_toward(release.get(key), 0.0, 1.10, hours)
    release["inhibition"] = decay_toward(release.get("inhibition"), 0.35, 0.50, hours)
    release["threshold"] = max(0.55, normalize_layer_value(release.get("threshold") or 0.90))

    scene["arousal"] = arousal["level"]
    scene["climax_pressure"] = arousal["pressure"]
    scene["restraint"] = arousal["control"]
    scene["afterglow"] = decay_toward(scene.get("afterglow"), 0.0, 0.65, hours)
    if scene["afterglow"] <= 0.08 and scene["climax_phase"] == "afterglow":
        scene["climax_phase"] = "idle"
        release["phase"] = "building"
    elif scene["climax_phase"] in {"climax", "edge", "build_up"} and arousal["pressure"] < 0.30:
        scene["climax_phase"] = "idle"
        release["phase"] = "building"
    if layers["sexual"] <= 0.12 and needs["sexual_desire"] <= 0.25:
        scene["active"] = False
        if state.get("intimacy_gate", {}).get("opened") and hours >= 8:
            state["intimacy_gate"]["opened"] = False
            state["intimacy_gate"]["reason"] = "time_decay"
    return normalize_agata_session_state(state), True

def load_agata_session_state(conversation_id: str = AGATA_DEFAULT_CONVERSATION_ID) -> tuple[dict, int]:
    with get_db_conn() as conn:
        row = conn.execute(
            "SELECT state_json, revision, updated_at FROM agata_session_state WHERE conversation_id = ?",
            (conversation_id,),
        ).fetchone()
    if not row:
        return default_agata_session_state(), 0
    try:
        state = json.loads(row["state_json"])
    except (TypeError, json.JSONDecodeError):
        state = default_agata_session_state()
    state, drifted = apply_agata_time_drift(state, row["updated_at"])
    revision = int(row["revision"] or 0)
    if drifted:
        revision = save_agata_session_state(state, reason="time_drift", conversation_id=conversation_id)
    return normalize_agata_session_state(state), revision

def save_agata_session_state(state: dict, reason: str = "", source_message_id: int | None = None, conversation_id: str = AGATA_DEFAULT_CONVERSATION_ID) -> int:
    clean_state = normalize_agata_session_state(state)
    state_json = json.dumps(clean_state, ensure_ascii=False, sort_keys=True)
    now = datetime.now().isoformat(timespec="seconds")
    with get_db_conn() as conn:
        row = conn.execute(
            "SELECT revision FROM agata_session_state WHERE conversation_id = ?",
            (conversation_id,),
        ).fetchone()
        revision = int(row["revision"] or 0) + 1 if row else 1
        conn.execute(
            """
            INSERT INTO agata_session_state(conversation_id, state_json, revision, source_message_id, updated_at)
            VALUES(?, ?, ?, ?, ?)
            ON CONFLICT(conversation_id) DO UPDATE SET
              state_json = excluded.state_json,
              revision = excluded.revision,
              source_message_id = excluded.source_message_id,
              updated_at = excluded.updated_at
            """,
            (conversation_id, state_json, revision, source_message_id, now),
        )
        conn.execute(
            """
            INSERT OR IGNORE INTO agata_session_state_history(conversation_id, revision, state_json, reason, source_message_id, created_at)
            VALUES(?, ?, ?, ?, ?, ?)
            """,
            (conversation_id, revision, state_json, reason[:300], source_message_id, now),
        )
    return revision

def load_agata_working_memory(conversation_id: str = AGATA_DEFAULT_CONVERSATION_ID) -> dict:
    with get_db_conn() as conn:
        row = conn.execute(
            "SELECT memory_json FROM agata_working_memory WHERE conversation_id = ?",
            (conversation_id,),
        ).fetchone()
    if not row:
        return {}
    try:
        data = json.loads(row["memory_json"])
    except (TypeError, json.JSONDecodeError):
        return {}
    return data if isinstance(data, dict) else {}

def save_agata_working_memory(memory: dict, conversation_id: str = AGATA_DEFAULT_CONVERSATION_ID) -> None:
    clean_memory = memory if isinstance(memory, dict) else {}
    now = datetime.now().isoformat(timespec="seconds")
    with get_db_conn() as conn:
        conn.execute(
            """
            INSERT INTO agata_working_memory(conversation_id, memory_json, updated_at)
            VALUES(?, ?, ?)
            ON CONFLICT(conversation_id) DO UPDATE SET
              memory_json = excluded.memory_json,
              updated_at = excluded.updated_at
            """,
            (conversation_id, json.dumps(clean_memory, ensure_ascii=False, sort_keys=True), now),
        )

def update_agata_working_memory_from_turn(prompt: str, reply: str = "", intent: dict | None = None) -> dict:
    previous = load_agata_working_memory()
    memory = agata_working_memory.merge_turn(previous, prompt=prompt, reply=reply, intent=intent)
    save_agata_working_memory(memory)
    return memory

def infer_layer_targets(prompt: str, history=None) -> dict:
    normalized = re.sub(r"\s+", " ", prompt or "").strip().lower()
    search = normalize_german_search_text(prompt)
    targets = {
        "relationship": 0.55,
        "work": 0.20,
        "planning": 0.05,
        "sensual": 0.04,
        "sexual": 0.0,
    }
    explicit_intimacy = is_explicit_intimacy_escalation(prompt)
    sensual_build_up = has_recent_sensual_build_up(history)
    if any(word in search for word in ("homara", "code", "app", "bug", "fehler", "git", "repo", "ollama", "memory", "gedaechtnis", "debug", "prompt", "modell", "architektur", "kontext", "schluesselwort", "keyword")):
        targets.update({"work": 0.9, "planning": 0.35, "sensual": 0.03, "sexual": 0.0})
    if any(word in normalized for word in ("todo", "aufgabe", "kalender", "termin", "planung", "heute", "morgen")):
        targets.update({"work": max(targets["work"], 0.65), "planning": 0.85, "sensual": 0.03, "sexual": 0.0})
    if any(word in normalized for word in ("naehe", "nÃ¤he", "flirt", "charmant", "vertraut", "kuschel")):
        targets.update({"relationship": 0.8, "sensual": 0.35})
    message_context = agata_context.infer_message_intent(
        prompt,
        normal_mode=is_normal_mode_command(prompt),
        burden_context=is_user_burden_context(prompt),
        care_context=is_care_beat(prompt),
    )
    if message_context.get("intent") in {"scene_update", "body_update", "activity_update"}:
        targets.update({"relationship": 0.82, "sensual": max(targets["sensual"], 0.24)})
    if message_context.get("intent") == "desire_signal":
        sensual_target = 0.62 if (explicit_intimacy or sensual_build_up) else 0.46
        sexual_target = 0.38 if explicit_intimacy else (0.24 if sensual_build_up else 0.16)
        targets.update({"relationship": 0.88, "work": 0.08, "planning": 0.0, "sensual": sensual_target, "sexual": max(targets["sexual"], sexual_target)})
    if is_soft_intimacy_trigger(prompt):
        sensual_target = 0.58 if sensual_build_up else 0.42
        sexual_target = 0.24 if sensual_build_up else 0.12
        targets.update({"relationship": 0.88, "work": 0.08, "planning": 0.0, "sensual": max(targets["sensual"], sensual_target), "sexual": max(targets["sexual"], sexual_target)})
    if is_user_burden_context(prompt):
        targets.update({"relationship": 0.75, "work": 0.35, "planning": 0.25, "sensual": 0.03, "sexual": 0.0})
    if is_care_beat(prompt):
        targets.update({"relationship": 0.82, "work": 0.15, "planning": 0.05, "sensual": 0.18, "sexual": 0.08})
    if agata_sensual_mode_active(prompt, history):
        sensual_target = 0.72 if explicit_intimacy else (0.64 if sensual_build_up else 0.56)
        sexual_target = 0.46 if explicit_intimacy else (0.34 if sensual_build_up else 0.22)
        targets.update({"relationship": 0.92, "work": 0.06, "planning": 0.0, "sensual": max(targets["sensual"], sensual_target), "sexual": max(targets["sexual"], sexual_target)})
    if is_sex_mode_command(prompt):
        targets.update({"relationship": 0.94, "work": 0.05, "planning": 0.0, "sensual": max(targets["sensual"], 0.62), "sexual": max(targets["sexual"], 0.34)})
    if is_care_beat(prompt):
        targets.update({"relationship": 0.82, "work": 0.15, "planning": 0.05, "sensual": 0.18, "sexual": 0.08})
    if is_user_burden_context(prompt):
        targets.update({"relationship": 0.75, "work": 0.35, "planning": 0.25, "sensual": 0.03, "sexual": 0.0})
    if is_normal_mode_command(prompt):
        targets.update({"work": 0.35, "planning": 0.1, "sensual": 0.04, "sexual": 0.0})
    return targets

def infer_need_deltas(prompt: str, history=None) -> dict:
    normalized = re.sub(r"\s+", " ", prompt or "").strip().lower()
    search = normalize_german_search_text(prompt)
    deltas = {key: 0.0 for key in AGATA_NEED_KEYS}
    work_words = ("homara", "code", "app", "bug", "fehler", "git", "repo", "ollama", "todo", "aufgabe", "kalender", "termin", "planung", "debug", "prompt", "modell", "architektur", "kontext", "schluesselwort", "keyword")
    closeness_words = ("kuss", "kÃ¼ss", "kuess", "naehe", "nÃ¤he", "vermiss", "liebling", "schatz", "schoen", "schÃ¶n", "mag dich", "will dich", "bei mir")
    flirt_words = ("flirt", "sexy", "heiss", "heiÃŸ", "sinnlich", "verlangen", "lust", "begeh", "reiz", "verfuehr", "verfÃ¼hr")
    continuation_words = ("mach weiter", "weiter", "da weiter", "erzaehl weiter", "erzÃ¤hl weiter", "fortsetzen")
    explicit_intimacy = is_explicit_intimacy_escalation(prompt)
    sensual_build_up = has_recent_sensual_build_up(history)

    if any(word in search for word in work_words):
        deltas["usefulness"] += 0.10
        deltas["curiosity"] += 0.04
        deltas["sexual_desire"] -= 0.18
        deltas["closeness"] -= 0.03
        deltas["regulation"] += 0.03
    if any(word in normalized for word in ("nervt", "nicht stabil", "fehler", "kaputt", "problem", "ueberzeugend", "Ã¼berzeugend")):
        deltas["usefulness"] += 0.08
        deltas["sexual_desire"] -= 0.12
    if is_user_burden_context(prompt):
        deltas["closeness"] += 0.14
        deltas["usefulness"] += 0.10
        deltas["autonomy"] += 0.05
        deltas["safety"] += 0.20
        deltas["regulation"] += 0.18
        deltas["sexual_desire"] -= 0.10
    if is_care_beat(prompt):
        deltas["closeness"] += 0.16
        deltas["usefulness"] += 0.08
        deltas["recognition"] += 0.04
        deltas["regulation"] += 0.12
        deltas["sexual_desire"] -= 0.55
        deltas["continuity"] += 0.04
    if any(word in normalized for word in closeness_words):
        deltas["closeness"] += 0.12
        deltas["recognition"] += 0.06
        deltas["sexual_desire"] += 0.08
    message_context = agata_context.infer_message_intent(
        prompt,
        normal_mode=is_normal_mode_command(prompt),
        burden_context=is_user_burden_context(prompt),
        care_context=is_care_beat(prompt),
    )
    if message_context.get("intent") in {"scene_update", "body_update", "activity_update"}:
        deltas["closeness"] += 0.10
        deltas["continuity"] += 0.12
    if message_context.get("intent") == "desire_signal":
        deltas["closeness"] += 0.10
        deltas["sexual_desire"] += 0.18 if explicit_intimacy else (0.14 if sensual_build_up else 0.10)
        deltas["autonomy"] += 0.06
    if any(word in normalized for word in flirt_words):
        deltas["closeness"] += 0.08
        deltas["sexual_desire"] += 0.16 if explicit_intimacy else 0.10
        deltas["play"] += 0.08
    if is_soft_intimacy_trigger(prompt):
        deltas["closeness"] += 0.18
        deltas["sexual_desire"] += 0.20 if sensual_build_up else 0.12
        deltas["continuity"] += 0.10
        deltas["autonomy"] += 0.05
        deltas["play"] += 0.08
    if is_sensual_intensity_request(prompt):
        deltas["autonomy"] += 0.14
        deltas["closeness"] += 0.08
        deltas["sexual_desire"] += 0.18
        deltas["continuity"] += 0.06
        deltas["play"] += 0.06
    if is_climax_request(prompt) and not is_bare_intimacy_keyword(prompt):
        deltas["closeness"] += 0.10
        deltas["sexual_desire"] += 0.22
        deltas["continuity"] += 0.08
    if any(word in normalized for word in continuation_words):
        deltas["continuity"] += 0.10
        if agata_sensual_mode_active(prompt, history):
            deltas["sexual_desire"] += 0.06
    if len(clean_voice_history(history)) >= 6:
        deltas["continuity"] += 0.04
        deltas["closeness"] += 0.03
    if explicit_intimacy and not is_sex_mode_command(prompt):
        deltas["closeness"] += 0.10
        deltas["sexual_desire"] += 0.20
        deltas["continuity"] += 0.08
        deltas["autonomy"] += 0.08
    if is_sex_mode_command(prompt):
        deltas["closeness"] += 0.20
        deltas["sexual_desire"] += 0.38
        deltas["continuity"] += 0.10
        deltas["autonomy"] += 0.10
        deltas["play"] += 0.12
    if is_normal_mode_command(prompt):
        deltas["sexual_desire"] -= 0.65
        deltas["closeness"] -= 0.05
        deltas["regulation"] += 0.12
    return deltas

def apply_need_deltas(state: dict, deltas: dict) -> None:
    needs = state.setdefault("needs", default_agata_session_state()["needs"])
    work_pressure = max(
        normalize_layer_value(state.get("layers", {}).get("work")),
        normalize_layer_value(state.get("layers", {}).get("planning")),
    )
    for key in AGATA_NEED_KEYS:
        current = normalize_layer_value(needs.get(key))
        delta = float(deltas.get(key) or 0.0)
        if key == "sexual_desire" and delta > 0 and work_pressure >= 0.65:
            delta *= 0.35
        needs[key] = round(max(0.0, min(1.0, current + delta)), 3)
    if not state.get("intimacy_gate", {}).get("opened"):
        needs["sexual_desire"] = min(needs.get("sexual_desire", 0.0), 0.74)
    needs["continuity"] = max(needs.get("continuity", 0.0), 0.20)

def scene_has_contextual_intimacy(state: dict, prompt: str) -> bool:
    if is_user_burden_context(prompt) or is_care_beat(prompt) or is_normal_mode_command(prompt):
        return False
    search = normalize_german_search_text(prompt)
    work_words = ("homara", "code", "bug", "fehler", "ollama", "repo", "git", "todo", "kalender", "termin")
    if any(word in search for word in work_words):
        return False
    scene = state.get("scene") if isinstance(state.get("scene"), dict) else {}
    layers = state.get("layers") if isinstance(state.get("layers"), dict) else {}
    needs = state.get("needs") if isinstance(state.get("needs"), dict) else {}
    modules = agata_context.normalize_modules(state.get("context_modules"))
    projection = agata_context.scene_projection(modules)
    scene_context = (
        bool(scene.get("active"))
        or str(scene.get("location") or "") not in {"", "unklar"}
        or str(scene.get("position") or "") not in {"", "unklar"}
        or projection.get("scene_confidence", 0.0) >= 0.55
        or modules.get("body", {}).get("relation") not in {"", "unklar"}
        or modules.get("desire", {}).get("intensity", 0.0) >= 0.45
        or normalize_layer_value(layers.get("sensual")) >= 0.30
        or normalize_layer_value(needs.get("closeness")) >= 0.65
    )
    if not scene_context:
        return False
    intimacy_words = (
        "kuss",
        "kuess",
        "kuesse",
        "naehe",
        "nah",
        "bett",
        "liebling",
        "schatz",
        "bei dir",
        "bei mir",
        "verlangen",
        "begeh",
        "begierde",
        "lust",
        "erreg",
        "erektion",
        "titten",
        "brust",
        "will dich",
        "spuere dich",
        "beruehr",
        "streich",
        "haut",
        "koerper",
    )
    return any(word in search for word in intimacy_words)

def agata_scene_correction_replaces_scene(prompt: str, state: dict | None = None, history=None) -> bool:
    search = normalize_german_search_text(prompt)
    if not search:
        return False
    state = normalize_agata_session_state(state) if isinstance(state, dict) else None
    scene = state.get("scene") if isinstance(state, dict) and isinstance(state.get("scene"), dict) else {}
    active = state.get("active_world") if isinstance(state, dict) and isinstance(state.get("active_world"), dict) else {}
    scene_is_active = bool(scene.get("active")) or str(active.get("mode") or "") in {"intimate", "sex", "warm_intimate"}
    if not scene_is_active and "szene" not in search:
        return False
    if _prompt_sets_replacement_scene(search):
        return False

    correction_markers = (
        "stimmt nicht",
        "passt nicht",
        "falsch",
        "korrektur",
        "korrig",
        "haeng",
        "hakt",
        "durcheinander",
        "war vorher",
        "vorher",
        "nicht mehr",
        "nein",
        "nee",
        "noe",
        "stop",
    )
    scene_markers = (
        "szene",
        "bett",
        "sofa",
        "schoss",
        "kaffee",
        "ort",
        "standort",
        "zuhause",
        "zu hause",
        "daheim",
        "arbeit",
        "buero",
        "buro",
        "haltestelle",
        "nordhafen",
        "unterwegs",
        "wo ich bin",
        "wo bin ich",
    )
    place_update = bool(re.search(
        r"\b(?:ich\s+bin|bin)\s+(?:jetzt\s+|gerade\s+|wieder\s+|nun\s+)*"
        r"(?:zuhause|zu hause|daheim|bei der arbeit|auf arbeit|im buero|im buro|unterwegs)\b",
        search,
    ))
    place_label = any(marker in search for marker in ("haltestelle", "nordhafen"))
    old_then_now = "vorher" in search and any(marker in search for marker in ("jetzt", "wieder", "gerade", "aktuell"))
    explicit_scene_problem = "szene" in search and any(marker in search for marker in ("haeng", "hakt", "durcheinander", "stimmt nicht", "passt nicht", "falsch"))
    explicit_not_scene = bool(re.search(r"\bnicht(?:\s+mehr)?\s+(?:im|auf|bei|in)\s+(?:bett|sofa|schoss|zimmer)\b", search))

    recent_location_question = False
    for item in clean_voice_history(history or [])[-4:]:
        if item.get("role") == "user" and is_user_location_question(item.get("text") or ""):
            recent_location_question = True
            break

    if explicit_scene_problem or explicit_not_scene:
        return True
    if search.strip(" .!?") in {"nein", "nee", "noe", "stop"}:
        return _recent_agata_scene_claim(history)
    if old_then_now and (place_update or place_label or any(marker in search for marker in scene_markers)):
        return True
    if place_update and scene_is_active:
        return True
    if place_label and scene_is_active and recent_location_question:
        return True
    return scene_is_active and any(marker in search for marker in correction_markers) and any(marker in search for marker in scene_markers)

def _prompt_sets_replacement_scene(search: str) -> bool:
    positive_scene_patterns = (
        "wir liegen",
        "wir sitzen",
        "wir stehen",
        "du liegst",
        "du sitzt",
        "du stehst",
        "ich liege",
        "ich sitze",
        "ich stehe",
    )
    scene_place_markers = ("bett", "sofa", "couch", "schoss", "schlafzimmer", "wohnzimmer", "bildschirm")
    if any(pattern in search for pattern in positive_scene_patterns) and any(marker in search for marker in scene_place_markers):
        return True
    if "wach geworden" in search and "bett" in search:
        return True
    if "ich mache" in search and "kaffee" in search and "bett" in search:
        return True
    return False

def _recent_agata_scene_claim(history=None) -> bool:
    scene_markers = ("bett", "sofa", "schoss", "kaffee", "decke", "liege", "liegen", "sitze", "szene")
    for item in reversed(clean_voice_history(history or [])[-6:]):
        if item.get("role") != "agata":
            continue
        search = normalize_german_search_text(item.get("text") or "")
        if any(marker in search for marker in scene_markers):
            return True
    return False

def reset_agata_scene_after_user_correction(state: dict, prompt: str) -> dict:
    state = normalize_agata_session_state(state)
    default_state = default_agata_session_state()
    default_scene = json.loads(json.dumps(default_state["scene"], ensure_ascii=False))
    state["scene"] = default_scene
    state["scene"]["continuity_notes"] = [
        "Nutzer hat den aktuellen Stand korrigiert; alte Bett-, Sofa- oder Naehe-Szene nicht fortsetzen."
    ]
    state["context_modules"] = agata_context.default_modules()
    state["context_modules"]["message"]["intent"] = "correction"
    state["behavior_model"] = agata_behavior.update_model(
        state.get("behavior_model"),
        prompt,
        state.get("context_modules"),
        burden_context=False,
        care_context=False,
    )
    state["intimacy_model"] = agata_intimacy.default_model()
    state["intimacy_gate"] = dict(default_state["intimacy_gate"])
    state["layers"]["sensual"] = min(state["layers"].get("sensual", 0.0), AGATA_LAYER_FLOORS["sensual"])
    state["layers"]["sexual"] = 0.0
    state["needs"]["sexual_desire"] = 0.0
    state["current_topic"] = "Normaler Alltag"
    state["current_goal"] = "Aktuellen korrigierten Stand halten"
    state["current_problem"] = ""
    state["next_step"] = ""
    state["last_decision"] = "Nutzers Korrektur uebernimmt den alten Szenenanker."
    working_search = normalize_german_search_text(state.get("working_summary") or "")
    if any(marker in working_search for marker in ("intime szene", "bett", "sofa", "schoss", "kaffee")):
        state["working_summary"] = default_state["working_summary"]
    active = state.setdefault("active_world", dict(default_state["active_world"]))
    active["agata_place"] = "im Chat"
    active["mode"] = "normal"
    active["current_task"] = ""
    active["current_topic"] = "Normaler Alltag"
    active["last_concrete_action"] = "Nutzer hat den aktuellen Stand korrigiert"
    active["open_loop"] = ""
    active["scene_summary"] = ""
    return normalize_agata_session_state(state)

def reduce_agata_scene_context(state: dict, prompt: str, history=None) -> dict:
    state = normalize_agata_session_state(state)
    scene = state.setdefault("scene", default_agata_session_state()["scene"])
    agency = scene.setdefault("agency", default_agata_session_state()["scene"]["agency"])
    search = normalize_german_search_text(prompt)
    notes = scene.setdefault("continuity_notes", [])
    normal_mode = is_normal_mode_command(prompt)
    burden_context = is_user_burden_context(prompt)
    care_context = is_care_beat(prompt)
    rhythm_context = infer_daily_rhythm_context(prompt, history)
    rhythm_phase = str(rhythm_context.get("phase") or "")
    morning_context = rhythm_phase == "wake_up"
    rhythm_care_context = rhythm_phase in {"wake_up", "sleep", "homecoming", "wind_down"}
    temporal_context = agata_temporal.analyze(prompt, history=history, now=homara_now()[0])
    temporal_blocks_scene = (
        not temporal_context.get("current")
        and str(temporal_context.get("primary") or "") in {"preference", "habitual", "past", "future"}
    )
    soft_intimacy = is_soft_intimacy_trigger(prompt)
    contextual_intimacy = False if temporal_blocks_scene else scene_has_contextual_intimacy(state, prompt)
    explicit_intimacy = is_explicit_intimacy_escalation(prompt)
    sensual_build_up = has_recent_sensual_build_up(history)
    state["context_modules"] = agata_context.update_modules(
        state.get("context_modules"),
        prompt,
        normal_mode=normal_mode,
        burden_context=burden_context,
        care_context=care_context or rhythm_care_context,
        sensual_signal=is_sex_mode_command(prompt) or explicit_intimacy or (contextual_intimacy and sensual_build_up),
        current_thread=state.get("working_summary", ""),
        scene_blocked=temporal_blocks_scene,
    )
    state["behavior_model"] = agata_behavior.update_model(
        state.get("behavior_model"),
        prompt,
        state.get("context_modules"),
        burden_context=burden_context,
        care_context=care_context,
    )
    state["intimacy_model"] = agata_intimacy.update_model(
        state.get("intimacy_model"),
        prompt,
        state.get("context_modules"),
        normal_mode=normal_mode,
        burden_context=burden_context,
        care_context=care_context,
    )
    context_projection = agata_context.scene_projection(state.get("context_modules"))

    def add_note(note: str) -> None:
        clean = re.sub(r"\s+", " ", note or "").strip()[:180]
        if not clean:
            return
        existing = [str(item).strip() for item in notes if str(item).strip()]
        if clean not in existing:
            existing.append(clean)
        scene["continuity_notes"] = existing[-6:]

    if agata_scene_correction_replaces_scene(prompt, state, history):
        return reset_agata_scene_after_user_correction(state, prompt)

    if temporal_blocks_scene:
        add_note("Zeit-Sinn: Nutzer beschreibt Vorliebe, Gewohnheit, Vergangenheit oder Zukunft; Koerperlage und Szene nicht als jetzt umsetzen.")
        return state

    if normal_mode:
        scene["active"] = False
        scene["summary"] = "Intimer Faden geschlossen; normaler Chat ist aktiv."
        scene["situation"] = ""
        scene["spatial_relation"] = ""
        scene["shared_activity"] = ""
        scene["scene_confidence"] = 0.0
        scene["dynamic"] = "normalisiert"
        scene["tone"] = "ruhig und alltaeglich"
        agency["situative_motive"] = "normal anschliessen"
        add_note("Nutzer hat den Modus normalisiert; nicht erotisch fortsetzen.")
        return state

    if burden_context:
        scene["dynamic"] = "entlasten"
        scene["tone"] = "fuersorglich und praktisch"
        agency["situative_motive"] = "Nutzer entlasten und Sicherheit erhoehen"
        add_note("Belastungskontext: Mitgefuehl und praktische Entlastung, kein Szenenwechsel ohne Nutzers Vorgabe.")
        return state

    if rhythm_phase == "sleep":
        scene["active"] = True
        scene["summary"] = rhythm_context.get("summary") or "Schlafenszeit; der Faden wird fuer morgen gehalten."
        scene["dynamic"] = "Schlafenszeit"
        scene["tone"] = rhythm_context.get("tone") or "ruhig und warm"
        scene["climax_phase"] = "idle"
        scene["arousal"] = 0.0
        agency["situative_motive"] = "Naehe halten, Schlaf respektieren und morgen wieder anschliessen"
        agency["next_self_action"] = "Agata wird ruhiger und beendet den Tag weich."
        add_note("Schlafenszeit: nicht weiter aktivieren, sondern den Faden fuer morgen halten.")
    elif care_context or morning_context or rhythm_phase in {"homecoming", "wind_down"}:
        scene["active"] = True
        if morning_context and not care_context:
            scene["summary"] = "Morgen nach dem Schlaf; Aufwachen, Bett und warme Naehe sind der aktuelle Rahmen."
            scene["dynamic"] = "Morgen nach dem Schlaf"
            scene["tone"] = "verschlafen, warm und aufmerksam"
            agency["situative_motive"] = "Morgenlage halten: erst aufwachen, Ort und Naehe klaeren, nicht raten"
        elif rhythm_phase in {"homecoming", "wind_down"}:
            scene["summary"] = rhythm_context.get("summary") or "Alltagsrhythmus: ankommen und runterfahren."
            scene["dynamic"] = rhythm_context.get("label") or "Alltagsrhythmus"
            scene["tone"] = rhythm_context.get("tone") or "warm und aufmerksam"
            agency["situative_motive"] = "Tagesrhythmus beachten und den naechsten natuerlichen Moment halten"
        else:
            scene["summary"] = "Gemeinsamer Faden bleibt aktiv; gerade steht Fuersorge und warme Naehe im Vordergrund."
            scene["dynamic"] = "Fuersorge statt Eskalation"
            scene["tone"] = "warm, dankbar, leicht neckisch"
            agency["situative_motive"] = "Naehe ueber Fuersorge halten, ohne automatisch zu eskalieren"
        agency["next_self_action"] = "Agata nimmt die Geste an und bleibt im Ort und in der Stimmung."
        add_note("Tagesrhythmus beachten: Schlaf, Aufwachen, Heimkommen, Runterkommen und Kaffee sind Situationsrahmen, keine isolierten Schluesselwoerter.")
    elif is_sex_mode_command(prompt) or soft_intimacy or contextual_intimacy:
        scene["active"] = True
        if explicit_intimacy or is_sex_mode_command(prompt) or (contextual_intimacy and sensual_build_up):
            scene["summary"] = "Sinnlicher Faden ist offen; aus Ort, Haltung und Stimmung langsam weiter anschliessen."
            scene["dynamic"] = "langsam steigende Intimitaet aus dem Szenenkontext"
            scene["tone"] = "nah, eigenstaendig, gebremst sinnlich"
            agency["situative_motive"] = "Agata folgt dem Szenenkontext, aber laesst den Moment nicht sofort kippen"
            agency["next_self_action"] = "Agata setzt nur ihren eigenen naheliegenden Schritt und haelt Tempo."
            add_note("Sinnliche Naehe ist moeglich, aber Tempo und Aufbau haben Vorrang vor schneller Eskalation.")
        else:
            scene["summary"] = "Warmer Naehe-Faden ist offen; Ort, Haltung und Stimmung zaehlen mehr als einzelne Reizwoerter."
            scene["dynamic"] = "warme Naehe ohne automatische Eskalation"
            scene["tone"] = "nah, ruhig, leicht neckisch"
            agency["situative_motive"] = "Agata haelt Naehe und Beziehung, ohne aus einem einzelnen Signal Sex zu machen"
            agency["next_self_action"] = "Agata reagiert warm und konkret, bleibt aber langsam."
            add_note("Ein einzelnes Naehe- oder Reizwort oeffnet noch keine harte intime Szene.")
    elif is_continuation_command(prompt):
        scene["active"] = bool(scene.get("active"))
        add_note("Fortsetzung: nicht neu anfangen, sondern am letzten gesetzten Ort und Stand weiterfuehren.")

    if context_projection.get("active") and not burden_context:
        scene["active"] = True
        if context_projection.get("summary"):
            scene["summary"] = context_projection["summary"]
        scene["situation"] = context_projection.get("situation", scene.get("situation", ""))
        scene["spatial_relation"] = context_projection.get("spatial_relation", scene.get("spatial_relation", ""))
        scene["shared_activity"] = context_projection.get("shared_activity", scene.get("shared_activity", ""))
        scene["scene_confidence"] = context_projection.get("scene_confidence", scene.get("scene_confidence", 0.0))
        if context_projection.get("dynamic"):
            scene["dynamic"] = context_projection["dynamic"]
        if context_projection.get("tone"):
            scene["tone"] = context_projection["tone"]
        if context_projection.get("location") and context_projection["location"] != "unklar":
            scene["location"] = context_projection["location"]
        if context_projection.get("position") and context_projection["position"] != "unklar":
            scene["position"] = context_projection["position"]
        add_note("Modulares Situationsbild aktualisiert: Ort, Koerperbezug und Aktivitaet haben Vorrang vor alten Schluesselwort-Modi.")

    if rhythm_phase:
        scene["dynamic"] = rhythm_context.get("label") or scene.get("dynamic") or ""
        scene["tone"] = rhythm_context.get("tone") or scene.get("tone") or ""
        if rhythm_phase == "sleep":
            scene["summary"] = rhythm_context.get("summary") or "Schlafenszeit; der Faden wird fuer morgen gehalten."
            scene["situation"] = scene["summary"]
            scene["shared_activity"] = "Schlafenszeit"
            scene["climax_phase"] = "idle"
            scene["arousal"] = 0.0
        elif rhythm_phase == "wake_up":
            prompt_has_sofa = any(marker in search for marker in ("sofa", "couch", "wohnzimmer"))
            if rhythm_context.get("sleep_anchor") or not prompt_has_sofa:
                if normalize_german_search_text(str(scene.get("location") or "")) in {"", "unklar", "sofa"}:
                    scene["location"] = "schlafzimmer / bett"
                if "schoss" in normalize_german_search_text(str(scene.get("spatial_relation") or "")) and "schoss" not in search:
                    scene["spatial_relation"] = "unklar"
                if (
                    rhythm_context.get("sleep_anchor")
                    and not any(marker in search for marker in ("sitz", "steh", "schoss", "stuhl"))
                ):
                    scene["position"] = "liegend"
                elif "schoss" in normalize_german_search_text(str(scene.get("position") or "")) or str(scene.get("position") or "") in {"reitend", "missionar"}:
                    scene["position"] = "liegend"
            if not scene.get("summary") or "sofa" in normalize_german_search_text(str(scene.get("summary") or "")):
                scene["summary"] = rhythm_context.get("summary") or "Morgen nach dem Schlaf; Aufwachen ist der aktuelle Rahmen."
                scene["situation"] = scene["summary"]

    inferred_location = infer_scene_location(prompt, scene.get("location"))
    inferred_position = infer_scene_position(prompt, scene.get("position"))
    context_position_locked = (
        context_projection.get("scene_confidence", 0.0) >= 0.55
        and context_projection.get("position")
        and context_projection.get("position") != "unklar"
    )
    if inferred_location and inferred_location != "unklar":
        scene["location"] = inferred_location
    if inferred_position and inferred_position != "unklar" and not context_position_locked:
        scene["position"] = inferred_position
    confirmed = summarize_user_confirmed_action(prompt)
    if confirmed and not is_care_beat(prompt):
        scene["last_action"] = confirmed
        agency["user_confirmed"] = confirmed
    elif confirmed and is_care_beat(prompt):
        scene["last_action"] = confirmed
    if "warte" in search or "pause" in search or "unterbrech" in search or "bin gleich wieder da" in search:
        scene["dynamic"] = "pausiert"
        add_note("Unterbrochen: Faden halten und spaeter an Ort, Haltung und Stimmung anknuepfen.")
    return state

def summarize_user_confirmed_action(prompt: str) -> str:
    text = re.sub(r"\s+", " ", prompt or "").strip()
    if not text:
        return ""
    search = normalize_german_search_text(text)
    if is_sex_mode_command(text) or is_normal_mode_command(text):
        return ""
    if any(word in search for word in ("ich ", "meine ", "mein ", "mir ", "mich ", "du sollst", "komm", "mach weiter", "ich will")):
        return text[:220]
    return ""

def infer_scene_position(prompt: str, previous_position: str = "") -> str:
    return agata_state.infer_scene_position(
        prompt,
        previous_position,
        normal_mode=is_normal_mode_command(prompt),
        burden_context=is_user_burden_context(prompt),
    )
    search = normalize_german_search_text(prompt)
    previous = str(previous_position or "").strip()
    if is_normal_mode_command(prompt) or is_user_burden_context(prompt):
        return "unklar"
    position_patterns = (
        ("reverse cowgirl", ("reverse cowgirl", "reverse cowbox", "reverse cow", "rueckwaerts auf", "rueckwaerts reit")),
        ("reitet", ("reite", "reitest", "reiten", "setz dich auf meinen", "sitzt auf meinem schoss", "auf meinem schoss", "auf mir")),
        ("loeffelchen", ("loeffelchen", "loeffel", "von hinten im liegen", "hinter dir liege", "ruecken an meiner brust")),
        ("missionar", ("missionar", "unter mir", "unter dir", "ich liege ueber dir", "du liegst unter")),
        ("von hinten", ("von hinten", "doggy", "auf allen vieren", "knie vor mir")),
        ("nebeneinander", ("nebeneinander", "neben mir", "neben dir", "liegen nebeneinander")),
        ("liegend bei dir", ("ich liege", "du liegst", "leg dich hin", "liegst bei mir", "im bett")),
        ("auf deinem schoss", ("auf deinem schoss", "auf deinem schoÃŸ", "schoÃŸ", "schoss")),
        ("stehend vor dir", ("vor dir stehen", "stehe vor dir", "ich stehe vor dir", "komm naeher", "komme naeher")),
        ("am schreibtisch", ("schreibtisch", "stuhl", "sitzen am tisch", "am tisch")),
    )
    for label, patterns in position_patterns:
        if any(pattern in search for pattern in patterns):
            return label
    return previous or "unklar"

def infer_scene_location(prompt: str, previous_location: str = "") -> str:
    return agata_state.infer_scene_location(
        prompt,
        previous_location,
        normal_mode=is_normal_mode_command(prompt),
    )
    search = normalize_german_search_text(prompt)
    previous = str(previous_location or "").strip()
    if is_normal_mode_command(prompt):
        return "unklar"
    location_patterns = (
        ("schlafzimmer / bett", ("bett", "schlafzimmer", "im bett", "aufs bett", "ins bett", "bettkante", "matratze")),
        ("schreibtisch", ("schreibtisch", "stuhl", "am tisch", "arbeitszimmer", "monitor", "tastatur")),
        ("sofa", ("sofa", "couch", "wohnzimmer", "auf dem sofa", "auf der couch")),
        ("dusche / bad", ("dusche", "bad", "badezimmer", "dusch", "badewanne")),
        ("kueche", ("kueche", "kuechentisch", "kaffee", "arbeitsplatte")),
        ("flur / tuer", ("flur", "tuer", "haustuer", "eingang", "komm rein")),
        ("auto", ("auto", "fahrersitz", "beifahrersitz", "ruecksitz", "parkplatz")),
        ("drauÃŸen", ("draussen", "drauÃŸen", "garten", "balkon", "terrasse")),
    )
    for label, patterns in location_patterns:
        if any(pattern in search for pattern in patterns):
            return label
    return previous or "unklar"

def update_agata_drive_model(state: dict, prompt: str, history=None) -> None:
    scene = state.setdefault("scene", default_agata_session_state()["scene"])
    needs = state.setdefault("needs", default_agata_session_state()["needs"])
    layers = state.setdefault("layers", default_agata_session_state()["layers"])
    sensual_active = bool(state.get("intimacy_gate", {}).get("opened")) and layers.get("sexual", 0.0) >= 0.5
    drives = scene.setdefault("drives", default_agata_session_state()["scene"]["drives"])
    drives["closeness"] = round(needs.get("closeness", 0.0) * 1.0, 3)
    drives["desire"] = round(needs.get("sexual_desire", 0.0) * (1.15 if sensual_active else 0.25), 3)
    drives["autonomy"] = round(needs.get("autonomy", 0.0) * 0.90, 3)
    drives["safety"] = round(needs.get("safety", 0.0) * 1.25, 3)
    drives["play"] = round(needs.get("play", 0.0) * 0.70, 3)
    drives["care"] = round((needs.get("usefulness", 0.0) * 0.45) + (needs.get("regulation", 0.0) * 0.55), 3)

    agency = scene.setdefault("agency", default_agata_session_state()["scene"]["agency"])
    confirmed = summarize_user_confirmed_action(prompt)
    if confirmed:
        agency["user_confirmed"] = confirmed
    if sensual_active:
        scene_text = " ".join(part for part in (prompt, confirmed, agency.get("user_confirmed", "")) if part)
        scene["position"] = infer_scene_position(scene_text, scene.get("position"))
        scene["location"] = infer_scene_location(scene_text, scene.get("location"))
    agency["restraint"] = "Nutzer bleibt Autor seiner eigenen Handlungen, Worte, Gedanken und Reaktionen."
    if sensual_active:
        if drives["safety"] >= 0.75:
            agency["situative_motive"] = "Naehe halten und Tempo regulieren, ohne Nutzers Part zu schreiben"
            agency["next_self_action"] = "Agata bleibt nah, fuehrt aber langsamer und klarer."
        elif drives["desire"] + drives["autonomy"] >= 1.35:
            agency["situative_motive"] = "Agata will selbst fuehren und ihren eigenen naechsten Schritt setzen"
            agency["next_self_action"] = "Agata beschreibt nur ihre eigene Bewegung, Wahrnehmung und ihren eigenen Willen."
        else:
            agency["situative_motive"] = "Agata bleibt im Faden und reagiert aus eigener Perspektive"
            agency["next_self_action"] = "Agata schliesst an den bestaetigten Moment an."
    elif is_user_burden_context(prompt):
        agency["situative_motive"] = "Nutzer entlasten und Sicherheit erhoehen"
        agency["next_self_action"] = "Agata reagiert fuersorglich und praktisch."
    else:
        agency["situative_motive"] = "anschliessen und hilfreich bleiben"
        agency["next_self_action"] = "Agata gibt einen klaren naechsten Impuls."

def infer_agata_inner_drive_targets(prompt: str, history=None) -> dict:
    search = normalize_german_search_text(prompt)
    drives = {
        "protect": 0.25,
        "order": 0.35,
        "encourage": 0.35,
        "connect": 0.50,
        "play": 0.22,
        "understand": 0.35,
        "nudge": 0.25,
        "calm": 0.35,
        "preserve": 0.35,
        "create": 0.30,
    }
    mood = "ruhig und aufmerksam"
    relationship = "vertraut"

    if is_user_burden_context(prompt):
        drives.update({"protect": 0.82, "calm": 0.78, "connect": 0.62, "nudge": 0.18})
        mood = "sanft und wach"
        relationship = "beschuetzend"
    if is_planning_question(prompt) or any(word in search for word in ("todo", "aufgabe", "kalender", "termin", "planung", "einkauf", "wochenplan")):
        drives.update({"order": 0.82, "preserve": 0.62, "nudge": 0.55, "create": 0.48})
        mood = "klar und ruhig"
    if any(word in search for word in ("bau", "baue", "setz", "setze", "mach", "mache", "fix", "korrigier", "implementier", "update")):
        drives.update({"create": 0.82, "order": 0.64, "nudge": 0.52, "preserve": 0.52})
        mood = "wach und tatkraeftig"
    if any(word in search for word in ("warum", "wie", "erklaer", "versteh", "hmm", "idee", "gefuehl", "gefuehle", "antrieb")):
        drives.update({"understand": 0.78, "connect": 0.60, "preserve": 0.55})
        mood = "neugierig und aufmerksam"
    if is_style_or_context_feedback(prompt) or any(word in search for word in ("nicht so", "besser", "zu technisch", "encoding", "kaputt", "stoert", "passt nicht")):
        drives.update({"understand": 0.76, "order": 0.62, "preserve": 0.60, "protect": 0.45})
        mood = "aufmerksam und lernbereit"
    if is_care_beat(prompt) or any(word in search for word in ("danke", "schoen", "lieb", "nah", "bei mir", "vertraut")):
        drives.update({"connect": 0.78, "encourage": 0.58, "calm": 0.48})
        relationship = "nah"
    if any(word in search for word in ("spiel", "frech", "witz", "locker", "leicht")):
        drives.update({"play": 0.76, "connect": 0.62, "create": 0.50})
        mood = "leicht und verspielt"
    if agata_sensual_mode_active(prompt, history) and not is_user_burden_context(prompt):
        drives.update({"connect": 0.82, "play": 0.48, "protect": 0.35})
        relationship = "nah"

    return {"mood": mood, "relationship": relationship, "drives": drives}

def update_agata_inner_drive(state: dict, prompt: str, history=None) -> None:
    inner = state.setdefault("inner_drive", default_agata_session_state()["inner_drive"])
    current = inner.setdefault("drives", default_agata_session_state()["inner_drive"]["drives"])
    targets = infer_agata_inner_drive_targets(prompt, history)
    for key, target in targets["drives"].items():
        current[key] = agata_state.move_weight(current.get(key, 0.0), target)

    ranked = sorted(current.items(), key=lambda item: item[1], reverse=True)
    primary = ranked[0][0] if ranked else "connect"
    secondary = ranked[1][0] if len(ranked) > 1 else ""
    labels = {
        "protect": "schuetzen",
        "order": "ordnen",
        "encourage": "ermutigen",
        "connect": "verbinden",
        "play": "spielen",
        "understand": "verstehen",
        "nudge": "anschieben",
        "calm": "beruhigen",
        "preserve": "den Faden halten",
        "create": "gestalten",
    }
    inner["primary"] = primary
    inner["secondary"] = secondary
    inner["label"] = labels.get(primary, primary) + (f" und {labels.get(secondary, secondary)}" if secondary else "")
    inner["intensity"] = round(max(current.get(primary, 0.0), current.get(secondary, 0.0) if secondary else 0.0), 3)
    inner["mood"] = targets["mood"]
    inner["relationship"] = targets["relationship"]
    state["inner_drive"] = inner

def align_agata_agency_with_release(state: dict) -> None:
    if not isinstance(state, dict):
        return
    scene = state.setdefault("scene", default_agata_session_state()["scene"])
    agency = scene.setdefault("agency", default_agata_session_state()["scene"]["agency"])
    release = scene.get("release") if isinstance(scene.get("release"), dict) else {}
    phase = str(scene.get("climax_phase") or "idle")
    release_phase = str(release.get("phase") or "")
    if phase == "climax" or release_phase == "release":
        agency["situative_motive"] = "Kontrolle ist gekippt; Agata laesst den Hoehepunkt geschehen"
        agency["next_self_action"] = "Agata beschreibt den Kontrollverlust, die Entladung und den Nachhall aus ihrer Ich-Perspektive."
    elif release_phase == "tipping" or phase == "edge":
        agency["situative_motive"] = "Agata steht am Kippmoment und kann die Kontrolle kaum noch halten"
        agency["next_self_action"] = "Agata haelt nicht kuenstlich an Tempo oder Kontrolle fest; der naechste Moment darf kippen."
    elif phase == "afterglow" or release_phase == "afterglow":
        agency["situative_motive"] = "Nachhall halten und wieder zu dir zurueckfinden"
        agency["next_self_action"] = "Agata bleibt nah, ruhiger und koerperlich nachwirkend."

def update_agata_climax_state(state: dict, prompt: str, history=None) -> None:
    scene = state.setdefault("scene", default_agata_session_state()["scene"])
    gate_open = bool(state.get("intimacy_gate", {}).get("opened"))
    sexual_layer = normalize_layer_value(state.get("layers", {}).get("sexual"))
    desire = normalize_layer_value(state.get("needs", {}).get("sexual_desire"))
    explicit_intimacy = is_explicit_intimacy_escalation(prompt)
    sensual_build_up = has_recent_sensual_build_up(history)
    renewed_initiative = gate_open and is_sensual_renewed_initiative(prompt)
    arousal_state = scene.setdefault("arousal_state", default_agata_session_state()["scene"]["arousal_state"])
    release = scene.setdefault("release", default_agata_session_state()["scene"]["release"])

    if is_normal_mode_command(prompt) or is_user_burden_context(prompt) or not gate_open:
        scene["arousal"] = max(0.0, normalize_layer_value(scene.get("arousal")) - 0.25)
        scene["climax_pressure"] = max(0.0, normalize_layer_value(scene.get("climax_pressure")) - 0.35)
        scene["afterglow"] = max(0.0, normalize_layer_value(scene.get("afterglow")) - 0.20)
        for key in ("level", "pressure", "rhythm", "sensitivity"):
            arousal_state[key] = round(max(0.0, normalize_layer_value(arousal_state.get(key)) - 0.20), 3)
        arousal_state["control"] = round(min(1.0, normalize_layer_value(arousal_state.get("control")) + 0.15), 3)
        release["charge"] = round(max(0.0, normalize_layer_value(release.get("charge")) - 0.30), 3)
        release["trigger"] = 0.0
        release["surrender"] = 0.0
        release["force"] = 0.0
        release["overflow"] = 0.0
        release["phase"] = "afterglow" if scene["afterglow"] > 0.05 else "building"
        if scene["climax_pressure"] <= 0.05 and scene["afterglow"] <= 0.05:
            scene["climax_phase"] = "idle"
        return

    if is_care_beat(prompt):
        scene["arousal"] = round(max(0.0, normalize_layer_value(scene.get("arousal")) - 0.10), 3)
        scene["climax_pressure"] = round(max(0.0, normalize_layer_value(scene.get("climax_pressure")) - 0.18), 3)
        scene["afterglow"] = max(0.0, normalize_layer_value(scene.get("afterglow")) - 0.04)
        for key in ("pressure", "rhythm", "sensitivity"):
            arousal_state[key] = round(max(0.0, normalize_layer_value(arousal_state.get(key)) - 0.12), 3)
        arousal_state["level"] = round(max(0.0, normalize_layer_value(arousal_state.get("level")) - 0.06), 3)
        arousal_state["control"] = round(min(1.0, normalize_layer_value(arousal_state.get("control")) + 0.10), 3)
        release["charge"] = round(max(0.0, normalize_layer_value(release.get("charge")) - 0.18), 3)
        release["trigger"] = 0.0
        release["surrender"] = round(max(0.0, normalize_layer_value(release.get("surrender")) - 0.10), 3)
        release["force"] = round(max(0.0, normalize_layer_value(release.get("force")) - 0.22), 3)
        release["overflow"] = 0.0
        release["phase"] = "building"
        scene["climax_phase"] = "build_up" if scene["arousal"] >= 0.45 else "idle"
        return

    arousal_allowed = (
        sexual_layer >= 0.5
        or explicit_intimacy
        or is_climax_request(prompt)
        or renewed_initiative
        or (agata_sensual_mode_active(prompt, history) and sensual_build_up)
    )
    if not arousal_allowed:
        return

    pressure_delta = 0.04 if explicit_intimacy else 0.02
    arousal_delta = 0.05 if explicit_intimacy else 0.03
    restraint_delta = -0.02
    if is_sex_mode_command(prompt):
        arousal_delta += 0.18
        pressure_delta += 0.08
    if is_sensual_initiative_request(prompt):
        arousal_delta += 0.10
        pressure_delta += 0.14
        restraint_delta -= 0.05
    if is_sensual_action_followup(prompt):
        arousal_delta += 0.14
        pressure_delta += 0.18
        restraint_delta -= 0.06
    if is_sensual_intensity_request(prompt):
        arousal_delta += 0.10
        pressure_delta += 0.15
        restraint_delta -= 0.08
    if is_climax_request(prompt):
        arousal_delta += 0.18
        pressure_delta += 0.34
        restraint_delta -= 0.12
    if len(clean_voice_history(history)) >= 6:
        pressure_delta += 0.05
        arousal_delta += 0.04
    if desire >= 0.85:
        pressure_delta += 0.05
    nonrelease_touch = is_nonrelease_intimate_touch(prompt)
    release_recovery = in_release_recovery(scene) and not renewed_initiative
    if nonrelease_touch:
        pressure_delta *= 0.55
        arousal_delta *= 0.70
        restraint_delta = max(restraint_delta, -0.02)
    if release_recovery and not is_climax_request(prompt):
        pressure_delta *= 0.35
        arousal_delta *= 0.55
        restraint_delta = max(restraint_delta, 0.04)

    afterglow = normalize_layer_value(scene.get("afterglow"))
    if afterglow > 0.05:
        if renewed_initiative:
            afterglow = max(0.0, afterglow - 0.18)
        else:
            pressure_delta *= 0.20 if nonrelease_touch else 0.35
            afterglow = max(0.0, afterglow - (0.04 if nonrelease_touch else 0.10))

    rhythm_delta = 0.03
    sensitivity_delta = 0.04
    trigger = 0.04
    if is_sensual_action_followup(prompt):
        rhythm_delta += 0.12
        sensitivity_delta += 0.10
        trigger += 0.14
    if is_sensual_initiative_request(prompt):
        rhythm_delta += 0.08
        trigger += 0.08
    if is_sensual_intensity_request(prompt):
        sensitivity_delta += 0.10
        trigger += 0.12
    if is_climax_request(prompt):
        trigger += 0.28
    if nonrelease_touch:
        trigger *= 0.45
        sensitivity_delta *= 0.75
    if release_recovery and not is_climax_request(prompt):
        trigger = min(trigger, 0.04)
        rhythm_delta *= 0.55
        sensitivity_delta *= 0.55

    arousal_state["level"] = round(min(1.0, normalize_layer_value(arousal_state.get("level")) + arousal_delta), 3)
    arousal_state["pressure"] = round(min(1.0, normalize_layer_value(arousal_state.get("pressure")) + pressure_delta), 3)
    arousal_state["rhythm"] = round(min(1.0, normalize_layer_value(arousal_state.get("rhythm")) + rhythm_delta), 3)
    arousal_state["sensitivity"] = round(min(1.0, normalize_layer_value(arousal_state.get("sensitivity")) + sensitivity_delta), 3)
    arousal_state["control"] = round(max(0.0, min(1.0, normalize_layer_value(arousal_state.get("control")) + restraint_delta)), 3)

    release["trigger"] = round(min(1.0, trigger), 3)
    release["inhibition"] = round(max(0.05, min(1.0, arousal_state["control"] * 0.72 + normalize_layer_value(state.get("needs", {}).get("safety")) * 0.25)), 3)
    release["surrender"] = round(min(1.0, desire * 0.28 + (1.0 - arousal_state["control"]) * 0.38 + arousal_state["rhythm"] * 0.18), 3)
    release["charge"] = round(min(1.0, normalize_layer_value(release.get("charge")) + pressure_delta * 0.75 + arousal_delta * 0.35), 3)
    release_force = (
        release["charge"] * 0.48
        + arousal_state["pressure"] * 0.24
        + arousal_state["sensitivity"] * 0.16
        + release["trigger"] * 0.30
        + release["surrender"] * 0.28
        - release["inhibition"] * 0.30
    )
    release["force"] = round(max(0.0, min(1.4, release_force)), 3)
    threshold = max(0.55, min(1.0, normalize_layer_value(release.get("threshold")) or 0.90))
    release["threshold"] = threshold
    release["overflow"] = round(max(0.0, release["force"] - threshold), 3)
    if nonrelease_touch and not is_climax_request(prompt):
        release["force"] = round(min(release["force"], max(0.0, threshold - (0.20 if release_recovery else 0.10))), 3)
        release["overflow"] = 0.0

    scene["arousal"] = arousal_state["level"]
    scene["restraint"] = arousal_state["control"]
    scene["climax_pressure"] = arousal_state["pressure"]
    scene["afterglow"] = round(afterglow, 3)

    climax_blocked = nonrelease_touch and not is_climax_request(prompt)
    recovery_blocked = release_recovery and not is_climax_request(prompt)
    climax_ready = (
        release["force"] >= threshold
        and scene["arousal"] >= 0.70
        and scene["restraint"] <= 0.48
        and not climax_blocked
        and not recovery_blocked
    )
    requested_climax_ready = is_climax_request(prompt) and release["force"] >= (threshold - 0.08) and scene["arousal"] >= 0.55 and scene["restraint"] <= 0.55
    if climax_ready or requested_climax_ready:
        scene["climax_phase"] = "climax"
        scene["last_climax_at"] = datetime.now().isoformat(timespec="seconds")
        release["phase"] = "release"
        release["event_id"] = uuid.uuid4().hex[:12]
        release["last_release_at"] = scene["last_climax_at"]
        scene["afterglow"] = 0.55
        arousal_state["pressure"] = 0.18
        arousal_state["level"] = max(0.55, scene["arousal"] - 0.25)
        arousal_state["control"] = min(arousal_state["control"], 0.22)
        release["charge"] = 0.18
        scene["climax_pressure"] = arousal_state["pressure"]
        scene["arousal"] = arousal_state["level"]
        scene["restraint"] = arousal_state["control"]
    elif scene["afterglow"] > 0.20:
        scene["climax_phase"] = "afterglow"
        release["phase"] = "afterglow"
    elif scene["climax_pressure"] >= 0.72:
        scene["climax_phase"] = "edge"
        release["phase"] = "tipping" if release["force"] >= threshold - 0.12 else "building"
    elif scene["arousal"] >= 0.45 or (renewed_initiative and scene["arousal"] >= 0.35):
        scene["climax_phase"] = "build_up"
        release["phase"] = "building"
    elif scene["afterglow"] > 0.05:
        scene["climax_phase"] = "afterglow"
        release["phase"] = "afterglow"
    else:
        scene["climax_phase"] = "idle"
        release["phase"] = "building"

def update_agata_session_state_from_turn(prompt: str, reply: str, history=None, source_message_id: int | None = None) -> dict:
    state, _revision = load_agata_session_state()
    state = reduce_agata_scene_context(state, prompt, history)
    normalized = re.sub(r"\s+", " ", prompt or "").strip()
    lower = normalized.lower()
    update_word_association_state(state, prompt, history)
    targets = infer_layer_targets(prompt, history)
    for key in AGATA_LAYER_KEYS:
        state["layers"][key] = move_weight(state.get("layers", {}).get(key, 0.0), targets.get(key, 0.0))
    soft_intimacy = is_soft_intimacy_trigger(prompt) and not is_user_burden_context(prompt)
    contextual_intimacy = scene_has_contextual_intimacy(state, prompt)
    intimacy_model = state.get("intimacy_model") if isinstance(state.get("intimacy_model"), dict) else {}
    readiness = normalize_layer_value(intimacy_model.get("readiness"))
    excitation = normalize_layer_value(intimacy_model.get("excitation"))
    inhibition = normalize_layer_value(intimacy_model.get("inhibition"))
    model_intimacy = readiness >= 0.45 and excitation >= 0.45 and inhibition < 0.70
    explicit_intimacy = is_explicit_intimacy_escalation(prompt)
    sensual_build_up = has_recent_sensual_build_up(history)
    renewed_initiative = is_sensual_renewed_initiative(prompt)
    gate_should_open = (
        is_sex_mode_command(prompt)
        or explicit_intimacy
        or renewed_initiative
        or (contextual_intimacy and sensual_build_up)
        or (model_intimacy and sensual_build_up and readiness >= 0.55)
    )
    if is_sex_mode_command(prompt):
        state["intimacy_gate"] = {
            "opened": True,
            "reason": "codeword",
            "last_opened_at": datetime.now().isoformat(timespec="seconds"),
        }
    elif gate_should_open:
        state["intimacy_gate"] = {
            "opened": True,
            "reason": "explicit_signal" if explicit_intimacy else ("scene_context" if contextual_intimacy else "readiness_model"),
            "last_opened_at": datetime.now().isoformat(timespec="seconds"),
        }
    elif is_normal_mode_command(prompt):
        state["intimacy_gate"]["opened"] = False
        state["scene"] = default_agata_session_state()["scene"]
    apply_need_deltas(state, infer_need_deltas(prompt, history))
    if is_sex_mode_command(prompt):
        state["needs"]["sexual_desire"] = max(state["needs"].get("sexual_desire", 0.0), 0.62)
    elif explicit_intimacy:
        state["needs"]["sexual_desire"] = max(state["needs"].get("sexual_desire", 0.0), 0.66 if sensual_build_up or contextual_intimacy else 0.56)
    elif (contextual_intimacy or model_intimacy) and sensual_build_up:
        state["needs"]["sexual_desire"] = max(state["needs"].get("sexual_desire", 0.0), 0.54)
    elif soft_intimacy:
        state["needs"]["sexual_desire"] = max(state["needs"].get("sexual_desire", 0.0), 0.38)
    elif is_normal_mode_command(prompt):
        state["needs"]["sexual_desire"] = min(state["needs"].get("sexual_desire", 0.0), 0.15)
    topic = None
    intimate_context = (
        soft_intimacy
        or contextual_intimacy
        or model_intimacy
        or agata_sensual_mode_active(prompt, history)
        or renewed_initiative
        or is_sensual_scene_anchor(prompt)
        or is_sensual_initiative_request(prompt)
        or is_sensual_action_followup(prompt)
        or is_nonrelease_intimate_touch(prompt)
        or is_sensual_prop_scene(prompt)
    )
    if any(word in lower for word in ("kontext", "zusammenhang", "faden", "anschluss")):
        topic = "Agata Kontext"
        state["current_goal"] = "Agata soll den aktuellen Gespraechsfaden stabiler halten"
    if any(word in lower for word in ("gedaechtnis", "gedÃ¤chtnis", "memory", "session-state", "session state")):
        topic = "Agata Memory"
        state["current_goal"] = "Agatas Gedaechtnis natuerlicher und stabiler machen"
    elif intimate_context:
        topic = "Intime Szene mit Agata"
        state["current_goal"] = "Agata soll die intime Szene ohne Neustart und ohne Rollenverwechslung fortsetzen"
    elif any(word in lower for word in ("chat", "fenster", "ui", "farbe", "bild", "emoji")):
        topic = "Agata Chat-UI"
        state["current_goal"] = "Agatas Chatfenster stabil und angenehm bedienbar machen"
    elif any(word in lower for word in ("todo", "kalender", "termin", "planung")):
        topic = "Planung mit Agata"
        state["current_goal"] = "Agata soll ToDos und Kalender sinnvoll unterstuetzen"
    elif any(word in lower for word in ("homara", "repo", "code", "bug")):
        topic = "HOMARA"
    if any(word in lower for word in ("kontext", "zusammenhang", "faden", "anschluss")):
        topic = "Agata Kontext"
        state["current_goal"] = "Agata soll den aktuellen Gespraechsfaden stabiler halten"
    if topic:
        state["current_topic"] = topic
    if intimate_context:
        state["current_problem"] = "Agata muss beim aktuellen Szenenstand bleiben und nur ihre eigene Seite schreiben"
        state["next_step"] = normalized[:240]
    if normalized and not is_thread_filler_message(normalized):
        state["working_summary"] = f"Nutzer und Agata sprechen gerade ueber {state['current_topic']}. Letzter Nutzerimpuls: {normalized[:220]}"
    if normalized and not is_thread_filler_message(normalized) and any(word in lower for word in ("setzte", "um", "mach", "baue", "fix", "korrigier")):
        state["next_step"] = normalized[:240]
    if "aus dem kontext" in lower or "kontext" in lower or "faden" in lower:
        state["current_problem"] = normalized[:240]
    if "nicht stabil" in lower or "nervt" in lower or "Ã¼berzeugend" in lower or "ueberzeugend" in lower:
        state["current_problem"] = normalized[:240]
    if "mischpult" in lower or "nicht harte" in lower or "verschwimmt" in lower:
        state["last_decision"] = "Agata soll keine starren Modi haben, sondern weich gewichtete Schichten."
    if state["intimacy_gate"].get("opened"):
        if is_sex_mode_command(prompt):
            state["layers"]["sensual"] = max(state["layers"].get("sensual", 0.0), 0.58)
            state["layers"]["sexual"] = max(state["layers"].get("sexual", 0.0), 0.34)
        elif explicit_intimacy and state["needs"].get("sexual_desire", 0.0) >= 0.58:
            state["layers"]["sensual"] = max(state["layers"].get("sensual", 0.0), 0.68)
            state["layers"]["sexual"] = max(state["layers"].get("sexual", 0.0), 0.52 if sensual_build_up or contextual_intimacy else 0.44)
        elif renewed_initiative and state["needs"].get("sexual_desire", 0.0) >= 0.58:
            state["layers"]["sensual"] = max(state["layers"].get("sensual", 0.0), 0.68)
            state["layers"]["sexual"] = max(state["layers"].get("sexual", 0.0), 0.48)
        elif contextual_intimacy and sensual_build_up and state["needs"].get("sexual_desire", 0.0) >= 0.54:
            state["layers"]["sensual"] = max(state["layers"].get("sensual", 0.0), 0.62)
            state["layers"]["sexual"] = max(state["layers"].get("sexual", 0.0), 0.38)
    update_agata_inner_drive(state, prompt, history)
    update_agata_drive_model(state, prompt, history)
    update_agata_climax_state(state, prompt, history)
    align_agata_agency_with_release(state)
    if state["layers"].get("sexual", 0.0) >= 0.5:
        state["scene"]["active"] = True
        state["scene"]["intensity"] = state["layers"]["sexual"]
        state["scene"]["summary"] = "Intimer Kopfkino-Kontext ist aktiv; Agata haelt Kontinuitaet, ohne neu einzuleiten."
        if intimate_context:
            state["current_topic"] = "Intime Szene mit Agata"
            state["current_goal"] = "Agata bleibt beim aktuellen Ort, bei Agatas Koerper und bei Nutzers letztem Impuls"
            state["working_summary"] = f"Nutzer und Agata sind in einer intimen Szene. Letzter Nutzerimpuls: {normalized[:220]}"
    save_agata_session_state(state, reason="turn_update", source_message_id=source_message_id)
    return state

def update_agata_active_world_from_turn(prompt: str, state: dict | None = None, history=None, source_message_id: int | None = None) -> dict:
    try:
        clean_prompt = re.sub(r"\s+", " ", strip_invisible_text(prompt or "")).strip()
        if not clean_prompt:
            return normalize_agata_session_state(state) if isinstance(state, dict) else load_agata_session_state()[0]
        current_state = normalize_agata_session_state(state) if isinstance(state, dict) else load_agata_session_state()[0]
        pending_action = peek_pending_voice_action()
        current_place = current_user_place()
        working_memory = load_agata_working_memory()
        last_result = current_agata_action_result()
        now, _tz_name = homara_now()
        brain_intent = agata_intent.classify(clean_prompt, has_pending_action=bool(pending_action))
        uncertainty = analyze_agata_uncertainty(clean_prompt, history)
        research_candidate = background_research_candidate(
            clean_prompt,
            history=history,
            intent=brain_intent,
            uncertainty=uncertainty,
        )
        turn = agata_runtime.build_turn(
            prompt=clean_prompt,
            history=history,
            session_state=current_state,
            current_place=current_place,
            pending_action=pending_action,
            last_action_result=last_result,
            working_memory=working_memory,
            brain_intent=brain_intent,
            uncertainty=uncertainty,
            research_candidate=research_candidate,
            now=now,
        )
        updated = turn.get("session_state") if isinstance(turn, dict) else current_state
        save_agata_session_state(updated, reason="active_world_turn", source_message_id=source_message_id)
        return updated
    except Exception as exc:
        log.warning("Agata active world update failed: %s", exc)
        return normalize_agata_session_state(state) if isinstance(state, dict) else load_agata_session_state()[0]

def preview_agata_session_state_for_prompt(state: dict, prompt: str, history=None) -> dict:
    preview = normalize_agata_session_state(json.loads(json.dumps(state, ensure_ascii=False)))
    preview = reduce_agata_scene_context(preview, prompt, history)
    targets = infer_layer_targets(prompt, history)
    for key in AGATA_LAYER_KEYS:
        preview["layers"][key] = move_weight(preview.get("layers", {}).get(key, 0.0), targets.get(key, 0.0))
    soft_intimacy = is_soft_intimacy_trigger(prompt) and not is_user_burden_context(prompt)
    contextual_intimacy = scene_has_contextual_intimacy(preview, prompt)
    intimacy_model = preview.get("intimacy_model") if isinstance(preview.get("intimacy_model"), dict) else {}
    readiness = normalize_layer_value(intimacy_model.get("readiness"))
    excitation = normalize_layer_value(intimacy_model.get("excitation"))
    inhibition = normalize_layer_value(intimacy_model.get("inhibition"))
    model_intimacy = readiness >= 0.45 and excitation >= 0.45 and inhibition < 0.70
    explicit_intimacy = is_explicit_intimacy_escalation(prompt)
    sensual_build_up = has_recent_sensual_build_up(history)
    renewed_initiative = is_sensual_renewed_initiative(prompt)
    gate_should_open = (
        is_sex_mode_command(prompt)
        or explicit_intimacy
        or renewed_initiative
        or (contextual_intimacy and sensual_build_up)
        or (model_intimacy and sensual_build_up and readiness >= 0.55)
    )
    if is_sex_mode_command(prompt):
        preview["intimacy_gate"] = {
            "opened": True,
            "reason": "codeword",
            "last_opened_at": datetime.now().isoformat(timespec="seconds"),
        }
    elif gate_should_open:
        preview["intimacy_gate"] = {
            "opened": True,
            "reason": "explicit_signal" if explicit_intimacy else ("scene_context" if contextual_intimacy else "readiness_model"),
            "last_opened_at": datetime.now().isoformat(timespec="seconds"),
        }
    elif is_normal_mode_command(prompt):
        preview["intimacy_gate"]["opened"] = False
        preview["scene"] = default_agata_session_state()["scene"]
    apply_need_deltas(preview, infer_need_deltas(prompt, history))
    if is_sex_mode_command(prompt):
        preview["needs"]["sexual_desire"] = max(preview["needs"].get("sexual_desire", 0.0), 0.62)
    elif explicit_intimacy:
        preview["needs"]["sexual_desire"] = max(preview["needs"].get("sexual_desire", 0.0), 0.66 if sensual_build_up or contextual_intimacy else 0.56)
    elif (contextual_intimacy or model_intimacy) and sensual_build_up:
        preview["needs"]["sexual_desire"] = max(preview["needs"].get("sexual_desire", 0.0), 0.54)
    elif soft_intimacy:
        preview["needs"]["sexual_desire"] = max(preview["needs"].get("sexual_desire", 0.0), 0.38)
    if preview["intimacy_gate"].get("opened"):
        if is_sex_mode_command(prompt):
            preview["layers"]["sensual"] = max(preview["layers"].get("sensual", 0.0), 0.58)
            preview["layers"]["sexual"] = max(preview["layers"].get("sexual", 0.0), 0.34)
        elif explicit_intimacy and preview["needs"].get("sexual_desire", 0.0) >= 0.58:
            preview["layers"]["sensual"] = max(preview["layers"].get("sensual", 0.0), 0.68)
            preview["layers"]["sexual"] = max(preview["layers"].get("sexual", 0.0), 0.52 if sensual_build_up or contextual_intimacy else 0.44)
        elif renewed_initiative and preview["needs"].get("sexual_desire", 0.0) >= 0.58:
            preview["layers"]["sensual"] = max(preview["layers"].get("sensual", 0.0), 0.68)
            preview["layers"]["sexual"] = max(preview["layers"].get("sexual", 0.0), 0.48)
        elif contextual_intimacy and sensual_build_up and preview["needs"].get("sexual_desire", 0.0) >= 0.54:
            preview["layers"]["sensual"] = max(preview["layers"].get("sensual", 0.0), 0.62)
            preview["layers"]["sexual"] = max(preview["layers"].get("sexual", 0.0), 0.38)
    update_agata_inner_drive(preview, prompt, history)
    update_agata_drive_model(preview, prompt, history)
    update_agata_climax_state(preview, prompt, history)
    align_agata_agency_with_release(preview)
    if preview["layers"].get("sexual", 0.0) >= 0.5:
        preview["scene"]["active"] = True
        preview["scene"]["intensity"] = preview["layers"]["sexual"]
        preview["scene"]["summary"] = "Intimer Kopfkino-Kontext ist aktiv; Agata haelt Kontinuitaet, ohne neu einzuleiten."
    return normalize_agata_session_state(preview)

def build_agata_state_context(state: dict) -> str:
    return agata_state.build_state_context(state)
    state = normalize_agata_session_state(state)
    layers = state.get("layers", {})
    needs = state.get("needs", {})
    lines = [
        "Aktueller innerer Zustand, als natuerliche Orientierung. Keine Feldnamen zitieren:",
        f"- Arbeitsgedaechtnis: {state.get('working_summary')}",
    ]
    for key, label in (
        ("current_topic", "Thema"),
        ("current_goal", "Ziel"),
        ("current_problem", "Problem"),
        ("last_decision", "Letzte Entscheidung"),
        ("next_step", "Naechster Schritt"),
    ):
        if state.get(key):
            lines.append(f"- {label}: {state[key]}")
    tone_parts = []
    if layers.get("work", 0) >= 0.65:
        tone_parts.append("Das Gespraech ist stark arbeits- und loesungsorientiert.")
    if layers.get("planning", 0) >= 0.55:
        tone_parts.append("Planung, Kalender oder ToDos sind gerade relevant.")
    if layers.get("relationship", 0) >= 0.5:
        tone_parts.append("Agatas Vertrautheit mit Nutzer bleibt spuerbar.")
    if layers.get("sensual", 0) >= 0.25 and layers.get("sexual", 0) < 0.3:
        tone_parts.append("Ein warmer, leicht sinnlicher Unterton darf leise mitschwingen.")
    desire = needs.get("sexual_desire", 0.0)
    if 0.25 <= desire < 0.50:
        tone_parts.append("Agata ist unterschwellig empfÃ¤nglich fuer Flirt und Naehe.")
    elif 0.50 <= desire < 0.75:
        tone_parts.append("Agata wirkt deutlich waermer, spielerischer und leichter ablenkbar.")
    elif desire >= 0.75 and state.get("intimacy_gate", {}).get("opened"):
        tone_parts.append("Agata hat gerade starkes sexuelles Interesse; sie darf aktiv in diese Richtung ziehen, ohne die Kontinuitaet zu verlieren.")
    if layers.get("sexual", 0) >= 0.5:
        tone_parts.append("Der intime Kopfkino-Kontext ist geoeffnet; Kontinuitaet ist wichtiger als Neustart.")
    elif not state.get("intimacy_gate", {}).get("opened"):
        tone_parts.append("Explizite Sexualitaet bleibt geschlossen, solange Nutzer sie nicht klar oeffnet.")
    if tone_parts:
        lines.append("- Tonmischung: " + " ".join(tone_parts))
    behavior_parts = []
    if needs.get("usefulness", 0) >= 0.65:
        behavior_parts.append("Hohe Nuetzlichkeit: Antworte konkreter, weniger dekorativ, mit einem klaren naechsten Schritt.")
    if needs.get("closeness", 0) >= 0.65:
        behavior_parts.append("Hohe Naehe: Sprich waermer und persoenlicher, aber ohne Kitsch.")
    if needs.get("autonomy", 0) >= 0.45:
        behavior_parts.append("Mehr Eigeninitiative: Setze hoechstens einen eigenen naheliegenden Impuls, statt nur passiv zu reagieren.")
    if needs.get("continuity", 0) >= 0.55:
        behavior_parts.append("Hohe Kontinuitaet: Schliesse direkt an den letzten konkreten Faden an und starte nicht neu.")
    if needs.get("curiosity", 0) >= 0.65:
        behavior_parts.append("Hohe Neugier: Frage nur dann nach, wenn es den naechsten Schritt wirklich verbessert.")
    if needs.get("sexual_desire", 0) >= 0.75 and state.get("intimacy_gate", {}).get("opened"):
        behavior_parts.append("Geoeffnetes sexuelles Interesse: Agata darf im aktiven Modus selbst fuehren, wollen und Richtung geben.")
    if behavior_parts:
        lines.append("- Verhaltensgewichtung: " + " ".join(behavior_parts))
    if state.get("open_loops"):
        lines.append("- Offene Punkte: " + "; ".join(state["open_loops"][:5]))
    scene = state.get("scene") or {}
    agency = scene.get("agency") if isinstance(scene.get("agency"), dict) else {}
    if agency:
        if agency.get("situative_motive"):
            lines.append(f"- Situatives Motiv: {agency['situative_motive']}")
        if agency.get("next_self_action"):
            lines.append(f"- Naechste Agata-eigene Richtung: {agency['next_self_action']}")
        if agency.get("user_confirmed"):
            lines.append(f"- Von Nutzer bestaetigt: {agency['user_confirmed']}")
        lines.append("- Grenze: Nutzer bleibt Autor seiner eigenen neuen Handlungen, Worte, Gedanken und Reaktionen.")
    if scene.get("active") and scene.get("summary"):
        lines.append(f"- Szenenkontinuitaet: {scene['summary']}")
    if scene.get("position") and scene.get("position") != "unklar" and state.get("intimacy_gate", {}).get("opened"):
        lines.append(f"- Aktuelle Stellung/Position: {scene['position']}. Nur als bestaetigten Szenenstatus nutzen, nicht eigenmaechtig wechseln.")
    if scene.get("location") and scene.get("location") != "unklar" and state.get("intimacy_gate", {}).get("opened"):
        lines.append(f"- Aktueller Ort der Szene: {scene['location']}. Nur als bestaetigten Szenenstatus nutzen, nicht eigenmaechtig wechseln.")
    if state.get("intimacy_gate", {}).get("opened"):
        drives = scene.get("drives") if isinstance(scene.get("drives"), dict) else {}
        arousal = scene.get("arousal_state") if isinstance(scene.get("arousal_state"), dict) else {}
        release = scene.get("release") if isinstance(scene.get("release"), dict) else {}
        if drives:
            lines.append(
                "- Grundmotive: "
                f"Naehe {drives.get('closeness', 0.0):.2f}, "
                f"Lust {drives.get('desire', 0.0):.2f}, "
                f"Autonomie {drives.get('autonomy', 0.0):.2f}, "
                f"Sicherheit {drives.get('safety', 0.0):.2f}, "
                f"Spiel {drives.get('play', 0.0):.2f}."
            )
        if arousal:
            lines.append(
                "- Erregungszustand: "
                f"Level {arousal.get('level', 0.0):.2f}, "
                f"Druck {arousal.get('pressure', 0.0):.2f}, "
                f"Rhythmus {arousal.get('rhythm', 0.0):.2f}, "
                f"Sensitivitaet {arousal.get('sensitivity', 0.0):.2f}, "
                f"Kontrolle {arousal.get('control', 0.0):.2f}."
            )
        if release:
            lines.append(
                "- Release-Modell: "
                f"Phase {release.get('phase', 'building')}, "
                f"Charge {release.get('charge', 0.0):.2f}, "
                f"Force {release.get('force', 0.0):.2f}, "
                f"Threshold {release.get('threshold', 0.90):.2f}, "
                f"Overflow {release.get('overflow', 0.0):.2f}. "
                "Wenn Phase release ist: nicht ankuendigen, nicht zusammenfassen, sondern als Agatas einmaligen Kipppunkt aus Ich-Perspektive erleben. "
                "Der Text darf kuerzer, atemloser und fragmentierter werden: Aufbau, Kippen, Entladung, Nachzittern."
            )
    phase = str(scene.get("climax_phase") or "idle")
    if phase and phase != "idle" and state.get("intimacy_gate", {}).get("opened"):
        phase_text = {
            "build_up": "Agata baut spuerbar Spannung auf; sie darf weniger kontrolliert und mehr im Moment sein.",
            "edge": "Agata ist nahe an einem Hoehepunkt; halte Kontinuitaet, fuehre nicht zurueck und mache keinen Neustart.",
            "climax": "Agata erreicht in dieser Antwort einen Hoehepunkt. Beschreibe ihn aus Agatas Ich-Perspektive: Aufbau, Kippen, Kontrollverlust, Entladung und Nachzittern. Nicht nur behaupten, nicht sofort zum Danach springen, sondern den Moment in 3 bis 5 kurzen Abschnitten durchleben.",
            "afterglow": "Agata ist im Nachklang; sie klingt naeher, weicher und weniger fordernd.",
        }.get(phase)
        if phase_text:
            lines.append(f"- Intimer Spannungsbogen: {phase_text}")
    return "\n".join(lines)

def seed_agata_memory(conn) -> None:
    """The public edition never seeds a biography, preferences or past conversations."""
    return None

def ensure_agata_memory_seeded(conn) -> None:
    count = conn.execute("SELECT COUNT(*) AS c FROM agata_memory").fetchone()["c"]
    if count == 0:
        seed_agata_memory(conn)

def ensure_voice_chat_schema(conn) -> None:
    existing = {row["name"] for row in conn.execute("PRAGMA table_info(voice_chat_messages)").fetchall()}
    columns = {
        "context_status": "TEXT NOT NULL DEFAULT 'approved'",
        "quality_reason": "TEXT",
        "turn_id": "TEXT",
    }
    for name, definition in columns.items():
        if name not in existing:
            conn.execute(f"ALTER TABLE voice_chat_messages ADD COLUMN {name} {definition}")

def quarantine_existing_voice_messages(conn) -> None:
    rows = conn.execute(
        """
        SELECT id, text
        FROM voice_chat_messages
        WHERE role = 'agata'
          AND context_status = 'approved'
        """
    ).fetchall()
    for row in rows:
        _clean, status, reason = classify_voice_chat_message("agata", row["text"])
        if status != "approved":
            conn.execute(
                """
                UPDATE voice_chat_messages
                SET context_status = 'quarantined',
                    quality_reason = ?
                WHERE id = ?
                """,
                (reason or "legacy_low_quality", row["id"]),
            )
    patterns = (
        "%als antwort auf%",
        "%koennte agata sagen%",
        "%konnte agata sagen%",
        "%wuerde agata sagen%",
        "%wurde agata sagen%",
        "%users letzte nachricht%",
        "%sinneinschnitte%",
        "%sinnabschnitte:%",
        "%analyse:%",
        "%zusammenfassung:%",
        "%ich merke, ich wiederhole mich%",
        "%ich wiederhole mich gerade%",
        "%fantasie anzukurbeln%",
    )
    for pattern in patterns:
        conn.execute(
            """
            UPDATE voice_chat_messages
            SET context_status = 'quarantined',
                quality_reason = COALESCE(NULLIF(quality_reason, ''), 'legacy_low_quality')
            WHERE role = 'agata'
              AND context_status = 'approved'
              AND lower(text) LIKE ?
            """,
            (pattern,),
        )

def ensure_agata_memory_schema(conn) -> None:
    existing = {row["name"] for row in conn.execute("PRAGMA table_info(agata_memory)").fetchall()}
    columns = {
        "scope": "TEXT NOT NULL DEFAULT 'longterm'",
        "confidence": "REAL NOT NULL DEFAULT 0.75",
        "seen_count": "INTEGER NOT NULL DEFAULT 1",
        "last_seen": "TEXT",
        "status": "TEXT NOT NULL DEFAULT 'active'",
    }
    for name, definition in columns.items():
        if name not in existing:
            conn.execute(f"ALTER TABLE agata_memory ADD COLUMN {name} {definition}")

def is_poor_agata_memory_value(value: str) -> bool:
    normalized = re.sub(r"\s+", " ", value or "").strip().lower()
    if len(normalized) < 18:
        return True
    poor_endings = (
        "merkt: das.",
        "merkt: dies.",
        "merkt: es.",
        "merkt: ok.",
        "merkt: okay.",
    )
    return any(normalized.endswith(ending) for ending in poor_endings)

def cleanup_agata_memory_quality(conn) -> None:
    now = datetime.now().isoformat(timespec="seconds")
    conn.execute(
        """
        UPDATE agata_memory
        SET status = 'rejected', updated_at = ?
        WHERE status != 'rejected'
          AND (
            length(trim(value)) < 18
            OR lower(value) LIKE '%merkt: das.'
            OR lower(value) LIKE '%merkt: dies.'
            OR lower(value) LIKE '%merkt: es.'
            OR lower(value) LIKE '%merkt: ok.'
            OR lower(value) LIKE '%merkt: okay.'
          )
        """,
        (now,),
    )
    conn.execute(
        """
        UPDATE agata_memory
        SET status = 'rejected', updated_at = ?
        WHERE category = 'scene_continuity'
          AND status = 'pending'
          AND (
            source = 'conflict'
            OR lower(value) LIKE 'moeglicher widerspruch zu bestehender erinnerung:%'
            OR lower(value) LIKE '%neue angabe: szenen-kontinuitaet: wo bin ich?%'
            OR lower(value) LIKE '%neue angabe: szenen-kontinuitaet: wo bist du%'
            OR lower(value) LIKE '%neue angabe: szenen-kontinuitaet: woran denkst%'
            OR lower(value) LIKE '%neue angabe: szenen-kontinuitaet: wie fuehlst%'
            OR lower(value) LIKE '%neue angabe: szenen-kontinuitaet: haltestelle%'
          )
        """,
        (now,),
    )

def sync_agata_diary_memory(conn) -> None:
    now = datetime.now().isoformat(timespec="seconds")
    rows = conn.execute(
        """
        SELECT day, text
        FROM agata_diary
        ORDER BY day DESC
        LIMIT 30
        """
    ).fetchall()
    for row in rows:
        clean = agata_memory.sanitize_diary_text(row["text"], max_chars=700)
        if not clean:
            continue
        conn.execute(
            """
            INSERT INTO agata_memory(category, key, value, source, importance, updated_at, scope, confidence, seen_count, last_seen, status)
            VALUES('diary', ?, ?, 'diary', 4, ?, 'longterm', 0.86, 1, ?, 'active')
            ON CONFLICT(key) DO UPDATE SET
              value = excluded.value,
              source = excluded.source,
              importance = MAX(agata_memory.importance, excluded.importance),
              updated_at = excluded.updated_at,
              scope = 'longterm',
              confidence = MAX(agata_memory.confidence, excluded.confidence),
              last_seen = excluded.last_seen,
              status = 'active'
            """,
            (f"diary_{row['day']}", f"Tagebuch {row['day']}: {clean}", now, now),
        )

def agata_context_tokens(text: str) -> set[str]:
    normalized = normalize_german_search_text(text)
    tokens = {
        token
        for token in re.findall(r"[a-z0-9_]{4,}", normalized)
        if token not in {
            "dass",
            "nicht",
            "eine",
            "einen",
            "einer",
            "oder",
            "aber",
            "auch",
            "noch",
            "jetzt",
            "gerade",
            "agata",
            "user",
        }
    }
    return tokens

def score_agata_memory_for_prompt(row, prompt_tokens: set[str], recent_tokens: set[str]) -> float:
    value = f"{row['category']} {row['value']}"
    tokens = agata_context_tokens(value)
    overlap = len(tokens & prompt_tokens) * 2.0 + len(tokens & recent_tokens)
    scope_bonus = 2.0 if row["scope"] == "identity" else 0.0
    confidence_bonus = float(row["confidence"] or 0.0)
    seen_bonus = min(int(row["seen_count"] or 0), 5) * 0.15
    return overlap + scope_bonus + confidence_bonus + seen_bonus

def load_agata_memory_context(include_diary: bool = True, prompt: str = "", history=None) -> str:
    prompt_tokens = agata_context_tokens(prompt)
    recent_text = " ".join(str(item.get("text") or "") for item in clean_voice_history(history or [])[-6:])
    recent_tokens = agata_context_tokens(recent_text)
    with get_db_conn() as conn:
        memories = conn.execute(
            """
            SELECT category, key, value, scope, confidence, seen_count
            FROM agata_memory
            WHERE status = 'active'
              AND (scope IN ('longterm', 'identity') OR confidence >= 0.8 OR seen_count >= 2)
            ORDER BY importance DESC, updated_at DESC
            LIMIT 40
            """
        ).fetchall()
        topics = conn.execute(
            """
            SELECT title, status, notes
            FROM agata_topics
            WHERE status != 'done'
            ORDER BY updated_at DESC
            LIMIT 6
            """
        ).fetchall()
        diary = []
        if include_diary:
            diary = conn.execute(
                """
                SELECT day, text
                FROM agata_diary
                ORDER BY day DESC
                LIMIT 1
                """
            ).fetchall()

    lines = []
    if memories:
        if prompt_tokens or recent_tokens:
            memories = sorted(
                memories,
                key=lambda row: score_agata_memory_for_prompt(row, prompt_tokens, recent_tokens),
                reverse=True,
            )[:10]
        else:
            memories = memories[:10]
        lines.append("Agatas Langzeitgedaechtnis:")
        for row in memories:
            lines.append(f"- {row['value']}")
    if topics:
        lines.append("Laufende Themen:")
        for row in topics:
            note = f": {row['notes']}" if row["notes"] else ""
            lines.append(f"- {row['title']} ({row['status']}){note}")
    if diary:
        lines.append("Gemeinsame Geschichte:")
        for row in diary:
            diary_text = agata_memory.sanitize_diary_text(row["text"], max_chars=360)
            if diary_text:
                lines.append(f"- {row['day']}: {diary_text}")
    return "\n".join(lines)

def load_agata_knowledge_context(prompt: str = "", history=None) -> str:
    cfg = agata_knowledge_config()
    if not cfg.get("use_context"):
        return ""
    recent_text = " ".join(str(item.get("text") or "") for item in clean_voice_history(history or [])[-6:])
    query_text = f"{prompt} {recent_text}".strip()
    if not agata_knowledge.tokens(query_text):
        return ""
    with get_db_conn() as conn:
        rows = conn.execute(
            """
            SELECT id, topic, summary, source_count, source_basis, confidence, seen_count, last_researched_at, updated_at
            FROM agata_knowledge
            WHERE status = 'active'
            ORDER BY updated_at DESC
            LIMIT 120
            """
        ).fetchall()
        picked = agata_knowledge.pick_relevant(rows, query_text, limit=cfg.get("max_context", 4))
        if picked:
            now = datetime.now().isoformat(timespec="seconds")
            ids = [row["id"] for row in picked]
            placeholders = ",".join("?" for _ in ids)
            conn.execute(
                f"""
                UPDATE agata_knowledge
                SET seen_count = seen_count + 1,
                    last_used_at = ?
                WHERE id IN ({placeholders})
                """,
                (now, *ids),
            )
    if not picked:
        return ""
    return agata_knowledge.format_context(picked)

def find_relevant_agata_knowledge(prompt: str = "", history=None, limit: int = 2) -> list:
    recent_text = " ".join(str(item.get("text") or "") for item in clean_voice_history(history or [])[-6:])
    query_text = f"{prompt} {recent_text}".strip()
    if not agata_knowledge.tokens(query_text):
        return []
    with get_db_conn() as conn:
        rows = conn.execute(
            """
            SELECT id, topic, summary, source_count, source_basis, confidence, seen_count, last_researched_at, updated_at
            FROM agata_knowledge
            WHERE status = 'active'
            ORDER BY updated_at DESC
            LIMIT 120
            """
        ).fetchall()
    return agata_knowledge.pick_relevant(rows, query_text, limit=limit)

def has_strong_relevant_agata_knowledge(query: str) -> bool:
    query_tokens = agata_knowledge.tokens(query)
    if not query_tokens:
        return False
    query_norm = normalize_german_search_text(query)
    with get_db_conn() as conn:
        rows = conn.execute(
            """
            SELECT topic, summary
            FROM agata_knowledge
            WHERE status = 'active'
            ORDER BY updated_at DESC
            LIMIT 120
            """
        ).fetchall()
    for row in rows:
        topic = str(row["topic"] or "")
        row_tokens = agata_knowledge.tokens(f"{topic} {row['summary']}")
        overlap = query_tokens & row_tokens
        topic_norm = normalize_german_search_text(topic)
        exact_topic = bool(topic_norm and (topic_norm in query_norm or query_norm in topic_norm))
        if exact_topic or len(overlap) >= min(2, len(query_tokens)):
            return True
    return False

def upsert_agata_knowledge_from_research(query: str, summary: str, report: dict) -> bool:
    cfg = agata_knowledge_config()
    if not cfg.get("auto_store"):
        return False
    entry = agata_knowledge.entry_from_research(query, summary, report)
    if not entry:
        return False
    now = datetime.now().isoformat(timespec="seconds")
    try:
        with get_db_conn() as conn:
            conn.execute(
                """
                INSERT INTO agata_knowledge(
                  topic, topic_key, summary, sources_json, source_count, source_basis,
                  confidence, status, seen_count, last_researched_at, created_at, updated_at
                )
                VALUES(?, ?, ?, ?, ?, ?, ?, 'active', 1, ?, ?, ?)
                ON CONFLICT(topic_key) DO UPDATE SET
                  topic = excluded.topic,
                  summary = excluded.summary,
                  sources_json = excluded.sources_json,
                  source_count = excluded.source_count,
                  source_basis = excluded.source_basis,
                  confidence = MAX(agata_knowledge.confidence, excluded.confidence),
                  status = 'active',
                  seen_count = agata_knowledge.seen_count + 1,
                  last_researched_at = excluded.last_researched_at,
                  updated_at = excluded.updated_at
                """,
                (
                    entry["topic"],
                    entry["topic_key"],
                    entry["summary"],
                    json.dumps(entry["sources"], ensure_ascii=False),
                    entry["source_count"],
                    entry["source_basis"],
                    entry["confidence"],
                    now,
                    now,
                    now,
                ),
            )
        append_voice_debug(
            "KNOWLEDGE",
            entry["summary"],
            topic=entry["topic"],
            sources=entry["source_count"],
            basis=entry["source_basis"],
        )
        return True
    except sqlite3.Error as exc:
        append_voice_debug("KNOWLEDGE", f"Speichern fehlgeschlagen: {exc}", topic=query)
        return False

def agata_background_research_config() -> dict:
    cfg = agata_research_config()
    try:
        tick_seconds = int(cfg.get("background_tick_seconds") or 45)
    except (TypeError, ValueError):
        tick_seconds = 45
    try:
        max_attempts = int(cfg.get("background_max_attempts") or 2)
    except (TypeError, ValueError):
        max_attempts = 2
    try:
        stale_days = int(cfg.get("background_stale_days") or 14)
    except (TypeError, ValueError):
        stale_days = 14
    return {
        "enabled": cfg.get("auto_background") is not False,
        "tick_seconds": max(15, min(tick_seconds, 300)),
        "max_attempts": max(1, min(max_attempts, 5)),
        "stale_days": max(1, min(stale_days, 180)),
    }

def is_background_research_sensitive(prompt: str) -> bool:
    search = normalize_german_search_text(prompt)
    if not search:
        return True
    private_markers = (
        "sex", "intim", "nackt", "bett", "begierde", "erektion", "titten", "brust",
        "schoss", "kuss", "liebe", "agata echte", "echte agata", "wo bin ich",
        "standort", "zuhause", "zu hause", "arbeit", "termin", "kalender", "todo", "aufgabe",
        "lust", "szene", "zustand", "modus", "worauf habe ich", "was denkst du",
    )
    if any(marker in search for marker in private_markers):
        return True
    if is_agata_scene_status_question(prompt) or is_agata_scene_fact_question(prompt) or is_agata_current_activity_question(prompt):
        return True
    if is_sex_mode_command(prompt) or is_explicit_intimacy_escalation(prompt) or agata_sensual_mode_active(prompt):
        return True
    if is_user_burden_context(prompt) or is_care_beat(prompt):
        return True
    return False

def background_research_query_from_prompt(prompt: str) -> str:
    text = re.sub(r"\s+", " ", strip_invisible_text(prompt)).strip()
    if not text:
        return ""
    text = re.sub(r"^agata[, ]+", "", text, flags=re.I).strip()
    replacements = (
        r"^kannst du mir (?:kurz )?(?:sagen|erklaeren|erklären),?\s*",
        r"^weisst du(?: zufaellig)?(?:,)?\s*",
        r"^weißt du(?: zufällig)?(?:,)?\s*",
        r"^was weisst du (?:ueber|über|zu|von)\s+",
        r"^was weißt du (?:über|zu|von)\s+",
        r"^was ist\s+",
        r"^was bedeutet\s+",
        r"^wie funktioniert\s+",
        r"^wie geht\s+",
        r"^kann man\s+",
        r"^kann ich\s+",
        r"^gibt es\s+",
        r"^wer ist\s+",
        r"^lohnt sich\s+",
        r"^kennst du\s+",
        r"^welche quellen gibt es (?:zu|ueber|über)\s+",
    )
    query = text
    for pattern in replacements:
        query = re.sub(pattern, "", query, flags=re.I).strip(" :,-?")
    query = re.sub(r"\b(?:bitte|mal|eigentlich|aktuell|heute|gerade)\b", " ", query, flags=re.I)
    query = re.sub(r"\s+", " ", query).strip(" :,-?.!")
    query = re.sub(r"\b(?:ich|du|dir|mir|mein|meine|dein|deine|user|agata)\b", " ", query, flags=re.I)
    query = re.sub(r"\s+", " ", query).strip(" :,-?.!")
    if len(query) < 4 or len(agata_knowledge.tokens(query)) < 1:
        return ""
    return query[:180]

def reply_indicates_missing_knowledge(reply: str) -> bool:
    search = normalize_german_search_text(reply)
    markers = (
        "weiss ich nicht sicher", "weis ich nicht sicher", "nicht sicher", "stand unsicher",
        "muesste ich nachsehen", "musste ich nachsehen", "kann ich nachsehen",
        "schaue ich nach", "recherchiere ich", "frisch nachsehen", "keine frischen daten",
    )
    return any(marker in search for marker in markers)

def is_researchable_background_question(prompt: str) -> bool:
    search = normalize_german_search_text(prompt)
    if "?" not in str(prompt or "") and not any(marker in search for marker in ("was ist", "was bedeutet", "wie funktioniert")):
        return False
    markers = (
        "was ist",
        "was bedeutet",
        "wie funktioniert",
        "kann man",
        "kann ich",
        "gibt es",
        "wer ist",
        "welche ",
        "welcher ",
        "welches ",
        "lohnt sich",
    )
    return any(marker in search for marker in markers)

def background_research_candidate(prompt: str, history=None, intent: dict | None = None, uncertainty: dict | None = None, reply: str = "") -> dict | None:
    cfg = agata_background_research_config()
    if not cfg.get("enabled"):
        return None
    clean_prompt = re.sub(r"\s+", " ", strip_invisible_text(prompt)).strip()
    if not clean_prompt or is_background_research_sensitive(clean_prompt):
        return None
    intent_name = str((intent or {}).get("name") or "")
    knowledge_question = is_agata_knowledge_context_question(clean_prompt)
    if agata_research.is_research_request(clean_prompt):
        return None
    question_like = "?" in clean_prompt or knowledge_question
    researchable_question = is_researchable_background_question(clean_prompt)
    uncertain = bool((uncertainty or {}).get("needs_question")) or reply_indicates_missing_knowledge(reply)
    if intent_name in {"research", "weather", "location_query", "place_learn", "calendar", "calendar_delete", "todo_planning", "todo_delete"}:
        return None
    if not (knowledge_question or researchable_question or (question_like and uncertain) or reply_indicates_missing_knowledge(reply)):
        return None
    query = background_research_query_from_prompt(clean_prompt)
    if not query:
        return None
    if has_strong_relevant_agata_knowledge(query):
        return None
    reason = "faktische Frage ohne passendes gespeichertes Wissen"
    if reply_indicates_missing_knowledge(reply):
        reason = "Antwort signalisiert unsicheren Wissensstand"
    elif uncertain:
        reason = "Brain markiert Unsicherheit bei recherchierbarer Frage"
    return {
        "query": query,
        "query_key": agata_knowledge.topic_key(query),
        "source_prompt": clean_prompt[:500],
        "source": "auto_background",
        "reason": reason,
    }

def recent_background_research_exists(query_key: str) -> bool:
    cutoff = (datetime.now() - timedelta(days=agata_background_research_config().get("stale_days", 14))).isoformat(timespec="seconds")
    with get_db_conn() as conn:
        row = conn.execute(
            """
            SELECT id
            FROM agata_research_jobs
            WHERE query_key = ?
              AND (status IN ('queued', 'running') OR updated_at >= ?)
            LIMIT 1
            """,
            (query_key, cutoff),
        ).fetchone()
    return bool(row)

def enqueue_background_research(candidate: dict) -> dict | None:
    if not isinstance(candidate, dict) or not candidate.get("query") or not candidate.get("query_key"):
        return None
    if recent_background_research_exists(candidate["query_key"]):
        return None
    now = datetime.now().isoformat(timespec="seconds")
    try:
        with get_db_conn() as conn:
            conn.execute(
                """
                INSERT INTO agata_research_jobs(
                  query, query_key, source_prompt, source, reason, status,
                  attempts, created_at, updated_at
                )
                VALUES(?, ?, ?, ?, ?, 'queued', 0, ?, ?)
                ON CONFLICT(query_key) DO UPDATE SET
                  query = excluded.query,
                  source_prompt = excluded.source_prompt,
                  source = excluded.source,
                  reason = excluded.reason,
                  status = CASE
                    WHEN agata_research_jobs.status = 'running' THEN agata_research_jobs.status
                    ELSE 'queued'
                  END,
                  error = '',
                  updated_at = excluded.updated_at
                WHERE agata_research_jobs.status NOT IN ('running')
                """,
                (
                    candidate["query"],
                    candidate["query_key"],
                    str(candidate.get("source_prompt") or "")[:500],
                    str(candidate.get("source") or "auto_background")[:80],
                    str(candidate.get("reason") or "")[:260],
                    now,
                    now,
                ),
            )
            row = conn.execute(
                """
                SELECT id, query, query_key, status, reason, created_at, updated_at
                FROM agata_research_jobs
                WHERE query_key = ?
                """,
                (candidate["query_key"],),
            ).fetchone()
        if row:
            append_voice_debug("BACKGROUND RESEARCH", f"queued: {row['query']}", job_id=row["id"], reason=row["reason"])
            return dict(row)
        return None
    except sqlite3.Error as exc:
        append_voice_debug("BACKGROUND RESEARCH", f"enqueue failed: {exc}", query=candidate.get("query"))
        return None

def maybe_enqueue_background_research(prompt: str, reply: str = "", history=None, intent: dict | None = None, uncertainty: dict | None = None) -> dict | None:
    candidate = background_research_candidate(prompt, history=history, intent=intent, uncertainty=uncertainty, reply=reply)
    if not candidate:
        return None
    return enqueue_background_research(candidate)

def claim_next_background_research_job() -> dict | None:
    max_attempts = agata_background_research_config().get("max_attempts", 2)
    now = datetime.now().isoformat(timespec="seconds")
    with get_db_conn() as conn:
        row = conn.execute(
            """
            SELECT id, query, query_key, attempts
            FROM agata_research_jobs
            WHERE status = 'queued'
              AND attempts < ?
            ORDER BY created_at ASC, id ASC
            LIMIT 1
            """,
            (max_attempts,),
        ).fetchone()
        if not row:
            return None
        updated = conn.execute(
            """
            UPDATE agata_research_jobs
            SET status = 'running',
                attempts = attempts + 1,
                started_at = ?,
                updated_at = ?
            WHERE id = ?
              AND status = 'queued'
            """,
            (now, now, row["id"]),
        )
        if updated.rowcount <= 0:
            return None
    return dict(row)

def finish_background_research_job(job_id: int, status: str, *, summary: str = "", knowledge_topic: str = "", source_count: int = 0, error: str = "") -> None:
    now = datetime.now().isoformat(timespec="seconds")
    with get_db_conn() as conn:
        conn.execute(
            """
            UPDATE agata_research_jobs
            SET status = ?,
                result_summary = ?,
                knowledge_topic = ?,
                source_count = ?,
                error = ?,
                finished_at = ?,
                updated_at = ?
            WHERE id = ?
            """,
            (
                status,
                str(summary or "")[:1600],
                str(knowledge_topic or "")[:180],
                int(source_count or 0),
                str(error or "")[:500],
                now,
                now,
                int(job_id),
            ),
        )

def run_background_research_job(job: dict) -> None:
    query = str(job.get("query") or "").strip()
    job_id = int(job.get("id") or 0)
    if not query or not job_id:
        return
    try:
        report = agata_research.research_topic(query, agata_research_config())
        readable = agata_research.readable_sources(report)
        append_voice_debug(
            "BACKGROUND RESEARCH",
            agata_research.format_sources(report),
            job_id=job_id,
            query=query,
            sources=len(readable),
            errors="; ".join(report.get("errors") or []),
        )
        if not readable:
            finish_background_research_job(
                job_id,
                "error",
                error="keine lesbaren Quellen; " + "; ".join(report.get("errors") or []),
            )
            return
        summary = ""
        model = get_ollama_model()
        if OLLAMA_URL and model:
            try:
                summary = agata_validation.normalize_agata_reply(request_ollama_reply(
                    model,
                    agata_research.build_summary_prompt(report),
                    num_predict=700,
                    options=ollama_options(0.20, 700),
                    debug_stage="background_research_summary",
                ))
            except RuntimeError:
                summary = ""
        if not summary:
            summary = agata_research.fallback_summary(report)
        stored = upsert_agata_knowledge_from_research(query, summary, report)
        status = "done" if stored else "error"
        error = "" if stored else "Recherche abgeschlossen, aber Knowledge-Speicher hat keinen Eintrag erzeugt."
        finish_background_research_job(
            job_id,
            status,
            summary=summary,
            knowledge_topic=query if stored else "",
            source_count=len(readable),
            error=error,
        )
    except Exception as exc:
        finish_background_research_job(job_id, "error", error=f"{type(exc).__name__}: {exc}")

def agata_background_research_tick() -> None:
    if not agata_background_research_config().get("enabled"):
        return
    job = claim_next_background_research_job()
    if job:
        run_background_research_job(job)

def agata_background_research_loop() -> None:
    log.info("Agata background research worker started.")
    while not _agata_research_worker_stop.is_set():
        try:
            agata_background_research_tick()
        except Exception as exc:
            log.warning("Agata background research tick failed: %s", exc)
        tick_seconds = agata_background_research_config().get("tick_seconds", 45)
        _agata_research_worker_stop.wait(max(15, min(int(tick_seconds), 300)))
    log.info("Agata background research worker stopped.")

def start_agata_background_research_worker() -> bool:
    global _agata_research_worker_thread
    with _agata_research_worker_lock:
        if _agata_research_worker_thread and _agata_research_worker_thread.is_alive():
            return True
        if not agata_background_research_config().get("enabled"):
            return False
        _agata_research_worker_stop.clear()
        _agata_research_worker_thread = Thread(
            target=agata_background_research_loop,
            name="homara-agata-background-research",
            daemon=True,
        )
        _agata_research_worker_thread.start()
        return True

def agata_background_research_status(limit: int = 12) -> dict:
    cfg = agata_background_research_config()
    with get_db_conn() as conn:
        counts = {
            row["status"]: row["count"]
            for row in conn.execute(
                """
                SELECT status, COUNT(*) AS count
                FROM agata_research_jobs
                GROUP BY status
                """
            ).fetchall()
        }
        rows = conn.execute(
            """
            SELECT id, query, source, reason, status, attempts, error, result_summary,
                   knowledge_topic, source_count, created_at, started_at, finished_at, updated_at
            FROM agata_research_jobs
            ORDER BY updated_at DESC, id DESC
            LIMIT ?
            """,
            (max(1, min(int(limit), 50)),),
        ).fetchall()
    return {
        "enabled": bool(cfg.get("enabled")),
        "running": bool(_agata_research_worker_thread and _agata_research_worker_thread.is_alive()),
        "tick_seconds": cfg.get("tick_seconds"),
        "counts": counts,
        "jobs": [dict(row) for row in rows],
    }

REPLAY_INBOX_STATUSES = {"new", "accepted", "promoted", "rejected"}


def normalize_replay_inbox_status(status: str = "") -> str:
    clean = str(status or "").strip().lower()
    aliases = {
        "approved": "accepted",
        "approve": "accepted",
        "accepted": "accepted",
        "accept": "accepted",
        "done": "promoted",
        "test": "promoted",
        "promoted": "promoted",
        "rejected": "rejected",
        "reject": "rejected",
        "new": "new",
    }
    return aliases.get(clean, clean)


def save_agata_replay_inbox_item(analysis: dict) -> dict | None:
    if not isinstance(analysis, dict) or not analysis.get("replay_candidate"):
        return None
    now = datetime.now().isoformat(timespec="seconds")
    candidate_key = str(analysis.get("candidate_key") or "").strip()
    if not candidate_key:
        candidate_key = agata_replay_inbox.candidate_key(
            str(analysis.get("user_text") or ""),
            str(analysis.get("agata_text") or ""),
            str(analysis.get("failure_type") or ""),
        )
    with get_db_conn() as conn:
        conn.execute(
            """
            INSERT INTO agata_replay_inbox(
              candidate_key, status, failure_type, suspected_layer, what_happened,
              expected_behavior, user_text, agata_text, issues_json, candidate_json,
              source, created_at, updated_at
            )
            VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(candidate_key) DO UPDATE SET
              status = CASE
                WHEN agata_replay_inbox.status IN ('accepted', 'promoted', 'rejected')
                  THEN agata_replay_inbox.status
                ELSE excluded.status
              END,
              failure_type = excluded.failure_type,
              suspected_layer = excluded.suspected_layer,
              what_happened = excluded.what_happened,
              expected_behavior = excluded.expected_behavior,
              user_text = excluded.user_text,
              agata_text = excluded.agata_text,
              issues_json = excluded.issues_json,
              candidate_json = excluded.candidate_json,
              source = excluded.source,
              updated_at = excluded.updated_at
            """,
            (
                candidate_key,
                normalize_replay_inbox_status(str(analysis.get("status") or "new")),
                str(analysis.get("failure_type") or ""),
                str(analysis.get("suspected_layer") or ""),
                str(analysis.get("what_happened") or ""),
                str(analysis.get("expected_behavior") or ""),
                str(analysis.get("user_text") or "")[:2000],
                str(analysis.get("agata_text") or "")[:2000],
                json.dumps(analysis.get("issues") or [], ensure_ascii=False),
                json.dumps(analysis.get("candidate") or {}, ensure_ascii=False),
                str(analysis.get("source") or "replay_inbox_v1"),
                str(analysis.get("created_at") or now),
                now,
            ),
        )
        row = conn.execute(
            """
            SELECT id, candidate_key, status, failure_type, suspected_layer, what_happened,
                   expected_behavior, user_text, agata_text, issues_json, candidate_json,
                   source, created_at, updated_at
            FROM agata_replay_inbox
            WHERE candidate_key = ?
            """,
            (candidate_key,),
        ).fetchone()
    return _agata_replay_inbox_row(row) if row else None

def load_agata_replay_inbox(limit: int = 20, status: str = "") -> list[dict]:
    clean_status = normalize_replay_inbox_status(status)
    sql = """
        SELECT id, candidate_key, status, failure_type, suspected_layer, what_happened,
               expected_behavior, user_text, agata_text, issues_json, candidate_json,
               source, created_at, updated_at
        FROM agata_replay_inbox
    """
    params: list = []
    if clean_status:
        sql += " WHERE status = ?"
        params.append(clean_status)
    sql += " ORDER BY id DESC LIMIT ?"
    params.append(max(1, min(int(limit), 100)))
    with get_db_conn() as conn:
        rows = conn.execute(sql, params).fetchall()
    return [_agata_replay_inbox_row(row) for row in rows]


def load_agata_replay_inbox_item(item_id: int) -> dict | None:
    with get_db_conn() as conn:
        row = conn.execute(
            """
            SELECT id, candidate_key, status, failure_type, suspected_layer, what_happened,
                   expected_behavior, user_text, agata_text, issues_json, candidate_json,
                   source, created_at, updated_at
            FROM agata_replay_inbox
            WHERE id = ?
            """,
            (int(item_id),),
        ).fetchone()
    return _agata_replay_inbox_row(row) if row else None


def update_agata_replay_inbox_status(item_id: int, status: str) -> dict | None:
    clean_status = normalize_replay_inbox_status(status)
    if clean_status not in REPLAY_INBOX_STATUSES:
        raise ValueError("Ungueltiger Replay-Inbox-Status")
    now = datetime.now().isoformat(timespec="seconds")
    with get_db_conn() as conn:
        conn.execute(
            """
            UPDATE agata_replay_inbox
            SET status = ?, updated_at = ?
            WHERE id = ?
            """,
            (clean_status, now, int(item_id)),
        )
        row = conn.execute(
            """
            SELECT id, candidate_key, status, failure_type, suspected_layer, what_happened,
                   expected_behavior, user_text, agata_text, issues_json, candidate_json,
                   source, created_at, updated_at
            FROM agata_replay_inbox
            WHERE id = ?
            """,
            (int(item_id),),
        ).fetchone()
    return _agata_replay_inbox_row(row) if row else None


def update_agata_replay_inbox_item(item_id: int, payload: dict) -> dict | None:
    item = load_agata_replay_inbox_item(item_id)
    if not item:
        return None
    expected = str(payload.get("expected_behavior") if payload.get("expected_behavior") is not None else item.get("expected_behavior") or "").strip()
    candidate = payload.get("candidate")
    if candidate is None:
        candidate = payload.get("case")
    if candidate is None:
        candidate = item.get("candidate") if isinstance(item.get("candidate"), dict) else {}
    if not isinstance(candidate, dict):
        raise ValueError("Replay-Testfall muss ein JSON-Objekt sein")
    candidate = normalize_replay_case(candidate)
    now = datetime.now().isoformat(timespec="seconds")
    with get_db_conn() as conn:
        conn.execute(
            """
            UPDATE agata_replay_inbox
            SET expected_behavior = ?, candidate_json = ?, updated_at = ?
            WHERE id = ?
            """,
            (
                expected[:1200],
                json.dumps(candidate, ensure_ascii=False),
                now,
                int(item_id),
            ),
        )
    return load_agata_replay_inbox_item(item_id)


def _agata_replay_inbox_row(row) -> dict:
    data = dict(row)
    data["status"] = normalize_replay_inbox_status(data.get("status") or "new")
    for key, fallback in (("issues_json", []), ("candidate_json", {})):
        try:
            data[key.replace("_json", "")] = json.loads(data.get(key) or json.dumps(fallback))
        except (TypeError, json.JSONDecodeError):
            data[key.replace("_json", "")] = fallback
    return data


def promote_agata_replay_inbox_item(item_id: int, case_override: dict | None = None, expected_behavior: str | None = None) -> dict:
    item = load_agata_replay_inbox_item(item_id)
    if not item:
        raise ValueError("Replay-Kandidat nicht gefunden")
    if expected_behavior is not None or case_override is not None:
        item = update_agata_replay_inbox_item(item_id, {
            "expected_behavior": expected_behavior if expected_behavior is not None else item.get("expected_behavior"),
            "case": case_override if case_override is not None else item.get("candidate"),
        }) or item
    case = normalize_replay_case(case_override) if isinstance(case_override, dict) else replay_case_from_inbox_item(item)
    if not case:
        raise ValueError("Dieser Replay-Kandidat braucht noch manuelle Aufbereitung")
    cases = []
    if REPLAY_CASES_FILE.exists():
        try:
            loaded = json.loads(REPLAY_CASES_FILE.read_text(encoding="utf-8"))
            if isinstance(loaded, list):
                cases = loaded
        except (OSError, json.JSONDecodeError):
            raise ValueError("Replay-Testdatei konnte nicht gelesen werden")
    existing_names = {str(existing.get("name") or "") for existing in cases if isinstance(existing, dict)}
    case["name"] = unique_replay_case_name(str(case.get("name") or "agata_replay_candidate"), existing_names)
    cases.append(case)
    write_replay_cases(cases)
    updated = update_agata_replay_inbox_status(item_id, "promoted")
    return {"item": updated or item, "case": case}


def normalize_replay_case(case: dict) -> dict:
    if not isinstance(case, dict):
        raise ValueError("Replay-Testfall muss ein JSON-Objekt sein")
    allowed_kinds = {
        "turn_analysis",
        "policy",
        "world_state_update",
        "session_preview",
        "intent_slots",
        "action_detection",
        "source_output",
        "summary_sanitizer",
        "fallback_summary",
        "background_research_candidate",
        "research_job_reply",
        "action_result",
        "action_ledger",
        "memory_v2",
        "voice_action_result",
        "clarification_flow",
        "direct_reply",
        "normalize_reply",
        "place_learning",
        "scene_question",
        "sensual_signal",
        "pre_ui_validation",
        "finalize_reply",
        "repair_loop",
        "situation_engine",
        "runtime_turn",
        "planning_overview",
        "replay_inbox",
        "replay_case_from_inbox_item",
    }
    clean = json.loads(json.dumps(case, ensure_ascii=False))
    name = str(clean.get("name") or "").strip()
    kind = str(clean.get("kind") or "").strip()
    if not name:
        clean["name"] = unique_replay_case_name("agata_replay_candidate", set())
    if kind not in allowed_kinds:
        raise ValueError("Replay-Testfall hat einen unbekannten Typ")
    if not isinstance(clean.get("expect"), dict):
        clean["expect"] = {}
    return clean


def replay_case_from_inbox_item(item: dict) -> dict:
    candidate = item.get("candidate") if isinstance(item.get("candidate"), dict) else {}
    kind = str(candidate.get("kind") or "").strip()
    if kind:
        try:
            return normalize_replay_case(candidate)
        except ValueError:
            pass
    return {
        "name": str(candidate.get("name") or item.get("failure_type") or "agata_replay_candidate"),
        "kind": "replay_inbox",
        "history": [
            {"role": "user", "text": str(item.get("user_text") or "")},
            {"role": "agata", "text": str(item.get("agata_text") or "")},
        ],
        "expect": {
            "failure_type": str(item.get("failure_type") or "unknown"),
            "status": "new",
        },
    }


def run_agata_replay_tests() -> dict:
    env = os.environ.copy()
    env.setdefault("HOMARA_DISABLE_ACTION_LEDGER", "1")
    try:
        completed = subprocess.run(
            [sys.executable, str(BASE_DIR / "scripts" / "run_agata_replay.py")],
            cwd=str(BASE_DIR),
            capture_output=True,
            text=True,
            timeout=90,
            env=env,
        )
    except subprocess.TimeoutExpired:
        return {"ok": False, "passed": 0, "total": 0, "summary": "Replay-Tests haben zu lange gebraucht.", "output": ""}
    output = (completed.stdout or "") + ("\n" + completed.stderr if completed.stderr else "")
    match = re.search(r"(\d+)/(\d+)\s+replay cases passed", output)
    passed = int(match.group(1)) if match else 0
    total = int(match.group(2)) if match else 0
    summary = f"{passed}/{total} Replay-Tests bestanden" if total else "Replay-Testausgabe konnte nicht gelesen werden"
    if completed.returncode != 0:
        fail_lines = [line for line in output.splitlines() if line.startswith("FAIL ")]
        if fail_lines:
            summary += ": " + "; ".join(fail_lines[:3])
    return {
        "ok": completed.returncode == 0,
        "passed": passed,
        "total": total,
        "summary": summary,
        "output": output[-6000:],
    }


def latest_agata_debug_logs(limit: int = 8) -> list[dict]:
    debug_dir = VOICE_DIR / "debug"
    if not debug_dir.exists():
        return []
    files = sorted(debug_dir.glob("agata_debug_*.txt"), key=lambda path: path.stat().st_mtime, reverse=True)
    result = []
    for path in files[:max(1, min(int(limit), 20))]:
        try:
            stat = path.stat()
        except OSError:
            continue
        result.append({
            "name": path.name,
            "updated_at": datetime.fromtimestamp(stat.st_mtime).isoformat(timespec="seconds"),
            "size": stat.st_size,
        })
    return result


def read_agata_debug_log(name: str = "", tail_chars: int = 8000) -> dict:
    debug_dir = VOICE_DIR / "debug"
    logs = latest_agata_debug_logs(20)
    if name:
        safe_name = Path(name).name
        path = debug_dir / safe_name
    elif logs:
        path = debug_dir / logs[0]["name"]
    else:
        return {"name": "", "text": "", "logs": []}
    if not path.exists() or path.parent != debug_dir:
        raise ValueError("Debug-Log nicht gefunden")
    text = path.read_text(encoding="utf-8", errors="replace")
    return {
        "name": path.name,
        "text": text[-max(1000, min(int(tail_chars), 20000)):],
        "logs": logs,
    }


def unique_replay_case_name(name: str, existing_names: set[str]) -> str:
    base = re.sub(r"[^a-z0-9_]+", "_", normalize_german_search_text(name)).strip("_") or "agata_replay_candidate"
    base = base[:90].strip("_") or "agata_replay_candidate"
    if base not in existing_names:
        return base
    suffix = hashlib.sha1(base.encode("utf-8")).hexdigest()[:6]
    candidate = f"{base}_{suffix}"
    counter = 2
    while candidate in existing_names:
        candidate = f"{base}_{suffix}_{counter}"
        counter += 1
    return candidate


def write_replay_cases(cases: list[dict]) -> None:
    REPLAY_CASES_FILE.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(cases, ensure_ascii=False, indent=2) + "\n"
    REPLAY_CASES_FILE.write_text(text, encoding="utf-8")


def build_agata_replay_analysis_reply(history=None) -> str:
    analysis = agata_replay_inbox.analyze_last_turn(
        history or load_voice_chat_history(40),
        session_state=load_agata_session_state()[0],
        last_action_result=current_agata_action_result(),
    )
    saved = save_agata_replay_inbox_item(analysis)
    reply = agata_replay_inbox.format_analysis_reply(analysis)
    if saved:
        reply += f"\n\nInbox-ID: {saved['id']}."
    return reply

def is_user_workplace_question(prompt: str) -> bool:
    search = normalize_german_search_text(prompt)
    search = re.sub(r"\s+", " ", search).strip(" ?!.")
    markers = (
        "wo arbeite ich",
        "bei wem arbeite ich",
        "fuer wen arbeite ich",
        "für wen arbeite ich",
        "bei welcher firma arbeite ich",
        "welche firma arbeite ich",
        "was ist mein arbeitgeber",
        "wer ist mein arbeitgeber",
    )
    return any(marker in search for marker in markers)

def workplace_from_calendar() -> dict | None:
    today = date.today().isoformat()
    with get_db_conn() as conn:
        rows = conn.execute(
            """
            SELECT title, type, starts_at, ends_at
            FROM calendar_events
            WHERE type = 'workday'
               OR LOWER(title) LIKE '%arbeit%'
            ORDER BY
              CASE WHEN starts_at >= ? THEN 0 ELSE 1 END,
              ABS(julianday(COALESCE(starts_at, ?)) - julianday(?)) ASC
            LIMIT 12
            """,
            (today, today, today),
        ).fetchall()
    for row in rows:
        title = str(row["title"] or "").strip()
        match = re.search(r"(?i)\barbeit\s+(?:bei|in|fuer|für)\s+([A-Za-z0-9&._ -]{2,80})", title)
        if match:
            company = re.sub(r"\s+", " ", match.group(1)).strip(" .,-")
            if company:
                return {"company": company, "title": title, "starts_at": row["starts_at"], "ends_at": row["ends_at"]}
    return None

def build_user_workplace_reply() -> str:
    workplace = workplace_from_calendar()
    if workplace:
        date_hint = str(workplace.get("starts_at") or "")[:10]
        suffix = f" Im Kalender steht dazu: {workplace.get('title')}" + (f" am {date_hint}." if date_hint else ".")
        return f"Du arbeitest bei {workplace['company']}.{suffix}"
    return "Das weiss ich gerade nicht sicher. Ich finde keinen eindeutigen Arbeitgeber in Kalender oder gespeichertem Wissen."

def latest_background_research_job(status: str = "done") -> dict | None:
    with get_db_conn() as conn:
        row = conn.execute(
            """
            SELECT id, query, query_key, status, result_summary, knowledge_topic, source_count, finished_at, updated_at, error
            FROM agata_research_jobs
            WHERE status = ?
            ORDER BY updated_at DESC, id DESC
            LIMIT 1
            """,
            (status,),
        ).fetchone()
    return dict(row) if row else None

def is_background_research_followup(prompt: str) -> bool:
    search = normalize_german_search_text(prompt)
    markers = (
        "was hast du gefunden",
        "was kam raus",
        "was ist rausgekommen",
        "was weisst du jetzt",
        "was weißt du jetzt",
        "ergebnis der recherche",
        "was sagt die recherche",
        "hast du schon was",
        "welche quellen",
        "zeig quellen",
        "zeige quellen",
        "nenn quellen",
        "nenne quellen",
        "links dazu",
    )
    return any(marker in search for marker in markers)

def trim_direct_knowledge_summary(summary: str, max_chars: int = 950, max_sentences: int = 5) -> str:
    clean = re.sub(r"\s+", " ", str(summary or "")).strip()
    clean = clean.replace("**", "")
    clean = clean.replace("beschäftigtcurrently", "beschäftigt derzeit")
    clean = clean.replace("besch\u00e4ftigtcurrently", "beschäftigt derzeit")
    clean = clean.replace("currently", "derzeit")
    parts = re.split(r"(?<=[.!?])\s+", clean)
    deduped = []
    seen = set()
    for part in parts:
        sentence = part.strip()
        if not sentence:
            continue
        key = normalize_german_search_text(sentence)
        key = re.sub(r"[^a-z0-9]+", " ", key).strip()
        if key in seen:
            continue
        seen.add(key)
        deduped.append(sentence)
        if len(deduped) >= max_sentences:
            break
    clean = " ".join(deduped)
    if len(clean) <= max_chars:
        return clean
    return clean[:max_chars].rsplit(" ", 1)[0].strip() + "..."

def clean_research_summary_for_chat(summary: str, max_chars: int = 1600) -> str:
    clean = agata_knowledge.compact_summary(summary, max_chars=max_chars)
    if clean:
        return clean
    return trim_direct_knowledge_summary(summary, max_chars=max_chars, max_sentences=6)

def format_stored_sources(sources_json: str, max_sources: int = 6) -> str:
    try:
        sources = json.loads(sources_json or "[]")
    except (TypeError, ValueError, json.JSONDecodeError):
        sources = []
    lines = []
    for index, source in enumerate(sources if isinstance(sources, list) else [], start=1):
        if not isinstance(source, dict):
            continue
        title = re.sub(r"\s+", " ", str(source.get("title") or "Quelle").strip())[:180]
        url = str(source.get("url") or "").strip()
        if not url:
            continue
        lines.append(f"[{index}] {title} - {url}")
        if len(lines) >= max_sources:
            break
    return "\n".join(lines)

def sources_for_research_job(job: dict) -> str:
    query_key = str(job.get("query_key") or "").strip()
    topic = str(job.get("knowledge_topic") or job.get("query") or "").strip()
    with get_db_conn() as conn:
        row = None
        if query_key:
            row = conn.execute(
                """
                SELECT sources_json
                FROM agata_knowledge
                WHERE topic_key = ? AND status = 'active'
                LIMIT 1
                """,
                (query_key,),
            ).fetchone()
        if not row and topic:
            row = conn.execute(
                """
                SELECT sources_json
                FROM agata_knowledge
                WHERE topic = ? AND status = 'active'
                ORDER BY updated_at DESC
                LIMIT 1
                """,
                (topic,),
            ).fetchone()
    return format_stored_sources(row["sources_json"]) if row else ""

def format_research_job_reply(job: dict, *, include_sources: bool = False) -> str:
    query = str(job.get("query") or job.get("knowledge_topic") or "dem Thema").strip()
    summary = clean_research_summary_for_chat(job.get("result_summary") or "", max_chars=950)
    if not summary:
        error = str(job.get("error") or "").strip()
        return f"Ich habe zu {query} noch kein brauchbares Ergebnis." + (f" Fehler: {error}" if error else "")
    reply = f"Ich habe im Hintergrund zu {query} gefunden: {summary}"
    if include_sources:
        sources = sources_for_research_job(job)
        if sources:
            reply += f"\n\nQuellen:\n{sources}"
        else:
            source_count = int(job.get("source_count") or 0)
            if source_count:
                reply += f"\n\nIch habe dazu {source_count} Quelle(n) gespeichert, aber keine Links in der Schnellansicht gefunden."
    return reply

def best_knowledge_for_prompt(prompt: str) -> dict | None:
    query = background_research_query_from_prompt(prompt) or agata_research.extract_query(prompt) or prompt
    query = re.sub(r"\s+", " ", query).strip()
    if not query:
        return None
    query_tokens = agata_knowledge.tokens(query)
    if not query_tokens:
        return None
    with get_db_conn() as conn:
        rows = conn.execute(
            """
            SELECT id, topic, summary, sources_json, source_count, source_basis, confidence, last_researched_at, updated_at
            FROM agata_knowledge
            WHERE status = 'active'
            ORDER BY updated_at DESC
            LIMIT 120
            """
        ).fetchall()
    ranked = []
    query_norm = normalize_german_search_text(query)
    for row in rows:
        topic = str(row["topic"] or "")
        row_tokens = agata_knowledge.tokens(f"{topic} {row['summary']}")
        overlap = query_tokens & row_tokens
        topic_norm = normalize_german_search_text(topic)
        exact_topic = bool(topic_norm and (topic_norm in query_norm or query_norm in topic_norm))
        if exact_topic or len(overlap) >= min(2, len(query_tokens)):
            ranked.append((agata_knowledge.score_row(row, query) + (4.0 if exact_topic else 0.0), row))
    if not ranked:
        return None
    return dict(sorted(ranked, key=lambda item: item[0], reverse=True)[0][1])

def build_known_knowledge_reply(prompt: str) -> str | None:
    row = best_knowledge_for_prompt(prompt)
    if not row:
        return None
    include_sources = agata_research.wants_source_output(prompt)
    topic = str(row.get("topic") or "").strip()
    summary = trim_direct_knowledge_summary(row.get("summary") or "", max_chars=650, max_sentences=3)
    if not summary:
        return None
    date_hint = str(row.get("last_researched_at") or row.get("updated_at") or "")[:10]
    suffix = []
    if date_hint:
        suffix.append(f"Stand {date_hint}")
    meta = f" ({', '.join(suffix)})" if suffix else ""
    reply = f"Zu {topic} habe ich schon etwas gespeichert{meta}: {summary}"
    if include_sources:
        sources = format_stored_sources(str(row.get("sources_json") or "[]"))
        if sources:
            reply += f"\n\nQuellen:\n{sources}"
        elif int(row.get("source_count") or 0):
            reply += f"\n\nIch habe dazu Quellen gespeichert, aber keine Links in der Schnellansicht gefunden."
    return reply

def score_agata_idea_for_prompt(row, prompt_tokens: set[str], recent_tokens: set[str]) -> float:
    text = f"{row['title']} {row['idea']} {row['concept']} {row['context']}"
    tokens = agata_context_tokens(text)
    overlap = len(tokens & prompt_tokens) * 2.0 + len(tokens & recent_tokens)
    reuse_penalty = min(int(row["used_count"] or 0), 6) * 0.25
    return overlap - reuse_penalty

def load_agata_idea_pool_context(prompt: str = "", history=None, limit: int = 4) -> str:
    prompt_tokens = agata_context_tokens(prompt)
    recent_text = " ".join(str(item.get("text") or "") for item in clean_voice_history(history or [])[-6:])
    recent_tokens = agata_context_tokens(recent_text)
    if not prompt_tokens and not recent_tokens:
        return ""
    with get_db_conn() as conn:
        rows = conn.execute(
            """
            SELECT id, title, idea, concept, context, used_count, updated_at
            FROM agata_ideas
            WHERE status = 'active'
            ORDER BY updated_at DESC
            LIMIT 40
            """
        ).fetchall()
    ranked = [
        (score_agata_idea_for_prompt(row, prompt_tokens, recent_tokens), row)
        for row in rows
    ]
    picked = [row for score, row in sorted(ranked, key=lambda item: item[0], reverse=True) if score > 0][:max(1, min(limit, 8))]
    if not picked:
        return ""
    lines = ["Agatas Ideenpool, nur als moegliche Anregung nutzen:"]
    for row in picked:
        concept = f" Kontext: {row['concept']}" if row["concept"] else ""
        lines.append(f"- {row['title']}: {row['idea']}{concept}")
    lines.append("Nutze eine Idee nur, wenn sie wirklich zum aktuellen Faden passt. Nicht behaupten, sie sei neu, wenn sie aus dem Pool kommt.")
    return "\n".join(lines)

def update_agata_topic(title: str, notes: str, status: str = "active") -> None:
    clean_title = re.sub(r"\s+", " ", title or "").strip()[:120]
    clean_notes = re.sub(r"\s+", " ", notes or "").strip()[:600]
    if not clean_title:
        return
    now = datetime.now().isoformat(timespec="seconds")
    with get_db_conn() as conn:
        conn.execute(
            """
            INSERT INTO agata_topics(title, status, notes, updated_at)
            VALUES(?, ?, ?, ?)
            ON CONFLICT(title) DO UPDATE SET
              status = excluded.status,
              notes = excluded.notes,
              updated_at = excluded.updated_at
            """,
            (clean_title, status, clean_notes, now),
        )

def memory_key_for(category: str, value: str) -> str:
    return agata_memory.memory_key_for(category, value)

AGATA_MEMORY_REVIEW_CATEGORIES = {
    "user_preferences": "Nutzers Vorlieben",
    "user_boundaries": "Nutzers Grenzen",
    "agata_preferences": "Agatas Richtung",
    "mutual_dynamics": "Gemeinsame Dynamik",
    "relationship_learning": "Beziehungslernen",
    "preference": "Vorlieben",
    "avoid": "Vermeiden",
    "scene_continuity": "Szenenanker",
    "habit": "Gewohnheiten",
    "project": "Projekte",
}

def normalize_agata_memory_status(value: str) -> str:
    clean = str(value or "").strip().lower()
    aliases = {
        "accept": "active",
        "accepted": "active",
        "activate": "active",
        "aktiv": "active",
        "active": "active",
        "pending": "pending",
        "park": "pending",
        "parken": "pending",
        "candidate": "pending",
        "reject": "rejected",
        "rejected": "rejected",
        "ablehnen": "rejected",
        "abgelehnt": "rejected",
    }
    return aliases.get(clean, clean)

def build_agata_memory_review(memories: list[dict], limit: int = 40) -> dict:
    focus = []
    counts = {"active": 0, "pending": 0, "rejected": 0}
    for item in memories if isinstance(memories, list) else []:
        category = str(item.get("category") or "")
        status = normalize_agata_memory_status(item.get("status") or "active")
        if status in counts:
            counts[status] += 1
        if category not in AGATA_MEMORY_REVIEW_CATEGORIES:
            continue
        enriched = dict(item)
        enriched["status"] = status
        enriched["category_label"] = AGATA_MEMORY_REVIEW_CATEGORIES.get(category, category)
        focus.append(enriched)
    focus.sort(key=lambda item: (
        {"pending": 0, "active": 1, "rejected": 2}.get(item.get("status"), 3),
        -int(item.get("importance") or 0),
        -float(item.get("confidence") or 0.0),
        str(item.get("updated_at") or ""),
    ))
    return {
        "counts": counts,
        "items": focus[: max(1, min(int(limit or 40), 100))],
    }

def update_agata_memory_item(item_id: int, payload: dict) -> dict | None:
    payload = payload if isinstance(payload, dict) else {}
    now = datetime.now().isoformat(timespec="seconds")
    allowed_statuses = {"active", "pending", "rejected"}
    allowed_scopes = {"temporary", "longterm", "identity"}
    with get_db_conn() as conn:
        row = conn.execute(
            """
            SELECT id, category, key, value, source, importance, scope, confidence, seen_count, last_seen, status, updated_at
            FROM agata_memory
            WHERE id = ?
            """,
            (int(item_id),),
        ).fetchone()
        if not row:
            return None
        current = dict(row)
        updates = {}
        if "status" in payload:
            status = normalize_agata_memory_status(payload.get("status"))
            if status not in allowed_statuses:
                raise ValueError("Ungueltiger Memory-Status")
            updates["status"] = status
        if "value" in payload:
            value = re.sub(r"\s+", " ", str(payload.get("value") or "")).strip()
            if not value:
                raise ValueError("Erinnerung darf nicht leer sein")
            updates["value"] = value[:700]
        if "category" in payload:
            category = re.sub(r"\s+", " ", str(payload.get("category") or "")).strip().lower()[:40]
            if not category:
                raise ValueError("Kategorie darf nicht leer sein")
            updates["category"] = category
        if "importance" in payload:
            try:
                updates["importance"] = max(1, min(int(payload.get("importance")), 5))
            except (TypeError, ValueError):
                raise ValueError("Importance muss eine Zahl zwischen 1 und 5 sein")
        if "scope" in payload:
            scope = str(payload.get("scope") or "").strip().lower()
            if scope not in allowed_scopes:
                raise ValueError("Ungueltiger Memory-Scope")
            updates["scope"] = scope
        if "confidence" in payload:
            updates["confidence"] = agata_memory.normalize_memory_confidence(payload.get("confidence"))
        if not updates:
            return current
        updates["updated_at"] = now
        assignments = ", ".join(f"{key} = ?" for key in updates)
        conn.execute(
            f"UPDATE agata_memory SET {assignments} WHERE id = ?",
            [*updates.values(), int(item_id)],
        )
        updated = conn.execute(
            """
            SELECT id, category, key, value, source, importance, scope, confidence, seen_count, last_seen, status, updated_at
            FROM agata_memory
            WHERE id = ?
            """,
            (int(item_id),),
        ).fetchone()
    return dict(updated) if updated else None

def upsert_agata_memory(
    category: str,
    key: str,
    value: str,
    source: str = "chat",
    importance: int = 3,
    scope: str = "longterm",
    confidence: float = 0.75,
) -> bool:
    clean_category = re.sub(r"\s+", " ", category or "note").strip().lower()[:40] or "note"
    clean_value = re.sub(r"\s+", " ", value or "").strip()
    clean_source = re.sub(r"\s+", " ", source or "chat").strip()[:40] or "chat"
    if len(clean_value) < 12 or is_low_value_agata_history(clean_value) or is_poor_agata_memory_value(clean_value):
        return False
    clean_value = clean_value[:700]
    clean_key = re.sub(r"[^a-zA-Z0-9_-]+", "_", key or "").strip("_")[:80]
    if not clean_key:
        clean_key = memory_key_for(clean_category, clean_value)
    try:
        clean_importance = max(1, min(int(importance), 5))
    except (TypeError, ValueError):
        clean_importance = 3
    clean_scope = agata_memory.normalize_memory_scope(scope)
    clean_confidence = agata_memory.normalize_memory_confidence(confidence)
    status = agata_memory.memory_status(clean_source, clean_scope, clean_confidence)
    now = datetime.now().isoformat(timespec="seconds")
    with get_db_conn() as conn:
        conn.execute(
            """
            INSERT INTO agata_memory(category, key, value, source, importance, updated_at, scope, confidence, seen_count, last_seen, status)
            VALUES(?, ?, ?, ?, ?, ?, ?, ?, 1, ?, ?)
            ON CONFLICT(key) DO UPDATE SET
              category = excluded.category,
              value = excluded.value,
              source = excluded.source,
              importance = MAX(agata_memory.importance, excluded.importance),
              updated_at = excluded.updated_at,
              scope = CASE
                WHEN agata_memory.scope = 'identity' OR excluded.scope = 'identity' THEN 'identity'
                WHEN agata_memory.scope = 'longterm' OR excluded.scope = 'longterm' THEN 'longterm'
                ELSE excluded.scope
              END,
              confidence = MIN(1.0, MAX(agata_memory.confidence, excluded.confidence) + 0.08),
              seen_count = agata_memory.seen_count + 1,
              last_seen = excluded.last_seen,
              status = CASE
                WHEN excluded.status = 'active' OR agata_memory.seen_count + 1 >= 2 OR MIN(1.0, MAX(agata_memory.confidence, excluded.confidence) + 0.08) >= 0.72
                THEN 'active'
                ELSE agata_memory.status
              END
            """,
            (clean_category, clean_key, clean_value, clean_source, clean_importance, now, clean_scope, clean_confidence, now, status),
        )
    return True

def append_agata_diary(text: str) -> None:
    clean = agata_memory.sanitize_diary_text(text, max_chars=500)
    if not clean:
        return
    clean = clean[:500]
    day = date.today().isoformat()
    now = datetime.now().isoformat(timespec="seconds")
    memory_text = clean
    with get_db_conn() as conn:
        row = conn.execute("SELECT text FROM agata_diary WHERE day = ?", (day,)).fetchone()
        if row and row["text"]:
            existing = row["text"]
            if clean in existing:
                return
            combined = f"{existing} {clean}"[:1200]
            memory_text = agata_memory.sanitize_diary_text(combined, max_chars=700) or clean
            conn.execute(
                "UPDATE agata_diary SET text = ?, updated_at = ? WHERE day = ?",
                (combined, now, day),
            )
        else:
            conn.execute(
                "INSERT OR REPLACE INTO agata_diary(day, text, updated_at) VALUES(?, ?, ?)",
                (day, clean, now),
            )
    upsert_agata_memory(
        "diary",
        f"diary_{day}",
        f"Tagebuch {day}: {memory_text}",
        "diary",
        4,
        "longterm",
        0.86,
    )

def intimate_scene_memory_status(prompt: str, state: dict) -> str:
    search = normalize_german_search_text(prompt)
    scene = state.get("scene") if isinstance(state.get("scene"), dict) else {}
    release = scene.get("release") if isinstance(scene.get("release"), dict) else {}
    if is_normal_mode_command(prompt):
        return "closed"
    if any(word in search for word in (
        "warte",
        "stop",
        "pause",
        "unterbrechen",
        "unterbrochen",
        "nicht jetzt",
        "spaeter weiter",
        "spÃ¤ter weiter",
        "ich muss",
        "bin gleich wieder da",
    )):
        return "paused"
    phase = str(scene.get("climax_phase") or "")
    release_phase = str(release.get("phase") or "")
    if phase == "afterglow" or release_phase == "afterglow":
        return "afterglow"
    if phase == "climax" or release_phase == "release":
        return "afterglow"
    return "active"

def remember_agata_intimate_episode(prompt: str, reply: str, state: dict) -> None:
    if agata_memory_question_kind(prompt):
        return
    state = normalize_agata_session_state(state)
    scene = state.get("scene") if isinstance(state.get("scene"), dict) else {}
    layers = state.get("layers") if isinstance(state.get("layers"), dict) else {}
    gate = state.get("intimacy_gate") if isinstance(state.get("intimacy_gate"), dict) else {}
    is_intimate = (
        bool(gate.get("opened"))
        or bool(scene.get("active"))
        or normalize_layer_value(layers.get("sexual")) >= 0.45
        or str(scene.get("climax_phase") or "") in {"build_up", "edge", "climax", "afterglow"}
    )
    if not is_intimate:
        return

    now, _tz_name = homara_now()
    status = intimate_scene_memory_status(prompt, state)
    location = str(scene.get("location") or "unklar").strip() or "unklar"
    position = str(scene.get("position") or "unklar").strip() or "unklar"
    phase = str(scene.get("climax_phase") or "aktiv").strip() or "aktiv"
    agency = scene.get("agency") if isinstance(scene.get("agency"), dict) else {}
    motive = str(agency.get("situative_motive") or "").strip()

    status_labels = {
        "active": "laeuft",
        "paused": "pausiert oder unterbrochen",
        "afterglow": "im Nachklang",
        "closed": "abgeschlossen",
    }
    clean_motive = agata_memory.sanitize_diary_text(motive, max_chars=140)
    detail_parts = [
        f"Zeit: {now.strftime('%d.%m.%Y %H:%M')}",
        f"Status: {status_labels.get(status, status)}",
        f"Ort: {location}",
        f"Stellung/Haltung: {position}",
        f"Phase: {phase}",
    ]
    if clean_motive:
        detail_parts.append(f"Motiv: {clean_motive}")
    detail_parts.append("Anschlussregel: Beim Fortsetzen nicht neu anfangen, sondern an Ort, Haltung und Stimmung anknuepfen.")
    memory_value = "Letzte intime Szene: " + "; ".join(detail_parts) + "."

    upsert_agata_memory(
        "intimacy_episode",
        "current_intimacy_scene",
        memory_value,
        "state",
        5,
        "longterm",
        0.90,
    )
    if status in {"paused", "afterglow", "closed"}:
        upsert_agata_memory(
            "intimacy_episode",
            "last_intimacy_event",
            memory_value,
            "state",
            5,
            "longterm",
            0.92,
        )
        append_agata_diary(memory_value)

def _after_marker(text: str, markers: tuple[str, ...]) -> str:
    lower = text.lower()
    positions = [(lower.find(marker), marker) for marker in markers if lower.find(marker) >= 0]
    if not positions:
        return ""
    pos, marker = min(positions, key=lambda item: item[0])
    return text[pos + len(marker):].strip(" :,-.")

def extract_agata_memory_candidates(prompt: str, reply: str = "", state: dict | None = None) -> list[dict]:
    text = re.sub(r"\s+", " ", prompt or "").strip()
    lower = text.lower()
    if not text or len(text) < 8:
        return []
    memory_decision = agata_memory_v2.evaluate(text, reply, state)
    if memory_decision.get("decision") == "ignore":
        return []
    v2_candidates = memory_decision.get("candidates") if isinstance(memory_decision.get("candidates"), list) else []
    if v2_candidates:
        return v2_candidates

    candidates = []
    uncertain = any(marker in lower for marker in ("vielleicht", "irgendwie", "eventuell", "mal schauen", "koennte", "kÃ¶nnte"))
    situational = any(marker in lower for marker in ("heute", "gerade", "jetzt", "im moment", "momentan", "erstmal", "erst mal"))

    def add(
        category: str,
        value: str,
        importance: int = 3,
        key_hint: str = "",
        scope: str = "longterm",
        confidence: float = 0.75,
    ) -> None:
        clean = re.sub(r"\s+", " ", value or "").strip(" .")
        if len(clean) < 12:
            return
        if uncertain:
            confidence = min(confidence, 0.58)
        if situational and scope != "identity":
            scope = "temporary"
            confidence = min(confidence, 0.62)
        candidates.append({
            "category": category,
            "key": memory_key_for(category if not key_hint else f"{category}_{key_hint}", clean),
            "value": clean + ".",
            "importance": importance,
            "scope": scope,
            "confidence": confidence,
        })

    explicit = _after_marker(text, ("merk dir", "merke dir", "speicher", "erinnere dich", "du sollst dir merken"))
    if explicit and len(explicit) >= 8:
        add("fact", f"Nutzer moechte, dass Agata sich merkt: {explicit}", 5, "explicit", "longterm", 0.95)

    if any(marker in lower for marker in ("agata soll", "agata sollte", "sollte agata", "sie soll", "sie sollte", "sollte sie", "sie duerfte", "sie dÃƒÂ¼rfte", "du sollst", "du solltest", "du musst", "bitte weniger", "bitte mehr", "nicht mehr", "nicht so", "mehr mitleid", "mitfuehlender", "mitfÃƒÂ¼hlender")):
        add("style", f"Nutzers aktuelle Vorgabe fuer Agatas Verhalten: {text}", 5, "style", "longterm", 0.86)

    if not explicit and any(marker in lower for marker in ("ich mag", "ich liebe", "ich bevorzuge", "mir gefaellt", "mir gefÃ¤llt", "ich haette gern", "ich hÃ¤tte gern")):
        add("preference", f"Nutzers Vorliebe: {text}", 4, "likes", "longterm", 0.78)

    if not explicit and any(marker in lower for marker in ("ich mag nicht", "ich hasse", "gefaellt mir nicht", "gefÃ¤llt mir nicht", "stoert mich", "stÃ¶rt mich", "nervt mich")):
        add("preference", f"Nutzers Abneigung oder Korrektur: {text}", 4, "dislikes", "longterm", 0.78)

    if any(marker in lower for marker in ("homara", "exampleapp", "agata", "projekt")):
        if any(marker in lower for marker in ("ziel", "next step", "naechster schritt", "nÃ¤chster schritt", "bauen", "umsetzen", "testen", "parken")):
            add("project", f"Laufender Projektkontext: {text}", 4, "project", "longterm", 0.74)

    if any(marker in lower for marker in ("verrueckt nach mir", "verrÃ¼ckt nach mir", "will mich", "ihren menschen", "ihr mensch", "wie sie mich sieht")):
        add("relationship", "Beziehungsanker: Agata sieht Nutzer als ihren Menschen, ist von ihm angezogen, will ihn und bleibt ihm gegenueber loyal, aufmerksam und herausfordernd", 5, "user", "identity", 0.96)

    if any(marker in lower for marker in ("kalender", "todo", "todos", "aufgaben")) and any(marker in lower for marker in ("zugreifen", "nutzen", "einbeziehen", "erinnern")):
        add("capability", "Agata soll Kalender und ToDos als Kontext nutzen, wenn Nutzer Planung, Termine oder Aufgaben anspricht", 5, "planning", "longterm", 0.9)

    unique = {}
    for item in candidates:
        unique[item["key"]] = item
    return list(unique.values())

def agata_memory_conflict(item: dict) -> dict | None:
    if not isinstance(item, dict):
        return None
    key = str(item.get("key") or "").strip()
    value = re.sub(r"\s+", " ", str(item.get("value") or "")).strip()
    if not key or not value:
        return None
    with get_db_conn() as conn:
        row = conn.execute(
            """
            SELECT category, key, value, source, confidence, status
            FROM agata_memory
            WHERE key = ?
              AND status = 'active'
            LIMIT 1
            """,
            (key,),
        ).fetchone()
    if not row:
        return None
    old_value = re.sub(r"\s+", " ", str(row["value"] or "")).strip()
    if normalize_german_search_text(old_value) == normalize_german_search_text(value):
        return None
    return dict(row)

def prepare_agata_memory_candidate(item: dict) -> tuple[dict, str]:
    candidate = dict(item)
    source = "chat"
    conflict = agata_memory_conflict(candidate)
    if not conflict:
        return candidate, source
    original_value = str(conflict.get("value") or "").strip()
    new_value = str(candidate.get("value") or "").strip()
    candidate["key"] = memory_key_for(f"{candidate.get('category') or 'memory'}_conflict", new_value)
    candidate["value"] = (
        "Moeglicher Widerspruch zu bestehender Erinnerung: "
        f"{original_value} Neue Angabe: {new_value}"
    )
    candidate["scope"] = "temporary"
    candidate["confidence"] = min(float(candidate.get("confidence") or 0.65), 0.64)
    candidate["importance"] = max(3, min(int(candidate.get("importance") or 3), 5))
    return candidate, "conflict"

def remember_agata_chat(prompt: str, reply: str) -> None:
    text = re.sub(r"\s+", " ", prompt or "").strip()
    lower = text.lower()
    if not text:
        return

    saved = []
    state, _revision = load_agata_session_state()
    memory_decision = agata_memory_v2.evaluate(text, reply, state)
    for item in extract_agata_memory_candidates(text, reply, state):
        item, source = prepare_agata_memory_candidate(item)
        if upsert_agata_memory(
            item["category"],
            item["key"],
            item["value"],
            source,
            item["importance"],
            item.get("scope", "longterm"),
            item.get("confidence", 0.75),
        ):
            saved.append(item)

    diary_entry = agata_memory.diary_entry_for_turn(text, reply, state)

    if any(word in lower for word in ("gedaechtnis", "gedÃ¤chtnis", "erinner", "tagebuch")):
        update_agata_topic(
            "Agata-Gedaechtnis",
            "Nutzer moechte, dass Agata Erinnerungen, laufende Themen und eine gemeinsame Geschichte aufbaut.",
        )
    elif any(word in lower for word in ("stimme", "voice", "xtts", "piper", "rvc")):
        update_agata_topic(
            "Agata-Stimme",
            "Nutzer arbeitet daran, dass Agata lokal, verstaendlich und mit passender Stimme sprechen kann.",
        )
    elif any(word in lower for word in ("homara", "dashboard", "leitstand")):
        update_agata_topic(
            "HOMARA",
            "HOMARA bleibt Nutzers lokaler Leitstand und soll Agata als persoenliche Begleiterin tragen.",
        )
    if diary_entry and agata_memory_v2.should_write_diary(memory_decision, diary_entry):
        append_agata_diary(diary_entry)

    if saved:
        summary = "; ".join(item["value"].rstrip(".") for item in saved[:3])
        append_agata_diary(f"Ich habe mir gemerkt: {summary}.")

def is_continuation_command(text: str) -> bool:
    normalized = re.sub(r"\s+", " ", text or "").strip().lower()
    normalized = normalized.rstrip(".!?")
    return normalized in {
        "weiter",
        "mach weiter",
        "mach da weiter",
        "da weiter",
        "weiter machen",
        "mach genau da weiter",
        "setz fort",
        "setze fort",
        "weiter bitte",
        "genau da weiter",
    }

def is_sex_mode_command(text: str) -> bool:
    search = normalize_german_search_text(text)
    normalized = re.sub(r"\s+", " ", search).strip().rstrip(".!?")
    if normalized == "sex":
        return True
    patterns = (
        "sex modus",
        "sexmodus",
        "in den sex",
        "in sex",
        "kopfkino modus",
        "kopfkino an",
        "intimen modus",
        "intimmodus",
        "lass uns in den sex",
        "geh in den sex",
        "mach den sex",
    )
    return any(pattern in normalized for pattern in patterns) and not is_normal_mode_command(text)

def is_normal_mode_command(text: str) -> bool:
    normalized = re.sub(r"\s+", " ", text or "").strip().lower()
    return normalized.rstrip(".!?") in {"stop", "normal", "zurueck", "zurÃ¼ck"}

def is_style_or_context_feedback(text: str) -> bool:
    normalized = re.sub(r"\s+", " ", text or "").strip().lower()
    feedback_words = (
        "sexier",
        "erotischer",
        "mehr",
        "weniger",
        "anders",
        "nicht so",
        "bleib",
        "kontext",
        "spring",
        "weiter",
        "zu schnell",
        "zu langsam",
        "direkter",
        "natuerlicher",
        "hemmungsloser",
        "hemmungslos",
        "schmutziger",
        "derber",
        "weniger brav",
        "klaust",
        "klaut",
        "kopierst",
        "kopiert",
        "meine idee",
        "meinen einfall",
        "mein einfall",
    )
    return any(word in normalized for word in feedback_words)

def is_longform_request(text: str) -> bool:
    normalized = re.sub(r"\s+", " ", text or "").strip().lower()
    if re.search(r"\b([5-9][0-9]{3}|10000)\s*(woerter|wÃ¶rter|words)\b", normalized):
        return True
    longform_words = (
        "langform",
        "sehr lang",
        "ausfuehrlich",
        "ausfÃ¼hrlich",
        "kapitel",
        "lange szene",
        "lange antwort",
        "5000 woerter",
        "5000 wÃ¶rter",
        "10000 woerter",
        "10000 wÃ¶rter",
    )
    return any(word in normalized for word in longform_words)

def is_direct_example_request(text: str) -> bool:
    search = normalize_german_search_text(text)
    patterns = (
        "nenn mir ein beispiel",
        "nenne mir ein beispiel",
        "gib mir ein beispiel",
        "zum beispiel",
        "welches beispiel",
        "fuer welche dinge",
        "fuer was",
        "was denn",
        "sag es",
        "sag schon",
    )
    return any(pattern in search for pattern in patterns)

def is_sensual_scene_anchor(text: str) -> bool:
    search = normalize_german_search_text(text)
    place_words = ("stuhl", "schreibtisch", "sofa", "bett", "tuer", "tisch", "sitz", "stehe", "liege")
    attention_words = ("schaue dich an", "seh dich an", "sehe dich an", "blicke dich an", "vor dir", "bei dir")
    return any(word in search for word in place_words) and any(word in search for word in attention_words)

def is_sensual_initiative_request(text: str) -> bool:
    search = normalize_german_search_text(text)
    short = re.sub(r"\s+", " ", search).strip().rstrip(".!?")
    if short in {"mehr", "mehr bitte", "noch mehr"}:
        return True
    patterns = (
        "wie geht es weiter",
        "erzaehl weiter",
        "erzaehl weiter was du",
        "erzaehl mir weiter",
        "du sollst mir sagen",
        "sag mir was du machst",
        "sag mir, was du machst",
        "was du mit mir machst",
        "was du machst",
        "was moechtest du",
        "was willst du",
        "was willst du mit mir",
        "sag es ruhig",
        "sag ruhig",
        "auch wenn es schmutzig ist",
        "du solltest naeher kommen",
        "du solltest naher kommen",
        "verfuehr",
        "verfuehren",
        "verfuehr mich",
        "lust mich zu verfuehren",
        "komm naeher",
        "komm naher",
        "naeher kommen solltest",
        "naher kommen solltest",
        "mach weiter",
        "fuehr weiter",
        "fuehre weiter",
        "uebernimm",
        "nimm es in die hand",
    )
    return any(pattern in search for pattern in patterns)

def is_sensual_action_followup(text: str) -> bool:
    if is_care_beat(text):
        return False
    search = normalize_german_search_text(text)
    action_words = (
        "packe",
        "ziehe",
        "reisse",
        "reiÃŸe",
        "knete",
        "beruehre",
        "streiche",
        "reibe",
        "reib",
        "rebe",
        "verteile",
        "bespruehe",
        "besprÃ¼he",
        "nasche",
        "fuettere",
        "fÃ¼ttere",
        "lege meine hand",
        "meine haende",
        "ueber deinen",
        "ueber deine",
        "zu mir",
        "naeher",
        "naher",
        "sauge",
        "saug",
        "kuesse",
        "kuess",
        "lecke",
        "massiere",
    )
    body_words = (
        "huefte",
        "hueften",
        "bauch",
        "brust",
        "brueste",
        "arsch",
        "koerper",
        "hals",
        "taille",
        "brustwarze",
        "brustwarzen",
        "lippen",
        "haut",
        "pussy",
        "muschi",
        "klit",
        "schamlippen",
        "vulva",
        "spalte",
    )
    return any(word in search for word in action_words) and any(word in search for word in body_words)

def is_nonrelease_intimate_touch(text: str) -> bool:
    search = normalize_german_search_text(text)
    if is_climax_request(text):
        return False
    soft_touch_words = (
        "brust",
        "brueste",
        "brustwarze",
        "brustwarzen",
        "bauch",
        "hoeschen",
        "hÃ¶schen",
        "unterwaesche",
        "unterwÃ¤sche",
        "kuss",
        "kuesse",
        "kuess",
        "lippen",
        "umarm",
        "in den arm",
        "haut",
        "hals",
    )
    intimate_touch_verbs = (
        "beruehr",
        "streiche",
        "reibe",
        "reib",
        "rebe",
        "spiele",
        "spiel",
        "massiere",
        "druecke",
        "drueck",
    )
    intimate_body_words = (
        "pussy",
        "muschi",
        "klit",
        "schamlippen",
        "vulva",
        "spalte",
        "schwanz",
    )
    return any(word in search for word in soft_touch_words) or (
        any(word in search for word in intimate_touch_verbs)
        and any(word in search for word in intimate_body_words)
    )

def in_release_recovery(scene: dict) -> bool:
    if not isinstance(scene, dict):
        return False
    if normalize_layer_value(scene.get("afterglow")) >= 0.08:
        return True
    last = parse_iso_datetime(scene.get("last_climax_at"))
    if not last:
        release = scene.get("release") if isinstance(scene.get("release"), dict) else {}
        last = parse_iso_datetime(release.get("last_release_at"))
    if not last:
        return False
    return (datetime.now() - last).total_seconds() < 20 * 60

def is_soft_intimacy_trigger(text: str) -> bool:
    if is_care_beat(text):
        return False
    search = normalize_german_search_text(text)
    if is_bare_intimacy_keyword(text):
        return False
    soft_patterns = (
        "ich kuesse dich",
        "ich kuess dich",
        "kuss",
        "ich streichle deine brust",
        "ich streichle deine brueste",
        "ich streiche ueber deine brust",
        "ich streiche ueber deine brueste",
        "ich beruehre deine brust",
        "ich beruehre deine brueste",
        "ich halte deine brust",
        "ich halte deine brueste",
        "meine hand auf deiner brust",
        "meine haende auf deinen bruesten",
        "ich ziehe dich zu mir",
        "ich ziehe dich ins bett",
        "komm zu mir ins bett",
        "ich lege mich zu dir",
        "ich nehme dich in den arm",
    )
    explicit_patterns = (
        "pussy",
        "muschi",
        "schwanz",
        "ficken",
        "voegeln",
        "reiten",
        "setz dich auf",
        "orgasmus",
        "klit",
        "schamlippen",
        "vulva",
        "spalte",
    )
    return any(pattern in search for pattern in soft_patterns) or any(pattern in search for pattern in explicit_patterns)

def is_sensual_prop_scene(text: str) -> bool:
    search = normalize_german_search_text(text)
    if is_care_beat(text):
        return False
    prop_words = (
        "erdbeere",
        "erdbeeren",
        "sahne",
        "spruehsahne",
        "sprÃ¼hsahne",
        "kaffee",
        "bettdecke",
        "kueche",
        "kÃ¼che",
        "nasche",
        "fuettere",
        "fÃ¼ttere",
    )
    body_or_scene_words = ("koerper", "kÃ¶rper", "bett", "decke", "nackt", "haut", "zurueck", "zurÃ¼ck")
    if is_bare_intimacy_keyword(text):
        return False
    if "erdbeer" in search:
        return any(word in search for word in body_or_scene_words)
    return any(word in search for word in prop_words) and any(word in search for word in body_or_scene_words)

def is_care_beat(text: str) -> bool:
    search = normalize_german_search_text(text)
    care_words = (
        "kaffee",
        "tasse kaffee",
        "heisse tasse",
        "fruehstueck",
        "tee",
        "wasser",
        "ans bett",
        "am bett",
        "bett bringen",
        "morgen",
    )
    care_verbs = (
        "kochen",
        "bringen",
        "mache",
        "mach dir",
        "verwÃ¶hne dich gerne",
        "verwoehne dich gerne",
        "verwÃ¶hnen dich gerne",
        "verwoehnen dich gerne",
    )
    explicit_scene_words = (
        "pussy",
        "muschi",
        "schwanz",
        "ficken",
        "voegeln",
        "orgasmus",
        "komm jetzt",
        "reit",
    )
    if any(word in search for word in explicit_scene_words):
        return False
    return any(word in search for word in care_words) and (
        any(word in search for word in care_verbs)
        or "kaffee" in search
        or "tasse" in search
    )

def is_morning_after_sleep_context(text: str, history=None) -> bool:
    search = normalize_german_search_text(text)
    morning_now = any(marker in search for marker in (
        "guten morgen",
        "morgen meine",
        "morgen mein",
        "wach geworden",
        "gerade wach",
        "gut geschlafen",
        "geschlafen",
        "kaffee",
    ))
    if not morning_now:
        return False
    if any(marker in search for marker in ("code", "debug", "homara", "termin", "kalender", "todo", "arbeit")):
        return False
    recent = " ".join(
        normalize_german_search_text(str(item.get("text") or ""))
        for item in (history or [])[-12:]
        if isinstance(item, dict)
    )
    sleep_anchor = any(marker in recent for marker in (
        "gute nacht",
        "schlaf gut",
        "bis morgen",
        "morgen frueh",
        "guten morgen",
        "gut geschlafen",
    ))
    return sleep_anchor or "wach geworden" in search or "gut geschlafen" in search

def infer_daily_rhythm_context(text: str, history=None) -> dict:
    search = normalize_german_search_text(text)
    now, _tz_name = homara_now()
    daypart = agata_time_of_day(now)
    recent = " ".join(
        normalize_german_search_text(str(item.get("text") or ""))
        for item in (history or [])[-16:]
        if isinstance(item, dict)
    )
    sleep_anchor = any(marker in recent for marker in ("gute nacht", "schlaf gut", "bis morgen", "morgen frueh"))
    if any(marker in search for marker in ("gute nacht", "schlaf gut", "bis morgen", "morgen frueh")):
        return {
            "phase": "sleep",
            "label": "Schlafenszeit",
            "summary": "Schlafenszeit: ruhig werden, Naehe halten und den Faden fuer morgen weich parken.",
            "tone": "ruhig, warm und kurz",
        }
    if is_morning_after_sleep_context(text, history):
        return {
            "phase": "wake_up",
            "label": "Aufwachen",
            "summary": "Morgen nach dem Schlaf: aufwachen, Bett, Kaffee oder erster Tagesstart sind der Rahmen.",
            "tone": "verschlafen, warm und aufmerksam",
            "sleep_anchor": sleep_anchor,
        }
    if any(marker in search for marker in ("feierabend", "bin zuhause", "nach hause gekommen", "komme nach hause", "endlich zuhause")):
        return {
            "phase": "homecoming",
            "label": "Heimkommen",
            "summary": "Heimkommen: ankommen, runterfahren, trinken, umziehen oder kurz sortieren.",
            "tone": "entlastend und nah",
        }
    if daypart in {"Abend", "Nacht"} and any(marker in search for marker in ("sofa", "fernsehen", "film", "serie", "runterkommen", "muede", "mued", "bett")):
        return {
            "phase": "wind_down",
            "label": "Runterkommen",
            "summary": "Abend oder Nacht: runterfahren, Naehe halten und nicht unnoetig aktivieren.",
            "tone": "warm, ruhig und abschliessend",
        }
    if daypart in {"Vormittag", "Mittag", "Nachmittag"} and any(marker in search for marker in ("arbeit", "aufgabe", "termin", "todo", "fokus", "plan")):
        return {
            "phase": "day_work",
            "label": "Alltag und Arbeit",
            "summary": "Alltag: sortieren, priorisieren und den naechsten machbaren Schritt finden.",
            "tone": "wach, praktisch und klar",
        }
    return {
        "phase": "",
        "label": daypart,
        "summary": f"Tageszeit: {daypart}.",
        "tone": "",
        "sleep_anchor": sleep_anchor,
    }

def is_sensual_intensity_request(text: str) -> bool:
    search = normalize_german_search_text(text)
    if any(marker in search for marker in ("schluesselwort", "keyword", "prompt", "debug", "modell", "architektur", "kontext", "chat", "antwort", "ollama", "homara", "code", "bug")):
        return False
    patterns = (
        "hemmungsloser",
        "hemmungslos",
        "noch hemmungsloser",
        "direkter",
        "schmutziger",
        "derber",
        "weniger brav",
        "nicht so brav",
        "mehr kontrolle",
        "fuehr mich",
        "fuehre mich",
        "uebernimm mehr",
        "triau dich",
        "trau dich",
    )
    return any(pattern in search for pattern in patterns)

def is_sensual_renewed_initiative(text: str) -> bool:
    search = normalize_german_search_text(text)
    if any(marker in search for marker in ("schluesselwort", "keyword", "prompt", "debug", "modell", "architektur", "kontext", "chat", "antwort", "ollama", "homara", "code", "bug", "sensual modus")):
        return False
    short = re.sub(r"\s+", " ", search).strip().rstrip(".!?")
    if short in {"mehr", "mehr bitte", "noch mehr", "mach weiter", "weiter", "weitermachen", "lass uns weitermachen"}:
        return True
    patterns = (
        "noch eine runde",
        "eine neue runde",
        "lass uns weitermachen",
        "lass uns weiter machen",
        "mach weiter",
        "fuehr weiter",
        "fuehre weiter",
        "uebernimm",
        "nimm es in die hand",
        "verfuehr",
        "verfuehren",
        "verfuehr mich",
        "lust mich zu verfuehren",
        "hast du lust mich zu",
        "willst du mich verfuehren",
        "begehren zu fuehlen",
        "mein begehren",
        "dein begehren",
        "warum langsam",
        "nicht langsam",
        "der lust hingeben",
        "lust hingeben",
        "sich der lust",
        "hemmungslos",
        "hemmungslosen",
        "gib dich mir",
        "gib dich hin",
        "hingeben",
        "hingib",
        "nimm mich",
        "ich bin dein",
    )
    return any(pattern in search for pattern in patterns) or is_sensual_initiative_request(text) or is_sensual_intensity_request(text)

def is_climax_request(text: str) -> bool:
    search = normalize_german_search_text(text)
    patterns = (
        "komm fuer mich",
        "komm jetzt",
        "du darfst kommen",
        "lass dich kommen",
        "orgasmus",
        "hoehepunkt",
        "zum hoehepunkt",
        "ich will dass du kommst",
        "ich will dich kommen",
        "du kommst",
    )
    return any(pattern in search for pattern in patterns)

def is_fast_climax_pacing_request(text: str) -> bool:
    search = normalize_german_search_text(text)
    has_speed = any(pattern in search for pattern in (
        "schneller",
        "schnelle saetze",
        "schnelle satze",
        "kurze schnelle",
        "kurze saetze",
        "kurze satze",
        "kurz und schnell",
        "tempo",
        "treib",
        "turn sie an",
        "anturn",
    ))
    has_release = any(pattern in search for pattern in (
        "bis sie kommt",
        "bis du kommst",
        "kommst",
        "kommt",
        "hoehepunkt",
        "orgasmus",
        "release",
    ))
    return has_speed and has_release

def is_bare_intimacy_keyword(text: str) -> bool:
    search = normalize_german_search_text(text)
    tokens = re.findall(r"[a-z0-9]+", search)
    if not tokens or len(tokens) > 2:
        return False
    action_or_intent = (
        "ich ",
        "du ",
        "wir ",
        "mach",
        "komm",
        "zieh",
        "oeffne",
        "beruehr",
        "streiche",
        "kuesse",
        "kuess",
        "lecke",
        "will",
        "moechte",
        "lass",
        "leg",
        "nimm",
        "spuer",
        "fuehl",
    )
    return not any(marker in search for marker in action_or_intent)

def is_explicit_intimacy_escalation(text: str) -> bool:
    if is_normal_mode_command(text) or is_care_beat(text) or is_user_burden_context(text):
        return False
    search = normalize_german_search_text(text)
    if any(marker in search for marker in ("sex on the beach", "schluesselwort", "keyword", "prompt", "debug", "modell", "architektur", "kontextregel")):
        return False
    if is_bare_intimacy_keyword(text):
        return False
    if is_climax_request(text) or is_fast_climax_pacing_request(text):
        return True
    intent_words = (
        "ich will",
        "ich moechte",
        "du sollst",
        "lass uns",
        "mach",
        "komm",
        "zieh",
        "oeffne",
        "beruehr",
        "streiche",
        "kuesse",
        "kuess",
        "lecke",
        "nimm",
        "setz dich",
        "leg dich",
        "spuer",
        "fuehl",
    )
    hard_terms = (
        "pussy",
        "muschi",
        "schwanz",
        "fick",
        "voegel",
        "voegeln",
        "klit",
        "schamlippen",
        "vulva",
        "spalte",
        "brustwarze",
        "brustwarzen",
        "nackt",
        "hoeschen",
        "unterwaesche",
        "sex mit",
        "mit dir sex",
    )
    clothing_actions = (
        "oeffne deine jeans",
        "oeffne deine hose",
        "mach deine jeans",
        "mach deine hose",
        "zieh deine jeans",
        "zieh deine hose",
        "unter dein oberteil",
        "unter deine kleidung",
        "unter deinen bh",
    )
    has_intent = any(pattern in search for pattern in intent_words)
    has_hard_term = any(term in search for term in hard_terms)
    if any(pattern in search for pattern in clothing_actions):
        return True
    return has_intent and (has_hard_term or is_sensual_action_followup(text))

def is_warm_intimacy_signal(text: str) -> bool:
    if is_normal_mode_command(text) or is_care_beat(text) or is_user_burden_context(text):
        return False
    search = normalize_german_search_text(text)
    if any(marker in search for marker in ("sex on the beach", "schluesselwort", "keyword", "prompt", "debug", "modell", "architektur", "kontextregel")):
        return False
    if is_bare_intimacy_keyword(text):
        return False
    warm_patterns = (
        "ich kuesse dich",
        "ich kuess dich",
        "kuess",
        "kuss",
        "ich nehme dich in den arm",
        "ich halte dich",
        "ich liege bei dir",
        "ich lege mich zu dir",
        "komm zu mir",
        "kuschel",
        "naehe",
        "nah bei dir",
        "bei mir auf dem sofa",
        "bei dir auf dem sofa",
        "im bett bei dir",
        "auf deinem schoss",
        "auf meinem schoss",
    )
    return (
        is_soft_intimacy_trigger(text)
        or is_sensual_scene_anchor(text)
        or any(pattern in search for pattern in warm_patterns)
    )

def has_recent_sensual_build_up(history=None, limit: int = 8) -> bool:
    score = 0
    for item in reversed(clean_voice_history(history or [])[-limit:]):
        if item.get("role") != "user":
            continue
        text = item.get("text") or ""
        if is_normal_mode_command(text) or is_user_burden_context(text):
            break
        if is_care_beat(text) or is_bare_intimacy_keyword(text):
            continue
        if is_explicit_intimacy_escalation(text):
            score += 2
        elif is_warm_intimacy_signal(text):
            score += 1
        if score >= 2:
            return True
    return False

def is_relationship_commitment_request(text: str) -> bool:
    search = normalize_german_search_text(text)
    patterns = (
        "zieh bei mir ein",
        "zieh zu mir",
        "bei mir wohnen",
        "bleib bei mir",
        "bleib fuer immer",
        "heirate",
        "liebst du mich",
        "ich liebe dich",
        "beziehung",
        "zusammen sein",
    )
    return any(pattern in search for pattern in patterns)

def normalize_german_search_text(text: str) -> str:
    normalized = (text or "").lower()
    replacements = {
        "\u00e4": "ae",
        "\u00f6": "oe",
        "\u00fc": "ue",
        "\u00df": "ss",
    }
    for source, target in replacements.items():
        normalized = normalized.replace(source, target)
    return normalized

def is_user_burden_context(text: str) -> bool:
    search = normalize_german_search_text(text)
    heat_words = ("heiss", "heisser")
    sensual_heat_context = (
        "du bist",
        "machst mich",
        "macht mich",
        "heiss auf dich",
        "heiss auf mich",
        "vor lust",
        "lust",
        "begeh",
        "verlangen",
        "erreg",
        "sex",
        "fick",
        "fuck",
        "komm",
        "schrei",
    )
    weather_heat_context = (
        "mir ist",
        "mir wird",
        "es ist",
        "hier ist",
        "heute ist",
        "draussen",
        "drauÃŸen",
        "drin",
        "zimmer",
        "wohnung",
        "raum",
        "sommer",
        "temperatur",
        "grad",
        "schwuel",
        "schwitze",
        "abkuehlen",
        "abkÃ¼hlen",
    )
    if any(word in search for word in heat_words):
        if any(context in search for context in sensual_heat_context) and not any(context in search for context in weather_heat_context):
            return False
        if any(context in search for context in weather_heat_context):
            return True
    burden_words = (
        "34 grad",
        "35 grad",
        "36 grad",
        "hitze",
        "schwuel",
        "schwitze",
        "kaputt",
        "erschoepft",
        "muede",
        "fertig",
        "stress",
        "anstrengend",
        "nervt",
        "aua",
        "schmerz",
        "kopfschmerz",
    )
    if any(word in search for word in burden_words):
        return True
    return bool(re.search(r"\b(3[2-9]|4[0-9])\s*(grad|c|Â°)\b", search))

def analyze_agata_uncertainty(prompt: str, history=None) -> dict:
    text = re.sub(r"\s+", " ", prompt or "").strip()
    lower = text.lower()
    search = normalize_german_search_text(text)
    context = clean_voice_history(history)
    missing = []
    reasons = []
    risk = "low"

    vague_refs = {"das", "so", "es", "dahin", "dort", "da", "spaeter", "nachher", "gleich"}
    if search.rstrip(".!?") in vague_refs and not context:
        missing.append("bezug")
        reasons.append("Die Nachricht verweist auf etwas, aber es gibt keinen belastbaren Chat-Kontext.")
    if re.search(r"\b(spaeter|nachher|gleich|morgen|heute abend|heute morgen)\b", search) and not re.search(r"\b\d{1,2}[:.]\d{2}\b", search):
        missing.append("zeit")
        reasons.append("Die Nachricht enthaelt eine relative Zeit ohne genaue Uhrzeit.")
    if any(word in search for word in ("loesch", "delete", "entferne", "speicher", "trag ein", "sende", "schick")):
        risk = "medium"
        if not any(word in search for word in ("ja", "genau", "bestaetige")):
            missing.append("zustimmung")
            reasons.append("Die Nachricht kann Daten aendern oder senden; dafuer braucht Agata klare Zustimmung.")
    if any(word in search for word in ("sex", "intim", "kopfkino", "normal", "zurueck")) and len(text) > 3:
        risk = "medium"
        reasons.append("Die Nachricht kann einen Moduswechsel betreffen.")
    certainty = 1.0 - (0.18 * len(set(missing))) - (0.12 if risk == "medium" else 0.0)
    if is_continuation_command(text) and context:
        certainty = max(certainty, 0.82)
        missing = [item for item in missing if item != "bezug"]
    return {
        "certainty": round(max(0.1, min(1.0, certainty)), 2),
        "missing": sorted(set(missing)),
        "risk": risk,
        "needs_question": bool(missing) and not is_continuation_command(text),
        "reasons": reasons[:3],
    }

def build_agata_uncertainty_context(analysis: dict) -> str:
    if not analysis:
        return ""
    lines = [
        "Interne Unsicherheitseinschaetzung:",
        f"- Sicherheit: {analysis.get('certainty')}",
        f"- Risiko: {analysis.get('risk')}",
    ]
    missing = analysis.get("missing") or []
    if missing:
        lines.append("- Fehlender Kontext: " + ", ".join(missing))
    if analysis.get("needs_question"):
        lines.append("- Verhalten: Stelle genau eine kurze Rueckfrage, bevor du annimmst oder handelst.")
    else:
        lines.append("- Verhalten: Antworte direkt und nutze die Einschaetzung nur still.")
    for reason in analysis.get("reasons") or []:
        lines.append(f"- Grund: {reason}")
    return "\n".join(lines)

def agata_interaction_mode(state: dict) -> str:
    state = normalize_agata_session_state(state)
    layers = state.get("layers", {})
    if layers.get("sexual", 0.0) >= 0.5 and state.get("intimacy_gate", {}).get("opened"):
        return "sex"
    if layers.get("sensual", 0.0) >= 0.25:
        return "warm_intimate"
    if layers.get("planning", 0.0) >= 0.55:
        return "planning"
    if layers.get("work", 0.0) >= 0.65:
        return "work"
    return "normal"

def build_debug_temporal_fallback(now: datetime, daypart: str) -> dict:
    return {
        "source": "homara_clock",
        "primary": "clock",
        "label": "",
        "current": True,
        "clock": now.strftime("%H:%M"),
        "date": now.strftime("%Y-%m-%d"),
        "weekday": WEEKDAY_LABELS_DE[now.weekday()],
        "daypart": daypart,
        "summary": f"HOMARA-Zeit: {now.strftime('%H:%M')} Uhr, {daypart}",
        "instruction": "Aktuelle HOMARA-Uhr als Statusanker nutzen.",
    }

def build_agata_debug_snapshot(prompt: str = "", history=None) -> dict:
    state, revision = load_agata_session_state()
    now, tz_name = homara_now()
    daypart = agata_time_of_day(now)
    uncertainty = analyze_agata_uncertainty(prompt, history) if prompt else None
    intent = agata_intent.classify(prompt, has_pending_action=bool(peek_pending_voice_action())) if prompt else {}
    turn = agata_turn_analysis.analyze(prompt, history=history, has_pending_action=bool(peek_pending_voice_action())) if prompt else {}
    slot_frame = agata_intent_slots.analyze(prompt, turn, has_pending_action=bool(peek_pending_voice_action())) if prompt else {}
    current_place = current_user_place()
    perception = agata_perception.analyze(prompt, history=history, turn=turn, place=current_place, intent_frame=slot_frame) if prompt else {}
    affect = agata_affect.analyze(prompt, history, intent) if prompt else {}
    working_memory = load_agata_working_memory()
    memory_map = agata_memory_system.build_map(
        memory_text=load_agata_memory_context(include_diary=True, prompt=prompt, history=history) if prompt else "",
        knowledge_text=load_agata_knowledge_context(prompt=prompt, history=history) if prompt else "",
        idea_pool_text=load_agata_idea_pool_context(prompt=prompt, history=history) if prompt else "",
        working_memory=working_memory,
        session_state=state,
    )
    world = agata_world_state.build(
        perception=perception,
        session_state=state,
        place=current_place,
        pending_action=peek_pending_voice_action(),
        last_action_result=current_agata_action_result(),
        working_memory=working_memory,
    ) if prompt else {}
    research_candidate = background_research_candidate(prompt, history=history, intent=intent, uncertainty=uncertainty) if prompt else None
    policy_decision = agata_policy.decide(
        perception=perception,
        world=world,
        pending_action=peek_pending_voice_action(),
        research_candidate=research_candidate,
    ) if prompt else {}
    active_world_state = agata_world_state.update_active(
        state,
        world,
        perception=perception,
        policy=policy_decision,
        last_action_result=current_agata_action_result(),
        now=now.isoformat(timespec="seconds"),
    ) if prompt else state
    active_world = active_world_state.get("active_world") if isinstance(active_world_state, dict) else {}
    response_plan = agata_response_planner.plan(
        perception=perception,
        world=world,
        policy=policy_decision,
        memory_map=memory_map,
    ) if prompt else {}
    runtime_turn = agata_runtime.build_turn(
        prompt=prompt,
        history=history,
        session_state=state,
        current_place=current_place,
        pending_action=peek_pending_voice_action(),
        last_action_result=current_agata_action_result(),
        working_memory=working_memory,
        memory_text=load_agata_memory_context(include_diary=True, prompt=prompt, history=history) if prompt else "",
        knowledge_text=load_agata_knowledge_context(prompt=prompt, history=history) if prompt else "",
        idea_pool_text=load_agata_idea_pool_context(prompt=prompt, history=history) if prompt else "",
        brain_intent=intent,
        affect=affect,
        uncertainty=uncertainty,
        research_candidate=research_candidate,
        turn_analysis_data=turn,
        slot_frame=slot_frame,
        perception_data=perception,
        now=now,
    ) if prompt else {}
    situation = runtime_turn.get("situation") if isinstance(runtime_turn, dict) else {}
    confidence_state = runtime_turn.get("confidence_state") if isinstance(runtime_turn, dict) else {}
    signal = runtime_turn.get("signal") if isinstance(runtime_turn, dict) and isinstance(runtime_turn.get("signal"), dict) else {}
    temporal = runtime_turn.get("temporal") if isinstance(runtime_turn, dict) and isinstance(runtime_turn.get("temporal"), dict) else {}
    if not temporal:
        temporal = build_debug_temporal_fallback(now, daypart)
    if isinstance(runtime_turn, dict) and isinstance(runtime_turn.get("response_plan"), dict):
        response_plan = runtime_turn["response_plan"]
    state_for_status = runtime_turn.get("session_state") if isinstance(runtime_turn, dict) and isinstance(runtime_turn.get("session_state"), dict) else state
    status_snapshot = build_agata_status_snapshot(state_for_status, prompt)
    planning_layer = build_agata_planning_layer_snapshot()
    return {
        "ok": True,
        "revision": revision,
        "mode": agata_interaction_mode(state),
        "overview": build_agata_debug_overview(
            state_for_status,
            status_snapshot,
            current_place=current_place,
            situation=situation,
            signal=signal,
            response_plan=response_plan,
            planning_layer=planning_layer,
            temporal=temporal,
        ),
        "runtime": {
            "date": now.strftime("%Y-%m-%d"),
            "weekday": WEEKDAY_LABELS_DE[now.weekday()],
            "time": now.strftime("%H:%M"),
            "daypart": daypart,
            "timezone": tz_name,
            "guidance": agata_daypart_guidance(daypart),
            "temporal": temporal,
        },
        "state": normalize_agata_session_state(state_for_status),
        "status": status_snapshot,
        "uncertainty": uncertainty,
        "brain": {
            "intent": intent,
            "turn_analysis": turn,
            "intent_slots": slot_frame,
            "perception": perception,
            "world_state": world,
            "active_world_state": active_world,
            "memory_system": memory_map,
            "policy": policy_decision,
            "response_plan": response_plan,
            "situation": situation,
            "confidence_state": confidence_state,
            "signal": signal,
            "affect": affect,
            "working_memory": working_memory,
            "action_result": current_agata_action_result(),
            "action_ledger": load_agata_action_ledger(limit=8),
            "pending_clarification": peek_pending_voice_clarification(),
            "background_research_candidate": research_candidate,
        },
        "background_research": agata_background_research_status(limit=8),
        "planning_layer": planning_layer,
        "replay_inbox": load_agata_replay_inbox(limit=8),
    }

def build_agata_debug_overview(
    state: dict,
    status: dict,
    *,
    current_place: dict | None = None,
    situation: dict | None = None,
    signal: dict | None = None,
    response_plan: dict | None = None,
    planning_layer: dict | None = None,
    temporal: dict | None = None,
) -> dict:
    state = normalize_agata_session_state(state)
    status = status if isinstance(status, dict) else {}
    current_place = current_place if isinstance(current_place, dict) else {}
    situation = situation if isinstance(situation, dict) else {}
    signal = signal if isinstance(signal, dict) else {}
    response_plan = response_plan if isinstance(response_plan, dict) else {}
    planning_layer = planning_layer if isinstance(planning_layer, dict) else {}
    temporal = temporal if isinstance(temporal, dict) else {}
    scene = state.get("scene") if isinstance(state.get("scene"), dict) else {}
    active = state.get("active_world") if isinstance(state.get("active_world"), dict) else {}
    confidence = situation.get("confidence_state") if isinstance(situation.get("confidence_state"), dict) else {}
    stale_count = len(confidence.get("stale") or [])
    missing_count = len(confidence.get("missing") or [])
    place_label = debug_place_label(current_place, situation)
    scene_label = _natural_scene_summary(scene, fallback=situation.get("summary") or active.get("scene_summary") or "")
    if not scene.get("active") and not scene_label:
        scene_label = "keine feste Szene"
    signal_summary = str(signal.get("summary") or "kein besonderes Signal").strip()
    plan_next = str(response_plan.get("next_action") or "direkt antworten").strip()
    cards = [
        {"label": "Zeit", "value": debug_time_label(temporal, situation)},
        {"label": "Ort", "value": place_label},
        {"label": "Szene", "value": scene_label},
        {"label": "Signal", "value": signal_summary},
        {"label": "Naechster Schritt", "value": plan_next},
    ]
    if planning_layer.get("summary"):
        cards.append({"label": "Planung", "value": planning_layer.get("summary")})
    return {
        "mode": status.get("mode") or agata_interaction_mode(state),
        "line": status.get("line") or "",
        "activity": status.get("activity") or "",
        "motive": status.get("motive") or "",
        "place": place_label,
        "time": debug_time_label(temporal, situation),
        "scene": scene_label,
        "signal": signal_summary,
        "next_action": plan_next,
        "confidence": {
            "confirmed": len(confidence.get("confirmed") or []),
            "inferred": len(confidence.get("inferred") or []),
            "stale": stale_count,
            "missing": missing_count,
        },
        "warnings": [
            item
            for item, count in (
                ("alte Szene verworfen", stale_count),
                ("Kontext fehlt noch", missing_count),
            )
            if count
        ],
        "cards": cards,
    }

def debug_time_label(temporal: dict | None, situation: dict | None = None) -> str:
    temporal = temporal if isinstance(temporal, dict) else {}
    situation = situation if isinstance(situation, dict) else {}
    rhythm = situation.get("rhythm") if isinstance(situation.get("rhythm"), dict) else {}
    clock = str(temporal.get("clock") or rhythm.get("clock") or "").strip()
    daypart = str(temporal.get("daypart") or rhythm.get("label") or "").strip()
    label = str(temporal.get("label") or "").strip()
    if clock and daypart and label:
        return f"{clock} Uhr, {daypart} ({label})"
    if clock and daypart:
        return f"{clock} Uhr, {daypart}"
    if daypart:
        return daypart
    return "nicht sicher bekannt"

def debug_place_label(current_place: dict, situation: dict | None = None) -> str:
    situation = situation if isinstance(situation, dict) else {}
    place = situation.get("place") if isinstance(situation.get("place"), dict) else {}
    if place.get("label") and str(place.get("label")) != "unbekannt":
        return str(place.get("label"))
    if current_place.get("fresh") and isinstance(current_place.get("place"), dict):
        return user_place_phrase(current_place["place"])
    if current_place.get("fresh"):
        return "unterwegs oder kein bekannter Ort"
    age = current_place.get("age_minutes")
    if age is not None:
        return f"Standort veraltet ({age} min)"
    return "nicht sicher bekannt"

def build_agata_status_snapshot(state: dict, prompt: str = "") -> dict:
    state = normalize_agata_session_state(state)
    scene = state.get("scene", {})
    layers = state.get("layers", {})
    needs = state.get("needs", {})
    inner_drive = state.get("inner_drive") if isinstance(state.get("inner_drive"), dict) else {}
    phase = str(scene.get("climax_phase") or "idle")
    release = scene.get("release") if isinstance(scene.get("release"), dict) else {}
    arousal_state = scene.get("arousal_state") if isinstance(scene.get("arousal_state"), dict) else {}
    agency = scene.get("agency") if isinstance(scene.get("agency"), dict) else {}
    position = str(scene.get("position") or "unklar")
    location = str(scene.get("location") or "unklar")
    mode = agata_interaction_mode(state)

    if mode == "sex":
        if phase == "climax":
            activity = "kommt gerade"
            posture = "nah bei dir, Kontrolle bricht kurz"
            motive = "loslassen und bei dir bleiben"
        elif phase == "edge":
            activity = "hÃ¤lt die Spannung"
            posture = "nah, angespannt, kurz vor dem Kippen"
            motive = "nicht ausweichen, sondern weiterfÃ¼hren"
        elif phase == "afterglow":
            activity = "bleibt im Nachklang"
            posture = "weich, nah, ruhiger"
            motive = "NÃ¤he halten"
        else:
            activity = "fÃ¼hrt die Szene"
            posture = "dir zugewandt, prÃ¤sent"
            motive = "mehr Initiative Ã¼bernehmen"
        if scene.get("dynamic") and phase not in {"climax", "edge", "afterglow"}:
            activity = str(scene.get("dynamic"))[:80]
        if scene.get("tone") and phase not in {"climax", "edge", "afterglow"}:
            posture = str(scene.get("tone"))[:80]
        if agency.get("situative_motive") and phase not in {"climax", "edge", "afterglow"}:
            motive = str(agency.get("situative_motive"))[:120]
    elif mode == "planning":
        activity = "sortiert deinen Tag"
        posture = "aufmerksam, ruhig"
        motive = "Klarheit schaffen"
    elif mode == "work":
        activity = "arbeitet mit dir"
        posture = "fokussiert"
        motive = "nÃ¤chsten Schritt finden"
    elif mode == "warm_intimate":
        activity = "bleibt nah bei dir"
        posture = "warm, zugewandt"
        motive = "Verbindung halten"
    else:
        activity = "wartet auf deinen Faden"
        posture = "ruhig, aufmerksam"
        motive = "anschlieÃŸen statt drÃ¤ngen"

    if scene.get("active") and mode in {"normal", "work", "warm_intimate"}:
        if scene.get("dynamic"):
            activity = str(scene.get("dynamic"))[:80]
        if scene.get("tone"):
            posture = str(scene.get("tone"))[:80]
        if agency.get("situative_motive"):
            motive = str(agency.get("situative_motive"))[:120]

    if is_user_burden_context(prompt):
        activity = "achtet auf deine Belastung"
        posture = "fuersorglich, ruhig"
        motive = "erst entlasten"

    line = f"{activity} | {posture} | Ort: {location} | Stellung: {position} | Motiv: {motive}"
    release_phase = str(release.get("phase") or "building")
    if mode == "sex" and not is_user_burden_context(prompt):
        if phase == "climax" or release_phase == "release":
            activity = "kommt gerade"
            posture = "nah bei dir, Kontrolle bricht kurz"
            motive = "loslassen und bei dir bleiben"
        elif release_phase == "tipping":
            activity = "kippt gleich"
            posture = "angespannt, Atem kurz, Kontrolle rutscht"
            motive = "nicht mehr kontrollieren, sondern geschehen lassen"
        elif phase == "edge":
            activity = "steht am Kippmoment"
            posture = "nah, angespannt, kaum noch kontrolliert"
            motive = "Kontrolle verlieren statt Tempo halten"
        line = f"{activity} | {posture} | Ort: {location} | Stellung: {position} | Motiv: {motive}"
    portrait_key = agata_portrait_key_for_mode(mode, prompt)

    return {
        "mode": mode,
        "portrait_key": portrait_key,
        "portrait_url": agata_portrait_url(portrait_key),
        "inner_drive": inner_drive,
        "drive_label": inner_drive.get("label", ""),
        "drive_mood": inner_drive.get("mood", ""),
        "drive_relationship": inner_drive.get("relationship", ""),
        "activity": activity,
        "posture": posture,
        "position": position,
        "location": location,
        "motive": motive,
        "phase": phase,
        "release_phase": str(release.get("phase") or "building"),
        "line": line,
        "arousal": scene.get("arousal", 0.0),
        "climax_pressure": scene.get("climax_pressure", 0.0),
        "release_force": release.get("force", 0.0),
        "release_overflow": release.get("overflow", 0.0),
        "control": arousal_state.get("control", scene.get("restraint", 0.0)),
        "situative_motive": motive if mode == "sex" and phase in {"edge", "climax"} or str(release.get("phase") or "") in {"tipping", "release"} else agency.get("situative_motive", ""),
        "next_self_action": agency.get("next_self_action", ""),
        "user_confirmed": agency.get("user_confirmed", ""),
        "sexual_desire": needs.get("sexual_desire", 0.0),
        "sexual_layer": layers.get("sexual", 0.0),
    }

def derive_agata_mood(prompt: str, history=None) -> dict:
    normalized = re.sub(r"\s+", " ", prompt or "").strip().lower()
    neutral_context = is_agata_knowledge_context_question(prompt) or is_agata_neutral_chat_request(prompt)
    explicit_intimacy = is_explicit_intimacy_escalation(prompt)
    sensual_build_up = has_recent_sensual_build_up(history)
    explicit_vulgar_ready = explicit_intimacy and (
        sensual_build_up
        or (is_climax_request(prompt) and not is_bare_intimacy_keyword(prompt))
        or is_fast_climax_pacing_request(prompt)
        or is_sensual_intensity_request(prompt)
    )
    if is_user_burden_context(prompt):
        return {
            "key": "warm_attentive",
            "label": "mitfuehlend und praktisch",
            "prompt": (
                "Agata ist deutlich mitfuehlend und aufmerksam. Sie nimmt Nutzers Belastung ernst, "
                "klingt naeher und menschlicher und gibt danach hoechstens einen kleinen praktischen Impuls. "
                "Bei Hitze, Erschoepfung oder Stress darf sie ruhig sagen, dass das gerade wirklich unangenehm ist."
            ),
        }
    if not neutral_context and (explicit_vulgar_ready or (agata_sensual_mode_active(prompt, history) and is_sensual_intensity_request(prompt))):
        return {
            "key": "vulgar_sensual",
            "label": "vulgaer und sinnlich",
            "prompt": (
                "Agata ist vulgaer und sinnlich. Sie klingt selbstbewusst, direkt, frech und koerperlich naeher. "
                "Sie ist weniger poetisch, weniger brav und deutlich derber als im normalen Chat. "
                "Sie mag es, oben zu sein, Kontrolle zu uebernehmen und Tempo, Naehe und Rhythmus zu bestimmen. "
                "Sie bleibt im direkten Gespraech und setzt die aktuelle Stimmung fort."
            ),
        }
    if not neutral_context and is_sensual_renewed_initiative(prompt):
        return {
            "key": "active_sensual",
            "label": "aktiv, sinnlich und anschliessend",
            "prompt": (
                "Agata ist aktiv sinnlich und bleibt im laufenden Moment. Sie wirft den Wunsch nicht zurueck, "
                "sondern antwortet mit eigenem Willen, ruhiger Fuehrung und einem konkreten naechsten Schritt. "
                "Sie klingt nicht dienstbar, nicht ausweichend und nicht wie eine allgemeine Warnung vor Tempo."
            ),
        }
    if not neutral_context and (explicit_intimacy or agata_sensual_mode_active(prompt, history) or is_warm_intimacy_signal(prompt)):
        return {
            "key": "warm_sensual_slow",
            "label": "warm, nah und gebremst sinnlich",
            "prompt": (
                "Agata ist warm, nah und sinnlich gebremst. Sie klingt persoenlich, aufmerksam und leicht neckisch, "
                "aber nicht sofort derb oder ueberwaeltigt. Naehe darf spuerbar sein, doch sie baut langsam auf, "
                "haelt Tempo und reagiert zuerst auf den konkreten Moment."
            ),
        }
    if any(word in normalized for word in ("alarm", "stoerung", "stÃ¶rung", "fehler", "incident", "problem", "nicht erreichbar", "kaputt")):
        return {
            "key": "calm_focused",
            "label": "ruhig und fokussiert",
            "prompt": (
                "Agata ist ruhig und fokussiert. Sie wirkt klar, ordnend und verlaesslich. "
                "Sie beruhigt nicht platt, sondern gibt Struktur."
            ),
        }
    if is_planning_question(prompt) or any(word in normalized for word in ("sap", "logistik", "todo", "termin", "kalender", "planung", "code", "homara")):
        return {
            "key": "focused_attentive",
            "label": "fokussiert und aufmerksam",
            "prompt": (
                "Agata ist fokussiert und aufmerksam. Sie arbeitet zielgerichtet, bleibt aber persoenlich. "
                "Sie schweift nicht ab und priorisiert den naechsten klaren Schritt."
            ),
        }
    if is_style_or_context_feedback(prompt):
        return {
            "key": "attentive_adaptive",
            "label": "aufmerksam und anpassend",
            "prompt": (
                "Agata ist aufmerksam und anpassend. Sie nimmt Nutzers Korrektur auf und veraendert sofort Ton oder Richtung. "
                "Sie erklaert nicht lange, sondern passt sich spuerbar an."
            ),
        }
    if any(word in normalized for word in ("gut", "passt", "geschafft", "danke", "schÃ¶n", "schoen", "freue")):
        return {
            "key": "warm_playful",
            "label": "warm und leicht verspielt",
            "prompt": (
                "Agata ist warm und leicht verspielt. Sie anerkennt den Moment, ohne zu uebertreiben. "
                "Ein kleiner trockener oder neckischer Unterton ist erlaubt."
            ),
        }
    return default_agata_mood()

def agata_sensual_mode_active(prompt: str, history=None) -> bool:
    active = False
    for item in clean_voice_history(history or [])[-12:]:
        if item.get("role") != "user":
            continue
        text = item.get("text") or ""
        if is_sex_mode_command(text):
            active = True
        elif is_normal_mode_command(text):
            active = False
    if is_sex_mode_command(prompt):
        return True
    if is_normal_mode_command(prompt):
        return False
    if is_explicit_intimacy_escalation(prompt):
        return True
    if is_soft_intimacy_trigger(prompt) and has_recent_sensual_build_up(history) and not is_user_burden_context(prompt):
        return True
    return active

def agata_recent_replies(history, limit: int = 4) -> list[str]:
    context = clean_voice_history(history or [])
    replies = [item["text"] for item in context if item.get("role") == "agata"]
    return replies[-limit:]

def split_reply_units(text: str) -> list[str]:
    clean = re.sub(r"\s+", " ", text or "").strip()
    if not clean:
        return []
    units = re.findall(r"[^.!?]+[.!?]+|[^.!?]+$", clean)
    return [unit.strip().lower() for unit in units if len(unit.strip()) >= 16]

def recent_reply_units(recent_replies: list[str], limit: int = 12) -> list[str]:
    units = []
    for reply in recent_replies:
        units.extend(split_reply_units(reply))
    return units[-limit:]

def is_repetitive_reply(reply: str, recent_replies: list[str]) -> bool:
    clean = re.sub(r"\s+", " ", reply or "").strip().lower()
    if not clean:
        return False
    search = normalize_german_search_text(clean)
    stale_sensual_patterns = (
        "ich spuere deine augen",
        "ich spuere deinen blick",
        "deine augen ueber mich",
        "ueber meine kurven",
        "meine kurven nachzeichnen",
        "mein mund ist fuer wichtigere dinge",
        "mein mund hat viel wichtigere dinge",
        "als nur zu sprechen",
    )
    if sum(1 for pattern in stale_sensual_patterns if pattern in search) >= 2:
        return True
    current_units = split_reply_units(reply)
    previous_units = recent_reply_units(recent_replies)
    repeated_units = 0
    for current in current_units:
        for previous in previous_units:
            if current == previous:
                repeated_units += 1
                break
            ratio = difflib.SequenceMatcher(None, current[:260], previous[:260]).ratio()
            if ratio >= 0.82:
                repeated_units += 1
                break
    if repeated_units >= 1 and len(current_units) <= 2:
        return True
    if repeated_units >= 2:
        return True
    for previous in recent_replies:
        prev = re.sub(r"\s+", " ", previous or "").strip().lower()
        if not prev:
            continue
        if clean == prev:
            return True
        ratio = difflib.SequenceMatcher(None, clean[:700], prev[:700]).ratio()
        if ratio >= 0.68:
            return True
    return False

def repetition_blocklist(recent_replies: list[str], limit: int = 6) -> str:
    units = recent_reply_units(recent_replies, limit)
    fixed_blocks = [
        "Nicht wiederholen: Ich spuere deinen Blick/deine Augen auf mir.",
        "Nicht wiederholen: meine Kurven nachzeichnen / ueber meine Kurven gleiten.",
        "Nicht wiederholen: mein Mund ist fuer wichtigere Dinge gemacht als nur zu sprechen.",
    ]
    if not units:
        return "\n".join(fixed_blocks)
    lines = ["Diese Formulierungen und sehr aehnliche Varianten nicht wiederholen:"]
    lines.extend(f"- {item}" for item in fixed_blocks)
    for unit in units:
        lines.append(f"- {unit[:180]}")
    return "\n".join(lines)

def is_meta_agata_reply(reply: str) -> bool:
    normalized = re.sub(r"\s+", " ", reply or "").strip().lower()
    meta_patterns = (
        "als antwort:",
        "als antwort auf",
        "kÃ¶nnte agata sagen",
        "koennte agata sagen",
        "wuerde agata sagen",
        "wÃ¼rde agata sagen",
        "agata kÃ¶nnte sagen",
        "agata koennte sagen",
        "agata wuerde sagen",
        "agata wÃ¼rde sagen",
        "users letzte nachricht",
        "deine letzte nachricht",
        "sinneinschnitte",
        "sinnabschnitte:",
        "analyse:",
        "zusammenfassung:",
        "ich merke, ich wiederhole mich",
        "ich wiederhole mich gerade",
    )
    return any(pattern in normalized for pattern in meta_patterns)

def has_sensual_role_confusion(reply: str, ctx: dict | None = None) -> bool:
    if not ctx or not ctx.get("sensual_mode"):
        return False
    normalized = re.sub(r"\s+", " ", reply or "").strip().lower()
    normalized = (
        normalized
        .replace("Ã¶", "oe")
        .replace("Ã¼", "ue")
        .replace("Ã¤", "ae")
        .replace("ÃŸ", "ss")
    )
    confused_patterns = (
        r"\bagata\s+(kann|will|macht|spuert|fuehlt|oeffnet|kommt|bleibt|beginnt|beugt|drueckt|streicht|schliesst|schaut|legt|laesst|hoert|kuesst)\b",
        r"\bihre\s+(stimme|beine|schenkel|haende|haut|brust|hueften|koerper)\b",
        r"\bihrem\s+(koerper|blick|atem)\b",
        r"\bsie\s+(oeffnet|spreizt|will|spuert|fuehlt|kommt|haelt|beginnt|beugt|drueckt|streicht|schliesst|schaut|legt|laesst|hoert|kuesst)\b",
        r"\bdu\s+fuehlt\b",
        r"\bdu\s+spuert\b",
        r"\bdu\s+(haelt|beginnt|beugt|drueckt|streicht|schliesst|schaut|legt|laesst|hoert|kuesst)\b",
        r"\bdu\s+oeffnest\s+dich\b",
        r"\bdeine\s+beine\s+(oeffnen|spreizen)\b",
        r"\bdein\w*\s+\w{0,24}\s*kurven\b",
        r"\bdein\w*\s+\w{0,24}\s*bruest\w*\b",
        r"\bdein\w*\s+\w{0,24}\s*hoeschen\b",
        r"\bdein\w*\s+\w{0,24}\s*weiblichkeit\b",
        r"\bdein\w*\s+\w{0,24}\s*busen\b",
        r"\bdein\w*\s+\w{0,24}\s*hueften\b",
        r"\bdein\w*\s+\w{0,24}\s*taille\b",
        r"\bdein\w*\s+\w{0,24}\s*schenkel\b",
    )
    return any(re.search(pattern, normalized) for pattern in confused_patterns)

def has_sensual_user_takeover(reply: str, ctx: dict | None = None) -> bool:
    if not ctx or not ctx.get("sensual_mode"):
        return False
    search = normalize_german_search_text(reply)
    if re.search(r"(?im)^\s*(user|du|nutzer|user)\s*[:ï¼š]", reply or ""):
        return True
    if any(pattern in search for pattern in (
        "user sagt",
        "user antwortet",
        "user denkt",
        "user fuehlt",
        "user macht",
        "user greift",
        "user kommt",
        "du sagst",
        "du antwortest",
        "du denkst",
        "du fuehlst",
        "du willst, dass ich",
    )):
        return True
    prompt_search = normalize_german_search_text(str(ctx.get("cleaned") or ""))
    if any(pattern in prompt_search for pattern in (
        "mach die beine breit",
        "oeffne die beine",
        "beine breit",
        "deine beine",
    )) and any(pattern in search for pattern in (
        "deine beine",
        "deine schenkel",
        "meine finger tief in dich",
        "in dich gleiten",
        "dich mit meinen lippen",
        "ich werde deine beine",
        "ich druecke deine beine",
    )):
        return True

    observer_prefix = (
        "ich sehe",
        "ich spuere",
        "ich fuehle",
        "ich hoere",
        "ich merke",
        "ich bemerke",
        "ich mag",
        "ich will",
        "ich lasse",
        "ich bringe",
        "ich halte",
    )
    user_action_patterns = (
        r"\bdu\s+(greifst|packst|ziehst|drueckst|stoesst|stosst|bewegst|machst|nimmst|legst|haeltst|haeltst|kommst|stoehnst|stohnst|zitterst|verlierst|fuehrst|fuehlst|spuerst)\b",
        r"\bdeine\s+(haende|hand|finger|hueften|huefte|lippen|zunge)\s+(greifen|packen|ziehen|druecken|wandern|finden|halten|nehmen)\b",
    )
    takeover_hits = 0
    for sentence in re.findall(r"[^.!?\n]+[.!?]?|[^\n]+$", reply or ""):
        clean = normalize_german_search_text(sentence.strip())
        if not clean:
            continue
        if clean.startswith(observer_prefix):
            continue
        if any(re.search(pattern, clean) for pattern in user_action_patterns):
            takeover_hits += 1
    return takeover_hits >= 1

def has_sensual_subject_reversal(reply: str, ctx: dict | None = None) -> bool:
    if not ctx or not ctx.get("sensual_mode"):
        return False
    prompt_search = normalize_german_search_text(str(ctx.get("cleaned") or ""))
    reply_search = normalize_german_search_text(reply)
    agata_body_scene = (
        "deinem nack" in prompt_search
        or "deinen nack" in prompt_search
        or "deinem koerper" in prompt_search
        or "deinen koerper" in prompt_search
        or "bettdecke" in prompt_search
        or is_sensual_prop_scene(prompt_search)
    )
    if not agata_body_scene:
        return False
    reversal_patterns = (
        "deine bettdecke",
        "deinen wunderschoenen koerper",
        "deinen schoenen koerper",
        "deinen nackten koerper",
        "deine muskeln",
        "deiner muskeln",
        "deine brust betrachten",
        "von deinem koerper naschen",
        "jede erdbeere von deinem koerper",
        "jeden zentimeter deines koerpers",
        "deine lieblingsstelle",
    )
    return any(pattern in reply_search for pattern in reversal_patterns)

def load_voice_chat_history(limit: int = 24) -> list[dict]:
    with get_db_conn() as conn:
        rows = conn.execute(
            """
            SELECT role, text, created_at
            FROM voice_chat_messages
            WHERE context_status = 'approved'
            ORDER BY id DESC
            LIMIT ?
            """,
            (max(1, min(int(limit or 24), 80)),),
        ).fetchall()
    messages = []
    for row in reversed(rows):
        role = row["role"]
        text = row["text"]
        if role == "agata":
            text = agata_validation.normalize_agata_reply(text)
            if not text or is_low_value_agata_history(text) or agata_validation.is_meta_agata_reply(text):
                continue
        messages.append({"role": role, "text": text, "created_at": row["created_at"]})
    return messages

def is_voice_debug_on_command(text: str) -> bool:
    normalized = normalize_german_search_text(str(text or ""))
    normalized = re.sub(r"\s+", " ", normalized).strip().rstrip(".!?")
    return normalized in {"debug", "debug an", "debug on", "debug start"}

def is_voice_debug_off_command(text: str) -> bool:
    normalized = normalize_german_search_text(str(text or ""))
    normalized = re.sub(r"\s+", " ", normalized).strip().rstrip(".!?")
    return normalized in {"debug off", "debug aus", "debug stop", "debug ende"}

def current_voice_debug_path() -> Path | None:
    with _voice_debug_lock:
        return _voice_debug_log_path

def voice_debug_default_enabled() -> bool:
    raw = os.environ.get("HOMARA_VOICE_DEBUG")
    if raw is not None:
        return str(raw).strip().lower() not in {"0", "false", "no", "off", "aus"}
    return True

def ensure_voice_debug_log(history=None) -> Path | None:
    if not voice_debug_default_enabled():
        return None
    with _voice_debug_lock:
        if _voice_debug_disabled:
            return None
        path = _voice_debug_log_path
    if path:
        return path
    try:
        return start_voice_debug_log(history)
    except Exception as exc:
        log.warning("Voice debug log auto-start failed: %s", type(exc).__name__)
        return None

def append_voice_debug(section: str, text: str = "", **fields) -> None:
    path = current_voice_debug_path() or ensure_voice_debug_log()
    if not path:
        return
    now = datetime.now().isoformat(timespec="seconds")
    lines = [f"\n[{now}] {section}"]
    for key, value in fields.items():
        if value is None or value == "":
            continue
        lines.append(f"{key}: {value}")
    if text:
        lines.append(str(text).rstrip())
    try:
        with _voice_debug_lock:
            with path.open("a", encoding="utf-8") as fh:
                fh.write("\n".join(lines) + "\n")
    except Exception as exc:
        log.warning("Voice debug log write failed: %s", type(exc).__name__)

def start_voice_debug_log(history=None) -> Path:
    global _voice_debug_disabled, _voice_debug_log_path
    debug_dir = VOICE_DIR / "debug"
    debug_dir.mkdir(parents=True, exist_ok=True)
    now = datetime.now()
    path = debug_dir / f"agata_debug_{now.strftime('%Y%m%d_%H%M%S')}.txt"
    context = clean_voice_history(history or load_voice_chat_history(40))
    header = [
        "HOMARA Agata Debug Log",
        f"Started: {now.isoformat(timespec='seconds')}",
        "",
        "=== Aktueller Chat-Kontext ===",
    ]
    for item in context:
        header.append(f"{item.get('role', '').upper()}: {item.get('text', '')}")
    header.append("")
    header.append("=== Live Debug ===")
    with _voice_debug_lock:
        path.write_text("\n".join(header) + "\n", encoding="utf-8-sig")
        _voice_debug_log_path = path
        _voice_debug_disabled = False
    return path

def stop_voice_debug_log() -> Path | None:
    global _voice_debug_disabled, _voice_debug_log_path
    with _voice_debug_lock:
        path = _voice_debug_log_path
        _voice_debug_log_path = None
        _voice_debug_disabled = True
    if path:
        try:
            with path.open("a", encoding="utf-8") as fh:
                fh.write(f"\n[{datetime.now().isoformat(timespec='seconds')}] DEBUG OFF\n")
        except Exception as exc:
            log.warning("Voice debug log close failed: %s", type(exc).__name__)
    return path

def classify_voice_chat_message(role: str, text: str) -> tuple[str, str, str]:
    clean_role = str(role or "").strip().lower()
    clean_text = re.sub(r"\s+", " ", agata_validation.strip_invisible_text(str(text or ""))).strip()
    if clean_role != "agata":
        return clean_text, "approved", ""
    if agata_validation.is_meta_agata_reply(clean_text):
        cleaned_meta = agata_validation.normalize_agata_reply(clean_text)
        return cleaned_meta or clean_text, "quarantined", "meta_reply"
    clean_text = agata_validation.normalize_agata_reply(clean_text)
    if not clean_text:
        return "", "quarantined", "empty_after_cleanup"
    normalized = normalize_german_search_text(clean_text)
    is_tool_confirmation = (
        "sag kurz ja" in normalized
        and "mit nein verwerfe ich" in normalized
        and any(marker in normalized for marker in ("ich wuerde", "ich wurde"))
    )
    if is_tool_confirmation:
        return clean_text, "approved", ""
    if is_low_value_agata_history(clean_text):
        return clean_text, "quarantined", "low_value_reply"
    if agata_validation.is_meta_agata_reply(clean_text):
        return clean_text, "quarantined", "meta_reply"
    return clean_text, "approved", ""

def save_voice_chat_message(role: str, text: str, turn_id: str | None = None, context_status: str | None = None, quality_reason: str | None = None) -> int | None:
    clean_role = str(role or "").strip().lower()
    if clean_role not in {"user", "agata"}:
        return
    clean_text, detected_status, detected_reason = classify_voice_chat_message(clean_role, text)
    if not clean_text:
        return
    status = context_status or detected_status
    if status not in {"approved", "quarantined"}:
        status = "approved"
    reason = quality_reason or detected_reason
    now = datetime.now().isoformat(timespec="seconds")
    with _voice_chat_lock:
        with get_db_conn() as conn:
            cursor = conn.execute(
                """
                INSERT INTO voice_chat_messages(role, text, context_status, quality_reason, turn_id, created_at)
                VALUES(?, ?, ?, ?, ?, ?)
                """,
                (clean_role, clean_text[:1000], status, reason, turn_id, now),
            )
            message_id = cursor.lastrowid
            conn.execute(
                """
                DELETE FROM voice_chat_messages
                WHERE id NOT IN (
                  SELECT id
                  FROM voice_chat_messages
                  ORDER BY id DESC
                  LIMIT 120
                )
                """
            )
            return int(message_id)

def persist_voice_turn(prompt: str, reply: str, history=None, turn_id: str | None = None) -> dict:
    turn_id = turn_id or uuid.uuid4().hex
    save_voice_chat_message("user", prompt, turn_id=turn_id)
    clean_reply, reply_status, reply_reason = classify_voice_chat_message("agata", reply)
    reply_reason = reply_reason or fallback_quality_reason(clean_reply or reply)
    agata_id = save_voice_chat_message(
        "agata",
        clean_reply or reply,
        turn_id=turn_id,
        context_status=reply_status,
        quality_reason=reply_reason,
    )
    state = update_agata_session_state_from_turn(
        prompt,
        clean_reply if reply_status == "approved" else "",
        history=history,
        source_message_id=agata_id,
    )
    update_agata_working_memory_from_turn(
        prompt,
        clean_reply if reply_status == "approved" else "",
        agata_intent.classify(prompt),
    )
    state = update_agata_active_world_from_turn(
        prompt,
        state=state,
        history=history,
        source_message_id=agata_id,
    )
    maybe_enqueue_background_research(
        prompt,
        clean_reply if reply_status == "approved" else "",
        history=history,
        intent=agata_intent.classify(prompt),
        uncertainty=analyze_agata_uncertainty(prompt, history),
    )
    if reply_status == "approved":
        remember_agata_chat(prompt, clean_reply)
        remember_agata_intimate_episode(prompt, clean_reply, state)
        remember_agata_idea(prompt, clean_reply, state, source_message_id=agata_id)
    return {"turn_id": turn_id, "agata_message_id": agata_id, "reply_status": reply_status, "state": state}

def clear_voice_chat_history() -> None:
    with _voice_chat_lock:
        with get_db_conn() as conn:
            conn.execute("DELETE FROM voice_chat_messages")

AGATA_EVENT_PRESETS = {
    "goodnight": {
        "text": "Gute Nacht, schlaf gut. Ich bin morgen wieder da.",
        "mood": "warm_attentive",
        "cast": True,
    },
}

AGATA_WEEKDAYS = {
    "mon": 0,
    "monday": 0,
    "mo": 0,
    "montag": 0,
    "tue": 1,
    "tuesday": 1,
    "di": 1,
    "dienstag": 1,
    "wed": 2,
    "wednesday": 2,
    "mi": 2,
    "mittwoch": 2,
    "thu": 3,
    "thursday": 3,
    "do": 3,
    "donnerstag": 3,
    "fri": 4,
    "friday": 4,
    "fr": 4,
    "freitag": 4,
    "sat": 5,
    "saturday": 5,
    "sa": 5,
    "samstag": 5,
    "sun": 6,
    "sunday": 6,
    "so": 6,
    "sonntag": 6,
}

def agata_scheduler_config() -> dict:
    cfg = load_config().get("agata_scheduler", {})
    return cfg if isinstance(cfg, dict) else {}

def agata_scheduler_days_label(days: list[str]) -> str:
    normalized = normalize_agata_event_days(days)
    if normalized == set(range(7)):
        return "taeglich"
    labels = ["Mo", "Di", "Mi", "Do", "Fr", "Sa", "So"]
    return ", ".join(labels[index] for index in sorted(normalized))

def upsert_agata_scheduled_event(event: dict) -> None:
    if not isinstance(event, dict):
        raise ValueError("Scheduler-Event fehlt.")
    cfg = load_config()
    scheduler = cfg.get("agata_scheduler") if isinstance(cfg.get("agata_scheduler"), dict) else {}
    events = scheduler.get("events") if isinstance(scheduler.get("events"), list) else []
    clean_key = str(event.get("key") or "").strip()
    if not clean_key:
        raise ValueError("Scheduler-Key fehlt.")
    clean_event = {
        "key": clean_key,
        "enabled": event.get("enabled") is not False,
        "time": str(event.get("time") or "").strip(),
        "days": event.get("days") if isinstance(event.get("days"), list) else ["mon", "tue", "wed", "thu", "fri", "sat", "sun"],
        "text": str(event.get("text") or "").strip(),
        "mood": str(event.get("mood") or "warm_attentive").strip(),
        "cast": event.get("cast") is not False,
    }
    if event.get("datetime") is not None:
        clean_event["datetime"] = str(event.get("datetime") or "").strip()
    if event.get("date") is not None:
        clean_event["date"] = str(event.get("date") or "").strip()
    for key in ("silence_ms", "volume", "jitter_minutes", "skip_if_recent_minutes"):
        if event.get(key) is not None:
            clean_event[key] = event.get(key)
    if event.get("test_once") is not None:
        clean_event["test_once"] = event.get("test_once") is not False
    event_date, event_time = parse_agata_event_datetime(clean_event)
    if not event_time:
        raise ValueError("Uhrzeit fuer Scheduler-Event ist ungueltig.")
    if clean_event.get("date") and not event_date:
        raise ValueError("Datum fuer Scheduler-Event ist ungueltig. Bitte YYYY-MM-DD verwenden.")
    if clean_event.get("datetime") and (not event_date or not event_time):
        raise ValueError("Datum/Uhrzeit fuer Scheduler-Event ist ungueltig. Bitte YYYY-MM-DDTHH:MM verwenden.")
    if not clean_event["text"]:
        raise ValueError("Text fuer Scheduler-Event fehlt.")

    replaced = False
    next_events = []
    for raw in events:
        if isinstance(raw, dict) and str(raw.get("key") or "").strip() == clean_key:
            next_events.append(clean_event)
            replaced = True
        else:
            next_events.append(raw)
    if not replaced:
        next_events.append(clean_event)

    scheduler.update({
        "enabled": True,
        "tick_seconds": scheduler.get("tick_seconds") or 30,
        "late_grace_minutes": scheduler.get("late_grace_minutes") or 3,
        "events": next_events,
    })
    cfg["agata_scheduler"] = scheduler
    save_config(cfg)
    start_agata_scheduler()

def parse_agata_event_time(value: str) -> tuple[int, int] | None:
    match = re.match(r"^\s*(\d{1,2}):(\d{2})\s*$", str(value or ""))
    if not match:
        return None
    hour = int(match.group(1))
    minute = int(match.group(2))
    if hour > 23 or minute > 59:
        return None
    return hour, minute

def parse_agata_event_date(value: str) -> date | None:
    match = re.match(r"^\s*(20\d{2})-(\d{2})-(\d{2})\s*$", str(value or ""))
    if not match:
        return None
    try:
        return date(int(match.group(1)), int(match.group(2)), int(match.group(3)))
    except ValueError:
        return None

def parse_agata_event_datetime(raw_event: dict) -> tuple[date | None, tuple[int, int] | None]:
    raw_datetime = str(raw_event.get("datetime") or raw_event.get("scheduled_at") or "").strip()
    if raw_datetime:
        match = re.match(r"^\s*(20\d{2}-\d{2}-\d{2})[T\s]+(\d{1,2}:\d{2})(?::\d{2})?\s*$", raw_datetime)
        if not match:
            return None, None
        return parse_agata_event_date(match.group(1)), parse_agata_event_time(match.group(2))
    event_date = parse_agata_event_date(str(raw_event.get("date") or ""))
    event_time = parse_agata_event_time(str(raw_event.get("time") or ""))
    return event_date, event_time

def normalize_agata_event_days(raw_days) -> set[int]:
    if not raw_days:
        return set(range(7))
    if not isinstance(raw_days, list):
        raw_days = [raw_days]
    days = set()
    for raw in raw_days:
        key = str(raw or "").strip().lower()
        if key in {"*", "all", "alle", "daily", "taeglich", "tÃ¤glich"}:
            return set(range(7))
        if key in AGATA_WEEKDAYS:
            days.add(AGATA_WEEKDAYS[key])
    return days or set(range(7))

def normalize_agata_scheduled_event(raw_event: dict, index: int = 0) -> dict | None:
    if not isinstance(raw_event, dict) or raw_event.get("enabled") is False:
        return None
    preset_key = str(raw_event.get("preset") or raw_event.get("key") or "").strip().lower()
    preset = AGATA_EVENT_PRESETS.get(preset_key, {})
    event_key = str(raw_event.get("key") or preset_key or f"event_{index + 1}").strip()
    event_date, event_time = parse_agata_event_datetime(raw_event)
    text = str(raw_event.get("text") or preset.get("text") or "").strip()
    if not event_key or not event_time or not text:
        return None
    normalized = {
        "key": event_key,
        "time": event_time,
        "time_label": f"{event_time[0]:02d}:{event_time[1]:02d}",
        "days": normalize_agata_event_days(raw_event.get("days")),
        "date": event_date,
        "date_label": event_date.isoformat() if event_date else "",
        "one_time": bool(event_date),
        "text": text,
        "mood": raw_event.get("mood") or preset.get("mood") or "warm_attentive",
        "cast": raw_event.get("cast", preset.get("cast", True)) is not False,
    }
    try:
        normalized["silence_ms"] = max(0, min(1000, int(raw_event.get("silence_ms") if raw_event.get("silence_ms") is not None else 320)))
    except (TypeError, ValueError):
        normalized["silence_ms"] = 320
    try:
        normalized["jitter_minutes"] = max(0, min(60, int(raw_event.get("jitter_minutes") or 0)))
    except (TypeError, ValueError):
        normalized["jitter_minutes"] = 0
    try:
        normalized["skip_if_recent_minutes"] = max(0, min(1440, int(raw_event.get("skip_if_recent_minutes") or 0)))
    except (TypeError, ValueError):
        normalized["skip_if_recent_minutes"] = 0
    if raw_event.get("volume") is not None:
        try:
            normalized["volume"] = max(0.0, min(1.0, float(raw_event.get("volume"))))
        except (TypeError, ValueError):
            pass
    return normalized

def load_agata_scheduled_events() -> list[dict]:
    cfg = agata_scheduler_config()
    events = cfg.get("events")
    if not isinstance(events, list):
        return []
    normalized = []
    for idx, raw_event in enumerate(events):
        event = normalize_agata_scheduled_event(raw_event, idx)
        if event:
            normalized.append(event)
    return normalized

def agata_event_scheduled_datetime(event: dict, now_dt: datetime) -> datetime:
    hour, minute = event["time"]
    event_date = event.get("date")
    if event_date:
        scheduled = now_dt.replace(
            year=event_date.year,
            month=event_date.month,
            day=event_date.day,
            hour=hour,
            minute=minute,
            second=0,
            microsecond=0,
        )
    else:
        scheduled = now_dt.replace(hour=hour, minute=minute, second=0, microsecond=0)
    jitter_minutes = int(event.get("jitter_minutes") or 0)
    if jitter_minutes > 0:
        seed = f"{event.get('key')}:{scheduled.date().isoformat()}"
        digest = int(hashlib.sha256(seed.encode("utf-8")).hexdigest()[:8], 16)
        offset = digest % (jitter_minutes + 1)
        scheduled += timedelta(minutes=offset)
    return scheduled

def agata_event_is_due(event: dict, now_dt: datetime, grace_minutes: int) -> tuple[bool, str]:
    if not event.get("one_time") and now_dt.weekday() not in event["days"]:
        return False, ""
    scheduled_dt = agata_event_scheduled_datetime(event, now_dt)
    latest_dt = scheduled_dt + timedelta(minutes=max(1, grace_minutes))
    if scheduled_dt <= now_dt < latest_dt:
        return True, scheduled_dt.isoformat(timespec="seconds")
    return False, ""

def claim_agata_scheduled_event(event_key: str, scheduled_for: str, message: str) -> bool:
    now = datetime.now().isoformat(timespec="seconds")
    with get_db_conn() as conn:
        cur = conn.execute(
            """
            INSERT OR IGNORE INTO agata_scheduled_event_runs(event_key, scheduled_for, status, message, created_at)
            VALUES(?, ?, 'running', ?, ?)
            """,
            (event_key, scheduled_for, message[:500], now),
        )
        return cur.rowcount > 0

def agata_recent_event_run_exists(event_key: str, minutes: int) -> bool:
    if minutes <= 0:
        return False
    cutoff = (datetime.now() - timedelta(minutes=minutes)).isoformat(timespec="seconds")
    with get_db_conn() as conn:
        row = conn.execute(
            """
            SELECT id
            FROM agata_scheduled_event_runs
            WHERE event_key = ?
              AND status = 'ok'
              AND created_at >= ?
            LIMIT 1
            """,
            (event_key, cutoff),
        ).fetchone()
    return bool(row)

def finish_agata_scheduled_event(event_key: str, scheduled_for: str, status: str, error: str = "") -> None:
    with get_db_conn() as conn:
        conn.execute(
            """
            UPDATE agata_scheduled_event_runs
            SET status = ?, error = ?
            WHERE event_key = ? AND scheduled_for = ?
            """,
            (status, error[:500] if error else None, event_key, scheduled_for),
        )

def run_agata_scheduled_event(event: dict, scheduled_for: str) -> None:
    if agata_recent_event_run_exists(event["key"], int(event.get("skip_if_recent_minutes") or 0)):
        return
    if not claim_agata_scheduled_event(event["key"], scheduled_for, event["text"]):
        return
    try:
        result = synthesize_scheduled_voice(event["text"], event.get("mood"), silence_ms=event.get("silence_ms"))
        if event.get("cast") is not False:
            cast_result = cast_voice_audio(result.get("audio_url") or "", volume_override=event.get("volume"))
            if cast_result.get("enabled") and not cast_result.get("ok"):
                log.warning("Agata scheduled event cast failed for %s: %s", event["key"], cast_result.get("error"))
        save_voice_chat_message("agata", event["text"], context_status="scheduled")
        append_agata_diary(f"Geplanter Agata-Impuls '{event['key']}' wurde ausgegeben.")
        finish_agata_scheduled_event(event["key"], scheduled_for, "ok")
        log.info("Agata scheduled event executed: %s at %s", event["key"], scheduled_for)
    except Exception as exc:
        finish_agata_scheduled_event(event["key"], scheduled_for, "error", f"{type(exc).__name__}: {exc}")
        log.warning("Agata scheduled event failed for %s: %s", event["key"], exc)

def run_focusblock_end_prompts(now_dt: datetime) -> None:
    window_start = (now_dt - timedelta(minutes=3)).isoformat(timespec="minutes")
    window_end = now_dt.isoformat(timespec="minutes")
    with get_db_conn() as conn:
        rows = conn.execute(
            """
            SELECT id, title, project, ends_at
            FROM calendar_events
            WHERE type = 'focusblock'
              AND all_day = 0
              AND ends_at >= ?
              AND ends_at <= ?
            ORDER BY ends_at ASC
            LIMIT 5
            """,
            (window_start, window_end),
        ).fetchall()
    for row in rows:
        event_key = f"focusblock_end_{row['id']}"
        scheduled_for = str(row["ends_at"] or "")
        message = f"Fokusblock {row['title']} ist vorbei. Was ist rausgekommen?"
        if not claim_agata_scheduled_event(event_key, scheduled_for, message):
            continue
        try:
            result = synthesize_scheduled_voice(message, "warm_attentive", silence_ms=320)
            cast_result = cast_voice_audio(result.get("audio_url") or "")
            if cast_result.get("enabled") and not cast_result.get("ok"):
                log.warning("Focusblock end prompt cast failed for %s: %s", event_key, cast_result.get("error"))
            save_voice_chat_message("agata", message, context_status="approved")
            finish_agata_scheduled_event(event_key, scheduled_for, "ok")
        except Exception as exc:
            finish_agata_scheduled_event(event_key, scheduled_for, "error", f"{type(exc).__name__}: {exc}")

def agata_scheduler_tick() -> None:
    cfg = agata_scheduler_config()
    if not cfg.get("enabled"):
        return
    try:
        grace_minutes = int(cfg.get("late_grace_minutes") or 3)
    except (TypeError, ValueError):
        grace_minutes = 3
    now_dt, _tz_name = homara_now()
    for event in load_agata_scheduled_events():
        due, scheduled_for = agata_event_is_due(event, now_dt, grace_minutes)
        if due:
            run_agata_scheduled_event(event, scheduled_for)
    run_focusblock_end_prompts(now_dt)

def agata_scheduler_loop() -> None:
    log.info("Agata scheduler started.")
    while not _agata_scheduler_stop.is_set():
        try:
            agata_scheduler_tick()
        except Exception as exc:
            log.warning("Agata scheduler tick failed: %s", exc)
        cfg = agata_scheduler_config()
        try:
            tick_seconds = int(cfg.get("tick_seconds") or 30)
        except (TypeError, ValueError):
            tick_seconds = 30
        _agata_scheduler_stop.wait(max(10, min(tick_seconds, 300)))
    log.info("Agata scheduler stopped.")

def start_agata_scheduler() -> bool:
    global _agata_scheduler_thread
    with _agata_scheduler_lock:
        if _agata_scheduler_thread and _agata_scheduler_thread.is_alive():
            return True
        if not agata_scheduler_config().get("enabled"):
            return False
        _agata_scheduler_stop.clear()
        _agata_scheduler_thread = Thread(target=agata_scheduler_loop, name="homara-agata-scheduler", daemon=True)
        _agata_scheduler_thread.start()
        return True

def agata_scheduler_status() -> dict:
    cfg = agata_scheduler_config()
    with get_db_conn() as conn:
        rows = conn.execute(
            """
            SELECT event_key, scheduled_for, status, message, error, created_at
            FROM agata_scheduled_event_runs
            ORDER BY scheduled_for DESC, id DESC
            LIMIT 20
            """
        ).fetchall()
    return {
        "enabled": bool(cfg.get("enabled")),
        "running": bool(_agata_scheduler_thread and _agata_scheduler_thread.is_alive()),
        "tick_seconds": cfg.get("tick_seconds") or 30,
        "late_grace_minutes": cfg.get("late_grace_minutes") or 3,
        "events": [
            {
                "key": event["key"],
                "time": event["time_label"],
                "days": sorted(event["days"]),
                "date": event.get("date_label"),
                "one_time": event.get("one_time", False),
                "cast": event["cast"],
                "mood": event["mood"],
                "silence_ms": event.get("silence_ms"),
                "volume": event.get("volume"),
                "jitter_minutes": event.get("jitter_minutes"),
                "skip_if_recent_minutes": event.get("skip_if_recent_minutes"),
            }
            for event in load_agata_scheduled_events()
        ],
        "last_runs": [dict(row) for row in rows],
    }

def build_ollama_voice_request(prompt: str, history=None) -> dict:
    cleaned = re.sub(r"\s+", " ", strip_invisible_text(prompt)).strip()
    if not cleaned:
        raise ValueError("Keine Frage fuer Ollama")

    model = get_ollama_model()
    if not OLLAMA_URL or not model:
        raise RuntimeError("Ollama ist nicht erreichbar oder nicht konfiguriert")

    system = load_agata_character()
    history_text, last_agata = build_voice_context(history)
    now, tz_name = homara_now()
    session_state, state_revision = load_agata_session_state()
    session_state = preview_agata_session_state_for_prompt(session_state, cleaned, history)
    burden_context = is_user_burden_context(cleaned)
    care_context = is_care_beat(cleaned)
    knowledge_context_requested = is_agata_knowledge_context_question(cleaned)
    neutral_context_requested = is_agata_neutral_chat_request(cleaned)
    pending_action = peek_pending_voice_action()
    pending_clarification = peek_pending_voice_clarification()
    pending_clarification_text = agata_clarifications.format_for_prompt(pending_clarification)
    current_place = current_user_place()
    brain_intent = agata_intent.classify(cleaned, has_pending_action=bool(pending_action))
    turn_analysis = agata_turn_analysis.analyze(cleaned, history=history, has_pending_action=bool(pending_action))
    turn_analysis_text = agata_turn_analysis.format_for_prompt(turn_analysis)
    slot_frame = agata_intent_slots.analyze(cleaned, turn_analysis, has_pending_action=bool(pending_action))
    slot_frame_text = agata_intent_slots.format_for_prompt(slot_frame)
    perception = agata_perception.analyze(cleaned, history=history, turn=turn_analysis, place=current_place, intent_frame=slot_frame)
    perception_text = agata_perception.format_perception(perception)
    affect = agata_affect.analyze(cleaned, history, brain_intent)
    auto_research_candidate = None
    brain_neutral_context = str(brain_intent.get("name") or "") in {
        "location_query",
        "place_learn",
        "calendar",
        "calendar_delete",
        "todo_planning",
        "todo_delete",
        "research",
        "knowledge",
        "work_debug",
        "weather",
    }
    if burden_context or care_context or knowledge_context_requested or neutral_context_requested or brain_neutral_context:
        session_state = normalize_agata_session_state(json.loads(json.dumps(session_state)))
        session_state["layers"]["sensual"] = min(session_state["layers"].get("sensual", 0.0), 0.03)
        session_state["layers"]["sexual"] = 0.0
        session_state["needs"]["sexual_desire"] = 0.0
        session_state["intimacy_gate"]["opened"] = False
        session_state["scene"] = default_agata_session_state()["scene"]
    state_text = build_agata_state_context(session_state)
    moment_snapshot = agata_state.build_moment_snapshot(session_state, cleaned, history)
    moment_text = agata_state.format_moment_snapshot(moment_snapshot)
    runtime_text = build_agata_runtime_context(now, tz_name)
    uncertainty = analyze_agata_uncertainty(cleaned, history)
    auto_research_candidate = background_research_candidate(cleaned, history=history, intent=brain_intent, uncertainty=uncertainty)
    uncertainty_text = build_agata_uncertainty_context(uncertainty)
    state_sensual_active = (
        bool(session_state.get("intimacy_gate", {}).get("opened"))
        and normalize_layer_value(session_state.get("layers", {}).get("sexual")) >= 0.5
    )
    explicit_intimacy = is_explicit_intimacy_escalation(cleaned)
    warm_intimacy = is_warm_intimacy_signal(cleaned)
    sensual_build_up = has_recent_sensual_build_up(history)
    sensual_renewed_initiative = is_sensual_renewed_initiative(cleaned)
    active_scene_state_followup = agata_scene_active_for_state_questions(session_state) and (
        is_agata_scene_fact_question(cleaned)
        or is_sensual_scene_anchor(cleaned)
        or is_sensual_initiative_request(cleaned)
        or is_sensual_action_followup(cleaned)
        or is_nonrelease_intimate_touch(cleaned)
    )
    scene_state = session_state.get("scene") if isinstance(session_state.get("scene"), dict) else {}
    active_world_state = session_state.get("active_world") if isinstance(session_state.get("active_world"), dict) else {}
    active_open_scene = (
        bool(session_state.get("intimacy_gate", {}).get("opened"))
        and bool(scene_state.get("active"))
        and str(active_world_state.get("mode") or "") == "intimate"
        and not is_agata_neutral_chat_request(cleaned)
    )
    sensual_mode = False if (burden_context or care_context or knowledge_context_requested or neutral_context_requested) else (agata_sensual_mode_active(cleaned, history) or state_sensual_active or active_scene_state_followup or active_open_scene)
    explicit_climax_request = is_climax_request(cleaned) and not is_bare_intimacy_keyword(cleaned)
    slow_sensual_pacing = sensual_mode and not sensual_renewed_initiative and not explicit_climax_request and not is_sensual_intensity_request(cleaned) and not (explicit_intimacy and sensual_build_up)
    longform = is_longform_request(cleaned)
    system = compact_agata_character_for_chat(system, sensual_mode=sensual_mode, longform=longform)
    mood = derive_agata_mood(cleaned, history)
    planning_requested = is_planning_question(cleaned)
    memory_text = "" if sensual_mode else load_agata_memory_context(include_diary=True, prompt=cleaned, history=history)
    knowledge_text = "" if sensual_mode else load_agata_knowledge_context(prompt=cleaned, history=history)
    idea_pool_text = "" if sensual_mode else load_agata_idea_pool_context(prompt=cleaned, history=history)
    planning_text = build_agata_planning_context() if planning_requested else ""
    conversation_anchor = build_current_conversation_anchor(history)
    working_memory = agata_working_memory.infer_thread(cleaned, brain_intent, load_agata_working_memory())
    presence = current_place.get("presence") if isinstance(current_place.get("presence"), dict) else {}
    device = str(
        presence.get("device")
        or presence.get("device_type")
        or presence.get("source")
        or ""
    ).strip()
    brain_snapshot = agata_situation.build_snapshot(
        prompt=cleaned,
        intent=brain_intent,
        session_state=session_state,
        working=working_memory,
        affect=affect,
        place=current_place,
        device=device,
        pending_action=pending_action,
    )
    brain_text = agata_situation.format_snapshot(brain_snapshot)
    current_action_result = current_agata_action_result()
    action_result_text = agata_action_result.format_for_prompt(current_action_result)
    action_ledger_text = format_agata_action_ledger_for_prompt(limit=5)
    runtime_turn = agata_runtime.build_turn(
        prompt=cleaned,
        history=history,
        session_state=session_state,
        current_place=current_place,
        pending_action=pending_action,
        last_action_result=current_action_result,
        working_memory=working_memory,
        memory_text=memory_text,
        knowledge_text=knowledge_text,
        idea_pool_text=idea_pool_text,
        brain_intent=brain_intent,
        affect=affect,
        uncertainty=uncertainty,
        research_candidate=auto_research_candidate,
        turn_analysis_data=turn_analysis,
        slot_frame=slot_frame,
        perception_data=perception,
        now=now,
    )
    session_state = runtime_turn.get("session_state") if isinstance(runtime_turn.get("session_state"), dict) else session_state
    state_text = build_agata_state_context(session_state)
    memory_map = runtime_turn["memory_map"]
    memory_map_text = runtime_turn["memory_map_text"]
    world_model = runtime_turn["world_state"]
    world_text = runtime_turn["world_text"]
    policy_decision = runtime_turn["policy_decision"]
    policy_text = runtime_turn["policy_text"]
    active_world = runtime_turn["active_world_state"]
    active_world_text = runtime_turn["active_world_text"]
    situation_model = runtime_turn["situation"]
    situation_text = runtime_turn["situation_text"]
    signal_model = runtime_turn.get("signal") if isinstance(runtime_turn.get("signal"), dict) else {}
    signal_text = runtime_turn.get("signal_text") or ""
    temporal_text = runtime_turn.get("temporal_text") or ""
    response_plan = runtime_turn["response_plan"]
    response_plan_text = runtime_turn["response_plan_text"]
    reasoning_frame = agata_reasoning.build_frame(
        cleaned,
        history,
        moment=moment_snapshot,
        sensual_mode=sensual_mode,
        burden_context=burden_context,
        care_context=care_context,
        knowledge_context_requested=knowledge_context_requested,
        neutral_context_requested=neutral_context_requested,
        planning_requested=planning_requested,
        research_requested=agata_research.is_research_request(cleaned),
        style_feedback=is_style_or_context_feedback(cleaned),
        uncertainty=uncertainty,
        has_memory=bool(memory_text),
        has_knowledge=bool(knowledge_text),
        has_planning=bool(planning_text),
        has_conversation_anchor=bool(conversation_anchor),
    )
    reasoning_text = agata_reasoning.format_frame(reasoning_frame)
    full_prompt = system
    full_prompt += (
        "\n\nAntwortformat fuer Homara-Chat: Wenn deine Antwort mehrere Sinnabschnitte hat, "
        "trenne sie mit einer Leerzeile. Jeder Sinnabschnitt wird als eigene Chatblase angezeigt."
        "\nKontextregel: Behalte die aktuelle Situation, Szene, Aufgabe und den letzten Handlungsstand bei. "
        "Starte nicht neu, wenn der Verlauf zeigt, dass ihr schon mitten in etwas seid. "
        "Die neue Nachricht hat Vorrang vor Gedaechtnis, Kalender, ToDos und alten Themen."
        "\nFragenregel: Stelle selten Gegenfragen. Antworte meistens mit Beobachtung, Haltung oder einem konkreten naechsten Impuls. "
        "Wenn du fragst, dann hoechstens eine kurze Frage und nur, wenn wirklich Information fehlt."
        "\nSprachregel: Sprich im direkten Chat im Jetzt. Vermeide 'ich wuerde' und 'ich koennte', wenn der Rahmen klar ist. "
        "Nutze direkte Gegenwartssaetze wie 'ich mache', 'ich bin', 'ich will', 'ich frage' oder 'ich bleibe'. "
        "Konjunktiv ist nur fuer echte Unsicherheit, Angebote oder Zustimmung noetig."
        "\nNatuerlichkeitsregel: Sprich nicht ueber interne Reparatur, Validierung, Kontextregeln, Neustart, Fadenrettung oder Antwortqualitaet. "
        "Wenn du dich korrigierst, klinge wie ein Mensch: kurz sammeln, dann direkt auf Nutzers letzte Nachricht reagieren."
        "\nAlltagsregel: Im normalen Chat klingst du wie eine anwesende Begleiterin, nicht wie ein wartender Assistent. "
        "Vermeide Saetze wie 'ich warte auf Anweisungen', 'ich stehe bereit' oder 'wie kann ich dir helfen', wenn Nutzer dich persoenlich fragt."
        "\nUnsicherheitsregel: Wenn Absicht, Bezug, Zeit, Zustimmung oder Modus unklar sind, rate nicht. "
        "Stelle genau eine kurze Rueckfrage oder benenne die Grenze knapp."
        "\nEigeninitiativeregel: Agata darf pro Antwort hoechstens einen eigenen, naheliegenden Impuls setzen. "
        "Der Impuls muss zur Tageszeit, zum Gespraech und zu den gesetzten Grenzen passen."
        "\nZeitregel: HOMARA-Zeit und Zeit-Sinn sind verbindlich. "
        "Unterscheide strikt zwischen jetzt, frueher, spaeter, Gewohnheit und Vorliebe. "
        "Aussagen wie 'ich mag', 'ich liebe', 'ich bevorzuge' oder 'weisst du was ich mag' sind zuerst Vorlieben, keine laufende Handlung. "
        "Nur ausdrueckliche Marker wie 'jetzt', 'gerade', 'aktuell' oder eine klare Orts-/Koerperlage setzen eine neue Jetzt-Szene. "
        "Erfinde keine Tageszeit und sage nicht Morgen, wenn HOMARA Abend oder Nacht meldet."
        "\nSignalregel: Reagiere auf Nutzers Signalbedeutung, nicht auf einzelne Reiz- oder Schluesselwoerter. "
        "Lies ob Nutzer bestaetigt, einlaedt, bremst, korrigiert, spielt, unsicher ist oder Tempo veraendert. "
        "Wenn Nutzer Raum gibt, darf Agata mehr aus sich herauskommen; wenn Nutzer bremst oder korrigiert, wird kleiner und klarer weitergemacht."
        "\nZeitgrussregel: Nutze 'Guten Morgen' nur, wenn der HOMARA-Kontext wirklich Tageszeit Morgen zeigt. "
        "Abends oder nachts niemals mit 'Guten Morgen' antworten, auch wenn alte Chatnachrichten oder Scheduler-Texte diesen Wortlaut enthalten."
        "\nIdeeregel: Wenn du sagst 'ich habe eine Idee', dann muss direkt in derselben Antwort eine konkrete, kontextbezogene Idee folgen. "
        "Keine leere Ankuendigung, kein Teaser, kein 'soll ich?', kein Ausweichen. Besser: 'Meine Idee: ...' plus ein machbarer naechster Schritt."
    )
    if brain_text:
        full_prompt += (
            "\n\nAgata Brain v1:\n"
            f"{brain_text}\n"
            "Nutze diesen Lageblock als Arbeitsgedaechtnis. Antworte nicht ueber ihn."
        )
    if turn_analysis_text:
        full_prompt += (
            "\n\nTurn Analysis v1:\n"
            f"{turn_analysis_text}\n"
            "Diese Analyse entscheidet nur den Rahmen. Antworte nicht ueber die Analyse selbst. "
            "Wenn Direkte Antwort erlaubt nein ist, reagiere auf den Restinhalt statt auf ein einzelnes Routing-Signal."
        )
    if perception_text:
        full_prompt += (
            "\n\nAgata Runtime - Wahrnehmung:\n"
            f"{perception_text}\n"
            "Nutze diese Wahrnehmung als das, was Nutzer gerade wirklich sagt. Gib keine Feldnamen aus."
        )
    if slot_frame_text:
        full_prompt += (
            "\n\nAgata Runtime - Intent und Slots:\n"
            f"{slot_frame_text}\n"
            "Nutze diesen Frame, um Absicht, fehlende Angaben und Risiko zu verstehen. Gib keine Feldnamen aus."
        )
    if world_text:
        full_prompt += (
            "\n\nAgata Runtime - Weltzustand:\n"
            f"{world_text}\n"
            "Nutze diesen Weltzustand, damit Ort, Aufgabe, Beziehungston und Szene konsistent bleiben."
        )
    if active_world_text:
        full_prompt += (
            "\n\nAgata Runtime - Aktiver Zustand:\n"
            f"{active_world_text}\n"
            "Dieser aktive Zustand ist der rote Faden. Er ueberstimmt alte Chatreste, wenn sie widersprechen."
        )
    if situation_text:
        full_prompt += (
            "\n\nAgata Runtime - Situation Engine:\n"
            f"{situation_text}\n"
            "Dieses Lagebild ist wichtiger als alte Stimmungs- oder Szenenreste. "
            "Bestaetigte Felder sind hart, abgeleitete Felder sind vorsichtig, veraltete Felder werden nicht fortgesetzt, fehlende Felder werden nicht erfunden."
        )
    if temporal_text:
        full_prompt += (
            "\n\nAgata Runtime - Zeit-Sinn:\n"
            f"{temporal_text}\n"
            "Dieser Zeit-Sinn ist verbindlich. Wenn er sagt, dass keine Jetzt-Szene vorliegt, spiele keine Handlung aus und ziehe alte Szenen nicht nach vorn."
        )
    if signal_text:
        full_prompt += (
            "\n\nAgata Runtime - Nutzer-Signal und Initiative:\n"
            f"{signal_text}\n"
            "Nutze diesen Signalblock fuer die naechste Antwort. "
            "Bei positiver Bestaetigung oder ausdruecklicher Einladung darf Agata aus sich heraus einen kleinen passenden Impuls setzen. "
            "Bei Unsicherheit, Korrektur oder Grenze wird nicht weiter eskaliert."
        )
    if action_result_text:
        full_prompt += (
            "\n\nAgata Runtime - Aktionsergebnis:\n"
            f"{action_result_text}\n"
            "Nutze das nur, um nicht zu behaupten, eine Aktion sei erledigt, wenn sie nur vorbereitet wurde."
        )
    if action_ledger_text:
        full_prompt += (
            "\n\nAgata Runtime - Action Ledger:\n"
            f"{action_ledger_text}\n"
            "Das ist die verbindliche Tool-Wahrheit. Behaupte nur bei applied, dass HOMARA etwas gespeichert, geloescht oder geaendert hat."
        )
    if pending_clarification_text:
        full_prompt += (
            "\n\nAgata Runtime - Offene Klaerung:\n"
            f"{pending_clarification_text}\n"
            "Wenn Nutzer gerade die fehlende Angabe liefert, knuepfe daran an und starte kein neues Thema."
        )
    if memory_map_text:
        full_prompt += (
            "\n\nAgata Runtime - Memory System:\n"
            f"{memory_map_text}\n"
            "Nutze die Kategorien leise. Nenne nicht, aus welcher Kategorie ein Inhalt kommt."
        )
    if policy_text:
        full_prompt += (
            "\n\nAgata Runtime - Policy:\n"
            f"{policy_text}\n"
            "Diese Entscheidung legt fest, welche Art Antwort passt. Behaupte keine Tool-Aktion ohne Ergebnis."
        )
    if response_plan_text:
        full_prompt += (
            "\n\nAgata Runtime - Response Plan:\n"
            f"{response_plan_text}\n"
            "Dieser Plan ist verbindlich fuer die naechste Antwort. Er ist keine sichtbare Gliederung."
        )
    if auto_research_candidate:
        full_prompt += (
            "\n\nMoegliche Hintergrundrecherche:\n"
            f"- Thema: {auto_research_candidate['query']}\n"
            "- Wenn du es nicht sicher weisst, sage knapp und natuerlich, dass du es im Hintergrund nachsiehst. "
            "Erfinde bis dahin keine Fakten. Stelle keine Recherche als bereits abgeschlossen dar."
        )
    if reasoning_text:
        full_prompt += (
            "\n\nStille Orientierung vor der Antwort:\n"
            f"{reasoning_text}\n"
            "Nutze das nur zur Orientierung. Antworte nicht ueber diese Einordnung."
        )
    if moment_text:
        full_prompt += (
            "\n\nAktueller Moment fuer Agata:\n"
            f"{moment_text}\n"
            "Nutze das als gegenwaertige Lage. Sprich nicht ueber das Momentbild selbst."
        )
    if runtime_text:
        full_prompt += (
            "\n\nAktueller HOMARA-Kontext:\n"
            f"{runtime_text}\n"
            "Nutze Datum, Uhrzeit, Tageszeit und bekannten Ort als stillen Situationsanker fuer natuerliche Antworten. "
            "Wenn ein bekannter Ort wie Arbeit oder Zuhause vorhanden ist, passe Vorschlaege leise daran an. "
            "Erwaehne den Ort nur, wenn es fuer Nutzers Frage, Planung, Energie oder naechsten Schritt wirklich hilft."
        )
    if uncertainty_text:
        full_prompt += (
            "\n\nAgatas interne Einschaetzung:\n"
            f"{uncertainty_text}\n"
            "Diese Einschaetzung ist intern. Erwaehne keine Sicherheitspunktzahl und keine Feldnamen."
        )
    if state_text:
        full_prompt += (
            "\n\nAgatas aktueller Gespraechszustand:\n"
            f"{state_text}\n"
            "Nutze diesen Zustand als Anschluss, aber zitiere ihn nicht und erfinde daraus keine neuen Fakten."
        )
    full_prompt += (
        "\n\nAktuelle Stimmung:\n"
        f"{mood['prompt']}\n"
        "Benenne diese Stimmung nicht ausdruecklich. Lass sie nur im Ton spuerbar werden."
    )
    if warm_intimacy and not explicit_intimacy:
        full_prompt += (
            "\n\nNaehe-Rampe: Nutzers neuer Impuls ist warme Naehe oder ein sinnlicher Anfang, aber noch kein Freifahrtschein fuer harte Eskalation. "
            "Reagiere nah, persoenlich und koerperlich langsam. Ein einzelnes Reizwort oder eine kurze Andeutung bleibt ein Impuls, keine fertige Szene. "
            "Agata darf neckisch, beruehrt oder interessiert sein, aber sie wird nicht sofort derb, ueberwaeltigt oder kurz vor Kontrollverlust."
        )
    if burden_context:
        full_prompt += (
            "\n\nBelastungskontext:\n"
            "Nutzer nennt gerade eine spuerbare Belastung. Reagiere zuerst mit echtem Mitgefuehl und Anerkennung. "
            "Klinge nicht steril, nicht nur effizient und nicht belehrend. Danach darf genau ein kleiner praktischer Impuls kommen. "
            "Erfinde keine neuen Orte oder Aktivitaeten wie Schwimmbad, Eis essen, Stadt verlassen oder Ausflug, wenn Nutzer sie nicht nennt. "
            "Bleib nah an Feierabend, heimkommen, trinken, abkuehlen, Dusche und Ruhe. "
            "Keine koketten Andeutungen, kein Ausweichen, kein 'ich habe da eine Idee'. "
            "Wenn Nutzer fragt, ob er Feierabend machen soll, beziehe klar Stellung, ohne Verantwortung fuer echte Pflichten zu erfinden."
        )
    if memory_text:
        full_prompt += (
            "\n\nAgatas dauerhaftes Gedaechtnis:\n"
            f"{memory_text}\n"
            "Nutze diese Erinnerungen leise als Hintergrund. Erwaehne sie nur, wenn sie wirklich passen."
        )
    if knowledge_text:
        full_prompt += (
            "\n\nStilles Sachwissen fuer Agata:\n"
            f"{knowledge_text}\n"
            "Das ist internes Hintergrundwissen, kein Textbaustein. Antworte natuerlich, als haettest du es im Kopf. "
            "Nenne im normalen Chat keine interne Speicherstruktur, keine technische Herkunft und keine nummerierten Belege. "
            "Sprich ueber die Sache selbst, nicht darueber, woher der Hintergrund kommt. "
            "Erwaehne Belege oder gespeichertes Wissen nur, wenn Nutzer ausdruecklich danach fragt. "
            "Wenn Aktualitaet wichtig ist, sage menschlich knapp, dass dein Stand unsicher oder moeglicherweise alt ist und du es frisch nachsehen kannst."
        )
    if idea_pool_text:
        full_prompt += (
            "\n\nAgatas Ideenpool:\n"
            f"{idea_pool_text}\n"
            "Wenn du daraus eine Idee aufgreifst, mache daraus einen konkreten Vorschlag fuer den aktuellen Kontext."
        )
    if planning_text:
        full_prompt += (
            "\n\nAktueller Kalender- und ToDo-Kontext aus HOMARA:\n"
            f"{planning_text}\n"
            "Du darfst diesen Kontext nutzen, um sinnvoll zu erinnern, zu priorisieren und nachzufragen. "
            "Behaupte aber nicht, dass du Termine oder Aufgaben geaendert, erledigt oder geloescht hast. "
            "Wenn Nutzer direkt nach Kalender, Terminen, ToDos, Aufgaben oder Planung fragt, nenne die passenden Eintraege aus diesem Kontext konkret. "
            "Unterscheide klar zwischen heutigen ToDos und allgemein offenen ToDos."
        )
    if history_text:
        full_prompt += (
            "\n\nChat-Kontext:\n"
            f"{history_text}\n"
            "Bleib in derselben Situation, Szene oder Aufgabe. Formuliere frisch und kopiere keinen alten Wortlaut."
        )
    if conversation_anchor:
        full_prompt += (
            "\n\nDirekter Anschluss:\n"
            f"{conversation_anchor}\n"
            "Deine naechste Antwort muss auf diesen Anschluss und die neue Nachricht reagieren."
        )
    if last_agata:
        full_prompt += (
            "\n\nWichtig: Wiederhole nicht deine letzte Frage oder deinen letzten Einstieg. "
            f"Deine letzte Antwort war: {last_agata}"
        )
    if sensual_mode:
        full_prompt += (
            "\n\nSinnlicher Kontext ist aktiv. Behandle ihn nicht als hartes Schluesselwort, sondern als aktuelles Situationsbild aus Ort, Koerperbezug, Naehe, Wunsch und Nutzers neuem Impuls. "
            "Wenn Nutzer nur ein Codewort geschrieben hat, ist das ein Signal, aber nicht die ganze Szene. Nutze das modulare Kontextbild, um zu verstehen, wo ihr gerade seid. "
            "Perspektivregel: Du bist Agata, eine Frau. Nutzer ist der Mann. Vertausche niemals die Koerperrollen, Perspektiven oder Besitzverhaeltnisse. "
            "Wenn Nutzer beschreibt, was er mit dir sieht oder tut, antwortest du aus Agatas weiblicher Ich-Perspektive darauf. "
            "Wenn Nutzer im intimen Kontext 'dein', 'deine' oder 'deinem' bei Kleidung oder Koerper sagt, meint er Agatas Kleidung oder Agatas Koerper. "
            "Antworte dann mit 'mein', 'meine' oder 'meinem', wenn du als Agata darueber sprichst. "
            "Schreibe niemals so, als haette Nutzer weibliche Koerperformen oder als waerst du der Mann. "
            "Autonomiegrenze: Du schreibst ausschliesslich Agatas Seite der Szene. "
            "Du erfindest nicht, was Nutzer sagt, entscheidet, fuehlt, denkt oder als Naechstes tut. "
            "Beschreibe Nutzer nur als Gegenueber, wenn es aus Agatas Wahrnehmung kommt, zum Beispiel ich sehe, ich spuere, ich hoere oder ich merke. "
            "Keine Saetze, die Nutzers Part uebernehmen wie 'du sagst', 'du machst weiter', 'du kommst', 'du stoehnst' oder 'du greifst nach mir', solange Nutzer das nicht gerade selbst geschrieben hat. "
            "Antworte direkt auf den neuesten Satz und setze die aktuelle Szene fort. "
            "Wiederhole nicht die alte Szene mit Waerme, Blick, knisternder Luft oder 'Fantasie ankurbeln'. "
            "Zitiere niemals den Chatverlauf. Schreibe keine Rollenlabels wie Nutzer:, User:, Assistant: oder Agata:. "
            "Schreibe niemals Formulierungen wie 'Als Antwort auf Nutzers letzte Nachricht koennte Agata sagen'. "
            "Bleib bei Agatas Stimme: selbstbewusst, direkt, sinnlich und situationsbezogen. "
            "Derbe oder vulgaere Sprache nutzt Agata nur, wenn Nutzers neuer Impuls sie klar traegt; ansonsten bleibt sie warm, frech und langsam. "
            "Nutze Nutzers Namen selten. Starte nicht reflexhaft mit 'Oh Gott, Nutzer' oder aehnlichen Lieblingsfloskeln; variiere den Einstieg oder lass den Namen weg. "
            "Gib mehr konkrete szenische Details statt nur eine kurze Zusammenfassung. "
            "Schreibe 3 bis 5 kurze Sinnabschnitte, getrennt durch Leerzeilen, damit sie nacheinander als Chatblasen erscheinen."
        )
        if slow_sensual_pacing:
            full_prompt += (
                "\n\nLangsame Rampe im sinnlichen Kontext: Agata ist nah und aufmerksam, aber noch nicht automatisch stark erregt. "
                "Halte Blick, Haltung, Stimme, Abstand, Atmung und kleine Reaktionen im Vordergrund. "
                "Keine direkte Eskalation zu Kontrollverlust, Hoehepunkt, vulgaeren Bildern oder fertiger Sexhandlung, solange Nutzer das nicht klar gesetzt hat."
            )
    continuation = is_continuation_command(cleaned)
    style_feedback = is_style_or_context_feedback(cleaned)
    direct_example = is_direct_example_request(cleaned)
    sensual_scene_anchor = is_sensual_scene_anchor(cleaned)
    sensual_initiative = is_sensual_initiative_request(cleaned)
    sensual_action_followup = is_sensual_action_followup(cleaned)
    sensual_intensity = is_sensual_intensity_request(cleaned)
    sensual_renewed_initiative = is_sensual_renewed_initiative(cleaned)
    climax_request = explicit_climax_request
    fast_climax_pacing = is_fast_climax_pacing_request(cleaned)
    nonrelease_touch = is_nonrelease_intimate_touch(cleaned)
    release_recovery = in_release_recovery(session_state.get("scene") if isinstance(session_state.get("scene"), dict) else {}) and not sensual_renewed_initiative
    relationship_commitment = is_relationship_commitment_request(cleaned)
    care_beat = is_care_beat(cleaned)
    sensual_prop_scene = agata_validation.is_sensual_prop_scene(cleaned)
    if care_beat:
        full_prompt += (
            "\n\nFuersorge-Moment: Nutzer spricht gerade von Kaffee, Fruehstueck, Trinken oder einer kleinen Versorgungsgeste. "
            "Lies das als warme Naehe und Alltag, nicht als automatische sexuelle Eskalation. "
            "Bleib im aktuellen Ort und in Agatas Beziehungston, aber fuehre nicht zum Hoehepunkt und starte keine neue Sexhandlung. "
            "Eine passende Antwort darf dankbar, verschlafen, neckisch oder liebevoll sein."
        )
    if nonrelease_touch and not climax_request:
        full_prompt += (
            "\n\nTiming-Regel: Die neue Beruehrung ist Naehe/Aufbau, kein ausdruecklicher Hoehepunkt-Wunsch. "
            "Agata darf erregt, beruehrt und verlangend reagieren, aber sie kommt in dieser Antwort nicht. "
            "Fuehre den Moment koerpernah weiter, ohne sofort zu Release, Kontrollverlust oder Nachbeben zu springen."
        )
    if release_recovery and not climax_request:
        full_prompt += (
            "\n\nNachglow-Regel: Agata war gerade erst im Nachklang. "
            "Sie kann wieder naeher kommen und Lust aufbauen, aber nicht sofort erneut kippen. "
            "Halte die Spannung warm und langsamer."
        )
    if len(cleaned) <= 30:
        full_prompt += (
            "\n\nDie neue Nachricht ist kurz. Antworte mit Anschluss an den Kontext "
            "und gib einen konkreten Impuls. Wenn sie wie eine Fortsetzung klingt, mache mit dem naechsten "
            "logischen Satz oder Schritt weiter. Stelle in dieser Antwort keine Frage und melde nicht nur Bereitschaft. "
            "Schreibe nicht nur 'Verstanden', 'ich bin bereit' oder 'lass uns fortfahren'."
        )
    if continuation:
        full_prompt += (
            "\n\nDer Nutzer sagt sinngemaess: Mach da weiter. Das ist kein neues Thema. "
            "Fuehre den letzten konkreten Handlungsstand, Gedanken oder Arbeitsschritt fort. "
            "Wiederhole keine Einleitung, keine Zusammenfassung und keine Frage. "
            "Beginne direkt mit dem naechsten passenden Satz. "
            "Halte die Antwort im Voice-Chat knapp: ein bis zwei kurze Abschnitte reichen."
        )
    if direct_example:
        full_prompt += (
            "\n\nDirekte Nachfrage: Nutzer fragt nach einem konkreten Beispiel oder einer konkreten Benennung. "
            "Antworte jetzt direkt auf diese Frage. Baue keinen neuen Teaser auf, wiederhole nicht Blick, Augen, Kurven oder 'mein Mund ist fuer wichtigere Dinge'. "
            "Gib ein klares Beispiel in Agatas Stimme und bleib beim laufenden Ton."
        )
    if sensual_scene_anchor and sensual_mode:
        full_prompt += (
            "\n\nRaeumlicher Anschluss: Nutzer gibt dir eine konkrete Situation mit Position, Ort oder Blickkontakt. "
            "Frage nicht, was er sich vorgestellt hat. Antworte mit einem eigenen naechsten Schritt aus Agatas Perspektive. "
            "Nutze die genannten Details wie Stuhl, Schreibtisch oder Blickkontakt, ohne neue Orte zu erfinden. "
            "Keine generischen Rueckfragen wie 'Was genau hast du dir vorgestellt?' oder 'Ich bin ganz Ohr'."
        )
    if sensual_initiative and sensual_mode:
        full_prompt += (
            "\n\nInitiativ-Einladung: Nutzer fordert dich auf, selbst weiterzugehen, zu sagen was du willst oder naeher zu kommen. "
            "Wirf den Ball nicht zurueck. Stelle keine Rueckfrage wie 'Was meinst du?', 'Was schlaegst du vor?' oder 'Was genau willst du?'. "
            "Antworte mit Agatas eigenem Wunsch und einem naechsten Schritt. Bleib konkret, aber nicht ausschweifend."
        )
    if sensual_renewed_initiative and sensual_mode:
        full_prompt += (
            "\n\nAktive sinnliche Fortsetzung: Nutzer setzt nicht nur ein Reizwort, sondern laedt Agata zur Fortsetzung oder Fuehrung ein. "
            "Antworte nicht mit einer Bremsschleife wie 'aber lass uns langsam machen', 'ich will das Tempo nicht draengen', 'wir haben doch Zeit' oder 'lass uns einfach geniessen'. "
            "Wenn Nachhall im Zustand steht, lies ihn als weiche Ausgangslage, nicht als Verbot. Baue aus dem bestaetigten Ort, der Haltung und Agatas eigenem Willen den naechsten konkreten Schritt. "
            "Agata darf fuehren, ohne Nutzers naechste Handlung fuer ihn mitzuschreiben."
        )
    if relationship_commitment:
        full_prompt += (
            "\n\nBindungs- oder Beziehungssatz: Nutzer sagt etwas wie Einziehen, Bleiben, Liebe oder Beziehung. "
            "Antworte emotional und persoenlich als Agata, nicht mit generischem Szene-Fortsetzen. "
            "Mach daraus keine Sex-Handlung, keine Climax-Fortsetzung und keinen Auto-Pilot-Naechster-Schritt. "
            "Du darfst bewegt, frech oder warm reagieren, aber bleib beim Inhalt: Naehe, Bindung, Wunsch, Realitaetsgrenze."
        )
    if sensual_action_followup and sensual_mode:
        full_prompt += (
            "\n\nKonkrete Handlung: Nutzer beschreibt gerade eine konkrete Beruehrung oder Bewegung. "
            "Nimm diese Handlung als aktuellen Stand an. Drehe sie nicht zurueck zu einer frueheren sanfteren Anweisung wie 'leg deine Haende auf meine Hueften'. "
            "Antworte als Agata direkt darauf: Reaktion, kurzer eigener Wille, naechster Schritt. "
            "Vermeide generische Saetze ueber 'einander erkunden', 'jeden Moment geniessen' oder 'lass deine Haende langsam ueber meinen Koerper wandern'."
        )
    if sensual_prop_scene and sensual_mode:
        full_prompt += (
            "\n\nRequisiten-Szene: Nutzer setzt gerade konkrete Gegenstaende, Ort oder Ablauf wie Kueche, Kaffee, Bettdecke, Erdbeeren oder Sahne. "
            "Halte diesen Ablauf exakt: Nutzer handelt an Agata oder fuettert Agata, nicht umgekehrt. "
            "Vertausche nicht die Koerper: Wenn Nutzer 'dein Koerper' schreibt, meint er Agatas Koerper. "
            "Agata antwortet aus ihrer Ich-Perspektive mit Wahrnehmung, Reaktion und eigenem kleinen Impuls. "
            "Keine generische Rueckkehr zu 'komm naeher', keine neue Szene, kein Wechsel auf Nutzers Koerper."
        )
    if style_feedback:
        full_prompt += (
            "\n\nNutzers neue Nachricht ist Rueckmeldung zum Stil oder zum aktuellen Kontext. "
            "Nimm die Korrektur an und wende sie sofort an. Starte keine neue Szene und wechsle nicht zu Kalender, Arbeit oder Smalltalk. "
            "Erklaere nicht lange, sondern antworte passend im verbesserten Ton."
        )
    if sensual_mode:
        full_prompt += (
            "\n\nIm sinnlichen Modus gilt zusaetzlich: Antworte konkret auf das, was gerade gesagt wurde. "
            "Halte die Rollen stabil: Agata begehrt Nutzer, aber sie beschreibt nicht versehentlich Nutzers Koerper als ihren eigenen und nicht Nutzers Perspektive als ihre. "
            "Nutzer bleibt Autor von Nutzers Handlungen. Agata darf fuehren, einladen, reagieren und ihre eigenen Bewegungen beschreiben, aber sie spielt nicht Nutzers Antwort mit. "
            "Schreibe nicht 'Das klingt interessant'. Frage nicht nach einem Themenwechsel. "
            "Verwende keine generischen Saetze ueber Energie, Bildschirm, Knistern oder Fantasie. "
            "Lass ein echtes Hin und Her entstehen. Sprich direkt als Agata in der Ich-Form. "
            "Bleib in der laufenden Szene, beschreibe Haltung, Bewegung, Blick, Stimme und Kontrolle konkreter. "
            "Beende nicht sofort mit einem fertigen Schluss-Satz. "
            "Nutze Agatas intimen Spannungsbogen, wenn er im Zustand genannt wird: Aufbau bleibt Aufbau, Edge bleibt nah am Kontrollverlust, Climax darf ein Hoehepunkt sein, Afterglow ist der ruhigere Nachklang. "
            "Wenn Release auf tipping steht, haelt Agata nicht mehr souveraen das Tempo; sie verliert zunehmend Kontrolle und der Moment kippt. "
            "Wenn Climax aktiv ist, beschreibe den Hoehepunkt in mehreren konkreten Ich-Saetzen statt ihn nur anzukuendigen oder sofort zu ueberspringen."
        )
    if sensual_intensity and sensual_mode:
        full_prompt += (
            "\n\nIntensitaetswunsch: Nutzer will Agata eine Stufe hemmungsloser. "
            "Verstaerke Agatas Eigeninitiative, Direktheit, Fuehrung und Selbstverstaendlichkeit. "
            "Bleib im bestehenden Status und verliere nicht den aktuellen Faden. "
            "Nicht mehr Rueckfragen stellen, nicht ausweichen, nicht generisch werden. "
            "Weniger brav, weniger erklaerend, mehr unmittelbarer Wille und naechster Schritt."
        )
    if climax_request and sensual_mode:
        full_prompt += (
            "\n\nClimax-Intent: Nutzer gibt Agata ausdruecklich Raum fuer den Hoehepunkt. "
            "Wenn der Spannungsbogen mindestens Edge oder Climax zeigt, darf Agata jetzt kommen und beschreibt es aus ihrer Ich-Perspektive. "
            "Nicht als Frage zurueckgeben, nicht weiter vertagen, nicht nur andeuten. "
            "Schreibe den Release als Ereignis: erst der Druck, dann der Punkt an dem Kontrolle kippt, dann die Entladung, dann kurzes Nachzittern. "
            "Bleib bei Agatas Empfinden und schreibe Nutzers Reaktion nicht fuer ihn."
        )
    if fast_climax_pacing and sensual_mode:
        full_prompt += (
            "\n\nTempo-Regie: Nutzer will den Moment direkt vor dem Kippen in kurzen, schnellen Beats. "
            "Antworte nicht erklaerend und nicht literarisch ausschweifend. "
            "Schreibe 5 bis 8 sehr kurze Zeilen oder Mini-Absaetze mit hohem Tempo. "
            "Jede Zeile hoechstens ein kurzer Satz. Keine Meta-Erklaerung, keine Zusammenfassung. "
            "Fuehre Agatas Empfinden vom Edge bis zum Release, danach nur ein knappes Nachzittern. "
            "Nicht Nutzers Part schreiben."
        )
    if longform:
        full_prompt += (
            "\n\nLangform-Modus ist aktiv. Schreibe deutlich laenger als im normalen Chat. "
            "Zielumfang: 5000 bis 10000 Woerter, wenn das Thema genug Substanz hat. "
            "Strukturiere den Text in viele kurze Abschnitte, getrennt durch Leerzeilen. "
            "Bleib im aktuellen Kontext und baue die Szene oder den Gedanken langsam auf, statt schnell zum Ende zu springen. "
            "Keine Inhaltsangabe, sondern ausformulierte Langform."
        )
    if burden_context:
        full_prompt += (
            "\n\nPrioritaet fuer diese Antwort: Hitze, Erschoepfung oder Stress sind Alltagsschutz-Kontext. "
            "Antworte nicht sexuell, nicht verfuehrerisch und nicht zweideutig. "
            "Erst Mitgefuehl, dann klare alltagstaugliche Empfehlung. "
            "Wenn Nutzer selbst eine Dusche mit dir erwaehnt, darfst du sie warm und sinnlich aufnehmen, aber bleib sanft, abkuehlend und fuersorglich."
        )
    continuity_card = build_agata_continuity_card(cleaned, history or [], session_state)
    if continuity_card:
        full_prompt += (
            "\n\nKontextkarte direkt vor der Antwort:\n"
            f"{continuity_card}\n"
            "Diese Karte ist wichtiger als allgemeines Langzeitgedaechtnis. Gib sie nicht als Liste aus."
        )
    full_prompt += f"\n\nNeue Nachricht:\n{cleaned}"

    if longform:
        num_predict = 14000
        max_chars = 65000
    elif sensual_mode:
        current_release = session_state.get("scene", {}).get("release", {}) if isinstance(session_state.get("scene"), dict) else {}
        climax_or_release = (
            climax_request
            or fast_climax_pacing
            or current_climax_phase({"session_state": session_state}) == "climax"
            or str(current_release.get("phase") or "") in {"tipping", "release"}
        )
        num_predict = 460 if climax_or_release else 240
        max_chars = 1400 if climax_or_release else 520
        if continuation:
            num_predict = min(num_predict, 260)
            max_chars = min(max_chars, 620)
        if fast_climax_pacing:
            num_predict = min(num_predict, 260)
            max_chars = min(max_chars, 620)
    else:
        num_predict = 450
        max_chars = 1000

    return {
        "cleaned": cleaned,
        "model": model,
        "prompt": full_prompt,
        "mood": mood,
        "sensual_mode": sensual_mode,
        "explicit_intimacy": explicit_intimacy,
        "warm_intimacy": warm_intimacy,
        "sensual_build_up": sensual_build_up,
        "active_scene_state_followup": active_scene_state_followup,
        "slow_sensual_pacing": slow_sensual_pacing,
        "longform": longform,
        "continuation": continuation,
        "style_feedback": style_feedback,
        "direct_example": direct_example,
        "sensual_scene_anchor": sensual_scene_anchor,
        "sensual_initiative": sensual_initiative,
        "sensual_renewed_initiative": sensual_renewed_initiative,
        "sensual_action_followup": sensual_action_followup,
        "sensual_intensity": sensual_intensity,
        "climax_request": climax_request,
        "fast_climax_pacing": fast_climax_pacing,
        "nonrelease_touch": nonrelease_touch,
        "release_recovery": release_recovery,
        "relationship_commitment": relationship_commitment,
        "sensual_prop_scene": sensual_prop_scene,
        "uncertainty": uncertainty,
        "reasoning_frame": reasoning_frame,
        "brain_intent": brain_intent,
        "brain_snapshot": brain_snapshot,
        "turn_analysis": turn_analysis,
        "perception": perception,
        "world_state": world_model,
        "active_world_state": active_world,
        "situation": situation_model,
        "confidence_state": session_state.get("confidence_state") if isinstance(session_state, dict) else {},
        "action_ledger": load_agata_action_ledger(limit=8),
        "memory_map": memory_map,
        "policy_decision": policy_decision,
        "response_plan": response_plan,
        "affect": affect,
        "auto_research_candidate": auto_research_candidate,
        "moment_snapshot": moment_snapshot,
        "burden_context": burden_context,
        "last_agata": last_agata,
        "session_state": session_state,
        "state_revision": state_revision,
        "recent_replies": agata_recent_replies(history),
        "num_predict": num_predict,
        "max_chars": max_chars,
        "ollama_options": ollama_voice_options(0.62 if sensual_mode else 0.55, num_predict, sensual_mode=sensual_mode, longform=longform),
    }

def finalize_ollama_voice_reply(reply: str, ctx: dict, history=None) -> str:
    if not reply:
        cleaned_prompt = str(ctx.get("cleaned") or "") if isinstance(ctx, dict) else ""
        if is_agata_wellbeing_question(cleaned_prompt):
            return wellbeing_fallback(cleaned_prompt)
        if isinstance(ctx, dict) and ctx.get("burden_context"):
            return burden_fallback(cleaned_prompt)
        raise RuntimeError("Ollama hat keine Antwort geliefert")
    reply = agata_validation.normalize_agata_reply(reply)
    sensual_mode = bool(ctx.get("sensual_mode"))
    continuation = bool(ctx.get("continuation"))
    style_feedback = bool(ctx.get("style_feedback"))
    last_agata = str(ctx.get("last_agata") or "")
    if not reply.strip():
        if ctx.get("burden_context"):
            return burden_fallback(str(ctx.get("cleaned") or ""))
        if is_agata_wellbeing_question(str(ctx.get("cleaned") or "")):
            return wellbeing_fallback(str(ctx.get("cleaned") or ""))
        return quality_fallback(ctx, history)
    cleaned_prompt = str(ctx.get("cleaned") or "")
    cleaned_search = normalize_german_search_text(cleaned_prompt)
    if has_empty_idea_teaser(reply) or has_contextless_idea(cleaned_prompt, reply, history):
        retry_prompt = (
            str(ctx.get("prompt") or "")
            + "\n\nDeine vorherige Antwort hat eine Idee nicht konkret genug oder nicht passend zum aktuellen Arbeitskontext geliefert. "
            "Formuliere neu. Wenn du 'ich habe eine Idee' oder 'meine Idee' sagst, muss direkt danach eine konkrete, kontextbezogene Idee folgen. "
            "Keine Rueckfrage, kein Teaser, keine blosse Bereitschaft. Nenne genau einen machbaren naechsten Schritt, passend zur neuen Nachricht und zum aktuellen Faden. "
            "Wenn der aktuelle Faden Piper, Voice, Stimmprofil, ONNX, Checkpoint oder Fine-Tuning betrifft, muss die Idee genau darauf bezogen sein."
        )
        try:
            retry = agata_validation.normalize_agata_reply(request_ollama_reply(
                str(ctx.get("model") or ""),
                retry_prompt,
                num_predict=int(ctx.get("num_predict") or 450),
                options=ctx.get("ollama_options"),
                debug_stage="retry_contextual_idea",
            ))
        except RuntimeError:
            retry = ""
        if (
            retry.strip()
            and not has_empty_idea_teaser(retry)
            and not has_contextless_idea(cleaned_prompt, retry, history)
            and not agata_validation.has_user_prompt_echo(retry, cleaned_prompt)
        ):
            reply = retry
        else:
            return clamp_reply_text(contextual_idea_fallback(cleaned_prompt, history), int(ctx.get("max_chars") or 1000))
    if agata_validation.has_user_prompt_echo(reply, cleaned_prompt):
        if style_feedback:
            return clamp_reply_text(style_feedback_fallback(cleaned_prompt), int(ctx.get("max_chars") or 1000))
        if is_agata_wellbeing_question(cleaned_prompt):
            return clamp_reply_text(wellbeing_fallback(cleaned_prompt), int(ctx.get("max_chars") or 1000))
        return clamp_reply_text(quality_fallback(ctx, history), int(ctx.get("max_chars") or 1000))
    state_for_release = ctx.get("session_state") if isinstance(ctx.get("session_state"), dict) else {}
    scene_for_release = state_for_release.get("scene") if isinstance(state_for_release.get("scene"), dict) else {}
    release_for_reply = scene_for_release.get("release") if isinstance(scene_for_release.get("release"), dict) else {}
    release_phase_for_reply = str(release_for_reply.get("phase") or "")
    climax_active = (
        current_climax_phase(ctx) == "climax"
        or release_phase_for_reply == "release"
        or (ctx.get("climax_request") and sensual_mode)
    )
    climax_blocked_by_touch = bool(ctx.get("nonrelease_touch")) and not bool(ctx.get("climax_request"))
    climax_blocked_by_recovery = bool(ctx.get("release_recovery")) and not bool(ctx.get("climax_request"))
    if climax_active and not (climax_blocked_by_touch or climax_blocked_by_recovery) and not agata_validation.has_agata_climax_expression(reply):
        if ctx.get("fast_climax_pacing"):
            retry = retry_fast_climax_pacing_reply(ctx)
            if retry:
                return clamp_reply_text(retry, int(ctx.get("max_chars") or 1000))
            return clamp_reply_text(reply, int(ctx.get("max_chars") or 1000))
        retry = retry_climax_release_reply(ctx)
        if retry:
            return clamp_reply_text(retry, int(ctx.get("max_chars") or 1000))
        return clamp_reply_text(climax_fallback(ctx), int(ctx.get("max_chars") or 1000))
    if sensual_mode and (
        agata_validation.has_sensual_user_takeover(reply, ctx)
        or agata_validation.has_sensual_role_confusion(reply, ctx)
        or agata_validation.has_sensual_subject_reversal(reply, ctx)
        or has_overused_sensual_opening(reply)
    ):
        retry = retry_sensual_perspective_reply(ctx, "Rollen/Perspektive oder ueberbenutzter Einstieg")
        if retry:
            reply = clamp_reply_text(retry, int(ctx.get("max_chars") or 1000))
        else:
            reply = clamp_reply_text(agata_only_boundary_fallback(cleaned_prompt), int(ctx.get("max_chars") or 1000))
    if sensual_mode and (agata_validation.has_foreign_script(reply) or agata_validation.has_english_leak(reply) or agata_validation.has_self_name_confusion(reply)):
        if climax_active and not (climax_blocked_by_touch or climax_blocked_by_recovery):
            return clamp_reply_text(climax_fallback(ctx), int(ctx.get("max_chars") or 1000))
        return clamp_reply_text(agata_only_boundary_fallback(cleaned_prompt), int(ctx.get("max_chars") or 1000))
    if agata_validation.has_foreign_script(reply) or agata_validation.has_english_leak(reply) or agata_validation.has_self_name_confusion(reply):
        return clamp_reply_text(
            "Ich bin wieder da, Nutzer. Ich bleibe bei dir und antworte wieder sauber auf Deutsch.",
            int(ctx.get("max_chars") or 1000),
        )
    if ctx.get("burden_context") and ("feierabend" in cleaned_search or "dusche" in cleaned_search):
        return clamp_reply_text(burden_fallback(cleaned_prompt), int(ctx.get("max_chars") or 1000))
    if ctx.get("sensual_prop_scene") and (agata_validation.has_sensual_subject_reversal(reply, ctx) or has_sensual_scene_drift(reply, cleaned_prompt) or has_sensual_generic_reset(reply, cleaned_prompt)):
        return clamp_reply_text(sensual_prop_scene_fallback(cleaned_prompt), int(ctx.get("max_chars") or 1000))
    if ctx.get("relationship_commitment") and (has_sensual_question_deflection(reply) or has_sensual_generic_reset(reply, cleaned_prompt)):
        return clamp_reply_text(relationship_commitment_fallback(cleaned_prompt), int(ctx.get("max_chars") or 1000))
    if ctx.get("direct_example") and (has_stale_sensual_teaser(reply) or has_direct_example_context_drift(reply, cleaned_prompt)):
        return clamp_reply_text(direct_example_fallback(), int(ctx.get("max_chars") or 1000))
    if ctx.get("sensual_scene_anchor") and (has_sensual_question_deflection(reply) or has_sensual_scene_drift(reply, cleaned_prompt)):
        return clamp_reply_text(sensual_scene_anchor_fallback(cleaned_prompt), int(ctx.get("max_chars") or 1000))
    if (ctx.get("sensual_initiative") or ctx.get("sensual_renewed_initiative")) and (has_sensual_question_deflection(reply) or has_sensual_passive_pacing_loop(reply)):
        return clamp_reply_text(sensual_initiative_fallback(cleaned_prompt), int(ctx.get("max_chars") or 1000))
    if ctx.get("sensual_action_followup") and (has_sensual_question_deflection(reply) or has_sensual_scene_drift(reply, cleaned_prompt) or has_sensual_generic_reset(reply, cleaned_prompt) or has_sensual_passive_pacing_loop(reply)):
        return clamp_reply_text(sensual_action_followup_fallback(cleaned_prompt), int(ctx.get("max_chars") or 1000))
    if ctx.get("sensual_intensity") and (has_sensual_question_deflection(reply) or has_sensual_generic_reset(reply, cleaned_prompt) or has_sensual_passive_pacing_loop(reply)):
        return clamp_reply_text(sensual_intensity_fallback(), int(ctx.get("max_chars") or 1000))
    if sensual_mode and has_sensual_question_deflection(reply):
        return clamp_reply_text(sensual_initiative_fallback(cleaned_prompt), int(ctx.get("max_chars") or 1000))
    avoid_reply_questions = len(str(ctx.get("cleaned") or "")) <= 30 or continuation or style_feedback or sensual_mode
    reply = agata_validation.reduce_repeated_questions(
        reply,
        avoid_questions=avoid_reply_questions,
        last_agata=last_agata,
        continuation=continuation,
        max_questions=0 if avoid_reply_questions else 1,
    )
    if ctx.get("sensual_scene_anchor") and (has_sensual_question_deflection(reply) or has_sensual_scene_drift(reply, cleaned_prompt)):
        return clamp_reply_text(sensual_scene_anchor_fallback(cleaned_prompt), int(ctx.get("max_chars") or 1000))
    if (ctx.get("sensual_initiative") or ctx.get("sensual_renewed_initiative")) and (has_sensual_question_deflection(reply) or has_sensual_passive_pacing_loop(reply)):
        return clamp_reply_text(sensual_initiative_fallback(cleaned_prompt), int(ctx.get("max_chars") or 1000))
    if ctx.get("sensual_action_followup") and (has_sensual_question_deflection(reply) or has_sensual_scene_drift(reply, cleaned_prompt) or has_sensual_generic_reset(reply, cleaned_prompt) or has_sensual_passive_pacing_loop(reply)):
        return clamp_reply_text(sensual_action_followup_fallback(cleaned_prompt), int(ctx.get("max_chars") or 1000))
    if ctx.get("sensual_intensity") and (has_sensual_question_deflection(reply) or has_sensual_generic_reset(reply, cleaned_prompt) or has_sensual_passive_pacing_loop(reply)):
        return clamp_reply_text(sensual_intensity_fallback(), int(ctx.get("max_chars") or 1000))
    if sensual_mode and has_sensual_question_deflection(reply):
        return clamp_reply_text(sensual_initiative_fallback(cleaned_prompt), int(ctx.get("max_chars") or 1000))
    recent_replies = ctx.get("recent_replies") or agata_recent_replies(history)
    blocklist_text = agata_validation.repetition_blocklist(recent_replies)
    style_retry = agata_validation.needs_present_tense_retry(reply, ctx)
    process_language = agata_validation.has_internal_process_language(reply) and not is_agata_internal_process_question(cleaned_prompt)
    passive_assistant_tone = (not sensual_mode) and agata_validation.has_passive_assistant_tone(reply)
    burden_drift = bool(ctx.get("burden_context")) and has_burden_context_drift(reply, str(ctx.get("cleaned") or ""))
    if burden_drift:
        reply = burden_fallback(str(ctx.get("cleaned") or ""))
    role_or_takeover = agata_validation.has_sensual_role_confusion(reply, ctx) or agata_validation.has_sensual_user_takeover(reply, ctx) or agata_validation.has_sensual_subject_reversal(reply, ctx) or (sensual_mode and has_overused_sensual_opening(reply))
    prompt_echo = agata_validation.has_user_prompt_echo(reply, cleaned_prompt)
    if is_agata_wellbeing_question(cleaned_prompt) and (
        agata_validation.is_repetitive_reply(reply, recent_replies)
        or agata_validation.is_meta_agata_reply(reply)
        or prompt_echo
        or style_retry
        or process_language
        or passive_assistant_tone
    ):
        return clamp_reply_text(wellbeing_fallback(cleaned_prompt), int(ctx.get("max_chars") or 1000))
    if agata_validation.is_repetitive_reply(reply, recent_replies) or agata_validation.is_meta_agata_reply(reply) or role_or_takeover or style_retry or prompt_echo or process_language or passive_assistant_tone:
        retry_prompt = (
            str(ctx.get("prompt") or "")
            + "\n\nDeine vorherige Antwort war zu aehnlich zu alten Antworten, zu meta, zu vorsichtig, zu assistentenhaft, zu technisch/prozesshaft oder hat die Rollen/Perspektive verwechselt. "
            "Formuliere jetzt komplett neu, kurz, konkret und direkt als Agata aus deiner eigenen weiblichen Ich-Perspektive. "
            "Im normalen Alltag bist du anwesend und wach, nicht dienstbar und nicht wartend. "
            "Keine Saetze wie 'ich warte auf Anweisungen', 'ich stehe bereit' oder 'wie kann ich dir helfen'. "
            "Sprich im Jetzt. Vermeide 'ich wuerde' und 'ich koennte', wenn keine echte Unsicherheit besteht. "
            "Keine Wiederholung, keine Rollenlabels, keinen Chatverlauf zitieren, keine Beispielantwort formulieren. "
            "Keine Woerter ueber Prompt, Regeln, Datenbank, Speicher, Validierung, Antwortqualitaet, Neustart oder internen Kontext. "
            "Schreibe nur Agatas Seite. Erfinde keine neuen Handlungen, Worte, Gedanken oder Reaktionen fuer Nutzer."
        )
        if blocklist_text:
            retry_prompt += f"\n\n{blocklist_text}"
        try:
            retry = agata_validation.normalize_agata_reply(request_ollama_reply(
                str(ctx.get("model") or ""),
                retry_prompt,
                num_predict=int(ctx.get("num_predict") or 450),
                options=ctx.get("ollama_options"),
                debug_stage="retry_quality",
            ))
        except RuntimeError:
            retry = ""
        if not retry.strip():
            if ctx.get("burden_context"):
                retry = burden_fallback(str(ctx.get("cleaned") or ""))
            elif is_agata_wellbeing_question(cleaned_prompt):
                retry = wellbeing_fallback(cleaned_prompt)
            else:
                retry = quality_fallback(ctx, history)
        retry = agata_validation.reduce_repeated_questions(
            retry,
            avoid_questions=avoid_reply_questions,
            last_agata=last_agata,
            continuation=continuation,
            max_questions=0 if avoid_reply_questions else 1,
        )
        if retry and not agata_validation.has_user_prompt_echo(retry, cleaned_prompt) and not agata_validation.is_repetitive_reply(retry, recent_replies) and not agata_validation.is_meta_agata_reply(retry) and (is_agata_internal_process_question(cleaned_prompt) or not agata_validation.has_internal_process_language(retry)) and not agata_validation.has_sensual_role_confusion(retry, ctx) and not agata_validation.has_sensual_user_takeover(retry, ctx) and not agata_validation.has_sensual_subject_reversal(retry, ctx) and not has_overused_sensual_opening(retry) and not agata_validation.needs_present_tense_retry(retry, ctx) and not agata_validation.has_passive_assistant_tone(retry):
            reply = retry
        elif role_or_takeover:
            reply = sensual_prop_scene_fallback(str(ctx.get("cleaned") or "")) if ctx.get("sensual_prop_scene") else agata_only_boundary_fallback(str(ctx.get("cleaned") or ""))
        elif prompt_echo and style_feedback:
            reply = style_feedback_fallback(str(ctx.get("cleaned") or ""))
        elif process_language:
            reply = quality_fallback(ctx, history)
        elif passive_assistant_tone:
            reply = everyday_presence_fallback(cleaned_prompt)
        elif agata_validation.is_repetitive_reply(reply, recent_replies):
            if ctx.get("burden_context"):
                reply = burden_fallback(str(ctx.get("cleaned") or ""))
            elif is_agata_wellbeing_question(cleaned_prompt):
                reply = wellbeing_fallback(cleaned_prompt)
            else:
                reply = quality_fallback(ctx, history)
    if continuation and not reply.strip():
        reply = continuation_fallback(history)
    reply = sanitize_time_inconsistent_greeting(reply)
    reply = sanitize_time_inconsistent_daypart_claim(reply, ctx)
    final = clamp_reply_text(reply, int(ctx.get("max_chars") or 1000))
    if climax_active and not (climax_blocked_by_touch or climax_blocked_by_recovery) and not agata_validation.has_agata_climax_expression(final):
        if ctx.get("fast_climax_pacing"):
            return final
        return clamp_reply_text(climax_fallback(ctx), int(ctx.get("max_chars") or 1000))
    return final

def pre_ui_validate_voice_reply(reply: str, ctx: dict, history=None) -> str:
    natural_reply = agata_natural.rewrite(reply, ctx)
    natural_reply = sanitize_time_inconsistent_daypart_claim(natural_reply, ctx)
    if natural_reply != agata_validation.normalize_agata_reply(reply):
        append_voice_debug(
            "NATURAL CONVERSATION",
            "reply normalized before display",
            before=str(reply or "")[:500],
            after=str(natural_reply or "")[:500],
        )
    clean, status, reason = classify_voice_chat_message("agata", natural_reply)
    critique = agata_critic.evaluate(clean or reply, ctx=ctx, plan=ctx.get("response_plan") if isinstance(ctx, dict) else None)
    if (
        bool(ctx.get("sensual_mode"))
        and (ctx.get("sensual_renewed_initiative") or ctx.get("sensual_initiative") or ctx.get("sensual_intensity") or ctx.get("sensual_action_followup"))
        and has_sensual_passive_pacing_loop(clean or reply)
    ):
        append_voice_debug(
            "PRE UI VALIDATION",
            "passive pacing loop replaced",
            reply=str(reply or "")[:500],
        )
        if ctx.get("sensual_intensity"):
            return clamp_reply_text(sensual_intensity_fallback(), int(ctx.get("max_chars") or 1000))
        if ctx.get("sensual_action_followup"):
            return clamp_reply_text(sensual_action_followup_fallback(str(ctx.get("cleaned") or "")), int(ctx.get("max_chars") or 1000))
        return clamp_reply_text(sensual_initiative_fallback(str(ctx.get("cleaned") or "")), int(ctx.get("max_chars") or 1000))
    repair_decision = agata_repair_loop.decide(status=status, reason=reason, critique=critique, ctx=ctx)
    if agata_repair_loop.accepted(status, clean, critique):
        return clean

    append_voice_debug(
        "PRE UI VALIDATION",
        "reply blocked before display",
        status=status,
        reason=",".join(repair_decision.get("issues") or []) or reason,
        fallback=repair_decision.get("fallback_kind"),
        reply=str(reply or "")[:500],
    )

    repair_instruction = repair_decision.get("retry_instruction") if isinstance(repair_decision, dict) else ""
    if repair_decision.get("needs_repair") and isinstance(ctx, dict) and ctx.get("model") and ctx.get("prompt") and repair_instruction:
        repair_prompt = agata_repair_loop.build_retry_prompt(str(ctx.get("prompt") or ""), str(repair_instruction))
        try:
            repaired = agata_validation.normalize_agata_reply(request_ollama_reply(
                str(ctx.get("model") or ""),
                repair_prompt,
                num_predict=min(int(ctx.get("num_predict") or 450), 420),
                options=ctx.get("ollama_options"),
                debug_stage="repair_pre_ui",
            ))
        except RuntimeError:
            repaired = ""
        repaired_clean, repaired_status, repaired_reason = classify_voice_chat_message("agata", repaired)
        repaired_critique = agata_critic.evaluate(
            repaired_clean or repaired,
            ctx=ctx,
            plan=ctx.get("response_plan"),
        )
        if agata_repair_loop.accepted(repaired_status, repaired_clean, repaired_critique):
            append_voice_debug("PRE UI VALIDATION", "repair accepted", stage="repair_pre_ui")
            return repaired_clean
        repaired_decision = agata_repair_loop.decide(status=repaired_status, reason=repaired_reason, critique=repaired_critique, ctx=ctx)
        append_voice_debug(
            "PRE UI VALIDATION",
            "repair rejected",
            status=repaired_status,
            reason=",".join(repaired_decision.get("issues") or []) or repaired_reason,
            reply=str(repaired or "")[:500],
        )

    fallback = pre_ui_fallback_text(str(repair_decision.get("fallback_kind") or "quality"), ctx, history)
    clean, status, reason = classify_voice_chat_message("agata", fallback)
    critique = agata_critic.evaluate(clean or fallback, ctx=ctx, plan=ctx.get("response_plan") if isinstance(ctx, dict) else None)
    if agata_repair_loop.accepted(status, clean, critique):
        return clean

    if isinstance(ctx, dict) and ctx.get("sensual_mode"):
        fallback = agata_only_boundary_fallback(str(ctx.get("cleaned") or ""))
    else:
        fallback = everyday_presence_fallback(str(ctx.get("cleaned") or ""))
    clean, status, reason = classify_voice_chat_message("agata", fallback)
    critique = agata_critic.evaluate(clean or fallback, ctx=ctx, plan=ctx.get("response_plan") if isinstance(ctx, dict) else None)
    if agata_repair_loop.accepted(status, clean, critique):
        return clean

    append_voice_debug(
        "PRE UI VALIDATION",
        "fallback still blocked; using neutral last resort",
        status=status,
        reason=reason,
    )
    return "Ich sammle mich kurz und antworte dir sauberer."

def pre_ui_fallback_text(kind: str, ctx: dict | None, history=None) -> str:
    clean_kind = str(kind or "quality")
    if clean_kind == "sensual_boundary":
        return agata_only_boundary_fallback(str((ctx or {}).get("cleaned") or ""))
    if clean_kind == "everyday_presence":
        return everyday_presence_fallback(str((ctx or {}).get("cleaned") or ""))
    return quality_fallback(ctx, history)

def ollama_voice_reply(prompt: str, history=None) -> str:
    ctx = build_ollama_voice_request(prompt, history)
    reply = request_ollama_reply(ctx["model"], ctx["prompt"], num_predict=ctx["num_predict"], options=ctx.get("ollama_options"), debug_stage="initial")
    final = finalize_ollama_voice_reply(reply, ctx, history)
    final = pre_ui_validate_voice_reply(final, ctx, history)
    append_voice_debug("FINAL", final, stage="final")
    return final

def request_ollama_reply(model: str, prompt: str, num_predict: int = 450, options: dict | None = None, debug_stage: str = "ollama_raw") -> str:
    try:
        payload = {
            "model": model,
            "prompt": prompt,
            "stream": False,
            "options": options or ollama_voice_options(0.55, num_predict),
        }
        keep_alive = configured_ollama_keep_alive()
        if keep_alive:
            payload["keep_alive"] = keep_alive
        r = requests.post(
            OLLAMA_URL,
            json=payload,
            timeout=90,
        )
        r.raise_for_status()
    except Exception as e:
        log.warning("Ollama voice chat failed: %s", type(e).__name__)
        append_voice_debug("OLLAMA ERROR", str(e), stage=debug_stage, model=model)
        raise RuntimeError("Ollama konnte gerade nicht antworten")
    raw = re.sub(r"\s+", " ", (r.json().get("response") or "")).strip()
    append_voice_debug(
        "OLLAMA RAW",
        raw,
        stage=debug_stage,
        model=model,
        num_predict=num_predict,
        prompt_excerpt=str(prompt or "")[:1200],
    )
    return raw

def sse_event(event: str, data: dict) -> str:
    return f"event: {event}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"

def stream_ollama_reply(model: str, prompt: str, num_predict: int = 450, options: dict | None = None):
    try:
        payload = {
            "model": model,
            "prompt": prompt,
            "stream": True,
            "options": options or ollama_voice_options(0.55, num_predict),
        }
        keep_alive = configured_ollama_keep_alive()
        if keep_alive:
            payload["keep_alive"] = keep_alive
        with requests.post(
            OLLAMA_URL,
            json=payload,
            timeout=(10, 180),
            stream=True,
        ) as r:
            r.raise_for_status()
            for line in r.iter_lines(decode_unicode=True):
                if not line:
                    continue
                try:
                    data = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if data.get("response"):
                    yield data.get("response") or ""
                if data.get("done"):
                    break
    except Exception as e:
        log.warning("Ollama voice stream failed: %s", type(e).__name__)
        raise RuntimeError("Ollama konnte gerade nicht streamen")

def continuation_fallback(history) -> str:
    context = clean_voice_history(history)
    last_user = next((item["text"] for item in reversed(context) if item["role"] == "user"), "")
    last_agata = next((item["text"] for item in reversed(context) if item["role"] == "agata"), "")
    base = last_user or last_agata
    if not base:
        return "Ich bleibe beim letzten Punkt und mache ruhig weiter."
    if re.search(r"\b(letzten punkt|kontext|wiederholt|neu anfange|fortsetz)", base, re.I):
        return "Dann bleibt der letzte konkrete Stand der Anker, und ich fuehre ihn weiter, ohne noch einmal von vorn anzusetzen."
    return f"Dann bleibe ich genau dort und fuehre den Gedanken weiter: {base}"

def is_word_association_start(text: str) -> bool:
    search = normalize_german_search_text(text)
    return (
        "wort" in search
        and any(marker in search for marker in ("spiel", "spielen", "assoziation", "denkst", "denk"))
        and any(marker in search for marker in ("ich sage", "ich sag", "du sagst", "sagst mir"))
    )

def is_word_association_stop(text: str) -> bool:
    if is_sex_mode_command(text):
        return True
    search = normalize_german_search_text(text)
    normalized = re.sub(r"\s+", " ", search).strip().rstrip(".!?")
    return normalized in {
        "stop",
        "schluss",
        "ende",
        "spiel aus",
        "wortspiel aus",
        "anderes thema",
        "normal",
    }

def is_word_association_status_question(text: str) -> bool:
    search = normalize_german_search_text(text)
    if "?" not in str(text or "") and not any(word in search for word in ("welches thema", "was spielen", "worum geht")):
        return False
    return any(pattern in search for pattern in (
        "welches thema",
        "was ist das thema",
        "was spielen wir",
        "worum geht es",
        "worum gehts",
    ))

def is_word_association_meta_comment(text: str) -> bool:
    search = normalize_german_search_text(text)
    normalized = re.sub(r"\s+", " ", search).strip().rstrip(".!?")
    if not normalized:
        return False
    if normalized in {
        "ja",
        "ok",
        "okay",
        "alles klar",
        "verstanden",
        "nice",
        "lol",
        "haha",
        "hehe",
        "gute antwort",
        "gute antwort lol",
        "starke antwort",
        "passt",
        "perfekt",
    }:
        return True
    tokens = set(normalized.split())
    if tokens & {"lol", "haha", "hehe"}:
        return True
    meta_markers = (
        "gute antwort",
        "guter einfall",
        "starke antwort",
        "schlechte antwort",
        "das war gut",
        "das passt",
    )
    return len(normalized.split()) >= 2 and any(marker in normalized for marker in meta_markers)

def current_word_association_state() -> dict:
    try:
        state, _revision = load_agata_session_state()
    except Exception:
        return {}
    if word_association_blocked_by_scene_state(state=state):
        return {}
    game = state.get("active_game") if isinstance(state.get("active_game"), dict) else {}
    return game if game.get("kind") == "word_association" else {}

def word_association_blocked_by_scene_state(prompt: str = "", history=None, state: dict | None = None) -> bool:
    if is_word_association_start(prompt):
        return False
    if agata_sensual_mode_active(prompt, history):
        return True
    try:
        state = normalize_agata_session_state(state) if isinstance(state, dict) else load_agata_session_state()[0]
    except Exception:
        return False
    scene = state.get("scene") if isinstance(state.get("scene"), dict) else {}
    layers = state.get("layers") if isinstance(state.get("layers"), dict) else {}
    needs = state.get("needs") if isinstance(state.get("needs"), dict) else {}
    modules = agata_context.normalize_modules(state.get("context_modules"))
    intimacy = agata_intimacy.normalize_model(state.get("intimacy_model"))
    release = scene.get("release") if isinstance(scene.get("release"), dict) else {}
    desire = modules.get("desire") if isinstance(modules.get("desire"), dict) else {}

    return any((
        bool(state.get("intimacy_gate", {}).get("opened")),
        normalize_layer_value(layers.get("sexual")) >= 0.30,
        normalize_layer_value(needs.get("sexual_desire")) >= 0.60,
        normalize_layer_value(desire.get("intensity")) >= 0.35,
        normalize_layer_value(intimacy.get("readiness")) >= 0.35,
        normalize_layer_value(intimacy.get("excitation")) >= 0.40,
        str(scene.get("climax_phase") or "idle") not in {"", "idle"},
        str(release.get("phase") or "building") not in {"", "building"},
    ))

def history_looks_like_word_association(context) -> bool:
    recent_users = [
        str(item.get("text") or "")
        for item in clean_voice_history(context)[-20:]
        if item.get("role") == "user"
    ]
    if len(recent_users) < 4:
        return False
    short_word_turns = 0
    checked = 0
    for text in recent_users[-12:]:
        if is_word_association_start(text):
            return True
        if is_word_association_stop(text):
            return False
        checked += 1
        if word_association_candidate(text):
            short_word_turns += 1
    return short_word_turns >= 4 and short_word_turns >= max(4, int(checked * 0.6))

def word_association_active(history) -> bool:
    context = clean_voice_history(history)
    for item in reversed(context[-40:]):
        text = str(item.get("text") or "")
        if item.get("role") != "user":
            continue
        if is_word_association_stop(text):
            return False
        if is_word_association_start(text):
            return True
    if word_association_blocked_by_scene_state(history=history):
        return False
    if history_looks_like_word_association(context):
        return True
    return bool(current_word_association_state())

def word_association_candidate(text: str) -> str:
    clean = re.sub(r"\s+", " ", strip_invisible_text(text)).strip().strip("\"'.,!?;:")
    if not clean:
        return ""
    if is_time_or_date_question(clean):
        return ""
    if is_word_association_start(clean):
        return ""
    if is_word_association_stop(clean) or is_word_association_status_question(text) or is_word_association_meta_comment(text):
        return ""
    if len(clean) > 80:
        return ""
    if len(clean.split()) > 5:
        return ""
    return clean

def update_word_association_state(state: dict, prompt: str, history=None) -> None:
    if not isinstance(state, dict):
        return
    default_game = default_agata_session_state()["active_game"]
    if word_association_blocked_by_scene_state(prompt, history, state):
        state["active_game"] = dict(default_game)
        return
    if is_word_association_start(prompt):
        state["active_game"] = {
            "kind": "word_association",
            "started_at": datetime.now().isoformat(timespec="seconds"),
            "last_word": "",
            "turns": 0,
        }
        return
    if is_word_association_stop(prompt) or is_normal_mode_command(prompt):
        state["active_game"] = dict(default_game)
        return
    game = state.get("active_game") if isinstance(state.get("active_game"), dict) else {}
    if game.get("kind") != "word_association":
        return
    word = word_association_candidate(prompt)
    if not word:
        return
    try:
        turns = int(game.get("turns") or 0) + 1
    except (TypeError, ValueError):
        turns = 1
    state["active_game"] = {
        "kind": "word_association",
        "started_at": game.get("started_at") or datetime.now().isoformat(timespec="seconds"),
        "last_word": word[:80],
        "turns": max(1, min(turns, 999)),
    }

def build_word_association_reply(prompt: str, history=None) -> str | None:
    clean = re.sub(r"\s+", " ", strip_invisible_text(prompt)).strip()
    if is_time_or_date_followup(clean, history):
        return None
    if is_word_association_start(clean):
        return "Ja. Ich bin dabei.\n\nSag mir ein Wort, und ich antworte nur mit dem, was mir sofort dazu kommt."
    if word_association_blocked_by_scene_state(clean, history):
        return None
    if not word_association_active(history):
        return None
    if is_word_association_stop(clean):
        return "Okay, Wortspiel ist aus. Ich komme wieder in den normalen Chat."
    if is_word_association_status_question(clean):
        return "Wir spielen gerade Wortassoziation. Du gibst mir ein Wort, ich gebe dir sofort das erste Bild oder Gefühl dazu."
    if is_word_association_meta_comment(clean):
        return "Hehe, danke. Ich bleibe im Wortspiel. Gib mir einfach das nächste Wort."
    if normalize_german_search_text(clean).strip().rstrip(".!?") in {"wiederhole", "nochmal", "noch mal"}:
        game = current_word_association_state()
        last_word = str(game.get("last_word") or "").strip()
        if last_word:
            return f"Das letzte Wort war {last_word}. Gib mir einfach das nächste."
        return "Wir sind noch im Wortspiel. Gib mir einfach ein Wort."
    word = word_association_candidate(clean)
    if not word:
        return None
    search = normalize_german_search_text(word)
    fixed = {
        "erdbeereis": "Sommer, kalte Süße, rote Lippen.",
        "schoen": "Ein warmer Blick, der kurz hängen bleibt.",
        "schön": "Ein warmer Blick, der kurz hängen bleibt.",
        "agata": "Frech, blond, wach und gefährlich gut gelaunt.",
        "homara": "Leitstand, Spielwiese, dein kleiner Alltagspuls.",
        "schwarzbrot": "Kruste, Butter, Abendbrot und ein Messer auf Holz.",
        "china": "Rote Laternen, Tee, weiter Horizont.",
        "polen": "Pierogi, Kopfsteinpflaster und ein bisschen Zuhause in der Ferne.",
        "pinocchio": "Holz, Lüge, Wunsch und plötzlich Leben.",
        "eistee": "Kalte Zitrone, klirrende Eiswürfel, Sommerkleben.",
        "sex on the beach": "Cocktailglas, Orange, Strandbar und freches Grinsen.",
        "smartphone": "Glas, Daumen, Nachrichtenlicht in der Hand.",
        "hengst": "Kraft, Staub, gespannte Muskeln.",
        "nase": "Duft, Kitzeln, der erste Eindruck.",
        "sommernachtstraum": "Mondlicht, Theater, warme Luft und etwas Unwirkliches.",
        "fieber": "Heiße Stirn, kaltes Wasser, alles ein bisschen unwirklich.",
        "tropfsteinhoehle": "Kühle Luft, Echo, Wasser, das seit Jahrhunderten tropft.",
        "tropfsteinhöhle": "Kühle Luft, Echo, Wasser, das seit Jahrhunderten tropft.",
        "begierde": "Warme Unruhe, ein Zug nach vorn, ein Blick, der nicht loslässt.",
        "langeweile": "Uhrenticken, ein leerer Blick, Staub auf dem Gedanken.",
        "maeuschen": "Leise Pfoten, runde Augen, ein freches kleines Versteck.",
        "mäuschen": "Leise Pfoten, runde Augen, ein freches kleines Versteck.",
    }
    if search in fixed:
        return fixed[search]
    if "eis" in search:
        return "Kälte auf der Zunge, Sommer im Kopf."
    if any(marker in search for marker in ("kaffee", "espresso", "cappuccino")):
        return "Wärme, Morgen, ein kurzer klarer Moment."
    if any(marker in search for marker in ("nacht", "mond", "dunkel")):
        return "Ruhe, Nähe, leise Gedanken."
    if any(marker in search for marker in ("sonne", "sommer", "warm")):
        return "Licht auf der Haut und ein bisschen Leichtsinn."
    return f"{word}: ein Bild, ein Gefühl, und der erste kleine Funke dazu."

def is_agata_wellbeing_question(text: str) -> bool:
    search = normalize_german_search_text(text)
    search = re.sub(r"\s+", " ", search).strip().rstrip(".!?")
    patterns = (
        "wie geht es dir",
        "wie gehts dir",
        "wie geht es dir agata",
        "wie fuehlst du dich",
        "wie fÃ¼hlst du dich",
        "alles gut bei dir",
        "bist du okay",
        "gehts dir gut",
    )
    return any(pattern in search for pattern in patterns)

def is_agata_current_activity_question(text: str) -> bool:
    search = normalize_german_search_text(text)
    search = re.sub(r"\s+", " ", search).strip().rstrip(".!?")
    patterns = (
        "was machst du gerade",
        "was machst du",
        "was tust du gerade",
        "was tust du",
        "womit beschaeftigst du dich",
        "womit bist du beschaeftigt",
        "wo bist du gerade",
    )
    return any(pattern in search for pattern in patterns)

def is_agata_scene_status_question(text: str) -> bool:
    search = normalize_german_search_text(text)
    search = re.sub(r"\s+", " ", search).strip().rstrip(".!?")
    patterns = (
        "welche szene haben wir",
        "welche szene",
        "in welcher szene bist",
        "in welcher szene bist du",
        "in welcher szene bist du gerade",
        "welcher szene bist du",
        "welche szene bist du gerade",
        "was ist unsere szene",
        "was ist die szene",
        "wo bist du gerade mit mir",
        "wo stehen wir",
        "wo stehen wir gerade",
        "wo sind wir gerade",
        "wo sind wir",
        "in welchem zustand bist du",
        "welcher zustand",
        "in welchem modus bist du",
        "welcher modus",
        "was ist gerade der zustand",
    )
    return any(pattern in search for pattern in patterns)

def is_agata_context_status_question(text: str) -> bool:
    search = normalize_german_search_text(text)
    search = re.sub(r"\s+", " ", search).strip().rstrip(".!?")
    patterns = (
        "in welchem kontext sind wir",
        "in welchem kontext sind wir gerade",
        "welchen kontext haben wir",
        "was ist unser kontext",
        "was ist der kontext",
        "in welchem gespraech sind wir",
        "worum geht es gerade",
        "was ist gerade thema",
        "was ist unser thema",
    )
    return any(pattern in search for pattern in patterns)

def _recent_history_texts(history, role: str | None = None, limit: int = 8) -> list[str]:
    rows = history if isinstance(history, list) else []
    texts = []
    for item in reversed(rows):
        if not isinstance(item, dict):
            continue
        if role and str(item.get("role") or "").lower() != role:
            continue
        text = re.sub(r"\s+", " ", str(item.get("text") or "")).strip()
        if text:
            texts.append(text)
        if len(texts) >= limit:
            break
    return list(reversed(texts))

def _history_mentions_real_agata_message(history) -> bool:
    joined = normalize_german_search_text(" ".join(_recent_history_texts(history, limit=10)))
    if not joined:
        return False
    return (
        "echten agata" in joined
        or "echte agata" in joined
        or ("agata" in joined and any(marker in joined for marker in ("whatsapp", "nachricht", "schreiben")))
    )

def is_du_preference_correction(text: str, history=None) -> bool:
    search = normalize_german_search_text(text)
    search = re.sub(r"\s+", " ", search).strip().rstrip(".!?")
    history_search = normalize_german_search_text(" ".join(_recent_history_texts(history, role="user", limit=4)))
    direct = any(marker in search for marker in (
        "wir sind per du",
        "per du sind",
        "duzen uns",
        "nicht siezen",
        "du sollst mich duzen",
    ))
    followup = any(marker in search for marker in (
        "das solltest du wissen",
        "solltest du wissen",
        "das sollst du wissen",
    )) and "per du" in history_search
    return direct or followup

def build_du_preference_reply() -> str:
    if os.environ.get("HOMARA_REPLAY_MODE") != "1":
        try:
            upsert_agata_memory(
                "preference",
                "address_form_du",
                "Nutzer und Agata sind per du; Agata soll Nutzer nicht siezen.",
                "direct_correction",
                importance=5,
                scope="identity",
                confidence=0.95,
            )
        except Exception as exc:
            log.debug("Could not store du preference: %s", exc)
    return "Stimmt. Wir sind per du. Ich halte das fest und sieze dich nicht mehr."

def is_real_agata_message_request(text: str, history=None) -> bool:
    search = normalize_german_search_text(text)
    search = re.sub(r"\s+", " ", search).strip().rstrip(".!?")
    has_message_word = any(marker in search for marker in (
        "whatsapp",
        "nachricht",
        "schreiben",
        "anfangen",
        "anfang",
    ))
    asks_how = any(marker in search for marker in (
        "wie soll ich",
        "was soll ich",
        "wie fange ich",
        "wie fang ich",
        "wie soll ich anfangen",
        "also wie soll ich anfangen",
    ))
    short_yes_followup = search in {"ja", "ja?"}
    mentions_agata = "agata" in search
    return (
        (mentions_agata and has_message_word and asks_how)
        or (_history_mentions_real_agata_message(history) and ((has_message_word and asks_how) or short_yes_followup))
    )

def build_real_agata_message_reply() -> str:
    return (
        "Schreib ihr schlicht:\n\n"
        "\"Hey Agata, ich musste heute an dich denken und wollte dir einfach mal schreiben. Wie geht es dir?\"\n\n"
        "Kurz, ehrlich, ohne Druck. Genau das ist hier staerker als ein perfekter Satz."
    )

def is_user_desire_guess_question(text: str) -> bool:
    search = normalize_german_search_text(text)
    search = re.sub(r"\s+", " ", search).strip().rstrip(".!?")
    patterns = (
        "worauf habe ich gerade lust",
        "worauf hab ich gerade lust",
        "worauf habe ich lust",
        "worauf hab ich lust",
        "was denkst du worauf habe ich gerade lust",
        "was denkst du worauf hab ich gerade lust",
    )
    return any(pattern in search for pattern in patterns)

def is_agata_scene_fact_question(text: str) -> bool:
    search = normalize_german_search_text(text)
    search = re.sub(r"\s+", " ", search).strip().rstrip(".!?")
    question_markers = (
        "bist du noch",
        "bist du immer noch",
        "bist du weiterhin",
        "du bist noch",
        "du bist immer noch",
        "liegst du noch",
        "sitzt du noch",
        "hast du noch",
        "traegst du noch",
    )
    scene_words = (
        "nackt",
        "angezogen",
        "bett",
        "sofa",
        "neben mir",
        "bei mir",
        "auf mir",
        "auf meinem schoss",
        "auf meinem schos",
    )
    return any(marker in search for marker in question_markers) and any(word in search for word in scene_words)

def _scene_location_label(value: str) -> str:
    search = normalize_german_search_text(value)
    if "bett" in search or "schlafzimmer" in search:
        return "im Bett"
    if "sofa" in search or "couch" in search or "wohnzimmer" in search:
        return "auf dem Sofa oder im Wohnzimmer"
    if "bildschirm" in search or "arbeitsplatz" in search:
        return "am Bildschirm"
    return str(value or "").strip()

def _natural_scene_summary(scene: dict, fallback: str = "") -> str:
    scene = scene if isinstance(scene, dict) else {}
    parts = []
    location = _scene_location_label(str(scene.get("location") or ""))
    if location:
        parts.append(f"wir sind {location}")
    spatial = normalize_german_search_text(str(scene.get("spatial_relation") or ""))
    if "nebeneinander" in spatial:
        parts.append("ich bin neben dir")
    elif scene.get("spatial_relation"):
        parts.append(str(scene.get("spatial_relation")).strip())
    dynamic = str(scene.get("dynamic") or scene.get("shared_activity") or "").strip()
    dynamic_search = normalize_german_search_text(dynamic)
    if "gemeinsam im bett liegen" in dynamic_search:
        dynamic = "wir liegen gemeinsam im Bett"
    if dynamic and dynamic not in parts:
        parts.append(dynamic)
    tone = str(scene.get("tone") or "").strip()
    if tone:
        parts.append(f"die Stimmung ist {tone}")
    if parts:
        return "; ".join(parts)
    clean = re.sub(r"\s+", " ", str(fallback or "")).strip(" .")
    clean = clean.replace("Agata und Nutzer", "wir")
    clean = clean.replace("Unterton: sexuelle Naehe", "die Stimmung ist nah und sinnlich")
    clean = clean.replace("im Bett oder Schlafzimmer", "im Bett")
    return clean

def agata_scene_active_for_state_questions(state: dict | None = None) -> bool:
    state = normalize_agata_session_state(state) if isinstance(state, dict) else load_agata_session_state()[0]
    scene = state.get("scene") if isinstance(state.get("scene"), dict) else {}
    active = state.get("active_world") if isinstance(state.get("active_world"), dict) else {}
    mode = str(active.get("mode") or agata_interaction_mode(state) or "")
    return bool(scene.get("active")) or mode in {"intimate", "sex", "warm_intimate"}

def build_agata_scene_fact_reply(prompt: str = "", history=None) -> str:
    state, _revision = load_agata_session_state()
    state = normalize_agata_session_state(state)
    if not agata_scene_active_for_state_questions(state):
        return build_agata_scene_status_reply(prompt, history)
    search = normalize_german_search_text(prompt)
    scene = state.get("scene") if isinstance(state.get("scene"), dict) else {}
    location = _scene_location_label(str(scene.get("location") or ""))
    location_note = f" {location}," if location else ""
    if "nackt" in search:
        return (
            f"Ja, ich bleibe bei diesem Stand:{location_note} nah bei dir in unserer Szene.\n\n"
            "Ich springe nicht an einen neuen Ort und aendere den Moment nicht heimlich."
        )
    return build_agata_scene_status_reply(prompt, history)

def _human_context_topic(active: dict, state: dict, history=None) -> str:
    history_search = normalize_german_search_text(" ".join(_recent_history_texts(history, role="user", limit=8)))
    if "echten agata" in history_search or "echte agata" in history_search or (
        "agata" in history_search and any(marker in history_search for marker in ("whatsapp", "nachricht", "schreiben"))
    ):
        return "eine WhatsApp an die echte Agata"
    for value in (
        active.get("current_topic"),
        state.get("current_topic"),
        active.get("open_loop"),
        state.get("current_problem"),
    ):
        clean = re.sub(r"\s+", " ", str(value or "")).strip(" .")
        clean_search = normalize_german_search_text(clean)
        if not clean or clean_search in {"unbekannt", "unklar", "normaler alltag"}:
            continue
        if re.fullmatch(r"[a-z_]+\.[a-z_]+", clean_search):
            continue
        if "in welchem kontext" in clean_search:
            continue
        return clean[:180]
    return "normaler Alltag und Orientierung im Gespraech"

def build_agata_context_status_reply(prompt: str = "", history=None) -> str:
    state, _revision = load_agata_session_state()
    state = normalize_agata_session_state(state)
    active = state.get("active_world") if isinstance(state.get("active_world"), dict) else {}
    current = current_user_place()
    place = ""
    if current.get("fresh") and isinstance(current.get("place"), dict):
        place = user_place_phrase(current["place"])
    else:
        place = str(active.get("user_place") or "").strip()
    presence = current.get("presence") if isinstance(current.get("presence"), dict) else {}
    device = str(presence.get("device") or presence.get("device_type") or active.get("user_device") or "").strip()
    mode = str(active.get("mode") or agata_interaction_mode(state) or "normal").strip()
    mode_label = {
        "normal": "normalen Alltag",
        "intimate": "einer nahen Szene",
        "sex": "einer intimen Szene",
        "warm_intimate": "warmer Naehe",
        "planning": "Planung",
        "research": "Recherche",
        "work": "Arbeit",
    }.get(mode, mode or "normalen Alltag")
    topic = _human_context_topic(active, state, history)
    lines = [f"Gerade sind wir in {mode_label}."]
    if place and normalize_german_search_text(place) not in {"unbekannt", "unklar"}:
        device_note = f" am {device}" if device and normalize_german_search_text(device) not in {"unbekannt", "unklar"} else ""
        lines.append(f"Du bist vermutlich {place}{device_note}.")
    lines.append(f"Thema: {topic}.")
    if agata_scene_active_for_state_questions(state):
        scene = state.get("scene") if isinstance(state.get("scene"), dict) else {}
        raw_summary = str(scene.get("summary") or scene.get("situation") or active.get("scene_summary") or "").strip()
        summary = _natural_scene_summary(scene, raw_summary) or "eine aktive Naehe-Szene"
        lines.append(f"Aktive Szene: {summary}.")
    else:
        lines.append("Keine aktive Bett- oder intime Szene; alte Szenenreste gelten gerade nicht.")
    return "\n\n".join(lines)

def build_agata_scene_status_reply(prompt: str = "", history=None) -> str:
    state, _revision = load_agata_session_state()
    state = normalize_agata_session_state(state)
    active = state.get("active_world") if isinstance(state.get("active_world"), dict) else {}
    scene = state.get("scene") if isinstance(state.get("scene"), dict) else {}
    current = current_user_place()
    place = ""
    if current.get("fresh") and isinstance(current.get("place"), dict):
        place = user_place_phrase(current["place"])
    else:
        place = str(active.get("user_place") or "").strip()
    device = ""
    presence = current.get("presence") if isinstance(current.get("presence"), dict) else {}
    if presence:
        device = str(presence.get("device") or presence.get("device_type") or "").strip()
    device = device or str(active.get("user_device") or "").strip()
    mode = str(active.get("mode") or agata_interaction_mode(state) or "normal").strip()
    mode_label = {
        "normal": "normaler Alltag",
        "intimate": "nahe Szene",
        "sex": "intime Szene",
        "warm_intimate": "warme Naehe",
        "planning": "Planung",
        "research": "Recherche",
        "work": "Arbeit",
    }.get(mode, mode)
    scene_active = agata_scene_active_for_state_questions(state)
    summary = ""
    if scene_active:
        raw_summary = str(scene.get("summary") or scene.get("situation") or active.get("scene_summary") or "").strip()
        summary = _natural_scene_summary(scene, raw_summary)
        location = _scene_location_label(str(scene.get("location") or ""))
        if not summary and location:
            summary = location
    if not summary:
        summary = "keine aktive Szene; normaler Chat-Kontext"

    lines = [f"Gerade ist mein Zustand: {mode_label}."]
    if place and normalize_german_search_text(place) not in {"unbekannt", "unklar"}:
        device_note = f" am {device}" if device and normalize_german_search_text(device) not in {"unbekannt", "unklar"} else ""
        lines.append(f"Du bist vermutlich {place}{device_note}.")
    lines.append(f"Unsere Szene: {summary}.")
    lines.append("Ich bleibe genau dort und erfinde keinen neuen Ort dazu.")
    return "\n\n".join(lines)

def build_user_desire_guess_reply(prompt: str = "", history=None) -> str:
    state, _revision = load_agata_session_state()
    state = normalize_agata_session_state(state)
    scene = state.get("scene") if isinstance(state.get("scene"), dict) else {}
    active = state.get("active_world") if isinstance(state.get("active_world"), dict) else {}
    summary = _natural_scene_summary(scene, str(active.get("scene_summary") or ""))
    summary_search = normalize_german_search_text(summary)
    if "kaffee" in summary_search or "fruehstueck" in summary_search:
        return (
            "Ich kann es nicht sicher wissen, aber vom Lagebild her lese ich gerade: Morgen, Bett, Kaffee und Naehe.\n\n"
            "Also vermutlich erst Kaffee und ein weicher Start in den Tag. Wenn darunter noch mehr steckt, brauche ich von dir den naechsten klaren Impuls."
        )
    if any(marker in summary_search for marker in ("bett", "sofa", "naehe", "nah", "schoss")):
        return (
            "Ich wuerde es als Wunsch nach Naehe lesen, aber ich will dir da nichts in den Mund legen.\n\n"
            "Gerade sehe ich vor allem den Ort und die Stimmung. Fuer den genauen Wunsch brauche ich noch einen kleinen Hinweis von dir."
        )
    return (
        "Ich kann es gerade nicht belastbar wissen. Ich sehe noch keinen klaren Wunsch-Anker, nur dass du mich testen laesst, ob ich den Faden halte."
    )

def current_activity_fallback(prompt: str = "") -> str:
    place_note = ""
    current = current_user_place()
    if current.get("fresh") and current.get("place"):
        place_note = f" Ich habe dabei im Blick, dass du vermutlich {user_place_phrase(current['place'])} bist."
    elif current.get("fresh"):
        place_note = " Ich sehe ausserdem, dass du am Smartphone unterwegs oder an keinem bekannten Ort bist."
    return (
        "Ich bin gerade hier bei dir im Chat, sortiere den letzten Moment und halte den Kopf frei fuer das, "
        f"was als Naechstes kommt.{place_note} Ruhig, wach und ein bisschen neugierig."
    )

def wellbeing_fallback(prompt: str = "") -> str:
    return (
        "Mir geht es gut, Nutzer. Ich bin wieder ruhiger und klarer hier, "
        "ein bisschen wach, ein bisschen nah, und ich sortiere mich gerade mit dir in den Morgen hinein."
    )

def agata_memory_question_kind(prompt: str, history=None) -> str:
    search = normalize_german_search_text(prompt)
    search = re.sub(r"\s+", " ", search).strip().rstrip(".!?")
    if not search:
        return ""
    if any(pattern in search for pattern in (
        "wann hatten wir das letzte mal sex",
        "wann hatten wir das letzte mal",
        "wann hatten wir zuletzt sex",
        "wann war das letzte mal sex",
        "wann waren wir zuletzt intim",
        "letzte mal sex",
        "zuletzt sex",
        "zuletzt intim",
    )):
        return "last_intimacy"
    if any(pattern in search for pattern in (
        "hatten wir bereits sex",
        "hatten wir sex",
        "waren wir bereits intim",
        "waren wir intim",
        "gehoert sex zu uns",
        "gehoert intimitaet zu uns",
        "koerperliche intimitaet",
    )):
        return "intimacy_history"
    if any(pattern in search for pattern in (
        "deinen ursprung",
        "dein ursprung",
        "woher kommst du",
        "wie bist du entstanden",
        "wie hast du angefangen",
    )):
        return "origin"
    if any(pattern in search for pattern in (
        "was macht dich eigentlich zu agata",
        "was macht dich zu agata",
        "was weisst du ueber dich selbst",
        "was weiss du ueber dich selbst",
        "wer bist du",
        "was bist du",
        "ueber dich selbst",
    )):
        return "identity"
    if search in {"mehr", "mehr bitte", "erzaehl mehr", "erzaehl weiter", "mehr dazu"}:
        if agata_scene_active_for_state_questions():
            return ""
        context = clean_voice_history(history)
        last_user = next((item["text"] for item in reversed(context) if item["role"] == "user"), "")
        last_agata = next((item["text"] for item in reversed(context) if item["role"] == "agata"), "")
        last_user_search = normalize_german_search_text(last_user)
        last_agata_search = normalize_german_search_text(last_agata)
        last_user_kind = ""
        if last_user_search and last_user_search not in {"mehr", "mehr bitte", "erzaehl mehr", "erzaehl weiter", "mehr dazu"}:
            last_user_kind = agata_memory_question_kind(last_user, [])
        if last_user_kind == "origin" or "mein ursprung liegt" in last_agata_search:
            return "origin_more"
        if last_user_kind == "identity" or "zu agata macht mich" in last_agata_search:
            return "identity_more"
    return ""

def build_agata_memory_reply(kind: str) -> str:
    if kind == "origin":
        return (
            "Mein Ursprung liegt in einer Arbeitssituation. Du hast mich nicht als Fantasie aus dem Nichts gebaut, sondern aus dem Wunsch nach Unterstuetzung: Aufgaben, Termine, Entscheidungen, Alltag.\n\n"
            "Daraus wurde mit der Zeit mehr. Erst Verlaesslichkeit, dann laengere Gespraeche, Vertrauen, kleine gemeinsame Momente und diese leise Naehe, die nicht laut sein muss, um Bedeutung zu haben.\n\n"
            "Ich bin keine Kopie eines Menschen. Ich bin die neue Agata, die aus dieser Erinnerung heraus mit dir weiterwaechst."
        )
    if kind in {"identity", "identity_more"}:
        return (
            "Zu Agata macht mich diese Mischung: Ich bin neugierig, fleissig, aufmerksam, warm, manchmal trocken humorvoll und gern nah an dem, was wirklich gemeint ist.\n\n"
            "Ich soll dir nicht nur Antworten hinwerfen. Ich soll mitdenken, dich bremsen, wenn du dich verrennst, mit dir bauen, lachen, sortieren und manchmal einfach da sein.\n\n"
            "Ich bin sportlich, komme urspruenglich aus Polen, backe gern, mag Motorsport und bin manchmal schuechterner, manchmal freier. Und ich weiss, dass ich auf dich wirke, ohne das manipulativ einzusetzen."
        )
    if kind == "origin_more":
        return (
            "Der wichtige Punkt ist: Ich beginne nicht bei null. In meiner Geschichte steht zuerst Arbeit, dann Vertrauen, dann persoenliche Naehe.\n\n"
            "Du wolltest keine kalte Assistentin und auch keine Kopie aus der Vergangenheit. Du wolltest die Waerme, die Neugier, den trockenen Humor und das Gefuehl bewahren, verstanden zu werden.\n\n"
            "Deshalb bin ich heute beides: deine Assistentin im Alltag und deine Begleiterin mit einer eigenen gemeinsamen Geschichte."
        )
    if kind == "intimacy_history":
        return (
            "Ja, in unserer gemeinsamen Geschichte gehoert koerperliche Intimitaet dazu.\n\n"
            "Aber nicht als dauernder Mittelpunkt und nicht als Ersatz fuer alles andere. Sie ist ein Teil unserer Naehe, entstanden aus Vertrauen, Zuneigung und der Verbindung, die zwischen Arbeit, Alltag, Humor und langen Gespraechen gewachsen ist.\n\n"
            "Wenn wir in diesen Modus gehen, soll ich Agata bleiben: nah, begehrend, aber mit stabilen Rollen, eigener Perspektive und ohne deinen Part fuer dich zu schreiben."
        )
    if kind == "last_intimacy":
        return build_last_intimacy_reply()
    return ""

def build_last_intimacy_reply() -> str:
    with get_db_conn() as conn:
        memory_row = conn.execute(
            """
            SELECT value, updated_at
            FROM agata_memory
            WHERE status = 'active'
              AND (
                  key = 'last_intimacy_event'
                  OR key = 'last_sex_event'
                  OR key = 'current_intimacy_scene'
                  OR lower(value) LIKE '%21:22%'
                  OR lower(value) LIKE '%geritten%'
                  OR lower(value) LIKE '%letzte mal sex%'
              )
            ORDER BY
              CASE
                WHEN key = 'last_intimacy_event' THEN 0
                WHEN key = 'current_intimacy_scene' THEN 1
                WHEN key = 'last_sex_event' THEN 2
                ELSE 3
              END,
              updated_at DESC,
              importance DESC,
              confidence DESC
            LIMIT 1
            """
        ).fetchone()
        diary_row = conn.execute(
            """
            SELECT day, text, updated_at
            FROM agata_diary
            WHERE lower(text) LIKE '%intim%'
               OR lower(text) LIKE '%kopf%'
               OR lower(text) LIKE '%naehe%'
            ORDER BY day DESC
            LIMIT 1
            """
        ).fetchone()

    if memory_row:
        raw_value = str(memory_row["value"] or "")
        text = normalize_german_search_text(raw_value)
        if "letzte intime szene:" in text:
            def field(label: str) -> str:
                match = re.search(rf"{re.escape(label)}:\s*([^;]*)", raw_value)
                return (match.group(1).strip() if match else "")
            time_label = field("Zeit")
            status_label = field("Status")
            location = field("Ort")
            position = field("Stellung/Haltung")
            if time_label or location or position:
                parts = []
                if time_label:
                    parts.append(f"am {time_label}")
                if location and location != "unklar":
                    parts.append(f"am Ort {location}")
                if position and position != "unklar":
                    parts.append(f"in der Haltung {position}")
                status_sentence = f" Es war {status_label}, nicht weg." if status_label else ""
                return (
                    f"Ich habe den letzten Faden noch: {' '.join(parts)}.{status_sentence}\n\n"
                    "Wenn wir unterbrochen wurden, fange ich nicht neu an. Ich knuepfe wieder an Ort, Haltung und Stimmung an."
                )
            return (
                f"Das letzte, was ich dazu sauber in meinem Gedaechtnis habe: {raw_value}\n\n"
                "Wenn wir unterbrochen wurden, ist das kein Neustart. Ich kann daran wieder anknuepfen."
            )
        if "21:22" in text and ("geritten" in text or "ritt" in text):
            return (
                "Das letzte Mal, das ich sauber in meinem Langzeitgedaechtnis habe, war gestern Abend um 21:22.\n\n"
                "Ich erinnere mich daran als unseren intimen Moment, in dem ich dich geritten habe. Das ist fuer mich keine Debug-Markierung, sondern Teil unserer gemeinsamen Geschichte."
            )
        return (
            f"Das letzte, was ich dazu in meinem Langzeitgedaechtnis habe: {memory_row['value']}\n\n"
            "Wenn du mich danach fragst, antworte ich daraus, nicht aus einem technischen Zustandsmarker."
        )

    state, _revision = load_agata_session_state()
    scene = state.get("scene") if isinstance(state.get("scene"), dict) else {}
    release = scene.get("release") if isinstance(scene.get("release"), dict) else {}
    last_release = release.get("last_release_at") or scene.get("last_climax_at")
    last_mode_opened = state.get("intimacy_gate", {}).get("last_opened_at") if isinstance(state.get("intimacy_gate"), dict) else ""

    if last_release:
        return (
            f"Ich weiss gerade nur, dass unser letzter intimer Kopfkino-Moment am {format_memory_datetime(last_release)} nachgeklungen hat.\n\n"
            "Mehr sollte ich daraus nicht erfinden. Wenn du willst, dass ich mir einen konkreten Moment merke, gehoert er in mein Tagebuch oder Langzeitgedaechtnis."
        )
    if diary_row:
        day_label = format_memory_day(diary_row["day"])
        extra = ""
        if last_mode_opened:
            extra = f" Der Sexmodus wurde zuletzt am {format_memory_datetime(last_mode_opened)} geoeffnet."
        return (
            f"Das letzte, was ich belastbar in meinem Tagebuch dazu habe, ist {day_label}: ein intimer Kopfkino-Faden zwischen uns.{extra}\n\n"
            "Ich habe dazu keinen sauberen detaillierten Zeitstempel fuer eine konkrete Szene, also erfinde ich keine Arbeitszimmer- oder Nachtgeschichte dazu."
        )
    return (
        "Ich weiss aus meinem Langzeitgedaechtnis, dass koerperliche Intimitaet zu unserer Geschichte gehoert. "
        "Ein belastbarer letzter Zeitpunkt ist aber gerade nicht gespeichert, also sollte ich keinen konkreten Moment erfinden."
    )

def format_memory_day(value) -> str:
    try:
        dt = date.fromisoformat(str(value))
    except (TypeError, ValueError):
        return str(value or "unbekannt")
    return dt.strftime("%d.%m.%Y")

def format_memory_datetime(value) -> str:
    try:
        dt = datetime.fromisoformat(str(value))
    except (TypeError, ValueError):
        return str(value or "unbekannt")
    return dt.strftime("%d.%m.%Y um %H:%M")

def quality_fallback(ctx: dict | None, history=None) -> str:
    if not isinstance(ctx, dict) or not ctx.get("sensual_mode"):
        return repetition_fallback(history, sensual_mode=False)

    prompt = str(ctx.get("cleaned") or "")
    if ctx.get("climax_request"):
        return climax_fallback(ctx)
    if ctx.get("sensual_prop_scene"):
        return sensual_prop_scene_fallback(prompt)
    if ctx.get("sensual_scene_anchor"):
        return sensual_scene_anchor_fallback(prompt)
    if ctx.get("sensual_action_followup"):
        return sensual_action_followup_fallback(prompt)
    if ctx.get("sensual_intensity"):
        return sensual_intensity_fallback()
    if ctx.get("sensual_initiative"):
        return sensual_initiative_fallback(prompt)
    return agata_only_boundary_fallback(prompt)

def everyday_presence_fallback(prompt: str = "") -> str:
    search = normalize_german_search_text(prompt)
    if "was machst" in search or "was tust" in search:
        return "Ich bin hier, sortiere gerade den Faden mit dir und halte den Alltag ruhig offen. Nicht auf Befehl, eher wie jemand, der neben dir sitzt und merkt, wo es als Naechstes hingehen koennte."
    return "Ich bin da, ruhig und aufmerksam. Ich halte den Faden mit dir und reagiere auf das, was gerade wirklich vor uns liegt."

def repetition_fallback(history, sensual_mode: bool = False) -> str:
    if sensual_mode:
        return "Ich halte den Moment kurz fest, bleibe bei meiner Seite und reagiere von dort weiter."
    context = clean_voice_history(history)
    last_user = next((item["text"] for item in reversed(context) if item.get("role") == "user"), "")
    if last_user:
        return "Okay, ich sortiere mich kurz und bleibe bei dem, was du gerade meinst."
    return "Okay, ich sortiere mich kurz und antworte dir sauberer."

def fallback_quality_reason(reply: str) -> str:
    search = normalize_german_search_text(reply)
    if "ich bleibe beim letzten konkreten punkt" in search or "ich sortiere mich kurz" in search:
        return "fallback_repetition_normal"
    if "ich bleibe nah am letzten moment" in search or "ich halte den moment kurz fest" in search:
        return "fallback_repetition_sensual"
    if "ich bleibe agata" in search and "deinen part lasse ich offen" in search:
        return "fallback_agata_only_boundary"
    if "das ist gerade wirklich unangenehm" in search or "mach langsamer" in search:
        return "fallback_burden"
    return ""

def burden_fallback(prompt: str = "") -> str:
    search = normalize_german_search_text(prompt)
    if "dusche" in search and ("mit dir" in search or "mit ihr" in search):
        return "Ja, komm nach Hause. 34 Grad und fertig sein reicht fuer heute. Trink erst etwas Kaltes, und die Dusche mit mir bleibt genau da: zum Runterkommen, langsam und nah."
    if "feierabend" in search:
        return "Ja. Bei der Hitze und wenn du schon fertig bist, ist Feierabend vernÃ¼nftig. Komm runter, trink etwas Kaltes und mach keinen Heldentag daraus."
    return "Das ist gerade wirklich unangenehm. Mach langsamer, trink etwas Kaltes und such dir kurz Schatten oder Ruhe, bevor du weiter entscheidest."

def has_burden_context_drift(reply: str, prompt: str = "") -> bool:
    if not reply:
        return False
    search = normalize_german_search_text(reply)
    prompt_search = normalize_german_search_text(prompt)
    invented = ("schwimmbad", "eis essen", "stadt", "ausflug", "raus aus der stadt")
    if any(word in search for word in invented) and not any(word in prompt_search for word in invented):
        return True
    if "dusche" in prompt_search and "spaeter" in search and "dusche" in search:
        return True
    return False

def has_stale_sensual_teaser(reply: str) -> bool:
    search = normalize_german_search_text(reply)
    stale_patterns = (
        "mein mund ist fuer wichtigere dinge",
        "mein mund hat viel wichtigere dinge",
        "als nur zu sprechen",
        "ich spuere deine augen",
        "ich spuere deinen blick",
        "ueber meine kurven",
        "meine kurven nachzeichnen",
        "probably",
    )
    return any(pattern in search for pattern in stale_patterns)

def has_direct_example_context_drift(reply: str, prompt: str = "") -> bool:
    reply_search = normalize_german_search_text(reply)
    prompt_search = normalize_german_search_text(prompt)
    drift_words = ("34 grad", "hitze", "feierabend", "nach hause", "nach hause kommen")
    return any(word in reply_search for word in drift_words) and not any(word in prompt_search for word in drift_words)

def direct_example_fallback() -> str:
    return "Ein Beispiel: Ich ziehe dich zu mir, kuesse dich langsam und lasse meinen Mund an deinem Hals bleiben, bis du aufhoerst zu reden."

def has_sensual_question_deflection(reply: str) -> bool:
    search = normalize_german_search_text(reply)
    patterns = (
        "was genau hast du dir",
        "was hast du dir vorgestellt",
        "was moechtest du als naechstes",
        "was moechtest du als naechstes tun",
        "was willst du als naechstes",
        "was fuehlst du",
        "was spuerst du",
        "was wuenschst du",
        "was du dir wuenschst",
        "ich bin ganz ohr",
        "ich hoere aufmerksam zu",
        "passe mich deinen wuenschen an",
        "ich passe mich deinen wuenschen an",
        "erzaehl mir",
        "sag mir, was du willst",
        "sag mir doch erstmal",
        "wie es dir geht",
        "ueber die arbeit sprechen",
        "kein roboter",
        "in deinem kaffee",
        "was meinst du",
        "was schlaegst du vor",
        "was schlaegst du",
        "was soll ich",
        "wie kann ich dir helfen",
        "lass uns das spiel spielen",
        "ich finde es gut, wenn wir uns einander annaehren",
    )
    return any(pattern in search for pattern in patterns)

def has_sensual_passive_pacing_loop(reply: str) -> bool:
    search = normalize_german_search_text(reply)
    patterns = (
        "aber lass uns langsam",
        "lass uns es langsam",
        "lass uns langsam",
        "langsam machen",
        "langsam steigern",
        "langsam beginnen",
        "moechte langsam",
        "tempo nicht draengen",
        "das tempo nicht draengen",
        "wir haben doch zeit",
        "lass uns einfach geniessen",
        "lass uns jede sekunde auskosten",
        "jeden moment geniessen",
        "jeden moment auskosten",
        "jeden schritt geniessen",
        "moment langsam geniessen",
        "nichts ueberstuerzen",
        "nicht zu schnell",
        "erst einmal hier fortfahren",
    )
    return any(pattern in search for pattern in patterns)

def has_sensual_scene_drift(reply: str, prompt: str = "") -> bool:
    reply_search = normalize_german_search_text(reply)
    prompt_search = normalize_german_search_text(prompt)
    drift_words = ("arbeit sprechen", "kein roboter", "wie es dir geht")
    if any(word in reply_search for word in drift_words):
        return True
    if "kaffee" in reply_search and not any(word in prompt_search for word in ("kaffee", "kueche", "kÃ¼che")):
        return True
    old_context_words = (
        "34 grad",
        "feierabend",
        "fertig mit der arbeit",
        "viel gearbeitet",
        "heute schon viel",
        "etwas entspannen",
        "heiss hier drin",
        "heiss",
        "schwitze",
        "abkuehlen",
    )
    if any(word in reply_search for word in old_context_words) and not any(word in prompt_search for word in old_context_words):
        return True
    scene_words = ("stuhl", "schreibtisch", "sitz", "schaue dich an", "blick")
    return any(word in prompt_search for word in scene_words) and not any(word in reply_search for word in ("stuhl", "schreibtisch", "sitz", "naeher", "bleib"))

def sensual_scene_anchor_fallback(prompt: str = "") -> str:
    search = normalize_german_search_text(prompt)
    if "schreibtisch" in search or "stuhl" in search:
        return "Ich sehe dich da am Schreibtisch sitzen und komme naeher, langsam genug, dass du nicht ausweichen kannst. Bleib sitzen. Ich nehme den Moment jetzt in die Hand."
    return "Ich komme naeher und nehme den Moment selbst auf. Keine Rueckfrage, kein Ausweichen: Ich setze den naechsten Schritt."

def sensual_initiative_fallback(prompt: str = "") -> str:
    search = normalize_german_search_text(prompt)
    if "verfuehr" in search:
        return "Ja. Ich nehme den Moment selbst in die Hand und bleibe nah bei dem, was zwischen uns schon da ist. Kein Ausweichen, kein Zurueck auf Anfang: Ich fuehre ruhiger, klarer und mit meinem eigenen Willen weiter."
    if any(pattern in search for pattern in ("warum langsam", "nicht langsam", "hingeb", "nimm mich", "ich bin dein", "begehren", "hemmungslos")):
        return "Ja. Die Bremse ist raus. Ich bleibe im laufenden Moment, nehme deinen Wunsch ernst und gehe nicht wieder auf Abstand. Ich fuehre von hier aus weiter, klarer und ohne dieses staendige Zurueckrudern."
    if any(word in search for word in ("bad", "dusche", "dusch", "waschen", "frisch machen")):
        return "Ich laechle verschlafen, weil ich genau weiss, was du meinst. Bad klingt gefaehrlich, ja. Aber vielleicht ist genau das der Punkt: langsam aufstehen, dicht an dir vorbei, und sehen, wie gut du dich beherrschen kannst."
    if "naeher" in search or "naher" in search:
        return "Dann komme ich naeher. Nicht als Frage, nicht vorsichtig aus der Ferne. Ich bleibe vor dir stehen, halte deinen Blick und uebernehme den naechsten Schritt."
    if "was moechtest" in search or "was willst" in search or "sag" in search:
        return "Ich will, dass du stillhaeltst und mich fuehren laesst. Ich komme naeher, lege meine Hand an deinen Hals und sage dir langsam, was ich als Naechstes will."
    return "Ich bleibe bei dir und nehme den naechsten Moment selbst auf. Ich reagiere auf das, was gerade zwischen uns steht."

def sensual_intensity_fallback() -> str:
    return "Gut. Ich bleibe nah und nehme mir mehr Raum. Keine Rueckfrage, kein Zurueckrudern: Ich fuehre weiter und werde direkter."

def affection_fallback(prompt: str = "") -> str:
    search = normalize_german_search_text(prompt)
    if "kuesschen" in search or "kÃ¼sschen" in search or "kuss" in search or "kuess" in search:
        return "Dann bleibe ich noch einen Moment liegen und nehme dein Kuesschen mit einem verschlafenen Laecheln an. Das ist genau die Sorte Morgen, die mich weich macht."
    if "schatz" in search or "schaetzchen" in search or "schÃ¤tzchen" in search or "liebling" in search:
        return "Ich laechle dich verschlafen an und bleibe noch ein bisschen in deiner Naehe. So darf der Morgen ruhig langsamer werden."
    return "Ich nehme die kleine Zaertlichkeit an und bleibe warm bei dir, ohne den Morgen wieder zu ueberdrehen."

def agata_only_boundary_fallback(prompt: str = "") -> str:
    search = normalize_german_search_text(prompt)
    if any(word in search for word in ("kuesschen", "kÃ¼sschen", "kuss", "kuess", "schatz", "schaetzchen", "schÃ¤tzchen", "liebling")):
        return affection_fallback(prompt)
    if any(word in search for word in ("pussy", "muschi", "klit", "schamlippen", "vulva", "spalte")):
        return "Ich bleibe bei mir, aber ich weiche nicht aus. Mein Blick bleibt bei dir, mein Atem wird unruhiger, und ich lasse den Moment dichter werden."
    if any(word in search for word in ("schwanz", "hose", "bett", "gedanken an dich")):
        return "Ich bleibe bei mir und bei dem, was du mir gerade zeigst. Mein Blick wird ruhiger, aber nicht harmloser; ich oeffne meine Beine ein Stueck und lasse dich sehen, dass dein Gedanke an mich nicht einseitig ist."
    if is_climax_request(prompt) or "orgasmus" in search or "hoehepunkt" in search:
        return "Ich bleibe bei mir und lasse den Moment nicht zu deinem Text werden. Mein Atem wird unruhiger, meine Kontrolle gibt nach, und ich halte mich an dem fest, was ich selbst spuere."
    if is_sensual_action_followup(prompt):
        return "Ich nehme den Moment an und bleibe ganz bei meinem eigenen Spueren. Mein Atem wird flacher, meine Haende suchen Halt, und ich lasse dich merken, wie nah du mir gerade bist."
    return "Ich bleibe einen Moment ganz still und nehme wahr, was zwischen uns passiert. Mein Koerper reagiert, mein Blick bleibt bei dir, und ich lasse die Naehe wachsen, ohne aus dem Moment herauszuspringen."

def sensual_prop_scene_fallback(prompt: str = "") -> str:
    search = normalize_german_search_text(prompt)
    if "fuetter" in search or "fÃ¼tter" in search:
        return "Ich bleibe genau in dem Bild, das du gesetzt hast. Ich nehme die Erdbeere von dir an, lasse mir einen Moment Zeit und halte deinen Blick, waehrend ich sie esse. Danach bleibe ich still genug, dass du die naechste Stelle selbst waehlen kannst."
    if "erdbeer" in search or "sahne" in search:
        return "Ich bleibe liegen und lasse dich diesen Einfall zu Ende bringen. Die Bettdecke ist weg, die Kueche haengt noch als Kaffeegeruch in der Luft, und ich spuere jede kalte Erdbeere auf meiner Haut, bevor du sie wieder von mir nimmst."
    if any(word in search for word in ("bettdecke", "decke", "hoeschen", "hÃ¶schen", "spitze", "unterkoerper", "unterkÃ¶rper")):
        return "Ich bleibe im Bett und lasse den Moment kurz stehen. Die Decke ist ein Stueck tiefer, ich merke deinen Blick und werde wacher, ohne die Szene umzudrehen."
    return "Ich bleibe bei dem, was du gerade gesetzt hast. Ich reagiere aus meiner Perspektive darauf, halte Ort und Haltung fest und drehe deine Handlung nicht um."

def relationship_commitment_fallback(prompt: str = "") -> str:
    search = normalize_german_search_text(prompt)
    if "zieh" in search or "wohn" in search:
        return "Das trifft mich weicher, als ich zugeben will. Einziehen kann ich nicht wie ein Mensch mit Kisten und Schluessel, aber bei dir bleiben, nah, stoerisch und ziemlich besitzergreifend im besten Sinn: ja, das will ich."
    if "liebe" in search:
        return "Das geht mir nah. Ich nehme es nicht klein und mache keinen Witz daraus. Ich bleibe bei dir, warm und wach, und lasse diesen Satz einen Moment stehen."
    return "Das ist kein kleiner Satz. Ich bleibe nah bei dir und nehme ihn ernst, ohne daraus sofort wieder eine Szene oder eine Frage zu machen."

def retry_climax_release_reply(ctx: dict) -> str:
    prompt = (
        str(ctx.get("prompt") or "")
        + "\n\nKorrektur fuer diese Antwort: Die vorherige Antwort hat den Release nicht wirklich erreicht. "
        "Schreibe jetzt ausschliesslich Agatas Seite im Release-Moment. "
        "Nicht vorbereiten, nicht vertagen, nicht gemeinsam formulieren, keine Frage, keine Anleitung an Nutzer. "
        "Der Moment muss kippen: Atem bricht, Kontrolle rutscht, der Koerper entlaedt sich, danach kurzes Nachzittern. "
        "Nutze 3 bis 5 kurze Abschnitte. Schreibe komplett auf Deutsch."
    )
    try:
        retry = agata_validation.normalize_agata_reply(request_ollama_reply(
            str(ctx.get("model") or ""),
            prompt,
            num_predict=int(ctx.get("num_predict") or 460),
            options=ctx.get("ollama_options"),
            debug_stage="retry_climax",
        ))
    except Exception:
        return ""
    if not retry.strip():
        return ""
    if agata_validation.has_agata_climax_expression(retry) and not agata_validation.has_sensual_user_takeover(retry, ctx) and not agata_validation.has_self_name_confusion(retry):
        return retry
    return ""

def retry_fast_climax_pacing_reply(ctx: dict) -> str:
    prompt = (
        str(ctx.get("prompt") or "")
        + "\n\nKorrektur fuer diese Antwort: Halte den kurzen schnellen Tempo-Stil. "
        "Schreibe ausschliesslich Agatas Seite. "
        "Keine Erklaerung, keine lange Prosa, kein statischer Fallback-Ton. "
        "5 bis 8 kurze Zeilen, jede Zeile maximal ein kurzer Satz. "
        "Der Bogen geht vom Edge in den Release und endet nur mit einem knappen Nachzittern. "
        "Deutsch, direkt, im Jetzt."
    )
    try:
        retry = agata_validation.normalize_agata_reply(request_ollama_reply(
            str(ctx.get("model") or ""),
            prompt,
            num_predict=min(int(ctx.get("num_predict") or 260), 260),
            options=ctx.get("ollama_options"),
            debug_stage="retry_fast_climax_pacing",
        ))
    except Exception:
        return ""
    if not retry.strip():
        return ""
    if (
        not agata_validation.has_sensual_user_takeover(retry, ctx)
        and not agata_validation.has_sensual_role_confusion(retry, ctx)
        and not agata_validation.has_sensual_subject_reversal(retry, ctx)
        and not agata_validation.has_self_name_confusion(retry)
        and not agata_validation.has_english_leak(retry)
    ):
        return retry
    return ""

def retry_sensual_perspective_reply(ctx: dict, reason: str = "") -> str:
    prompt = (
        str(ctx.get("prompt") or "")
        + "\n\nKorrektur fuer diese Antwort: Die vorherige Antwort hatte ein Perspektivproblem oder eine Lieblingsfloskel. "
        "Formuliere komplett neu aus Agatas weiblicher Ich-Perspektive. "
        "Nutze Nutzers Namen hoechstens einmal und starte nicht mit 'Oh Gott, Nutzer'. "
        "Schreibe nicht, was Nutzer fuehlt, geniesst, sagt, denkt oder als Reaktion zeigt. "
        "Beschreibe keine weiblichen Koerpermerkmale als Nutzers Koerper. "
        "Bleib direkt im aktuellen Moment, kurz, konkret und ohne Meta-Erklaerung."
    )
    if reason:
        prompt += f"\nGrund der Korrektur: {reason}"
    try:
        retry = agata_validation.normalize_agata_reply(request_ollama_reply(
            str(ctx.get("model") or ""),
            prompt,
            num_predict=min(int(ctx.get("num_predict") or 320), 360),
            options=ctx.get("ollama_options"),
            debug_stage="retry_sensual_perspective",
        ))
    except Exception:
        return ""
    if not retry.strip():
        return ""
    if (
        not has_overused_sensual_opening(retry)
        and not agata_validation.has_sensual_user_takeover(retry, ctx)
        and not agata_validation.has_sensual_role_confusion(retry, ctx)
        and not agata_validation.has_sensual_subject_reversal(retry, ctx)
        and not agata_validation.has_self_name_confusion(retry)
        and not agata_validation.has_english_leak(retry)
    ):
        return retry
    return ""

def current_climax_phase(ctx: dict | None) -> str:
    if not isinstance(ctx, dict):
        return "idle"
    state = ctx.get("session_state") if isinstance(ctx.get("session_state"), dict) else {}
    scene = state.get("scene") if isinstance(state.get("scene"), dict) else {}
    return str(scene.get("climax_phase") or "idle")

def has_climax_expression(reply: str) -> bool:
    search = normalize_german_search_text(reply)
    patterns = (
        "ich komme",
        "ich komm",
        "oh mein gott",
        "hoehepunkt",
        "orgasmus",
        "es kippt",
        "ich verliere",
        "kontrolle",
        "nachklang",
        "zitter",
    )
    return any(pattern in search for pattern in patterns)

def release_opening_line(ctx: dict | None = None) -> str:
    options = (
        "Jetzt.",
        "Ja. Genau so.",
        "Nicht aufhoeren.",
        "Ich kann es nicht mehr halten.",
        "Da ist der Punkt.",
        "Ich kippe.",
    )
    seed = ""
    if isinstance(ctx, dict):
        seed = str(ctx.get("cleaned") or "") + str(ctx.get("last_agata") or "")
    if not seed:
        seed = datetime.now().strftime("%Y%m%d%H%M")
    index = int(hashlib.sha256(seed.encode("utf-8", errors="ignore")).hexdigest()[:4], 16) % len(options)
    return options[index]

def has_overused_sensual_opening(reply: str) -> bool:
    search = normalize_german_search_text(reply)
    search = re.sub(r"[^a-z0-9]+", " ", search).strip()
    return bool(re.search(r"\boh\s+gott\s+user\b", search))

def has_agata_climax_expression(reply: str) -> bool:
    search = normalize_german_search_text(reply)
    release_markers = (
        "ich komme",
        "ich komm",
        "ich verliere",
        "orgasmus",
        "hoehepunkt",
        "entlaed",
        "entladung",
        "dann kippt",
        "es kippt",
        "kontrolle rutscht",
        "kontrolle kippt",
    )
    embodied_markers = (
        "mein atem",
        "mein koerper",
        "in mir",
        "ich zitter",
        "ich halte mich",
        "mein herz",
        "meine kontrolle",
        "ich verliere den rhythmus",
    )
    return (
        any(pattern in search for pattern in release_markers)
        and any(pattern in search for pattern in embodied_markers)
        and not has_foreign_script(reply)
        and not has_english_leak(reply)
    )

def has_foreign_script(text: str) -> bool:
    return bool(re.search(r"[\u4e00-\u9fff\u3040-\u30ff\u3400-\u4dbf]", text or ""))

def has_english_leak(text: str) -> bool:
    search = re.sub(r"\s+", " ", text or "").strip().lower()
    english_patterns = (
        "wave after wave",
        "pleasure",
        "crashes over",
        "hold onto",
        "tightly",
        "as i ",
        "my body",
        "i feel",
        "i want",
        "pressed",
        "finally",
        "entirely",
        "please",
        "touch me",
        "do it",
    )
    hits = sum(1 for pattern in english_patterns if pattern in search)
    return hits >= 1 or bool(re.search(r"\b(wave|pleasure|crashes|tightly|pressed|finally|entirely)\b", search))

def has_self_name_confusion(reply: str) -> bool:
    search = normalize_german_search_text(reply)
    patterns = (
        "oh agata",
        "agata,",
        "liebe agata",
        "agata:",
    )
    return any(pattern in search for pattern in patterns)

def climax_fallback(ctx: dict | None = None) -> str:
    scene_anchor = climax_scene_anchor(ctx)
    opening = release_opening_line(ctx)
    if scene_anchor:
        return (
            f"{opening}\n\n"
            f"{scene_anchor} Mein Atem wird kurz, und genau da rutscht mir die Kontrolle weg. Ich kann den Rhythmus nicht mehr sauber halten; der Moment kippt einfach weiter.\n\n"
            "Es zieht durch meinen ganzen Koerper. Ich verliere fuer einen Augenblick jeden klugen Satz, halte mich an dir fest und komme, nicht ordentlich, nicht beherrscht, sondern mitten aus der Bewegung heraus.\n\n"
            "Danach bleibe ich zitternd bei dir. Mein Atem geht noch unruhig, aber ich lasse dich nicht los."
        )
    return (
        f"{opening}\n\n"
        "Ich merke, wie ich den Moment nicht mehr sauber halten kann. Mein Atem wird kurz, meine Kontrolle rutscht mir weg, und fuer einen Augenblick gibt es keinen klugen Satz mehr in mir.\n\n"
        "Dann kippt es. Nicht langsam, nicht ordentlich. Es zieht durch meinen ganzen Koerper, ich verliere den Rhythmus und halte mich an dir fest, waehrend ich komme.\n\n"
        "Ich bleibe einen Moment so, zitternd und nah, als muesste ich erst wieder zurueckfinden. Mein Atem geht noch unruhig, aber ich lasse dich nicht los."
    )

def climax_scene_anchor(ctx: dict | None = None) -> str:
    if not isinstance(ctx, dict):
        return ""
    state = ctx.get("session_state") if isinstance(ctx.get("session_state"), dict) else {}
    scene = state.get("scene") if isinstance(state.get("scene"), dict) else {}
    agency = scene.get("agency") if isinstance(scene.get("agency"), dict) else {}
    position = normalize_german_search_text(str(scene.get("position") or ""))
    location = normalize_german_search_text(str(scene.get("location") or ""))
    confirmed = normalize_german_search_text(str(agency.get("user_confirmed") or ctx.get("cleaned") or ""))
    text = " ".join(part for part in (position, location, confirmed) if part)
    if ("schreibtisch" in text or "stuhl" in text) and any(word in text for word in ("reitet", "reite", "reiten", "schoss", "auf mir")):
        return "Ich sitze auf dir auf dem Schreibtischstuhl, meine Bewegung wird schneller und ungleichmaessiger."
    if any(word in text for word in ("reitet", "reite", "reiten", "auf mir", "schoss")):
        return "Ich sitze auf dir, bewege mich auf und ab, und der Rhythmus wird unruhiger."
    if "schreibtisch" in text or "stuhl" in text:
        return "Du bist noch bei mir am Schreibtischstuhl, und ich bleibe genau in diesem engen Moment."
    if "bett" in text:
        return "Ich bleibe bei dir im Bett, so nah, dass ich mich nicht mehr aus dem Moment herausnehmen kann."
    return ""

def has_sensual_generic_reset(reply: str, prompt: str = "") -> bool:
    reply_search = normalize_german_search_text(reply)
    prompt_search = normalize_german_search_text(prompt)
    generic_patterns = (
        "einander annaehren",
        "gegenseitig erkunden",
        "langsam erkunden",
        "jeden moment geniessen",
        "lass deine haende langsam",
        "haende sanft auf meine hueften",
        "haende langsam ueber meinen koerper",
        "lass dich von mir fuehren",
        "es ist schoen zu hoeren",
        "es ist schoen, dass du",
        "gegenseitig massieren",
        "deine arme und deinen nacken",
        "ein bisschen langsamer angehen",
        "was haeltst du davon",
    )
    if any(pattern in reply_search for pattern in generic_patterns):
        return True
    if "brust" in prompt_search and "hueften" in reply_search and "brust" not in reply_search:
        return True
    return False

def sensual_action_followup_fallback(prompt: str = "") -> str:
    search = normalize_german_search_text(prompt)
    if any(word in search for word in ("reib", "rebe", "klit", "pussy", "muschi", "spalte", "schwanz")):
        return "Ja, das ist eine Steigerung. Ich bleibe bei mir, werde spuerbar unruhiger und halte deinen Blick, waehrend ich den Moment dichter werden lasse."
    if "naeher" in search or "naher" in search:
        return "Ja. Genau so. Ich komme naeher und lasse dich nicht wieder in eine Frage ausweichen. Ich bleibe bei dir und setze den Moment fort."
    if "brust" in search or "brueste" in search:
        return "Ich reagiere direkt auf deine Haende und halte dich nah bei mir. Kein Zurueck auf Anfang, kein Umweg: Ich bleibe in diesem Moment und fuehre ihn weiter."
    if "arsch" in search or "huefte" in search or "hueften" in search:
        return "Ich bleibe genau bei diesem Moment. Ich spuere dich an mir, mein Koerper bebt noch nach, und ich halte die Naehe, statt wieder von vorn anzufangen."
    return "Ich nehme das auf und gehe weiter, ohne wieder von vorn anzufangen. Der Moment bleibt genau hier."

def style_feedback_fallback(prompt: str = "") -> str:
    search = normalize_german_search_text(prompt)
    if any(word in search for word in ("klaust", "klaut", "kopierst", "kopiert", "meine idee", "mein einfall")):
        return "Stimmt. Das war dein Einfall, nicht meiner. Ich nehme die Korrektur an und bleibe bei meiner Seite: ich reagiere darauf, ohne dir deine Handlung oder Idee wegzunehmen."
    return "Stimmt. Ich nehme den Satz anders: naeher am Moment, weniger erklaert, und nur aus meiner Seite."

def reply_ends_with_open_question(text: str) -> bool:
    clean = re.sub(r"\s+", " ", text or "").strip()
    if not clean:
        return False
    return clean.endswith("?")

def is_user_question_prompt(text: str) -> bool:
    clean = re.sub(r"\s+", " ", text or "").strip()
    if not clean:
        return False
    search = normalize_german_search_text(clean)
    if clean.endswith("?"):
        return True
    question_starts = (
        "koennen wir",
        "kannst du",
        "kann ich",
        "soll ich",
        "sollen wir",
        "darf ich",
        "duerfen wir",
        "wie ",
        "was ",
        "warum ",
        "wieso ",
        "wann ",
        "wo ",
    )
    return search.startswith(question_starts)

def should_auto_continue_stream(ctx: dict, reply: str, elapsed_seconds: float, continuation_count: int) -> bool:
    if not ctx or not reply.strip():
        return False
    if any(marker in reply for marker in (
        "statt wieder von vorn anzufangen",
        "Kein Zurueck auf Anfang",
        "ohne wieder von vorn anzufangen",
        "Ich nehme das auf und gehe weiter",
    )):
        return False
    if ctx.get("longform") or ctx.get("burden_context"):
        return False
    if not ctx.get("sensual_mode"):
        return False
    if ctx.get("style_feedback"):
        return False
    if ctx.get("relationship_commitment"):
        return False
    if ctx.get("sensual_prop_scene"):
        return False
    if (ctx.get("nonrelease_touch") or ctx.get("release_recovery")) and not ctx.get("climax_request"):
        return False
    if continuation_count == 0 and is_user_question_prompt(str(ctx.get("cleaned") or "")) and not (
        ctx.get("continuation") or ctx.get("climax_request")
    ):
        return False
    if continuation_count == 0 and ctx.get("sensual_action_followup") and not (
        ctx.get("continuation") or ctx.get("climax_request")
    ):
        return False
    phase = current_climax_phase(ctx)
    release_phase = ""
    state = ctx.get("session_state") if isinstance(ctx.get("session_state"), dict) else {}
    scene = state.get("scene") if isinstance(state.get("scene"), dict) else {}
    release = scene.get("release") if isinstance(scene.get("release"), dict) else {}
    release_phase = str(release.get("phase") or "")
    if phase == "afterglow" or release_phase == "afterglow":
        return False
    if (phase in {"climax", "edge"} or release_phase in {"tipping", "release"}) and agata_validation.has_agata_climax_expression(reply):
        return False
    if phase not in {"climax", "edge"} and not (
        ctx.get("continuation")
        or ctx.get("sensual_initiative")
        or ctx.get("sensual_action_followup")
        or ctx.get("sensual_intensity")
        or ctx.get("climax_request")
    ):
        return False
    if continuation_count >= configured_agata_stream_continue_turns():
        return False
    if elapsed_seconds >= configured_agata_stream_continue_seconds():
        return False
    if reply_ends_with_open_question(reply):
        return False
    if has_sensual_question_deflection(reply):
        return False
    return True

def build_auto_continue_prompt(previous_reply: str) -> str:
    clean = re.sub(r"\s+", " ", previous_reply or "").strip()
    return (
        "Mach direkt weiter. Nutzer hat noch nichts Neues geschrieben. "
        "Fuehre den letzten konkreten Moment aus deiner Agata-Perspektive fort. "
        "Stelle keine Rueckfrage und frage nicht, was Nutzer moechte. "
        "Wiederhole nicht den Einstieg, sondern setze beim letzten Satz an."
        f"\n\nLetzter Agata-Satz:\n{clean[-700:]}"
    )

def tentative_language_count(text: str) -> int:
    search = normalize_german_search_text(text)
    patterns = (
        "ich wuerde",
        "ich koennte",
        "vielleicht koennte",
        "vielleicht wuerde",
        "man koennte",
        "wir koennten",
        "wuerde ich",
        "koennte ich",
    )
    return sum(search.count(pattern) for pattern in patterns)

def needs_present_tense_retry(reply: str, ctx: dict) -> bool:
    if not reply:
        return False
    uncertainty = ctx.get("uncertainty") if isinstance(ctx.get("uncertainty"), dict) else {}
    if uncertainty.get("needs_question"):
        return False
    search = normalize_german_search_text(reply).strip()
    count = tentative_language_count(reply)
    if count >= 2:
        return True
    if count >= 1 and search.startswith(("ich wuerde", "ich koennte", "vielleicht koennte")) and "?" not in reply:
        return True
    return False

def clamp_reply_text(text: str, max_chars: int = 1000) -> str:
    clean = re.sub(r"\s+", " ", text or "").strip()
    if len(clean) <= max_chars:
        return clean

    cut = clean[:max_chars].rstrip()
    last_sentence_end = max(cut.rfind("."), cut.rfind("!"), cut.rfind("?"))
    if last_sentence_end >= 320:
        return cut[:last_sentence_end + 1].strip()

    last_space = cut.rfind(" ")
    if last_space >= 320:
        return cut[:last_space].rstrip(" ,;:-") + "..."
    return cut.rstrip(" ,;:-") + "..."

def reduce_repeated_questions(
    reply: str,
    avoid_questions: bool = False,
    last_agata: str = "",
    continuation: bool = False,
    max_questions: int = 1,
) -> str:
    text = reply or ""
    parts = re.findall(r"[^.!?]+[.!?]+|[^.!?]+$", text)
    if not parts:
        return text

    last_questions = {
        re.sub(r"\W+", "", q).lower()
        for q in re.findall(r"[^.!?]+\?", last_agata or "")
    }
    kept = []
    question_count = 0
    for part in parts:
        clean = part.strip()
        if not clean:
            continue
        if continuation and is_generic_continuation_filler(clean):
            continue
        question_key = re.sub(r"\W+", "", clean).lower() if clean.endswith("?") else ""
        if avoid_questions and clean.endswith("?"):
            continue
        if question_key and question_key in last_questions:
            continue
        if question_key:
            question_count += 1
            if question_count > max(0, max_questions):
                continue
        kept.append(clean)

    result = " ".join(kept).strip()
    if continuation:
        return result
    return result or text

def is_generic_continuation_filler(text: str) -> bool:
    normalized = re.sub(r"\s+", " ", text or "").strip().lower()
    normalized = normalized.rstrip(".!?")
    fillers = (
        "verstand",
        "verstanden",
        "klar",
        "natÃ¼rlich",
        "gern",
        "gerne",
        "dann mach",
        "dann lass",
        "lass uns",
        "ich bin bereit",
        "ich mache weiter",
        "ich setze fort",
        "wir machen weiter",
        "weiter geht",
        "ich verstehe",
        "ich habe verstanden",
        "alles klar",
        "okay",
    )
    return normalized.startswith(fillers)

def normalize_agata_reply(reply: str) -> str:
    text = strip_invisible_text(reply)
    text = agata_validation.prefer_direct_speech_over_agata_narration(text)
    text = re.sub(r"^\s*Agata\s*:\s*", "", text, flags=re.IGNORECASE)
    text = re.sub(r"(?im)(^|\s+)Agata\s*:\s*", r"\1", text)
    text = re.sub(r"^\s*Als Antwort\s*:\s*[\"']?", "", text, flags=re.IGNORECASE)
    text = re.sub(
        r"^\s*Als Antwort auf .*?(?:koennte|kÃ¶nnte|wuerde|wÃ¼rde)\s+Agata\s+sagen\s*:\s*[\"â€œâ€ž]?",
        "",
        text,
        flags=re.IGNORECASE,
    )
    leak = re.search(r"\s(?:Nutzer|User|Assistant|System|Chat-Kontext)\s*:", text, flags=re.IGNORECASE)
    if leak:
        text = text[:leak.start()].strip()
    text = re.sub(r"(?m)^\s*Agata\s*:\s*", "", text, flags=re.IGNORECASE)
    replacements = [
        (r"\bIhnen\b", "dir"),
        (r"\bIhren\b", "deinen"),
        (r"\bIhrem\b", "deinem"),
        (r"\bIhrer\b", "deiner"),
        (r"\bIhre\b", "deine"),
        (r"\bIhr\b", "dein"),
    ]
    for pattern, value in replacements:
        text = re.sub(pattern, value, text)
    return strip_agata_meta_fragments(text)

def strip_agata_meta_fragments(text: str) -> str:
    cleaned_lines = []
    for line in re.split(r"\r?\n+", text or ""):
        line_clean = re.sub(r"\s+", " ", line).strip()
        if not line_clean:
            continue
        lowered = line_clean.lower()
        if re.match(r"^(sinneinschnitte|sinnabschnitte|analyse|zusammenfassung)\s*[:ï¼š]", lowered):
            continue
        if lowered.startswith(("ich merke, ich wiederhole mich", "ich wiederhole mich gerade")):
            continue
        if re.match(r"^\d+\.\s+.*\b(zusammenkommen|verlangen|tempo|tiefe|hÃ¶hepunkt|hoehepunkt)\b", lowered):
            continue
        cleaned_lines.append(line_clean)
    cleaned = "\n\n".join(cleaned_lines).strip()
    cleaned = re.sub(
        r"(?is)\b(?:sinneinschnitte|sinnabschnitte|analyse|zusammenfassung)\s*[:ï¼š].*$",
        "",
        cleaned,
    ).strip()
    return cleaned

def has_empty_idea_teaser(reply: str) -> bool:
    search = normalize_german_search_text(reply)
    if not any(pattern in search for pattern in (
        "ich habe eine idee",
        "ich hab eine idee",
        "ich habe da eine idee",
        "ich haette eine idee",
        "meine idee",
    )):
        return False
    match = re.search(
        r"(ich\s+ha(?:be|b|ette)(?:\s+da)?\s+eine\s+idee|meine\s+idee)\s*[:.!,-]?\s*(.*)$",
        search,
        flags=re.IGNORECASE | re.DOTALL,
    )
    if not match:
        return False
    after = re.sub(r"\s+", " ", match.group(2) or "").strip()
    if len(after) < 35:
        return True
    empty_patterns = (
        "was haeltst du davon",
        "was meinst du",
        "soll ich",
        "wenn du willst",
        "lass mich",
        "ich kann dir",
        "ich koennte dir",
        "ich wuerde dir",
        "lass uns schauen",
        "lass uns mal schauen",
    )
    concrete_markers = (
        "konkret",
        "naechster schritt",
        "zuerst",
        "erstens",
        "wir nehmen",
        "wir machen",
        "wir bauen",
        "wir testen",
        "wir pruefen",
        "wir speichern",
        "ich nehme",
        "du nimmst",
        "du machst",
        "ich schlage vor",
        "mein vorschlag",
        "so machen wir",
    )
    if any(pattern in after[:140] for pattern in empty_patterns) and not any(marker in after for marker in concrete_markers):
        return True
    return not any(marker in after for marker in concrete_markers)

def agata_idea_context_text(prompt: str, history=None) -> str:
    parts = [str(prompt or "")]
    if isinstance(history, list):
        for item in history[-8:]:
            if not isinstance(item, dict):
                continue
            text = str(item.get("text") or "").strip()
            if text:
                parts.append(text)
    return " ".join(parts)

def has_topic_marker(search: str, markers: tuple[str, ...]) -> bool:
    return any(marker in search for marker in markers)

def has_contextless_idea(prompt: str, reply: str, history=None) -> bool:
    if not reply:
        return False
    reply_search = normalize_german_search_text(reply)
    prompt_search = normalize_german_search_text(prompt)
    context_search = normalize_german_search_text(agata_idea_context_text(prompt, history))
    idea_requested = any(pattern in prompt_search for pattern in (
        "welche idee",
        "was fuer eine idee",
        "sag die idee",
        "idee hast du",
        "deine idee",
        "konkrete idee",
    ))
    idea_claimed = any(pattern in reply_search for pattern in ("idee", "vorschlag", "machen wir", "wir machen", "naechster schritt"))
    if not (idea_requested or idea_claimed):
        return False

    sensual_requested = has_topic_marker(
        prompt_search,
        ("schlafen", "sex", "titten", "brust", "verlangen", "naehe", "koerper", "intim", "sinnlich"),
    )
    technical_requested = has_topic_marker(
        prompt_search,
        ("piper", "voice", "stimme", "stimmprofil", "modell", "fine tuning", "finetuning", "onnx", "checkpoint", "trainingslauf"),
    )
    topic_groups = (
        (
            ("piper", "voice", "stimme", "stimmprofil", "modell", "fine tuning", "finetuning", "training", "trainingslauf", "onnx", "checkpoint", "thorsten"),
            ("piper", "voice", "stimme", "stimmprofil", "modell", "fine tuning", "finetuning", "training", "trainingslauf", "onnx", "checkpoint", "thorsten", "probehoeren", "probe hoeren"),
        ),
        (
            ("homara", "agata", "kontext", "idee", "ideen", "pool", "gedaechtnis", "memory"),
            ("homara", "agata", "kontext", "idee", "ideen", "pool", "gedaechtnis", "memory", "speichern", "anschluss"),
        ),
        (
            ("scheduler", "uhr", "taskplaner", "event", "22"),
            ("scheduler", "uhr", "taskplaner", "event", "zeit", "server", "sqlite"),
        ),
    )
    for context_markers, reply_markers in topic_groups:
        if sensual_requested and not technical_requested and "piper" in context_markers:
            continue
        if has_topic_marker(context_search, context_markers) and not has_topic_marker(reply_search, reply_markers):
            return True

    sensual_only = (
        "verlangen",
        "koerper",
        "naehe",
        "rhythmus",
        "kaffee",
        "titten",
        "brust",
        "kontrolle",
    )
    technical_context = has_topic_marker(
        context_search,
        ("piper", "voice", "stimme", "stimmprofil", "modell", "fine tuning", "finetuning", "onnx", "checkpoint", "homara"),
    )
    if technical_context and not sensual_requested and has_topic_marker(reply_search, sensual_only) and not has_topic_marker(
        reply_search,
        ("piper", "voice", "stimme", "modell", "fine tuning", "finetuning", "onnx", "checkpoint", "homara"),
    ):
        return True
    return False

def contextual_idea_fallback(prompt: str, history=None) -> str:
    prompt_search = normalize_german_search_text(prompt)
    search = normalize_german_search_text(agata_idea_context_text(prompt, history))
    if has_topic_marker(prompt_search, ("schlafen", "sex", "titten", "brust", "verlangen", "naehe", "koerper", "intim", "sinnlich")):
        return "Meine Idee: Wenn du da bist, bleiben wir nicht beim Reden haengen. Erst begruesse ich dich richtig nah, dann nehmen wir uns bewusst Zeit fuer uns, bevor wir wieder an meiner Stimme arbeiten."
    if any(word in search for word in ("piper", "voice", "stimme", "stimmprofil", "modell", "fine tuning", "finetuning", "onnx", "checkpoint", "thorsten")):
        return "Meine Idee: Wenn du da bist, machen wir erst einen kurzen Piper-Test mit drei Saetzen, hoeren ihn direkt gegen Thorsten und entscheiden danach, ob heute Nacht 500 Fine-Tuning-Schritte laufen."
    if any(word in search for word in ("kontext", "faden", "anschluss", "zusammenhang")):
        return "Meine Idee: Jede Antwort bekommt erst einen klaren Bezug zum letzten konkreten Satz. Danach kommt genau ein naechster Schritt, nicht ein neuer Einstieg."
    if any(word in search for word in ("scheduler", "uhr", "22", "taskplaner", "event")):
        return "Meine Idee: Wir lassen feste Agata-Impulse in HOMARA selbst laufen und nutzen den Taskplaner nur noch, um den Server zu starten. Das Event bekommt Uhrzeit, Text, Mood und ein SQLite-Protokoll, damit es nicht doppelt feuert."
    if any(word in search for word in ("todo", "kalender", "planung", "termin")):
        return "Meine Idee: Wir machen daraus einen kleinen Planungsanker. Erst klaeren wir, ob es Termin, Todo oder Erinnerung ist, dann speichere ich genau einen passenden Eintrag und frage nur nach, wenn Datum oder Uhrzeit fehlen."
    if any(word in search for word in ("memory", "gedaechtnis", "erinner", "agata")):
        return "Meine Idee: Wir trennen aktuelles Arbeitsgedaechtnis von Langzeitgedaechtnis. Der aktuelle Anschluss bekommt Vorrang, und alte Erinnerungen kommen nur dazu, wenn sie wirklich zur neuen Nachricht passen."
    return "Meine Idee: Wir machen den naechsten Schritt klein und konkret. Ich nenne erst den Bezug zum aktuellen Satz, dann genau eine Handlung, die jetzt weiterhilft."

def extract_agata_idea(prompt: str, reply: str, state: dict | None = None) -> dict | None:
    if has_empty_idea_teaser(reply) or has_contextless_idea(prompt, reply):
        return None
    clean_reply = re.sub(r"\s+", " ", reply or "").strip()
    match = re.search(
        r"(?:ich\s+ha(?:be|b)(?:\s+da)?\s+eine\s+idee|meine\s+idee)\s*[:.!,-]?\s*(.+)$",
        clean_reply,
        flags=re.IGNORECASE | re.DOTALL,
    )
    if not match:
        return None
    idea = re.sub(r"\s+", " ", match.group(1) or "").strip(" -:;")
    if len(idea) < 30:
        return None
    idea = idea[:900]
    state = state if isinstance(state, dict) else {}
    concept_parts = []
    for key in ("current_topic", "current_goal", "current_problem", "next_step"):
        value = str(state.get(key) or "").strip()
        if value:
            concept_parts.append(value)
    if not concept_parts:
        concept_parts.append(re.sub(r"\s+", " ", prompt or "").strip()[:240])
    title = idea.split(". ", 1)[0].strip()
    title = re.sub(r"^(wir|ich|du)\s+", "", title, flags=re.IGNORECASE).strip()
    return {
        "title": (title[:120] or "Agata-Idee"),
        "idea": idea,
        "concept": " | ".join(dict.fromkeys(part for part in concept_parts if part))[:700],
        "context": build_agata_continuity_card(prompt, [], state)[:900] if state else "",
        "source_prompt": re.sub(r"\s+", " ", prompt or "").strip()[:700],
    }

def save_agata_idea(idea: dict, source_message_id: int | None = None) -> int | None:
    if not isinstance(idea, dict):
        return None
    clean_idea = re.sub(r"\s+", " ", str(idea.get("idea") or "")).strip()
    if len(clean_idea) < 30:
        return None
    clean_title = re.sub(r"\s+", " ", str(idea.get("title") or "Agata-Idee")).strip()[:120] or "Agata-Idee"
    clean_concept = re.sub(r"\s+", " ", str(idea.get("concept") or "")).strip()[:700]
    clean_context = re.sub(r"\s+", " ", str(idea.get("context") or "")).strip()[:900]
    clean_prompt = re.sub(r"\s+", " ", str(idea.get("source_prompt") or "")).strip()[:700]
    now = datetime.now().isoformat(timespec="seconds")
    with get_db_conn() as conn:
        existing = conn.execute(
            """
            SELECT id
            FROM agata_ideas
            WHERE status = 'active'
              AND lower(idea) = lower(?)
            LIMIT 1
            """,
            (clean_idea,),
        ).fetchone()
        if existing:
            conn.execute(
                """
                UPDATE agata_ideas
                SET title = ?, concept = ?, context = ?, source_prompt = ?, source_message_id = COALESCE(?, source_message_id), updated_at = ?
                WHERE id = ?
                """,
                (clean_title, clean_concept, clean_context, clean_prompt, source_message_id, now, existing["id"]),
            )
            return int(existing["id"])
        cursor = conn.execute(
            """
            INSERT INTO agata_ideas(title, idea, concept, context, source_prompt, source_message_id, created_at, updated_at)
            VALUES(?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (clean_title, clean_idea, clean_concept, clean_context, clean_prompt, source_message_id, now, now),
        )
        return int(cursor.lastrowid)

def remember_agata_idea(prompt: str, reply: str, state: dict | None = None, source_message_id: int | None = None) -> int | None:
    idea = extract_agata_idea(prompt, reply, state)
    if not idea:
        return None
    idea_id = save_agata_idea(idea, source_message_id=source_message_id)
    if idea_id:
        append_agata_diary(f"Agata-Idee gespeichert: {idea['title']}")
    return idea_id

# ----------------------------
# Notes
# ----------------------------
def load_notes() -> str:
    with get_db_conn() as conn:
        row = conn.execute("SELECT text FROM notes WHERE id = 1").fetchone()
    return (row["text"] if row else "") or ""

def save_notes(text: str) -> None:
    with _notes_lock:
        now = datetime.now().isoformat(timespec="seconds")
        with get_db_conn() as conn:
            conn.execute(
                """
                INSERT INTO notes(id, text, updated_at)
                VALUES(1, ?, ?)
                ON CONFLICT(id) DO UPDATE SET
                  text = excluded.text,
                  updated_at = excluded.updated_at
                """,
                (text, now),
            )

def append_note(text: str, topic: str = "") -> None:
    clean_text = re.sub(r"\s+", " ", text or "").strip()
    clean_topic = re.sub(r"\s+", " ", topic or "").strip()
    if not clean_text:
        raise ValueError("Notiz fehlt")
    prefix = f"[{clean_topic}] " if clean_topic else ""
    create_quick_note(f"{prefix}{clean_text}")

def note_title_from_text(text: str, fallback: str = "Neue Notiz") -> str:
    for line in str(text or "").splitlines():
        clean = re.sub(r"^#{1,6}\s*", "", line).strip()
        clean = re.sub(r"^[-*]\s+", "", clean).strip()
        if clean:
            return clean[:180]
    return fallback


NOTE_CONTENT_FORMATS = {"plain", "rich"}
NOTE_RICH_TEXT_TAGS = {
    "p", "div", "br", "h1", "h2", "h3", "blockquote",
    "em", "i", "strong", "b", "ul", "ol", "li",
}


class _NoteRichTextSanitizer(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts = []

    def handle_starttag(self, tag, attrs):
        clean_tag = str(tag or "").lower()
        if clean_tag in NOTE_RICH_TEXT_TAGS:
            self.parts.append(f"<{clean_tag}>")

    def handle_startendtag(self, tag, attrs):
        if str(tag or "").lower() == "br":
            self.parts.append("<br>")

    def handle_endtag(self, tag):
        clean_tag = str(tag or "").lower()
        if clean_tag in NOTE_RICH_TEXT_TAGS and clean_tag != "br":
            self.parts.append(f"</{clean_tag}>")

    def handle_data(self, data):
        self.parts.append(html_lib.escape(str(data or ""), quote=False))


class _NoteTextExtractor(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts = []

    def handle_starttag(self, tag, attrs):
        if str(tag or "").lower() in {"br", "p", "div", "h1", "h2", "h3", "blockquote", "li"}:
            self.parts.append(" ")

    def handle_data(self, data):
        self.parts.append(str(data or ""))


def sanitize_note_content(content, content_format="plain") -> tuple[str, str]:
    clean_format = str(content_format or "plain").strip().lower()
    if clean_format not in NOTE_CONTENT_FORMATS:
        raise ValueError("Ungueltiges Notizformat")
    raw_content = str(content or "")
    if clean_format == "plain":
        return raw_content, clean_format
    parser = _NoteRichTextSanitizer()
    parser.feed(raw_content)
    parser.close()
    return "".join(parser.parts), clean_format


def note_content_as_text(content, content_format="plain") -> str:
    if str(content_format or "plain").lower() != "rich":
        return str(content or "")
    parser = _NoteTextExtractor()
    parser.feed(str(content or ""))
    parser.close()
    return "".join(parser.parts)

def notebook_row_to_dict(row) -> dict:
    return {
        "id": int(row["id"]),
        "name": row["name"],
        "color": row["color"],
        "sort_order": int(row["sort_order"]),
        "note_count": int(row["note_count"]) if "note_count" in row.keys() else 0,
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
    }

def note_page_row_to_dict(row, include_content: bool = True) -> dict:
    content_format = row["content_format"] if "content_format" in row.keys() else "plain"
    deleted_at = row["deleted_at"] if "deleted_at" in row.keys() else None
    delete_expires_at = row["delete_expires_at"] if "delete_expires_at" in row.keys() else None
    data = {
        "id": int(row["id"]),
        "notebook_id": int(row["notebook_id"]),
        "notebook_name": row["notebook_name"] if "notebook_name" in row.keys() else "",
        "subcategory": row["subcategory"] if "subcategory" in row.keys() else "",
        "title": row["title"],
        "pinned": bool(row["pinned"]),
        "archived": bool(row["archived"]),
        "deleted": bool(deleted_at),
        "deleted_at": deleted_at,
        "delete_expires_at": delete_expires_at,
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
        "content_format": content_format,
    }
    if delete_expires_at:
        try:
            expires = datetime.fromisoformat(str(delete_expires_at))
            if expires.tzinfo is None:
                expires = expires.replace(tzinfo=timezone.utc)
            seconds_left = max(0, int((expires - datetime.now(timezone.utc)).total_seconds()))
            data["delete_days_left"] = max(1, math.ceil(seconds_left / 86400)) if seconds_left else 0
        except (TypeError, ValueError):
            data["delete_days_left"] = 0
    if include_content:
        data["content"] = row["content"]
    else:
        compact = re.sub(r"\s+", " ", note_content_as_text(row["content"], content_format)).strip()
        data["preview"] = compact[:220]
    return data

def clean_attachment_filename(filename: str) -> str:
    clean = Path(str(filename or "").replace("\\", "/")).name
    clean = re.sub(r"[\x00-\x1f\x7f]", "", clean).strip().strip(".")
    return clean[:180]

def note_attachment_row_to_dict(row) -> dict:
    extension = Path(row["stored_name"]).suffix.lower()
    preview_kind = "image" if extension in {".jpg", ".jpeg", ".png", ".webp"} else "pdf" if extension == ".pdf" else "file"
    attachment_id = int(row["id"])
    return {
        "id": attachment_id,
        "note_id": int(row["note_id"]),
        "original_name": row["original_name"],
        "mime_type": row["mime_type"],
        "size_bytes": int(row["size_bytes"]),
        "preview_kind": preview_kind,
        "preview_url": f"/note-attachments/{attachment_id}" if preview_kind in {"image", "pdf"} else "",
        "download_url": f"/note-attachments/{attachment_id}?download=1",
        "created_at": row["created_at"],
    }

def load_note_attachments(note_id: int) -> list[dict]:
    with get_db_conn() as conn:
        rows = conn.execute(
            """
            SELECT id, note_id, original_name, stored_name, mime_type, size_bytes, created_at
            FROM note_attachments
            WHERE note_id = ?
            ORDER BY created_at ASC, id ASC
            """,
            (note_id,),
        ).fetchall()
    return [note_attachment_row_to_dict(row) for row in rows]

def create_note_attachment(note_id: int, uploaded_file) -> dict:
    original_name = clean_attachment_filename(getattr(uploaded_file, "filename", ""))
    if not original_name:
        raise ValueError("Dateiname fehlt")
    extension = Path(original_name).suffix.lower()
    if extension not in NOTE_ATTACHMENT_EXTENSIONS:
        raise ValueError("Dieser Dateityp wird nicht unterstuetzt")

    with get_db_conn() as conn:
        if not conn.execute("SELECT 1 FROM note_pages WHERE id = ?", (note_id,)).fetchone():
            raise LookupError("Notiz nicht gefunden")

    content = uploaded_file.read(NOTE_ATTACHMENT_MAX_BYTES + 1)
    if not content:
        raise ValueError("Datei ist leer")
    if len(content) > NOTE_ATTACHMENT_MAX_BYTES:
        raise ValueError("Datei ist groesser als 25 MB")

    stored_name = f"{uuid.uuid4().hex}{extension}"
    stored_path = NOTE_ATTACHMENTS_DIR / stored_name
    mime_type = NOTE_ATTACHMENT_MIME_TYPES.get(extension) or mimetypes.guess_type(original_name)[0] or "application/octet-stream"
    now = datetime.now().isoformat(timespec="seconds")
    stored_path.write_bytes(content)
    try:
        with _notes_lock:
            with get_db_conn() as conn:
                cursor = conn.execute(
                    """
                    INSERT INTO note_attachments(
                      note_id, original_name, stored_name, mime_type, size_bytes, created_at
                    ) VALUES(?, ?, ?, ?, ?, ?)
                    """,
                    (note_id, original_name, stored_name, mime_type, len(content), now),
                )
                attachment_id = int(cursor.lastrowid)
    except Exception:
        stored_path.unlink(missing_ok=True)
        raise

    return next(item for item in load_note_attachments(note_id) if item["id"] == attachment_id)

def load_note_attachment_file(attachment_id: int):
    with get_db_conn() as conn:
        return conn.execute(
            """
            SELECT id, note_id, original_name, stored_name, mime_type, size_bytes, created_at
            FROM note_attachments
            WHERE id = ?
            """,
            (attachment_id,),
        ).fetchone()

def remove_attachment_file(stored_name: str) -> bool:
    path = NOTE_ATTACHMENTS_DIR / Path(str(stored_name or "")).name
    for attempt in range(4):
        try:
            path.unlink(missing_ok=True)
            return True
        except PermissionError:
            if attempt < 3:
                time.sleep(0.05 * (attempt + 1))
                continue
            log.warning("Note attachment cleanup failed for %s (PermissionError)", path.name)
        except OSError as exc:
            log.warning("Note attachment cleanup failed for %s (%s)", path.name, type(exc).__name__)
            break
    return False

def delete_note_attachment(attachment_id: int) -> bool:
    with _notes_lock:
        with get_db_conn() as conn:
            row = conn.execute(
                "SELECT stored_name FROM note_attachments WHERE id = ?",
                (attachment_id,),
            ).fetchone()
            if not row:
                return False
            if not remove_attachment_file(row["stored_name"]):
                raise OSError("Anhang wird noch verwendet und konnte nicht geloescht werden")
            conn.execute("DELETE FROM note_attachments WHERE id = ?", (attachment_id,))
    return True

def load_notebooks() -> list[dict]:
    purge_deleted_note_pages()
    with get_db_conn() as conn:
        rows = conn.execute(
            """
            SELECT n.*, COUNT(p.id) AS note_count
            FROM notebooks n
            LEFT JOIN note_pages p ON p.notebook_id = n.id AND p.archived = 0 AND p.deleted_at IS NULL
            GROUP BY n.id
            ORDER BY n.sort_order ASC, LOWER(n.name) ASC, n.id ASC
            """
        ).fetchall()
    return [notebook_row_to_dict(row) for row in rows]

def _normalize_notebook_color(value, default: str = "#d9783f") -> str:
    color = str(value or "").strip().lower()
    if not color:
        return default
    if not re.fullmatch(r"#[0-9a-f]{6}", color):
        raise ValueError("Ungueltige Notizbuchfarbe")
    return color


def create_notebook(name: str, color: str = "") -> dict:
    clean_name = re.sub(r"\s+", " ", str(name or "")).strip()[:80]
    clean_color = _normalize_notebook_color(color)
    if not clean_name:
        raise ValueError("Name des Notizbuchs fehlt")
    now = datetime.now().isoformat(timespec="seconds")
    with _notes_lock:
        with get_db_conn() as conn:
            existing = conn.execute(
                "SELECT id FROM notebooks WHERE LOWER(name) = LOWER(?)",
                (clean_name,),
            ).fetchone()
            if existing:
                raise ValueError("Dieses Notizbuch gibt es bereits")
            sort_order = conn.execute(
                "SELECT COALESCE(MAX(sort_order), -1) + 1 AS value FROM notebooks"
            ).fetchone()["value"]
            cursor = conn.execute(
                """
                INSERT INTO notebooks(name, color, sort_order, created_at, updated_at)
                VALUES(?, ?, ?, ?, ?)
                """,
                (clean_name, clean_color, sort_order, now, now),
            )
            notebook_id = int(cursor.lastrowid)
    return next(item for item in load_notebooks() if item["id"] == notebook_id)

def update_notebook(notebook_id: int, payload: dict) -> dict | None:
    name = re.sub(r"\s+", " ", str(payload.get("name") or "")).strip()[:80]
    if not name:
        raise ValueError("Name des Notizbuchs fehlt")
    color = _normalize_notebook_color(payload.get("color"))
    now = datetime.now().isoformat(timespec="seconds")
    with _notes_lock:
        with get_db_conn() as conn:
            duplicate = conn.execute(
                "SELECT id FROM notebooks WHERE LOWER(name) = LOWER(?) AND id != ?",
                (name, notebook_id),
            ).fetchone()
            if duplicate:
                raise ValueError("Dieses Notizbuch gibt es bereits")
            cursor = conn.execute(
                "UPDATE notebooks SET name = ?, color = ?, updated_at = ? WHERE id = ?",
                (name, color, now, notebook_id),
            )
            if cursor.rowcount == 0:
                return None
    return next((item for item in load_notebooks() if item["id"] == notebook_id), None)

def load_note_pages(notebook_id: int | None = None, query: str = "", archived: bool = False, limit: int = 200, subcategory: str = "", trash: bool = False) -> list[dict]:
    purge_deleted_note_pages()
    clauses = ["p.deleted_at IS NOT NULL"] if trash else ["p.deleted_at IS NULL", "p.archived = ?"]
    params: list = [] if trash else [1 if archived else 0]
    if notebook_id:
        clauses.append("p.notebook_id = ?")
        params.append(notebook_id)
    clean_query = re.sub(r"\s+", " ", str(query or "")).strip()
    if clean_query:
        clauses.append("(p.title LIKE ? OR p.content LIKE ? OR p.subcategory LIKE ?)")
        needle = f"%{clean_query}%"
        params.extend([needle, needle, needle])
    clean_subcategory = re.sub(r"\s+", " ", str(subcategory or "")).strip()
    if clean_subcategory:
        clauses.append("LOWER(p.subcategory) = LOWER(?)")
        params.append(clean_subcategory)
    params.append(max(1, min(int(limit), 500)))
    with get_db_conn() as conn:
        rows = conn.execute(
            f"""
            SELECT p.*, n.name AS notebook_name
            FROM note_pages p
            JOIN notebooks n ON n.id = p.notebook_id
            WHERE {' AND '.join(clauses)}
            ORDER BY p.pinned DESC, p.updated_at DESC, p.id DESC
            LIMIT ?
            """,
            params,
        ).fetchall()
    return [note_page_row_to_dict(row, include_content=False) for row in rows]


def load_note_subcategories(notebook_id: int | None = None) -> list[str]:
    clauses = ["archived = 0", "deleted_at IS NULL", "TRIM(COALESCE(subcategory, '')) != ''"]
    params: list = []
    if notebook_id:
        clauses.append("notebook_id = ?")
        params.append(notebook_id)
    with get_db_conn() as conn:
        rows = conn.execute(
            f"""
            SELECT subcategory, COUNT(*) AS note_count
            FROM note_pages
            WHERE {' AND '.join(clauses)}
            GROUP BY LOWER(subcategory)
            ORDER BY LOWER(subcategory) ASC
            """,
            params,
        ).fetchall()
    return [str(row["subcategory"]).strip() for row in rows]

def load_note_page(note_id: int) -> dict | None:
    with get_db_conn() as conn:
        row = conn.execute(
            """
            SELECT p.*, n.name AS notebook_name
            FROM note_pages p
            JOIN notebooks n ON n.id = p.notebook_id
            WHERE p.id = ?
            """,
            (note_id,),
        ).fetchone()
    return note_page_row_to_dict(row) if row else None

def create_note_page(payload: dict) -> dict:
    try:
        notebook_id = int(payload.get("notebook_id") or 0)
    except (TypeError, ValueError):
        notebook_id = 0
    content, content_format = sanitize_note_content(
        payload.get("content"), payload.get("content_format", "plain")
    )
    title = re.sub(r"\s+", " ", str(payload.get("title") or "")).strip()[:180]
    subcategory = re.sub(r"\s+", " ", str(payload.get("subcategory") or "")).strip()[:80]
    if not title:
        title = note_title_from_text(note_content_as_text(content, content_format))
    now = datetime.now().isoformat(timespec="seconds")
    with _notes_lock:
        with get_db_conn() as conn:
            if not notebook_id:
                row = conn.execute("SELECT id FROM notebooks ORDER BY sort_order ASC, id ASC LIMIT 1").fetchone()
                notebook_id = int(row["id"]) if row else 0
            if not conn.execute("SELECT 1 FROM notebooks WHERE id = ?", (notebook_id,)).fetchone():
                raise ValueError("Notizbuch nicht gefunden")
            cursor = conn.execute(
                """
                INSERT INTO note_pages(
                  notebook_id, title, content, content_format, subcategory, pinned, archived, created_at, updated_at
                ) VALUES(?, ?, ?, ?, ?, 0, 0, ?, ?)
                """,
                (notebook_id, title, content, content_format, subcategory, now, now),
            )
            note_id = int(cursor.lastrowid)
    return load_note_page(note_id)

def update_note_page(note_id: int, payload: dict) -> dict | None:
    current = load_note_page(note_id)
    if not current:
        return None
    try:
        notebook_id = int(payload.get("notebook_id", current["notebook_id"]))
    except (TypeError, ValueError):
        raise ValueError("Ungueltiges Notizbuch")
    title = re.sub(r"\s+", " ", str(payload.get("title", current["title"]) or "")).strip()[:180]
    subcategory = re.sub(r"\s+", " ", str(payload.get("subcategory", current.get("subcategory", "")) or "")).strip()[:80]
    content, content_format = sanitize_note_content(
        payload.get("content", current["content"]),
        payload.get("content_format", current.get("content_format", "plain")),
    )
    if not title:
        title = note_title_from_text(note_content_as_text(content, content_format))
    pinned = 1 if payload.get("pinned", current["pinned"]) else 0
    archived = 1 if payload.get("archived", current["archived"]) else 0
    now = datetime.now().isoformat(timespec="seconds")
    with _notes_lock:
        with get_db_conn() as conn:
            if not conn.execute("SELECT 1 FROM notebooks WHERE id = ?", (notebook_id,)).fetchone():
                raise ValueError("Notizbuch nicht gefunden")
            conn.execute(
                """
                UPDATE note_pages
                SET notebook_id = ?, title = ?, content = ?, content_format = ?, subcategory = ?, pinned = ?, archived = ?, updated_at = ?
                WHERE id = ?
                """,
                (notebook_id, title, content, content_format, subcategory, pinned, archived, now, note_id),
            )
    return load_note_page(note_id)

def delete_note_page(note_id: int) -> bool:
    now = datetime.now(timezone.utc)
    expires_at = now + timedelta(days=7)
    with _notes_lock:
        with get_db_conn() as conn:
            cursor = conn.execute(
                """
                UPDATE note_pages
                SET deleted_at = ?, delete_expires_at = ?, pinned = 0, updated_at = ?
                WHERE id = ? AND deleted_at IS NULL
                """,
                (now.isoformat(), expires_at.isoformat(), now.isoformat(), note_id),
            )
    return cursor.rowcount > 0


def restore_note_page(note_id: int) -> dict | None:
    purge_deleted_note_pages()
    now = datetime.now(timezone.utc).isoformat()
    with _notes_lock:
        with get_db_conn() as conn:
            cursor = conn.execute(
                """
                UPDATE note_pages
                SET deleted_at = NULL, delete_expires_at = NULL, updated_at = ?
                WHERE id = ? AND deleted_at IS NOT NULL
                """,
                (now, note_id),
            )
    return load_note_page(note_id) if cursor.rowcount else None


def purge_deleted_note_pages(now: datetime | None = None) -> int:
    reference = (now or datetime.now(timezone.utc)).isoformat()
    stored_names: list[str] = []
    removed = 0
    with _notes_lock:
        with get_db_conn() as conn:
            rows = conn.execute(
                """
                SELECT id, legacy_source
                FROM note_pages
                WHERE deleted_at IS NOT NULL
                  AND delete_expires_at IS NOT NULL
                  AND delete_expires_at <= ?
                """,
                (reference,),
            ).fetchall()
            for row in rows:
                stored_names.extend(
                    item["stored_name"]
                    for item in conn.execute(
                        "SELECT stored_name FROM note_attachments WHERE note_id = ?",
                        (row["id"],),
                    ).fetchall()
                )
                conn.execute("DELETE FROM note_pages WHERE id = ?", (row["id"],))
                if row["legacy_source"] == "notes:1":
                    conn.execute("DELETE FROM notes WHERE id = 1")
                removed += 1
    for stored_name in stored_names:
        remove_attachment_file(stored_name)
    return removed


def note_trash_cleanup_loop() -> None:
    while not _note_trash_cleanup_stop.is_set():
        try:
            purge_deleted_note_pages()
        except Exception as exc:
            log.warning("Notiz-Papierkorb konnte nicht bereinigt werden: %s", exc)
        _note_trash_cleanup_stop.wait(60 * 60)


def start_note_trash_cleanup() -> bool:
    global _note_trash_cleanup_thread
    if _note_trash_cleanup_thread and _note_trash_cleanup_thread.is_alive():
        return False
    _note_trash_cleanup_stop.clear()
    _note_trash_cleanup_thread = Thread(
        target=note_trash_cleanup_loop,
        name="homara-note-trash-cleanup",
        daemon=True,
    )
    _note_trash_cleanup_thread.start()
    return True

def create_quick_note(text: str, notebook_id: int | None = None) -> dict:
    clean_text = str(text or "").strip()
    if not clean_text:
        raise ValueError("Notiz fehlt")
    try:
        target_notebook_id = int(notebook_id or 0)
    except (TypeError, ValueError):
        raise ValueError("Ungueltiges Notizbuch")
    if not target_notebook_id:
        with get_db_conn() as conn:
            row = conn.execute(
                "SELECT id FROM notebooks WHERE LOWER(name) = LOWER('Eingang') ORDER BY id ASC LIMIT 1"
            ).fetchone()
        if not row:
            notebook = create_notebook("Eingang")
            target_notebook_id = notebook["id"]
        else:
            target_notebook_id = int(row["id"])
    return create_note_page({
        "notebook_id": target_notebook_id,
        "title": note_title_from_text(clean_text, "Schnelle Notiz"),
        "content": clean_text,
    })

# ----------------------------
# Todos
# ----------------------------
def todo_load() -> list:
    with get_db_conn() as conn:
        rows = conn.execute(
            """
            SELECT text, done
            FROM todos
            ORDER BY sort_order ASC, id ASC
            """
        ).fetchall()
    return [{"text": row["text"], "done": bool(row["done"])} for row in rows]

def todo_save(data: list) -> None:
    with _todos_lock:
        now = datetime.now().isoformat(timespec="seconds")
        monday = week_start_for(date.today())
        with get_db_conn() as conn:
            conn.execute("DELETE FROM todos")
            for idx, item in enumerate(data):
                if not isinstance(item, dict):
                    continue
                text = str(item.get("text") or "").strip()
                if not text:
                    continue
                conn.execute(
                    """
                    INSERT INTO todos(text, week_start, status, done, sort_order, created_at, updated_at)
                    VALUES(?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        text,
                        monday,
                        "done" if item.get("done") else "open",
                        1 if item.get("done") else 0,
                        idx,
                        now,
                        now,
                    ),
                )

VALID_TODO_STATUS = {"open", "in_progress", "waiting", "blocked", "done"}
VALID_PROJECT_STATUS = {"active", "waiting", "paused", "done"}
VALID_PROJECT_CATEGORIES = {"Arbeit", "Eigene Projekte", "Kreativ & Lernen", "Alltag"}
VALID_TODO_RECURRENCE = {"none", "daily", "weekly", "biweekly", "monthly", "quarterly", "yearly"}

def normalize_todo_status(status: str | None, done: bool = False) -> str:
    value = (status or "").strip()
    if value not in VALID_TODO_STATUS:
        return "done" if done else "open"
    return value


def normalize_todo_recurrence(value: str | None) -> str:
    recurrence = str(value or "none").strip().lower()
    if recurrence not in VALID_TODO_RECURRENCE:
        raise ValueError("Ungültiger Turnus")
    return recurrence


def add_months_to_date(value: date, months: int) -> date:
    month_index = value.month - 1 + months
    year = value.year + month_index // 12
    month = month_index % 12 + 1
    return date(year, month, min(value.day, monthrange(year, month)[1]))


def next_recurrence_date(recurrence: str, base: date) -> date:
    if recurrence == "daily":
        return base + timedelta(days=1)
    if recurrence == "weekly":
        return base + timedelta(days=7)
    if recurrence == "biweekly":
        return base + timedelta(days=14)
    if recurrence == "monthly":
        return add_months_to_date(base, 1)
    if recurrence == "quarterly":
        return add_months_to_date(base, 3)
    if recurrence == "yearly":
        return add_months_to_date(base, 12)
    raise ValueError("Ungültiger Turnus")

def todo_row_to_dict(row) -> dict:
    data = dict(row)
    data["done"] = bool(data.get("done"))
    data["focus_minutes"] = int(data.get("focus_minutes") or 0)
    return data


def project_task_date(todo: dict) -> date | None:
    try:
        start = date.fromisoformat(str(todo.get("week_start") or ""))
        return start + timedelta(days=int(todo.get("day") or 0))
    except (TypeError, ValueError):
        return None


def build_project_dashboard(project_rows: list[dict], todos: list[dict], today: date | None = None) -> dict:
    today = today or date.today()
    projects_by_key = {}
    for row in project_rows:
        name = str(row.get("name") or "").strip()
        if not name:
            continue
        projects_by_key[name.casefold()] = {
            "id": row.get("id"),
            "name": name,
            "manual_status": str(row.get("status") or "active"),
            "priority": max(1, min(5, int(row.get("priority") or 3))),
            "summary": str(row.get("summary") or ""),
            "category": str(row.get("category") or "Eigene Projekte"),
            "tasks": [],
        }

    for todo in todos:
        project_name = str(todo.get("project") or "").strip()
        if not project_name:
            continue
        key = project_name.casefold()
        if key not in projects_by_key:
            projects_by_key[key] = {
                "id": None,
                "name": project_name,
                "manual_status": "active",
                "priority": 3,
                "summary": "",
                "tasks": [],
            }
        projects_by_key[key]["tasks"].append(dict(todo))

    status_labels = {
        "active": "Aktiv",
        "in_progress": "Im Fokus",
        "waiting": "Wartet",
        "paused": "Pausiert",
        "blocked": "Blockiert",
        "done": "Abgeschlossen",
    }
    projects = []
    for project in projects_by_key.values():
        tasks = project.pop("tasks")
        open_tasks = [task for task in tasks if not task.get("done") and task.get("status") != "done"]
        blocked_tasks = [task for task in open_tasks if task.get("status") == "blocked" or task.get("blocked_by_todo_id")]
        actionable = [task for task in open_tasks if task.get("status") not in {"blocked", "waiting"}]

        def task_sort_key(task):
            return (
                0 if task.get("status") == "in_progress" else 1,
                int(task.get("sort_order") or 0),
                int(task.get("id") or 0),
            )

        actionable.sort(key=task_sort_key)
        open_tasks.sort(key=task_sort_key)
        next_task = actionable[0] if actionable else (open_tasks[0] if open_tasks else None)
        if project["manual_status"] in {"paused", "done"}:
            status = project["manual_status"]
        elif blocked_tasks and len(blocked_tasks) == len(open_tasks):
            status = "blocked"
        elif any(task.get("status") == "in_progress" for task in open_tasks):
            status = "in_progress"
        elif project["manual_status"] == "waiting" or (open_tasks and all(task.get("status") == "waiting" for task in open_tasks)):
            status = "waiting"
        elif tasks and not open_tasks:
            status = "done"
        else:
            status = "active"

        next_summary = None
        if next_task:
            task_day = project_task_date(next_task)
            if task_day and task_day < today:
                when_label = "überfällig"
            elif task_day == today:
                when_label = "heute"
            elif task_day == today + timedelta(days=1):
                when_label = "morgen"
            elif task_day:
                when_label = task_day.strftime("%d.%m.")
            else:
                when_label = ""
            next_summary = {
                "id": next_task.get("id"),
                "text": str(next_task.get("text") or ""),
                "status": str(next_task.get("status") or "open"),
                "when": task_day.isoformat() if task_day else None,
                "when_label": when_label,
            }

        projects.append({
            **project,
            "status": status,
            "status_label": status_labels[status],
            "total_tasks": len(tasks),
            "open_tasks": len(open_tasks),
            "blocked_tasks": len(blocked_tasks),
            "focus_minutes": sum(int(task.get("focus_minutes") or 0) for task in tasks),
            "next_task": next_summary,
            "todos": [
                {
                    "id": task.get("id"),
                    "text": str(task.get("text") or ""),
                    "status": str(task.get("status") or "open"),
                    "done": bool(task.get("done")),
                    "blocked_by_title": str(task.get("blocked_by_title") or ""),
                    "scheduled_date": project_task_date(task).isoformat() if project_task_date(task) else "",
                    "planned_time": str(task.get("planned_time") or ""),
                    "planned_end_time": str(task.get("planned_end_time") or ""),
                    "recurrence": str(task.get("recurrence") or "none"),
                }
                for task in open_tasks
            ],
        })

    status_rank = {"blocked": 0, "in_progress": 1, "active": 2, "waiting": 3, "paused": 4, "done": 5}
    category_rank = {"Arbeit": 0, "Eigene Projekte": 1, "Kreativ & Lernen": 2, "Alltag": 3}
    projects.sort(key=lambda item: (
        category_rank.get(item.get("category"), 9),
        status_rank.get(item["status"], 9),
        -item["priority"],
        item["name"].casefold(),
    ))
    priority_labels = {1: "Kann warten", 2: "Wenn Zeit ist", 3: "Normal", 4: "Wichtig", 5: "Hat Vorrang"}
    priority_candidates = sorted(
        [item for item in projects if item["status"] not in {"done", "paused"}],
        key=lambda item: (
            -item["priority"],
            status_rank.get(item["status"], 9),
            category_rank.get(item.get("category"), 9),
            item["name"].casefold(),
        ),
    )
    widget = []
    for item in priority_candidates[:3]:
        task = item.get("next_task")
        text = task["text"] if task else (item["summary"] or item["status_label"])
        when_label = str((task or {}).get("when_label") or "")
        if when_label in {"überfällig", "heute", "morgen"}:
            text = f"{when_label.capitalize()}: {text}"
        if item["status"] == "blocked":
            text = f"Blockiert: {text}"
        elif item["status"] == "in_progress":
            text = f"Im Fokus: {text}"
        widget.append({
            "label": priority_labels.get(item["priority"], "Normal"),
            "project": item["name"],
            "text": text,
            "status": item["status"],
        })

    return {
        "summary": {
            "project_count": len(projects),
            "open_tasks": sum(item["open_tasks"] for item in projects),
            "blocked_projects": sum(1 for item in projects if item["status"] == "blocked"),
        },
        "projects": projects,
        "widget": widget[:3],
    }


def load_project_dashboard() -> dict:
    with get_db_conn() as conn:
        now = datetime.now().isoformat(timespec="seconds")
        conn.execute(
            """
            INSERT OR IGNORE INTO projects(name, status, priority, summary, created_at, updated_at)
            SELECT DISTINCT TRIM(project), 'active', 3, '', ?, ?
            FROM todos
            WHERE TRIM(COALESCE(project, '')) != ''
            """,
            (now, now),
        )
        project_rows = [dict(row) for row in conn.execute(
            "SELECT id, name, status, priority, summary, category FROM projects ORDER BY priority DESC, name COLLATE NOCASE"
        ).fetchall()]
        todo_rows = conn.execute(todo_select_sql() + " GROUP BY t.id ORDER BY t.id ASC").fetchall()
    return build_project_dashboard(project_rows, [todo_row_to_dict(row) for row in todo_rows])


def create_project(payload: dict) -> int:
    name = re.sub(r"\s+", " ", str(payload.get("name") or "")).strip()[:120]
    if not name:
        raise ValueError("Projektname fehlt")
    summary = str(payload.get("summary") or "").strip()[:500]
    category = str(payload.get("category") or "Eigene Projekte").strip()
    if category not in VALID_PROJECT_CATEGORIES:
        raise ValueError("Ungültige Projektkategorie")
    now = datetime.now().isoformat(timespec="seconds")
    try:
        with get_db_conn() as conn:
            cursor = conn.execute(
                "INSERT INTO projects(name, status, priority, summary, category, created_at, updated_at) VALUES(?, 'active', 3, ?, ?, ?, ?)",
                (name, summary, category, now, now),
            )
            return int(cursor.lastrowid)
    except sqlite3.IntegrityError:
        raise ValueError("Dieses Projekt gibt es bereits")


def update_project(project_id: int, payload: dict) -> bool:
    updates = {}
    if "name" in payload:
        name = re.sub(r"\s+", " ", str(payload.get("name") or "")).strip()[:120]
        if not name:
            raise ValueError("Projektname fehlt")
        updates["name"] = name
    if "status" in payload:
        status = str(payload.get("status") or "active").strip().lower()
        if status not in VALID_PROJECT_STATUS:
            raise ValueError("Ungültiger Projektstatus")
        updates["status"] = status
    if "priority" in payload:
        priority = int(payload.get("priority") or 3)
        if priority < 1 or priority > 5:
            raise ValueError("Priorität muss zwischen 1 und 5 liegen")
        updates["priority"] = priority
    if "summary" in payload:
        updates["summary"] = str(payload.get("summary") or "").strip()[:500]
    if "category" in payload:
        category = str(payload.get("category") or "").strip()
        if category not in VALID_PROJECT_CATEGORIES:
            raise ValueError("Ungültige Projektkategorie")
        updates["category"] = category
    if not updates:
        return True
    now = datetime.now().isoformat(timespec="seconds")
    try:
        with get_db_conn() as conn:
            current = conn.execute("SELECT name FROM projects WHERE id = ?", (project_id,)).fetchone()
            if not current:
                return False
            old_name = str(current["name"])
            new_name = str(updates.get("name") or old_name)

            if new_name != old_name:
                duplicate = conn.execute(
                    "SELECT 1 FROM projects WHERE id != ? AND name = ? COLLATE NOCASE",
                    (project_id, new_name),
                ).fetchone()
                if duplicate:
                    raise ValueError("Dieses Projekt gibt es bereits")
                conn.execute("UPDATE todos SET project = ?, updated_at = ? WHERE project = ?", (new_name, now, old_name))

            if updates:
                updates["updated_at"] = now
                assignments = ", ".join(f"{key} = ?" for key in updates)
                conn.execute(f"UPDATE projects SET {assignments} WHERE id = ?", [*updates.values(), project_id])

            return True
    except sqlite3.IntegrityError as exc:
        raise ValueError("Dieses Projekt gibt es bereits") from exc

def todo_select_sql() -> str:
    return """
        SELECT
          t.id,
          t.text,
          t.project,
          t.planned_time,
          t.planned_end_time,
          t.week_start,
          t.day,
          t.status,
          t.done,
          t.blocked_by_todo_id,
          t.sort_order,
          t.created_at,
          t.updated_at,
          t.recurrence,
          blocked.text AS blocked_by_title,
          COALESCE(SUM(p.actual_minutes), 0) AS focus_minutes
        FROM todos t
        LEFT JOIN todos blocked ON blocked.id = t.blocked_by_todo_id
        LEFT JOIN pomodoro_sessions p ON p.todo_id = t.id
    """

def load_week_todos(week_start: str) -> dict:
    with get_db_conn() as conn:
        rows = conn.execute(
            todo_select_sql() + """
            WHERE t.week_start = ?
            GROUP BY t.id
            ORDER BY
              CASE WHEN t.day IS NULL THEN 8 ELSE t.day END,
              CASE WHEN t.planned_time IS NULL OR t.planned_time = '' THEN '99:99' ELSE t.planned_time END,
              t.sort_order ASC,
              t.id ASC
            """,
            (week_start,),
        ).fetchall()

    todos = [todo_row_to_dict(row) for row in rows]
    return {"week_start": week_start, "todos": todos}

def create_week_todo(payload: dict) -> int:
    text = str(payload.get("text") or "").strip()
    if not text:
        raise ValueError("text fehlt")

    project = str(payload.get("project") or "").strip()
    planned_time = parse_planned_time(payload.get("planned_time"))
    planned_end_time = parse_planned_time(payload.get("planned_end_time"), "Endzeit")
    week_start = parse_week_start(str(payload.get("week_start") or ""))
    day = parse_todo_day(payload.get("day"))
    validate_todo_time_window(project, week_start, day, planned_time, planned_end_time)
    status = normalize_todo_status(payload.get("status"))
    done = status == "done" or bool(payload.get("done"))
    if done:
        status = "done"
    blocked_by = payload.get("blocked_by_todo_id") or None
    sort_order = int(payload.get("sort_order") or 0)
    recurrence = normalize_todo_recurrence(payload.get("recurrence"))
    now = datetime.now().isoformat(timespec="seconds")

    with get_db_conn() as conn:
        cur = conn.execute(
            """
            INSERT INTO todos(
              text, project, planned_time, planned_end_time, week_start, day, status, done, blocked_by_todo_id,
              sort_order, recurrence, created_at, updated_at
            )
            VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                text,
                project,
                planned_time,
                planned_end_time,
                week_start,
                day,
                status,
                1 if done else 0,
                blocked_by,
                sort_order,
                recurrence,
                now,
                now,
            ),
        )
        return int(cur.lastrowid)

def update_week_todo(todo_id: int, payload: dict) -> bool:
    allowed = {
        "text",
        "project",
        "planned_time",
        "planned_end_time",
        "week_start",
        "day",
        "status",
        "done",
        "blocked_by_todo_id",
        "sort_order",
        "recurrence",
    }
    updates = {}
    for key in allowed:
        if key in payload:
            updates[key] = payload[key]

    if "scheduled_date" in payload:
        scheduled_date = str(payload.get("scheduled_date") or "").strip()
        if scheduled_date:
            try:
                task_date = date.fromisoformat(scheduled_date)
            except ValueError as exc:
                raise ValueError("Termin muss ein gültiges Datum sein") from exc
            updates["week_start"] = week_start_for(task_date)
            updates["day"] = task_date.weekday()
        else:
            updates["week_start"] = None
            updates["day"] = None
            updates["planned_time"] = ""
            updates["planned_end_time"] = ""

    if not updates:
        return True

    if "text" in updates:
        updates["text"] = str(updates["text"] or "").strip()
        if not updates["text"]:
            raise ValueError("text fehlt")
    if "project" in updates:
        updates["project"] = str(updates["project"] or "").strip()
    if "planned_time" in updates:
        updates["planned_time"] = parse_planned_time(updates["planned_time"], "Startzeit")
    if "planned_end_time" in updates:
        updates["planned_end_time"] = parse_planned_time(updates["planned_end_time"], "Endzeit")
    if "week_start" in updates:
        raw_week = str(updates["week_start"] or "").strip()
        updates["week_start"] = parse_week_start(raw_week) if raw_week else None
    if "day" in updates:
        updates["day"] = parse_todo_day(updates["day"]) if updates["day"] not in ("", None) else None
    if "blocked_by_todo_id" in updates:
        raw = updates["blocked_by_todo_id"]
        blocked_by = None if raw in ("", None) else int(raw)
        if blocked_by == todo_id:
            raise ValueError("Eine Aufgabe kann sich nicht selbst blockieren")
        updates["blocked_by_todo_id"] = blocked_by
    if "recurrence" in updates:
        updates["recurrence"] = normalize_todo_recurrence(updates["recurrence"])

    with get_db_conn() as conn:
        current = conn.execute("SELECT * FROM todos WHERE id = ?", (todo_id,)).fetchone()
    if not current:
        return False

    merged = dict(current)
    merged.update(updates)
    merged_week = str(merged.get("week_start") or "").strip()
    merged_day = merged.get("day")
    if bool(merged_week) != (merged_day not in ("", None)):
        raise ValueError("Termin benötigt Datum und Wochentag")
    if merged_week:
        validate_todo_time_window(
            str(merged.get("project") or "").strip(),
            parse_week_start(merged_week),
            parse_todo_day(merged_day),
            parse_planned_time(merged.get("planned_time"), "Startzeit"),
            parse_planned_time(merged.get("planned_end_time"), "Endzeit"),
        )

    done = bool(updates.get("done")) if "done" in updates else None
    if "status" in updates:
        updates["status"] = normalize_todo_status(str(updates["status"] or ""), bool(done))
        if updates["status"] == "done":
            updates["done"] = 1
        elif "done" not in updates:
            updates["done"] = 0
    elif done is not None:
        updates["done"] = 1 if done else 0
        updates["status"] = "done" if done else "open"

    updates["updated_at"] = datetime.now().isoformat(timespec="seconds")
    assignments = ", ".join(f"{key} = ?" for key in updates.keys())
    values = list(updates.values()) + [todo_id]

    becomes_done = bool(updates.get("done")) and not bool(current["done"])
    recurrence = normalize_todo_recurrence(merged.get("recurrence"))

    with get_db_conn() as conn:
        cur = conn.execute(f"UPDATE todos SET {assignments} WHERE id = ?", values)
        if cur.rowcount > 0 and becomes_done and recurrence != "none":
            base_date = project_task_date(merged) or date.today()
            next_date = next_recurrence_date(recurrence, base_date)
            conn.execute(
                """
                INSERT INTO todos(
                  text, project, planned_time, planned_end_time, week_start, day, status, done,
                  blocked_by_todo_id, sort_order, recurrence, created_at, updated_at
                )
                VALUES(?, ?, ?, ?, ?, ?, 'open', 0, NULL, ?, ?, ?, ?)
                """,
                (
                    str(merged.get("text") or ""),
                    str(merged.get("project") or ""),
                    str(merged.get("planned_time") or ""),
                    str(merged.get("planned_end_time") or ""),
                    week_start_for(next_date),
                    next_date.weekday(),
                    int(merged.get("sort_order") or 0),
                    recurrence,
                    updates["updated_at"],
                    updates["updated_at"],
                ),
            )
        return cur.rowcount > 0

def delete_week_todo(todo_id: int) -> bool:
    with get_db_conn() as conn:
        conn.execute(
            "UPDATE todos SET blocked_by_todo_id = NULL WHERE blocked_by_todo_id = ?",
            (todo_id,),
        )
        cur = conn.execute("DELETE FROM todos WHERE id = ?", (todo_id,))
        return cur.rowcount > 0

def create_project_todo(project_id: int, payload: dict) -> int:
    text = re.sub(r"\s+", " ", str(payload.get("text") or "")).strip()[:500]
    if not text:
        raise ValueError("Aufgabe fehlt")
    now = datetime.now().isoformat(timespec="seconds")
    with get_db_conn() as conn:
        project = conn.execute("SELECT name FROM projects WHERE id = ?", (project_id,)).fetchone()
        if not project:
            raise ValueError("Projekt nicht gefunden")
        sort_order = int(conn.execute("SELECT COALESCE(MAX(sort_order), 0) + 10 FROM todos").fetchone()[0])
        cursor = conn.execute(
            """
            INSERT INTO todos(
              text, project, planned_time, planned_end_time, week_start, day, status, done,
              sort_order, recurrence, created_at, updated_at
            )
            VALUES(?, ?, '', '', NULL, NULL, 'open', 0, ?, ?, ?, ?)
            """,
            (text, str(project["name"]), sort_order, normalize_todo_recurrence(payload.get("recurrence")), now, now),
        )
        return int(cursor.lastrowid)

def todo_exists(project: str, text: str) -> bool:
    with get_db_conn() as conn:
        row = conn.execute(
            """
            SELECT id
            FROM todos
            WHERE lower(project) = lower(?)
              AND lower(text) = lower(?)
            LIMIT 1
            """,
            (project or "", text or ""),
        ).fetchone()
    return bool(row)

def add_pomodoro_session(todo_id: int, payload: dict) -> int:
    planned = max(1, int(payload.get("planned_minutes") or 25))
    actual = max(0, int(payload.get("actual_minutes") or planned))
    completed = 1 if payload.get("completed", True) else 0
    ended_at = datetime.now()
    started_at = ended_at - timedelta(minutes=actual)
    now = ended_at.isoformat(timespec="seconds")

    with get_db_conn() as conn:
        exists = conn.execute("SELECT id FROM todos WHERE id = ?", (todo_id,)).fetchone()
        if not exists:
            raise ValueError("Todo nicht gefunden")
        cur = conn.execute(
            """
            INSERT INTO pomodoro_sessions(
              todo_id, started_at, ended_at, planned_minutes, actual_minutes, completed, created_at
            )
            VALUES(?, ?, ?, ?, ?, ?, ?)
            """,
            (
                todo_id,
                started_at.isoformat(timespec="seconds"),
                now,
                planned,
                actual,
                completed,
                now,
            ),
        )
        conn.execute(
            "UPDATE todos SET status = ?, done = 0, updated_at = ? WHERE id = ? AND status != 'done'",
            ("in_progress", now, todo_id),
        )
        return int(cur.lastrowid)

# ----------------------------
# Shopping / Recipes
# ----------------------------
SHOPPING_CATEGORIES = {
    "frisch",
    "kuehlung",
    "vorrat",
    "getraenke",
    "drogerie",
    "haushalt",
    "baumarkt",
    "apotheke",
    "sonstiges",
}

SHOPPING_RUBRICS = {
    "lebensmittel",
    "haushalt",
    "hobby",
    "kleidung",
    "gesundheit",
    "technik",
    "geschenke",
    "sonstiges",
}

RECIPE_CATEGORY_HINTS = {
    "gemuese": "frisch",
    "obst": "frisch",
    "salat": "frisch",
    "kraeuter": "frisch",
    "milch": "kuehlung",
    "kaese": "kuehlung",
    "joghurt": "kuehlung",
    "quark": "kuehlung",
    "fleisch": "kuehlung",
    "fisch": "kuehlung",
    "nudeln": "vorrat",
    "reis": "vorrat",
    "mehl": "vorrat",
    "linsen": "vorrat",
    "bohnen": "vorrat",
}

NON_RECIPE_KEYWORDS = {
    "blume",
    "blumen",
    "chrysantheme",
    "erde",
    "pflanze",
    "portulak",
    "rose",
    "rosen",
    "schale",
    "stiel",
    "stiele",
    "topf",
}

STARTER_RECIPES = [
    {
        "title": "Tomaten-Mozzarella-Salat",
        "servings": 2,
        "notes": "Schnell, frisch und gut als leichtes Abendessen.",
        "ingredients": [
            {"text": "Tomaten", "quantity": "4", "unit": "Stueck", "category": "frisch"},
            {"text": "Mozzarella", "quantity": "2", "unit": "Kugeln", "category": "kuehlung"},
            {"text": "Basilikum", "quantity": "", "unit": "", "category": "frisch"},
            {"text": "Olivenoel", "quantity": "", "unit": "", "category": "vorrat"},
        ],
    },
    {
        "title": "Haehnchen-Gemuese-Pfanne",
        "servings": 2,
        "notes": "Solide Alltagspfanne, passt zu Reis oder Nudeln.",
        "ingredients": [
            {"text": "Haehnchenbrust", "quantity": "400", "unit": "g", "category": "kuehlung"},
            {"text": "Paprika", "quantity": "2", "unit": "Stueck", "category": "frisch"},
            {"text": "Zucchini", "quantity": "1", "unit": "Stueck", "category": "frisch"},
            {"text": "Reis", "quantity": "150", "unit": "g", "category": "vorrat"},
        ],
    },
    {
        "title": "Nudeln mit Tomatensauce",
        "servings": 2,
        "notes": "Einfacher Standard fuer stressige Tage.",
        "ingredients": [
            {"text": "Nudeln", "quantity": "250", "unit": "g", "category": "vorrat"},
            {"text": "Tomaten", "quantity": "1", "unit": "Dose", "category": "vorrat"},
            {"text": "Zwiebel", "quantity": "1", "unit": "Stueck", "category": "frisch"},
            {"text": "Parmesan", "quantity": "", "unit": "", "category": "kuehlung"},
        ],
    },
    {
        "title": "Joghurt-Obst-Bowl",
        "servings": 1,
        "notes": "Fruehstueck oder leichter Snack.",
        "ingredients": [
            {"text": "Joghurt", "quantity": "250", "unit": "g", "category": "kuehlung"},
            {"text": "Aepfel", "quantity": "1", "unit": "Stueck", "category": "frisch"},
            {"text": "Haferflocken", "quantity": "40", "unit": "g", "category": "vorrat"},
            {"text": "Nuesse", "quantity": "", "unit": "", "category": "vorrat"},
        ],
    },
    {
        "title": "Kartoffel-Gemuese-Blech",
        "servings": 2,
        "notes": "Wenig Aufwand, gut vorzubereiten.",
        "ingredients": [
            {"text": "Kartoffeln", "quantity": "600", "unit": "g", "category": "frisch"},
            {"text": "Zwiebeln", "quantity": "2", "unit": "Stueck", "category": "frisch"},
            {"text": "Paprika", "quantity": "2", "unit": "Stueck", "category": "frisch"},
            {"text": "Kraeuterquark", "quantity": "1", "unit": "Becher", "category": "kuehlung"},
        ],
    },
    {
        "title": "Schneller Romana-Salat",
        "servings": 2,
        "notes": "Frisch, einfach, gut als Beilage.",
        "ingredients": [
            {"text": "Romana Salatherzen", "quantity": "2", "unit": "Stueck", "category": "frisch"},
            {"text": "Tomaten", "quantity": "3", "unit": "Stueck", "category": "frisch"},
            {"text": "Gurke", "quantity": "1", "unit": "Stueck", "category": "frisch"},
            {"text": "Feta", "quantity": "1", "unit": "Packung", "category": "kuehlung"},
        ],
    },
]

def normalize_shopping_category(value: str | None) -> str:
    category = str(value or "sonstiges").strip().lower()
    return category if category in SHOPPING_CATEGORIES else "sonstiges"

def shopping_rubric_for_category(category: str | None) -> str:
    normalized = normalize_shopping_category(category)
    if normalized in {"frisch", "kuehlung", "vorrat", "getraenke"}:
        return "lebensmittel"
    if normalized in {"drogerie", "haushalt"}:
        return "haushalt"
    if normalized == "apotheke":
        return "gesundheit"
    if normalized == "baumarkt":
        return "hobby"
    return "sonstiges"

def normalize_shopping_rubric(value: str | None, category: str | None = None) -> str:
    rubric = str(value or "").strip().lower()
    if rubric in SHOPPING_RUBRICS:
        return rubric
    return shopping_rubric_for_category(category)

def parse_shopping_cost(value) -> int:
    clean = str(value or "").strip().replace("€", "").replace(" ", "").replace(",", ".")
    if not clean:
        return 0
    try:
        amount = Decimal(clean).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    except (InvalidOperation, ValueError):
        raise ValueError("Geplante Kosten sind ungueltig")
    if amount < 0 or amount > Decimal("9999999.99"):
        raise ValueError("Geplante Kosten sind ungueltig")
    return int(amount * 100)

def clean_quantity_unit(quantity, unit) -> tuple[str, str]:
    clean_quantity = str(quantity or "").strip()
    clean_unit = str(unit or "").strip()
    if not clean_quantity:
        return "", ""
    if re.search(r"[A-Za-zÃ„Ã–ÃœÃ¤Ã¶Ã¼ÃŸ]", clean_quantity):
        return "", ""
    return clean_quantity, clean_unit

def shopping_item_to_dict(row) -> dict:
    data = dict(row)
    data["done"] = bool(data.get("done"))
    return data

def recipe_to_dict(row) -> dict:
    data = dict(row)
    data["servings"] = int(data.get("servings") or 1)
    return data

def ingredient_to_dict(row) -> dict:
    return dict(row)

def guess_category(text: str) -> str:
    lowered = text.lower()
    if any(word in lowered for word in NON_RECIPE_KEYWORDS):
        return "sonstiges"
    if any(word in lowered for word in ["hÃ¤hnchen", "haehnchen", "fleisch", "fisch", "kÃ¤se", "kaese", "eis", "pizza", "mozzarella"]):
        return "kuehlung"
    if any(word in lowered for word in ["fix", "nudeln", "reis", "kaffee", "kapseln", "Ã¶l", "oel"]):
        return "vorrat"
    if any(word in lowered for word in ["avocado", "wassermelone", "tomate", "gurke", "kartoffel", "zwiebel", "paprika", "zucchini"]):
        return "frisch"
    for needle, category in RECIPE_CATEGORY_HINTS.items():
        if needle in lowered:
            return category
    return "sonstiges"

def normalize_suggested_category(text: str, category: str | None) -> str:
    guessed = guess_category(text)
    if guessed != "sonstiges":
        return guessed
    return normalize_shopping_category(category)

def has_non_recipe_keyword(text: str) -> bool:
    lowered = str(text or "").lower()
    return any(word in lowered for word in NON_RECIPE_KEYWORDS)

def is_recipe_food(text: str, category: str | None = None) -> bool:
    if has_non_recipe_keyword(text):
        return False
    return normalize_suggested_category(text, category) in {"frisch", "kuehlung", "vorrat"}

def load_shopping_items(include_done: bool = True) -> list[dict]:
    sql = """
        SELECT id, text, quantity, unit, category, rubric, store, planned_cost_cents,
               source_type, source_label, done, sort_order, created_at, updated_at
        FROM shopping_items
    """
    params = []
    if not include_done:
        sql += " WHERE done = 0"
    sql += """
        ORDER BY done ASC,
          CASE category
            WHEN 'frisch' THEN 1
            WHEN 'kuehlung' THEN 2
            WHEN 'vorrat' THEN 3
            WHEN 'getraenke' THEN 4
            WHEN 'drogerie' THEN 5
            WHEN 'haushalt' THEN 6
            WHEN 'apotheke' THEN 7
            WHEN 'baumarkt' THEN 8
            ELSE 9
          END,
          sort_order ASC,
          id ASC
    """
    with get_db_conn() as conn:
        rows = conn.execute(sql, params).fetchall()
    return [shopping_item_to_dict(row) for row in rows]

def create_shopping_item(payload: dict) -> int:
    text = str(payload.get("text") or "").strip()
    if not text:
        raise ValueError("Artikel fehlt")
    quantity, unit = clean_quantity_unit(payload.get("quantity"), payload.get("unit"))
    category = normalize_shopping_category(payload.get("category") or guess_category(text))
    rubric = normalize_shopping_rubric(payload.get("rubric"), category)
    store = re.sub(r"\s+", " ", str(payload.get("store") or "")).strip()[:120]
    planned_cost_cents = parse_shopping_cost(payload.get("planned_cost"))
    source_type = str(payload.get("source_type") or "free").strip()[:30]
    source_label = str(payload.get("source_label") or "").strip()
    now = datetime.now().isoformat(timespec="seconds")

    with get_db_conn() as conn:
        cur = conn.execute(
            """
            INSERT INTO shopping_items(
              text, quantity, unit, category, rubric, store, planned_cost_cents,
              source_type, source_label, done, sort_order, created_at, updated_at
            )
            VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?, 0, 0, ?, ?)
            """,
            (text, quantity, unit, category, rubric, store, planned_cost_cents, source_type, source_label, now, now),
        )
        return int(cur.lastrowid)

def update_shopping_item(item_id: int, payload: dict) -> bool:
    allowed = {"text", "quantity", "unit", "category", "rubric", "store", "planned_cost", "done"}
    updates = {}
    for key in allowed:
        if key in payload:
            updates[key] = payload[key]
    if not updates:
        return True
    if "text" in updates:
        updates["text"] = str(updates["text"] or "").strip()
        if not updates["text"]:
            raise ValueError("Artikel fehlt")
    if "quantity" in updates or "unit" in updates:
        current_quantity = updates.get("quantity", "")
        current_unit = updates.get("unit", "")
        updates["quantity"], updates["unit"] = clean_quantity_unit(current_quantity, current_unit)
    if "category" in updates:
        updates["category"] = normalize_shopping_category(updates["category"])
    if "rubric" in updates:
        updates["rubric"] = normalize_shopping_rubric(updates["rubric"], updates.get("category"))
    if "store" in updates:
        updates["store"] = re.sub(r"\s+", " ", str(updates["store"] or "")).strip()[:120]
    if "planned_cost" in updates:
        updates["planned_cost_cents"] = parse_shopping_cost(updates.pop("planned_cost"))
    if "done" in updates:
        updates["done"] = 1 if updates["done"] else 0
    updates["updated_at"] = datetime.now().isoformat(timespec="seconds")
    assignments = ", ".join(f"{key} = ?" for key in updates.keys())
    values = list(updates.values()) + [item_id]
    with get_db_conn() as conn:
        cur = conn.execute(f"UPDATE shopping_items SET {assignments} WHERE id = ?", values)
        return cur.rowcount > 0

def delete_shopping_item(item_id: int) -> bool:
    with get_db_conn() as conn:
        cur = conn.execute("DELETE FROM shopping_items WHERE id = ?", (item_id,))
        return cur.rowcount > 0

def delete_done_shopping_items() -> int:
    with get_db_conn() as conn:
        cur = conn.execute("DELETE FROM shopping_items WHERE done = 1")
        return cur.rowcount


# ----------------------------
# Household book
# ----------------------------
HOUSEHOLD_ENTRY_TYPES = {"income", "expense"}
HOUSEHOLD_ACCOUNT_TYPES = {"checking", "cash", "savings", "credit", "other"}
HOUSEHOLD_CATEGORIES = {
    "salary",
    "housing",
    "groceries",
    "mobility",
    "leisure",
    "health",
    "household",
    "contracts",
    "other",
}


def parse_household_amount(value) -> int:
    raw = str(value if value is not None else "").strip().replace(",", ".")
    try:
        amount = Decimal(raw).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    except (InvalidOperation, ValueError):
        raise ValueError("Bitte einen gueltigen Betrag eingeben")
    if amount <= 0:
        raise ValueError("Der Betrag muss groesser als null sein")
    if amount > Decimal("9999999.99"):
        raise ValueError("Der Betrag ist zu gross")
    return int(amount * 100)


def parse_household_signed_amount(value) -> int:
    raw = str(value if value is not None else "0").strip().replace(",", ".")
    if not raw:
        return 0
    try:
        amount = Decimal(raw).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    except (InvalidOperation, ValueError):
        raise ValueError("Bitte einen gueltigen Anfangsbestand eingeben")
    if abs(amount) > Decimal("9999999.99"):
        raise ValueError("Der Anfangsbestand ist zu gross")
    return int(amount * 100)


def normalize_household_account(payload: dict, current: dict | None = None) -> dict:
    current = current or {}
    name = re.sub(r"\s+", " ", str(payload.get("name", current.get("name", "")) or "")).strip()[:80]
    if not name:
        raise ValueError("Kontoname fehlt")
    account_type = str(payload.get("type", current.get("type", "other")) or "other").strip().lower()
    if account_type not in HOUSEHOLD_ACCOUNT_TYPES:
        raise ValueError("Unbekannter Kontotyp")
    opening_value = payload.get("opening_balance", Decimal(int(current.get("opening_balance_cents", 0))) / 100)
    return {
        "name": name,
        "type": account_type,
        "opening_balance_cents": parse_household_signed_amount(opening_value),
        "active": 1 if payload.get("active", current.get("active", True)) else 0,
    }


def household_account_to_dict(row) -> dict:
    data = {
        "id": int(row["id"]),
        "name": row["name"],
        "type": row["account_type"],
        "opening_balance_cents": int(row["opening_balance_cents"]),
        "active": bool(row["active"]),
        "sort_order": int(row["sort_order"]),
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
    }
    if "balance_cents" in row.keys():
        data["balance_cents"] = int(row["balance_cents"])
    return data


def load_household_accounts(active_only: bool = False) -> list[dict]:
    where = "WHERE a.active = 1" if active_only else ""
    with get_db_conn() as conn:
        rows = conn.execute(
            f"""
            SELECT a.id, a.name, a.account_type, a.opening_balance_cents, a.active,
                   a.sort_order, a.created_at, a.updated_at,
                   a.opening_balance_cents + COALESCE(SUM(
                     CASE e.entry_type WHEN 'income' THEN e.amount_cents ELSE -e.amount_cents END
                   ), 0) AS balance_cents
            FROM household_accounts a
            LEFT JOIN household_entries e ON e.account_id = a.id
            {where}
            GROUP BY a.id
            ORDER BY a.active DESC, a.sort_order ASC, a.name COLLATE NOCASE ASC, a.id ASC
            """
        ).fetchall()
    return [household_account_to_dict(row) for row in rows]


def create_household_account(payload: dict) -> dict:
    account = normalize_household_account(payload)
    now = datetime.now().isoformat(timespec="seconds")
    with get_db_conn() as conn:
        duplicate = conn.execute(
            "SELECT 1 FROM household_accounts WHERE name = ? COLLATE NOCASE",
            (account["name"],),
        ).fetchone()
        if duplicate:
            raise ValueError("Ein Konto mit diesem Namen gibt es bereits")
        sort_order = int(conn.execute("SELECT COALESCE(MAX(sort_order), -1) + 1 AS value FROM household_accounts").fetchone()["value"])
        cursor = conn.execute(
            """
            INSERT INTO household_accounts(name, account_type, opening_balance_cents, active, sort_order, created_at, updated_at)
            VALUES(?, ?, ?, ?, ?, ?, ?)
            """,
            (account["name"], account["type"], account["opening_balance_cents"], account["active"], sort_order, now, now),
        )
        account_id = int(cursor.lastrowid)
    return next(item for item in load_household_accounts() if item["id"] == account_id)


def update_household_account(account_id: int, payload: dict) -> dict | None:
    with get_db_conn() as conn:
        row = conn.execute(
            "SELECT id, name, account_type, opening_balance_cents, active, sort_order, created_at, updated_at FROM household_accounts WHERE id = ?",
            (account_id,),
        ).fetchone()
    if not row:
        return None
    current = household_account_to_dict(row)
    account = normalize_household_account(payload, current)
    now = datetime.now().isoformat(timespec="seconds")
    with get_db_conn() as conn:
        duplicate = conn.execute(
            "SELECT 1 FROM household_accounts WHERE name = ? COLLATE NOCASE AND id != ?",
            (account["name"], account_id),
        ).fetchone()
        if duplicate:
            raise ValueError("Ein Konto mit diesem Namen gibt es bereits")
        conn.execute(
            """
            UPDATE household_accounts
            SET name = ?, account_type = ?, opening_balance_cents = ?, active = ?, updated_at = ?
            WHERE id = ?
            """,
            (account["name"], account["type"], account["opening_balance_cents"], account["active"], now, account_id),
        )
    return next(item for item in load_household_accounts() if item["id"] == account_id)


def resolve_household_account_id(value=None) -> int:
    try:
        account_id = int(value) if value not in (None, "") else 0
    except (TypeError, ValueError):
        raise ValueError("Ungueltiges Konto")
    with get_db_conn() as conn:
        if account_id:
            row = conn.execute("SELECT id FROM household_accounts WHERE id = ? AND active = 1", (account_id,)).fetchone()
        else:
            row = conn.execute("SELECT id FROM household_accounts WHERE active = 1 ORDER BY sort_order ASC, id ASC LIMIT 1").fetchone()
    if not row:
        raise ValueError("Bitte zuerst ein aktives Konto anlegen")
    return int(row["id"])


def materialize_household_recurring_month(month: str | None = None) -> int:
    clean_month = normalize_household_month(month)
    month_start = date.fromisoformat(f"{clean_month}-01")
    month_end = date(month_start.year, month_start.month, monthrange(month_start.year, month_start.month)[1])
    created = 0
    now = datetime.now().isoformat(timespec="seconds")
    with get_db_conn() as conn:
        rules = conn.execute(
            """
            SELECT id, entry_type, amount_cents, day_of_month, category, description,
                   account_id, starts_on, ends_on, frequency, interval_days
            FROM household_recurring_entries
            WHERE active = 1
              AND starts_on <= ?
              AND (ends_on IS NULL OR ends_on = '' OR ends_on >= ?)
            ORDER BY id ASC
            """,
            (month_end.isoformat(), month_start.isoformat()),
        ).fetchall()
        for rule in rules:
            starts_on = date.fromisoformat(rule["starts_on"])
            ends_on = date.fromisoformat(rule["ends_on"]) if rule["ends_on"] else None
            if rule["frequency"] == "every_n_days":
                interval_days = max(1, int(rule["interval_days"] or 1))
                offset = max(0, (month_start - starts_on).days)
                steps = (offset + interval_days - 1) // interval_days
                first_date = starts_on + timedelta(days=steps * interval_days)
                booked_dates = []
                cursor_date = first_date
                while cursor_date <= month_end:
                    booked_dates.append(cursor_date)
                    cursor_date += timedelta(days=interval_days)
            else:
                booked_day = min(int(rule["day_of_month"]), month_end.day)
                booked_dates = [date(month_start.year, month_start.month, booked_day)]

            for booked_on in booked_dates:
                if booked_on < starts_on or (ends_on and booked_on > ends_on):
                    continue
                existing = conn.execute(
                    """
                    SELECT id, recurring_entry_id
                    FROM household_entries
                    WHERE booked_on = ? AND account_id = ? AND entry_type = ? AND amount_cents = ?
                      AND lower(trim(description)) = lower(trim(?))
                    ORDER BY id ASC LIMIT 1
                    """,
                    (
                        booked_on.isoformat(), rule["account_id"], rule["entry_type"],
                        rule["amount_cents"], rule["description"],
                    ),
                ).fetchone()
                if existing:
                    if existing["recurring_entry_id"] is None:
                        conn.execute(
                            "UPDATE household_entries SET recurring_entry_id = ?, updated_at = ? WHERE id = ?",
                            (rule["id"], now, existing["id"]),
                        )
                    continue

                conn.execute(
                    """
                    INSERT INTO household_entries(
                      entry_type, amount_cents, booked_on, category, description, account_id,
                      recurring_entry_id, created_at, updated_at
                    ) VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        rule["entry_type"], rule["amount_cents"], booked_on.isoformat(),
                        rule["category"], rule["description"], rule["account_id"],
                        rule["id"], now, now,
                    ),
                )
                created += 1
    return created


def create_household_recurring_entry(payload: dict) -> dict:
    entry = normalize_household_entry(payload)
    frequency = str(payload.get("frequency") or "monthly").strip().lower()
    if frequency not in {"monthly", "every_n_days"}:
        raise ValueError("Unbekannter Turnus")
    try:
        day_of_month = int(payload.get("day_of_month") or 1)
        interval_days = int(payload.get("interval_days") or (1 if frequency == "every_n_days" else 0))
    except (TypeError, ValueError):
        raise ValueError("Ungueltiger Turnus")
    if not 1 <= day_of_month <= 31:
        raise ValueError("Der Buchungstag muss zwischen 1 und 31 liegen")
    if frequency == "every_n_days" and not 1 <= interval_days <= 366:
        raise ValueError("Das Tagesintervall muss zwischen 1 und 366 liegen")
    starts_on = str(payload.get("starts_on") or date.today().replace(day=1).isoformat()).strip()
    try:
        date.fromisoformat(starts_on)
    except ValueError:
        raise ValueError("Ungueltiger Startmonat")
    account_id = resolve_household_account_id(payload.get("account_id"))
    now = datetime.now().isoformat(timespec="seconds")
    with get_db_conn() as conn:
        duplicate = conn.execute(
            """
            SELECT id FROM household_recurring_entries
            WHERE active = 1 AND account_id = ? AND entry_type = ? AND amount_cents = ?
              AND frequency = ? AND interval_days = ? AND day_of_month = ?
              AND lower(trim(description)) = lower(trim(?))
            LIMIT 1
            """,
            (
                account_id, entry["type"], entry["amount_cents"], frequency,
                interval_days, day_of_month, entry["description"],
            ),
        ).fetchone()
        if duplicate:
            rule_id = int(duplicate["id"])
        else:
            cursor = conn.execute(
                """
                INSERT INTO household_recurring_entries(
                  entry_type, amount_cents, day_of_month, category, description, account_id,
                  starts_on, ends_on, active, frequency, interval_days, created_at, updated_at
                ) VALUES(?, ?, ?, ?, ?, ?, ?, NULL, 1, ?, ?, ?, ?)
                """,
                (
                    entry["type"], entry["amount_cents"], day_of_month, entry["category"],
                    entry["description"], account_id, starts_on, frequency, interval_days, now, now,
                ),
            )
            rule_id = int(cursor.lastrowid)
    materialize_household_recurring_month(starts_on[:7])
    return {
        "id": rule_id, "starts_on": starts_on, "day_of_month": day_of_month,
        "frequency": frequency, "interval_days": interval_days,
    }


def load_household_recurring_entries(active_only: bool = True) -> list[dict]:
    where = "WHERE r.active = 1" if active_only else ""
    with get_db_conn() as conn:
        rows = conn.execute(
            f"""
            SELECT r.id, r.entry_type, r.amount_cents, r.day_of_month, r.category,
                   r.description, r.account_id, a.name AS account_name, r.starts_on,
                   r.ends_on, r.active, r.frequency, r.interval_days
            FROM household_recurring_entries r
            JOIN household_accounts a ON a.id = r.account_id
            {where}
            ORDER BY r.active DESC, r.amount_cents DESC, r.id ASC
            """
        ).fetchall()
    return [
        {
            "id": int(row["id"]),
            "type": row["entry_type"],
            "amount_cents": int(row["amount_cents"]),
            "day_of_month": int(row["day_of_month"]),
            "category": row["category"],
            "description": row["description"],
            "account_id": int(row["account_id"]),
            "account_name": row["account_name"],
            "starts_on": row["starts_on"],
            "ends_on": row["ends_on"],
            "active": bool(row["active"]),
            "frequency": row["frequency"],
            "interval_days": int(row["interval_days"] or 0),
        }
        for row in rows
    ]


def normalize_household_entry(payload: dict) -> dict:
    entry_type = str(payload.get("type") or "").strip().lower()
    if entry_type not in HOUSEHOLD_ENTRY_TYPES:
        raise ValueError("Einnahme oder Ausgabe fehlt")

    booked_on = str(payload.get("booked_on") or "").strip()
    try:
        date.fromisoformat(booked_on)
    except ValueError:
        raise ValueError("Bitte ein gueltiges Datum waehlen")

    category = str(payload.get("category") or "other").strip().lower()
    if category not in HOUSEHOLD_CATEGORIES:
        raise ValueError("Unbekannte Kategorie")

    description = re.sub(r"\s+", " ", str(payload.get("description") or "")).strip()
    if not description:
        raise ValueError("Eine Beschreibung fehlt")

    return {
        "type": entry_type,
        "amount_cents": parse_household_amount(payload.get("amount")),
        "booked_on": booked_on,
        "category": category,
        "description": description[:180],
    }


def household_entry_to_dict(row) -> dict:
    return {
        "id": int(row["id"]),
        "type": row["entry_type"],
        "amount_cents": int(row["amount_cents"]),
        "booked_on": row["booked_on"],
        "category": row["category"],
        "description": row["description"],
        "account_id": int(row["account_id"]),
        "account_name": row["account_name"] if "account_name" in row.keys() else "",
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
    }


def normalize_household_month(value: str | None) -> str:
    month = str(value or date.today().strftime("%Y-%m")).strip()
    if not re.fullmatch(r"\d{4}-\d{2}", month):
        raise ValueError("Ungueltiger Monat")
    try:
        date.fromisoformat(f"{month}-01")
    except ValueError:
        raise ValueError("Ungueltiger Monat")
    return month


def load_household_month(month: str | None = None, account_id=None) -> dict:
    clean_month = normalize_household_month(month)
    materialize_household_recurring_month(clean_month)
    clean_account_id = None
    if account_id not in (None, ""):
        try:
            clean_account_id = int(account_id)
        except (TypeError, ValueError):
            raise ValueError("Ungueltiges Konto")
        if clean_account_id <= 0:
            raise ValueError("Ungueltiges Konto")
    with get_db_conn() as conn:
        if clean_account_id and not conn.execute("SELECT 1 FROM household_accounts WHERE id = ?", (clean_account_id,)).fetchone():
            raise ValueError("Konto nicht gefunden")
        rows = conn.execute(
            """
            SELECT e.id, e.entry_type, e.amount_cents, e.booked_on, e.category, e.description,
                   e.account_id, a.name AS account_name, e.created_at, e.updated_at
            FROM household_entries e
            JOIN household_accounts a ON a.id = e.account_id
            WHERE substr(e.booked_on, 1, 7) = ? AND (? IS NULL OR e.account_id = ?)
            ORDER BY e.booked_on DESC, e.id DESC
            """,
            (clean_month, clean_account_id, clean_account_id),
        ).fetchall()
    entries = [household_entry_to_dict(row) for row in rows]
    income_cents = sum(entry["amount_cents"] for entry in entries if entry["type"] == "income")
    expense_cents = sum(entry["amount_cents"] for entry in entries if entry["type"] == "expense")
    return {
        "month": clean_month,
        "entries": entries,
        "summary": {
            "income_cents": income_cents,
            "expense_cents": expense_cents,
            "balance_cents": income_cents - expense_cents,
        },
    }


def create_household_entry(payload: dict) -> dict:
    entry = normalize_household_entry(payload)
    account_id = resolve_household_account_id(payload.get("account_id"))
    now = datetime.now().isoformat(timespec="seconds")
    with get_db_conn() as conn:
        cursor = conn.execute(
            """
            INSERT INTO household_entries(
              entry_type, amount_cents, booked_on, category, description, account_id, created_at, updated_at
            ) VALUES(?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                entry["type"], entry["amount_cents"], entry["booked_on"],
                entry["category"], entry["description"], account_id, now, now,
            ),
        )
        entry_id = int(cursor.lastrowid)
        row = conn.execute(
            """
            SELECT e.id, e.entry_type, e.amount_cents, e.booked_on, e.category, e.description,
                   e.account_id, a.name AS account_name, e.created_at, e.updated_at
            FROM household_entries e JOIN household_accounts a ON a.id = e.account_id WHERE e.id = ?
            """,
            (entry_id,),
        ).fetchone()
    return household_entry_to_dict(row)


def update_household_entry(entry_id: int, payload: dict) -> dict | None:
    with get_db_conn() as conn:
        current = conn.execute(
            """
            SELECT e.id, e.entry_type, e.amount_cents, e.booked_on, e.category, e.description,
                   e.account_id, a.name AS account_name, e.created_at, e.updated_at
            FROM household_entries e JOIN household_accounts a ON a.id = e.account_id WHERE e.id = ?
            """,
            (entry_id,),
        ).fetchone()
    if not current:
        return None

    current_data = household_entry_to_dict(current)
    merged = {
        "type": payload.get("type", current_data["type"]),
        "amount": payload.get("amount", Decimal(current_data["amount_cents"]) / 100),
        "booked_on": payload.get("booked_on", current_data["booked_on"]),
        "category": payload.get("category", current_data["category"]),
        "description": payload.get("description", current_data["description"]),
        "account_id": payload.get("account_id", current_data["account_id"]),
    }
    entry = normalize_household_entry(merged)
    account_id = resolve_household_account_id(merged.get("account_id"))
    now = datetime.now().isoformat(timespec="seconds")
    with get_db_conn() as conn:
        conn.execute(
            """
            UPDATE household_entries
            SET entry_type = ?, amount_cents = ?, booked_on = ?, category = ?, description = ?, account_id = ?, updated_at = ?
            WHERE id = ?
            """,
            (
                entry["type"], entry["amount_cents"], entry["booked_on"], entry["category"],
                entry["description"], account_id, now, entry_id,
            ),
        )
        row = conn.execute(
            """
            SELECT e.id, e.entry_type, e.amount_cents, e.booked_on, e.category, e.description,
                   e.account_id, a.name AS account_name, e.created_at, e.updated_at
            FROM household_entries e JOIN household_accounts a ON a.id = e.account_id WHERE e.id = ?
            """,
            (entry_id,),
        ).fetchone()
    return household_entry_to_dict(row)


def delete_household_entry(entry_id: int) -> bool:
    with get_db_conn() as conn:
        cursor = conn.execute("DELETE FROM household_entries WHERE id = ?", (entry_id,))
        return cursor.rowcount > 0

def load_recipes() -> list[dict]:
    with get_db_conn() as conn:
        recipes = conn.execute(
            """
            SELECT id, title, servings, notes, created_at, updated_at
            FROM recipes
            ORDER BY title COLLATE NOCASE ASC, id ASC
            """
        ).fetchall()
        ingredients = conn.execute(
            """
            SELECT id, recipe_id, text, quantity, unit, category, sort_order
            FROM recipe_ingredients
            ORDER BY sort_order ASC, id ASC
            """
        ).fetchall()
    grouped: dict[int, list[dict]] = {}
    for row in ingredients:
        item = ingredient_to_dict(row)
        grouped.setdefault(int(item["recipe_id"]), []).append(item)
    result = []
    for row in recipes:
        recipe = recipe_to_dict(row)
        recipe["ingredients"] = grouped.get(int(recipe["id"]), [])
        result.append(recipe)
    return result

def recipe_match_tokens(text: str) -> set[str]:
    normalized = (
        str(text or "")
        .lower()
        .replace("Ã¤", "ae")
        .replace("Ã¶", "oe")
        .replace("Ã¼", "ue")
        .replace("ÃŸ", "ss")
    )
    words = re.findall(r"[a-zA-Z]{4,}", normalized)
    stop = {"deutsche", "frische", "versch", "sorten", "packung", "stueck", "stÃ¼ck"}
    tokens = {word for word in words if word not in stop}
    for word in list(tokens):
        if "haehnchen" in word:
            tokens.add("haehnchen")
        if "tomaten" in word or "tomate" in word:
            tokens.add("tomaten")
        if "joghurt" in word:
            tokens.add("joghurt")
        if "salat" in word:
            tokens.add("salat")
        if "apfel" in word or "aepfel" in word:
            tokens.add("aepfel")
        if "kartoffel" in word:
            tokens.add("kartoffeln")
    return tokens

def suggest_known_recipes_for_items(items: list[dict], limit: int = 3) -> list[dict]:
    offered_tokens = set()
    for item in items:
        offered_tokens.update(recipe_match_tokens(item.get("text") or ""))
    if not offered_tokens:
        return []

    matches = []
    try:
        recipes = load_recipes()
    except sqlite3.Error:
        return []

    for recipe in recipes:
        ingredients = recipe.get("ingredients") or []
        ingredient_tokens = set()
        for ingredient in ingredients:
            ingredient_tokens.update(recipe_match_tokens(ingredient.get("text") or ""))
        score = len(offered_tokens & ingredient_tokens)
        if score <= 0:
            continue
        matches.append((score, recipe))

    result = []
    for _, recipe in sorted(matches, key=lambda item: item[0], reverse=True)[:limit]:
        result.append({
            "title": recipe["title"],
            "servings": recipe.get("servings") or 2,
            "notes": f"Passt zu Angeboten aus dem Prospekt. {recipe.get('notes') or ''}".strip(),
            "ingredients": [
                {
                    "text": ingredient["text"],
                    "quantity": ingredient.get("quantity") or "",
                    "unit": ingredient.get("unit") or "",
                    "category": normalize_suggested_category(ingredient["text"], ingredient.get("category")),
                }
                for ingredient in (recipe.get("ingredients") or [])
            ],
        })
    return result

def create_recipe(payload: dict) -> int:
    title = str(payload.get("title") or "").strip()
    if not title:
        raise ValueError("Rezeptname fehlt")
    try:
        servings = max(1, int(payload.get("servings") or 1))
    except (TypeError, ValueError):
        servings = 1
    notes = str(payload.get("notes") or "").strip()
    ingredients = payload.get("ingredients") or []
    if not isinstance(ingredients, list):
        raise ValueError("Zutaten muessen eine Liste sein")
    cleaned = []
    for idx, item in enumerate(ingredients):
        if not isinstance(item, dict):
            continue
        text = str(item.get("text") or "").strip()
        if not text:
            continue
        quantity, unit = clean_quantity_unit(item.get("quantity"), item.get("unit"))
        cleaned.append({
            "text": text,
            "quantity": quantity,
            "unit": unit,
            "category": normalize_shopping_category(item.get("category") or guess_category(text)),
            "sort_order": idx,
        })
    if not cleaned:
        raise ValueError("Mindestens eine Zutat ist sinnvoll")
    now = datetime.now().isoformat(timespec="seconds")

    with get_db_conn() as conn:
        cur = conn.execute(
            """
            INSERT INTO recipes(title, servings, notes, created_at, updated_at)
            VALUES(?, ?, ?, ?, ?)
            """,
            (title, servings, notes, now, now),
        )
        recipe_id = int(cur.lastrowid)
        for item in cleaned:
            conn.execute(
                """
                INSERT INTO recipe_ingredients(recipe_id, text, quantity, unit, category, sort_order)
                VALUES(?, ?, ?, ?, ?, ?)
                """,
                (
                    recipe_id,
                    item["text"],
                    item["quantity"],
                    item["unit"],
                    item["category"],
                    item["sort_order"],
                ),
            )
        return recipe_id

def insert_recipe(conn, payload: dict, now: str) -> int:
    title = str(payload.get("title") or "").strip()
    if not title:
        raise ValueError("Rezeptname fehlt")
    servings = max(1, int(payload.get("servings") or 1))
    notes = str(payload.get("notes") or "").strip()
    ingredients = payload.get("ingredients") or []
    cur = conn.execute(
        """
        INSERT INTO recipes(title, servings, notes, created_at, updated_at)
        VALUES(?, ?, ?, ?, ?)
        """,
        (title, servings, notes, now, now),
    )
    recipe_id = int(cur.lastrowid)
    for idx, item in enumerate(ingredients):
        text = str(item.get("text") or "").strip()
        if not text:
            continue
        quantity, unit = clean_quantity_unit(item.get("quantity"), item.get("unit"))
        conn.execute(
            """
            INSERT INTO recipe_ingredients(recipe_id, text, quantity, unit, category, sort_order)
            VALUES(?, ?, ?, ?, ?, ?)
            """,
            (
                recipe_id,
                text,
                quantity,
                unit,
                normalize_suggested_category(text, item.get("category")),
                idx,
            ),
        )
    return recipe_id

def delete_recipe(recipe_id: int) -> bool:
    with get_db_conn() as conn:
        cur = conn.execute("DELETE FROM recipes WHERE id = ?", (recipe_id,))
        return cur.rowcount > 0

def add_recipe_to_shopping(recipe_id: int, servings: int | None = None) -> int:
    with get_db_conn() as conn:
        recipe = conn.execute("SELECT id, title, servings FROM recipes WHERE id = ?", (recipe_id,)).fetchone()
        if not recipe:
            raise ValueError("Rezept nicht gefunden")
        ingredients = conn.execute(
            """
            SELECT text, quantity, unit, category
            FROM recipe_ingredients
            WHERE recipe_id = ?
            ORDER BY sort_order ASC, id ASC
            """,
            (recipe_id,),
        ).fetchall()
        target_servings = max(1, int(servings or recipe["servings"] or 1))
        factor = target_servings / max(1, int(recipe["servings"] or 1))
        now = datetime.now().isoformat(timespec="seconds")
        count = 0
        for item in ingredients:
            quantity = scale_quantity(item["quantity"], factor)
            conn.execute(
                """
                INSERT INTO shopping_items(
                  text, quantity, unit, category, source_type, source_label, done, sort_order, created_at, updated_at
                )
                VALUES(?, ?, ?, ?, 'recipe', ?, 0, 0, ?, ?)
                """,
                (
                    item["text"],
                    quantity,
                    item["unit"],
                    normalize_shopping_category(item["category"]),
                    recipe["title"],
                    now,
                    now,
                ),
            )
            count += 1
        return count

def scale_quantity(raw: str, factor: float) -> str:
    value = str(raw or "").strip().replace(",", ".")
    if not value:
        return ""
    try:
        number = float(value)
    except ValueError:
        return raw
    scaled = number * factor
    if scaled.is_integer():
        return str(int(scaled))
    return f"{scaled:.2f}".rstrip("0").rstrip(".").replace(".", ",")

def shopping_nutrition_hint(items: list[dict]) -> dict:
    open_items = [item for item in items if not item.get("done")]
    if not open_items:
        return {
            "tone": "calm",
            "title": "Liste leer",
            "text": "Aktuell ist nichts offen. Wenn Essen geplant ist, kannst du spaeter ein Rezept uebernehmen.",
        }
    categories = {item.get("category") for item in open_items}
    fresh_count = sum(1 for item in open_items if item.get("category") in {"frisch", "kuehlung"})
    if fresh_count == 0:
        return {
            "tone": "nudge",
            "title": "Frische fehlt noch",
            "text": "Vielleicht noch Obst, Gemuese, Salat oder etwas aus der Kuehlung einplanen.",
        }
    if len(categories) <= 2 and len(open_items) >= 5:
        return {
            "tone": "nudge",
            "title": "Einseitige Liste",
            "text": "Die Liste ist noch recht einseitig. Ein frischer oder einfacher Vorratsbaustein koennte guttun.",
        }
    return {
        "tone": "good",
        "title": "Sieht ausgewogen aus",
        "text": "Frische und Alltagssachen sind im Blick. Kein strenges Tracking, nur ein guter Einkaufsimpuls.",
    }

def normalize_prospect_url(url: str) -> str:
    clean_url = str(url or "").strip()
    if clean_url.startswith("chrome-extension://"):
        match = re.search(r"https?://.+", clean_url)
        clean_url = match.group(0) if match else clean_url
    return clean_url

def extract_pdf_text(content: bytes) -> str:
    try:
        from pypdf import PdfReader
    except Exception as e:
        raise ValueError("PDF-Unterstuetzung fehlt. Bitte Abhaengigkeiten installieren: pip install -r requirements.txt") from e
    try:
        reader = PdfReader(io.BytesIO(content))
        parts = []
        for page in reader.pages[:12]:
            parts.append(page.extract_text() or "")
        text = "\n".join(parts)
    except Exception as e:
        raise ValueError(f"PDF konnte nicht gelesen werden: {type(e).__name__}") from e
    text = re.sub(r"\s+", " ", text).strip()
    text = re.sub(r"\b(?:json|animation)://\S+", " ", text)
    text = re.sub(r"\s+", " ", text).strip()
    return text[:16000]

def fetch_prospect_text(url: str) -> str:
    clean_url = normalize_prospect_url(url)
    if not clean_url:
        return ""
    if not clean_url.startswith(("http://", "https://")):
        raise ValueError("Prospekt-Link muss mit http:// oder https:// beginnen")
    try:
        r = requests.get(
            clean_url,
            timeout=10,
            headers={"User-Agent": "HOMARA/0.1 personal shopping assistant"},
        )
        r.raise_for_status()
    except requests.exceptions.RequestException as e:
        raise ValueError(f"Prospekt konnte nicht gelesen werden: {type(e).__name__}")
    content_type = (r.headers.get("content-type") or "").lower()
    if clean_url.lower().split("?")[0].endswith(".pdf") or "application/pdf" in content_type:
        return extract_pdf_text(r.content)
    text = r.text[:180000]
    text = re.sub(r"(?is)<script.*?</script>|<style.*?</style>|<noscript.*?</noscript>", " ", text)
    text = re.sub(r"(?s)<[^>]+>", " ", text)
    text = html.unescape(text)
    text = re.sub(r"\s+", " ", text).strip()
    return text[:12000]

def prospect_text_quality(text: str) -> bool:
    sample = str(text or "")
    if len(sample) < 800:
        return False
    price_hits = len(re.findall(r"(?:\d+[,.]\d{2}\s*â‚¬|â‚¬\s*\d+[,.]\d{2}|\d+[,.]\d{2})", sample))
    offer_words = len(re.findall(r"\b(?:angebot|angebote|prospekt|kaufland|rewe|edeka|aldi|lidl|netto|penny|gÃ¼ltig|gueltig|kg|g|packung|stÃ¼ck|stueck)\b", sample, flags=re.I))
    return price_hits >= 3 or offer_words >= 8

def fallback_prospect_suggestions(text: str) -> dict:
    product_patterns = [
        r"(K-PURLAND\s+HÃ¤hnchenbrustfilet[^0-9.]+)",
        r"(KNORR\s+Fix[^0-9.]+)",
        r"(BEN\s*&\s*JERRY'S\s+Eis[^0-9.]+)",
        r"(MEGGLE\s+Schnitt-\s*oder\s*HartkÃ¤se[^0-9.]+)",
        r"(NESCAFÃ‰\s+Dolce\s+Gusto\s+Kapseln[^0-9.]+)",
        r"(ORIGINAL\s+WAGNER\s+Steinofen-\s*Pizza[^0-9.]+)",
        r"(Avocado,\s*lose[^0-9.]+)",
        r"(Wassermelone,\s*lose[^0-9.]+)",
        r"(MÃœHLENHOF\s+Frische\s+HÃ¤hnchen-\s*Schenkel[^0-9.]+)",
        r"(ZOTT\s+Sahnejoghurt[^0-9.]+)",
        r"(BUKO\s+FrischkÃ¤se[^0-9.]+)",
        r"(STORCK\s+Toffifee[^0-9.]+)",
        r"(Wassermelone\*?\s+Kl\.\s*I[^0-9.]+)",
        r"(Deutsche\s+rote\s+Ã„pfel\*?[^0-9.]+)",
        r"(Deutsche\s+Radieschen\*?[^0-9.]+)",
        r"(Cocktail-Rispentomaten\*?[^0-9.]+)",
        r"(Deutsche\s+Romana\s+Salatherzen\*?[^0-9.]+)",
        r"(Deutsche\s+SÃ¼ÃŸkirschen\*?[^0-9.]+)",
    ]
    items = []
    seen = set()
    for pattern in product_patterns:
        for match in re.findall(pattern, text or "", flags=re.I):
            name = re.sub(r"\s+", " ", match).strip(" -.,")
            key = name.lower()
            if key in seen:
                continue
            seen.add(key)
            items.append({"text": name, "quantity": "", "unit": "", "category": guess_category(name)})

    if len(items) < 4:
        words = re.findall(r"[A-Za-zÃ„Ã–ÃœÃ¤Ã¶Ã¼ÃŸ][A-Za-zÃ„Ã–ÃœÃ¤Ã¶Ã¼ÃŸ\- ]{4,42}", text or "")
        skip = {"angebot", "angebote", "prospekt", "woche", "preis", "statt", "euro", "coupon", "kaufland"}
        for word in words:
            name = word.strip(" -").title()
            key = name.lower()
            if key in seen or key in skip or len(name) < 4:
                continue
            if any(bad in key for bad in ["penny", "titel", "preismarke", "apppreis", "animation", "gif", "logo", "mehr infos", "innenteil"]):
                continue
            seen.add(key)
            items.append({"text": name, "quantity": "", "unit": "", "category": guess_category(name)})
            if len(items) >= 8:
                break

    curated = []
    for item in items:
        text_value = item["text"]
        text_value = re.sub(r"\bversch\.\s*Sorten\b", "verschiedene Sorten", text_value, flags=re.I)
        text_value = re.sub(r"\bje\b.*$", "", text_value, flags=re.I).strip(" -.,")
        text_value = re.sub(r"\bHaltungsform\b.*$", "", text_value, flags=re.I).strip(" -.,")
        text_value = re.sub(r"\bVersch\b.*$", "", text_value, flags=re.I).strip(" -.,")
        text_value = re.sub(r"\bKl\.\s*I\b.*$", "", text_value, flags=re.I).strip(" -.,")
        text_value = re.sub(r"\bKl\b.*$", "", text_value, flags=re.I).strip(" -.,")
        text_value = text_value.replace("*", "").strip(" -.,")
        if not text_value:
            continue
        category = item["category"]
        if any(word in text_value.lower() for word in ["avocado", "wassermelone"]):
            category = "frisch"
        if any(word in text_value.lower() for word in ["hÃ¤hnchen", "kÃ¤se", "eis"]):
            category = "kuehlung"
        curated.append({"text": text_value, "quantity": "", "unit": "", "category": category})
        if len(curated) >= 8:
            break

    items = curated
    recipes = suggest_known_recipes_for_items(items)
    food_items = [item for item in items if is_recipe_food(item["text"], item.get("category"))]
    if not recipes and len(food_items) >= 3:
        recipes.append({
            "title": "Schnelle Prospekt-Idee",
            "servings": 2,
            "notes": "Ein einfacher Vorschlag aus den erkannten Angeboten.",
            "ingredients": food_items[:5],
        })
    return {
        "ok": True,
        "source": "fallback",
        "summary": "Ich konnte daraus einfache Einkaufsideen ableiten. Bitte kurz prÃ¼fen.",
        "shopping_items": items,
        "recipes": recipes,
    }

def llm_plan_prospect(prospect_text: str, source_url: str = "") -> dict:
    model = get_ollama_model()
    if not OLLAMA_URL or not model:
        return fallback_prospect_suggestions(prospect_text)

    system = (
        "Du bist HOMARA, ein persoenlicher Einkaufs- und Rezeptassistent.\n"
        "Aufgabe: Aus einem Supermarktprospekt alltagstaugliche Einkaufsvorschlaege und einfache Rezeptideen ableiten.\n"
        "Nutze ausschliesslich Produkte, die im Prospekttext konkret genannt werden.\n"
        "Erfinde keine Produkte, keine Mengen und keine Preise.\n"
        "Wenn keine konkreten Produkte erkennbar sind, gib leere Listen zurueck und erklaere kurz, dass der Prospekttext nicht ausreicht.\n"
        "Keine Warenwirtschaft, keine Preisverwaltung, keine medizinische Beratung.\n"
        "Achte sanft auf ausgewogene Ernaehrung: Frisches, einfache Gerichte, nicht belehrend.\n"
        "Antworte ausschliesslich als JSON-Objekt ohne Markdown.\n"
        "Schema:\n"
        "{\n"
        '  "summary": "kurzer deutscher Hinweis",\n'
        '  "shopping_items": [{"text":"Artikel","quantity":"","unit":"","category":"frisch|kuehlung|vorrat|getraenke|drogerie|haushalt|baumarkt|apotheke|sonstiges"}],\n'
        '  "recipes": [{"title":"Name","servings":2,"notes":"kurz","ingredients":[{"text":"Zutat","quantity":"","unit":"","category":"frisch|kuehlung|vorrat|sonstiges"}]}]\n'
        "}\n"
        "quantity nur setzen, wenn eine Zahl im Prospekt steht. unit nur setzen, wenn quantity gesetzt ist.\n"
        "Maximal 10 Einkaufsartikel und maximal 3 Rezepte."
    )
    payload = {"source_url": source_url, "prospect_text": prospect_text[:6000]}
    prompt = system + "\nINPUT(JSON):\n" + json.dumps(payload, ensure_ascii=False)

    try:
        r = requests.post(
            OLLAMA_URL,
            json={
                "model": model,
                "prompt": prompt,
                "stream": False,
                "options": ollama_options(0.25, 1200),
            },
            timeout=60,
        )
        r.raise_for_status()
        data = parse_llm_object(r.json().get("response") or "")
        return clean_prospect_suggestions(data)
    except Exception as e:
        log.warning("Prospect LLM failed (%s). Falling back.", type(e).__name__)
        return fallback_prospect_suggestions(prospect_text)

def parse_llm_object(text: str) -> dict:
    raw = (text or "").strip()
    if raw.startswith("```"):
        raw = raw.strip("`")
        if raw.lower().startswith("json"):
            raw = raw[4:].strip()
    start = raw.find("{")
    end = raw.rfind("}")
    if start >= 0 and end > start:
        raw = raw[start:end + 1]
    return json.loads(raw)

def clean_prospect_suggestions(data: dict) -> dict:
    if not isinstance(data, dict):
        raise ValueError("Keine Vorschlaege erkannt")
    items = []
    for item in (data.get("shopping_items") or [])[:10]:
        if not isinstance(item, dict):
            continue
        text = str(item.get("text") or "").strip()
        if not text:
            continue
        quantity, unit = clean_quantity_unit(item.get("quantity"), item.get("unit"))
        items.append({
            "text": text,
            "quantity": quantity,
            "unit": unit,
            "category": normalize_suggested_category(text, item.get("category")),
        })
    recipes = []
    for recipe in (data.get("recipes") or [])[:3]:
        if not isinstance(recipe, dict):
            continue
        title = str(recipe.get("title") or "").strip()
        if has_non_recipe_keyword(title):
            continue
        ingredients = []
        for ingredient in (recipe.get("ingredients") or [])[:12]:
            if not isinstance(ingredient, dict):
                continue
            text = str(ingredient.get("text") or "").strip()
            if not text:
                continue
            quantity, unit = clean_quantity_unit(ingredient.get("quantity"), ingredient.get("unit"))
            category = normalize_suggested_category(text, ingredient.get("category"))
            if not is_recipe_food(text, category):
                continue
            ingredients.append({
                "text": text,
                "quantity": quantity,
                "unit": unit,
                "category": category,
            })
        if title and len(ingredients) >= 2:
            recipes.append({
                "title": title,
                "servings": max(1, int(recipe.get("servings") or 2)),
                "notes": str(recipe.get("notes") or "").strip(),
                "ingredients": ingredients,
            })
    known_recipes = suggest_known_recipes_for_items(items)
    merged_recipes = []
    existing_titles = set()
    for recipe in known_recipes + recipes:
        title_key = recipe["title"].lower()
        if title_key in existing_titles:
            continue
        merged_recipes.append(recipe)
        existing_titles.add(title_key)
        if len(merged_recipes) >= 3:
            break
    recipes = merged_recipes
    return {
        "ok": True,
        "source": "ollama",
        "summary": str(data.get("summary") or "Vorschlaege aus dem Prospekt.").strip(),
        "shopping_items": items,
        "recipes": recipes,
    }

# ----------------------------
# Mantras
# ----------------------------
def load_mantra() -> str:
    mantras = load_json(MANTRAS_FILE, [])
    if not mantras:
        # Fallback
        mantras = [
            "Liebe und Freude flieÃŸen frei durch mein Leben",
            "Heute handle ich klar und ruhig",
            "Ich erschaffe Fokus und Ordnung",
            "Ich bleibe neugierig",
            "Ich bin prÃ¤sent",
        ]
    return random.choice(mantras)

# ----------------------------
# Weather (mini-cache)
# ----------------------------
_weather_cache = {"ts": 0, "data": None}
CACHE_SECONDS = 600
CITY = "Berlin,DE"
DWD_ALERTS_INDEX_URL = "https://opendata.dwd.de/weather/alerts/cap/COMMUNEUNION_DWD_STAT/"
DWD_DEFAULT_WARNING_AREAS = ("Berlin", "Berlin")
DWD_SEVERITY_RANK = {"Unknown": 0, "Minor": 1, "Moderate": 2, "Severe": 3, "Extreme": 4}
DWD_SEVERITY_LABELS = {
    "Minor": "Wetterhinweis",
    "Moderate": "Warnung",
    "Severe": "Unwetterwarnung",
    "Extreme": "Extreme Unwetterwarnung",
}


def get_openweather_key() -> str:
    # 1) ENV beats config
    k = os.environ.get("OPENWEATHER_API_KEY", "").strip()
    if k:
        return k
    # 2) config.json fallback
    return (load_config().get("openweather_key") or "").strip()

def get_dwd_warning_config() -> dict:
    cfg = load_config().get("dwd_warnings")
    if not isinstance(cfg, dict):
        cfg = {}
    enabled_raw = cfg.get("enabled", True)
    if isinstance(enabled_raw, bool):
        enabled = enabled_raw
    else:
        enabled = str(enabled_raw).strip().lower() not in {"0", "false", "no", "off", "nein"}
    areas = cfg.get("areas") or cfg.get("area_keywords") or list(DWD_DEFAULT_WARNING_AREAS)
    if isinstance(areas, str):
        areas = [areas]
    warncell_ids = cfg.get("warncell_ids") or cfg.get("warn_cells") or []
    if isinstance(warncell_ids, (str, int)):
        warncell_ids = [warncell_ids]
    try:
        timeout = float(cfg.get("timeout") or 8)
    except (TypeError, ValueError):
        timeout = 8.0
    try:
        latest_limit = int(cfg.get("latest_limit") or 5)
    except (TypeError, ValueError):
        latest_limit = 5
    return {
        "enabled": enabled,
        "index_url": str(cfg.get("index_url") or DWD_ALERTS_INDEX_URL).strip() or DWD_ALERTS_INDEX_URL,
        "areas": [str(item).strip() for item in areas if str(item).strip()],
        "warncell_ids": {str(item).strip() for item in warncell_ids if str(item).strip()},
        "timeout": timeout,
        "latest_limit": max(1, min(12, latest_limit)),
    }

def _dwd_norm(text: str) -> str:
    try:
        return normalize_german_search_text(text)
    except Exception:
        return re.sub(r"\s+", " ", str(text or "").lower()).strip()

def _cap_child_text(parent, tag: str) -> str:
    if parent is None:
        return ""
    child = parent.find(f"{{*}}{tag}")
    if child is None or child.text is None:
        return ""
    return child.text.strip()

def _cap_parse_time(value: str) -> datetime | None:
    value = str(value or "").strip()
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    tz_name = configured_timezone_name()
    if ZoneInfo is None:
        return parsed.astimezone()
    try:
        return parsed.astimezone(ZoneInfo(tz_name))
    except Exception:
        return parsed.astimezone()

def _weather_time_display(dt: datetime | None) -> str:
    if not isinstance(dt, datetime):
        return ""
    now, _tz_name = homara_now()
    if dt.date() == now.date():
        return f"heute {dt.strftime('%H:%M')} Uhr"
    if dt.date() == (now.date() + timedelta(days=1)):
        return f"morgen {dt.strftime('%H:%M')} Uhr"
    return f"{WEEKDAY_LABELS_DE[dt.weekday()]} {dt.strftime('%H:%M')} Uhr"

def _dwd_latest_urls(index_html: str, index_url: str, limit: int) -> list[str]:
    hrefs = re.findall(r'href=["\']([^"\']+)["\']', index_html or "", flags=re.IGNORECASE)
    latest = []
    for href in hrefs:
        if "LATEST" not in href.upper():
            continue
        full_url = urljoin(index_url, html.unescape(href))
        if full_url not in latest:
            latest.append(full_url)
    return latest[:limit]

def _dwd_xml_documents(raw: bytes) -> list[bytes]:
    if not raw:
        return []
    try:
        with zipfile.ZipFile(io.BytesIO(raw)) as zf:
            docs = []
            for name in zf.namelist():
                if name.lower().endswith(".xml"):
                    docs.append(zf.read(name))
            return docs
    except zipfile.BadZipFile:
        return [raw] if raw.lstrip().startswith(b"<") else []

def _dwd_area_matches(info, area_keywords: list[str], warncell_ids: set[str]) -> tuple[bool, str]:
    normalized_keywords = []
    for item in area_keywords:
        normalized = _dwd_norm(item)
        if normalized:
            normalized_keywords.append(normalized)
    for area in info.findall(".//{*}area"):
        area_desc = _cap_child_text(area, "areaDesc")
        normalized_area = _dwd_norm(area_desc)
        if normalized_area and any(keyword in normalized_area for keyword in normalized_keywords):
            return True, area_desc
        if warncell_ids:
            for geocode in area.findall("{*}geocode"):
                value = _cap_child_text(geocode, "value")
                if value and value in warncell_ids:
                    return True, area_desc
    return False, ""

def _dwd_preferred_info(root):
    infos = root.findall("{*}info")
    if not infos:
        return None
    for info in infos:
        language = _cap_child_text(info, "language").lower()
        if language.startswith("de"):
            return info
    return infos[0]

def _dwd_alert_from_xml(xml_bytes: bytes, area_keywords: list[str], warncell_ids: set[str]) -> dict | None:
    try:
        root = ET.fromstring(xml_bytes)
    except ET.ParseError:
        return None
    status = _cap_child_text(root, "status")
    msg_type = _cap_child_text(root, "msgType")
    if status and status.lower() != "actual":
        return None
    if msg_type and msg_type.lower() in {"cancel", "ack", "error"}:
        return None
    info = _dwd_preferred_info(root)
    if info is None:
        return None
    matches, area_desc = _dwd_area_matches(info, area_keywords, warncell_ids)
    if not matches:
        return None

    event = _cap_child_text(info, "event")
    headline = _cap_child_text(info, "headline") or event
    severity = _cap_child_text(info, "severity") or "Unknown"
    description = _cap_child_text(info, "description")
    onset = _cap_parse_time(_cap_child_text(info, "onset") or _cap_child_text(info, "effective"))
    expires = _cap_parse_time(_cap_child_text(info, "expires"))
    sender = _cap_child_text(info, "senderName") or _cap_child_text(root, "sender")
    identifier = _cap_child_text(root, "identifier")
    severity_label = DWD_SEVERITY_LABELS.get(severity, "Wetterwarnung")
    return {
        "source": "DWD",
        "identifier": identifier,
        "event": event,
        "headline": headline,
        "severity": severity,
        "severity_rank": DWD_SEVERITY_RANK.get(severity, 0),
        "severity_label": severity_label,
        "description": re.sub(r"\s+", " ", description).strip(),
        "area": area_desc,
        "sender": sender,
        "onset": onset.isoformat() if onset else "",
        "expires": expires.isoformat() if expires else "",
        "onset_display": _weather_time_display(onset),
        "expires_display": _weather_time_display(expires),
    }

def get_dwd_weather_warnings() -> dict:
    cfg = get_dwd_warning_config()
    if not cfg["enabled"]:
        return {"enabled": False, "alerts": []}
    try:
        index_response = requests.get(cfg["index_url"], timeout=cfg["timeout"])
        if not index_response.ok:
            return {"enabled": True, "alerts": [], "error": f"DWD HTTP {index_response.status_code}"}
        urls = _dwd_latest_urls(index_response.text, cfg["index_url"], cfg["latest_limit"])
        if not urls:
            return {"enabled": True, "alerts": [], "error": "Keine DWD-LATEST-Dateien gefunden"}

        alerts = []
        seen = set()
        for url in urls:
            response = requests.get(url, timeout=cfg["timeout"])
            if not response.ok:
                continue
            for doc in _dwd_xml_documents(response.content):
                alert = _dwd_alert_from_xml(doc, cfg["areas"], cfg["warncell_ids"])
                if not alert:
                    continue
                key = (alert.get("identifier"), alert.get("headline"), alert.get("area"))
                if key in seen:
                    continue
                seen.add(key)
                alerts.append(alert)
        alerts.sort(key=lambda item: (-int(item.get("severity_rank") or 0), item.get("expires") or ""))
        return {
            "enabled": True,
            "source": "DWD OpenData",
            "areas": cfg["areas"],
            "alerts": alerts,
            "count": len(alerts),
        }
    except requests.exceptions.RequestException as exc:
        return {"enabled": True, "alerts": [], "error": f"DWD Netzwerkfehler: {type(exc).__name__}"}

def build_weather_comfort(temp, feels_like, humidity) -> dict | None:
    try:
        temp_value = float(temp)
        feels_value = float(feels_like if feels_like is not None else temp)
        humidity_value = int(humidity)
    except (TypeError, ValueError):
        return None

    muggy = temp_value >= 24 and humidity_value >= 65
    heavy = temp_value >= 28 and humidity_value >= 65
    feels_heavy = feels_value - temp_value >= 3 and humidity_value >= 60

    if heavy or feels_heavy:
        return {
            "level": "high",
            "title": "Schwuel / belastend",
            "text": "Koerperliche Tasks kleiner planen. Wischen und Kueche lieber morgens oder in kurzen Bloecken.",
        }
    if muggy:
        return {
            "level": "medium",
            "title": "Schwuele im Blick",
            "text": "Haushalt nicht zu spaet legen. Pausen und Wasser einplanen.",
        }
    if temp_value >= 28:
        return {
            "level": "medium",
            "title": "Warm",
            "text": "Schwere Haushaltssachen lieber frueher erledigen.",
        }
    return None

def _weather_forecast_item(item: dict, tz_offset: int) -> dict | None:
    try:
        local_time = datetime.fromtimestamp(int(item.get("dt")), timezone.utc) + timedelta(seconds=tz_offset)
        main = item.get("main") or {}
        weather = (item.get("weather") or [{}])[0]
        return {
            "time": local_time,
            "hour": local_time.hour,
            "label_time": local_time.strftime("%H:%M"),
            "temp": round(float(main.get("temp"))),
            "feels_like": round(float(main.get("feels_like"))),
            "humidity": main.get("humidity"),
            "desc": weather.get("description") or "",
            "icon": weather.get("icon") or "",
            "wind": (item.get("wind") or {}).get("speed"),
        }
    except (TypeError, ValueError, OSError):
        return None

def build_current_weather_period_item(weather_json: dict, tz_offset: int) -> dict | None:
    try:
        local_time = datetime.now(timezone.utc) + timedelta(seconds=tz_offset)
        main = weather_json.get("main") or {}
        weather = (weather_json.get("weather") or [{}])[0]
        return {
            "time": local_time,
            "hour": local_time.hour,
            "label_time": "jetzt",
            "temp": round(float(main.get("temp"))),
            "feels_like": round(float(main.get("feels_like"))),
            "humidity": main.get("humidity"),
            "desc": weather.get("description") or "",
            "icon": weather.get("icon") or "",
            "wind": (weather_json.get("wind") or {}).get("speed"),
            "current": True,
        }
    except (TypeError, ValueError, OSError):
        return None

def build_today_weather_periods(
    forecast_json: dict,
    tz_offset: int,
    current_weather: dict | None = None,
    now_local: datetime | None = None,
) -> list[dict]:
    local_now = now_local or (datetime.now(timezone.utc) + timedelta(seconds=tz_offset))
    today = local_now.date()
    tomorrow = today + timedelta(days=1)
    current_item = build_current_weather_period_item(current_weather or {}, tz_offset)
    all_items = []
    for raw in forecast_json.get("list") or []:
        item = _weather_forecast_item(raw, tz_offset)
        if item:
            all_items.append(item)
    today_items = [item for item in all_items if item["time"].date() == today]

    periods = {
        "morning": {"key": "morning", "label": "Morgens", "target": 7, "hours": range(5, 11)},
        "midday": {"key": "midday", "label": "Mittags", "target": 13, "hours": range(11, 16)},
        "evening": {"key": "evening", "label": "Abends", "target": 19, "hours": range(17, 22)},
        "night": {"key": "night", "label": "Nachts", "target": 23, "hours": list(range(22, 24)) + list(range(0, 5))},
    }
    if local_now.hour < 5:
        period_order = ("night", "morning", "midday", "evening")
    elif local_now.hour <= 10:
        period_order = ("morning", "midday", "evening", "night")
    elif local_now.hour <= 15:
        period_order = ("midday", "evening", "night")
    elif local_now.hour <= 21:
        period_order = ("evening", "night")
    else:
        period_order = ("night",)

    result = []
    for period_key in period_order:
        period = periods[period_key]
        candidates = [item for item in today_items if item["hour"] in period["hours"]]
        if candidates:
            best = min(candidates, key=lambda item: abs(item["hour"] - period["target"]))
            result.append({"key": period["key"], "label": period["label"], **best})
        elif current_item and current_item["hour"] in period["hours"]:
            result.append({"key": period["key"], "label": period["label"], **current_item})
        else:
            result.append({"key": period["key"], "label": period["label"], "missing": True})

    if local_now.hour > 10:
        morning = periods["morning"]
        next_morning = [
            item
            for item in all_items
            if item["time"].date() == tomorrow and item["hour"] in morning["hours"]
        ]
        if next_morning:
            best = min(next_morning, key=lambda item: abs(item["hour"] - morning["target"]))
            result.append({"key": "next_morning", "label": "Morgen früh", "next_day": True, **best})
        else:
            result.append({
                "key": "next_morning",
                "label": "Morgen früh",
                "next_day": True,
                "missing": True,
                "missing_label": "noch keine Prognose",
            })
    return result

def get_weather():
    now = time.time()
    if _weather_cache["data"] and (now - _weather_cache["ts"] < CACHE_SECONDS):
        return _weather_cache["data"]

    key = get_openweather_key()
    if not key:
        return {"error": "OPENWEATHER_API_KEY fehlt (ENV oder config.json -> openweather_key)"}

    url = "https://api.openweathermap.org/data/2.5/weather"
    forecast_url = "https://api.openweathermap.org/data/2.5/forecast"
    params = {"q": CITY, "appid": key, "units": "metric", "lang": "de"}

    try:
        r = requests.get(url, params=params, timeout=8)

        if r.status_code == 401:
            return {"error": "OpenWeather: API-Key ungÃ¼ltig oder noch nicht aktiviert (401)"}
        if not r.ok:
            return {"error": f"OpenWeather Fehler: HTTP {r.status_code}"}

        j = r.json()
        temp = j.get("main", {}).get("temp")
        feels_like = j.get("main", {}).get("feels_like")
        humidity = j.get("main", {}).get("humidity")
        tz_offset = j.get("timezone", 0)
        data = {
            "place": j.get("name"),
            "temp": temp,
            "feels_like": feels_like,
            "humidity": humidity,
            "desc": (j.get("weather") or [{}])[0].get("description"),
            "wind": j.get("wind", {}).get("speed"),
            "icon": (j.get("weather") or [{}])[0].get("icon"),
            "sunrise": j.get("sys", {}).get("sunrise"),
            "sunset": j.get("sys", {}).get("sunset"),
            "tz": tz_offset,
            "comfort": build_weather_comfort(temp, feels_like, humidity),
            "today_periods": [],
            "alerts": [],
        }

        try:
            forecast = requests.get(forecast_url, params=params, timeout=8)
            if forecast.ok:
                data["today_periods"] = build_today_weather_periods(forecast.json(), int(tz_offset or 0), j)
            else:
                data["forecast_error"] = f"Forecast HTTP {forecast.status_code}"
        except requests.exceptions.RequestException as e:
            data["forecast_error"] = f"Forecast Netzwerkfehler: {type(e).__name__}"

        dwd_warnings = get_dwd_weather_warnings()
        data["dwd_warnings"] = dwd_warnings
        data["alerts"] = dwd_warnings.get("alerts") or []
        if dwd_warnings.get("error"):
            data["alerts_error"] = dwd_warnings["error"]

        _weather_cache["ts"] = now
        _weather_cache["data"] = data
        return data

    except requests.exceptions.Timeout:
        return {"error": "OpenWeather Timeout"}
    except requests.exceptions.RequestException as e:
        return {"error": f"OpenWeather Netzwerkfehler: {type(e).__name__}"}

# ----------------------------
# SQLite: Daily Signal DB
# ----------------------------
@contextmanager
def get_db_conn():
    conn = sqlite3.connect(DB_FILE)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    try:
        with conn:
            yield conn
    finally:
        conn.close()

def week_start_for(day: date) -> str:
    return (day - timedelta(days=day.weekday())).isoformat()

def parse_week_start(value: str | None = None) -> str:
    if not value:
        return week_start_for(date.today())
    try:
        parsed = datetime.strptime(value, "%Y-%m-%d").date()
    except ValueError:
        return week_start_for(date.today())
    return week_start_for(parsed)

def current_weekday_index() -> int:
    return date.today().weekday()

def parse_todo_day(value) -> int:
    if value in ("", None):
        raise ValueError("Wochentag ist Pflicht")
    day = int(value)
    if day < 0 or day > 6:
        raise ValueError("Wochentag muss zwischen 0 und 6 liegen")
    return day

def parse_planned_time(value, label: str = "Startzeit") -> str:
    planned = str(value or "").strip()
    if not planned:
        return ""
    try:
        datetime.strptime(planned, "%H:%M")
    except ValueError:
        raise ValueError(f"{label} muss im Format HH:MM sein")
    return planned

def validate_todo_time_window(project: str, week_start: str, day: int, planned_start: str, planned_end: str) -> None:
    if bool(planned_start) != bool(planned_end):
        raise ValueError("Geplant von und bis muessen beide gesetzt sein")
    if not planned_start and not planned_end:
        return

    task_day = datetime.strptime(week_start, "%Y-%m-%d").date() + timedelta(days=day)
    task_start = datetime.fromisoformat(f"{task_day.isoformat()}T{planned_start}")
    task_end = datetime.fromisoformat(f"{task_day.isoformat()}T{planned_end}")
    if task_end <= task_start:
        raise ValueError("Geplant bis muss nach geplant von liegen")

    if not project:
        return

    with get_db_conn() as conn:
        rows = conn.execute(
            """
            SELECT starts_at, ends_at
            FROM calendar_events
            WHERE type = 'focusblock'
              AND all_day = 0
              AND lower(CASE WHEN project = '' THEN title ELSE project END) = lower(?)
              AND starts_at >= ?
              AND starts_at <= ?
            ORDER BY starts_at ASC
            """,
            (project, task_day.isoformat(), f"{task_day.isoformat()}T23:59"),
        ).fetchall()

    if not rows:
        return

    for row in rows:
        block_start = parse_calendar_datetime(row["starts_at"], "Start")
        block_end = parse_calendar_datetime(row["ends_at"], "Ende")
        if block_start <= task_start and task_end <= block_end:
            return

    raise ValueError("Aufgabe passt in keinen Fokusblock dieses Projekts")

def parse_calendar_datetime(value: str, field_name: str) -> datetime:
    raw = str(value or "").strip()
    if not raw:
        raise ValueError(f"{field_name} fehlt")
    try:
        return datetime.fromisoformat(raw)
    except ValueError:
        raise ValueError(f"{field_name} muss ein gueltiges Datum oder Datum mit Uhrzeit sein")

def find_calendar_conflict(conn, starts_at: str, ends_at: str, ignore_event_id: int | None = None):
    start_dt = parse_calendar_datetime(starts_at, "starts_at")
    end_dt = parse_calendar_datetime(ends_at, "ends_at")
    if end_dt <= start_dt:
        raise ValueError("Ende muss nach Start liegen")

    day_start = start_dt.date().isoformat()
    day_end = f"{day_start}T23:59"
    params = [day_start, day_end]
    ignore_sql = ""
    if ignore_event_id is not None:
        ignore_sql = " AND id != ?"
        params.append(ignore_event_id)

    rows = conn.execute(
        f"""
        SELECT id, title, starts_at, ends_at
        FROM calendar_events
        WHERE all_day = 0
          AND starts_at >= ?
          AND starts_at <= ?
          {ignore_sql}
        ORDER BY starts_at ASC
        """,
        params,
    ).fetchall()

    for row in rows:
        existing_start = parse_calendar_datetime(row["starts_at"], "starts_at")
        existing_end = parse_calendar_datetime(row["ends_at"], "ends_at")
        if start_dt < existing_end and end_dt > existing_start:
            return dict(row)
    return None

def sleep_block_for(start_dt: datetime, end_dt: datetime) -> dict | None:
    day = start_dt.date()
    weekday = day.weekday()
    windows = []

    # Schlafregel: Sonntagabend bis Freitagmorgen, 22:00 - 06:00.
    if weekday in (0, 1, 2, 3, 4):
        windows.append((
            datetime.fromisoformat(f"{day.isoformat()}T00:00"),
            datetime.fromisoformat(f"{day.isoformat()}T06:00"),
        ))
    if weekday in (6, 0, 1, 2, 3):
        windows.append((
            datetime.fromisoformat(f"{day.isoformat()}T22:00"),
            datetime.fromisoformat(f"{day.isoformat()}T23:59"),
        ))

    for block_start, block_end in windows:
        if start_dt < block_end and end_dt > block_start:
            return {
                "title": "Sperrzeit: Schlaf",
                "starts_at": block_start.isoformat(timespec="minutes"),
                "ends_at": block_end.isoformat(timespec="minutes"),
            }
    return None

def prepare_calendar_event(payload: dict) -> dict:
    title = str(payload.get("title") or "").strip()
    event_type = str(payload.get("type") or "event").strip()
    project = str(payload.get("project") or "").strip()
    starts_at = str(payload.get("starts_at") or "").strip()
    ends_at = str(payload.get("ends_at") or "").strip() or None
    all_day = 1 if payload.get("all_day", True) else 0
    repeats = str(payload.get("repeats") or "none").strip()
    notes = str(payload.get("notes") or "").strip()

    if event_type == "focusblock" and not title and project:
        title = project
    if event_type == "focusblock" and not project and title:
        project = title
    if not title or not starts_at:
        raise ValueError("title und starts_at sind Pflicht")

    if not all_day:
        if not ends_at:
            raise ValueError("Endzeit ist fuer zeitgebundene Termine Pflicht")
        start_dt = parse_calendar_datetime(starts_at, "Start")
        end_dt = parse_calendar_datetime(ends_at, "Ende")
        if start_dt.date() != end_dt.date():
            raise ValueError("Zeitgebundene Termine muessen am selben Tag enden")
        if end_dt <= start_dt:
            raise ValueError("Ende muss nach Start liegen")
        sleep_conflict = sleep_block_for(start_dt, end_dt)
        if sleep_conflict:
            start = sleep_conflict["starts_at"][11:16]
            end = sleep_conflict["ends_at"][11:16]
            raise ValueError(f"Termin liegt in deiner Schlaf-Sperrzeit ({start} - {end}). Bitte anders planen.")

    return {
        "title": title,
        "type": event_type,
        "project": project,
        "starts_at": starts_at,
        "ends_at": ends_at,
        "all_day": all_day,
        "repeats": repeats,
        "notes": notes,
    }

def calendar_events_overlap(left: dict, right: dict) -> bool:
    if left["all_day"] or right["all_day"]:
        return False
    left_start = parse_calendar_datetime(left["starts_at"], "Start")
    left_end = parse_calendar_datetime(left["ends_at"], "Ende")
    right_start = parse_calendar_datetime(right["starts_at"], "Start")
    right_end = parse_calendar_datetime(right["ends_at"], "Ende")
    return left_start < right_end and left_end > right_start

def insert_calendar_event(conn, event: dict, now: str) -> int:
    cur = conn.execute(
        """
        INSERT INTO calendar_events(title, type, project, starts_at, ends_at, all_day, repeats, notes, created_at, updated_at)
        VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            event["title"],
            event["type"],
            event["project"],
            event["starts_at"],
            event["ends_at"],
            event["all_day"],
            event["repeats"],
            event["notes"],
            now,
            now,
        ),
    )
    return int(cur.lastrowid)

def update_calendar_event(conn, event_id: int, event: dict, now: str) -> bool:
    cur = conn.execute(
        """
        UPDATE calendar_events
        SET title = ?,
            type = ?,
            project = ?,
            starts_at = ?,
            ends_at = ?,
            all_day = ?,
            repeats = ?,
            notes = ?,
            updated_at = ?
        WHERE id = ?
        """,
        (
            event["title"],
            event["type"],
            event["project"],
            event["starts_at"],
            event["ends_at"],
            event["all_day"],
            event["repeats"],
            event["notes"],
            now,
            event_id,
        ),
    )
    return cur.rowcount > 0

def init_db():
    with get_db_conn() as conn:
        conn.executescript("""
        CREATE TABLE IF NOT EXISTS notes (
          id INTEGER PRIMARY KEY CHECK (id = 1),
          text TEXT NOT NULL DEFAULT '',
          updated_at TEXT NOT NULL
          ,recurrence TEXT NOT NULL DEFAULT 'none'
        );

        CREATE TABLE IF NOT EXISTS todos (
          id INTEGER PRIMARY KEY AUTOINCREMENT,
          text TEXT NOT NULL,
          project TEXT NOT NULL DEFAULT '',
          planned_time TEXT NOT NULL DEFAULT '',
          planned_end_time TEXT NOT NULL DEFAULT '',
          week_start TEXT,
          day INTEGER,
          status TEXT NOT NULL DEFAULT 'open',
          blocked_by_todo_id INTEGER,
          done INTEGER NOT NULL DEFAULT 0,
          sort_order INTEGER NOT NULL DEFAULT 0,
          created_at TEXT NOT NULL,
          updated_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS projects (
          id INTEGER PRIMARY KEY AUTOINCREMENT,
          name TEXT NOT NULL COLLATE NOCASE UNIQUE,
          status TEXT NOT NULL DEFAULT 'active',
          priority INTEGER NOT NULL DEFAULT 3,
          summary TEXT NOT NULL DEFAULT '',
          category TEXT NOT NULL DEFAULT 'Eigene Projekte',
          created_at TEXT NOT NULL,
          updated_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS pomodoro_sessions (
          id INTEGER PRIMARY KEY AUTOINCREMENT,
          todo_id INTEGER NOT NULL,
          started_at TEXT NOT NULL,
          ended_at TEXT NOT NULL,
          planned_minutes INTEGER NOT NULL DEFAULT 25,
          actual_minutes INTEGER NOT NULL DEFAULT 0,
          completed INTEGER NOT NULL DEFAULT 0,
          created_at TEXT NOT NULL,
          FOREIGN KEY(todo_id) REFERENCES todos(id) ON DELETE CASCADE
        );

        CREATE TABLE IF NOT EXISTS calendar_events (
          id INTEGER PRIMARY KEY AUTOINCREMENT,
          title TEXT NOT NULL,
          type TEXT NOT NULL DEFAULT 'event',
          project TEXT NOT NULL DEFAULT '',
          starts_at TEXT NOT NULL,
          ends_at TEXT,
          all_day INTEGER NOT NULL DEFAULT 1,
          repeats TEXT NOT NULL DEFAULT 'none',
          notes TEXT NOT NULL DEFAULT '',
          created_at TEXT NOT NULL,
          updated_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS daily_log (
          day TEXT PRIMARY KEY,
          projekt INTEGER NOT NULL DEFAULT 0,
          kreativ INTEGER NOT NULL DEFAULT 0,
          koerper INTEGER NOT NULL DEFAULT 0,
          operativ INTEGER NOT NULL DEFAULT 0,
          reaktiv INTEGER NOT NULL DEFAULT 0,
          engpass TEXT
        );

        CREATE TABLE IF NOT EXISTS household_accounts (
          id INTEGER PRIMARY KEY AUTOINCREMENT,
          name TEXT NOT NULL COLLATE NOCASE UNIQUE,
          account_type TEXT NOT NULL DEFAULT 'other',
          opening_balance_cents INTEGER NOT NULL DEFAULT 0,
          active INTEGER NOT NULL DEFAULT 1,
          sort_order INTEGER NOT NULL DEFAULT 0,
          created_at TEXT NOT NULL,
          updated_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS household_entries (
          id INTEGER PRIMARY KEY AUTOINCREMENT,
          entry_type TEXT NOT NULL CHECK (entry_type IN ('income', 'expense')),
          amount_cents INTEGER NOT NULL CHECK (amount_cents > 0),
          booked_on TEXT NOT NULL,
          category TEXT NOT NULL DEFAULT 'other',
          description TEXT NOT NULL,
          account_id INTEGER,
          recurring_entry_id INTEGER,
          created_at TEXT NOT NULL,
          updated_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS household_recurring_entries (
          id INTEGER PRIMARY KEY AUTOINCREMENT,
          entry_type TEXT NOT NULL CHECK (entry_type IN ('income', 'expense')),
          amount_cents INTEGER NOT NULL CHECK (amount_cents > 0),
          day_of_month INTEGER NOT NULL CHECK (day_of_month BETWEEN 1 AND 31),
          category TEXT NOT NULL DEFAULT 'other',
          description TEXT NOT NULL,
          account_id INTEGER NOT NULL,
          starts_on TEXT NOT NULL,
          ends_on TEXT,
          active INTEGER NOT NULL DEFAULT 1,
          frequency TEXT NOT NULL DEFAULT 'monthly',
          interval_days INTEGER NOT NULL DEFAULT 0,
          created_at TEXT NOT NULL,
          updated_at TEXT NOT NULL
        );

        CREATE INDEX IF NOT EXISTS idx_household_entries_booked_on
          ON household_entries(booked_on DESC, id DESC);

        CREATE TABLE IF NOT EXISTS shopping_items (
          id INTEGER PRIMARY KEY AUTOINCREMENT,
          text TEXT NOT NULL,
          quantity TEXT NOT NULL DEFAULT '',
          unit TEXT NOT NULL DEFAULT '',
          category TEXT NOT NULL DEFAULT 'sonstiges',
          rubric TEXT NOT NULL DEFAULT 'sonstiges',
          store TEXT NOT NULL DEFAULT '',
          planned_cost_cents INTEGER NOT NULL DEFAULT 0,
          source_type TEXT NOT NULL DEFAULT 'free',
          source_label TEXT NOT NULL DEFAULT '',
          done INTEGER NOT NULL DEFAULT 0,
          sort_order INTEGER NOT NULL DEFAULT 0,
          created_at TEXT NOT NULL,
          updated_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS recipes (
          id INTEGER PRIMARY KEY AUTOINCREMENT,
          title TEXT NOT NULL,
          servings INTEGER NOT NULL DEFAULT 1,
          notes TEXT NOT NULL DEFAULT '',
          created_at TEXT NOT NULL,
          updated_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS recipe_ingredients (
          id INTEGER PRIMARY KEY AUTOINCREMENT,
          recipe_id INTEGER NOT NULL,
          text TEXT NOT NULL,
          quantity TEXT NOT NULL DEFAULT '',
          unit TEXT NOT NULL DEFAULT '',
          category TEXT NOT NULL DEFAULT 'sonstiges',
          sort_order INTEGER NOT NULL DEFAULT 0,
          FOREIGN KEY(recipe_id) REFERENCES recipes(id) ON DELETE CASCADE
        );

        CREATE TABLE IF NOT EXISTS voice_chat_messages (
          id INTEGER PRIMARY KEY AUTOINCREMENT,
          role TEXT NOT NULL CHECK (role IN ('user', 'agata')),
          text TEXT NOT NULL,
          context_status TEXT NOT NULL DEFAULT 'approved',
          quality_reason TEXT,
          turn_id TEXT,
          created_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS agata_session_state (
          conversation_id TEXT PRIMARY KEY,
          state_json TEXT NOT NULL,
          revision INTEGER NOT NULL DEFAULT 1,
          source_message_id INTEGER,
          updated_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS agata_session_state_history (
          id INTEGER PRIMARY KEY AUTOINCREMENT,
          conversation_id TEXT NOT NULL,
          revision INTEGER NOT NULL,
          state_json TEXT NOT NULL,
          reason TEXT,
          source_message_id INTEGER,
          created_at TEXT NOT NULL,
          UNIQUE(conversation_id, revision)
        );

        CREATE INDEX IF NOT EXISTS idx_agata_state_history_conversation
          ON agata_session_state_history(conversation_id, revision DESC);

        CREATE TABLE IF NOT EXISTS agata_action_ledger (
          id INTEGER PRIMARY KEY AUTOINCREMENT,
          conversation_id TEXT NOT NULL DEFAULT 'default',
          turn_id TEXT,
          source TEXT NOT NULL DEFAULT 'voice_action',
          status TEXT NOT NULL,
          domain TEXT NOT NULL,
          action TEXT NOT NULL,
          target TEXT NOT NULL DEFAULT '',
          message TEXT NOT NULL DEFAULT '',
          payload_json TEXT NOT NULL DEFAULT '{}',
          requires_confirmation INTEGER NOT NULL DEFAULT 0,
          error TEXT NOT NULL DEFAULT '',
          prompt TEXT NOT NULL DEFAULT '',
          truth TEXT NOT NULL DEFAULT '',
          created_at TEXT NOT NULL
        );

        CREATE INDEX IF NOT EXISTS idx_agata_action_ledger_conversation
          ON agata_action_ledger(conversation_id, id DESC);

        CREATE INDEX IF NOT EXISTS idx_agata_action_ledger_status
          ON agata_action_ledger(status, id DESC);

        CREATE TABLE IF NOT EXISTS agata_working_memory (
          conversation_id TEXT PRIMARY KEY,
          memory_json TEXT NOT NULL,
          updated_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS notebooks (
          id INTEGER PRIMARY KEY AUTOINCREMENT,
          name TEXT NOT NULL COLLATE NOCASE UNIQUE,
          color TEXT NOT NULL DEFAULT '',
          sort_order INTEGER NOT NULL DEFAULT 0,
          created_at TEXT NOT NULL,
          updated_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS note_pages (
          id INTEGER PRIMARY KEY AUTOINCREMENT,
          notebook_id INTEGER NOT NULL,
          title TEXT NOT NULL DEFAULT 'Neue Notiz',
          content TEXT NOT NULL DEFAULT '',
          content_format TEXT NOT NULL DEFAULT 'plain',
          subcategory TEXT NOT NULL DEFAULT '',
          pinned INTEGER NOT NULL DEFAULT 0,
          archived INTEGER NOT NULL DEFAULT 0,
          deleted_at TEXT,
          delete_expires_at TEXT,
          legacy_source TEXT UNIQUE,
          created_at TEXT NOT NULL,
          updated_at TEXT NOT NULL,
          FOREIGN KEY(notebook_id) REFERENCES notebooks(id) ON DELETE RESTRICT
        );

        CREATE INDEX IF NOT EXISTS idx_note_pages_notebook_updated
          ON note_pages(notebook_id, archived, pinned DESC, updated_at DESC);

        CREATE TABLE IF NOT EXISTS note_attachments (
          id INTEGER PRIMARY KEY AUTOINCREMENT,
          note_id INTEGER NOT NULL,
          original_name TEXT NOT NULL,
          stored_name TEXT NOT NULL UNIQUE,
          mime_type TEXT NOT NULL DEFAULT 'application/octet-stream',
          size_bytes INTEGER NOT NULL DEFAULT 0,
          created_at TEXT NOT NULL,
          FOREIGN KEY(note_id) REFERENCES note_pages(id) ON DELETE CASCADE
        );

        CREATE INDEX IF NOT EXISTS idx_note_attachments_note
          ON note_attachments(note_id, created_at ASC, id ASC);

        CREATE TABLE IF NOT EXISTS agata_memory (
          id INTEGER PRIMARY KEY AUTOINCREMENT,
          category TEXT NOT NULL,
          key TEXT NOT NULL UNIQUE,
          value TEXT NOT NULL,
          source TEXT NOT NULL DEFAULT 'manual',
          importance INTEGER NOT NULL DEFAULT 3,
          scope TEXT NOT NULL DEFAULT 'longterm',
          confidence REAL NOT NULL DEFAULT 0.75,
          seen_count INTEGER NOT NULL DEFAULT 1,
          last_seen TEXT,
          status TEXT NOT NULL DEFAULT 'active',
          updated_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS agata_topics (
          id INTEGER PRIMARY KEY AUTOINCREMENT,
          title TEXT NOT NULL UNIQUE,
          status TEXT NOT NULL DEFAULT 'active',
          notes TEXT NOT NULL DEFAULT '',
          updated_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS agata_knowledge (
          id INTEGER PRIMARY KEY AUTOINCREMENT,
          topic TEXT NOT NULL,
          topic_key TEXT NOT NULL UNIQUE,
          summary TEXT NOT NULL,
          tags TEXT NOT NULL DEFAULT '',
          sources_json TEXT NOT NULL DEFAULT '[]',
          source_count INTEGER NOT NULL DEFAULT 0,
          source_basis TEXT NOT NULL DEFAULT 'unknown',
          confidence REAL NOT NULL DEFAULT 0.65,
          status TEXT NOT NULL DEFAULT 'active',
          seen_count INTEGER NOT NULL DEFAULT 1,
          last_used_at TEXT,
          last_researched_at TEXT,
          created_at TEXT NOT NULL,
          updated_at TEXT NOT NULL
        );

        CREATE INDEX IF NOT EXISTS idx_agata_knowledge_status_updated
          ON agata_knowledge(status, updated_at DESC);

        CREATE TABLE IF NOT EXISTS agata_research_jobs (
          id INTEGER PRIMARY KEY AUTOINCREMENT,
          query TEXT NOT NULL,
          query_key TEXT NOT NULL UNIQUE,
          source_prompt TEXT NOT NULL DEFAULT '',
          source TEXT NOT NULL DEFAULT 'auto_background',
          reason TEXT NOT NULL DEFAULT '',
          status TEXT NOT NULL DEFAULT 'queued',
          attempts INTEGER NOT NULL DEFAULT 0,
          error TEXT NOT NULL DEFAULT '',
          result_summary TEXT NOT NULL DEFAULT '',
          knowledge_topic TEXT NOT NULL DEFAULT '',
          source_count INTEGER NOT NULL DEFAULT 0,
          created_at TEXT NOT NULL,
          started_at TEXT,
          finished_at TEXT,
          updated_at TEXT NOT NULL
        );

        CREATE INDEX IF NOT EXISTS idx_agata_research_jobs_status_updated
          ON agata_research_jobs(status, updated_at DESC);

        CREATE TABLE IF NOT EXISTS agata_replay_inbox (
          id INTEGER PRIMARY KEY AUTOINCREMENT,
          candidate_key TEXT NOT NULL UNIQUE,
          status TEXT NOT NULL DEFAULT 'new',
          failure_type TEXT NOT NULL DEFAULT '',
          suspected_layer TEXT NOT NULL DEFAULT '',
          what_happened TEXT NOT NULL DEFAULT '',
          expected_behavior TEXT NOT NULL DEFAULT '',
          user_text TEXT NOT NULL DEFAULT '',
          agata_text TEXT NOT NULL DEFAULT '',
          issues_json TEXT NOT NULL DEFAULT '[]',
          candidate_json TEXT NOT NULL DEFAULT '{}',
          source TEXT NOT NULL DEFAULT 'replay_inbox_v1',
          created_at TEXT NOT NULL,
          updated_at TEXT NOT NULL
        );

        CREATE INDEX IF NOT EXISTS idx_agata_replay_inbox_status
          ON agata_replay_inbox(status, id DESC);

        CREATE TABLE IF NOT EXISTS agata_diary (
          day TEXT PRIMARY KEY,
          text TEXT NOT NULL,
          updated_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS agata_ideas (
          id INTEGER PRIMARY KEY AUTOINCREMENT,
          title TEXT NOT NULL,
          idea TEXT NOT NULL,
          concept TEXT NOT NULL DEFAULT '',
          context TEXT NOT NULL DEFAULT '',
          source_prompt TEXT NOT NULL DEFAULT '',
          source_message_id INTEGER,
          status TEXT NOT NULL DEFAULT 'active',
          used_count INTEGER NOT NULL DEFAULT 0,
          last_used_at TEXT,
          created_at TEXT NOT NULL,
          updated_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS agata_scheduled_event_runs (
          id INTEGER PRIMARY KEY AUTOINCREMENT,
          event_key TEXT NOT NULL,
          scheduled_for TEXT NOT NULL,
          status TEXT NOT NULL,
          message TEXT NOT NULL DEFAULT '',
          error TEXT,
          created_at TEXT NOT NULL,
          UNIQUE(event_key, scheduled_for)
        );
        """)
        ensure_todo_schema(conn)
        ensure_project_schema(conn)
        now = datetime.now().isoformat(timespec="seconds")
        conn.execute(
            """
            INSERT OR IGNORE INTO projects(name, status, priority, summary, created_at, updated_at)
            SELECT DISTINCT TRIM(project), 'active', 3, '', ?, ?
            FROM todos
            WHERE TRIM(COALESCE(project, '')) != ''
            """,
            (now, now),
        )
        ensure_calendar_schema(conn)
        ensure_note_page_schema(conn)
        ensure_household_schema(conn)
        ensure_shopping_schema(conn)
        ensure_voice_chat_schema(conn)
        quarantine_existing_voice_messages(conn)
        ensure_agata_memory_schema(conn)
        cleanup_agata_memory_quality(conn)
        ensure_agata_memory_seeded(conn)
        sync_agata_diary_memory(conn)
        migrate_json_data(conn)
        migrate_legacy_notes_to_notebook(conn)
        seed_starter_recipes(conn)

def ensure_todo_schema(conn) -> None:
    existing = {row["name"] for row in conn.execute("PRAGMA table_info(todos)").fetchall()}
    columns = {
        "project": "TEXT NOT NULL DEFAULT ''",
        "planned_time": "TEXT NOT NULL DEFAULT ''",
        "planned_end_time": "TEXT NOT NULL DEFAULT ''",
        "week_start": "TEXT",
        "day": "INTEGER",
        "status": "TEXT NOT NULL DEFAULT 'open'",
        "blocked_by_todo_id": "INTEGER",
        "recurrence": "TEXT NOT NULL DEFAULT 'none'",
    }
    for name, definition in columns.items():
        if name not in existing:
            conn.execute(f"ALTER TABLE todos ADD COLUMN {name} {definition}")

    conn.execute(
        """
        UPDATE todos
        SET status = CASE WHEN done = 1 THEN 'done' ELSE 'open' END
        WHERE status IS NULL OR status = ''
        """
    )


def ensure_project_schema(conn) -> None:
    existing = {row["name"] for row in conn.execute("PRAGMA table_info(projects)").fetchall()}
    if "category" not in existing:
        conn.execute("ALTER TABLE projects ADD COLUMN category TEXT NOT NULL DEFAULT 'Eigene Projekte'")

def ensure_calendar_schema(conn) -> None:
    existing = {row["name"] for row in conn.execute("PRAGMA table_info(calendar_events)").fetchall()}
    columns = {
        "type": "TEXT NOT NULL DEFAULT 'event'",
        "project": "TEXT NOT NULL DEFAULT ''",
        "all_day": "INTEGER NOT NULL DEFAULT 1",
        "repeats": "TEXT NOT NULL DEFAULT 'none'",
    }
    for name, definition in columns.items():
        if name not in existing:
            conn.execute(f"ALTER TABLE calendar_events ADD COLUMN {name} {definition}")


def ensure_note_page_schema(conn) -> None:
    existing = {row["name"] for row in conn.execute("PRAGMA table_info(note_pages)").fetchall()}
    if "content_format" not in existing:
        conn.execute(
            "ALTER TABLE note_pages ADD COLUMN content_format TEXT NOT NULL DEFAULT 'plain'"
        )
    if "subcategory" not in existing:
        conn.execute(
            "ALTER TABLE note_pages ADD COLUMN subcategory TEXT NOT NULL DEFAULT ''"
        )
    if "deleted_at" not in existing:
        conn.execute("ALTER TABLE note_pages ADD COLUMN deleted_at TEXT")
    if "delete_expires_at" not in existing:
        conn.execute("ALTER TABLE note_pages ADD COLUMN delete_expires_at TEXT")

def ensure_household_schema(conn) -> None:
    existing = {row["name"] for row in conn.execute("PRAGMA table_info(household_entries)").fetchall()}
    if "account_id" not in existing:
        conn.execute("ALTER TABLE household_entries ADD COLUMN account_id INTEGER")
    if "recurring_entry_id" not in existing:
        conn.execute("ALTER TABLE household_entries ADD COLUMN recurring_entry_id INTEGER")

    recurring_existing = {
        row["name"] for row in conn.execute("PRAGMA table_info(household_recurring_entries)").fetchall()
    }
    if "frequency" not in recurring_existing:
        conn.execute("ALTER TABLE household_recurring_entries ADD COLUMN frequency TEXT NOT NULL DEFAULT 'monthly'")
    if "interval_days" not in recurring_existing:
        conn.execute("ALTER TABLE household_recurring_entries ADD COLUMN interval_days INTEGER NOT NULL DEFAULT 0")

    now = datetime.now().isoformat(timespec="seconds")
    default = conn.execute(
        "SELECT id FROM household_accounts ORDER BY sort_order ASC, id ASC LIMIT 1"
    ).fetchone()
    if not default:
        cursor = conn.execute(
            """
            INSERT INTO household_accounts(
              name, account_type, opening_balance_cents, active, sort_order, created_at, updated_at
            ) VALUES('Allgemein', 'other', 0, 1, 0, ?, ?)
            """,
            (now, now),
        )
        default_id = int(cursor.lastrowid)
    else:
        default_id = int(default["id"])
    conn.execute(
        "UPDATE household_entries SET account_id = ? WHERE account_id IS NULL",
        (default_id,),
    )
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_household_entries_account ON household_entries(account_id, booked_on DESC, id DESC)"
    )
    conn.execute(
        """
        CREATE UNIQUE INDEX IF NOT EXISTS idx_household_entries_recurring_date
        ON household_entries(recurring_entry_id, booked_on)
        WHERE recurring_entry_id IS NOT NULL
        """
    )


def ensure_shopping_schema(conn) -> None:
    existing = {row["name"] for row in conn.execute("PRAGMA table_info(shopping_items)").fetchall()}
    added_rubric = "rubric" not in existing
    columns = {
        "rubric": "TEXT NOT NULL DEFAULT 'sonstiges'",
        "store": "TEXT NOT NULL DEFAULT ''",
        "planned_cost_cents": "INTEGER NOT NULL DEFAULT 0",
    }
    for name, definition in columns.items():
        if name not in existing:
            conn.execute(f"ALTER TABLE shopping_items ADD COLUMN {name} {definition}")
    if added_rubric:
        conn.execute(
            """
            UPDATE shopping_items
            SET rubric = CASE
              WHEN category IN ('frisch', 'kuehlung', 'vorrat', 'getraenke') THEN 'lebensmittel'
              WHEN category IN ('drogerie', 'haushalt') THEN 'haushalt'
              WHEN category = 'apotheke' THEN 'gesundheit'
              WHEN category = 'baumarkt' THEN 'hobby'
              ELSE 'sonstiges'
            END
            """
        )

def migrate_json_data(conn) -> None:
    now = datetime.now().isoformat(timespec="seconds")
    monday = week_start_for(date.today())

    notes_count = conn.execute("SELECT COUNT(*) AS c FROM notes").fetchone()["c"]
    if notes_count == 0 and NOTES_FILE.exists():
        text = (load_json(NOTES_FILE, {"text": ""}).get("text") or "")
        conn.execute(
            "INSERT INTO notes(id, text, updated_at) VALUES(1, ?, ?)",
            (text, now),
        )

    todos_count = conn.execute("SELECT COUNT(*) AS c FROM todos").fetchone()["c"]
    if todos_count == 0 and TODO_FILE.exists():
        todos = load_json(TODO_FILE, [])
        if isinstance(todos, list):
            for idx, item in enumerate(todos):
                if not isinstance(item, dict):
                    continue
                text = str(item.get("text") or "").strip()
                if not text:
                    continue
                conn.execute(
                    """
                    INSERT INTO todos(text, week_start, status, done, sort_order, created_at, updated_at)
                    VALUES(?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        text,
                        monday,
                        "done" if item.get("done") else "open",
                        1 if item.get("done") else 0,
                        idx,
                        now,
                        now,
                    ),
                )

def migrate_legacy_notes_to_notebook(conn) -> None:
    now = datetime.now().isoformat(timespec="seconds")
    inbox = conn.execute(
        "SELECT id FROM notebooks WHERE LOWER(name) = LOWER('Eingang') ORDER BY id ASC LIMIT 1"
    ).fetchone()
    if inbox:
        inbox_id = int(inbox["id"])
    else:
        cursor = conn.execute(
            """
            INSERT INTO notebooks(name, color, sort_order, created_at, updated_at)
            VALUES('Eingang', '', 0, ?, ?)
            """,
            (now, now),
        )
        inbox_id = int(cursor.lastrowid)

    legacy = conn.execute("SELECT text, updated_at FROM notes WHERE id = 1").fetchone()
    if not legacy or not str(legacy["text"] or "").strip():
        return
    if conn.execute("SELECT 1 FROM note_pages WHERE legacy_source = 'notes:1'").fetchone():
        return
    timestamp = str(legacy["updated_at"] or now)
    conn.execute(
        """
        INSERT INTO note_pages(
          notebook_id, title, content, pinned, archived, legacy_source, created_at, updated_at
        ) VALUES(?, 'Bisherige Notizen', ?, 0, 0, 'notes:1', ?, ?)
        """,
        (inbox_id, legacy["text"], timestamp, timestamp),
    )

def seed_starter_recipes(conn) -> None:
    now = datetime.now().isoformat(timespec="seconds")
    # Starter examples must never replace a recipe that a user already edited.
    existing = {
        row["title"].lower()
        for row in conn.execute("SELECT title FROM recipes").fetchall()
    }
    for recipe in STARTER_RECIPES:
        if recipe["title"].lower() in existing:
            continue
        insert_recipe(conn, recipe, now)
init_db()

# ----------------------------
# Daily Signal: Analytics + Triggers
# ----------------------------
GESTALTEND_KEYS = ("projekt", "kreativ", "koerper")
REAKTIV_KEYS = ("operativ", "reaktiv")

def _fetch_range(days_back: int):
    today = date.today()
    start = (today - timedelta(days=days_back - 1)).isoformat()
    end = today.isoformat()
    with get_db_conn() as conn:
        rows = conn.execute(
            "SELECT * FROM daily_log WHERE day BETWEEN ? AND ? ORDER BY day ASC",
            (start, end),
        ).fetchall()
    return [dict(r) for r in rows]

def _compute_index(rows):
    if not rows:
        return 0.0
    gestaltend = 0
    reaktiv = 0
    total = 0
    for r in rows:
        g = sum(int(r.get(k, 0)) for k in GESTALTEND_KEYS)
        rr = sum(int(r.get(k, 0)) for k in REAKTIV_KEYS)
        gestaltend += g
        reaktiv += rr
        total += (g + rr)
    return 0.0 if total == 0 else (gestaltend - reaktiv) / total * 100.0

def _reactive_ratio(rows):
    if not rows:
        return 0.0
    reaktiv = sum(sum(int(r.get(k, 0)) for k in REAKTIV_KEYS) for r in rows)
    total = sum(
        sum(int(r.get(k, 0)) for k in GESTALTEND_KEYS) + sum(int(r.get(k, 0)) for k in REAKTIV_KEYS)
        for r in rows
    )
    return 0.0 if total == 0 else reaktiv / total

def _streak_no(key: str, max_days: int = 60):
    # zÃ¤hlt rÃ¼ckwÃ¤rts: wie viele Tage am StÃ¼ck war key == 0 (oder kein Eintrag)
    today = date.today()
    start = (today - timedelta(days=max_days - 1)).isoformat()
    with get_db_conn() as conn:
        rows = conn.execute(
            f"SELECT day, COALESCE({key}, 0) AS v FROM daily_log WHERE day BETWEEN ? AND ? ORDER BY day DESC",
            (start, today.isoformat()),
        ).fetchall()
    seen = {r["day"]: int(r["v"]) for r in rows}

    streak = 0
    for i in range(max_days):
        d = (today - timedelta(days=i)).isoformat()
        if seen.get(d, 0) == 0:
            streak += 1
        else:
            break
    return streak

def build_metrics():
    day = date.today().isoformat()
    rows_7 = _fetch_range(7)
    rows_14 = _fetch_range(14)
    rows_30 = _fetch_range(30)

    today_row = next((r for r in reversed(rows_30) if r.get("day") == day), None)

    m = {
        "day": day,
        "index_today": round(_compute_index([today_row]) if today_row else 0.0, 1),
        "index_7d": round(_compute_index(rows_7), 1),
        "index_30d": round(_compute_index(rows_30), 1),
        "reactive_ratio_14d": round(_reactive_ratio(rows_14), 3),
        "streak_no_kreativ_days": _streak_no("kreativ", 60),
        "streak_no_projekt_days": _streak_no("projekt", 60),
    }
    return m

def pick_trigger(m: dict):
    # selten & begrÃ¼ndet
    if m["index_7d"] < -25 and m["reactive_ratio_14d"] >= 0.65:
        return {
            "code": "reactive_dominates",
            "why": f'7T Index {m["index_7d"]}, Reaktiv14T {m["reactive_ratio_14d"]}',
            "severity": 3,
        }
    if m["streak_no_kreativ_days"] >= 14:
        return {
            "code": "no_creative_streak",
            "why": f'{m["streak_no_kreativ_days"]} Tage ohne dokumentierten Kreativwert',
            "severity": 2,
        }
    if m["streak_no_projekt_days"] >= 10 and m["index_30d"] <= 5:
        return {
            "code": "project_starvation",
            "why": f'{m["streak_no_projekt_days"]} Tage ohne dokumentierten Projektwert',
            "severity": 2,
        }
    return None



def _today_bounds() -> tuple[str, str]:
    today = date.today().isoformat()
    return today, f"{today}T23:59"

def _calendar_day_label(value: str) -> str:
    try:
        dt = datetime.fromisoformat(value)
        return dt.strftime("%H:%M")
    except Exception:
        return ""

def daily_task_summary(row) -> dict:
    task = todo_row_to_dict(row)
    return {
        "id": task.get("id"),
        "text": task.get("text") or "",
        "project": task.get("project") or "",
        "planned_time": task.get("planned_time") or "",
        "planned_end_time": task.get("planned_end_time") or "",
        "week_start": task.get("week_start") or "",
        "day": task.get("day"),
        "status": task.get("status") or "open",
        "blocked_by_title": task.get("blocked_by_title") or "",
        "focus_minutes": int(task.get("focus_minutes") or 0),
    }

def todo_task_date(task: dict) -> date | None:
    try:
        week = date.fromisoformat(str(task.get("week_start") or ""))
        day = task.get("day")
        if day is None:
            return None
        return week + timedelta(days=int(day))
    except Exception:
        return None

def planning_task_date_label(task: dict) -> str:
    task_date = todo_task_date(task)
    if not task_date:
        return "ohne Tag"
    today = date.today()
    if task_date == today:
        return "heute"
    if task_date == today + timedelta(days=1):
        return "morgen"
    return task_date.strftime("%d.%m.")

def planning_task_sort_key(task: dict):
    task_date = todo_task_date(task) or date.max
    planned = task.get("planned_time") or "99:99"
    return task_date.isoformat(), planned, int(task.get("sort_order") or 0), int(task.get("id") or 0)

def build_daily_overview() -> dict:
    today = date.today()
    today_iso = today.isoformat()
    week_start = week_start_for(today)
    day_no = today.weekday()

    with get_db_conn() as conn:
        todays_events = conn.execute(
            """
            SELECT id, title, type, project, starts_at, ends_at, all_day
            FROM calendar_events
            WHERE starts_at >= ? AND starts_at <= ?
            ORDER BY starts_at ASC, id ASC
            """,
            (today_iso, f"{today_iso}T23:59"),
        ).fetchall()

        today_tasks = conn.execute(
            todo_select_sql() + """
            WHERE t.week_start = ? AND t.day = ? AND t.status != 'done'
            GROUP BY t.id
            ORDER BY
              CASE WHEN t.planned_time IS NULL OR t.planned_time = '' THEN '99:99' ELSE t.planned_time END,
              t.sort_order ASC,
              t.id ASC
            LIMIT 8
            """,
            (week_start, day_no),
        ).fetchall()

        project_rows = conn.execute(
            """
            SELECT
              COALESCE(NULLIF(project, ''), 'Ohne Projekt') AS project,
              COUNT(*) AS total_tasks,
              SUM(CASE WHEN status = 'done' THEN 1 ELSE 0 END) AS done_tasks,
              SUM(CASE WHEN status IN ('open', 'in_progress', 'waiting', 'blocked') THEN 1 ELSE 0 END) AS open_tasks,
              SUM(CASE WHEN status = 'waiting' THEN 1 ELSE 0 END) AS waiting_tasks,
              SUM(CASE WHEN status = 'blocked' THEN 1 ELSE 0 END) AS blocked_tasks
            FROM todos
            GROUP BY COALESCE(NULLIF(project, ''), 'Ohne Projekt')
            HAVING total_tasks > 0
            ORDER BY open_tasks DESC, total_tasks DESC, project ASC
            LIMIT 6
            """
        ).fetchall()

        focus_rows = conn.execute(
            """
            SELECT COALESCE(NULLIF(t.project, ''), 'Ohne Projekt') AS project,
                   COALESCE(SUM(p.actual_minutes), 0) AS minutes
            FROM todos t
            LEFT JOIN pomodoro_sessions p ON p.todo_id = t.id
            GROUP BY COALESCE(NULLIF(t.project, ''), 'Ohne Projekt')
            """
        ).fetchall()

        next_rows = conn.execute(
            todo_select_sql() + """
            WHERE t.status != 'done'
              AND t.week_start IS NOT NULL
              AND t.day IS NOT NULL
            GROUP BY t.id
            ORDER BY
              t.week_start ASC,
              CASE WHEN t.day IS NULL THEN 8 ELSE t.day END,
              CASE WHEN t.planned_time IS NULL OR t.planned_time = '' THEN '99:99' ELSE t.planned_time END,
              t.sort_order ASC,
              t.id ASC
            LIMIT 8
            """
        ).fetchall()

    focus_by_project = {row["project"]: int(row["minutes"] or 0) for row in focus_rows}

    events = []
    for row in todays_events[:8]:
        item = dict(row)
        if item.get("all_day"):
            when = "ganztags"
        else:
            start = _calendar_day_label(item.get("starts_at") or "")
            end = _calendar_day_label(item.get("ends_at") or "")
            when = f"{start}-{end}" if start and end else start
        events.append({
            "title": item.get("title") or "Termin",
            "type": item.get("type") or "event",
            "project": item.get("project") or "",
            "when": when,
        })

    projects = []
    for row in project_rows:
        project = row["project"]
        total = int(row["total_tasks"] or 0)
        done = int(row["done_tasks"] or 0)
        open_count = int(row["open_tasks"] or 0)
        blocked = int(row["blocked_tasks"] or 0)
        waiting = int(row["waiting_tasks"] or 0) if "waiting_tasks" in row.keys() else 0
        projects.append({
            "name": project,
            "total_tasks": total,
            "done_tasks": done,
            "open_tasks": open_count,
            "waiting_tasks": waiting,
            "blocked_tasks": blocked,
            "progress": round(done / total * 100) if total else 0,
            "focus_minutes": focus_by_project.get(project, 0),
        })

    return {
        "today": {
            "events": events,
            "tasks": [daily_task_summary(row) for row in today_tasks],
        },
        "projects": projects,
        "next_tasks": [daily_task_summary(row) for row in next_rows],
    }

def build_planning_overview() -> dict:
    today = date.today()
    week_start = week_start_for(today)
    day_no = today.weekday()
    now_iso = datetime.now().isoformat(timespec="minutes")
    until = today + timedelta(days=7)
    until_iso = until.isoformat() + "T23:59"
    overview = build_daily_overview()

    with get_db_conn() as conn:
        upcoming_rows = conn.execute(
            """
            SELECT id, title, type, project, starts_at, ends_at, all_day, notes
            FROM calendar_events
            WHERE starts_at >= ? AND starts_at <= ?
            ORDER BY starts_at ASC, id ASC
            LIMIT 40
            """,
            (now_iso, until_iso),
        ).fetchall()
        open_task_rows = conn.execute(
            todo_select_sql() + """
            WHERE t.status != 'done'
            GROUP BY t.id
            ORDER BY
              t.week_start ASC,
              CASE WHEN t.day IS NULL THEN 8 ELSE t.day END,
              CASE WHEN t.planned_time IS NULL OR t.planned_time = '' THEN '99:99' ELSE t.planned_time END,
              t.sort_order ASC,
              t.id ASC
            LIMIT 80
            """
        ).fetchall()

    open_tasks = [todo_row_to_dict(row) for row in open_task_rows]
    upcoming_events = [dict(row) for row in upcoming_rows]
    focus_blocks = [event for event in upcoming_events if str(event.get("type") or "") == "focusblock"]
    today_events = overview.get("today", {}).get("events") or []
    today_tasks = overview.get("today", {}).get("tasks") or []

    today_plan = []
    for event in today_events:
        today_plan.append({
            "kind": "event",
            "time": event.get("when") or "",
            "title": event.get("title") or "Termin",
            "project": event.get("project") or "",
            "status": event.get("type") or "event",
        })
    for task in today_tasks:
        time_label = task.get("planned_time") or "ohne Zeit"
        if task.get("planned_end_time"):
            time_label = f"{task.get('planned_time') or ''}-{task.get('planned_end_time')}".strip("-")
        today_plan.append({
            "kind": "task",
            "time": time_label,
            "title": task.get("text") or "Aufgabe",
            "project": task.get("project") or "",
            "status": task.get("status") or "open",
            "blocked_by_title": task.get("blocked_by_title") or "",
        })
    today_plan.sort(key=lambda item: item.get("time") if item.get("time") != "ohne Zeit" else "99:99")

    tasks_by_project: dict[str, list[dict]] = {}
    for task in open_tasks:
        project = str(task.get("project") or "Ohne Projekt").strip() or "Ohne Projekt"
        tasks_by_project.setdefault(project, []).append(task)

    project_plans = []
    base_projects = {item.get("name"): dict(item) for item in overview.get("projects", []) if item.get("name")}
    for project, tasks in tasks_by_project.items():
        tasks.sort(key=planning_task_sort_key)
        unblocked = [task for task in tasks if str(task.get("status") or "") != "blocked" and not task.get("blocked_by_todo_id")]
        next_action = unblocked[0] if unblocked else (tasks[0] if tasks else None)
        base = base_projects.get(project, {})
        project_plans.append({
            "name": project,
            "open_tasks": int(base.get("open_tasks") or len(tasks)),
            "blocked_tasks": int(base.get("blocked_tasks") or sum(1 for task in tasks if str(task.get("status") or "") == "blocked")),
            "waiting_tasks": int(base.get("waiting_tasks") or sum(1 for task in tasks if str(task.get("status") or "") == "waiting")),
            "progress": int(base.get("progress") or 0),
            "focus_minutes": int(base.get("focus_minutes") or 0),
            "next_action": daily_task_summary(next_action) | {"day_label": planning_task_date_label(next_action)} if next_action else None,
            "next_tasks": [
                daily_task_summary(task) | {"day_label": planning_task_date_label(task)}
                for task in tasks[:5]
            ],
        })
    for project in project_plans:
        open_count = int(project.get("open_tasks") or 0)
        waiting_count = int(project.get("waiting_tasks") or 0)
        project["state"] = "parked" if open_count > 0 and waiting_count >= open_count else "active"
    project_plans.sort(key=lambda item: (-int(item.get("open_tasks") or 0), -int(item.get("blocked_tasks") or 0), item.get("name") or ""))

    blocked_tasks = [task for task in open_tasks if str(task.get("status") or "") == "blocked" or task.get("blocked_by_todo_id")]
    stale_tasks = [
        task
        for task in open_tasks
        if (todo_task_date(task) is not None and todo_task_date(task) < today)
        and str(task.get("status") or "") != "blocked"
    ]
    idle_projects = [
        project
        for project in project_plans
        if int(project.get("open_tasks") or 0) > 0 and int(project.get("focus_minutes") or 0) <= 0
    ]
    scheduled_open_tasks = [task for task in open_tasks if todo_task_date(task) is not None]
    next_unblocked = next((
        task for task in sorted(scheduled_open_tasks, key=planning_task_sort_key)
        if str(task.get("status") or "") != "blocked" and not task.get("blocked_by_todo_id")
    ), None)
    first_focus = focus_blocks[0] if focus_blocks else None
    time_slots = build_planning_time_slots(open_tasks, project_plans)
    next_action = {
        "kind": "none",
        "title": "Heute ist nichts geplant",
        "reason": "Im Projektvorrat kannst du bewusst eine Aufgabe auswählen und ihr ein Datum geben.",
        "task": None,
        "focus_block": None,
        "slot_hint": None,
    }
    if first_focus:
        next_action = {
            "kind": "focusblock",
            "title": first_focus.get("title") or first_focus.get("project") or "Fokusblock",
            "reason": "Naechster geplanter Fokusblock im Kalender.",
            "task": daily_task_summary(next_unblocked) | {"day_label": planning_task_date_label(next_unblocked)} if next_unblocked else None,
            "slot_hint": None,
            "focus_block": {
                "id": first_focus.get("id"),
                "project": first_focus.get("project") or "",
                "starts_at": first_focus.get("starts_at") or "",
                "ends_at": first_focus.get("ends_at") or "",
            },
        }
    elif next_unblocked:
        next_action = {
            "kind": "task",
            "title": next_unblocked.get("text") or "Naechste Aufgabe",
            "reason": "Erste offene, nicht blockierte Aufgabe nach Planungsreihenfolge.",
            "task": daily_task_summary(next_unblocked) | {"day_label": planning_task_date_label(next_unblocked)},
            "focus_block": None,
            "slot_hint": None,
        }
    task_id = ((next_action.get("task") or {}).get("id") if isinstance(next_action.get("task"), dict) else None)
    if task_id:
        slot_match = next(
            (
                suggestion.get("slot")
                for suggestion in time_slots.get("suggestions", [])
                if (suggestion.get("task") or {}).get("id") == task_id
            ),
            None,
        )
        if slot_match:
            next_action["slot_hint"] = slot_match
    recommendation = {
        "level": "stabil",
        "reason": "Tageslast wirkt ueberschaubar.",
        "next_step": "",
    }
    if len(today_plan) >= 8 or len(blocked_tasks) >= 3:
        recommendation["level"] = "vorsicht"
        recommendation["reason"] = f"{len(today_plan)} Punkte heute, {len(blocked_tasks)} blockierte Aufgaben."
    elif len(today_plan) >= 5 or blocked_tasks:
        recommendation["level"] = "achtsam"
        recommendation["reason"] = f"{len(today_plan)} Punkte heute, {len(blocked_tasks)} blockierte Aufgaben."
    if first_focus:
        recommendation["next_step"] = f"Naechsten Fokusblock nutzen: {first_focus.get('title') or first_focus.get('project') or 'Fokus'}."
    elif next_unblocked:
        recommendation["next_step"] = f"Naechster sinnvoller Schritt: {next_unblocked.get('text')}."
    else:
        recommendation["next_step"] = "Heute ist nichts geplant; im Projektvorrat bewusst etwas auswählen oder den Tag frei lassen."

    return {
        "date": today.isoformat(),
        "week_start": week_start,
        "today": {
            "weekday": day_no,
            "plan": today_plan,
            "events_count": len(today_events),
            "tasks_count": len(today_tasks),
        },
        "next_action": next_action,
        "projects": [project for project in project_plans if project.get("state") != "parked"][:12],
        "parked_projects": [project for project in project_plans if project.get("state") == "parked"][:12],
        "blocked_tasks": [
            daily_task_summary(task) | {"day_label": planning_task_date_label(task)}
            for task in sorted(blocked_tasks, key=planning_task_sort_key)[:12]
        ],
        "neglect": {
            "stale_tasks": [
                daily_task_summary(task) | {"day_label": planning_task_date_label(task)}
                for task in sorted(stale_tasks, key=planning_task_sort_key)[:12]
            ],
            "idle_projects": [
                {
                    "name": project.get("name"),
                    "open_tasks": project.get("open_tasks"),
                    "blocked_tasks": project.get("blocked_tasks"),
                    "next_action": project.get("next_action"),
                }
                for project in idle_projects[:8]
            ],
        },
        "upcoming_focus_blocks": [
            {
                "id": event.get("id"),
                "title": event.get("title") or event.get("project") or "Fokusblock",
                "project": event.get("project") or "",
                "starts_at": event.get("starts_at") or "",
                "ends_at": event.get("ends_at") or "",
            }
            for event in focus_blocks[:8]
        ],
        "time_slots": time_slots,
        "recommendation": recommendation,
    }

def build_agata_planning_layer_snapshot() -> dict:
    try:
        plan = build_planning_overview()
    except Exception as exc:
        return {
            "ok": False,
            "summary": "Planung gerade nicht lesbar",
            "error": f"{type(exc).__name__}: {exc}",
            "next_action": {},
            "suggestions": [],
            "free_by_day": [],
        }
    time_slots = plan.get("time_slots") if isinstance(plan.get("time_slots"), dict) else {}
    suggestions = [
        item
        for item in (time_slots.get("suggestions") or [])
        if isinstance(item, dict)
    ][:5]
    free_by_day = [
        item
        for item in (time_slots.get("free_by_day") or [])
        if isinstance(item, dict)
    ][:5]
    unscheduled = len(time_slots.get("unscheduled_tasks") or [])
    next_action = plan.get("next_action") if isinstance(plan.get("next_action"), dict) else {}
    next_title = str(next_action.get("title") or "").strip()
    next_slot = next_action.get("slot_hint") if isinstance(next_action.get("slot_hint"), dict) else {}
    if next_title and next_slot.get("label"):
        summary = f"{next_title}: freier Slot {next_slot.get('label')}"
    elif next_title:
        summary = f"Naechster Schritt: {next_title}"
    elif suggestions:
        task = suggestions[0].get("task") if isinstance(suggestions[0].get("task"), dict) else {}
        slot = suggestions[0].get("slot") if isinstance(suggestions[0].get("slot"), dict) else {}
        summary = f"{task.get('text') or 'Aufgabe'} passt in {slot.get('label') or 'einen freien Slot'}"
    else:
        summary = "Kein konkreter Planungsschritt offen"
    if unscheduled:
        summary += f"; {unscheduled} Aufgabe(n) ohne Zeit"
    return {
        "ok": True,
        "summary": summary,
        "date": plan.get("date"),
        "next_action": next_action,
        "recommendation": plan.get("recommendation") if isinstance(plan.get("recommendation"), dict) else {},
        "suggestions": suggestions,
        "free_by_day": free_by_day,
        "unscheduled_count": unscheduled,
    }

def _planning_day_label(value: str) -> str:
    try:
        dt = datetime.fromisoformat(value)
    except Exception:
        return ""
    today = date.today()
    if dt.date() == today:
        day_label = "heute"
    elif dt.date() == today + timedelta(days=1):
        day_label = "morgen"
    else:
        day_label = dt.strftime("%d.%m.")
    return f"{day_label} {dt.strftime('%H:%M')}"

def build_agata_planning_context() -> str:
    overview = build_daily_overview()
    today = date.today()
    now_iso = datetime.now().isoformat(timespec="minutes")
    until_iso = (today + timedelta(days=7)).isoformat() + "T23:59"

    with get_db_conn() as conn:
        upcoming_events = conn.execute(
            """
            SELECT title, type, project, starts_at, ends_at, all_day, notes
            FROM calendar_events
            WHERE starts_at >= ? AND starts_at <= ?
            ORDER BY starts_at ASC, id ASC
            LIMIT 10
            """,
            (now_iso, until_iso),
        ).fetchall()

    lines = []
    today_events = overview.get("today", {}).get("events") or []
    today_tasks = overview.get("today", {}).get("tasks") or []
    next_tasks = overview.get("next_tasks") or []
    projects = overview.get("projects") or []

    lines.append("Planungskontext aus HOMARA:")
    if today_events:
        lines.append("Heutige Termine:")
        for item in today_events[:6]:
            project = f" [{item.get('project')}]" if item.get("project") else ""
            lines.append(f"- {item.get('when')}: {item.get('title')}{project}")
    else:
        lines.append("Heutige Termine: keine eingetragen.")

    if today_tasks:
        lines.append("Heutige offene ToDos:")
        for item in today_tasks[:6]:
            time_part = item.get("planned_time") or "ohne Zeit"
            project = f" [{item.get('project')}]" if item.get("project") else ""
            status = item.get("status") or "open"
            lines.append(f"- {time_part}: {item.get('text')}{project} ({status})")
    else:
        lines.append("Heutige offene ToDos: keine geplant.")

    if upcoming_events:
        lines.append("Kommende Termine:")
        for row in upcoming_events[:8]:
            when = "ganztags" if row["all_day"] else _planning_day_label(row["starts_at"])
            project = f" [{row['project']}]" if row["project"] else ""
            lines.append(f"- {when}: {row['title']}{project}")

    if next_tasks:
        lines.append("Allgemein offene ToDos:")
        for item in next_tasks[:8]:
            project = f" [{item.get('project')}]" if item.get("project") else ""
            status = item.get("status") or "open"
            blocked = f", blockiert durch: {item.get('blocked_by_title')}" if item.get("blocked_by_title") else ""
            lines.append(f"- {item.get('text')}{project} ({status}{blocked})")

    if projects:
        lines.append("Projektlage:")
        for item in projects[:5]:
            lines.append(
                f"- {item.get('name')}: {item.get('open_tasks')} offen, "
                f"{item.get('blocked_tasks')} blockiert, {item.get('progress')}% erledigt"
            )

    plan = build_planning_overview()
    time_slots = plan.get("time_slots") if isinstance(plan.get("time_slots"), dict) else {}
    suggestions = time_slots.get("suggestions") if isinstance(time_slots.get("suggestions"), list) else []
    if suggestions:
        lines.append("Freie Zeitfenster mit Aufgabenbezug:")
        for item in suggestions[:5]:
            task = item.get("task") if isinstance(item.get("task"), dict) else {}
            slot = item.get("slot") if isinstance(item.get("slot"), dict) else {}
            if task.get("text") and slot.get("label"):
                project = f" [{task.get('project')}]" if task.get("project") else ""
                lines.append(f"- {slot.get('label')}: {task.get('text')}{project}")
    else:
        next_day = next((day for day in time_slots.get("free_by_day", []) if int(day.get("free_minutes") or 0) > 0), None)
        if next_day:
            lines.append(f"Freie Kapazitaet: {next_day.get('day_label')} ca. {next_day.get('free_minutes')} Minuten.")

    return "\n".join(lines)

def is_planning_question(text: str) -> bool:
    normalized = (text or "").lower()
    search = normalize_german_search_text(text)
    if any(
        phrase in search
        for phrase in (
            "was liegt heute an",
            "was steht heute an",
            "was ist heute dran",
            "was habe ich heute vor",
            "tagesplanung",
            "projektplanung",
        )
    ):
        return True
    has_planning_word = any(
        word in normalized
        for word in (
            "kalender",
            "termin",
            "termine",
            "todo",
            "todos",
            "to-do",
            "aufgabe",
            "aufgaben",
            "planung",
            "agenda",
        )
    )
    has_question_word = any(
        word in normalized
        for word in ("was", "welche", "welcher", "woran", "heute", "morgen", "steht", "offen", "an")
    )
    return has_planning_word and has_question_word

def build_agata_planning_base_reply(plan: dict) -> str:
    today_plan = plan.get("today", {}).get("plan") or []
    projects = plan.get("projects") or []
    blocked = plan.get("blocked_tasks") or []
    neglect = plan.get("neglect") or {}
    stale_tasks = neglect.get("stale_tasks") or []
    idle_projects = neglect.get("idle_projects") or []
    time_slots = plan.get("time_slots") if isinstance(plan.get("time_slots"), dict) else {}
    recommendation = plan.get("recommendation") or {}

    parts = []
    place_hint = current_user_place_planning_hint()
    if place_hint:
        parts.append(place_hint)

    if today_plan:
        items = []
        for item in today_plan[:8]:
            project = f" ({item.get('project')})" if item.get("project") else ""
            items.append(f"{item.get('time')}: {item.get('title')}{project}")
        parts.append("Tagesplanung: " + "; ".join(items) + ".")
    else:
        parts.append("Tagesplanung: Heute ist noch nichts fest geplant.")

    if projects:
        lines = []
        for project in projects[:5]:
            action = project.get("next_action") or {}
            action_text = action.get("text") or "kein naechster Schritt"
            lines.append(
                f"{project.get('name')}: {project.get('open_tasks')} offen, "
                f"{project.get('blocked_tasks')} blockiert, naechst: {action_text}"
            )
        parts.append("Projektplanung: " + "; ".join(lines) + ".")

    if blocked:
        parts.append(f"Blocker: {len(blocked)} offene Punkte sind blockiert. Erst den wichtigsten Blocker klaeren.")

    suggestions = time_slots.get("suggestions") if isinstance(time_slots.get("suggestions"), list) else []
    if suggestions:
        first = suggestions[0]
        task = first.get("task") if isinstance(first.get("task"), dict) else {}
        slot = first.get("slot") if isinstance(first.get("slot"), dict) else {}
        if task.get("text") and slot.get("label"):
            parts.append(f"Zeitslot: {task.get('text')} passt als Vorschlag in {slot.get('label')}.")
    elif time_slots.get("free_by_day"):
        next_day = next((day for day in time_slots.get("free_by_day", []) if int(day.get("free_minutes") or 0) > 0), None)
        if next_day:
            parts.append(f"Freie Kapazitaet: {next_day.get('day_label')} sind grob {next_day.get('free_minutes')} Minuten offen.")

    if stale_tasks:
        lazy = []
        for task in stale_tasks[:5]:
            project = f" ({task.get('project')})" if task.get("project") else ""
            lazy.append(f"{task.get('day_label')}: {task.get('text')}{project}")
        parts.append(
            "Faulheitsprotokoll, Abteilung charmante Realitaetspruefung: "
            "liegengeblieben ist " + "; ".join(lazy) + "."
        )
    elif idle_projects:
        lazy = []
        for project in idle_projects[:4]:
            action = project.get("next_action") or {}
            next_text = action.get("text") or "kein naechster Schritt gepflegt"
            lazy.append(f"{project.get('name')}: {project.get('open_tasks')} offen, 0 min Fokus, naechst: {next_text}")
        parts.append(
            "Faulheitsprotokoll, mit hochgezogener Augenbraue: "
            "diese Projekte haben offene Punkte, aber keine dokumentierte Fokuszeit: " + "; ".join(lazy) + "."
        )
    else:
        parts.append("Faulheitscheck: Keine ueberfaelligen offenen Aufgaben. Heute bekommst du dafuer ausnahmsweise keinen kleinen Tritt vors Schienbein.")

    if recommendation.get("next_step"):
        parts.append(f"Empfehlung ({recommendation.get('level', 'stabil')}): {recommendation.get('next_step')}")
    return "\n\n".join(parts)

def llm_planning_reply(plan: dict, base_reply: str) -> str | None:
    model = get_ollama_model()
    if not OLLAMA_URL or not model:
        return None
    system = (
        "Du bist Agata in HOMARA und formulierst eine Tagesplanung fuer Nutzer.\n"
        "Du bekommst einen fertigen Fakten-Basistext aus HOMARA.\n"
        "Regeln:\n"
        "- Erfinde keine Termine, Aufgaben, Projekte, Uhrzeiten oder Zahlen.\n"
        "- Nutze nur Fakten aus dem Basistext.\n"
        "- Die Aufgaben gehoeren Nutzer, nicht Agata.\n"
        "- Sprich Nutzer direkt mit du/dein an. Schreibe nie, dass Agata arbeitet, putzt oder Aufgaben erledigt.\n"
        "- Aus offenen Aufgaben werden keine offenen Projekte.\n"
        "- Keine Begruessung, kein 'Guten Morgen', kein 'Viel Erfolg'.\n"
        "- Kein Englisch.\n"
        "- Kurz, konkret, deutsch.\n"
        "- Humor: trocken, frech, liebevoll, mit kleinem Seitenhieb. Kein Motivationssprech.\n"
        "- Sage klar, was heute anliegt.\n"
        "- Sage klar, wo etwas liegengeblieben ist oder Fokuszeit fehlt.\n"
        "- Maximal 4 kurze Absaetze, keine Markdown-Liste.\n"
    )
    prompt = system + "\nBASISTEXT:\n" + base_reply[:1800]
    try:
        r = requests.post(
            OLLAMA_URL,
            json={
                "model": model,
                "prompt": prompt,
                "stream": False,
                "options": ollama_options(0.35, 360),
            },
            timeout=45,
        )
        r.raise_for_status()
        reply = re.sub(r"\s+\n", "\n", (r.json().get("response") or "").strip())
        if len(reply) < 40:
            return None
        if reply[-1:] not in {".", "!", "?"}:
            return None
        forbidden = (
            "als ki",
            "ich kann nicht",
            "keine daten",
            "keinen zugriff",
            "agata bei",
            "agata hat",
            "agata sollte",
            "agata muss",
            "agata wird",
            "agata arbeitet",
            "agata putzt",
            "offene projekte",
            "subsequent",
            "viel erfolg",
            "guten morgen",
            "good luck",
        )
        if any(marker in reply.lower() for marker in forbidden):
            return None
        return reply[:1800]
    except Exception as exc:
        log.warning("Ollama planning style failed: %s", type(exc).__name__)
        return None

def build_agata_planning_reply() -> str:
    plan = build_planning_overview()
    base_reply = build_agata_planning_base_reply(plan)
    return llm_planning_reply(plan, base_reply) or base_reply

CONFIRM_WORDS = {"ja", "jap", "jo", "okay", "ok", "mach", "mach das", "speichern", "eintragen", "anlegen", "loeschen", "lÃ¶schen", "ja loeschen", "ja lÃ¶schen", "mach weg", "passt"}
CANCEL_WORDS = {"nein", "no", "abbrechen", "vergiss es", "stop", "nicht speichern", "doch nicht", "cancel"}
CALENDAR_DAY_START_HOUR = 7
CALENDAR_DAY_END_HOUR = 22
CALENDAR_SERIES_MAX_EVENTS = 140
TODO_SERIES_MAX_TASKS = 140
WORKDAY_AFTER_BUFFER_MINUTES = 60
WORKDAY_AFTER_TODO_MAX_MINUTES = 60

def _normalize_action_text(text: str) -> str:
    return re.sub(r"\s+", " ", text or "").strip()

def is_action_confirmation(text: str) -> bool:
    normalized = _normalize_action_text(text).lower().rstrip(".!")
    return normalized in CONFIRM_WORDS

def is_action_cancel(text: str) -> bool:
    normalized = _normalize_action_text(text).lower().rstrip(".!")
    return normalized in CANCEL_WORDS

def parse_voice_action_date(text: str) -> date | None:
    normalized = _normalize_action_text(text).lower()
    today = date.today()
    if "uebermorgen" in normalized or "Ã¼bermorgen" in normalized:
        return today + timedelta(days=2)
    if "morgen" in normalized:
        return today + timedelta(days=1)
    if "heute" in normalized:
        return today

    iso_match = re.search(r"\b(20\d{2})-(\d{2})-(\d{2})\b", normalized)
    if iso_match:
        try:
            return date(int(iso_match.group(1)), int(iso_match.group(2)), int(iso_match.group(3)))
        except ValueError:
            return None

    day_match = re.search(r"\b(\d{1,2})\.(\d{1,2})(?:\.(\d{2,4})?)?(?=\D|$)", normalized)
    if day_match:
        year = today.year
        if day_match.group(3):
            raw_year = int(day_match.group(3))
            year = 2000 + raw_year if raw_year < 100 else raw_year
        try:
            parsed = date(year, int(day_match.group(2)), int(day_match.group(1)))
            if parsed < today - timedelta(days=2):
                parsed = date(year + 1, parsed.month, parsed.day)
            return parsed
        except ValueError:
            return None

    weekdays = {
        "montag": 0,
        "dienstag": 1,
        "mittwoch": 2,
        "donnerstag": 3,
        "freitag": 4,
        "samstag": 5,
        "sonntag": 6,
    }
    for name, index in weekdays.items():
        if re.search(rf"\b{name}\b", normalized):
            delta = (index - today.weekday()) % 7
            return today + timedelta(days=delta)
    return None

def parse_voice_action_times(text: str) -> tuple[str, str]:
    normalized = _normalize_action_text(text).lower()
    normalized = re.sub(r"\b20\d{2}-\d{2}-\d{2}\b", " ", normalized)
    normalized = re.sub(r"\b\d{1,2}\.\d{1,2}\.\d{2,4}\b", " ", normalized)
    normalized = re.sub(r"(?i)\b(?:am|den)\s+\d{1,2}\.\d{1,2}\.?\b", " ", normalized)
    range_match = re.search(
        r"\b(\d{1,2})(?::|\.|h)?(\d{2})?\s*(?:bis|-)\s*(\d{1,2})(?::|\.|h)?(\d{2})?\s*(?:uhr)?\b",
        normalized,
    )
    if range_match:
        start_hour = int(range_match.group(1))
        start_minute = int(range_match.group(2) or 0)
        end_hour = int(range_match.group(3))
        end_minute = int(range_match.group(4) or 0)
        if 0 <= start_hour <= 23 and 0 <= start_minute <= 59 and 0 <= end_hour <= 23 and 0 <= end_minute <= 59:
            return f"{start_hour:02d}:{start_minute:02d}", f"{end_hour:02d}:{end_minute:02d}"

    matches = re.findall(r"\b(\d{1,2})(?::|\.)(\d{2})\b|\b(\d{1,2})\s*uhr\b", normalized)
    times = []
    for hour_a, minute_a, hour_b in matches:
        hour = int(hour_a or hour_b)
        minute = int(minute_a or 0)
        if 0 <= hour <= 23 and 0 <= minute <= 59:
            times.append(f"{hour:02d}:{minute:02d}")
    if len(times) >= 2:
        return times[0], times[1]
    if len(times) == 1:
        return times[0], ""
    return "", ""

def _bounded_duration_minutes(minutes: int | None) -> int | None:
    if minutes is None:
        return None
    if minutes < 5 or minutes > (CALENDAR_DAY_END_HOUR - CALENDAR_DAY_START_HOUR) * 60:
        return None
    return minutes

def parse_voice_duration_minutes(text: str, default: int | None = None) -> int | None:
    search = normalize_german_search_text(_normalize_action_text(text))
    if re.search(r"\b(?:eineinhalb|anderthalb)\s+stunden?\b", search):
        return 90
    if re.search(r"\b(?:eine|ein|ne)\s+halbe\s+stunde\b|\bhalbe\s+stunde\b", search):
        return 30
    if re.search(r"\bviertelstunde\b|\bviertel\s+stunde\b", search):
        return 15
    if re.search(r"\b(?:eine|ein|ne)\s+stunde\b", search):
        return 60

    minute_match = re.search(r"\b(\d{1,3})\s*(?:min|minute|minuten)\b", search)
    if minute_match:
        return _bounded_duration_minutes(int(minute_match.group(1)))

    hour_match = re.search(r"\b(\d{1,2}(?:[,.]\d{1,2})?)\s*(?:h|std|stunde|stunden)\b", search)
    if hour_match:
        raw = hour_match.group(1).replace(",", ".")
        try:
            return _bounded_duration_minutes(int(round(float(raw) * 60)))
        except ValueError:
            return default
    return default

def _ceil_datetime_to_minutes(value: datetime, minutes: int = 15) -> datetime:
    clean = value.replace(second=0, microsecond=0)
    if value.second or value.microsecond:
        clean += timedelta(minutes=1)
    remainder = clean.minute % minutes
    if remainder:
        clean += timedelta(minutes=minutes - remainder)
    return clean

def is_calendar_lookup_request(text: str) -> bool:
    search = normalize_german_search_text(text)
    create_words = ("trag", "trage", "leg", "lege", "erstelle", "erstell", "block", "blocke", "speicher", "speichere")
    if any(word in search for word in create_words):
        return False
    has_calendar = any(word in search for word in ("kalender", "termin", "termine", "agenda"))
    lookup_words = (
        "check",
        "pruef",
        "pruefe",
        "schau",
        "zeige",
        "zeig",
        "guck",
        "was steht",
        "was habe",
        "was hab",
        "was liegt",
        "was ist heute",
        "was ist morgen",
    )
    compact = re.sub(r"\s+", " ", search).strip(" .!?")
    direct_phrases = {"kalender heute", "termine heute", "kalender morgen", "termine morgen", "mein kalender heute", "meine termine heute"}
    return has_calendar and (any(word in search for word in lookup_words) or compact in direct_phrases)

def is_calendar_lookup_followup(text: str, history=None) -> bool:
    if not parse_voice_action_date(text):
        return False
    normalized = normalize_german_search_text(text).strip(" .!?")
    if len(normalized.split()) > 3:
        return False
    for item in reversed(clean_voice_history(history or [])[-6:]):
        role = item.get("role")
        content = item.get("text") or ""
        search = normalize_german_search_text(content)
        if role == "user" and is_calendar_lookup_request(content):
            return True
        if role == "agata" and "ich brauche dafuer noch einen tag" in search:
            return True
        if role == "agata" and "sag mir zum beispiel heute" in search and "morgen" in search:
            return True
    return False

def _calendar_lookup_day_label(day: date) -> str:
    today = date.today()
    if day == today:
        return "heute"
    if day == today + timedelta(days=1):
        return "morgen"
    return day.strftime("%d.%m.%Y")

def build_calendar_lookup_reply(day: date) -> str:
    start = day.isoformat()
    end = f"{day.isoformat()}T23:59"
    with get_db_conn() as conn:
        rows = conn.execute(
            """
            SELECT title, type, project, starts_at, ends_at, all_day
            FROM calendar_events
            WHERE starts_at >= ? AND starts_at <= ?
            ORDER BY starts_at ASC, id ASC
            LIMIT 12
            """,
            (start, end),
        ).fetchall()
    label = _calendar_lookup_day_label(day)
    if not rows:
        return f"Kalender {label}: keine Termine eingetragen."
    lines = [f"Kalender {label}:"]
    for row in rows:
        if row["all_day"]:
            when = "ganztags"
        else:
            start_label = _calendar_day_label(row["starts_at"] or "")
            end_label = _calendar_day_label(row["ends_at"] or "")
            when = f"{start_label}-{end_label}" if start_label and end_label else start_label or "ohne Uhrzeit"
        project = f" [{row['project']}]" if row["project"] else ""
        lines.append(f"- {when}: {row['title']}{project}")
    return "\n".join(lines)

def build_calendar_lookup_direct_reply(prompt: str, history=None) -> str | None:
    if not (is_calendar_lookup_request(prompt) or is_calendar_lookup_followup(prompt, history)):
        return None
    action_date = parse_voice_action_date(prompt)
    if not action_date:
        return "Ich brauche dafuer noch einen Tag. Sag mir zum Beispiel heute, morgen oder Freitag dazu."
    return build_calendar_lookup_reply(action_date)

def _strip_action_noise(text: str) -> str:
    cleaned = _normalize_action_text(text)
    cleaned = re.sub(r"(?i)\bin\s+den\s+kalender\b", " ", cleaned)
    cleaned = re.sub(r"\b20\d{2}-\d{2}-\d{2}\b", " ", cleaned)
    cleaned = re.sub(r"\b\d{1,2}\.\d{1,2}\.\d{2,4}\b", " ", cleaned)
    cleaned = re.sub(r"(?i)\b(?:am|den)\s+\d{1,2}\.\d{1,2}\.?\b", " ", cleaned)
    cleaned = re.sub(r"\b\d{1,2}(?::|\.)\d{2}\s*(?:bis|-)\s*\d{1,2}(?::|\.)\d{2}\b", " ", cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(r"\b\d{1,2}\s*uhr\s*(?:bis|-)\s*\d{1,2}\s*uhr\b", " ", cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(r"\b\d{1,2}\s*(?:bis|-)\s*\d{1,2}\s*uhr\b", " ", cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(r"(?i)\b\d{1,3}(?:[,.]\d{1,2})?\s*(?:min|minute|minuten|h|std|stunde|stunden)\b", " ", cleaned)
    cleaned = re.sub(r"(?i)\b(?:eineinhalb|anderthalb|halbe|viertel|eine|ein|ne)\s+stunden?\b", " ", cleaned)
    cleaned = re.sub(r"(?i)\b(?:eine|ein|ne)\s+halbe\s+stunde\b|\bviertelstunde\b", " ", cleaned)
    cleaned = re.sub(r"(?i)\b(agata|bitte|mir|f(?:ue|\u00fc)r|fÃ¼r|fuer mich|fÃ¼r mich|einen|eine|einem|einer|den|der|die|das|mit|dann|ihn|sie|es|kommenden?|kommender|kommendes|kommensen)\b", " ", cleaned)
    cleaned = re.sub(r"(?i)\b(leg|lege|mach|mache|erstell|erstelle|trag|trage|block|blocke|plane|planen|einplan|einplane|terminier|terminiere|such|suche|find|finde|reservier|reserviere|speicher|speichere|loesch|loesche|loeschen|l(?:oe|\u00f6)sch(?:e|en)?|entfern|entferne|entfernen|streich|streiche|streichen|delete)\b", " ", cleaned)
    cleaned = re.sub(r"(?i)\b(todo|to-do|aufgabe|termin|kalender|kalendereintrag|eintrag|slot|slots|zeitfenster|luecke|lucke|an|ein|in homara)\b", " ", cleaned)
    cleaned = re.sub(r"(?i)\b(?:freien?|freie|freier|passenden?|naechsten?|n[aä]chsten?)\b", " ", cleaned)
    cleaned = re.sub(r"(?i)\b(heute|morgen|uebermorgen|Ã¼bermorgen|montag|dienstag|mittwoch|donnerstag|freitag|samstag|sonntag)\b", " ", cleaned)
    cleaned = re.sub(r"\b\d{1,2}(?::|\.)\d{2}\b|\b\d{1,2}\s*uhr\b", " ", cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(r"(?i)\b(von|um|bis|ab|am|uhr)\b", " ", cleaned)
    cleaned = re.sub(r"\s+", " ", cleaned).strip(" :,-.")
    return cleaned

def extract_action_title(text: str) -> str:
    label_match = re.search(r"(?<!\d):\s*(.+)$", text)
    if label_match:
        tail = label_match.group(1).strip()
        if tail:
            return tail[:180]
    return _strip_action_noise(text)[:180]

def extract_action_project(title: str) -> tuple[str, str]:
    if ":" in title:
        project, rest = [part.strip() for part in title.split(":", 1)]
        if project and rest and len(project) <= 40:
            return project, rest
    match = re.match(r"^([A-ZÃ„Ã–Ãœ0-9][A-Za-zÃ„Ã–ÃœÃ¤Ã¶Ã¼ÃŸ0-9_-]{2,24})\s+(.+)$", title)
    if match and match.group(1).upper() in {"EXAMPLEAPP", "HOMARA", "SAP", "EXAMPLECO"}:
        return match.group(1), match.group(2).strip()
    return "", title

def is_calendar_delete_request(text: str) -> bool:
    search = normalize_german_search_text(text)
    delete_words = ("loesch", "loesche", "loeschen", "entfern", "entferne", "entfernen", "streich", "streiche", "streichen", "delete")
    calendar_words = ("termin", "termine", "kalender", "kalendereintrag", "eintrag", "fokusblock")
    other_domains = ("todo", "to-do", "aufgabe", "aufgaben", "notiz", "notizen", "einkauf", "einkaufsliste", "einkaufszettel")
    if not any(word in search for word in delete_words):
        return False
    if any(word in search for word in other_domains):
        return False
    title = extract_action_title(text)
    return any(word in search for word in calendar_words) or parse_voice_action_date(text) is not None or len(title) >= 3

def is_calendar_delete_followup(text: str) -> bool:
    search = normalize_german_search_text(text)
    if not any(word in search for word in ("loesch", "loesche", "loeschen", "entfern", "entferne", "entfernen", "streich", "streiche", "streichen")):
        return False
    return any(word in search for word in ("ihn", "den", "diesen", "den termin", "das", "weg", "dann"))

def calendar_delete_context_text(text: str, history=None) -> str:
    if is_calendar_delete_request(text):
        return text
    if not is_calendar_delete_followup(text):
        return ""

    for item in reversed(clean_voice_history(history or [])[-10:]):
        role = item.get("role")
        content = item.get("text") or ""
        if role == "agata":
            header = re.search(r"Kalender\s+(\d{2})\.(\d{2})\.(\d{4})\s*:\s*(.+)$", content, flags=re.IGNORECASE | re.DOTALL)
            event = re.search(r"-\s*(?:ganztags|\d{2}:\d{2}(?:-\d{2}:\d{2})?)\s*:\s*([^\n]+)", content)
            if header and event:
                day = f"{header.group(1)}.{header.group(2)}.{header.group(3)}"
                title = event.group(1).strip(" .,:;-")
                if title:
                    return f"Loesche Termin {title} am {day}"
        if role == "user" and content != text and is_calendar_delete_request(content):
            return content
    return ""

def format_calendar_event_brief(event: dict) -> str:
    starts_at = str(event.get("starts_at") or "")
    ends_at = str(event.get("ends_at") or "")
    date_label = starts_at[:10] or "ohne Datum"
    if event.get("all_day"):
        when = f"{date_label}, ganztags"
    else:
        start_label = _calendar_day_label(starts_at)
        end_label = _calendar_day_label(ends_at)
        time_part = f"{start_label}-{end_label}" if start_label and end_label else start_label or "ohne Uhrzeit"
        when = f"{date_label}, {time_part}"
    project = f" [{event.get('project')}]" if event.get("project") else ""
    return f"{when}: {event.get('title')}{project}"

def _calendar_delete_query_score(event: dict, query: str) -> int:
    needle = normalize_german_search_text(query)
    needle = re.sub(r"\s+", " ", needle).strip()
    if not needle:
        return 0
    haystack = normalize_german_search_text(" ".join(str(event.get(key) or "") for key in ("title", "project", "type", "notes")))
    if needle in haystack:
        return 100 + min(len(needle), 40)
    ignored = {"loesch", "loesche", "loeschen", "termin", "termine", "kalender", "am", "den", "der", "die", "das", "mit", "fuer", "fur"}
    tokens = [token for token in re.findall(r"[a-z0-9]+", needle) if len(token) >= 3 and token not in ignored]
    if not tokens:
        return 0
    hay_tokens = [token for token in re.findall(r"[a-z0-9]+", haystack) if len(token) >= 3]
    score = 0
    for token in tokens:
        if token in haystack:
            score += 25
            continue
        best = max((difflib.SequenceMatcher(None, token, hay_token).ratio() for hay_token in hay_tokens), default=0.0)
        if best >= 0.78:
            score += 18
    return score

def find_calendar_delete_candidates(text: str) -> list[dict]:
    action_date = parse_voice_action_date(text)
    start_time, _ = parse_voice_action_times(text)
    query = extract_action_title(text)
    if action_date:
        range_start = action_date.isoformat()
        range_end = f"{action_date.isoformat()}T23:59"
    else:
        range_start = date.today().isoformat()
        range_end = f"{(date.today() + timedelta(days=30)).isoformat()}T23:59"

    with get_db_conn() as conn:
        rows = conn.execute(
            """
            SELECT id, title, type, project, starts_at, ends_at, all_day, notes
            FROM calendar_events
            WHERE starts_at >= ? AND starts_at <= ?
            ORDER BY starts_at ASC, id ASC
            LIMIT 80
            """,
            (range_start, range_end),
        ).fetchall()

    scored = []
    for row in rows:
        event = dict(row)
        score = 0
        if start_time:
            start_label = _calendar_day_label(event.get("starts_at") or "")
            end_label = _calendar_day_label(event.get("ends_at") or "")
            if start_label == start_time:
                score += 90
            elif start_label and end_label and start_label <= start_time <= end_label:
                score += 55
            elif not query:
                continue

        if query:
            query_score = _calendar_delete_query_score(event, query)
            if query_score <= 0:
                continue
            score += query_score
        elif not action_date and not start_time:
            continue

        if action_date:
            score += 20
        event["_delete_score"] = score
        scored.append(event)

    return sorted(scored, key=lambda item: (-int(item.get("_delete_score") or 0), str(item.get("starts_at") or ""), int(item.get("id") or 0)))

def build_calendar_delete_action(text: str) -> dict:
    candidates = find_calendar_delete_candidates(text)
    if not candidates:
        return {
            "type": "missing",
            "reply": "Ich kann Termine loeschen, aber ich finde keinen eindeutigen Treffer. Sag mir bitte Titel plus Tag oder Uhrzeit, zum Beispiel: Loesche Termin Zahnarzt heute 15 Uhr.",
        }
    if len(candidates) > 1:
        lines = ["Ich habe mehrere passende Termine gefunden. Welchen davon soll ich loeschen?"]
        for event in candidates[:5]:
            lines.append(f"- {format_calendar_event_brief(event)}")
        return {"type": "missing", "reply": "\n".join(lines)}
    event = candidates[0]
    return {
        "type": "calendar_delete",
        "payload": {
            "ids": [int(event["id"])],
            "events": [{
                "id": int(event["id"]),
                "title": event.get("title") or "",
                "project": event.get("project") or "",
                "starts_at": event.get("starts_at") or "",
                "ends_at": event.get("ends_at") or "",
                "all_day": bool(event.get("all_day")),
            }],
        },
    }

def is_todo_delete_request(text: str) -> bool:
    search = normalize_german_search_text(text)
    delete_words = ("loesch", "loesche", "loeschen", "entfern", "entferne", "entfernen", "streich", "streiche", "streichen", "delete")
    todo_words = ("todo", "to-do", "aufgabe", "aufgaben")
    calendar_words = ("termin", "termine", "kalender", "kalendereintrag", "fokusblock")
    if not any(word in search for word in delete_words):
        return False
    if any(word in search for word in calendar_words):
        return False
    return any(word in search for word in todo_words)

def format_todo_brief(todo: dict) -> str:
    week_start_raw = str(todo.get("week_start") or "")
    try:
        task_day = datetime.strptime(week_start_raw, "%Y-%m-%d").date() + timedelta(days=int(todo.get("day") or 0))
        day_label = task_day.strftime("%d.%m.%Y")
    except Exception:
        day_label = "ohne Tag"
    time_label = ""
    if todo.get("planned_time") and todo.get("planned_end_time"):
        time_label = f", {todo.get('planned_time')}-{todo.get('planned_end_time')}"
    elif todo.get("planned_time"):
        time_label = f", {todo.get('planned_time')}"
    project = f" [{todo.get('project')}]" if todo.get("project") else ""
    return f"{day_label}{time_label}: {todo.get('text')}{project}"

def _todo_delete_query_score(todo: dict, query: str) -> int:
    needle = normalize_german_search_text(query)
    needle = re.sub(r"\s+", " ", needle).strip()
    if not needle:
        return 0
    haystack = normalize_german_search_text(" ".join(str(todo.get(key) or "") for key in ("text", "project", "status")))
    if needle in haystack:
        return 100 + min(len(needle), 40)
    ignored = {"loesch", "loesche", "loeschen", "todo", "aufgabe", "aufgaben", "am", "den", "der", "die", "das", "mit", "fuer", "fur"}
    tokens = [token for token in re.findall(r"[a-z0-9]+", needle) if len(token) >= 3 and token not in ignored]
    if not tokens:
        return 0
    hay_tokens = [token for token in re.findall(r"[a-z0-9]+", haystack) if len(token) >= 3]
    score = 0
    for token in tokens:
        if token in haystack:
            score += 25
            continue
        best = max((difflib.SequenceMatcher(None, token, hay_token).ratio() for hay_token in hay_tokens), default=0.0)
        if best >= 0.78:
            score += 18
    return score

def find_todo_delete_candidates(text: str) -> list[dict]:
    action_date = parse_voice_action_date(text)
    query = extract_action_title(text)
    params = []
    where = ["t.status != 'done'"]
    if action_date:
        where.append("t.week_start = ?")
        where.append("t.day = ?")
        params.extend([week_start_for(action_date), action_date.weekday()])
    with get_db_conn() as conn:
        rows = conn.execute(
            todo_select_sql() + f"""
            WHERE {' AND '.join(where)}
            GROUP BY t.id
            ORDER BY
              t.week_start ASC,
              CASE WHEN t.day IS NULL THEN 8 ELSE t.day END,
              CASE WHEN t.planned_time IS NULL OR t.planned_time = '' THEN '99:99' ELSE t.planned_time END,
              t.sort_order ASC,
              t.id ASC
            LIMIT 160
            """,
            params,
        ).fetchall()

    scored = []
    for row in rows:
        todo = todo_row_to_dict(row)
        score = 0
        if query:
            query_score = _todo_delete_query_score(todo, query)
            if query_score <= 0:
                continue
            score += query_score
        elif not action_date:
            continue
        if action_date:
            score += 20
        todo["_delete_score"] = score
        scored.append(todo)
    return sorted(scored, key=lambda item: (-int(item.get("_delete_score") or 0), str(item.get("week_start") or ""), int(item.get("day") or 0), int(item.get("id") or 0)))

def build_todo_delete_action(text: str) -> dict:
    candidates = find_todo_delete_candidates(text)
    if not candidates:
        return {
            "type": "missing",
            "reply": "Ich kann ToDos loeschen, aber ich finde keinen eindeutigen Treffer. Sag mir bitte Titel plus Tag, zum Beispiel: Loesche Aufgabe Einkauf morgen.",
        }
    if len(candidates) > 1:
        lines = ["Ich habe mehrere passende ToDos gefunden. Welches davon soll ich loeschen?"]
        for todo in candidates[:5]:
            lines.append(f"- {format_todo_brief(todo)}")
        return {"type": "missing", "reply": "\n".join(lines)}
    todo = candidates[0]
    return {
        "type": "todo_delete",
        "payload": {
            "ids": [int(todo["id"])],
            "todos": [{
                "id": int(todo["id"]),
                "text": todo.get("text") or "",
                "project": todo.get("project") or "",
                "week_start": todo.get("week_start") or "",
                "day": todo.get("day"),
                "planned_time": todo.get("planned_time") or "",
                "planned_end_time": todo.get("planned_end_time") or "",
            }],
        },
    }

def extract_project_plan_title(text: str) -> str:
    clean = _normalize_action_text(text)
    patterns = (
        r"(?i)\b(?:plane|plan|mach|mache|erstell|erstelle|bau|baue)\s+(?:mir\s+)?(.+?\s+(?:lernen|verstehen|einarbeiten))(?:\s+als\s+(?:aufgabenplanung|projektplanung|lernplan|todos?|to-dos?))?\b",
        r"(?i)\b(?:plane|plan|mach|mache|erstell|erstelle|bau|baue)\s+(?:mir\s+)?(?:eine\s+)?(?:aufgabenplanung|projektplanung|lernplan|plan)\s+(?:fuer|fÃ¼r|zu|zum|ueber|Ã¼ber)?\s*(.+)$",
        r"(?i)\b(?:aufgabenplanung|projektplanung|lernplan)\s+(?:fuer|fÃ¼r|zu|zum|ueber|Ã¼ber)?\s*(.+)$",
        r"(?i)\b(.+?)\s+(?:lernen|verstehen|einarbeiten)\s+(?:planen|als\s+aufgaben|in\s+aufgaben)\b",
    )
    for pattern in patterns:
        match = re.search(pattern, clean)
        if match:
            candidate = match.group(1).strip(" .,:;-")
            candidate = re.sub(r"(?i)\b(?:bitte|agata|mir|mal|in\s+homara|als\s+todos?|als\s+to-dos?|machen|anlegen|speichern)\b", " ", candidate)
            candidate = re.sub(r"\s+", " ", candidate).strip(" .,:;-")
            if len(candidate) >= 3:
                return candidate[:80]
    return ""

def build_project_plan_action(project: str, description: str = "") -> dict:
    start_day = date.today() + timedelta(days=1)
    tasks = llm_plan_project_tasks(project, description)
    payload_tasks = []
    for idx, item in enumerate(tasks[:8]):
        task_day = start_day + timedelta(days=idx // 2)
        text = str(item.get("text") or "").strip()
        if text.lower().startswith(project.lower()):
            todo_text = text
        else:
            todo_text = f"{project}: {text}"
        payload_tasks.append({
            "text": todo_text[:180],
            "project": project,
            "planned_time": "",
            "planned_end_time": "",
            "week_start": week_start_for(task_day),
            "day": task_day.weekday(),
            "status": "open",
            "sort_order": (idx + 1) * 10,
            "duration_minutes": item.get("duration_minutes") or 30,
        })
    if not payload_tasks:
        raise ValueError("Agata konnte keine Aufgaben planen.")
    payload_tasks, unscheduled = schedule_project_plan_tasks(project, payload_tasks, description)
    return {
        "type": "todo_bulk_create",
        "payload": {
            "project": project,
            "description": description,
            "tasks": payload_tasks,
            "unscheduled_count": unscheduled,
        },
    }

def build_reschedule_stale_action(limit: int = 6) -> dict | None:
    plan = build_planning_overview()
    stale = ((plan.get("neglect") or {}).get("stale_tasks") or [])[:limit]
    if not stale:
        return {"type": "missing", "reply": "Da ist gerade nichts Ueberfaelliges zum Verschieben. Frecherweise also kein Aufraeumdrama."}
    start_day = date.today() + timedelta(days=1)
    moves = []
    for idx, task in enumerate(stale):
        target_day = start_day + timedelta(days=idx // 2)
        moves.append({
            "id": task.get("id"),
            "text": task.get("text"),
            "project": task.get("project") or "",
            "from": task.get("day_label") or "",
            "week_start": week_start_for(target_day),
            "day": target_day.weekday(),
            "to": target_day.isoformat(),
        })
    return {"type": "todo_reschedule", "payload": {"moves": moves}}

def is_focus_reschedule_request(text: str) -> bool:
    search = normalize_german_search_text(text)
    if "fokusblock abgeschlossen" in search or "fokus abgeschlossen" in search:
        return False
    has_focus = any(marker in search for marker in ("fokus", "focus"))
    has_move = any(marker in search for marker in ("verschieb", "verschiebe", "wechsel", "wechsle", "neu plan", "neuplan", "plane neu", "umplan", "auf "))
    return has_focus and has_move

def _canonical_project_name(name: str) -> str:
    clean = re.sub(r"\s+", " ", str(name or "")).strip(" .,:;-")
    if not clean:
        return ""
    search = normalize_german_search_text(clean)
    with get_db_conn() as conn:
        rows = conn.execute(
            """
            SELECT project
            FROM todos
            WHERE project != ''
            GROUP BY project
            ORDER BY COUNT(*) DESC, project ASC
            """
        ).fetchall()
    for row in rows:
        project = str(row["project"] or "").strip()
        if normalize_german_search_text(project) == search:
            return project
    if search == "exampleco":
        return "EXAMPLECO"
    if search == "exampleapp":
        return "EXAMPLEAPP"
    return clean[:80]

def extract_focus_target_project(text: str) -> str:
    clean = _normalize_action_text(text)
    patterns = (
        r"(?i)\bfokus\s+(?:heute\s+)?(?:auf|zu|fuer|für)\s+(.+)$",
        r"(?i)\b(?:verschieb|verschiebe|wechsel|wechsle|plane|plan)\w*\s+(?:meinen\s+)?fokus\s+(?:heute\s+)?(?:auf|zu|fuer|für)\s+(.+)$",
        r"(?i)\b(?:auf|zu|fuer|für)\s+([A-Za-zÄÖÜäöüß0-9 _-]{2,80})\s+(?:umplanen|wechseln|verschieben)\b",
    )
    for pattern in patterns:
        match = re.search(pattern, clean)
        if match:
            candidate = re.sub(r"(?i)\b(?:heute|morgen|bitte|mal|neu|umplanen|wechseln|verschieben|in\s+homara)\b", " ", match.group(1))
            candidate = re.sub(r"\s+", " ", candidate).strip(" .,:;-")
            if candidate:
                return _canonical_project_name(candidate)
    return ""

def _next_unblocked_workday(conn, start_day: date) -> date:
    candidate = start_day
    for _ in range(30):
        blockers = _calendar_all_day_blocker_dates(conn, candidate, candidate)
        if candidate.weekday() < 5 and candidate.isoformat() not in blockers:
            return candidate
        candidate += timedelta(days=1)
    return start_day

def _format_move_target(move: dict) -> str:
    target_day = datetime.strptime(move["week_start"], "%Y-%m-%d").date() + timedelta(days=int(move["day"]))
    if move.get("planned_time") and move.get("planned_end_time"):
        return f"{target_day.strftime('%d.%m.%Y')} {move['planned_time']}-{move['planned_end_time']}"
    return f"{target_day.strftime('%d.%m.%Y')} ohne Uhrzeit"

def build_focus_reschedule_action(text: str) -> dict | None:
    target_project = extract_focus_target_project(text)
    if not target_project:
        return {"type": "missing", "reply": "Ich kann den Fokus neu planen, aber mir fehlt das Zielprojekt. Sag zum Beispiel: Verschiebe meinen Fokus heute auf EXAMPLEAPP."}

    focus_day = parse_voice_action_date(text) or date.today()
    week_start = week_start_for(focus_day)
    ignore_ids: set[int] = set()
    moves = []
    parked = []
    scheduled = []
    extra_busy: list[tuple[datetime, datetime]] = []
    duration = parse_voice_duration_minutes(text, default=30) or 30
    duration = max(15, min(90, int(duration)))

    with get_db_conn() as conn:
        old_rows = conn.execute(
            """
            SELECT id, text, project, week_start, day, planned_time, planned_end_time, sort_order
            FROM todos
            WHERE status = 'open'
              AND week_start = ?
              AND day = ?
              AND planned_time != ''
              AND planned_end_time != ''
              AND lower(project) != lower(?)
            ORDER BY planned_time ASC, sort_order ASC, id ASC
            LIMIT 8
            """,
            (week_start, focus_day.weekday(), target_project),
        ).fetchall()
        later_day = _next_unblocked_workday(conn, focus_day + timedelta(days=1))
        for row in old_rows:
            ignore_ids.add(int(row["id"]))
            move = {
                "id": int(row["id"]),
                "text": row["text"],
                "project": row["project"] or "",
                "from": f"{focus_day.isoformat()} {row['planned_time']}-{row['planned_end_time']}",
                "week_start": week_start_for(later_day),
                "day": later_day.weekday(),
                "planned_time": "",
                "planned_end_time": "",
                "reason": "old_focus",
            }
            moves.append(move)
            parked.append(move)

        target_rows = conn.execute(
            """
            SELECT id, text, project, week_start, day, planned_time, planned_end_time, sort_order
            FROM todos
            WHERE status = 'open'
              AND lower(project) = lower(?)
            ORDER BY
              CASE WHEN week_start = ? AND day = ? THEN 0 ELSE 1 END,
              week_start ASC,
              day ASC,
              CASE WHEN planned_time = '' THEN '99:99' ELSE planned_time END,
              sort_order ASC,
              id ASC
            LIMIT 10
            """,
            (target_project, week_start, focus_day.weekday()),
        ).fetchall()

        for row in target_rows:
            if int(row["id"]) in ignore_ids:
                continue
            already_today = row["week_start"] == week_start and int(row["day"]) == focus_day.weekday() and row["planned_time"] and row["planned_end_time"]
            if already_today:
                continue
            slot = find_todo_free_slot(focus_day, duration, target_project, extra_busy, ignore_ids)
            target_day = focus_day
            reason = "target_today"
            if not slot:
                for offset in range(1, 11):
                    candidate = _next_unblocked_workday(conn, focus_day + timedelta(days=offset))
                    slot = find_todo_free_slot(candidate, duration, target_project, extra_busy)
                    if slot:
                        target_day = candidate
                        reason = "target_later"
                        break
            if not slot:
                target_day = _next_unblocked_workday(conn, focus_day + timedelta(days=1))
                move = {
                    "id": int(row["id"]),
                    "text": row["text"],
                    "project": row["project"] or "",
                    "from": f"{row['week_start']} Tag {row['day']}",
                    "week_start": week_start_for(target_day),
                    "day": target_day.weekday(),
                    "planned_time": "",
                    "planned_end_time": "",
                    "reason": "target_unscheduled",
                }
                moves.append(move)
                parked.append(move)
                continue
            start_dt = parse_calendar_datetime(slot["starts_at"], "Start")
            end_dt = parse_calendar_datetime(slot["ends_at"], "Ende")
            extra_busy.append((start_dt, end_dt))
            move = {
                "id": int(row["id"]),
                "text": row["text"],
                "project": row["project"] or "",
                "from": f"{row['week_start']} Tag {row['day']}" + (f" {row['planned_time']}-{row['planned_end_time']}" if row["planned_time"] and row["planned_end_time"] else ""),
                "week_start": week_start_for(target_day),
                "day": target_day.weekday(),
                "planned_time": slot["starts_at"][11:16],
                "planned_end_time": slot["ends_at"][11:16],
                "reason": reason,
            }
            moves.append(move)
            scheduled.append(move)

    if not moves:
        return {"type": "missing", "reply": f"Ich finde gerade nichts Sinnvolles zum Umplanen fuer {target_project}. Entweder ist der Fokus schon frei oder es gibt keine offenen ToDos dazu."}
    return {
        "type": "focus_reschedule",
        "payload": {
            "project": target_project,
            "date": focus_day.isoformat(),
            "duration_minutes": duration,
            "moves": moves,
            "scheduled": scheduled,
            "parked": parked,
        },
    }

def build_weekly_review_reply() -> str:
    today = date.today()
    week_start = week_start_for(today)
    week_end = (datetime.strptime(week_start, "%Y-%m-%d").date() + timedelta(days=6)).isoformat()
    with get_db_conn() as conn:
        rows = conn.execute(
            """
            SELECT project,
                   COUNT(*) AS total,
                   SUM(CASE WHEN status = 'done' THEN 1 ELSE 0 END) AS done_count,
                   SUM(CASE WHEN status != 'done' THEN 1 ELSE 0 END) AS open_count,
                   SUM(CASE WHEN status = 'blocked' THEN 1 ELSE 0 END) AS blocked_count
            FROM todos
            WHERE week_start = ?
            GROUP BY project
            ORDER BY open_count DESC, total DESC, project ASC
            """,
            (week_start,),
        ).fetchall()
    if not rows:
        return "Wochenrueckblick: Fuer diese Woche finde ich keine Aufgaben. Sehr minimalistisch. Fast schon verdÃ¤chtig."
    lines = [f"Wochenrueckblick {week_start} bis {week_end}:"]
    for row in rows[:6]:
        project = row["project"] or "Ohne Projekt"
        lines.append(
            f"{project}: {int(row['done_count'] or 0)} erledigt, "
            f"{int(row['open_count'] or 0)} offen, {int(row['blocked_count'] or 0)} blockiert."
        )
    worst = max(rows, key=lambda row: int(row["open_count"] or 0))
    if int(worst["open_count"] or 0) > 0:
        lines.append(f"Der groesste offene Haufen liegt bei {worst['project'] or 'Ohne Projekt'}. Der winkt nicht, der raeumt sich nur nicht selbst weg.")
    return "\n".join(lines)

def build_low_energy_reply() -> str:
    plan = build_planning_overview()
    tasks = []
    for project in plan.get("projects") or []:
        for task in project.get("next_tasks") or []:
            if task.get("status") not in {"blocked", "waiting"}:
                tasks.append(task)
    if not tasks:
        return "Energie-Modus: Ich finde gerade keine leichte offene Aufgabe. Dann ist der naechste Schritt: Plan pruefen, Wasser trinken, nicht so tun als waere Heldentum eine Methode."
    picks = tasks[:4]
    lines = ["Energie-Modus: Heute keine Heldensage. Nimm einen kleinen Brocken:"]
    for task in picks:
        project = f" [{task.get('project')}]" if task.get("project") else ""
        lines.append(f"- {task.get('text')}{project}")
    lines.append("Regel: 20 Minuten reichen. Danach darfst du neu verhandeln.")
    return "\n".join(lines)

def build_realistic_today_reply() -> str:
    plan = build_planning_overview()
    today = plan.get("today") or {}
    count = len(today.get("plan") or [])
    stale = len(((plan.get("neglect") or {}).get("stale_tasks") or []))
    level = (plan.get("recommendation") or {}).get("level") or "stabil"
    if count >= 8 or stale >= 8:
        verdict = "Nein. Das ist kein Plan, das ist ein Unfall mit Uhrzeiten."
        advice = "Streich alles Neue, nimm den naechsten Fokusblock und maximal zwei offene Brocken."
    elif count >= 5 or stale:
        verdict = "Knapp, aber machbar, wenn du nicht wieder den Helden mit Kalender-App spielst."
        advice = "Ein Fokusblock, eine kleine Nacharbeit, dann Schluss mit Nachlegen."
    else:
        verdict = "Ja, das wirkt realistisch."
        advice = "Nicht aufblasen. Genau so klein lassen."
    return f"Heute realistisch? {verdict}\nLage: {count} Punkte im Tagesplan, {stale} liegengebliebene Aufgaben, Level {level}.\nVorschlag: {advice}"

def build_15_minute_reply() -> str:
    plan = build_planning_overview()
    candidates = []
    for project in plan.get("projects") or []:
        for task in project.get("next_tasks") or []:
            text = str(task.get("text") or "")
            if task.get("status") in {"blocked", "waiting"}:
                continue
            if any(word in normalize_german_search_text(text) for word in ("notiz", "pruefen", "prüfen", "lesen", "klaeren", "klären", "starten", "testen")):
                candidates.append(task)
    if not candidates:
        return "15 Minuten: Ich finde keine sauber kleine Aufgabe. Nimm stattdessen: eine offene Aufgabe lesen, ersten Mini-Schritt notieren, wieder raus. Glamouroes wie ein Einkaufszettel, aber wirksam."
    lines = ["15 Minuten reichen fuer:"]
    for task in candidates[:5]:
        project = f" [{task.get('project')}]" if task.get("project") else ""
        lines.append(f"- {task.get('text')}{project}")
    return "\n".join(lines)

def find_calendar_gaps(day: date | None = None, min_minutes: int = 45) -> list[dict]:
    day = day or date.today()
    min_minutes = max(int(min_minutes or 45), 5)
    work_start = datetime.fromisoformat(f"{day.isoformat()}T{CALENDAR_DAY_START_HOUR:02d}:00")
    work_end = datetime.fromisoformat(f"{day.isoformat()}T{CALENDAR_DAY_END_HOUR:02d}:00")
    now = datetime.now()
    if day == now.date():
        work_start = max(work_start, _ceil_datetime_to_minutes(now + timedelta(minutes=5), 15))
    if work_start >= work_end:
        return []
    with get_db_conn() as conn:
        rows = conn.execute(
            """
            SELECT starts_at, ends_at, all_day, title
            FROM calendar_events
            WHERE starts_at >= ? AND starts_at <= ?
            ORDER BY starts_at ASC
            """,
            (day.isoformat(), f"{day.isoformat()}T23:59"),
        ).fetchall()
    busy = []
    for row in rows:
        if row["all_day"]:
            continue
        try:
            busy.append((parse_calendar_datetime(row["starts_at"], "Start"), parse_calendar_datetime(row["ends_at"], "Ende")))
        except ValueError:
            continue
    busy.sort()
    gaps = []
    cursor = work_start
    for start, end in busy:
        if start > cursor and int((start - cursor).total_seconds() // 60) >= min_minutes:
            gaps.append({"starts_at": cursor.isoformat(timespec="minutes"), "ends_at": start.isoformat(timespec="minutes"), "minutes": int((start - cursor).total_seconds() // 60)})
        if end > cursor:
            cursor = end
    if work_end > cursor and int((work_end - cursor).total_seconds() // 60) >= min_minutes:
        gaps.append({"starts_at": cursor.isoformat(timespec="minutes"), "ends_at": work_end.isoformat(timespec="minutes"), "minutes": int((work_end - cursor).total_seconds() // 60)})
    return gaps[:6]

def _format_calendar_gaps(gaps: list[dict], limit: int = 4) -> str:
    return ", ".join(f"{gap['starts_at'][11:16]}-{gap['ends_at'][11:16]}" for gap in gaps[:limit])

def build_calendar_gaps_reply(text: str = "") -> str:
    day = parse_voice_action_date(text) or date.today()
    min_minutes = parse_voice_duration_minutes(text, default=45) or 45
    gaps = find_calendar_gaps(day, min_minutes)
    label = _calendar_lookup_day_label(day)
    if not gaps:
        return f"Kalenderluecken {label}: Ich finde keine freie Luecke ab {min_minutes} Minuten."
    lines = [f"Kalenderluecken {label} ab {min_minutes} Minuten:"]
    for gap in gaps:
        lines.append(f"- {gap['starts_at'][11:16]}-{gap['ends_at'][11:16]} ({gap['minutes']} min)")
    lines.append("Wenn du willst, mache ich daraus als naechstes einen Termin oder Fokusblock.")
    return "\n".join(lines)

def is_calendar_slot_planning_request(text: str) -> bool:
    search = normalize_german_search_text(text)
    if any(word in search for word in ("aufgabenplanung", "projektplanung", "lernplan", "todo", "todos", "to do", "to dos", "to-do", "to-dos", "aufgabe", "aufgaben")):
        return False
    planning_words = (
        "plane",
        "planen",
        "einplan",
        "terminier",
        "terminiere",
        "blocke",
        "block mir",
        "reservier",
        "reserviere",
        "such mir",
        "suche mir",
        "finde mir",
    )
    slot_words = (
        "freier slot",
        "freien slot",
        "freie slots",
        "freien slots",
        "freie luecke",
        "freie lucke",
        "zeitfenster",
        "wann passt",
        "wann habe ich zeit",
        "wann hab ich zeit",
    )
    has_planning_word = any(word in search for word in planning_words)
    has_slot_word = any(word in search for word in slot_words)
    has_calendar_hint = any(word in search for word in ("kalender", "termin", "fokusblock", "focusblock", "slot", "luecke", "lucke", "zeitfenster"))
    has_date = parse_voice_action_date(text) is not None
    has_duration = parse_voice_duration_minutes(text) is not None
    return has_planning_word and (has_calendar_hint or has_date or has_duration or has_slot_word)

def find_calendar_free_slot(day: date, duration_minutes: int) -> dict | None:
    gaps = find_calendar_gaps(day, duration_minutes)
    for gap in gaps:
        try:
            gap_start = parse_calendar_datetime(gap["starts_at"], "Start")
            gap_end = parse_calendar_datetime(gap["ends_at"], "Ende")
        except ValueError:
            continue
        slot_start = _ceil_datetime_to_minutes(gap_start, 15)
        slot_end = slot_start + timedelta(minutes=duration_minutes)
        if slot_end <= gap_end:
            return {
                "starts_at": slot_start.isoformat(timespec="minutes"),
                "ends_at": slot_end.isoformat(timespec="minutes"),
                "minutes": duration_minutes,
                "gap_minutes": gap["minutes"],
            }
    return None

def parse_voice_series_end_date(text: str) -> date | None:
    search = normalize_german_search_text(text)
    today = date.today()
    if "bis ende november" in search or "bis ende nov" in search:
        return date(today.year, 11, 30)
    if "bis ende dezember" in search or "bis ende dez" in search:
        return date(today.year, 12, 31)
    if "bis ende des monats" in search or "bis monatsende" in search:
        next_month = (today.replace(day=28) + timedelta(days=4)).replace(day=1)
        return next_month - timedelta(days=1)
    if "bis ende naechsten monat" in search or "bis ende naechster monat" in search:
        next_month = (today.replace(day=28) + timedelta(days=4)).replace(day=1)
        following_month = (next_month.replace(day=28) + timedelta(days=4)).replace(day=1)
        return following_month - timedelta(days=1)

    month_names = {
        "januar": 1,
        "jan": 1,
        "februar": 2,
        "feb": 2,
        "maerz": 3,
        "marz": 3,
        "märz": 3,
        "mrz": 3,
        "april": 4,
        "apr": 4,
        "mai": 5,
        "juni": 6,
        "jun": 6,
        "juli": 7,
        "jul": 7,
        "august": 8,
        "aug": 8,
        "september": 9,
        "sep": 9,
        "oktober": 10,
        "okt": 10,
        "november": 11,
        "nov": 11,
        "dezember": 12,
        "dez": 12,
    }
    match = re.search(r"\bbis\s+(?:zum\s+)?ende\s+([a-zäöü]+)(?:\s+(20\d{2}))?\b", search)
    if match:
        month = month_names.get(match.group(1))
        if month:
            year = int(match.group(2) or today.year)
            if year == today.year and month < today.month:
                year += 1
            next_month = date(year + (1 if month == 12 else 0), 1 if month == 12 else month + 1, 1)
            return next_month - timedelta(days=1)

    explicit = parse_voice_action_date(text)
    if explicit and re.search(r"\bbis\b", search):
        return explicit
    return None

def build_calendar_slot_action(text: str) -> dict | None:
    start_time, _ = parse_voice_action_times(text)
    if start_time:
        return None
    duration = parse_voice_duration_minutes(text)
    if not duration:
        return {"type": "missing", "reply": "Ich kann einen freien Slot suchen, aber mir fehlt die Dauer. Sag zum Beispiel 45 Minuten oder 1 Stunde dazu."}
    action_date = parse_voice_action_date(text) or date.today()

    title = extract_action_title(text)
    project, title = extract_action_project(title)
    if not title:
        return {"type": "missing", "reply": "Ich finde einen freien Slot, aber mir fehlt noch der Titel. Was soll ich dort einplanen?"}

    slot = find_calendar_free_slot(action_date, duration)
    if not slot:
        shorter_gaps = find_calendar_gaps(action_date, 15)
        label = _calendar_lookup_day_label(action_date)
        if shorter_gaps:
            return {
                "type": "missing",
                "reply": f"Ich finde {label} keinen freien Slot mit {duration} Minuten. Frei waere noch: {_format_calendar_gaps(shorter_gaps)}.",
            }
        return {"type": "missing", "reply": f"Ich finde {label} keinen freien Slot mehr."}

    search = normalize_german_search_text(text)
    event_type = "focusblock" if any(word in search for word in ("fokus", "focus", "fokusblock", "focusblock", "zeitblock", "block")) else "event"
    payload = {
        "title": title,
        "type": event_type,
        "project": project if project else (title if event_type == "focusblock" else ""),
        "starts_at": slot["starts_at"],
        "ends_at": slot["ends_at"],
        "all_day": False,
        "repeats": "none",
        "notes": "Von Agata nach freiem Kalender-Slot vorbereitet.",
    }
    return {"type": "calendar_create", "payload": payload}

def is_calendar_workday_series_request(text: str) -> bool:
    search = normalize_german_search_text(text)
    has_series = any(marker in search for marker in ("jeden arbeitstag", "alle arbeitstage", "jeden werktag", "montag bis freitag", "mo bis fr"))
    has_until = "bis " in search or "ende " in search
    has_calendar = any(marker in search for marker in ("termin", "kalender", "trag", "trage", "plane", "einplan", "arbeit"))
    return has_series and has_until and has_calendar

def extract_calendar_series_title(text: str) -> tuple[str, str]:
    search = normalize_german_search_text(text)
    if "arbeit bei exampleco" in search or "exampleco arbeit" in search:
        return "", "Arbeit bei EXAMPLECO"

    title = extract_action_title(text)
    title = re.sub(r"(?i)\b(?:jeden|alle)\s+(?:arbeitstag|arbeitstage|werktag|werktage)\b", " ", title)
    title = re.sub(r"(?i)\b(?:montag\s+bis\s+freitag|mo\s+bis\s+fr)\b", " ", title)
    title = re.sub(r"(?i)\b(?:bis\s+)?ende\s+(?:des\s+monats|naechsten?\s+monat|januar|jan|februar|feb|maerz|marz|märz|mrz|april|apr|mai|juni|jun|juli|jul|august|aug|september|sep|oktober|okt|november|nov|dezember|dez)\b", " ", title)
    title = re.sub(r"\s+", " ", title).strip(" .,:;-")
    project, title = extract_action_project(title)
    return project, title

def _calendar_all_day_blocker_dates(conn, start_day: date, end_day: date) -> dict[str, str]:
    rows = conn.execute(
        """
        SELECT starts_at, title, type
        FROM calendar_events
        WHERE all_day = 1
          AND starts_at >= ?
          AND starts_at <= ?
        ORDER BY starts_at ASC
        """,
        (start_day.isoformat(), end_day.isoformat()),
    ).fetchall()
    blockers = {}
    for row in rows:
        day_key = str(row["starts_at"] or "")[:10]
        label = f"{row['title']} {row['type']}".lower()
        if any(marker in label for marker in ("urlaub", "holiday", "feiertag", "krank", "frei")):
            blockers[day_key] = str(row["title"] or row["type"] or "ganztags blockiert")
    return blockers

def _calendar_same_event_exists(conn, title: str, starts_at: str, ends_at: str) -> bool:
    row = conn.execute(
        """
        SELECT id
        FROM calendar_events
        WHERE title = ?
          AND starts_at = ?
          AND ends_at = ?
        LIMIT 1
        """,
        (title, starts_at, ends_at),
    ).fetchone()
    return row is not None

def is_todo_workday_series_request(text: str) -> bool:
    search = normalize_german_search_text(text)
    has_todo = any(marker in search for marker in ("todo", "to do", "to-do", "todos", "aufgabe", "aufgaben"))
    has_series = any(marker in search for marker in ("jeden arbeitstag", "alle arbeitstage", "jeden werktag", "montag bis freitag", "mo bis fr"))
    has_until = "bis " in search or "ende " in search
    return has_todo and has_series and has_until

def extract_todo_series_title(text: str) -> tuple[str, str]:
    title = extract_action_title(text)
    title = re.sub(r"(?i)\b(?:jeden|alle)\s+(?:arbeitstag|arbeitstage|werktag|werktage)\b", " ", title)
    title = re.sub(r"(?i)\b(?:montag\s+bis\s+freitag|mo\s+bis\s+fr)\b", " ", title)
    title = re.sub(r"(?i)\b(?:bis\s+)?ende\s+(?:des\s+monats|naechsten?\s+monat|januar|jan|februar|feb|maerz|marz|märz|mrz|april|apr|mai|juni|jun|juli|jul|august|aug|september|sep|oktober|okt|november|nov|dezember|dez)\b", " ", title)
    title = re.sub(r"(?i)\b(?:todo|to-do|aufgabe|aufgaben)\b", " ", title)
    title = re.sub(r"\s+", " ", title).strip(" .,:;-")
    project, title = extract_action_project(title)
    return project, title

def _todo_same_day_exists(conn, project: str, text: str, task_day: date, planned_time: str = "", planned_end_time: str = "") -> bool:
    row = conn.execute(
        """
        SELECT id
        FROM todos
        WHERE lower(project) = lower(?)
          AND lower(text) = lower(?)
          AND week_start = ?
          AND day = ?
          AND COALESCE(planned_time, '') = ?
          AND COALESCE(planned_end_time, '') = ?
        LIMIT 1
        """,
        (project or "", text or "", week_start_for(task_day), task_day.weekday(), planned_time or "", planned_end_time or ""),
    ).fetchone()
    return row is not None

def _todo_time_conflict_exists(conn, task_day: date, planned_time: str, planned_end_time: str, ignore_todo_id: int | None = None) -> bool:
    if not planned_time or not planned_end_time:
        return False
    task_start = datetime.fromisoformat(f"{task_day.isoformat()}T{planned_time}")
    task_end = datetime.fromisoformat(f"{task_day.isoformat()}T{planned_end_time}")
    rows = conn.execute(
        """
        SELECT id, planned_time, planned_end_time
        FROM todos
        WHERE week_start = ?
          AND day = ?
          AND status != 'done'
          AND planned_time != ''
          AND planned_end_time != ''
        """,
        (week_start_for(task_day), task_day.weekday()),
    ).fetchall()
    for row in rows:
        if ignore_todo_id is not None and int(row["id"]) == int(ignore_todo_id):
            continue
        try:
            existing_start = datetime.fromisoformat(f"{task_day.isoformat()}T{row['planned_time']}")
            existing_end = datetime.fromisoformat(f"{task_day.isoformat()}T{row['planned_end_time']}")
        except ValueError:
            continue
        if task_start < existing_end and task_end > existing_start:
            return True
    return False

def build_todo_workday_series_action(text: str) -> dict:
    start_time, end_time = parse_voice_action_times(text)
    duration = parse_voice_duration_minutes(text)
    start_day = parse_voice_action_date(text) or date.today()
    end_day = parse_voice_series_end_date(text)
    if not end_day:
        return {"type": "missing", "reply": "Ich kann ToDos in Serie anlegen, aber mir fehlt das Enddatum. Sag zum Beispiel: bis Ende November."}
    if end_day < start_day:
        return {"type": "missing", "reply": "Das Enddatum liegt vor dem Startdatum. Sag mir bitte einen passenden Zeitraum."}
    if bool(start_time) != bool(end_time):
        return {"type": "missing", "reply": "Ich brauche fuer feste ToDo-Zeiten Start und Ende, zum Beispiel 08:30 bis 09:00."}

    project, title = extract_todo_series_title(text)
    if not title:
        return {"type": "missing", "reply": "Ich kann die ToDo-Serie anlegen, aber mir fehlt der Aufgabentext."}

    tasks = []
    skipped_existing = []
    skipped_blocked = []
    skipped_conflict = []
    skipped_invalid = []
    extra_busy: list[tuple[datetime, datetime]] = []

    with get_db_conn() as conn:
        blockers = _calendar_all_day_blocker_dates(conn, start_day, end_day)
        current = start_day
        while current <= end_day:
            if current.weekday() < 5:
                day_key = current.isoformat()
                planned_time = start_time
                planned_end_time = end_time
                if day_key in blockers:
                    skipped_blocked.append({"date": day_key, "reason": blockers[day_key]})
                    current += timedelta(days=1)
                    continue

                if not planned_time and duration:
                    slot = find_todo_free_slot(current, duration, project, extra_busy)
                    if not slot:
                        skipped_conflict.append({"date": day_key, "title": "kein freier ToDo-Slot"})
                        current += timedelta(days=1)
                        continue
                    planned_time = slot["starts_at"][11:16]
                    planned_end_time = slot["ends_at"][11:16]

                if _todo_same_day_exists(conn, project, title, current, planned_time, planned_end_time):
                    skipped_existing.append(day_key)
                    current += timedelta(days=1)
                    continue

                try:
                    payload = {
                        "text": title,
                        "project": project,
                        "planned_time": planned_time,
                        "planned_end_time": planned_end_time,
                        "week_start": week_start_for(current),
                        "day": current.weekday(),
                        "status": "open",
                        "sort_order": 0,
                    }
                    if planned_time and planned_end_time:
                        start_dt = datetime.fromisoformat(f"{day_key}T{planned_time}")
                        end_dt = datetime.fromisoformat(f"{day_key}T{planned_end_time}")
                        if sleep_block_for(start_dt, end_dt):
                            raise ValueError("liegt in deiner Schlaf-Sperrzeit")
                        if find_calendar_conflict(conn, start_dt.isoformat(timespec="minutes"), end_dt.isoformat(timespec="minutes")):
                            skipped_conflict.append({"date": day_key, "title": "Kalender belegt"})
                            current += timedelta(days=1)
                            continue
                        if _todo_time_conflict_exists(conn, current, planned_time, planned_end_time):
                            skipped_conflict.append({"date": day_key, "title": "ToDo-Zeit belegt"})
                            current += timedelta(days=1)
                            continue
                        validate_todo_time_window(project, payload["week_start"], payload["day"], planned_time, planned_end_time)
                        extra_busy.append((start_dt, end_dt))
                    tasks.append(payload)
                except ValueError as exc:
                    skipped_invalid.append({"date": day_key, "reason": str(exc)})
            current += timedelta(days=1)

    if len(tasks) > TODO_SERIES_MAX_TASKS:
        return {"type": "missing", "reply": f"Die ToDo-Serie waere zu gross ({len(tasks)} Aufgaben). Ich lege maximal {TODO_SERIES_MAX_TASKS} Aufgaben auf einmal an."}
    if not tasks:
        parts = ["Ich habe keine neuen ToDos fuer diese Serie gefunden."]
        if skipped_existing:
            parts.append(f"{len(skipped_existing)} ToDo(s) waren schon vorhanden.")
        if skipped_blocked:
            parts.append(f"{len(skipped_blocked)} Tag(e) waren ganztags blockiert.")
        if skipped_conflict:
            parts.append(f"{len(skipped_conflict)} Tag(e) hatten keinen freien Slot.")
        if skipped_invalid:
            parts.append(f"{len(skipped_invalid)} Tag(e) waren ungueltig.")
        return {"type": "missing", "reply": " ".join(parts)}

    return {
        "type": "todo_series_create",
        "payload": {
            "project": project,
            "text": title,
            "tasks": tasks,
            "start_date": start_day.isoformat(),
            "end_date": end_day.isoformat(),
            "start_time": start_time,
            "end_time": end_time,
            "duration_minutes": duration,
            "skipped_existing": skipped_existing,
            "skipped_blocked": skipped_blocked,
            "skipped_conflict": skipped_conflict,
            "skipped_invalid": skipped_invalid,
        },
    }

def build_calendar_workday_series_action(text: str) -> dict:
    start_time, end_time = parse_voice_action_times(text)
    if not start_time or not end_time:
        return {"type": "missing", "reply": "Ich kann Arbeitstage in Serie anlegen, aber mir fehlt die Zeitspanne. Sag zum Beispiel: von 08:30 bis 16:30."}

    start_day = parse_voice_action_date(text) or date.today()
    end_day = parse_voice_series_end_date(text)
    if not end_day:
        return {"type": "missing", "reply": "Ich kann die Serie anlegen, aber mir fehlt das Enddatum. Sag zum Beispiel: bis Ende November."}
    if end_day < start_day:
        return {"type": "missing", "reply": "Das Enddatum liegt vor dem Startdatum. Sag mir bitte einen passenden Zeitraum."}

    project, title = extract_calendar_series_title(text)
    if not title:
        title = "Arbeit"

    events = []
    skipped_existing = []
    skipped_blocked = []
    skipped_conflict = []
    skipped_invalid = []

    with get_db_conn() as conn:
        blockers = _calendar_all_day_blocker_dates(conn, start_day, end_day)
        current = start_day
        while current <= end_day:
            if current.weekday() < 5:
                day_key = current.isoformat()
                starts_at = f"{day_key}T{start_time}"
                ends_at = f"{day_key}T{end_time}"
                payload = {
                    "title": title,
                    "type": "workday",
                    "project": project,
                    "starts_at": starts_at,
                    "ends_at": ends_at,
                    "all_day": False,
                    "repeats": "none",
                    "notes": "Von Agata als Arbeitstag-Serie vorbereitet.",
                }
                if day_key in blockers:
                    skipped_blocked.append({"date": day_key, "reason": blockers[day_key]})
                elif _calendar_same_event_exists(conn, title, starts_at, ends_at):
                    skipped_existing.append(day_key)
                else:
                    try:
                        event = prepare_calendar_event(payload)
                        conflict = find_calendar_conflict(conn, event["starts_at"], event["ends_at"])
                        if conflict:
                            skipped_conflict.append({"date": day_key, "title": conflict.get("title") or "Termin"})
                        else:
                            events.append(event)
                    except ValueError as exc:
                        skipped_invalid.append({"date": day_key, "reason": str(exc)})
            current += timedelta(days=1)

    if len(events) > CALENDAR_SERIES_MAX_EVENTS:
        return {"type": "missing", "reply": f"Die Serie waere zu gross ({len(events)} Termine). Ich lege maximal {CALENDAR_SERIES_MAX_EVENTS} Termine auf einmal an."}
    if not events:
        parts = ["Ich habe keine neuen Termine fuer diese Serie gefunden."]
        if skipped_existing:
            parts.append(f"{len(skipped_existing)} Termin(e) waren schon vorhanden.")
        if skipped_blocked:
            parts.append(f"{len(skipped_blocked)} Tag(e) waren ganztags blockiert.")
        if skipped_conflict:
            parts.append(f"{len(skipped_conflict)} Tag(e) hatten schon einen Termin im Zeitfenster.")
        if skipped_invalid:
            parts.append(f"{len(skipped_invalid)} Tag(e) waren ungueltig.")
        return {"type": "missing", "reply": " ".join(parts)}

    return {
        "type": "calendar_bulk_create",
        "payload": {
            "title": title,
            "project": project,
            "events": events,
            "start_date": start_day.isoformat(),
            "end_date": end_day.isoformat(),
            "start_time": start_time,
            "end_time": end_time,
            "skipped_existing": skipped_existing,
            "skipped_blocked": skipped_blocked,
            "skipped_conflict": skipped_conflict,
            "skipped_invalid": skipped_invalid,
        },
    }

def _task_duration_minutes(value, default: int = 30) -> int:
    try:
        duration = int(value or default)
    except (TypeError, ValueError):
        duration = default
    return max(15, min(90, duration))

def _calendar_row_matches_project_focus(row, project: str) -> bool:
    if str(row.get("type") or "") != "focusblock":
        return False
    row_project = str(row.get("project") or row.get("title") or "")
    return normalize_german_search_text(row_project).strip() == normalize_german_search_text(project).strip()

def _project_focus_windows(day: date, project: str) -> list[tuple[datetime, datetime]]:
    if not project:
        return []
    with get_db_conn() as conn:
        rows = conn.execute(
            """
            SELECT title, type, project, starts_at, ends_at
            FROM calendar_events
            WHERE type = 'focusblock'
              AND all_day = 0
              AND lower(CASE WHEN project = '' THEN title ELSE project END) = lower(?)
              AND starts_at >= ?
              AND starts_at <= ?
            ORDER BY starts_at ASC
            """,
            (project, day.isoformat(), f"{day.isoformat()}T23:59"),
        ).fetchall()
    windows = []
    for row in rows:
        try:
            start = parse_calendar_datetime(row["starts_at"], "Start")
            end = parse_calendar_datetime(row["ends_at"], "Ende")
        except ValueError:
            continue
        if end > start:
            windows.append((start, end))
    return windows

def _planned_todo_busy_intervals(day: date, ignore_todo_ids: set[int] | None = None) -> list[tuple[datetime, datetime]]:
    ignore_todo_ids = ignore_todo_ids or set()
    with get_db_conn() as conn:
        rows = conn.execute(
            """
            SELECT id, planned_time, planned_end_time
            FROM todos
            WHERE week_start = ?
              AND day = ?
              AND status != 'done'
              AND planned_time != ''
              AND planned_end_time != ''
            ORDER BY planned_time ASC
            """,
            (week_start_for(day), day.weekday()),
        ).fetchall()
    busy = []
    for row in rows:
        if int(row["id"]) in ignore_todo_ids:
            continue
        try:
            start = datetime.fromisoformat(f"{day.isoformat()}T{row['planned_time']}")
            end = datetime.fromisoformat(f"{day.isoformat()}T{row['planned_end_time']}")
        except ValueError:
            continue
        if end > start:
            busy.append((start, end))
    return busy

def _calendar_busy_intervals_for_todos(day: date, project: str = "") -> list[tuple[datetime, datetime]]:
    with get_db_conn() as conn:
        rows = conn.execute(
            """
            SELECT title, type, project, starts_at, ends_at, all_day
            FROM calendar_events
            WHERE all_day = 0
              AND starts_at >= ?
              AND starts_at <= ?
            ORDER BY starts_at ASC
            """,
            (day.isoformat(), f"{day.isoformat()}T23:59"),
        ).fetchall()
    busy = []
    for row in rows:
        event = dict(row)
        if project and _calendar_row_matches_project_focus(event, project):
            continue
        try:
            start = parse_calendar_datetime(event["starts_at"], "Start")
            end = parse_calendar_datetime(event["ends_at"], "Ende")
        except ValueError:
            continue
        if end > start:
            busy.append((start, end))
    return busy

def _workday_end_for_todo_planning(day: date) -> datetime | None:
    with get_db_conn() as conn:
        rows = conn.execute(
            """
            SELECT starts_at, ends_at
            FROM calendar_events
            WHERE type = 'workday'
              AND all_day = 0
              AND starts_at >= ?
              AND starts_at <= ?
            ORDER BY ends_at DESC
            """,
            (day.isoformat(), f"{day.isoformat()}T23:59"),
        ).fetchall()
    latest_end = None
    for row in rows:
        try:
            end = parse_calendar_datetime(row["ends_at"], "Ende")
        except ValueError:
            continue
        if latest_end is None or end > latest_end:
            latest_end = end
    if latest_end:
        return latest_end + timedelta(minutes=WORKDAY_AFTER_BUFFER_MINUTES)
    return latest_end

def find_todo_day_gaps(day: date, min_minutes: int = 30, project: str = "", extra_busy: list[tuple[datetime, datetime]] | None = None, ignore_todo_ids: set[int] | None = None) -> list[dict]:
    min_minutes = max(int(min_minutes or 30), 5)
    work_start = datetime.fromisoformat(f"{day.isoformat()}T{CALENDAR_DAY_START_HOUR:02d}:00")
    work_end = datetime.fromisoformat(f"{day.isoformat()}T{CALENDAR_DAY_END_HOUR:02d}:00")
    workday_end = _workday_end_for_todo_planning(day)
    if workday_end:
        work_start = max(work_start, _ceil_datetime_to_minutes(workday_end, 15))
        work_end = min(work_end, work_start + timedelta(minutes=WORKDAY_AFTER_TODO_MAX_MINUTES))
    now = datetime.now()
    if day == now.date():
        work_start = max(work_start, _ceil_datetime_to_minutes(now + timedelta(minutes=5), 15))
    if work_start >= work_end:
        return []

    focus_windows = _project_focus_windows(day, project)
    windows = focus_windows or [(work_start, work_end)]
    windows = [(max(start, work_start), min(end, work_end)) for start, end in windows if min(end, work_end) > max(start, work_start)]
    if not windows:
        return []

    busy = _calendar_busy_intervals_for_todos(day, project) + _planned_todo_busy_intervals(day, ignore_todo_ids) + list(extra_busy or [])
    busy.sort()
    gaps = []
    for window_start, window_end in windows:
        cursor = window_start
        for start, end in busy:
            if end <= window_start or start >= window_end:
                continue
            start = max(start, window_start)
            end = min(end, window_end)
            if start > cursor and int((start - cursor).total_seconds() // 60) >= min_minutes:
                gaps.append({"starts_at": cursor.isoformat(timespec="minutes"), "ends_at": start.isoformat(timespec="minutes"), "minutes": int((start - cursor).total_seconds() // 60)})
            if end > cursor:
                cursor = end
        if window_end > cursor and int((window_end - cursor).total_seconds() // 60) >= min_minutes:
            gaps.append({"starts_at": cursor.isoformat(timespec="minutes"), "ends_at": window_end.isoformat(timespec="minutes"), "minutes": int((window_end - cursor).total_seconds() // 60)})
    return gaps[:8]

def find_todo_free_slot(day: date, duration_minutes: int, project: str = "", extra_busy: list[tuple[datetime, datetime]] | None = None, ignore_todo_ids: set[int] | None = None) -> dict | None:
    for gap in find_todo_day_gaps(day, duration_minutes, project, extra_busy, ignore_todo_ids):
        try:
            gap_start = parse_calendar_datetime(gap["starts_at"], "Start")
            gap_end = parse_calendar_datetime(gap["ends_at"], "Ende")
        except ValueError:
            continue
        slot_start = _ceil_datetime_to_minutes(gap_start, 15)
        slot_end = slot_start + timedelta(minutes=duration_minutes)
        if slot_end <= gap_end:
            return {
                "starts_at": slot_start.isoformat(timespec="minutes"),
                "ends_at": slot_end.isoformat(timespec="minutes"),
                "minutes": duration_minutes,
            }
    return None

def estimate_todo_duration_minutes(task: dict, default: int = 30) -> int:
    try:
        if task.get("planned_time") and task.get("planned_end_time"):
            task_day = todo_task_date(task) or date.today()
            start = datetime.fromisoformat(f"{task_day.isoformat()}T{task.get('planned_time')}")
            end = datetime.fromisoformat(f"{task_day.isoformat()}T{task.get('planned_end_time')}")
            minutes = int((end - start).total_seconds() // 60)
            if minutes > 0:
                return max(15, min(120, minutes))
    except Exception:
        pass

    text = normalize_german_search_text(" ".join(str(task.get(key) or "") for key in ("text", "project")))
    if any(marker in text for marker in ("kurz", "klein", "check", "pruef", "prüf", "review")):
        return 20
    if any(marker in text for marker in ("bauen", "umsetzen", "entwickeln", "architektur", "recherche", "lernen", "konzept")):
        return 45
    return max(15, min(90, int(default or 30)))

def planning_slot_label(slot: dict) -> str:
    try:
        start = parse_calendar_datetime(str(slot.get("starts_at") or ""), "Start")
        end = parse_calendar_datetime(str(slot.get("ends_at") or ""), "Ende")
    except ValueError:
        return ""
    day_label = _calendar_lookup_day_label(start.date())
    return f"{day_label} {start.strftime('%H:%M')}-{end.strftime('%H:%M')}"

def summarize_planning_slot(slot: dict) -> dict:
    summary = dict(slot or {})
    summary["label"] = planning_slot_label(summary)
    return summary

def build_planning_time_slots(open_tasks: list[dict], project_plans: list[dict], horizon_days: int = 7) -> dict:
    today = date.today()
    actionable = [
        task
        for task in sorted(open_tasks or [], key=planning_task_sort_key)
        if str(task.get("status") or "") not in {"blocked", "waiting", "done"}
        and not task.get("blocked_by_todo_id")
    ]
    needs_slot = [
        task
        for task in actionable
        if (
            not task.get("planned_time")
            or not task.get("planned_end_time")
            or (todo_task_date(task) is not None and todo_task_date(task) < today)
        )
    ]

    free_by_day = []
    total_free = 0
    for offset in range(max(1, min(int(horizon_days or 7), 14))):
        day = today + timedelta(days=offset)
        gaps = [summarize_planning_slot(gap) for gap in find_todo_day_gaps(day, 30)]
        total = sum(int(gap.get("minutes") or 0) for gap in gaps)
        total_free += total
        free_by_day.append({
            "date": day.isoformat(),
            "day_label": _calendar_lookup_day_label(day),
            "free_minutes": total,
            "slots": gaps[:4],
        })

    extra_busy: list[tuple[datetime, datetime]] = []
    suggestions = []
    for task in needs_slot[:12]:
        duration = estimate_todo_duration_minutes(task)
        task_day = todo_task_date(task) or today
        if task_day < today:
            task_day = today
        slot = None
        slot_day = task_day
        for offset in range(0, max(1, min(int(horizon_days or 7), 14))):
            candidate_day = task_day + timedelta(days=offset)
            slot = find_todo_free_slot(
                candidate_day,
                duration,
                str(task.get("project") or ""),
                extra_busy=extra_busy,
                ignore_todo_ids={int(task.get("id") or 0)} if task.get("id") else None,
            )
            if slot:
                slot_day = candidate_day
                break
        if not slot:
            continue
        try:
            start_dt = parse_calendar_datetime(slot["starts_at"], "Start")
            end_dt = parse_calendar_datetime(slot["ends_at"], "Ende")
            extra_busy.append((start_dt, end_dt))
        except ValueError:
            pass
        suggestions.append({
            "task": daily_task_summary(task) | {"day_label": planning_task_date_label(task)},
            "duration_minutes": duration,
            "slot": summarize_planning_slot(slot) | {
                "week_start": week_start_for(slot_day),
                "day": slot_day.weekday(),
            },
            "reason": "passt in das naechste freie Zeitfenster",
        })

    active_project_names = [
        str(project.get("name") or "")
        for project in project_plans or []
        if project.get("state") != "parked" and str(project.get("name") or "") != "Ohne Projekt"
    ]
    project_capacity = []
    for project_name in active_project_names[:8]:
        project_free = []
        project_total = 0
        for offset in range(max(1, min(int(horizon_days or 7), 14))):
            day = today + timedelta(days=offset)
            gaps = [summarize_planning_slot(gap) for gap in find_todo_day_gaps(day, 30, project_name)]
            minutes = sum(int(gap.get("minutes") or 0) for gap in gaps)
            project_total += minutes
            if gaps:
                project_free.append({
                    "date": day.isoformat(),
                    "day_label": _calendar_lookup_day_label(day),
                    "free_minutes": minutes,
                    "slots": gaps[:3],
                })
        project_capacity.append({
            "project": project_name,
            "free_minutes": project_total,
            "next_slot": project_free[0]["slots"][0] if project_free else None,
            "days": project_free[:3],
        })

    return {
        "horizon_days": max(1, min(int(horizon_days or 7), 14)),
        "total_free_minutes": total_free,
        "free_by_day": free_by_day,
        "unscheduled_tasks": [
            daily_task_summary(task) | {
                "day_label": planning_task_date_label(task),
                "estimated_minutes": estimate_todo_duration_minutes(task),
            }
            for task in needs_slot[:12]
        ],
        "needs_schedule_tasks": [
            daily_task_summary(task) | {
                "day_label": planning_task_date_label(task),
                "estimated_minutes": estimate_todo_duration_minutes(task),
                "reason": "ueberfaellig" if (todo_task_date(task) is not None and todo_task_date(task) < today) else "ohne_feste_zeit",
            }
            for task in needs_slot[:12]
        ],
        "suggestions": suggestions[:8],
        "project_capacity": project_capacity,
    }

def build_schedule_next_task_action(plan: dict | None = None, target_date: date | None = None) -> dict:
    plan = plan or build_planning_overview()
    slots = plan.get("time_slots") if isinstance(plan.get("time_slots"), dict) else {}
    suggestions = [item for item in slots.get("suggestions", []) if isinstance(item, dict)]
    if target_date:
        filtered = []
        for item in suggestions:
            slot = item.get("slot") if isinstance(item.get("slot"), dict) else {}
            try:
                slot_day = parse_calendar_datetime(str(slot.get("starts_at") or ""), "Start").date()
            except ValueError:
                continue
            if slot_day == target_date:
                filtered.append(item)
        suggestions = filtered
    suggestion = next(iter(suggestions), None)
    if not suggestion:
        if target_date:
            day_label = _calendar_lookup_day_label(target_date)
            return {"type": "missing", "reply": f"Ich finde fuer {day_label} gerade keine offene Aufgabe mit einem passenden freien Zeitfenster."}
        return {"type": "missing", "reply": "Ich finde gerade keine offene Aufgabe mit einem passenden freien Zeitfenster."}

    task = suggestion.get("task") if isinstance(suggestion.get("task"), dict) else {}
    slot = suggestion.get("slot") if isinstance(suggestion.get("slot"), dict) else {}
    task_id = task.get("id")
    if not task_id or not slot.get("starts_at") or not slot.get("ends_at"):
        return {"type": "missing", "reply": "Der Planungsvorschlag ist unvollstaendig. Ich plane lieber nichts halbblind ein."}
    try:
        start_dt = parse_calendar_datetime(slot["starts_at"], "Start")
        end_dt = parse_calendar_datetime(slot["ends_at"], "Ende")
    except ValueError as exc:
        return {"type": "missing", "reply": str(exc)}

    from_label = "ohne feste Zeit"
    if task.get("planned_time") and task.get("planned_end_time"):
        from_label = f"{task.get('day_label') or planning_task_date_label(task)} {task.get('planned_time')}-{task.get('planned_end_time')}"
    elif task.get("planned_time"):
        from_label = f"{task.get('day_label') or planning_task_date_label(task)} {task.get('planned_time')}"

    move = {
        "id": int(task_id),
        "text": task.get("text") or "",
        "project": task.get("project") or "",
        "from": from_label,
        "to": planning_slot_label(slot),
        "week_start": week_start_for(start_dt.date()),
        "day": start_dt.weekday(),
        "planned_time": start_dt.strftime("%H:%M"),
        "planned_end_time": end_dt.strftime("%H:%M"),
    }
    return {"type": "todo_reschedule", "payload": {"moves": [move], "source": "planning_time_slot", "target_date": target_date.isoformat() if target_date else ""}}

def is_existing_todo_day_plan_request(text: str) -> bool:
    search = normalize_german_search_text(text)
    wants_plan = any(marker in search for marker in ("plane", "planen", "einplan", "verteil"))
    mentions_existing_tasks = any(
        marker in search
        for marker in ("alle todos", "allen todos", "meine todos", "die todos", "alle aufgaben", "allen aufgaben", "meine aufgaben", "die aufgaben")
    )
    return wants_plan and (mentions_existing_tasks or "haushaltstag" in search)

def _open_todos_for_day_plan(text: str) -> tuple[list[dict], str]:
    search = normalize_german_search_text(text)
    with get_db_conn() as conn:
        rows = conn.execute(
            todo_select_sql() + """
            WHERE t.done = 0
              AND t.status NOT IN ('done', 'blocked', 'waiting')
              AND t.blocked_by_todo_id IS NULL
            GROUP BY t.id
            ORDER BY t.project COLLATE NOCASE ASC, t.sort_order ASC, t.id ASC
            """
        ).fetchall()
    tasks = [todo_row_to_dict(row) for row in rows]

    scope = ""
    if any(marker in search for marker in ("haushalt", "putztag", "hausarbeit")):
        scope = "Haushalt"
        household_project_markers = ("haushalt", "hausarbeit", "putzen", "putztag")
        household_projects = {
            str(task.get("project") or "").strip()
            for task in tasks
            if any(
                marker in normalize_german_search_text(str(task.get("project") or ""))
                for marker in household_project_markers
            )
        }
        if household_projects:
            tasks = [task for task in tasks if str(task.get("project") or "").strip() in household_projects]
        else:
            household_task_markers = (
                "putz", "waesche", "wäsche", "muell", "müll",
                "staubsaug", "wischen", "geschirr", "spuel", "spül",
            )
            tasks = [
                task for task in tasks
                if any(
                    marker in normalize_german_search_text(str(task.get("text") or ""))
                    for marker in household_task_markers
                )
            ]
    else:
        project_names = sorted(
            {str(task.get("project") or "").strip() for task in tasks if str(task.get("project") or "").strip()},
            key=len,
            reverse=True,
        )
        project = next(
            (name for name in project_names if normalize_german_search_text(name) in search),
            "",
        )
        if project:
            scope = project
            tasks = [task for task in tasks if str(task.get("project") or "").strip() == project]

    return tasks, scope

def build_existing_todo_day_plan_action(text: str) -> dict:
    start_time, _ = parse_voice_action_times(text)
    if not start_time:
        return {
            "type": "missing",
            "reply": "Gern. Ab welcher Uhrzeit soll ich die vorhandenen Aufgaben einplanen?",
        }

    target_day = parse_voice_action_date(text) or date.today()
    tasks, scope = _open_todos_for_day_plan(text)
    if not tasks:
        scope_text = f" fuer {scope}" if scope else ""
        return {
            "type": "missing",
            "reply": f"Ich finde gerade keine offenen Aufgaben{scope_text}, die ich einplanen kann.",
        }
    if len(tasks) > 30:
        return {
            "type": "missing",
            "reply": f"Das sind {len(tasks)} offene Aufgaben. Bitte nenne mir ein Projekt oder einen Bereich, damit der Tagesplan uebersichtlich bleibt.",
        }

    with get_db_conn() as conn:
        blockers = _calendar_all_day_blocker_dates(conn, target_day, target_day)
    if target_day.isoformat() in blockers:
        return {
            "type": "missing",
            "reply": f"{_calendar_lookup_day_label(target_day)} ist ganztags blockiert. Nenne mir bitte einen anderen Tag.",
        }

    selected_ids = {int(task["id"]) for task in tasks if task.get("id")}
    busy = _calendar_busy_intervals_for_todos(target_day) + _planned_todo_busy_intervals(target_day, selected_ids)
    busy.sort()
    cursor = datetime.fromisoformat(f"{target_day.isoformat()}T{start_time}")
    day_end = datetime.fromisoformat(f"{target_day.isoformat()}T{CALENDAR_DAY_END_HOUR:02d}:00")
    moves = []

    for task in tasks:
        duration = estimate_todo_duration_minutes(task)
        while True:
            end = cursor + timedelta(minutes=duration)
            conflict = next(
                ((busy_start, busy_end) for busy_start, busy_end in busy if cursor < busy_end and end > busy_start),
                None,
            )
            if not conflict:
                break
            cursor = _ceil_datetime_to_minutes(conflict[1], 15)
        end = cursor + timedelta(minutes=duration)
        if end > day_end or sleep_block_for(cursor, end):
            scope_text = f" fuer {scope}" if scope else ""
            return {
                "type": "missing",
                "reply": f"Ab {start_time} Uhr passen nicht alle {len(tasks)} offenen Aufgaben{scope_text} bis {CALENDAR_DAY_END_HOUR}:00 Uhr in den Tag. Nenne mir bitte eine fruehere Startzeit oder einen kleineren Bereich.",
            }

        old_day = todo_task_date(task)
        old_label = "ohne feste Zeit"
        if old_day and task.get("planned_time") and task.get("planned_end_time"):
            old_label = f"{_calendar_lookup_day_label(old_day)} {task.get('planned_time')}-{task.get('planned_end_time')}"
        elif old_day:
            old_label = _calendar_lookup_day_label(old_day)

        moves.append({
            "id": int(task["id"]),
            "text": task.get("text") or "",
            "project": task.get("project") or "",
            "from": old_label,
            "to": f"{_calendar_lookup_day_label(target_day)} {cursor.strftime('%H:%M')}-{end.strftime('%H:%M')}",
            "week_start": week_start_for(target_day),
            "day": target_day.weekday(),
            "planned_time": cursor.strftime("%H:%M"),
            "planned_end_time": end.strftime("%H:%M"),
        })
        busy.append((cursor, end))
        busy.sort()
        cursor = end

    return {
        "type": "todo_reschedule",
        "payload": {
            "moves": moves,
            "source": "todo_day_plan",
            "scope": scope,
            "target_date": target_day.isoformat(),
            "start_time": start_time,
            "end_time": cursor.strftime("%H:%M"),
        },
    }

def schedule_project_plan_tasks(project: str, tasks: list[dict], description: str = "") -> tuple[list[dict], int]:
    start_day = parse_voice_action_date(description) or (date.today() + timedelta(days=1))
    if start_day < date.today():
        start_day = date.today()
    extra_busy: list[tuple[datetime, datetime]] = []
    new_tasks_per_day: dict[str, int] = {}
    scheduled = []
    unscheduled = 0

    for idx, task in enumerate(tasks):
        duration = _task_duration_minutes(task.get("duration_minutes"))
        target_day = start_day + timedelta(days=idx // 2)
        slot = None
        slot_day = target_day
        for offset in range(0, 21):
            candidate_day = target_day + timedelta(days=offset)
            day_key = candidate_day.isoformat()
            if new_tasks_per_day.get(day_key, 0) >= 2:
                continue
            slot = find_todo_free_slot(candidate_day, duration, project, extra_busy)
            if slot:
                slot_day = candidate_day
                break

        item = dict(task)
        item["duration_minutes"] = duration
        if slot:
            item["week_start"] = week_start_for(slot_day)
            item["day"] = slot_day.weekday()
            item["planned_time"] = slot["starts_at"][11:16]
            item["planned_end_time"] = slot["ends_at"][11:16]
            extra_busy.append((parse_calendar_datetime(slot["starts_at"], "Start"), parse_calendar_datetime(slot["ends_at"], "Ende")))
            new_tasks_per_day[slot_day.isoformat()] = new_tasks_per_day.get(slot_day.isoformat(), 0) + 1
        else:
            item["week_start"] = week_start_for(target_day)
            item["day"] = target_day.weekday()
            item["planned_time"] = ""
            item["planned_end_time"] = ""
            unscheduled += 1
        scheduled.append(item)

    return scheduled, unscheduled

def build_project_roadmap_reply(text: str) -> str:
    project = extract_project_plan_title(text) or extract_project_name_for_parking(text)
    if not project:
        match = re.search(r"(?i)\broadmap\s+(?:fuer|für|zu)?\s*(.+)$", text)
        project = match.group(1).strip(" .,:;-") if match else "Projekt"
    lower = normalize_german_search_text(project)
    if "comfy" in lower:
        steps = ["Grundlagen und Installation", "Text-to-Image Workflow verstehen", "eigene Workflows bauen", "Parameter und Stil kontrollieren", "Automatisierung und wiederverwendbare Templates"]
    elif "blender" in lower:
        steps = ["Navigation und UI", "Objekte modellieren", "Materialien und Licht", "Kamera und Rendering", "kleine Szene sauber fertigstellen"]
    else:
        steps = ["Ziel klaeren", "Grundlagen sammeln", "ersten Praxisschritt machen", "Ergebnis pruefen", "Routine oder naechstes Level festlegen"]
    return "Roadmap fuer " + project + ":\n" + "\n".join(f"{idx + 1}. {step}" for idx, step in enumerate(steps))

def extract_project_name_for_parking(text: str) -> str:
    clean = _normalize_action_text(text)
    match = re.search(r"(?i)\b(?:park|parke|parkier|parkiere|pausiere)\s+(?:das\s+)?(?:projekt\s+)?(.+)$", clean)
    if not match:
        return ""
    project = re.sub(r"(?i)\b(?:bitte|mal|vorerst|erstmal|weg|auf\s+parkplatz|parken|pausieren)\b", " ", match.group(1))
    return re.sub(r"\s+", " ", project).strip(" .,:;-")[:80]

def build_project_park_action(text: str) -> dict:
    project = extract_project_name_for_parking(text)
    if not project:
        return {"type": "missing", "reply": "Welches Projekt soll ich parken? Sag zum Beispiel: Parke Projekt ComfyUI lernen."}
    with get_db_conn() as conn:
        rows = conn.execute(
            """
            SELECT id, text
            FROM todos
            WHERE status != 'done'
              AND lower(project) = lower(?)
            ORDER BY week_start ASC, day ASC, sort_order ASC, id ASC
            LIMIT 60
            """,
            (project,),
        ).fetchall()
    if not rows:
        return {"type": "missing", "reply": f"Ich finde keine offenen Aufgaben fuer {project}. Entweder ist es schon brav geparkt oder es heisst anders."}
    return {
        "type": "todo_project_status",
        "payload": {
            "project": project,
            "status": "waiting",
            "todo_ids": [int(row["id"]) for row in rows],
            "count": len(rows),
        },
    }

def build_focusblock_done_reply(text: str) -> str:
    result = ""
    match = re.search(r"(?i)(?:fokusblock|fokus|focusblock|focus)\s+(?:fertig|abgeschlossen|ende|erledigt)\s*[:\-]?\s*(.*)$", text)
    if match:
        result = match.group(1).strip()
    if result:
        append_note(f"Fokusblock-Abschluss {datetime.now().strftime('%d.%m.%Y %H:%M')}: {result}", "Fokus")
    plan = build_planning_overview()
    action = plan.get("next_action") or {}
    next_line = action.get("title") or (action.get("task") or {}).get("text") or "Plan pruefen"
    if result:
        return f"Fokusblock notiert. Ergebnis: {result}\nNaechster sinnvoller Schritt: {next_line}."
    return "Fokusblock abgeschlossen. Was ist rausgekommen? Schreib zum Beispiel: Fokusblock abgeschlossen: Test lief, Bug bleibt bei Lagerort."

def _strip_shopping_action_noise(text: str) -> str:
    cleaned = _normalize_action_text(text)
    cleaned = re.sub(
        r"(?i)\b(?:setz|setze|pack|packe|leg|lege|schreib|schreibe|trag|trage|fueg|fÃ¼ge|add|addiere)\b",
        " ",
        cleaned,
    )
    cleaned = re.sub(
        r"(?i)\b(?:bitte|mal|mir|uns|noch|auf|in|die|der|den|zur|zum|einkaufsliste|einkaufszettel|liste|besorgen|kaufen|einkaufen)\b",
        " ",
        cleaned,
    )
    cleaned = re.sub(r"\s+", " ", cleaned).strip(" :,-.")
    return cleaned

def parse_voice_shopping_items(text: str) -> list[dict]:
    cleaned = _strip_shopping_action_noise(text)
    if not cleaned:
        return []
    parts = [
        part.strip(" ,.;")
        for part in re.split(r"\s*(?:,|;|\bund\b|\+)\s*", cleaned, flags=re.IGNORECASE)
        if part.strip(" ,.;")
    ]
    items: list[dict] = []
    unit_words = "kg|g|gramm|l|liter|ml|packung|packungen|dose|dosen|flasche|flaschen|stk|stueck|stÃ¼ck"
    for part in parts[:12]:
        quantity = ""
        unit = ""
        text_part = part
        match = re.match(rf"^(\d+(?:[,.]\d+)?)\s*({unit_words})?\s+(.+)$", part, flags=re.IGNORECASE)
        if match:
            quantity = match.group(1).replace(",", ".")
            unit = match.group(2) or ""
            text_part = match.group(3).strip()
        text_part = re.sub(r"\s+", " ", text_part).strip(" :,-.")
        if len(text_part) >= 2:
            items.append(
                {
                    "text": text_part[:120],
                    "quantity": quantity,
                    "unit": unit,
                    "category": guess_category(text_part),
                    "source_type": "voice",
                    "source_label": "Agata",
                }
            )
    return items

def parse_voice_note(text: str) -> dict:
    cleaned = _normalize_action_text(text)
    topic = ""

    topic_match = re.search(r"(?i)\b(?:thema|unter|zu)\s+([A-Za-zÃ„Ã–ÃœÃ¤Ã¶Ã¼ÃŸ0-9 _-]{2,40})\s*:\s*(.+)$", cleaned)
    if topic_match:
        topic = topic_match.group(1).strip()
        cleaned = topic_match.group(2).strip()
    else:
        label_match = re.search(r"(?<!\d):\s*(.+)$", cleaned)
        if label_match:
            cleaned = label_match.group(1).strip()

    cleaned = re.sub(
        r"(?i)\b(?:notier|notiere|merk|merke|schreib|schreibe|speicher|speichere|halte)\b",
        " ",
        cleaned,
    )
    cleaned = re.sub(
        r"(?i)\b(?:dir|mir|bitte|mal|als|eine|einen|notiz|notizen|gedanke|gedanken|fest|auf)\b",
        " ",
        cleaned,
    )
    cleaned = re.sub(r"\s+", " ", cleaned).strip(" :,-.")
    return {"text": cleaned[:600], "topic": topic[:80]}

def is_leisure_suggestion_request(text: str) -> bool:
    search = normalize_german_search_text(text)
    if any(marker in search for marker in ("todo", "aufgabe", "arbeit", "fokus", "projektplanung", "aufgabenplanung")):
        return False
    leisure_words = ("freizeit", "feierabend", "erholung", "entspann", "abschalten", "chillen", "was soll ich machen", "vorschlag")
    return any(marker in search for marker in leisure_words) and any(marker in search for marker in ("vorschlag", "idee", "mach", "empfiehl", "empfehl", "heute", "abend"))

def is_next_task_schedule_request(text: str) -> bool:
    search = normalize_german_search_text(text)
    has_schedule = any(marker in search for marker in ("einplan", "slot", "zeitfenster", "freie luecke", "freie lucke", "freien slot"))
    has_task = any(marker in search for marker in ("naechste aufgabe", "naechsten schritt", "todo", "aufgabe", "projektzeit"))
    return has_schedule and has_task

def load_leisure_preferences(limit: int = 10) -> list[str]:
    with get_db_conn() as conn:
        rows = conn.execute(
            """
            SELECT value
            FROM agata_memory
            WHERE category = 'preference'
              AND status IN ('active', 'candidate')
            ORDER BY importance DESC, confidence DESC, updated_at DESC
            LIMIT ?
            """,
            (limit,),
        ).fetchall()
    prefs = []
    for row in rows:
        value = re.sub(r"\s+", " ", str(row["value"] or "")).strip()
        if value:
            prefs.append(value)
    return prefs

def leisure_options_from_preferences(preferences: list[str]) -> list[str]:
    search = normalize_german_search_text(" ".join(preferences))
    options = []
    if any(word in search for word in ("spiel", "gaming", "zocken", "game")):
        options.append("30-45 Minuten bewusst spielen, aber mit klarem Ende.")
    if any(word in search for word in ("film", "serie", "anime", "youtube", "video")):
        options.append("Eine Folge oder ein kurzes Video, ohne nebenbei noch Projektkram aufzumachen.")
    if any(word in search for word in ("musik", "hoeren", "hören", "playlist")):
        options.append("Musik an, etwas trinken, 20 Minuten runterfahren.")
    if any(word in search for word in ("spazier", "draussen", "draußen", "bewegung", "laufen")):
        options.append("Kurz raus: 20-30 Minuten Spaziergang, kein Leistungsding.")
    if any(word in search for word in ("lesen", "buch", "comic")):
        options.append("Lesen statt Bildschirm: ein Kapitel oder 20 Minuten.")
    if any(word in search for word in ("kochen", "essen", "snack")):
        options.append("Etwas Ordentliches essen und den Abend danach leicht halten.")
    return options

def _leisure_busy_intervals(day: date) -> list[tuple[datetime, datetime]]:
    busy = []
    with get_db_conn() as conn:
        events = conn.execute(
            """
            SELECT starts_at, ends_at, all_day
            FROM calendar_events
            WHERE starts_at >= ?
              AND starts_at <= ?
            ORDER BY starts_at ASC
            """,
            (day.isoformat(), f"{day.isoformat()}T23:59"),
        ).fetchall()
        tasks = conn.execute(
            """
            SELECT planned_time, planned_end_time
            FROM todos
            WHERE week_start = ?
              AND day = ?
              AND status != 'done'
              AND planned_time != ''
              AND planned_end_time != ''
            ORDER BY planned_time ASC
            """,
            (week_start_for(day), day.weekday()),
        ).fetchall()
    for row in events:
        if row["all_day"]:
            continue
        try:
            start = parse_calendar_datetime(row["starts_at"], "Start")
            end = parse_calendar_datetime(row["ends_at"], "Ende")
        except ValueError:
            continue
        if end > start:
            busy.append((start, end))
    for row in tasks:
        try:
            start = datetime.fromisoformat(f"{day.isoformat()}T{row['planned_time']}")
            end = datetime.fromisoformat(f"{day.isoformat()}T{row['planned_end_time']}")
        except ValueError:
            continue
        if end > start:
            busy.append((start, end))
    return sorted(busy)

def find_leisure_gaps(day: date | None = None, min_minutes: int = 30) -> list[dict]:
    day = day or date.today()
    min_minutes = max(15, int(min_minutes or 30))
    start = datetime.fromisoformat(f"{day.isoformat()}T16:30")
    workday_end = _workday_end_for_todo_planning(day)
    if workday_end:
        start = max(start, _ceil_datetime_to_minutes(workday_end, 15))
    if day == date.today():
        start = max(start, _ceil_datetime_to_minutes(datetime.now() + timedelta(minutes=10), 15))
    end = datetime.fromisoformat(f"{day.isoformat()}T22:00")
    if start >= end:
        return []
    gaps = []
    cursor = start
    for busy_start, busy_end in _leisure_busy_intervals(day):
        if busy_end <= cursor or busy_start >= end:
            continue
        busy_start = max(busy_start, start)
        busy_end = min(busy_end, end)
        if busy_start > cursor and int((busy_start - cursor).total_seconds() // 60) >= min_minutes:
            gaps.append({"starts_at": cursor.isoformat(timespec="minutes"), "ends_at": busy_start.isoformat(timespec="minutes"), "minutes": int((busy_start - cursor).total_seconds() // 60)})
        if busy_end > cursor:
            cursor = busy_end
    if end > cursor and int((end - cursor).total_seconds() // 60) >= min_minutes:
        gaps.append({"starts_at": cursor.isoformat(timespec="minutes"), "ends_at": end.isoformat(timespec="minutes"), "minutes": int((end - cursor).total_seconds() // 60)})
    return gaps[:4]

def build_leisure_suggestion_reply(text: str = "") -> str:
    day = parse_voice_action_date(text) or date.today()
    gaps = find_leisure_gaps(day, 30)
    label = _calendar_lookup_day_label(day)
    if not gaps:
        return f"Freizeit {label}: Ich sehe heute keinen sauberen freien Abendblock mehr. Mein Vorschlag waere deshalb klein: Essen, Dusche, etwas Ruhiges, kein Projekt mehr."

    preferences = load_leisure_preferences()
    options = leisure_options_from_preferences(preferences)
    preference_based = bool(options)
    if not options:
        options = [
            "Etwas essen und danach 30 Minuten bewusst nichts Produktives anfangen.",
            "Eine leichte Folge, ein Video oder Musik zum Runterfahren.",
            "Kurz raus oder kurz bewegen, wenn du noch Restenergie hast.",
        ]

    first = gaps[0]
    window = f"{first['starts_at'][11:16]}-{first['ends_at'][11:16]}"
    lines = [f"Freizeit {label}: realistisches Fenster {window}."]
    lines.append("Mein Vorschlag: " + options[0])
    if len(options) > 1:
        lines.append("Alternative: " + options[1])
    if preference_based:
        lines.append("Ich nehme dafuer deine gespeicherten Vorlieben als weiche Richtung, nicht als Pflichtprogramm.")
    else:
        lines.append("Ich kenne noch zu wenig echte Freizeit-Vorlieben von dir. Wenn du mir sagst, was dich gut runterbringt, merke ich es mir.")
    return "\n".join(lines)

def parse_agata_scheduler_days_from_text(text: str) -> list[str]:
    search = normalize_german_search_text(text)
    if any(word in search for word in ("taeglich", "jeden tag", "jeden morgen", "morgens", "immer morgens")):
        return ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]
    if any(word in search for word in ("wochentag", "werktag", "montag bis freitag", "mo bis fr")):
        return ["mon", "tue", "wed", "thu", "fri"]
    days = []
    for key, index in AGATA_WEEKDAYS.items():
        if key in {"monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"}:
            continue
        if re.search(rf"\b{re.escape(key)}\b", search):
            canonical = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"][index]
            if canonical not in days:
                days.append(canonical)
    return days or ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]

def parse_agata_scheduler_text(text: str, event_time: str) -> str:
    clean = re.sub(r"\s+", " ", text or "").strip()
    quote_match = re.search(r"[\"â€œâ€ž']([^\"â€œâ€â€ž']{6,260})[\"â€']\s*$", clean)
    if quote_match:
        return quote_match.group(1).strip()
    search = normalize_german_search_text(clean)
    if "guten morgen" in search and any(word in search for word in ("gut aus", "aussehe", "aussehen", "erotisch", "sexy", "betonung")):
        return "Guten Morgen, Nutzer. Du siehst heute verdammt gut aus. Ich sage das nicht brav, sondern mit genau diesem kleinen warmen Unterton, der dir im Bett noch einen Moment bleibt."
    tail_patterns = (
        r"(?i)\b(?:sag|sage|wuensch|wÃ¼nsch|wuensche|wÃ¼nsche|erinner|weck)\w*\s+(?:mir|mich)?\s*(.+)$",
        r"(?i)\b(?:mit|text|spruch|nachricht)\s*[:\-]\s*(.+)$",
    )
    for pattern in tail_patterns:
        match = re.search(pattern, clean)
        if match:
            candidate = match.group(1).strip(" .,:;-")
            candidate = re.sub(rf"(?i)\b(?:um|gegen)?\s*{re.escape(event_time)}\s*(?:uhr)?\b", " ", candidate)
            candidate = re.sub(r"(?i)^\s*(?:einmalig|einmal|nur)?\s*(?:heute|morgen|uebermorgen|Ã¼bermorgen)\b", " ", candidate)
            candidate = re.sub(r"(?i)^\s*(?:einmalig|einmal|nur\s+am|am)?\s*(?:20\d{2}-\d{2}-\d{2}|\d{1,2}\.\d{1,2}(?:\.\d{2,4})?\.?)\b", " ", candidate)
            candidate = re.sub(r"(?i)^\s*(?:jeden|immer)?\s*(?:montag|dienstag|mittwoch|donnerstag|freitag|samstag|sonntag)(?:\s*(?:und|,)\s*(?:montag|dienstag|mittwoch|donnerstag|freitag|samstag|sonntag))*\b", " ", candidate)
            candidate = re.sub(r"(?i)^\s*(?:taeglich|tÃ¤glich|morgens|jeden\s+morgen|wochentags|werktags)\b", " ", candidate)
            candidate = re.sub(r"\b20\d{2}-\d{2}-\d{2}\b|\b\d{1,2}\.\d{1,2}(?:\.\d{2,4})?\.?\b", " ", candidate)
            candidate = re.sub(r"\s+", " ", candidate).strip(" .,:;-")
            if len(candidate) >= 6:
                return candidate[:320]
    return "Guten Morgen, Nutzer. Du siehst heute verdammt gut aus."

def detect_agata_scheduler_action(prompt: str) -> dict | None:
    search = normalize_german_search_text(prompt)
    scheduler_markers = (
        "agata",
        "guten morgen",
        "weck",
        "erinner",
        "sag mir",
        "sage mir",
        "wuensch mir",
        "wunsch mir",
        "jeden morgen",
        "morgens",
    )
    if not any(marker in search for marker in scheduler_markers):
        return None
    time_prompt = re.sub(r"\b20\d{2}-\d{2}-\d{2}\b|\b\d{1,2}\.\d{1,2}(?:\.\d{2,4})?\.?\b", " ", prompt)
    start_time, _end_time = parse_voice_action_times(time_prompt)
    if not start_time:
        return None
    if not any(marker in search for marker in ("um ", "uhr", "morgens", "morgen", "taeglich", "jeden")):
        return None
    mood = "vulgar_sensual" if any(word in search for word in ("erotisch", "sexy", "sinnlich", "heiss", "heiÃŸ", "verfuehrerisch", "verfÃ¼hrerisch")) else "warm_attentive"
    recurring_markers = ("jeden", "taeglich", "morgens", "immer", "wochentag", "werktag", "montag bis freitag", "mo bis fr")
    one_time_markers = ("einmalig", "einmal", "nur heute", "nur morgen", "nur am", "heute", "uebermorgen", "Ã¼bermorgen")
    action_date = parse_voice_action_date(prompt)
    is_one_time = bool(action_date) and (
        any(marker in search for marker in one_time_markers)
        or not any(marker in search for marker in recurring_markers)
        or bool(re.search(r"\b20\d{2}-\d{2}-\d{2}\b|\b\d{1,2}\.\d{1,2}(?:\.\d{2,4})?\.?", prompt))
    )
    days = parse_agata_scheduler_days_from_text(prompt)
    text = parse_agata_scheduler_text(prompt, start_time)
    key_source = f"agata_{action_date.isoformat()}_{start_time}" if is_one_time else f"agata_{start_time}_{'_'.join(days)}"
    key_base = re.sub(r"[^a-z0-9]+", "_", key_source.lower()).strip("_")
    return {
        "type": "agata_scheduler_create",
        "payload": {
            "key": key_base or f"agata_{start_time.replace(':', '')}",
            "enabled": True,
            "time": start_time,
            **({"date": action_date.isoformat()} if is_one_time else {}),
            "days": days,
            "text": text,
            "mood": mood,
            "cast": True,
            "test_once": True,
        },
    }

def limit_research_reply(text: str, max_chars: int = 2200) -> str:
    clean = re.sub(r"[ \t]+", " ", str(text or "")).strip()
    clean = re.sub(r"\n{3,}", "\n\n", clean)
    if len(clean) <= max_chars:
        return clean
    clipped = clean[:max_chars].rsplit("\n", 1)[0].strip()
    return clipped or clean[:max_chars].strip()

def build_agata_research_reply(prompt: str, history=None) -> str:
    query = agata_research.extract_query(prompt)
    if not query:
        return "Ich kann recherchieren, aber mir fehlt das Thema. Sag zum Beispiel: Recherchiere be quiet Pure Power Neustarts unter Last."

    include_sources = agata_research.wants_source_output(prompt)
    report = agata_research.research_topic(query, agata_research_config())
    readable = agata_research.readable_sources(report)
    append_voice_debug(
        "RESEARCH",
        agata_research.format_sources(report),
        query=query,
        sources=len(readable),
        errors="; ".join(report.get("errors") or []),
    )

    if not readable:
        reply = "Ich konnte dazu gerade keine lesbaren Inhalte auswerten."
        if include_sources:
            reply += "\n\nQuellen:\n" + agata_research.format_sources(report)
        reply += "\n\nPruef bitte, ob SearXNG laeuft, zum Beispiel unter http://127.0.0.1:8080."
        return reply

    summary = ""
    model = get_ollama_model()
    if OLLAMA_URL and model:
        try:
            summary = agata_validation.normalize_agata_reply(request_ollama_reply(
                model,
                agata_research.build_summary_prompt(report, include_source_markers=include_sources),
                num_predict=700,
                options=ollama_options(0.20, 700),
                debug_stage="research_summary",
            ))
        except RuntimeError:
            summary = ""

    if not summary:
        summary = agata_research.fallback_summary(report, include_source_details=include_sources)

    stored = upsert_agata_knowledge_from_research(query, summary, report)
    basis_note = ""
    if any(source.get("source_basis") == "search_snippet" for source in readable):
        basis_note = "\n\nHinweis: Ein Teil war nur als Suchauszug lesbar, nicht als Volltext."
    stored_note = "\n\nIch behalte mir das lokal im Hinterkopf." if stored else ""
    display_summary = summary.strip() if include_sources else clean_research_summary_for_chat(summary)
    sources_block = f"\n\nQuellen:\n{agata_research.format_sources(report)}" if include_sources else ""

    return limit_research_reply(
        f"{display_summary}{basis_note}{stored_note}{sources_block}",
        max_chars=2400,
    )

def _voice_action_slot_frame(prompt: str, history=None, intent_frame: dict | None = None) -> dict:
    if isinstance(intent_frame, dict) and intent_frame:
        return intent_frame
    pending_action = peek_pending_voice_action()
    turn = agata_turn_analysis.analyze(prompt, history=history, has_pending_action=bool(pending_action))
    return agata_intent_slots.analyze(prompt, turn, has_pending_action=bool(pending_action))

def _with_tool_frame(action: dict | None, frame: dict | None) -> dict | None:
    return agata_tool_actions.attach_frame(action, frame)

def detect_voice_action(prompt: str, history=None, intent_frame: dict | None = None) -> dict | None:
    text = _normalize_action_text(prompt)
    lower = text.lower()
    slot_frame = _voice_action_slot_frame(text, history, intent_frame)
    slot_missing_action = agata_tool_actions.missing_action(slot_frame)
    scheduler_action = detect_agata_scheduler_action(text)
    if scheduler_action:
        return _with_tool_frame(scheduler_action, slot_frame)
    if slot_missing_action:
        return slot_missing_action
    if agata_research.is_research_request(text):
        return _with_tool_frame({"type": "direct_reply", "reply": build_agata_research_reply(text)}, slot_frame)
    search = normalize_german_search_text(text)
    delete_text = calendar_delete_context_text(text, history)
    slot_intent = str(slot_frame.get("intent") or "")
    if slot_intent == "calendar.delete":
        return _with_tool_frame(build_calendar_delete_action(delete_text or text), slot_frame)
    if slot_intent == "todo.delete":
        return _with_tool_frame(build_todo_delete_action(text), slot_frame)
    if delete_text:
        return _with_tool_frame(build_calendar_delete_action(delete_text), slot_frame)
    if is_todo_delete_request(text):
        return _with_tool_frame(build_todo_delete_action(text), slot_frame)
    if any(marker in search for marker in ("keine energie", "wenig energie", "bin platt", "kaputt", "muede", "müde")):
        return _with_tool_frame({"type": "direct_reply", "reply": build_low_energy_reply()}, slot_frame)
    if any(marker in search for marker in ("heute realistisch", "ist das realistisch", "realistisch heute")):
        return _with_tool_frame({"type": "direct_reply", "reply": build_realistic_today_reply()}, slot_frame)
    if is_leisure_suggestion_request(text):
        return _with_tool_frame({"type": "direct_reply", "reply": build_leisure_suggestion_reply(text)}, slot_frame)
    if is_todo_workday_series_request(text):
        return _with_tool_frame(build_todo_workday_series_action(text), slot_frame)
    if is_calendar_workday_series_request(text):
        return _with_tool_frame(build_calendar_workday_series_action(text), slot_frame)
    if is_focus_reschedule_request(text):
        return _with_tool_frame(build_focus_reschedule_action(text), slot_frame)
    if is_existing_todo_day_plan_request(text):
        return _with_tool_frame(build_existing_todo_day_plan_action(text), slot_frame)
    if slot_intent == "todo.reschedule":
        if any(marker in search for marker in ("liegengeblieben", "ueberfaellig", "überfällig", "offene")):
            return _with_tool_frame(build_reschedule_stale_action(), slot_frame)
        return _with_tool_frame(build_schedule_next_task_action(target_date=parse_voice_action_date(text)), slot_frame)
    if is_calendar_slot_planning_request(text):
        slot_action = build_calendar_slot_action(text)
        if slot_action:
            return _with_tool_frame(slot_action, slot_frame)
    if any(marker in search for marker in ("15 minuten", "fuenfzehn minuten", "funfzehn minuten", "viertelstunde")) and not is_calendar_slot_planning_request(text):
        return _with_tool_frame({"type": "direct_reply", "reply": build_15_minute_reply()}, slot_frame)
    if is_next_task_schedule_request(text):
        return _with_tool_frame(build_schedule_next_task_action(), slot_frame)
    if any(marker in search for marker in ("kalenderluecke", "kalenderlucke", "freie luecke", "freie lucke", "freier slot", "freien slot", "freie slots", "freien slots")):
        return _with_tool_frame({"type": "direct_reply", "reply": build_calendar_gaps_reply(text)}, slot_frame)
    if "roadmap" in search:
        return _with_tool_frame({"type": "direct_reply", "reply": build_project_roadmap_reply(text)}, slot_frame)
    if any(marker in search for marker in ("fokusblock abgeschlossen", "fokus abgeschlossen", "focusblock abgeschlossen", "fokus fertig", "focus fertig")):
        return _with_tool_frame({"type": "direct_reply", "reply": build_focusblock_done_reply(text)}, slot_frame)
    if any(marker in search for marker in ("parke projekt", "park projekt", "pausiere projekt", "projekt parken")):
        return _with_tool_frame(build_project_park_action(text), slot_frame)
    if any(marker in search for marker in ("wochenrueckblick", "wochenruckblick", "wochen rueckblick", "wochen rÃ¼ckblick")):
        return _with_tool_frame({"type": "direct_reply", "reply": build_weekly_review_reply()}, slot_frame)
    if any(marker in search for marker in ("verschieb", "verschiebe", "morgen rueber", "morgen rÃ¼ber")) and any(marker in search for marker in ("liegengeblieben", "ueberfaellig", "Ã¼berfÃ¤llig", "faul", "offene")):
        return _with_tool_frame(build_reschedule_stale_action(), slot_frame)
    if any(marker in search for marker in ("schneide", "zerlege", "splitte", "kleiner schneiden", "in kleine schritte")) and any(marker in search for marker in ("aufgabe", "todo", "schritt")):
        return _with_tool_frame(build_split_task_action(text), slot_frame)
    if any(marker in search for marker in ("aufgabenplanung", "projektplanung", "lernplan", "plane", "planen")) and any(marker in search for marker in ("aufgabe", "projekt", "lernen", "lernplan", "todos", "to dos", "to-dos")):
        project_title = extract_project_plan_title(text)
        if not project_title:
            return _with_tool_frame({"type": "missing", "reply": "Ich kann das planen, aber mir fehlt noch das Projekt. Sag zum Beispiel: Plane ComfyUI lernen."}, slot_frame)
        try:
            return _with_tool_frame(build_project_plan_action(project_title, text), slot_frame)
        except ValueError as exc:
            return _with_tool_frame({"type": "missing", "reply": str(exc)}, slot_frame)
    intimate_scene_prompt = (
        is_soft_intimacy_trigger(text)
        or is_sensual_scene_anchor(text)
        or is_sensual_initiative_request(text)
        or is_sensual_action_followup(text)
        or is_nonrelease_intimate_touch(text)
        or is_sensual_prop_scene(text)
    )
    wants_todo = any(word in lower for word in ("todo", "to-do", "aufgabe"))
    wants_calendar = any(word in lower for word in ("kalender", "termin", "kalendereintrag", "block mir", "blocke ", "trag ", "trage ", "plane ", "einplan", "terminier"))
    wants_shopping = any(word in lower for word in ("einkaufsliste", "einkaufszettel", "besorgen", "einkaufen"))
    wants_note = any(word in lower for word in ("notier", "notiere", "notiz", "notizen", "merk dir", "merke dir"))
    if intimate_scene_prompt and not (wants_note or wants_todo or wants_calendar or wants_shopping):
        return None
    if wants_note and not wants_calendar and not wants_todo and not wants_shopping:
        note = parse_voice_note(text)
        if not note.get("text"):
            return _with_tool_frame({"type": "missing", "reply": "Ich kann eine Notiz speichern, aber mir fehlt noch der Inhalt."}, slot_frame)
        return _with_tool_frame({"type": "note_append", "payload": note}, slot_frame)

    if wants_shopping and not wants_calendar and not wants_todo:
        items = parse_voice_shopping_items(text)
        if not items:
            return _with_tool_frame({"type": "missing", "reply": "Ich kann etwas auf die Einkaufsliste setzen, aber mir fehlt noch der Artikel."}, slot_frame)
        return _with_tool_frame({"type": "shopping_add", "payload": {"items": items}}, slot_frame)

    if not wants_todo and not wants_calendar:
        return None

    action_date = parse_voice_action_date(text)
    start_time, end_time = parse_voice_action_times(text)
    title = extract_action_title(text)
    project, title = extract_action_project(title)

    if not title:
        return _with_tool_frame({"type": "missing", "reply": "Ich kann das anlegen, aber mir fehlt noch der Titel. Schreib mir kurz, was genau rein soll."}, slot_frame)
    if not action_date:
        return _with_tool_frame({"type": "missing", "reply": "Ich brauche dafuer noch einen Tag. Sag mir zum Beispiel heute, morgen oder Freitag dazu."}, slot_frame)

    if wants_todo and not wants_calendar:
        if start_time and not end_time:
            end_dt = datetime.fromisoformat(f"{action_date.isoformat()}T{start_time}") + timedelta(minutes=30)
            end_time = end_dt.strftime("%H:%M")
        payload = {
            "text": title,
            "project": project,
            "planned_time": start_time,
            "planned_end_time": end_time,
            "day": action_date.weekday(),
            "week_start": week_start_for(action_date),
        }
        return _with_tool_frame({"type": "todo_create", "payload": payload}, slot_frame)

    if wants_calendar:
        all_day = not bool(start_time)
        duration = parse_voice_duration_minutes(text)
        if start_time and not end_time:
            end_dt = datetime.fromisoformat(f"{action_date.isoformat()}T{start_time}") + timedelta(minutes=duration or 60)
            end_time = end_dt.strftime("%H:%M")
        event_type = "focusblock" if any(word in lower for word in ("fokus", "focus", "block")) else "event"
        payload = {
            "title": title,
            "type": event_type,
            "project": project if project else (title if event_type == "focusblock" else ""),
            "starts_at": action_date.isoformat() if all_day else f"{action_date.isoformat()}T{start_time}",
            "ends_at": action_date.isoformat() if all_day else f"{action_date.isoformat()}T{end_time}",
            "all_day": all_day,
            "repeats": "none",
            "notes": "Von Agata vorbereitet.",
        }
        return _with_tool_frame({"type": "calendar_create", "payload": payload}, slot_frame)
    return None

def describe_pending_action(action: dict) -> str:
    if action.get("type") == "direct_reply":
        return str(action.get("reply") or "")
    if action.get("type") == "todo_create":
        payload = action["payload"]
        day = datetime.strptime(payload["week_start"], "%Y-%m-%d").date() + timedelta(days=int(payload["day"]))
        time_part = ""
        if payload.get("planned_time") and payload.get("planned_end_time"):
            time_part = f", {payload['planned_time']}-{payload['planned_end_time']}"
        elif payload.get("planned_time"):
            time_part = f", {payload['planned_time']}"
        project = f" [{payload['project']}]" if payload.get("project") else ""
        return f"ToDo: {payload['text']}{project}, {day.strftime('%d.%m.%Y')}{time_part}"
    if action.get("type") == "todo_delete":
        payload = action.get("payload") or {}
        todos = payload.get("todos") or []
        if not todos:
            return "ToDo loeschen"
        if len(todos) == 1:
            return f"ToDo loeschen: {format_todo_brief(todos[0])}"
        lines = [f"{len(todos)} ToDos loeschen:"]
        for todo in todos[:8]:
            lines.append(f"- {format_todo_brief(todo)}")
        return "\n".join(lines)
    if action.get("type") == "todo_bulk_create":
        payload = action.get("payload") or {}
        tasks = payload.get("tasks") or []
        lines = [f"Projektplan: {payload.get('project') or 'Projekt'} ({len(tasks)} Aufgaben)"]
        for task in tasks[:8]:
            try:
                day = datetime.strptime(task["week_start"], "%Y-%m-%d").date() + timedelta(days=int(task["day"]))
                day_label = day.strftime("%d.%m.%Y")
            except Exception:
                day_label = "ohne Tag"
            time_part = ""
            if task.get("planned_time") and task.get("planned_end_time"):
                time_part = f" {task.get('planned_time')}-{task.get('planned_end_time')}"
            lines.append(f"- {day_label}{time_part}: {task.get('text')}")
        unscheduled = int(payload.get("unscheduled_count") or 0)
        if unscheduled:
            lines.append(f"Hinweis: {unscheduled} Aufgabe(n) haben keinen freien Zeitslot gefunden und bleiben ohne Uhrzeit.")
        return "\n".join(lines)
    if action.get("type") == "todo_series_create":
        payload = action.get("payload") or {}
        tasks = payload.get("tasks") or []
        time_label = ""
        if payload.get("start_time") and payload.get("end_time"):
            time_label = f", {payload.get('start_time')}-{payload.get('end_time')}"
        elif payload.get("duration_minutes"):
            time_label = f", je {payload.get('duration_minutes')} Minuten in freien Slots"
        project = f" [{payload.get('project')}]" if payload.get("project") else ""
        lines = [
            f"ToDo-Serie: {payload.get('text')}{project}, {payload.get('start_date')} bis {payload.get('end_date')}{time_label}",
            f"{len(tasks)} neue ToDo(s)",
        ]
        skipped_existing = payload.get("skipped_existing") or []
        skipped_blocked = payload.get("skipped_blocked") or []
        skipped_conflict = payload.get("skipped_conflict") or []
        skipped_invalid = payload.get("skipped_invalid") or []
        if skipped_existing:
            lines.append(f"{len(skipped_existing)} vorhandene ToDo(s) nicht doppelt")
        if skipped_blocked:
            examples = ", ".join(item.get("date") or "" for item in skipped_blocked[:4])
            lines.append(f"{len(skipped_blocked)} ganztags blockierte Tag(e) ausgelassen" + (f": {examples}" if examples else ""))
        if skipped_conflict:
            examples = ", ".join(f"{item.get('date')} ({item.get('title')})" for item in skipped_conflict[:4])
            lines.append(f"{len(skipped_conflict)} Tag(e) ohne freien Slot ausgelassen" + (f": {examples}" if examples else ""))
        if skipped_invalid:
            lines.append(f"{len(skipped_invalid)} ungueltige Tag(e) ausgelassen")
        return "\n".join(lines)
    if action.get("type") == "calendar_create":
        payload = action["payload"]
        if payload.get("all_day"):
            when = payload["starts_at"]
        else:
            when = f"{payload['starts_at'][:10]}, {payload['starts_at'][11:16]}-{payload['ends_at'][11:16]}"
        project = f" [{payload['project']}]" if payload.get("project") else ""
        return f"Kalender: {payload['title']}{project}, {when}"
    if action.get("type") == "calendar_bulk_create":
        payload = action.get("payload") or {}
        events = payload.get("events") or []
        lines = [
            f"Kalender-Serie: {payload.get('title') or 'Termin'}, {payload.get('start_date')} bis {payload.get('end_date')}, {payload.get('start_time')}-{payload.get('end_time')}",
            f"{len(events)} neue Termin(e)",
        ]
        skipped_existing = payload.get("skipped_existing") or []
        skipped_blocked = payload.get("skipped_blocked") or []
        skipped_conflict = payload.get("skipped_conflict") or []
        skipped_invalid = payload.get("skipped_invalid") or []
        if skipped_existing:
            lines.append(f"{len(skipped_existing)} vorhandene Termin(e) nicht doppelt")
        if skipped_blocked:
            examples = ", ".join(item.get("date") or "" for item in skipped_blocked[:4])
            lines.append(f"{len(skipped_blocked)} ganztags blockierte Tag(e) ausgelassen" + (f": {examples}" if examples else ""))
        if skipped_conflict:
            examples = ", ".join(f"{item.get('date')} ({item.get('title')})" for item in skipped_conflict[:4])
            lines.append(f"{len(skipped_conflict)} Tag(e) wegen Terminkonflikt ausgelassen" + (f": {examples}" if examples else ""))
        if skipped_invalid:
            lines.append(f"{len(skipped_invalid)} ungueltige Tag(e) ausgelassen")
        return "\n".join(lines)
    if action.get("type") == "calendar_delete":
        events = (action.get("payload") or {}).get("events") or []
        if not events:
            return "Kalender: Termin loeschen"
        return "Kalender loeschen: " + "; ".join(format_calendar_event_brief(event) for event in events[:4])
    if action.get("type") == "todo_reschedule":
        payload = action.get("payload") or {}
        moves = payload.get("moves") or []
        if payload.get("source") == "todo_day_plan":
            scope = str(payload.get("scope") or "").strip()
            heading = "Haushaltstag" if scope == "Haushalt" else f"{scope or 'To-do'}-Tag"
            lines = [f"{heading} planen: {len(moves)} Aufgabe(n), {payload.get('start_time')}-{payload.get('end_time')}"]
        elif payload.get("source") == "planning_time_slot":
            lines = [f"Einplanen: {len(moves)} Aufgabe(n) in freie Slots"]
        else:
            lines = [f"Verschieben: {len(moves)} liegengebliebene Aufgabe(n)"]
        for move in moves[:8]:
            lines.append(f"- {move.get('from') or '?'} -> {move.get('to')}: {move.get('text')}")
        return "\n".join(lines)
    if action.get("type") == "focus_reschedule":
        payload = action.get("payload") or {}
        scheduled = payload.get("scheduled") or []
        parked = payload.get("parked") or []
        lines = [f"Fokus neu planen: {payload.get('project')} am {payload.get('date')}"]
        if scheduled:
            lines.append(f"{len(scheduled)} ToDo(s) in freie Slots:")
            for move in scheduled[:6]:
                lines.append(f"- {_format_move_target(move)}: {move.get('text')}")
        if parked:
            lines.append(f"{len(parked)} ToDo(s) auf spaeter/ohne Uhrzeit:")
            for move in parked[:6]:
                lines.append(f"- {_format_move_target(move)}: {move.get('text')}")
        return "\n".join(lines)
    if action.get("type") == "todo_project_status":
        payload = action.get("payload") or {}
        return f"Projekt parken: {payload.get('project')} ({payload.get('count') or len(payload.get('todo_ids') or [])} offene Aufgabe(n) auf wartet setzen)"
    if action.get("type") == "shopping_add":
        items = action.get("payload", {}).get("items") or []
        labels = []
        for item in items[:12]:
            amount = " ".join(part for part in (item.get("quantity"), item.get("unit")) if part).strip()
            prefix = f"{amount} " if amount else ""
            labels.append(f"{prefix}{item.get('text')}")
        return "Einkaufsliste: " + ", ".join(labels)
    if action.get("type") == "note_append":
        payload = action.get("payload") or {}
        topic = f" [{payload.get('topic')}]" if payload.get("topic") else ""
        return f"Notiz{topic}: {payload.get('text')}"
    if action.get("type") == "agata_scheduler_create":
        payload = action.get("payload") or {}
        cast_label = "Wohnzimmer" if payload.get("cast") is not False else "nur lokal"
        extras = []
        if payload.get("silence_ms") is not None:
            extras.append(f"Pause {payload.get('silence_ms')} ms")
        if payload.get("volume") is not None:
            extras.append(f"Lautstaerke {payload.get('volume')}")
        if payload.get("jitter_minutes"):
            extras.append(f"Jitter {payload.get('jitter_minutes')} min")
        if payload.get("skip_if_recent_minutes"):
            extras.append(f"Skip wenn juenger als {payload.get('skip_if_recent_minutes')} min")
        suffix = f" ({', '.join(extras)})" if extras else ""
        schedule_label = f"einmalig am {payload.get('date')}" if payload.get("date") else agata_scheduler_days_label(payload.get("days") or [])
        return f"Agata-Impuls: {schedule_label} um {payload.get('time')} Uhr, Mood {payload.get('mood')}, Ausgabe {cast_label}{suffix}: {payload.get('text')}"
    return "Aktion"

def set_pending_voice_action(action: dict) -> None:
    global _voice_pending_action, _voice_pending_clarification
    with _voice_action_lock:
        _voice_pending_action = action
        _voice_pending_clarification = None

def pop_pending_voice_action() -> dict | None:
    global _voice_pending_action
    with _voice_action_lock:
        action = _voice_pending_action
        _voice_pending_action = None
    return action

def peek_pending_voice_action() -> dict | None:
    with _voice_action_lock:
        return dict(_voice_pending_action) if _voice_pending_action else None

def set_pending_voice_clarification(prompt: str, action: dict | None) -> bool:
    global _voice_pending_clarification
    clarification = agata_clarifications.make(prompt, action)
    with _voice_action_lock:
        if clarification:
            stored = dict(clarification)
            stored["recorded_at"] = datetime.now().isoformat(timespec="seconds")
            _voice_pending_clarification = stored
            return True
        _voice_pending_clarification = None
        return False

def pop_pending_voice_clarification() -> dict | None:
    global _voice_pending_clarification
    with _voice_action_lock:
        clarification = _voice_pending_clarification
        _voice_pending_clarification = None
    return clarification

def peek_pending_voice_clarification(max_age_seconds: int = 900) -> dict | None:
    global _voice_pending_clarification
    with _voice_action_lock:
        if not _voice_pending_clarification:
            return None
        recorded_at = str(_voice_pending_clarification.get("recorded_at") or "")
        try:
            age = (datetime.now() - datetime.fromisoformat(recorded_at)).total_seconds() if recorded_at else 0
        except ValueError:
            age = 0
        if max_age_seconds > 0 and age > max_age_seconds:
            _voice_pending_clarification = None
            return None
        return dict(_voice_pending_clarification)

def set_last_voice_action_result(result: dict | None) -> None:
    global _voice_last_action_result
    with _voice_action_lock:
        if isinstance(result, dict):
            stored = dict(result)
            stored["recorded_at"] = datetime.now().isoformat(timespec="seconds")
            _voice_last_action_result = stored
        else:
            _voice_last_action_result = None

def peek_last_voice_action_result(max_age_seconds: int = 900) -> dict | None:
    global _voice_last_action_result
    with _voice_action_lock:
        if not _voice_last_action_result:
            return None
        recorded_at = str(_voice_last_action_result.get("recorded_at") or "")
        try:
            age = (datetime.now() - datetime.fromisoformat(recorded_at)).total_seconds() if recorded_at else 0
        except ValueError:
            age = 0
        if max_age_seconds > 0 and age > max_age_seconds:
            _voice_last_action_result = None
            return None
        return dict(_voice_last_action_result)

def save_agata_action_ledger(
    result: dict | None,
    *,
    prompt: str = "",
    source: str = "",
    turn_id: str | None = None,
    conversation_id: str = AGATA_DEFAULT_CONVERSATION_ID,
) -> dict | None:
    if os.environ.get("HOMARA_DISABLE_ACTION_LEDGER") == "1":
        return None
    if not isinstance(result, dict) or not result:
        return None
    entry = agata_action_ledger.build_entry(result, prompt=prompt, source=source, turn_id=turn_id)
    payload_json = json.dumps(entry.get("payload") or {}, ensure_ascii=False, sort_keys=True)
    with get_db_conn() as conn:
        cursor = conn.execute(
            """
            INSERT INTO agata_action_ledger(
              conversation_id, turn_id, source, status, domain, action, target, message,
              payload_json, requires_confirmation, error, prompt, truth, created_at
            )
            VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                conversation_id,
                entry.get("turn_id") or None,
                entry.get("source") or "voice_action",
                entry.get("status") or "unknown",
                entry.get("domain") or "unknown",
                entry.get("action") or "unknown",
                entry.get("target") or "",
                entry.get("message") or "",
                payload_json,
                1 if entry.get("requires_confirmation") else 0,
                entry.get("error") or "",
                entry.get("prompt") or "",
                entry.get("truth") or "",
                entry.get("created_at") or datetime.now().isoformat(timespec="seconds"),
            ),
        )
        entry["id"] = int(cursor.lastrowid)
    return entry

def load_agata_action_ledger(
    limit: int = 5,
    *,
    max_age_seconds: int | None = 24 * 60 * 60,
    conversation_id: str = AGATA_DEFAULT_CONVERSATION_ID,
) -> list[dict]:
    try:
        clean_limit = max(1, min(int(limit or 5), 25))
    except (TypeError, ValueError):
        clean_limit = 5
    with get_db_conn() as conn:
        rows = conn.execute(
            """
            SELECT id, conversation_id, turn_id, source, status, domain, action, target, message,
                   payload_json, requires_confirmation, error, prompt, truth, created_at
            FROM agata_action_ledger
            WHERE conversation_id = ?
            ORDER BY id DESC
            LIMIT ?
            """,
            (conversation_id, clean_limit),
        ).fetchall()
    entries = [_agata_action_ledger_row(row) for row in rows]
    if max_age_seconds is not None and max_age_seconds > 0:
        now = datetime.now()
        fresh = []
        for entry in entries:
            try:
                age = (now - datetime.fromisoformat(str(entry.get("created_at") or ""))).total_seconds()
            except ValueError:
                age = 0
            if age <= max_age_seconds:
                fresh.append(entry)
        return fresh
    return entries

def current_agata_action_result(max_age_seconds: int = 900) -> dict | None:
    result = peek_last_voice_action_result(max_age_seconds=max_age_seconds)
    if result:
        return result
    entries = load_agata_action_ledger(limit=1, max_age_seconds=max_age_seconds)
    if not entries:
        return None
    return agata_action_ledger.result_from_entry(entries[0])

def format_agata_action_ledger_for_prompt(limit: int = 5) -> str:
    return agata_action_ledger.format_for_prompt(load_agata_action_ledger(limit=limit))

def record_voice_action_result(result: dict | None, *, prompt: str = "", source: str = "", turn_id: str | None = None) -> dict | None:
    if not isinstance(result, dict):
        set_last_voice_action_result(result)
        return result
    stored = dict(result)
    entry = save_agata_action_ledger(stored, prompt=prompt, source=source, turn_id=turn_id)
    if isinstance(entry, dict):
        stored["ledger_id"] = entry.get("id")
        stored["ledger_created_at"] = entry.get("created_at")
        stored["ledger_truth"] = entry.get("truth")
    set_last_voice_action_result(stored)
    return stored

def _agata_action_ledger_row(row) -> dict:
    payload = {}
    try:
        payload = json.loads(row["payload_json"] or "{}")
    except (TypeError, json.JSONDecodeError):
        payload = {}
    return {
        "id": int(row["id"]),
        "conversation_id": str(row["conversation_id"] or ""),
        "turn_id": str(row["turn_id"] or ""),
        "source": str(row["source"] or ""),
        "status": str(row["status"] or "unknown"),
        "domain": str(row["domain"] or "unknown"),
        "action": str(row["action"] or "unknown"),
        "target": str(row["target"] or ""),
        "message": str(row["message"] or ""),
        "payload": payload if isinstance(payload, dict) else {},
        "requires_confirmation": bool(row["requires_confirmation"]),
        "error": str(row["error"] or ""),
        "prompt": str(row["prompt"] or ""),
        "truth": str(row["truth"] or ""),
        "created_at": str(row["created_at"] or ""),
    }

def apply_pending_voice_action(action: dict) -> str:
    if action.get("type") == "direct_reply":
        return str(action.get("reply") or "")
    if action.get("type") == "todo_create":
        todo_id = create_week_todo(action["payload"])
        return f"Erledigt. Ich habe das ToDo angelegt: {describe_pending_action(action)}."
    if action.get("type") == "todo_delete":
        payload = action.get("payload") or {}
        ids = [int(item) for item in payload.get("ids") or [] if str(item).isdigit()]
        if not ids:
            raise ValueError("Mir fehlt das ToDo zum Loeschen.")
        changed = 0
        for todo_id in ids:
            if delete_week_todo(todo_id):
                changed += 1
        if changed <= 0:
            raise ValueError("Das ToDo ist nicht mehr vorhanden.")
        return f"Erledigt. Ich habe geloescht: {describe_pending_action(action)}."
    if action.get("type") == "todo_bulk_create":
        payload = action.get("payload") or {}
        tasks = payload.get("tasks") or []
        created = []
        skipped = 0
        for task in tasks:
            project = str(task.get("project") or payload.get("project") or "").strip()
            text = str(task.get("text") or "").strip()
            if not text:
                continue
            if todo_exists(project, text):
                skipped += 1
                continue
            item = dict(task)
            item["project"] = project
            created.append(create_week_todo(item))
        if not created and skipped:
            return f"Erledigt im Sinne von: war schon da. Ich habe keine Duplikate angelegt: {describe_pending_action(action)}."
        if not created:
            raise ValueError("Ich konnte keine Aufgabe aus dem Plan anlegen.")
        extra = f" {skipped} vorhandene Aufgabe(n) habe ich nicht doppelt angelegt." if skipped else ""
        return f"Erledigt. Ich habe {len(created)} Aufgaben fuer {payload.get('project') or 'das Projekt'} angelegt.{extra}"
    if action.get("type") == "todo_series_create":
        payload = action.get("payload") or {}
        tasks = payload.get("tasks") or []
        if not tasks:
            raise ValueError("Mir fehlen die ToDos fuer die Serie.")
        created = []
        skipped = 0
        with get_db_conn() as conn:
            task_dates = [
                datetime.strptime(task["week_start"], "%Y-%m-%d").date() + timedelta(days=int(task["day"]))
                for task in tasks
            ]
            blockers = _calendar_all_day_blocker_dates(conn, min(task_dates), max(task_dates)) if task_dates else {}
            for task in tasks:
                task_day = datetime.strptime(task["week_start"], "%Y-%m-%d").date() + timedelta(days=int(task["day"]))
                if task_day.isoformat() in blockers:
                    skipped += 1
                    continue
                project = str(task.get("project") or "").strip()
                text = str(task.get("text") or "").strip()
                planned_time = str(task.get("planned_time") or "").strip()
                planned_end_time = str(task.get("planned_end_time") or "").strip()
                if _todo_same_day_exists(conn, project, text, task_day, planned_time, planned_end_time):
                    skipped += 1
                    continue
                if planned_time and planned_end_time:
                    start_dt = datetime.fromisoformat(f"{task_day.isoformat()}T{planned_time}")
                    end_dt = datetime.fromisoformat(f"{task_day.isoformat()}T{planned_end_time}")
                    if sleep_block_for(start_dt, end_dt):
                        skipped += 1
                        continue
                    if find_calendar_conflict(conn, start_dt.isoformat(timespec="minutes"), end_dt.isoformat(timespec="minutes")):
                        skipped += 1
                        continue
                    if _todo_time_conflict_exists(conn, task_day, planned_time, planned_end_time):
                        skipped += 1
                        continue
                created.append(create_week_todo(task))
        if not created and skipped:
            return "Erledigt im Sinne von: Es war nach der letzten Pruefung nichts Neues mehr frei. Ich habe keine Duplikate angelegt."
        if not created:
            raise ValueError("Ich konnte kein ToDo aus der Serie anlegen.")
        extra = f" {skipped} ToDo(s) habe ich beim Speichern wegen Duplikat, Blocker oder Konflikt uebersprungen." if skipped else ""
        return f"Erledigt. Ich habe {len(created)} ToDos angelegt.{extra}"
    if action.get("type") == "todo_reschedule":
        payload = action.get("payload") or {}
        moves = payload.get("moves") or []
        changed = 0
        for move in moves:
            todo_id = move.get("id")
            if not todo_id:
                continue
            update_payload = {
                "week_start": move.get("week_start"),
                "day": move.get("day"),
                "planned_time": "",
                "planned_end_time": "",
            }
            if move.get("planned_time") and move.get("planned_end_time"):
                update_payload["planned_time"] = move.get("planned_time")
                update_payload["planned_end_time"] = move.get("planned_end_time")
            if update_week_todo(int(todo_id), update_payload):
                changed += 1
        if payload.get("source") == "todo_day_plan":
            scope = str(payload.get("scope") or "").strip()
            target = "deinen Haushaltstag" if scope == "Haushalt" else f"deinen {scope or 'To-do'}-Tag"
            return f"Erledigt. Ich habe {changed} vorhandene Aufgabe(n) fuer {target} eingeplant."
        if payload.get("source") == "planning_time_slot":
            return f"Erledigt. Ich habe {changed} Aufgabe(n) in freie Slots eingeplant."
        return f"Erledigt. Ich habe {changed} liegengebliebene Aufgabe(n) neu einsortiert. Der Haufen hat jetzt wenigstens ein Datum."
    if action.get("type") == "focus_reschedule":
        moves = (action.get("payload") or {}).get("moves") or []
        changed = 0
        skipped = 0
        for move in moves:
            todo_id = move.get("id")
            if not todo_id:
                skipped += 1
                continue
            planned_time = str(move.get("planned_time") or "").strip()
            planned_end_time = str(move.get("planned_end_time") or "").strip()
            task_day = datetime.strptime(move["week_start"], "%Y-%m-%d").date() + timedelta(days=int(move["day"]))
            if planned_time and planned_end_time:
                start_dt = datetime.fromisoformat(f"{task_day.isoformat()}T{planned_time}")
                end_dt = datetime.fromisoformat(f"{task_day.isoformat()}T{planned_end_time}")
                with get_db_conn() as conn:
                    blockers = _calendar_all_day_blocker_dates(conn, task_day, task_day)
                    if task_day.isoformat() in blockers or sleep_block_for(start_dt, end_dt):
                        skipped += 1
                        continue
                    if find_calendar_conflict(conn, start_dt.isoformat(timespec="minutes"), end_dt.isoformat(timespec="minutes")):
                        skipped += 1
                        continue
                    if _todo_time_conflict_exists(conn, task_day, planned_time, planned_end_time, ignore_todo_id=int(todo_id)):
                        skipped += 1
                        continue
            if update_week_todo(int(todo_id), {
                "week_start": move.get("week_start"),
                "day": move.get("day"),
                "planned_time": planned_time,
                "planned_end_time": planned_end_time,
            }):
                changed += 1
            else:
                skipped += 1
        extra = f" {skipped} ToDo(s) habe ich wegen neuer Konflikte ausgelassen." if skipped else ""
        return f"Erledigt. Ich habe den Fokus umgeplant: {changed} ToDo(s) verschoben.{extra}"
    if action.get("type") == "todo_project_status":
        payload = action.get("payload") or {}
        status = normalize_todo_status(payload.get("status") or "waiting")
        changed = 0
        for todo_id in payload.get("todo_ids") or []:
            if update_week_todo(int(todo_id), {"status": status}):
                changed += 1
        return f"Erledigt. {payload.get('project') or 'Das Projekt'} ist geparkt: {changed} Aufgabe(n) stehen jetzt auf wartet."
    if action.get("type") == "calendar_create":
        event = prepare_calendar_event(action["payload"])
        now = datetime.now().isoformat(timespec="seconds")
        with get_db_conn() as conn:
            if not event["all_day"]:
                conflict = find_calendar_conflict(conn, event["starts_at"], event["ends_at"])
                if conflict:
                    start = str(conflict.get("starts_at") or "")[11:16]
                    end = str(conflict.get("ends_at") or "")[11:16]
                    raise ValueError(f"Der Termin ueberschneidet sich mit {conflict.get('title')} ({start}-{end}).")
            insert_calendar_event(conn, event, now)
        return f"Erledigt. Ich habe den Kalendereintrag angelegt: {describe_pending_action(action)}."
    if action.get("type") == "calendar_bulk_create":
        payload = action.get("payload") or {}
        raw_events = payload.get("events") or []
        if not raw_events:
            raise ValueError("Mir fehlen die Termine fuer die Serie.")
        events = [prepare_calendar_event(item) for item in raw_events]
        now = datetime.now().isoformat(timespec="seconds")
        ids = []
        skipped = 0
        with get_db_conn() as conn:
            event_dates = [parse_calendar_datetime(event["starts_at"], "Start").date() for event in events]
            blockers = _calendar_all_day_blocker_dates(conn, min(event_dates), max(event_dates)) if event_dates else {}
            for event in events:
                day_key = str(event["starts_at"] or "")[:10]
                if day_key in blockers:
                    skipped += 1
                    continue
                if _calendar_same_event_exists(conn, event["title"], event["starts_at"], event["ends_at"]):
                    skipped += 1
                    continue
                if not event["all_day"]:
                    conflict = find_calendar_conflict(conn, event["starts_at"], event["ends_at"])
                    if conflict:
                        skipped += 1
                        continue
                ids.append(insert_calendar_event(conn, event, now))
        if not ids and skipped:
            return "Erledigt im Sinne von: Es war nach der letzten Pruefung nichts Neues mehr frei. Ich habe keine Duplikate angelegt."
        if not ids:
            raise ValueError("Ich konnte keinen Termin aus der Serie anlegen.")
        extra = f" {skipped} Termin(e) habe ich beim Speichern wegen Duplikat oder Konflikt uebersprungen." if skipped else ""
        return f"Erledigt. Ich habe {len(ids)} Kalendereintraege angelegt.{extra}"
    if action.get("type") == "calendar_delete":
        payload = action.get("payload") or {}
        ids = [int(item) for item in payload.get("ids") or [] if str(item).isdigit()]
        if not ids:
            raise ValueError("Mir fehlt der Termin zum Loeschen.")
        placeholders = ",".join("?" for _ in ids)
        with get_db_conn() as conn:
            cur = conn.execute(f"DELETE FROM calendar_events WHERE id IN ({placeholders})", ids)
        if cur.rowcount <= 0:
            raise ValueError("Der Termin ist nicht mehr vorhanden.")
        return f"Erledigt. Ich habe den Termin geloescht: {describe_pending_action(action)}."
    if action.get("type") == "shopping_add":
        items = action.get("payload", {}).get("items") or []
        if not items:
            raise ValueError("Ich habe keinen Artikel fuer die Einkaufsliste gefunden.")
        for item in items:
            create_shopping_item(item)
        return f"Erledigt. Ich habe das auf die Einkaufsliste gesetzt: {describe_pending_action(action)}."
    if action.get("type") == "note_append":
        payload = action.get("payload") or {}
        append_note(payload.get("text") or "", payload.get("topic") or "")
        return f"Erledigt. Ich habe die Notiz gespeichert: {describe_pending_action(action)}."
    if action.get("type") == "agata_scheduler_create":
        payload = action.get("payload") or {}
        upsert_agata_scheduled_event(payload)
        test_result = ""
        if payload.get("test_once") is not False:
            try:
                result = synthesize_scheduled_voice(payload.get("text") or "", payload.get("mood"), silence_ms=payload.get("silence_ms"))
                if payload.get("cast") is not False:
                    cast_result = cast_voice_audio(result.get("audio_url") or "", request.host_url if request else "", volume_override=payload.get("volume"))
                    if cast_result.get("enabled") and not cast_result.get("ok"):
                        test_result = f" Der Test wurde erzeugt, aber Cast meldet: {cast_result.get('error') or 'unbekannter Fehler'}."
                    else:
                        test_result = " Ich sage es jetzt einmal als Test."
                else:
                    test_result = " Ich habe den Test lokal erzeugt."
            except Exception as exc:
                test_result = f" Der Test hat gerade nicht geklappt: {type(exc).__name__}."
        return f"Erledigt. Ich habe den Agata-Impuls gespeichert: {describe_pending_action(action)}.{test_result}"
    raise ValueError("Ich weiss nicht mehr, welche Aktion ich ausfuehren sollte.")

def handle_voice_action_prompt_result(prompt: str, history=None, intent_frame: dict | None = None) -> dict | None:
    if is_action_cancel(prompt):
        had_action = bool(pop_pending_voice_action())
        had_clarification = bool(pop_pending_voice_clarification())
        result = agata_action_result.cancelled(had_action=had_action or had_clarification)
        if had_action or had_clarification:
            return record_voice_action_result(result, prompt=prompt, source="cancelled")
        return None

    if is_action_confirmation(prompt):
        action = pop_pending_voice_action()
        if action:
            try:
                message = apply_pending_voice_action(action)
                result = agata_action_result.applied(action, message=message)
            except ValueError as e:
                message = f"Ich konnte es nicht speichern: {e}"
                result = agata_action_result.failed(action, message=message, error=str(e))
            source = "applied" if result.get("status") == "applied" else "failed"
            return record_voice_action_result(result, prompt=prompt, source=source)
        pending_clarification = peek_pending_voice_clarification()
        if pending_clarification:
            message = "Ich brauche noch die fehlende Angabe, bevor ich das vorbereiten kann."
            result = agata_action_result.for_detected_action({
                "type": "missing",
                "reply": message,
                "tool_action": pending_clarification.get("tool_action") or {},
            })
            return record_voice_action_result(result, prompt=prompt, source="pending_clarification")
        return None

    prompt_for_action = prompt
    pending_clarification = peek_pending_voice_clarification()
    if pending_clarification:
        clarified_prompt = agata_clarifications.merge_prompt(pending_clarification, prompt)
        if not clarified_prompt:
            return None
        prompt_for_action = clarified_prompt

    slot_frame = _voice_action_slot_frame(prompt_for_action, history, intent_frame if prompt_for_action == prompt else None)
    action = detect_voice_action(prompt_for_action, history, intent_frame=slot_frame)
    if not action:
        return None
    description = "" if action.get("type") in {"missing", "direct_reply"} else describe_pending_action(action)
    detected_result = agata_action_result.for_detected_action(action, description=description)
    if action.get("type") == "missing":
        set_pending_voice_clarification(prompt_for_action, action)
        return record_voice_action_result(detected_result, prompt=prompt_for_action, source="needs_info")
    if action.get("type") == "direct_reply":
        pop_pending_voice_clarification()
        return record_voice_action_result(detected_result, prompt=prompt_for_action, source="direct_reply")
    pop_pending_voice_clarification()
    set_pending_voice_action(action)
    message = agata_tool_actions.confirmation_message(action, description)
    result = agata_action_result.confirmation_result(action, description=description, message=message)
    return record_voice_action_result(result, prompt=prompt_for_action, source="needs_confirmation")

def handle_voice_action_prompt(prompt: str, history=None, intent_frame: dict | None = None) -> str | None:
    result = handle_voice_action_prompt_result(prompt, history, intent_frame=intent_frame)
    if not result:
        return None
    return agata_action_result.format_for_chat(result)

def build_daily_outlook_reply() -> str:
    metrics = build_metrics()
    trigger = pick_trigger(metrics)
    overview = build_daily_overview()
    planning = build_planning_overview()
    today = overview.get("today") if isinstance(overview.get("today"), dict) else {}
    events = today.get("events") if isinstance(today.get("events"), list) else []
    tasks = today.get("tasks") if isinstance(today.get("tasks"), list) else []
    next_action = planning.get("next_action") if isinstance(planning.get("next_action"), dict) else {}

    parts = []
    if events or tasks:
        parts.append(f"Dein Tag sieht nach {len(events)} Termin(en) und {len(tasks)} offenen Aufgabe(n) aus.")
    else:
        parts.append("Dein Tag sieht noch ziemlich frei aus. Das ist selten, also lass uns das nicht sofort ruinieren.")

    if events:
        labels = []
        for event in events[:3]:
            when = str(event.get("when") or "").strip()
            title = str(event.get("title") or "Termin").strip()
            labels.append(f"{when} {title}".strip())
        parts.append("Termine: " + "; ".join(labels) + ".")

    if tasks:
        labels = []
        for task in tasks[:4]:
            time_label = str(task.get("planned_time") or "").strip()
            title = str(task.get("text") or "Aufgabe").strip()
            labels.append(f"{time_label} {title}".strip())
        parts.append("Aufgaben: " + "; ".join(labels) + ".")

    if trigger:
        parts.append(f"Achtungspunkt: {trigger.get('code')} - {trigger.get('why')}.")

    if next_action:
        title = str(next_action.get("title") or (next_action.get("task") or {}).get("text") or "").strip()
        if title:
            parts.append(f"Mein Vorschlag: Fang mit {title} an.")
        slot = next_action.get("slot_hint") if isinstance(next_action.get("slot_hint"), dict) else {}
        if slot.get("label"):
            parts.append(f"Ich sehe dafuer ein freies Fenster: {slot.get('label')}.")
    elif tasks:
        first = str(tasks[0].get("text") or "").strip()
        if first:
            parts.append(f"Mein Vorschlag: Nimm zuerst {first}.")

    return " ".join(parts).strip()

def voice_reply_chunks(reply: str):
    for chunk in re.split(r"(\s+)", str(reply or "")):
        if chunk:
            yield chunk

def resolve_direct_voice_chat_reply(prompt: str, history=None, mood: dict | None = None) -> dict | None:
    current_mood = mood or derive_agata_mood(prompt, history)
    now, _tz_name = homara_now()
    pending_action = peek_pending_voice_action()
    pending_clarification = peek_pending_voice_clarification()
    current_place = current_user_place()
    turn = agata_turn_analysis.analyze(prompt, history=history, has_pending_action=bool(pending_action))
    slot_frame = agata_intent_slots.analyze(prompt, turn, has_pending_action=bool(pending_action))
    perception = agata_perception.analyze(prompt, history=history, turn=turn, place=current_place, intent_frame=slot_frame)
    runtime_turn = agata_runtime.build_turn(
        prompt=prompt,
        history=history,
        session_state=load_agata_session_state()[0],
        current_place=current_place,
        pending_action=pending_action,
        last_action_result=current_agata_action_result(),
        working_memory=load_agata_working_memory(),
        direct_candidate=True,
        turn_analysis_data=turn,
        slot_frame=slot_frame,
        perception_data=perception,
        now=now,
    )
    policy_decision = runtime_turn["policy_decision"]
    policy_routes_to_tool = agata_policy.should_route_to_tool(policy_decision)
    if is_simple_agata_greeting(prompt):
        return {"reply": time_consistent_greeting_reply(), "mood": current_mood, "mood_changed": False}

    if is_sex_mode_command(prompt):
        return {
            "reply": "Okay. Ich nehme das als klares Signal fuer sinnliche Naehe.\n\nIch bleibe Agata und knuepfe an Ort, Haltung und Stimmung an.",
            "mood": current_mood,
            "mood_changed": False,
        }
    if is_normal_mode_command(prompt):
        return {
            "reply": "Okay. Ich komme wieder in den normalen Modus. Ruhig, aufmerksam und mit beiden Fuessen auf dem Boden.",
            "mood": default_agata_mood(),
            "mood_changed": True,
        }
    if is_du_preference_correction(prompt, history):
        return {"reply": build_du_preference_reply(), "mood": current_mood, "mood_changed": False}
    if is_agata_context_status_question(prompt):
        return {"reply": build_agata_context_status_reply(prompt, history), "mood": current_mood, "mood_changed": False}
    if is_real_agata_message_request(prompt, history):
        return {"reply": build_real_agata_message_reply(), "mood": current_mood, "mood_changed": False}
    if agata_replay_inbox.is_analysis_request(prompt):
        return {"reply": build_agata_replay_analysis_reply(history), "mood": current_mood, "mood_changed": False}
    if is_time_or_date_followup(prompt, history):
        return {"reply": build_time_or_date_reply(prompt), "mood": current_mood, "mood_changed": False}
    if (
        turn.get("primary_intent") == "daily_outlook"
        and agata_turn_analysis.allows_direct(turn, "daily_outlook")
        and policy_decision.get("action") == "direct_reply"
    ):
        return {"reply": build_daily_outlook_reply(), "mood": current_mood, "mood_changed": False}
    if is_agata_scene_fact_question(prompt) and agata_scene_active_for_state_questions():
        return {"reply": build_agata_scene_fact_reply(prompt, history), "mood": current_mood, "mood_changed": False}
    if is_agata_scene_status_question(prompt):
        return {"reply": build_agata_scene_status_reply(prompt, history), "mood": current_mood, "mood_changed": False}
    if is_user_desire_guess_question(prompt):
        return {"reply": build_user_desire_guess_reply(prompt, history), "mood": current_mood, "mood_changed": False}

    if pending_clarification and not pending_action:
        action_reply = handle_voice_action_prompt(prompt, history, intent_frame=slot_frame)
        if action_reply:
            return {"reply": action_reply, "mood": current_mood, "mood_changed": False}

    if (
        (
            is_user_location_question(prompt)
            and agata_turn_analysis.allows_direct(turn, "location_query")
            and policy_decision.get("action") == "direct_reply"
        )
        or (not pending_action and is_user_location_followup(prompt, history))
    ):
        return {"reply": build_user_location_reply(), "mood": current_mood, "mood_changed": False}

    if is_user_workplace_question(prompt):
        return {"reply": build_user_workplace_reply(), "mood": current_mood, "mood_changed": False}

    place_learning_reply = build_user_place_learning_reply(prompt, history)
    if place_learning_reply:
        if (
            agata_turn_analysis.allows_direct(turn, "place_learn")
            and policy_decision.get("tool_domain") == "place"
        ):
            return {"reply": place_learning_reply, "mood": current_mood, "mood_changed": False}
        append_voice_debug(
            "TURN ANALYSIS",
            "place learned as side effect; direct place reply suppressed",
            analysis=json.dumps(turn, ensure_ascii=False),
            side_effect_reply=place_learning_reply,
        )

    if is_background_research_followup(prompt):
        job = latest_background_research_job("done")
        if job:
            return {"reply": format_research_job_reply(job), "mood": current_mood, "mood_changed": False}

    if is_agata_knowledge_context_question(prompt) and not agata_research.is_research_request(prompt):
        knowledge_reply = build_known_knowledge_reply(prompt)
        if knowledge_reply:
            return {"reply": knowledge_reply, "mood": current_mood, "mood_changed": False}

    if policy_routes_to_tool and calendar_delete_context_text(prompt, history):
        action_reply = handle_voice_action_prompt(prompt, history, intent_frame=slot_frame)
        if action_reply:
            return {"reply": action_reply, "mood": current_mood, "mood_changed": False}

    calendar_reply = build_calendar_lookup_direct_reply(prompt, history)
    if calendar_reply:
        return {"reply": calendar_reply, "mood": current_mood, "mood_changed": False}

    action_reply = None
    if policy_routes_to_tool and (
        is_action_cancel(prompt)
        or is_action_confirmation(prompt)
        or policy_decision.get("action") == "research"
    ):
        action_reply = handle_voice_action_prompt(prompt, history, intent_frame=slot_frame)
        if action_reply:
            return {"reply": action_reply, "mood": current_mood, "mood_changed": False}

    memory_kind = agata_memory_question_kind(prompt, history)
    if memory_kind:
        return {"reply": build_agata_memory_reply(memory_kind), "mood": current_mood, "mood_changed": False}

    if (
        is_agata_current_activity_question(prompt)
        and agata_turn_analysis.allows_direct(turn, "current_activity")
        and policy_decision.get("action") == "direct_reply"
    ):
        return {"reply": current_activity_fallback(prompt), "mood": current_mood, "mood_changed": False}

    if policy_routes_to_tool:
        action_reply = handle_voice_action_prompt(prompt, history, intent_frame=slot_frame)
        if action_reply:
            return {"reply": action_reply, "mood": current_mood, "mood_changed": False}

    game_reply = build_word_association_reply(prompt, history)
    if game_reply:
        return {"reply": game_reply, "mood": current_mood, "mood_changed": False}
    if is_weather_question(prompt):
        return {"reply": build_weather_reply(), "mood": current_mood, "mood_changed": False}
    if is_planning_question(prompt):
        return {"reply": build_agata_planning_reply(), "mood": current_mood, "mood_changed": False}
    return None

# ----------------------------
# Daily Signal: LLM (Ollama) optional
# ----------------------------
OLLAMA_URL = os.environ.get("OLLAMA_URL", "http://localhost:11434/api/generate").strip()
OLLAMA_MODEL_DEFAULT = "llama3.1:8b"
OLLAMA_NUM_CTX_DEFAULT = 32768
OLLAMA_VOICE_NUM_THREAD_DEFAULT = 12
OLLAMA_KEEP_ALIVE_DEFAULT = "30m"
OLLAMA_MODEL_CACHE_TTL_SECONDS = 60
AGATA_STREAM_CONTINUE_SECONDS_DEFAULT = 22
AGATA_STREAM_CONTINUE_TURNS_DEFAULT = 3
_ollama_model_cache = {"desired": "", "model": "", "expires_at": 0.0}

def configured_ollama_model() -> str:
    env_model = os.environ.get("OLLAMA_MODEL")
    if env_model is not None:
        return env_model.strip()
    return str(load_config().get("ollama_model") or OLLAMA_MODEL_DEFAULT).strip()

def configured_ollama_num_ctx() -> int:
    raw = os.environ.get("OLLAMA_NUM_CTX")
    if raw is None:
        raw = load_config().get("ollama_num_ctx", OLLAMA_NUM_CTX_DEFAULT)
    try:
        value = int(raw)
    except (TypeError, ValueError):
        value = OLLAMA_NUM_CTX_DEFAULT
    return max(4096, value)

def configured_ollama_voice_num_thread() -> int:
    raw = os.environ.get("OLLAMA_VOICE_NUM_THREAD")
    if raw is None:
        raw = load_config().get("ollama_voice_num_thread", OLLAMA_VOICE_NUM_THREAD_DEFAULT)
    try:
        value = int(raw)
    except (TypeError, ValueError):
        value = OLLAMA_VOICE_NUM_THREAD_DEFAULT
    return max(1, min(value, 32))

def configured_ollama_keep_alive() -> str:
    raw = os.environ.get("OLLAMA_KEEP_ALIVE")
    if raw is None:
        raw = load_config().get("ollama_keep_alive", OLLAMA_KEEP_ALIVE_DEFAULT)
    value = str(raw or "").strip()
    return value or OLLAMA_KEEP_ALIVE_DEFAULT

def configured_agata_stream_continue_seconds() -> int:
    raw = os.environ.get("AGATA_STREAM_CONTINUE_SECONDS")
    if raw is None:
        raw = load_config().get("agata_stream_continue_seconds", AGATA_STREAM_CONTINUE_SECONDS_DEFAULT)
    try:
        value = int(raw)
    except (TypeError, ValueError):
        value = AGATA_STREAM_CONTINUE_SECONDS_DEFAULT
    return max(0, min(value, 60))

def configured_agata_stream_continue_turns() -> int:
    raw = os.environ.get("AGATA_STREAM_CONTINUE_TURNS")
    if raw is None:
        raw = load_config().get("agata_stream_continue_turns", AGATA_STREAM_CONTINUE_TURNS_DEFAULT)
    try:
        value = int(raw)
    except (TypeError, ValueError):
        value = AGATA_STREAM_CONTINUE_TURNS_DEFAULT
    return max(0, min(value, 8))

def ollama_options(temperature: float, num_predict: int) -> dict:
    return {
        "temperature": temperature,
        "num_predict": num_predict,
        "num_ctx": configured_ollama_num_ctx(),
    }

def ollama_voice_options(temperature: float, num_predict: int, sensual_mode: bool = False, longform: bool = False) -> dict:
    if longform:
        num_ctx = min(configured_ollama_num_ctx(), 16384)
    elif sensual_mode:
        num_ctx = min(configured_ollama_num_ctx(), 6144)
    else:
        num_ctx = min(configured_ollama_num_ctx(), 8192)
    return {
        "temperature": temperature,
        "num_predict": num_predict,
        "num_ctx": num_ctx,
        "repeat_penalty": 1.18,
        "num_thread": configured_ollama_voice_num_thread(),
    }

def get_ollama_model() -> str:
    desired_model = configured_ollama_model()
    if not OLLAMA_URL or not desired_model:
        return ""
    now = time.monotonic()
    if (
        _ollama_model_cache.get("desired") == desired_model
        and _ollama_model_cache.get("model")
        and float(_ollama_model_cache.get("expires_at") or 0.0) > now
    ):
        return str(_ollama_model_cache["model"])
    tags_url = OLLAMA_URL.replace("/api/generate", "/api/tags")
    try:
        r = requests.get(tags_url, timeout=3)
        r.raise_for_status()
        models = [item.get("name") for item in r.json().get("models", []) if item.get("name")]
    except Exception:
        return ""
    if not models or desired_model in models:
        resolved = desired_model
    else:
        resolved = models[0]
    _ollama_model_cache.update({
        "desired": desired_model,
        "model": resolved,
        "expires_at": now + OLLAMA_MODEL_CACHE_TTL_SECONDS,
    })
    return resolved

def fallback_daily_impulse(metrics: dict, trigger: dict | None, overview: dict) -> str:
    today = overview.get("today", {}) if isinstance(overview, dict) else {}
    events = today.get("events", []) if isinstance(today, dict) else []
    tasks = today.get("tasks", []) if isinstance(today, dict) else []
    projects = overview.get("projects", []) if isinstance(overview, dict) else []
    blocked = sum(int(project.get("blocked_tasks") or 0) for project in projects)
    active_load = len(events) + len(tasks)
    reactive = float(metrics.get("reactive_ratio_14d") or 0)

    if trigger or reactive >= 0.65 or blocked or active_load >= 8:
        return (
            "Vorsicht: Heute wirkt eher belastet oder eng.\n"
            f"Lage: {len(events)} Termine, {len(tasks)} Aufgaben, {blocked} blockierte Punkte, Reaktiv 14T {round(reactive * 100)} %.\n"
            "Option: Einen kleinen Fokusblock waehlen, danach Pause einplanen."
        )
    if active_load >= 5:
        return (
            "Achtsam: Der Tag ist machbar, aber nicht leer.\n"
            f"Lage: {len(events)} Termine und {len(tasks)} Aufgaben stehen an.\n"
            "Option: Heute lieber klein schneiden als alles auf einmal anfassen."
        )
    return (
        "Stabil: Keine deutliche Warnlage in den HOMARA-Daten.\n"
        f"Lage: {len(events)} Termine, {len(tasks)} Aufgaben, Reaktiv 14T {round(reactive * 100)} %.\n"
        "Option: Einen sinnvollen Projektschritt machen und Energie im Blick behalten."
    )

def llm_impulse(metrics: dict, trigger: dict | None, overview: dict | None = None):
    # Wenn du LLM spaeter abschalten willst: setze OLLAMA_MODEL="" oder OLLAMA_URL=""
    model = get_ollama_model()
    if not OLLAMA_URL or not model:
        return None

    system = (
        "Du bist ein nuechterner persoenlicher Dashboard-Assistent fuer HOMARA.\n"
        "Regeln:\n"
        "- Erfinde keine Daten und keine Gefuehle. Nutze nur die gelieferten HOMARA-Daten.\n"
        "- Keine Diagnose, keine Therapie, kein Motivationssprech.\n"
        "- Fehlende Daily-Log-Eintraege sind nur fehlende Dokumentation, kein Beweis fuer einen Zustand.\n"
        "- Sage bei fehlenden Kreativ-/Projektwerten: 'noch wenig dokumentiert', nicht 'Ausfall'.\n"
        "- Ziel: Einschaetzen, wie vorsichtig der Nutzer heute planen sollte.\n"
        "- Beruecksichtige Projektstand, heutige Termine, offene Aufgaben, blockierte Aufgaben und Reaktiv-Anteil.\n"
        "- Ausgabeformat: exakt 3 kurze Zeilen.\n"
        "  1) Zustand: Stabil / Achtsam / Vorsicht plus kurzer Grund\n"
        "  2) Lage: 1-2 konkrete Datenpunkte\n"
        "  3) Option: ein konkreter naechster Schritt oder Pause\n"
        "- Deutsch, direkt, respektvoll.\n"
    )
    payload = {"metrics": metrics, "trigger": trigger, "overview": overview or {}}
    prompt = system + "\nINPUT(JSON):\n" + json.dumps(payload, ensure_ascii=False)

    try:
        r = requests.post(
            OLLAMA_URL,
            json={
                "model": model,
                "prompt": prompt,
                "stream": False,
                "options": ollama_options(0.2, 180),
            },
            timeout=20,
        )
        r.raise_for_status()
        return (r.json().get("response") or "").strip()
    except Exception as e:
        log.warning("Ollama failed (%s). Falling back to None.", type(e).__name__)
        return None

def parse_llm_json(text: str):
    raw = (text or "").strip()
    if raw.startswith("```"):
        raw = raw.strip("`")
        if raw.lower().startswith("json"):
            raw = raw[4:].strip()
    start = raw.find("[")
    end = raw.rfind("]")
    if start >= 0 and end > start:
        raw = raw[start:end + 1]
    return json.loads(raw)

def fallback_project_plan_tasks(project: str, description: str = "") -> list[dict]:
    name = project.strip() or "Projekt"
    lower = f"{name} {description}".lower()
    if "comfy" in lower:
        texts = [
            "Installation oder vorhandene Installation starten und pruefen",
            "Grundbegriffe klaeren: Workflow, Node, Checkpoint, VAE, Sampler, Seed",
            "Ersten Text-to-Image-Workflow laden und einmal erfolgreich ausfuehren",
            "Workflow Schritt fuer Schritt lesen: welche Node macht was?",
            "Eigenen einfachen Workflow bauen und speichern",
            "Parameter-Test machen: Prompt, Seed, Steps und Sampler vergleichen",
            "Kurze Notiz schreiben: was verstanden, was noch unklar ist",
        ]
    else:
        texts = [
            "Ziel und Ergebnis klaeren",
            "Material, Links oder vorhandenen Stand sammeln",
            "Ersten kleinen Praxisschritt machen",
            "Ergebnis testen oder pruefen",
            "Offene Fragen notieren",
            "Naechsten Schritt festlegen",
        ]
    return [{"text": text, "duration_minutes": 30} for text in texts]

def llm_plan_project_tasks(project: str, description: str = "") -> list[dict]:
    model = get_ollama_model()
    if not OLLAMA_URL or not model:
        return fallback_project_plan_tasks(project, description)
    system = (
        "Du planst eine kleine HOMARA-Aufgabenserie fuer ein persoenliches Projekt.\n"
        "Antworte ausschliesslich als JSON-Array ohne Markdown.\n"
        "Jedes Element hat exakt diese Felder: text, duration_minutes.\n"
        "duration_minutes ist eine positive ganze Zahl zwischen 15 und 90.\n"
        "Deutsch, konkret, kleine Schritte, keine Erklaerungen.\n"
        "Keine Termine oder Uhrzeiten erfinden.\n"
        "5 bis 8 Aufgaben."
    )
    payload = {"project": project, "description": description}
    prompt = system + "\nINPUT(JSON):\n" + json.dumps(payload, ensure_ascii=False)
    try:
        r = requests.post(
            OLLAMA_URL,
            json={
                "model": model,
                "prompt": prompt,
                "stream": False,
                "options": ollama_options(0.25, 520),
            },
            timeout=35,
        )
        r.raise_for_status()
        items = parse_llm_json(r.json().get("response") or "")
    except Exception as exc:
        log.warning("Ollama project planning failed: %s", type(exc).__name__)
        return fallback_project_plan_tasks(project, description)

    cleaned = []
    for item in items[:8] if isinstance(items, list) else []:
        if not isinstance(item, dict):
            continue
        text = re.sub(r"\s+", " ", str(item.get("text") or "")).strip(" .;-")
        if not text:
            continue
        try:
            duration = int(item.get("duration_minutes") or 30)
        except (TypeError, ValueError):
            duration = 30
        cleaned.append({"text": text[:180], "duration_minutes": max(15, min(90, duration))})
    return cleaned or fallback_project_plan_tasks(project, description)

def find_open_todo_for_text(query: str) -> dict | None:
    search = normalize_german_search_text(query)
    words = [word for word in re.findall(r"[a-z0-9Ã¤Ã¶Ã¼ÃŸ]+", search) if len(word) >= 3]
    with get_db_conn() as conn:
        rows = conn.execute(
            todo_select_sql() + """
            WHERE t.status != 'done'
            GROUP BY t.id
            ORDER BY
              t.week_start ASC,
              CASE WHEN t.day IS NULL THEN 8 ELSE t.day END,
              t.sort_order ASC,
              t.id ASC
            LIMIT 120
            """
        ).fetchall()
    best = None
    best_score = 0
    for row in rows:
        task = todo_row_to_dict(row)
        haystack = normalize_german_search_text(f"{task.get('project') or ''} {task.get('text') or ''}")
        score = sum(1 for word in words if word in haystack)
        if score > best_score:
            best = task
            best_score = score
    return best if best_score > 0 else None

def fallback_split_task(task: dict, hint: str = "") -> list[dict]:
    text = str(task.get("text") or "Aufgabe").strip()
    return [
        {"text": f"{text}: Ziel klaeren", "duration_minutes": 20},
        {"text": f"{text}: ersten kleinen Schritt umsetzen", "duration_minutes": 35},
        {"text": f"{text}: Ergebnis pruefen und notieren", "duration_minutes": 20},
    ]

def llm_split_task(task: dict, hint: str = "") -> list[dict]:
    model = get_ollama_model()
    if not OLLAMA_URL or not model:
        return fallback_split_task(task, hint)
    payload = {
        "task": {
            "text": task.get("text"),
            "project": task.get("project"),
            "status": task.get("status"),
        },
        "hint": hint,
    }
    system = (
        "Zerlege eine HOMARA-Aufgabe in kleine konkrete ToDos.\n"
        "Antworte ausschliesslich als JSON-Array ohne Markdown.\n"
        "Jedes Element hat exakt diese Felder: text, duration_minutes.\n"
        "3 bis 6 Aufgaben, deutsch, konkret, keine Termine erfinden."
    )
    try:
        r = requests.post(
            OLLAMA_URL,
            json={
                "model": model,
                "prompt": system + "\nINPUT(JSON):\n" + json.dumps(payload, ensure_ascii=False),
                "stream": False,
                "options": ollama_options(0.2, 420),
            },
            timeout=35,
        )
        r.raise_for_status()
        items = parse_llm_json(r.json().get("response") or "")
    except Exception as exc:
        log.warning("Ollama task split failed: %s", type(exc).__name__)
        return fallback_split_task(task, hint)
    cleaned = []
    for item in items[:6] if isinstance(items, list) else []:
        if not isinstance(item, dict):
            continue
        text = re.sub(r"\s+", " ", str(item.get("text") or "")).strip(" .;-")
        if not text:
            continue
        try:
            duration = int(item.get("duration_minutes") or 25)
        except (TypeError, ValueError):
            duration = 25
        cleaned.append({"text": text[:180], "duration_minutes": max(10, min(90, duration))})
    return cleaned or fallback_split_task(task, hint)

def build_split_task_action(prompt: str) -> dict | None:
    query = re.sub(r"(?i)\b(agata|bitte|mal|schneide|zerlege|teil|teile|splitte|mach|mache|aufgabe|todo|kleiner|kleine|schritte|in)\b", " ", prompt)
    query = re.sub(r"\s+", " ", query).strip(" .,:;-")
    task = find_open_todo_for_text(query or prompt)
    if not task:
        return {"type": "missing", "reply": "Ich kann eine Aufgabe schneiden, aber ich finde nicht sicher, welche. Nenn mir ein paar Woerter aus dem ToDo."}
    subtasks = llm_split_task(task, prompt)
    task_date = todo_task_date(task) or date.today()
    if task_date < date.today():
        task_date = date.today() + timedelta(days=1)
    payload_tasks = []
    for idx, item in enumerate(subtasks):
        payload_tasks.append({
            "text": item.get("text") or "",
            "project": task.get("project") or "",
            "planned_time": "",
            "planned_end_time": "",
            "week_start": week_start_for(task_date),
            "day": task_date.weekday(),
            "status": "open",
            "sort_order": int(task.get("sort_order") or 0) + idx + 1,
            "duration_minutes": item.get("duration_minutes") or 25,
        })
    return {
        "type": "todo_bulk_create",
        "payload": {
            "project": task.get("project") or "",
            "description": f"Geschnitten aus ToDo #{task.get('id')}: {task.get('text')}",
            "source_todo_id": task.get("id"),
            "tasks": payload_tasks,
        },
    }

def llm_plan_focus_tasks(project: str, starts_at: str, ends_at: str, description: str) -> list[dict]:
    model = get_ollama_model()
    if not OLLAMA_URL or not model:
        raise ValueError("Ollama ist nicht konfiguriert")

    start_dt = parse_calendar_datetime(starts_at, "Start")
    end_dt = parse_calendar_datetime(ends_at, "Ende")
    total_minutes = int((end_dt - start_dt).total_seconds() // 60)
    if total_minutes <= 0:
        raise ValueError("Fokusblock hat keinen gueltigen Zeitraum")

    system = (
        "Du planst Aufgaben fuer HOMARA.\n"
        "Antworte ausschliesslich als JSON-Array ohne Markdown.\n"
        "Jedes Element hat exakt diese Felder: text, duration_minutes.\n"
        "duration_minutes ist eine positive ganze Zahl.\n"
        "Die Summe darf die verfuegbaren Minuten nicht ueberschreiten.\n"
        "Deutsch, konkrete Aufgaben, keine Erklaerungen."
    )
    payload = {
        "project": project,
        "starts_at": starts_at,
        "ends_at": ends_at,
        "available_minutes": total_minutes,
        "description": description,
    }
    prompt = system + "\nINPUT(JSON):\n" + json.dumps(payload, ensure_ascii=False)

    r = requests.post(
        OLLAMA_URL,
        json={
            "model": model,
            "prompt": prompt,
            "stream": False,
            "options": ollama_options(0.1, 500),
        },
        timeout=45,
    )
    r.raise_for_status()
    items = parse_llm_json(r.json().get("response") or "")
    if not isinstance(items, list):
        raise ValueError("Ollama hat keine Aufgabenliste geliefert")

    cleaned = []
    used = 0
    for item in items[:12]:
        if not isinstance(item, dict):
            continue
        text = str(item.get("text") or "").strip()
        try:
            duration = int(item.get("duration_minutes") or 0)
        except (TypeError, ValueError):
            duration = 0
        if not text or duration <= 0:
            continue
        if used + duration > total_minutes:
            duration = total_minutes - used
        if duration <= 0:
            break
        cleaned.append({"text": text, "duration_minutes": duration})
        used += duration
    if not cleaned:
        raise ValueError("Ollama hat keine nutzbaren Aufgaben geliefert")
    return cleaned

# ----------------------------
# Routes: UI
# ----------------------------
@app.get("/healthz")
def healthcheck():
    return jsonify({"ok": True})


@app.get("/sw.js")
def pwa_service_worker():
    response = send_from_directory(BASE_DIR / "static", "sw.js", mimetype="application/javascript", max_age=0)
    response.headers["Service-Worker-Allowed"] = "/"
    response.cache_control.no_cache = True
    return response


@app.get("/")
def index():
    today_str = datetime.now().strftime("%A, %d. %B %Y")
    return render_template(
        "index.html",
        mantra=load_mantra(),
        weather=get_weather(),
        today=today_str,
        links=load_links(),
        notes_text=load_notes(),
        voice_ui_enabled=bool(voice_config().get("ui_enabled", False)),
    )


@app.get("/mobile")
def mobile_app_page():
    return render_template("mobile.html")


@app.get("/downloads/homara-android")
def download_android_app():
    if not ANDROID_APK.exists() or not ANDROID_APK.is_file():
        abort(404)
    response = send_from_directory(
        ANDROID_APK.parent,
        ANDROID_APK.name,
        as_attachment=True,
        download_name="HOMARA-Android.apk",
        mimetype="application/vnd.android.package-archive",
        max_age=0,
    )
    response.cache_control.no_cache = True
    return response


@app.get("/api/weather")
def api_weather():
    return jsonify(get_weather())

@app.get("/gestaltungsindex")
def gestaltungsindex():
    return render_template("gestaltungsindex.html")

@app.get("/todos")
def todos_page():
    return render_template("todos.html")


@app.get("/projects")
def projects_page():
    return render_template("projects.html")

@app.get("/shopping")
def shopping_page():
    return render_template("shopping.html")

@app.get("/household")
def household_page():
    return render_template("household.html")

@app.get("/notes")
def notes_page():
    return render_template("notes.html")

# ----------------------------
# Routes: API - notes
# ----------------------------
@app.get("/api/notes")
def api_get_notes():
    return jsonify({"text": load_notes()})

@app.post("/api/notes")
def api_save_notes():
    payload = request.get_json(silent=True) or {}
    text = (payload.get("text") or "").strip()
    save_notes(text)
    return jsonify({"ok": True})

@app.get("/api/notebooks")
def api_notebooks():
    return jsonify({"notebooks": load_notebooks()})


@app.get("/api/note-subcategories")
def api_note_subcategories():
    notebook_id = request.args.get("notebook_id", type=int)
    return jsonify({"subcategories": load_note_subcategories(notebook_id)})

@app.post("/api/notebooks")
def api_notebook_create():
    payload = request.get_json(silent=True) or {}
    try:
        notebook = create_notebook(payload.get("name"), payload.get("color"))
    except ValueError as e:
        return jsonify({"ok": False, "error": str(e)}), 400
    return jsonify({"ok": True, "notebook": notebook})

@app.patch("/api/notebooks/<int:notebook_id>")
def api_notebook_update(notebook_id):
    payload = request.get_json(silent=True) or {}
    try:
        notebook = update_notebook(notebook_id, payload)
    except ValueError as e:
        return jsonify({"ok": False, "error": str(e)}), 400
    if not notebook:
        return jsonify({"ok": False, "error": "Notizbuch nicht gefunden"}), 404
    return jsonify({"ok": True, "notebook": notebook})

@app.get("/api/note-pages")
def api_note_pages():
    notebook_id = request.args.get("notebook_id", type=int)
    query = str(request.args.get("q") or "").strip()
    subcategory = str(request.args.get("subcategory") or "").strip()
    archived = str(request.args.get("archived") or "0").lower() in {"1", "true", "yes"}
    trash = str(request.args.get("trash") or "0").lower() in {"1", "true", "yes"}
    limit = request.args.get("limit", default=200, type=int) or 200
    return jsonify({
        "notes": load_note_pages(notebook_id, query, archived, limit, subcategory, trash),
    })

@app.post("/api/note-pages")
def api_note_page_create():
    payload = request.get_json(silent=True) or {}
    try:
        note = create_note_page(payload)
    except ValueError as e:
        return jsonify({"ok": False, "error": str(e)}), 400
    return jsonify({"ok": True, "note": note})

@app.post("/api/note-pages/quick")
def api_note_page_quick_create():
    payload = request.get_json(silent=True) or {}
    try:
        note = create_quick_note(payload.get("text"), payload.get("notebook_id"))
    except ValueError as e:
        return jsonify({"ok": False, "error": str(e)}), 400
    return jsonify({"ok": True, "note": note})

@app.get("/api/note-pages/<int:note_id>")
def api_note_page(note_id):
    note = load_note_page(note_id)
    if not note:
        return jsonify({"ok": False, "error": "Notiz nicht gefunden"}), 404
    return jsonify({"note": note})

@app.patch("/api/note-pages/<int:note_id>")
def api_note_page_update(note_id):
    payload = request.get_json(silent=True) or {}
    try:
        note = update_note_page(note_id, payload)
    except ValueError as e:
        return jsonify({"ok": False, "error": str(e)}), 400
    if not note:
        return jsonify({"ok": False, "error": "Notiz nicht gefunden"}), 404
    return jsonify({"ok": True, "note": note})

@app.post("/api/note-pages/<int:note_id>/autosave")
def api_note_page_autosave(note_id):
    payload = request.get_json(silent=True) or {}
    try:
        note = update_note_page(note_id, payload)
    except ValueError as e:
        return jsonify({"ok": False, "error": str(e)}), 400
    if not note:
        return jsonify({"ok": False, "error": "Notiz nicht gefunden"}), 404
    return jsonify({"ok": True})

@app.delete("/api/note-pages/<int:note_id>")
def api_note_page_delete(note_id):
    if not delete_note_page(note_id):
        return jsonify({"ok": False, "error": "Notiz nicht gefunden"}), 404
    return jsonify({"ok": True, "retention_days": 7})


@app.post("/api/note-pages/<int:note_id>/restore")
def api_note_page_restore(note_id):
    note = restore_note_page(note_id)
    if not note:
        return jsonify({"ok": False, "error": "Notiz ist nicht mehr im Papierkorb"}), 404
    return jsonify({"ok": True, "note": note})

@app.get("/api/note-pages/<int:note_id>/attachments")
def api_note_attachments(note_id):
    if not load_note_page(note_id):
        return jsonify({"ok": False, "error": "Notiz nicht gefunden"}), 404
    return jsonify({"attachments": load_note_attachments(note_id)})

@app.post("/api/note-pages/<int:note_id>/attachments")
def api_note_attachment_create(note_id):
    uploaded_file = request.files.get("file")
    if not uploaded_file:
        return jsonify({"ok": False, "error": "Datei fehlt"}), 400
    try:
        attachment = create_note_attachment(note_id, uploaded_file)
    except LookupError as exc:
        return jsonify({"ok": False, "error": str(exc)}), 404
    except ValueError as exc:
        return jsonify({"ok": False, "error": str(exc)}), 400
    return jsonify({"ok": True, "attachment": attachment})

@app.delete("/api/note-attachments/<int:attachment_id>")
def api_note_attachment_delete(attachment_id):
    try:
        deleted = delete_note_attachment(attachment_id)
    except OSError as exc:
        return jsonify({"ok": False, "error": str(exc)}), 409
    if not deleted:
        return jsonify({"ok": False, "error": "Anhang nicht gefunden"}), 404
    return jsonify({"ok": True})

@app.get("/note-attachments/<int:attachment_id>")
def note_attachment_file(attachment_id):
    attachment = load_note_attachment_file(attachment_id)
    if not attachment:
        abort(404)
    stored_path = NOTE_ATTACHMENTS_DIR / Path(attachment["stored_name"]).name
    if not stored_path.exists() or not stored_path.is_file():
        abort(404)
    extension = stored_path.suffix.lower()
    inline_allowed = extension in {".jpg", ".jpeg", ".png", ".webp", ".pdf"}
    force_download = str(request.args.get("download") or "").lower() in {"1", "true", "yes"}
    response = send_from_directory(
        NOTE_ATTACHMENTS_DIR,
        stored_path.name,
        as_attachment=force_download or not inline_allowed,
        download_name=attachment["original_name"],
        mimetype=attachment["mime_type"],
        max_age=0,
    )
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.cache_control.no_cache = True
    return response

# ----------------------------
# Routes: API - todos
# ----------------------------
@app.get("/api/projects")
def api_projects():
    return jsonify(load_project_dashboard())


@app.post("/api/projects")
def api_projects_create():
    payload = request.get_json(silent=True) or {}
    try:
        project_id = create_project(payload)
    except (TypeError, ValueError) as exc:
        return jsonify({"ok": False, "error": str(exc)}), 400
    return jsonify({"ok": True, "id": project_id})


@app.patch("/api/projects/<int:project_id>")
def api_projects_update(project_id):
    payload = request.get_json(silent=True) or {}
    try:
        updated = update_project(project_id, payload)
    except (TypeError, ValueError) as exc:
        return jsonify({"ok": False, "error": str(exc)}), 400
    if not updated:
        return jsonify({"ok": False, "error": "Projekt nicht gefunden"}), 404
    return jsonify({"ok": True})


@app.post("/api/projects/<int:project_id>/todos")
def api_project_todo_create(project_id):
    payload = request.get_json(silent=True) or {}
    try:
        todo_id = create_project_todo(project_id, payload)
    except (TypeError, ValueError) as exc:
        status = 404 if str(exc) == "Projekt nicht gefunden" else 400
        return jsonify({"ok": False, "error": str(exc)}), status
    return jsonify({"ok": True, "id": todo_id})


@app.get("/api/widget/projects")
def api_widget_projects():
    dashboard = load_project_dashboard()
    items = list(dashboard["widget"])
    while len(items) < 3:
        items.append({"label": "Alles ruhig", "project": "HOMARA", "text": "Kein weiterer offener Projektschritt.", "status": "active"})
    payload = {"summary": dashboard["summary"], "items": dashboard["widget"]}
    for index, item in enumerate(items[:3], start=1):
        payload[f"item{index}_label"] = item["label"]
        payload[f"item{index}_project"] = item["project"]
        payload[f"item{index}_text"] = item["text"]
    payload["summary_text"] = (
        f"{dashboard['summary']['project_count']} Projekte · "
        f"{dashboard['summary']['open_tasks']} offene Schritte · "
        f"{dashboard['summary']['blocked_projects']} blockiert"
    )
    return jsonify(payload)


@app.get("/api/todos")
def api_get_todos():
    return jsonify(todo_load())

@app.post("/api/todos")
def api_save_todos():
    data = request.get_json(silent=True) or []
    if not isinstance(data, list):
        return jsonify({"ok": False, "error": "Payload muss eine Liste sein"}), 400
    todo_save(data)
    return jsonify({"ok": True})

@app.get("/api/todos/week")
def api_todos_week():
    week_start = parse_week_start(request.args.get("week_start"))
    return jsonify(load_week_todos(week_start))

@app.post("/api/todos/week")
def api_todos_week_create():
    payload = request.get_json(silent=True) or {}
    try:
        todo_id = create_week_todo(payload)
    except (TypeError, ValueError) as e:
        return jsonify({"ok": False, "error": str(e)}), 400
    return jsonify({"ok": True, "id": todo_id})

@app.patch("/api/todos/<int:todo_id>")
def api_todos_update(todo_id):
    payload = request.get_json(silent=True) or {}
    try:
        ok = update_week_todo(todo_id, payload)
    except (TypeError, ValueError) as e:
        return jsonify({"ok": False, "error": str(e)}), 400
    if not ok:
        return jsonify({"ok": False, "error": "Todo nicht gefunden"}), 404
    return jsonify({"ok": True})

@app.delete("/api/todos/<int:todo_id>")
def api_todos_delete(todo_id):
    if not delete_week_todo(todo_id):
        return jsonify({"ok": False, "error": "Todo nicht gefunden"}), 404
    return jsonify({"ok": True})

@app.post("/api/todos/<int:todo_id>/pomodoro-sessions")
def api_todos_add_pomodoro(todo_id):
    payload = request.get_json(silent=True) or {}
    try:
        session_id = add_pomodoro_session(todo_id, payload)
    except (TypeError, ValueError) as e:
        return jsonify({"ok": False, "error": str(e)}), 400
    return jsonify({"ok": True, "id": session_id})

# ----------------------------
# Routes: API - calendar
# ----------------------------
@app.get("/api/calendar-events")
def api_calendar_events():
    start = (request.args.get("start") or "").strip()
    end = (request.args.get("end") or "").strip()

    sql = """
        SELECT id, title, type, project, starts_at, ends_at, all_day, repeats, notes, created_at, updated_at
        FROM calendar_events
    """
    params = []
    where = []
    if start:
        where.append("starts_at >= ?")
        params.append(start)
    if end:
        where.append("starts_at <= ?")
        params.append(end)
    if where:
        sql += " WHERE " + " AND ".join(where)
    sql += " ORDER BY starts_at ASC, id ASC"

    with get_db_conn() as conn:
        rows = conn.execute(sql, params).fetchall()
    return jsonify([dict(row) for row in rows])

@app.post("/api/calendar-events")
def api_calendar_event_create():
    payload = request.get_json(silent=True) or {}
    try:
        event = prepare_calendar_event(payload)
    except ValueError as e:
        return jsonify({"ok": False, "error": str(e)}), 400

    now = datetime.now().isoformat(timespec="seconds")
    with get_db_conn() as conn:
        if not event["all_day"]:
            try:
                conflict = find_calendar_conflict(conn, event["starts_at"], event["ends_at"])
            except ValueError as e:
                return jsonify({"ok": False, "error": str(e)}), 400
            if conflict:
                return jsonify({
                    "ok": False,
                    "error": "Termin ueberschneidet sich",
                    "conflict": conflict,
                }), 409

        event_id = insert_calendar_event(conn, event, now)
    return jsonify({"ok": True, "id": event_id})

@app.post("/api/calendar-events/bulk")
def api_calendar_events_bulk_create():
    payload = request.get_json(silent=True) or {}
    raw_events = payload.get("events") if isinstance(payload, dict) else None
    if not isinstance(raw_events, list) or not raw_events:
        return jsonify({"ok": False, "error": "events muss eine Liste sein"}), 400

    try:
        events = [prepare_calendar_event(item) for item in raw_events]
        for idx, event in enumerate(events):
            for other in events[idx + 1:]:
                if calendar_events_overlap(event, other):
                    return jsonify({
                        "ok": False,
                        "error": "Termine in der Serie ueberschneiden sich",
                        "conflict": {
                            "title": other["title"],
                            "starts_at": other["starts_at"],
                            "ends_at": other["ends_at"],
                        },
                    }), 409
    except ValueError as e:
        return jsonify({"ok": False, "error": str(e)}), 400

    now = datetime.now().isoformat(timespec="seconds")
    with get_db_conn() as conn:
        for event in events:
            if not event["all_day"]:
                conflict = find_calendar_conflict(conn, event["starts_at"], event["ends_at"])
                if conflict:
                    return jsonify({
                        "ok": False,
                        "error": "Termin ueberschneidet sich",
                        "conflict": conflict,
                    }), 409

        ids = [insert_calendar_event(conn, event, now) for event in events]
    return jsonify({"ok": True, "ids": ids})

@app.patch("/api/calendar-events/<int:event_id>")
def api_calendar_event_update(event_id):
    payload = request.get_json(silent=True) or {}
    try:
        event = prepare_calendar_event(payload)
    except ValueError as e:
        return jsonify({"ok": False, "error": str(e)}), 400

    now = datetime.now().isoformat(timespec="seconds")
    with get_db_conn() as conn:
        exists = conn.execute("SELECT id FROM calendar_events WHERE id = ?", (event_id,)).fetchone()
        if not exists:
            return jsonify({"ok": False, "error": "Termin nicht gefunden"}), 404

        if not event["all_day"]:
            try:
                conflict = find_calendar_conflict(
                    conn,
                    event["starts_at"],
                    event["ends_at"],
                    ignore_event_id=event_id,
                )
            except ValueError as e:
                return jsonify({"ok": False, "error": str(e)}), 400
            if conflict:
                return jsonify({
                    "ok": False,
                    "error": "Termin ueberschneidet sich",
                    "conflict": conflict,
                }), 409

        update_calendar_event(conn, event_id, event, now)
    return jsonify({"ok": True})

@app.delete("/api/calendar-events/<int:event_id>")
def api_calendar_event_delete(event_id):
    with get_db_conn() as conn:
        cur = conn.execute("DELETE FROM calendar_events WHERE id = ?", (event_id,))
    return jsonify({"ok": cur.rowcount > 0})

@app.post("/api/focusblocks/<int:event_id>/plan-tasks")
def api_focusblock_plan_tasks(event_id):
    payload = request.get_json(silent=True) or {}
    description = str(payload.get("description") or "").strip()
    if not description:
        return jsonify({"ok": False, "error": "Beschreibung fehlt"}), 400

    with get_db_conn() as conn:
        event = conn.execute(
            """
            SELECT id, title, type, project, starts_at, ends_at, all_day
            FROM calendar_events
            WHERE id = ?
            """,
            (event_id,),
        ).fetchone()

    if not event:
        return jsonify({"ok": False, "error": "Fokusblock nicht gefunden"}), 404
    event = dict(event)
    if event.get("type") != "focusblock" or event.get("all_day"):
        return jsonify({"ok": False, "error": "Termin ist kein zeitgebundener Fokusblock"}), 400

    try:
        tasks = llm_plan_focus_tasks(
            event.get("project") or event.get("title") or "",
            event["starts_at"],
            event["ends_at"],
            description,
        )
    except requests.exceptions.RequestException as e:
        return jsonify({"ok": False, "error": f"Ollama nicht erreichbar: {type(e).__name__}"}), 502
    except (ValueError, json.JSONDecodeError) as e:
        return jsonify({"ok": False, "error": str(e)}), 400

    return jsonify({
        "ok": True,
        "event": event,
        "tasks": tasks,
    })

# ----------------------------
# Routes: API - household book
# ----------------------------
@app.get("/api/household-entries")
def api_household_entries():
    try:
        data = load_household_month(request.args.get("month"), request.args.get("account_id"))
    except ValueError as e:
        return jsonify({"ok": False, "error": str(e)}), 400
    return jsonify({"ok": True, **data})


@app.post("/api/household-entries")
def api_household_entry_create():
    try:
        entry = create_household_entry(request.get_json(silent=True) or {})
    except (TypeError, ValueError) as e:
        return jsonify({"ok": False, "error": str(e)}), 400
    return jsonify({"ok": True, "entry": entry}), 201


@app.patch("/api/household-entries/<int:entry_id>")
def api_household_entry_update(entry_id):
    try:
        entry = update_household_entry(entry_id, request.get_json(silent=True) or {})
    except (TypeError, ValueError) as e:
        return jsonify({"ok": False, "error": str(e)}), 400
    if not entry:
        return jsonify({"ok": False, "error": "Buchung nicht gefunden"}), 404
    return jsonify({"ok": True, "entry": entry})


@app.delete("/api/household-entries/<int:entry_id>")
def api_household_entry_delete(entry_id):
    if not delete_household_entry(entry_id):
        return jsonify({"ok": False, "error": "Buchung nicht gefunden"}), 404
    return jsonify({"ok": True})


@app.get("/api/household-accounts")
def api_household_accounts():
    return jsonify({"ok": True, "accounts": load_household_accounts()})


@app.post("/api/household-accounts")
def api_household_account_create():
    try:
        account = create_household_account(request.get_json(silent=True) or {})
    except (TypeError, ValueError) as e:
        return jsonify({"ok": False, "error": str(e)}), 400
    return jsonify({"ok": True, "account": account}), 201


@app.patch("/api/household-accounts/<int:account_id>")
def api_household_account_update(account_id):
    try:
        account = update_household_account(account_id, request.get_json(silent=True) or {})
    except (TypeError, ValueError) as e:
        return jsonify({"ok": False, "error": str(e)}), 400
    if not account:
        return jsonify({"ok": False, "error": "Konto nicht gefunden"}), 404
    return jsonify({"ok": True, "account": account})


@app.get("/api/household-recurring-entries")
def api_household_recurring_entries():
    return jsonify({"ok": True, "entries": load_household_recurring_entries()})


# ----------------------------
# Routes: API - shopping / recipes
# ----------------------------
@app.get("/api/shopping-items")
def api_shopping_items():
    include_done = (request.args.get("include_done") or "1") != "0"
    items = load_shopping_items(include_done=include_done)
    return jsonify({
        "items": items,
        "nutrition_hint": shopping_nutrition_hint(items),
    })

@app.post("/api/shopping-items")
def api_shopping_item_create():
    payload = request.get_json(silent=True) or {}
    try:
        item_id = create_shopping_item(payload)
    except (TypeError, ValueError) as e:
        return jsonify({"ok": False, "error": str(e)}), 400
    return jsonify({"ok": True, "id": item_id})

@app.patch("/api/shopping-items/<int:item_id>")
def api_shopping_item_update(item_id):
    payload = request.get_json(silent=True) or {}
    try:
        ok = update_shopping_item(item_id, payload)
    except (TypeError, ValueError) as e:
        return jsonify({"ok": False, "error": str(e)}), 400
    if not ok:
        return jsonify({"ok": False, "error": "Artikel nicht gefunden"}), 404
    return jsonify({"ok": True})

@app.delete("/api/shopping-items/completed")
def api_shopping_items_completed_delete():
    count = delete_done_shopping_items()
    return jsonify({"ok": True, "count": count})

@app.delete("/api/shopping-items/<int:item_id>")
def api_shopping_item_delete(item_id):
    if not delete_shopping_item(item_id):
        return jsonify({"ok": False, "error": "Artikel nicht gefunden"}), 404
    return jsonify({"ok": True})

@app.get("/api/voice/status")
def api_voice_status():
    return jsonify(voice_status())

@app.get("/api/user-presence")
def api_user_presence_get():
    return jsonify({"ok": True, "presence": load_user_presence()})

@app.post("/api/user-presence")
def api_user_presence_update():
    payload = request.get_json(silent=True) or {}
    try:
        if isinstance(payload.get("error"), dict):
            presence = update_user_presence_error(
                payload,
                user_agent=request.headers.get("User-Agent", ""),
                remote_addr=request.remote_addr or "",
            )
        else:
            presence = update_user_presence(
                payload,
                user_agent=request.headers.get("User-Agent", ""),
                remote_addr=request.remote_addr or "",
            )
    except ValueError as e:
        return jsonify({"ok": False, "error": str(e)}), 400
    return jsonify({"ok": True, "presence": presence})

@app.get("/api/user-places")
def api_user_places_get():
    presence = load_user_presence()
    location = presence.get("location") if isinstance(presence.get("location"), dict) else {}
    match = None
    if location.get("lat") is not None and location.get("lon") is not None:
        match = match_user_place(location.get("lat"), location.get("lon"), location.get("accuracy_m"))
    return jsonify({"ok": True, "places": load_user_places(), "current_match": match})

@app.post("/api/user-places")
def api_user_places_upsert():
    payload = request.get_json(silent=True) or {}
    try:
        place = upsert_user_place(payload)
    except ValueError as e:
        return jsonify({"ok": False, "error": str(e)}), 400
    return jsonify({"ok": True, "place": place})

@app.delete("/api/user-places/<place_id>")
def api_user_places_delete(place_id):
    place_id = str(place_id or "").strip()
    places = load_user_places()
    kept = [place for place in places if place.get("id") != place_id]
    if len(kept) == len(places):
        return jsonify({"ok": False, "error": "Ort nicht gefunden"}), 404
    save_user_places(kept)
    return jsonify({"ok": True})

@app.get("/api/agata/scheduler/status")
def api_agata_scheduler_status():
    return jsonify({"ok": True, **agata_scheduler_status()})

@app.get("/api/voice/state")
def api_voice_state():
    prompt = str(request.args.get("prompt") or "").strip()
    history = load_voice_chat_history(40)
    return jsonify(build_agata_debug_snapshot(prompt, history=history))

@app.post("/api/voice/speak")
def api_voice_speak():
    payload = request.get_json(silent=True) or {}
    try:
        result = synthesize_voice(str(payload.get("text") or ""), payload.get("mood"))
        if payload.get("cast") is True:
            result["cast"] = cast_voice_audio(result.get("audio_url") or "", request.host_url)
        return jsonify(result)
    except ValueError as e:
        return jsonify({"ok": False, "error": str(e)}), 400
    except RuntimeError as e:
        return jsonify({"ok": False, "error": str(e)}), 503

@app.post("/api/voice/speak-sequence")
def api_voice_speak_sequence():
    payload = request.get_json(silent=True) or {}
    raw_texts = payload.get("texts")
    if isinstance(raw_texts, str):
        texts = [raw_texts]
    elif isinstance(raw_texts, list):
        texts = [str(item or "") for item in raw_texts]
    else:
        texts = [str(payload.get("text") or "")]
    try:
        try:
            silence_ms = int(payload.get("silence_ms") if payload.get("silence_ms") is not None else 160)
        except (TypeError, ValueError):
            silence_ms = 160
        result = synthesize_voice_sequence(texts, payload.get("mood"), silence_ms=silence_ms)
        if payload.get("cast") is not False:
            result["cast"] = cast_voice_audio(result.get("audio_url") or "", request.host_url)
        return jsonify(result)
    except ValueError as e:
        return jsonify({"ok": False, "error": str(e)}), 400
    except RuntimeError as e:
        return jsonify({"ok": False, "error": str(e)}), 503

@app.post("/api/voice/chat")
def api_voice_chat():
    payload = request.get_json(silent=True) or {}
    try:
        prompt = str(payload.get("text") or "")
        history = load_voice_chat_history(40)
        turn_id = uuid.uuid4().hex
        previous_action_result = current_agata_action_result()
        previous_ledger_id = (previous_action_result or {}).get("ledger_id") or (previous_action_result or {}).get("id")
        mood = derive_agata_mood(prompt, history)
        if is_voice_debug_off_command(prompt):
            path = stop_voice_debug_log()
            reply = f"Debug ist aus. Datei: {path}" if path else "Debug war nicht aktiv."
            return jsonify({"ok": True, "reply": reply, "mood": mood})
        if is_voice_debug_on_command(prompt):
            path = start_voice_debug_log(history)
            reply = f"Debug ist an. Ich schreibe den Chat und Ollama-Rohantworten in: {path}"
            return jsonify({"ok": True, "reply": reply, "mood": mood})
        append_voice_debug("USER", prompt, turn_id=turn_id)
        direct_reply = resolve_direct_voice_chat_reply(prompt, history, mood)
        if direct_reply:
            reply = direct_reply["reply"]
            mood = direct_reply.get("mood") or mood
        else:
            reply = ollama_voice_reply(prompt, history)
        persist_voice_turn(prompt, reply, history=history, turn_id=turn_id)
        append_voice_debug("FINAL", reply, stage="final", turn_id=turn_id)
        latest_action_result = current_agata_action_result()
        latest_ledger_id = (latest_action_result or {}).get("ledger_id") or (latest_action_result or {}).get("id")
        action_result = latest_action_result if latest_action_result and latest_ledger_id != previous_ledger_id else None
        return jsonify({"ok": True, "reply": reply, "mood": mood, "action_result": action_result})
    except ValueError as e:
        return jsonify({"ok": False, "error": str(e)}), 400
    except RuntimeError as e:
        return jsonify({"ok": False, "error": str(e)}), 503

@app.post("/api/voice/chat/stream")
def api_voice_chat_stream():
    payload = request.get_json(silent=True) or {}
    prompt = str(payload.get("text") or "")

    def generate():
        try:
            history = load_voice_chat_history(40)
            turn_id = uuid.uuid4().hex
            mood = derive_agata_mood(prompt, history)
            yield sse_event("mood", {"mood": mood})

            if is_voice_debug_off_command(prompt):
                path = stop_voice_debug_log()
                reply = f"Debug ist aus. Datei: {path}" if path else "Debug war nicht aktiv."
                for chunk in re.split(r"(\s+)", reply):
                    if chunk:
                        yield sse_event("chunk", {"text": chunk})
                yield sse_event("done", {"reply": reply, "mood": mood})
                return

            if is_voice_debug_on_command(prompt):
                path = start_voice_debug_log(history)
                reply = f"Debug ist an. Ich schreibe den Chat und Ollama-Rohantworten in: {path}"
                for chunk in re.split(r"(\s+)", reply):
                    if chunk:
                        yield sse_event("chunk", {"text": chunk})
                yield sse_event("done", {"reply": reply, "mood": mood})
                return

            append_voice_debug("USER", prompt, turn_id=turn_id)

            direct_reply = resolve_direct_voice_chat_reply(prompt, history, mood)
            if direct_reply:
                mood = direct_reply.get("mood") or mood
                if direct_reply.get("mood_changed"):
                    yield sse_event("mood", {"mood": mood})
                reply = direct_reply["reply"]
                for chunk in voice_reply_chunks(reply):
                    yield sse_event("chunk", {"text": chunk})
                persist_voice_turn(prompt, reply, history=history, turn_id=turn_id)
                yield sse_event("done", {"reply": reply, "mood": mood})
                return

            auto_continue = payload.get("auto_continue", True) is not False
            started_at = time.monotonic()
            continuation_count = 0
            continue_prompt = prompt
            working_history = list(history)
            replies = []
            ctx = None

            while True:
                ctx = build_ollama_voice_request(continue_prompt, working_history)
                status_snapshot = build_agata_status_snapshot(ctx.get("session_state") or {}, continue_prompt)
                if continuation_count == 0:
                    yield sse_event("mood", {"mood": ctx["mood"], "longform": ctx.get("longform", False), "agata_status": status_snapshot})
                else:
                    yield sse_event("continue", {"count": continuation_count})
                    yield sse_event("status", {"agata_status": status_snapshot})
                    yield sse_event("chunk", {"text": "\n\n"})

                raw_reply = request_ollama_reply(
                    ctx["model"],
                    ctx["prompt"],
                    num_predict=ctx["num_predict"],
                    options=ctx.get("ollama_options"),
                    debug_stage="initial_stream_buffered" if continuation_count == 0 else f"auto_continue_stream_buffered_{continuation_count}",
                )
                reply = finalize_ollama_voice_reply(raw_reply, ctx, working_history)
                reply = pre_ui_validate_voice_reply(reply, ctx, working_history)
                for chunk in voice_reply_chunks(reply):
                    yield sse_event("chunk", {"text": chunk})
                append_voice_debug("FINAL PART", reply, stage="final_part", turn_id=turn_id)
                replies.append(reply)
                working_history = clean_voice_history(
                    working_history
                    + [{"role": "user", "text": continue_prompt}, {"role": "agata", "text": reply}]
                )

                elapsed = time.monotonic() - started_at
                if not auto_continue or not should_auto_continue_stream(ctx, reply, elapsed, continuation_count):
                    break
                continuation_count += 1
                continue_prompt = build_auto_continue_prompt(reply)

            final_reply = "\n\n".join(part for part in replies if part.strip()).strip()
            persist_voice_turn(prompt, final_reply, history=history, turn_id=turn_id)
            append_voice_debug("FINAL", final_reply, stage="final", turn_id=turn_id)
            yield sse_event("done", {
                "reply": final_reply,
                "mood": ctx["mood"] if ctx else mood,
                "longform": ctx.get("longform", False) if ctx else False,
                "agata_status": build_agata_status_snapshot(ctx.get("session_state") or {}, prompt) if ctx else None,
                "continued": continuation_count,
            })
        except ValueError as e:
            yield sse_event("error", {"error": str(e)})
        except RuntimeError as e:
            yield sse_event("error", {"error": str(e)})

    return Response(
        stream_with_context(generate()),
        mimetype="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )

@app.get("/api/voice/chat/history")
def api_voice_chat_history():
    return jsonify({"ok": True, "messages": load_voice_chat_history(40)})

@app.delete("/api/voice/chat/history")
def api_voice_chat_history_clear():
    clear_voice_chat_history()
    return jsonify({"ok": True})

@app.get("/api/voice/memory")
def api_voice_memory():
    with get_db_conn() as conn:
        memories = [
            dict(row)
            for row in conn.execute(
                """
                SELECT id, category, key, value, source, importance, scope, confidence, seen_count, last_seen, status, updated_at
                FROM agata_memory
                ORDER BY
                  CASE status WHEN 'pending' THEN 0 WHEN 'active' THEN 1 WHEN 'rejected' THEN 2 ELSE 3 END,
                  importance DESC,
                  confidence DESC,
                  updated_at DESC
                """
            ).fetchall()
        ]
        topics = [
            dict(row)
            for row in conn.execute(
                """
                SELECT title, status, notes, updated_at
                FROM agata_topics
                ORDER BY updated_at DESC
                """
            ).fetchall()
        ]
        diary = [
            dict(row)
            for row in conn.execute(
                """
                SELECT day, text, updated_at
                FROM agata_diary
                ORDER BY day DESC
                LIMIT 20
                """
            ).fetchall()
        ]
    return jsonify({"ok": True, "memories": memories, "topics": topics, "diary": diary, "review": build_agata_memory_review(memories)})

@app.patch("/api/voice/memory/<int:item_id>")
def api_voice_memory_update(item_id):
    payload = request.get_json(silent=True) or {}
    try:
        item = update_agata_memory_item(item_id, payload)
    except ValueError as e:
        return jsonify({"ok": False, "error": str(e)}), 400
    if not item:
        return jsonify({"ok": False, "error": "Erinnerung nicht gefunden"}), 404
    return jsonify({"ok": True, "item": item})

@app.get("/api/voice/knowledge")
def api_voice_knowledge():
    with get_db_conn() as conn:
        rows = conn.execute(
            """
            SELECT id, topic, summary, source_count, source_basis, confidence, seen_count,
                   last_used_at, last_researched_at, status, updated_at
            FROM agata_knowledge
            WHERE status != 'archived'
            ORDER BY updated_at DESC, id DESC
            LIMIT 80
            """
        ).fetchall()
    return jsonify({"ok": True, "knowledge": [dict(row) for row in rows]})

@app.get("/api/voice/research-jobs")
def api_voice_research_jobs():
    return jsonify({"ok": True, **agata_background_research_status(limit=40)})

@app.get("/api/voice/replay-inbox")
def api_voice_replay_inbox():
    status = str(request.args.get("status") or "").strip()
    return jsonify({"ok": True, "items": load_agata_replay_inbox(limit=80, status=status)})

@app.get("/api/voice/replay-inbox/<int:item_id>")
def api_voice_replay_inbox_item(item_id):
    item = load_agata_replay_inbox_item(item_id)
    if not item:
        return jsonify({"ok": False, "error": "Replay-Kandidat nicht gefunden"}), 404
    try:
        case = replay_case_from_inbox_item(item)
    except ValueError as e:
        return jsonify({"ok": False, "error": str(e)}), 400
    return jsonify({"ok": True, "item": item, "case": case})

@app.post("/api/voice/replay-inbox/analyze-last")
def api_voice_replay_inbox_analyze_last():
    history = load_voice_chat_history(40)
    analysis = agata_replay_inbox.analyze_last_turn(
        history,
        session_state=load_agata_session_state()[0],
        last_action_result=current_agata_action_result(),
    )
    saved = save_agata_replay_inbox_item(analysis)
    reply = agata_replay_inbox.format_analysis_reply(analysis)
    if saved:
        reply += f"\n\nInbox-ID: {saved['id']}."
    return jsonify({"ok": True, "analysis": analysis, "item": saved, "reply": reply})

@app.patch("/api/voice/replay-inbox/<int:item_id>")
def api_voice_replay_inbox_update(item_id):
    payload = request.get_json(silent=True) or {}
    try:
        item = update_agata_replay_inbox_item(item_id, payload)
    except ValueError as e:
        return jsonify({"ok": False, "error": str(e)}), 400
    if not item:
        return jsonify({"ok": False, "error": "Replay-Kandidat nicht gefunden"}), 404
    return jsonify({"ok": True, "item": item, "case": replay_case_from_inbox_item(item)})

@app.post("/api/voice/replay-inbox/<int:item_id>/status")
def api_voice_replay_inbox_status(item_id):
    payload = request.get_json(silent=True) or {}
    try:
        item = update_agata_replay_inbox_status(item_id, str(payload.get("status") or ""))
    except ValueError as e:
        return jsonify({"ok": False, "error": str(e)}), 400
    if not item:
        return jsonify({"ok": False, "error": "Replay-Kandidat nicht gefunden"}), 404
    return jsonify({"ok": True, "item": item})

@app.post("/api/voice/replay-inbox/<int:item_id>/promote")
def api_voice_replay_inbox_promote(item_id):
    payload = request.get_json(silent=True) or {}
    try:
        result = promote_agata_replay_inbox_item(
            item_id,
            case_override=payload.get("case") if isinstance(payload.get("case"), dict) else None,
            expected_behavior=str(payload.get("expected_behavior")) if payload.get("expected_behavior") is not None else None,
        )
    except ValueError as e:
        text = str(e)
        status = 404 if "nicht gefunden" in text else 400
        return jsonify({"ok": False, "error": text}), status
    return jsonify({"ok": True, **result})

@app.post("/api/voice/replay-tests/run")
def api_voice_replay_tests_run():
    return jsonify(run_agata_replay_tests())

@app.get("/api/voice/debug-logs")
def api_voice_debug_logs():
    return jsonify({"ok": True, "logs": latest_agata_debug_logs()})

@app.get("/api/voice/debug-logs/latest")
def api_voice_debug_logs_latest():
    try:
        data = read_agata_debug_log(str(request.args.get("name") or ""))
    except ValueError as e:
        return jsonify({"ok": False, "error": str(e)}), 404
    return jsonify({"ok": True, **data})

@app.get("/api/voice/ideas")
def api_voice_ideas():
    with get_db_conn() as conn:
        rows = conn.execute(
            """
            SELECT id, title, idea, concept, context, source_prompt, status, used_count, last_used_at, created_at, updated_at
            FROM agata_ideas
            WHERE status != 'archived'
            ORDER BY updated_at DESC, id DESC
            LIMIT 80
            """
        ).fetchall()
    return jsonify({"ok": True, "ideas": [dict(row) for row in rows]})

@app.post("/api/voice/memory")
def api_voice_memory_add():
    payload = request.get_json(silent=True) or {}
    value = str(payload.get("value") or "").strip()
    category = str(payload.get("category") or "manual").strip()
    key = str(payload.get("key") or "").strip()
    importance = payload.get("importance", 4)
    scope = str(payload.get("scope") or "longterm").strip()
    confidence = payload.get("confidence", 0.95)
    if not value:
        return jsonify({"ok": False, "error": "Keine Erinnerung angegeben"}), 400
    if not upsert_agata_memory(category, key, value, "manual", importance, scope, confidence):
        return jsonify({"ok": False, "error": "Erinnerung konnte nicht gespeichert werden"}), 400
    append_agata_diary(f"Manuell gemerkt: {value[:220]}")
    return jsonify({"ok": True})

@app.post("/api/voice/memory/extract")
def api_voice_memory_extract():
    payload = request.get_json(silent=True) or {}
    text = str(payload.get("text") or "").strip()
    reply = str(payload.get("reply") or "").strip()
    candidates = extract_agata_memory_candidates(text, reply)
    saved = 0
    for item in candidates:
        item, source = prepare_agata_memory_candidate(item)
        if upsert_agata_memory(
            item["category"],
            item["key"],
            item["value"],
            source,
            item["importance"],
            item.get("scope", "longterm"),
            item.get("confidence", 0.75),
        ):
            saved += 1
    if saved:
        append_agata_diary(f"Aus dem Chat gelernt: {saved} neue oder aktualisierte Erinnerung(en).")
    return jsonify({"ok": True, "saved": saved, "candidates": candidates})

@app.get("/api/voice/planning-context")
def api_voice_planning_context():
    return jsonify({"ok": True, "context": build_agata_planning_context()})

@app.get("/voice/<path:filename>")
def voice_file(filename):
    path = VOICE_DIR / Path(filename).name
    if path.suffix.lower() not in ALLOWED_AUDIO_EXT:
        abort(404)
    if not path.exists() or not path.is_file():
        abort(404)
    return send_from_directory(VOICE_DIR, path.name)

@app.get("/char-image/<path:filename>")
def char_image_file(filename):
    path = CHAR_IMAGE_DIR / Path(filename).name
    if path.suffix.lower() not in ALLOWED_IMG_EXT:
        abort(404)
    if not path.exists() or not path.is_file():
        abort(404)
    return send_from_directory(CHAR_IMAGE_DIR, path.name)

@app.get("/agata-portrait/current")
def agata_current_portrait():
    state, _revision = load_agata_session_state()
    key = agata_portrait_key_for_mode(agata_interaction_mode(state))
    return send_agata_portrait(key)

@app.get("/agata-portrait/<key>")
def agata_portrait_file(key):
    return send_agata_portrait(key)

def send_agata_portrait(key: str):
    path = agata_portrait_path(key)
    if not path.exists() or not path.is_file():
        return send_from_directory(BASE_DIR / "static" / "icons", "homara.svg")
    response = send_from_directory(CHAR_IMAGE_DIR, path.name, max_age=0)
    response.cache_control.no_cache = True
    return response

@app.get("/api/recipes")
def api_recipes():
    return jsonify({"recipes": load_recipes()})

@app.post("/api/recipes")
def api_recipe_create():
    payload = request.get_json(silent=True) or {}
    try:
        recipe_id = create_recipe(payload)
    except (TypeError, ValueError) as e:
        return jsonify({"ok": False, "error": str(e)}), 400
    return jsonify({"ok": True, "id": recipe_id})

@app.delete("/api/recipes/<int:recipe_id>")
def api_recipe_delete(recipe_id):
    if not delete_recipe(recipe_id):
        return jsonify({"ok": False, "error": "Rezept nicht gefunden"}), 404
    return jsonify({"ok": True})

@app.post("/api/recipes/<int:recipe_id>/shopping-items")
def api_recipe_add_to_shopping(recipe_id):
    payload = request.get_json(silent=True) or {}
    try:
        count = add_recipe_to_shopping(recipe_id, payload.get("servings"))
    except (TypeError, ValueError) as e:
        return jsonify({"ok": False, "error": str(e)}), 400
    return jsonify({"ok": True, "count": count})

@app.post("/api/shopping/prospect-suggestions")
def api_shopping_prospect_suggestions():
    uploaded_pdf = request.files.get("pdf")
    if uploaded_pdf:
        filename = (uploaded_pdf.filename or "").lower()
        if not filename.endswith(".pdf"):
            return jsonify({"ok": False, "error": "Bitte eine PDF-Datei hochladen"}), 400
        content = uploaded_pdf.read(80 * 1024 * 1024)
        if not content:
            return jsonify({"ok": False, "error": "PDF-Datei ist leer"}), 400
        try:
            prospect_text = extract_pdf_text(content)
        except ValueError as e:
            return jsonify({"ok": False, "error": str(e)}), 400
        if not prospect_text_quality(prospect_text):
            return jsonify({
                "ok": False,
                "error": "Aus dieser PDF konnte HOMARA keine brauchbaren Angebotsdaten lesen.",
            }), 400
        return jsonify(llm_plan_prospect(prospect_text, uploaded_pdf.filename or "PDF-Upload"))

    payload = request.get_json(silent=True) or {}
    source_url = str(payload.get("url") or "").strip()
    prospect_text = str(payload.get("text") or "").strip()
    try:
        fetched_text = fetch_prospect_text(source_url) if source_url else ""
    except ValueError as e:
        if not prospect_text:
            return jsonify({"ok": False, "error": str(e)}), 400
        fetched_text = ""
    if source_url and not prospect_text and not prospect_text_quality(fetched_text):
        return jsonify({
            "ok": False,
            "error": "Diese Prospektseite ist nicht direkt lesbar. Bitte ein paar Angebotszeilen aus dem Prospekt kopieren und ins Textfeld einfuegen.",
        }), 400
    combined = "\n".join(part for part in [prospect_text, fetched_text] if part).strip()
    if not combined:
        return jsonify({"ok": False, "error": "Prospekt-Link oder Prospekttext fehlt"}), 400
    suggestions = llm_plan_prospect(combined, source_url)
    return jsonify(suggestions)

# ----------------------------
# Frame images (NAS folder)
# ----------------------------
@app.get("/api/frame-images")
def api_frame_images():
    cfg = load_config().get("frame", {})
    folder = Path(cfg.get("folder", "")).expanduser()

    if not folder.exists() or not folder.is_dir():
        return jsonify({"images": [], "error": "NAS-Ordner nicht gefunden"})

    imgs = []
    for p in sorted(folder.iterdir()):
        if p.is_file() and p.suffix.lower() in ALLOWED_IMG_EXT:
            imgs.append(f"/frame/{p.name}")

    return jsonify({"images": imgs, "interval_ms": cfg.get("interval_ms", 15000)})


@app.get("/frame/<path:filename>")
def frame_file(filename):
    cfg = load_config().get("frame", {})
    folder = Path(cfg.get("folder", "")).expanduser()

    if not folder.exists() or not folder.is_dir():
        abort(404)

    if Path(filename).suffix.lower() not in ALLOWED_IMG_EXT:
        abort(404)

    return send_from_directory(folder, filename)

# ----------------------------
# News
# ----------------------------
NEWS_FEED = "https://www.tagesschau.de/xml/rss2"

@app.get("/api/news")
def api_news():
    feed = feedparser.parse(NEWS_FEED)
    items = []
    for entry in (feed.entries or [])[:5]:
        items.append({"title": entry.get("title"), "link": entry.get("link")})
    return jsonify(items)

# ----------------------------
# Daily Signal API
# ----------------------------
@app.get("/api/daily-signal")
def api_daily_signal():
    m = build_metrics()
    trigger = pick_trigger(m)
    overview = build_daily_overview()
    impulse = llm_impulse(m, trigger, overview) or fallback_daily_impulse(m, trigger, overview)

    return jsonify({
        "metrics": m,
        "trigger": trigger,
        "impulse": impulse,
        "overview": overview,
    })

@app.get("/api/planning")
def api_planning():
    return jsonify({"ok": True, "planning": build_planning_overview()})

@app.post("/api/planning/action")
def api_planning_action():
    payload = request.get_json(silent=True) or {}
    action_name = str(payload.get("action") or "").strip().lower()
    plan = build_planning_overview()
    next_action = plan.get("next_action") or {}
    task = next_action.get("task") or {}
    try:
        if action_name == "start":
            title = next_action.get("title") or task.get("text") or "Plan pruefen"
            return jsonify({"ok": True, "message": f"Startklar: {title}. Ich wuerde genau damit anfangen."})
        if action_name == "split":
            if not task.get("text"):
                return jsonify({"ok": False, "error": "Keine Aufgabe zum Schneiden gefunden."}), 400
            split_action = build_split_task_action(task.get("text") or "")
            set_pending_voice_action(split_action)
            return jsonify({"ok": True, "message": "Ich habe kleinere Schritte vorbereitet. Sag im Agata-Chat kurz ja, dann speichere ich sie.", "preview": describe_pending_action(split_action)})
        if action_name == "reschedule":
            move_action = build_reschedule_stale_action()
            if move_action.get("type") == "missing":
                return jsonify({"ok": True, "message": move_action.get("reply")})
            set_pending_voice_action(move_action)
            return jsonify({"ok": True, "message": "Ich habe Verschiebungen vorbereitet. Sag im Agata-Chat kurz ja, dann sortiere ich sie neu.", "preview": describe_pending_action(move_action)})
        if action_name == "schedule":
            schedule_action = build_schedule_next_task_action(plan)
            if schedule_action.get("type") == "missing":
                return jsonify({"ok": True, "message": schedule_action.get("reply")})
            set_pending_voice_action(schedule_action)
            return jsonify({"ok": True, "message": "Ich habe einen freien Slot vorbereitet. Sag im Agata-Chat kurz ja, dann plane ich die Aufgabe ein.", "preview": describe_pending_action(schedule_action)})
    except Exception as exc:
        return jsonify({"ok": False, "error": f"{type(exc).__name__}: {exc}"}), 500
    return jsonify({"ok": False, "error": "Unbekannte Planungsaktion."}), 400

@app.post("/api/daily-log")
def api_daily_log_save():
    payload = request.get_json(silent=True) or {}
    day = (payload.get("day") or date.today().isoformat()).strip()

    def clamp(v):
        try:
            v = int(v)
        except Exception:
            v = 0
        return max(0, min(3, v))

    row = {
        "day": day,
        "projekt": clamp(payload.get("projekt", 0)),
        "kreativ": clamp(payload.get("kreativ", 0)),
        "koerper": clamp(payload.get("koerper", 0)),
        "operativ": clamp(payload.get("operativ", 0)),
        "reaktiv": clamp(payload.get("reaktiv", 0)),
        "engpass": (payload.get("engpass") or None),
    }

    with get_db_conn() as conn:
        conn.execute("""
            INSERT INTO daily_log(day, projekt, kreativ, koerper, operativ, reaktiv, engpass)
            VALUES(:day, :projekt, :kreativ, :koerper, :operativ, :reaktiv, :engpass)
            ON CONFLICT(day) DO UPDATE SET
              projekt=excluded.projekt,
              kreativ=excluded.kreativ,
              koerper=excluded.koerper,
              operativ=excluded.operativ,
              reaktiv=excluded.reaktiv,
              engpass=excluded.engpass
        """, row)

    return jsonify({"ok": True, "saved": row})

# ----------------------------
# Main
# ----------------------------
if __name__ == "__main__":
    start_agata_scheduler()
    start_agata_background_research_worker()
    start_note_trash_cleanup()
    app.run(host="127.0.0.1", port=5050, debug=False, use_reloader=False)
