//! Native debugger host (`yevc debug-native`): ptrace-based
//! breakpoint debugging of a built YEV executable on Linux
//! x86-64 — the machine-level counterpart of the
//! instrumentation debugger (`yevc debug`). It reads the ELF
//! symbol table the YEV linker emits, plants `int3`
//! breakpoints at named symbols, reports registers at each
//! hit, single-steps over the breakpoint, and continues to
//! exit. Attach to a running process (`--attach <pid>`) uses
//! PTRACE_ATTACH with the same breakpoint machinery; the
//! target must be a YEV-built (non-PIE, ET_EXEC) binary so
//! symbol addresses are absolute.
//!
//! Core dumps: `--core <file>` reads an ELF core's NT_PRSTATUS
//! notes and reports the crashing thread's registers and the
//! symbol nearest RIP from a companion executable
//! (`--exe <file>`), without running anything.

use std::collections::HashMap;
use std::ffi::CString;
use std::process::ExitCode;

// ---- ELF symbol table ----

pub fn elf_symbols(data: &[u8]) -> Result<HashMap<String, u64>, String> {
    if data.len() < 64 || &data[0..4] != b"\x7fELF" || data[4] != 2 {
        return Err("not an ELF64 file".into());
    }
    let u16le = |o: usize| u16::from_le_bytes([data[o], data[o + 1]]) as usize;
    let u32le = |o: usize| u32::from_le_bytes(data[o..o + 4].try_into().unwrap()) as usize;
    let u64le = |o: usize| u64::from_le_bytes(data[o..o + 8].try_into().unwrap());
    let shoff = u64le(40) as usize;
    let shentsize = u16le(58);
    let shnum = u16le(60);
    let mut out = HashMap::new();
    for i in 0..shnum {
        let sh = shoff + i * shentsize;
        if sh + 64 > data.len() || u32le(sh + 4) != 2 {
            continue; // not SHT_SYMTAB
        }
        let sym_off = u64le(sh + 24) as usize;
        let sym_size = u64le(sh + 32) as usize;
        let link = u32le(sh + 40);
        let str_sh = shoff + link * shentsize;
        let str_off = u64le(str_sh + 24) as usize;
        let str_size = u64le(str_sh + 32) as usize;
        let mut at = sym_off;
        while at + 24 <= sym_off + sym_size && at + 24 <= data.len() {
            let name_off = u32le(at);
            let value = u64le(at + 8);
            if name_off > 0 && value != 0 {
                let start = str_off + name_off;
                if start < str_off + str_size && start < data.len() {
                    let end = data[start..]
                        .iter()
                        .position(|b| *b == 0)
                        .map(|p| start + p)
                        .unwrap_or(data.len());
                    if let Ok(name) = std::str::from_utf8(&data[start..end]) {
                        out.insert(name.to_string(), value);
                    }
                }
            }
            at += 24;
        }
    }
    Ok(out)
}

fn nearest_symbol(symbols: &HashMap<String, u64>, addr: u64) -> Option<(String, u64)> {
    symbols
        .iter()
        .filter(|(_, a)| **a <= addr)
        .max_by_key(|(_, a)| **a)
        .map(|(n, a)| (n.clone(), addr - a))
}

// ---- core dump ----

/// Registers from the first NT_PRSTATUS note of an ELF core,
/// plus the signal that killed the process.
pub fn core_registers(data: &[u8]) -> Result<(i32, [u64; 27]), String> {
    if data.len() < 64 || &data[0..4] != b"\x7fELF" || data[4] != 2 {
        return Err("not an ELF64 core file".into());
    }
    let u16le = |o: usize| u16::from_le_bytes([data[o], data[o + 1]]) as usize;
    let u32le = |o: usize| u32::from_le_bytes(data[o..o + 4].try_into().unwrap()) as usize;
    let u64le = |o: usize| u64::from_le_bytes(data[o..o + 8].try_into().unwrap());
    let phoff = u64le(32) as usize;
    let phentsize = u16le(54);
    let phnum = u16le(56);
    for i in 0..phnum {
        let ph = phoff + i * phentsize;
        if ph + 56 > data.len() || u32le(ph) != 4 {
            continue; // not PT_NOTE
        }
        let mut at = u64le(ph + 8) as usize;
        let end = at + u64le(ph + 32) as usize;
        while at + 12 <= end.min(data.len()) {
            let namesz = u32le(at);
            let descsz = u32le(at + 4);
            let ty = u32le(at + 8);
            let desc = at + 12 + namesz.div_ceil(4) * 4;
            if ty == 1 && descsz >= 216 && desc + descsz <= data.len() {
                // NT_PRSTATUS: pr_cursig at +12 (i16), pr_reg
                // (27 u64 user_regs_struct) at +112 on x86-64.
                let sig = i16::from_le_bytes([data[desc + 12], data[desc + 13]]) as i32;
                let mut regs = [0u64; 27];
                for (j, r) in regs.iter_mut().enumerate() {
                    *r = u64le(desc + 112 + j * 8);
                }
                return Ok((sig, regs));
            }
            at = desc + descsz.div_ceil(4) * 4;
        }
    }
    Err("no NT_PRSTATUS note in core file".into())
}

const REG_NAMES: [&str; 27] = [
    "r15", "r14", "r13", "r12", "rbp", "rbx", "r11", "r10", "r9", "r8", "rax", "rcx", "rdx", "rsi",
    "rdi", "orig_rax", "rip", "cs", "eflags", "rsp", "ss", "fs_base", "gs_base", "ds", "es", "fs",
    "gs",
];

fn print_regs(regs: &[u64; 27], symbols: &HashMap<String, u64>) {
    for (name, v) in REG_NAMES.iter().zip(regs.iter()) {
        println!("  {name:<9} 0x{v:016x}");
    }
    if let Some((name, off)) = nearest_symbol(symbols, regs[16]) {
        println!("  rip in {name}+0x{off:x}");
    }
}

// ---- ptrace host (Linux x86-64) ----

#[cfg(all(target_os = "linux", target_arch = "x86_64"))]
mod host {
    use super::*;

    const PTRACE_TRACEME: i64 = 0;
    const PTRACE_PEEKTEXT: i64 = 1;
    const PTRACE_POKETEXT: i64 = 4;
    const PTRACE_CONT: i64 = 7;
    const PTRACE_SINGLESTEP: i64 = 9;
    const PTRACE_GETREGS: i64 = 12;
    const PTRACE_SETREGS: i64 = 13;
    const PTRACE_ATTACH: i64 = 16;
    const PTRACE_DETACH: i64 = 17;
    const SIGTRAP: i32 = 5;
    const SIGSTOP: i32 = 19;

    extern "C" {
        fn ptrace(request: i64, pid: i32, addr: *mut u8, data: *mut u8) -> i64;
        fn fork() -> i32;
        fn execv(path: *const u8, argv: *const *const u8) -> i32;
        fn waitpid(pid: i32, status: *mut i32, options: i32) -> i32;
        fn kill(pid: i32, sig: i32) -> i32;
        fn _exit(code: i32) -> !;
        fn raise(sig: i32) -> i32;
    }

    fn pt(request: i64, pid: i32, addr: u64, data: u64) -> i64 {
        unsafe { ptrace(request, pid, addr as *mut u8, data as *mut u8) }
    }

    fn get_regs(pid: i32) -> [u64; 27] {
        let mut regs = [0u64; 27];
        pt(PTRACE_GETREGS, pid, 0, regs.as_mut_ptr() as u64);
        regs
    }

    fn set_regs(pid: i32, regs: &[u64; 27]) {
        pt(PTRACE_SETREGS, pid, 0, regs.as_ptr() as u64);
    }

    /// Wait for the tracee; returns Some(exit description) when
    /// it finished, None when it stopped (signal in `sig`).
    fn wait_stop(pid: i32, sig: &mut i32) -> Option<String> {
        let mut status = 0i32;
        let r = unsafe { waitpid(pid, &mut status, 0) };
        if r < 0 {
            return Some("waitpid failed".into());
        }
        if status & 0x7f == 0 {
            return Some(format!("exited with code {}", (status >> 8) & 0xff));
        }
        if status & 0xff == 0x7f {
            *sig = (status >> 8) & 0xff;
            return None;
        }
        Some(format!("killed by signal {}", status & 0x7f))
    }

    pub fn run(exe: &str, breaks: &[String], attach_pid: Option<i32>, args: &[String]) -> ExitCode {
        let data = match std::fs::read(exe) {
            Ok(d) => d,
            Err(e) => {
                eprintln!("yevc: cannot read {exe}: {e}");
                return ExitCode::from(2);
            }
        };
        let symbols = match elf_symbols(&data) {
            Ok(s) => s,
            Err(e) => {
                eprintln!("yevc: {exe}: {e}");
                return ExitCode::from(2);
            }
        };
        let mut bp_addrs: Vec<(String, u64)> = Vec::new();
        for b in breaks {
            // Accept the YEV name or the mangled symbol.
            let addr = symbols
                .get(b)
                .copied()
                .or_else(|| symbols.get(&crate::codegen::mangle(b)).copied());
            match addr {
                Some(a) => bp_addrs.push((b.clone(), a)),
                None => {
                    eprintln!("yevc: no symbol `{b}` in {exe} (stripped build?)");
                    return ExitCode::from(2);
                }
            }
        }

        let pid = if let Some(pid) = attach_pid {
            if pt(PTRACE_ATTACH, pid, 0, 0) != 0 {
                eprintln!("yevc: ptrace attach to {pid} failed");
                return ExitCode::from(2);
            }
            pid
        } else {
            let cpath = CString::new(exe).unwrap();
            let mut cargs: Vec<CString> = vec![cpath.clone()];
            for a in args {
                cargs.push(CString::new(a.as_str()).unwrap());
            }
            let argv: Vec<*const u8> = cargs
                .iter()
                .map(|c| c.as_ptr() as *const u8)
                .chain([std::ptr::null()])
                .collect();
            let pid = unsafe { fork() };
            if pid == 0 {
                pt(PTRACE_TRACEME, 0, 0, 0);
                unsafe {
                    raise(SIGSTOP);
                    execv(cpath.as_ptr() as *const u8, argv.as_ptr());
                    _exit(127);
                }
            }
            if pid < 0 {
                eprintln!("yevc: fork failed");
                return ExitCode::from(2);
            }
            pid
        };

        let mut sig = 0;
        // Initial stop: SIGSTOP (launched) / SIGSTOP (attach),
        // then the exec SIGTRAP when launched.
        if let Some(done) = wait_stop(pid, &mut sig) {
            println!("debug-native: {done}");
            return ExitCode::SUCCESS;
        }
        if attach_pid.is_none() {
            pt(PTRACE_CONT, pid, 0, 0);
            if let Some(done) = wait_stop(pid, &mut sig) {
                println!("debug-native: {done}");
                return ExitCode::SUCCESS;
            }
        }

        // Plant int3 breakpoints, remembering original bytes.
        let mut originals: Vec<(u64, i64)> = Vec::new();
        for (_, addr) in &bp_addrs {
            let word = pt(PTRACE_PEEKTEXT, pid, *addr, 0);
            originals.push((*addr, word));
            pt(PTRACE_POKETEXT, pid, *addr, (word & !0xff) as u64 | 0xcc);
        }
        println!(
            "debug-native: {} breakpoint(s) set, running {exe}",
            bp_addrs.len()
        );
        pt(PTRACE_CONT, pid, 0, 0);
        loop {
            if let Some(done) = wait_stop(pid, &mut sig) {
                println!("debug-native: {done}");
                return ExitCode::SUCCESS;
            }
            if sig != SIGTRAP {
                // Deliver the signal and keep going.
                pt(PTRACE_CONT, pid, 0, sig as u64);
                continue;
            }
            let mut regs = get_regs(pid);
            let hit = regs[16].wrapping_sub(1);
            let Some((name, _)) = bp_addrs.iter().find(|(_, a)| *a == hit) else {
                pt(PTRACE_CONT, pid, 0, 0);
                continue;
            };
            println!("breakpoint hit: {name} at 0x{hit:x}");
            print_regs(&regs, &symbols);
            // Restore byte, rewind RIP, single-step, replant.
            let orig = originals.iter().find(|(a, _)| *a == hit).unwrap().1;
            pt(PTRACE_POKETEXT, pid, hit, orig as u64);
            regs[16] = hit;
            set_regs(pid, &regs);
            pt(PTRACE_SINGLESTEP, pid, 0, 0);
            if let Some(done) = wait_stop(pid, &mut sig) {
                println!("debug-native: {done}");
                return ExitCode::SUCCESS;
            }
            pt(PTRACE_POKETEXT, pid, hit, (orig & !0xff) as u64 | 0xcc);
            pt(PTRACE_CONT, pid, 0, 0);
        }
    }

    pub fn detach_note(pid: i32) {
        let _ = pt(PTRACE_DETACH, pid, 0, 0);
        let _ = unsafe { kill(pid, 0) };
    }
}

pub fn cmd_debug_native(args: &[String]) -> ExitCode {
    let mut exe: Option<String> = None;
    let mut breaks: Vec<String> = Vec::new();
    let mut attach: Option<i32> = None;
    let mut core: Option<String> = None;
    let mut prog_args: Vec<String> = Vec::new();
    let mut i = 0;
    while i < args.len() {
        match args[i].as_str() {
            "--" => {
                prog_args.extend(args[i + 1..].iter().cloned());
                break;
            }
            "--break" => match args.get(i + 1) {
                Some(v) => {
                    breaks.push(v.clone());
                    i += 2;
                }
                None => {
                    eprintln!("yevc: `--break` needs a symbol name");
                    return ExitCode::from(2);
                }
            },
            "--attach" => match args.get(i + 1).and_then(|v| v.parse::<i32>().ok()) {
                Some(pid) => {
                    attach = Some(pid);
                    i += 2;
                }
                None => {
                    eprintln!("yevc: `--attach` needs a pid");
                    return ExitCode::from(2);
                }
            },
            "--core" => match args.get(i + 1) {
                Some(v) => {
                    core = Some(v.clone());
                    i += 2;
                }
                None => {
                    eprintln!("yevc: `--core` needs a core file");
                    return ExitCode::from(2);
                }
            },
            other if other.starts_with('-') => {
                eprintln!("yevc: unknown flag `{other}` for `debug-native`");
                return ExitCode::from(2);
            }
            other => {
                if exe.is_some() {
                    eprintln!("yevc: unexpected argument `{other}` for `debug-native`");
                    return ExitCode::from(2);
                }
                exe = Some(other.to_string());
                i += 1;
            }
        }
    }
    if let Some(core_path) = core {
        let data = match std::fs::read(&core_path) {
            Ok(d) => d,
            Err(e) => {
                eprintln!("yevc: cannot read {core_path}: {e}");
                return ExitCode::from(2);
            }
        };
        let symbols = exe
            .as_ref()
            .and_then(|e| std::fs::read(e).ok())
            .and_then(|d| elf_symbols(&d).ok())
            .unwrap_or_default();
        return match core_registers(&data) {
            Ok((sig, regs)) => {
                println!("core {core_path}: killed by signal {sig}");
                print_regs(&regs, &symbols);
                ExitCode::SUCCESS
            }
            Err(e) => {
                eprintln!("yevc: {core_path}: {e}");
                ExitCode::from(2)
            }
        };
    }
    let Some(exe) = exe else {
        eprintln!("yevc: `debug-native` needs an executable (or --core <file>)");
        return ExitCode::from(2);
    };
    #[cfg(all(target_os = "linux", target_arch = "x86_64"))]
    {
        host::run(&exe, &breaks, attach, &prog_args)
    }
    #[cfg(not(all(target_os = "linux", target_arch = "x86_64")))]
    {
        let _ = (&breaks, attach, &prog_args);
        eprintln!("yevc: debug-native ptrace host is Linux x86-64 only");
        ExitCode::from(2)
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn core_registers_parses_prstatus() {
        // Minimal ELF64 core: one PT_NOTE with NT_PRSTATUS.
        let mut data = vec![0u8; 64 + 56];
        data[0..4].copy_from_slice(b"\x7fELF");
        data[4] = 2;
        data[32..40].copy_from_slice(&64u64.to_le_bytes()); // phoff
        data[54..56].copy_from_slice(&56u16.to_le_bytes());
        data[56..58].copy_from_slice(&1u16.to_le_bytes());
        let note_off = data.len();
        let descsz = 336usize;
        let mut note = Vec::new();
        note.extend_from_slice(&5u32.to_le_bytes()); // namesz "CORE\0"
        note.extend_from_slice(&(descsz as u32).to_le_bytes());
        note.extend_from_slice(&1u32.to_le_bytes()); // NT_PRSTATUS
        note.extend_from_slice(b"CORE\0\0\0\0");
        let mut desc = vec![0u8; descsz];
        desc[12..14].copy_from_slice(&11i16.to_le_bytes()); // SIGSEGV
        desc[112 + 16 * 8..112 + 17 * 8].copy_from_slice(&0x401234u64.to_le_bytes()); // rip
        note.extend_from_slice(&desc);
        data.extend_from_slice(&note);
        // program header at 64
        data[64..68].copy_from_slice(&4u32.to_le_bytes()); // PT_NOTE
        data[64 + 8..64 + 16].copy_from_slice(&(note_off as u64).to_le_bytes());
        data[64 + 32..64 + 40].copy_from_slice(&(note.len() as u64).to_le_bytes());
        let (sig, regs) = core_registers(&data).unwrap();
        assert_eq!(sig, 11);
        assert_eq!(regs[16], 0x401234);
    }
}
