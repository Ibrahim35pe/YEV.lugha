# `std/cat2_device_probe.yev`

cat2: host device-capability probe (written in YEV, group2 sweep).
Public name: `device_probe` (closure70-b alias; the file
and API keep their historical `cat2_device_probe` names for
compatibility -- import `std/cat2_device_probe.yev`).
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

Runnable as `yevc run examples/std/cat2_device_probe.yev` (verified by `scripts/check_closure_docs.py`, which extracts this block, compiles it and compares stdout):

```yev
// Runnable example for std/cat2_device_probe.yev (see docs/std/cat2_device_probe.md).
// Build and run: yevc run examples/std/cat2_device_probe.yev
// Expected stdout:
// interfaces=2
// first=eth0
// trim=yev
// contains=true
import "../../std/cat2_device_probe.yev";
fn main() -> Int {
    // Deterministic: parse synthetic /proc text, never this host.
    let dev = "Inter-| Receive | Transmit\n face |bytes packets|bytes packets\n  eth0: 1 2 0 0 0 0 0 0 3 4 0 0 0 0 0 0\n    lo: 5 6 0 0 0 0 0 0 5 6 0 0 0 0 0 0\n";
    let ifaces = cat2_probe_interfaces(&dev);
    println("interfaces=" + to_string(ifaces.len()));
    println("first=" + ifaces[0]);
    println("trim=" + cat2_probe_trim(&"  yev  "));
    println("contains=" + to_string(cat2_probe_contains(&"hello yev", &"yev")));
    return 0;
}
```

Output:

```output
interfaces=2
first=eth0
trim=yev
contains=true
```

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
