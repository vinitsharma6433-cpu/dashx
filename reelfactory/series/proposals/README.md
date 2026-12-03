# Uploader proposal for Bruno Bhai reels (NOT applied)

`uploader_bruno.diff` shows how a Bruno Bhai reel would get its own Roman Hinglish title, a 2-line description + 1 link,
and be added to the YouTube playlist "Bruno Bhai | Season 1 😎🏏". It touches `poster/poster.py` and `reelfactory/factory/queue.py`,
which are on the DENY list, so it is only a proposal: the owner reviews and applies it.

- Old-style reels are unchanged: everything new runs only when an entry has `"series": "Bruno Bhai"`.
- Playlist: create it once by hand in YouTube Studio and put its id in the entry (`yt_playlist_id`). No playlist is created by code.
- Scope: adding to a playlist (`playlistItems.insert`) needs the same YouTube permission the poster already uses to post comments.
  This is UNVERIFIED: if the stored token lacks it, the reel still uploads and only `notes.yt_playlist` says "failed 403". No new scope is asked for.
- Not tested against YouTube; the diff was only checked to parse.
