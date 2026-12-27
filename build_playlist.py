#!/usr/bin/env python3
"""Fetch iptv-org's English playlist and consolidate group-title values."""

from collections import Counter
from pathlib import Path
from urllib.request import Request, urlopen
import re
import sys

SOURCE_URL = "https://iptv-org.github.io/iptv/languages/eng.m3u"
OUTPUT_FILE = Path("playlist.m3u")

DIRECT_GROUPS = {
    "business": "Business",
    "animation": "Animation",
    "comedy": "Comedy",
    "cooking": "Cooking",
    "documentary": "Documentary",
    "entertainment": "Entertainment",
    "kids": "Kids",
    "movies": "Movies",
    "music": "Music",
    "news": "News",
    "religious": "Religious",
    "sports": "Sports",
    "undefined": "Undefined",
}

FOLDED_GROUPS = {
    "family": "Kids",
    "auto": "Entertainment",
    "classic": "Entertainment",
    "culture": "Entertainment",
    "education": "Entertainment",
    "general": "Entertainment",
    "interactive": "Entertainment",
    "legislative": "Entertainment",
    "lifestyle": "Entertainment",
    "outdoor": "Entertainment",
    "public": "Entertainment",
    "relax": "Entertainment",
    "series": "Entertainment",
    "shop": "Entertainment",
    "travel": "Entertainment",
    "weather": "Entertainment",
}

GROUP_RE = re.compile(r'(?i)(group-title\\s*=\\s*")([^"]*)(")')


def normalize_group(raw_group: str) -> str:
    """Map source categories into the thirteen requested groups."""
    categories = [part.strip().lower() for part in raw_group.split(",") if part.strip()]
    for category in categories:
        if category in DIRECT_GROUPS:
            return DIRECT_GROUPS[category]
        if category in FOLDED_GROUPS:
            return FOLDED_GROUPS[category]
    return "Undefined"


def main() -> None:
    request = Request(SOURCE_URL, headers={"User-Agent": "iptv-playlist-builder/1.0"})
    with urlopen(request, timeout=60) as response:
        content = response.read().decode("utf-8-sig")

    lines = content.replace("\\r\\n", "\\n").replace("\\r", "\\n").split("\\n")
    if not lines or not lines[0].lstrip().startswith("#EXTM3U"):
        raise RuntimeError("The source did not return a valid M3U playlist.")

    output = []
    counts = Counter()
    channel_headers = 0

    for line in lines:
        if line.startswith("#EXTINF:"):
            channel_headers += 1
            match = GROUP_RE.search(line)
            if match:
                new_group = normalize_group(match.group(2))
                line = line[:match.start(2)] + new_group + line[match.end(2):]
            else:
                new_group = "Undefined"
                comma = line.find(",")
                if comma == -1:
                    line += f' group-title="{new_group}"'
                else:
                    line = line[:comma] + f' group-title="{new_group}"' + line[comma:]
            counts[new_group] += 1
        output.append(line)

    if channel_headers == 0:
        raise RuntimeError("The downloaded playlist contains no channel entries.")

    OUTPUT_FILE.write_text("\\n".join(output).rstrip() + "\\n", encoding="utf-8")
    print(f"Wrote {channel_headers} channel entries to {OUTPUT_FILE}.")
    for group in (
        "Business", "Comedy", "Cooking", "Documentary", "Entertainment",
        "Kids", "Animation", "Movies", "Music", "News", "Religious", "Sports", "Undefined",
    ):
        print(f"{group}: {counts[group]}")


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print(f"Playlist build failed: {exc}", file=sys.stderr)
        raise
