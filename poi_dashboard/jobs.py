import json
import subprocess
import sys
import threading
from datetime import datetime, timezone
from pathlib import Path

from poi_dashboard.paths import JOB_PATH, LOG_DIR, PROGRESS_PATH, ROOT
from poi_dashboard.storage import progress_is_active, read_progress

_PROCESS: subprocess.Popen | None = None
_LOCK = threading.Lock()


def _write_json(path: Path, value: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding="utf-8")
    temporary.replace(path)


JOB_COMMANDS = {
    "download": ("collect_osm.py", "download"),
    "export": ("collect_osm.py", "export"),
    "geonames": ("collect_sources.py", "geonames"),
    "overture": ("collect_sources.py", "overture"),
    "tuzla_acquire": ("acquire_source.py", "tuzla_social_facilities"),
    "tuzla_import": ("import_tuzla_source.py", None),
}


def start_job(operation: str, force: bool = False) -> None:
    global _PROCESS
    with _LOCK:
        if _PROCESS is not None and _PROCESS.poll() is None:
            raise RuntimeError("A job is already running.")
        if progress_is_active(read_progress()):
            raise RuntimeError("A job is already running.")

        now = datetime.now(timezone.utc).isoformat()
        LOG_DIR.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        log_path = LOG_DIR / f"{operation}-{stamp}.log"
        script, subcommand = JOB_COMMANDS[operation]
        command = [
            sys.executable,
            "-u",
            str(ROOT / "scripts" / script),
        ]
        if subcommand:
            command.append(subcommand)
        if operation in {"download", "tuzla_acquire"} and force:
            command.append("--force")

        _write_json(PROGRESS_PATH, {
            "state": "running",
            "operation": operation,
            "stage": "queued",
            "message": "İşlem başlatılıyor",
            "started_at_utc": now,
            "updated_at_utc": now,
        })
        try:
            with log_path.open("w", encoding="utf-8") as log:
                _PROCESS = subprocess.Popen(
                    command,
                    cwd=ROOT,
                    stdout=log,
                    stderr=subprocess.STDOUT,
                    creationflags=subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0,
                )
        except OSError as error:
            _write_json(PROGRESS_PATH, {
                "state": "failed",
                "operation": operation,
                "stage": "failed",
                "message": "İşlem başlatılamadı",
                "error": str(error),
                "updated_at_utc": datetime.now(timezone.utc).isoformat(),
            })
            raise

        _write_json(JOB_PATH, {
            "operation": operation,
            "started_at_utc": now,
            "pid": _PROCESS.pid,
            "log_file": log_path.relative_to(ROOT).as_posix(),
        })


def log_path() -> Path | None:
    job = {}
    try:
        job = json.loads(JOB_PATH.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    path = ROOT / job.get("log_file", "")
    return path if path.is_file() else None
