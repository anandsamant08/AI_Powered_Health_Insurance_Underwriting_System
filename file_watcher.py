"""
file_watcher.py
===============
Monitors a local directory using watchdog and triggers the underwriting
pipeline when hakathon_LR.xlsx (or any *.xlsx) is added or modified.

Usage
-----
    watcher = FileWatcher(
        watch_dir="/path/to/data",
        trigger_filename="hakathon_LR.xlsx",
        pipeline_callback=run_pipeline,
    )
    watcher.start()          # non-blocking; runs in background thread
    ...
    watcher.stop()
"""

import logging
import threading
import time
from pathlib import Path
from typing import Callable, Optional

logger = logging.getLogger(__name__)

# Watchdog is optional at import time so the module loads even without it
try:
    from watchdog.events import FileSystemEventHandler, FileCreatedEvent, FileModifiedEvent
    from watchdog.observers import Observer
    _WATCHDOG_AVAILABLE = True
except ImportError:
    _WATCHDOG_AVAILABLE = False
    logger.warning(
        "watchdog package not installed. "
        "FileWatcher will run in polling mode as fallback."
    )


# ---------------------------------------------------------------------------
# Watchdog-based implementation
# ---------------------------------------------------------------------------

class _PipelineTriggerHandler(FileSystemEventHandler if _WATCHDOG_AVAILABLE else object):
    """Watchdog event handler that fires the pipeline callback."""

    def __init__(self, trigger_filename: str, callback: Callable[[str], None]):
        if _WATCHDOG_AVAILABLE:
            super().__init__()
        self.trigger_filename = trigger_filename.lower()
        self.callback = callback
        self._last_triggered: float = 0.0
        self._debounce_seconds = 5  # avoid double-fire on save

    def _should_trigger(self, path: str) -> bool:
        fname = Path(path).name.lower()
        # Accept exact name OR any xlsx if trigger is set to wildcard
        return fname == self.trigger_filename or self.trigger_filename == "*.xlsx"

    def _trigger(self, path: str) -> None:
        now = time.time()
        if now - self._last_triggered < self._debounce_seconds:
            return
        self._last_triggered = now
        logger.info(f"File event detected: {path}")
        try:
            self.callback(path)
        except Exception as e:
            logger.error(f"Pipeline callback failed: {e}", exc_info=True)

    def on_created(self, event):
        if not event.is_directory and self._should_trigger(event.src_path):
            self._trigger(event.src_path)

    def on_modified(self, event):
        if not event.is_directory and self._should_trigger(event.src_path):
            self._trigger(event.src_path)


class FileWatcher:
    """
    Wraps watchdog Observer for production use.
    Falls back to polling if watchdog is not installed.
    """

    def __init__(
        self,
        watch_dir: str,
        trigger_filename: str,
        pipeline_callback: Callable[[str], None],
        polling_interval: int = 10,
    ):
        """
        Parameters
        ----------
        watch_dir          : directory to watch
        trigger_filename   : filename that triggers the pipeline (e.g. 'hakathon_LR.xlsx')
        pipeline_callback  : function(filepath: str) called when file is detected
        polling_interval   : seconds between polls (fallback mode only)
        """
        self.watch_dir = Path(watch_dir)
        self.trigger_filename = trigger_filename
        self.callback = pipeline_callback
        self.polling_interval = polling_interval
        self._observer = None
        self._poll_thread = None
        self._stop_event = threading.Event()

    def start(self) -> None:
        """Start monitoring the directory (non-blocking)."""
        if not self.watch_dir.exists():
            self.watch_dir.mkdir(parents=True, exist_ok=True)
            logger.info(f"Created watch directory: {self.watch_dir}")

        if _WATCHDOG_AVAILABLE:
            self._start_watchdog()
        else:
            self._start_polling()

    def stop(self) -> None:
        """Stop monitoring."""
        self._stop_event.set()
        if self._observer:
            self._observer.stop()
            self._observer.join()
            logger.info("Watchdog observer stopped.")

    def _start_watchdog(self) -> None:
        handler = _PipelineTriggerHandler(self.trigger_filename, self.callback)
        self._observer = Observer()
        self._observer.schedule(handler, str(self.watch_dir), recursive=False)
        self._observer.start()
        logger.info(
            f"Watchdog monitoring: {self.watch_dir} "
            f"(trigger: {self.trigger_filename})"
        )

    def _start_polling(self) -> None:
        """Fallback: poll the directory every N seconds."""
        logger.info(
            f"Polling mode: {self.watch_dir} every {self.polling_interval}s "
            f"(trigger: {self.trigger_filename})"
        )
        seen_files: set = set()

        def poll():
            while not self._stop_event.is_set():
                try:
                    for fpath in self.watch_dir.glob("*.xlsx"):
                        key = (str(fpath), fpath.stat().st_mtime)
                        if key not in seen_files:
                            seen_files.add(key)
                            fname = fpath.name.lower()
                            if (fname == self.trigger_filename.lower() or
                                    self.trigger_filename == "*.xlsx"):
                                logger.info(f"Polling detected: {fpath}")
                                try:
                                    self.callback(str(fpath))
                                except Exception as e:
                                    logger.error(f"Callback error: {e}", exc_info=True)
                except Exception as e:
                    logger.warning(f"Polling error: {e}")
                time.sleep(self.polling_interval)

        self._poll_thread = threading.Thread(target=poll, daemon=True)
        self._poll_thread.start()
