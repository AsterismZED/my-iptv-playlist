#!/usr/bin/env python3
"""Build a regrouped English IPTV playlist and filter failed / geo-blocked streams."""

from collections import Counter
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen
import json
import re
import socket
import sys
from datetime import datetime, timezone

SOURCE_URL = "https://iptv-org.github.io/iptv/languages/eng.m3u"
OUTPUT_FILE = Path("playlist.m3u")
STATE_FILE = Path("stream_check_state.json")
REPORT_FILE = Path("broken_channels.txt")
MAX_WORKERS = 16
TIMEOUT_SECONDS = 10
FAILURES_BEFORE_REMOVAL = 1
GEO_BLOCKED_RE = re.compile(r"geo[\s_-]*blocked", re.IGNORECASE)
US_UK_TVG_ID_RE = re.compile(r'(?i)tvg-id="[^"]+\.(?:us|uk)(?:@[^"]*)?"')

# Conservative list of localized markets. Country codes alone are not enough:
# require the display name to identify the same market, and retain explicit
# GB/UK English variants.
NON_ENGLISH_MARKETS = {
    "de": "Germany", "at": "Austria", "ch": "Switzerland",
    "nl": "Netherlands", "be": "Belgium", "fr": "France",
    "es": "Spain", "it": "Italy", "pt": "Portugal",
    "br": "Brazil", "mx": "Mexico", "ar": "Argentina",
    "tr": "Turkey", "pl": "Poland", "cz": "Czechia",
    "sk": "Slovakia", "hu": "Hungary", "ro": "Romania",
    "bg": "Bulgaria", "gr": "Greece", "ru": "Russia",
    "ua": "Ukraine", "il": "Israel", "jp": "Japan",
    "kr": "South Korea", "cn": "China", "tw": "Taiwan",
    "th": "Thailand", "vn": "Vietnam", "id": "Indonesia",
    "my": "Malaysia", "ph": "Philippines", "sa": "Saudi Arabia",
    "ae": "United Arab Emirates", "eg": "Egypt",
}
TVG_ID_RE = re.compile(r'(?i)tvg-id="([^"]+)"')
ENGLISH_FEED_RE = re.compile(r'(?i)(?:@(?:GB|UK)(?:\b|$)|\b(?:English|ENG)\b)')
ABC_NEWS_LIVE_RE = re.compile(r'^ABC News Live (?:[1-9]|10)(?:\b|$)', re.IGNORECASE)
CBS_LOCAL_NEWS_RE = re.compile(r"^CBS News (?!24/7(?:\s|$)).+", re.IGNORECASE)

DIRECT_GROUPS = {
    "business": "Business", "animation": "Animation", "comedy": "Comedy",
    "cooking": "Cooking", "documentary": "Documentary",
    "entertainment": "Entertainment", "kids": "Kids", "movies": "Movies",
    "music": "Music", "news": "News", "religious": "Religious",
    "sports": "Sports", "undefined": "Undefined",
}
FOLDED_GROUPS = {
    "family": "Kids", "auto": "Entertainment", "classic": "Entertainment",
    "culture": "Entertainment", "education": "Entertainment",
    "general": "Entertainment", "interactive": "Entertainment",
    "legislative": "Entertainment", "lifestyle": "Entertainment",
    "outdoor": "Entertainment", "public": "Entertainment",
    "relax": "Entertainment", "series": "Entertainment",
    "shop": "Entertainment", "travel": "Entertainment",
    "weather": "Entertainment",
}
GROUP_RE = re.compile(r'(?i)(group-title\s*=\s*")([^"]*)(")')


def normalize_group(raw_group: str) -> str:
    categories = [part.strip().lower() for part in raw_group.split(",") if part.strip()]
    for category in categories:
        if category in DIRECT_GROUPS:
            return DIRECT_GROUPS[category]
        if category in FOLDED_GROUPS:
            return FOLDED_GROUPS[category]
    return "Undefined"


def geo_blocked_reason(header: str) -> str | None:
    """Exclude explicitly geo-blocked channels identified as US or UK."""
    if not GEO_BLOCKED_RE.search(header):
        return None
    match = US_UK_TVG_ID_RE.search(header)
    if not match:
        return None
    country = "US" if re.search(r"\.us(?:@|\")", match.group(0), re.IGNORECASE) else "UK"
    return f"Geo-blocked channel with {country} tvg-id"


def channel_name(header: str) -> str:
    """Extract the display name after the final EXTINF attribute separator."""
    return header.rsplit(",", 1)[-1].strip()


def manual_exclusion_reason(header: str) -> str | None:
    """Exclude specifically requested ABC News Live numbered streams 1 through 9."""
    name = channel_name(header)
    if ABC_NEWS_LIVE_RE.match(name):
        return "Manually excluded channel (ABC News Live 1-9)"
    if CBS_LOCAL_NEWS_RE.match(name):
        return "Manually excluded regional CBS News feed"
    return None


def non_english_reason(header: str) -> str | None:
    """Exclude clearly localized country feeds, but retain identified English variants."""
    if ENGLISH_FEED_RE.search(header):
        return None
    match = TVG_ID_RE.search(header)
    if not match:
        return None
    tvg_id = match.group(1)
    country_match = re.search(r'\.([a-z]{2})(?:@|$)', tvg_id, re.IGNORECASE)
    if not country_match:
        return None
    code = country_match.group(1).lower()
    market = NON_ENGLISH_MARKETS.get(code)
    if not market:
        return None
    name = channel_name(header)
    if not re.search(rf'\({re.escape(market)}\)', name, re.IGNORECASE):
        return None
    return f"Likely non-English regional feed ({market}; tvg-id .{code})"

def load_state() -> dict:
    if not STATE_FILE.exists():
        return {}
    try:
        data = json.loads(STATE_FILE.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, json.JSONDecodeError):
        print("Warning: previous stream-check state could not be read; starting fresh.")
        return {}


def check_stream(url: str) -> tuple[str, str]:
    """Return ('good'|'bad'|'unknown', explanation)."""
    headers = {
        "User-Agent": "VLC/3.0.20 LibVLC/3.0.20",
        "Accept": "*/*",
        "Range": "bytes=0-1023",
    }
    # Try a small GET rather than relying on HEAD, which many IPTV hosts reject.
    request = Request(url, headers=headers, method="GET")
    try:
        with urlopen(request, timeout=TIMEOUT_SECONDS) as response:
            status = response.status
            sample = response.read(1024)
            if status in (200, 206):
                if not sample:
                    return "unknown", "empty response"
                content_type = response.headers.get("Content-Type", "").lower()
                # A successful HTTP response is enough for transport streams.
                # HLS playlist bodies should contain the M3U marker.
                if "mpegurl" in content_type or url.lower().split("?", 1)[0].endswith(".m3u8"):
                    if b"#EXTM3U" not in sample:
                        return "unknown", "response did not look like an HLS playlist"
                return "good", f"HTTP {status}"
            return "unknown", f"HTTP {status}"
    except HTTPError as exc:
        if exc.code in (404, 410):
            return "bad", f"HTTP {exc.code}"
        return "unknown", f"HTTP {exc.code}"
    except URLError as exc:
        reason = exc.reason
        if isinstance(reason, socket.gaierror):
            return "bad", "DNS lookup failed"
        if isinstance(reason, ConnectionRefusedError):
            return "bad", "connection refused"
        return "unknown", f"connection issue: {reason}"
    except (socket.gaierror, ConnectionRefusedError) as exc:
        return "bad", str(exc)
    except Exception as exc:
        return "unknown", f"{type(exc).__name__}: {exc}"


def main() -> None:
    request = Request(SOURCE_URL, headers={"User-Agent": "iptv-playlist-builder/1.0"})
    with urlopen(request, timeout=60) as response:
        content = response.read().decode("utf-8-sig")

    lines = content.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    if not lines or not lines[0].lstrip().startswith("#EXTM3U"):
        raise RuntimeError("The source did not return a valid M3U playlist.")

    # Keep each EXTINF block intact, including any VLC options or other directives.
    preamble = []
    entries = []
    current = None
    for line in lines:
        if line.startswith("#EXTINF:"):
            if current is not None:
                entries.append(current)
            current = [line]
        elif current is None:
            preamble.append(line)
        else:
            current.append(line)
    if current is not None:
        entries.append(current)

    if not entries:
        raise RuntimeError("The downloaded playlist contains no channel entries.")

    channels = []
    urls = set()
    for block in entries:
        stream_url = next(
            (line.strip() for line in block if line.strip() and not line.lstrip().startswith("#")),
            None,
        )
        if stream_url and stream_url.startswith(("http://", "https://")):
            urls.add(stream_url)
        header = block[0]
        match = GROUP_RE.search(header)
        if match:
            group = normalize_group(match.group(2))
            header = header[:match.start(2)] + group + header[match.end(2):]
        else:
            group = "Undefined"
            comma = header.find(",")
            if comma == -1:
                header += f' group-title="{group}"'
            else:
                header = header[:comma] + f' group-title="{group}"' + header[comma:]
        block[0] = header
        channels.append((block, stream_url, header, manual_exclusion_reason(header), geo_blocked_reason(header), non_english_reason(header)))

    print(f"Checking {len(urls)} unique stream URLs using up to {MAX_WORKERS} workers...")
    results = {}
    with ThreadPoolExecutor(max_workers=MAX_WORKERS) as pool:
        futures = {pool.submit(check_stream, url): url for url in urls}
        for future in as_completed(futures):
            url = futures[future]
            try:
                results[url] = future.result()
            except Exception as exc:
                results[url] = ("unknown", f"checker error: {exc}")

    previous = load_state()
    new_state = {}
    output_blocks = []
    removed = []
    counts = Counter()
    checked_bad = checked_good = checked_unknown = 0

    for block, stream_url, header, manual_reason, geo_reason, language_reason in channels:
        name = channel_name(header)
        if manual_reason:
            removed.append((name, stream_url or "No stream URL", manual_reason))
            continue
        if geo_reason:
            removed.append((name, stream_url or "No stream URL", geo_reason))
            continue
        if language_reason:
            removed.append((name, stream_url or "No stream URL", language_reason))
            continue

        status, reason = results.get(stream_url, ("unknown", "no HTTP URL to check"))
        streak = 0
        if stream_url and status == "bad":
            checked_bad += 1
            streak = int(previous.get(stream_url, {}).get("failures", 0)) + 1
            new_state[stream_url] = {"failures": streak, "reason": reason}
        elif stream_url and status == "good":
            checked_good += 1
        elif stream_url:
            checked_unknown += 1

        if stream_url and status == "bad" and streak >= FAILURES_BEFORE_REMOVAL:
            removed.append((name, stream_url, reason))
            continue

        if stream_url and status == "unknown":
            # An inconclusive check breaks the consecutive-failure sequence.
            pass
        output_blocks.append(block)
        match = GROUP_RE.search(header)
        group = match.group(2) if match else "Undefined"
        counts[group] += 1

    OUTPUT_FILE.write_text(
        "\n".join(preamble + [line for block in output_blocks for line in block]).rstrip() + "\n",
        encoding="utf-8",
    )
    STATE_FILE.write_text(json.dumps(new_state, indent=2, sort_keys=True) + "\n", encoding="utf-8")

    # Keep a cumulative exclusion history and record when a channel returns.
    previous_report = REPORT_FILE.read_text(encoding="utf-8") if REPORT_FILE.exists() else ""
    report = previous_report.rstrip().splitlines() if previous_report.strip() else [
        "IPTV channel exclusion log",
        "Includes manually excluded channels, geo-blocked feeds, likely non-English regional feeds, and definitive stream failures.",
        "Exclusions are retained as history; restorations are recorded when a previously excluded channel returns.",
    ]

    # Reconstruct the latest known status for each channel/URL from chronological log events.
    history = []
    for match in re.finditer(r"(?m)^Channel: (.*?)\nReason: (.*?)\nURL: (.*?)\s*$", previous_report):
        history.append((match.start(), (match.group(1), match.group(3)), "excluded"))
    for match in re.finditer(r"(?m)^RESTORED: (.*?) \| URL: (.*?)$", previous_report):
        history.append((match.start(), (match.group(1), match.group(2)), "restored"))
    latest_status = {}
    for _, key, status in sorted(history, key=lambda item: item[0]):
        latest_status[key] = status

    current_removed = {(name, url): reason for name, url, reason in removed}
    current_kept = {
        (channel_name(header), stream_url)
        for block, stream_url, header, manual_reason, geo_reason, language_reason in channels
        if stream_url and not manual_reason and not geo_reason and not language_reason
        and not (results.get(stream_url, ("unknown", ""))[0] == "bad"
                 and int(previous.get(stream_url, {}).get("failures", 0)) + 1 >= FAILURES_BEFORE_REMOVAL)
    }

    new_exclusions = [
        (name, url, reason)
        for (name, url), reason in current_removed.items()
        if latest_status.get((name, url)) != "excluded"
    ]
    restored_channels = [
        (name, url)
        for name, url in current_kept
        if latest_status.get((name, url)) == "excluded"
    ]

    report.extend(["", f"Refresh: {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M UTC')}"])
    if new_exclusions:
        report.append("New exclusions:")
        for name, url, reason in sorted(new_exclusions):
            report.extend([f"Channel: {name}", f"Reason: {reason}", f"URL: {url}"])
    if restored_channels:
        report.append("Restored channels:")
        for name, url in sorted(restored_channels):
            report.append(f"RESTORED: {name} | URL: {url}")
    if not new_exclusions and not restored_channels:
        report.append("No new exclusions or restorations this refresh.")
    REPORT_FILE.write_text("\n".join(report).rstrip() + "\n", encoding="utf-8")

    print(f"Original channels: {len(channels)}")
    print(f"Kept channels: {len(output_blocks)}")
    print(f"Excluded (manual, geo-blocked, likely non-English, or definitive stream failure): {len(removed)}")
    print(f"Checks: {checked_good} passed, {checked_bad} definitive failures, {checked_unknown} inconclusive")
    print(f"Wrote {OUTPUT_FILE}, {STATE_FILE}, and {REPORT_FILE}.")


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print(f"Playlist build failed: {exc}", file=sys.stderr)
        raise
