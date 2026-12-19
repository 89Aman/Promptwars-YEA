from __future__ import annotations

from pathlib import Path
from typing import Literal

from app.models.timeline import SourceType

DemoPreset = Literal["personal_2026", "team_2026"]

_DEMO_ROOT = Path(__file__).resolve().parent

_DEMO_MANIFEST: dict[DemoPreset, tuple[tuple[str, SourceType], ...]] = {
    "personal_2026": (
        ("journal_notes.md", "journal"),
        ("calendar_2026.ics", "calendar"),
        ("expenses_2026.csv", "expense"),
        ("side_projects.json", "project_log"),
    ),
    "team_2026": (
        ("sprint_retros.md", "retro"),
        ("incidents_projects.json", "project_log"),
        ("team_calendar.ics", "calendar"),
    ),
}


def load_demo_files(preset: DemoPreset) -> list[tuple[str, SourceType, bytes]]:
    """Load raw demo dataset files for the given preset as (filename, source_type, bytes)."""
    manifest = _DEMO_MANIFEST.get(preset)
    if manifest is None:
        raise ValueError(f"Unknown demo preset '{preset}'.")

    preset_dir = _DEMO_ROOT / preset
    loaded: list[tuple[str, SourceType, bytes]] = []
    for filename, source_type in manifest:
        file_path = preset_dir / filename
        loaded.append((filename, source_type, file_path.read_bytes()))
    return loaded


__all__ = ["DemoPreset", "load_demo_files"]
