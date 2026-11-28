"""Read a bounded audio draft and run the optional local speech recognizer."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
from threading import BoundedSemaphore

CLI = os.environ.get("IIK_WHISPER_CLI")
MODEL = os.environ.get("IIK_WHISPER_MODEL")
FFMPEG = shutil.which("ffmpeg")
READY = bool(CLI and os.access(CLI, os.X_OK) and MODEL and Path(MODEL).is_file() and FFMPEG)
SLOT = BoundedSemaphore(1)
FORMATS = {"audio/webm": "matroska", "audio/mp4": "mov", "audio/ogg": "ogg"}
MAX_BYTES = 2_000_000


def transcribe(handler):
    def reply(status, **data):
        body = json.dumps(data, ensure_ascii=False).encode()
        handler.send_response(status)
        handler.send_header("Content-Type", "application/json; charset=utf-8")
        handler.send_header("Cache-Control", "no-store")
        handler.send_header("Content-Length", str(len(body)))
        handler.end_headers()
        handler.wfile.write(body)

    if not READY:
        return reply(503, error="Резервное распознавание недоступно.")
    fmt = FORMATS.get(handler.headers.get_content_type())
    if not fmt or handler.headers.get("X-Advisor-Dictation") != "1":
        return reply(415, error="Формат записи не поддерживается.")
    size = handler.headers.get("Content-Length", "")
    if not size.isascii() or not size.isdecimal() or len(size) > 7 or not 0 < int(size) <= MAX_BYTES:
        return reply(413, error="Запись пуста или слишком велика.")
    if not SLOT.acquire(blocking=False):
        return reply(429, error="Распознаватель занят. Повторите диктовку через несколько секунд.")

    timeout = handler.connection.gettimeout()
    try:
        handler.connection.settimeout(8)
        audio = handler.rfile.read(int(size))
        if len(audio) != int(size):
            return reply(400, error="Запись передана не полностью.")
        with tempfile.TemporaryDirectory(prefix="advisor-speech-") as folder:
            wav = str(Path(folder) / "speech.wav")
            subprocess.run(
                [FFMPEG, "-nostdin", "-v", "error", "-threads", "1", "-protocol_whitelist", "pipe",
                 "-f", fmt, "-i", "pipe:0", "-map", "0:a:0", "-t", "31", "-ac", "1", "-ar", "16000", wav],
                input=audio, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=8, check=True,
            )
            result = subprocess.run(
                [CLI, "-m", MODEL, "-f", wav, "-l", "ru", "-t", "1", "-nt", "-np", "-ng"],
                capture_output=True, text=True, check=True, timeout=38,
            )
        text = " ".join(result.stdout.split())
        return reply(200, text=text)
    except (OSError, subprocess.SubprocessError):
        return reply(503, error="Не удалось распознать запись. Попробуйте ещё раз.")
    finally:
        handler.connection.settimeout(timeout)
        SLOT.release()
