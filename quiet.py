"""Turns other programs down while the microphone is on, so that music does not drown the user's voice."""

from __future__ import annotations

import json
import os
from pathlib import Path

LISTENING, SPEAKING = 0.35, 0.08
CALLS = ("whatsapp", "teams", "zoom", "skype", "discord", "slack", "telegram", "signal")


class Quieter:
    """Call `set` often: programs come and go. Volumes are written down first, so a crash cannot lose them."""

    def __init__(self, path: Path, own, sessions=None) -> None:
        self.path, self.own = path, own
        self._sessions = sessions or self._from_windows
        self._normal: dict[str, float] = {}
        self._ours: dict[str, float] = {}

    @staticmethod
    def _from_windows() -> list:
        from pycaw.pycaw import AudioUtilities

        return [s for s in AudioUtilities.GetAllSessions() if s.Process]

    def recover(self) -> None:
        """Put back what a crashed run left turned down."""
        try:
            saved = json.loads(self.path.read_text("utf-8"))
            self._normal = {str(k): float(v[0]) for k, v in saved.items()}
            self._ours = {str(k): float(v[1]) for k, v in saved.items()}
        except (OSError, ValueError, TypeError, IndexError, AttributeError):
            return
        self.set(None)

    def set(self, share: float | None) -> None:
        for s in self._sessions():
            key = s.InstanceIdentifier
            volume = s.SimpleAudioVolume
            now = volume.GetMasterVolume()
            if key in self._normal and abs(now - self._ours[key]) > 0.02:
                del self._normal[key], self._ours[key]
                if share is not None:
                    self._ours[key] = -1
                    self._normal[key] = now
                continue
            if self._ours.get(key) == -1:
                continue
            if share is None:
                if key in self._normal:
                    volume.SetMasterVolume(self._normal[key], None)
            elif s.State == 1 and not self.own(s.ProcessId) and not s.Process.name().lower().startswith(CALLS):
                normal = self._normal.setdefault(key, now)
                if key not in self._ours or abs(self._ours[key] - normal * share) > 0.01:
                    self._ours[key] = normal * share
                    self._write()
                    volume.SetMasterVolume(normal * share, None)
        if share is None:
            self._normal.clear()
            self._ours.clear()
            self.path.unlink(missing_ok=True)

    def _write(self) -> None:
        new = self.path.with_suffix(".new")
        new.write_text(json.dumps({k: [v, self._ours.get(k, v)] for k, v in self._normal.items()}), encoding="utf-8")
        os.replace(new, self.path)
