#!/usr/bin/env python3
"""Print today's lesson: the weekday's track from SCHEDULE.md, first unticked lesson from PROGRESS.md."""

import argparse
import datetime
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCHEDULE = ROOT / "SCHEDULE.md"
PROGRESS = ROOT / "PROGRESS.md"
DAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]


def load_schedule() -> dict[str, str]:
    """Map 'Mon' -> 'ai-engineering' from the SCHEDULE.md table."""
    schedule = {}
    for line in SCHEDULE.read_text().splitlines():
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if len(cells) >= 2 and cells[0] in DAYS:
            schedule[cells[0]] = cells[1]
    return schedule


def load_progress() -> dict[str, list[tuple[bool, str, str]]]:
    """Map track -> [(done, label, path)] from PROGRESS.md."""
    tracks: dict[str, list[tuple[bool, str, str]]] = {}
    current = None
    for line in PROGRESS.read_text().splitlines():
        if line.startswith("## "):
            current = line[3:].strip()
            tracks[current] = []
            continue
        m = re.match(r"- \[( |x|X)\] (.*)", line)
        if not (current and m):
            continue
        done, rest = m.group(1).lower() == "x", m.group(2)
        link = re.match(r"\[(.+?)\]\((.+?)\)", rest)
        if link:
            label, path = link.group(1), link.group(2)
        else:
            label = rest.split(" _(")[0]
            path_m = re.search(r"`(.+?)`", rest)
            path = path_m.group(1) if path_m else ""
        tracks[current].append((done, label, path))
    return tracks


def next_lesson(lessons: list[tuple[bool, str, str]]):
    return next((lesson for lesson in lessons if not lesson[0]), None)


def describe(track: str, lessons: list[tuple[bool, str, str]]) -> str:
    done = sum(1 for lesson in lessons if lesson[0])
    head = f"{track}  ({done}/{len(lessons)} done)"
    lesson = next_lesson(lessons)
    if lesson is None:
        return f"{head}\n  Track complete. Time to add new lessons to ROADMAP.md."
    _, label, path = lesson
    if path and (ROOT / path / "README.md").exists():
        return f"{head}\n  Next: {label}\n  Open: {path}README.md"
    return (
        f"{head}\n  Next: {label} (not written yet)\n"
        f"  Ask Claude to write it at {path} using templates/lesson.md"
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--track", help="ignore the schedule and use this track")
    parser.add_argument("--all", action="store_true", help="show the next lesson in every track")
    args = parser.parse_args()

    progress = load_progress()
    if args.all:
        print("\n\n".join(describe(t, lessons) for t, lessons in progress.items()))
        return

    day = DAYS[datetime.date.today().weekday()]
    track = args.track or load_schedule().get(day)
    if track not in progress:
        raise SystemExit(f"Unknown track {track!r}. Choose from: {', '.join(progress)}")
    if not args.track:
        print(f"{day}: ", end="")
    print(describe(track, progress[track]))


if __name__ == "__main__":
    main()
