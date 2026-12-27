# Automatically refreshed English IPTV playlist

This repository fetches the public iptv-org English playlist and rewrites only
the `group-title` value. Channel names, logos, TVG IDs, other attributes, and
stream URLs are retained from the latest source.

## Groups

Business, Comedy, Cooking, Documentary, Entertainment, Kids, Animation,
Movies, Music, News, Religious, Sports, and Undefined.

Animation is separate from Kids. Kids includes source categories such as Kids
and Family. Source metadata does not guarantee programme age ratings.

## Playlist URL

After the first successful workflow run, use this in your IPTV player:

`https://raw.githubusercontent.com/AsterismZED/my-iptv-playlist/main/playlist.m3u`

## Automatic refresh

GitHub Actions checks the upstream playlist every six hours and commits
`playlist.m3u` only when it changes. You can also run it manually from
**Actions → Refresh IPTV playlist → Run workflow**.

## Source

`https://iptv-org.github.io/iptv/languages/eng.m3u`

The generator fails rather than replacing the playlist if the upstream response
is invalid or contains no channel entries.
