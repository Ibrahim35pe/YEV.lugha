# `std/contacts_calendar.yev`

YEV contacts + calendar engine (written in YEV): the
platform-independent model layer for an address book and a
calendar -- validation, de-duplication, search, recurrence
expansion, conflict detection and free-slot computation.

Honest scope: this does not read the phone's contacts or
calendar databases and holds no sync account. The platform
adapter (with the user's permission) feeds records in and
writes accepted changes back. What IS real computation: phone
normalization, email validation, duplicate detection/merge,
civil-date arithmetic (leap years, weekday, month lengths),
daily/weekly/monthly recurrence expansion with end-of-month
clamping, overlap checks against expanded occurrences, and
merging busy intervals to find free slots.

Times are epoch minutes (UTC) as Int; each event also carries
its timezone offset in minutes so local wall-clock intent is
preserved and convertible, never silently reinterpreted.

## Status

**(2) complete except deferred device/platform proof** — component `contacts_calendar`; audit basis: closure16-d (2) list #9. See [STATUS.md](STATUS.md) for all units and how the audit counter reconciles.

## Use

Import paths in YEV are relative to the importing file. From `examples/std/`, an example imports:

```text
import "../../std/contacts_calendar.yev";
```

Adjust the path to where your file lives.

## Example

Runnable as `yevc run examples/std/contacts_calendar.yev` (verified by `scripts/check_closure_docs.py`, which extracts this block, compiles it and compares stdout):

```yev
// Runnable example for std/contacts_calendar.yev (see docs/std/contacts_calendar.md).
// Build and run: yevc run examples/std/contacts_calendar.yev
// Expected stdout:
// phone=+201001234567
// email_ok=true
// email=ibrahim@example.com
// contains=true
import "../../std/contacts_calendar.yev";

fn main() -> Int {
    println("phone=" + cc_normalize_phone(&"+20 100-123-4567"));
    println("email_ok=" + to_string(cc_email_valid(&"ibrahim@example.com")));
    println("email=" + cc_normalize_email(&"  Ibrahim@Example.COM "));
    println("contains=" + to_string(cc_contains_ci(&"Hello YEV", &"yev")));
    return 0;
}
```

Output:

```output
phone=+201001234567
email_ok=true
email=ibrahim@example.com
contains=true
```

## Types

- `struct CcContact`
- `struct CcAddressBook`
- `struct CcDate`
- `struct CcEvent`
- `struct CcCalendar`
- `struct CcSlot`
- `struct CcPickerRequest`
- `struct CcCalendarInfo`
- `struct CcAttendee`
- `struct CcDstRule`
- `struct CcRrule`
- `struct CcParseInt`
- `struct CcParseStamp`
- `struct CcRruleResult`
- `struct CcProperty`
- `struct CcVcardResult`
- `struct CcIcalResult`
- `struct CcBusyPeriod`

## Constants

`CC_OK`, `CC_ERR_BAD_NAME`, `CC_ERR_BAD_PHONE`, `CC_ERR_BAD_EMAIL`, `CC_ERR_DUPLICATE`, `CC_ERR_NOT_FOUND`, `CC_ERR_BAD_TIME`, `CC_ERR_BAD_RECURRENCE`, `CC_ERR_BAD_INPUT`, `CC_RECUR_NONE`, `CC_RECUR_DAILY`, `CC_RECUR_WEEKLY`, `CC_RECUR_MONTHLY`, `CC_RECUR_YEARLY`, `CC_MAX_OCCURRENCES`, `CC_MINUTES_PER_DAY`, `CC_PERM_GRANTED`, `CC_PERM_LIMITED`, `CC_PERM_DENIED`, `CC_PERM_DENIED_FOREVER`, `CC_PERM_UNAVAILABLE`, `CC_RSVP_NEEDS_ACTION`, `CC_RSVP_ACCEPTED`, `CC_RSVP_DECLINED`, `CC_RSVP_TENTATIVE`

## Functions

126 top-level functions. Methods on the types above are documented by their declarations in `std/contacts_calendar.yev` and by `yevc doc std/contacts_calendar.yev`.

```text
fn cc_slice_boundary(data: &String, at: Int) -> Bool
fn cc_byte_slice(data: &String, start: Int, end: Int) -> String
fn cc_join_pieces(parts: List<String>) -> String
fn cc_copy(s: &String) -> String
fn cc_is_space(b: Int) -> Bool
fn cc_trim(s: &String) -> String
fn cc_lower(s: &String) -> String
fn cc_contains_ci(haystack: &String, needle: &String) -> Bool
fn cc_normalize_phone(raw: &String) -> String
fn cc_phone_valid(raw: &String) -> Bool
fn cc_email_valid(raw: &String) -> Bool
fn cc_normalize_email(raw: &String) -> String
fn cc_book_new() -> CcAddressBook
fn cc_list_contains(xs: &List<String>, v: &String) -> Bool
fn cc_contact_index(book: &CcAddressBook, id: Int) -> Int
fn cc_find_by_phone(book: &CcAddressBook, raw_phone: &String) -> Int
fn cc_find_by_email(book: &CcAddressBook, raw_email: &String) -> Int
fn cc_contact_add(book: &mut CcAddressBook, name: &String, phones: &List<String>, emails: &List<String>) -> Int
fn cc_contact_add_phone(book: &mut CcAddressBook, id: Int, raw_phone: &String) -> Int
fn cc_contact_add_tag(book: &mut CcAddressBook, id: Int, tag: &String) -> Int
fn cc_contact_set_favorite(book: &mut CcAddressBook, id: Int, favorite: Bool) -> Bool
fn cc_contact_merge(book: &mut CcAddressBook, keep_id: Int, drop_id: Int) -> Int
fn cc_clone_contact(c: &CcContact) -> CcContact
fn cc_contact_delete(book: &mut CcAddressBook, id: Int) -> Bool
fn cc_contact_search(book: &CcAddressBook, query: &String) -> List<Int>
fn cc_search_before(book: &CcAddressBook, x_id: Int, y_id: Int) -> Bool
fn cc_string_less(a: &String, b: &String) -> Bool
fn cc_is_leap_year(year: Int) -> Bool
fn cc_days_in_month(year: Int, month: Int) -> Int
fn cc_date_valid(year: Int, month: Int, day: Int) -> Bool
fn cc_days_from_civil(year: Int, month: Int, day: Int) -> Int
fn cc_civil_from_days(days: Int) -> CcDate
fn cc_weekday(days: Int) -> Int
fn cc_epoch_minutes(year: Int, month: Int, day: Int, hour: Int, minute: Int) -> Int
fn cc_calendar_new() -> CcCalendar
fn cc_event_index(cal: &CcCalendar, id: Int) -> Int
fn cc_event_add(cal: &mut CcCalendar, title: &String, start_min: Int, end_min: Int, tz_offset_min: Int, recur_kind: Int, recur_interval: Int, recur_count: Int, recur_until_min: Int) -> Int
fn cc_event_add_reminder(cal: &mut CcCalendar, id: Int, offset_min: Int) -> Int
fn cc_event_delete(cal: &mut CcCalendar, id: Int) -> Bool
fn cc_clone_event(e: &CcEvent) -> CcEvent
fn cc_occurrence_start(event: &CcEvent, n: Int) -> Int
fn cc_event_occurrences(event: &CcEvent, window_start: Int, window_end: Int) -> List<Int>
fn cc_floor_div(a: Int, b: Int) -> Int
fn cc_find_conflicts(cal: &CcCalendar, start_min: Int, end_min: Int, exclude_id: Int) -> List<Int>
fn cc_free_slots(cal: &CcCalendar, window_start: Int, window_end: Int, min_duration: Int) -> List<CcSlot>
fn cc_reminder_times(cal: &CcCalendar, id: Int, window_start: Int, window_end: Int) -> List<Int>
fn cc_event_local_start(event: &CcEvent) -> Int
fn cc_error_name(code: Int) -> String
fn cc_vcard(contact: &CcContact) -> String
fn cc_escape_vcard(s: &String) -> String
fn cc_ical_event(event: &CcEvent) -> String
fn cc_ical_stamp(epoch_min: Int) -> String
fn cc_pad2(v: Int) -> String
fn cc_pad4(v: Int) -> String
fn cc_age_years(birth: &CcDate, on: &CcDate) -> Int
fn cc_contact_add_email(book: &mut CcAddressBook, id: Int, raw_email: &String) -> Int
fn cc_contact_rename(book: &mut CcAddressBook, id: Int, name: &String) -> Int
fn cc_remove_string(xs: &mut List<String>, value: &String) -> Bool
fn cc_contact_remove_phone(book: &mut CcAddressBook, id: Int, raw_phone: &String) -> Int
fn cc_contact_remove_email(book: &mut CcAddressBook, id: Int, raw_email: &String) -> Int
fn cc_contact_remove_tag(book: &mut CcAddressBook, id: Int, tag: &String) -> Int
fn cc_contact_count(book: &CcAddressBook) -> Int
fn cc_favorite_ids(book: &CcAddressBook) -> List<Int>
fn cc_normalized_name(name: &String) -> String
fn cc_duplicate_candidates(book: &CcAddressBook, id: Int) -> List<Int>
fn cc_read_all_decision(permission: Int) -> Int
fn cc_write_decision(permission: Int) -> Int
fn cc_picker_request_problem(req: &CcPickerRequest) -> String
fn cc_picker_selection_valid(book: &CcAddressBook, req: &CcPickerRequest, picked_ids: &List<Int>) -> Int
fn cc_visible_contact_ids(book: &CcAddressBook, permission: Int, picked_ids: &List<Int>) -> List<Int>
fn cc_int_list_contains(xs: &List<Int>, v: Int) -> Bool
fn cc_calendar_info_is_valid(info: &CcCalendarInfo) -> Bool
fn cc_calendar_writable(info: &CcCalendarInfo, permission: Int) -> Bool
fn cc_attendee_is_valid(a: &CcAttendee) -> Bool
fn cc_rsvp_decision(a: &CcAttendee, new_status: Int) -> Int
fn cc_attendees_valid(attendees: &List<CcAttendee>) -> Bool
fn cc_all_day_range(year: Int, month: Int, day: Int, tz_offset_min: Int) -> CcSlot
fn cc_event_is_all_day(event: &CcEvent) -> Bool
fn cc_event_occurrences_ex(event: &CcEvent, exdates: &List<Int>, window_start: Int, window_end: Int) -> List<Int>
fn cc_next_occurrence(event: &CcEvent, exdates: &List<Int>, after_min: Int) -> Int
fn cc_busy_minutes(cal: &CcCalendar, window_start: Int, window_end: Int) -> Int
fn cc_duplicate_event_ids(cal: &CcCalendar, id: Int) -> List<Int>
fn cc_nth_weekday_day(year: Int, month: Int, weekday: Int, nth: Int) -> Int
fn cc_dst_rule_is_valid(r: &CcDstRule) -> Bool
fn cc_dst_transition_min(year: Int, r: &CcDstRule, is_start: Bool) -> Int
fn cc_dst_offset_at(epoch_min: Int, r: &CcDstRule) -> Int
fn cc_next_annual(month: Int, day: Int, on: &CcDate, feb29_policy: Int) -> CcDate
fn cc_rrule_new(freq: Int) -> CcRrule
fn cc_rrule_is_valid(r: &CcRrule) -> Bool
fn cc_weekday_code(weekday: Int) -> String
fn cc_parse_weekday_code(code: &String) -> Int
fn cc_split(s: &String, separator: Int) -> List<String>
fn cc_parse_int(s: &String) -> CcParseInt
fn cc_parse_ical_stamp(s: &String) -> CcParseStamp
fn cc_rrule_bad() -> CcRruleResult
fn cc_rrule_parse(text: &String) -> CcRruleResult
fn cc_upper(s: &String) -> String
fn cc_rrule_format(r: &CcRrule) -> String
fn cc_rrule_month_days(r: &CcRrule, year: Int, month: Int, start_day: Int) -> List<Int>
fn cc_rrule_occurrences(start_min: Int, tz_offset_min: Int, duration_min: Int, r: &CcRrule, exdates: &List<Int>, window_start: Int, window_end: Int) -> List<Int>
fn cc_fold_line(line: &String) -> String
fn cc_unfold_lines(text: &String) -> List<String>
fn cc_unescape_text(s: &String) -> String
fn cc_parse_property(line: &String) -> CcProperty
fn cc_vcard_parse(text: &String) -> CcVcardResult
fn cc_vcard_export(contact: &CcContact) -> String
fn cc_event_rrule_text(event: &CcEvent) -> String
fn cc_trigger_text(offset_min: Int) -> String
fn cc_parse_duration_min(text: &String) -> CcParseInt
fn cc_ical_calendar(event: &CcEvent, dtstamp_min: Int) -> String
fn cc_ical_bad() -> CcIcalResult
fn cc_ical_parse(text: &String) -> CcIcalResult
fn cc_busy_periods(events: &List<CcEvent>, window_start_min: Int, window_end_min: Int) -> List<CcBusyPeriod>
fn cc_vfreebusy_export(events: &List<CcEvent>, window_start_min: Int, window_end_min: Int, stamp_min: Int) -> String
fn cc_vfreebusy_parse(text: &String) -> List<CcBusyPeriod>
fn cc16_occurrences_merge(occurrences: &List<Int>, rdates: &List<Int>, exdates: &List<Int>) -> List<Int>
fn cc17_bysetpos_valid(positions: &List<Int>) -> Bool
fn cc17_bysetpos_apply(candidates: &List<Int>, positions: &List<Int>) -> List<Int>
fn cc17_bysetpos_parse(text: &String) -> List<Int>
fn cc18_time_list_parse(text: &String, max: Int) -> List<Int>
fn cc18_expand_day_seconds(day_start_sec: Int, hours: &List<Int>, minutes: &List<Int>, seconds: &List<Int>) -> List<Int>
fn cc19_duration_seconds(text: &String) -> CcParseInt
fn cc19_duration_format(seconds: Int) -> String
fn cc20_iso_week(year: Int, month: Int, day: Int) -> List<Int>
fn cc20_iso_weeks_in_year(year: Int) -> Int
fn cc20_date_from_iso_week(iso_year: Int, week: Int, weekday: Int) -> CcDate
```
