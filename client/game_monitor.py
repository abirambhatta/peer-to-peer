"""Game monitor — detects Palworld process launch/exit and save file stability."""

import os
import time
import threading
from typing import Callable, Optional

import psutil

from shared.constants import (
    GAME_PROCESS_NAMES,
    GAME_POLL_INTERVAL_SECONDS,
    SAVE_STABILITY_WAIT_SECONDS,
    SAVE_STABILITY_CHECK_INTERVAL,
)


class GameMonitor:
    """Monitors Palworld process and save file changes."""

    def __init__(
        self,
        on_game_launched: Optional[Callable] = None,
        on_game_closed: Optional[Callable] = None,
        on_saves_stable: Optional[Callable] = None,
    ):
        self.on_game_launched = on_game_launched
        self.on_game_closed = on_game_closed
        self.on_saves_stable = on_saves_stable

        self._running = False
        self._game_running = False
        self._monitor_thread: Optional[threading.Thread] = None
        self._save_dir: str = ""

    @property
    def is_game_running(self) -> bool:
        return self._game_running

    def start(self, save_dir: str = ""):
        """Start monitoring for the game process."""
        if self._running:
            return

        self._save_dir = save_dir
        self._running = True
        self._monitor_thread = threading.Thread(
            target=self._monitor_loop, daemon=True
        )
        self._monitor_thread.start()

    def stop(self):
        """Stop monitoring."""
        self._running = False
        if self._monitor_thread:
            self._monitor_thread.join(timeout=5)
            self._monitor_thread = None

    def _is_palworld_running(self) -> bool:
        """Check if Palworld process is running."""
        for proc in psutil.process_iter(["name"]):
            try:
                p_name = proc.info.get("name")
                if p_name:
                    p_name_lower = p_name.lower()
                    for expected_name in GAME_PROCESS_NAMES:
                        if expected_name.lower() in p_name_lower:
                            return True
            except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess):
                continue
        return False

    def _monitor_loop(self):
        """Main monitoring loop running in a background thread."""
        was_running = False

        while self._running:
            is_running = self._is_palworld_running()

            if is_running and not was_running:
                # Game just launched
                self._game_running = True
                if self.on_game_launched:
                    try:
                        self.on_game_launched()
                    except Exception:
                        pass

            elif not is_running and was_running:
                # Game just closed
                self._game_running = False
                if self.on_game_closed:
                    try:
                        self.on_game_closed()
                    except Exception:
                        pass

                # Wait for saves to stabilize
                if self._save_dir and os.path.exists(self._save_dir):
                    self._wait_for_save_stability()

                if self.on_saves_stable:
                    try:
                        self.on_saves_stable()
                    except Exception:
                        pass

            was_running = is_running
            time.sleep(GAME_POLL_INTERVAL_SECONDS)

    def _wait_for_save_stability(self):
        """Wait until save files stop changing."""
        if not self._save_dir or not os.path.exists(self._save_dir):
            return

        last_snapshot = self._get_save_snapshot()
        stable_time = 0

        while stable_time < SAVE_STABILITY_WAIT_SECONDS and self._running:
            time.sleep(SAVE_STABILITY_CHECK_INTERVAL)
            current_snapshot = self._get_save_snapshot()

            if current_snapshot == last_snapshot:
                stable_time += SAVE_STABILITY_CHECK_INTERVAL
            else:
                stable_time = 0
                last_snapshot = current_snapshot

    def _get_save_snapshot(self) -> dict:
        """Get a snapshot of file sizes and modification times in the save directory."""
        snapshot = {}
        if not os.path.exists(self._save_dir):
            return snapshot

        try:
            for root, dirs, files in os.walk(self._save_dir):
                for fname in files:
                    fpath = os.path.join(root, fname)
                    try:
                        stat = os.stat(fpath)
                        snapshot[fpath] = (stat.st_size, stat.st_mtime)
                    except OSError:
                        pass
        except OSError:
            pass

        return snapshot

    @staticmethod
    def find_palworld_exe() -> Optional[str]:
        """Try to find the Palworld executable path."""
        common_paths = [
            r"C:\Program Files (x86)\Steam\steamapps\common\Palworld\Pal\Binaries\Win64\Palworld-Win64-Shipping.exe",
            r"C:\Program Files\Steam\steamapps\common\Palworld\Pal\Binaries\Win64\Palworld-Win64-Shipping.exe",
            r"D:\SteamLibrary\steamapps\common\Palworld\Pal\Binaries\Win64\Palworld-Win64-Shipping.exe",
            r"E:\SteamLibrary\steamapps\common\Palworld\Pal\Binaries\Win64\Palworld-Win64-Shipping.exe",
        ]

        for path in common_paths:
            if os.path.exists(path):
                return path

        return None
