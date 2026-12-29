# `std/cat2_device_probe.yev`

cat2: host device-capability probe (written in YEV, group2 sweep).
Reads Linux /proc + /sys facts through the language's read_file
builtin and reports honestly what THIS host exposes. Absence here
proves nothing about a phone: Android capabilities need the bridge
on the user's device. Never opens /dev nodes (could block); only
regular proc/sys files are read.

## Status

**(3) not yet complete in the documents' full sense** — component `device`; audit basis: category-sweep group 2; live provider/device proof remains. See [STATUS.md](STATUS.md) for all units and how the audit counter reconciles.

## Use

Import paths in YEV are relative to the importing file. From `examples/std/`, an example imports:

```text
import "../../std/cat2_device_probe.yev";
```

Adjust the path to where your file lives.

## Example

No runnable example yet: `examples/std/cat2_device_probe.yev` does not exist. The signatures below are extracted from the source; add an example there and regenerate with `python3 scripts/gen_std_docs.py`.

## Functions

8 top-level functions. Methods on the types above are documented by their declarations in `std/cat2_device_probe.yev` and by `yevc doc std/cat2_device_probe.yev`.

```text
fn cat2_probe_read(path: &String) -> String
fn cat2_probe_file_present(path: &String) -> Bool
fn cat2_probe_trim(s: &String) -> String
fn cat2_probe_lines(text: &String) -> List<String>
fn cat2_probe_interfaces(proc_net_dev: &String) -> List<String>
fn cat2_probe_wifi_count(proc_net_wireless: &String) -> Int
fn cat2_probe_default_route_iface(proc_net_route: &String) -> String
fn cat2_probe_contains(text: &String, needle: &String) -> Bool
```
