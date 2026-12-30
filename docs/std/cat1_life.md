# `std/cat1_life.yev`

YEV standard library: cat1_life (written in YEV).
Public name: `life` (closure70-b alias; the file
and API keep their historical `cat1_life` names for
compatibility -- import `std/cat1_life.yev`).
Productivity / education / health / fitness calculations.
Added by category-sweep group1: none of these domain helpers
(priority, pomodoro, GPA, SM-2, BMI/BMR/TDEE, pace, 1RM,
heart-rate zones, MET calories) existed in std before.

## Status

**(3) not yet complete in the documents' full sense** — component `life`; audit basis: category-sweep group 1; live provider/device proof remains. See [STATUS.md](STATUS.md) for all units and how the audit counter reconciles.

## Use

Import paths in YEV are relative to the importing file. From `examples/std/`, an example imports:

```text
import "../../std/cat1_life.yev";
```

Adjust the path to where your file lives.

## Example

Runnable as `yevc run examples/std/cat1_life.yev` (verified by `scripts/check_closure_docs.py`, which extracts this block, compiles it and compares stdout):

```yev
// Runnable example for std/cat1_life.yev (see docs/std/cat1_life.md).
// Build and run: yevc run examples/std/cat1_life.yev
// Expected stdout:
// priority=175
// focus=100
// grade=A
// quiz=90
// bmi_category=normal
// pace=5:00
import "../../std/cat1_life.yev";
fn main() -> Int {
    println("priority=" + to_string(cat1_task_priority(5, 5, 0)));
    println("focus=" + to_string(cat1_pomodoro_focus_minutes(4, 25)));
    println("grade=" + cat1_grade_letter(92));
    println("quiz=" + to_string(cat1_quiz_percent(18, 20)));
    println("bmi_category=" + cat1_bmi_category(cat1_bmi(70.0, 1.75)));
    println("pace=" + cat1_pace_format(cat1_pace_sec_per_km(10.0, 3000)));
    return 0;
}
```

Output:

```output
priority=175
focus=100
grade=A
quiz=90
bmi_category=normal
pace=5:00
```

## Functions

46 top-level functions. Methods on the types above are documented by their declarations in `std/cat1_life.yev` and by `yevc doc std/cat1_life.yev`.

```text
fn cat1_task_priority(urgency: Int, importance: Int, due_in_days: Int) -> Int
fn cat1_pomodoro_focus_minutes(sessions: Int, focus_min: Int) -> Int
fn cat1_pomodoro_total_minutes(sessions: Int, focus_min: Int, short_break: Int, long_break: Int) -> Int
fn cat1_streak(days: &List<Bool>) -> Int
fn cat1_grade_letter(score: Int) -> String
fn cat1_grade_points(score: Int) -> Float
fn cat1_gpa(scores: &List<Int>, credits: &List<Int>) -> Float
fn cat1_quiz_percent(correct: Int, total: Int) -> Int
fn cat1_srs_next_interval(quality: Int, repetitions: Int, prev_interval_days: Int, ease: Float) -> Int
fn cat1_srs_next_ease(quality: Int, ease: Float) -> Float
fn cat1_bmi(weight_kg: Float, height_m: Float) -> Float
fn cat1_bmi_category(bmi: Float) -> String
fn cat1_bmr(weight_kg: Float, height_cm: Float, age_years: Int, is_male: Bool) -> Float
fn cat1_tdee(bmr: Float, activity_factor: Float) -> Float
fn cat1_water_ml(weight_kg: Float) -> Int
fn cat1_bp_category(systolic: Int, diastolic: Int) -> String
fn cat1_pace_sec_per_km(distance_km: Float, seconds: Int) -> Int
fn cat1_pace_format(sec_per_km: Int) -> String
fn cat1_speed_kmh(distance_km: Float, seconds: Int) -> Float
fn cat1_one_rep_max(weight_kg: Float, reps: Int) -> Float
fn cat1_volume(sets: Int, reps: Int, weight_kg: Float) -> Float
fn cat1_max_heart_rate(age_years: Int) -> Int
fn cat1_hr_zone(bpm: Int, age_years: Int) -> Int
fn cat1_calories_met(met: Float, weight_kg: Float, minutes: Int) -> Int
fn cat1_eisenhower(urgent: Bool, important: Bool) -> Int
fn cat1_next_business_day(day: Int, weekday: Int) -> Int
fn cat1_focus_score(completed: Int, planned: Int, interruptions: Int) -> Int
fn cat1_leitner_interval(box: Int) -> Int
fn cat1_mastery_percent(correct: Int, attempts: Int) -> Int
fn cat1_negative_marking_x100(correct: Int, wrong: Int, marks_each: Int, penalty_x100: Int) -> Int
fn cat1_course_progress_percent(done_lessons: Int, total_lessons: Int) -> Int
fn cat1_reading_minutes(words: Int, words_per_minute: Int) -> Int
fn cat1_certificate_eligible(progress_pct: Int, quiz_pct: Int, min_progress: Int, min_quiz: Int) -> Bool
fn cat1_protein_grams(calories: Int, pct: Int) -> Int
fn cat1_carbs_grams(calories: Int, pct: Int) -> Int
fn cat1_fat_grams(calories: Int, pct: Int) -> Int
fn cat1_calorie_goal(tdee: Float, weekly_loss_kg_x10: Int) -> Int
fn cat1_ideal_weight_range(height_m: Float) -> (Float, Float)
fn cat1_sleep_cycles(minutes: Int) -> Int
fn cat1_sleep_debt_minutes(target_minutes: Int, actual_nights: &List<Int>) -> Int
fn cat1_vo2max_cooper(distance_m: Int) -> Float
fn cat1_acwr(acute_load: Float, chronic_load: Float) -> Float
fn cat1_acwr_band(ratio: Float) -> String
fn cat1_next_weight(current_kg: Float, reps_done: Int, target_reps: Int, increment_kg: Float) -> Float
fn cat1_percent_of_1rm(reps: Int) -> Int
fn cat1_rest_seconds(intensity_pct: Int) -> Int
```
