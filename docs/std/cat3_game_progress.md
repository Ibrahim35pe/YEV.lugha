# `std/cat3_game_progress.yev`

YEV cat3 game-progress library (written in YEV, group3 sweep).

std/game.yev owns the world simulation; what a shipped game
still needed above it -- and what every large ecosystem ships
as a first-class capability (leaderboards, achievements,
level progression) -- lives here: a bounded best-per-player
leaderboard with a stable text form, score achievements, and
level unlock/star progression that refuses locked levels.
Pure computation over caller-owned values; no files, no
network, no clock (timestamps are caller-supplied).

## Status

**(3) not yet complete in the documents' full sense** — component `game`; audit basis: category-sweep group 3; live provider/device proof remains. See [STATUS.md](STATUS.md) for all units and how the audit counter reconciles.

## Use

Import paths in YEV are relative to the importing file. From `examples/std/`, an example imports:

```text
import "../../std/cat3_game_progress.yev";
```

Adjust the path to where your file lives.

## Example

No runnable example yet: `examples/std/cat3_game_progress.yev` does not exist. The signatures below are extracted from the source; add an example there and regenerate with `python3 scripts/gen_std_docs.py`.

## Types

- `struct Cat3BoardEntry`
- `struct Cat3Board`
- `struct Cat3Achievement`
- `struct Cat3Progress`

## Functions

20 top-level functions. Methods on the types above are documented by their declarations in `std/cat3_game_progress.yev` and by `yevc doc std/cat3_game_progress.yev`.

```text
fn cat3gp_copy(s: &String) -> String
fn cat3gp_name_ok(name: &String) -> Bool
fn cat3gp_parse_int(s: &String) -> Int
fn cat3gp_int_ok(s: &String) -> Bool
fn cat3_board_new(capacity: Int) -> Cat3Board
fn cat3_board_size(board: &Cat3Board) -> Int
fn cat3_board_best(board: &Cat3Board, name: &String) -> Int
fn cat3_board_rank(board: &Cat3Board, name: &String) -> Int
fn cat3_board_top_name(board: &Cat3Board) -> String
fn cat3_board_submit(board: &mut Cat3Board, name: &String, score: Int, at: Int) -> Int
fn cat3_board_serialize(board: &Cat3Board) -> String
fn cat3_board_deserialize(text: &String, capacity: Int) -> Cat3Board
fn cat3_progress_new(levels: Int) -> Cat3Progress
fn cat3_progress_unlocked_up_to(prog: &Cat3Progress) -> Int
fn cat3_progress_is_unlocked(prog: &Cat3Progress, level: Int) -> Bool
fn cat3_progress_complete_level(prog: &mut Cat3Progress, level: Int, stars: Int, score: Int) -> Bool
fn cat3_progress_total_stars(prog: &Cat3Progress) -> Int
fn cat3_progress_add_achievement(prog: &mut Cat3Progress, id: &String, threshold: Int) -> Bool
fn cat3_progress_unlock_by_score(prog: &mut Cat3Progress, score: Int) -> Int
fn cat3_progress_achievement_unlocked(prog: &Cat3Progress, id: &String) -> Bool
```
