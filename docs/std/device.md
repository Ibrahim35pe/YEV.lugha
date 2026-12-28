# `std/device.yev`

YEV device engine (written in YEV): reads the real machine the
program is running on -- CPU, memory, uptime, load, hostname,
kernel and OS name -- from Linux /proc and /etc/os-release, plus
the process environment. Nothing is invented: a value that
cannot be read is -1 (numbers) or "" (text), so callers can
tell "unknown" from a real zero.

Honest scope: this is host/system information on Linux. There
are no sensors (battery, GPS, accelerometer), no display or
input devices, and no non-Linux backend yet; on a system
without /proc every reading reports unknown.

## Status

**(3) not yet complete in the documents' full sense** — component `device`; audit basis: not in (1)/(2) audit lists; named remainders remain (closure33-audit counter). See [STATUS.md](STATUS.md) for all units and how the audit counter reconciles.

## Use

Import paths in YEV are relative to the importing file. From `examples/std/`, an example imports:

```text
import "../../std/device.yev";
```

Adjust the path to where your file lives.

## Example

Runnable as `yevc run examples/std/device.yev` (verified by `scripts/check_closure_docs.py`, which extracts this block, compiles it and compares stdout):

```yev
// Runnable example for std/device.yev (see docs/std/device.md).
// Build and run: yevc run examples/std/device.yev
// Expected stdout:
// trim=yev
// space=true
// mem_known=true
import "../../std/device.yev";

fn main() -> Int {
    println("trim=" + device_trim(&"  yev  "));
    println("space=" + to_string(device_is_space(32)));
    println("mem_known=" + to_string(device_mem_total_kb() > 0));
    return 0;
}
```

Output:

```output
trim=yev
space=true
mem_known=true
```

## Types

- `struct DeviceInfo`
- `struct DeviceCpuTimes`
- `struct DeviceBattery`
- `struct DeviceNetCounters`
- `struct DeviceMount`
- `struct DeviceProcess`
- `struct DeviceDiskUsage`

## Functions

77 top-level functions. Methods on the types above are documented by their declarations in `std/device.yev` and by `yevc doc std/device.yev`.

```text
fn device_copy(s: &String) -> String
fn device_read(path: &String) -> String
fn device_is_space(b: Int) -> Bool
fn device_trim(s: &String) -> String
fn device_first_line(path: &String) -> String
fn device_parse_uint_from(s: &String, from: Int) -> Int
fn device_parse_milli_from(s: &String, from: Int) -> Int
fn device_label_value(content: &String, label: &String) -> String
fn device_meminfo_kb(label: &String) -> Int
fn device_mem_total_kb() -> Int
fn device_mem_available_kb() -> Int
fn device_mem_free_kb() -> Int
fn device_per_mille(used: Int, total: Int) -> Int
fn device_mem_used_per_mille() -> Int
fn device_cpu_count() -> Int
fn device_cpu_model() -> String
fn device_uptime_seconds() -> Int
fn device_load_milli(which: Int) -> Int
fn device_hostname() -> String
fn device_kernel_release() -> String
fn device_os_name() -> String
fn device_env(name: &String) -> Option<String>
fn device_env_or(name: &String, fallback: &String) -> String
fn device_now_ms() -> Int
fn device_info() -> DeviceInfo
fn device_summary() -> String
fn device_mem_pressure_milli() -> Int
fn device_format_uptime(seconds: Int) -> String
fn device_running_processes() -> Int
fn device_total_processes() -> Int
fn device_format_bytes(bytes: Int) -> String
fn device_parse_meminfo_kb(content: &String, label: &String) -> Int
fn device_swap_total_kb() -> Int
fn device_swap_free_kb() -> Int
fn device_swap_used_per_mille_from(content: &String) -> Int
fn device_swap_used_per_mille() -> Int
fn device_mem_used_kb() -> Int
fn device_cpu_times_invalid() -> DeviceCpuTimes
fn device_parse_cpu_times(content: &String, index: Int) -> DeviceCpuTimes
fn device_cpu_times(index: Int) -> DeviceCpuTimes
fn device_cpu_usage_per_mille(before: &DeviceCpuTimes, after: &DeviceCpuTimes) -> Int
fn device_parse_boot_time_s(content: &String) -> Int
fn device_boot_time_s() -> Int
fn device_arch() -> String
fn device_parse_cpu_freq_mhz(content: &String) -> Int
fn device_cpu_freq_mhz() -> Int
fn device_parse_battery(type_text: &String, capacity_text: &String, status_text: &String) -> DeviceBattery
fn device_battery() -> DeviceBattery
fn device_parse_thermal_milli_c(text: &String) -> Int
fn device_thermal_milli_c() -> Int
fn device_parse_net_interfaces(content: &String) -> List<String>
fn device_net_invalid(name: &String) -> DeviceNetCounters
fn device_parse_net_counters(content: &String, name: &String) -> DeviceNetCounters
fn device_net_interfaces() -> List<String>
fn device_net_counters(name: &String) -> DeviceNetCounters
fn device_parse_self_rss_kb(content: &String) -> Int
fn device_parse_self_threads(content: &String) -> Int
fn device_self_rss_kb() -> Int
fn device_self_threads() -> Int
fn device_unescape_mount(field: &String) -> String
fn device_split_fields(line: &String) -> List<String>
fn device_parse_mounts(content: &String) -> List<DeviceMount>
fn device_mounts() -> List<DeviceMount>
fn device_mount_for_path(mounts: &List<DeviceMount>, path: &String) -> DeviceMount
fn device_process_invalid() -> DeviceProcess
fn device_parse_process_stat(content: &String, page_kb: Int) -> DeviceProcess
fn device_process(pid: Int) -> DeviceProcess
fn device_parse_pid_names(names: &List<String>) -> List<Int>
fn device_process_ids() -> List<Int>
fn device_power_supply_names() -> List<String>
fn device_batteries() -> List<DeviceBattery>
fn device_thermal_zones_milli_c() -> List<Int>
fn device_disk_invalid(path: &String, errno: Int) -> DeviceDiskUsage
fn device_blocks_bytes(blocks: Int, unit: Int) -> Int
fn device_parse_disk_usage(fields: &List<Int>, path: &String) -> DeviceDiskUsage
fn device_disk_usage(path: &String) -> DeviceDiskUsage
fn device_disk_usages() -> List<DeviceDiskUsage>
```
