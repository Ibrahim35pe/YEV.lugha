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

Runnable as `yevc run examples/std/cat3_game_progress.yev` (verified by `scripts/check_closure_docs.py`, which extracts this block, compiles it and compares stdout):

```yev
// Runnable example for std/cat3_game_progress.yev (see docs/std/cat3_game_progress.md).
// Build and run: yevc run examples/std/cat3_game_progress.yev
// Expected stdout:
// top=sara
// rank=2
// restored=2
// unlocked=2
// stars=3
import "../../std/cat3_game_progress.yev";

fn main() -> Int {
    var board = cat3_board_new(10);
    cat3_board_submit(&mut board, &"ali", 900, 1000);
    cat3_board_submit(&mut board, &"sara", 1200, 2000);
    println("top=" + cat3_board_top_name(&board));
    println("rank=" + to_string(cat3_board_rank(&board, &"ali")));
    let restored = cat3_board_deserialize(&cat3_board_serialize(&board), 10);
    println("restored=" + to_string(cat3_board_size(&restored)));
    var prog = cat3_progress_new(5);
    cat3_progress_complete_level(&mut prog, 1, 3, 900);
    println("unlocked=" + to_string(cat3_progress_unlocked_up_to(&prog)));
    println("stars=" + to_string(cat3_progress_total_stars(&prog)));
    return 0;
}
```

Output:

```output
top=sara
rank=2
restored=2
unlocked=2
stars=3
```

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
