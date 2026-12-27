# Automatically refreshed English IPTV playlist

This repository fetches the public iptv-org English playlist, consolidates its
categories, and checks stream URLs before publishing the playlist.

Channel names, logos, TVG IDs, other attributes, and stream URLs are retained
from the latest source, except for entries excluded after repeated definitive
stream failures.

## Groups

Business, Comedy, Cooking, Documentary, Entertainment, Kids, Animation,
Movies, Music, News, Religious, Sports, and Undefined.

Animation is separate from Kids. Kids includes source categories such as Kids
and Family. Source metadata does not guarantee programme age ratings.

## Playlist URL

Use this URL in your IPTV player:

`https://raw.githubusercontent.com/AsterismZED/my-iptv-playlist/main/playlist.m3u`

## Stream health checks

The workflow checks unique HTTP(S) stream URLs with a small request. A channel
is excluded only after two consecutive refreshes return a definitive failure,
currently HTTP 404/410, DNS lookup failure, or connection refused.

Timeouts, 403/429 responses, server errors, and ambiguous responses are treated
as inconclusive and do not cause removal. A stream that starts responding
successfully is restored automatically on the next build.

The checker keeps `stream_check_state.json` to track consecutive failures and
writes `broken_channels.txt` as a report of channels currently excluded.
Some streams may still fail in an IPTV player despite passing an HTTP check,
and some servers may block automated checks. This is a conservative network
availability check, not a guarantee that every channel is playable.

## Automatic refresh

GitHub Actions checks the upstream playlist every six hours and commits the
playlist, check state, and report when they change. You can also run it manually
from **Actions → Refresh IPTV playlist → Run workflow**.

## Source

`https://iptv-org.github.io/iptv/languages/eng.m3u`

The generator fails rather than replacing the playlist if the upstream response
is invalid or contains no channel entries.
