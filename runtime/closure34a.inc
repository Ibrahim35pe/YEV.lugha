# ==== closure34a logic begin ====
# Closure batch 34 track A: full UTS #46 IDNA processing
# and DNSSEC validation in the x86-64 runtime resolver
# path (shared verbatim by the syscall and libc runtimes;
# the self-host compiler embeds the same block). This
# supersedes the wave-13 declared IDNA subset (ASCII +
# Latin-1/Greek/Cyrillic lowercasing, no mapping table,
# no bidi/joiner/context rules) and the unvalidated
# wave-12 DNS stub.
#
# UTS #46 profile: nontransitional processing (deviation
# characters ß, ς, ZWJ/ZWNJ keep their IDNA2008 meaning),
# STD3 rules on, with one declared deviation kept for
# resolver compatibility: underscore is accepted in
# labels (service names such as _dmarc), as the wave-12
# resolver always allowed. Mapping, IDNA2008 derived
# properties, joining types, bidi classes, combining
# classes and NFC decomposition/composition come from
# the generated tables below (scripts/
# gen_closure34a_tables.py; Python idna package tables +
# unicodedata, verified against that oracle).
#
# DNSSEC profile: validating stub resolver. Queries go
# to the configured nameservers with EDNS DO=1, CD=1
# (the upstream AD bit is never trusted); the chain of
# trust is walked from the root trust anchor (IANA
# KSK-2017 + KSK-2024 DS) through DS/DNSKEY/RRSIG at
# every zone cut, with NSEC/NSEC3 denial of existence,
# wildcard proofs and CNAME/DNAME chasing. Algorithms
# 5, 7, 8, 10, 13, 14, 15; DS digests 1, 2, 4. A proven
# insecure delegation resolves; anything bogus or
# indeterminate fails closed (no addresses). Overrides:
# YEV_DNSSEC=off disables validation (plain wave-12
# stub), YEV_DNSSEC_ANCHOR="zone=tag,alg,digest,hex[;..]"
# replaces the anchor, YEV_DNS_NAMESERVER="ip[:port]"
# replaces the nameserver list. /etc/hosts, localhost
# and IP literals are not DNS and are not validated.
# State is process-global BSS (like yev_w12_last_error);
# resolution is not thread-safe, as before. The only
# exported closure34a symbols are the resolver entry,
# the status builtin, and yev_w34_idna_encode /
# yev_w34_verify_signature for the check harness.

    .section .bss
yev_w34_cps: .zero 8192
yev_w34_cps2: .zero 8192
yev_w34_label: .zero 2048
yev_w34_dnssec_status: .zero 8
yev_w34_dns_port: .zero 8
yev_w34_env_done: .zero 8
yev_w34_dnssec_off: .zero 8
yev_w34_anchor_zone: .zero 256
yev_w34_anchor_zone_len: .zero 8
yev_w34_anchor_ds: .zero 4096
yev_w34_anchor_ds_len: .zero 8
yev_w34_ns_entry: .zero 32
yev_w34_ns_set: .zero 8
    .text

# u24: rdi = ptr -> rax = little-endian u24.
yev_w34_u24:
    movzx eax, byte ptr [rdi]
    movzx ecx, byte ptr [rdi + 1]
    shl rcx, 8
    or rax, rcx
    movzx ecx, byte ptr [rdi + 2]
    shl rcx, 16
    or rax, rcx
    ret

# map_lookup: rdi = cp -> rax = status byte, rdx =
# kindlen byte, rcx = value (sign-extended). Binary
# search over 12-byte entries.
yev_w34_map_lookup:
    push rbx
    push r12
    push r13
    mov rbx, rdi
    xor r12d, r12d
    mov r13, [rip + .Lw34_map_n]
.Lw34_ml_loop:
    cmp r12, r13
    jae .Lw34_ml_miss
    mov rax, r12
    add rax, r13
    shr rax, 1
    mov rcx, rax
    shl rcx, 2
    lea rcx, [rcx + rax * 8]
    lea rdi, [rip + yev_w34_map_table]
    add rdi, rcx
    push rax
    push rdi
    call yev_w34_u24
    pop rdi
    pop rcx
    cmp rbx, rax
    jb .Lw34_ml_left
    push rcx
    push rdi
    lea rdi, [rdi + 3]
    call yev_w34_u24
    pop rdi
    pop rcx
    cmp rbx, rax
    ja .Lw34_ml_right
    movzx eax, byte ptr [rdi + 6]
    movzx edx, byte ptr [rdi + 7]
    mov ecx, [rdi + 8]
    shl rcx, 32
    sar rcx, 32
    jmp .Lw34_ml_ret
.Lw34_ml_left:
    mov r13, rcx
    jmp .Lw34_ml_loop
.Lw34_ml_right:
    lea r12, [rcx + 1]
    jmp .Lw34_ml_loop
.Lw34_ml_miss:
    mov rax, 88
    xor edx, edx
    xor ecx, ecx
.Lw34_ml_ret:
    pop r13
    pop r12
    pop rbx
    ret

# in_ranges: rdi = table, rsi = count, rdx = cp ->
# rax = 1/0. 6-byte entries.
yev_w34_in_ranges:
    push rbx
    push r12
    push r13
    push r14
    mov rbx, rdi
    mov r12, rdx
    xor r13d, r13d
    mov r14, rsi
.Lw34_ir_loop:
    cmp r13, r14
    jae .Lw34_ir_no
    mov rax, r13
    add rax, r14
    shr rax, 1
    mov rcx, rax
    lea rcx, [rcx + rax * 2]
    shl rcx, 1
    lea rdi, [rbx + rcx]
    push rax
    push rdi
    call yev_w34_u24
    pop rdi
    pop rcx
    cmp r12, rax
    jb .Lw34_ir_left
    push rcx
    push rdi
    lea rdi, [rdi + 3]
    call yev_w34_u24
    pop rdi
    pop rcx
    cmp r12, rax
    ja .Lw34_ir_right
    mov rax, 1
    jmp .Lw34_ir_ret
.Lw34_ir_left:
    mov r14, rcx
    jmp .Lw34_ir_loop
.Lw34_ir_right:
    lea r13, [rcx + 1]
    jmp .Lw34_ir_loop
.Lw34_ir_no:
    xor eax, eax
.Lw34_ir_ret:
    pop r14
    pop r13
    pop r12
    pop rbx
    ret

# class_lookup: rdi = table, rsi = count, rdx = cp ->
# rax = class byte or 0. 8-byte entries.
yev_w34_class_lookup:
    push rbx
    push r12
    push r13
    push r14
    mov rbx, rdi
    mov r12, rdx
    xor r13d, r13d
    mov r14, rsi
.Lw34_cl_loop:
    cmp r13, r14
    jae .Lw34_cl_no
    mov rax, r13
    add rax, r14
    shr rax, 1
    lea rdi, [rbx + rax * 8]
    push rax
    push rdi
    call yev_w34_u24
    pop rdi
    pop rcx
    cmp r12, rax
    jb .Lw34_cl_left
    push rcx
    push rdi
    lea rdi, [rdi + 3]
    call yev_w34_u24
    pop rdi
    pop rcx
    cmp r12, rax
    ja .Lw34_cl_right
    movzx eax, byte ptr [rdi + 6]
    jmp .Lw34_cl_ret
.Lw34_cl_left:
    mov r14, rcx
    jmp .Lw34_cl_loop
.Lw34_cl_right:
    lea r13, [rcx + 1]
    jmp .Lw34_cl_loop
.Lw34_cl_no:
    xor eax, eax
.Lw34_cl_ret:
    pop r14
    pop r13
    pop r12
    pop rbx
    ret

# ccc: rdi = cp -> rax = combining class.
yev_w34_ccc:
    mov rdx, rdi
    lea rdi, [rip + yev_w34_ccc_table]
    mov rsi, [rip + .Lw34_ccc_n]
    jmp yev_w34_class_lookup

# bidi: rdi = cp -> rax = bidi class code, 0 when the
# codepoint is unassigned in this Unicode version.
yev_w34_bidi:
    mov rdx, rdi
    lea rdi, [rip + yev_w34_bidi_table]
    mov rsi, [rip + .Lw34_bidi_n]
    jmp yev_w34_class_lookup

# joining: rdi = cp -> rax = joining type letter or 0.
yev_w34_joining:
    mov rdx, rdi
    lea rdi, [rip + yev_w34_joining_table]
    mov rsi, [rip + .Lw34_joining_n]
    jmp yev_w34_class_lookup

# script_is: rdi = table, rsi = count, rdx = cp -> 1/0.
yev_w34_script_is:
    jmp yev_w34_in_ranges

# decomp_lookup: rdi = cp -> rax = pool offset or -1,
# rdx = length. 8-byte entries keyed by cp.
yev_w34_decomp_lookup:
    push rbx
    push r12
    push r13
    mov rbx, rdi
    xor r12d, r12d
    mov r13, [rip + .Lw34_decomp_n]
.Lw34_dl_loop:
    cmp r12, r13
    jae .Lw34_dl_miss
    mov rax, r12
    add rax, r13
    shr rax, 1
    lea rdi, [rip + yev_w34_decomp_table]
    lea rdi, [rdi + rax * 8]
    push rax
    push rdi
    call yev_w34_u24
    pop rdi
    pop rcx
    cmp rbx, rax
    jb .Lw34_dl_left
    ja .Lw34_dl_right
    movzx edx, byte ptr [rdi + 6]
    push rdx
    lea rdi, [rdi + 3]
    call yev_w34_u24
    pop rdx
    jmp .Lw34_dl_ret
.Lw34_dl_left:
    mov r13, rcx
    jmp .Lw34_dl_loop
.Lw34_dl_right:
    lea r12, [rcx + 1]
    jmp .Lw34_dl_loop
.Lw34_dl_miss:
    mov rax, -1
    xor edx, edx
.Lw34_dl_ret:
    pop r13
    pop r12
    pop rbx
    ret

# comp_lookup: rdi = starter, rsi = second -> rax =
# composite cp or -1. 9-byte entries sorted by pair.
yev_w34_comp_lookup:
    push rbx
    push r12
    push r13
    push r14
    mov rbx, rdi
    mov r12, rsi
    xor r13d, r13d
    mov r14, [rip + .Lw34_comp_n]
.Lw34_cp_loop:
    cmp r13, r14
    jae .Lw34_cp_miss
    mov rax, r13
    add rax, r14
    shr rax, 1
    mov rcx, rax
    lea rcx, [rcx + rax * 8]
    lea rdi, [rip + yev_w34_comp_table]
    add rdi, rcx
    push rax
    push rdi
    call yev_w34_u24
    pop rdi
    pop rcx
    cmp rbx, rax
    jb .Lw34_cp_left
    ja .Lw34_cp_right
    push rcx
    push rdi
    lea rdi, [rdi + 3]
    call yev_w34_u24
    pop rdi
    pop rcx
    cmp r12, rax
    jb .Lw34_cp_left
    ja .Lw34_cp_right
    lea rdi, [rdi + 6]
    call yev_w34_u24
    jmp .Lw34_cp_ret
.Lw34_cp_left:
    mov r14, rcx
    jmp .Lw34_cp_loop
.Lw34_cp_right:
    lea r13, [rcx + 1]
    jmp .Lw34_cp_loop
.Lw34_cp_miss:
    mov rax, -1
.Lw34_cp_ret:
    pop r14
    pop r13
    pop r12
    pop rbx
    ret

# nfc: rdi = in cps (u32), rsi = len, rdx = out cps,
# rcx = cap -> rax = out len or -1. Full NFC: canonical
# decomposition (Hangul algorithmic), canonical ordering,
# primary composition.
yev_w34_nfc:
    push rbx
    push r12
    push r13
    push r14
    push r15
    sub rsp, 56
    mov rbx, rdi
    mov r12, rsi
    mov r13, rdx
    mov [rsp + 40], rcx
    xor r14d, r14d
    xor r15d, r15d
.Lw34_nfc_decomp:
    cmp r15, r12
    jae .Lw34_nfc_order
    mov edi, [rbx + r15 * 4]
    cmp rdi, 44032
    jb .Lw34_nfc_decomp_table
    cmp rdi, 55203
    ja .Lw34_nfc_decomp_table
    # Hangul syllable: SIndex = cp - 0xAC00
    mov rax, rdi
    sub rax, 44032
    mov rcx, 588
    xor edx, edx
    div rcx
    # rax = LIndex, rdx = remainder
    mov [rsp], rax
    mov [rsp + 8], rdx
    cmp r14, [rsp + 40]
    jae .Lw34_nfc_fail
    add rax, 4352
    mov [r13 + r14 * 4], eax
    inc r14
    mov rax, [rsp + 8]
    xor edx, edx
    mov rcx, 28
    div rcx
    mov [rsp + 16], rdx
    cmp r14, [rsp + 40]
    jae .Lw34_nfc_fail
    add rax, 4449
    mov [r13 + r14 * 4], eax
    inc r14
    cmp qword ptr [rsp + 16], 0
    je .Lw34_nfc_next
    cmp r14, [rsp + 40]
    jae .Lw34_nfc_fail
    mov rax, [rsp + 16]
    add rax, 4519
    mov [r13 + r14 * 4], eax
    inc r14
    jmp .Lw34_nfc_next
.Lw34_nfc_decomp_table:
    push rdi
    call yev_w34_decomp_lookup
    pop rdi
    cmp rax, -1
    je .Lw34_nfc_single
    # copy rdx cps from pool at offset rax
    mov [rsp], rax
    mov [rsp + 8], rdx
    xor ecx, ecx
.Lw34_nfc_copy:
    cmp rcx, [rsp + 8]
    jae .Lw34_nfc_next
    cmp r14, [rsp + 40]
    jae .Lw34_nfc_fail
    mov rax, [rsp]
    add rax, rcx
    lea rax, [rax + rax * 2]
    lea rdi, [rip + yev_w34_decomp_pool]
    add rdi, rax
    push rcx
    call yev_w34_u24
    pop rcx
    mov [r13 + r14 * 4], eax
    inc r14
    inc rcx
    jmp .Lw34_nfc_copy
.Lw34_nfc_single:
    cmp r14, [rsp + 40]
    jae .Lw34_nfc_fail
    mov [r13 + r14 * 4], edi
    inc r14
.Lw34_nfc_next:
    inc r15
    jmp .Lw34_nfc_decomp
.Lw34_nfc_order:
    # Stable insertion sort by ccc (canonical ordering):
    # bubble each element left while prev ccc > its ccc
    # and its ccc != 0.
    mov r15, 1
.Lw34_nfc_ord_i:
    cmp r15, r14
    jae .Lw34_nfc_compose
    mov edi, [r13 + r15 * 4]
    call yev_w34_ccc
    test rax, rax
    jz .Lw34_nfc_ord_next
    mov [rsp], rax
    mov rax, r15
    mov [rsp + 8], rax
.Lw34_nfc_ord_j:
    cmp qword ptr [rsp + 8], 0
    je .Lw34_nfc_ord_next
    mov rax, [rsp + 8]
    dec rax
    mov edi, [r13 + rax * 4]
    call yev_w34_ccc
    cmp rax, [rsp]
    jbe .Lw34_nfc_ord_next
    # swap [j-1] and [j]
    mov rax, [rsp + 8]
    mov ecx, [r13 + rax * 4]
    dec rax
    mov edx, [r13 + rax * 4]
    mov [r13 + rax * 4], ecx
    inc rax
    mov [r13 + rax * 4], edx
    dec qword ptr [rsp + 8]
    jmp .Lw34_nfc_ord_j
.Lw34_nfc_ord_next:
    inc r15
    jmp .Lw34_nfc_ord_i
.Lw34_nfc_compose:
    # Composition in place: r15 = read idx, [rsp+24] =
    # write len, [rsp+32] = last starter write idx or -1,
    # [rsp+48] = last ccc seen since starter.
    xor r15d, r15d
    mov qword ptr [rsp + 24], 0
    mov qword ptr [rsp + 32], -1
    mov qword ptr [rsp + 48], 0
.Lw34_nfc_comp_loop:
    cmp r15, r14
    jae .Lw34_nfc_done
    mov edi, [r13 + r15 * 4]
    mov [rsp], rdi
    call yev_w34_ccc
    mov [rsp + 8], rax
    cmp qword ptr [rsp + 32], -1
    je .Lw34_nfc_comp_emit
    # Hangul composition first.
    mov rax, [rsp + 32]
    mov edi, [r13 + rax * 4]
    cmp rdi, 4352
    jb .Lw34_nfc_comp_table
    cmp rdi, 4370
    ja .Lw34_nfc_comp_lv
    mov rax, [rsp]
    cmp rax, 4449
    jb .Lw34_nfc_comp_table
    cmp rax, 4469
    ja .Lw34_nfc_comp_table
    # L + V -> LV syllable (only if not blocked: last
    # ccc must be 0, which holds right after a starter)
    cmp qword ptr [rsp + 48], 0
    jne .Lw34_nfc_comp_table
    sub rdi, 4352
    mov rax, rdi
    mov rcx, 588
    imul rax, rcx
    mov rcx, [rsp]
    sub rcx, 4449
    imul rcx, rcx
    # rcx = VIndex * 28: recompute properly below
    mov rcx, [rsp]
    sub rcx, 4449
    mov rdx, rcx
    shl rcx, 5
    sub rcx, rdx
    sub rcx, rdx
    sub rcx, rdx
    sub rcx, rdx
    add rax, rcx
    add rax, 44032
    mov rcx, [rsp + 32]
    mov [r13 + rcx * 4], eax
    jmp .Lw34_nfc_comp_next
.Lw34_nfc_comp_lv:
    cmp rdi, 44032
    jb .Lw34_nfc_comp_table
    cmp rdi, 55203
    ja .Lw34_nfc_comp_table
    mov rax, rdi
    sub rax, 44032
    xor edx, edx
    mov rcx, 28
    div rcx
    test rdx, rdx
    jnz .Lw34_nfc_comp_table
    mov rax, [rsp]
    cmp rax, 4520
    jb .Lw34_nfc_comp_table
    cmp rax, 4546
    ja .Lw34_nfc_comp_table
    cmp qword ptr [rsp + 48], 0
    jne .Lw34_nfc_comp_table
    mov rax, [rsp]
    sub rax, 4519
    add rax, rdi
    mov rcx, [rsp + 32]
    mov [r13 + rcx * 4], eax
    jmp .Lw34_nfc_comp_next
.Lw34_nfc_comp_table:
    # Blocked if last ccc >= this ccc (and this ccc != 0
    # or last ccc != 0): standard composition rule.
    cmp qword ptr [rsp + 48], 0
    je .Lw34_nfc_comp_try
    mov rax, [rsp + 48]
    cmp rax, [rsp + 8]
    jae .Lw34_nfc_comp_emit
.Lw34_nfc_comp_try:
    mov rax, [rsp + 32]
    mov edi, [r13 + rax * 4]
    mov rsi, [rsp]
    call yev_w34_comp_lookup
    cmp rax, -1
    je .Lw34_nfc_comp_emit
    mov rcx, [rsp + 32]
    mov [r13 + rcx * 4], eax
    jmp .Lw34_nfc_comp_next
.Lw34_nfc_comp_emit:
    mov rax, [rsp + 24]
    mov rcx, [rsp]
    mov [r13 + rax * 4], ecx
    cmp qword ptr [rsp + 8], 0
    jne .Lw34_nfc_comp_emit_cc
    mov [rsp + 32], rax
.Lw34_nfc_comp_emit_cc:
    mov rax, [rsp + 8]
    mov [rsp + 48], rax
    inc qword ptr [rsp + 24]
.Lw34_nfc_comp_next:
    inc r15
    jmp .Lw34_nfc_comp_loop
.Lw34_nfc_done:
    mov rax, [rsp + 24]
    jmp .Lw34_nfc_ret
.Lw34_nfc_fail:
    mov rax, -1
.Lw34_nfc_ret:
    add rsp, 56
    pop r15
    pop r14
    pop r13
    pop r12
    pop rbx
    ret

# contexto_ok: rdi = cps, rsi = len, rdx = pos -> 1/0.
# RFC 5892 CONTEXTO rules as in the idna oracle.
yev_w34_contexto_ok:
    push rbx
    push r12
    push r13
    push r14
    mov rbx, rdi
    mov r12, rsi
    mov r13, rdx
    mov eax, [rbx + r13 * 4]
    cmp rax, 183
    je .Lw34_co_middot
    cmp rax, 885
    je .Lw34_co_keraia
    cmp rax, 1523
    je .Lw34_co_hebrew
    cmp rax, 1524
    je .Lw34_co_hebrew
    cmp rax, 12539
    je .Lw34_co_katakana
    cmp rax, 1632
    jb .Lw34_co_no
    cmp rax, 1641
    jbe .Lw34_co_arabic_indic
    cmp rax, 1776
    jb .Lw34_co_no
    cmp rax, 1785
    jbe .Lw34_co_extended
    jmp .Lw34_co_no
.Lw34_co_middot:
    test r13, r13
    jz .Lw34_co_no
    lea rax, [r13 + 1]
    cmp rax, r12
    jae .Lw34_co_no
    mov rax, r13
    dec rax
    cmp dword ptr [rbx + rax * 4], 108
    jne .Lw34_co_no
    lea rax, [r13 + 1]
    cmp dword ptr [rbx + rax * 4], 108
    jne .Lw34_co_no
    jmp .Lw34_co_yes
.Lw34_co_keraia:
    lea rax, [r13 + 1]
    cmp rax, r12
    jae .Lw34_co_no
    cmp r12, 1
    jbe .Lw34_co_no
    mov edx, [rbx + rax * 4]
    lea rdi, [rip + yev_w34_script_greek_table]
    mov rsi, [rip + .Lw34_script_greek_n]
    call yev_w34_in_ranges
    jmp .Lw34_co_ret
.Lw34_co_hebrew:
    test r13, r13
    jz .Lw34_co_no
    mov rax, r13
    dec rax
    mov edx, [rbx + rax * 4]
    lea rdi, [rip + yev_w34_script_hebrew_table]
    mov rsi, [rip + .Lw34_script_hebrew_n]
    call yev_w34_in_ranges
    jmp .Lw34_co_ret
.Lw34_co_katakana:
    xor r14d, r14d
.Lw34_co_kat_loop:
    cmp r14, r12
    jae .Lw34_co_no
    mov eax, [rbx + r14 * 4]
    cmp rax, 12539
    je .Lw34_co_kat_next
    mov rdx, rax
    lea rdi, [rip + yev_w34_script_hiragana_table]
    mov rsi, [rip + .Lw34_script_hiragana_n]
    push rdx
    call yev_w34_in_ranges
    pop rdx
    test rax, rax
    jnz .Lw34_co_yes
    lea rdi, [rip + yev_w34_script_katakana_table]
    mov rsi, [rip + .Lw34_script_katakana_n]
    push rdx
    call yev_w34_in_ranges
    pop rdx
    test rax, rax
    jnz .Lw34_co_yes
    lea rdi, [rip + yev_w34_script_han_table]
    mov rsi, [rip + .Lw34_script_han_n]
    call yev_w34_in_ranges
    test rax, rax
    jnz .Lw34_co_yes
.Lw34_co_kat_next:
    inc r14
    jmp .Lw34_co_kat_loop
.Lw34_co_arabic_indic:
    xor r14d, r14d
.Lw34_co_ai_loop:
    cmp r14, r12
    jae .Lw34_co_yes
    mov eax, [rbx + r14 * 4]
    cmp rax, 1776
    jb .Lw34_co_ai_next
    cmp rax, 1785
    jbe .Lw34_co_no
.Lw34_co_ai_next:
    inc r14
    jmp .Lw34_co_ai_loop
.Lw34_co_extended:
    xor r14d, r14d
.Lw34_co_ex_loop:
    cmp r14, r12
    jae .Lw34_co_yes
    mov eax, [rbx + r14 * 4]
    cmp rax, 1632
    jb .Lw34_co_ex_next
    cmp rax, 1641
    jbe .Lw34_co_no
.Lw34_co_ex_next:
    inc r14
    jmp .Lw34_co_ex_loop
.Lw34_co_yes:
    mov rax, 1
    jmp .Lw34_co_ret
.Lw34_co_no:
    xor eax, eax
.Lw34_co_ret:
    pop r14
    pop r13
    pop r12
    pop rbx
    ret

# contextj_ok: rdi = cps, rsi = len, rdx = pos -> 1/0.
# ZWNJ/ZWJ rules (RFC 5892 appendix A).
yev_w34_contextj_ok:
    push rbx
    push r12
    push r13
    push r14
    mov rbx, rdi
    mov r12, rsi
    mov r13, rdx
    mov eax, [rbx + r13 * 4]
    cmp rax, 8204
    je .Lw34_cj_zwnj
    cmp rax, 8205
    je .Lw34_cj_zwj
    xor eax, eax
    jmp .Lw34_cj_ret
.Lw34_cj_zwj:
    test r13, r13
    jz .Lw34_cj_no
    mov rax, r13
    dec rax
    mov edi, [rbx + rax * 4]
    call yev_w34_ccc
    cmp rax, 9
    je .Lw34_cj_yes
    jmp .Lw34_cj_no
.Lw34_cj_zwnj:
    test r13, r13
    jz .Lw34_cj_zwnj_scan
    mov rax, r13
    dec rax
    mov edi, [rbx + rax * 4]
    call yev_w34_ccc
    cmp rax, 9
    je .Lw34_cj_yes
.Lw34_cj_zwnj_scan:
    # Left: skip joining type T; need L or D.
    mov r14, r13
.Lw34_cj_left:
    test r14, r14
    jz .Lw34_cj_no
    dec r14
    mov edi, [rbx + r14 * 4]
    call yev_w34_joining
    cmp rax, 84
    je .Lw34_cj_left
    cmp rax, 76
    je .Lw34_cj_right_init
    cmp rax, 68
    je .Lw34_cj_right_init
    jmp .Lw34_cj_no
.Lw34_cj_right_init:
    lea r14, [r13 + 1]
.Lw34_cj_right:
    cmp r14, r12
    jae .Lw34_cj_no
    mov edi, [rbx + r14 * 4]
    call yev_w34_joining
    cmp rax, 84
    je .Lw34_cj_right_next
    cmp rax, 82
    je .Lw34_cj_yes
    cmp rax, 68
    je .Lw34_cj_yes
    jmp .Lw34_cj_no
.Lw34_cj_right_next:
    inc r14
    jmp .Lw34_cj_right
.Lw34_cj_yes:
    mov rax, 1
    jmp .Lw34_cj_ret
.Lw34_cj_no:
    xor eax, eax
.Lw34_cj_ret:
    pop r14
    pop r13
    pop r12
    pop rbx
    ret

# bidi_ok: rdi = cps, rsi = len -> 1/0. RFC 5893 rules
# as applied by UTS #46 checkBidi (only when the label
# contains an RTL character class R/AL/AN).
yev_w34_bidi_ok:
    push rbx
    push r12
    push r13
    push r14
    push r15
    sub rsp, 24
    mov rbx, rdi
    mov r12, rsi
    xor r13d, r13d
    xor r14d, r14d
.Lw34_bd_scan:
    cmp r13, r12
    jae .Lw34_bd_scanned
    mov edi, [rbx + r13 * 4]
    call yev_w34_bidi
    test rax, rax
    jz .Lw34_bd_no
    cmp rax, 2
    je .Lw34_bd_rtl_found
    cmp rax, 3
    je .Lw34_bd_rtl_found
    cmp rax, 4
    je .Lw34_bd_rtl_found
    inc r13
    jmp .Lw34_bd_scan
.Lw34_bd_rtl_found:
    mov r14, 1
.Lw34_bd_scanned:
    test r14, r14
    jz .Lw34_bd_yes
    mov edi, [rbx]
    call yev_w34_bidi
    cmp rax, 2
    je .Lw34_bd_rtl_label
    cmp rax, 3
    je .Lw34_bd_rtl_label
    cmp rax, 1
    je .Lw34_bd_ltr_label
    jmp .Lw34_bd_no
.Lw34_bd_rtl_label:
    mov qword ptr [rsp], 1
    jmp .Lw34_bd_loop_init
.Lw34_bd_ltr_label:
    mov qword ptr [rsp], 0
.Lw34_bd_loop_init:
    mov qword ptr [rsp + 8], 0
    mov qword ptr [rsp + 16], 0
    xor r13d, r13d
.Lw34_bd_loop:
    cmp r13, r12
    jae .Lw34_bd_end
    mov edi, [rbx + r13 * 4]
    call yev_w34_bidi
    mov r15, rax
    cmp qword ptr [rsp], 1
    je .Lw34_bd_rtl_rules
    # LTR: allowed L EN ES CS ET ON BN NSM (1,5,6,7,8,9,10,11)
    cmp r15, 1
    je .Lw34_bd_ltr_ending
    cmp r15, 5
    je .Lw34_bd_ltr_ending
    cmp r15, 6
    je .Lw34_bd_ltr_mid
    cmp r15, 7
    je .Lw34_bd_ltr_mid
    cmp r15, 8
    je .Lw34_bd_ltr_mid
    cmp r15, 9
    je .Lw34_bd_ltr_mid
    cmp r15, 10
    je .Lw34_bd_ltr_mid
    cmp r15, 11
    je .Lw34_bd_next
    jmp .Lw34_bd_no
.Lw34_bd_ltr_ending:
    mov qword ptr [rsp + 8], 1
    jmp .Lw34_bd_next
.Lw34_bd_ltr_mid:
    mov qword ptr [rsp + 8], 0
    jmp .Lw34_bd_next
.Lw34_bd_rtl_rules:
    # RTL: allowed R AL AN EN ES CS ET ON BN NSM
    cmp r15, 2
    je .Lw34_bd_rtl_ending
    cmp r15, 3
    je .Lw34_bd_rtl_ending
    cmp r15, 4
    je .Lw34_bd_rtl_num
    cmp r15, 5
    je .Lw34_bd_rtl_num
    cmp r15, 6
    je .Lw34_bd_rtl_mid
    cmp r15, 7
    je .Lw34_bd_rtl_mid
    cmp r15, 8
    je .Lw34_bd_rtl_mid
    cmp r15, 9
    je .Lw34_bd_rtl_mid
    cmp r15, 10
    je .Lw34_bd_rtl_mid
    cmp r15, 11
    je .Lw34_bd_next
    jmp .Lw34_bd_no
.Lw34_bd_rtl_ending:
    mov qword ptr [rsp + 8], 1
    jmp .Lw34_bd_next
.Lw34_bd_rtl_num:
    mov qword ptr [rsp + 8], 1
    cmp qword ptr [rsp + 16], 0
    je .Lw34_bd_num_set
    cmp [rsp + 16], r15
    jne .Lw34_bd_no
    jmp .Lw34_bd_next
.Lw34_bd_num_set:
    mov [rsp + 16], r15
    jmp .Lw34_bd_next
.Lw34_bd_rtl_mid:
    mov qword ptr [rsp + 8], 0
.Lw34_bd_next:
    inc r13
    jmp .Lw34_bd_loop
.Lw34_bd_end:
    cmp qword ptr [rsp + 8], 1
    jne .Lw34_bd_no
.Lw34_bd_yes:
    mov rax, 1
    jmp .Lw34_bd_ret
.Lw34_bd_no:
    xor eax, eax
.Lw34_bd_ret:
    add rsp, 24
    pop r15
    pop r14
    pop r13
    pop r12
    pop rbx
    ret

# validate_label: rdi = cps, rsi = len -> 1/0. UTS #46
# validate step for a U-label (already mapped + NFC):
# hyphens, initial combiner, IDNA2008 properties with
# context rules, bidi. Underscore is the one declared
# resolver-compatibility exception.
yev_w34_validate_label:
    push rbx
    push r12
    push r13
    mov rbx, rdi
    mov r12, rsi
    test r12, r12
    jz .Lw34_vl_no
    cmp dword ptr [rbx], 45
    je .Lw34_vl_no
    mov rax, r12
    dec rax
    cmp dword ptr [rbx + rax * 4], 45
    je .Lw34_vl_no
    cmp r12, 4
    jb .Lw34_vl_hyphens_ok
    cmp dword ptr [rbx + 8], 45
    jne .Lw34_vl_hyphens_ok
    cmp dword ptr [rbx + 12], 45
    je .Lw34_vl_no
.Lw34_vl_hyphens_ok:
    mov edx, [rbx]
    lea rdi, [rip + yev_w34_mark_table]
    mov rsi, [rip + .Lw34_mark_n]
    call yev_w34_in_ranges
    test rax, rax
    jnz .Lw34_vl_no
    xor r13d, r13d
.Lw34_vl_loop:
    cmp r13, r12
    jae .Lw34_vl_bidi
    mov eax, [rbx + r13 * 4]
    cmp rax, 95
    je .Lw34_vl_next
    mov rdx, rax
    lea rdi, [rip + yev_w34_pvalid_table]
    mov rsi, [rip + .Lw34_pvalid_n]
    push rdx
    call yev_w34_in_ranges
    pop rdx
    test rax, rax
    jnz .Lw34_vl_next
    lea rdi, [rip + yev_w34_contextj_table]
    mov rsi, [rip + .Lw34_contextj_n]
    push rdx
    call yev_w34_in_ranges
    pop rdx
    test rax, rax
    jz .Lw34_vl_contexto
    mov rdi, rbx
    mov rsi, r12
    mov rdx, r13
    call yev_w34_contextj_ok
    test rax, rax
    jz .Lw34_vl_no
    jmp .Lw34_vl_next
.Lw34_vl_contexto:
    lea rdi, [rip + yev_w34_contexto_table]
    mov rsi, [rip + .Lw34_contexto_n]
    call yev_w34_in_ranges
    test rax, rax
    jz .Lw34_vl_no
    mov rdi, rbx
    mov rsi, r12
    mov rdx, r13
    call yev_w34_contexto_ok
    test rax, rax
    jz .Lw34_vl_no
.Lw34_vl_next:
    inc r13
    jmp .Lw34_vl_loop
.Lw34_vl_bidi:
    mov rdi, rbx
    mov rsi, r12
    call yev_w34_bidi_ok
    jmp .Lw34_vl_ret
.Lw34_vl_no:
    xor eax, eax
.Lw34_vl_ret:
    pop r13
    pop r12
    pop rbx
    ret

# puny_encode: rdi = cps, rsi = len, rdx = out,
# rcx = cap -> rax = out len or -1. RFC 3492 with the
# xn-- prefix; caller validated the label.
yev_w34_puny_encode:
    push rbx
    push r12
    push r13
    push r14
    push r15
    sub rsp, 72
    mov rbx, rdi
    mov r12, rsi
    mov r13, rdx
    mov [rsp + 64], rcx
    cmp rcx, 4
    jb .Lw34_pe_fail
    mov byte ptr [r13], 120
    mov byte ptr [r13 + 1], 110
    mov byte ptr [r13 + 2], 45
    mov byte ptr [r13 + 3], 45
    mov r15, 4
    xor ecx, ecx
    xor r8d, r8d
.Lw34_pe_basic:
    cmp rcx, r12
    jae .Lw34_pe_basic_done
    mov eax, [rbx + rcx * 4]
    cmp rax, 128
    jae .Lw34_pe_basic_next
    cmp r15, [rsp + 64]
    jae .Lw34_pe_fail
    mov [r13 + r15], al
    inc r15
    inc r8
.Lw34_pe_basic_next:
    inc rcx
    jmp .Lw34_pe_basic
.Lw34_pe_basic_done:
    mov [rsp], r8
    test r8, r8
    jz .Lw34_pe_init
    cmp r15, [rsp + 64]
    jae .Lw34_pe_fail
    mov byte ptr [r13 + r15], 45
    inc r15
.Lw34_pe_init:
    mov qword ptr [rsp + 8], 128
    mov qword ptr [rsp + 16], 0
    mov qword ptr [rsp + 24], 72
    mov [rsp + 32], r8
.Lw34_pe_loop:
    mov rax, [rsp + 32]
    cmp rax, r12
    jae .Lw34_pe_done
    mov qword ptr [rsp + 40], -1
    xor ecx, ecx
.Lw34_pe_find_m:
    cmp rcx, r12
    jae .Lw34_pe_m_done
    mov eax, [rbx + rcx * 4]
    cmp rax, [rsp + 8]
    jb .Lw34_pe_m_next
    cmp rax, [rsp + 40]
    jae .Lw34_pe_m_next
    mov [rsp + 40], rax
.Lw34_pe_m_next:
    inc rcx
    jmp .Lw34_pe_find_m
.Lw34_pe_m_done:
    cmp qword ptr [rsp + 40], -1
    je .Lw34_pe_fail
    mov rax, [rsp + 40]
    sub rax, [rsp + 8]
    mov rcx, [rsp + 32]
    inc rcx
    imul rax, rcx
    add [rsp + 16], rax
    mov rax, [rsp + 40]
    mov [rsp + 8], rax
    xor r14d, r14d
.Lw34_pe_each:
    cmp r14, r12
    jae .Lw34_pe_each_done
    mov eax, [rbx + r14 * 4]
    cmp rax, [rsp + 8]
    jb .Lw34_pe_each_inc
    ja .Lw34_pe_each_next
    mov r8, [rsp + 16]
    mov r9, 36
.Lw34_pe_var:
    mov rax, [rsp + 24]
    cmp r9, rax
    jbe .Lw34_pe_var_t1
    mov rax, r9
    sub rax, [rsp + 24]
    cmp rax, 26
    jae .Lw34_pe_var_t26
    mov r10, rax
    jmp .Lw34_pe_var_have_t
.Lw34_pe_var_t1:
    mov r10, 1
    jmp .Lw34_pe_var_have_t
.Lw34_pe_var_t26:
    mov r10, 26
.Lw34_pe_var_have_t:
    cmp r8, r10
    jb .Lw34_pe_var_last
    mov rax, r8
    sub rax, r10
    mov r11, 36
    sub r11, r10
    xor edx, edx
    div r11
    mov r8, rax
    mov rax, rdx
    add rax, r10
    call yev_w13_puny_digit
    cmp r15, [rsp + 64]
    jae .Lw34_pe_fail
    mov [r13 + r15], al
    inc r15
    add r9, 36
    jmp .Lw34_pe_var
.Lw34_pe_var_last:
    mov rax, r8
    call yev_w13_puny_digit
    cmp r15, [rsp + 64]
    jae .Lw34_pe_fail
    mov [r13 + r15], al
    inc r15
    mov rdi, [rsp + 16]
    mov rsi, [rsp + 32]
    inc rsi
    xor edx, edx
    mov rax, [rsp + 32]
    cmp rax, [rsp]
    jne .Lw34_pe_adapt
    mov rdx, 1
.Lw34_pe_adapt:
    call yev_w13_puny_adapt
    mov [rsp + 24], rax
    mov qword ptr [rsp + 16], 0
    inc qword ptr [rsp + 32]
    jmp .Lw34_pe_each_next
.Lw34_pe_each_inc:
    inc qword ptr [rsp + 16]
.Lw34_pe_each_next:
    inc r14
    jmp .Lw34_pe_each
.Lw34_pe_each_done:
    inc qword ptr [rsp + 16]
    inc qword ptr [rsp + 8]
    jmp .Lw34_pe_loop
.Lw34_pe_done:
    cmp r15, 63
    ja .Lw34_pe_fail
    mov rax, r15
    jmp .Lw34_pe_ret
.Lw34_pe_fail:
    mov rax, -1
.Lw34_pe_ret:
    add rsp, 72
    pop r15
    pop r14
    pop r13
    pop r12
    pop rbx
    ret

# puny_decode: rdi = ptr (after xn--), rsi = len,
# rdx = out cps, rcx = cap -> rax = cp count or -1.
# RFC 3492 decode with overflow checks.
yev_w34_puny_decode:
    push rbx
    push r12
    push r13
    push r14
    push r15
    sub rsp, 72
    mov rbx, rdi
    mov r12, rsi
    mov r13, rdx
    mov [rsp + 64], rcx
    # find last '-'
    mov r14, -1
    xor ecx, ecx
.Lw34_pd_scan:
    cmp rcx, r12
    jae .Lw34_pd_scanned
    cmp byte ptr [rbx + rcx], 45
    jne .Lw34_pd_scan_next
    mov r14, rcx
.Lw34_pd_scan_next:
    inc rcx
    jmp .Lw34_pd_scan
.Lw34_pd_scanned:
    xor r15d, r15d
    xor ecx, ecx
    cmp r14, -1
    je .Lw34_pd_init
.Lw34_pd_basic:
    cmp rcx, r14
    jae .Lw34_pd_basic_done
    movzx eax, byte ptr [rbx + rcx]
    cmp rax, 128
    jae .Lw34_pd_fail
    cmp r15, [rsp + 64]
    jae .Lw34_pd_fail
    mov [r13 + r15 * 4], eax
    inc r15
    inc rcx
    jmp .Lw34_pd_basic
.Lw34_pd_basic_done:
    lea rcx, [r14 + 1]
.Lw34_pd_init:
    mov [rsp], rcx
    mov qword ptr [rsp + 8], 128
    mov qword ptr [rsp + 16], 0
    mov qword ptr [rsp + 24], 72
.Lw34_pd_loop:
    mov rax, [rsp]
    cmp rax, r12
    jae .Lw34_pd_done
    mov rax, [rsp + 16]
    mov [rsp + 32], rax
    mov qword ptr [rsp + 40], 1
    mov qword ptr [rsp + 48], 36
.Lw34_pd_var:
    mov rax, [rsp]
    cmp rax, r12
    jae .Lw34_pd_fail
    movzx eax, byte ptr [rbx + rax]
    inc qword ptr [rsp]
    # digit value
    cmp rax, 97
    jb .Lw34_pd_digit_num
    cmp rax, 122
    ja .Lw34_pd_fail
    sub rax, 97
    jmp .Lw34_pd_digit_have
.Lw34_pd_digit_num:
    cmp rax, 65
    jb .Lw34_pd_digit_num2
    cmp rax, 90
    ja .Lw34_pd_fail
    sub rax, 65
    jmp .Lw34_pd_digit_have
.Lw34_pd_digit_num2:
    cmp rax, 48
    jb .Lw34_pd_fail
    cmp rax, 57
    ja .Lw34_pd_fail
    sub rax, 22
.Lw34_pd_digit_have:
    mov rcx, rax
    mov r10, [rsp + 40]
    imul rax, r10
    add [rsp + 16], rax
    cmp qword ptr [rsp + 16], 0x7fffffff
    ja .Lw34_pd_fail
    mov rax, [rsp + 24]
    cmp [rsp + 48], rax
    jbe .Lw34_pd_t1
    mov rax, [rsp + 48]
    sub rax, [rsp + 24]
    cmp rax, 26
    jae .Lw34_pd_t26
    mov r10, rax
    jmp .Lw34_pd_have_t
.Lw34_pd_t1:
    mov r10, 1
    jmp .Lw34_pd_have_t
.Lw34_pd_t26:
    mov r10, 26
.Lw34_pd_have_t:
    cmp rcx, r10
    jb .Lw34_pd_var_done
    mov rax, 36
    sub rax, r10
    mov r11, [rsp + 40]
    imul rax, r11
    mov [rsp + 40], rax
    cmp rax, 0x7fffffff
    ja .Lw34_pd_fail
    add qword ptr [rsp + 48], 36
    jmp .Lw34_pd_var
.Lw34_pd_var_done:
    mov rdi, [rsp + 16]
    sub rdi, [rsp + 32]
    lea rsi, [r15 + 1]
    xor edx, edx
    cmp qword ptr [rsp + 32], 0
    jne .Lw34_pd_adapt
    mov rdx, 1
.Lw34_pd_adapt:
    call yev_w13_puny_adapt
    mov [rsp + 24], rax
    lea rax, [r15 + 1]
    mov rcx, rax
    mov rax, [rsp + 16]
    xor edx, edx
    div rcx
    add [rsp + 8], rax
    cmp qword ptr [rsp + 8], 0x10ffff
    ja .Lw34_pd_fail
    mov rax, [rsp + 16]
    xor edx, edx
    div rcx
    mov [rsp + 16], rdx
    # insert cp [rsp+8] at position [rsp+16]
    cmp r15, [rsp + 64]
    jae .Lw34_pd_fail
    mov rcx, r15
.Lw34_pd_shift:
    cmp rcx, [rsp + 16]
    jbe .Lw34_pd_insert
    mov rax, rcx
    dec rax
    mov eax, [r13 + rax * 4]
    mov [r13 + rcx * 4], eax
    dec rcx
    jmp .Lw34_pd_shift
.Lw34_pd_insert:
    mov rax, [rsp + 16]
    mov ecx, [rsp + 8]
    mov [r13 + rax * 4], ecx
    inc r15
    inc qword ptr [rsp + 16]
    jmp .Lw34_pd_loop
.Lw34_pd_done:
    mov rax, r15
    jmp .Lw34_pd_ret
.Lw34_pd_fail:
    mov rax, -1
.Lw34_pd_ret:
    add rsp, 72
    pop r15
    pop r14
    pop r13
    pop r12
    pop rbx
    ret

# utf8_decode32: rdi = ptr, rsi = len, rdx = out cps,
# rcx = cap -> rax = count or -1 (strict UTF-8).
yev_w34_utf8_decode32:
    push rbx
    push r12
    push r13
    push r14
    push r15
    mov rbx, rdi
    mov r12, rsi
    mov r13, rdx
    mov r14, rcx
    xor r15d, r15d
    xor ecx, ecx
.Lw34_u8_loop:
    cmp rcx, r12
    jae .Lw34_u8_done
    cmp r15, r14
    jae .Lw34_u8_fail
    movzx eax, byte ptr [rbx + rcx]
    cmp rax, 128
    jb .Lw34_u8_1
    cmp rax, 194
    jb .Lw34_u8_fail
    cmp rax, 224
    jb .Lw34_u8_2
    cmp rax, 240
    jb .Lw34_u8_3
    cmp rax, 245
    jb .Lw34_u8_4
    jmp .Lw34_u8_fail
.Lw34_u8_1:
    mov [r13 + r15 * 4], eax
    inc r15
    inc rcx
    jmp .Lw34_u8_loop
.Lw34_u8_2:
    lea r8, [rcx + 2]
    cmp r8, r12
    ja .Lw34_u8_fail
    and rax, 31
    shl rax, 6
    movzx edx, byte ptr [rbx + rcx + 1]
    mov r9, rdx
    and r9, 192
    cmp r9, 128
    jne .Lw34_u8_fail
    and rdx, 63
    or rax, rdx
    cmp rax, 128
    jb .Lw34_u8_fail
    mov [r13 + r15 * 4], eax
    inc r15
    add rcx, 2
    jmp .Lw34_u8_loop
.Lw34_u8_3:
    lea r8, [rcx + 3]
    cmp r8, r12
    ja .Lw34_u8_fail
    and rax, 15
    shl rax, 12
    movzx edx, byte ptr [rbx + rcx + 1]
    mov r9, rdx
    and r9, 192
    cmp r9, 128
    jne .Lw34_u8_fail
    and rdx, 63
    shl rdx, 6
    or rax, rdx
    movzx edx, byte ptr [rbx + rcx + 2]
    mov r9, rdx
    and r9, 192
    cmp r9, 128
    jne .Lw34_u8_fail
    and rdx, 63
    or rax, rdx
    cmp rax, 2048
    jb .Lw34_u8_fail
    cmp rax, 55296
    jb .Lw34_u8_3_ok
    cmp rax, 57344
    jb .Lw34_u8_fail
.Lw34_u8_3_ok:
    mov [r13 + r15 * 4], eax
    inc r15
    add rcx, 3
    jmp .Lw34_u8_loop
.Lw34_u8_4:
    lea r8, [rcx + 4]
    cmp r8, r12
    ja .Lw34_u8_fail
    and rax, 7
    shl rax, 18
    movzx edx, byte ptr [rbx + rcx + 1]
    mov r9, rdx
    and r9, 192
    cmp r9, 128
    jne .Lw34_u8_fail
    and rdx, 63
    shl rdx, 12
    or rax, rdx
    movzx edx, byte ptr [rbx + rcx + 2]
    mov r9, rdx
    and r9, 192
    cmp r9, 128
    jne .Lw34_u8_fail
    and rdx, 63
    shl rdx, 6
    or rax, rdx
    movzx edx, byte ptr [rbx + rcx + 3]
    mov r9, rdx
    and r9, 192
    cmp r9, 128
    jne .Lw34_u8_fail
    and rdx, 63
    or rax, rdx
    cmp rax, 65536
    jb .Lw34_u8_fail
    cmp rax, 1114111
    ja .Lw34_u8_fail
    mov [r13 + r15 * 4], eax
    inc r15
    add rcx, 4
    jmp .Lw34_u8_loop
.Lw34_u8_done:
    mov rax, r15
    jmp .Lw34_u8_ret
.Lw34_u8_fail:
    mov rax, -1
.Lw34_u8_ret:
    pop r15
    pop r14
    pop r13
    pop r12
    pop rbx
    ret

# idna_encode34: rdi = ptr, rsi = len, rdx = out,
# rcx = cap -> rax = out len or -1. Full UTS #46
# processing (map, NFC, break, validate/convert).
# Buffers are BSS; not reentrant.
    .globl yev_w34_idna_encode
yev_w34_idna_encode:
    push rbx
    push r12
    push r13
    push r14
    push r15
    sub rsp, 88
    mov rbx, rdx
    mov r12, rcx
    test rsi, rsi
    jz .Lw34_ie_fail
    cmp rsi, 1024
    ja .Lw34_ie_fail
    lea rdx, [rip + yev_w34_cps]
    mov rcx, 1024
    call yev_w34_utf8_decode32
    cmp rax, -1
    je .Lw34_ie_fail
    mov [rsp], rax
    # Map into cps2.
    xor r13d, r13d
    xor r14d, r14d
.Lw34_ie_map:
    cmp r13, [rsp]
    jae .Lw34_ie_mapped
    lea rax, [rip + yev_w34_cps]
    mov edi, [rax + r13 * 4]
    mov [rsp + 8], rdi
    call yev_w34_map_lookup
    mov [rsp + 16], rax
    mov [rsp + 24], rdx
    mov [rsp + 32], rcx
    cmp rax, 86
    je .Lw34_ie_map_keep
    cmp rax, 68
    je .Lw34_ie_map_keep
    cmp rax, 73
    je .Lw34_ie_map_next
    cmp rax, 77
    je .Lw34_ie_map_replace
    cmp rax, 51
    je .Lw34_ie_map_std3
    jmp .Lw34_ie_fail
.Lw34_ie_map_keep:
    cmp r14, 2048
    jae .Lw34_ie_fail
    lea rax, [rip + yev_w34_cps2]
    mov ecx, [rsp + 8]
    mov [rax + r14 * 4], ecx
    inc r14
    jmp .Lw34_ie_map_next
.Lw34_ie_map_std3:
    mov rax, [rsp + 24]
    and rax, 3
    test rax, rax
    jnz .Lw34_ie_map_replace
    cmp qword ptr [rsp + 8], 95
    je .Lw34_ie_map_keep
    jmp .Lw34_ie_fail
.Lw34_ie_map_replace:
    mov rax, [rsp + 24]
    and rax, 3
    cmp rax, 2
    je .Lw34_ie_map_delta
    cmp rax, 1
    jne .Lw34_ie_fail
    # pool replacement: len = kindlen >> 2
    mov rax, [rsp + 24]
    shr rax, 2
    mov [rsp + 40], rax
    xor r15d, r15d
.Lw34_ie_map_pool:
    cmp r15, [rsp + 40]
    jae .Lw34_ie_map_next
    cmp r14, 2048
    jae .Lw34_ie_fail
    mov rax, [rsp + 32]
    add rax, r15
    lea rax, [rax + rax * 2]
    lea rdi, [rip + yev_w34_map_pool]
    add rdi, rax
    push r15
    call yev_w34_u24
    pop r15
    lea rcx, [rip + yev_w34_cps2]
    mov [rcx + r14 * 4], eax
    inc r14
    inc r15
    jmp .Lw34_ie_map_pool
.Lw34_ie_map_delta:
    cmp r14, 2048
    jae .Lw34_ie_fail
    mov rax, [rsp + 8]
    add rax, [rsp + 32]
    lea rcx, [rip + yev_w34_cps2]
    mov [rcx + r14 * 4], eax
    inc r14
.Lw34_ie_map_next:
    inc r13
    jmp .Lw34_ie_map
.Lw34_ie_mapped:
    test r14, r14
    jz .Lw34_ie_fail
    # NFC cps2 -> cps.
    lea rdi, [rip + yev_w34_cps2]
    mov rsi, r14
    lea rdx, [rip + yev_w34_cps]
    mov rcx, 2048
    call yev_w34_nfc
    cmp rax, -1
    je .Lw34_ie_fail
    mov [rsp], rax
    # Break into labels on '.', convert each.
    xor r13d, r13d
    xor r14d, r14d
    mov qword ptr [rsp + 48], 0
.Lw34_ie_label:
    cmp r13, [rsp]
    jae .Lw34_ie_labels_done
    mov r15, r13
.Lw34_ie_label_scan:
    cmp r15, [rsp]
    jae .Lw34_ie_label_have
    lea rax, [rip + yev_w34_cps]
    cmp dword ptr [rax + r15 * 4], 46
    je .Lw34_ie_label_have
    inc r15
    jmp .Lw34_ie_label_scan
.Lw34_ie_label_have:
    mov rax, r15
    sub rax, r13
    mov [rsp + 56], rax
    test rax, rax
    jz .Lw34_ie_fail
.Lw34_ie_label_convert:
    mov [rsp + 64], r15
    lea rdi, [rip + yev_w34_cps]
    lea rdi, [rdi + r13 * 4]
    mov rsi, [rsp + 56]
    lea rdx, [rbx + r14]
    mov rcx, r12
    sub rcx, r14
    call yev_w34_convert_label
    cmp rax, -1
    je .Lw34_ie_fail
    add r14, rax
    mov r15, [rsp + 64]
    cmp r15, [rsp]
    jae .Lw34_ie_labels_done
    cmp r14, r12
    jae .Lw34_ie_fail
    mov byte ptr [rbx + r14], 46
    inc r14
    lea r13, [r15 + 1]
    cmp r13, [rsp]
    jb .Lw34_ie_label
    # Trailing dot was the separator just emitted; the
    # empty final label is the root marker, done.
    jmp .Lw34_ie_labels_done
.Lw34_ie_labels_done:
    test r14, r14
    jz .Lw34_ie_fail
    cmp r14, 254
    ja .Lw34_ie_fail
    mov rax, r14
    jmp .Lw34_ie_ret
.Lw34_ie_fail:
    mov rax, -1
.Lw34_ie_ret:
    add rsp, 88
    pop r15
    pop r14
    pop r13
    pop r12
    pop rbx
    ret

# convert_label: rdi = cps, rsi = len, rdx = out,
# rcx = cap -> rax = out len or -1.
yev_w34_convert_label:
    push rbx
    push r12
    push r13
    push r14
    push r15
    sub rsp, 128
    mov rbx, rdi
    mov r12, rsi
    mov r13, rdx
    mov [rsp + 120], rcx
    cmp r12, 512
    ja .Lw34_clab_fail
    xor ecx, ecx
    xor r8d, r8d
.Lw34_clab_scan:
    cmp rcx, r12
    jae .Lw34_clab_scanned
    cmp dword ptr [rbx + rcx * 4], 128
    jb .Lw34_clab_scan_next
    mov r8, 1
.Lw34_clab_scan_next:
    inc rcx
    jmp .Lw34_clab_scan
.Lw34_clab_scanned:
    test r8, r8
    jnz .Lw34_clab_unicode
    # ASCII label: LDH + underscore exception, hyphen
    # ends; the '--' at 3-4 rule is the A-label check
    # below, not a rejection here.
    cmp dword ptr [rbx], 45
    je .Lw34_clab_fail
    mov rax, r12
    dec rax
    cmp dword ptr [rbx + rax * 4], 45
    je .Lw34_clab_fail
    xor ecx, ecx
.Lw34_clab_ascii_check:
    cmp rcx, r12
    jae .Lw34_clab_ascii_checked
    mov eax, [rbx + rcx * 4]
    cmp rax, 97
    jb .Lw34_clab_ascii_num
    cmp rax, 122
    jbe .Lw34_clab_ascii_next
    jmp .Lw34_clab_fail
.Lw34_clab_ascii_num:
    cmp rax, 48
    jb .Lw34_clab_ascii_punct
    cmp rax, 57
    jbe .Lw34_clab_ascii_next
    jmp .Lw34_clab_ascii_punct
.Lw34_clab_ascii_punct:
    cmp rax, 45
    je .Lw34_clab_ascii_next
    cmp rax, 95
    je .Lw34_clab_ascii_next
    jmp .Lw34_clab_fail
.Lw34_clab_ascii_next:
    inc rcx
    jmp .Lw34_clab_ascii_check
.Lw34_clab_ascii_checked:
    cmp r12, 63
    ja .Lw34_clab_fail
    cmp r12, [rsp + 120]
    ja .Lw34_clab_fail
    xor ecx, ecx
.Lw34_clab_copy:
    cmp rcx, r12
    jae .Lw34_clab_copied
    mov eax, [rbx + rcx * 4]
    mov [r13 + rcx], al
    inc rcx
    jmp .Lw34_clab_copy
.Lw34_clab_copied:
    cmp r12, 4
    jb .Lw34_clab_ascii_done
    cmp byte ptr [r13], 120
    jne .Lw34_clab_ascii_done_check
    cmp byte ptr [r13 + 1], 110
    jne .Lw34_clab_ascii_done_check
    cmp byte ptr [r13 + 2], 45
    jne .Lw34_clab_ascii_done_check
    cmp byte ptr [r13 + 3], 45
    jne .Lw34_clab_ascii_done
    jmp .Lw34_clab_alabel
.Lw34_clab_ascii_done_check:
    cmp r12, 4
    jb .Lw34_clab_ascii_done
    cmp byte ptr [r13 + 2], 45
    jne .Lw34_clab_ascii_done
    cmp byte ptr [r13 + 3], 45
    je .Lw34_clab_fail
    jmp .Lw34_clab_ascii_done
.Lw34_clab_alabel:
    # A-label: decode, validate U-label, re-encode and
    # require byte equality (no spoofed A-labels).
    lea rdi, [r13 + 4]
    lea rsi, [r12 - 4]
    lea rdx, [rip + yev_w34_label]
    mov rcx, 512
    call yev_w34_puny_decode
    cmp rax, -1
    je .Lw34_clab_fail
    test rax, rax
    jz .Lw34_clab_fail
    mov [rsp], rax
    # Decoded must contain a non-ASCII cp and be NFC.
    lea rdi, [rip + yev_w34_label]
    mov rsi, rax
    lea rdx, [rip + yev_w34_cps2]
    mov rcx, 2048
    call yev_w34_nfc
    cmp rax, [rsp]
    jne .Lw34_clab_fail
    xor ecx, ecx
.Lw34_clab_nfc_cmp:
    cmp rcx, [rsp]
    jae .Lw34_clab_nfc_ok
    lea rax, [rip + yev_w34_label]
    mov eax, [rax + rcx * 4]
    lea rdx, [rip + yev_w34_cps2]
    cmp eax, [rdx + rcx * 4]
    jne .Lw34_clab_fail
    inc rcx
    jmp .Lw34_clab_nfc_cmp
.Lw34_clab_nfc_ok:
    lea rdi, [rip + yev_w34_label]
    mov rsi, [rsp]
    call yev_w34_validate_label
    test rax, rax
    jz .Lw34_clab_fail
    # U-label must not itself be all-ASCII.
    xor ecx, ecx
    xor r8d, r8d
.Lw34_clab_u_scan:
    cmp rcx, [rsp]
    jae .Lw34_clab_u_scanned
    lea rax, [rip + yev_w34_label]
    cmp dword ptr [rax + rcx * 4], 128
    jb .Lw34_clab_u_next
    mov r8, 1
.Lw34_clab_u_next:
    inc rcx
    jmp .Lw34_clab_u_scan
.Lw34_clab_u_scanned:
    test r8, r8
    jz .Lw34_clab_fail
    lea rdi, [rip + yev_w34_label]
    mov rsi, [rsp]
    lea rdx, [rsp + 8]
    mov rcx, 64
    call yev_w34_puny_encode
    cmp rax, r12
    jne .Lw34_clab_fail
    xor ecx, ecx
.Lw34_clab_re_cmp:
    cmp rcx, r12
    jae .Lw34_clab_ascii_done
    movzx eax, byte ptr [rsp + 8 + rcx]
    cmp al, [r13 + rcx]
    jne .Lw34_clab_fail
    inc rcx
    jmp .Lw34_clab_re_cmp
.Lw34_clab_ascii_done:
    mov rax, r12
    jmp .Lw34_clab_ret
.Lw34_clab_unicode:
    mov rdi, rbx
    mov rsi, r12
    call yev_w34_validate_label
    test rax, rax
    jz .Lw34_clab_fail
    mov rdi, rbx
    mov rsi, r12
    mov rdx, r13
    mov rcx, [rsp + 120]
    call yev_w34_puny_encode
    jmp .Lw34_clab_ret
.Lw34_clab_fail:
    mov rax, -1
.Lw34_clab_ret:
    add rsp, 128
    pop r15
    pop r14
    pop r13
    pop r12
    pop rbx
    ret

# ---- DNSSEC cryptography (closure34a) ----
# Hashes and bignum arithmetic for signature validation.
# Bignums are 32-bit little-endian limbs, fixed maximum
# 160 limbs (5120 bits); buffers are BSS slots.

    .section .bss
yev_w34_hash_buf: .zero 131072
yev_w34_bn_a: .zero 640
yev_w34_bn_b: .zero 640
yev_w34_bn_c: .zero 640
yev_w34_bn_d: .zero 640
yev_w34_bn_e: .zero 640
yev_w34_bn_f: .zero 640
yev_w34_bn_g: .zero 640
yev_w34_bn_h: .zero 640
yev_w34_bn_tmp: .zero 1280
yev_w34_bn_tmp2: .zero 1280
yev_w34_bn_limbs: .zero 8
yev_w34_ec_bits: .zero 8
    .text

# be32: rdi = ptr -> rax = big-endian u32.
yev_w34_be32:
    movzx eax, byte ptr [rdi]
    shl rax, 8
    movzx ecx, byte ptr [rdi + 1]
    or rax, rcx
    shl rax, 8
    movzx ecx, byte ptr [rdi + 2]
    or rax, rcx
    shl rax, 8
    movzx ecx, byte ptr [rdi + 3]
    or rax, rcx
    ret

# be64: rdi = ptr -> rax = big-endian u64.
yev_w34_be64:
    push rbx
    xor ebx, ebx
    xor ecx, ecx
.Lw34_be64_loop:
    cmp rcx, 8
    jae .Lw34_be64_done
    shl rbx, 8
    movzx eax, byte ptr [rdi + rcx]
    or rbx, rax
    inc rcx
    jmp .Lw34_be64_loop
.Lw34_be64_done:
    mov rax, rbx
    pop rbx
    ret

# store_be32: rdi = ptr, rsi = value.
yev_w34_store_be32:
    mov rax, rsi
    shr rax, 24
    mov [rdi], al
    mov rax, rsi
    shr rax, 16
    mov [rdi + 1], al
    mov rax, rsi
    shr rax, 8
    mov [rdi + 2], al
    mov rax, rsi
    mov [rdi + 3], al
    ret

# store_be64: rdi = ptr, rsi = value.
yev_w34_store_be64:
    xor ecx, ecx
.Lw34_sb64_loop:
    cmp rcx, 8
    jae .Lw34_sb64_done
    mov rax, rsi
    mov rdx, 7
    sub rdx, rcx
    shl rdx, 3
    push rcx
    mov rcx, rdx
    shr rax, cl
    pop rcx
    mov [rdi + rcx], al
    inc rcx
    jmp .Lw34_sb64_loop
.Lw34_sb64_done:
    ret

# rotr32: rdi = value, rsi = n -> rax.
yev_w34_rotr32:
    mov rax, rdi
    mov rcx, rsi
    shr rax, cl
    mov rdx, rdi
    mov rcx, 32
    sub rcx, rsi
    shl rdx, cl
    or rax, rdx
    mov ecx, eax
    mov rax, rcx
    ret

# rotr64: rdi = value, rsi = n -> rax.
yev_w34_rotr64:
    mov rax, rdi
    mov rcx, rsi
    shr rax, cl
    mov rdx, rdi
    mov rcx, 64
    sub rcx, rsi
    shl rdx, cl
    or rax, rdx
    ret

# hash_pad: rdi = ptr, rsi = len, rdx = block size
# (64/128), rcx = length field size (8/16) -> rax =
# padded length in yev_w34_hash_buf, or -1.
yev_w34_hash_pad:
    push rbx
    push r12
    push r13
    push r14
    mov rbx, rdi
    mov r12, rsi
    mov r13, rdx
    mov r14, rcx
    cmp r12, 130000
    ja .Lw34_hp_fail
    lea rdi, [rip + yev_w34_hash_buf]
    mov rsi, rbx
    mov rdx, r12
    call yev_w12_memcpy
    lea rax, [rip + yev_w34_hash_buf]
    mov byte ptr [rax + r12], 128
    lea rcx, [r12 + 1]
    # total = round up (len + 1 + lenfield) to block
    mov rax, r12
    add rax, 1
    add rax, r14
    add rax, r13
    dec rax
    xor edx, edx
    div r13
    imul rax, r13
    mov rbx, rax
.Lw34_hp_zero:
    cmp rcx, rbx
    jae .Lw34_hp_len
    lea rax, [rip + yev_w34_hash_buf]
    mov byte ptr [rax + rcx], 0
    inc rcx
    jmp .Lw34_hp_zero
.Lw34_hp_len:
    # bit length in the last 8 bytes (inputs < 2^29).
    mov rax, r12
    shl rax, 3
    lea rdi, [rip + yev_w34_hash_buf]
    add rdi, rbx
    sub rdi, 8
    mov rsi, rax
    call yev_w34_store_be64
    mov rax, rbx
    jmp .Lw34_hp_ret
.Lw34_hp_fail:
    mov rax, -1
.Lw34_hp_ret:
    pop r14
    pop r13
    pop r12
    pop rbx
    ret

# sha1: rdi = ptr, rsi = len, rdx = out (20 bytes).
yev_w34_sha1:
    push rbx
    push r12
    push r13
    push r14
    push r15
    sub rsp, 768
    mov [rsp + 728], rdx
    mov rdx, 64
    mov rcx, 8
    call yev_w34_hash_pad
    cmp rax, -1
    je .Lw34_s1_ret
    mov [rsp + 720], rax
    mov eax, 0x67452301
    mov [rsp + 640], rax
    mov eax, 0xefcdab89
    mov [rsp + 648], rax
    mov eax, 0x98badcfe
    mov [rsp + 656], rax
    mov eax, 0x10325476
    mov [rsp + 664], rax
    mov eax, 0xc3d2e1f0
    mov [rsp + 672], rax
    xor r12d, r12d
.Lw34_s1_block:
    cmp r12, [rsp + 720]
    jae .Lw34_s1_out
    xor ecx, ecx
.Lw34_s1_w16:
    cmp rcx, 16
    jae .Lw34_s1_w80
    lea rdi, [rip + yev_w34_hash_buf]
    add rdi, r12
    lea rdi, [rdi + rcx * 4]
    push rcx
    call yev_w34_be32
    pop rcx
    mov [rsp + rcx * 8], rax
    inc rcx
    jmp .Lw34_s1_w16
.Lw34_s1_w80:
    cmp rcx, 80
    jae .Lw34_s1_rounds_init
    mov rax, rcx
    sub rax, 3
    mov rax, [rsp + rax * 8]
    mov rdx, rcx
    sub rdx, 8
    xor rax, [rsp + rdx * 8]
    mov rdx, rcx
    sub rdx, 14
    xor rax, [rsp + rdx * 8]
    mov rdx, rcx
    sub rdx, 16
    xor rax, [rsp + rdx * 8]
    mov rdi, rax
    mov rsi, 31
    push rcx
    call yev_w34_rotr32
    pop rcx
    mov [rsp + rcx * 8], rax
    inc rcx
    jmp .Lw34_s1_w80
.Lw34_s1_rounds_init:
    mov rax, [rsp + 640]
    mov [rsp + 688], rax
    mov rax, [rsp + 648]
    mov [rsp + 696], rax
    mov rax, [rsp + 656]
    mov [rsp + 704], rax
    mov rax, [rsp + 664]
    mov [rsp + 712], rax
    mov rax, [rsp + 672]
    mov [rsp + 736], rax
    xor r13d, r13d
.Lw34_s1_round:
    cmp r13, 80
    jae .Lw34_s1_block_done
    cmp r13, 20
    jb .Lw34_s1_f1
    cmp r13, 40
    jb .Lw34_s1_f2
    cmp r13, 60
    jb .Lw34_s1_f3
    jmp .Lw34_s1_f2
.Lw34_s1_f1:
    mov rax, [rsp + 696]
    and rax, [rsp + 704]
    mov rcx, [rsp + 696]
    xor rcx, -1
    and rcx, [rsp + 712]
    or rax, rcx
    mov r14, 0x5a827999
    jmp .Lw34_s1_temp
.Lw34_s1_f2:
    mov rax, [rsp + 696]
    xor rax, [rsp + 704]
    xor rax, [rsp + 712]
    cmp r13, 40
    jb .Lw34_s1_k2
    mov r14, 0xca62c1d6
    jmp .Lw34_s1_temp
.Lw34_s1_k2:
    mov r14, 0x6ed9eba1
    jmp .Lw34_s1_temp
.Lw34_s1_f3:
    mov rax, [rsp + 696]
    and rax, [rsp + 704]
    mov rcx, [rsp + 696]
    and rcx, [rsp + 712]
    or rax, rcx
    mov rcx, [rsp + 704]
    and rcx, [rsp + 712]
    or rax, rcx
    mov r14, 0x8f1bbcdc
.Lw34_s1_temp:
    mov ecx, eax
    mov [rsp + 744], rcx
    mov rdi, [rsp + 688]
    mov rsi, 27
    call yev_w34_rotr32
    add rax, [rsp + 736]
    add rax, [rsp + r13 * 8]
    add rax, r14
    add rax, [rsp + 744]
    mov ecx, eax
    # rotate registers: e=d, d=c, c=rotr(b,2), b=a, a=temp
    mov rax, [rsp + 712]
    mov [rsp + 736], rax
    mov rax, [rsp + 704]
    mov [rsp + 712], rax
    mov rdi, [rsp + 696]
    mov rsi, 2
    push rcx
    call yev_w34_rotr32
    pop rcx
    mov [rsp + 704], rax
    mov rax, [rsp + 688]
    mov [rsp + 696], rax
    mov [rsp + 688], rcx
    inc r13
    jmp .Lw34_s1_round
.Lw34_s1_block_done:
    mov rax, [rsp + 688]
    add [rsp + 640], rax
    mov ecx, [rsp + 640]
    mov [rsp + 640], rcx
    mov rax, [rsp + 696]
    add [rsp + 648], rax
    mov ecx, [rsp + 648]
    mov [rsp + 648], rcx
    mov rax, [rsp + 704]
    add [rsp + 656], rax
    mov ecx, [rsp + 656]
    mov [rsp + 656], rcx
    mov rax, [rsp + 712]
    add [rsp + 664], rax
    mov ecx, [rsp + 664]
    mov [rsp + 664], rcx
    mov rax, [rsp + 736]
    add [rsp + 672], rax
    mov ecx, [rsp + 672]
    mov [rsp + 672], rcx
    add r12, 64
    jmp .Lw34_s1_block
.Lw34_s1_out:
    xor ecx, ecx
.Lw34_s1_store:
    cmp rcx, 5
    jae .Lw34_s1_ret
    mov rdi, [rsp + 728]
    lea rdi, [rdi + rcx * 4]
    mov rsi, [rsp + rcx * 8 + 640]
    push rcx
    call yev_w34_store_be32
    pop rcx
    inc rcx
    jmp .Lw34_s1_store
.Lw34_s1_ret:
    add rsp, 768
    pop r15
    pop r14
    pop r13
    pop r12
    pop rbx
    ret

# sha256: rdi = ptr, rsi = len, rdx = out (32 bytes).
yev_w34_sha256:
    push rbx
    push r12
    push r13
    push r14
    push r15
    sub rsp, 704
    mov [rsp + 688], rdx
    mov rdx, 64
    mov rcx, 8
    call yev_w34_hash_pad
    cmp rax, -1
    je .Lw34_s2_ret
    mov [rsp + 680], rax
    xor ecx, ecx
.Lw34_s2_h0:
    cmp rcx, 8
    jae .Lw34_s2_blocks_init
    lea rdi, [rip + yev_w34_sha256_h0]
    lea rdi, [rdi + rcx * 4]
    push rcx
    call yev_w34_be32
    pop rcx
    mov [rsp + rcx * 8 + 512], rax
    inc rcx
    jmp .Lw34_s2_h0
.Lw34_s2_blocks_init:
    xor r12d, r12d
.Lw34_s2_block:
    cmp r12, [rsp + 680]
    jae .Lw34_s2_out
    xor ecx, ecx
.Lw34_s2_w16:
    cmp rcx, 16
    jae .Lw34_s2_w64
    lea rdi, [rip + yev_w34_hash_buf]
    add rdi, r12
    lea rdi, [rdi + rcx * 4]
    push rcx
    call yev_w34_be32
    pop rcx
    mov [rsp + rcx * 8], rax
    inc rcx
    jmp .Lw34_s2_w16
.Lw34_s2_w64:
    cmp rcx, 64
    jae .Lw34_s2_rounds_init
    mov [rsp + 696], rcx
    # s0 = rotr(w[i-15],7) ^ rotr(,18) ^ shr(,3)
    mov rax, rcx
    sub rax, 15
    mov rbx, [rsp + rax * 8]
    mov rdi, rbx
    mov rsi, 7
    call yev_w34_rotr32
    mov r14, rax
    mov rdi, rbx
    mov rsi, 18
    call yev_w34_rotr32
    xor r14, rax
    mov rax, rbx
    shr rax, 3
    xor r14, rax
    # s1 = rotr(w[i-2],17) ^ rotr(,19) ^ shr(,10)
    mov rcx, [rsp + 696]
    mov rax, rcx
    sub rax, 2
    mov rbx, [rsp + rax * 8]
    mov rdi, rbx
    mov rsi, 17
    call yev_w34_rotr32
    mov r15, rax
    mov rdi, rbx
    mov rsi, 19
    call yev_w34_rotr32
    xor r15, rax
    mov rax, rbx
    shr rax, 10
    xor r15, rax
    mov rcx, [rsp + 696]
    mov rax, rcx
    sub rax, 16
    mov rax, [rsp + rax * 8]
    add rax, r14
    mov rdx, rcx
    sub rdx, 7
    add rax, [rsp + rdx * 8]
    add rax, r15
    mov ecx, eax
    mov rax, [rsp + 696]
    mov [rsp + rax * 8], rcx
    mov rcx, [rsp + 696]
    inc rcx
    jmp .Lw34_s2_w64
.Lw34_s2_rounds_init:
    xor ecx, ecx
.Lw34_s2_copy_h:
    cmp rcx, 8
    jae .Lw34_s2_rounds
    mov rax, [rsp + rcx * 8 + 512]
    mov [rsp + rcx * 8 + 576], rax
    inc rcx
    jmp .Lw34_s2_copy_h
.Lw34_s2_rounds:
    xor r13d, r13d
.Lw34_s2_round:
    cmp r13, 64
    jae .Lw34_s2_block_done
    # S1 = rotr(e,6)^rotr(e,11)^rotr(e,25); e=[rsp+608]
    mov rbx, [rsp + 608]
    mov rdi, rbx
    mov rsi, 6
    call yev_w34_rotr32
    mov r14, rax
    mov rdi, rbx
    mov rsi, 11
    call yev_w34_rotr32
    xor r14, rax
    mov rdi, rbx
    mov rsi, 25
    call yev_w34_rotr32
    xor r14, rax
    # ch = (e & f) ^ (~e & g)
    mov rax, rbx
    and rax, [rsp + 616]
    mov rcx, rbx
    xor rcx, -1
    and rcx, [rsp + 624]
    xor rax, rcx
    mov ecx, eax
    # temp1 = h + S1 + ch + k[i] + w[i]
    lea rdi, [rip + yev_w34_sha256_k]
    lea rdi, [rdi + r13 * 4]
    push rcx
    call yev_w34_be32
    pop rcx
    add rax, [rsp + 632]
    add rax, r14
    add rax, rcx
    add rax, [rsp + r13 * 8]
    mov ecx, eax
    mov [rsp + 640], rcx
    # S0 = rotr(a,2)^rotr(a,13)^rotr(a,22); a=[rsp+576]
    mov rbx, [rsp + 576]
    mov rdi, rbx
    mov rsi, 2
    call yev_w34_rotr32
    mov r14, rax
    mov rdi, rbx
    mov rsi, 13
    call yev_w34_rotr32
    xor r14, rax
    mov rdi, rbx
    mov rsi, 22
    call yev_w34_rotr32
    xor r14, rax
    # maj = (a&b)^(a&c)^(b&c)
    mov rax, rbx
    and rax, [rsp + 584]
    mov rcx, rbx
    and rcx, [rsp + 592]
    xor rax, rcx
    mov rcx, [rsp + 584]
    and rcx, [rsp + 592]
    xor rax, rcx
    mov ecx, eax
    add rcx, r14
    mov [rsp + 648], rcx
    # shift working vars
    mov rax, [rsp + 624]
    mov [rsp + 632], rax
    mov rax, [rsp + 616]
    mov [rsp + 624], rax
    mov rax, [rsp + 608]
    mov [rsp + 616], rax
    mov rax, [rsp + 600]
    add rax, [rsp + 640]
    mov ecx, eax
    mov [rsp + 608], rcx
    mov rax, [rsp + 592]
    mov [rsp + 600], rax
    mov rax, [rsp + 584]
    mov [rsp + 592], rax
    mov rax, [rsp + 576]
    mov [rsp + 584], rax
    mov rax, [rsp + 640]
    add rax, [rsp + 648]
    mov ecx, eax
    mov [rsp + 576], rcx
    inc r13
    jmp .Lw34_s2_round
.Lw34_s2_block_done:
    xor ecx, ecx
.Lw34_s2_add_h:
    cmp rcx, 8
    jae .Lw34_s2_next_block
    mov rax, [rsp + rcx * 8 + 576]
    add [rsp + rcx * 8 + 512], rax
    mov eax, [rsp + rcx * 8 + 512]
    mov [rsp + rcx * 8 + 512], rax
    inc rcx
    jmp .Lw34_s2_add_h
.Lw34_s2_next_block:
    add r12, 64
    jmp .Lw34_s2_block
.Lw34_s2_out:
    xor ecx, ecx
.Lw34_s2_store:
    cmp rcx, 8
    jae .Lw34_s2_ret
    mov rdi, [rsp + 688]
    lea rdi, [rdi + rcx * 4]
    mov rsi, [rsp + rcx * 8 + 512]
    push rcx
    call yev_w34_store_be32
    pop rcx
    inc rcx
    jmp .Lw34_s2_store
.Lw34_s2_ret:
    add rsp, 704
    pop r15
    pop r14
    pop r13
    pop r12
    pop rbx
    ret

# sha512_core: rdi = ptr, rsi = len, rdx = out,
# rcx = out words (6 for SHA-384, 8 for SHA-512),
# r8 = initial-values table.
yev_w34_sha512_core:
    push rbx
    push r12
    push r13
    push r14
    push r15
    sub rsp, 840
    mov [rsp + 800], rdx
    mov [rsp + 808], rcx
    mov [rsp + 816], r8
    mov rdx, 128
    mov rcx, 16
    call yev_w34_hash_pad
    cmp rax, -1
    je .Lw34_s5_ret
    mov [rsp + 792], rax
    xor ecx, ecx
.Lw34_s5_h0:
    cmp rcx, 8
    jae .Lw34_s5_blocks_init
    mov rdi, [rsp + 816]
    lea rdi, [rdi + rcx * 8]
    push rcx
    call yev_w34_be64
    pop rcx
    mov [rsp + rcx * 8 + 640], rax
    inc rcx
    jmp .Lw34_s5_h0
.Lw34_s5_blocks_init:
    xor r12d, r12d
.Lw34_s5_block:
    cmp r12, [rsp + 792]
    jae .Lw34_s5_out
    xor ecx, ecx
.Lw34_s5_w16:
    cmp rcx, 16
    jae .Lw34_s5_w80
    lea rdi, [rip + yev_w34_hash_buf]
    add rdi, r12
    lea rdi, [rdi + rcx * 8]
    push rcx
    call yev_w34_be64
    pop rcx
    mov [rsp + rcx * 8], rax
    inc rcx
    jmp .Lw34_s5_w16
.Lw34_s5_w80:
    cmp rcx, 80
    jae .Lw34_s5_rounds_init
    mov [rsp + 824], rcx
    mov rax, rcx
    sub rax, 15
    mov rbx, [rsp + rax * 8]
    mov rdi, rbx
    mov rsi, 1
    call yev_w34_rotr64
    mov r14, rax
    mov rdi, rbx
    mov rsi, 8
    call yev_w34_rotr64
    xor r14, rax
    mov rax, rbx
    shr rax, 7
    xor r14, rax
    mov rcx, [rsp + 824]
    mov rax, rcx
    sub rax, 2
    mov rbx, [rsp + rax * 8]
    mov rdi, rbx
    mov rsi, 19
    call yev_w34_rotr64
    mov r15, rax
    mov rdi, rbx
    mov rsi, 61
    call yev_w34_rotr64
    xor r15, rax
    mov rax, rbx
    shr rax, 6
    xor r15, rax
    mov rcx, [rsp + 824]
    mov rax, rcx
    sub rax, 16
    mov rax, [rsp + rax * 8]
    add rax, r14
    mov rdx, rcx
    sub rdx, 7
    add rax, [rsp + rdx * 8]
    add rax, r15
    mov [rsp + rcx * 8], rax
    inc rcx
    jmp .Lw34_s5_w80
.Lw34_s5_rounds_init:
    xor ecx, ecx
.Lw34_s5_copy_h:
    cmp rcx, 8
    jae .Lw34_s5_rounds
    mov rax, [rsp + rcx * 8 + 640]
    mov [rsp + rcx * 8 + 704], rax
    inc rcx
    jmp .Lw34_s5_copy_h
.Lw34_s5_rounds:
    xor r13d, r13d
.Lw34_s5_round:
    cmp r13, 80
    jae .Lw34_s5_block_done
    mov rbx, [rsp + 736]
    mov rdi, rbx
    mov rsi, 14
    call yev_w34_rotr64
    mov r14, rax
    mov rdi, rbx
    mov rsi, 18
    call yev_w34_rotr64
    xor r14, rax
    mov rdi, rbx
    mov rsi, 41
    call yev_w34_rotr64
    xor r14, rax
    mov rax, rbx
    and rax, [rsp + 744]
    mov rcx, rbx
    xor rcx, -1
    and rcx, [rsp + 752]
    xor rax, rcx
    mov [rsp + 768], rax
    lea rdi, [rip + yev_w34_sha512_k]
    lea rdi, [rdi + r13 * 8]
    call yev_w34_be64
    add rax, [rsp + 760]
    add rax, r14
    add rax, [rsp + 768]
    add rax, [rsp + r13 * 8]
    mov [rsp + 768], rax
    mov rbx, [rsp + 704]
    mov rdi, rbx
    mov rsi, 28
    call yev_w34_rotr64
    mov r14, rax
    mov rdi, rbx
    mov rsi, 34
    call yev_w34_rotr64
    xor r14, rax
    mov rdi, rbx
    mov rsi, 39
    call yev_w34_rotr64
    xor r14, rax
    mov rax, rbx
    and rax, [rsp + 712]
    mov rcx, rbx
    and rcx, [rsp + 720]
    xor rax, rcx
    mov rcx, [rsp + 712]
    and rcx, [rsp + 720]
    xor rax, rcx
    add rax, r14
    mov [rsp + 776], rax
    mov rax, [rsp + 752]
    mov [rsp + 760], rax
    mov rax, [rsp + 744]
    mov [rsp + 752], rax
    mov rax, [rsp + 736]
    mov [rsp + 744], rax
    mov rax, [rsp + 728]
    add rax, [rsp + 768]
    mov [rsp + 736], rax
    mov rax, [rsp + 720]
    mov [rsp + 728], rax
    mov rax, [rsp + 712]
    mov [rsp + 720], rax
    mov rax, [rsp + 704]
    mov [rsp + 712], rax
    mov rax, [rsp + 768]
    add rax, [rsp + 776]
    mov [rsp + 704], rax
    inc r13
    jmp .Lw34_s5_round
.Lw34_s5_block_done:
    xor ecx, ecx
.Lw34_s5_add_h:
    cmp rcx, 8
    jae .Lw34_s5_next_block
    mov rax, [rsp + rcx * 8 + 704]
    add [rsp + rcx * 8 + 640], rax
    inc rcx
    jmp .Lw34_s5_add_h
.Lw34_s5_next_block:
    add r12, 128
    jmp .Lw34_s5_block
.Lw34_s5_out:
    xor ecx, ecx
.Lw34_s5_store:
    cmp rcx, [rsp + 808]
    jae .Lw34_s5_ret
    mov rdi, [rsp + 800]
    lea rdi, [rdi + rcx * 8]
    mov rsi, [rsp + rcx * 8 + 640]
    push rcx
    call yev_w34_store_be64
    pop rcx
    inc rcx
    jmp .Lw34_s5_store
.Lw34_s5_ret:
    add rsp, 840
    pop r15
    pop r14
    pop r13
    pop r12
    pop rbx
    ret

# hash: rdi = digest id (1 SHA1, 2 SHA256, 3 SHA384,
# 4 SHA512), rsi = ptr, rdx = len, rcx = out ->
# rax = digest length or -1.
yev_w34_hash:
    push rbx
    push r12
    push r13
    mov rbx, rsi
    mov r12, rdx
    mov r13, rcx
    cmp rdi, 1
    je .Lw34_hash_sha1
    cmp rdi, 2
    je .Lw34_hash_sha256
    cmp rdi, 3
    je .Lw34_hash_sha384
    cmp rdi, 4
    je .Lw34_hash_sha512
    mov rax, -1
    jmp .Lw34_hash_ret
.Lw34_hash_sha1:
    mov rdi, rbx
    mov rsi, r12
    mov rdx, r13
    call yev_w34_sha1
    mov rax, 20
    jmp .Lw34_hash_ret
.Lw34_hash_sha256:
    mov rdi, rbx
    mov rsi, r12
    mov rdx, r13
    call yev_w34_sha256
    mov rax, 32
    jmp .Lw34_hash_ret
.Lw34_hash_sha384:
    mov rdi, rbx
    mov rsi, r12
    mov rdx, r13
    mov rcx, 6
    lea r8, [rip + yev_w34_sha384_h0]
    call yev_w34_sha512_core
    mov rax, 48
    jmp .Lw34_hash_ret
.Lw34_hash_sha512:
    mov rdi, rbx
    mov rsi, r12
    mov rdx, r13
    mov rcx, 8
    lea r8, [rip + yev_w34_sha512_h0]
    call yev_w34_sha512_core
    mov rax, 64
.Lw34_hash_ret:
    pop r13
    pop r12
    pop rbx
    ret

# ---- bignum: 32-bit little-endian limbs, max 160 ----
# bn_zero: rdi = bn.
yev_w34_bn_zero:
    xor ecx, ecx
.Lw34_bnz_loop:
    cmp rcx, 160
    jae .Lw34_bnz_done
    xor eax, eax
    mov [rdi + rcx * 4], eax
    inc rcx
    jmp .Lw34_bnz_loop
.Lw34_bnz_done:
    ret

# bn_copy: rdi = dst, rsi = src.
yev_w34_bn_copy:
    xor ecx, ecx
.Lw34_bnc_loop:
    cmp rcx, 160
    jae .Lw34_bnc_done
    mov eax, [rsi + rcx * 4]
    mov [rdi + rcx * 4], eax
    inc rcx
    jmp .Lw34_bnc_loop
.Lw34_bnc_done:
    ret

# bn_from_bytes: rdi = bn, rsi = ptr, rdx = len
# (big-endian). -> rax = 1 ok / 0 too long.
yev_w34_bn_from_bytes:
    push rbx
    push r12
    push r13
    mov rbx, rdi
    mov r12, rsi
    mov r13, rdx
    cmp r13, 640
    ja .Lw34_bnfb_fail
    mov rdi, rbx
    call yev_w34_bn_zero
    xor ecx, ecx
.Lw34_bnfb_loop:
    cmp rcx, r13
    jae .Lw34_bnfb_ok
    # byte index from end: pos = len-1-rcx, limb = pos/4
    mov rax, r13
    dec rax
    sub rax, rcx
    mov r8, rax
    shr r8, 2
    and rax, 3
    shl rax, 3
    movzx edx, byte ptr [r12 + rcx]
    push rcx
    mov rcx, rax
    shl rdx, cl
    pop rcx
    or [rbx + r8 * 4], edx
    inc rcx
    jmp .Lw34_bnfb_loop
.Lw34_bnfb_ok:
    mov rax, 1
    jmp .Lw34_bnfb_ret
.Lw34_bnfb_fail:
    xor eax, eax
.Lw34_bnfb_ret:
    pop r13
    pop r12
    pop rbx
    ret

# bn_to_bytes: rdi = bn, rsi = out, rdx = len
# (big-endian, zero-padded; caller ensures fit).
yev_w34_bn_to_bytes:
    push rbx
    push r12
    push r13
    mov rbx, rdi
    mov r12, rsi
    mov r13, rdx
    xor ecx, ecx
.Lw34_bntb_loop:
    cmp rcx, r13
    jae .Lw34_bntb_done
    mov rax, r13
    dec rax
    sub rax, rcx
    mov r8, rax
    shr r8, 2
    and rax, 3
    shl rax, 3
    mov edx, [rbx + r8 * 4]
    push rcx
    mov rcx, rax
    shr rdx, cl
    pop rcx
    mov [r12 + rcx], dl
    inc rcx
    jmp .Lw34_bntb_loop
.Lw34_bntb_done:
    pop r13
    pop r12
    pop rbx
    ret

# bn_cmp: rdi = a, rsi = b -> rax = -1/0/1.
yev_w34_bn_cmp:
    mov rcx, [rip + yev_w34_bn_limbs]
    test rcx, rcx
    jnz .Lw34_bncm_have
    mov rcx, 160
.Lw34_bncm_have:
    dec rcx
.Lw34_bncm_loop:
    mov eax, [rdi + rcx * 4]
    cmp eax, [rsi + rcx * 4]
    ja .Lw34_bncm_gt
    jb .Lw34_bncm_lt
    test rcx, rcx
    jz .Lw34_bncm_eq
    dec rcx
    jmp .Lw34_bncm_loop
.Lw34_bncm_gt:
    mov rax, 1
    ret
.Lw34_bncm_lt:
    mov rax, -1
    ret
.Lw34_bncm_eq:
    xor eax, eax
    ret

# bn_is_zero: rdi = bn -> rax = 1/0.
yev_w34_bn_is_zero:
    xor ecx, ecx
.Lw34_bniz_loop:
    cmp rcx, [rip + yev_w34_bn_limbs]
    jae .Lw34_bniz_yes
    cmp dword ptr [rdi + rcx * 4], 0
    jne .Lw34_bniz_no
    inc rcx
    jmp .Lw34_bniz_loop
.Lw34_bniz_yes:
    mov rax, 1
    ret
.Lw34_bniz_no:
    xor eax, eax
    ret

# bn_add: rdi = out, rsi = a, rdx = b (out may alias).
yev_w34_bn_add:
    xor ecx, ecx
    xor r8d, r8d
.Lw34_bna_loop:
    cmp rcx, [rip + yev_w34_bn_limbs]
    jae .Lw34_bna_done
    mov eax, [rsi + rcx * 4]
    add rax, r8
    mov r9d, [rdx + rcx * 4]
    add rax, r9
    mov [rdi + rcx * 4], eax
    mov r8, rax
    shr r8, 32
    inc rcx
    jmp .Lw34_bna_loop
.Lw34_bna_done:
    ret

# bn_sub: rdi = out, rsi = a, rdx = b; requires a >= b.
yev_w34_bn_sub:
    xor ecx, ecx
    xor r8d, r8d
.Lw34_bns_loop:
    cmp rcx, [rip + yev_w34_bn_limbs]
    jae .Lw34_bns_done
    mov eax, [rsi + rcx * 4]
    sub rax, r8
    mov r9d, [rdx + rcx * 4]
    sub rax, r9
    mov [rdi + rcx * 4], eax
    mov r8, rax
    shr r8, 63
    inc rcx
    jmp .Lw34_bns_loop
.Lw34_bns_done:
    ret

# bn_mul: rdi = out (320 limbs), rsi = a, rdx = b.
yev_w34_bn_mul:
    push rbx
    push r12
    push r13
    push r14
    push r15
    mov rbx, rdi
    mov r12, rsi
    mov r13, rdx
    xor ecx, ecx
.Lw34_bnm_zero:
    mov rax, [rip + yev_w34_bn_limbs]
    add rax, rax
    cmp rcx, rax
    jae .Lw34_bnm_outer_init
    xor eax, eax
    mov [rbx + rcx * 4], eax
    inc rcx
    jmp .Lw34_bnm_zero
.Lw34_bnm_outer_init:
    xor r14d, r14d
.Lw34_bnm_outer:
    cmp r14, [rip + yev_w34_bn_limbs]
    jae .Lw34_bnm_done
    cmp dword ptr [r12 + r14 * 4], 0
    je .Lw34_bnm_outer_next
    xor r15d, r15d
    xor ecx, ecx
.Lw34_bnm_inner:
    cmp rcx, [rip + yev_w34_bn_limbs]
    jae .Lw34_bnm_carry
    mov eax, [r12 + r14 * 4]
    mov edx, [r13 + rcx * 4]
    imul rax, rdx
    add rax, r15
    lea r8, [r14 + rcx]
    mov edx, [rbx + r8 * 4]
    add rax, rdx
    mov [rbx + r8 * 4], eax
    mov r15, rax
    shr r15, 32
    inc rcx
    jmp .Lw34_bnm_inner
.Lw34_bnm_carry:
    mov r8, r14
    add r8, [rip + yev_w34_bn_limbs]
.Lw34_bnm_carry_loop:
    test r15, r15
    jz .Lw34_bnm_outer_next
    mov rax, [rip + yev_w34_bn_limbs]
    add rax, rax
    cmp r8, rax
    jae .Lw34_bnm_outer_next
    mov eax, [rbx + r8 * 4]
    add rax, r15
    mov [rbx + r8 * 4], eax
    mov r15, rax
    shr r15, 32
    inc r8
    jmp .Lw34_bnm_carry_loop
.Lw34_bnm_outer_next:
    inc r14
    jmp .Lw34_bnm_outer
.Lw34_bnm_done:
    pop r15
    pop r14
    pop r13
    pop r12
    pop rbx
    ret

# bn_mod: rdi = out (160 limbs), rsi = in (320 limbs),
# rdx = modulus (160 limbs, nonzero). Bit-by-bit long
# division; out may not alias in/modulus.
yev_w34_bn_mod:
    push rbx
    push r12
    push r13
    push r14
    push r15
    sub rsp, 16
    mov rbx, rdi
    mov r12, rsi
    mov r13, rdx
    mov rdi, rbx
    call yev_w34_bn_zero
    mov r14, [rip + yev_w34_bn_limbs]
    add r14, r14
    # Remainder needs limbs+1: shifting a remainder just
    # below a modulus near 2^(32*limbs) overflows limbs.
    inc qword ptr [rip + yev_w34_bn_limbs]
.Lw34_bnmod_limb:
    test r14, r14
    jz .Lw34_bnmod_done
    dec r14
    mov r15, 32
.Lw34_bnmod_bit:
    test r15, r15
    jz .Lw34_bnmod_limb
    dec r15
    # out <<= 1
    xor ecx, ecx
    xor r8d, r8d
.Lw34_bnmod_shl:
    cmp rcx, [rip + yev_w34_bn_limbs]
    jae .Lw34_bnmod_bring
    mov eax, [rbx + rcx * 4]
    mov r9, rax
    shl rax, 1
    or rax, r8
    mov [rbx + rcx * 4], eax
    mov r8, r9
    shr r8, 31
    inc rcx
    jmp .Lw34_bnmod_shl
.Lw34_bnmod_bring:
    mov eax, [r12 + r14 * 4]
    mov rcx, r15
    shr rax, cl
    and rax, 1
    or [rbx], eax
    mov rdi, rbx
    mov rsi, r13
    call yev_w34_bn_cmp
    cmp rax, 0
    jl .Lw34_bnmod_bit
    mov rdi, rbx
    mov rsi, rbx
    mov rdx, r13
    call yev_w34_bn_sub
    jmp .Lw34_bnmod_bit
.Lw34_bnmod_done:
    dec qword ptr [rip + yev_w34_bn_limbs]
    add rsp, 16
    pop r15
    pop r14
    pop r13
    pop r12
    pop rbx
    ret

# bn_modmul: rdi = out, rsi = a, rdx = b, rcx = modulus.
# Uses bn_tmp for the product; out may alias a/b.
yev_w34_bn_modmul:
    push rbx
    push r12
    push r13
    mov rbx, rdi
    mov r12, rdx
    mov r13, rcx
    lea rdi, [rip + yev_w34_bn_tmp]
    # rsi = a already, rdx = b already
    call yev_w34_bn_mul
    mov rdi, rbx
    lea rsi, [rip + yev_w34_bn_tmp]
    mov rdx, r13
    call yev_w34_bn_mod
    pop r13
    pop r12
    pop rbx
    ret

# bn_modadd: rdi = out, rsi = a, rdx = b, rcx = modulus
# (a, b < modulus).
yev_w34_bn_modadd:
    push rbx
    push r12
    mov rbx, rdi
    mov r12, rcx
    # a + b can carry past the precision (modulus near
    # 2^(32*limbs)); work one limb wider.
    inc qword ptr [rip + yev_w34_bn_limbs]
    call yev_w34_bn_add
    mov rdi, rbx
    mov rsi, r12
    call yev_w34_bn_cmp
    cmp rax, 0
    jl .Lw34_bnma_done
    mov rdi, rbx
    mov rsi, rbx
    mov rdx, r12
    call yev_w34_bn_sub
.Lw34_bnma_done:
    dec qword ptr [rip + yev_w34_bn_limbs]
    pop r12
    pop rbx
    ret

# bn_modsub: rdi = out, rsi = a, rdx = b, rcx = modulus.
yev_w34_bn_modsub:
    push rbx
    push r12
    push r13
    inc qword ptr [rip + yev_w34_bn_limbs]
    mov rbx, rdi
    mov r12, rsi
    mov r13, rcx
    mov rsi, rdx
    # cmp a, b: rdi must be a; save b in stack
    push rdx
    mov rdi, r12
    call yev_w34_bn_cmp
    pop rdx
    cmp rax, 0
    jl .Lw34_bnms_wrap
    mov rdi, rbx
    mov rsi, r12
    call yev_w34_bn_sub
    jmp .Lw34_bnms_done
.Lw34_bnms_wrap:
    # out = a + modulus - b, via bn_tmp2 low half
    lea rdi, [rip + yev_w34_bn_tmp2]
    mov rsi, r12
    push rdx
    mov rdx, r13
    call yev_w34_bn_add
    pop rdx
    mov rdi, rbx
    lea rsi, [rip + yev_w34_bn_tmp2]
    call yev_w34_bn_sub
.Lw34_bnms_done:
    dec qword ptr [rip + yev_w34_bn_limbs]
    pop r13
    pop r12
    pop rbx
    ret

# bn_modexp_bytes: rdi = out, rsi = base, rdx = exp ptr,
# rcx = exp len, r8 = modulus. Square-and-multiply.
# Uses bn_e (result) and bn_f (base copy) as scratch;
# out may alias base.
yev_w34_bn_modexp_bytes:
    push rbx
    push r12
    push r13
    push r14
    push r15
    sub rsp, 24
    mov rbx, rdi
    mov r12, rdx
    mov r13, rcx
    mov [rsp], r8
    lea rdi, [rip + yev_w34_bn_f]
    call yev_w34_bn_copy
    lea rdi, [rip + yev_w34_bn_e]
    call yev_w34_bn_zero
    lea rax, [rip + yev_w34_bn_e]
    mov qword ptr [rax], 1
    xor r14d, r14d
.Lw34_bnme_skip:
    cmp r14, r13
    jae .Lw34_bnme_done
    cmp byte ptr [r12 + r14], 0
    jne .Lw34_bnme_byte
    inc r14
    jmp .Lw34_bnme_skip
.Lw34_bnme_byte:
    cmp r14, r13
    jae .Lw34_bnme_done
    mov r15, 8
.Lw34_bnme_bit:
    test r15, r15
    jz .Lw34_bnme_byte_next
    dec r15
    lea rdi, [rip + yev_w34_bn_e]
    mov rsi, rdi
    mov rdx, rdi
    mov rcx, [rsp]
    call yev_w34_bn_modmul
    movzx eax, byte ptr [r12 + r14]
    mov rcx, r15
    shr rax, cl
    and rax, 1
    test rax, rax
    jz .Lw34_bnme_bit
    lea rdi, [rip + yev_w34_bn_e]
    mov rsi, rdi
    lea rdx, [rip + yev_w34_bn_f]
    mov rcx, [rsp]
    call yev_w34_bn_modmul
    jmp .Lw34_bnme_bit
.Lw34_bnme_byte_next:
    inc r14
    jmp .Lw34_bnme_byte
.Lw34_bnme_done:
    mov rdi, rbx
    lea rsi, [rip + yev_w34_bn_e]
    call yev_w34_bn_copy
    add rsp, 24
    pop r15
    pop r14
    pop r13
    pop r12
    pop rbx
    ret

# bn_modexp_bn: rdi = out, rsi = base, rdx = exp bn,
# rcx = modulus. Uses bn_g (exp copy) plus modexp_bytes
# scratch. out may alias base.
yev_w34_bn_modexp_bn:
    push rbx
    push r12
    sub rsp, 680
    mov rbx, rdi
    mov r12, rcx
    mov [rsp + 648], rsi
    mov rdi, rdx
    lea rsi, [rsp]
    mov rdx, 640
    call yev_w34_bn_to_bytes
    mov rdi, rbx
    mov rsi, [rsp + 648]
    lea rdx, [rsp]
    mov rcx, 640
    mov r8, r12
    call yev_w34_bn_modexp_bytes
    add rsp, 680
    pop r12
    pop rbx
    ret

    .section .bss
yev_w34_bn_t0: .zero 640
yev_w34_bn_t1: .zero 640
yev_w34_bn_t2: .zero 640
yev_w34_bn_t3: .zero 640
yev_w34_bn_t4: .zero 640
yev_w34_bn_t5: .zero 640
yev_w34_bn_t6: .zero 640
yev_w34_bn_t7: .zero 640
yev_w34_ec_mod: .zero 8
yev_w34_ec_px: .zero 640
yev_w34_ec_py: .zero 640
yev_w34_ec_pz: .zero 640
yev_w34_ec_qx: .zero 640
yev_w34_ec_qy: .zero 640
yev_w34_ec_qz: .zero 640
yev_w34_ec_rx: .zero 640
yev_w34_ec_ry: .zero 640
yev_w34_ec_rz: .zero 640
    .text

# ec_double: R = 2P (Jacobian, a = -3 curves).
yev_w34_ec_double:
    push rbx
    lea rdi, [rip + yev_w34_ec_pz]
    call yev_w34_bn_is_zero
    test rax, rax
    jnz .Lw34_ecd_inf
    lea rdi, [rip + yev_w34_ec_py]
    call yev_w34_bn_is_zero
    test rax, rax
    jnz .Lw34_ecd_inf
    lea rdi, [rip + yev_w34_bn_t0]
    lea rsi, [rip + yev_w34_ec_pz]
    lea rdx, [rip + yev_w34_ec_pz]
    mov rcx, [rip + yev_w34_ec_mod]
    call yev_w34_bn_modmul
    lea rdi, [rip + yev_w34_bn_t1]
    lea rsi, [rip + yev_w34_ec_py]
    lea rdx, [rip + yev_w34_ec_py]
    mov rcx, [rip + yev_w34_ec_mod]
    call yev_w34_bn_modmul
    lea rdi, [rip + yev_w34_bn_t2]
    lea rsi, [rip + yev_w34_ec_px]
    lea rdx, [rip + yev_w34_bn_t1]
    mov rcx, [rip + yev_w34_ec_mod]
    call yev_w34_bn_modmul
    lea rdi, [rip + yev_w34_bn_t3]
    lea rsi, [rip + yev_w34_ec_px]
    lea rdx, [rip + yev_w34_bn_t0]
    mov rcx, [rip + yev_w34_ec_mod]
    call yev_w34_bn_modsub
    lea rdi, [rip + yev_w34_bn_t4]
    lea rsi, [rip + yev_w34_ec_px]
    lea rdx, [rip + yev_w34_bn_t0]
    mov rcx, [rip + yev_w34_ec_mod]
    call yev_w34_bn_modadd
    lea rdi, [rip + yev_w34_bn_t3]
    lea rsi, [rip + yev_w34_bn_t3]
    lea rdx, [rip + yev_w34_bn_t4]
    mov rcx, [rip + yev_w34_ec_mod]
    call yev_w34_bn_modmul
    lea rdi, [rip + yev_w34_bn_t4]
    lea rsi, [rip + yev_w34_bn_t3]
    lea rdx, [rip + yev_w34_bn_t3]
    mov rcx, [rip + yev_w34_ec_mod]
    call yev_w34_bn_modadd
    lea rdi, [rip + yev_w34_bn_t3]
    lea rsi, [rip + yev_w34_bn_t4]
    lea rdx, [rip + yev_w34_bn_t3]
    mov rcx, [rip + yev_w34_ec_mod]
    call yev_w34_bn_modadd
    lea rdi, [rip + yev_w34_ec_rx]
    lea rsi, [rip + yev_w34_bn_t3]
    lea rdx, [rip + yev_w34_bn_t3]
    mov rcx, [rip + yev_w34_ec_mod]
    call yev_w34_bn_modmul
    lea rdi, [rip + yev_w34_bn_t4]
    lea rsi, [rip + yev_w34_bn_t2]
    lea rdx, [rip + yev_w34_bn_t2]
    mov rcx, [rip + yev_w34_ec_mod]
    call yev_w34_bn_modadd
    lea rdi, [rip + yev_w34_bn_t4]
    lea rsi, [rip + yev_w34_bn_t4]
    lea rdx, [rip + yev_w34_bn_t4]
    mov rcx, [rip + yev_w34_ec_mod]
    call yev_w34_bn_modadd
    lea rdi, [rip + yev_w34_bn_t4]
    lea rsi, [rip + yev_w34_bn_t4]
    lea rdx, [rip + yev_w34_bn_t4]
    mov rcx, [rip + yev_w34_ec_mod]
    call yev_w34_bn_modadd
    lea rdi, [rip + yev_w34_ec_rx]
    lea rsi, [rip + yev_w34_ec_rx]
    lea rdx, [rip + yev_w34_bn_t4]
    mov rcx, [rip + yev_w34_ec_mod]
    call yev_w34_bn_modsub
    lea rdi, [rip + yev_w34_bn_t4]
    lea rsi, [rip + yev_w34_ec_py]
    lea rdx, [rip + yev_w34_ec_pz]
    mov rcx, [rip + yev_w34_ec_mod]
    call yev_w34_bn_modadd
    lea rdi, [rip + yev_w34_bn_t4]
    lea rsi, [rip + yev_w34_bn_t4]
    lea rdx, [rip + yev_w34_bn_t4]
    mov rcx, [rip + yev_w34_ec_mod]
    call yev_w34_bn_modmul
    lea rdi, [rip + yev_w34_bn_t4]
    lea rsi, [rip + yev_w34_bn_t4]
    lea rdx, [rip + yev_w34_bn_t1]
    mov rcx, [rip + yev_w34_ec_mod]
    call yev_w34_bn_modsub
    lea rdi, [rip + yev_w34_ec_rz]
    lea rsi, [rip + yev_w34_bn_t4]
    lea rdx, [rip + yev_w34_bn_t0]
    mov rcx, [rip + yev_w34_ec_mod]
    call yev_w34_bn_modsub
    lea rdi, [rip + yev_w34_bn_t4]
    lea rsi, [rip + yev_w34_bn_t2]
    lea rdx, [rip + yev_w34_bn_t2]
    mov rcx, [rip + yev_w34_ec_mod]
    call yev_w34_bn_modadd
    lea rdi, [rip + yev_w34_bn_t4]
    lea rsi, [rip + yev_w34_bn_t4]
    lea rdx, [rip + yev_w34_bn_t4]
    mov rcx, [rip + yev_w34_ec_mod]
    call yev_w34_bn_modadd
    lea rdi, [rip + yev_w34_bn_t4]
    lea rsi, [rip + yev_w34_bn_t4]
    lea rdx, [rip + yev_w34_ec_rx]
    mov rcx, [rip + yev_w34_ec_mod]
    call yev_w34_bn_modsub
    lea rdi, [rip + yev_w34_bn_t4]
    lea rsi, [rip + yev_w34_bn_t3]
    lea rdx, [rip + yev_w34_bn_t4]
    mov rcx, [rip + yev_w34_ec_mod]
    call yev_w34_bn_modmul
    lea rdi, [rip + yev_w34_bn_t5]
    lea rsi, [rip + yev_w34_bn_t1]
    lea rdx, [rip + yev_w34_bn_t1]
    mov rcx, [rip + yev_w34_ec_mod]
    call yev_w34_bn_modmul
    lea rdi, [rip + yev_w34_bn_t5]
    lea rsi, [rip + yev_w34_bn_t5]
    lea rdx, [rip + yev_w34_bn_t5]
    mov rcx, [rip + yev_w34_ec_mod]
    call yev_w34_bn_modadd
    lea rdi, [rip + yev_w34_bn_t5]
    lea rsi, [rip + yev_w34_bn_t5]
    lea rdx, [rip + yev_w34_bn_t5]
    mov rcx, [rip + yev_w34_ec_mod]
    call yev_w34_bn_modadd
    lea rdi, [rip + yev_w34_bn_t5]
    lea rsi, [rip + yev_w34_bn_t5]
    lea rdx, [rip + yev_w34_bn_t5]
    mov rcx, [rip + yev_w34_ec_mod]
    call yev_w34_bn_modadd
    lea rdi, [rip + yev_w34_ec_ry]
    lea rsi, [rip + yev_w34_bn_t4]
    lea rdx, [rip + yev_w34_bn_t5]
    mov rcx, [rip + yev_w34_ec_mod]
    call yev_w34_bn_modsub
    jmp .Lw34_ecd_ret
.Lw34_ecd_inf:
    lea rdi, [rip + yev_w34_ec_rx]
    call yev_w34_bn_zero
    lea rdi, [rip + yev_w34_ec_ry]
    call yev_w34_bn_zero
    lea rdi, [rip + yev_w34_ec_rz]
    call yev_w34_bn_zero
    lea rax, [rip + yev_w34_ec_ry]
    mov qword ptr [rax], 1
.Lw34_ecd_ret:
    pop rbx
    ret

# ec_add: R = P + Q (Jacobian).
yev_w34_ec_add:
    push rbx
    lea rdi, [rip + yev_w34_ec_pz]
    call yev_w34_bn_is_zero
    test rax, rax
    jnz .Lw34_eca_pinf
    lea rdi, [rip + yev_w34_ec_qz]
    call yev_w34_bn_is_zero
    test rax, rax
    jnz .Lw34_eca_qinf
    lea rdi, [rip + yev_w34_bn_t0]
    lea rsi, [rip + yev_w34_ec_pz]
    lea rdx, [rip + yev_w34_ec_pz]
    mov rcx, [rip + yev_w34_ec_mod]
    call yev_w34_bn_modmul
    lea rdi, [rip + yev_w34_bn_t1]
    lea rsi, [rip + yev_w34_ec_qz]
    lea rdx, [rip + yev_w34_ec_qz]
    mov rcx, [rip + yev_w34_ec_mod]
    call yev_w34_bn_modmul
    lea rdi, [rip + yev_w34_bn_t2]
    lea rsi, [rip + yev_w34_ec_px]
    lea rdx, [rip + yev_w34_bn_t1]
    mov rcx, [rip + yev_w34_ec_mod]
    call yev_w34_bn_modmul
    lea rdi, [rip + yev_w34_bn_t3]
    lea rsi, [rip + yev_w34_ec_qx]
    lea rdx, [rip + yev_w34_bn_t0]
    mov rcx, [rip + yev_w34_ec_mod]
    call yev_w34_bn_modmul
    lea rdi, [rip + yev_w34_bn_t4]
    lea rsi, [rip + yev_w34_ec_py]
    lea rdx, [rip + yev_w34_ec_qz]
    mov rcx, [rip + yev_w34_ec_mod]
    call yev_w34_bn_modmul
    lea rdi, [rip + yev_w34_bn_t4]
    lea rsi, [rip + yev_w34_bn_t4]
    lea rdx, [rip + yev_w34_bn_t1]
    mov rcx, [rip + yev_w34_ec_mod]
    call yev_w34_bn_modmul
    lea rdi, [rip + yev_w34_bn_t5]
    lea rsi, [rip + yev_w34_ec_qy]
    lea rdx, [rip + yev_w34_ec_pz]
    mov rcx, [rip + yev_w34_ec_mod]
    call yev_w34_bn_modmul
    lea rdi, [rip + yev_w34_bn_t5]
    lea rsi, [rip + yev_w34_bn_t5]
    lea rdx, [rip + yev_w34_bn_t0]
    mov rcx, [rip + yev_w34_ec_mod]
    call yev_w34_bn_modmul
    lea rdi, [rip + yev_w34_bn_t6]
    lea rsi, [rip + yev_w34_bn_t3]
    lea rdx, [rip + yev_w34_bn_t2]
    mov rcx, [rip + yev_w34_ec_mod]
    call yev_w34_bn_modsub
    lea rdi, [rip + yev_w34_bn_t6]
    call yev_w34_bn_is_zero
    test rax, rax
    jnz .Lw34_eca_h0
    lea rdi, [rip + yev_w34_bn_t7]
    lea rsi, [rip + yev_w34_bn_t6]
    lea rdx, [rip + yev_w34_bn_t6]
    mov rcx, [rip + yev_w34_ec_mod]
    call yev_w34_bn_modadd
    lea rdi, [rip + yev_w34_bn_t7]
    lea rsi, [rip + yev_w34_bn_t7]
    lea rdx, [rip + yev_w34_bn_t7]
    mov rcx, [rip + yev_w34_ec_mod]
    call yev_w34_bn_modmul
    lea rdi, [rip + yev_w34_bn_t0]
    lea rsi, [rip + yev_w34_bn_t6]
    lea rdx, [rip + yev_w34_bn_t7]
    mov rcx, [rip + yev_w34_ec_mod]
    call yev_w34_bn_modmul
    lea rdi, [rip + yev_w34_bn_t1]
    lea rsi, [rip + yev_w34_bn_t5]
    lea rdx, [rip + yev_w34_bn_t4]
    mov rcx, [rip + yev_w34_ec_mod]
    call yev_w34_bn_modsub
    lea rdi, [rip + yev_w34_bn_t1]
    lea rsi, [rip + yev_w34_bn_t1]
    lea rdx, [rip + yev_w34_bn_t1]
    mov rcx, [rip + yev_w34_ec_mod]
    call yev_w34_bn_modadd
    lea rdi, [rip + yev_w34_bn_t2]
    lea rsi, [rip + yev_w34_bn_t2]
    lea rdx, [rip + yev_w34_bn_t7]
    mov rcx, [rip + yev_w34_ec_mod]
    call yev_w34_bn_modmul
    lea rdi, [rip + yev_w34_ec_rx]
    lea rsi, [rip + yev_w34_bn_t1]
    lea rdx, [rip + yev_w34_bn_t1]
    mov rcx, [rip + yev_w34_ec_mod]
    call yev_w34_bn_modmul
    lea rdi, [rip + yev_w34_ec_rx]
    lea rsi, [rip + yev_w34_ec_rx]
    lea rdx, [rip + yev_w34_bn_t0]
    mov rcx, [rip + yev_w34_ec_mod]
    call yev_w34_bn_modsub
    lea rdi, [rip + yev_w34_bn_t3]
    lea rsi, [rip + yev_w34_bn_t2]
    lea rdx, [rip + yev_w34_bn_t2]
    mov rcx, [rip + yev_w34_ec_mod]
    call yev_w34_bn_modadd
    lea rdi, [rip + yev_w34_ec_rx]
    lea rsi, [rip + yev_w34_ec_rx]
    lea rdx, [rip + yev_w34_bn_t3]
    mov rcx, [rip + yev_w34_ec_mod]
    call yev_w34_bn_modsub
    lea rdi, [rip + yev_w34_bn_t3]
    lea rsi, [rip + yev_w34_bn_t2]
    lea rdx, [rip + yev_w34_ec_rx]
    mov rcx, [rip + yev_w34_ec_mod]
    call yev_w34_bn_modsub
    lea rdi, [rip + yev_w34_bn_t3]
    lea rsi, [rip + yev_w34_bn_t1]
    lea rdx, [rip + yev_w34_bn_t3]
    mov rcx, [rip + yev_w34_ec_mod]
    call yev_w34_bn_modmul
    lea rdi, [rip + yev_w34_bn_t4]
    lea rsi, [rip + yev_w34_bn_t4]
    lea rdx, [rip + yev_w34_bn_t0]
    mov rcx, [rip + yev_w34_ec_mod]
    call yev_w34_bn_modmul
    lea rdi, [rip + yev_w34_bn_t4]
    lea rsi, [rip + yev_w34_bn_t4]
    lea rdx, [rip + yev_w34_bn_t4]
    mov rcx, [rip + yev_w34_ec_mod]
    call yev_w34_bn_modadd
    lea rdi, [rip + yev_w34_ec_ry]
    lea rsi, [rip + yev_w34_bn_t3]
    lea rdx, [rip + yev_w34_bn_t4]
    mov rcx, [rip + yev_w34_ec_mod]
    call yev_w34_bn_modsub
    lea rdi, [rip + yev_w34_bn_t3]
    lea rsi, [rip + yev_w34_ec_pz]
    lea rdx, [rip + yev_w34_ec_pz]
    mov rcx, [rip + yev_w34_ec_mod]
    call yev_w34_bn_modmul
    lea rdi, [rip + yev_w34_bn_t4]
    lea rsi, [rip + yev_w34_ec_qz]
    lea rdx, [rip + yev_w34_ec_qz]
    mov rcx, [rip + yev_w34_ec_mod]
    call yev_w34_bn_modmul
    lea rdi, [rip + yev_w34_bn_t5]
    lea rsi, [rip + yev_w34_ec_pz]
    lea rdx, [rip + yev_w34_ec_qz]
    mov rcx, [rip + yev_w34_ec_mod]
    call yev_w34_bn_modadd
    lea rdi, [rip + yev_w34_bn_t5]
    lea rsi, [rip + yev_w34_bn_t5]
    lea rdx, [rip + yev_w34_bn_t5]
    mov rcx, [rip + yev_w34_ec_mod]
    call yev_w34_bn_modmul
    lea rdi, [rip + yev_w34_bn_t5]
    lea rsi, [rip + yev_w34_bn_t5]
    lea rdx, [rip + yev_w34_bn_t3]
    mov rcx, [rip + yev_w34_ec_mod]
    call yev_w34_bn_modsub
    lea rdi, [rip + yev_w34_bn_t5]
    lea rsi, [rip + yev_w34_bn_t5]
    lea rdx, [rip + yev_w34_bn_t4]
    mov rcx, [rip + yev_w34_ec_mod]
    call yev_w34_bn_modsub
    lea rdi, [rip + yev_w34_ec_rz]
    lea rsi, [rip + yev_w34_bn_t5]
    lea rdx, [rip + yev_w34_bn_t6]
    mov rcx, [rip + yev_w34_ec_mod]
    call yev_w34_bn_modmul
    jmp .Lw34_eca_ret
.Lw34_eca_h0:
    lea rdi, [rip + yev_w34_bn_t1]
    lea rsi, [rip + yev_w34_bn_t5]
    lea rdx, [rip + yev_w34_bn_t4]
    mov rcx, [rip + yev_w34_ec_mod]
    call yev_w34_bn_modsub
    lea rdi, [rip + yev_w34_bn_t1]
    call yev_w34_bn_is_zero
    test rax, rax
    jnz .Lw34_eca_double
    lea rdi, [rip + yev_w34_ec_rx]
    call yev_w34_bn_zero
    lea rdi, [rip + yev_w34_ec_ry]
    call yev_w34_bn_zero
    lea rdi, [rip + yev_w34_ec_rz]
    call yev_w34_bn_zero
    lea rax, [rip + yev_w34_ec_ry]
    mov qword ptr [rax], 1
    jmp .Lw34_eca_ret
.Lw34_eca_double:
    call yev_w34_ec_double
    jmp .Lw34_eca_ret
.Lw34_eca_pinf:
    lea rdi, [rip + yev_w34_ec_rx]
    lea rsi, [rip + yev_w34_ec_qx]
    call yev_w34_bn_copy
    lea rdi, [rip + yev_w34_ec_ry]
    lea rsi, [rip + yev_w34_ec_qy]
    call yev_w34_bn_copy
    lea rdi, [rip + yev_w34_ec_rz]
    lea rsi, [rip + yev_w34_ec_qz]
    call yev_w34_bn_copy
    jmp .Lw34_eca_ret
.Lw34_eca_qinf:
    lea rdi, [rip + yev_w34_ec_rx]
    lea rsi, [rip + yev_w34_ec_px]
    call yev_w34_bn_copy
    lea rdi, [rip + yev_w34_ec_ry]
    lea rsi, [rip + yev_w34_ec_py]
    call yev_w34_bn_copy
    lea rdi, [rip + yev_w34_ec_rz]
    lea rsi, [rip + yev_w34_ec_pz]
    call yev_w34_bn_copy
.Lw34_eca_ret:
    pop rbx
    ret

# ec_copy_r_to_p / r_to_q
yev_w34_ec_r_to_p:
    lea rdi, [rip + yev_w34_ec_px]
    lea rsi, [rip + yev_w34_ec_rx]
    call yev_w34_bn_copy
    lea rdi, [rip + yev_w34_ec_py]
    lea rsi, [rip + yev_w34_ec_ry]
    call yev_w34_bn_copy
    lea rdi, [rip + yev_w34_ec_pz]
    lea rsi, [rip + yev_w34_ec_rz]
    call yev_w34_bn_copy
    ret
yev_w34_ec_r_to_q:
    lea rdi, [rip + yev_w34_ec_qx]
    lea rsi, [rip + yev_w34_ec_rx]
    call yev_w34_bn_copy
    lea rdi, [rip + yev_w34_ec_qy]
    lea rsi, [rip + yev_w34_ec_ry]
    call yev_w34_bn_copy
    lea rdi, [rip + yev_w34_ec_qz]
    lea rsi, [rip + yev_w34_ec_rz]
    call yev_w34_bn_copy
    ret

# ec_scalar_mul: rdi = scalar bn, rsi = x bn,
# rdx = y bn -> R. Modulus in yev_w34_ec_mod.
yev_w34_ec_scalar_mul:
    push rbx
    push r12
    push r13
    push r14
    mov rbx, rdi
    mov r12, rsi
    mov r13, rdx
    lea rdi, [rip + yev_w34_ec_qx]
    mov rsi, r12
    call yev_w34_bn_copy
    lea rdi, [rip + yev_w34_ec_qy]
    mov rsi, r13
    call yev_w34_bn_copy
    lea rdi, [rip + yev_w34_ec_qz]
    call yev_w34_bn_zero
    lea rax, [rip + yev_w34_ec_qz]
    mov qword ptr [rax], 1
    lea rdi, [rip + yev_w34_ec_px]
    call yev_w34_bn_zero
    lea rdi, [rip + yev_w34_ec_py]
    call yev_w34_bn_zero
    lea rdi, [rip + yev_w34_ec_pz]
    call yev_w34_bn_zero
    lea rax, [rip + yev_w34_ec_py]
    mov qword ptr [rax], 1
    mov r14, [rip + yev_w34_ec_bits]
    dec r14
.Lw34_ecsm_bit:
    cmp r14, 0
    jl .Lw34_ecsm_done
    call yev_w34_ec_double
    call yev_w34_ec_r_to_p
    mov rax, r14
    shr rax, 5
    mov eax, [rbx + rax * 4]
    mov rcx, r14
    and rcx, 31
    shr rax, cl
    and rax, 1
    test rax, rax
    jz .Lw34_ecsm_next
    call yev_w34_ec_add
    call yev_w34_ec_r_to_p
.Lw34_ecsm_next:
    dec r14
    jmp .Lw34_ecsm_bit
.Lw34_ecsm_done:
    lea rdi, [rip + yev_w34_ec_rx]
    lea rsi, [rip + yev_w34_ec_px]
    call yev_w34_bn_copy
    lea rdi, [rip + yev_w34_ec_ry]
    lea rsi, [rip + yev_w34_ec_py]
    call yev_w34_bn_copy
    lea rdi, [rip + yev_w34_ec_rz]
    lea rsi, [rip + yev_w34_ec_pz]
    call yev_w34_bn_copy
    pop r14
    pop r13
    pop r12
    pop rbx
    ret

    .section .bss
yev_w34_ed_pt: .zero 640
yev_w34_ed_qt: .zero 640
yev_w34_ed_rt: .zero 640
yev_w34_ed_d_bn: .zero 640
    .text

# ed_add: R = P + Q (extended twisted Edwards,
# modulus/d preset by caller).
yev_w34_ed_add:
    push rbx
    lea rdi, [rip + yev_w34_bn_t0]
    lea rsi, [rip + yev_w34_ec_py]
    lea rdx, [rip + yev_w34_ec_px]
    mov rcx, [rip + yev_w34_ec_mod]
    call yev_w34_bn_modsub
    lea rdi, [rip + yev_w34_bn_t2]
    lea rsi, [rip + yev_w34_ec_qy]
    lea rdx, [rip + yev_w34_ec_qx]
    mov rcx, [rip + yev_w34_ec_mod]
    call yev_w34_bn_modsub
    lea rdi, [rip + yev_w34_bn_t0]
    lea rsi, [rip + yev_w34_bn_t0]
    lea rdx, [rip + yev_w34_bn_t2]
    mov rcx, [rip + yev_w34_ec_mod]
    call yev_w34_bn_modmul
    lea rdi, [rip + yev_w34_bn_t1]
    lea rsi, [rip + yev_w34_ec_py]
    lea rdx, [rip + yev_w34_ec_px]
    mov rcx, [rip + yev_w34_ec_mod]
    call yev_w34_bn_modadd
    lea rdi, [rip + yev_w34_bn_t2]
    lea rsi, [rip + yev_w34_ec_qy]
    lea rdx, [rip + yev_w34_ec_qx]
    mov rcx, [rip + yev_w34_ec_mod]
    call yev_w34_bn_modadd
    lea rdi, [rip + yev_w34_bn_t1]
    lea rsi, [rip + yev_w34_bn_t1]
    lea rdx, [rip + yev_w34_bn_t2]
    mov rcx, [rip + yev_w34_ec_mod]
    call yev_w34_bn_modmul
    lea rdi, [rip + yev_w34_bn_t2]
    lea rsi, [rip + yev_w34_ed_d_bn]
    lea rdx, [rip + yev_w34_ed_pt]
    mov rcx, [rip + yev_w34_ec_mod]
    call yev_w34_bn_modmul
    lea rdi, [rip + yev_w34_bn_t2]
    lea rsi, [rip + yev_w34_bn_t2]
    lea rdx, [rip + yev_w34_ed_qt]
    mov rcx, [rip + yev_w34_ec_mod]
    call yev_w34_bn_modmul
    lea rdi, [rip + yev_w34_bn_t2]
    lea rsi, [rip + yev_w34_bn_t2]
    lea rdx, [rip + yev_w34_bn_t2]
    mov rcx, [rip + yev_w34_ec_mod]
    call yev_w34_bn_modadd
    lea rdi, [rip + yev_w34_bn_t3]
    lea rsi, [rip + yev_w34_ec_pz]
    lea rdx, [rip + yev_w34_ec_qz]
    mov rcx, [rip + yev_w34_ec_mod]
    call yev_w34_bn_modmul
    lea rdi, [rip + yev_w34_bn_t3]
    lea rsi, [rip + yev_w34_bn_t3]
    lea rdx, [rip + yev_w34_bn_t3]
    mov rcx, [rip + yev_w34_ec_mod]
    call yev_w34_bn_modadd
    lea rdi, [rip + yev_w34_bn_t4]
    lea rsi, [rip + yev_w34_bn_t1]
    lea rdx, [rip + yev_w34_bn_t0]
    mov rcx, [rip + yev_w34_ec_mod]
    call yev_w34_bn_modsub
    lea rdi, [rip + yev_w34_bn_t5]
    lea rsi, [rip + yev_w34_bn_t3]
    lea rdx, [rip + yev_w34_bn_t2]
    mov rcx, [rip + yev_w34_ec_mod]
    call yev_w34_bn_modsub
    lea rdi, [rip + yev_w34_bn_t6]
    lea rsi, [rip + yev_w34_bn_t3]
    lea rdx, [rip + yev_w34_bn_t2]
    mov rcx, [rip + yev_w34_ec_mod]
    call yev_w34_bn_modadd
    lea rdi, [rip + yev_w34_bn_t7]
    lea rsi, [rip + yev_w34_bn_t1]
    lea rdx, [rip + yev_w34_bn_t0]
    mov rcx, [rip + yev_w34_ec_mod]
    call yev_w34_bn_modadd
    lea rdi, [rip + yev_w34_ec_rx]
    lea rsi, [rip + yev_w34_bn_t4]
    lea rdx, [rip + yev_w34_bn_t5]
    mov rcx, [rip + yev_w34_ec_mod]
    call yev_w34_bn_modmul
    lea rdi, [rip + yev_w34_ec_ry]
    lea rsi, [rip + yev_w34_bn_t6]
    lea rdx, [rip + yev_w34_bn_t7]
    mov rcx, [rip + yev_w34_ec_mod]
    call yev_w34_bn_modmul
    lea rdi, [rip + yev_w34_ed_rt]
    lea rsi, [rip + yev_w34_bn_t4]
    lea rdx, [rip + yev_w34_bn_t7]
    mov rcx, [rip + yev_w34_ec_mod]
    call yev_w34_bn_modmul
    lea rdi, [rip + yev_w34_ec_rz]
    lea rsi, [rip + yev_w34_bn_t5]
    lea rdx, [rip + yev_w34_bn_t6]
    mov rcx, [rip + yev_w34_ec_mod]
    call yev_w34_bn_modmul
    pop rbx
    ret

# ed_double: R = 2P (extended).
yev_w34_ed_double:
    push rbx
    lea rdi, [rip + yev_w34_bn_t0]
    lea rsi, [rip + yev_w34_ec_px]
    lea rdx, [rip + yev_w34_ec_px]
    mov rcx, [rip + yev_w34_ec_mod]
    call yev_w34_bn_modmul
    lea rdi, [rip + yev_w34_bn_t1]
    lea rsi, [rip + yev_w34_ec_py]
    lea rdx, [rip + yev_w34_ec_py]
    mov rcx, [rip + yev_w34_ec_mod]
    call yev_w34_bn_modmul
    lea rdi, [rip + yev_w34_bn_t2]
    lea rsi, [rip + yev_w34_ec_pz]
    lea rdx, [rip + yev_w34_ec_pz]
    mov rcx, [rip + yev_w34_ec_mod]
    call yev_w34_bn_modmul
    lea rdi, [rip + yev_w34_bn_t2]
    lea rsi, [rip + yev_w34_bn_t2]
    lea rdx, [rip + yev_w34_bn_t2]
    mov rcx, [rip + yev_w34_ec_mod]
    call yev_w34_bn_modadd
    lea rdi, [rip + yev_w34_bn_t3]
    call yev_w34_bn_zero
    lea rdi, [rip + yev_w34_bn_t3]
    lea rsi, [rip + yev_w34_bn_t3]
    lea rdx, [rip + yev_w34_bn_t0]
    mov rcx, [rip + yev_w34_ec_mod]
    call yev_w34_bn_modsub
    lea rdi, [rip + yev_w34_bn_t4]
    lea rsi, [rip + yev_w34_ec_px]
    lea rdx, [rip + yev_w34_ec_py]
    mov rcx, [rip + yev_w34_ec_mod]
    call yev_w34_bn_modadd
    lea rdi, [rip + yev_w34_bn_t4]
    lea rsi, [rip + yev_w34_bn_t4]
    lea rdx, [rip + yev_w34_bn_t4]
    mov rcx, [rip + yev_w34_ec_mod]
    call yev_w34_bn_modmul
    lea rdi, [rip + yev_w34_bn_t4]
    lea rsi, [rip + yev_w34_bn_t4]
    lea rdx, [rip + yev_w34_bn_t0]
    mov rcx, [rip + yev_w34_ec_mod]
    call yev_w34_bn_modsub
    lea rdi, [rip + yev_w34_bn_t4]
    lea rsi, [rip + yev_w34_bn_t4]
    lea rdx, [rip + yev_w34_bn_t1]
    mov rcx, [rip + yev_w34_ec_mod]
    call yev_w34_bn_modsub
    lea rdi, [rip + yev_w34_bn_t5]
    lea rsi, [rip + yev_w34_bn_t3]
    lea rdx, [rip + yev_w34_bn_t1]
    mov rcx, [rip + yev_w34_ec_mod]
    call yev_w34_bn_modadd
    lea rdi, [rip + yev_w34_bn_t6]
    lea rsi, [rip + yev_w34_bn_t5]
    lea rdx, [rip + yev_w34_bn_t2]
    mov rcx, [rip + yev_w34_ec_mod]
    call yev_w34_bn_modsub
    lea rdi, [rip + yev_w34_bn_t7]
    lea rsi, [rip + yev_w34_bn_t3]
    lea rdx, [rip + yev_w34_bn_t1]
    mov rcx, [rip + yev_w34_ec_mod]
    call yev_w34_bn_modsub
    lea rdi, [rip + yev_w34_ec_rx]
    lea rsi, [rip + yev_w34_bn_t4]
    lea rdx, [rip + yev_w34_bn_t6]
    mov rcx, [rip + yev_w34_ec_mod]
    call yev_w34_bn_modmul
    lea rdi, [rip + yev_w34_ec_ry]
    lea rsi, [rip + yev_w34_bn_t5]
    lea rdx, [rip + yev_w34_bn_t7]
    mov rcx, [rip + yev_w34_ec_mod]
    call yev_w34_bn_modmul
    lea rdi, [rip + yev_w34_ed_rt]
    lea rsi, [rip + yev_w34_bn_t4]
    lea rdx, [rip + yev_w34_bn_t7]
    mov rcx, [rip + yev_w34_ec_mod]
    call yev_w34_bn_modmul
    lea rdi, [rip + yev_w34_ec_rz]
    lea rsi, [rip + yev_w34_bn_t6]
    lea rdx, [rip + yev_w34_bn_t5]
    mov rcx, [rip + yev_w34_ec_mod]
    call yev_w34_bn_modmul
    pop rbx
    ret

yev_w34_ed_r_to_p:
    lea rdi, [rip + yev_w34_ec_px]
    lea rsi, [rip + yev_w34_ec_rx]
    call yev_w34_bn_copy
    lea rdi, [rip + yev_w34_ec_py]
    lea rsi, [rip + yev_w34_ec_ry]
    call yev_w34_bn_copy
    lea rdi, [rip + yev_w34_ec_pz]
    lea rsi, [rip + yev_w34_ec_rz]
    call yev_w34_bn_copy
    lea rdi, [rip + yev_w34_ed_pt]
    lea rsi, [rip + yev_w34_ed_rt]
    call yev_w34_bn_copy
    ret

# ed_scalar_mul: rdi = scalar bn, rsi = x, rdx = y
# (affine) -> R extended. Modulus/d preset.
yev_w34_ed_scalar_mul:
    push rbx
    push r12
    push r13
    push r14
    mov rbx, rdi
    mov r12, rsi
    mov r13, rdx
    lea rdi, [rip + yev_w34_ec_qx]
    mov rsi, r12
    call yev_w34_bn_copy
    lea rdi, [rip + yev_w34_ec_qy]
    mov rsi, r13
    call yev_w34_bn_copy
    lea rdi, [rip + yev_w34_ec_qz]
    call yev_w34_bn_zero
    lea rax, [rip + yev_w34_ec_qz]
    mov qword ptr [rax], 1
    lea rdi, [rip + yev_w34_ed_qt]
    lea rsi, [rip + yev_w34_ec_qx]
    lea rdx, [rip + yev_w34_ec_qy]
    mov rcx, [rip + yev_w34_ec_mod]
    call yev_w34_bn_modmul
    lea rdi, [rip + yev_w34_ec_px]
    call yev_w34_bn_zero
    lea rdi, [rip + yev_w34_ec_py]
    call yev_w34_bn_zero
    lea rdi, [rip + yev_w34_ec_pz]
    call yev_w34_bn_zero
    lea rdi, [rip + yev_w34_ed_pt]
    call yev_w34_bn_zero
    lea rax, [rip + yev_w34_ec_py]
    mov qword ptr [rax], 1
    lea rax, [rip + yev_w34_ec_pz]
    mov qword ptr [rax], 1
    mov r14, 255
.Lw34_edsm_bit:
    cmp r14, 0
    jl .Lw34_edsm_done
    call yev_w34_ed_double
    call yev_w34_ed_r_to_p
    mov rax, r14
    shr rax, 5
    mov eax, [rbx + rax * 4]
    mov rcx, r14
    and rcx, 31
    shr rax, cl
    and rax, 1
    test rax, rax
    jz .Lw34_edsm_next
    call yev_w34_ed_add
    call yev_w34_ed_r_to_p
.Lw34_edsm_next:
    dec r14
    jmp .Lw34_edsm_bit
.Lw34_edsm_done:
    lea rdi, [rip + yev_w34_ec_rx]
    lea rsi, [rip + yev_w34_ec_px]
    call yev_w34_bn_copy
    lea rdi, [rip + yev_w34_ec_ry]
    lea rsi, [rip + yev_w34_ec_py]
    call yev_w34_bn_copy
    lea rdi, [rip + yev_w34_ec_rz]
    lea rsi, [rip + yev_w34_ec_pz]
    call yev_w34_bn_copy
    lea rdi, [rip + yev_w34_ed_rt]
    lea rsi, [rip + yev_w34_ed_pt]
    call yev_w34_bn_copy
    pop r14
    pop r13
    pop r12
    pop rbx
    ret

    .section .bss
yev_w34_ec_p_bn: .zero 640
yev_w34_ec_n_bn: .zero 640
yev_w34_ec_gx_bn: .zero 640
yev_w34_ec_gy_bn: .zero 640
yev_w34_save_x: .zero 640
yev_w34_save_y: .zero 640
yev_w34_save_z: .zero 640
yev_w34_save_t: .zero 640
yev_w34_scalar1: .zero 640
yev_w34_scalar2: .zero 640
yev_w34_digest: .zero 64
yev_w34_signed: .zero 65536
yev_w34_ed_msg: .zero 65536
yev_w34_signed_len: .zero 8
    .text

# bn_sub_small: rdi = bn, rsi = small value (in place).
yev_w34_bn_sub_small:
    xor ecx, ecx
    mov r8, rsi
.Lw34_bnss_loop:
    cmp rcx, 160
    jae .Lw34_bnss_done
    test r8, r8
    jz .Lw34_bnss_done
    mov eax, [rdi + rcx * 4]
    sub rax, r8
    mov [rdi + rcx * 4], eax
    mov r8, rax
    shr r8, 63
    inc rcx
    jmp .Lw34_bnss_loop
.Lw34_bnss_done:
    ret

# rsa_verify: rdi = key rdata, rsi = key len, rdx = sig,
# rcx = sig len, r8 = data, r9 = data len, stack arg
# [rsp+8] at entry = hash id. -> rax = 1/0.
yev_w34_rsa_verify:
    push rbx
    push r12
    push r13
    push r14
    push r15
    sub rsp, 1040
    mov rax, [rsp + 1040 + 40 + 8]
    mov [rsp + 1024], rax
    mov rbx, rdi
    mov r12, rsi
    mov r13, rdx
    mov [rsp + 1032], rcx
    mov [rsp + 1008], r8
    mov [rsp + 1016], r9
    cmp r12, 5
    jb .Lw34_rsa_no
    # exponent: byte at +4, or 0 then u16 length
    movzx eax, byte ptr [rbx + 4]
    test rax, rax
    jnz .Lw34_rsa_exp_short
    cmp r12, 7
    jb .Lw34_rsa_no
    movzx eax, byte ptr [rbx + 5]
    shl rax, 8
    movzx ecx, byte ptr [rbx + 6]
    or rax, rcx
    mov [rsp + 992], rax
    lea rax, [rbx + 7]
    mov [rsp + 984], rax
    jmp .Lw34_rsa_exp_have
.Lw34_rsa_exp_short:
    mov [rsp + 992], rax
    lea rax, [rbx + 5]
    mov [rsp + 984], rax
.Lw34_rsa_exp_have:
    mov rax, [rsp + 992]
    test rax, rax
    jz .Lw34_rsa_no
    cmp rax, 512
    ja .Lw34_rsa_no
    mov rcx, [rsp + 984]
    sub rcx, rbx
    add rcx, rax
    cmp rcx, r12
    jae .Lw34_rsa_no
    # modulus = rest
    mov rax, r12
    sub rax, rcx
    mov [rsp + 976], rax
    cmp rax, 128
    jb .Lw34_rsa_no
    cmp rax, 512
    ja .Lw34_rsa_no
    cmp rax, [rsp + 1032]
    jne .Lw34_rsa_no
    mov rax, [rsp + 976]
    add rax, 3
    shr rax, 2
    mov [rip + yev_w34_bn_limbs], rax
    lea rdi, [rip + yev_w34_bn_a]
    mov rsi, [rsp + 984]
    add rsi, [rsp + 992]
    mov rdx, [rsp + 976]
    call yev_w34_bn_from_bytes
    test rax, rax
    jz .Lw34_rsa_no
    lea rdi, [rip + yev_w34_bn_b]
    mov rsi, r13
    mov rdx, [rsp + 1032]
    call yev_w34_bn_from_bytes
    test rax, rax
    jz .Lw34_rsa_no
    # sig < modulus
    lea rdi, [rip + yev_w34_bn_b]
    lea rsi, [rip + yev_w34_bn_a]
    call yev_w34_bn_cmp
    cmp rax, 0
    jge .Lw34_rsa_no
    lea rdi, [rip + yev_w34_bn_b]
    mov rsi, rdi
    mov rdx, [rsp + 984]
    mov rcx, [rsp + 992]
    lea r8, [rip + yev_w34_bn_a]
    call yev_w34_bn_modexp_bytes
    lea rdi, [rip + yev_w34_bn_b]
    mov rsi, rsp
    mov rdx, [rsp + 976]
    call yev_w34_bn_to_bytes
    # EM: 00 01 FF.. 00 || DigestInfo || H
    cmp byte ptr [rsp], 0
    jne .Lw34_rsa_no
    cmp byte ptr [rsp + 1], 1
    jne .Lw34_rsa_no
    mov rcx, 2
.Lw34_rsa_ps:
    cmp rcx, [rsp + 976]
    jae .Lw34_rsa_no
    cmp byte ptr [rsp + rcx], 255
    jne .Lw34_rsa_ps_done
    inc rcx
    jmp .Lw34_rsa_ps
.Lw34_rsa_ps_done:
    cmp rcx, 10
    jb .Lw34_rsa_no
    cmp byte ptr [rsp + rcx], 0
    jne .Lw34_rsa_no
    inc rcx
    mov [rsp + 968], rcx
    # digest of data
    mov rdi, [rsp + 1024]
    mov rsi, [rsp + 1008]
    mov rdx, [rsp + 1016]
    lea rcx, [rip + yev_w34_digest]
    call yev_w34_hash
    cmp rax, -1
    je .Lw34_rsa_no
    mov [rsp + 960], rax
    # DigestInfo prefix by hash id into rsp+768, len rsp+952
    mov rax, [rsp + 1024]
    cmp rax, 1
    je .Lw34_rsa_di_sha1
    cmp rax, 2
    je .Lw34_rsa_di_sha256
    cmp rax, 4
    je .Lw34_rsa_di_sha512
    jmp .Lw34_rsa_no
.Lw34_rsa_di_sha1:
    lea rsi, [rip + .Lw34_di_sha1]
    mov qword ptr [rsp + 952], 15
    jmp .Lw34_rsa_di_copy
.Lw34_rsa_di_sha256:
    lea rsi, [rip + .Lw34_di_sha256]
    mov qword ptr [rsp + 952], 19
    jmp .Lw34_rsa_di_copy
.Lw34_rsa_di_sha512:
    lea rsi, [rip + .Lw34_di_sha512]
    mov qword ptr [rsp + 952], 19
.Lw34_rsa_di_copy:
    lea rdi, [rsp + 768]
    mov rdx, [rsp + 952]
    call yev_w12_memcpy
    mov rax, [rsp + 968]
    add rax, [rsp + 952]
    add rax, [rsp + 960]
    cmp rax, [rsp + 976]
    jne .Lw34_rsa_no
    xor ecx, ecx
.Lw34_rsa_di_cmp:
    cmp rcx, [rsp + 952]
    jae .Lw34_rsa_digest_cmp_init
    mov rax, [rsp + 968]
    movzx eax, byte ptr [rsp + rax]
    cmp al, [rsp + 768 + rcx]
    jne .Lw34_rsa_no
    inc qword ptr [rsp + 968]
    inc rcx
    jmp .Lw34_rsa_di_cmp
.Lw34_rsa_digest_cmp_init:
    xor ecx, ecx
.Lw34_rsa_digest_cmp:
    cmp rcx, [rsp + 960]
    jae .Lw34_rsa_yes
    mov rax, [rsp + 968]
    movzx eax, byte ptr [rsp + rax]
    lea rdx, [rip + yev_w34_digest]
    cmp al, [rdx + rcx]
    jne .Lw34_rsa_no
    inc qword ptr [rsp + 968]
    inc rcx
    jmp .Lw34_rsa_digest_cmp
.Lw34_rsa_yes:
    mov rax, 1
    jmp .Lw34_rsa_ret
.Lw34_rsa_no:
    xor eax, eax
.Lw34_rsa_ret:
    add rsp, 1040
    pop r15
    pop r14
    pop r13
    pop r12
    pop rbx
    ret

    .section .rodata
.Lw34_di_sha1: .byte 48,33,48,9,6,5,43,14,3,2,26,5,0,4,20
.Lw34_di_sha256: .byte 48,49,48,13,6,9,96,134,72,1,101,3,4,2,1,5,0,4,32
.Lw34_di_sha512: .byte 48,81,48,13,6,9,96,134,72,1,101,3,4,2,3,5,0,4,64
    .text

# ecdsa_verify: rdi = alg (13/14), rsi = key rdata,
# rdx = key len, rcx = sig, r8 = sig len, r9 = data,
# stack [rsp+8] = data len. -> rax = 1/0.
yev_w34_ecdsa_verify:
    push rbx
    push r12
    push r13
    push r14
    push r15
    sub rsp, 72
    mov rax, [rsp + 72 + 40 + 8]
    mov [rsp + 64], rax
    mov rbx, rsi
    mov r12, rdx
    mov r13, rcx
    mov [rsp + 56], r8
    mov [rsp + 48], r9
    cmp rdi, 13
    je .Lw34_ec_p256
    cmp rdi, 14
    je .Lw34_ec_p384
    jmp .Lw34_ec_no
.Lw34_ec_p256:
    mov qword ptr [rsp], 32
    mov qword ptr [rsp + 8], 2
    lea rax, [rip + yev_w34_p256_p]
    mov [rsp + 16], rax
    lea rax, [rip + yev_w34_p256_n]
    mov [rsp + 24], rax
    lea rax, [rip + yev_w34_p256_gx]
    mov [rsp + 32], rax
    lea rax, [rip + yev_w34_p256_gy]
    mov [rsp + 40], rax
    jmp .Lw34_ec_params
.Lw34_ec_p384:
    mov qword ptr [rsp], 48
    mov qword ptr [rsp + 8], 3
    lea rax, [rip + yev_w34_p384_p]
    mov [rsp + 16], rax
    lea rax, [rip + yev_w34_p384_n]
    mov [rsp + 24], rax
    lea rax, [rip + yev_w34_p384_gx]
    mov [rsp + 32], rax
    lea rax, [rip + yev_w34_p384_gy]
    mov [rsp + 40], rax
.Lw34_ec_params:
    mov rax, [rsp]
    lea rax, [rax + rax + 4]
    cmp r12, rax
    jne .Lw34_ec_no
    mov rax, [rsp]
    add rax, rax
    cmp [rsp + 56], rax
    jne .Lw34_ec_no
    mov rax, [rsp]
    shr rax, 2
    mov [rip + yev_w34_bn_limbs], rax
    mov rax, [rsp]
    shl rax, 3
    mov [rip + yev_w34_ec_bits], rax
    lea rdi, [rip + yev_w34_ec_p_bn]
    mov rsi, [rsp + 16]
    mov rdx, [rsp]
    call yev_w34_bn_from_bytes
    lea rdi, [rip + yev_w34_ec_n_bn]
    mov rsi, [rsp + 24]
    mov rdx, [rsp]
    call yev_w34_bn_from_bytes
    lea rdi, [rip + yev_w34_ec_gx_bn]
    mov rsi, [rsp + 32]
    mov rdx, [rsp]
    call yev_w34_bn_from_bytes
    lea rdi, [rip + yev_w34_ec_gy_bn]
    mov rsi, [rsp + 40]
    mov rdx, [rsp]
    call yev_w34_bn_from_bytes
    lea rax, [rip + yev_w34_ec_p_bn]
    mov [rip + yev_w34_ec_mod], rax
    # Qx -> bn_a, Qy -> bn_b, r -> bn_c, s -> bn_d
    lea rdi, [rip + yev_w34_bn_a]
    lea rsi, [rbx + 4]
    mov rdx, [rsp]
    call yev_w34_bn_from_bytes
    lea rdi, [rip + yev_w34_bn_b]
    lea rsi, [rbx + 4]
    add rsi, [rsp]
    mov rdx, [rsp]
    call yev_w34_bn_from_bytes
    lea rdi, [rip + yev_w34_bn_c]
    mov rsi, r13
    mov rdx, [rsp]
    call yev_w34_bn_from_bytes
    lea rdi, [rip + yev_w34_bn_d]
    mov rsi, r13
    add rsi, [rsp]
    mov rdx, [rsp]
    call yev_w34_bn_from_bytes
    # 0 < r,s < n ; Qx,Qy < p
    lea rdi, [rip + yev_w34_bn_c]
    call yev_w34_bn_is_zero
    test rax, rax
    jnz .Lw34_ec_no
    lea rdi, [rip + yev_w34_bn_d]
    call yev_w34_bn_is_zero
    test rax, rax
    jnz .Lw34_ec_no
    lea rdi, [rip + yev_w34_bn_c]
    lea rsi, [rip + yev_w34_ec_n_bn]
    call yev_w34_bn_cmp
    cmp rax, 0
    jge .Lw34_ec_no
    lea rdi, [rip + yev_w34_bn_d]
    lea rsi, [rip + yev_w34_ec_n_bn]
    call yev_w34_bn_cmp
    cmp rax, 0
    jge .Lw34_ec_no
    lea rdi, [rip + yev_w34_bn_a]
    lea rsi, [rip + yev_w34_ec_p_bn]
    call yev_w34_bn_cmp
    cmp rax, 0
    jge .Lw34_ec_no
    lea rdi, [rip + yev_w34_bn_b]
    lea rsi, [rip + yev_w34_ec_p_bn]
    call yev_w34_bn_cmp
    cmp rax, 0
    jge .Lw34_ec_no
    # e = hash(data) -> bn_g (digest len == coord len)
    mov rdi, [rsp + 8]
    mov rsi, [rsp + 48]
    mov rdx, [rsp + 64]
    lea rcx, [rip + yev_w34_digest]
    call yev_w34_hash
    lea rdi, [rip + yev_w34_bn_g]
    lea rsi, [rip + yev_w34_digest]
    mov rdx, [rsp]
    call yev_w34_bn_from_bytes
    # w = s^(n-2) mod n -> bn_h; exponent in bn_t0
    lea rdi, [rip + yev_w34_bn_t0]
    lea rsi, [rip + yev_w34_ec_n_bn]
    call yev_w34_bn_copy
    lea rdi, [rip + yev_w34_bn_t0]
    mov rsi, 2
    call yev_w34_bn_sub_small
    lea rdi, [rip + yev_w34_bn_h]
    lea rsi, [rip + yev_w34_bn_d]
    lea rdx, [rip + yev_w34_bn_t0]
    lea rcx, [rip + yev_w34_ec_n_bn]
    call yev_w34_bn_modexp_bn
    # u1 = e*w mod n, u2 = r*w mod n (dedicated slots:
    # EC point ops use bn_t0..t7 as temps)
    lea rdi, [rip + yev_w34_scalar1]
    lea rsi, [rip + yev_w34_bn_g]
    lea rdx, [rip + yev_w34_bn_h]
    lea rcx, [rip + yev_w34_ec_n_bn]
    call yev_w34_bn_modmul
    lea rdi, [rip + yev_w34_scalar2]
    lea rsi, [rip + yev_w34_bn_c]
    lea rdx, [rip + yev_w34_bn_h]
    lea rcx, [rip + yev_w34_ec_n_bn]
    call yev_w34_bn_modmul
    # point1 = u1*G, save Jacobian
    lea rdi, [rip + yev_w34_scalar1]
    lea rsi, [rip + yev_w34_ec_gx_bn]
    lea rdx, [rip + yev_w34_ec_gy_bn]
    call yev_w34_ec_scalar_mul
    lea rdi, [rip + yev_w34_save_x]
    lea rsi, [rip + yev_w34_ec_rx]
    call yev_w34_bn_copy
    lea rdi, [rip + yev_w34_save_y]
    lea rsi, [rip + yev_w34_ec_ry]
    call yev_w34_bn_copy
    lea rdi, [rip + yev_w34_save_z]
    lea rsi, [rip + yev_w34_ec_rz]
    call yev_w34_bn_copy
    # point2 = u2*Q
    lea rdi, [rip + yev_w34_scalar2]
    lea rsi, [rip + yev_w34_bn_a]
    lea rdx, [rip + yev_w34_bn_b]
    call yev_w34_ec_scalar_mul
    # P = saved, Q = R, R = P + Q
    lea rdi, [rip + yev_w34_ec_qx]
    lea rsi, [rip + yev_w34_ec_rx]
    call yev_w34_bn_copy
    lea rdi, [rip + yev_w34_ec_qy]
    lea rsi, [rip + yev_w34_ec_ry]
    call yev_w34_bn_copy
    lea rdi, [rip + yev_w34_ec_qz]
    lea rsi, [rip + yev_w34_ec_rz]
    call yev_w34_bn_copy
    lea rdi, [rip + yev_w34_ec_px]
    lea rsi, [rip + yev_w34_save_x]
    call yev_w34_bn_copy
    lea rdi, [rip + yev_w34_ec_py]
    lea rsi, [rip + yev_w34_save_y]
    call yev_w34_bn_copy
    lea rdi, [rip + yev_w34_ec_pz]
    lea rsi, [rip + yev_w34_save_z]
    call yev_w34_bn_copy
    call yev_w34_ec_add
    lea rdi, [rip + yev_w34_ec_rz]
    call yev_w34_bn_is_zero
    test rax, rax
    jnz .Lw34_ec_no
    # x_affine = X * (Z^-1)^2 mod p
    lea rdi, [rip + yev_w34_bn_t0]
    lea rsi, [rip + yev_w34_ec_p_bn]
    call yev_w34_bn_copy
    lea rdi, [rip + yev_w34_bn_t0]
    mov rsi, 2
    call yev_w34_bn_sub_small
    lea rdi, [rip + yev_w34_bn_t3]
    lea rsi, [rip + yev_w34_ec_rz]
    lea rdx, [rip + yev_w34_bn_t0]
    lea rcx, [rip + yev_w34_ec_p_bn]
    call yev_w34_bn_modexp_bn
    lea rdi, [rip + yev_w34_bn_t3]
    mov rsi, rdi
    mov rdx, rdi
    lea rcx, [rip + yev_w34_ec_p_bn]
    call yev_w34_bn_modmul
    lea rdi, [rip + yev_w34_bn_t4]
    lea rsi, [rip + yev_w34_ec_rx]
    lea rdx, [rip + yev_w34_bn_t3]
    lea rcx, [rip + yev_w34_ec_p_bn]
    call yev_w34_bn_modmul
    # x mod n == r : copy x into bn_tmp2 (320 limbs)
    lea rdi, [rip + yev_w34_bn_tmp2]
    xor ecx, ecx
.Lw34_ec_zero_tmp2:
    cmp rcx, 320
    jae .Lw34_ec_copy_x
    xor eax, eax
    mov [rdi + rcx * 4], eax
    inc rcx
    jmp .Lw34_ec_zero_tmp2
.Lw34_ec_copy_x:
    lea rdi, [rip + yev_w34_bn_tmp2]
    lea rsi, [rip + yev_w34_bn_t4]
    call yev_w34_bn_copy
    lea rdi, [rip + yev_w34_bn_t5]
    lea rsi, [rip + yev_w34_bn_tmp2]
    lea rdx, [rip + yev_w34_ec_n_bn]
    call yev_w34_bn_mod
    lea rdi, [rip + yev_w34_bn_t5]
    lea rsi, [rip + yev_w34_bn_c]
    call yev_w34_bn_cmp
    test rax, rax
    jnz .Lw34_ec_no
    mov rax, 1
    jmp .Lw34_ec_ret
.Lw34_ec_no:
    xor eax, eax
.Lw34_ec_ret:
    add rsp, 72
    pop r15
    pop r14
    pop r13
    pop r12
    pop rbx
    ret

# ed_load_bn: rdi = bn, rsi = 32-byte big-endian table.
yev_w34_ed_load_bn:
    mov rdx, 32
    jmp yev_w34_bn_from_bytes

# ed_decompress: rdi = 32-byte encoding, rsi = out x bn,
# rdx = out y bn -> rax = 1/0. Modulus/d preset; uses
# bn_t0..t5.
yev_w34_ed_decompress:
    push rbx
    push r12
    push r13
    sub rsp, 40
    mov rbx, rdi
    mov r12, rsi
    mov r13, rdx
    # y bytes little-endian with sign bit in top bit:
    # reverse into stack, clear sign.
    xor ecx, ecx
.Lw34_eddc_rev:
    cmp rcx, 32
    jae .Lw34_eddc_sign
    mov rax, 31
    sub rax, rcx
    movzx eax, byte ptr [rbx + rax]
    mov [rsp + rcx], al
    inc rcx
    jmp .Lw34_eddc_rev
.Lw34_eddc_sign:
    movzx eax, byte ptr [rsp]
    shr rax, 7
    mov [rsp + 32], rax
    and byte ptr [rsp], 127
    mov rdi, r13
    mov rsi, rsp
    mov rdx, 32
    call yev_w34_bn_from_bytes
    # y must be < p
    mov rdi, r13
    lea rsi, [rip + yev_w34_ec_p_bn]
    call yev_w34_bn_cmp
    cmp rax, 0
    jge .Lw34_eddc_no
    # u = y^2 - 1 (t0), v = d*y^2 + 1 (t1)
    lea rdi, [rip + yev_w34_bn_t0]
    mov rsi, r13
    mov rdx, r13
    lea rcx, [rip + yev_w34_ec_p_bn]
    call yev_w34_bn_modmul
    lea rdi, [rip + yev_w34_bn_t1]
    lea rsi, [rip + yev_w34_ed_d_bn]
    lea rdx, [rip + yev_w34_bn_t0]
    lea rcx, [rip + yev_w34_ec_p_bn]
    call yev_w34_bn_modmul
    lea rdi, [rip + yev_w34_bn_t2]
    call yev_w34_bn_zero
    lea rax, [rip + yev_w34_bn_t2]
    mov qword ptr [rax], 1
    lea rdi, [rip + yev_w34_bn_t1]
    mov rsi, rdi
    lea rdx, [rip + yev_w34_bn_t2]
    lea rcx, [rip + yev_w34_ec_p_bn]
    call yev_w34_bn_modadd
    lea rdi, [rip + yev_w34_bn_t0]
    mov rsi, rdi
    lea rdx, [rip + yev_w34_bn_t2]
    lea rcx, [rip + yev_w34_ec_p_bn]
    call yev_w34_bn_modsub
    # x = (u * v^3) * (u * v^7)^((p-5)/8)  [RFC 8032]
    # v2 = v^2 t3, v3 = v2*v t3, v4 = v2^2 t4, v7 = v4*v3 t4
    lea rdi, [rip + yev_w34_bn_t3]
    lea rsi, [rip + yev_w34_bn_t1]
    mov rdx, rsi
    lea rcx, [rip + yev_w34_ec_p_bn]
    call yev_w34_bn_modmul
    lea rdi, [rip + yev_w34_bn_t4]
    lea rsi, [rip + yev_w34_bn_t3]
    mov rdx, rsi
    lea rcx, [rip + yev_w34_ec_p_bn]
    call yev_w34_bn_modmul
    lea rdi, [rip + yev_w34_bn_t3]
    mov rsi, rdi
    lea rdx, [rip + yev_w34_bn_t1]
    lea rcx, [rip + yev_w34_ec_p_bn]
    call yev_w34_bn_modmul
    lea rdi, [rip + yev_w34_bn_t4]
    mov rsi, rdi
    lea rdx, [rip + yev_w34_bn_t3]
    lea rcx, [rip + yev_w34_ec_p_bn]
    call yev_w34_bn_modmul
    # t5 = u * v7 ; t5 = t5^sqrtexp' where exponent is
    # (p-5)/8 = sqrtexp - 1
    lea rdi, [rip + yev_w34_bn_t5]
    lea rsi, [rip + yev_w34_bn_t0]
    lea rdx, [rip + yev_w34_bn_t4]
    lea rcx, [rip + yev_w34_ec_p_bn]
    call yev_w34_bn_modmul
    lea rdi, [rip + yev_w34_bn_t6]
    lea rsi, [rip + yev_w34_ed_sqrtexp]
    call yev_w34_ed_load_bn
    lea rdi, [rip + yev_w34_bn_t6]
    mov rsi, 1
    call yev_w34_bn_sub_small
    lea rdi, [rip + yev_w34_bn_t5]
    mov rsi, rdi
    lea rdx, [rip + yev_w34_bn_t6]
    lea rcx, [rip + yev_w34_ec_p_bn]
    call yev_w34_bn_modexp_bn
    # x = u * v3 * t5
    mov rdi, r12
    lea rsi, [rip + yev_w34_bn_t0]
    lea rdx, [rip + yev_w34_bn_t3]
    lea rcx, [rip + yev_w34_ec_p_bn]
    call yev_w34_bn_modmul
    mov rdi, r12
    mov rsi, rdi
    lea rdx, [rip + yev_w34_bn_t5]
    lea rcx, [rip + yev_w34_ec_p_bn]
    call yev_w34_bn_modmul
    # check v*x^2 == u or == -u (then x *= i)
    lea rdi, [rip + yev_w34_bn_t3]
    mov rsi, r12
    mov rdx, r12
    lea rcx, [rip + yev_w34_ec_p_bn]
    call yev_w34_bn_modmul
    lea rdi, [rip + yev_w34_bn_t3]
    mov rsi, rdi
    lea rdx, [rip + yev_w34_bn_t1]
    lea rcx, [rip + yev_w34_ec_p_bn]
    call yev_w34_bn_modmul
    lea rdi, [rip + yev_w34_bn_t3]
    lea rsi, [rip + yev_w34_bn_t0]
    call yev_w34_bn_cmp
    test rax, rax
    jz .Lw34_eddc_sign_fix
    lea rdi, [rip + yev_w34_bn_t4]
    call yev_w34_bn_zero
    lea rdi, [rip + yev_w34_bn_t4]
    mov rsi, rdi
    lea rdx, [rip + yev_w34_bn_t0]
    lea rcx, [rip + yev_w34_ec_p_bn]
    call yev_w34_bn_modsub
    lea rdi, [rip + yev_w34_bn_t3]
    lea rsi, [rip + yev_w34_bn_t4]
    call yev_w34_bn_cmp
    test rax, rax
    jnz .Lw34_eddc_no
    lea rdi, [rip + yev_w34_bn_t4]
    lea rsi, [rip + yev_w34_ed_i]
    call yev_w34_ed_load_bn
    mov rdi, r12
    mov rsi, rdi
    lea rdx, [rip + yev_w34_bn_t4]
    lea rcx, [rip + yev_w34_ec_p_bn]
    call yev_w34_bn_modmul
.Lw34_eddc_sign_fix:
    mov eax, [r12]
    and rax, 1
    cmp rax, [rsp + 32]
    je .Lw34_eddc_yes
    lea rdi, [rip + yev_w34_bn_t3]
    call yev_w34_bn_zero
    lea rdi, [rip + yev_w34_bn_t3]
    mov rsi, rdi
    mov rdx, r12
    lea rcx, [rip + yev_w34_ec_p_bn]
    call yev_w34_bn_modsub
    mov rdi, r12
    lea rsi, [rip + yev_w34_bn_t3]
    call yev_w34_bn_copy
.Lw34_eddc_yes:
    mov rax, 1
    jmp .Lw34_eddc_ret
.Lw34_eddc_no:
    xor eax, eax
.Lw34_eddc_ret:
    add rsp, 40
    pop r13
    pop r12
    pop rbx
    ret

# ed25519_verify: rdi = key rdata, rsi = key len,
# rdx = sig, rcx = sig len, r8 = data, r9 = data len.
yev_w34_ed25519_verify:
    push rbx
    push r12
    push r13
    push r14
    push r15
    sub rsp, 72
    mov rbx, rdi
    mov r12, rsi
    mov r13, rdx
    mov [rsp + 64], rcx
    mov [rsp + 56], r8
    mov [rsp + 48], r9
    cmp r12, 36
    jne .Lw34_ed_no
    cmp qword ptr [rsp + 64], 64
    jne .Lw34_ed_no
    mov qword ptr [rip + yev_w34_bn_limbs], 8
    lea rdi, [rip + yev_w34_ec_p_bn]
    lea rsi, [rip + yev_w34_ed_p]
    call yev_w34_ed_load_bn
    lea rdi, [rip + yev_w34_ed_d_bn]
    lea rsi, [rip + yev_w34_ed_d]
    call yev_w34_ed_load_bn
    lea rax, [rip + yev_w34_ec_p_bn]
    mov [rip + yev_w34_ec_mod], rax
    # A = decompress(key+4) -> bn_a, bn_b
    lea rdi, [rbx + 4]
    lea rsi, [rip + yev_w34_bn_a]
    lea rdx, [rip + yev_w34_bn_b]
    call yev_w34_ed_decompress
    test rax, rax
    jz .Lw34_ed_no
    # R = decompress(sig) -> bn_c, bn_d
    mov rdi, r13
    lea rsi, [rip + yev_w34_bn_c]
    lea rdx, [rip + yev_w34_bn_d]
    call yev_w34_ed_decompress
    test rax, rax
    jz .Lw34_ed_no
    # S = little-endian sig+32 -> bn_g; S < L
    sub rsp, 32
    xor ecx, ecx
.Lw34_ed_s_rev:
    cmp rcx, 32
    jae .Lw34_ed_s_load
    mov rax, 31
    sub rax, rcx
    movzx eax, byte ptr [r13 + 32 + rax]
    mov [rsp + rcx], al
    inc rcx
    jmp .Lw34_ed_s_rev
.Lw34_ed_s_load:
    lea rdi, [rip + yev_w34_bn_g]
    mov rsi, rsp
    mov rdx, 32
    call yev_w34_bn_from_bytes
    add rsp, 32
    lea rdi, [rip + yev_w34_bn_h]
    lea rsi, [rip + yev_w34_ed_l]
    call yev_w34_ed_load_bn
    lea rdi, [rip + yev_w34_bn_g]
    lea rsi, [rip + yev_w34_bn_h]
    call yev_w34_bn_cmp
    cmp rax, 0
    jge .Lw34_ed_no
    # h = SHA512(R_enc || A_enc || M) mod L -> bn_t7
    # assemble into yev_w34_ed_msg (data len capped there
    # by caller at 65536; here require <= 65472)
    cmp qword ptr [rsp + 48], 65472
    ja .Lw34_ed_no
    lea rdi, [rip + yev_w34_ed_msg]
    mov rsi, r13
    mov rdx, 32
    call yev_w12_memcpy
    lea rdi, [rip + yev_w34_ed_msg]
    add rdi, 32
    lea rsi, [rbx + 4]
    mov rdx, 32
    call yev_w12_memcpy
    lea rdi, [rip + yev_w34_ed_msg]
    add rdi, 64
    mov rsi, [rsp + 56]
    mov rdx, [rsp + 48]
    call yev_w12_memcpy
    mov rdi, 4
    lea rsi, [rip + yev_w34_ed_msg]
    mov rdx, [rsp + 48]
    add rdx, 64
    lea rcx, [rip + yev_w34_digest]
    call yev_w34_hash
    # digest little-endian -> bn via reversed copy
    sub rsp, 64
    xor ecx, ecx
.Lw34_ed_h_rev:
    cmp rcx, 64
    jae .Lw34_ed_h_load
    mov rax, 63
    sub rax, rcx
    lea rdx, [rip + yev_w34_digest]
    movzx eax, byte ptr [rdx + rax]
    mov [rsp + rcx], al
    inc rcx
    jmp .Lw34_ed_h_rev
.Lw34_ed_h_load:
    lea rdi, [rip + yev_w34_scalar1]
    mov rsi, rsp
    mov rdx, 64
    call yev_w34_bn_from_bytes
    add rsp, 64
    # h mod L: bn_mod needs 320-limb input; t7 is in a
    # 640-byte slot followed by ec_mod... use bn_tmp2.
    lea rdi, [rip + yev_w34_bn_tmp2]
    xor ecx, ecx
.Lw34_ed_zero_tmp2:
    cmp rcx, 320
    jae .Lw34_ed_h_copy
    xor eax, eax
    mov [rdi + rcx * 4], eax
    inc rcx
    jmp .Lw34_ed_zero_tmp2
.Lw34_ed_h_copy:
    lea rdi, [rip + yev_w34_bn_tmp2]
    lea rsi, [rip + yev_w34_scalar1]
    call yev_w34_bn_copy
    mov qword ptr [rip + yev_w34_bn_limbs], 16
    lea rdi, [rip + yev_w34_scalar1]
    lea rsi, [rip + yev_w34_bn_tmp2]
    lea rdx, [rip + yev_w34_bn_h]
    call yev_w34_bn_mod
    mov qword ptr [rip + yev_w34_bn_limbs], 8
    # left = [S]B -> save extended
    lea rdi, [rip + yev_w34_bn_t0]
    lea rsi, [rip + yev_w34_ed_bx]
    call yev_w34_ed_load_bn
    lea rdi, [rip + yev_w34_bn_t1]
    lea rsi, [rip + yev_w34_ed_by]
    call yev_w34_ed_load_bn
    lea rdi, [rip + yev_w34_bn_g]
    lea rsi, [rip + yev_w34_bn_t0]
    lea rdx, [rip + yev_w34_bn_t1]
    call yev_w34_ed_scalar_mul
    lea rdi, [rip + yev_w34_save_x]
    lea rsi, [rip + yev_w34_ec_rx]
    call yev_w34_bn_copy
    lea rdi, [rip + yev_w34_save_y]
    lea rsi, [rip + yev_w34_ec_ry]
    call yev_w34_bn_copy
    lea rdi, [rip + yev_w34_save_z]
    lea rsi, [rip + yev_w34_ec_rz]
    call yev_w34_bn_copy
    lea rdi, [rip + yev_w34_save_t]
    lea rsi, [rip + yev_w34_ed_rt]
    call yev_w34_bn_copy
    # right = R + [h]A : scalar mul h*A, then add R point
    lea rdi, [rip + yev_w34_scalar1]
    lea rsi, [rip + yev_w34_bn_a]
    lea rdx, [rip + yev_w34_bn_b]
    call yev_w34_ed_scalar_mul
    # Q = R_result, P = (bn_c, bn_d, 1, c*d)
    lea rdi, [rip + yev_w34_ec_qx]
    lea rsi, [rip + yev_w34_ec_rx]
    call yev_w34_bn_copy
    lea rdi, [rip + yev_w34_ec_qy]
    lea rsi, [rip + yev_w34_ec_ry]
    call yev_w34_bn_copy
    lea rdi, [rip + yev_w34_ec_qz]
    lea rsi, [rip + yev_w34_ec_rz]
    call yev_w34_bn_copy
    lea rdi, [rip + yev_w34_ed_qt]
    lea rsi, [rip + yev_w34_ed_rt]
    call yev_w34_bn_copy
    lea rdi, [rip + yev_w34_ec_px]
    lea rsi, [rip + yev_w34_bn_c]
    call yev_w34_bn_copy
    lea rdi, [rip + yev_w34_ec_py]
    lea rsi, [rip + yev_w34_bn_d]
    call yev_w34_bn_copy
    lea rdi, [rip + yev_w34_ec_pz]
    call yev_w34_bn_zero
    lea rax, [rip + yev_w34_ec_pz]
    mov qword ptr [rax], 1
    lea rdi, [rip + yev_w34_ed_pt]
    lea rsi, [rip + yev_w34_bn_c]
    lea rdx, [rip + yev_w34_bn_d]
    lea rcx, [rip + yev_w34_ec_p_bn]
    call yev_w34_bn_modmul
    call yev_w34_ed_add
    # compare left (save) vs right (R): X1*Z2==X2*Z1,
    # Y1*Z2==Y2*Z1 (mod p)
    lea rdi, [rip + yev_w34_bn_t0]
    lea rsi, [rip + yev_w34_save_x]
    lea rdx, [rip + yev_w34_ec_rz]
    lea rcx, [rip + yev_w34_ec_p_bn]
    call yev_w34_bn_modmul
    lea rdi, [rip + yev_w34_bn_t1]
    lea rsi, [rip + yev_w34_ec_rx]
    lea rdx, [rip + yev_w34_save_z]
    lea rcx, [rip + yev_w34_ec_p_bn]
    call yev_w34_bn_modmul
    lea rdi, [rip + yev_w34_bn_t0]
    lea rsi, [rip + yev_w34_bn_t1]
    call yev_w34_bn_cmp
    test rax, rax
    jnz .Lw34_ed_no
    lea rdi, [rip + yev_w34_bn_t0]
    lea rsi, [rip + yev_w34_save_y]
    lea rdx, [rip + yev_w34_ec_rz]
    lea rcx, [rip + yev_w34_ec_p_bn]
    call yev_w34_bn_modmul
    lea rdi, [rip + yev_w34_bn_t1]
    lea rsi, [rip + yev_w34_ec_ry]
    lea rdx, [rip + yev_w34_save_z]
    lea rcx, [rip + yev_w34_ec_p_bn]
    call yev_w34_bn_modmul
    lea rdi, [rip + yev_w34_bn_t0]
    lea rsi, [rip + yev_w34_bn_t1]
    call yev_w34_bn_cmp
    test rax, rax
    jnz .Lw34_ed_no
    mov rax, 1
    jmp .Lw34_ed_ret
.Lw34_ed_no:
    xor eax, eax
.Lw34_ed_ret:
    add rsp, 72
    pop r15
    pop r14
    pop r13
    pop r12
    pop rbx
    ret

# verify_signature: rdi = alg, rsi = key rdata,
# rdx = key len, rcx = sig, r8 = sig len, r9 = data,
# stack [rsp+8] = data len -> rax = 1 valid / 0 invalid
# / -1 unsupported algorithm.
    .globl yev_w34_verify_signature
yev_w34_verify_signature:
    push rbx
    sub rsp, 24
    mov rax, [rsp + 24 + 8 + 8]
    mov [rsp], rax
    mov rbx, rdi
    mov qword ptr [rip + yev_w34_bn_limbs], 160
    cmp rbx, 5
    je .Lw34_vs_rsa_sha1
    cmp rbx, 7
    je .Lw34_vs_rsa_sha1
    cmp rbx, 8
    je .Lw34_vs_rsa_sha256
    cmp rbx, 10
    je .Lw34_vs_rsa_sha512
    cmp rbx, 13
    je .Lw34_vs_ecdsa
    cmp rbx, 14
    je .Lw34_vs_ecdsa
    cmp rbx, 15
    je .Lw34_vs_ed
    mov rax, -1
    jmp .Lw34_vs_ret
.Lw34_vs_rsa_sha1:
    mov rax, 1
    jmp .Lw34_vs_rsa
.Lw34_vs_rsa_sha256:
    mov rax, 2
    jmp .Lw34_vs_rsa
.Lw34_vs_rsa_sha512:
    mov rax, 4
.Lw34_vs_rsa:
    # rsa_verify(key, keylen, sig, siglen, data, datalen,
    # hash id on stack): shift args
    push rax
    mov rdi, rsi
    mov rsi, rdx
    mov rdx, rcx
    mov rcx, r8
    mov r8, r9
    mov r9, [rsp + 8]
    call yev_w34_rsa_verify
    add rsp, 8
    jmp .Lw34_vs_ret
.Lw34_vs_ecdsa:
    mov rax, [rsp]
    push rax
    mov rdi, rbx
    # rsi..r9 already key/keylen/sig/siglen/data
    call yev_w34_ecdsa_verify
    add rsp, 8
    jmp .Lw34_vs_ret
.Lw34_vs_ed:
    mov rdi, rsi
    mov rsi, rdx
    mov rdx, rcx
    mov rcx, r8
    mov r8, r9
    mov r9, [rsp]
    call yev_w34_ed25519_verify
.Lw34_vs_ret:
    add rsp, 24
    pop rbx
    ret

# ---- DNSSEC validating stub resolver (closure34a) ----
# Record struct (96 bytes): +0 owner ptr, +8 owner len,
# +16 type, +24 class, +32 ttl, +40 rdata msg offset,
# +48 rdata len, +56 canon rdata ptr, +64 canon len,
# +72 section (0 answer, 1 authority, 2 additional),
# +80 validated flag. Owner/canon bytes live in the pool,
# reset on every parsed message.
    .section .bss
yev_w34_msg: .zero 65536
yev_w34_msg_len: .zero 8
yev_w34_msg_rcode: .zero 8
yev_w34_query_buf: .zero 1024
yev_w34_servers: .zero 128
yev_w34_server_count: .zero 8
yev_w34_records: .zero 24576
yev_w34_rec_count: .zero 8
yev_w34_pool: .zero 262144
yev_w34_pool_len: .zero 8
yev_w34_keys: .zero 17408
yev_w34_key_count: .zero 8
yev_w34_zone: .zero 256
yev_w34_zone_len: .zero 8
yev_w34_qname_w: .zero 256
yev_w34_qname_len: .zero 8
yev_w34_cur_w: .zero 256
yev_w34_cur_len: .zero 8
yev_w34_target_w: .zero 256
yev_w34_target_len: .zero 8
yev_w34_tmpa: .zero 256
yev_w34_tmpa_len: .zero 8
yev_w34_tmpb: .zero 256
yev_w34_tmpb_len: .zero 8
yev_w34_tmpc: .zero 256
yev_w34_tmpc_len: .zero 8
yev_w34_tmpd: .zero 256
yev_w34_tmpd_len: .zero 8
yev_w34_ds_store: .zero 2560
yev_w34_ds_count: .zero 8
yev_w34_rrset_wild: .zero 8
yev_w34_wild_owner: .zero 256
yev_w34_wild_owner_len: .zero 8
yev_w34_sort_idx: .zero 512
yev_w34_anchor_bad: .zero 8
yev_w34_list_ptr: .zero 8
yev_w34_want: .zero 8
yev_w34_addr_count: .zero 8
yev_w34_hash_input: .zero 4096
yev_w34_nsec3_salt: .zero 256
yev_w34_nsec3_salt_len: .zero 8
yev_w34_nsec3_iter: .zero 8
yev_w34_hash_a: .zero 64
yev_w34_hash_b: .zero 64
yev_w34_hash_c: .zero 64
yev_w34_env_str: .zero 64
yev_w34_parse_owner: .zero 256
yev_w34_qcheck: .zero 256
yev_w34_tcp_len: .zero 8
yev_w34_salt_save: .zero 256
    .text

# memeq: rdi, rsi, rdx = len -> rax = 1/0.
yev_w34_memeq:
    xor ecx, ecx
.Lw34_me_loop:
    cmp rcx, rdx
    jae .Lw34_me_yes
    movzx eax, byte ptr [rdi + rcx]
    cmp al, [rsi + rcx]
    jne .Lw34_me_no
    inc rcx
    jmp .Lw34_me_loop
.Lw34_me_yes:
    mov rax, 1
    ret
.Lw34_me_no:
    xor eax, eax
    ret

# bytes_cmp: rdi = a, rsi = b, rdx = a len, rcx = b len
# -> rax = -1/0/1 lexicographic.
yev_w34_bytes_cmp:
    xor r8d, r8d
.Lw34_bc_loop:
    cmp r8, rdx
    jae .Lw34_bc_a_done
    cmp r8, rcx
    jae .Lw34_bc_gt
    movzx eax, byte ptr [rdi + r8]
    movzx r9d, byte ptr [rsi + r8]
    cmp rax, r9
    jb .Lw34_bc_lt
    ja .Lw34_bc_gt
    inc r8
    jmp .Lw34_bc_loop
.Lw34_bc_a_done:
    cmp rdx, rcx
    jb .Lw34_bc_lt
    ja .Lw34_bc_gt
    xor eax, eax
    ret
.Lw34_bc_lt:
    mov rax, -1
    ret
.Lw34_bc_gt:
    mov rax, 1
    ret

# wire_labels: rdi = wire, rsi = len -> rax = label count.
yev_w34_wire_labels:
    xor eax, eax
    xor ecx, ecx
.Lw34_wl_loop:
    cmp rcx, rsi
    jae .Lw34_wl_ret
    movzx edx, byte ptr [rdi + rcx]
    test rdx, rdx
    jz .Lw34_wl_ret
    inc rax
    lea rcx, [rcx + rdx + 1]
    jmp .Lw34_wl_loop
.Lw34_wl_ret:
    ret

# wire_label_at: rdi = wire, rsi = len, rdx = index from
# left -> rax = offset, rdx = label length; rax = -1 miss.
yev_w34_wire_label_at:
    xor ecx, ecx
    xor r8d, r8d
.Lw34_wla_loop:
    cmp rcx, rsi
    jae .Lw34_wla_miss
    movzx eax, byte ptr [rdi + rcx]
    test rax, rax
    jz .Lw34_wla_miss
    cmp r8, rdx
    je .Lw34_wla_hit
    lea rcx, [rcx + rax + 1]
    inc r8
    jmp .Lw34_wla_loop
.Lw34_wla_hit:
    mov rdx, rax
    lea rax, [rcx + 1]
    ret
.Lw34_wla_miss:
    mov rax, -1
    ret

# wire_suffix: rdi = wire, rsi = len, rdx = labels wanted,
# rcx = out -> rax = suffix wire len or -1.
yev_w34_wire_suffix:
    push rbx
    push r12
    push r13
    push r14
    mov rbx, rdi
    mov r12, rsi
    mov r13, rdx
    mov r14, rcx
    call yev_w34_wire_labels
    cmp r13, rax
    ja .Lw34_ws_fail
    test r13, r13
    jnz .Lw34_ws_nonroot
    mov byte ptr [r14], 0
    mov rax, 1
    jmp .Lw34_ws_ret
.Lw34_ws_nonroot:
    sub rax, r13
    mov rdx, rax
    mov rdi, rbx
    mov rsi, r12
    call yev_w34_wire_label_at
    cmp rax, -1
    je .Lw34_ws_fail
    dec rax
    mov rdx, r12
    sub rdx, rax
    lea rsi, [rbx + rax]
    mov rdi, r14
    push rdx
    call yev_w12_memcpy
    pop rax
    jmp .Lw34_ws_ret
.Lw34_ws_fail:
    mov rax, -1
.Lw34_ws_ret:
    pop r14
    pop r13
    pop r12
    pop rbx
    ret

# wire_is_subdomain: rdi = child, rsi = child len,
# rdx = parent, rcx = parent len -> rax = 1/0.
yev_w34_wire_is_subdomain:
    push rbx
    push r12
    push r13
    push r14
    mov rbx, rdi
    mov r12, rsi
    mov r13, rdx
    mov r14, rcx
    cmp r12, r14
    jb .Lw34_wis_no
    mov rdi, rbx
    mov rsi, r12
    call yev_w34_wire_labels
    mov r8, rax
    mov rdi, r13
    mov rsi, r14
    call yev_w34_wire_labels
    cmp rax, r8
    ja .Lw34_wis_no
    mov rdx, rax
    lea rcx, [rip + yev_w34_tmpd]
    mov rdi, rbx
    mov rsi, r12
    call yev_w34_wire_suffix
    cmp rax, r14
    jne .Lw34_wis_no
    lea rdi, [rip + yev_w34_tmpd]
    mov rsi, r13
    mov rdx, r14
    call yev_w34_memeq
    jmp .Lw34_wis_ret
.Lw34_wis_no:
    xor eax, eax
.Lw34_wis_ret:
    pop r14
    pop r13
    pop r12
    pop rbx
    ret

# wire_cmp: canonical DNS name order (RFC 4034 6.1).
# rdi = a, rsi = a len, rdx = b, rcx = b len -> -1/0/1.
yev_w34_wire_cmp:
    push rbx
    push r12
    push r13
    push r14
    push r15
    sub rsp, 64
    mov rbx, rdi
    mov r12, rsi
    mov r13, rdx
    mov r14, rcx
    mov rdi, rbx
    mov rsi, r12
    call yev_w34_wire_labels
    mov [rsp], rax
    mov rdi, r13
    mov rsi, r14
    call yev_w34_wire_labels
    mov [rsp + 8], rax
    mov qword ptr [rsp + 16], 0
.Lw34_wc_loop:
    mov rax, [rsp + 16]
    cmp rax, [rsp]
    jae .Lw34_wc_a_done
    cmp rax, [rsp + 8]
    jae .Lw34_wc_gt
    mov rdx, [rsp]
    dec rdx
    sub rdx, rax
    mov rdi, rbx
    mov rsi, r12
    call yev_w34_wire_label_at
    lea rax, [rbx + rax]
    mov [rsp + 24], rax
    mov [rsp + 32], rdx
    mov rax, [rsp + 16]
    mov rdx, [rsp + 8]
    dec rdx
    sub rdx, rax
    mov rdi, r13
    mov rsi, r14
    call yev_w34_wire_label_at
    lea rax, [r13 + rax]
    mov rsi, rax
    mov rcx, rdx
    mov rdi, [rsp + 24]
    mov rdx, [rsp + 32]
    call yev_w34_bytes_cmp
    test rax, rax
    jnz .Lw34_wc_ret
    inc qword ptr [rsp + 16]
    jmp .Lw34_wc_loop
.Lw34_wc_a_done:
    mov rax, [rsp]
    cmp rax, [rsp + 8]
    jb .Lw34_wc_lt
    ja .Lw34_wc_gt
    xor eax, eax
    jmp .Lw34_wc_ret
.Lw34_wc_lt:
    mov rax, -1
    jmp .Lw34_wc_ret
.Lw34_wc_gt:
    mov rax, 1
.Lw34_wc_ret:
    add rsp, 64
    pop r15
    pop r14
    pop r13
    pop r12
    pop rbx
    ret

# name_to_wire: rdi = presentation ptr, rsi = len,
# rdx = out (256) -> rax = wire len or -1. Lowercases.
yev_w34_name_to_wire:
    push rbx
    push r12
    push r13
    sub rsp, 32
    mov rbx, rdi
    mov r12, rsi
    mov r13, rdx
    test r12, r12
    jz .Lw34_ntw_root
    cmp r12, 1
    jne .Lw34_ntw_labels
    cmp byte ptr [rbx], 46
    je .Lw34_ntw_root
.Lw34_ntw_labels:
    cmp byte ptr [rbx + r12 - 1], 46
    jne .Lw34_ntw_go
    dec r12
    test r12, r12
    jz .Lw34_ntw_fail
.Lw34_ntw_go:
    mov qword ptr [rsp], 0
    mov qword ptr [rsp + 8], 0
.Lw34_ntw_label:
    mov rax, [rsp + 8]
    cmp rax, r12
    jae .Lw34_ntw_done
    mov rcx, rax
.Lw34_ntw_scan:
    cmp rcx, r12
    jae .Lw34_ntw_have
    cmp byte ptr [rbx + rcx], 46
    je .Lw34_ntw_have
    inc rcx
    jmp .Lw34_ntw_scan
.Lw34_ntw_have:
    mov rdx, rcx
    sub rdx, [rsp + 8]
    test rdx, rdx
    jz .Lw34_ntw_fail
    cmp rdx, 63
    ja .Lw34_ntw_fail
    mov rax, [rsp]
    lea rax, [rax + rdx + 2]
    cmp rax, 255
    ja .Lw34_ntw_fail
    mov rax, [rsp]
    mov [r13 + rax], dl
    inc qword ptr [rsp]
    xor r8d, r8d
.Lw34_ntw_copy:
    cmp r8, rdx
    jae .Lw34_ntw_copied
    mov rax, [rsp + 8]
    add rax, r8
    movzx eax, byte ptr [rbx + rax]
    cmp rax, 65
    jb .Lw34_ntw_store
    cmp rax, 90
    ja .Lw34_ntw_store
    add rax, 32
.Lw34_ntw_store:
    mov rcx, [rsp]
    mov [r13 + rcx], al
    inc qword ptr [rsp]
    inc r8
    jmp .Lw34_ntw_copy
.Lw34_ntw_copied:
    mov rax, [rsp + 8]
    add rax, rdx
    inc rax
    mov [rsp + 8], rax
    jmp .Lw34_ntw_label
.Lw34_ntw_done:
    mov rax, [rsp]
    mov byte ptr [r13 + rax], 0
    inc rax
    jmp .Lw34_ntw_ret
.Lw34_ntw_root:
    mov byte ptr [r13], 0
    mov rax, 1
    jmp .Lw34_ntw_ret
.Lw34_ntw_fail:
    mov rax, -1
.Lw34_ntw_ret:
    add rsp, 32
    pop r13
    pop r12
    pop rbx
    ret

# decode_name_msg: rdi = msg pos, rsi = out (256)
# -> rax = wire len or -1. Lowercases; pointer-safe.
yev_w34_decode_name_msg:
    push rbx
    push r12
    push r13
    sub rsp, 48
    mov rbx, rdi
    mov r12, rsi
    mov qword ptr [rsp], 0
    mov qword ptr [rsp + 8], 0
.Lw34_dnm_loop:
    cmp rbx, [rip + yev_w34_msg_len]
    jae .Lw34_dnm_fail
    lea rax, [rip + yev_w34_msg]
    movzx eax, byte ptr [rax + rbx]
    test rax, rax
    jz .Lw34_dnm_done
    cmp rax, 192
    jae .Lw34_dnm_ptr
    cmp rax, 63
    ja .Lw34_dnm_fail
    mov r13, rax
    lea rax, [rbx + r13 + 1]
    cmp rax, [rip + yev_w34_msg_len]
    ja .Lw34_dnm_fail
    mov rax, [rsp]
    lea rax, [rax + r13 + 2]
    cmp rax, 255
    ja .Lw34_dnm_fail
    mov rax, [rsp]
    mov rdx, rax
    mov rax, r13
    mov [r12 + rdx], al
    inc qword ptr [rsp]
    xor ecx, ecx
.Lw34_dnm_copy:
    cmp rcx, r13
    jae .Lw34_dnm_copied
    lea rax, [rip + yev_w34_msg]
    lea rax, [rax + rbx + 1]
    movzx eax, byte ptr [rax + rcx]
    cmp rax, 65
    jb .Lw34_dnm_store
    cmp rax, 90
    ja .Lw34_dnm_store
    add rax, 32
.Lw34_dnm_store:
    mov rdx, [rsp]
    mov [r12 + rdx], al
    inc qword ptr [rsp]
    inc rcx
    jmp .Lw34_dnm_copy
.Lw34_dnm_copied:
    lea rbx, [rbx + r13 + 1]
    jmp .Lw34_dnm_loop
.Lw34_dnm_ptr:
    lea rax, [rbx + 2]
    cmp rax, [rip + yev_w34_msg_len]
    ja .Lw34_dnm_fail
    lea rax, [rip + yev_w34_msg]
    movzx eax, byte ptr [rax + rbx]
    and rax, 63
    shl rax, 8
    lea rdx, [rip + yev_w34_msg]
    movzx edx, byte ptr [rdx + rbx + 1]
    or rax, rdx
    mov rbx, rax
    inc qword ptr [rsp + 8]
    cmp qword ptr [rsp + 8], 16
    ja .Lw34_dnm_fail
    jmp .Lw34_dnm_loop
.Lw34_dnm_done:
    mov rax, [rsp]
    mov byte ptr [r12 + rax], 0
    inc rax
    jmp .Lw34_dnm_ret
.Lw34_dnm_fail:
    mov rax, -1
.Lw34_dnm_ret:
    add rsp, 48
    pop r13
    pop r12
    pop rbx
    ret

# pool_alloc: rdi = len -> rax = ptr or 0.
yev_w34_pool_alloc:
    mov rax, [rip + yev_w34_pool_len]
    add rax, rdi
    cmp rax, 262144
    ja .Lw34_pa_fail
    lea rax, [rip + yev_w34_pool]
    add rax, [rip + yev_w34_pool_len]
    add [rip + yev_w34_pool_len], rdi
    ret
.Lw34_pa_fail:
    xor eax, eax
    ret

# rec_ptr: rdi = index -> rax = record ptr.
yev_w34_rec_ptr:
    lea rax, [rdi * 8]
    lea rax, [rax + rdi * 4]
    shl rax, 3
    lea rcx, [rip + yev_w34_records]
    add rax, rcx
    ret

# canon_rdata: rdi = type, rsi = rdata msg pos,
# rdx = rdata len, rcx = out (pool, cap 70000)
# -> rax = canonical length or -1 (RFC 4034 6.3: embedded
# names decompressed + lowercased for the types that have
# them; everything else verbatim).
yev_w34_canon_rdata:
    push rbx
    push r12
    push r13
    push r14
    sub rsp, 64
    mov rbx, rdi
    mov r12, rsi
    mov r13, rdx
    mov r14, rcx
    mov qword ptr [rsp], 0
    # single-name types: NS 2, CNAME 5, PTR 12, DNAME 39
    cmp rbx, 2
    je .Lw34_cr_name
    cmp rbx, 5
    je .Lw34_cr_name
    cmp rbx, 12
    je .Lw34_cr_name
    cmp rbx, 39
    je .Lw34_cr_name
    cmp rbx, 6
    je .Lw34_cr_soa
    cmp rbx, 15
    je .Lw34_cr_mx
    cmp rbx, 33
    je .Lw34_cr_srv
    cmp rbx, 46
    je .Lw34_cr_rrsig
    cmp rbx, 47
    je .Lw34_cr_nsec
    jmp .Lw34_cr_verbatim
.Lw34_cr_name:
    mov rdi, r12
    mov rsi, r14
    call yev_w34_decode_name_msg
    jmp .Lw34_cr_ret
.Lw34_cr_soa:
    mov rdi, r12
    mov rsi, r14
    call yev_w34_decode_name_msg
    cmp rax, -1
    je .Lw34_cr_ret
    mov [rsp], rax
    lea rdi, [rip + yev_w34_msg]
    mov rsi, [rip + yev_w34_msg_len]
    mov rdx, r12
    call yev_w12_dns_skip_name
    cmp rax, -1
    je .Lw34_cr_fail
    mov [rsp + 8], rax
    mov rdi, rax
    lea rsi, [r14 + rax]
    sub rsi, r12
    # second name into out + first len: recompute dst
    mov rsi, r14
    add rsi, [rsp]
    call yev_w34_decode_name_msg
    cmp rax, -1
    je .Lw34_cr_ret
    add [rsp], rax
    lea rdi, [rip + yev_w34_msg]
    mov rsi, [rip + yev_w34_msg_len]
    mov rdx, [rsp + 8]
    call yev_w12_dns_skip_name
    cmp rax, -1
    je .Lw34_cr_fail
    mov rcx, r12
    add rcx, r13
    sub rcx, rax
    cmp rcx, 20
    jne .Lw34_cr_fail
    lea rsi, [rip + yev_w34_msg]
    add rsi, rax
    mov rdi, r14
    add rdi, [rsp]
    mov rdx, 20
    call yev_w12_memcpy
    mov rax, [rsp]
    add rax, 20
    jmp .Lw34_cr_ret
.Lw34_cr_mx:
    cmp r13, 3
    jb .Lw34_cr_fail
    lea rsi, [rip + yev_w34_msg]
    add rsi, r12
    mov rdi, r14
    mov rdx, 2
    call yev_w12_memcpy
    lea rdi, [r12 + 2]
    lea rsi, [r14 + 2]
    call yev_w34_decode_name_msg
    cmp rax, -1
    je .Lw34_cr_ret
    add rax, 2
    jmp .Lw34_cr_ret
.Lw34_cr_srv:
    cmp r13, 7
    jb .Lw34_cr_fail
    lea rsi, [rip + yev_w34_msg]
    add rsi, r12
    mov rdi, r14
    mov rdx, 6
    call yev_w12_memcpy
    lea rdi, [r12 + 6]
    lea rsi, [r14 + 6]
    call yev_w34_decode_name_msg
    cmp rax, -1
    je .Lw34_cr_ret
    add rax, 6
    jmp .Lw34_cr_ret
.Lw34_cr_rrsig:
    cmp r13, 19
    jb .Lw34_cr_fail
    lea rsi, [rip + yev_w34_msg]
    add rsi, r12
    mov rdi, r14
    mov rdx, 18
    call yev_w12_memcpy
    lea rdi, [r12 + 18]
    lea rsi, [r14 + 18]
    call yev_w34_decode_name_msg
    cmp rax, -1
    je .Lw34_cr_ret
    mov [rsp], rax
    lea rdi, [rip + yev_w34_msg]
    mov rsi, [rip + yev_w34_msg_len]
    lea rdx, [r12 + 18]
    call yev_w12_dns_skip_name
    cmp rax, -1
    je .Lw34_cr_fail
    mov rcx, r12
    add rcx, r13
    sub rcx, rax
    lea rsi, [rip + yev_w34_msg]
    add rsi, rax
    mov rdi, r14
    add rdi, 18
    add rdi, [rsp]
    mov rdx, rcx
    push rcx
    call yev_w12_memcpy
    pop rcx
    mov rax, [rsp]
    add rax, 18
    add rax, rcx
    jmp .Lw34_cr_ret
.Lw34_cr_nsec:
    mov rdi, r12
    mov rsi, r14
    call yev_w34_decode_name_msg
    cmp rax, -1
    je .Lw34_cr_ret
    mov [rsp], rax
    lea rdi, [rip + yev_w34_msg]
    mov rsi, [rip + yev_w34_msg_len]
    mov rdx, r12
    call yev_w12_dns_skip_name
    cmp rax, -1
    je .Lw34_cr_fail
    mov rcx, r12
    add rcx, r13
    sub rcx, rax
    lea rsi, [rip + yev_w34_msg]
    add rsi, rax
    mov rdi, r14
    add rdi, [rsp]
    mov rdx, rcx
    push rcx
    call yev_w12_memcpy
    pop rcx
    mov rax, [rsp]
    add rax, rcx
    jmp .Lw34_cr_ret
.Lw34_cr_verbatim:
    lea rsi, [rip + yev_w34_msg]
    add rsi, r12
    mov rdi, r14
    mov rdx, r13
    call yev_w12_memcpy
    mov rax, r13
    jmp .Lw34_cr_ret
.Lw34_cr_fail:
    mov rax, -1
.Lw34_cr_ret:
    add rsp, 64
    pop r14
    pop r13
    pop r12
    pop rbx
    ret

# parse_msg: parse yev_w34_msg into records.
# -> rax = 1 ok / 0 malformed. Question already checked.
yev_w34_parse_msg:
    push rbx
    push r12
    push r13
    push r14
    push r15
    sub rsp, 96
    mov qword ptr [rip + yev_w34_rec_count], 0
    mov qword ptr [rip + yev_w34_pool_len], 0
    cmp qword ptr [rip + yev_w34_msg_len], 12
    jb .Lw34_pm_fail
    lea rax, [rip + yev_w34_msg]
    movzx eax, byte ptr [rax + 3]
    and rax, 15
    mov [rip + yev_w34_msg_rcode], rax
    # skip questions
    lea rax, [rip + yev_w34_msg]
    movzx r8d, byte ptr [rax + 4]
    shl r8, 8
    movzx eax, byte ptr [rax + 5]
    or r8, rax
    mov [rsp], r8
    mov qword ptr [rsp + 8], 12
.Lw34_pm_skip_q:
    cmp qword ptr [rsp], 0
    je .Lw34_pm_sections
    lea rdi, [rip + yev_w34_msg]
    mov rsi, [rip + yev_w34_msg_len]
    mov rdx, [rsp + 8]
    call yev_w12_dns_skip_name
    cmp rax, -1
    je .Lw34_pm_fail
    add rax, 4
    cmp rax, [rip + yev_w34_msg_len]
    ja .Lw34_pm_fail
    mov [rsp + 8], rax
    dec qword ptr [rsp]
    jmp .Lw34_pm_skip_q
.Lw34_pm_sections:
    mov qword ptr [rsp + 16], 0
.Lw34_pm_section:
    cmp qword ptr [rsp + 16], 3
    jae .Lw34_pm_ok
    mov rax, [rsp + 16]
    lea rcx, [rip + yev_w34_msg]
    movzx r8d, byte ptr [rcx + rax * 2 + 6]
    shl r8, 8
    movzx eax, byte ptr [rcx + rax * 2 + 7]
    or r8, rax
    mov [rsp + 24], r8
.Lw34_pm_rr:
    cmp qword ptr [rsp + 24], 0
    je .Lw34_pm_next_section
    dec qword ptr [rsp + 24]
    cmp qword ptr [rip + yev_w34_rec_count], 256
    jae .Lw34_pm_fail
    # owner into tmpa, then pool copy
    mov rdi, [rsp + 8]
    lea rsi, [rip + yev_w34_parse_owner]
    call yev_w34_decode_name_msg
    cmp rax, -1
    je .Lw34_pm_fail
    mov [rsp + 32], rax
    lea rdi, [rip + yev_w34_msg]
    mov rsi, [rip + yev_w34_msg_len]
    mov rdx, [rsp + 8]
    call yev_w12_dns_skip_name
    cmp rax, -1
    je .Lw34_pm_fail
    mov [rsp + 8], rax
    lea rax, [rax + 10]
    cmp rax, [rip + yev_w34_msg_len]
    ja .Lw34_pm_fail
    lea rcx, [rip + yev_w34_msg]
    add rcx, [rsp + 8]
    movzx eax, byte ptr [rcx]
    shl rax, 8
    movzx edx, byte ptr [rcx + 1]
    or rax, rdx
    mov [rsp + 40], rax
    movzx eax, byte ptr [rcx + 2]
    shl rax, 8
    movzx edx, byte ptr [rcx + 3]
    or rax, rdx
    mov [rsp + 48], rax
    lea rdi, [rcx + 4]
    push rcx
    call yev_w34_be32
    pop rcx
    mov [rsp + 56], rax
    movzx eax, byte ptr [rcx + 8]
    shl rax, 8
    movzx edx, byte ptr [rcx + 9]
    or rax, rdx
    mov [rsp + 64], rax
    add qword ptr [rsp + 8], 10
    mov rax, [rsp + 8]
    add rax, [rsp + 64]
    cmp rax, [rip + yev_w34_msg_len]
    ja .Lw34_pm_fail
    # skip OPT pseudo-record
    cmp qword ptr [rsp + 40], 41
    je .Lw34_pm_skip_rr
    mov rdi, [rip + yev_w34_rec_count]
    call yev_w34_rec_ptr
    mov rbx, rax
    mov rdi, [rsp + 32]
    call yev_w34_pool_alloc
    test rax, rax
    jz .Lw34_pm_fail
    mov [rbx], rax
    mov rax, [rsp + 32]
    mov [rbx + 8], rax
    mov rdi, [rbx]
    lea rsi, [rip + yev_w34_parse_owner]
    mov rdx, [rsp + 32]
    call yev_w12_memcpy
    mov rax, [rsp + 40]
    mov [rbx + 16], rax
    mov rax, [rsp + 48]
    mov [rbx + 24], rax
    mov rax, [rsp + 56]
    mov [rbx + 32], rax
    mov rax, [rsp + 8]
    mov [rbx + 40], rax
    mov rax, [rsp + 64]
    mov [rbx + 48], rax
    mov rax, [rsp + 16]
    mov [rbx + 72], rax
    mov qword ptr [rbx + 80], 0
    # canon rdata: alloc rdlen + 512 slack for decompression
    mov rdi, [rsp + 64]
    add rdi, 512
    call yev_w34_pool_alloc
    test rax, rax
    jz .Lw34_pm_fail
    mov [rbx + 56], rax
    mov rdi, [rsp + 40]
    mov rsi, [rsp + 8]
    mov rdx, [rsp + 64]
    mov rcx, rax
    call yev_w34_canon_rdata
    cmp rax, -1
    je .Lw34_pm_fail
    mov [rbx + 64], rax
    inc qword ptr [rip + yev_w34_rec_count]
.Lw34_pm_skip_rr:
    mov rax, [rsp + 64]
    add [rsp + 8], rax
    jmp .Lw34_pm_rr
.Lw34_pm_next_section:
    inc qword ptr [rsp + 16]
    jmp .Lw34_pm_section
.Lw34_pm_ok:
    mov rax, 1
    jmp .Lw34_pm_ret
.Lw34_pm_fail:
    xor eax, eax
.Lw34_pm_ret:
    add rsp, 96
    pop r15
    pop r14
    pop r13
    pop r12
    pop rbx
    ret

# check_response: rdi = qname wire, rsi = len, rdx = qtype,
# rcx = id -> rax = 1 if msg answers the question.
yev_w34_check_response:
    push rbx
    push r12
    push r13
    push r14
    mov rbx, rdi
    mov r12, rsi
    mov r13, rdx
    mov r14, rcx
    cmp qword ptr [rip + yev_w34_msg_len], 12
    jb .Lw34_chr_no
    lea rax, [rip + yev_w34_msg]
    movzx ecx, byte ptr [rax]
    shl rcx, 8
    movzx eax, byte ptr [rax + 1]
    or rcx, rax
    cmp rcx, r14
    jne .Lw34_chr_no
    lea rax, [rip + yev_w34_msg]
    movzx eax, byte ptr [rax + 2]
    and rax, 128
    jz .Lw34_chr_no
    lea rax, [rip + yev_w34_msg]
    movzx eax, byte ptr [rax + 4]
    test rax, rax
    jnz .Lw34_chr_no
    lea rax, [rip + yev_w34_msg]
    movzx eax, byte ptr [rax + 5]
    cmp rax, 1
    jne .Lw34_chr_no
    mov rdi, 12
    lea rsi, [rip + yev_w34_qcheck]
    call yev_w34_decode_name_msg
    cmp rax, r12
    jne .Lw34_chr_no
    lea rdi, [rip + yev_w34_qcheck]
    mov rsi, rbx
    mov rdx, r12
    call yev_w34_memeq
    test rax, rax
    jz .Lw34_chr_no
    lea rdi, [rip + yev_w34_msg]
    mov rsi, [rip + yev_w34_msg_len]
    mov rdx, 12
    call yev_w12_dns_skip_name
    cmp rax, -1
    je .Lw34_chr_no
    lea rcx, [rax + 4]
    cmp rcx, [rip + yev_w34_msg_len]
    ja .Lw34_chr_no
    lea rcx, [rip + yev_w34_msg]
    movzx edx, byte ptr [rcx + rax]
    shl rdx, 8
    movzx eax, byte ptr [rcx + rax + 1]
    or rdx, rax
    cmp rdx, r13
    jne .Lw34_chr_no
    mov rax, 1
    jmp .Lw34_chr_ret
.Lw34_chr_no:
    xor eax, eax
.Lw34_chr_ret:
    pop r14
    pop r13
    pop r12
    pop rbx
    ret

# build_query: rdi = wire, rsi = len, rdx = qtype,
# rcx = id -> rax = query length. RD=1, CD=1, EDNS
# DO=1, UDP size 4096.
yev_w34_build_query:
    push rbx
    push r12
    lea rbx, [rip + yev_w34_query_buf]
    mov rax, rcx
    shr rax, 8
    mov [rbx], al
    mov [rbx + 1], cl
    mov byte ptr [rbx + 2], 1
    mov byte ptr [rbx + 3], 16
    mov byte ptr [rbx + 4], 0
    mov byte ptr [rbx + 5], 1
    mov byte ptr [rbx + 6], 0
    mov byte ptr [rbx + 7], 0
    mov byte ptr [rbx + 8], 0
    mov byte ptr [rbx + 9], 0
    mov byte ptr [rbx + 10], 0
    mov byte ptr [rbx + 11], 1
    lea r12, [rbx + 12]
    push rdx
    push rsi
    mov rdx, rsi
    mov rsi, rdi
    mov rdi, r12
    call yev_w12_memcpy
    pop rsi
    pop rdx
    lea rax, [r12 + rsi]
    mov rcx, rdx
    shr rcx, 8
    mov [rax], cl
    mov [rax + 1], dl
    mov byte ptr [rax + 2], 0
    mov byte ptr [rax + 3], 1
    mov byte ptr [rax + 4], 0
    mov byte ptr [rax + 5], 0
    mov byte ptr [rax + 6], 41
    mov byte ptr [rax + 7], 16
    mov byte ptr [rax + 8], 0
    mov byte ptr [rax + 9], 0
    mov byte ptr [rax + 10], 0
    mov byte ptr [rax + 11], 0
    mov byte ptr [rax + 12], 128
    mov byte ptr [rax + 13], 0
    mov byte ptr [rax + 14], 0
    mov byte ptr [rax + 15], 0
    lea rax, [rax + 16]
    sub rax, rbx
    pop r12
    pop rbx
    ret

# query_one_server: rdi = server entry, rsi = wire,
# rdx = len, rcx = qtype -> rax = 1 ok (msg parsed),
# 0 transport/rcode failure (try next server).
yev_w34_query_one:
    push rbx
    push r12
    push r13
    push r14
    push r15
    sub rsp, 160
    mov rbx, rdi
    mov r12, rsi
    mov r13, rdx
    mov r14, rcx
    mov qword ptr [rsp + 96], -1
    # random id
    mov rax, 318
    lea rdi, [rsp + 104]
    mov rsi, 2
    xor edx, edx
    syscall
    cmp rax, 2
    je .Lw34_qo_id
    mov rax, 228
    xor edi, edi
    lea rsi, [rsp + 112]
    syscall
    mov rax, [rsp + 120]
    mov [rsp + 104], rax
.Lw34_qo_id:
    movzx eax, byte ptr [rsp + 104]
    shl rax, 8
    movzx ecx, byte ptr [rsp + 105]
    or rax, rcx
    mov [rsp + 104], rax
    mov rdi, r12
    mov rsi, r13
    mov rdx, r14
    mov rcx, rax
    call yev_w34_build_query
    mov [rsp + 88], rax
    # UDP socket
    mov rax, 41
    mov rdi, [rbx]
    mov rsi, 2
    xor edx, edx
    syscall
    test rax, rax
    js .Lw34_qo_fail
    mov [rsp + 96], rax
    mov rdi, rbx
    mov rsi, [rip + yev_w34_dns_port]
    lea rdx, [rsp + 32]
    call yev_w12_sockaddr
    mov [rsp + 80], rax
    mov rax, 42
    mov rdi, [rsp + 96]
    lea rsi, [rsp + 32]
    mov rdx, [rsp + 80]
    syscall
    test rax, rax
    jnz .Lw34_qo_close_fail
    mov qword ptr [rsp + 64], 2
    mov qword ptr [rsp + 72], 0
    mov rax, 54
    mov rdi, [rsp + 96]
    mov rsi, 1
    mov rdx, 20
    lea r10, [rsp + 64]
    mov r8, 16
    syscall
    mov qword ptr [rsp + 144], 0
.Lw34_qo_send:
    mov rax, 44
    mov rdi, [rsp + 96]
    lea rsi, [rip + yev_w34_query_buf]
    mov rdx, [rsp + 88]
    xor r10d, r10d
    xor r8d, r8d
    xor r9d, r9d
    syscall
    cmp rax, [rsp + 88]
    jne .Lw34_qo_retry
    mov qword ptr [rsp + 128], 0
.Lw34_qo_recv:
    cmp qword ptr [rsp + 128], 4
    jae .Lw34_qo_close_fail
    inc qword ptr [rsp + 128]
    mov rax, 45
    mov rdi, [rsp + 96]
    lea rsi, [rip + yev_w34_msg]
    mov rdx, 65536
    xor r10d, r10d
    xor r8d, r8d
    xor r9d, r9d
    syscall
    cmp rax, -4
    je .Lw34_qo_recv
    test rax, rax
    js .Lw34_qo_retry
    mov [rip + yev_w34_msg_len], rax
    mov rdi, r12
    mov rsi, r13
    mov rdx, r14
    mov rcx, [rsp + 104]
    call yev_w34_check_response
    test rax, rax
    jz .Lw34_qo_recv
    # TC bit -> TCP fallback
    lea rax, [rip + yev_w34_msg]
    movzx eax, byte ptr [rax + 2]
    and rax, 2
    jnz .Lw34_qo_tcp
    jmp .Lw34_qo_parse
.Lw34_qo_retry:
    inc qword ptr [rsp + 144]
    cmp qword ptr [rsp + 144], 3
    jb .Lw34_qo_send
    jmp .Lw34_qo_close_fail
.Lw34_qo_tcp:
    mov rax, 3
    mov rdi, [rsp + 96]
    syscall
    mov qword ptr [rsp + 96], -1
    mov rax, 41
    mov rdi, [rbx]
    mov rsi, 1
    xor edx, edx
    syscall
    test rax, rax
    js .Lw34_qo_fail
    mov [rsp + 96], rax
    mov qword ptr [rsp + 64], 5
    mov qword ptr [rsp + 72], 0
    mov rax, 54
    mov rdi, [rsp + 96]
    mov rsi, 1
    mov rdx, 20
    lea r10, [rsp + 64]
    mov r8, 16
    syscall
    mov rax, 54
    mov rdi, [rsp + 96]
    mov rsi, 1
    mov rdx, 21
    lea r10, [rsp + 64]
    mov r8, 16
    syscall
    mov rax, 42
    mov rdi, [rsp + 96]
    lea rsi, [rsp + 32]
    mov rdx, [rsp + 80]
    syscall
    test rax, rax
    jnz .Lw34_qo_close_fail
    # frame: 2-byte length in tmpa, then query
    mov rax, [rsp + 88]
    lea rcx, [rip + yev_w34_tcp_len]
    mov rdx, rax
    shr rdx, 8
    mov [rcx], dl
    mov [rcx + 1], al
    mov qword ptr [rsp + 128], 0
.Lw34_qo_tcp_send_len:
    cmp qword ptr [rsp + 128], 2
    jae .Lw34_qo_tcp_send_q_init
    mov rax, 44
    mov rdi, [rsp + 96]
    lea rsi, [rip + yev_w34_tcp_len]
    add rsi, [rsp + 128]
    mov rdx, 2
    sub rdx, [rsp + 128]
    xor r10d, r10d
    xor r8d, r8d
    xor r9d, r9d
    syscall
    cmp rax, -4
    je .Lw34_qo_tcp_send_len
    test rax, rax
    jle .Lw34_qo_close_fail
    add [rsp + 128], rax
    jmp .Lw34_qo_tcp_send_len
.Lw34_qo_tcp_send_q_init:
    mov qword ptr [rsp + 128], 0
.Lw34_qo_tcp_send_q:
    mov rax, [rsp + 128]
    cmp rax, [rsp + 88]
    jae .Lw34_qo_tcp_recv_len_init
    mov rax, 44
    mov rdi, [rsp + 96]
    lea rsi, [rip + yev_w34_query_buf]
    add rsi, [rsp + 128]
    mov rdx, [rsp + 88]
    sub rdx, [rsp + 128]
    xor r10d, r10d
    xor r8d, r8d
    xor r9d, r9d
    syscall
    cmp rax, -4
    je .Lw34_qo_tcp_send_q
    test rax, rax
    jle .Lw34_qo_close_fail
    add [rsp + 128], rax
    jmp .Lw34_qo_tcp_send_q
.Lw34_qo_tcp_recv_len_init:
    mov qword ptr [rsp + 128], 0
.Lw34_qo_tcp_recv_len:
    cmp qword ptr [rsp + 128], 2
    jae .Lw34_qo_tcp_have_len
    mov rax, 45
    mov rdi, [rsp + 96]
    lea rsi, [rip + yev_w34_tcp_len]
    add rsi, [rsp + 128]
    mov rdx, 2
    sub rdx, [rsp + 128]
    xor r10d, r10d
    xor r8d, r8d
    xor r9d, r9d
    syscall
    cmp rax, -4
    je .Lw34_qo_tcp_recv_len
    test rax, rax
    jle .Lw34_qo_close_fail
    add [rsp + 128], rax
    jmp .Lw34_qo_tcp_recv_len
.Lw34_qo_tcp_have_len:
    lea rax, [rip + yev_w34_tcp_len]
    movzx ecx, byte ptr [rax]
    shl rcx, 8
    movzx eax, byte ptr [rax + 1]
    or rcx, rax
    cmp rcx, 12
    jb .Lw34_qo_close_fail
    mov [rsp + 136], rcx
    mov qword ptr [rsp + 128], 0
.Lw34_qo_tcp_recv:
    mov rax, [rsp + 128]
    cmp rax, [rsp + 136]
    jae .Lw34_qo_tcp_done
    mov rax, 45
    mov rdi, [rsp + 96]
    lea rsi, [rip + yev_w34_msg]
    add rsi, [rsp + 128]
    mov rdx, [rsp + 136]
    sub rdx, [rsp + 128]
    xor r10d, r10d
    xor r8d, r8d
    xor r9d, r9d
    syscall
    cmp rax, -4
    je .Lw34_qo_tcp_recv
    test rax, rax
    jle .Lw34_qo_close_fail
    add [rsp + 128], rax
    jmp .Lw34_qo_tcp_recv
.Lw34_qo_tcp_done:
    mov rax, [rsp + 136]
    mov [rip + yev_w34_msg_len], rax
    mov rdi, r12
    mov rsi, r13
    mov rdx, r14
    mov rcx, [rsp + 104]
    call yev_w34_check_response
    test rax, rax
    jz .Lw34_qo_close_fail
.Lw34_qo_parse:
    call yev_w34_parse_msg
    test rax, rax
    jz .Lw34_qo_close_fail
    cmp qword ptr [rip + yev_w34_msg_rcode], 0
    je .Lw34_qo_ok
    cmp qword ptr [rip + yev_w34_msg_rcode], 3
    je .Lw34_qo_ok
    jmp .Lw34_qo_close_fail
.Lw34_qo_ok:
    mov rax, 3
    mov rdi, [rsp + 96]
    syscall
    mov rax, 1
    jmp .Lw34_qo_ret
.Lw34_qo_close_fail:
    cmp qword ptr [rsp + 96], 0
    jl .Lw34_qo_fail
    mov rax, 3
    mov rdi, [rsp + 96]
    syscall
.Lw34_qo_fail:
    xor eax, eax
.Lw34_qo_ret:
    add rsp, 160
    pop r15
    pop r14
    pop r13
    pop r12
    pop rbx
    ret

# query: rdi = wire, rsi = len, rdx = qtype -> rax = 1
# when some server answered (rcode 0/3, parsed).
yev_w34_query:
    push rbx
    push r12
    push r13
    push r14
    mov rbx, rdi
    mov r12, rsi
    mov r13, rdx
    xor r14d, r14d
.Lw34_q_loop:
    cmp r14, [rip + yev_w34_server_count]
    jae .Lw34_q_fail
    lea rax, [r14 * 4]
    shl rax, 3
    lea rdi, [rip + yev_w34_servers]
    add rdi, rax
    mov rsi, rbx
    mov rdx, r12
    mov rcx, r13
    call yev_w34_query_one
    test rax, rax
    jnz .Lw34_q_ok
    inc r14
    jmp .Lw34_q_loop
.Lw34_q_ok:
    mov rax, 1
    jmp .Lw34_q_ret
.Lw34_q_fail:
    xor eax, eax
.Lw34_q_ret:
    pop r14
    pop r13
    pop r12
    pop rbx
    ret

# load_servers: override entry or /etc/resolv.conf.
yev_w34_load_servers:
    cmp qword ptr [rip + yev_w34_ns_set], 0
    je .Lw34_ls_resolv
    lea rdi, [rip + yev_w34_servers]
    lea rsi, [rip + yev_w34_ns_entry]
    mov rdx, 32
    call yev_w12_memcpy
    mov qword ptr [rip + yev_w34_server_count], 1
    ret
.Lw34_ls_resolv:
    lea rdi, [rip + yev_w34_servers]
    call yev_w12_resolv_servers
    mov [rip + yev_w34_server_count], rax
    ret

# env_get: rdi = name ptr, rsi = name len -> rax = value
# ptr (NUL-terminated) or 0.
yev_w34_env_get:
    push rbx
    push r12
    push r13
    push r14
    mov rbx, rdi
    mov r12, rsi
    mov rax, [rip + yev_argv]
    test rax, rax
    jz .Lw34_eg_none
    mov rcx, [rip + yev_argc]
    lea r13, [rax + rcx * 8 + 8]
.Lw34_eg_next:
    mov r14, [r13]
    test r14, r14
    jz .Lw34_eg_none
    xor ecx, ecx
.Lw34_eg_cmp:
    cmp rcx, r12
    jae .Lw34_eg_eq
    movzx eax, byte ptr [rbx + rcx]
    cmp al, [r14 + rcx]
    jne .Lw34_eg_no
    inc rcx
    jmp .Lw34_eg_cmp
.Lw34_eg_eq:
    cmp byte ptr [r14 + rcx], 61
    jne .Lw34_eg_no
    lea rax, [r14 + rcx + 1]
    jmp .Lw34_eg_ret
.Lw34_eg_no:
    add r13, 8
    jmp .Lw34_eg_next
.Lw34_eg_none:
    xor eax, eax
.Lw34_eg_ret:
    pop r14
    pop r13
    pop r12
    pop rbx
    ret

# str_len: rdi = ptr -> rax.
yev_w34_str_len:
    xor eax, eax
.Lw34_sl_loop:
    cmp byte ptr [rdi + rax], 0
    je .Lw34_sl_ret
    inc rax
    jmp .Lw34_sl_loop
.Lw34_sl_ret:
    ret

# parse_dec: rdi = ptr, rsi = len -> rax = value or -1.
yev_w34_parse_dec:
    test rsi, rsi
    jz .Lw34_pdec_fail
    xor eax, eax
    xor ecx, ecx
.Lw34_pdec_loop:
    cmp rcx, rsi
    jae .Lw34_pdec_ret
    movzx edx, byte ptr [rdi + rcx]
    cmp rdx, 48
    jb .Lw34_pdec_fail
    cmp rdx, 57
    ja .Lw34_pdec_fail
    mov r8, rax
    shl rax, 3
    lea rax, [rax + r8 * 2]
    lea rax, [rax + rdx - 48]
    cmp rax, 100000000
    ja .Lw34_pdec_fail
    inc rcx
    jmp .Lw34_pdec_loop
.Lw34_pdec_fail:
    mov rax, -1
.Lw34_pdec_ret:
    ret

# hex_val: al = char -> rax = 0..15 or -1.
yev_w34_hex_val:
    movzx eax, al
    cmp rax, 48
    jb .Lw34_hv_fail
    cmp rax, 57
    jbe .Lw34_hv_digit
    cmp rax, 97
    jb .Lw34_hv_upper
    cmp rax, 102
    ja .Lw34_hv_fail
    sub rax, 87
    ret
.Lw34_hv_upper:
    cmp rax, 65
    jb .Lw34_hv_fail
    cmp rax, 70
    ja .Lw34_hv_fail
    sub rax, 55
    ret
.Lw34_hv_digit:
    sub rax, 48
    ret
.Lw34_hv_fail:
    mov rax, -1
    ret

    .section .rodata
.Lw34_env_dnssec: .asciz "YEV_DNSSEC"
.Lw34_env_anchor: .asciz "YEV_DNSSEC_ANCHOR"
.Lw34_env_ns: .asciz "YEV_DNS_NAMESERVER"
    .text

# env_init: defaults + overrides, once. Malformed
# override sets anchor_bad (fail closed), never silently
# falls back to the root anchor / plain resolution.
yev_w34_env_init:
    push rbx
    push r12
    push r13
    push r14
    push r15
    sub rsp, 96
    cmp qword ptr [rip + yev_w34_env_done], 0
    jne .Lw34_ei_ret
    mov qword ptr [rip + yev_w34_env_done], 1
    mov qword ptr [rip + yev_w34_dns_port], 53
    mov qword ptr [rip + yev_w34_dnssec_off], 0
    mov qword ptr [rip + yev_w34_anchor_bad], 0
    mov qword ptr [rip + yev_w34_ns_set], 0
    lea rax, [rip + yev_w34_anchor_zone]
    mov byte ptr [rax], 0
    mov qword ptr [rip + yev_w34_anchor_zone_len], 1
    lea rdi, [rip + yev_w34_anchor_ds]
    lea rsi, [rip + yev_w34_root_anchor_ds]
    mov rdx, [rip + .Lw34_root_anchor_ds_len]
    mov [rip + yev_w34_anchor_ds_len], rdx
    call yev_w12_memcpy
    # YEV_DNSSEC
    lea rdi, [rip + .Lw34_env_dnssec]
    mov rsi, 10
    call yev_w34_env_get
    test rax, rax
    jz .Lw34_ei_ns
    mov rbx, rax
    mov rdi, rax
    call yev_w34_str_len
    cmp rax, 3
    je .Lw34_ei_off_check
    cmp rax, 2
    je .Lw34_ei_on_check
    jmp .Lw34_ei_bad
.Lw34_ei_off_check:
    cmp byte ptr [rbx], 111
    jne .Lw34_ei_bad
    cmp byte ptr [rbx + 1], 102
    jne .Lw34_ei_bad
    cmp byte ptr [rbx + 2], 102
    jne .Lw34_ei_bad
    mov qword ptr [rip + yev_w34_dnssec_off], 1
    mov qword ptr [rip + yev_w34_dnssec_status], 4
    jmp .Lw34_ei_ns
.Lw34_ei_on_check:
    cmp byte ptr [rbx], 111
    jne .Lw34_ei_bad
    cmp byte ptr [rbx + 1], 110
    jne .Lw34_ei_bad
    jmp .Lw34_ei_ns
.Lw34_ei_bad:
    mov qword ptr [rip + yev_w34_anchor_bad], 1
.Lw34_ei_ns:
    lea rdi, [rip + .Lw34_env_ns]
    mov rsi, 18
    call yev_w34_env_get
    test rax, rax
    jz .Lw34_ei_anchor
    mov rbx, rax
    mov rdi, rax
    call yev_w34_str_len
    mov r12, rax
    # split ip[:port]; [v6]:port keeps brackets for parse
    mov qword ptr [rsp], 0
    cmp byte ptr [rbx], 91
    je .Lw34_ei_ns_bracket
    xor ecx, ecx
    mov qword ptr [rsp + 8], -1
.Lw34_ei_ns_scan:
    cmp rcx, r12
    jae .Lw34_ei_ns_have
    cmp byte ptr [rbx + rcx], 58
    jne .Lw34_ei_ns_scan_next
    mov [rsp + 8], rcx
.Lw34_ei_ns_scan_next:
    inc rcx
    jmp .Lw34_ei_ns_scan
.Lw34_ei_ns_have:
    cmp qword ptr [rsp + 8], -1
    je .Lw34_ei_ns_ip_only
    # exactly one colon for IPv4 form: last colon split;
    # parse_ip rejects extra colons in the ip part
    mov rax, [rsp + 8]
    mov [rsp], rax
    lea rdi, [rbx + rax + 1]
    mov rsi, r12
    sub rsi, rax
    dec rsi
    call yev_w34_parse_dec
    cmp rax, -1
    je .Lw34_ei_ns_bad
    test rax, rax
    jz .Lw34_ei_ns_bad
    cmp rax, 65535
    ja .Lw34_ei_ns_bad
    mov [rip + yev_w34_dns_port], rax
    jmp .Lw34_ei_ns_parse_ip
.Lw34_ei_ns_ip_only:
    mov [rsp], r12
    jmp .Lw34_ei_ns_parse_ip
.Lw34_ei_ns_bracket:
    xor ecx, ecx
.Lw34_ei_ns_bscan:
    cmp rcx, r12
    jae .Lw34_ei_ns_bad
    cmp byte ptr [rbx + rcx], 93
    je .Lw34_ei_ns_bhave
    inc rcx
    jmp .Lw34_ei_ns_bscan
.Lw34_ei_ns_bhave:
    lea rax, [rcx + 1]
    mov [rsp], rax
    cmp rax, r12
    jae .Lw34_ei_ns_parse_ip
    cmp byte ptr [rbx + rax], 58
    jne .Lw34_ei_ns_bad
    lea rdi, [rbx + rax + 1]
    mov rsi, r12
    sub rsi, rax
    dec rsi
    call yev_w34_parse_dec
    cmp rax, -1
    je .Lw34_ei_ns_bad
    test rax, rax
    jz .Lw34_ei_ns_bad
    cmp rax, 65535
    ja .Lw34_ei_ns_bad
    mov [rip + yev_w34_dns_port], rax
.Lw34_ei_ns_parse_ip:
    mov rdi, rbx
    mov rsi, [rsp]
    lea rdx, [rip + yev_w34_ns_entry]
    call yev_w12_parse_ip
    test rax, rax
    jz .Lw34_ei_ns_bad
    mov qword ptr [rip + yev_w34_ns_set], 1
    jmp .Lw34_ei_anchor
.Lw34_ei_ns_bad:
    mov qword ptr [rip + yev_w34_anchor_bad], 1
.Lw34_ei_anchor:
    lea rdi, [rip + .Lw34_env_anchor]
    mov rsi, 17
    call yev_w34_env_get
    test rax, rax
    jz .Lw34_ei_ret
    mov rbx, rax
    mov rdi, rax
    call yev_w34_str_len
    mov r12, rax
    # zone up to '='
    xor ecx, ecx
.Lw34_ei_zone_scan:
    cmp rcx, r12
    jae .Lw34_ei_anchor_bad
    cmp byte ptr [rbx + rcx], 61
    je .Lw34_ei_zone_have
    inc rcx
    jmp .Lw34_ei_zone_scan
.Lw34_ei_zone_have:
    mov [rsp + 16], rcx
    mov rdi, rbx
    mov rsi, rcx
    lea rdx, [rip + yev_w34_anchor_zone]
    call yev_w34_name_to_wire
    cmp rax, -1
    je .Lw34_ei_anchor_bad
    mov [rip + yev_w34_anchor_zone_len], rax
    mov qword ptr [rip + yev_w34_anchor_ds_len], 0
    mov rax, [rsp + 16]
    inc rax
    mov [rsp + 24], rax
.Lw34_ei_entry:
    mov rax, [rsp + 24]
    cmp rax, r12
    jae .Lw34_ei_anchor_done
    # entry end at ';' or end
    mov rcx, rax
.Lw34_ei_entry_scan:
    cmp rcx, r12
    jae .Lw34_ei_entry_have
    cmp byte ptr [rbx + rcx], 59
    je .Lw34_ei_entry_have
    inc rcx
    jmp .Lw34_ei_entry_scan
.Lw34_ei_entry_have:
    mov [rsp + 32], rcx
    # fields tag,alg,digest,hex within [rsp+24, rsp+32)
    mov qword ptr [rsp + 40], 0
    mov rax, [rsp + 24]
    mov [rsp + 48], rax
.Lw34_ei_field:
    cmp qword ptr [rsp + 40], 3
    jae .Lw34_ei_hex
    mov rcx, [rsp + 48]
.Lw34_ei_field_scan:
    cmp rcx, [rsp + 32]
    jae .Lw34_ei_anchor_bad
    cmp byte ptr [rbx + rcx], 44
    je .Lw34_ei_field_have
    inc rcx
    jmp .Lw34_ei_field_scan
.Lw34_ei_field_have:
    lea rdi, [rbx]
    add rdi, [rsp + 48]
    mov rsi, rcx
    sub rsi, [rsp + 48]
    push rcx
    call yev_w34_parse_dec
    pop rcx
    cmp rax, -1
    je .Lw34_ei_anchor_bad
    mov rdx, [rsp + 40]
    mov [rsp + rdx * 8 + 56], rax
    lea rax, [rcx + 1]
    mov [rsp + 48], rax
    inc qword ptr [rsp + 40]
    jmp .Lw34_ei_field
.Lw34_ei_hex:
    cmp qword ptr [rsp + 56], 65535
    ja .Lw34_ei_anchor_bad
    cmp qword ptr [rsp + 64], 255
    ja .Lw34_ei_anchor_bad
    cmp qword ptr [rsp + 72], 255
    ja .Lw34_ei_anchor_bad
    mov rax, [rsp + 32]
    sub rax, [rsp + 48]
    test rax, rax
    jz .Lw34_ei_anchor_bad
    mov rcx, rax
    and rcx, 1
    jnz .Lw34_ei_anchor_bad
    shr rax, 1
    add rax, 4
    cmp rax, 255
    ja .Lw34_ei_anchor_bad
    mov r13, rax
    mov rax, [rip + yev_w34_anchor_ds_len]
    lea rax, [rax + r13 + 1]
    cmp rax, 4096
    ja .Lw34_ei_anchor_bad
    lea r14, [rip + yev_w34_anchor_ds]
    add r14, [rip + yev_w34_anchor_ds_len]
    mov rax, r13
    mov [r14], al
    mov rax, [rsp + 56]
    mov rcx, rax
    shr rcx, 8
    mov [r14 + 1], cl
    mov [r14 + 2], al
    mov rax, [rsp + 64]
    mov [r14 + 3], al
    mov rax, [rsp + 72]
    mov [r14 + 4], al
    xor r15d, r15d
.Lw34_ei_hex_loop:
    lea rax, [r15 + 4]
    cmp rax, r13
    jae .Lw34_ei_entry_done
    mov rax, [rsp + 48]
    lea rax, [rax + r15 * 2]
    movzx eax, byte ptr [rbx + rax]
    call yev_w34_hex_val
    cmp rax, -1
    je .Lw34_ei_anchor_bad
    shl rax, 4
    mov [rsp + 80], rax
    mov rax, [rsp + 48]
    lea rax, [rax + r15 * 2 + 1]
    movzx eax, byte ptr [rbx + rax]
    call yev_w34_hex_val
    cmp rax, -1
    je .Lw34_ei_anchor_bad
    or rax, [rsp + 80]
    lea rcx, [r15 + 5]
    mov [r14 + rcx], al
    inc r15
    jmp .Lw34_ei_hex_loop
.Lw34_ei_entry_done:
    lea rax, [r13 + 1]
    add [rip + yev_w34_anchor_ds_len], rax
    mov rax, [rsp + 32]
    inc rax
    mov [rsp + 24], rax
    jmp .Lw34_ei_entry
.Lw34_ei_anchor_done:
    cmp qword ptr [rip + yev_w34_anchor_ds_len], 0
    je .Lw34_ei_anchor_bad
    jmp .Lw34_ei_ret
.Lw34_ei_anchor_bad:
    mov qword ptr [rip + yev_w34_anchor_bad], 1
.Lw34_ei_ret:
    add rsp, 96
    pop r15
    pop r14
    pop r13
    pop r12
    pop rbx
    ret


# now_seconds -> rax (realtime).
yev_w34_now_seconds:
    sub rsp, 24
    mov rax, 228
    xor edi, edi
    mov rsi, rsp
    syscall
    mov rax, [rsp]
    add rsp, 24
    ret

# key_tag: rdi = DNSKEY rdata, rsi = len -> rax.
yev_w34_key_tag:
    xor eax, eax
    xor ecx, ecx
.Lw34_kt_loop:
    cmp rcx, rsi
    jae .Lw34_kt_done
    movzx edx, byte ptr [rdi + rcx]
    mov r8, rcx
    and r8, 1
    jnz .Lw34_kt_odd
    shl rdx, 8
.Lw34_kt_odd:
    add rax, rdx
    inc rcx
    jmp .Lw34_kt_loop
.Lw34_kt_done:
    mov rcx, rax
    shr rcx, 16
    and rax, 65535
    add rax, rcx
    and rax, 65535
    ret

# alg_supported: rdi = alg -> rax = 1/0.
yev_w34_alg_supported:
    cmp rdi, 5
    je .Lw34_as_yes
    cmp rdi, 7
    je .Lw34_as_yes
    cmp rdi, 8
    je .Lw34_as_yes
    cmp rdi, 10
    je .Lw34_as_yes
    cmp rdi, 13
    je .Lw34_as_yes
    cmp rdi, 14
    je .Lw34_as_yes
    cmp rdi, 15
    je .Lw34_as_yes
    xor eax, eax
    ret
.Lw34_as_yes:
    mov rax, 1
    ret

# find_rrset: rdi = owner, rsi = len, rdx = type ->
# rax = count; indices in yev_w34_sort_idx (max 64).
yev_w34_find_rrset:
    push rbx
    push r12
    push r13
    push r14
    sub rsp, 32
    mov rbx, rdi
    mov r12, rsi
    mov r13, rdx
    mov qword ptr [rsp], 0
    mov qword ptr [rsp + 8], 0
.Lw34_fr_loop:
    mov rax, [rsp + 8]
    cmp rax, [rip + yev_w34_rec_count]
    jae .Lw34_fr_done
    mov rdi, rax
    call yev_w34_rec_ptr
    mov r14, rax
    cmp [r14 + 16], r13
    jne .Lw34_fr_next
    cmp qword ptr [r14 + 24], 1
    jne .Lw34_fr_next
    cmp [r14 + 8], r12
    jne .Lw34_fr_next
    mov rdi, [r14]
    mov rsi, rbx
    mov rdx, r12
    call yev_w34_memeq
    test rax, rax
    jz .Lw34_fr_next
    cmp qword ptr [rsp], 64
    jae .Lw34_fr_done
    lea rax, [rip + yev_w34_sort_idx]
    mov rcx, [rsp]
    mov rdx, [rsp + 8]
    mov [rax + rcx * 8], rdx
    inc qword ptr [rsp]
.Lw34_fr_next:
    inc qword ptr [rsp + 8]
    jmp .Lw34_fr_loop
.Lw34_fr_done:
    mov rax, [rsp]
    add rsp, 32
    pop r14
    pop r13
    pop r12
    pop rbx
    ret

# validate_rrset: rdi = owner wire, rsi = len, rdx = type
# -> rax = 1 secure, 0 bogus, -1 absent/unsupported only.
# Uses current zone + validated keys globals. Sets
# yev_w34_rrset_wild / wild_owner for wildcard answers.
yev_w34_validate_rrset:
    push rbx
    push r12
    push r13
    push r14
    push r15
    sub rsp, 704
    mov rbx, rdi
    mov r12, rsi
    mov r13, rdx
    mov qword ptr [rip + yev_w34_rrset_wild], 0
    mov rdi, rbx
    mov rsi, r12
    mov rdx, r13
    call yev_w34_find_rrset
    test rax, rax
    jz .Lw34_vr_absent
    mov [rsp], rax
    # copy indices aside (find_rrset reuse by callers of
    # denial marking must not clobber during our sort)
    xor ecx, ecx
.Lw34_vr_copy_idx:
    cmp rcx, [rsp]
    jae .Lw34_vr_sort_init
    lea rax, [rip + yev_w34_sort_idx]
    mov rax, [rax + rcx * 8]
    mov [rsp + rcx * 8 + 64], rax
    inc rcx
    jmp .Lw34_vr_copy_idx
.Lw34_vr_sort_init:
    # bubble sort indices by canon rdata
    mov qword ptr [rsp + 8], 0
.Lw34_vr_sort_outer:
    mov rax, [rsp + 8]
    cmp rax, [rsp]
    jae .Lw34_vr_sig_init
    mov qword ptr [rsp + 16], 0
.Lw34_vr_sort_inner:
    mov rax, [rsp]
    dec rax
    cmp [rsp + 16], rax
    jae .Lw34_vr_sort_outer_next
    mov rcx, [rsp + 16]
    mov rdi, [rsp + rcx * 8 + 64]
    call yev_w34_rec_ptr
    mov r14, rax
    mov rcx, [rsp + 16]
    mov rdi, [rsp + rcx * 8 + 72]
    call yev_w34_rec_ptr
    mov r15, rax
    mov rdi, [r14 + 56]
    mov rsi, [r15 + 56]
    mov rdx, [r14 + 64]
    mov rcx, [r15 + 64]
    call yev_w34_bytes_cmp
    cmp rax, 0
    jle .Lw34_vr_sort_inner_next
    mov rcx, [rsp + 16]
    mov rax, [rsp + rcx * 8 + 64]
    mov rdx, [rsp + rcx * 8 + 72]
    mov [rsp + rcx * 8 + 64], rdx
    mov [rsp + rcx * 8 + 72], rax
.Lw34_vr_sort_inner_next:
    inc qword ptr [rsp + 16]
    jmp .Lw34_vr_sort_inner
.Lw34_vr_sort_outer_next:
    inc qword ptr [rsp + 8]
    jmp .Lw34_vr_sort_outer
.Lw34_vr_sig_init:
    mov qword ptr [rsp + 24], 0
    mov qword ptr [rsp + 32], 0
.Lw34_vr_sig_loop:
    mov rax, [rsp + 24]
    cmp rax, [rip + yev_w34_rec_count]
    jae .Lw34_vr_no_sig
    mov rdi, rax
    call yev_w34_rec_ptr
    mov r14, rax
    cmp qword ptr [r14 + 16], 46
    jne .Lw34_vr_sig_next
    cmp qword ptr [r14 + 24], 1
    jne .Lw34_vr_sig_next
    cmp [r14 + 8], r12
    jne .Lw34_vr_sig_next
    mov rdi, [r14]
    mov rsi, rbx
    mov rdx, r12
    call yev_w34_memeq
    test rax, rax
    jz .Lw34_vr_sig_next
    cmp qword ptr [r14 + 64], 19
    jb .Lw34_vr_sig_next
    mov rax, [r14 + 56]
    movzx ecx, byte ptr [rax]
    shl rcx, 8
    movzx edx, byte ptr [rax + 1]
    or rcx, rdx
    cmp rcx, r13
    jne .Lw34_vr_sig_next
    movzx eax, byte ptr [rax + 2]
    mov [rsp + 40], rax
    mov rdi, rax
    call yev_w34_alg_supported
    test rax, rax
    jz .Lw34_vr_sig_unsupported
    mov qword ptr [rsp + 32], 1
    # signer name at canon+18 must equal zone
    mov rax, [r14 + 56]
    lea rdi, [rax + 18]
    mov rsi, [r14 + 64]
    sub rsi, 18
    # signer wire length: scan labels
    xor ecx, ecx
.Lw34_vr_signer_scan:
    cmp rcx, rsi
    jae .Lw34_vr_sig_next
    movzx eax, byte ptr [rdi + rcx]
    test rax, rax
    jz .Lw34_vr_signer_have
    lea rcx, [rcx + rax + 1]
    jmp .Lw34_vr_signer_scan
.Lw34_vr_signer_have:
    inc rcx
    mov [rsp + 48], rcx
    cmp rcx, [rip + yev_w34_zone_len]
    jne .Lw34_vr_sig_next
    lea rsi, [rip + yev_w34_zone]
    mov rdx, rcx
    call yev_w34_memeq
    test rax, rax
    jz .Lw34_vr_sig_next
    # labels check
    mov rax, [r14 + 56]
    movzx eax, byte ptr [rax + 3]
    mov [rsp + 56], rax
    mov rdi, rbx
    mov rsi, r12
    call yev_w34_wire_labels
    cmp [rsp + 56], rax
    ja .Lw34_vr_sig_next
    mov [rsp + 128], rax
    # time validity with 300s skew, serial arithmetic
    call yev_w34_now_seconds
    mov [rsp + 136], rax
    mov rdi, [r14 + 56]
    add rdi, 8
    call yev_w34_be32
    mov [rsp + 144], rax
    mov rdi, [r14 + 56]
    add rdi, 12
    call yev_w34_be32
    mov rcx, [rsp + 136]
    sub rcx, rax
    shl rcx, 32
    sar rcx, 32
    cmp rcx, -300
    jl .Lw34_vr_sig_next
    mov rcx, [rsp + 144]
    sub rcx, [rsp + 136]
    shl rcx, 32
    sar rcx, 32
    cmp rcx, -300
    jl .Lw34_vr_sig_next
    # signed owner: wildcard substitution if labels < owner
    mov rax, [rsp + 56]
    cmp rax, [rsp + 128]
    jae .Lw34_vr_owner_exact
    mov rdi, rbx
    mov rsi, r12
    mov rdx, [rsp + 56]
    lea rcx, [rip + yev_w34_tmpb]
    call yev_w34_wire_suffix
    cmp rax, -1
    je .Lw34_vr_sig_next
    lea rcx, [rip + yev_w34_wild_owner]
    mov byte ptr [rcx], 1
    mov byte ptr [rcx + 1], 42
    lea rdi, [rcx + 2]
    lea rsi, [rip + yev_w34_tmpb]
    mov rdx, rax
    push rax
    call yev_w12_memcpy
    pop rax
    add rax, 2
    mov [rip + yev_w34_wild_owner_len], rax
    mov qword ptr [rip + yev_w34_rrset_wild], 1
    jmp .Lw34_vr_build
.Lw34_vr_owner_exact:
    lea rdi, [rip + yev_w34_wild_owner]
    mov rsi, rbx
    mov rdx, r12
    call yev_w12_memcpy
    mov [rip + yev_w34_wild_owner_len], r12
    mov qword ptr [rip + yev_w34_rrset_wild], 0
.Lw34_vr_build:
    # signed = rrsig[0..18] + signer + sorted RRs
    lea rdi, [rip + yev_w34_signed]
    mov rsi, [r14 + 56]
    mov rdx, 18
    call yev_w12_memcpy
    lea rdi, [rip + yev_w34_signed]
    add rdi, 18
    mov rsi, [r14 + 56]
    add rsi, 18
    mov rdx, [rsp + 48]
    call yev_w12_memcpy
    mov rax, [rsp + 48]
    add rax, 18
    mov [rsp + 104], rax
    mov qword ptr [rsp + 112], 0
    mov qword ptr [rsp + 120], -1
.Lw34_vr_rr_loop:
    mov rax, [rsp + 112]
    cmp rax, [rsp]
    jae .Lw34_vr_try_keys
    mov rcx, rax
    mov rdi, [rsp + rcx * 8 + 64]
    call yev_w34_rec_ptr
    mov r15, rax
    # dedup identical canon rdata
    cmp qword ptr [rsp + 120], -1
    je .Lw34_vr_rr_add
    mov rdi, [rsp + 120]
    call yev_w34_rec_ptr
    mov rcx, [rax + 64]
    cmp rcx, [r15 + 64]
    jne .Lw34_vr_rr_add
    mov rdi, [rax + 56]
    mov rsi, [r15 + 56]
    mov rdx, rcx
    call yev_w34_memeq
    test rax, rax
    jnz .Lw34_vr_rr_next
.Lw34_vr_rr_add:
    mov rax, [rsp + 112]
    mov rcx, rax
    mov rax, [rsp + rcx * 8 + 64]
    mov [rsp + 120], rax
    mov rax, [rsp + 104]
    add rax, [rip + yev_w34_wild_owner_len]
    add rax, 10
    add rax, [r15 + 64]
    cmp rax, 60000
    ja .Lw34_vr_sig_next
    lea rdi, [rip + yev_w34_signed]
    add rdi, [rsp + 104]
    lea rsi, [rip + yev_w34_wild_owner]
    mov rdx, [rip + yev_w34_wild_owner_len]
    call yev_w12_memcpy
    mov rax, [rip + yev_w34_wild_owner_len]
    add [rsp + 104], rax
    lea rcx, [rip + yev_w34_signed]
    add rcx, [rsp + 104]
    mov rax, r13
    shr rax, 8
    mov [rcx], al
    mov rax, r13
    mov [rcx + 1], al
    mov byte ptr [rcx + 2], 0
    mov byte ptr [rcx + 3], 1
    mov rax, [r14 + 56]
    mov eax, [rax + 4]
    mov [rcx + 4], eax
    mov rax, [r15 + 64]
    mov rdx, rax
    shr rdx, 8
    mov [rcx + 8], dl
    mov [rcx + 9], al
    add qword ptr [rsp + 104], 10
    lea rdi, [rip + yev_w34_signed]
    add rdi, [rsp + 104]
    mov rsi, [r15 + 56]
    mov rdx, [r15 + 64]
    call yev_w12_memcpy
    mov rax, [r15 + 64]
    add [rsp + 104], rax
.Lw34_vr_rr_next:
    inc qword ptr [rsp + 112]
    jmp .Lw34_vr_rr_loop
.Lw34_vr_try_keys:
    mov rax, [r14 + 56]
    movzx ecx, byte ptr [rax + 16]
    shl rcx, 8
    movzx edx, byte ptr [rax + 17]
    or rcx, rdx
    mov [rsp + 152], rcx
    mov qword ptr [rsp + 96], 0
.Lw34_vr_key_loop:
    mov rax, [rsp + 96]
    cmp rax, [rip + yev_w34_key_count]
    jae .Lw34_vr_sig_next
    lea rcx, [rax * 8]
    shl rcx, 7
    lea r15, [rip + yev_w34_keys]
    add r15, rcx
    mov rax, [r15 + 16]
    cmp rax, [rsp + 40]
    jne .Lw34_vr_key_next
    mov rax, [r15 + 8]
    cmp rax, [rsp + 152]
    jne .Lw34_vr_key_next
    # verify_signature(alg, key, keylen, sig, siglen,
    # signed, signed_len on stack)
    mov rax, [r14 + 56]
    add rax, 18
    add rax, [rsp + 48]
    mov rcx, rax
    mov rax, [r14 + 64]
    sub rax, 18
    sub rax, [rsp + 48]
    mov r8, rax
    mov rax, [rsp + 104]
    push rax
    mov rdi, [rsp + 48]
    lea rsi, [r15 + 32]
    mov rdx, [r15]
    lea r9, [rip + yev_w34_signed]
    call yev_w34_verify_signature
    add rsp, 8
    cmp rax, 1
    je .Lw34_vr_secure
.Lw34_vr_key_next:
    inc qword ptr [rsp + 96]
    jmp .Lw34_vr_key_loop
.Lw34_vr_sig_unsupported:
    jmp .Lw34_vr_sig_next
.Lw34_vr_sig_next:
    inc qword ptr [rsp + 24]
    jmp .Lw34_vr_sig_loop
.Lw34_vr_no_sig:
    cmp qword ptr [rsp + 32], 0
    je .Lw34_vr_absent
    xor eax, eax
    jmp .Lw34_vr_ret
.Lw34_vr_absent:
    mov rax, -1
    jmp .Lw34_vr_ret
.Lw34_vr_secure:
    mov rax, 1
.Lw34_vr_ret:
    add rsp, 704
    pop r15
    pop r14
    pop r13
    pop r12
    pop rbx
    ret

# ds_match_key: rdi = DS rdata, rsi = DS len,
# rdx = owner wire, rcx = owner len, r8 = key rdata,
# r9 = key len -> rax = 1 match, 0 no, -1 unsupported.
yev_w34_ds_match_key:
    push rbx
    push r12
    push r13
    push r14
    push r15
    sub rsp, 64
    mov rbx, rdi
    mov r12, rsi
    mov r13, rdx
    mov r14, rcx
    mov r15, r8
    mov [rsp], r9
    cmp r12, 5
    jb .Lw34_dm_no
    cmp qword ptr [rsp], 4
    jb .Lw34_dm_no
    movzx eax, byte ptr [rbx + 2]
    cmp al, [r15 + 3]
    jne .Lw34_dm_no
    mov rdi, r15
    mov rsi, [rsp]
    call yev_w34_key_tag
    movzx ecx, byte ptr [rbx]
    shl rcx, 8
    movzx edx, byte ptr [rbx + 1]
    or rcx, rdx
    cmp rax, rcx
    jne .Lw34_dm_no
    movzx eax, byte ptr [rbx + 3]
    cmp rax, 1
    je .Lw34_dm_sha1
    cmp rax, 2
    je .Lw34_dm_sha256
    cmp rax, 4
    je .Lw34_dm_sha384
    mov rax, -1
    jmp .Lw34_dm_ret
.Lw34_dm_sha1:
    mov qword ptr [rsp + 8], 1
    mov qword ptr [rsp + 16], 20
    jmp .Lw34_dm_hash
.Lw34_dm_sha256:
    mov qword ptr [rsp + 8], 2
    mov qword ptr [rsp + 16], 32
    jmp .Lw34_dm_hash
.Lw34_dm_sha384:
    mov qword ptr [rsp + 8], 3
    mov qword ptr [rsp + 16], 48
.Lw34_dm_hash:
    mov rax, r12
    sub rax, 4
    cmp rax, [rsp + 16]
    jne .Lw34_dm_no
    mov rax, r14
    add rax, [rsp]
    cmp rax, 4096
    ja .Lw34_dm_no
    lea rdi, [rip + yev_w34_hash_input]
    mov rsi, r13
    mov rdx, r14
    call yev_w12_memcpy
    lea rdi, [rip + yev_w34_hash_input]
    add rdi, r14
    mov rsi, r15
    mov rdx, [rsp]
    call yev_w12_memcpy
    mov rdi, [rsp + 8]
    lea rsi, [rip + yev_w34_hash_input]
    mov rdx, r14
    add rdx, [rsp]
    lea rcx, [rip + yev_w34_digest]
    call yev_w34_hash
    lea rdi, [rip + yev_w34_digest]
    lea rsi, [rbx + 4]
    mov rdx, [rsp + 16]
    call yev_w34_memeq
    jmp .Lw34_dm_ret
.Lw34_dm_no:
    xor eax, eax
.Lw34_dm_ret:
    add rsp, 64
    pop r15
    pop r14
    pop r13
    pop r12
    pop rbx
    ret

# load_anchor_ds: anchor_ds length-prefixed blobs ->
# ds_store. -> rax = count.
yev_w34_load_anchor_ds:
    push rbx
    push r12
    sub rsp, 32
    mov qword ptr [rip + yev_w34_ds_count], 0
    mov qword ptr [rsp], 0
.Lw34_lad_loop:
    mov rax, [rsp]
    cmp rax, [rip + yev_w34_anchor_ds_len]
    jae .Lw34_lad_done
    lea rbx, [rip + yev_w34_anchor_ds]
    add rbx, rax
    movzx r12d, byte ptr [rbx]
    test r12, r12
    jz .Lw34_lad_done
    cmp qword ptr [rip + yev_w34_ds_count], 16
    jae .Lw34_lad_done
    mov rax, [rip + yev_w34_ds_count]
    lea rcx, [rax * 8]
    shl rcx, 4
    lea rdi, [rip + yev_w34_ds_store]
    add rdi, rcx
    mov [rdi], r12
    lea rsi, [rbx + 1]
    push rdi
    lea rdi, [rdi + 8]
    mov rdx, r12
    call yev_w12_memcpy
    pop rdi
    inc qword ptr [rip + yev_w34_ds_count]
    lea rax, [r12 + 1]
    add [rsp], rax
    jmp .Lw34_lad_loop
.Lw34_lad_done:
    mov rax, [rip + yev_w34_ds_count]
    add rsp, 32
    pop r12
    pop rbx
    ret

# collect_ds: rdi = owner, rsi = len. Copy DS records
# from current message into ds_store -> rax = count.
yev_w34_collect_ds:
    push rbx
    push r12
    push r13
    sub rsp, 48
    mov rbx, rdi
    mov r12, rsi
    mov qword ptr [rip + yev_w34_ds_count], 0
    mov qword ptr [rsp], 0
.Lw34_cd_loop:
    mov rax, [rsp]
    cmp rax, [rip + yev_w34_rec_count]
    jae .Lw34_cd_done
    mov rdi, rax
    call yev_w34_rec_ptr
    mov r13, rax
    cmp qword ptr [r13 + 16], 43
    jne .Lw34_cd_next
    cmp [r13 + 8], r12
    jne .Lw34_cd_next
    mov rdi, [r13]
    mov rsi, rbx
    mov rdx, r12
    call yev_w34_memeq
    test rax, rax
    jz .Lw34_cd_next
    cmp qword ptr [r13 + 64], 152
    ja .Lw34_cd_next
    cmp qword ptr [rip + yev_w34_ds_count], 16
    jae .Lw34_cd_done
    mov rax, [rip + yev_w34_ds_count]
    lea rcx, [rax * 8]
    shl rcx, 4
    lea rdi, [rip + yev_w34_ds_store]
    add rdi, rcx
    mov rax, [r13 + 64]
    mov [rdi], rax
    lea rdi, [rdi + 8]
    mov rsi, [r13 + 56]
    mov rdx, [r13 + 64]
    call yev_w12_memcpy
    inc qword ptr [rip + yev_w34_ds_count]
.Lw34_cd_next:
    inc qword ptr [rsp]
    jmp .Lw34_cd_loop
.Lw34_cd_done:
    mov rax, [rip + yev_w34_ds_count]
    add rsp, 48
    pop r13
    pop r12
    pop rbx
    ret

# copy_key_record: rdi = record index, rsi = key slot.
yev_w34_copy_key_record:
    push rbx
    push r12
    mov r12, rsi
    call yev_w34_rec_ptr
    mov rbx, rax
    lea rax, [r12 * 8]
    shl rax, 7
    lea rcx, [rip + yev_w34_keys]
    add rcx, rax
    mov rax, [rbx + 64]
    mov [rcx], rax
    mov rax, [rbx + 56]
    movzx eax, byte ptr [rax + 3]
    mov [rcx + 16], rax
    push rcx
    lea rdi, [rcx + 32]
    mov rsi, [rbx + 56]
    mov rdx, [rbx + 64]
    call yev_w12_memcpy
    pop rcx
    lea rdi, [rcx + 32]
    mov rsi, [rcx]
    push rcx
    call yev_w34_key_tag
    pop rcx
    mov [rcx + 8], rax
    pop r12
    pop rbx
    ret

# fetch_keys: zone globals set, ds_store loaded.
# Query DNSKEY at zone, match DS, self-validate, collect
# zone keys. -> rax = 1 secure / 0 bogus.
yev_w34_fetch_keys:
    push rbx
    push r12
    push r13
    sub rsp, 96
    lea rdi, [rip + yev_w34_zone]
    mov rsi, [rip + yev_w34_zone_len]
    mov rdx, 48
    call yev_w34_query
    test rax, rax
    jz .Lw34_fk_fail
    cmp qword ptr [rip + yev_w34_msg_rcode], 0
    jne .Lw34_fk_fail
    mov qword ptr [rsp], 0
.Lw34_fk_candidate:
    mov rax, [rsp]
    cmp rax, [rip + yev_w34_rec_count]
    jae .Lw34_fk_fail
    mov rdi, rax
    call yev_w34_rec_ptr
    mov rbx, rax
    cmp qword ptr [rbx + 16], 48
    jne .Lw34_fk_next
    mov rax, [rip + yev_w34_zone_len]
    cmp [rbx + 8], rax
    jne .Lw34_fk_next
    mov rdi, [rbx]
    lea rsi, [rip + yev_w34_zone]
    mov rdx, [rip + yev_w34_zone_len]
    call yev_w34_memeq
    test rax, rax
    jz .Lw34_fk_next
    cmp qword ptr [rbx + 64], 4
    jb .Lw34_fk_next
    cmp qword ptr [rbx + 64], 1024
    ja .Lw34_fk_next
    mov rax, [rbx + 56]
    cmp byte ptr [rax + 2], 3
    jne .Lw34_fk_next
    movzx eax, byte ptr [rax]
    and rax, 1
    jz .Lw34_fk_next
    mov rax, [rbx + 56]
    movzx edi, byte ptr [rax + 3]
    call yev_w34_alg_supported
    test rax, rax
    jz .Lw34_fk_next
    # any DS match?
    mov qword ptr [rsp + 8], 0
    mov qword ptr [rsp + 16], 0
.Lw34_fk_ds_loop:
    mov rax, [rsp + 16]
    cmp rax, [rip + yev_w34_ds_count]
    jae .Lw34_fk_ds_done
    lea rcx, [rax * 8]
    shl rcx, 4
    lea r12, [rip + yev_w34_ds_store]
    add r12, rcx
    lea rdi, [r12 + 8]
    mov rsi, [r12]
    lea rdx, [rip + yev_w34_zone]
    mov rcx, [rip + yev_w34_zone_len]
    mov r8, [rbx + 56]
    mov r9, [rbx + 64]
    call yev_w34_ds_match_key
    cmp rax, 1
    je .Lw34_fk_ds_match
    inc qword ptr [rsp + 16]
    jmp .Lw34_fk_ds_loop
.Lw34_fk_ds_match:
    mov qword ptr [rsp + 8], 1
.Lw34_fk_ds_done:
    cmp qword ptr [rsp + 8], 0
    je .Lw34_fk_next
    mov rdi, [rsp]
    xor esi, esi
    call yev_w34_copy_key_record
    mov qword ptr [rip + yev_w34_key_count], 1
    lea rdi, [rip + yev_w34_zone]
    mov rsi, [rip + yev_w34_zone_len]
    mov rdx, 48
    call yev_w34_validate_rrset
    cmp rax, 1
    je .Lw34_fk_collect
.Lw34_fk_next:
    inc qword ptr [rsp]
    jmp .Lw34_fk_candidate
.Lw34_fk_collect:
    mov qword ptr [rip + yev_w34_key_count], 0
    mov qword ptr [rsp + 24], 0
.Lw34_fk_collect_loop:
    mov rax, [rsp + 24]
    cmp rax, [rip + yev_w34_rec_count]
    jae .Lw34_fk_collected
    mov rdi, rax
    call yev_w34_rec_ptr
    mov rbx, rax
    cmp qword ptr [rbx + 16], 48
    jne .Lw34_fk_collect_next
    mov rax, [rip + yev_w34_zone_len]
    cmp [rbx + 8], rax
    jne .Lw34_fk_collect_next
    mov rdi, [rbx]
    lea rsi, [rip + yev_w34_zone]
    mov rdx, [rip + yev_w34_zone_len]
    call yev_w34_memeq
    test rax, rax
    jz .Lw34_fk_collect_next
    cmp qword ptr [rbx + 64], 4
    jb .Lw34_fk_collect_next
    cmp qword ptr [rbx + 64], 1024
    ja .Lw34_fk_collect_next
    mov rax, [rbx + 56]
    cmp byte ptr [rax + 2], 3
    jne .Lw34_fk_collect_next
    movzx eax, byte ptr [rax]
    and rax, 1
    jz .Lw34_fk_collect_next
    mov rax, [rbx + 56]
    movzx edi, byte ptr [rax + 3]
    call yev_w34_alg_supported
    test rax, rax
    jz .Lw34_fk_collect_next
    cmp qword ptr [rip + yev_w34_key_count], 16
    jae .Lw34_fk_collected
    mov rdi, [rsp + 24]
    mov rsi, [rip + yev_w34_key_count]
    call yev_w34_copy_key_record
    inc qword ptr [rip + yev_w34_key_count]
.Lw34_fk_collect_next:
    inc qword ptr [rsp + 24]
    jmp .Lw34_fk_collect_loop
.Lw34_fk_collected:
    cmp qword ptr [rip + yev_w34_key_count], 0
    je .Lw34_fk_fail
    mov rax, 1
    jmp .Lw34_fk_ret
.Lw34_fk_fail:
    xor eax, eax
.Lw34_fk_ret:
    add rsp, 96
    pop r13
    pop r12
    pop rbx
    ret

# bitmap_has: rdi = bitmap ptr, rsi = len, rdx = type
# -> rax = 1/0.
yev_w34_bitmap_has:
    xor ecx, ecx
.Lw34_bh_loop:
    lea rax, [rcx + 2]
    cmp rax, rsi
    ja .Lw34_bh_no
    movzx eax, byte ptr [rdi + rcx]
    mov r8, rdx
    shr r8, 8
    cmp rax, r8
    jne .Lw34_bh_skip
    movzx eax, byte ptr [rdi + rcx + 1]
    mov r8, rdx
    and r8, 255
    mov r9, r8
    shr r9, 3
    cmp r9, rax
    jae .Lw34_bh_no
    lea rax, [rcx + 2]
    add rax, r9
    movzx eax, byte ptr [rdi + rax]
    and r8, 7
    mov rcx, 7
    sub rcx, r8
    shr rax, cl
    and rax, 1
    ret
.Lw34_bh_skip:
    movzx eax, byte ptr [rdi + rcx + 1]
    lea rcx, [rcx + rax + 2]
    jmp .Lw34_bh_loop
.Lw34_bh_no:
    xor eax, eax
    ret

# mark_validated: rdi = type (47/50). Validate each
# distinct owner RRset of that type in current message;
# set validated flag on its records. -> rax = validated
# record count.
yev_w34_mark_validated:
    push rbx
    push r12
    push r13
    sub rsp, 80
    mov rbx, rdi
    mov qword ptr [rsp], 0
.Lw34_mv_loop:
    mov rax, [rsp]
    cmp rax, [rip + yev_w34_rec_count]
    jae .Lw34_mv_count
    mov rdi, rax
    call yev_w34_rec_ptr
    mov r12, rax
    cmp [r12 + 16], rbx
    jne .Lw34_mv_next
    cmp qword ptr [r12 + 80], 0
    jne .Lw34_mv_next
    # already tried this owner?
    mov qword ptr [rsp + 8], 0
    mov qword ptr [rsp + 16], 0
.Lw34_mv_seen:
    mov rax, [rsp + 16]
    cmp rax, [rsp]
    jae .Lw34_mv_try
    mov rdi, rax
    call yev_w34_rec_ptr
    cmp [rax + 16], rbx
    jne .Lw34_mv_seen_next
    mov rcx, [rax + 8]
    cmp rcx, [r12 + 8]
    jne .Lw34_mv_seen_next
    mov rdi, [rax]
    mov rsi, [r12]
    mov rdx, rcx
    push rax
    call yev_w34_memeq
    pop rcx
    test rax, rax
    jz .Lw34_mv_seen_next
    mov qword ptr [rsp + 8], 1
    jmp .Lw34_mv_try
.Lw34_mv_seen_next:
    inc qword ptr [rsp + 16]
    jmp .Lw34_mv_seen
.Lw34_mv_try:
    cmp qword ptr [rsp + 8], 0
    jne .Lw34_mv_next
    # owner must be in zone
    mov rdi, [r12]
    mov rsi, [r12 + 8]
    lea rdx, [rip + yev_w34_zone]
    mov rcx, [rip + yev_w34_zone_len]
    call yev_w34_wire_is_subdomain
    test rax, rax
    jz .Lw34_mv_next
    mov rdi, [r12]
    mov rsi, [r12 + 8]
    mov rdx, rbx
    call yev_w34_validate_rrset
    cmp rax, 1
    jne .Lw34_mv_next
    mov qword ptr [rsp + 24], 0
.Lw34_mv_mark:
    mov rax, [rsp + 24]
    cmp rax, [rip + yev_w34_rec_count]
    jae .Lw34_mv_next
    mov rdi, rax
    call yev_w34_rec_ptr
    mov r13, rax
    cmp [r13 + 16], rbx
    jne .Lw34_mv_mark_next
    mov rax, [r12 + 8]
    cmp [r13 + 8], rax
    jne .Lw34_mv_mark_next
    mov rdi, [r13]
    mov rsi, [r12]
    mov rdx, rax
    call yev_w34_memeq
    test rax, rax
    jz .Lw34_mv_mark_next
    mov qword ptr [r13 + 80], 1
.Lw34_mv_mark_next:
    inc qword ptr [rsp + 24]
    jmp .Lw34_mv_mark
.Lw34_mv_next:
    inc qword ptr [rsp]
    jmp .Lw34_mv_loop
.Lw34_mv_count:
    mov qword ptr [rsp + 32], 0
    mov qword ptr [rsp + 40], 0
.Lw34_mv_count_loop:
    mov rax, [rsp + 40]
    cmp rax, [rip + yev_w34_rec_count]
    jae .Lw34_mv_count_done
    mov rdi, rax
    call yev_w34_rec_ptr
    cmp [rax + 16], rbx
    jne .Lw34_mv_count_next
    cmp qword ptr [rax + 80], 0
    je .Lw34_mv_count_next
    inc qword ptr [rsp + 32]
.Lw34_mv_count_next:
    inc qword ptr [rsp + 40]
    jmp .Lw34_mv_count_loop
.Lw34_mv_count_done:
    mov rax, [rsp + 32]
.Lw34_mv_ret:
    add rsp, 80
    pop r13
    pop r12
    pop rbx
    ret

# nsec_next: rdi = record ptr -> rax = next wire ptr,
# rdx = next len, rcx = bitmap ptr, r8 = bitmap len.
# rax = 0 on malformed.
yev_w34_nsec_next:
    mov rax, [rdi + 56]
    mov rcx, [rdi + 64]
    xor edx, edx
.Lw34_nn_scan:
    cmp rdx, rcx
    jae .Lw34_nn_bad
    movzx r8d, byte ptr [rax + rdx]
    test r8, r8
    jz .Lw34_nn_have
    lea rdx, [rdx + r8 + 1]
    jmp .Lw34_nn_scan
.Lw34_nn_have:
    inc rdx
    lea rcx, [rax + rdx]
    mov r8, [rdi + 64]
    sub r8, rdx
    ret
.Lw34_nn_bad:
    xor eax, eax
    ret

# nsec_covers: rdi = owner, rsi = owner len, rdx = next,
# rcx = next len, r8 = name, r9 = name len -> rax = 1/0.
yev_w34_nsec_covers:
    push rbx
    push r12
    push r13
    push r14
    push r15
    sub rsp, 48
    mov rbx, rdi
    mov r12, rsi
    mov r13, rdx
    mov r14, rcx
    mov [rsp], r8
    mov [rsp + 8], r9
    mov rdi, r13
    mov rsi, r14
    mov rdx, rbx
    mov rcx, r12
    call yev_w34_wire_cmp
    mov [rsp + 16], rax
    mov rdi, [rsp]
    mov rsi, [rsp + 8]
    mov rdx, rbx
    mov rcx, r12
    call yev_w34_wire_cmp
    mov [rsp + 24], rax
    mov rdi, [rsp]
    mov rsi, [rsp + 8]
    mov rdx, r13
    mov rcx, r14
    call yev_w34_wire_cmp
    mov [rsp + 32], rax
    cmp qword ptr [rsp + 16], 0
    jg .Lw34_nc_normal
    cmp qword ptr [rsp + 24], 0
    jg .Lw34_nc_yes
    cmp qword ptr [rsp + 32], 0
    jl .Lw34_nc_yes
    jmp .Lw34_nc_no
.Lw34_nc_normal:
    cmp qword ptr [rsp + 24], 0
    jle .Lw34_nc_no
    cmp qword ptr [rsp + 32], 0
    jl .Lw34_nc_yes
    jmp .Lw34_nc_no
.Lw34_nc_yes:
    mov rax, 1
    jmp .Lw34_nc_ret
.Lw34_nc_no:
    xor eax, eax
.Lw34_nc_ret:
    add rsp, 48
    pop r15
    pop r14
    pop r13
    pop r12
    pop rbx
    ret

# denial_nsec: rdi = qname, rsi = len, rdx = qtype,
# rcx = rcode -> 1 proven, 2 insecure delegation, 0 bogus.
yev_w34_denial_nsec:
    push rbx
    push r12
    push r13
    push r14
    push r15
    sub rsp, 160
    mov rbx, rdi
    mov r12, rsi
    mov r13, rdx
    mov r14, rcx
    mov rdi, 47
    call yev_w34_mark_validated
    # exact owner
    mov qword ptr [rsp], 0
.Lw34_dn_exact:
    mov rax, [rsp]
    cmp rax, [rip + yev_w34_rec_count]
    jae .Lw34_dn_cover_init
    mov rdi, rax
    call yev_w34_rec_ptr
    mov r15, rax
    cmp qword ptr [r15 + 16], 47
    jne .Lw34_dn_exact_next
    cmp qword ptr [r15 + 80], 0
    je .Lw34_dn_exact_next
    cmp [r15 + 8], r12
    jne .Lw34_dn_exact_next
    mov rdi, [r15]
    mov rsi, rbx
    mov rdx, r12
    call yev_w34_memeq
    test rax, rax
    jz .Lw34_dn_exact_next
    mov rdi, r15
    call yev_w34_nsec_next
    test rax, rax
    jz .Lw34_dn_bogus
    mov [rsp + 8], rcx
    mov [rsp + 16], r8
    cmp r13, 43
    jne .Lw34_dn_exact_nodata
    mov rdi, [rsp + 8]
    mov rsi, [rsp + 16]
    mov rdx, 2
    call yev_w34_bitmap_has
    test rax, rax
    jz .Lw34_dn_exact_nodata
    mov rdi, [rsp + 8]
    mov rsi, [rsp + 16]
    mov rdx, 43
    call yev_w34_bitmap_has
    test rax, rax
    jnz .Lw34_dn_bogus
    mov rdi, [rsp + 8]
    mov rsi, [rsp + 16]
    mov rdx, 6
    call yev_w34_bitmap_has
    test rax, rax
    jnz .Lw34_dn_bogus
    mov rax, 2
    jmp .Lw34_dn_ret
.Lw34_dn_exact_nodata:
    mov rdi, [rsp + 8]
    mov rsi, [rsp + 16]
    mov rdx, r13
    call yev_w34_bitmap_has
    test rax, rax
    jnz .Lw34_dn_bogus
    mov rdi, [rsp + 8]
    mov rsi, [rsp + 16]
    mov rdx, 5
    call yev_w34_bitmap_has
    test rax, rax
    jnz .Lw34_dn_bogus
    mov rax, 1
    jmp .Lw34_dn_ret
.Lw34_dn_exact_next:
    inc qword ptr [rsp]
    jmp .Lw34_dn_exact
.Lw34_dn_cover_init:
    mov qword ptr [rsp + 24], -1
    mov qword ptr [rsp], 0
.Lw34_dn_cover:
    mov rax, [rsp]
    cmp rax, [rip + yev_w34_rec_count]
    jae .Lw34_dn_cover_done
    mov rdi, rax
    call yev_w34_rec_ptr
    mov r15, rax
    cmp qword ptr [r15 + 16], 47
    jne .Lw34_dn_cover_next
    cmp qword ptr [r15 + 80], 0
    je .Lw34_dn_cover_next
    mov rdi, r15
    call yev_w34_nsec_next
    test rax, rax
    jz .Lw34_dn_cover_next
    mov rdi, [r15]
    mov rsi, [r15 + 8]
    mov rcx, rdx
    mov rdx, rax
    mov r8, rbx
    mov r9, r12
    call yev_w34_nsec_covers
    test rax, rax
    jz .Lw34_dn_cover_next
    mov rax, [rsp]
    mov [rsp + 24], rax
.Lw34_dn_cover_next:
    inc qword ptr [rsp]
    jmp .Lw34_dn_cover
.Lw34_dn_cover_done:
    cmp qword ptr [rsp + 24], -1
    je .Lw34_dn_bogus
    mov rdi, [rsp + 24]
    call yev_w34_rec_ptr
    mov r15, rax
    mov rdi, r15
    call yev_w34_nsec_next
    test rax, rax
    jz .Lw34_dn_bogus
    mov [rsp + 32], rax
    mov [rsp + 40], rdx
    # empty non-terminal: rcode 0 and qname ancestor of
    # covering owner or next
    cmp r14, 0
    jne .Lw34_dn_closest
    mov rdi, [r15]
    mov rsi, [r15 + 8]
    mov rdx, rbx
    mov rcx, r12
    call yev_w34_wire_is_subdomain
    test rax, rax
    jnz .Lw34_dn_ent_check
    mov rdi, [rsp + 32]
    mov rsi, [rsp + 40]
    mov rdx, rbx
    mov rcx, r12
    call yev_w34_wire_is_subdomain
    test rax, rax
    jz .Lw34_dn_closest
.Lw34_dn_ent_check:
    mov rax, [r15 + 8]
    cmp rax, r12
    je .Lw34_dn_closest
    mov rax, 1
    jmp .Lw34_dn_ret
.Lw34_dn_closest:
    # closest encloser: longest suffix of qname that is
    # ancestor of covering owner; at least zone
    mov rdi, rbx
    mov rsi, r12
    call yev_w34_wire_labels
    mov [rsp + 48], rax
    lea rdi, [rip + yev_w34_zone]
    mov rsi, [rip + yev_w34_zone_len]
    lea rdx, [rip + yev_w34_tmpb]
    mov rcx, [rip + yev_w34_zone_len]
    mov rsi, rcx
    lea rdi, [rip + yev_w34_tmpb]
    lea rsi, [rip + yev_w34_zone]
    mov rdx, rcx
    call yev_w12_memcpy
    mov rax, [rip + yev_w34_zone_len]
    mov [rsp + 56], rax
.Lw34_dn_closest_loop:
    cmp qword ptr [rsp + 48], 0
    je .Lw34_dn_wildcard
    mov rdi, rbx
    mov rsi, r12
    mov rdx, [rsp + 48]
    lea rcx, [rip + yev_w34_tmpc]
    call yev_w34_wire_suffix
    cmp rax, -1
    je .Lw34_dn_closest_dec
    mov [rsp + 64], rax
    mov rdi, [r15]
    mov rsi, [r15 + 8]
    lea rdx, [rip + yev_w34_tmpc]
    mov rcx, rax
    call yev_w34_wire_is_subdomain
    test rax, rax
    jz .Lw34_dn_closest_dec
    lea rdi, [rip + yev_w34_tmpb]
    lea rsi, [rip + yev_w34_tmpc]
    mov rdx, [rsp + 64]
    call yev_w12_memcpy
    mov rax, [rsp + 64]
    mov [rsp + 56], rax
    jmp .Lw34_dn_wildcard
.Lw34_dn_closest_dec:
    dec qword ptr [rsp + 48]
    jmp .Lw34_dn_closest_loop
.Lw34_dn_wildcard:
    # wildcard = *.closest in tmpd
    lea rax, [rip + yev_w34_tmpd]
    mov byte ptr [rax], 1
    mov byte ptr [rax + 1], 42
    lea rdi, [rax + 2]
    lea rsi, [rip + yev_w34_tmpb]
    mov rdx, [rsp + 56]
    call yev_w12_memcpy
    mov rax, [rsp + 56]
    add rax, 2
    mov [rsp + 72], rax
    # wildcard NSEC present?
    mov qword ptr [rsp], 0
.Lw34_dn_wild_exact:
    mov rax, [rsp]
    cmp rax, [rip + yev_w34_rec_count]
    jae .Lw34_dn_wild_cover_init
    mov rdi, rax
    call yev_w34_rec_ptr
    mov r15, rax
    cmp qword ptr [r15 + 16], 47
    jne .Lw34_dn_wild_exact_next
    cmp qword ptr [r15 + 80], 0
    je .Lw34_dn_wild_exact_next
    mov rax, [rsp + 72]
    cmp [r15 + 8], rax
    jne .Lw34_dn_wild_exact_next
    mov rdi, [r15]
    lea rsi, [rip + yev_w34_tmpd]
    mov rdx, rax
    call yev_w34_memeq
    test rax, rax
    jz .Lw34_dn_wild_exact_next
    cmp r14, 0
    jne .Lw34_dn_bogus
    mov rdi, r15
    call yev_w34_nsec_next
    test rax, rax
    jz .Lw34_dn_bogus
    mov rdi, rcx
    mov rsi, r8
    mov rdx, r13
    push rcx
    push r8
    call yev_w34_bitmap_has
    pop r8
    pop rcx
    test rax, rax
    jnz .Lw34_dn_bogus
    mov rdi, rcx
    mov rsi, r8
    mov rdx, 5
    call yev_w34_bitmap_has
    test rax, rax
    jnz .Lw34_dn_bogus
    mov rax, 1
    jmp .Lw34_dn_ret
.Lw34_dn_wild_exact_next:
    inc qword ptr [rsp]
    jmp .Lw34_dn_wild_exact
.Lw34_dn_wild_cover_init:
    mov qword ptr [rsp], 0
.Lw34_dn_wild_cover:
    mov rax, [rsp]
    cmp rax, [rip + yev_w34_rec_count]
    jae .Lw34_dn_bogus
    mov rdi, rax
    call yev_w34_rec_ptr
    mov r15, rax
    cmp qword ptr [r15 + 16], 47
    jne .Lw34_dn_wild_cover_next
    cmp qword ptr [r15 + 80], 0
    je .Lw34_dn_wild_cover_next
    mov rdi, r15
    call yev_w34_nsec_next
    test rax, rax
    jz .Lw34_dn_wild_cover_next
    mov rdi, [r15]
    mov rsi, [r15 + 8]
    mov rcx, rdx
    mov rdx, rax
    lea r8, [rip + yev_w34_tmpd]
    mov r9, [rsp + 72]
    call yev_w34_nsec_covers
    test rax, rax
    jz .Lw34_dn_wild_cover_next
    cmp r14, 3
    je .Lw34_dn_proven
    # DS query for nonexistent name: not a delegation
    cmp r13, 43
    je .Lw34_dn_proven
    jmp .Lw34_dn_bogus
.Lw34_dn_wild_cover_next:
    inc qword ptr [rsp]
    jmp .Lw34_dn_wild_cover
.Lw34_dn_proven:
    mov rax, 1
    jmp .Lw34_dn_ret
.Lw34_dn_bogus:
    xor eax, eax
.Lw34_dn_ret:
    add rsp, 160
    pop r15
    pop r14
    pop r13
    pop r12
    pop rbx
    ret

# base32hex_decode: rdi = ptr, rsi = len, rdx = out
# -> rax = decoded len or -1.
yev_w34_b32_decode:
    xor ecx, ecx
    xor r8d, r8d
    xor r9d, r9d
    xor r10d, r10d
.Lw34_b32_loop:
    cmp rcx, rsi
    jae .Lw34_b32_done
    movzx eax, byte ptr [rdi + rcx]
    cmp rax, 65
    jb .Lw34_b32_digit
    cmp rax, 90
    ja .Lw34_b32_lower
    add rax, 32
    jmp .Lw34_b32_alpha
.Lw34_b32_lower:
    cmp rax, 97
    jb .Lw34_b32_fail
    cmp rax, 118
    ja .Lw34_b32_fail
.Lw34_b32_alpha:
    sub rax, 87
    jmp .Lw34_b32_have
.Lw34_b32_digit:
    cmp rax, 48
    jb .Lw34_b32_fail
    cmp rax, 57
    ja .Lw34_b32_fail
    sub rax, 48
.Lw34_b32_have:
    shl r8, 5
    or r8, rax
    add r9, 5
    cmp r9, 8
    jb .Lw34_b32_next
    sub r9, 8
    mov rax, r8
    mov rcx, rcx
    push rcx
    mov rcx, r9
    shr rax, cl
    pop rcx
    mov [rdx + r10], al
    inc r10
    mov rax, 1
    push rcx
    mov rcx, r9
    shl rax, cl
    pop rcx
    dec rax
    and r8, rax
.Lw34_b32_next:
    inc rcx
    jmp .Lw34_b32_loop
.Lw34_b32_done:
    test r8, r8
    jnz .Lw34_b32_fail
    mov rax, r10
    ret
.Lw34_b32_fail:
    mov rax, -1
    ret

# nsec3_params: rdi = record ptr -> rax = 1 ok / 0.
# Sets salt/iter globals; rdx = next hash ptr, rcx = next
# len, r8 = bitmap ptr, r9 = bitmap len, [rsp] caller
# reads opt-out via yev_w34_nsec3_optout global.
    .section .bss
yev_w34_nsec3_optout: .zero 8
yev_w34_nsec3_alg: .zero 8
    .text
yev_w34_nsec3_params:
    mov rax, [rdi + 56]
    mov rcx, [rdi + 64]
    cmp rcx, 6
    jb .Lw34_np_fail
    movzx edx, byte ptr [rax]
    mov [rip + yev_w34_nsec3_alg], rdx
    movzx edx, byte ptr [rax + 1]
    and rdx, 1
    mov [rip + yev_w34_nsec3_optout], rdx
    movzx edx, byte ptr [rax + 2]
    shl rdx, 8
    movzx r8d, byte ptr [rax + 3]
    or rdx, r8
    mov [rip + yev_w34_nsec3_iter], rdx
    movzx edx, byte ptr [rax + 4]
    mov [rip + yev_w34_nsec3_salt_len], rdx
    lea r8, [rdx + 6]
    cmp r8, rcx
    ja .Lw34_np_fail
    push rax
    push rcx
    push rdi
    lea rdi, [rip + yev_w34_nsec3_salt]
    lea rsi, [rax + 5]
    mov rdx, [rip + yev_w34_nsec3_salt_len]
    call yev_w12_memcpy
    pop rdi
    pop rcx
    pop rax
    mov rdx, [rip + yev_w34_nsec3_salt_len]
    lea rdx, [rax + rdx + 5]
    movzx ecx, byte ptr [rdx]
    inc rdx
    lea r8, [rdx + rcx]
    mov r9, [rdi + 64]
    add r9, rax
    sub r9, r8
    cmp r9, 0
    jl .Lw34_np_fail
    mov rax, 1
    ret
.Lw34_np_fail:
    xor eax, eax
    ret

# nsec3_owner_hash: rdi = record ptr, rsi = out
# -> rax = hash len or -1. Owner must be <hash>.<zone>.
yev_w34_nsec3_owner_hash:
    push rbx
    push r12
    mov rbx, rdi
    mov r12, rsi
    mov rdi, [rbx]
    mov rsi, [rbx + 8]
    call yev_w34_wire_labels
    mov rcx, rax
    lea rdi, [rip + yev_w34_zone]
    mov rsi, [rip + yev_w34_zone_len]
    push rcx
    call yev_w34_wire_labels
    pop rcx
    inc rax
    cmp rcx, rax
    jne .Lw34_noh_fail
    mov rax, [rbx]
    movzx ecx, byte ptr [rax]
    lea rdi, [rax + 1]
    mov rsi, rcx
    mov rdx, r12
    call yev_w34_b32_decode
    jmp .Lw34_noh_ret
.Lw34_noh_fail:
    mov rax, -1
.Lw34_noh_ret:
    pop r12
    pop rbx
    ret

# nsec3_hash: rdi = name wire, rsi = len, rdx = out (20).
# Uses salt/iter globals.
yev_w34_nsec3_hash:
    push rbx
    push r12
    push r13
    sub rsp, 48
    mov rbx, rdi
    mov r12, rsi
    mov r13, rdx
    lea rdi, [rip + yev_w34_hash_input]
    mov rsi, rbx
    mov rdx, r12
    call yev_w12_memcpy
    lea rdi, [rip + yev_w34_hash_input]
    add rdi, r12
    lea rsi, [rip + yev_w34_nsec3_salt]
    mov rdx, [rip + yev_w34_nsec3_salt_len]
    call yev_w12_memcpy
    mov rdi, 1
    lea rsi, [rip + yev_w34_hash_input]
    mov rdx, r12
    add rdx, [rip + yev_w34_nsec3_salt_len]
    mov rcx, r13
    call yev_w34_hash
    mov qword ptr [rsp], 0
.Lw34_nh_loop:
    mov rax, [rsp]
    cmp rax, [rip + yev_w34_nsec3_iter]
    jae .Lw34_nh_done
    lea rdi, [rip + yev_w34_hash_input]
    mov rsi, r13
    mov rdx, 20
    call yev_w12_memcpy
    lea rdi, [rip + yev_w34_hash_input]
    add rdi, 20
    lea rsi, [rip + yev_w34_nsec3_salt]
    mov rdx, [rip + yev_w34_nsec3_salt_len]
    call yev_w12_memcpy
    mov rdi, 1
    lea rsi, [rip + yev_w34_hash_input]
    mov rdx, 20
    add rdx, [rip + yev_w34_nsec3_salt_len]
    lea rcx, [rip + yev_w34_hash_c]
    call yev_w34_hash
    mov rdi, r13
    lea rsi, [rip + yev_w34_hash_c]
    mov rdx, 20
    call yev_w12_memcpy
    inc qword ptr [rsp]
    jmp .Lw34_nh_loop
.Lw34_nh_done:
    add rsp, 48
    pop r13
    pop r12
    pop rbx
    ret

# hash_covers: rdi = owner hash, rsi = next hash,
# rdx = hash, rcx = len -> rax = 1/0.
yev_w34_hash_covers:
    push rbx
    push r12
    push r13
    push r14
    sub rsp, 48
    mov rbx, rdi
    mov r12, rsi
    mov r13, rdx
    mov r14, rcx
    mov rdi, r12
    mov rsi, rbx
    mov rdx, r14
    mov rcx, r14
    call yev_w34_bytes_cmp
    mov [rsp], rax
    mov rdi, r13
    mov rsi, rbx
    mov rdx, r14
    mov rcx, r14
    call yev_w34_bytes_cmp
    mov [rsp + 8], rax
    mov rdi, r13
    mov rsi, r12
    mov rdx, r14
    mov rcx, r14
    call yev_w34_bytes_cmp
    mov [rsp + 16], rax
    cmp qword ptr [rsp], 0
    jg .Lw34_hc_normal
    cmp qword ptr [rsp + 8], 0
    jg .Lw34_hc_yes
    cmp qword ptr [rsp + 16], 0
    jl .Lw34_hc_yes
    jmp .Lw34_hc_no
.Lw34_hc_normal:
    cmp qword ptr [rsp + 8], 0
    jle .Lw34_hc_no
    cmp qword ptr [rsp + 16], 0
    jl .Lw34_hc_yes
    jmp .Lw34_hc_no
.Lw34_hc_yes:
    mov rax, 1
    jmp .Lw34_hc_ret
.Lw34_hc_no:
    xor eax, eax
.Lw34_hc_ret:
    add rsp, 48
    pop r14
    pop r13
    pop r12
    pop rbx
    ret

# denial_nsec3: same contract as denial_nsec.
yev_w34_denial_nsec3:
    push rbx
    push r12
    push r13
    push r14
    push r15
    sub rsp, 192
    mov rbx, rdi
    mov r12, rsi
    mov r13, rdx
    mov r14, rcx
    mov rdi, 50
    call yev_w34_mark_validated
    test rax, rax
    jz .Lw34_d3_bogus
    # parameters from first validated record; consistency
    mov qword ptr [rsp], 0
    mov qword ptr [rsp + 8], -1
.Lw34_d3_first:
    mov rax, [rsp]
    cmp rax, [rip + yev_w34_rec_count]
    jae .Lw34_d3_first_done
    mov rdi, rax
    call yev_w34_rec_ptr
    cmp qword ptr [rax + 16], 50
    jne .Lw34_d3_first_next
    cmp qword ptr [rax + 80], 0
    je .Lw34_d3_first_next
    mov [rsp + 8], rax
    jmp .Lw34_d3_first_done
.Lw34_d3_first_next:
    inc qword ptr [rsp]
    jmp .Lw34_d3_first
.Lw34_d3_first_done:
    cmp qword ptr [rsp + 8], -1
    je .Lw34_d3_bogus
    mov rdi, [rsp + 8]
    call yev_w34_nsec3_params
    test rax, rax
    jz .Lw34_d3_bogus
    cmp qword ptr [rip + yev_w34_nsec3_alg], 1
    jne .Lw34_d3_bogus
    cmp qword ptr [rip + yev_w34_nsec3_iter], 150
    ja .Lw34_d3_insecure_iter
    # save salt/iter, check consistency of all validated
    lea rdi, [rip + yev_w34_salt_save]
    lea rsi, [rip + yev_w34_nsec3_salt]
    mov rdx, [rip + yev_w34_nsec3_salt_len]
    call yev_w12_memcpy
    mov rax, [rip + yev_w34_nsec3_salt_len]
    mov [rsp + 16], rax
    mov rax, [rip + yev_w34_nsec3_iter]
    mov [rsp + 24], rax
    mov qword ptr [rsp], 0
.Lw34_d3_consist:
    mov rax, [rsp]
    cmp rax, [rip + yev_w34_rec_count]
    jae .Lw34_d3_closest_init
    mov rdi, rax
    call yev_w34_rec_ptr
    mov r15, rax
    cmp qword ptr [r15 + 16], 50
    jne .Lw34_d3_consist_next
    cmp qword ptr [r15 + 80], 0
    je .Lw34_d3_consist_next
    mov rdi, r15
    call yev_w34_nsec3_params
    test rax, rax
    jz .Lw34_d3_bogus
    cmp qword ptr [rip + yev_w34_nsec3_alg], 1
    jne .Lw34_d3_bogus
    mov rax, [rsp + 24]
    cmp [rip + yev_w34_nsec3_iter], rax
    jne .Lw34_d3_bogus
    mov rax, [rsp + 16]
    cmp [rip + yev_w34_nsec3_salt_len], rax
    jne .Lw34_d3_bogus
    lea rdi, [rip + yev_w34_nsec3_salt]
    lea rsi, [rip + yev_w34_salt_save]
    mov rdx, rax
    call yev_w34_memeq
    test rax, rax
    jz .Lw34_d3_bogus
.Lw34_d3_consist_next:
    inc qword ptr [rsp]
    jmp .Lw34_d3_consist
.Lw34_d3_closest_init:
    # closest encloser: longest ancestor incl qname
    mov rdi, rbx
    mov rsi, r12
    call yev_w34_wire_labels
    mov [rsp + 32], rax
    lea rdi, [rip + yev_w34_zone]
    mov rsi, [rip + yev_w34_zone_len]
    call yev_w34_wire_labels
    mov [rsp + 40], rax
    mov qword ptr [rsp + 48], -1
.Lw34_d3_closest_loop:
    mov rax, [rsp + 32]
    cmp rax, [rsp + 40]
    jb .Lw34_d3_closest_done
    mov rdi, rbx
    mov rsi, r12
    mov rdx, rax
    lea rcx, [rip + yev_w34_tmpb]
    call yev_w34_wire_suffix
    cmp rax, -1
    je .Lw34_d3_closest_dec
    mov [rsp + 56], rax
    lea rdi, [rip + yev_w34_tmpb]
    mov rsi, rax
    lea rdx, [rip + yev_w34_hash_a]
    call yev_w34_nsec3_hash
    mov qword ptr [rsp], 0
.Lw34_d3_closest_scan:
    mov rax, [rsp]
    cmp rax, [rip + yev_w34_rec_count]
    jae .Lw34_d3_closest_dec
    mov rdi, rax
    call yev_w34_rec_ptr
    mov r15, rax
    cmp qword ptr [r15 + 16], 50
    jne .Lw34_d3_closest_scan_next
    cmp qword ptr [r15 + 80], 0
    je .Lw34_d3_closest_scan_next
    mov rdi, r15
    lea rsi, [rip + yev_w34_hash_b]
    call yev_w34_nsec3_owner_hash
    cmp rax, 20
    jne .Lw34_d3_closest_scan_next
    lea rdi, [rip + yev_w34_hash_a]
    lea rsi, [rip + yev_w34_hash_b]
    mov rdx, 20
    call yev_w34_memeq
    test rax, rax
    jz .Lw34_d3_closest_scan_next
    mov rax, [rsp]
    mov [rsp + 48], rax
    lea rdi, [rip + yev_w34_tmpc]
    lea rsi, [rip + yev_w34_tmpb]
    mov rdx, [rsp + 56]
    call yev_w12_memcpy
    mov rax, [rsp + 56]
    mov [rsp + 64], rax
    jmp .Lw34_d3_closest_done
.Lw34_d3_closest_scan_next:
    inc qword ptr [rsp]
    jmp .Lw34_d3_closest_scan
.Lw34_d3_closest_dec:
    dec qword ptr [rsp + 32]
    jmp .Lw34_d3_closest_loop
.Lw34_d3_closest_done:
    cmp qword ptr [rsp + 48], -1
    je .Lw34_d3_bogus
    mov rax, [rsp + 64]
    cmp rax, r12
    jne .Lw34_d3_next_closer
    lea rdi, [rip + yev_w34_tmpc]
    mov rsi, rbx
    mov rdx, r12
    call yev_w34_memeq
    test rax, rax
    jz .Lw34_d3_next_closer
    # exact: bitmap checks
    mov rdi, [rsp + 48]
    call yev_w34_rec_ptr
    mov rdi, rax
    call yev_w34_nsec3_params
    test rax, rax
    jz .Lw34_d3_bogus
    mov [rsp + 72], r8
    mov [rsp + 80], r9
    cmp r13, 43
    jne .Lw34_d3_exact_nodata
    mov rdi, [rsp + 72]
    mov rsi, [rsp + 80]
    mov rdx, 2
    call yev_w34_bitmap_has
    test rax, rax
    jz .Lw34_d3_exact_nodata
    mov rdi, [rsp + 72]
    mov rsi, [rsp + 80]
    mov rdx, 43
    call yev_w34_bitmap_has
    test rax, rax
    jnz .Lw34_d3_bogus
    mov rdi, [rsp + 72]
    mov rsi, [rsp + 80]
    mov rdx, 6
    call yev_w34_bitmap_has
    test rax, rax
    jnz .Lw34_d3_bogus
    mov rax, 2
    jmp .Lw34_d3_ret
.Lw34_d3_exact_nodata:
    mov rdi, [rsp + 72]
    mov rsi, [rsp + 80]
    mov rdx, r13
    call yev_w34_bitmap_has
    test rax, rax
    jnz .Lw34_d3_bogus
    mov rdi, [rsp + 72]
    mov rsi, [rsp + 80]
    mov rdx, 5
    call yev_w34_bitmap_has
    test rax, rax
    jnz .Lw34_d3_bogus
    mov rax, 1
    jmp .Lw34_d3_ret
.Lw34_d3_next_closer:
    lea rdi, [rip + yev_w34_tmpc]
    mov rsi, [rsp + 64]
    call yev_w34_wire_labels
    inc rax
    mov rdi, rbx
    mov rsi, r12
    mov rdx, rax
    lea rcx, [rip + yev_w34_tmpb]
    call yev_w34_wire_suffix
    cmp rax, -1
    je .Lw34_d3_bogus
    mov [rsp + 88], rax
    lea rdi, [rip + yev_w34_tmpb]
    mov rsi, rax
    lea rdx, [rip + yev_w34_hash_a]
    call yev_w34_nsec3_hash
    mov qword ptr [rsp + 96], -1
    mov qword ptr [rsp], 0
.Lw34_d3_cover_scan:
    mov rax, [rsp]
    cmp rax, [rip + yev_w34_rec_count]
    jae .Lw34_d3_cover_done
    mov rdi, rax
    call yev_w34_rec_ptr
    mov r15, rax
    cmp qword ptr [r15 + 16], 50
    jne .Lw34_d3_cover_next
    cmp qword ptr [r15 + 80], 0
    je .Lw34_d3_cover_next
    mov rdi, r15
    call yev_w34_nsec3_params
    test rax, rax
    jz .Lw34_d3_cover_next
    cmp rcx, 20
    jne .Lw34_d3_cover_next
    mov [rsp + 104], rdx
    mov rax, [rip + yev_w34_nsec3_optout]
    mov [rsp + 112], rax
    mov rdi, r15
    lea rsi, [rip + yev_w34_hash_b]
    call yev_w34_nsec3_owner_hash
    cmp rax, 20
    jne .Lw34_d3_cover_next
    lea rdi, [rip + yev_w34_hash_b]
    mov rsi, [rsp + 104]
    lea rdx, [rip + yev_w34_hash_a]
    mov rcx, 20
    call yev_w34_hash_covers
    test rax, rax
    jz .Lw34_d3_cover_next
    mov rax, [rsp]
    mov [rsp + 96], rax
    mov rax, [rsp + 112]
    mov [rsp + 120], rax
.Lw34_d3_cover_next:
    inc qword ptr [rsp]
    jmp .Lw34_d3_cover_scan
.Lw34_d3_cover_done:
    cmp qword ptr [rsp + 96], -1
    je .Lw34_d3_bogus
    cmp r13, 43
    jne .Lw34_d3_wildcard
    cmp qword ptr [rsp + 120], 0
    je .Lw34_d3_wildcard
    cmp r14, 0
    jne .Lw34_d3_wildcard
    mov rax, [rsp + 88]
    cmp rax, r12
    jne .Lw34_d3_wildcard
    lea rdi, [rip + yev_w34_tmpb]
    mov rsi, rbx
    mov rdx, r12
    call yev_w34_memeq
    test rax, rax
    jz .Lw34_d3_wildcard
    mov rax, 2
    jmp .Lw34_d3_ret
.Lw34_d3_wildcard:
    lea rax, [rip + yev_w34_tmpd]
    mov byte ptr [rax], 1
    mov byte ptr [rax + 1], 42
    lea rdi, [rax + 2]
    lea rsi, [rip + yev_w34_tmpc]
    mov rdx, [rsp + 64]
    call yev_w12_memcpy
    mov rax, [rsp + 64]
    add rax, 2
    mov [rsp + 128], rax
    lea rdi, [rip + yev_w34_tmpd]
    mov rsi, rax
    lea rdx, [rip + yev_w34_hash_a]
    call yev_w34_nsec3_hash
    mov qword ptr [rsp], 0
.Lw34_d3_wild_exact:
    mov rax, [rsp]
    cmp rax, [rip + yev_w34_rec_count]
    jae .Lw34_d3_wild_cover_init
    mov rdi, rax
    call yev_w34_rec_ptr
    mov r15, rax
    cmp qword ptr [r15 + 16], 50
    jne .Lw34_d3_wild_exact_next
    cmp qword ptr [r15 + 80], 0
    je .Lw34_d3_wild_exact_next
    mov rdi, r15
    lea rsi, [rip + yev_w34_hash_b]
    call yev_w34_nsec3_owner_hash
    cmp rax, 20
    jne .Lw34_d3_wild_exact_next
    lea rdi, [rip + yev_w34_hash_a]
    lea rsi, [rip + yev_w34_hash_b]
    mov rdx, 20
    call yev_w34_memeq
    test rax, rax
    jz .Lw34_d3_wild_exact_next
    cmp r14, 0
    jne .Lw34_d3_bogus
    mov rdi, r15
    call yev_w34_nsec3_params
    test rax, rax
    jz .Lw34_d3_bogus
    mov rdi, r8
    mov rsi, r9
    mov rdx, r13
    push r8
    push r9
    call yev_w34_bitmap_has
    pop r9
    pop r8
    test rax, rax
    jnz .Lw34_d3_bogus
    mov rdi, r8
    mov rsi, r9
    mov rdx, 5
    call yev_w34_bitmap_has
    test rax, rax
    jnz .Lw34_d3_bogus
    mov rax, 1
    jmp .Lw34_d3_ret
.Lw34_d3_wild_exact_next:
    inc qword ptr [rsp]
    jmp .Lw34_d3_wild_exact
.Lw34_d3_wild_cover_init:
    mov qword ptr [rsp], 0
.Lw34_d3_wild_cover:
    mov rax, [rsp]
    cmp rax, [rip + yev_w34_rec_count]
    jae .Lw34_d3_bogus
    mov rdi, rax
    call yev_w34_rec_ptr
    mov r15, rax
    cmp qword ptr [r15 + 16], 50
    jne .Lw34_d3_wild_cover_next
    cmp qword ptr [r15 + 80], 0
    je .Lw34_d3_wild_cover_next
    mov rdi, r15
    call yev_w34_nsec3_params
    test rax, rax
    jz .Lw34_d3_wild_cover_next
    cmp rcx, 20
    jne .Lw34_d3_wild_cover_next
    mov [rsp + 104], rdx
    mov rdi, r15
    lea rsi, [rip + yev_w34_hash_b]
    call yev_w34_nsec3_owner_hash
    cmp rax, 20
    jne .Lw34_d3_wild_cover_next
    lea rdi, [rip + yev_w34_hash_b]
    mov rsi, [rsp + 104]
    lea rdx, [rip + yev_w34_hash_a]
    mov rcx, 20
    call yev_w34_hash_covers
    test rax, rax
    jz .Lw34_d3_wild_cover_next
    cmp r14, 3
    je .Lw34_d3_proven
    cmp r13, 43
    je .Lw34_d3_proven
    jmp .Lw34_d3_bogus
.Lw34_d3_wild_cover_next:
    inc qword ptr [rsp]
    jmp .Lw34_d3_wild_cover
.Lw34_d3_proven:
    mov rax, 1
    jmp .Lw34_d3_ret
.Lw34_d3_insecure_iter:
    cmp r13, 43
    je .Lw34_d3_insecure_ret
    xor eax, eax
    jmp .Lw34_d3_ret
.Lw34_d3_insecure_ret:
    mov rax, 2
    jmp .Lw34_d3_ret
.Lw34_d3_bogus:
    xor eax, eax
.Lw34_d3_ret:
    add rsp, 192
    pop r15
    pop r14
    pop r13
    pop r12
    pop rbx
    ret

# denial: dispatch NSEC3 when present without NSEC.
yev_w34_denial:
    push rbx
    push r12
    push r13
    push r14
    sub rsp, 48
    mov rbx, rdi
    mov r12, rsi
    mov r13, rdx
    mov r14, rcx
    mov qword ptr [rsp], 0
    mov qword ptr [rsp + 8], 0
    mov qword ptr [rsp + 16], 0
.Lw34_den_scan:
    mov rax, [rsp]
    cmp rax, [rip + yev_w34_rec_count]
    jae .Lw34_den_dispatch
    mov rdi, rax
    call yev_w34_rec_ptr
    cmp qword ptr [rax + 16], 47
    je .Lw34_den_nsec
    cmp qword ptr [rax + 16], 50
    je .Lw34_den_nsec3
    jmp .Lw34_den_next
.Lw34_den_nsec:
    mov qword ptr [rsp + 8], 1
    jmp .Lw34_den_next
.Lw34_den_nsec3:
    mov qword ptr [rsp + 16], 1
.Lw34_den_next:
    inc qword ptr [rsp]
    jmp .Lw34_den_scan
.Lw34_den_dispatch:
    cmp qword ptr [rsp + 16], 0
    je .Lw34_den_use_nsec
    cmp qword ptr [rsp + 8], 0
    jne .Lw34_den_use_nsec
    mov rdi, rbx
    mov rsi, r12
    mov rdx, r13
    mov rcx, r14
    call yev_w34_denial_nsec3
    jmp .Lw34_den_ret
.Lw34_den_use_nsec:
    cmp qword ptr [rsp + 8], 0
    je .Lw34_den_bogus
    mov rdi, rbx
    mov rsi, r12
    mov rdx, r13
    mov rcx, r14
    call yev_w34_denial_nsec
    jmp .Lw34_den_ret
.Lw34_den_bogus:
    xor eax, eax
.Lw34_den_ret:
    add rsp, 48
    pop r14
    pop r13
    pop r12
    pop rbx
    ret

# wildcard_proof: rdi = qname, rsi = len,
# rdx = wildcard owner, rcx = len -> rax = 1/0.
# Exact name must not exist; closest encloser is the
# wildcard's parent. Reuses denial machinery by asking
# for NXDOMAIN proof shape with qtype 0: NSEC covering +
# wildcard NSEC present would be bogus there, so this is
# a dedicated check.
yev_w34_wildcard_proof:
    push rbx
    push r12
    push r13
    push r14
    push r15
    sub rsp, 160
    mov rbx, rdi
    mov r12, rsi
    mov r13, rdx
    mov r14, rcx
    # parent of wildcard into tmpb
    mov rdi, r13
    mov rsi, r14
    call yev_w34_wire_labels
    dec rax
    mov rdi, r13
    mov rsi, r14
    mov rdx, rax
    lea rcx, [rip + yev_w34_tmpb]
    call yev_w34_wire_suffix
    cmp rax, -1
    je .Lw34_wp_no
    mov [rsp], rax
    # qname must be subdomain of parent, not equal
    mov rdi, rbx
    mov rsi, r12
    lea rdx, [rip + yev_w34_tmpb]
    mov rcx, rax
    call yev_w34_wire_is_subdomain
    test rax, rax
    jz .Lw34_wp_no
    cmp r12, [rsp]
    je .Lw34_wp_no
    # dispatch on proof type present
    mov qword ptr [rsp + 8], 0
    mov qword ptr [rsp + 16], 0
    mov qword ptr [rsp + 24], 0
.Lw34_wp_scan:
    mov rax, [rsp + 24]
    cmp rax, [rip + yev_w34_rec_count]
    jae .Lw34_wp_dispatch
    mov rdi, rax
    call yev_w34_rec_ptr
    cmp qword ptr [rax + 16], 47
    je .Lw34_wp_has_nsec
    cmp qword ptr [rax + 16], 50
    je .Lw34_wp_has_nsec3
    jmp .Lw34_wp_scan_next
.Lw34_wp_has_nsec:
    mov qword ptr [rsp + 8], 1
    jmp .Lw34_wp_scan_next
.Lw34_wp_has_nsec3:
    mov qword ptr [rsp + 16], 1
.Lw34_wp_scan_next:
    inc qword ptr [rsp + 24]
    jmp .Lw34_wp_scan
.Lw34_wp_dispatch:
    cmp qword ptr [rsp + 16], 0
    je .Lw34_wp_nsec
    cmp qword ptr [rsp + 8], 0
    jne .Lw34_wp_nsec
    jmp .Lw34_wp_nsec3
.Lw34_wp_nsec:
    cmp qword ptr [rsp + 8], 0
    je .Lw34_wp_no
    mov rdi, 47
    call yev_w34_mark_validated
    mov qword ptr [rsp + 24], 0
    mov qword ptr [rsp + 32], 0
.Lw34_wp_nsec_loop:
    mov rax, [rsp + 24]
    cmp rax, [rip + yev_w34_rec_count]
    jae .Lw34_wp_nsec_done
    mov rdi, rax
    call yev_w34_rec_ptr
    mov r15, rax
    cmp qword ptr [r15 + 16], 47
    jne .Lw34_wp_nsec_next
    cmp qword ptr [r15 + 80], 0
    je .Lw34_wp_nsec_next
    cmp [r15 + 8], r12
    jne .Lw34_wp_nsec_cover
    mov rdi, [r15]
    mov rsi, rbx
    mov rdx, r12
    call yev_w34_memeq
    test rax, rax
    jnz .Lw34_wp_no
.Lw34_wp_nsec_cover:
    mov rdi, r15
    call yev_w34_nsec_next
    test rax, rax
    jz .Lw34_wp_nsec_next
    mov rdi, [r15]
    mov rsi, [r15 + 8]
    mov rcx, rdx
    mov rdx, rax
    mov r8, rbx
    mov r9, r12
    call yev_w34_nsec_covers
    test rax, rax
    jz .Lw34_wp_nsec_next
    mov qword ptr [rsp + 32], 1
.Lw34_wp_nsec_next:
    inc qword ptr [rsp + 24]
    jmp .Lw34_wp_nsec_loop
.Lw34_wp_nsec_done:
    mov rax, [rsp + 32]
    jmp .Lw34_wp_ret
.Lw34_wp_nsec3:
    mov rdi, 50
    call yev_w34_mark_validated
    test rax, rax
    jz .Lw34_wp_no
    # params from first validated
    mov qword ptr [rsp + 24], 0
.Lw34_wp_p_loop:
    mov rax, [rsp + 24]
    cmp rax, [rip + yev_w34_rec_count]
    jae .Lw34_wp_no
    mov rdi, rax
    call yev_w34_rec_ptr
    cmp qword ptr [rax + 16], 50
    jne .Lw34_wp_p_next
    cmp qword ptr [rax + 80], 0
    je .Lw34_wp_p_next
    mov rdi, rax
    call yev_w34_nsec3_params
    test rax, rax
    jz .Lw34_wp_no
    jmp .Lw34_wp_p_done
.Lw34_wp_p_next:
    inc qword ptr [rsp + 24]
    jmp .Lw34_wp_p_loop
.Lw34_wp_p_done:
    cmp qword ptr [rip + yev_w34_nsec3_alg], 1
    jne .Lw34_wp_no
    cmp qword ptr [rip + yev_w34_nsec3_iter], 150
    ja .Lw34_wp_no
    # closest encloser (tmpb) hash must match an owner
    lea rdi, [rip + yev_w34_tmpb]
    mov rsi, [rsp]
    lea rdx, [rip + yev_w34_hash_a]
    call yev_w34_nsec3_hash
    mov qword ptr [rsp + 32], 0
    mov qword ptr [rsp + 24], 0
.Lw34_wp_ce_loop:
    mov rax, [rsp + 24]
    cmp rax, [rip + yev_w34_rec_count]
    jae .Lw34_wp_ce_done
    mov rdi, rax
    call yev_w34_rec_ptr
    mov r15, rax
    cmp qword ptr [r15 + 16], 50
    jne .Lw34_wp_ce_next
    cmp qword ptr [r15 + 80], 0
    je .Lw34_wp_ce_next
    mov rdi, r15
    lea rsi, [rip + yev_w34_hash_b]
    call yev_w34_nsec3_owner_hash
    cmp rax, 20
    jne .Lw34_wp_ce_next
    lea rdi, [rip + yev_w34_hash_a]
    lea rsi, [rip + yev_w34_hash_b]
    mov rdx, 20
    call yev_w34_memeq
    test rax, rax
    jz .Lw34_wp_ce_next
    mov qword ptr [rsp + 32], 1
.Lw34_wp_ce_next:
    inc qword ptr [rsp + 24]
    jmp .Lw34_wp_ce_loop
.Lw34_wp_ce_done:
    cmp qword ptr [rsp + 32], 0
    je .Lw34_wp_no
    # next closer covered
    lea rdi, [rip + yev_w34_tmpb]
    mov rsi, [rsp]
    call yev_w34_wire_labels
    inc rax
    mov rdi, rbx
    mov rsi, r12
    mov rdx, rax
    lea rcx, [rip + yev_w34_tmpc]
    call yev_w34_wire_suffix
    cmp rax, -1
    je .Lw34_wp_no
    lea rdi, [rip + yev_w34_tmpc]
    mov rsi, rax
    lea rdx, [rip + yev_w34_hash_a]
    call yev_w34_nsec3_hash
    mov qword ptr [rsp + 24], 0
.Lw34_wp_cov_loop:
    mov rax, [rsp + 24]
    cmp rax, [rip + yev_w34_rec_count]
    jae .Lw34_wp_no
    mov rdi, rax
    call yev_w34_rec_ptr
    mov r15, rax
    cmp qword ptr [r15 + 16], 50
    jne .Lw34_wp_cov_next
    cmp qword ptr [r15 + 80], 0
    je .Lw34_wp_cov_next
    mov rdi, r15
    call yev_w34_nsec3_params
    test rax, rax
    jz .Lw34_wp_cov_next
    cmp rcx, 20
    jne .Lw34_wp_cov_next
    mov [rsp + 40], rdx
    mov rdi, r15
    lea rsi, [rip + yev_w34_hash_b]
    call yev_w34_nsec3_owner_hash
    cmp rax, 20
    jne .Lw34_wp_cov_next
    lea rdi, [rip + yev_w34_hash_b]
    mov rsi, [rsp + 40]
    lea rdx, [rip + yev_w34_hash_a]
    mov rcx, 20
    call yev_w34_hash_covers
    test rax, rax
    jnz .Lw34_wp_yes
.Lw34_wp_cov_next:
    inc qword ptr [rsp + 24]
    jmp .Lw34_wp_cov_loop
.Lw34_wp_yes:
    mov rax, 1
    jmp .Lw34_wp_ret
.Lw34_wp_no:
    xor eax, eax
.Lw34_wp_ret:
    add rsp, 160
    pop r15
    pop r14
    pop r13
    pop r12
    pop rbx
    ret

# add_addresses: rdi = owner, rsi = len, rdx = qtype.
# Add A/AAAA records from current message to list globals.
# -> rax = addresses added.
yev_w34_add_addresses:
    push rbx
    push r12
    push r13
    push r14
    sub rsp, 96
    mov rbx, rdi
    mov r12, rsi
    mov r13, rdx
    mov qword ptr [rsp + 64], 0
    mov qword ptr [rsp + 72], 0
.Lw34_aa_loop:
    mov rax, [rsp + 72]
    cmp rax, [rip + yev_w34_rec_count]
    jae .Lw34_aa_done
    mov rdi, rax
    call yev_w34_rec_ptr
    mov r14, rax
    cmp [r14 + 16], r13
    jne .Lw34_aa_next
    cmp [r14 + 8], r12
    jne .Lw34_aa_next
    mov rdi, [r14]
    mov rsi, rbx
    mov rdx, r12
    call yev_w34_memeq
    test rax, rax
    jz .Lw34_aa_next
    lea rdi, [rsp]
    mov rsi, 32
    call yev_w12_memzero
    cmp r13, 1
    je .Lw34_aa_a
    cmp r13, 28
    je .Lw34_aa_aaaa
    jmp .Lw34_aa_next
.Lw34_aa_a:
    cmp qword ptr [r14 + 64], 4
    jne .Lw34_aa_next
    mov qword ptr [rsp], 2
    lea rdi, [rsp + 8]
    mov rsi, [r14 + 56]
    mov rdx, 4
    call yev_w12_memcpy
    jmp .Lw34_aa_add
.Lw34_aa_aaaa:
    cmp qword ptr [r14 + 64], 16
    jne .Lw34_aa_next
    mov qword ptr [rsp], 10
    lea rdi, [rsp + 8]
    mov rsi, [r14 + 56]
    mov rdx, 16
    call yev_w12_memcpy
.Lw34_aa_add:
    mov rdi, [rip + yev_w34_list_ptr]
    mov rsi, [rip + yev_w34_addr_count]
    lea rdx, [rsp]
    mov rcx, [rip + yev_w34_want]
    call yev_w12_add_entry
    cmp rax, [rip + yev_w34_addr_count]
    je .Lw34_aa_next
    mov [rip + yev_w34_addr_count], rax
    inc qword ptr [rsp + 64]
.Lw34_aa_next:
    inc qword ptr [rsp + 72]
    jmp .Lw34_aa_loop
.Lw34_aa_done:
    mov rax, [rsp + 64]
    add rsp, 96
    pop r14
    pop r13
    pop r12
    pop rbx
    ret

# has_rrset: rdi = owner, rsi = len, rdx = type -> 1/0.
yev_w34_has_rrset:
    call yev_w34_find_rrset
    test rax, rax
    jz .Lw34_hr_no
    mov rax, 1
    ret
.Lw34_hr_no:
    xor eax, eax
    ret

# insecure_final: cur globals + rdi = qtype.
# -> 1 addresses, 2 CNAME target set, 3 nodata/nxdomain,
# 0 failure. No validation (proven insecure / off mode).
yev_w34_insecure_final:
    push rbx
    push r12
    sub rsp, 64
    mov rbx, rdi
    lea rdi, [rip + yev_w34_cur_w]
    mov rsi, [rip + yev_w34_cur_len]
    mov rdx, rbx
    call yev_w34_query
    test rax, rax
    jz .Lw34_if_fail
    cmp qword ptr [rip + yev_w34_msg_rcode], 3
    je .Lw34_if_nodata
    lea rdi, [rip + yev_w34_cur_w]
    mov rsi, [rip + yev_w34_cur_len]
    mov rdx, rbx
    call yev_w34_has_rrset
    test rax, rax
    jz .Lw34_if_cname
    lea rdi, [rip + yev_w34_cur_w]
    mov rsi, [rip + yev_w34_cur_len]
    mov rdx, rbx
    call yev_w34_add_addresses
    test rax, rax
    jz .Lw34_if_nodata
    mov rax, 1
    jmp .Lw34_if_ret
.Lw34_if_cname:
    lea rdi, [rip + yev_w34_cur_w]
    mov rsi, [rip + yev_w34_cur_len]
    mov rdx, 5
    call yev_w34_find_rrset
    test rax, rax
    jz .Lw34_if_nodata
    lea rax, [rip + yev_w34_sort_idx]
    mov rdi, [rax]
    call yev_w34_rec_ptr
    mov rcx, [rax + 64]
    cmp rcx, 255
    ja .Lw34_if_fail
    mov [rip + yev_w34_target_len], rcx
    lea rdi, [rip + yev_w34_target_w]
    mov rsi, [rax + 56]
    mov rdx, rcx
    call yev_w12_memcpy
    mov rax, 2
    jmp .Lw34_if_ret
.Lw34_if_nodata:
    mov rax, 3
    jmp .Lw34_if_ret
.Lw34_if_fail:
    xor eax, eax
.Lw34_if_ret:
    add rsp, 64
    pop r12
    pop rbx
    ret

# chain_query: cur globals + rdi = qtype.
# Walk chain of trust from anchor to cur, then final
# query. -> 1 secure addresses, 2 CNAME target set
# (secure), 3 secure nodata/nxdomain, 4 insecure
# addresses, 5 insecure CNAME, 6 insecure nodata,
# 0 bogus/failure (fail closed).
yev_w34_chain_query:
    push rbx
    push r12
    push r13
    push r14
    push r15
    sub rsp, 128
    mov rbx, rdi
    # cur must be under anchor zone
    lea rdi, [rip + yev_w34_cur_w]
    mov rsi, [rip + yev_w34_cur_len]
    lea rdx, [rip + yev_w34_anchor_zone]
    mov rcx, [rip + yev_w34_anchor_zone_len]
    call yev_w34_wire_is_subdomain
    test rax, rax
    jz .Lw34_cq_bogus
    lea rdi, [rip + yev_w34_zone]
    lea rsi, [rip + yev_w34_anchor_zone]
    mov rdx, [rip + yev_w34_anchor_zone_len]
    call yev_w12_memcpy
    mov rax, [rip + yev_w34_anchor_zone_len]
    mov [rip + yev_w34_zone_len], rax
    call yev_w34_load_anchor_ds
    test rax, rax
    jz .Lw34_cq_bogus
    call yev_w34_fetch_keys
    test rax, rax
    jz .Lw34_cq_bogus
.Lw34_cq_descend:
    lea rdi, [rip + yev_w34_zone]
    mov rsi, [rip + yev_w34_zone_len]
    call yev_w34_wire_labels
    mov [rsp], rax
    lea rdi, [rip + yev_w34_cur_w]
    mov rsi, [rip + yev_w34_cur_len]
    call yev_w34_wire_labels
    cmp rax, [rsp]
    jbe .Lw34_cq_final
    mov rax, [rsp]
    inc rax
    lea rdi, [rip + yev_w34_cur_w]
    mov rsi, [rip + yev_w34_cur_len]
    mov rdx, rax
    lea rcx, [rip + yev_w34_tmpa]
    call yev_w34_wire_suffix
    cmp rax, -1
    je .Lw34_cq_bogus
    mov [rsp + 8], rax
    # query DS at child (tmpa)
    lea rdi, [rip + yev_w34_tmpa]
    mov rsi, rax
    mov rdx, 43
    call yev_w34_query
    test rax, rax
    jz .Lw34_cq_bogus
    # CNAME at child: not a delegation; final in parent
    lea rdi, [rip + yev_w34_tmpa]
    mov rsi, [rsp + 8]
    mov rdx, 5
    call yev_w34_has_rrset
    test rax, rax
    jnz .Lw34_cq_final
    lea rdi, [rip + yev_w34_tmpa]
    mov rsi, [rsp + 8]
    mov rdx, 43
    call yev_w34_has_rrset
    test rax, rax
    jz .Lw34_cq_no_ds
    cmp qword ptr [rip + yev_w34_msg_rcode], 0
    jne .Lw34_cq_bogus
    lea rdi, [rip + yev_w34_tmpa]
    mov rsi, [rsp + 8]
    mov rdx, 43
    call yev_w34_validate_rrset
    cmp rax, 1
    jne .Lw34_cq_bogus
    lea rdi, [rip + yev_w34_tmpa]
    mov rsi, [rsp + 8]
    call yev_w34_collect_ds
    test rax, rax
    jz .Lw34_cq_bogus
    lea rdi, [rip + yev_w34_zone]
    lea rsi, [rip + yev_w34_tmpa]
    mov rdx, [rsp + 8]
    call yev_w12_memcpy
    mov rax, [rsp + 8]
    mov [rip + yev_w34_zone_len], rax
    call yev_w34_fetch_keys
    test rax, rax
    jz .Lw34_cq_bogus
    jmp .Lw34_cq_descend
.Lw34_cq_no_ds:
    lea rdi, [rip + yev_w34_tmpa]
    mov rsi, [rsp + 8]
    mov rdx, 43
    mov rcx, [rip + yev_w34_msg_rcode]
    call yev_w34_denial
    cmp rax, 2
    je .Lw34_cq_insecure
    cmp rax, 1
    je .Lw34_cq_final
    jmp .Lw34_cq_bogus
.Lw34_cq_insecure:
    mov rdi, rbx
    call yev_w34_insecure_final
    cmp rax, 1
    je .Lw34_cq_insecure_addr
    cmp rax, 2
    je .Lw34_cq_insecure_cname
    cmp rax, 3
    je .Lw34_cq_insecure_nodata
    jmp .Lw34_cq_bogus
.Lw34_cq_insecure_addr:
    mov rax, 4
    jmp .Lw34_cq_ret
.Lw34_cq_insecure_cname:
    mov rax, 5
    jmp .Lw34_cq_ret
.Lw34_cq_insecure_nodata:
    mov rax, 6
    jmp .Lw34_cq_ret
.Lw34_cq_final:
    lea rdi, [rip + yev_w34_cur_w]
    mov rsi, [rip + yev_w34_cur_len]
    mov rdx, rbx
    call yev_w34_query
    test rax, rax
    jz .Lw34_cq_bogus
    cmp qword ptr [rip + yev_w34_msg_rcode], 3
    je .Lw34_cq_nxdomain
    # answer RRset?
    lea rdi, [rip + yev_w34_cur_w]
    mov rsi, [rip + yev_w34_cur_len]
    mov rdx, rbx
    call yev_w34_has_rrset
    test rax, rax
    jnz .Lw34_cq_answer
    # CNAME?
    lea rdi, [rip + yev_w34_cur_w]
    mov rsi, [rip + yev_w34_cur_len]
    mov rdx, 5
    call yev_w34_has_rrset
    test rax, rax
    jnz .Lw34_cq_cname
    # DNAME at ancestor?
    jmp .Lw34_cq_dname_init
.Lw34_cq_answer:
    lea rdi, [rip + yev_w34_cur_w]
    mov rsi, [rip + yev_w34_cur_len]
    mov rdx, rbx
    call yev_w34_validate_rrset
    cmp rax, 1
    jne .Lw34_cq_bogus
    cmp qword ptr [rip + yev_w34_rrset_wild], 0
    je .Lw34_cq_add
    # save wild owner (denial marking may reuse tmp bufs)
    lea rdi, [rip + yev_w34_tmpd]
    lea rsi, [rip + yev_w34_wild_owner]
    mov rdx, [rip + yev_w34_wild_owner_len]
    call yev_w12_memcpy
    mov rax, [rip + yev_w34_wild_owner_len]
    mov [rsp + 16], rax
    lea rdi, [rip + yev_w34_cur_w]
    mov rsi, [rip + yev_w34_cur_len]
    lea rdx, [rip + yev_w34_tmpd]
    mov rcx, rax
    call yev_w34_wildcard_proof
    test rax, rax
    jz .Lw34_cq_bogus
.Lw34_cq_add:
    lea rdi, [rip + yev_w34_cur_w]
    mov rsi, [rip + yev_w34_cur_len]
    mov rdx, rbx
    call yev_w34_add_addresses
    test rax, rax
    jz .Lw34_cq_bogus
    mov rax, 1
    jmp .Lw34_cq_ret
.Lw34_cq_cname:
    lea rdi, [rip + yev_w34_cur_w]
    mov rsi, [rip + yev_w34_cur_len]
    mov rdx, 5
    call yev_w34_validate_rrset
    cmp rax, 1
    jne .Lw34_cq_bogus
    cmp qword ptr [rip + yev_w34_rrset_wild], 0
    je .Lw34_cq_cname_target
    lea rdi, [rip + yev_w34_tmpd]
    lea rsi, [rip + yev_w34_wild_owner]
    mov rdx, [rip + yev_w34_wild_owner_len]
    call yev_w12_memcpy
    mov rax, [rip + yev_w34_wild_owner_len]
    mov [rsp + 16], rax
    lea rdi, [rip + yev_w34_cur_w]
    mov rsi, [rip + yev_w34_cur_len]
    lea rdx, [rip + yev_w34_tmpd]
    mov rcx, rax
    call yev_w34_wildcard_proof
    test rax, rax
    jz .Lw34_cq_bogus
.Lw34_cq_cname_target:
    lea rdi, [rip + yev_w34_cur_w]
    mov rsi, [rip + yev_w34_cur_len]
    mov rdx, 5
    call yev_w34_find_rrset
    test rax, rax
    jz .Lw34_cq_bogus
    lea rax, [rip + yev_w34_sort_idx]
    mov rdi, [rax]
    call yev_w34_rec_ptr
    mov rcx, [rax + 64]
    cmp rcx, 255
    ja .Lw34_cq_bogus
    mov [rip + yev_w34_target_len], rcx
    lea rdi, [rip + yev_w34_target_w]
    mov rsi, [rax + 56]
    mov rdx, rcx
    call yev_w12_memcpy
    mov rax, 2
    jmp .Lw34_cq_ret
.Lw34_cq_dname_init:
    # ancestors of cur strictly below/at zone, above cur
    lea rdi, [rip + yev_w34_cur_w]
    mov rsi, [rip + yev_w34_cur_len]
    call yev_w34_wire_labels
    mov [rsp + 24], rax
    lea rdi, [rip + yev_w34_zone]
    mov rsi, [rip + yev_w34_zone_len]
    call yev_w34_wire_labels
    mov [rsp + 32], rax
.Lw34_cq_dname_loop:
    mov rax, [rsp + 24]
    dec rax
    cmp rax, [rsp + 32]
    jb .Lw34_cq_nodata
    mov [rsp + 24], rax
    lea rdi, [rip + yev_w34_cur_w]
    mov rsi, [rip + yev_w34_cur_len]
    mov rdx, rax
    lea rcx, [rip + yev_w34_tmpa]
    call yev_w34_wire_suffix
    cmp rax, -1
    je .Lw34_cq_dname_loop
    mov [rsp + 40], rax
    lea rdi, [rip + yev_w34_tmpa]
    mov rsi, rax
    mov rdx, 39
    call yev_w34_has_rrset
    test rax, rax
    jz .Lw34_cq_dname_loop
    lea rdi, [rip + yev_w34_tmpa]
    mov rsi, [rsp + 40]
    mov rdx, 39
    call yev_w34_validate_rrset
    cmp rax, 1
    jne .Lw34_cq_bogus
    lea rdi, [rip + yev_w34_tmpa]
    mov rsi, [rsp + 40]
    mov rdx, 39
    call yev_w34_find_rrset
    test rax, rax
    jz .Lw34_cq_bogus
    lea rax, [rip + yev_w34_sort_idx]
    mov rdi, [rax]
    call yev_w34_rec_ptr
    mov rcx, [rax + 64]
    mov [rsp + 48], rcx
    lea rdi, [rip + yev_w34_tmpc]
    mov rsi, [rax + 56]
    mov rdx, rcx
    call yev_w12_memcpy
    # target = cur prefix labels + dname target
    mov rax, [rip + yev_w34_cur_len]
    sub rax, [rsp + 40]
    mov [rsp + 56], rax
    add rax, [rsp + 48]
    cmp rax, 255
    ja .Lw34_cq_bogus
    mov [rip + yev_w34_target_len], rax
    lea rdi, [rip + yev_w34_target_w]
    lea rsi, [rip + yev_w34_cur_w]
    mov rdx, [rsp + 56]
    call yev_w12_memcpy
    lea rdi, [rip + yev_w34_target_w]
    add rdi, [rsp + 56]
    lea rsi, [rip + yev_w34_tmpc]
    mov rdx, [rsp + 48]
    call yev_w12_memcpy
    mov rax, 2
    jmp .Lw34_cq_ret
.Lw34_cq_nodata:
    lea rdi, [rip + yev_w34_cur_w]
    mov rsi, [rip + yev_w34_cur_len]
    mov rdx, rbx
    xor ecx, ecx
    call yev_w34_denial
    cmp rax, 1
    je .Lw34_cq_secure_nodata
    jmp .Lw34_cq_bogus
.Lw34_cq_nxdomain:
    lea rdi, [rip + yev_w34_cur_w]
    mov rsi, [rip + yev_w34_cur_len]
    mov rdx, rbx
    mov rcx, 3
    call yev_w34_denial
    cmp rax, 1
    je .Lw34_cq_secure_nodata
    jmp .Lw34_cq_bogus
.Lw34_cq_secure_nodata:
    mov rax, 3
    jmp .Lw34_cq_ret
.Lw34_cq_bogus:
    xor eax, eax
.Lw34_cq_ret:
    add rsp, 128
    pop r15
    pop r14
    pop r13
    pop r12
    pop rbx
    ret

# resolve_qtype: rdi = qtype. qname globals set.
# -> 1 addresses, 3 nodata, 0 bogus. Sets status.
yev_w34_resolve_qtype:
    push rbx
    push r12
    sub rsp, 64
    mov rbx, rdi
    lea rdi, [rip + yev_w34_cur_w]
    lea rsi, [rip + yev_w34_qname_w]
    mov rdx, [rip + yev_w34_qname_len]
    call yev_w12_memcpy
    mov rax, [rip + yev_w34_qname_len]
    mov [rip + yev_w34_cur_len], rax
    mov qword ptr [rsp], 0
    mov qword ptr [rsp + 8], 1
.Lw34_rq_loop:
    cmp qword ptr [rsp], 8
    jae .Lw34_rq_bogus
    inc qword ptr [rsp]
    cmp qword ptr [rip + yev_w34_dnssec_off], 0
    jne .Lw34_rq_plain
    mov rdi, rbx
    call yev_w34_chain_query
    jmp .Lw34_rq_dispatch
.Lw34_rq_plain:
    mov rdi, rbx
    call yev_w34_insecure_final
    cmp rax, 1
    je .Lw34_rq_plain_addr
    cmp rax, 2
    je .Lw34_rq_plain_cname
    cmp rax, 3
    je .Lw34_rq_plain_nodata
    jmp .Lw34_rq_bogus
.Lw34_rq_plain_addr:
    mov rax, 4
    jmp .Lw34_rq_dispatch
.Lw34_rq_plain_cname:
    mov rax, 5
    jmp .Lw34_rq_dispatch
.Lw34_rq_plain_nodata:
    mov rax, 6
.Lw34_rq_dispatch:
    cmp rax, 1
    je .Lw34_rq_secure_addr
    cmp rax, 2
    je .Lw34_rq_cname
    cmp rax, 3
    je .Lw34_rq_secure_nodata
    cmp rax, 4
    je .Lw34_rq_insecure_addr
    cmp rax, 5
    je .Lw34_rq_insecure_cname
    cmp rax, 6
    je .Lw34_rq_insecure_nodata
    jmp .Lw34_rq_bogus
.Lw34_rq_secure_addr:
    cmp qword ptr [rsp + 8], 1
    jne .Lw34_rq_addr_done
    mov qword ptr [rip + yev_w34_dnssec_status], 1
    jmp .Lw34_rq_addr_done
.Lw34_rq_insecure_addr:
    mov qword ptr [rip + yev_w34_dnssec_status], 2
    cmp qword ptr [rip + yev_w34_dnssec_off], 0
    je .Lw34_rq_addr_done
    mov qword ptr [rip + yev_w34_dnssec_status], 4
.Lw34_rq_addr_done:
    mov rax, 1
    jmp .Lw34_rq_ret
.Lw34_rq_cname:
    jmp .Lw34_rq_follow
.Lw34_rq_insecure_cname:
    mov qword ptr [rsp + 8], 2
.Lw34_rq_follow:
    lea rdi, [rip + yev_w34_cur_w]
    lea rsi, [rip + yev_w34_target_w]
    mov rdx, [rip + yev_w34_target_len]
    call yev_w12_memcpy
    mov rax, [rip + yev_w34_target_len]
    mov [rip + yev_w34_cur_len], rax
    jmp .Lw34_rq_loop
.Lw34_rq_secure_nodata:
    cmp qword ptr [rsp + 8], 1
    jne .Lw34_rq_nodata_done
    mov qword ptr [rip + yev_w34_dnssec_status], 1
    jmp .Lw34_rq_nodata_done
.Lw34_rq_insecure_nodata:
    mov qword ptr [rip + yev_w34_dnssec_status], 2
    cmp qword ptr [rip + yev_w34_dnssec_off], 0
    je .Lw34_rq_nodata_done
    mov qword ptr [rip + yev_w34_dnssec_status], 4
.Lw34_rq_nodata_done:
    mov rax, 3
    jmp .Lw34_rq_ret
.Lw34_rq_bogus:
    mov qword ptr [rip + yev_w34_dnssec_status], 3
    xor eax, eax
.Lw34_rq_ret:
    add rsp, 64
    pop r12
    pop rbx
    ret

# dns_resolve_validated: rdi = host ptr, rsi = len,
# rdx = list, rcx = want -> rax = count.
yev_w34_dns_resolve_validated:
    push rbx
    push r12
    push r13
    push r14
    sub rsp, 64
    mov rbx, rdi
    mov r12, rsi
    mov [rip + yev_w34_list_ptr], rdx
    mov [rip + yev_w34_want], rcx
    mov qword ptr [rip + yev_w34_addr_count], 0
    cmp qword ptr [rip + yev_w34_anchor_bad], 0
    jne .Lw34_drv_bogus
    mov rdi, rbx
    mov rsi, r12
    lea rdx, [rip + yev_w34_qname_w]
    call yev_w34_name_to_wire
    cmp rax, -1
    je .Lw34_drv_bogus
    cmp rax, 1
    je .Lw34_drv_bogus
    mov [rip + yev_w34_qname_len], rax
    call yev_w34_load_servers
    cmp qword ptr [rip + yev_w34_server_count], 0
    je .Lw34_drv_bogus
    mov qword ptr [rsp], 0
    # AAAA first unless want == 2
    cmp qword ptr [rip + yev_w34_want], 2
    je .Lw34_drv_a
    mov rdi, 28
    call yev_w34_resolve_qtype
    test rax, rax
    jz .Lw34_drv_bogus
    cmp rax, 1
    jne .Lw34_drv_a
    mov qword ptr [rsp], 1
.Lw34_drv_a:
    cmp qword ptr [rip + yev_w34_want], 10
    je .Lw34_drv_done
    mov rdi, 1
    call yev_w34_resolve_qtype
    test rax, rax
    jz .Lw34_drv_bogus_or_partial
    cmp rax, 1
    jne .Lw34_drv_done
    mov qword ptr [rsp], 1
    jmp .Lw34_drv_done
.Lw34_drv_bogus_or_partial:
    # A bogus after AAAA secure: fail closed overall
    jmp .Lw34_drv_bogus
.Lw34_drv_done:
    mov rax, [rip + yev_w34_addr_count]
    jmp .Lw34_drv_ret
.Lw34_drv_bogus:
    mov qword ptr [rip + yev_w34_dnssec_status], 3
    xor eax, eax
.Lw34_drv_ret:
    add rsp, 64
    pop r14
    pop r13
    pop r12
    pop rbx
    ret

# dns_resolve wrapper: replaces wave-12 stub entry.
# Plain body renamed yev_w12_dns_resolve_plain in the
# three runtime copies.
    .globl yev_w12_dns_resolve
yev_w12_dns_resolve:
    push rbx
    push r12
    push r13
    push r14
    mov rbx, rdi
    mov r12, rsi
    mov r13, rdx
    mov r14, rcx
    call yev_w34_env_init
    cmp qword ptr [rip + yev_w34_dnssec_off], 0
    je .Lw34_wrap_validated
    cmp qword ptr [rip + yev_w34_ns_set], 0
    jne .Lw34_wrap_validated
    cmp qword ptr [rip + yev_w34_anchor_bad], 0
    jne .Lw34_wrap_bogus
    mov rdi, rbx
    mov rsi, r12
    mov rdx, r13
    mov rcx, r14
    call yev_w12_dns_resolve_plain
    jmp .Lw34_wrap_ret
.Lw34_wrap_validated:
    mov rdi, rbx
    mov rsi, r12
    mov rdx, r13
    mov rcx, r14
    call yev_w34_dns_resolve_validated
    jmp .Lw34_wrap_ret
.Lw34_wrap_bogus:
    mov qword ptr [rip + yev_w34_dnssec_status], 3
    xor eax, eax
.Lw34_wrap_ret:
    pop r14
    pop r13
    pop r12
    pop rbx
    ret

# net_dnssec_last_status builtin: -> Int
# 0 none, 1 secure, 2 insecure, 3 bogus, 4 off.
    .globl yev_rt_net_dnssec_last_status
yev_rt_net_dnssec_last_status:
    call yev_w34_env_init
    mov rax, [rip + yev_w34_dnssec_status]
    ret
