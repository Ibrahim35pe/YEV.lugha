# `std/cat3_playlist.yev`

YEV cat3 playlist library (written in YEV, group3 sweep).

std/audio.yev + std/sound.yev synthesise and analyse sound;
a music app above them still needs the queue every large
ecosystem ships: an ordered playlist with repeat modes,
deterministic shuffle, next/previous navigation and M3U
import/export. That is this unit. Pure computation; track
paths are opaque strings the platform player opens.

## Status

**(3) not yet complete in the documents' full sense** — component `media`; audit basis: category-sweep group 3; live provider/device proof remains. See [STATUS.md](STATUS.md) for all units and how the audit counter reconciles.

## Use

Import paths in YEV are relative to the importing file. From `examples/std/`, an example imports:

```text
import "../../std/cat3_playlist.yev";
```

Adjust the path to where your file lives.

## Example

No runnable example yet: `examples/std/cat3_playlist.yev` does not exist. The signatures below are extracted from the source; add an example there and regenerate with `python3 scripts/gen_std_docs.py`.

## Types

- `struct Cat3Track`
- `struct Cat3Playlist`

## Constants

`CAT3_REPEAT_OFF`, `CAT3_REPEAT_ALL`, `CAT3_REPEAT_ONE`

## Functions

16 top-level functions. Methods on the types above are documented by their declarations in `std/cat3_playlist.yev` and by `yevc doc std/cat3_playlist.yev`.

```text
fn cat3pl_copy(s: &String) -> String
fn cat3pl_trim(s: &String) -> String
fn cat3pl_parse_uint(s: &String) -> Int
fn cat3pl_lines(text: &String) -> List<String>
fn cat3_playlist_new() -> Cat3Playlist
fn cat3_playlist_add(pl: &mut Cat3Playlist, title: &String, path: &String, duration_ms: Int) -> Bool
fn cat3_playlist_count(pl: &Cat3Playlist) -> Int
fn cat3_playlist_total_ms(pl: &Cat3Playlist) -> Int
fn cat3_playlist_current_title(pl: &Cat3Playlist) -> String
fn cat3_playlist_set_repeat(pl: &mut Cat3Playlist, mode: Int) -> Bool
fn cat3pl_rand(pl: &mut Cat3Playlist) -> Int
fn cat3_playlist_set_shuffle(pl: &mut Cat3Playlist, on: Bool, seed: Int) -> Unit
fn cat3_playlist_next(pl: &mut Cat3Playlist) -> Int
fn cat3_playlist_previous(pl: &mut Cat3Playlist) -> Int
fn cat3_playlist_to_m3u(pl: &Cat3Playlist) -> String
fn cat3_playlist_from_m3u(text: &String) -> Cat3Playlist
```
