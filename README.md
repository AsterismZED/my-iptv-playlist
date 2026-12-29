# Automatically refreshed English IPTV playlist

This repository fetches the public iptv-org English playlist, reorganizes its
channels into a smaller set of groups, applies metadata-based language and
geo-block filters, checks stream availability, and publishes the resulting
playlist.

Channel names, logos, TVG IDs, other attributes, and stream URLs are retained
from the source for channels that pass the filters.

## Groups

Business, Comedy, Cooking, Documentary, Entertainment, Kids, Animation,
Movies, Music, News, Religious, Sports, and Undefined.

Animation is separate from Kids. Kids is intended for family- and
children-oriented channels, including source categories such as Kids and Family.
Source categories do not guarantee programme age ratings.

## Playlist URL

Use this URL in your IPTV player:

`https://raw.githubusercontent.com/AsterismZED/my-iptv-playlist/main/playlist.m3u`

## Language and regional-feed filtering

The source is labelled as an English-language playlist, but some entries may
still be localized feeds or carry inaccurate metadata.

The builder therefore applies a conservative metadata-based filter:
- It excludes selected regional feeds when the TVG ID has a country code on the
  configured non-English-market list **and** the channel name explicitly
  identifies the same market (for example, `Nickelodeon (Germany)`).
- It retains entries explicitly marked as English or with a GB/UK feed marker.
- It leaves uncertain entries in place rather than assuming that every channel
  from a non-English-speaking market is non-English.

This is not audio-language detection. Incorrect or incomplete source metadata
can allow a non-English feed through, or cause an entry to be missed. The
country-code list and rules can be refined as examples are identified.

## Manual channel exclusions

ABC News Live 1 through ABC News Live 10 are explicitly excluded from the
News group. Regional CBS News feeds with a location appended to the channel
name (for example, Baltimore, Bay Area, Boston, Chicago, or Los Angeles) are
also excluded. The general `CBS News 24/7` feed is retained. Manual exclusions
are recorded in `broken_channels.txt` with the reason for removal. When a channel
previously listed as excluded reappears in the generated playlist, the log adds
a `RESTORED` entry. If it is excluded again later, a new exclusion event is logged.

## Geo-block filtering

Entries explicitly tagged as geo-blocked are excluded when their TVG ID
identifies a US (`.us`) or UK (`.uk`) feed. Other geo-blocked entries are not
automatically excluded by this specific rule.

## Stream health checks

The workflow checks unique HTTP(S) stream URLs with a small request. A channel
is excluded after one definitive failure: HTTP 404/410, DNS lookup failure, or
connection refused.

Timeouts, 403/429 responses, server errors, and ambiguous responses are treated
as inconclusive and do not cause removal. A stream that responds successfully
on a later build is eligible to return to the playlist.

The checker keeps `stream_check_state.json` for failure state. It writes
`broken_channels.txt` as a cumulative, de-duplicated exclusion log, including
the channel name, URL, and reason for removal. The log records exclusions from
language/region filtering, geo-block filtering, and definitive stream failures.

Some streams may still fail in an IPTV player despite passing an HTTP check,
and some servers may block automated checks. This is a network-availability
check, not a guarantee that every channel is playable.

## Automatic refresh

GitHub Actions refreshes the playlist daily at 03:17 UTC (06:17 East Africa
Time). You can also run it manually from **Actions → Refresh IPTV playlist →
Run workflow**.

When the generated playlist, stream-check state, or exclusion log changes, the
workflow commits the updated files to this repository.

## Source

`https://iptv-org.github.io/iptv/languages/eng.m3u`

The generator fails rather than replacing the playlist if the upstream response
is invalid or contains no channel entries.
