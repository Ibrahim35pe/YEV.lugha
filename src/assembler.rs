//! YEV assembler + linker (M3): assembles the Intel-syntax subset that
//! yevc codegen and the YEV runtime emit, and links a static ELF64
//! executable. No system assembler/linker/libc in the build path.

use std::collections::HashMap;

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
    let line = match line.strip_prefix("lock ") {
        Some(rest) => {
            asm.emit1(0xF0);
            rest.trim_start()
        }
        None => line,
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
        ".zero" | ".space" => {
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
        "push" => match &ops[0] {
            Operand::Reg(code, _) => {
                if *code >= 8 {
                    asm.emit1(0x41);
                }
                asm.emit1(0x50 + (code & 7));
            }
            _ => return Err("push needs register".into()),
        },
        "pop" => match &ops[0] {
            Operand::Reg(code, _) => {
                if *code >= 8 {
                    asm.emit1(0x41);
                }
                asm.emit1(0x58 + (code & 7));
            }
            _ => return Err("pop needs register".into()),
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
            _ => return Err("call needs label or register".into()),
        },
        "jmp" => match &ops[0] {
            Operand::Label(l) => {
                asm.emit1(0xE9);
                asm.rel32(l);
            }
            _ => return Err("jmp needs label".into()),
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
        "movsd" => match (&ops[0], &ops[1]) {
            (Operand::Xmm(dst), Operand::Mem(mem)) => {
                asm.emit(&[0xF2, 0x0F, 0x10]);
                asm.modrm_mem(*dst, mem);
            }
            (Operand::Mem(mem), Operand::Xmm(src)) => {
                asm.emit(&[0xF2, 0x0F, 0x11]);
                asm.modrm_mem(*src, mem);
            }
            (Operand::Xmm(dst), Operand::Xmm(src)) => {
                asm.emit(&[0xF2, 0x0F, 0x10]);
                asm.modrm_reg(*dst, *src);
            }
            _ => return Err("unsupported movsd".into()),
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
        "addsd" | "subsd" | "mulsd" | "divsd" => match (&ops[0], &ops[1]) {
            (Operand::Xmm(dst), Operand::Xmm(src)) => {
                let op = match mnemonic {
                    "addsd" => 0x58,
                    "subsd" => 0x5C,
                    "mulsd" => 0x59,
                    _ => 0x5E,
                };
                asm.emit(&[0xF2, 0x0F, op]);
                asm.modrm_reg(*dst, *src);
            }
            _ => return Err(format!("unsupported {mnemonic}")),
        },
        "comisd" => match (&ops[0], &ops[1]) {
            (Operand::Xmm(dst), Operand::Xmm(src)) => {
                asm.emit(&[0x66, 0x0F, 0x2F]);
                asm.modrm_reg(*dst, *src);
            }
            _ => return Err("unsupported comisd".into()),
        },
        "xorpd" | "andpd" => match (&ops[0], &ops[1]) {
            (Operand::Xmm(dst), Operand::Xmm(src)) => {
                asm.emit(&[0x66, 0x0F, if mnemonic == "xorpd" { 0x57 } else { 0x54 }]);
                asm.modrm_reg(*dst, *src);
            }
            _ => return Err(format!("unsupported {mnemonic}")),
        },
        "roundsd" => match (&ops[0], &ops[1], &ops[2]) {
            (Operand::Xmm(dst), Operand::Xmm(src), Operand::Imm(mode)) => {
                asm.emit(&[0x66, 0x0F, 0x3A, 0x0B]);
                asm.modrm_reg(*dst, *src);
                asm.emit1(*mode as u8);
            }
            _ => return Err("unsupported roundsd".into()),
        },
        "cvtsi2sd" => match (&ops[0], &ops[1]) {
            (Operand::Xmm(dst), Operand::Reg(src, _)) => {
                asm.emit(&[0xF2]);
                asm.rex(true, *dst, 0, *src);
                asm.emit(&[0x0F, 0x2A]);
                asm.modrm_reg(*dst, *src);
            }
            _ => return Err("unsupported cvtsi2sd".into()),
        },
        "cvttsd2si" => match (&ops[0], &ops[1]) {
            (Operand::Reg(dst, _), Operand::Xmm(src)) => {
                asm.emit(&[0xF2]);
                asm.rex(true, *dst, 0, *src);
                asm.emit(&[0x0F, 0x2C]);
                asm.modrm_reg(*dst, *src);
            }
            _ => return Err("unsupported cvttsd2si".into()),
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
        "idiv" | "div" | "neg" | "inc" | "dec" => {
            let ext = match mnemonic {
                "idiv" => 7,
                "div" => 6,
                "neg" => 3,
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
                asm.rex(true, 0, x, b);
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
    let shstrtab: &[u8] = b"\0.text\0.rodata\0.bss\0.symtab\0.strtab\0.shstrtab\0";
    // name offsets in shstrtab: .text=1 .rodata=7 .bss=15 .symtab=20 .strtab=28 .shstrtab=36

    let symtab_offset = bss_offset_in_file;
    let strtab_offset = symtab_offset + symtab.len();
    let shstrtab_offset = strtab_offset + strtab.len();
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
    elf.extend_from_slice(&7u16.to_le_bytes()); // shnum
    elf.extend_from_slice(&6u16.to_le_bytes()); // shstrndx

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
    elf.extend_from_slice(shstrtab);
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
        1,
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
        7,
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
        15,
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
    section(
        &mut elf,
        20,
        2,
        0,
        0,
        symtab_offset as u64,
        symtab.len() as u64,
        5,
        1,
        8,
        24,
    );
    section(
        &mut elf,
        28,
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
    section(
        &mut elf,
        36,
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
}
