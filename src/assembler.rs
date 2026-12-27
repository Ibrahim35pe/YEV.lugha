//! YEV assembler + linker (M3): assembles the Intel-syntax subset that
//! yevc codegen and the YEV runtime emit, and links a static ELF64
//! executable. No system assembler/linker/libc in the build path.

use std::collections::{HashMap, HashSet};

#[derive(Clone, Copy, PartialEq, Eq, Debug)]
pub enum Section {
    Text,
    Rodata,
    Bss,
}

struct Fixup {
    section: Section,
    offset: usize, // position of disp32 field
    label: String,
    trailing: usize, // immediate bytes after disp32 (mem, imm forms)
                     // value = label_addr - (field_addr + 4 + trailing)
}

pub struct Assembled {
    pub text: Vec<u8>,
    pub rodata: Vec<u8>,
    pub bss_size: usize,
    pub labels: HashMap<String, (Section, usize)>,
    fixups: Vec<Fixup>,
}

fn reg_code(name: &str) -> Option<(u8, u8)> {
    // (code, size bytes)
    let (code, size) = match name {
        "rax" => (0, 8),
        "rcx" => (1, 8),
        "rdx" => (2, 8),
        "rbx" => (3, 8),
        "rsp" => (4, 8),
        "rbp" => (5, 8),
        "rsi" => (6, 8),
        "rdi" => (7, 8),
        "r8" => (8, 8),
        "r9" => (9, 8),
        "r10" => (10, 8),
        "r11" => (11, 8),
        "r12" => (12, 8),
        "r13" => (13, 8),
        "r14" => (14, 8),
        "r15" => (15, 8),
        "eax" => (0, 4),
        "ecx" => (1, 4),
        "edx" => (2, 4),
        "ebx" => (3, 4),
        "esp" => (4, 4),
        "ebp" => (5, 4),
        "esi" => (6, 4),
        "edi" => (7, 4),
        "r8d" => (8, 4),
        "r9d" => (9, 4),
        "r10d" => (10, 4),
        "r11d" => (11, 4),
        "r12d" => (12, 4),
        "r13d" => (13, 4),
        "r14d" => (14, 4),
        "r15d" => (15, 4),
        "al" => (0, 1),
        "cl" => (1, 1),
        "dl" => (2, 1),
        "bl" => (3, 1),
        // Extended byte registers (self-host codegen emits
        // `mov r9b, [mem]`); REX.R/B carries the high bit.
        // spl/bpl/sil/dil are not listed: without a forced
        // REX byte they would encode as ah/ch/dh/bh, so
        // they error instead of mis-encoding.
        "r8b" => (8, 1),
        "r9b" => (9, 1),
        "r10b" => (10, 1),
        "r11b" => (11, 1),
        "r12b" => (12, 1),
        "r13b" => (13, 1),
        "r14b" => (14, 1),
        "r15b" => (15, 1),
        _ => return None,
    };
    Some((code, size))
}

fn xmm_code(name: &str) -> Option<u8> {
    name.strip_prefix("xmm")?.parse().ok()
}

#[derive(Clone, Debug)]
enum Operand {
    Reg(u8, u8),
    Xmm(u8),
    Imm(i64),
    Mem(Mem),
    Label(String),
}

#[derive(Clone, Debug)]
struct Mem {
    base: Option<u8>,
    index: Option<(u8, u8)>, // reg, scale (1,2,4,8)
    disp: i64,
    rip_label: Option<String>,
    size: u8, // operand size hint (1 or 8), 0 = infer
}

fn parse_imm(s: &str) -> Option<i64> {
    let s = s.trim();
    if let Some(hex) = s.strip_prefix("0x") {
        i64::from_str_radix(hex, 16).ok()
    } else if let Some(hex) = s.strip_prefix("-0x") {
        i64::from_str_radix(hex, 16).ok().map(|n| -n)
    } else {
        s.parse().ok()
    }
}

fn parse_operand(s: &str) -> Result<Operand, String> {
    let s = s.trim();
    if let Some((code, size)) = reg_code(s) {
        return Ok(Operand::Reg(code, size));
    }
    if let Some(x) = xmm_code(s) {
        return Ok(Operand::Xmm(x));
    }
    if let Some(n) = parse_imm(s) {
        return Ok(Operand::Imm(n));
    }
    // memory: [ ... ] possibly prefixed with "byte ptr" / "qword ptr"
    let (size, rest) = if let Some(r) = s.strip_prefix("byte ptr") {
        (1u8, r.trim())
    } else if let Some(r) = s.strip_prefix("dword ptr") {
        (4u8, r.trim())
    } else if let Some(r) = s.strip_prefix("qword ptr") {
        (8u8, r.trim())
    } else {
        (0u8, s)
    };
    if rest.starts_with('[') && rest.ends_with(']') {
        let inner = &rest[1..rest.len() - 1];
        return parse_mem(inner, size).map(Operand::Mem);
    }
    // label
    if s.chars()
        .all(|c| c.is_alphanumeric() || c == '_' || c == '.')
        && !s.is_empty()
    {
        return Ok(Operand::Label(s.to_string()));
    }
    Err(format!("cannot parse operand `{s}`"))
}

fn parse_mem(inner: &str, size: u8) -> Result<Mem, String> {
    // split on + / - keeping signs, but not inside label names
    let mut terms: Vec<(i64, String)> = Vec::new();
    let mut cur = String::new();
    let mut sign = 1i64;
    for c in inner.chars() {
        if (c == '+' || c == '-') && !cur.trim().is_empty() {
            terms.push((sign, cur.trim().to_string()));
            cur = String::new();
            sign = if c == '+' { 1 } else { -1 };
        } else {
            cur.push(c);
        }
    }
    if !cur.trim().is_empty() {
        terms.push((sign, cur.trim().to_string()));
    }
    let mut mem = Mem {
        base: None,
        index: None,
        disp: 0,
        rip_label: None,
        size,
    };
    for (sign, term) in terms {
        if term == "rip" {
            continue; // label term follows
        }
        if let Some((reg_part, scale_part)) = term.split_once('*') {
            let (code, _) =
                reg_code(reg_part.trim()).ok_or_else(|| format!("bad index register `{term}`"))?;
            let scale: u8 = scale_part
                .trim()
                .parse()
                .map_err(|_| format!("bad scale `{term}`"))?;
            mem.index = Some((code, scale));
            continue;
        }
        if let Some((code, _)) = reg_code(&term) {
            if mem.base.is_none() && sign > 0 {
                mem.base = Some(code);
            } else if mem.index.is_none() {
                mem.index = Some((code, 1));
            } else {
                return Err(format!("too many registers in [{inner}]"));
            }
            continue;
        }
        if let Some(n) = parse_imm(&term) {
            mem.disp += sign * n;
            continue;
        }
        // label (rip-relative)
        mem.rip_label = Some(term);
    }
    if mem.rip_label.is_some() {
        mem.base = None;
    }
    Ok(mem)
}

struct Asm {
    text: Vec<u8>,
    rodata: Vec<u8>,
    bss_size: usize,
    labels: HashMap<String, (Section, usize)>,
    fixups: Vec<Fixup>,
    section: Section,
}

impl Asm {
    fn cur_len(&self) -> usize {
        match self.section {
            Section::Text => self.text.len(),
            Section::Rodata => self.rodata.len(),
            Section::Bss => self.bss_size,
        }
    }
    fn emit(&mut self, bytes: &[u8]) {
        match self.section {
            Section::Text => self.text.extend_from_slice(bytes),
            Section::Rodata => self.rodata.extend_from_slice(bytes),
            Section::Bss => self.bss_size += bytes.len(),
        }
    }
    fn emit1(&mut self, b: u8) {
        self.emit(&[b]);
    }
    fn rex(&mut self, w: bool, r: u8, x: u8, b: u8) {
        let rex = 0x40
            | ((w as u8) << 3)
            | (((r >> 3) & 1) << 2)
            | (((x >> 3) & 1) << 1)
            | ((b >> 3) & 1);
        if rex != 0x40 {
            self.emit1(rex);
        }
    }
    /// ModRM + optional SIB + disp for a memory operand; reg_field is /r.
    fn modrm_mem(&mut self, reg_field: u8, mem: &Mem) {
        self.modrm_mem_trailing(reg_field, mem, 0);
    }

    fn modrm_mem_trailing(&mut self, reg_field: u8, mem: &Mem, trailing: usize) {
        let reg = reg_field & 7;
        if let Some(label) = &mem.rip_label {
            self.emit1((reg << 3) | 5); // mod=00, rm=101 rip-relative
            let offset = self.cur_len();
            self.fixups.push(Fixup {
                section: self.section,
                offset,
                label: label.clone(),
                trailing,
            });
            self.emit(&[0, 0, 0, 0]);
            return;
        }
        let base = mem.base.unwrap_or(4); // rsp encoding when no base with SIB
        let need_sib = mem.index.is_some() || (base & 7) == 4;
        let disp = mem.disp;
        let (mod_bits, disp_bytes): (u8, usize) = if mem.base.is_none() {
            (0, 4)
        } else if disp == 0 && (base & 7) != 5 {
            (0, 0)
        } else if (-128..=127).contains(&disp) {
            (1, 1)
        } else {
            (2, 4)
        };
        let rm = if need_sib { 4 } else { base & 7 };
        self.emit1((mod_bits << 6) | (reg << 3) | rm);
        if need_sib {
            let (index, scale) = mem.index.unwrap_or((4, 1));
            let scale_bits = match scale {
                1 => 0,
                2 => 1,
                4 => 2,
                8 => 3,
                _ => 0,
            };
            let base_bits = if mem.base.is_none() { 5 } else { base & 7 };
            self.emit1((scale_bits << 6) | ((index & 7) << 3) | base_bits);
        }
        match disp_bytes {
            1 => self.emit1(disp as i8 as u8),
            4 => self.emit(&(disp as i32).to_le_bytes()),
            _ => {}
        }
    }
    fn modrm_reg(&mut self, reg_field: u8, rm_reg: u8) {
        self.emit1(0xC0 | ((reg_field & 7) << 3) | (rm_reg & 7));
    }

    fn rel32(&mut self, label: &str) {
        let offset = self.cur_len();
        self.fixups.push(Fixup {
            section: self.section,
            offset,
            label: label.to_string(),
            trailing: 0,
        });
        self.emit(&[0, 0, 0, 0]);
    }
}

pub fn assemble(src: &str) -> Result<Assembled, String> {
    let mut asm = Asm {
        text: Vec::new(),
        rodata: Vec::new(),
        bss_size: 0,
        labels: HashMap::new(),
        fixups: Vec::new(),
        section: Section::Text,
    };
    for (lineno, raw) in src.lines().enumerate() {
        let line = strip_comment(raw).trim().to_string();
        if line.is_empty() {
            continue;
        }
        // label definition (possibly followed by instruction)
        let mut rest = line.as_str();
        if let Some(colon) = find_label_colon(rest) {
            let name = rest[..colon].trim().to_string();
            if asm.labels.contains_key(&name) {
                return Err(format!("line {}: duplicate label `{name}`", lineno + 1));
            }
            let offset = asm.cur_len();
            asm.labels.insert(name, (asm.section, offset));
            rest = rest[colon + 1..].trim();
            if rest.is_empty() {
                continue;
            }
        }
        assemble_line(&mut asm, rest).map_err(|e| format!("line {}: {e}  [{rest}]", lineno + 1))?;
    }
    Ok(Assembled {
        text: asm.text,
        rodata: asm.rodata,
        bss_size: asm.bss_size,
        labels: asm.labels,
        fixups: asm.fixups,
    })
}

fn strip_comment(line: &str) -> &str {
    // '#' starts a comment unless inside a string
    let mut in_str = false;
    let mut prev = '\0';
    for (i, c) in line.char_indices() {
        if c == '"' && prev != '\\' {
            in_str = !in_str;
        }
        if c == '#' && !in_str {
            return &line[..i];
        }
        prev = c;
    }
    line
}

fn find_label_colon(line: &str) -> Option<usize> {
    // label: at start, identifier chars then ':'
    let mut chars = line.char_indices();
    for (i, c) in &mut chars {
        if c == ':' {
            if i == 0 {
                return None;
            }
            let name = &line[..i];
            if name
                .chars()
                .all(|c| c.is_alphanumeric() || c == '_' || c == '.')
            {
                return Some(i);
            }
            return None;
        }
        if !(c.is_alphanumeric() || c == '_' || c == '.') {
            return None;
        }
    }
    None
}

fn split_operands(s: &str) -> Vec<String> {
    let mut out = Vec::new();
    let mut depth = 0i32;
    let mut cur = String::new();
    let mut in_str = false;
    for c in s.chars() {
        match c {
            '"' => in_str = !in_str,
            '[' if !in_str => depth += 1,
            ']' if !in_str => depth -= 1,
            ',' if depth == 0 && !in_str => {
                out.push(cur.trim().to_string());
                cur = String::new();
                continue;
            }
            _ => {}
        }
        cur.push(c);
    }
    if !cur.trim().is_empty() {
        out.push(cur.trim().to_string());
    }
    out
}

fn assemble_line(asm: &mut Asm, line: &str) -> Result<(), String> {
    // `lock` prefix (atomic inc/dec for the call-depth guard)
    // and `rep`/`repe`/`repne` prefixes (the self-host
    // compiler's runtime copies with `rep movsb`; closure36-e
    // assembling self-host output exposed the gap).
    let line = match line.strip_prefix("lock ") {
        Some(rest) => {
            asm.emit1(0xF0);
            rest.trim_start()
        }
        None => line,
    };
    let line = if let Some(rest) = line
        .strip_prefix("rep ")
        .or_else(|| line.strip_prefix("repe "))
    {
        asm.emit1(0xF3);
        rest.trim_start()
    } else if let Some(rest) = line
        .strip_prefix("repne ")
        .or_else(|| line.strip_prefix("repnz "))
    {
        asm.emit1(0xF2);
        rest.trim_start()
    } else {
        line
    };
    let (mnemonic, operand_str) = match line.split_once(|c: char| c.is_whitespace()) {
        Some((m, rest)) => (m, rest.trim()),
        None => (line, ""),
    };
    match mnemonic {
        ".intel_syntax" | ".globl" | ".global" => return Ok(()),
        ".text" => {
            asm.section = Section::Text;
            return Ok(());
        }
        ".section" => {
            asm.section = if operand_str.contains(".rodata") {
                Section::Rodata
            } else if operand_str.contains(".bss") {
                Section::Bss
            } else {
                Section::Text
            };
            return Ok(());
        }
        ".byte" => {
            for part in split_operands(operand_str) {
                let n = parse_imm(&part).ok_or_else(|| format!("bad .byte `{part}`"))?;
                asm.emit1(n as u8);
            }
            return Ok(());
        }
        ".asciz" | ".string" => {
            let s = parse_string_literal(operand_str)?;
            asm.emit(s.as_bytes());
            asm.emit1(0);
            return Ok(());
        }
        ".ascii" => {
            let s = parse_string_literal(operand_str)?;
            asm.emit(s.as_bytes());
            return Ok(());
        }
        ".quad" | ".long" | ".word" => {
            // Immediate data (self-host runtime string headers
            // are `.quad <len>`); label operands would need an
            // absolute-64 fixup this assembler does not have.
            let width = match mnemonic {
                ".quad" => 8,
                ".long" => 4,
                _ => 2,
            };
            for part in split_operands(operand_str) {
                let n = parse_imm(&part).ok_or_else(|| format!("bad {mnemonic} `{part}`"))?;
                asm.emit(&n.to_le_bytes()[..width]);
            }
            return Ok(());
        }
        ".zero" | ".space" | ".skip" => {
            let n = parse_imm(operand_str).ok_or("bad .zero")? as usize;
            for _ in 0..n {
                asm.emit1(0);
            }
            return Ok(());
        }
        ".align" => {
            let n = parse_imm(operand_str).unwrap_or(1) as usize;
            while !asm.cur_len().is_multiple_of(n) {
                asm.emit1(0);
            }
            return Ok(());
        }
        _ => {}
    }

    let ops: Vec<Operand> = split_operands(operand_str)
        .iter()
        .map(|s| parse_operand(s))
        .collect::<Result<_, _>>()?;

    encode(asm, mnemonic, &ops)
}

fn parse_string_literal(s: &str) -> Result<String, String> {
    let s = s.trim();
    if !s.starts_with('"') || !s.ends_with('"') || s.len() < 2 {
        return Err(format!("bad string literal `{s}`"));
    }
    let inner = &s[1..s.len() - 1];
    let mut out = String::new();
    let mut chars = inner.chars();
    while let Some(c) = chars.next() {
        if c == '\\' {
            match chars.next() {
                Some('n') => out.push('\n'),
                Some('t') => out.push('\t'),
                Some('r') => out.push('\r'),
                Some('0') => out.push('\0'),
                Some('\\') => out.push('\\'),
                Some('"') => out.push('"'),
                Some(other) => return Err(format!("bad escape \\{other}")),
                None => return Err("trailing backslash".into()),
            }
        } else {
            out.push(c);
        }
    }
    Ok(out)
}

fn encode(asm: &mut Asm, mnemonic: &str, ops: &[Operand]) -> Result<(), String> {
    match mnemonic {
        "ret" => asm.emit1(0xC3),
        "leave" => asm.emit1(0xC9),
        "syscall" => asm.emit(&[0x0F, 0x05]),
        "cqo" => asm.emit(&[0x48, 0x99]),
        // String operations (no operands in Intel syntax as
        // emitted by the self-host runtime).
        "movsb" if ops.is_empty() => asm.emit1(0xA4),
        "movsw" if ops.is_empty() => asm.emit(&[0x66, 0xA5]),
        "movsd" if ops.is_empty() => asm.emit1(0xA5),
        "movsq" if ops.is_empty() => asm.emit(&[0x48, 0xA5]),
        "stosb" if ops.is_empty() => asm.emit1(0xAA),
        "stosq" if ops.is_empty() => asm.emit(&[0x48, 0xAB]),
        "lodsb" if ops.is_empty() => asm.emit1(0xAC),
        "cmpsb" if ops.is_empty() => asm.emit1(0xA6),
        "scasb" if ops.is_empty() => asm.emit1(0xAE),
        "cld" if ops.is_empty() => asm.emit1(0xFC),
        "std" if ops.is_empty() => asm.emit1(0xFD),
        "push" => match &ops[0] {
            Operand::Reg(code, _) => {
                if *code >= 8 {
                    asm.emit1(0x41);
                }
                asm.emit1(0x50 + (code & 7));
            }
            Operand::Mem(mem) => {
                let x = mem.index.map(|(c, _)| c).unwrap_or(0);
                let b = mem.base.unwrap_or(0);
                asm.rex(false, 0, x, b);
                asm.emit1(0xFF);
                asm.modrm_mem(6, mem);
            }
            Operand::Imm(n) => {
                if (-128..=127).contains(n) {
                    asm.emit(&[0x6A, *n as i8 as u8]);
                } else {
                    asm.emit1(0x68);
                    asm.emit(&(*n as i32).to_le_bytes());
                }
            }
            _ => return Err("unsupported push".into()),
        },
        "pop" => match &ops[0] {
            Operand::Reg(code, _) => {
                if *code >= 8 {
                    asm.emit1(0x41);
                }
                asm.emit1(0x58 + (code & 7));
            }
            Operand::Mem(mem) => {
                let x = mem.index.map(|(c, _)| c).unwrap_or(0);
                let b = mem.base.unwrap_or(0);
                asm.rex(false, 0, x, b);
                asm.emit1(0x8F);
                asm.modrm_mem(0, mem);
            }
            _ => return Err("unsupported pop".into()),
        },
        "call" => match &ops[0] {
            Operand::Label(l) => {
                asm.emit1(0xE8);
                asm.rel32(l);
            }
            Operand::Reg(code, _) => {
                if *code >= 8 {
                    asm.emit1(0x41);
                }
                asm.emit1(0xFF);
                asm.emit1(0xD0 + (code & 7));
            }
            Operand::Mem(mem) => {
                let x = mem.index.map(|(c, _)| c).unwrap_or(0);
                let b = mem.base.unwrap_or(0);
                asm.rex(false, 0, x, b);
                asm.emit1(0xFF);
                asm.modrm_mem(2, mem);
            }
            _ => return Err("unsupported call".into()),
        },
        "jmp" => match &ops[0] {
            Operand::Label(l) => {
                asm.emit1(0xE9);
                asm.rel32(l);
            }
            Operand::Reg(code, _) => {
                if *code >= 8 {
                    asm.emit1(0x41);
                }
                asm.emit1(0xFF);
                asm.emit1(0xE0 + (code & 7));
            }
            Operand::Mem(mem) => {
                let x = mem.index.map(|(c, _)| c).unwrap_or(0);
                let b = mem.base.unwrap_or(0);
                asm.rex(false, 0, x, b);
                asm.emit1(0xFF);
                asm.modrm_mem(4, mem);
            }
            _ => return Err("unsupported jmp".into()),
        },
        _ if mnemonic.starts_with('j') => {
            let cc = match mnemonic {
                "je" | "jz" => 0x84,
                "jne" | "jnz" => 0x85,
                "jl" => 0x8C,
                "jle" => 0x8E,
                "jg" => 0x8F,
                "jge" => 0x8D,
                "jb" => 0x82,
                "jbe" => 0x86,
                "ja" => 0x87,
                "jae" => 0x83,
                "jo" => 0x80,
                "jno" => 0x81,
                "js" => 0x88,
                "jns" => 0x89,
                "jp" => 0x8A,
                "jnp" => 0x8B,
                _ => return Err(format!("unknown jump `{mnemonic}`")),
            };
            match &ops[0] {
                Operand::Label(l) => {
                    asm.emit(&[0x0F, cc]);
                    asm.rel32(l);
                }
                _ => return Err("jump needs label".into()),
            }
        }
        _ if mnemonic.starts_with("set") => {
            let cc = match mnemonic {
                "sete" | "setz" => 0x94,
                "setne" | "setnz" => 0x95,
                "setl" => 0x9C,
                "setle" => 0x9E,
                "setg" => 0x9F,
                "setge" => 0x9D,
                "setb" => 0x92,
                "setbe" => 0x96,
                "seta" => 0x97,
                "setae" => 0x93,
                "setp" => 0x9A,
                "setnp" => 0x9B,
                "seto" => 0x90,
                "setno" => 0x91,
                "sets" => 0x98,
                "setns" => 0x99,
                _ => return Err(format!("unknown setcc `{mnemonic}`")),
            };
            match &ops[0] {
                Operand::Reg(code, 1) => {
                    asm.emit(&[0x0F, cc]);
                    asm.modrm_reg(0, *code);
                }
                _ => return Err("setcc needs byte register".into()),
            }
        }
        "pause" => asm.emit(&[0xF3, 0x90]),
        // xchg reg, mem / mem, reg (implicitly locked on x86)
        "xchg" => {
            let (reg, mem) = match (&ops[0], &ops[1]) {
                (Operand::Reg(code, size), Operand::Mem(mem)) => ((*code, *size), mem),
                (Operand::Mem(mem), Operand::Reg(code, size)) => ((*code, *size), mem),
                _ => return Err("unsupported xchg".into()),
            };
            let x = mem.index.map(|(c, _)| c).unwrap_or(0);
            let b = mem.base.unwrap_or(0);
            asm.rex(reg.1 == 8, reg.0, x, b);
            asm.emit1(if reg.1 == 1 { 0x86 } else { 0x87 });
            asm.modrm_mem(reg.0, mem);
        }
        // cmpxchg mem, reg (use with `lock` prefix for atomics)
        "cmpxchg" => match (&ops[0], &ops[1]) {
            (Operand::Mem(mem), Operand::Reg(code, size)) => {
                let x = mem.index.map(|(c, _)| c).unwrap_or(0);
                let b = mem.base.unwrap_or(0);
                asm.rex(*size == 8, *code, x, b);
                asm.emit(&[0x0F, if *size == 1 { 0xB0 } else { 0xB1 }]);
                asm.modrm_mem(*code, mem);
            }
            _ => return Err("unsupported cmpxchg".into()),
        },
        "mov" => encode_mov(asm, &ops[0], &ops[1])?,
        "movzx" => match (&ops[0], &ops[1]) {
            (Operand::Reg(dst, _), Operand::Reg(src, 1)) => {
                asm.rex(false, *dst, 0, *src);
                asm.emit(&[0x0F, 0xB6]);
                asm.modrm_reg(*dst, *src);
            }
            (Operand::Reg(dst, _), Operand::Mem(mem)) => {
                let x = mem.index.map(|(c, _)| c).unwrap_or(0);
                let b = mem.base.unwrap_or(0);
                asm.rex(false, *dst, x, b);
                asm.emit(&[0x0F, 0xB6]);
                asm.modrm_mem(*dst, mem);
            }
            _ => return Err("unsupported movzx".into()),
        },
        "movsd" | "movss" => {
            let prefix = if mnemonic == "movsd" { 0xF2 } else { 0xF3 };
            match (&ops[0], &ops[1]) {
                (Operand::Xmm(dst), Operand::Mem(mem)) => {
                    asm.emit(&[prefix, 0x0F, 0x10]);
                    asm.modrm_mem(*dst, mem);
                }
                (Operand::Mem(mem), Operand::Xmm(src)) => {
                    asm.emit(&[prefix, 0x0F, 0x11]);
                    asm.modrm_mem(*src, mem);
                }
                (Operand::Xmm(dst), Operand::Xmm(src)) => {
                    asm.emit(&[prefix, 0x0F, 0x10]);
                    asm.modrm_reg(*dst, *src);
                }
                _ => return Err(format!("unsupported {mnemonic}")),
            }
        }
        // Packed SIMD (optimizer vectorisation runtime):
        // movdqu/movupd xmm, [mem] and [mem], xmm; paddq/psubq
        // and addpd/subpd/mulpd xmm, xmm. Low xmm registers
        // only (no REX.R), which is all the runtime uses.
        "movdqu" | "movupd" => {
            let prefix = if mnemonic == "movdqu" { 0xF3 } else { 0x66 };
            match (&ops[0], &ops[1]) {
                (Operand::Xmm(dst), Operand::Mem(mem)) => {
                    asm.emit(&[prefix, 0x0F, 0x6F]);
                    asm.modrm_mem(*dst, mem);
                }
                (Operand::Mem(mem), Operand::Xmm(src)) => {
                    asm.emit(&[prefix, 0x0F, 0x7F]);
                    asm.modrm_mem(*src, mem);
                }
                _ => return Err(format!("unsupported {mnemonic}")),
            }
        }
        "paddq" | "psubq" | "addpd" | "subpd" | "mulpd" => match (&ops[0], &ops[1]) {
            (Operand::Xmm(dst), Operand::Xmm(src)) => {
                let op = match mnemonic {
                    "paddq" => 0xD4,
                    "psubq" => 0xFB,
                    "addpd" => 0x58,
                    "subpd" => 0x5C,
                    _ => 0x59,
                };
                asm.emit(&[0x66, 0x0F, op]);
                asm.modrm_reg(*dst, *src);
            }
            _ => return Err(format!("unsupported {mnemonic}")),
        },
        "movd" => match (&ops[0], &ops[1]) {
            // movd xmm, reg32 / reg32, xmm (66 0F 6E/7E, no REX.W)
            (Operand::Xmm(dst), Operand::Reg(src, 4)) => {
                asm.emit(&[0x66, 0x0F, 0x6E]);
                asm.modrm_reg(*dst, *src);
            }
            (Operand::Reg(dst, 4), Operand::Xmm(src)) => {
                asm.emit(&[0x66, 0x0F, 0x7E]);
                asm.modrm_reg(*src, *dst);
            }
            _ => return Err("unsupported movd".into()),
        },
        "movq" => match (&ops[0], &ops[1]) {
            (Operand::Xmm(dst), Operand::Reg(src, _)) => {
                asm.emit1(0x66);
                asm.rex(true, *dst, 0, *src);
                asm.emit(&[0x0F, 0x6E]);
                asm.modrm_reg(*dst, *src);
            }
            (Operand::Reg(dst, _), Operand::Xmm(src)) => {
                asm.emit1(0x66);
                asm.rex(true, *src, 0, *dst);
                asm.emit(&[0x0F, 0x7E]);
                asm.modrm_reg(*src, *dst);
            }
            _ => return Err("unsupported movq".into()),
        },
        "addsd" | "subsd" | "mulsd" | "divsd" | "addss" | "subss" | "mulss" | "divss" => {
            match (&ops[0], &ops[1]) {
                (Operand::Xmm(dst), Operand::Xmm(src)) => {
                    let op = match mnemonic {
                        "addsd" | "addss" => 0x58,
                        "subsd" | "subss" => 0x5C,
                        "mulsd" | "mulss" => 0x59,
                        _ => 0x5E,
                    };
                    let prefix = if mnemonic.ends_with("sd") { 0xF2 } else { 0xF3 };
                    asm.emit(&[prefix, 0x0F, op]);
                    asm.modrm_reg(*dst, *src);
                }
                _ => return Err(format!("unsupported {mnemonic}")),
            }
        }
        "comisd" | "comiss" | "ucomisd" | "ucomiss" => match (&ops[0], &ops[1]) {
            (Operand::Xmm(dst), Operand::Xmm(src)) => {
                let op = if mnemonic.starts_with('u') {
                    0x2E
                } else {
                    0x2F
                };
                if mnemonic.ends_with("sd") {
                    asm.emit(&[0x66, 0x0F, op]);
                } else {
                    asm.emit(&[0x0F, op]);
                }
                asm.modrm_reg(*dst, *src);
            }
            _ => return Err(format!("unsupported {mnemonic}")),
        },
        "xorpd" | "andpd" | "xorps" | "andps" => match (&ops[0], &ops[1]) {
            (Operand::Xmm(dst), Operand::Xmm(src)) => {
                let op = if mnemonic.starts_with("xor") {
                    0x57
                } else {
                    0x54
                };
                if mnemonic.ends_with("pd") {
                    asm.emit(&[0x66, 0x0F, op]);
                } else {
                    asm.emit(&[0x0F, op]);
                }
                asm.modrm_reg(*dst, *src);
            }
            _ => return Err(format!("unsupported {mnemonic}")),
        },
        "cvtss2sd" | "cvtsd2ss" => match (&ops[0], &ops[1]) {
            (Operand::Xmm(dst), Operand::Xmm(src)) => {
                let prefix = if mnemonic == "cvtss2sd" { 0xF3 } else { 0xF2 };
                asm.emit(&[prefix, 0x0F, 0x5A]);
                asm.modrm_reg(*dst, *src);
            }
            _ => return Err(format!("unsupported {mnemonic}")),
        },
        "roundsd" | "roundss" => match (&ops[0], &ops[1], &ops[2]) {
            (Operand::Xmm(dst), Operand::Xmm(src), Operand::Imm(mode)) => {
                if mnemonic == "roundsd" {
                    asm.emit(&[0x66, 0x0F, 0x3A, 0x0B]);
                } else {
                    asm.emit(&[0xF3, 0x0F, 0x3A, 0x0A]);
                }
                asm.modrm_reg(*dst, *src);
                asm.emit1(*mode as u8);
            }
            _ => return Err(format!("unsupported {mnemonic}")),
        },
        "cvtsi2sd" | "cvtsi2ss" => match (&ops[0], &ops[1]) {
            (Operand::Xmm(dst), Operand::Reg(src, _)) => {
                asm.emit(&[if mnemonic == "cvtsi2sd" { 0xF2 } else { 0xF3 }]);
                asm.rex(true, *dst, 0, *src);
                asm.emit(&[0x0F, 0x2A]);
                asm.modrm_reg(*dst, *src);
            }
            _ => return Err(format!("unsupported {mnemonic}")),
        },
        "cvttsd2si" | "cvttss2si" => match (&ops[0], &ops[1]) {
            (Operand::Reg(dst, _), Operand::Xmm(src)) => {
                asm.emit(&[if mnemonic == "cvttsd2si" { 0xF2 } else { 0xF3 }]);
                asm.rex(true, *dst, 0, *src);
                asm.emit(&[0x0F, 0x2C]);
                asm.modrm_reg(*dst, *src);
            }
            _ => return Err(format!("unsupported {mnemonic}")),
        },
        "lea" => match (&ops[0], &ops[1]) {
            (Operand::Reg(dst, _), Operand::Mem(mem)) => {
                let x = mem.index.map(|(c, _)| c).unwrap_or(0);
                let b = mem.base.unwrap_or(0);
                asm.rex(true, *dst, x, b);
                asm.emit1(0x8D);
                asm.modrm_mem(*dst, mem);
            }
            _ => return Err("unsupported lea".into()),
        },
        "add" | "sub" | "cmp" | "and" | "or" | "xor" | "test" => {
            encode_alu(asm, mnemonic, &ops[0], &ops[1])?;
        }
        "imul" if ops.len() == 2 => match (&ops[0], &ops[1]) {
            (Operand::Reg(dst, _), Operand::Reg(src, _)) => {
                asm.rex(true, *dst, 0, *src);
                asm.emit(&[0x0F, 0xAF]);
                asm.modrm_reg(*dst, *src);
            }
            _ => return Err("unsupported imul".into()),
        },
        // Three-operand imul reg, reg, imm (self-host runtime
        // time conversions: `imul rax, rax, 1000`).
        "imul" if ops.len() == 3 => match (&ops[0], &ops[1], &ops[2]) {
            (Operand::Reg(dst, _), Operand::Reg(src, _), Operand::Imm(n)) => {
                asm.rex(true, *dst, 0, *src);
                asm.emit1(0x69);
                asm.modrm_reg(*dst, *src);
                asm.emit(&(*n as i32).to_le_bytes());
            }
            _ => return Err("unsupported imul".into()),
        },
        "idiv" | "div" | "mul" | "neg" | "not" | "inc" | "dec" => {
            let ext = match mnemonic {
                "idiv" => 7,
                "div" => 6,
                "mul" => 4,
                "neg" => 3,
                "not" => 2,
                "inc" => 0,
                _ => 1,
            };
            match &ops[0] {
                Operand::Reg(code, _) => {
                    asm.rex(true, 0, 0, *code);
                    asm.emit1(if matches!(mnemonic, "inc" | "dec") {
                        0xFF
                    } else {
                        0xF7
                    });
                    asm.modrm_reg(ext, *code);
                }
                Operand::Mem(mem) => {
                    let x = mem.index.map(|(c, _)| c).unwrap_or(0);
                    let b = mem.base.unwrap_or(0);
                    asm.rex(true, 0, x, b);
                    asm.emit1(if matches!(mnemonic, "inc" | "dec") {
                        0xFF
                    } else {
                        0xF7
                    });
                    asm.modrm_mem(ext, mem);
                }
                _ => return Err(format!("unsupported {mnemonic}")),
            }
        }
        "shl" | "shr" | "sar" => match (&ops[0], &ops[1]) {
            (Operand::Reg(code, _), Operand::Reg(1, 1)) => {
                // shift by cl
                asm.rex(true, 0, 0, *code);
                asm.emit1(0xD3);
                asm.modrm_reg(
                    match mnemonic {
                        "shl" => 4,
                        "shr" => 5,
                        _ => 7,
                    },
                    *code,
                );
            }
            (Operand::Reg(code, _), Operand::Imm(n)) => {
                asm.rex(true, 0, 0, *code);
                if *n == 1 {
                    asm.emit1(0xD1);
                    asm.modrm_reg(
                        match mnemonic {
                            "shl" => 4,
                            "shr" => 5,
                            _ => 7,
                        },
                        *code,
                    );
                } else {
                    asm.emit1(0xC1);
                    asm.modrm_reg(
                        match mnemonic {
                            "shl" => 4,
                            "shr" => 5,
                            _ => 7,
                        },
                        *code,
                    );
                    asm.emit1(*n as u8);
                }
            }
            _ => return Err(format!("unsupported {mnemonic}")),
        },
        _ => return Err(format!("unknown instruction `{mnemonic}`")),
    }
    Ok(())
}

fn encode_mov(asm: &mut Asm, dst: &Operand, src: &Operand) -> Result<(), String> {
    match (dst, src) {
        (Operand::Reg(d, dsize), Operand::Imm(n)) => {
            if *dsize == 4 {
                if *d >= 8 {
                    asm.emit1(0x41);
                }
                asm.emit1(0xB8 + (d & 7));
                asm.emit(&(*n as i32).to_le_bytes());
            } else {
                asm.rex(true, 0, 0, *d);
                asm.emit1(0xB8 + (d & 7));
                asm.emit(&n.to_le_bytes());
            }
            Ok(())
        }
        (Operand::Reg(d, dsize), Operand::Reg(s, _)) => {
            asm.rex(*dsize == 8, *d, 0, *s);
            asm.emit1(if *dsize == 1 { 0x8A } else { 0x8B });
            asm.modrm_reg(*d, *s);
            Ok(())
        }
        (Operand::Reg(d, dsize), Operand::Mem(mem)) => {
            let x = mem.index.map(|(c, _)| c).unwrap_or(0);
            let b = mem.base.unwrap_or(0);
            asm.rex(*dsize == 8, *d, x, b);
            asm.emit1(if *dsize == 1 { 0x8A } else { 0x8B });
            asm.modrm_mem(*d, mem);
            Ok(())
        }
        (Operand::Mem(mem), Operand::Reg(s, ssize)) => {
            let x = mem.index.map(|(c, _)| c).unwrap_or(0);
            let b = mem.base.unwrap_or(0);
            asm.rex(*ssize == 8, *s, x, b);
            asm.emit1(if *ssize == 1 { 0x88 } else { 0x89 });
            asm.modrm_mem(*s, mem);
            Ok(())
        }
        (Operand::Mem(mem), Operand::Imm(n)) => {
            let x = mem.index.map(|(c, _)| c).unwrap_or(0);
            let b = mem.base.unwrap_or(0);
            if mem.size == 1 {
                asm.rex(false, 0, x, b);
                asm.emit1(0xC6);
                asm.modrm_mem_trailing(0, mem, 1);
                asm.emit1(*n as u8);
            } else {
                // dword ptr is a 4-byte store (no REX.W);
                // qword/unsized is 8 bytes. Encoding dword
                // as qword overwrote the following field
                // (closure34-a named this mis-encode).
                asm.rex(mem.size != 4, 0, x, b);
                asm.emit1(0xC7);
                asm.modrm_mem_trailing(0, mem, 4);
                asm.emit(&(*n as i32).to_le_bytes());
            }
            Ok(())
        }
        _ => Err("unsupported mov".into()),
    }
}

fn encode_alu(asm: &mut Asm, mnemonic: &str, dst: &Operand, src: &Operand) -> Result<(), String> {
    let ext = match mnemonic {
        "add" => 0,
        "or" => 1,
        "and" => 4,
        "sub" => 5,
        "xor" => 6,
        "cmp" => 7,
        _ => 0, // test handled separately
    };
    match (dst, src) {
        (Operand::Reg(d, dsize), Operand::Reg(s, _)) => {
            asm.rex(*dsize == 8, *s, 0, *d);
            let op = if mnemonic == "test" {
                0x85
            } else if *dsize == 1 {
                0x38 + ext * 8
            } else {
                0x39 + ext * 8 - 8 // add=01? computed below instead
            };
            let op = if mnemonic == "test" {
                0x85
            } else {
                match (mnemonic, *dsize) {
                    ("add", 1) => 0x00,
                    ("add", _) => 0x01,
                    ("or", 1) => 0x08,
                    ("or", _) => 0x09,
                    ("and", 1) => 0x20,
                    ("and", _) => 0x21,
                    ("sub", 1) => 0x28,
                    ("sub", _) => 0x29,
                    ("xor", 1) => 0x30,
                    ("xor", _) => 0x31,
                    ("cmp", 1) => 0x38,
                    ("cmp", _) => 0x39,
                    _ => op,
                }
            };
            asm.emit1(op);
            asm.modrm_reg(*s, *d);
            Ok(())
        }
        (Operand::Reg(d, dsize), Operand::Imm(n)) => {
            if mnemonic == "test" {
                asm.rex(*dsize == 8, 0, 0, *d);
                asm.emit1(0xF7);
                asm.modrm_reg(0, *d);
                asm.emit(&(*n as i32).to_le_bytes());
                return Ok(());
            }
            asm.rex(*dsize == 8, 0, 0, *d);
            if (-128..=127).contains(n) && *dsize == 8 {
                asm.emit1(0x83);
                asm.modrm_reg(ext, *d);
                asm.emit1(*n as i8 as u8);
            } else {
                asm.emit1(if *dsize == 1 { 0x80 } else { 0x81 });
                asm.modrm_reg(ext, *d);
                if *dsize == 1 {
                    asm.emit1(*n as u8);
                } else {
                    asm.emit(&(*n as i32).to_le_bytes());
                }
            }
            Ok(())
        }
        (Operand::Reg(d, dsize), Operand::Mem(mem)) => {
            if mnemonic == "test" {
                return Err("unsupported test reg, mem".into());
            }
            let x = mem.index.map(|(c, _)| c).unwrap_or(0);
            let b = mem.base.unwrap_or(0);
            asm.rex(*dsize == 8, *d, x, b);
            let op = match (mnemonic, *dsize) {
                ("add", 1) => 0x02,
                ("add", _) => 0x03,
                ("or", 1) => 0x0A,
                ("or", _) => 0x0B,
                ("and", 1) => 0x22,
                ("and", _) => 0x23,
                ("sub", 1) => 0x2A,
                ("sub", _) => 0x2B,
                ("xor", 1) => 0x32,
                ("xor", _) => 0x33,
                ("cmp", 1) => 0x3A,
                ("cmp", _) => 0x3B,
                _ => return Err(format!("unsupported {mnemonic} reg, mem")),
            };
            asm.emit1(op);
            asm.modrm_mem(*d, mem);
            Ok(())
        }
        (Operand::Mem(mem), Operand::Reg(s, ssize)) => {
            let x = mem.index.map(|(c, _)| c).unwrap_or(0);
            let b = mem.base.unwrap_or(0);
            asm.rex(*ssize == 8, *s, x, b);
            let op = if mnemonic == "test" {
                0x85
            } else {
                match (mnemonic, *ssize) {
                    ("add", 1) => 0x00,
                    ("add", _) => 0x01,
                    ("or", 1) => 0x08,
                    ("or", _) => 0x09,
                    ("and", 1) => 0x20,
                    ("and", _) => 0x21,
                    ("sub", 1) => 0x28,
                    ("sub", _) => 0x29,
                    ("xor", 1) => 0x30,
                    ("xor", _) => 0x31,
                    ("cmp", 1) => 0x38,
                    ("cmp", _) => 0x39,
                    _ => return Err(format!("unsupported {mnemonic} mem, reg")),
                }
            };
            asm.emit1(op);
            asm.modrm_mem(*s, mem);
            Ok(())
        }
        (Operand::Mem(mem), Operand::Imm(n)) => {
            if mnemonic == "test" {
                return Err("unsupported test mem, imm".into());
            }
            let x = mem.index.map(|(c, _)| c).unwrap_or(0);
            let b = mem.base.unwrap_or(0);
            let size = if mem.size == 0 { 8 } else { mem.size };
            asm.rex(size == 8, 0, x, b);
            if (-128..=127).contains(n) && size == 8 {
                asm.emit1(0x83);
                asm.modrm_mem_trailing(ext, mem, 1);
                asm.emit1(*n as i8 as u8);
            } else {
                asm.emit1(if size == 1 { 0x80 } else { 0x81 });
                asm.modrm_mem_trailing(ext, mem, if size == 1 { 1 } else { 4 });
                if size == 1 {
                    asm.emit1(*n as u8);
                } else {
                    asm.emit(&(*n as i32).to_le_bytes());
                }
            }
            Ok(())
        }
        _ => Err(format!("unsupported {mnemonic} operands")),
    }
}

/// Link assembled sections into a static ELF64 executable.
/// Layout: ELF+program headers, .text+.rodata (R-X), .bss (RW).
pub fn link_elf(asm: &Assembled, entry_label: &str) -> Result<Vec<u8>, String> {
    link_elf_opts(asm, entry_label, false, &[])
}

/// One function's source location for DWARF emission.
#[derive(Clone, Debug)]
pub struct DebugFn {
    pub symbol: String,
    pub name: String,
    pub file: String,
    pub line: u32,
}

fn uleb(out: &mut Vec<u8>, mut v: u64) {
    loop {
        let b = (v & 0x7f) as u8;
        v >>= 7;
        if v == 0 {
            out.push(b);
            return;
        }
        out.push(b | 0x80);
    }
}

fn sleb(out: &mut Vec<u8>, mut v: i64) {
    loop {
        let b = (v & 0x7f) as u8;
        v >>= 7;
        if (v == 0 && b & 0x40 == 0) || (v == -1 && b & 0x40 != 0) {
            out.push(b);
            return;
        }
        out.push(b | 0x80);
    }
}

/// DWARF4 `.debug_abbrev` / `.debug_info` / `.debug_line` for
/// the given functions (matched to symbols for addresses):
/// one compile unit, one subprogram DIE per function with
/// decl file/line and low/high pc, and a line program with
/// one row per function start. Function-level granularity —
/// YIR carries no per-instruction line table yet, and this
/// does not pretend otherwise (docs/closure-compiler.md).
fn dwarf_sections(
    debug: &[DebugFn],
    symbols: &[(String, u64, u64)],
    text_addr: u64,
    text_len: usize,
) -> (Vec<u8>, Vec<u8>, Vec<u8>) {
    // Resolve + sort by address; dedup files (1-based).
    let mut fns: Vec<(&DebugFn, u64, u64)> = Vec::new();
    for d in debug {
        if let Some((_, addr, size)) = symbols.iter().find(|(n, _, _)| *n == d.symbol) {
            fns.push((d, *addr, *size));
        }
    }
    fns.sort_by_key(|(_, a, _)| *a);
    let mut files: Vec<String> = Vec::new();
    for (d, _, _) in &fns {
        if !files.contains(&d.file) {
            files.push(d.file.clone());
        }
    }
    let file_idx = |f: &str| files.iter().position(|x| x == f).unwrap() as u64 + 1;

    // .debug_abbrev: code 1 = compile unit, code 2 = subprogram.
    let mut abbrev = Vec::new();
    let abbrev_entry =
        |out: &mut Vec<u8>, code: u64, tag: u64, children: u8, attrs: &[(u64, u64)]| {
            uleb(out, code);
            uleb(out, tag);
            out.push(children);
            for (a, f) in attrs {
                uleb(out, *a);
                uleb(out, *f);
            }
            out.push(0);
            out.push(0);
        };
    // DW_TAG_compile_unit, DW_AT_producer/name/comp_dir string,
    // language data2, low/high pc addr, stmt_list sec_offset.
    abbrev_entry(
        &mut abbrev,
        1,
        0x11,
        1,
        &[
            (0x25, 0x08),
            (0x13, 0x05),
            (0x03, 0x08),
            (0x1b, 0x08),
            (0x11, 0x01),
            (0x12, 0x01),
            (0x10, 0x17),
        ],
    );
    // DW_TAG_subprogram: name, decl_file data1, decl_line
    // udata, low/high pc addr.
    abbrev_entry(
        &mut abbrev,
        2,
        0x2e,
        0,
        &[
            (0x03, 0x08),
            (0x3a, 0x0b),
            (0x3b, 0x0f),
            (0x11, 0x01),
            (0x12, 0x01),
        ],
    );
    abbrev.push(0);

    // .debug_info
    let mut info_body = Vec::new();
    info_body.extend_from_slice(&4u16.to_le_bytes()); // version
    info_body.extend_from_slice(&0u32.to_le_bytes()); // abbrev offset
    info_body.push(8); // address size
    uleb(&mut info_body, 1);
    info_body.extend_from_slice(b"yevc 0.1.0\0");
    info_body.extend_from_slice(&0x8001u16.to_le_bytes()); // DW_LANG_lo_user: YEV
    let cu_name = files.first().cloned().unwrap_or_else(|| "yev".into());
    info_body.extend_from_slice(cu_name.as_bytes());
    info_body.push(0);
    info_body.extend_from_slice(b".\0"); // comp_dir: relative, reproducible
    info_body.extend_from_slice(&text_addr.to_le_bytes());
    info_body.extend_from_slice(&(text_addr + text_len as u64).to_le_bytes());
    info_body.extend_from_slice(&0u32.to_le_bytes()); // stmt_list
    for (d, addr, size) in &fns {
        uleb(&mut info_body, 2);
        info_body.extend_from_slice(d.name.as_bytes());
        info_body.push(0);
        info_body.push(file_idx(&d.file) as u8);
        uleb(&mut info_body, d.line.max(1) as u64);
        info_body.extend_from_slice(&addr.to_le_bytes());
        info_body.extend_from_slice(&(addr + size).to_le_bytes());
    }
    info_body.push(0); // end of CU children
    let mut info = Vec::new();
    info.extend_from_slice(&(info_body.len() as u32).to_le_bytes());
    info.extend_from_slice(&info_body);

    // .debug_line
    // minimum_instruction_length, maximum_operations_per_
    // instruction, default_is_stmt, line_base, line_range,
    // opcode_base
    let mut header = vec![1, 1, 1, (-5i8) as u8, 14, 13];
    header.extend_from_slice(&[0, 1, 1, 1, 1, 0, 0, 0, 1, 0, 0, 1]);
    header.push(0); // no include directories
    for f in &files {
        header.extend_from_slice(f.as_bytes());
        header.push(0);
        uleb(&mut header, 0); // dir index
        uleb(&mut header, 0); // mtime (zero: reproducible)
        uleb(&mut header, 0); // size
    }
    header.push(0);
    let mut program = Vec::new();
    let mut cur_line: i64 = 1;
    for (d, addr, _) in &fns {
        // DW_LNE_set_address
        program.push(0);
        uleb(&mut program, 9);
        program.push(2);
        program.extend_from_slice(&addr.to_le_bytes());
        // DW_LNS_set_file
        program.push(4);
        uleb(&mut program, file_idx(&d.file));
        // DW_LNS_advance_line + DW_LNS_copy
        let target = d.line.max(1) as i64;
        program.push(3);
        sleb(&mut program, target - cur_line);
        cur_line = target;
        program.push(1);
    }
    // End sequence at text end.
    program.push(0);
    uleb(&mut program, 9);
    program.push(2);
    program.extend_from_slice(&(text_addr + text_len as u64).to_le_bytes());
    program.push(0);
    uleb(&mut program, 1);
    program.push(1); // DW_LNE_end_sequence
    let mut line = Vec::new();
    let unit_len = 2 + 4 + header.len() + program.len();
    line.extend_from_slice(&(unit_len as u32).to_le_bytes());
    line.extend_from_slice(&4u16.to_le_bytes());
    line.extend_from_slice(&(header.len() as u32).to_le_bytes());
    line.extend_from_slice(&header);
    line.extend_from_slice(&program);
    (abbrev, info, line)
}

/// `link_elf` with release stripping (no symtab/strtab) and
/// optional DWARF debug sections (debug/profile modes).
pub fn link_elf_opts(
    asm: &Assembled,
    entry_label: &str,
    strip: bool,
    debug: &[DebugFn],
) -> Result<Vec<u8>, String> {
    const BASE: u64 = 0x400000;
    const HEADER_SIZE: usize = 64 + 56 * 2;
    let text_addr = BASE + HEADER_SIZE as u64;
    let rodata_addr = text_addr + asm.text.len() as u64;
    let bss_file_offset = HEADER_SIZE + asm.text.len() + asm.rodata.len();
    // align bss to page boundary in virtual space
    let bss_addr = (BASE + bss_file_offset as u64 + 0xFFF) & !0xFFF;
    let bss_offset_in_file = (bss_addr - BASE) as usize;

    let label_addr = |name: &str| -> Result<u64, String> {
        let (section, offset) = asm
            .labels
            .get(name)
            .ok_or_else(|| format!("undefined label `{name}`"))?;
        Ok(match section {
            Section::Text => text_addr + *offset as u64,
            Section::Rodata => rodata_addr + *offset as u64,
            Section::Bss => bss_addr + *offset as u64,
        })
    };
    let entry = label_addr(entry_label)?;

    let mut text = asm.text.clone();
    let mut rodata = asm.rodata.clone();
    for fix in &asm.fixups {
        let target = label_addr(&fix.label)?;
        let field_addr = match fix.section {
            Section::Text => text_addr + fix.offset as u64,
            Section::Rodata => rodata_addr + fix.offset as u64,
            Section::Bss => bss_addr + fix.offset as u64,
        };
        let disp = target as i64 - (field_addr as i64 + 4 + fix.trailing as i64);
        let bytes = (disp as i32).to_le_bytes();
        match fix.section {
            Section::Text => text[fix.offset..fix.offset + 4].copy_from_slice(&bytes),
            Section::Rodata => rodata[fix.offset..fix.offset + 4].copy_from_slice(&bytes),
            Section::Bss => return Err("fixup in .bss".into()),
        }
    }

    // ---- symbol table (M4 debugger support) ----
    let is_global = |name: &str| {
        !name.starts_with(".L")
            && !name.starts_with("after_")
            && ![
                "entry",
                "then",
                "else",
                "endif",
                "arm",
                "match_end",
                "while_",
                "for_",
                "if_",
                "logic_",
            ]
            .iter()
            .any(|p| name.starts_with(p))
    };
    let mut symbols: Vec<(String, u64, u64)> = Vec::new(); // name, addr, size
    let mut text_labels: Vec<(usize, String)> = asm
        .labels
        .iter()
        .filter(|(_, (sec, _))| *sec == Section::Text)
        .map(|(n, (_, o))| (*o, n.clone()))
        .collect();
    text_labels.sort();
    for (i, (offset, name)) in text_labels.iter().enumerate() {
        if !is_global(name) {
            continue;
        }
        let end = text_labels
            .get(i + 1)
            .map(|(o, _)| *o)
            .unwrap_or(asm.text.len());
        symbols.push((
            name.clone(),
            text_addr + *offset as u64,
            (end - offset) as u64,
        ));
    }
    symbols.sort_by_key(|(_, addr, _)| *addr);

    let mut strtab: Vec<u8> = vec![0];
    let mut symtab: Vec<u8> = Vec::new();
    symtab.extend_from_slice(&[0u8; 24]); // null symbol
    for (name, addr, size) in &symbols {
        let name_off = strtab.len() as u32;
        strtab.extend_from_slice(name.as_bytes());
        strtab.push(0);
        symtab.extend_from_slice(&name_off.to_le_bytes());
        symtab.push(0x12); // STB_GLOBAL | STT_FUNC
        symtab.push(0); // other
        symtab.extend_from_slice(&1u16.to_le_bytes()); // shndx = .text
        symtab.extend_from_slice(&addr.to_le_bytes());
        symtab.extend_from_slice(&size.to_le_bytes());
    }
    if strip {
        symtab.clear();
        strtab.clear();
    }
    let (dbg_abbrev, dbg_info, dbg_line) = if debug.is_empty() {
        (Vec::new(), Vec::new(), Vec::new())
    } else {
        dwarf_sections(debug, &symbols, text_addr, asm.text.len())
    };
    // Section name table, built in emission order.
    let mut shstrtab: Vec<u8> = vec![0];
    let mut sh_name = |name: &str| -> u32 {
        let off = shstrtab.len() as u32;
        shstrtab.extend_from_slice(name.as_bytes());
        shstrtab.push(0);
        off
    };
    let n_text = sh_name(".text");
    let n_rodata = sh_name(".rodata");
    let n_bss = sh_name(".bss");
    let n_symtab = if strip { 0 } else { sh_name(".symtab") };
    let n_strtab = if strip { 0 } else { sh_name(".strtab") };
    let n_dbg_abbrev = if debug.is_empty() {
        0
    } else {
        sh_name(".debug_abbrev")
    };
    let n_dbg_info = if debug.is_empty() {
        0
    } else {
        sh_name(".debug_info")
    };
    let n_dbg_line = if debug.is_empty() {
        0
    } else {
        sh_name(".debug_line")
    };
    let n_shstrtab = sh_name(".shstrtab");
    // Section indices: 0 null, 1 text, 2 rodata, 3 bss, then
    // symtab/strtab and/or debug sections, shstrtab last.
    let mut idx = 4u16;
    let i_symtab = if strip {
        0
    } else {
        let i = idx;
        idx += 2;
        i
    };
    let i_dbg = if debug.is_empty() {
        0
    } else {
        let i = idx;
        idx += 3;
        i
    };
    let i_shstrtab = idx;
    let shnum = idx + 1;

    let symtab_offset = bss_offset_in_file;
    let strtab_offset = symtab_offset + symtab.len();
    let dbg_abbrev_offset = strtab_offset + strtab.len();
    let dbg_info_offset = dbg_abbrev_offset + dbg_abbrev.len();
    let dbg_line_offset = dbg_info_offset + dbg_info.len();
    let shstrtab_offset = dbg_line_offset + dbg_line.len();
    let shoff = (shstrtab_offset + shstrtab.len() + 7) & !7;

    let mut elf = Vec::new();
    // e_ident
    elf.extend_from_slice(&[0x7F, b'E', b'L', b'F', 2, 1, 1, 0]);
    elf.extend_from_slice(&[0u8; 8]);
    elf.extend_from_slice(&2u16.to_le_bytes()); // ET_EXEC
    elf.extend_from_slice(&0x3Eu16.to_le_bytes()); // x86-64
    elf.extend_from_slice(&1u32.to_le_bytes()); // version
    elf.extend_from_slice(&entry.to_le_bytes());
    elf.extend_from_slice(&64u64.to_le_bytes()); // phoff
    elf.extend_from_slice(&(shoff as u64).to_le_bytes()); // shoff
    elf.extend_from_slice(&0u32.to_le_bytes()); // flags
    elf.extend_from_slice(&64u16.to_le_bytes()); // ehsize
    elf.extend_from_slice(&56u16.to_le_bytes()); // phentsize
    elf.extend_from_slice(&2u16.to_le_bytes()); // phnum
    elf.extend_from_slice(&64u16.to_le_bytes()); // shentsize
    elf.extend_from_slice(&shnum.to_le_bytes()); // shnum
    elf.extend_from_slice(&i_shstrtab.to_le_bytes()); // shstrndx

    // PT_LOAD R-X: headers + text + rodata
    let rx_filesz = (HEADER_SIZE + text.len() + rodata.len()) as u64;
    elf.extend_from_slice(&1u32.to_le_bytes()); // PT_LOAD
    elf.extend_from_slice(&5u32.to_le_bytes()); // R+X
    elf.extend_from_slice(&0u64.to_le_bytes()); // offset
    elf.extend_from_slice(&BASE.to_le_bytes()); // vaddr
    elf.extend_from_slice(&BASE.to_le_bytes()); // paddr
    elf.extend_from_slice(&rx_filesz.to_le_bytes());
    elf.extend_from_slice(&rx_filesz.to_le_bytes());
    elf.extend_from_slice(&0x1000u64.to_le_bytes());

    // PT_LOAD RW: bss
    elf.extend_from_slice(&1u32.to_le_bytes());
    elf.extend_from_slice(&6u32.to_le_bytes()); // R+W
    elf.extend_from_slice(&(bss_offset_in_file as u64).to_le_bytes());
    elf.extend_from_slice(&bss_addr.to_le_bytes());
    elf.extend_from_slice(&bss_addr.to_le_bytes());
    elf.extend_from_slice(&0u64.to_le_bytes()); // filesz
    elf.extend_from_slice(&(asm.bss_size as u64).to_le_bytes()); // memsz
    elf.extend_from_slice(&0x1000u64.to_le_bytes());

    debug_assert_eq!(elf.len(), HEADER_SIZE);
    elf.extend_from_slice(&text);
    elf.extend_from_slice(&rodata);
    while elf.len() < bss_offset_in_file {
        elf.push(0);
    }
    elf.extend_from_slice(&symtab);
    elf.extend_from_slice(&strtab);
    elf.extend_from_slice(&dbg_abbrev);
    elf.extend_from_slice(&dbg_info);
    elf.extend_from_slice(&dbg_line);
    elf.extend_from_slice(&shstrtab);
    while elf.len() < shoff {
        elf.push(0);
    }
    // section headers: null, .text, .rodata, .bss, .symtab, .strtab, .shstrtab
    let section = |elf: &mut Vec<u8>,
                   name: u32,
                   ty: u32,
                   flags: u64,
                   addr: u64,
                   offset: u64,
                   size: u64,
                   link: u32,
                   info: u32,
                   align: u64,
                   entsize: u64| {
        elf.extend_from_slice(&name.to_le_bytes());
        elf.extend_from_slice(&ty.to_le_bytes());
        elf.extend_from_slice(&flags.to_le_bytes());
        elf.extend_from_slice(&addr.to_le_bytes());
        elf.extend_from_slice(&offset.to_le_bytes());
        elf.extend_from_slice(&size.to_le_bytes());
        elf.extend_from_slice(&link.to_le_bytes());
        elf.extend_from_slice(&info.to_le_bytes());
        elf.extend_from_slice(&align.to_le_bytes());
        elf.extend_from_slice(&entsize.to_le_bytes());
    };
    section(&mut elf, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0);
    section(
        &mut elf,
        n_text,
        1,
        0x6,
        text_addr,
        HEADER_SIZE as u64,
        text.len() as u64,
        0,
        0,
        16,
        0,
    );
    section(
        &mut elf,
        n_rodata,
        1,
        0x2,
        rodata_addr,
        (HEADER_SIZE + text.len()) as u64,
        rodata.len() as u64,
        0,
        0,
        1,
        0,
    );
    section(
        &mut elf,
        n_bss,
        8,
        0x3,
        bss_addr,
        bss_offset_in_file as u64,
        asm.bss_size as u64,
        0,
        0,
        8,
        0,
    );
    if !strip {
        section(
            &mut elf,
            n_symtab,
            2,
            0,
            0,
            symtab_offset as u64,
            symtab.len() as u64,
            (i_symtab + 1) as u32,
            1,
            8,
            24,
        );
        section(
            &mut elf,
            n_strtab,
            3,
            0,
            0,
            strtab_offset as u64,
            strtab.len() as u64,
            0,
            0,
            1,
            0,
        );
    }
    if !debug.is_empty() {
        let _ = i_dbg;
        section(
            &mut elf,
            n_dbg_abbrev,
            1,
            0,
            0,
            dbg_abbrev_offset as u64,
            dbg_abbrev.len() as u64,
            0,
            0,
            1,
            0,
        );
        section(
            &mut elf,
            n_dbg_info,
            1,
            0,
            0,
            dbg_info_offset as u64,
            dbg_info.len() as u64,
            0,
            0,
            1,
            0,
        );
        section(
            &mut elf,
            n_dbg_line,
            1,
            0,
            0,
            dbg_line_offset as u64,
            dbg_line.len() as u64,
            0,
            0,
            1,
            0,
        );
    }
    section(
        &mut elf,
        n_shstrtab,
        3,
        0,
        0,
        shstrtab_offset as u64,
        shstrtab.len() as u64,
        0,
        0,
        1,
        0,
    );
    Ok(elf)
}

#[cfg(test)]
#[allow(clippy::items_after_test_module)]
mod tests {
    use super::*;

    #[test]
    fn assembles_and_links_exit42() {
        let src = "
            .text
            .globl _start
        _start:
            mov rax, 60
            mov rdi, 42
            syscall
        ";
        let asm = assemble(src).unwrap();
        let elf = link_elf(&asm, "_start").unwrap();
        assert_eq!(&elf[0..4], b"\x7fELF");
    }

    /// Assemble a snippet, link it, disassemble, and require the
    /// round-trip to reproduce the section bytes with no fallback
    /// bytes (every instruction form here is one `encode` emits).
    fn assert_disasm_roundtrip(src: &str) {
        let asm = assemble(src).unwrap();
        let elf = link_elf(&asm, "_start").unwrap();
        let dis = verify_disasm_roundtrip(&elf).unwrap_or_else(|e| {
            panic!(
                "round-trip failed: {e}\n{}",
                disassemble_elf(&elf).unwrap().text
            )
        });
        assert_eq!(
            dis.fallback_bytes, 0,
            "unexpected fallback bytes in:\n{}",
            dis.text
        );
        assert!(dis.instructions > 0);
    }

    #[test]
    fn disasm_roundtrip_core_forms() {
        assert_disasm_roundtrip(
            "
            .text
            .globl _start
        _start:
            push rbp
            push r8
            mov rbp, rsp
            mov rax, -9223372036854775808
            mov eax, 42
            mov r8d, -7
            mov rcx, rax
            mov [rbp - 8], rax
            mov rdx, [rbp - 8]
            lea rsi, [rip + msg]
            lea rdi, [rax + rcx*4 + 16]
            lea rdi, [rcx*8 - 32]
            add rax, rcx
            sub rax, 5
            add rax, 5000
            cmp rax, rcx
            test rax, rax
            test eax, 255
            and rax, 15
            or byte ptr [rbp - 16], 3
            xor ecx, ecx
            imul rax, rcx
            cqo
            idiv rcx
            div rcx
            neg rax
            inc rax
            dec qword ptr [rbp - 8]
            lock inc qword ptr [rip + counter]
            shl rax, 3
            shr rax, cl
            sar rax, 1
            movzx eax, byte ptr [rsi]
            movzx eax, al
            cmp rax, 0
            sete al
            setne cl
            setl dl
            setge bl
            call helper
            call rax
            jmp done
        helper:
            pause
            ret
        done:
            mov rax, 60
            xor edi, edi
            syscall
            .section .rodata
        msg: .asciz \"hi\"
            .section .bss
        counter: .zero 8
        ",
        );
    }

    #[test]
    fn disasm_roundtrip_sse_and_atomics() {
        assert_disasm_roundtrip(
            "
            .text
            .globl _start
        _start:
            movsd xmm0, [rip + dbl]
            movsd xmm1, xmm0
            movsd [rbp - 8], xmm1
            addsd xmm0, xmm1
            subsd xmm0, xmm1
            mulsd xmm0, xmm1
            divsd xmm0, xmm1
            comisd xmm0, xmm1
            xorpd xmm2, xmm2
            andpd xmm0, xmm2
            roundsd xmm0, xmm0, 1
            cvtsi2sd xmm3, rax
            cvttsd2si rdx, xmm3
            movq xmm4, rax
            movq rcx, xmm4
            xchg rax, [rbp - 16]
            lock cmpxchg [rbp - 16], rcx
            cmpxchg byte ptr [rbp - 24], al
            mov byte ptr [rbp - 32], 7
            mov qword ptr [rbp - 40], -123456
            add qword ptr [rip + counter], 1
            cmp dword ptr [rbp - 48], 9
            je _start
            jne _start
            jb _start
            jae _start
            jl _start
            jge _start
            jle _start
            jg _start
            js _start
            jns _start
            jo _start
            jno _start
            ret
            .section .rodata
        dbl: .byte 0, 0, 0, 0, 0, 0, 248, 63
            .section .bss
        counter: .zero 16
        ",
        );
    }

    #[test]
    fn disasm_roundtrip_sse_single_and_unsigned() {
        assert_disasm_roundtrip(
            "
            .text
            .globl _start
        _start:
            movss xmm0, [rip + flt]
            movss xmm1, xmm0
            movss [rbp - 8], xmm1
            addss xmm0, xmm1
            subss xmm0, xmm1
            mulss xmm0, xmm1
            divss xmm0, xmm1
            comiss xmm0, xmm1
            xorps xmm2, xmm2
            andps xmm0, xmm2
            cvtss2sd xmm3, xmm0
            cvtsd2ss xmm4, xmm3
            cvtsi2ss xmm5, rax
            cvttss2si rdx, xmm5
            movd xmm6, eax
            movd ecx, xmm6
            mul rcx
            seto al
            setno cl
            sets dl
            setns bl
            jp _start
            jnp _start
            ret
            .section .rodata
        flt: .byte 0, 0, 192, 63
        ",
        );
    }

    #[test]
    fn disasm_rejects_non_elf() {
        assert!(disassemble_elf(b"not an elf at all").is_err());
        assert!(disassemble_elf(&[]).is_err());
    }
}

// ---------------------------------------------------------------------
// Disassembler (`yevc disasm`): decodes exactly the instruction subset
// `encode` above can emit, back into assembler source. The output is
// re-assemblable: branch and rip-relative targets become labels
// (symbol names when the ELF symbol table has them, `.Ldis_<addr>`
// otherwise), `.rodata` is emitted as `.byte` runs and `.bss` as
// `.zero` runs, so assembling + linking the output reproduces the
// original `.text`/`.rodata` bytes and `.bss` size exactly
// (`verify_disasm_roundtrip`). Any byte sequence the assembler would
// not have produced in that exact form (unknown opcode, redundant
// REX, non-canonical immediate/displacement choice, ...) is emitted
// as `.byte` data instead of a guessed instruction, which keeps the
// round-trip byte-exact even on foreign binaries; the count of such
// fallback bytes is reported so callers can see coverage.
// ---------------------------------------------------------------------

pub struct Disasm {
    pub text: String,
    pub instructions: usize,
    pub fallback_bytes: usize,
    pub labels: usize,
}

struct ElfInfo {
    entry: u64,
    text_addr: u64,
    text: Vec<u8>,
    rodata_addr: u64,
    rodata: Vec<u8>,
    bss_addr: u64,
    bss_size: usize,
    symbols: Vec<(u64, String)>,
}

fn elf_slice<'a>(bytes: &'a [u8], off: u64, len: u64, what: &str) -> Result<&'a [u8], String> {
    let off = usize::try_from(off).map_err(|_| format!("{what}: offset overflow"))?;
    let len = usize::try_from(len).map_err(|_| format!("{what}: size overflow"))?;
    bytes
        .get(off..off + len)
        .ok_or_else(|| format!("{what}: out of bounds (truncated ELF?)"))
}

fn rd_u16(b: &[u8], off: usize) -> u16 {
    u16::from_le_bytes([b[off], b[off + 1]])
}
fn rd_u32(b: &[u8], off: usize) -> u32 {
    u32::from_le_bytes([b[off], b[off + 1], b[off + 2], b[off + 3]])
}
fn rd_u64(b: &[u8], off: usize) -> u64 {
    let mut v = [0u8; 8];
    v.copy_from_slice(&b[off..off + 8]);
    u64::from_le_bytes(v)
}

fn parse_elf(bytes: &[u8]) -> Result<ElfInfo, String> {
    if bytes.len() < 64 || &bytes[0..4] != b"\x7fELF" {
        return Err("not an ELF file".into());
    }
    if bytes[4] != 2 || bytes[5] != 1 {
        return Err("not a 64-bit little-endian ELF".into());
    }
    if rd_u16(bytes, 18) != 0x3E {
        return Err("not an x86-64 ELF".into());
    }
    let entry = rd_u64(bytes, 24);
    let shoff = rd_u64(bytes, 40);
    let shentsize = rd_u16(bytes, 58) as usize;
    let shnum = rd_u16(bytes, 60) as usize;
    let shstrndx = rd_u16(bytes, 62) as usize;
    if shoff == 0 || shnum == 0 {
        return Err("ELF has no section headers (cannot locate .text)".into());
    }
    if shentsize < 64 {
        return Err("bad ELF section header size".into());
    }
    // (name_off, type, addr, offset, size, link, entsize)
    let mut sections: Vec<(u32, u32, u64, u64, u64, u32, u64)> = Vec::new();
    for i in 0..shnum {
        let sh = elf_slice(bytes, shoff + (i * shentsize) as u64, 64, "section header")?;
        sections.push((
            rd_u32(sh, 0),
            rd_u32(sh, 4),
            rd_u64(sh, 16),
            rd_u64(sh, 24),
            rd_u64(sh, 32),
            rd_u32(sh, 40),
            rd_u64(sh, 56),
        ));
    }
    let shstr = match sections.get(shstrndx) {
        Some(s) => elf_slice(bytes, s.3, s.4, "shstrtab")?,
        None => return Err("bad ELF section-name string table index".into()),
    };
    let name_of = |off: u32| -> String {
        let start = off as usize;
        if start >= shstr.len() {
            return String::new();
        }
        let end = shstr[start..]
            .iter()
            .position(|b| *b == 0)
            .map(|p| start + p)
            .unwrap_or(shstr.len());
        String::from_utf8_lossy(&shstr[start..end]).into_owned()
    };
    let mut info = ElfInfo {
        entry,
        text_addr: 0,
        text: Vec::new(),
        rodata_addr: 0,
        rodata: Vec::new(),
        bss_addr: 0,
        bss_size: 0,
        symbols: Vec::new(),
    };
    let mut have_text = false;
    for (name_off, ty, addr, off, size, link, entsize) in &sections {
        match name_of(*name_off).as_str() {
            ".text" => {
                info.text_addr = *addr;
                info.text = elf_slice(bytes, *off, *size, ".text")?.to_vec();
                have_text = true;
            }
            ".rodata" => {
                info.rodata_addr = *addr;
                info.rodata = elf_slice(bytes, *off, *size, ".rodata")?.to_vec();
            }
            ".bss" => {
                info.bss_addr = *addr;
                info.bss_size = usize::try_from(*size).map_err(|_| ".bss too large")?;
            }
            ".symtab" => {
                let strtab = match sections.get(*link as usize) {
                    Some(s) => elf_slice(bytes, s.3, s.4, "strtab")?,
                    None => continue,
                };
                let entsize = if *entsize == 0 { 24 } else { *entsize };
                let count = size / entsize;
                for i in 0..count {
                    let sym = elf_slice(bytes, off + i * entsize, 24, "symbol")?;
                    let name_off = rd_u32(sym, 0) as usize;
                    let value = rd_u64(sym, 8);
                    if name_off == 0 || name_off >= strtab.len() || value == 0 {
                        continue;
                    }
                    let end = strtab[name_off..]
                        .iter()
                        .position(|b| *b == 0)
                        .map(|p| name_off + p)
                        .unwrap_or(strtab.len());
                    let name = String::from_utf8_lossy(&strtab[name_off..end]).into_owned();
                    if !name.is_empty() {
                        info.symbols.push((value, name));
                    }
                }
            }
            _ => {
                let _ = ty;
            }
        }
    }
    if !have_text {
        return Err("ELF has no .text section".into());
    }
    info.symbols.sort();
    info.symbols.dedup();
    Ok(info)
}

const REG64: [&str; 16] = [
    "rax", "rcx", "rdx", "rbx", "rsp", "rbp", "rsi", "rdi", "r8", "r9", "r10", "r11", "r12", "r13",
    "r14", "r15",
];
const REG32: [&str; 16] = [
    "eax", "ecx", "edx", "ebx", "esp", "ebp", "esi", "edi", "r8d", "r9d", "r10d", "r11d", "r12d",
    "r13d", "r14d", "r15d",
];

fn reg_name(code: u8, size: u8) -> Option<String> {
    match size {
        8 => Some(REG64[code as usize].to_string()),
        4 => Some(REG32[code as usize].to_string()),
        // The assembler only knows al/cl/dl/bl byte registers.
        1 => ["al", "cl", "dl", "bl"]
            .get(code as usize)
            .map(|s| s.to_string()),
        _ => None,
    }
}

/// The REX byte `Asm::rex` would emit, or None if it emits nothing.
fn expected_rex(w: bool, r: u8, x: u8, b: u8) -> Option<u8> {
    let rex =
        0x40 | ((w as u8) << 3) | (((r >> 3) & 1) << 2) | (((x >> 3) & 1) << 1) | ((b >> 3) & 1);
    if rex == 0x40 {
        None
    } else {
        Some(rex)
    }
}

struct Decoded {
    len: usize,
    /// None => emit `.byte` fallback for these bytes.
    text: Option<String>,
    /// Label targets referenced by `text` (embedded as \x01addr\x02).
    refs: Vec<u64>,
}

fn label_token(addr: u64) -> String {
    format!("\u{1}{addr}\u{2}")
}

/// ModRM/SIB/displacement decoding.
struct ModRm {
    reg: u8,            // reg field with REX.R applied
    rm_reg: Option<u8>, // Some(code) when mod == 3
    mem: Option<MemText>,
    x: u8,      // index reg code (for expected-REX computation)
    b: u8,      // base/rm reg code
    len: usize, // bytes consumed after the opcode
    canonical: bool,
}

enum MemText {
    Plain(String),
    RipRelative(i64), // disp32; target needs the full instruction length
}

fn decode_modrm(bytes: &[u8], rex: u8) -> Option<ModRm> {
    let m = *bytes.first()?;
    let mod_bits = m >> 6;
    let reg = ((m >> 3) & 7) | (((rex >> 2) & 1) << 3);
    let rm = m & 7;
    let b_ext = (rex & 1) << 3;
    let x_ext = ((rex >> 1) & 1) << 3;
    if mod_bits == 3 {
        let code = rm | b_ext;
        return Some(ModRm {
            reg,
            rm_reg: Some(code),
            mem: None,
            x: 0,
            b: code,
            len: 1,
            canonical: true,
        });
    }
    let mut pos = 1usize;
    let mut base: Option<u8> = None;
    let mut index: Option<(u8, u8)> = None; // reg, scale
    let mut rip = false;
    let mut disp_size = 0usize;
    let mut canonical = true;
    if rm == 4 {
        // SIB
        let sib = *bytes.get(pos)?;
        pos += 1;
        let scale = 1u8 << (sib >> 6);
        let idx = ((sib >> 3) & 7) | x_ext;
        let bas = (sib & 7) | b_ext;
        if (sib >> 3) & 7 == 4 && x_ext == 0 {
            // No index; a nonzero scale is still reproducible via
            // `[base + rsp*scale]` in the assembler.
            if scale != 1 {
                index = Some((4, scale));
            }
        } else {
            index = Some((idx, scale));
        }
        if mod_bits == 0 && (sib & 7) == 5 {
            disp_size = 4; // no base, disp32
        } else {
            base = Some(bas);
        }
    } else if mod_bits == 0 && rm == 5 {
        rip = true;
        disp_size = 4;
    } else {
        base = Some(rm | b_ext);
    }
    if mod_bits == 1 {
        disp_size = 1;
    } else if mod_bits == 2 {
        disp_size = 4;
    }
    let disp_bytes = bytes.get(pos..pos + disp_size)?;
    let disp: i64 = match disp_size {
        0 => 0,
        1 => disp_bytes[0] as i8 as i64,
        4 => i32::from_le_bytes(disp_bytes.try_into().ok()?) as i64,
        _ => unreachable!(),
    };
    pos += disp_size;
    // Canonical displacement choice, mirroring `modrm_mem_trailing`.
    if mod_bits == 1 && disp == 0 {
        if let Some(bas) = base {
            if bas & 7 != 5 {
                canonical = false; // assembler would omit the disp8
            }
        }
    }
    if mod_bits == 2 && (-128..=127).contains(&disp) {
        canonical = false; // assembler would use disp8
    }
    let x = index.map(|(c, _)| c).unwrap_or(0);
    let b = base.unwrap_or(0);
    let mem = if rip {
        MemText::RipRelative(disp)
    } else {
        let mut parts: Vec<String> = Vec::new();
        if let Some(bas) = base {
            parts.push(REG64[bas as usize].to_string());
        }
        if let Some((idx, scale)) = index {
            if scale == 1 && base.is_some() {
                parts.push(REG64[idx as usize].to_string());
            } else {
                parts.push(format!("{}*{scale}", REG64[idx as usize]));
            }
        }
        let mut inner = parts.join(" + ");
        if base.is_none() && index.is_none() {
            inner = format!("{disp}");
        } else if base.is_none() {
            // disp32 is always present in the no-base form.
            if disp >= 0 {
                inner.push_str(&format!(" + {disp}"));
            } else {
                inner.push_str(&format!(" - {}", -disp));
            }
        } else if disp > 0 {
            inner.push_str(&format!(" + {disp}"));
        } else if disp < 0 {
            inner.push_str(&format!(" - {}", -disp));
        }
        MemText::Plain(format!("[{inner}]"))
    };
    Some(ModRm {
        reg,
        rm_reg: None,
        mem: Some(mem),
        x,
        b,
        len: pos,
        canonical,
    })
}

/// Render a ModRM r/m operand at `size`, resolving rip-relative
/// targets against the full instruction end address `next_addr`.
/// Returns (text, referenced target).
fn rm_text(m: &ModRm, size: u8, next_addr: u64, mem_prefix: &str) -> Option<(String, Option<u64>)> {
    if let Some(code) = m.rm_reg {
        return reg_name(code, size).map(|r| (r, None));
    }
    match m.mem.as_ref()? {
        MemText::Plain(s) => Some((format!("{mem_prefix}{s}"), None)),
        MemText::RipRelative(disp) => {
            let target = (next_addr as i64).wrapping_add(*disp) as u64;
            Some((
                format!("{mem_prefix}[rip + {}]", label_token(target)),
                Some(target),
            ))
        }
    }
}

struct Decoder<'a> {
    bytes: &'a [u8],
    addr: u64,
    prefixes: Vec<u8>,
    lock: bool,
    rex: u8,
    pos: usize, // offset of opcode within bytes
}

impl<'a> Decoder<'a> {
    fn fallback(&self, len: usize) -> Decoded {
        Decoded {
            len: len.max(1).min(self.bytes.len()),
            text: None,
            refs: Vec::new(),
        }
    }

    /// Check the actual prefix bytes equal the canonical sequence the
    /// assembler would emit (`lock` first when present).
    fn prefixes_ok(&self, legacy: &[u8], rex: Option<u8>) -> bool {
        let mut expected: Vec<u8> = Vec::new();
        if self.lock {
            expected.push(0xF0);
        }
        expected.extend_from_slice(legacy);
        if let Some(r) = rex {
            expected.push(r);
        }
        expected == self.prefixes
    }

    fn imm(&self, at: usize, size: usize) -> Option<i64> {
        let b = self.bytes.get(at..at + size)?;
        Some(match size {
            1 => b[0] as i8 as i64,
            4 => i32::from_le_bytes(b.try_into().ok()?) as i64,
            8 => i64::from_le_bytes(b.try_into().ok()?),
            _ => return None,
        })
    }

    fn done(&self, len: usize, text: String, refs: Vec<u64>) -> Decoded {
        Decoded {
            len,
            text: Some(if self.lock {
                format!("lock {text}")
            } else {
                text
            }),
            refs,
        }
    }
}

/// Decode one instruction at the start of `bytes` (virtual `addr`).
fn decode_one(bytes: &[u8], addr: u64) -> Decoded {
    let mut pos = 0usize;
    let mut prefixes: Vec<u8> = Vec::new();
    let mut lock = false;
    // Legacy prefixes, then an optional REX immediately before opcode.
    loop {
        match bytes.get(pos) {
            Some(0xF0) => {
                lock = true;
                prefixes.push(0xF0);
                pos += 1;
            }
            Some(p @ (0x66 | 0xF2 | 0xF3)) => {
                prefixes.push(*p);
                pos += 1;
            }
            _ => break,
        }
    }
    let mut rex = 0u8;
    if let Some(p @ 0x40..=0x4F) = bytes.get(pos) {
        rex = *p;
        prefixes.push(*p);
        pos += 1;
    }
    let d = Decoder {
        bytes,
        addr,
        prefixes,
        lock,
        rex,
        pos,
    };
    let Some(&op) = bytes.get(pos) else {
        return d.fallback(bytes.len());
    };
    let w = rex & 8 != 0;
    let after_op = pos + 1;

    // Helper for ModRM forms: decode, check canonical prefixes via
    // the caller's expected-REX, and build the instruction.
    macro_rules! modrm {
        () => {
            match decode_modrm(&bytes[after_op..], rex) {
                Some(m) if m.canonical => m,
                Some(m) => return d.fallback(after_op + m.len),
                None => return d.fallback(bytes.len()),
            }
        };
    }

    match op {
        0xC3 if d.prefixes_ok(&[], None) => d.done(after_op, "ret".into(), vec![]),
        0xC9 if d.prefixes_ok(&[], None) => d.done(after_op, "leave".into(), vec![]),
        0x99 if d.prefixes_ok(&[], Some(0x48)) => d.done(after_op, "cqo".into(), vec![]),
        0x90 if d.prefixes_ok(&[0xF3], None) => d.done(after_op, "pause".into(), vec![]),
        0x50..=0x5F => {
            let code = (op & 7) | ((rex & 1) << 3);
            let expected = if code >= 8 { Some(0x41) } else { None };
            if !d.prefixes_ok(&[], expected) {
                return d.fallback(after_op);
            }
            let mnemonic = if op < 0x58 { "push" } else { "pop" };
            d.done(
                after_op,
                format!("{mnemonic} {}", REG64[code as usize]),
                vec![],
            )
        }
        0xE8 | 0xE9 => {
            if !d.prefixes_ok(&[], None) {
                return d.fallback(after_op + 4);
            }
            let Some(disp) = d.imm(after_op, 4) else {
                return d.fallback(bytes.len());
            };
            let target = (addr as i64 + (after_op + 4) as i64 + disp) as u64;
            let mnemonic = if op == 0xE8 { "call" } else { "jmp" };
            d.done(
                after_op + 4,
                format!("{mnemonic} {}", label_token(target)),
                vec![target],
            )
        }
        0xB8..=0xBF => {
            let code = (op & 7) | ((rex & 1) << 3);
            if w {
                if !d.prefixes_ok(&[], expected_rex(true, 0, 0, code)) {
                    return d.fallback(after_op + 8);
                }
                let Some(v) = d.imm(after_op, 8) else {
                    return d.fallback(bytes.len());
                };
                d.done(
                    after_op + 8,
                    format!("mov {}, {v}", REG64[code as usize]),
                    vec![],
                )
            } else {
                let expected = if code >= 8 { Some(0x41) } else { None };
                if !d.prefixes_ok(&[], expected) {
                    return d.fallback(after_op + 4);
                }
                let Some(v) = d.imm(after_op, 4) else {
                    return d.fallback(bytes.len());
                };
                d.done(
                    after_op + 4,
                    format!("mov {}, {v}", REG32[code as usize]),
                    vec![],
                )
            }
        }
        // ALU reg/mem forms: add/or/and/sub/xor/cmp (+ test 0x85).
        0x00..=0x3B if op & 0xC7 <= 3 && !matches!(op >> 3, 2 | 3) => {
            let mnemonic = ["add", "or", "", "", "and", "sub", "xor", "cmp"][(op >> 3) as usize];
            let form = op & 7;
            let size = if form % 2 == 0 {
                1
            } else if w {
                8
            } else {
                4
            };
            let m = modrm!();
            if !d.prefixes_ok(&[], expected_rex(size == 8, m.reg, m.x, m.b)) {
                return d.fallback(after_op + m.len);
            }
            let len = after_op + m.len;
            let next = addr + len as u64;
            let mem_prefix = if size == 1 { "byte ptr " } else { "" };
            let Some((rm, target)) = rm_text(&m, size, next, mem_prefix) else {
                return d.fallback(len);
            };
            let Some(reg) = reg_name(m.reg, size) else {
                return d.fallback(len);
            };
            let text = if form <= 1 {
                format!("{mnemonic} {rm}, {reg}")
            } else {
                format!("{mnemonic} {reg}, {rm}")
            };
            d.done(len, text, target.into_iter().collect())
        }
        0x85 => {
            let size = if w { 8 } else { 4 };
            let m = modrm!();
            if !d.prefixes_ok(&[], expected_rex(size == 8, m.reg, m.x, m.b)) {
                return d.fallback(after_op + m.len);
            }
            let len = after_op + m.len;
            let Some((rm, target)) = rm_text(&m, size, addr + len as u64, "") else {
                return d.fallback(len);
            };
            let Some(reg) = reg_name(m.reg, size) else {
                return d.fallback(len);
            };
            d.done(
                len,
                format!("test {rm}, {reg}"),
                target.into_iter().collect(),
            )
        }
        // mov reg<->r/m
        0x88..=0x8B => {
            let size = if op % 2 == 0 {
                1
            } else if w {
                8
            } else {
                4
            };
            let m = modrm!();
            if !d.prefixes_ok(&[], expected_rex(size == 8, m.reg, m.x, m.b)) {
                return d.fallback(after_op + m.len);
            }
            let len = after_op + m.len;
            let mem_prefix = if size == 1 { "byte ptr " } else { "" };
            let Some((rm, target)) = rm_text(&m, size, addr + len as u64, mem_prefix) else {
                return d.fallback(len);
            };
            let Some(reg) = reg_name(m.reg, size) else {
                return d.fallback(len);
            };
            let text = if op <= 0x89 {
                format!("mov {rm}, {reg}")
            } else {
                format!("mov {reg}, {rm}")
            };
            d.done(len, text, target.into_iter().collect())
        }
        0x8D => {
            let m = modrm!();
            if m.rm_reg.is_some() || !d.prefixes_ok(&[], expected_rex(true, m.reg, m.x, m.b)) {
                return d.fallback(after_op + m.len);
            }
            let len = after_op + m.len;
            let Some((rm, target)) = rm_text(&m, 8, addr + len as u64, "") else {
                return d.fallback(len);
            };
            d.done(
                len,
                format!("lea {}, {rm}", REG64[m.reg as usize]),
                target.into_iter().collect(),
            )
        }
        0x86 | 0x87 => {
            // xchg reg, mem
            let size = if op == 0x86 {
                1
            } else if w {
                8
            } else {
                4
            };
            let m = modrm!();
            if m.rm_reg.is_some() || !d.prefixes_ok(&[], expected_rex(size == 8, m.reg, m.x, m.b)) {
                return d.fallback(after_op + m.len);
            }
            let len = after_op + m.len;
            let mem_prefix = if size == 1 { "byte ptr " } else { "" };
            let Some((rm, target)) = rm_text(&m, size, addr + len as u64, mem_prefix) else {
                return d.fallback(len);
            };
            let Some(reg) = reg_name(m.reg, size) else {
                return d.fallback(len);
            };
            d.done(
                len,
                format!("xchg {reg}, {rm}"),
                target.into_iter().collect(),
            )
        }
        // Group 1: ALU r/m, imm
        0x80 | 0x81 | 0x83 => {
            let m = modrm!();
            let ext = (bytes[after_op] >> 3) & 7;
            let mnemonic = match ext {
                0 => "add",
                1 => "or",
                4 => "and",
                5 => "sub",
                6 => "xor",
                7 => "cmp",
                _ => return d.fallback(after_op + m.len + if op == 0x81 { 4 } else { 1 }),
            };
            let (size, imm_size) = match op {
                0x80 => (1, 1),
                0x83 => (8, 1),
                _ => (if w { 8 } else { 4 }, 4),
            };
            if op == 0x83 && !w {
                return d.fallback(after_op + m.len + 1);
            }
            if !d.prefixes_ok(&[], expected_rex(size == 8, 0, m.x, m.b)) {
                return d.fallback(after_op + m.len + imm_size);
            }
            let len = after_op + m.len + imm_size;
            let Some(v) = d.imm(after_op + m.len, imm_size) else {
                return d.fallback(bytes.len());
            };
            // 0x81 with REX.W and an imm8-sized value is not canonical:
            // the assembler would have chosen 0x83.
            if op == 0x81 && w && (-128..=127).contains(&v) {
                return d.fallback(len);
            }
            let v = if op == 0x80 { v & 0xFF } else { v };
            let mem_prefix = match size {
                1 => "byte ptr ",
                4 => "dword ptr ",
                _ => "qword ptr ",
            };
            let Some((rm, target)) = rm_text(&m, size, addr + len as u64, mem_prefix) else {
                return d.fallback(len);
            };
            d.done(
                len,
                format!("{mnemonic} {rm}, {v}"),
                target.into_iter().collect(),
            )
        }
        // mov r/m, imm
        0xC6 | 0xC7 => {
            let m = modrm!();
            let ext = (bytes[after_op] >> 3) & 7;
            let imm_size = if op == 0xC6 { 1 } else { 4 };
            let len = after_op + m.len + imm_size;
            if ext != 0 || m.rm_reg.is_some() {
                return d.fallback(len);
            }
            let size = if op == 0xC6 { 1 } else { 8 };
            if !d.prefixes_ok(&[], expected_rex(size == 8, 0, m.x, m.b)) {
                return d.fallback(len);
            }
            let Some(v) = d.imm(after_op + m.len, imm_size) else {
                return d.fallback(bytes.len());
            };
            let v = if op == 0xC6 { v & 0xFF } else { v };
            let mem_prefix = if size == 1 { "byte ptr " } else { "qword ptr " };
            let Some((rm, target)) = rm_text(&m, size, addr + len as u64, mem_prefix) else {
                return d.fallback(len);
            };
            d.done(len, format!("mov {rm}, {v}"), target.into_iter().collect())
        }
        // Shifts by 1 / cl / imm8 (register only in this assembler)
        0xD1 | 0xD3 | 0xC1 => {
            let m = modrm!();
            let ext = (bytes[after_op] >> 3) & 7;
            let mnemonic = match ext {
                4 => "shl",
                5 => "shr",
                7 => "sar",
                _ => return d.fallback(after_op + m.len + usize::from(op == 0xC1)),
            };
            let Some(code) = m.rm_reg else {
                return d.fallback(after_op + m.len + usize::from(op == 0xC1));
            };
            if !w || !d.prefixes_ok(&[], expected_rex(true, 0, 0, code)) {
                return d.fallback(after_op + m.len + usize::from(op == 0xC1));
            }
            let reg = REG64[code as usize];
            match op {
                0xD1 => d.done(after_op + m.len, format!("{mnemonic} {reg}, 1"), vec![]),
                0xD3 => d.done(after_op + m.len, format!("{mnemonic} {reg}, cl"), vec![]),
                _ => {
                    let len = after_op + m.len + 1;
                    let Some(v) = d.imm(after_op + m.len, 1) else {
                        return d.fallback(bytes.len());
                    };
                    let v = v & 0xFF;
                    if v == 1 {
                        return d.fallback(len); // assembler emits D1 form
                    }
                    d.done(len, format!("{mnemonic} {reg}, {v}"), vec![])
                }
            }
        }
        // Group 3: test / neg / div / idiv
        0xF7 => {
            let m = modrm!();
            let ext = (bytes[after_op] >> 3) & 7;
            match ext {
                0 => {
                    // test reg, imm32
                    let Some(code) = m.rm_reg else {
                        return d.fallback(after_op + m.len + 4);
                    };
                    let size = if w { 8 } else { 4 };
                    if !d.prefixes_ok(&[], expected_rex(size == 8, 0, 0, code)) {
                        return d.fallback(after_op + m.len + 4);
                    }
                    let len = after_op + m.len + 4;
                    let Some(v) = d.imm(after_op + m.len, 4) else {
                        return d.fallback(bytes.len());
                    };
                    let Some(reg) = reg_name(code, size) else {
                        return d.fallback(len);
                    };
                    d.done(len, format!("test {reg}, {v}"), vec![])
                }
                3 | 4 | 6 | 7 => {
                    let mnemonic = match ext {
                        3 => "neg",
                        4 => "mul",
                        6 => "div",
                        _ => "idiv",
                    };
                    if !w || !d.prefixes_ok(&[], expected_rex(true, 0, m.x, m.b)) {
                        return d.fallback(after_op + m.len);
                    }
                    let len = after_op + m.len;
                    let Some((rm, target)) = rm_text(&m, 8, addr + len as u64, "qword ptr ") else {
                        return d.fallback(len);
                    };
                    // Register form must not carry the mem size prefix.
                    let rm = if m.rm_reg.is_some() {
                        rm.trim_start_matches("qword ptr ").to_string()
                    } else {
                        rm
                    };
                    d.done(
                        len,
                        format!("{mnemonic} {rm}"),
                        target.into_iter().collect(),
                    )
                }
                _ => d.fallback(after_op + m.len),
            }
        }
        // Group 5: inc / dec / call reg
        0xFF => {
            let m = modrm!();
            let ext = (bytes[after_op] >> 3) & 7;
            match ext {
                0 | 1 => {
                    if !w || !d.prefixes_ok(&[], expected_rex(true, 0, m.x, m.b)) {
                        return d.fallback(after_op + m.len);
                    }
                    let len = after_op + m.len;
                    let Some((rm, target)) = rm_text(&m, 8, addr + len as u64, "qword ptr ") else {
                        return d.fallback(len);
                    };
                    let rm = if m.rm_reg.is_some() {
                        rm.trim_start_matches("qword ptr ").to_string()
                    } else {
                        rm
                    };
                    let mnemonic = if ext == 0 { "inc" } else { "dec" };
                    d.done(
                        len,
                        format!("{mnemonic} {rm}"),
                        target.into_iter().collect(),
                    )
                }
                2 => {
                    let Some(code) = m.rm_reg else {
                        return d.fallback(after_op + m.len);
                    };
                    let expected = if code >= 8 { Some(0x41) } else { None };
                    if !d.prefixes_ok(&[], expected) {
                        return d.fallback(after_op + m.len);
                    }
                    d.done(
                        after_op + m.len,
                        format!("call {}", REG64[code as usize]),
                        vec![],
                    )
                }
                _ => d.fallback(after_op + m.len),
            }
        }
        0x0F => decode_0f(&d),
        _ => d.fallback(after_op),
    }
}

fn decode_0f(d: &Decoder) -> Decoded {
    let bytes = d.bytes;
    let addr = d.addr;
    let rex = d.rex;
    let w = rex & 8 != 0;
    let Some(&op) = bytes.get(d.pos + 1) else {
        return d.fallback(bytes.len());
    };
    let after_op = d.pos + 2;
    macro_rules! modrm {
        () => {
            match decode_modrm(&bytes[after_op..], rex) {
                Some(m) if m.canonical => m,
                Some(m) => return d.fallback(after_op + m.len),
                None => return d.fallback(bytes.len()),
            }
        };
    }
    match op {
        0x05 if d.prefixes_ok(&[], None) => d.done(after_op, "syscall".into(), vec![]),
        0x80..=0x8F => {
            let mnemonic = match op & 0xF {
                0x0 => "jo",
                0x1 => "jno",
                0x2 => "jb",
                0x3 => "jae",
                0x4 => "je",
                0x5 => "jne",
                0x6 => "jbe",
                0x7 => "ja",
                0x8 => "js",
                0x9 => "jns",
                0xA => "jp",
                0xB => "jnp",
                0xC => "jl",
                0xD => "jge",
                0xE => "jle",
                0xF => "jg",
                _ => return d.fallback(after_op + 4),
            };
            if !d.prefixes_ok(&[], None) {
                return d.fallback(after_op + 4);
            }
            let Some(disp) = d.imm(after_op, 4) else {
                return d.fallback(bytes.len());
            };
            let target = (addr as i64 + (after_op + 4) as i64 + disp) as u64;
            d.done(
                after_op + 4,
                format!("{mnemonic} {}", label_token(target)),
                vec![target],
            )
        }
        0x90..=0x9F => {
            let mnemonic = match op & 0xF {
                0x0 => "seto",
                0x1 => "setno",
                0x2 => "setb",
                0x3 => "setae",
                0x4 => "sete",
                0x5 => "setne",
                0x6 => "setbe",
                0x7 => "seta",
                0x8 => "sets",
                0x9 => "setns",
                0xA => "setp",
                0xB => "setnp",
                0xC => "setl",
                0xD => "setge",
                0xE => "setle",
                0xF => "setg",
                _ => return d.fallback(after_op + 1),
            };
            let m = modrm!();
            let ext = (bytes[after_op] >> 3) & 7;
            let Some(code) = m.rm_reg else {
                return d.fallback(after_op + m.len);
            };
            if ext != 0 || !d.prefixes_ok(&[], None) {
                return d.fallback(after_op + m.len);
            }
            let Some(reg) = reg_name(code, 1) else {
                return d.fallback(after_op + m.len);
            };
            d.done(after_op + m.len, format!("{mnemonic} {reg}"), vec![])
        }
        0xAF => {
            // imul reg64, reg64
            let m = modrm!();
            let Some(code) = m.rm_reg else {
                return d.fallback(after_op + m.len);
            };
            if !w || !d.prefixes_ok(&[], expected_rex(true, m.reg, 0, code)) {
                return d.fallback(after_op + m.len);
            }
            d.done(
                after_op + m.len,
                format!("imul {}, {}", REG64[m.reg as usize], REG64[code as usize]),
                vec![],
            )
        }
        0xB6 => {
            // movzx reg32, byte r/m
            let m = modrm!();
            if !d.prefixes_ok(&[], expected_rex(false, m.reg, m.x, m.b)) {
                return d.fallback(after_op + m.len);
            }
            let len = after_op + m.len;
            let Some((rm, target)) = rm_text(&m, 1, addr + len as u64, "byte ptr ") else {
                return d.fallback(len);
            };
            d.done(
                len,
                format!("movzx {}, {rm}", REG32[m.reg as usize]),
                target.into_iter().collect(),
            )
        }
        0xB0 | 0xB1 => {
            // cmpxchg mem, reg
            let size = if op == 0xB0 {
                1
            } else if w {
                8
            } else {
                4
            };
            let m = modrm!();
            if m.rm_reg.is_some() || !d.prefixes_ok(&[], expected_rex(size == 8, m.reg, m.x, m.b)) {
                return d.fallback(after_op + m.len);
            }
            let len = after_op + m.len;
            let mem_prefix = if size == 1 { "byte ptr " } else { "" };
            let Some((rm, target)) = rm_text(&m, size, addr + len as u64, mem_prefix) else {
                return d.fallback(len);
            };
            let Some(reg) = reg_name(m.reg, size) else {
                return d.fallback(len);
            };
            d.done(
                len,
                format!("cmpxchg {rm}, {reg}"),
                target.into_iter().collect(),
            )
        }
        // SSE scalar forms the assembler emits (double and single).
        0x10 | 0x11 | 0x58 | 0x5C | 0x59 | 0x5E | 0x2F | 0x57 | 0x54 | 0x6E | 0x7E | 0x2A
        | 0x2C | 0x5A => {
            let m = modrm!();
            let len = after_op + m.len;
            let xmm_reg = format!("xmm{}", m.reg & 7);
            // Which scalar width the prefix selects, where the
            // opcode is shared: F2 = double, F3 = single.
            let width = if d.prefixes_ok(&[0xF2], None) {
                Some("sd")
            } else if d.prefixes_ok(&[0xF3], None) {
                Some("ss")
            } else {
                None
            };
            match op {
                0x10 => {
                    // movsd/movss xmm, mem/xmm
                    let Some(w) = width else {
                        return d.fallback(len);
                    };
                    if m.reg >= 8 {
                        return d.fallback(len);
                    }
                    if let Some(code) = m.rm_reg {
                        if code >= 8 {
                            return d.fallback(len);
                        }
                        return d.done(len, format!("mov{w} {xmm_reg}, xmm{code}"), vec![]);
                    }
                    let Some((rm, target)) = rm_text(&m, 8, addr + len as u64, "") else {
                        return d.fallback(len);
                    };
                    d.done(
                        len,
                        format!("mov{w} {xmm_reg}, {rm}"),
                        target.into_iter().collect(),
                    )
                }
                0x11 => {
                    let Some(w) = width else {
                        return d.fallback(len);
                    };
                    if m.reg >= 8 || m.rm_reg.is_some() {
                        return d.fallback(len);
                    }
                    let Some((rm, target)) = rm_text(&m, 8, addr + len as u64, "") else {
                        return d.fallback(len);
                    };
                    d.done(
                        len,
                        format!("mov{w} {rm}, {xmm_reg}"),
                        target.into_iter().collect(),
                    )
                }
                0x58 | 0x5C | 0x59 | 0x5E => {
                    let base = match op {
                        0x58 => "add",
                        0x5C => "sub",
                        0x59 => "mul",
                        _ => "div",
                    };
                    let Some(w) = width else {
                        return d.fallback(len);
                    };
                    let Some(code) = m.rm_reg else {
                        return d.fallback(len);
                    };
                    if m.reg >= 8 || code >= 8 {
                        return d.fallback(len);
                    }
                    d.done(len, format!("{base}{w} {xmm_reg}, xmm{code}"), vec![])
                }
                0x2F | 0x57 | 0x54 => {
                    // comisd/xorpd/andpd take 66; comiss/xorps/andps
                    // take no prefix.
                    let (mnemonic, ok) = match (op, d.prefixes_ok(&[0x66], None)) {
                        (0x2F, true) => ("comisd", true),
                        (0x57, true) => ("xorpd", true),
                        (0x54, true) => ("andpd", true),
                        (0x2F, false) => ("comiss", d.prefixes_ok(&[], None)),
                        (0x57, false) => ("xorps", d.prefixes_ok(&[], None)),
                        _ => ("andps", d.prefixes_ok(&[], None)),
                    };
                    let Some(code) = m.rm_reg else {
                        return d.fallback(len);
                    };
                    if !ok || m.reg >= 8 || code >= 8 {
                        return d.fallback(len);
                    }
                    d.done(len, format!("{mnemonic} {xmm_reg}, xmm{code}"), vec![])
                }
                0x5A => {
                    // cvtss2sd (F3) / cvtsd2ss (F2)
                    let mnemonic = if d.prefixes_ok(&[0xF3], None) {
                        "cvtss2sd"
                    } else if d.prefixes_ok(&[0xF2], None) {
                        "cvtsd2ss"
                    } else {
                        return d.fallback(len);
                    };
                    let Some(code) = m.rm_reg else {
                        return d.fallback(len);
                    };
                    if m.reg >= 8 || code >= 8 {
                        return d.fallback(len);
                    }
                    d.done(len, format!("{mnemonic} {xmm_reg}, xmm{code}"), vec![])
                }
                0x6E | 0x7E => {
                    // movq xmm, reg64 / reg64, xmm (66 REX.W);
                    // movd xmm, reg32 / reg32, xmm (66, no REX.W)
                    let Some(code) = m.rm_reg else {
                        return d.fallback(len);
                    };
                    if m.reg >= 8 || code >= 8 {
                        return d.fallback(len);
                    }
                    if w {
                        if !d.prefixes_ok(&[0x66], expected_rex(true, m.reg, 0, code)) {
                            return d.fallback(len);
                        }
                        if op == 0x6E {
                            d.done(
                                len,
                                format!("movq {xmm_reg}, {}", REG64[code as usize]),
                                vec![],
                            )
                        } else {
                            d.done(
                                len,
                                format!("movq {}, {xmm_reg}", REG64[code as usize]),
                                vec![],
                            )
                        }
                    } else {
                        if !d.prefixes_ok(&[0x66], None) {
                            return d.fallback(len);
                        }
                        let Some(reg32) = reg_name(code, 4) else {
                            return d.fallback(len);
                        };
                        if op == 0x6E {
                            d.done(len, format!("movd {xmm_reg}, {reg32}"), vec![])
                        } else {
                            d.done(len, format!("movd {reg32}, {xmm_reg}"), vec![])
                        }
                    }
                }
                0x2A => {
                    // cvtsi2sd (F2 REX.W) / cvtsi2ss (F3 REX.W)
                    let Some(code) = m.rm_reg else {
                        return d.fallback(len);
                    };
                    let mnemonic = if d.prefixes_ok(&[0xF2], expected_rex(true, m.reg, 0, code)) {
                        "cvtsi2sd"
                    } else if d.prefixes_ok(&[0xF3], expected_rex(true, m.reg, 0, code)) {
                        "cvtsi2ss"
                    } else {
                        return d.fallback(len);
                    };
                    if !w || m.reg >= 8 || code >= 8 {
                        return d.fallback(len);
                    }
                    d.done(
                        len,
                        format!("{mnemonic} {xmm_reg}, {}", REG64[code as usize]),
                        vec![],
                    )
                }
                _ => {
                    // 0x2C cvttsd2si (F2 REX.W) / cvttss2si (F3 REX.W)
                    let Some(code) = m.rm_reg else {
                        return d.fallback(len);
                    };
                    let mnemonic = if d.prefixes_ok(&[0xF2], expected_rex(true, m.reg, 0, code)) {
                        "cvttsd2si"
                    } else if d.prefixes_ok(&[0xF3], expected_rex(true, m.reg, 0, code)) {
                        "cvttss2si"
                    } else {
                        return d.fallback(len);
                    };
                    if !w || code >= 8 || m.reg >= 8 {
                        return d.fallback(len);
                    }
                    d.done(
                        len,
                        format!("{mnemonic} {}, xmm{code}", REG64[m.reg as usize]),
                        vec![],
                    )
                }
            }
        }
        0x3A => {
            // roundsd xmm, xmm, imm8 (66 0F 3A 0B)
            if bytes.get(after_op) != Some(&0x0B) {
                return d.fallback(after_op + 1);
            }
            let m = match decode_modrm(&bytes[after_op + 1..], rex) {
                Some(m) if m.canonical => m,
                Some(m) => return d.fallback(after_op + 1 + m.len + 1),
                None => return d.fallback(bytes.len()),
            };
            let len = after_op + 1 + m.len + 1;
            let Some(code) = m.rm_reg else {
                return d.fallback(len);
            };
            if !d.prefixes_ok(&[0x66], None) || m.reg >= 8 || code >= 8 {
                return d.fallback(len);
            }
            let Some(v) = d.imm(after_op + 1 + m.len, 1) else {
                return d.fallback(bytes.len());
            };
            d.done(
                len,
                format!("roundsd xmm{}, xmm{code}, {}", m.reg, v & 0xFF),
                vec![],
            )
        }
        _ => d.fallback(after_op),
    }
}

fn is_label_name(s: &str) -> bool {
    !s.is_empty()
        && s.chars()
            .all(|c| c.is_alphanumeric() || c == '_' || c == '.')
        && !s.chars().next().unwrap().is_ascii_digit()
}

/// Disassemble a YEV-produced (or any x86-64) ELF into assembler
/// source that re-assembles to the same section bytes.
pub fn disassemble_elf(bytes: &[u8]) -> Result<Disasm, String> {
    let info = parse_elf(bytes)?;
    // First pass: linear decode of .text.
    struct Raw {
        offset: usize,
        len: usize,
        text: Option<String>,
        refs: Vec<u64>,
    }
    let mut raws: Vec<Raw> = Vec::new();
    let mut boundaries: HashSet<usize> = HashSet::new();
    let mut pos = 0usize;
    while pos < info.text.len() {
        boundaries.insert(pos);
        let dec = decode_one(&info.text[pos..], info.text_addr + pos as u64);
        let len = dec.len.max(1).min(info.text.len() - pos);
        raws.push(Raw {
            offset: pos,
            len,
            text: dec.text,
            refs: dec.refs,
        });
        pos += len;
    }
    boundaries.insert(info.text.len());

    // Which addresses can carry a label?
    let section_of = |addr: u64| -> Option<(&'static str, usize)> {
        let in_range =
            |base: u64, size: usize| base != 0 && addr >= base && addr <= base + size as u64;
        if in_range(info.text_addr, info.text.len()) {
            Some(("text", (addr - info.text_addr) as usize))
        } else if in_range(info.rodata_addr, info.rodata.len()) {
            Some(("rodata", (addr - info.rodata_addr) as usize))
        } else if in_range(info.bss_addr, info.bss_size) {
            Some(("bss", (addr - info.bss_addr) as usize))
        } else {
            None
        }
    };
    let labelable = |addr: u64| -> bool {
        match section_of(addr) {
            Some(("text", off)) => boundaries.contains(&off),
            Some(_) => true,
            None => false,
        }
    };
    // Symbol names win over generated labels.
    let mut symbol_at: HashMap<u64, String> = HashMap::new();
    for (addr, name) in &info.symbols {
        if is_label_name(name) && labelable(*addr) {
            symbol_at.entry(*addr).or_insert_with(|| name.clone());
        }
    }
    let label_name = |addr: u64| -> String {
        symbol_at
            .get(&addr)
            .cloned()
            .unwrap_or_else(|| format!(".Ldis_{addr:x}"))
    };

    // Collect labels: every referenced target plus every symbol.
    let mut labels_at: HashMap<u64, String> = HashMap::new();
    for raw in &raws {
        if raw.text.is_some() && raw.refs.iter().all(|r| labelable(*r)) {
            for r in &raw.refs {
                labels_at.insert(*r, label_name(*r));
            }
        }
    }
    for addr in symbol_at.keys() {
        labels_at.insert(*addr, label_name(*addr));
    }

    let mut out = String::new();
    out.push_str("# disassembly by yevc disasm (YEV assembler syntax)\n");
    out.push_str(&format!(
        "# entry {:#x}, .text {:#x}+{} bytes, .rodata {} bytes, .bss {} bytes\n",
        info.entry,
        info.text_addr,
        info.text.len(),
        info.rodata.len(),
        info.bss_size
    ));
    out.push_str("    .intel_syntax noprefix\n    .text\n");

    let mut instructions = 0usize;
    let mut fallback_bytes = 0usize;
    // A label at a section boundary (end of .text == start of
    // .rodata) must be emitted once; either section computes the
    // same address for it.
    let mut emitted_labels: HashSet<u64> = HashSet::new();
    let mut emit_labels = |out: &mut String, addr: u64| {
        if emitted_labels.insert(addr) {
            if let Some(name) = labels_at.get(&addr) {
                out.push_str(&format!("{name}:\n"));
            }
        }
    };
    for raw in &raws {
        let addr = info.text_addr + raw.offset as u64;
        emit_labels(&mut out, addr);
        let hex: Vec<String> = info.text[raw.offset..raw.offset + raw.len]
            .iter()
            .map(|b| format!("{b:02x}"))
            .collect();
        match &raw.text {
            Some(text) if raw.refs.iter().all(|r| labelable(*r)) => {
                let mut rendered = text.clone();
                for r in &raw.refs {
                    rendered = rendered.replace(&label_token(*r), &label_name(*r));
                }
                out.push_str(&format!(
                    "    {rendered}    # {addr:x}: {}\n",
                    hex.join(" ")
                ));
                instructions += 1;
            }
            _ => {
                let bytes_list: Vec<String> = info.text[raw.offset..raw.offset + raw.len]
                    .iter()
                    .map(|b| b.to_string())
                    .collect();
                out.push_str(&format!(
                    "    .byte {}    # {addr:x}: {}\n",
                    bytes_list.join(", "),
                    hex.join(" ")
                ));
                fallback_bytes += raw.len;
            }
        }
    }
    emit_labels(&mut out, info.text_addr + info.text.len() as u64);

    // .rodata as .byte runs between labels.
    if !info.rodata.is_empty()
        || labels_at
            .keys()
            .any(|a| matches!(section_of(*a), Some(("rodata", _))))
    {
        out.push_str("    .section .rodata\n");
        let mut off = 0usize;
        while off < info.rodata.len() {
            emit_labels(&mut out, info.rodata_addr + off as u64);
            // Chunk up to the next label or 16 bytes.
            let mut end = (off + 16).min(info.rodata.len());
            for a in labels_at.keys() {
                if let Some(("rodata", loff)) = section_of(*a) {
                    if loff > off && loff < end {
                        end = loff;
                    }
                }
            }
            let chunk: Vec<String> = info.rodata[off..end]
                .iter()
                .map(|b| b.to_string())
                .collect();
            out.push_str(&format!("    .byte {}\n", chunk.join(", ")));
            off = end;
        }
        emit_labels(&mut out, info.rodata_addr + info.rodata.len() as u64);
    }
    // .bss as .zero runs between labels.
    if info.bss_size > 0
        || labels_at
            .keys()
            .any(|a| matches!(section_of(*a), Some(("bss", _))))
    {
        out.push_str("    .section .bss\n");
        let mut off = 0usize;
        while off < info.bss_size {
            emit_labels(&mut out, info.bss_addr + off as u64);
            let mut end = info.bss_size;
            for a in labels_at.keys() {
                if let Some(("bss", loff)) = section_of(*a) {
                    if loff > off && loff < end {
                        end = loff;
                    }
                }
            }
            out.push_str(&format!("    .zero {}\n", end - off));
            off = end;
        }
        emit_labels(&mut out, info.bss_addr + info.bss_size as u64);
    }

    Ok(Disasm {
        text: out,
        instructions,
        fallback_bytes,
        labels: labels_at.len(),
    })
}

/// Disassemble, re-assemble, re-link, and check the section bytes and
/// entry point match the original ELF exactly.
pub fn verify_disasm_roundtrip(bytes: &[u8]) -> Result<Disasm, String> {
    let info = parse_elf(bytes)?;
    let dis = disassemble_elf(bytes)?;
    // Entry label: the symbol (or generated label) at the entry point.
    let entry_name = info
        .symbols
        .iter()
        .find(|(addr, name)| *addr == info.entry && is_label_name(name))
        .map(|(_, name)| name.clone())
        .ok_or("no symbol at the entry point; cannot verify round-trip")?;
    let assembled =
        assemble(&dis.text).map_err(|e| format!("re-assembling disassembly failed: {e}"))?;
    let elf = link_elf(&assembled, &entry_name)
        .map_err(|e| format!("re-linking disassembly failed: {e}"))?;
    let again = parse_elf(&elf)?;
    if again.text != info.text {
        let at = again
            .text
            .iter()
            .zip(info.text.iter())
            .position(|(a, b)| a != b)
            .unwrap_or_else(|| again.text.len().min(info.text.len()));
        return Err(format!(
            "round-trip .text mismatch at offset {at} ({} vs {} bytes)",
            again.text.len(),
            info.text.len()
        ));
    }
    if again.rodata != info.rodata {
        return Err(format!(
            "round-trip .rodata mismatch ({} vs {} bytes)",
            again.rodata.len(),
            info.rodata.len()
        ));
    }
    if again.bss_size != info.bss_size {
        return Err(format!(
            "round-trip .bss size mismatch ({} vs {})",
            again.bss_size, info.bss_size
        ));
    }
    if again.entry != info.entry {
        return Err(format!(
            "round-trip entry mismatch ({:#x} vs {:#x})",
            again.entry, info.entry
        ));
    }
    Ok(dis)
}
