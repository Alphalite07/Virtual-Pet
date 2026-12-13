"""Persistent crash & fault diagnostics.

Installs, once per process:
* ``faulthandler`` (all threads) — native faults (segfault, abort,
  ``0xC0000409`` fast-fail) get a Python stack dump in the log.
* ``sys.excepthook`` + ``threading.excepthook`` — unhandled Python
  exceptions with full tracebacks.
* Qt message handler — Qt warnings/criticals/fatals with file:line.

Everything lands in ``<AppData>/VPet/crash.log`` (next to pets.json),
rotated at ~512 KB (previous file kept as ``crash.log.1``) so the log
can never bloat. In the windowed exe (``console=False``) this is the
only place a crash can be seen — nothing vanishes silently.
"""
from __future__ import annotations
import faulthandler, logging, os, sys, threading, traceback
from datetime import datetime, timezone
from pathlib import Path

logger = logging.getLogger(__name__)

_MAX_BYTES = 512 * 1024
_lock = threading.Lock()
_log_path = None
_fh = None
_installed = False
_prev_qt_handler = None


def _fallback_dir():
    """Platform data dir before/without a QApplication instance.

    QStandardPaths returns the bare roaming folder when no app identity
    is set, which used to drop crash.log straight into %APPDATA%.  This
    mirrors QStandardPaths' VPET/VPet layout instead.
    """
    if sys.platform.startswith("win"):
        base = os.environ.get("APPDATA") or os.path.expanduser("~/AppData/Roaming")
        return Path(base) / "VPet" / "VPet"
    base = os.environ.get("XDG_DATA_HOME") or os.path.expanduser("~/.local/share")
    return Path(base) / "VPet" / "VPet"


def crash_log_path():
    """<AppData>/VPet/crash.log — beside pets.json when storage is usable."""
    if _log_path is not None:
        return _log_path
    try:
        from . import storage
        return Path(storage.data_path()).parent / "crash.log"
    except Exception:
        return _fallback_dir() / "crash.log"


def refresh_path():
    """Re-point the log at the real AppData dir once QApplication exists.

    install() must run before the UI (to catch import faults), but Qt only
    knows the application name after QApplication is built.  Call this from
    main() after setApplicationName/setOrganizationName.
    """
    global _log_path, _fh
    target = crash_log_path()
    current = getattr(_fh, "name", None)
    if current is not None and Path(current) == target:
        _log_path = target
        return str(target)
    _log_path = target
    if not _installed:
        return str(target)
    try:
        if _fh is not None:
            try:
                _fh.close()
            except Exception:
                pass
            _fh = None
        target.parent.mkdir(parents=True, exist_ok=True)
        _rotate_if_needed(target)
        _fh = open(target, "a", encoding="utf-8", buffering=1)
        faulthandler.enable(file=_fh, all_threads=True)
    except Exception:
        logger.exception("crash log re-point failed")
    return str(target)


def _rotate_if_needed(path):
    # faulthandler holds an open fd on the log; on Windows the file cannot
    # be replaced while open, so close it around the rotation and reopen.
    global _fh
    try:
        if path.exists() and path.stat().st_size > _MAX_BYTES:
            if _fh is not None:
                try:
                    _fh.close()
                except Exception:
                    pass
                _fh = None
            rotated = path.with_name(path.name + ".1")
            os.replace(path, rotated)
    except OSError:
        pass
    finally:
        if _fh is None and _installed:  # keep faulthandler attached either way
            try:
                _fh = open(path, "a", encoding="utf-8", buffering=1)
                faulthandler.enable(file=_fh, all_threads=True)
            except Exception:
                pass


def _timestamp():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def log_event(kind, text):
    """Append one timestamped entry to the crash log (thread-safe)."""
    path = crash_log_path()
    entry = f"[{_timestamp()}] {kind}\n{text.rstrip()}\n{'-' * 72}\n"
    try:
        with _lock:
            _rotate_if_needed(path)
            path.parent.mkdir(parents=True, exist_ok=True)
            with open(path, "a", encoding="utf-8") as f:
                f.write(entry)
    except (OSError, ValueError):
        # logging must never crash the app it is diagnosing
        try:
            sys.stderr.write(entry)
        except Exception:
            pass


def _sys_excepthook(exc_type, exc, tb):
    try:
        text = "".join(traceback.format_exception(exc_type, exc, tb))
    except Exception:
        text = f"{exc_type}: {exc}"
    log_event("UNHANDLED EXCEPTION", text)
    try:
        sys.__excepthook__(exc_type, exc, tb)
    except Exception:
        pass


def _thread_excepthook(args):
    try:
        text = "".join(traceback.format_exception(
            args.exc_type, args.exc_value, args.exc_traceback))
    except Exception:
        text = f"{args.exc_type}: {args.exc_value}"
    log_event(f"UNHANDLED THREAD EXCEPTION ({args.thread.name})", text)


_QT_LEVELS = {0: "DEBUG", 1: "INFO", 2: "WARNING", 3: "CRITICAL", 4: "FATAL"}


def _qt_handler(mode, context, message):
    # this handler must NEVER raise (Qt prints handler exceptions loudly)
    try:
        _name = str(mode).rsplit(".", 1)[-1]
        code = {"QtDebugMsg": 0, "QtInfoMsg": 1, "QtWarningMsg": 2,
                "QtCriticalMsg": 3, "QtFatalMsg": 4}.get(_name, 2)
        level = _QT_LEVELS.get(code, str(code))
        where = ""
        try:
            where = f" ({context.file}:{context.line} {context.function})"
        except Exception:
            where = ""
        # Debug/info would flood the log; warnings and above always land.
        if code >= 2:
            log_event(f"Qt {level}", f"{message}{where}")
    except Exception:
        pass
    if _prev_qt_handler is not None:
        try:
            _prev_qt_handler(mode, context, message)
        except Exception:
            pass


def install(log_path=None):
    """Install all crash hooks once. Returns the log path (str)."""
    global _log_path, _fh, _installed, _prev_qt_handler
    if log_path is not None:
        _log_path = Path(log_path)
    path = crash_log_path()
    if _installed:
        return str(path)
    _installed = True
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        _rotate_if_needed(path)
        _fh = open(path, "a", encoding="utf-8", buffering=1)
        faulthandler.enable(file=_fh, all_threads=True)
    except Exception:
        logger.exception("faulthandler install failed")
    sys.excepthook = _sys_excepthook
    try:
        threading.excepthook = _thread_excepthook
    except Exception:
        pass
    try:
        from PyQt6.QtCore import qInstallMessageHandler
        _prev_qt_handler = qInstallMessageHandler(_qt_handler)
    except Exception:
        logger.exception("Qt message handler install failed")
    return str(path)
