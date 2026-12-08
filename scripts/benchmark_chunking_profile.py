"""Profile the text behind each heading level of Markdown pages (#104).

Reads the raw Markdown, skips the front matter and fenced code, and reports
for each heading level the words of each section's own text and of its text
including sub-sections: count, median, p90 and max, plus the share of
sections under 50 words and over 1,000 words. It also lists the ``#`` lines
found inside fences, which a parser blind to fences takes for headings.

Words are counted outside fences; fenced words are reported apart, per level.

    $ .venv/bin/python -m scripts.benchmark_chunking_profile \\
        ~/Public/pot42/fixtures/knowledge/HSVH-3.0.2.md
    $ .venv/bin/python -m scripts.benchmark_chunking_profile tmp/hortus/pages --json
"""

import argparse
import json
import re
import statistics
from pathlib import Path

from pydantic import BaseModel, Field

_HEADING = re.compile(r"^ {0,3}(#{1,6})(?=[ \t]|$)(?:[ \t]+(.*?))?[ \t]*#*[ \t]*$")
_FENCE = re.compile(r"^ {0,3}(`{3,}|~{3,})")
SMALL_WORDS = 50
LARGE_WORDS = 1000


class Section(BaseModel):
    """One heading and the text behind it."""

    source: str
    line: int
    level: int
    title: str
    own_words: int = 0
    fenced_words: int = 0
    total_words: int = 0


class FencedHeading(BaseModel):
    """A line inside fenced code that looks like a heading."""

    source: str
    line: int
    text: str


class Profile(BaseModel):
    """The sections and the fenced heading lines of one or more pages."""

    sections: list[Section] = Field(default_factory=list)
    fenced_headings: list[FencedHeading] = Field(default_factory=list)


def _body_lines(text: str) -> tuple[list[str], int]:
    """The lines after the front matter, and the number of lines skipped."""
    lines = text.splitlines()
    if lines and lines[0].strip() == "---":
        for end in range(1, len(lines)):
            if lines[end].strip() in ("---", "..."):
                return lines[end + 1 :], end + 1
    return lines, 0


def profile_text(text: str, source: str = "") -> Profile:
    """Sections of one page, with own and total words, and fenced headings."""
    lines, offset = _body_lines(text)
    profile = Profile()
    current: Section | None = None
    fence: str | None = None
    for number, line in enumerate(lines, start=offset + 1):
        opening = _FENCE.match(line)
        if fence is not None:
            if opening and opening.group(1)[0] == fence[0]:
                if len(opening.group(1)) >= len(fence):
                    fence = None
                    continue
            if _HEADING.match(line):
                profile.fenced_headings.append(
                    FencedHeading(source=source, line=number, text=line.strip())
                )
            if current is not None:
                current.fenced_words += len(line.split())
            continue
        if opening:
            fence = opening.group(1)
            continue
        heading = _HEADING.match(line)
        if heading:
            current = Section(
                source=source,
                line=number,
                level=len(heading.group(1)),
                title=(heading.group(2) or "").strip(),
            )
            profile.sections.append(current)
        elif current is not None:
            current.own_words += len(line.split())
    _add_totals(profile.sections)
    return profile


def _add_totals(sections: list[Section]) -> None:
    """Set each section's total: its own words plus those of its sub-sections.

    A sub-section is any following section of a deeper level, up to the next
    section of the same or a higher level, so a skipped level still counts.
    """
    for index, section in enumerate(sections):
        total = section.own_words
        for later in sections[index + 1 :]:
            if later.level <= section.level:
                break
            total += later.own_words
        section.total_words = total


def profile_paths(paths: list[Path]) -> Profile:
    """Profile every Markdown file given, walking folders recursively."""
    files: list[tuple[Path, str]] = []
    for path in paths:
        if path.is_dir():
            files.extend(
                (f, f.relative_to(path).as_posix()) for f in sorted(path.rglob("*.md"))
            )
        else:
            files.append((path, path.name))
    merged = Profile()
    for path, source in files:
        page = profile_text(path.read_text(encoding="utf-8", errors="replace"), source)
        merged.sections.extend(page.sections)
        merged.fenced_headings.extend(page.fenced_headings)
    return merged


def _p90(values: list[int]) -> float:
    if len(values) < 2:
        return float(values[0]) if values else 0.0
    return statistics.quantiles(values, n=10, method="inclusive")[-1]


def _stats(values: list[int]) -> dict:
    return {
        "median": statistics.median(values) if values else 0,
        "p90": round(_p90(values), 1),
        "max": max(values, default=0),
    }


def summarize(profile: Profile) -> dict[int, dict]:
    """Per heading level: count, own and total word stats, small and large shares."""
    summary: dict[int, dict] = {}
    for level in range(1, 7):
        rows = [s for s in profile.sections if s.level == level]
        if not rows:
            continue
        totals = [s.total_words for s in rows]
        summary[level] = {
            "count": len(rows),
            "own": _stats([s.own_words for s in rows]),
            "total": _stats(totals),
            "under_50": round(sum(t < SMALL_WORDS for t in totals) / len(rows), 3),
            "over_1000": round(sum(t > LARGE_WORDS for t in totals) / len(rows), 3),
            "fenced_words": sum(s.fenced_words for s in rows),
        }
    return summary


def render(profile: Profile, show_fenced: int = 10) -> str:
    """The summary as Markdown tables, then the first fenced heading lines."""
    summary = summarize(profile)
    lines = [
        "| Level | Count | Own median | Own p90 | Own max | Total median "
        "| Total p90 | Total max | Under 50 | Over 1,000 | Fenced words |",
        "| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |",
    ]
    for level, row in summary.items():
        own, total = row["own"], row["total"]
        lines.append(
            f"| H{level} | {row['count']} | {own['median']} | {own['p90']} "
            f"| {own['max']} | {total['median']} | {total['p90']} | {total['max']} "
            f"| {row['under_50']:.0%} | {row['over_1000']:.0%} "
            f"| {row['fenced_words']} |"
        )
    words = sum(s.own_words for s in profile.sections)
    lines.append("")
    lines.append(
        f"{len(profile.sections)} headings, {words} words outside fences, "
        f"{len(profile.fenced_headings)} heading-like lines inside fences."
    )
    for item in profile.fenced_headings[:show_fenced]:
        lines.append(f"- `{item.source}:{item.line}` {item.text}")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("paths", nargs="+", type=Path)
    parser.add_argument("--json", action="store_true", help="print the summary as JSON")
    parser.add_argument("--show-fenced", type=int, default=10)
    args = parser.parse_args(argv)
    profile = profile_paths(args.paths)
    if args.json:
        print(json.dumps(summarize(profile), indent=1))
    else:
        print(render(profile, args.show_fenced))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
