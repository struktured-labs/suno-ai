"""Track manifest — JSON store for all generated music with metadata."""

from __future__ import annotations

import fcntl
import json
from datetime import date
from pathlib import Path
from typing import Optional

from pydantic import BaseModel, Field

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
MANIFEST_PATH = PROJECT_ROOT / "data" / "manifest.json"


class TrackEntry(BaseModel):
    """A single generated track."""

    file: str = ""
    title: str = ""
    prompt: str = ""
    style: str = ""
    lyrics: str = ""
    instrumental: bool = True
    provider: str = "suno"
    model: str = "suno-v4"
    duration: float = 0.0
    generated_at: str = Field(default_factory=lambda: date.today().isoformat())
    suno_url: str = ""
    status: str = "generated"  # generated | reviewed | post_processed | uploaded
    rating: Optional[int] = None  # 1-5 personal rating
    tags: list[str] = Field(default_factory=list)
    notes: str = ""  # freeform notes about the track
    soundcloud_url: str = ""
    source_idea: str = ""  # original idea/concept from the user


class Manifest(BaseModel):
    """Root manifest object."""

    project: str = "struktured-labs"
    tracks: dict[str, TrackEntry] = Field(default_factory=dict)

    @classmethod
    def load(cls, path: Path = MANIFEST_PATH) -> "Manifest":
        if path.exists():
            with path.open() as fh:
                return cls.model_validate(json.load(fh))
        return cls()

    def save(self, path: Path = MANIFEST_PATH) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("w") as fh:
            json.dump(self.model_dump(), fh, indent=2)

    def save_atomic(self, path: Path = MANIFEST_PATH) -> None:
        """Thread/process-safe save using file locking."""
        path.parent.mkdir(parents=True, exist_ok=True)
        lock_path = path.with_suffix(".lock")
        with lock_path.open("w") as lock_fh:
            fcntl.flock(lock_fh, fcntl.LOCK_EX)
            try:
                self.save(path)
            finally:
                fcntl.flock(lock_fh, fcntl.LOCK_UN)

    def upsert_track(self, track_id: str, entry: TrackEntry) -> None:
        self.tracks[track_id] = entry

    def list_tracks(
        self,
        status: str | None = None,
        tag: str | None = None,
        min_rating: int | None = None,
    ) -> dict[str, TrackEntry]:
        result = {}
        for tid, track in self.tracks.items():
            if status and track.status != status:
                continue
            if tag and tag not in track.tags:
                continue
            if min_rating and (track.rating is None or track.rating < min_rating):
                continue
            result[tid] = track
        return result
