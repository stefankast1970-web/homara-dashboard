from __future__ import annotations

import hashlib
import logging
import os
import platform
import subprocess
import threading
from pathlib import Path

from config.voice_config import (
    VOICE_CACHE_DIR,
    VOICE_ENABLED,
    VOICE_LANGUAGE,
    VOICE_REFERENCE,
    VOICE_XTTS_PYTHON,
)

logger = logging.getLogger(__name__)


class VoiceService:
    _instance: VoiceService | None = None
    _instance_lock = threading.Lock()

    def __new__(cls) -> VoiceService:
        with cls._instance_lock:
            if cls._instance is None:
                cls._instance = super().__new__(cls)
                cls._instance._ready = False
                cls._instance._model = None
                cls._instance._device = "cpu"
                cls._instance._init_lock = threading.Lock()
                cls._instance._root_dir = Path(__file__).resolve().parents[1]
        return cls._instance

    def initialize(self) -> bool:
        if not VOICE_ENABLED:
            logger.info("XTTS voice service is disabled.")
            return False

        if self._ready and self._model is not None:
            return True

        with self._init_lock:
            if self._ready and self._model is not None:
                return True

            reference_path = self._resolve_path(VOICE_REFERENCE)
            if not reference_path.exists():
                logger.error("XTTS reference voice is missing: %s", reference_path)
                return False

            try:
                from TTS.api import TTS
            except Exception as exc:
                logger.warning("Direct XTTS import unavailable, external fallback may be used: %s", exc)
                return False

            try:
                self._device = self._detect_device()
                self._model = TTS("tts_models/multilingual/multi-dataset/xtts_v2")
                if hasattr(self._model, "to"):
                    self._model.to(self._device)
                self._ready = True
                logger.info("XTTS model loaded on %s.", self._device)
                return True
            except Exception as exc:
                self._model = None
                self._ready = False
                logger.error("XTTS model loading failed: %s", exc)
                return False

    def generate_speech(self, text: str) -> str:
        clean_text = str(text or "").strip()
        if not clean_text:
            logger.error("XTTS generation skipped: empty text.")
            return ""

        cache_dir = self._resolve_path(VOICE_CACHE_DIR)
        cache_dir.mkdir(parents=True, exist_ok=True)
        output_path = cache_dir / f"{self._hash_text(clean_text)}.wav"

        if output_path.exists():
            logger.info("XTTS cache hit: %s", output_path)
            return str(output_path)

        reference_path = self._resolve_path(VOICE_REFERENCE)
        logger.info("XTTS cache miss: %s", output_path)
        if not self.initialize():
            return self._generate_with_external_python(clean_text, reference_path, output_path)

        try:
            self._model.tts_to_file(
                text=clean_text,
                speaker_wav=str(reference_path),
                language=VOICE_LANGUAGE,
                file_path=str(output_path),
            )
            logger.info("XTTS speech file created: %s", output_path)
            return str(output_path)
        except Exception as exc:
            logger.error("XTTS speech generation failed: %s", exc)
            return ""

    def _generate_with_external_python(
        self,
        text: str,
        reference_path: Path,
        output_path: Path,
    ) -> str:
        python_path = self._resolve_path(VOICE_XTTS_PYTHON)
        worker_path = self._root_dir / "scripts" / "xtts_generate.py"

        if not python_path.exists():
            logger.error("XTTS external Python is missing: %s", python_path)
            return ""
        if not worker_path.exists():
            logger.error("XTTS worker script is missing: %s", worker_path)
            return ""

        env = os.environ.copy()
        env.setdefault("COQUI_TOS_AGREED", "1")

        try:
            subprocess.run(
                [
                    str(python_path),
                    str(worker_path),
                    "--text",
                    text,
                    "--speaker-wav",
                    str(reference_path),
                    "--language",
                    VOICE_LANGUAGE,
                    "--output",
                    str(output_path),
                ],
                cwd=str(self._root_dir),
                env=env,
                check=True,
                capture_output=True,
                text=True,
            )
            if output_path.exists():
                logger.info("XTTS speech file created: %s", output_path)
                return str(output_path)
            logger.error("XTTS external generation finished without output: %s", output_path)
            return ""
        except subprocess.CalledProcessError as exc:
            details = (exc.stderr or exc.stdout or str(exc)).strip()
            logger.error("XTTS external generation failed: %s", details)
            return ""

    def speak(self, text: str) -> bool:
        audio_path = self.generate_speech(text)
        if not audio_path:
            return False

        try:
            self._play_audio(Path(audio_path))
            return True
        except Exception as exc:
            logger.error("XTTS audio playback failed: %s", exc)
            return False

    def _hash_text(self, text: str) -> str:
        return hashlib.sha256(text.encode("utf-8")).hexdigest()[:12]

    def _resolve_path(self, value: str) -> Path:
        path = Path(value)
        if path.is_absolute():
            return path
        return self._root_dir / path

    def _detect_device(self) -> str:
        try:
            import torch

            return "cuda" if torch.cuda.is_available() else "cpu"
        except Exception:
            return "cpu"

    def _play_audio(self, audio_path: Path) -> None:
        if platform.system() == "Windows":
            import winsound

            winsound.PlaySound(str(audio_path), winsound.SND_FILENAME)
            return

        if platform.system() == "Darwin":
            subprocess.run(["afplay", str(audio_path)], check=True)
            return

        player = "aplay" if os.environ.get("DISPLAY") is None else "paplay"
        subprocess.run([player, str(audio_path)], check=True)


voice_service = VoiceService()
