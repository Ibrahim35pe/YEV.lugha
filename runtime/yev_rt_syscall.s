# YEV runtime (yev_rt_*) — x86_64 Linux, syscall-only, no libc.
# Assembled and linked by yevc itself (YEV assembler + linker, M3).
# String/List layout per ABI 0: { ptr, len, cap }, 8-byte elements.
# Allocator: mmap bump arena with a free list (exact-size reuse).
    .intel_syntax noprefix
    .text

# ---- write_checked: rdi=fd, rsi=buf, rdx=len -> rax=bool ----
yev_rt_write_checked:
    push rbx
    push r12
    push r13
    mov rbx, rdi
    mov r12, rsi
    mov r13, rdx
.Lwc_loop:
    test r13, r13
    jz .Lwc_ok
    mov rax, 1
    mov rdi, rbx
    mov rsi, r12
    mov rdx, r13
    syscall
    cmp rax, -4
    je .Lwc_loop
    test rax, rax
    jle .Lwc_fail
    add r12, rax
    sub r13, rax
    jmp .Lwc_loop
.Lwc_ok:
    mov rax, 1
    jmp .Lwc_ret
.Lwc_fail:
    xor eax, eax
.Lwc_ret:
    pop r13
    pop r12
    pop rbx
    ret

# ---- write_all: best-effort (printing) ----
yev_rt_write_all:
    jmp yev_rt_write_checked

# ---- die: rdi=C string message, exit 101 ----
yev_rt_die:
    push rbx
    mov rbx, rdi
    lea rsi, [rip + .Lstr_yev_prefix]
    mov rdi, 2
    mov rdx, 5
    call yev_rt_write_all
    xor edx, edx
.Ldie_len:
    cmp byte ptr [rbx + rdx], 0
    je .Ldie_write
    inc rdx
    jmp .Ldie_len
.Ldie_write:
    mov rdi, 2
    mov rsi, rbx
    call yev_rt_write_all
    lea rsi, [rip + .Lstr_newline]
    mov rdi, 2
    mov rdx, 1
    call yev_rt_write_all
    mov rax, 60
    mov rdi, 101
    syscall

# ---- memcpy: rdi=dst, rsi=src, rdx=len ----
yev_rt_memcpy:
    xor ecx, ecx
.Lmc_loop:
    cmp rcx, rdx
    jae .Lmc_done
    mov al, [rsi + rcx]
    mov [rdi + rcx], al
    inc rcx
    jmp .Lmc_loop
.Lmc_done:
    ret

# ---- alloc_zero: rdi=size -> rax=ptr ----
# Block header (16 bytes before ptr): [size][next_free]
    .globl yev_rt_alloc_zero
yev_rt_alloc_zero:
    push rbx
    push r12
    push r13
    # round size up to 16, at least 16
    mov rbx, rdi
    add rbx, 15
    and rbx, -16
    cmp rbx, 16
    jae .Laz_size_ok
    mov rbx, 16
.Laz_size_ok:
    # search free list for exact size
    lea r12, [rip + yev_heap_free]
    mov r13, [r12]
.Laz_search:
    test r13, r13
    jz .Laz_bump
    cmp [r13], rbx
    je .Laz_reuse
    lea r12, [r13 + 8]
    mov r13, [r13 + 8]
    jmp .Laz_search
.Laz_reuse:
    mov rax, [r13 + 8]
    mov [r12], rax
    lea rax, [r13 + 16]
    jmp .Laz_zero
.Laz_bump:
    mov rax, [rip + yev_heap_cur]
    test rax, rax
    jnz .Laz_have_heap
    # mmap 1 GiB arena (virtual; only touched pages are
    # resident). The bump allocator never returns memory to
    # the OS, so the arena must cover a whole run's
    # allocations: the self-hosted checker/compiler checking
    # or compiling their own ~260 KB sources exceed 256 MiB.
    mov rax, 9
    xor edi, edi
    mov rsi, 1073741824
    mov rdx, 3
    mov r10, 34
    mov r8, -1
    xor r9d, r9d
    syscall
    cmp rax, -4095
    jae .Laz_oom
    mov [rip + yev_heap_cur], rax
    lea rcx, [rax + 1073741824]
    mov [rip + yev_heap_end], rcx
.Laz_have_heap:
    mov rax, [rip + yev_heap_cur]
    lea rcx, [rax + rbx + 16]
    cmp rcx, [rip + yev_heap_end]
    jbe .Laz_bump_ok
    # Arena exhausted: mmap another 1 GiB chunk (or enough
    # for this allocation) instead of dying. A single 4 GiB
    # mmap is refused in some sandboxes; chunks are not.
    mov rsi, 1073741824
    lea rcx, [rbx + 4096]
    cmp rcx, rsi
    jbe .Laz_chunk_size_ok
    mov rsi, rcx
.Laz_chunk_size_ok:
    mov rax, 9
    xor edi, edi
    mov rdx, 3
    mov r10, 34
    mov r8, -1
    xor r9d, r9d
    syscall
    cmp rax, -4095
    jae .Laz_oom
    mov [rip + yev_heap_cur], rax
    lea rcx, [rax + rsi]
    mov [rip + yev_heap_end], rcx
    jmp .Laz_have_heap
.Laz_bump_ok:
    mov [rip + yev_heap_cur], rcx
    mov [rax], rbx
    lea rax, [rax + 16]
.Laz_zero:
    xor ecx, ecx
.Laz_zero_loop:
    cmp rcx, rbx
    jae .Laz_done
    mov qword ptr [rax + rcx], 0
    add rcx, 8
    jmp .Laz_zero_loop
.Laz_done:
    pop r13
    pop r12
    pop rbx
    ret
.Laz_oom:
    lea rdi, [rip + .Lmsg_oom]
    call yev_rt_die

# ---- free: rdi=ptr (from alloc_zero) ----
yev_rt_free:
    test rdi, rdi
    jz .Lf_done
    lea rax, [rdi - 16]
    mov rcx, [rip + yev_heap_free]
    mov [rax + 8], rcx
    mov [rip + yev_heap_free], rax
.Lf_done:
    ret

# ---- string_from: rdi=bytes, rsi=len -> rax=String* ----
    .globl yev_rt_string_from
yev_rt_string_from:
    push rbx
    push r12
    push r13
    mov rbx, rdi
    mov r12, rsi
    mov edi, 24
    call yev_rt_alloc_zero
    mov r13, rax
    lea rdi, [r12 + 1]
    call yev_rt_alloc_zero
    mov [r13], rax
    mov [r13 + 8], r12
    mov [r13 + 16], r12
    mov rdi, rax
    mov rsi, rbx
    mov rdx, r12
    call yev_rt_memcpy
    mov rax, r13
    pop r13
    pop r12
    pop rbx
    ret

# ---- string_concat: rdi=a, rsi=b -> rax ----
    .globl yev_rt_string_concat
yev_rt_string_concat:
    push rbx
    push r12
    push r13
    push r14
    mov rbx, rdi
    mov r12, rsi
    mov edi, 24
    call yev_rt_alloc_zero
    mov r13, rax
    mov r14, [rbx + 8]
    add r14, [r12 + 8]
    lea rdi, [r14 + 1]
    call yev_rt_alloc_zero
    mov [r13], rax
    mov [r13 + 8], r14
    mov [r13 + 16], r14
    mov rdi, rax
    mov rsi, [rbx]
    mov rdx, [rbx + 8]
    call yev_rt_memcpy
    mov rdi, [r13]
    add rdi, [rbx + 8]
    mov rsi, [r12]
    mov rdx, [r12 + 8]
    call yev_rt_memcpy
    mov rax, r13
    pop r14
    pop r13
    pop r12
    pop rbx
    ret

# ---- string_eq: rdi=a, rsi=b -> rax=bool ----
    .globl yev_rt_string_eq
yev_rt_string_eq:
    mov rax, [rdi + 8]
    cmp rax, [rsi + 8]
    jne .Leq_no
    mov r8, [rdi]
    mov r9, [rsi]
    xor ecx, ecx
.Leq_loop:
    cmp rcx, rax
    jae .Leq_yes
    mov dl, [r8 + rcx]
    cmp dl, [r9 + rcx]
    jne .Leq_no
    inc rcx
    jmp .Leq_loop
.Leq_yes:
    mov rax, 1
    ret
.Leq_no:
    xor eax, eax
    ret

# ---- string_cmp: rdi=a, rsi=b -> rax=-1/0/1 (byte order) ----
    .globl yev_rt_string_cmp
yev_rt_string_cmp:
    mov r8, [rdi]
    mov r9, [rsi]
    mov rax, [rdi + 8]
    mov rcx, [rsi + 8]
    cmp rax, rcx
    jbe .Lcmp_min_ok
    mov rax, rcx
.Lcmp_min_ok:
    xor edx, edx
.Lcmp_loop:
    cmp rdx, rax
    jae .Lcmp_len
    movzx r10, byte ptr [r8 + rdx]
    movzx r11, byte ptr [r9 + rdx]
    cmp r10, r11
    jb .Lcmp_less
    ja .Lcmp_greater
    inc rdx
    jmp .Lcmp_loop
.Lcmp_len:
    mov rax, [rdi + 8]
    cmp rax, [rsi + 8]
    jb .Lcmp_less
    ja .Lcmp_greater
    xor eax, eax
    ret
.Lcmp_less:
    mov rax, -1
    ret
.Lcmp_greater:
    mov rax, 1
    ret

    .globl yev_rt_string_len
yev_rt_string_len:
    mov rax, [rdi + 8]
    ret

    .globl yev_rt_list_new
yev_rt_list_new:
    mov edi, 24
    jmp yev_rt_alloc_zero

# ---- list_push: rdi=list, rsi=value ----
    .globl yev_rt_list_push
yev_rt_list_push:
    push rbx
    push r12
    push r13
    mov rbx, rdi
    mov r12, rsi
    mov rax, [rbx + 8]
    cmp rax, [rbx + 16]
    jb .Lpush_store
    mov r13, [rbx + 16]
    test r13, r13
    jnz .Lpush_double
    mov r13, 4
    jmp .Lpush_grow
.Lpush_double:
    shl r13, 1
.Lpush_grow:
    lea rdi, [r13 * 8]
    call yev_rt_alloc_zero
    mov rdi, rax
    mov rsi, [rbx]
    mov rdx, [rbx + 8]
    shl rdx, 3
    push rax
    call yev_rt_memcpy
    pop rax
    mov rdi, [rbx]
    mov [rbx], rax
    mov [rbx + 16], r13
    call yev_rt_free
.Lpush_store:
    mov rax, [rbx]
    mov rcx, [rbx + 8]
    mov [rax + rcx * 8], r12
    inc qword ptr [rbx + 8]
    xor eax, eax
    pop r13
    pop r12
    pop rbx
    ret

    .globl yev_rt_list_len
yev_rt_list_len:
    mov rax, [rdi + 8]
    ret

yev_rt_list_bounds:
    cmp rsi, 0
    jl .Loob
    cmp rsi, [rdi + 8]
    jge .Loob
    ret
.Loob:
    lea rdi, [rip + .Lmsg_oob]
    call yev_rt_die

    .globl yev_rt_list_get
yev_rt_list_get:
    call yev_rt_list_bounds
    mov rax, [rdi]
    mov rax, [rax + rsi * 8]
    ret

    .globl yev_rt_list_set
yev_rt_list_set:
    call yev_rt_list_bounds
    mov rax, [rdi]
    mov [rax + rsi * 8], rdx
    xor eax, eax
    ret

    .globl yev_rt_list_elem_ptr
yev_rt_list_elem_ptr:
    call yev_rt_list_bounds
    mov rax, [rdi]
    lea rax, [rax + rsi * 8]
    ret

# ---- print_int: rdi=value, rsi=newline ----
    .globl yev_rt_print_int
yev_rt_print_int:
    push rbx
    push r12
    sub rsp, 40
    mov rbx, rsi
    lea r12, [rsp + 40]
    mov rax, rdi
    xor r8d, r8d
    test rax, rax
    jns .Lpi_digits
    mov r8, 1
    neg rax
.Lpi_digits:
    mov rcx, 10
.Lpi_loop:
    xor edx, edx
    div rcx
    add dl, 48
    dec r12
    mov [r12], dl
    test rax, rax
    jnz .Lpi_loop
    test r8, r8
    jz .Lpi_write
    dec r12
    mov byte ptr [r12], 45
.Lpi_write:
    lea rdx, [rsp + 40]
    sub rdx, r12
    mov rdi, 1
    mov rsi, r12
    call yev_rt_write_all
    test rbx, rbx
    jz .Lpi_done
    lea rsi, [rip + .Lstr_newline]
    mov rdi, 1
    mov rdx, 1
    call yev_rt_write_all
.Lpi_done:
    add rsp, 40
    pop r12
    pop rbx
    ret

# ---- print_uint: rdi=value, rsi=newline ----
    .globl yev_rt_print_uint
yev_rt_print_uint:
    push rbx
    push r12
    sub rsp, 40
    mov rbx, rsi
    lea r12, [rsp + 40]
    mov rax, rdi
    mov rcx, 10
.Lpui_loop:
    xor edx, edx
    div rcx
    add dl, 48
    dec r12
    mov [r12], dl
    test rax, rax
    jnz .Lpui_loop
    lea rdx, [rsp + 40]
    sub rdx, r12
    mov rdi, 1
    mov rsi, r12
    call yev_rt_write_all
    test rbx, rbx
    jz .Lpui_done
    lea rsi, [rip + .Lstr_newline]
    mov rdi, 1
    mov rdx, 1
    call yev_rt_write_all
.Lpui_done:
    add rsp, 40
    pop r12
    pop rbx
    ret

# ---- print_float: xmm0=value, rdi=newline ----
    .globl yev_rt_print_float
yev_rt_print_float:
    push rbx
    mov rbx, rdi
    call yev_rt_float_to_string
    mov rdi, rax
    mov rsi, rbx
    call yev_rt_print_string
    pop rbx
    ret

# ---- fmod: xmm0=a, xmm1=b -> xmm0=a - trunc(a/b)*b ----
    .globl yev_rt_fmod
yev_rt_fmod:
    movsd xmm2, xmm0
    divsd xmm2, xmm1
    roundsd xmm2, xmm2, 3
    mulsd xmm2, xmm1
    subsd xmm0, xmm2
    ret

# ---- print_bool: rdi=value, rsi=newline ----
    .globl yev_rt_print_bool
yev_rt_print_bool:
    push rbx
    mov rbx, rsi
    test rdi, rdi
    jz .Lpb_false
    lea rsi, [rip + .Lstr_true]
    mov rdx, 4
    jmp .Lpb_write
.Lpb_false:
    lea rsi, [rip + .Lstr_false]
    mov rdx, 5
.Lpb_write:
    mov rdi, 1
    call yev_rt_write_all
    test rbx, rbx
    jz .Lpb_done
    lea rsi, [rip + .Lstr_newline]
    mov rdi, 1
    mov rdx, 1
    call yev_rt_write_all
.Lpb_done:
    pop rbx
    ret

# ---- print_string: rdi=String*, rsi=newline ----
    .globl yev_rt_print_string
yev_rt_print_string:
    push rbx
    mov rbx, rsi
    mov rdx, [rdi + 8]
    mov rsi, [rdi]
    mov rdi, 1
    call yev_rt_write_all
    test rbx, rbx
    jz .Lps_done
    lea rsi, [rip + .Lstr_newline]
    mov rdi, 1
    mov rdx, 1
    call yev_rt_write_all
.Lps_done:
    pop rbx
    ret

# ---- panic: rdi=String* ----
    .globl yev_rt_panic
yev_rt_panic:
    push rbx
    mov rbx, rdi
    lea rsi, [rip + .Lstr_panic_prefix]
    mov rdi, 2
    mov rdx, 11
    call yev_rt_write_all
    mov rdx, [rbx + 8]
    mov rsi, [rbx]
    mov rdi, 2
    call yev_rt_write_all
    lea rsi, [rip + .Lstr_newline]
    mov rdi, 2
    mov rdx, 1
    call yev_rt_write_all
    mov rax, 60
    mov rdi, 101
    syscall

    .globl yev_rt_overflow
yev_rt_overflow:
    lea rdi, [rip + .Lmsg_overflow]
    jmp yev_rt_die
    .globl yev_rt_div_zero
yev_rt_div_zero:
    lea rdi, [rip + .Lmsg_div_zero]
    jmp yev_rt_die
    .globl yev_rt_shift_overflow
yev_rt_shift_overflow:
    lea rdi, [rip + .Lmsg_shift]
    jmp yev_rt_die
    .globl yev_rt_conversion_overflow
yev_rt_conversion_overflow:
    lea rdi, [rip + .Lmsg_conversion]
    jmp yev_rt_die

    .globl yev_rt_drop_string
yev_rt_drop_string:
    test rdi, rdi
    jz .Lds_done
    push rbx
    mov rbx, rdi
    mov rdi, [rbx]
    call yev_rt_free
    mov rdi, rbx
    call yev_rt_free
    pop rbx
.Lds_done:
    ret

    .globl yev_rt_drop_list
yev_rt_drop_list:
    test rdi, rdi
    jz .Ldl_done
    push rbx
    mov rbx, rdi
    mov rdi, [rbx]
    call yev_rt_free
    mov rdi, rbx
    call yev_rt_free
    pop rbx
.Ldl_done:
    ret

    .globl yev_rt_drop_box
yev_rt_drop_box:
    jmp yev_rt_free

    .section .rodata
.Lstr_yev_prefix:   .asciz "yev: "
.Lstr_panic_prefix: .asciz "yev panic: "
.Lstr_newline:      .asciz "\n"
.Lstr_minus:        .asciz "-"
.Lstr_dot:          .asciz "."
.Lstr_true:         .asciz "true"
.Lstr_false:        .asciz "false"
.Lmsg_oom:          .asciz "out of memory"
.Lmsg_oob:          .asciz "list index out of bounds"
.Lmsg_overflow:     .asciz "integer overflow"
.Lmsg_div_zero:     .asciz "division by zero"
.Lmsg_shift:        .asciz "shift amount out of range"
.Lmsg_conversion:   .asciz "conversion overflow"

    .section .bss
yev_heap_cur:  .zero 8
yev_heap_end:  .zero 8
yev_heap_free: .zero 8

# ---- M5 additions: files, args, exit, string byte/slice, eprint ----
    .text
    .globl yev_rt_exit
yev_rt_exit:
    mov rax, 60
    syscall

    .globl yev_rt_arg_count
yev_rt_arg_count:
    mov rax, [rip + yev_argc]
    ret

# arg: rdi=index -> rax=String* (empty if out of range)
    .globl yev_rt_arg
yev_rt_arg:
    push rbx
    cmp rdi, 0
    jl .Larg_empty
    cmp rdi, [rip + yev_argc]
    jge .Larg_empty
    mov rax, [rip + yev_argv]
    mov rbx, [rax + rdi * 8]
    xor esi, esi
.Larg_len:
    cmp byte ptr [rbx + rsi], 0
    je .Larg_make
    inc rsi
    jmp .Larg_len
.Larg_make:
    mov rdi, rbx
    call yev_rt_string_from
    pop rbx
    ret
.Larg_empty:
    lea rdi, [rip + .Lstr_empty]
    xor esi, esi
    call yev_rt_string_from
    pop rbx
    ret

# string_byte_at: rdi=String*, rsi=index -> rax=byte
    .globl yev_rt_string_byte_at
yev_rt_string_byte_at:
    cmp rsi, 0
    jl .Loob2
    cmp rsi, [rdi + 8]
    jge .Loob2
    mov rax, [rdi]
    movzx eax, byte ptr [rax + rsi]
    ret
.Loob2:
    lea rdi, [rip + .Lmsg_oob]
    call yev_rt_die

# string_slice: rdi=String*, rsi=start, rdx=end -> rax=String*
    .globl yev_rt_string_slice
yev_rt_string_slice:
    cmp rsi, 0
    jl .Loob2
    cmp rdx, rsi
    jl .Loob2
    cmp rdx, [rdi + 8]
    jg .Loob2
    mov rax, [rdi]
    lea rdi, [rax + rsi]
    sub rdx, rsi
    mov rsi, rdx
    jmp yev_rt_string_from

# read_file: rdi=path String* -> rax=Result<String,String> box
# Reads until EOF (works for /proc where st_size is 0); a directory
# or any read error is Err, never a silent empty Ok.
    .globl yev_rt_read_file
yev_rt_read_file:
    push rbx
    push r12
    push r13
    push r14
    push r15
    mov rbx, rdi
    mov rax, 2
    mov rdi, [rbx]
    xor esi, esi
    xor edx, edx
    syscall
    test rax, rax
    js .Lrf_err
    mov r12, rax
    # fstat: reject directories (S_IFMT == S_IFDIR)
    sub rsp, 144
    mov rax, 5
    mov rdi, r12
    mov rsi, rsp
    syscall
    test rax, rax
    js .Lrf_close_err_stack
    mov eax, [rsp + 24]
    and eax, 61440
    cmp eax, 16384
    je .Lrf_close_err_stack
    add rsp, 144
    # buffer: r13=ptr, r14=len, r15=cap
    mov edi, 4096
    call yev_rt_alloc_zero
    mov r13, rax
    xor r14d, r14d
    mov r15, 4096
.Lrf_loop:
    cmp r14, r15
    jb .Lrf_read
    # grow x2
    mov rdi, r15
    shl rdi, 1
    call yev_rt_alloc_zero
    mov rdi, rax
    mov rsi, r13
    mov rdx, r14
    push rax
    call yev_rt_memcpy
    pop rax
    mov rdi, r13
    mov r13, rax
    shl r15, 1
    call yev_rt_free
.Lrf_read:
    mov rax, 0
    mov rdi, r12
    lea rsi, [r13 + r14]
    mov rdx, r15
    sub rdx, r14
    syscall
    cmp rax, -4
    je .Lrf_read
    test rax, rax
    js .Lrf_close_err
    jz .Lrf_eof
    add r14, rax
    jmp .Lrf_loop
.Lrf_eof:
    mov rax, 3
    mov rdi, r12
    syscall
    mov edi, 24
    call yev_rt_alloc_zero
    mov [rax], r13
    mov [rax + 8], r14
    mov [rax + 16], r15
    mov rbx, rax
    mov edi, 16
    call yev_rt_alloc_zero
    mov qword ptr [rax], 0
    mov [rax + 8], rbx
    jmp .Lrf_ret
.Lrf_close_err_stack:
    add rsp, 144
.Lrf_close_err:
    mov rax, 3
    mov rdi, r12
    syscall
.Lrf_err:
    lea rdi, [rip + .Lmsg_cannot_read]
    mov rsi, 16
    call yev_rt_string_from
    mov rbx, rax
    mov edi, 16
    call yev_rt_alloc_zero
    mov qword ptr [rax], 1
    mov [rax + 8], rbx
.Lrf_ret:
    pop r15
    pop r14
    pop r13
    pop r12
    pop rbx
    ret

# write_file: rdi=path, rsi=contents -> rax=bool (false on any
# write or close error, e.g. /dev/full)
    .globl yev_rt_write_file
yev_rt_write_file:
    push rbx
    push r12
    push r13
    mov rbx, rsi
    mov rax, 2
    mov rdi, [rdi]
    mov rsi, 577
    mov rdx, 420
    syscall
    test rax, rax
    js .Lwf_fail
    mov r12, rax
    mov rdi, rax
    mov rsi, [rbx]
    mov rdx, [rbx + 8]
    call yev_rt_write_checked
    mov r13, rax
    mov rax, 3
    mov rdi, r12
    syscall
    test rax, rax
    jz .Lwf_close_ok
    xor r13d, r13d
.Lwf_close_ok:
    mov rax, r13
    pop r13
    pop r12
    pop rbx
    ret
.Lwf_fail:
    xor eax, eax
    pop r13
    pop r12
    pop rbx
    ret

# eprint variants: temporarily swap fd by duplicating print logic via
# a global fd override is complex; implement string/int/bool directly.
    .globl yev_rt_eprint_string
yev_rt_eprint_string:
    push rbx
    mov rbx, rsi
    mov rdx, [rdi + 8]
    mov rsi, [rdi]
    mov rdi, 2
    call yev_rt_write_all
    test rbx, rbx
    jz .Lpes_done
    lea rsi, [rip + .Lstr_newline]
    mov rdi, 2
    mov rdx, 1
    call yev_rt_write_all
.Lpes_done:
    pop rbx
    ret

    .globl yev_rt_eprint_int
yev_rt_eprint_int:
    # reuse print_int but it writes fd 1; duplicate minimal logic via
    # converting to string in a stack buffer is print_int's job, so
    # fall back: write via print_int is wrong fd. Implement inline:
    push rbx
    push r12
    sub rsp, 40
    mov rbx, rsi
    lea r12, [rsp + 40]
    mov rax, rdi
    xor r8d, r8d
    test rax, rax
    jns .Lpei_digits
    mov r8, 1
    neg rax
.Lpei_digits:
    mov rcx, 10
.Lpei_loop:
    xor edx, edx
    div rcx
    add dl, 48
    dec r12
    mov [r12], dl
    test rax, rax
    jnz .Lpei_loop
    test r8, r8
    jz .Lpei_write
    dec r12
    mov byte ptr [r12], 45
.Lpei_write:
    lea rdx, [rsp + 40]
    sub rdx, r12
    mov rdi, 2
    mov rsi, r12
    call yev_rt_write_all
    test rbx, rbx
    jz .Lpei_done
    lea rsi, [rip + .Lstr_newline]
    mov rdi, 2
    mov rdx, 1
    call yev_rt_write_all
.Lpei_done:
    add rsp, 40
    pop r12
    pop rbx
    ret

    .globl yev_rt_eprint_uint
yev_rt_eprint_uint:
    push rbx
    push r12
    sub rsp, 40
    mov rbx, rsi
    lea r12, [rsp + 40]
    mov rax, rdi
    mov rcx, 10
.Lpeui_loop:
    xor edx, edx
    div rcx
    add dl, 48
    dec r12
    mov [r12], dl
    test rax, rax
    jnz .Lpeui_loop
    lea rdx, [rsp + 40]
    sub rdx, r12
    mov rdi, 2
    mov rsi, r12
    call yev_rt_write_all
    test rbx, rbx
    jz .Lpeui_done
    lea rsi, [rip + .Lstr_newline]
    mov rdi, 2
    mov rdx, 1
    call yev_rt_write_all
.Lpeui_done:
    add rsp, 40
    pop r12
    pop rbx
    ret

    .globl yev_rt_eprint_bool
yev_rt_eprint_bool:
    push rbx
    mov rbx, rsi
    test rdi, rdi
    jz .Lpeb_false
    lea rsi, [rip + .Lstr_true]
    mov rdx, 4
    jmp .Lpeb_write
.Lpeb_false:
    lea rsi, [rip + .Lstr_false]
    mov rdx, 5
.Lpeb_write:
    mov rdi, 2
    call yev_rt_write_all
    test rbx, rbx
    jz .Lpeb_done
    lea rsi, [rip + .Lstr_newline]
    mov rdi, 2
    mov rdx, 1
    call yev_rt_write_all
.Lpeb_done:
    pop rbx
    ret

    .globl yev_rt_eprint_float
yev_rt_eprint_float:
    push rbx
    mov rbx, rdi
    call yev_rt_float_to_string
    mov rdi, rax
    mov rsi, rbx
    call yev_rt_eprint_string
    pop rbx
    ret

    # ---- M8 network engine: TCP client via syscalls ----
    .globl yev_rt_tcp_connect
yev_rt_tcp_connect:
    # rdi = &String host, rsi = port -> fd or -1.
    # Host must be "localhost" or a strict dotted IPv4 address;
    # anything else returns -1 (no fake DNS).
    push rbx
    push r12
    push r13
    push r14
    sub rsp, 32
    mov rbx, rsi
    cmp rbx, 0
    jl .Ltcp_fail
    cmp rbx, 65535
    jg .Ltcp_fail
    mov r12, [rdi]
    mov r13, [rdi + 8]
    cmp r13, 9
    jne .Ltcp_parse_init
    lea rsi, [rip + .Lstr_localhost]
    xor ecx, ecx
.Ltcp_local_cmp:
    cmp rcx, 9
    jae .Ltcp_localhost
    mov al, [r12 + rcx]
    cmp al, [rsi + rcx]
    jne .Ltcp_parse_init
    inc rcx
    jmp .Ltcp_local_cmp
.Ltcp_localhost:
    mov r9, 16777343
    jmp .Ltcp_socket
.Ltcp_parse_init:
    xor rcx, rcx
    xor rdx, rdx
    xor rax, rax
    xor r9, r9
    xor r14d, r14d
.Ltcp_parse:
    cmp rcx, r13
    jae .Ltcp_parsed
    movzx r8, byte ptr [r12 + rcx]
    cmp r8, 46
    je .Ltcp_dot
    cmp r8, 48
    jb .Ltcp_fail
    cmp r8, 57
    ja .Ltcp_fail
    sub r8, 48
    mov r10, 10
    imul rax, r10
    add rax, r8
    cmp rax, 255
    ja .Ltcp_fail
    inc r14
    cmp r14, 3
    ja .Ltcp_fail
    inc rcx
    jmp .Ltcp_parse
.Ltcp_dot:
    test r14, r14
    jz .Ltcp_fail
    cmp rdx, 3
    jae .Ltcp_fail
    mov r10, rdx
.Ltcp_shift1:
    test r10, r10
    jz .Ltcp_shifted1
    shl rax, 8
    dec r10
    jmp .Ltcp_shift1
.Ltcp_shifted1:
    or r9, rax
    inc rdx
    xor rax, rax
    xor r14d, r14d
    inc rcx
    jmp .Ltcp_parse
.Ltcp_parsed:
    test r14, r14
    jz .Ltcp_fail
    cmp rdx, 3
    jne .Ltcp_fail
    mov r10, rdx
.Ltcp_shift2:
    test r10, r10
    jz .Ltcp_shifted2
    shl rax, 8
    dec r10
    jmp .Ltcp_shift2
.Ltcp_shifted2:
    or r9, rax
.Ltcp_socket:
    mov rax, 41
    mov rdi, 2
    mov rsi, 1
    xor rdx, rdx
    syscall
    test rax, rax
    js .Ltcp_fail
    mov r12, rax
    mov rax, rbx
    and rax, 255
    shl rax, 8
    mov rcx, rbx
    shr rcx, 8
    and rcx, 255
    or rax, rcx
    shl rax, 16
    or rax, 2
    mov [rsp], rax
    mov [rsp + 4], r9
    mov qword ptr [rsp + 8], 0
    mov rax, 42
    mov rdi, r12
    mov rsi, rsp
    mov rdx, 16
    syscall
    test rax, rax
    js .Ltcp_conn_fail
    mov rax, r12
    add rsp, 32
    pop r14
    pop r13
    pop r12
    pop rbx
    ret
.Ltcp_conn_fail:
    mov rax, 3
    mov rdi, r12
    syscall
.Ltcp_fail:
    mov rax, -1
    add rsp, 32
    pop r14
    pop r13
    pop r12
    pop rbx
    ret

    .globl yev_rt_tcp_send
yev_rt_tcp_send:
    # rdi = fd, rsi = &String -> Bool
    mov rdx, [rsi + 8]
    mov rsi, [rsi]
    jmp yev_rt_write_checked

    .globl yev_rt_tcp_recv
yev_rt_tcp_recv:
    # rdi = fd -> String (one read, up to 4096 bytes)
    push rbx
    push r12
    sub rsp, 4104
    mov rbx, rdi
    mov rax, 0
    mov rsi, rsp
    mov rdx, 4096
    syscall
    test rax, rax
    jns .Ltcp_recv_ok
    xor rax, rax
.Ltcp_recv_ok:
    mov r12, rax
    mov rdi, rsp
    mov rsi, rax
    call yev_rt_string_from
    add rsp, 4104
    pop r12
    pop rbx
    ret

    .globl yev_rt_tcp_close
yev_rt_tcp_close:
    mov rax, 3
    syscall
    test rax, rax
    jnz .Ltcp_close_fail
    mov rax, 1
    ret
.Ltcp_close_fail:
    xor rax, rax
    ret


# ---- to_string conversions ----
    .globl yev_rt_string_clone
yev_rt_string_clone:
    mov rsi, [rdi + 8]
    mov rdi, [rdi]
    jmp yev_rt_string_from

    .globl yev_rt_bool_to_string
yev_rt_bool_to_string:
    test rdi, rdi
    jz .Lbts_false
    lea rdi, [rip + .Lstr_true]
    mov rsi, 4
    jmp yev_rt_string_from
.Lbts_false:
    lea rdi, [rip + .Lstr_false]
    mov rsi, 5
    jmp yev_rt_string_from

    .globl yev_rt_int_to_string
yev_rt_int_to_string:
    push rbx
    push r12
    sub rsp, 40
    lea r12, [rsp + 40]
    mov rax, rdi
    xor r8d, r8d
    test rax, rax
    jns .Lits_digits
    mov r8, 1
    neg rax
.Lits_digits:
    mov rcx, 10
.Lits_loop:
    xor edx, edx
    div rcx
    add dl, 48
    dec r12
    mov [r12], dl
    test rax, rax
    jnz .Lits_loop
    test r8, r8
    jz .Lits_make
    dec r12
    mov byte ptr [r12], 45
.Lits_make:
    lea rsi, [rsp + 40]
    sub rsi, r12
    mov rdi, r12
    call yev_rt_string_from
    add rsp, 40
    pop r12
    pop rbx
    ret
    .globl yev_rt_uint_to_string
yev_rt_uint_to_string:
    push rbx
    push r12
    sub rsp, 40
    lea r12, [rsp + 40]
    mov rax, rdi
    mov rcx, 10
.Luics_loop:
    xor edx, edx
    div rcx
    add dl, 48
    dec r12
    mov [r12], dl
    test rax, rax
    jnz .Luics_loop
    lea rsi, [rsp + 40]
    sub rsi, r12
    mov rdi, r12
    call yev_rt_string_from
    add rsp, 40
    pop r12
    pop rbx
    ret
# ---- float_to_string: xmm0=value -> rax=String* ----
# Format: inf / -inf / NaN; plain decimal with up to 6 fractional
# digits (rounded, trailing zeros trimmed) for 1e-4 <= |x| < 1e16;
# scientific mantissa (up to 6 fractional digits) otherwise.
    .globl yev_rt_float_to_string
yev_rt_float_to_string:
    push rbx
    push r12
    push r13
    push r14
    sub rsp, 128
    movsd [rsp], xmm0
    lea rbx, [rsp + 64]
    mov rax, [rsp]
    mov r12, rax
    shr r12, 63
    mov rcx, rax
    shr rcx, 52
    and rcx, 2047
    cmp rcx, 2047
    je .Lfts_special
    mov rax, [rsp]
    mov rcx, 9223372036854775807
    and rax, rcx
    test rax, rax
    jz .Lfts_zero
    # abs value at [rsp+8]
    mov [rsp + 8], rax
    test r12, r12
    jz .Lfts_sign_done
    mov byte ptr [rbx], 45
    inc rbx
.Lfts_sign_done:
    movsd xmm0, [rsp + 8]
    mov rax, 4547007122018943789
    movq xmm1, rax
    comisd xmm0, xmm1
    jb .Lfts_sci
    mov rax, 4846369599423283200
    movq xmm1, rax
    comisd xmm0, xmm1
    jae .Lfts_sci
    # plain: int part and rounded 6-digit fraction
    cvttsd2si r13, xmm0
    cvtsi2sd xmm1, r13
    subsd xmm0, xmm1
    mov rax, 4696837146684686336
    movq xmm1, rax
    mulsd xmm0, xmm1
    mov rax, 4602678819172646912
    movq xmm1, rax
    addsd xmm0, xmm1
    cvttsd2si r14, xmm0
    cmp r14, 1000000
    jb .Lfts_plain_int
    inc r13
    xor r14d, r14d
.Lfts_plain_int:
    mov rax, r13
    call .Lfts_append_uint
    test r14, r14
    jz .Lfts_make
    mov byte ptr [rbx], 46
    inc rbx
    # six fraction digits at rsp+96, trim trailing zeros
    mov rax, r14
    mov rcx, 10
    mov r8, 6
.Lfts_frac_digits:
    xor edx, edx
    div rcx
    add dl, 48
    dec r8
    mov [rsp + 96 + r8], dl
    test r8, r8
    jnz .Lfts_frac_digits
    mov rdx, 6
.Lfts_frac_trim:
    cmp rdx, 1
    jbe .Lfts_frac_copy
    cmp byte ptr [rsp + 96 + rdx - 1], 48
    jne .Lfts_frac_copy
    dec rdx
    jmp .Lfts_frac_trim
.Lfts_frac_copy:
    xor ecx, ecx
.Lfts_frac_loop:
    cmp rcx, rdx
    jae .Lfts_make
    mov al, [rsp + 96 + rcx]
    mov [rbx], al
    inc rbx
    inc rcx
    jmp .Lfts_frac_loop
.Lfts_sci:
    movsd xmm0, [rsp + 8]
    xor r13d, r13d
    mov rax, 4621819117588971520
    movq xmm2, rax
.Lfts_norm_hi:
    comisd xmm0, xmm2
    jb .Lfts_norm_lo
    divsd xmm0, xmm2
    inc r13
    jmp .Lfts_norm_hi
.Lfts_norm_lo:
    mov rax, 4607182418800017408
    movq xmm1, rax
    comisd xmm0, xmm1
    jae .Lfts_mantissa
    mulsd xmm0, xmm2
    dec r13
    jmp .Lfts_norm_lo
.Lfts_mantissa:
    mov rax, 4696837146684686336
    movq xmm1, rax
    mulsd xmm0, xmm1
    mov rax, 4602678819172646912
    movq xmm1, rax
    addsd xmm0, xmm1
    cvttsd2si r14, xmm0
    cmp r14, 10000000
    jb .Lfts_sci_digits
    mov r14, 1000000
    inc r13
.Lfts_sci_digits:
    mov rax, r14
    mov rcx, 10
    mov r8, 7
.Lfts_sci_digit_loop:
    xor edx, edx
    div rcx
    add dl, 48
    dec r8
    mov [rsp + 96 + r8], dl
    test r8, r8
    jnz .Lfts_sci_digit_loop
    mov al, [rsp + 96]
    mov [rbx], al
    inc rbx
    mov rdx, 7
.Lfts_sci_trim:
    cmp rdx, 2
    jbe .Lfts_sci_frac
    cmp byte ptr [rsp + 96 + rdx - 1], 48
    jne .Lfts_sci_frac
    dec rdx
    jmp .Lfts_sci_trim
.Lfts_sci_frac:
    cmp rdx, 2
    jb .Lfts_sci_exp
    cmp byte ptr [rsp + 97], 48
    jne .Lfts_sci_dot
    cmp rdx, 2
    je .Lfts_sci_exp
.Lfts_sci_dot:
    mov byte ptr [rbx], 46
    inc rbx
    mov rcx, 1
.Lfts_sci_copy:
    cmp rcx, rdx
    jae .Lfts_sci_exp
    mov al, [rsp + 96 + rcx]
    mov [rbx], al
    inc rbx
    inc rcx
    jmp .Lfts_sci_copy
.Lfts_sci_exp:
    mov byte ptr [rbx], 101
    inc rbx
    test r13, r13
    jns .Lfts_sci_exp_num
    mov byte ptr [rbx], 45
    inc rbx
    neg r13
.Lfts_sci_exp_num:
    mov rax, r13
    call .Lfts_append_uint
    jmp .Lfts_make
.Lfts_special:
    mov rax, [rsp]
    mov rcx, 4503599627370495
    and rax, rcx
    test rax, rax
    jnz .Lfts_nan
    test r12, r12
    jz .Lfts_inf
    mov byte ptr [rbx], 45
    inc rbx
.Lfts_inf:
    mov byte ptr [rbx], 105
    mov byte ptr [rbx + 1], 110
    mov byte ptr [rbx + 2], 102
    add rbx, 3
    jmp .Lfts_make
.Lfts_nan:
    mov byte ptr [rbx], 78
    mov byte ptr [rbx + 1], 97
    mov byte ptr [rbx + 2], 78
    add rbx, 3
    jmp .Lfts_make
.Lfts_zero:
    test r12, r12
    jz .Lfts_zero_digit
    mov byte ptr [rbx], 45
    inc rbx
.Lfts_zero_digit:
    mov byte ptr [rbx], 48
    inc rbx
.Lfts_make:
    lea rdi, [rsp + 64]
    mov rsi, rbx
    sub rsi, rdi
    call yev_rt_string_from
    add rsp, 128
    pop r14
    pop r13
    pop r12
    pop rbx
    ret
# append unsigned rax at rbx, advancing rbx; clobbers rax,rcx,rdx,r8
.Lfts_append_uint:
    lea r8, [rsp + 32]
    mov rcx, 10
    test rax, rax
    jnz .Lfts_au_loop
    mov byte ptr [rbx], 48
    inc rbx
    ret
.Lfts_au_loop:
    test rax, rax
    jz .Lfts_au_copy
    xor edx, edx
    div rcx
    add dl, 48
    dec r8
    mov [r8], dl
    jmp .Lfts_au_loop
.Lfts_au_copy:
    lea rcx, [rsp + 32]
    cmp r8, rcx
    jae .Lfts_au_done
    mov al, [r8]
    mov [rbx], al
    inc rbx
    inc r8
    jmp .Lfts_au_copy
.Lfts_au_done:
    ret


    .section .rodata
.Lstr_empty:       .asciz ""
.Lmsg_cannot_read: .asciz "cannot read file"
.Lstr_localhost:   .asciz "localhost"

    .section .bss
    .globl yev_argc
yev_argc: .zero 8
    .globl yev_call_depth
yev_call_depth: .zero 8
    .globl yev_argv
yev_argv: .zero 8

    .text
# ---- wave 4 platform builtins (syscalls, Linux x86-64) ----
    .globl yev_rt_input
yev_rt_input:
    push rbx
    push r12
    sub rsp, 4104
    xor ebx, ebx
.Lw4_in_loop:
    cmp rbx, 4096
    jae .Lw4_in_done
    mov rax, 0
    xor edi, edi
    lea rsi, [rsp + rbx]
    mov rdx, 1
    syscall
    test rax, rax
    jle .Lw4_in_done
    cmp byte ptr [rsp + rbx], 10
    je .Lw4_in_done
    inc rbx
    jmp .Lw4_in_loop
.Lw4_in_done:
    test rbx, rbx
    jz .Lw4_in_make
    cmp byte ptr [rsp + rbx - 1], 13
    jne .Lw4_in_make
    dec rbx
.Lw4_in_make:
    mov rdi, rsp
    mov rsi, rbx
    call yev_rt_string_from
    add rsp, 4104
    pop r12
    pop rbx
    ret

    .globl yev_rt_env
yev_rt_env:
    push rbx
    push r12
    push r13
    push r14
    mov rbx, rdi
    mov rax, [rip + yev_argv]
    test rax, rax
    jz .Lw4_env_none
    mov rcx, [rip + yev_argc]
    lea r12, [rax + rcx * 8 + 8]
.Lw4_env_next:
    mov r13, [r12]
    test r13, r13
    jz .Lw4_env_none
    xor rcx, rcx
.Lw4_env_cmp:
    cmp rcx, [rbx + 8]
    jae .Lw4_env_eq_check
    mov rax, [rbx]
    mov al, [rax + rcx]
    cmp al, [r13 + rcx]
    jne .Lw4_env_no
    inc rcx
    jmp .Lw4_env_cmp
.Lw4_env_eq_check:
    cmp byte ptr [r13 + rcx], 61
    jne .Lw4_env_no
    lea r14, [r13 + rcx + 1]
    xor esi, esi
.Lw4_env_len:
    cmp byte ptr [r14 + rsi], 0
    je .Lw4_env_make
    inc rsi
    jmp .Lw4_env_len
.Lw4_env_make:
    mov rdi, r14
    call yev_rt_string_from
    mov rbx, rax
    mov edi, 16
    call yev_rt_alloc_zero
    mov qword ptr [rax], 1
    mov [rax + 8], rbx
    jmp .Lw4_env_ret
.Lw4_env_no:
    add r12, 8
    jmp .Lw4_env_next
.Lw4_env_none:
    mov edi, 16
    call yev_rt_alloc_zero
    mov qword ptr [rax], 0
.Lw4_env_ret:
    pop r14
    pop r13
    pop r12
    pop rbx
    ret

    .globl yev_rt_time_ms
yev_rt_time_ms:
    sub rsp, 24
    mov rax, 228
    xor edi, edi
    mov rsi, rsp
    syscall
    mov rax, [rsp]
    mov rcx, 1000
    imul rax, rcx
    mov rcx, rax
    mov rax, [rsp + 8]
    xor edx, edx
    mov r8, 1000000
    div r8
    add rax, rcx
    add rsp, 24
    ret

    .globl yev_rt_os_random
yev_rt_os_random:
    # rdi = n -> String of n bytes from the OS CSPRNG
    # (getrandom(2), flags=0: blocks until the pool is ready).
    # n <= 0 or n > 1048576, or any getrandom failure, returns the
    # empty string; callers MUST check the length before using the
    # bytes as key material (std/crypto.yev does).
    push rbx
    push r12
    push r13
    cmp rdi, 0
    jle .Losr_empty
    cmp rdi, 1048576
    jg .Losr_empty
    mov rbx, rdi
    call yev_rt_alloc_zero
    mov r12, rax
    xor r13, r13
.Losr_loop:
    cmp r13, rbx
    jae .Losr_done
    mov rax, 318
    lea rdi, [r12 + r13]
    mov rsi, rbx
    sub rsi, r13
    xor edx, edx
    syscall
    cmp rax, -4
    je .Losr_loop
    test rax, rax
    jle .Losr_empty
    add r13, rax
    jmp .Losr_loop
.Losr_done:
    mov rdi, r12
    mov rsi, rbx
    call yev_rt_string_from
    pop r13
    pop r12
    pop rbx
    ret
.Losr_empty:
    lea rdi, [rip + .Losr_empty_str]
    xor esi, esi
    call yev_rt_string_from
    pop r13
    pop r12
    pop rbx
    ret
    .section .rodata
.Losr_empty_str: .asciz ""
    .text

    .globl yev_rt_sleep_ms
yev_rt_sleep_ms:
    test rdi, rdi
    jle .Lw4_sleep_done
    sub rsp, 24
    mov rax, rdi
    xor edx, edx
    mov rcx, 1000
    div rcx
    mov [rsp], rax
    imul rdx, rcx
    mov rcx, 1000
    imul rdx, rcx
    mov [rsp + 8], rdx
    mov rax, 35
    mov rdi, rsp
    xor esi, esi
    syscall
    add rsp, 24
.Lw4_sleep_done:
    xor eax, eax
    ret

    .globl yev_rt_file_exists
yev_rt_file_exists:
    mov rax, 21
    mov rdi, [rdi]
    xor esi, esi
    syscall
    test rax, rax
    jz .Lw4_fe_yes
    xor eax, eax
    ret
.Lw4_fe_yes:
    mov rax, 1
    ret

    .globl yev_rt_append_file
yev_rt_append_file:
    push rbx
    push r12
    push r13
    mov rbx, rsi
    mov rax, 2
    mov rdi, [rdi]
    mov rsi, 1089
    mov rdx, 420
    syscall
    test rax, rax
    js .Lw4_af_fail
    mov r12, rax
    mov rdi, rax
    mov rsi, [rbx]
    mov rdx, [rbx + 8]
    call yev_rt_write_checked
    mov r13, rax
    mov rax, 3
    mov rdi, r12
    syscall
    test rax, rax
    jz .Lw4_af_close_ok
    xor r13d, r13d
.Lw4_af_close_ok:
    mov rax, r13
    pop r13
    pop r12
    pop rbx
    ret
.Lw4_af_fail:
    xor eax, eax
    pop r13
    pop r12
    pop rbx
    ret

    .globl yev_rt_remove_file
yev_rt_remove_file:
    mov rax, 87
    mov rdi, [rdi]
    syscall
    test rax, rax
    jz .Lw4_rf_yes
    xor eax, eax
    ret
.Lw4_rf_yes:
    mov rax, 1
    ret

    .globl yev_rt_byte_string
yev_rt_byte_string:
    sub rsp, 24
    mov [rsp], rdi
    mov rdi, rsp
    mov rsi, 1
    call yev_rt_string_from
    add rsp, 24
    ret
    .globl yev_rt_char_string
yev_rt_char_string:
    # rdi = codepoint -> UTF-8 String; invalid values (negative,
    # > U+10FFFF, surrogates) become U+FFFD replacement character.
    sub rsp, 24
    cmp rdi, 0
    jl .Lcs_repl
    cmp rdi, 1114111
    jg .Lcs_repl
    cmp rdi, 55296
    jl .Lcs_encode
    cmp rdi, 57343
    jle .Lcs_repl
.Lcs_encode:
    cmp rdi, 128
    jae .Lcs_2
    mov [rsp], rdi
    mov rsi, 1
    jmp .Lcs_make
.Lcs_2:
    cmp rdi, 2048
    jae .Lcs_3
    mov rax, rdi
    shr rax, 6
    or rax, 192
    mov [rsp], al
    mov rax, rdi
    and rax, 63
    or rax, 128
    mov [rsp + 1], al
    mov rsi, 2
    jmp .Lcs_make
.Lcs_3:
    cmp rdi, 65536
    jae .Lcs_4
    mov rax, rdi
    shr rax, 12
    or rax, 224
    mov [rsp], al
    mov rax, rdi
    shr rax, 6
    and rax, 63
    or rax, 128
    mov [rsp + 1], al
    mov rax, rdi
    and rax, 63
    or rax, 128
    mov [rsp + 2], al
    mov rsi, 3
    jmp .Lcs_make
.Lcs_4:
    mov rax, rdi
    shr rax, 18
    or rax, 240
    mov [rsp], al
    mov rax, rdi
    shr rax, 12
    and rax, 63
    or rax, 128
    mov [rsp + 1], al
    mov rax, rdi
    shr rax, 6
    and rax, 63
    or rax, 128
    mov [rsp + 2], al
    mov rax, rdi
    and rax, 63
    or rax, 128
    mov [rsp + 3], al
    mov rsi, 4
    jmp .Lcs_make
.Lcs_repl:
    mov byte ptr [rsp], 239
    mov byte ptr [rsp + 1], 191
    mov byte ptr [rsp + 2], 189
    mov rsi, 3
.Lcs_make:
    mov rdi, rsp
    call yev_rt_string_from
    add rsp, 24
    ret

    .globl yev_rt_tcp_listen
yev_rt_tcp_listen:
    push rbx
    push r12
    sub rsp, 40
    mov rbx, rdi
    mov rax, 41
    mov rdi, 2
    mov rsi, 1
    xor rdx, rdx
    syscall
    test rax, rax
    js .Lw4_tl_fail
    mov r12, rax
    mov qword ptr [rsp + 24], 1
    mov rax, 54
    mov rdi, r12
    mov rsi, 1
    mov rdx, 2
    lea r10, [rsp + 24]
    mov r8, 4
    syscall
    mov rax, rbx
    and rax, 255
    shl rax, 8
    mov rcx, rbx
    shr rcx, 8
    and rcx, 255
    or rax, rcx
    shl rax, 16
    or rax, 2
    mov [rsp], rax
    mov qword ptr [rsp + 4], 0
    mov qword ptr [rsp + 8], 0
    mov rax, 49
    mov rdi, r12
    mov rsi, rsp
    mov rdx, 16
    syscall
    test rax, rax
    js .Lw4_tl_close_fail
    mov rax, 50
    mov rdi, r12
    mov rsi, 128
    syscall
    test rax, rax
    js .Lw4_tl_close_fail
    mov rax, r12
    jmp .Lw4_tl_ret
.Lw4_tl_close_fail:
    mov rax, 3
    mov rdi, r12
    syscall
.Lw4_tl_fail:
    mov rax, -1
.Lw4_tl_ret:
    add rsp, 40
    pop r12
    pop rbx
    ret

    .globl yev_rt_tcp_accept
yev_rt_tcp_accept:
    mov rax, 43
    xor esi, esi
    xor rdx, rdx
    syscall
    ret

# ---- list methods ----
    .globl yev_rt_list_pop
yev_rt_list_pop:
    push rbx
    mov rbx, rdi
    cmp qword ptr [rbx + 8], 0
    je .Lw4_none_box
    dec qword ptr [rbx + 8]
    mov rax, [rbx]
    mov rcx, [rbx + 8]
    mov rbx, [rax + rcx * 8]
    mov edi, 16
    call yev_rt_alloc_zero
    mov qword ptr [rax], 1
    mov [rax + 8], rbx
    pop rbx
    ret
.Lw4_none_box:
    mov edi, 16
    call yev_rt_alloc_zero
    mov qword ptr [rax], 0
    pop rbx
    ret

    .globl yev_rt_list_get_opt
yev_rt_list_get_opt:
    push rbx
    push r12
    mov rbx, rdi
    mov r12, rsi
    cmp r12, 0
    jl .Lw4_go_none
    cmp r12, [rbx + 8]
    jge .Lw4_go_none
    mov rax, [rbx]
    mov rbx, [rax + r12 * 8]
    mov edi, 16
    call yev_rt_alloc_zero
    mov qword ptr [rax], 1
    mov [rax + 8], rbx
    pop r12
    pop rbx
    ret
.Lw4_go_none:
    mov edi, 16
    call yev_rt_alloc_zero
    mov qword ptr [rax], 0
    pop r12
    pop rbx
    ret

    .globl yev_rt_list_remove
yev_rt_list_remove:
    push rbx
    push r12
    push r13
    mov rbx, rdi
    mov r12, rsi
    cmp r12, 0
    jl .Lw4_rm_none
    cmp r12, [rbx + 8]
    jge .Lw4_rm_none
    mov rax, [rbx]
    mov r13, [rax + r12 * 8]
.Lw4_rm_shift:
    lea rcx, [r12 + 1]
    cmp rcx, [rbx + 8]
    jae .Lw4_rm_done
    mov rax, [rbx]
    mov rdx, [rax + rcx * 8]
    mov [rax + r12 * 8], rdx
    inc r12
    jmp .Lw4_rm_shift
.Lw4_rm_done:
    dec qword ptr [rbx + 8]
    mov edi, 16
    call yev_rt_alloc_zero
    mov qword ptr [rax], 1
    mov [rax + 8], r13
    pop r13
    pop r12
    pop rbx
    ret
.Lw4_rm_none:
    mov edi, 16
    call yev_rt_alloc_zero
    mov qword ptr [rax], 0
    pop r13
    pop r12
    pop rbx
    ret

    .globl yev_rt_list_insert
yev_rt_list_insert:
    push rbx
    push r12
    push r13
    mov rbx, rdi
    mov r12, rsi
    mov r13, rdx
    cmp r12, 0
    jl .Lw4_ins_oob
    cmp r12, [rbx + 8]
    jle .Lw4_ins_hi_ok
.Lw4_ins_oob:
    lea rdi, [rip + .Lmsg_oob]
    call yev_rt_die
.Lw4_ins_hi_ok:
    mov rdi, rbx
    xor esi, esi
    call yev_rt_list_push
    mov rcx, [rbx + 8]
    dec rcx
.Lw4_ins_shift:
    cmp rcx, r12
    jle .Lw4_ins_store
    mov rax, [rbx]
    lea rdx, [rcx - 1]
    mov rdx, [rax + rdx * 8]
    mov [rax + rcx * 8], rdx
    dec rcx
    jmp .Lw4_ins_shift
.Lw4_ins_store:
    mov rax, [rbx]
    mov [rax + r12 * 8], r13
    xor eax, eax
    pop r13
    pop r12
    pop rbx
    ret

    .globl yev_rt_list_clear
yev_rt_list_clear:
    mov qword ptr [rdi + 8], 0
    xor eax, eax
    ret

    .globl yev_rt_list_contains_int
yev_rt_list_contains_int:
    xor ecx, ecx
.Lw4_lci_loop:
    cmp rcx, [rdi + 8]
    jae .Lw4_lci_no
    mov rax, [rdi]
    cmp [rax + rcx * 8], rsi
    je .Lw4_lci_yes
    inc rcx
    jmp .Lw4_lci_loop
.Lw4_lci_yes:
    mov rax, 1
    ret
.Lw4_lci_no:
    xor eax, eax
    ret

    .globl yev_rt_list_contains_string
yev_rt_list_contains_string:
    push rbx
    push r12
    push r13
    mov rbx, rdi
    mov r12, rsi
    xor r13d, r13d
.Lw4_lcs_loop:
    cmp r13, [rbx + 8]
    jae .Lw4_lcs_no
    mov rax, [rbx]
    mov rdi, [rax + r13 * 8]
    mov rsi, r12
    call yev_rt_string_eq
    test rax, rax
    jnz .Lw4_lcs_yes
    inc r13
    jmp .Lw4_lcs_loop
.Lw4_lcs_yes:
    mov rax, 1
    jmp .Lw4_lcs_ret
.Lw4_lcs_no:
    xor eax, eax
.Lw4_lcs_ret:
    pop r13
    pop r12
    pop rbx
    ret

# ---- string methods ----
    .globl yev_rt_string_starts_with
yev_rt_string_starts_with:
    mov rax, [rsi + 8]
    cmp rax, [rdi + 8]
    ja .Lw4_sw_no
    xor ecx, ecx
.Lw4_sw_loop:
    cmp rcx, [rsi + 8]
    jae .Lw4_sw_yes
    mov rax, [rdi]
    mov al, [rax + rcx]
    mov rdx, [rsi]
    cmp al, [rdx + rcx]
    jne .Lw4_sw_no
    inc rcx
    jmp .Lw4_sw_loop
.Lw4_sw_yes:
    mov rax, 1
    ret
.Lw4_sw_no:
    xor eax, eax
    ret

    .globl yev_rt_string_ends_with
yev_rt_string_ends_with:
    mov rax, [rsi + 8]
    cmp rax, [rdi + 8]
    ja .Lw4_ew_no
    mov rcx, [rdi + 8]
    sub rcx, rax
    xor edx, edx
.Lw4_ew_loop:
    cmp rdx, [rsi + 8]
    jae .Lw4_ew_yes
    mov rax, [rdi]
    lea r8, [rcx + rdx]
    mov al, [rax + r8]
    mov r9, [rsi]
    cmp al, [r9 + rdx]
    jne .Lw4_ew_no
    inc rdx
    jmp .Lw4_ew_loop
.Lw4_ew_yes:
    mov rax, 1
    ret
.Lw4_ew_no:
    xor eax, eax
    ret

    .globl yev_rt_string_contains
yev_rt_string_contains:
    push rbx
    push r12
    push r13
    mov rbx, rdi
    mov r12, rsi
    cmp qword ptr [r12 + 8], 0
    je .Lw4_sc_yes
    xor r13d, r13d
.Lw4_sc_outer:
    mov rax, [rbx + 8]
    sub rax, [r12 + 8]
    cmp r13, rax
    jg .Lw4_sc_no
    xor ecx, ecx
.Lw4_sc_inner:
    cmp rcx, [r12 + 8]
    jae .Lw4_sc_yes
    mov rax, [rbx]
    lea rdx, [r13 + rcx]
    mov al, [rax + rdx]
    mov rdx, [r12]
    cmp al, [rdx + rcx]
    jne .Lw4_sc_next
    inc rcx
    jmp .Lw4_sc_inner
.Lw4_sc_next:
    inc r13
    jmp .Lw4_sc_outer
.Lw4_sc_yes:
    mov rax, 1
    jmp .Lw4_sc_ret
.Lw4_sc_no:
    xor eax, eax
.Lw4_sc_ret:
    pop r13
    pop r12
    pop rbx
    ret

    .globl yev_rt_string_trim
yev_rt_string_trim:
    push rbx
    push r12
    push r13
    mov rbx, rdi
    xor r12d, r12d
    mov r13, [rbx + 8]
.Lw4_trim_lo:
    cmp r12, r13
    jae .Lw4_trim_make
    mov rax, [rbx]
    movzx eax, byte ptr [rax + r12]
    cmp rax, 32
    je .Lw4_trim_lo_inc
    cmp rax, 9
    je .Lw4_trim_lo_inc
    cmp rax, 10
    je .Lw4_trim_lo_inc
    cmp rax, 13
    jne .Lw4_trim_hi
.Lw4_trim_lo_inc:
    inc r12
    jmp .Lw4_trim_lo
.Lw4_trim_hi:
    cmp r13, r12
    jle .Lw4_trim_make
    mov rax, [rbx]
    lea rcx, [r13 - 1]
    movzx eax, byte ptr [rax + rcx]
    cmp rax, 32
    je .Lw4_trim_hi_dec
    cmp rax, 9
    je .Lw4_trim_hi_dec
    cmp rax, 10
    je .Lw4_trim_hi_dec
    cmp rax, 13
    jne .Lw4_trim_make
.Lw4_trim_hi_dec:
    dec r13
    jmp .Lw4_trim_hi
.Lw4_trim_make:
    mov rax, [rbx]
    lea rdi, [rax + r12]
    mov rsi, r13
    sub rsi, r12
    call yev_rt_string_from
    pop r13
    pop r12
    pop rbx
    ret

    .globl yev_rt_string_upper
yev_rt_string_upper:
    push rbx
    push r12
    mov rbx, rdi
    call yev_rt_string_clone
    mov r12, rax
    xor ecx, ecx
.Lw4_up_loop:
    cmp rcx, [r12 + 8]
    jae .Lw4_up_done
    mov rax, [r12]
    movzx edx, byte ptr [rax + rcx]
    cmp rdx, 97
    jb .Lw4_up_next
    cmp rdx, 122
    ja .Lw4_up_next
    sub rdx, 32
    mov [rax + rcx], dl
.Lw4_up_next:
    inc rcx
    jmp .Lw4_up_loop
.Lw4_up_done:
    mov rax, r12
    pop r12
    pop rbx
    ret

    .globl yev_rt_string_lower
yev_rt_string_lower:
    push rbx
    push r12
    mov rbx, rdi
    call yev_rt_string_clone
    mov r12, rax
    xor ecx, ecx
.Lw4_lo_loop:
    cmp rcx, [r12 + 8]
    jae .Lw4_lo_done
    mov rax, [r12]
    movzx edx, byte ptr [rax + rcx]
    cmp rdx, 65
    jb .Lw4_lo_next
    cmp rdx, 90
    ja .Lw4_lo_next
    add rdx, 32
    mov [rax + rcx], dl
.Lw4_lo_next:
    inc rcx
    jmp .Lw4_lo_loop
.Lw4_lo_done:
    mov rax, r12
    pop r12
    pop rbx
    ret

    .globl yev_rt_string_repeat
yev_rt_string_repeat:
    push rbx
    push r12
    push r13
    push r14
    mov rbx, rdi
    mov r12, rsi
    cmp r12, 0
    jg .Lw4_rep_pos
    xor esi, esi
    mov rdi, rbx
    mov rdi, [rbx]
    call yev_rt_string_from
    jmp .Lw4_rep_ret
.Lw4_rep_pos:
    mov edi, 24
    call yev_rt_alloc_zero
    mov r13, rax
    mov rax, [rbx + 8]
    test rax, rax
    jz .Lw4_rep_zero_len
    mov rcx, 268435456
    xor edx, edx
    mov rax, rcx
    div qword ptr [rbx + 8]
    cmp r12, rax
    ja .Lw4_rep_oom
    mov rax, [rbx + 8]
    imul rax, r12
    jmp .Lw4_rep_len_ok
.Lw4_rep_zero_len:
    xor eax, eax
.Lw4_rep_len_ok:
    mov [r13 + 8], rax
    mov [r13 + 16], rax
    lea rdi, [rax + 1]
    call yev_rt_alloc_zero
    mov [r13], rax
    xor r14d, r14d
.Lw4_rep_loop:
    cmp r14, r12
    jae .Lw4_rep_done
    mov rdi, [r13]
    mov rax, [rbx + 8]
    imul rax, r14
    add rdi, rax
    mov rsi, [rbx]
    mov rdx, [rbx + 8]
    call yev_rt_memcpy
    inc r14
    jmp .Lw4_rep_loop
.Lw4_rep_done:
    mov rax, r13
    jmp .Lw4_rep_ret
.Lw4_rep_oom:
    lea rdi, [rip + .Lmsg_oom]
    call yev_rt_die
.Lw4_rep_ret:
    pop r14
    pop r13
    pop r12
    pop rbx
    ret

    .text
# ---- structured concurrency: spawn/join over clone + futex ----
# handle box: { done: i64 (futex word), result: i64, closure: ptr }
    .globl yev_rt_spawn
yev_rt_spawn:
    xor r14d, r14d
    jmp .Lw6_spawn_common
    .globl yev_rt_spawn_float
yev_rt_spawn_float:
    mov r14, 1
.Lw6_spawn_common:
    push rbx
    push r12
    push r13
    push r14
    mov rbx, rdi
    mov edi, 32
    call yev_rt_alloc_zero
    mov r12, rax
    mov [r12 + 16], rbx
    mov [r12 + 24], r14
    # mmap 1 MiB thread stack
    mov rax, 9
    xor edi, edi
    mov rsi, 1048576
    mov rdx, 3
    mov r10, 34
    mov r8, -1
    xor r9d, r9d
    syscall
    cmp rax, -4095
    jae .Lw6_spawn_fail
    lea r13, [rax + 1048576]
    mov [r13 - 8], rbx
    mov [r13 - 16], r12
    # clone(CLONE_VM|FS|FILES|SIGHAND|THREAD|SYSVSEM, stack_top, 0, 0, 0)
    mov rax, 56
    mov rdi, 0x50F00
    mov rsi, r13
    xor rdx, rdx
    xor r10, r10
    xor r8, r8
    syscall
    test rax, rax
    jz .Lw6_child
    js .Lw6_spawn_fail
    mov rax, r12
    pop r14
    pop r13
    pop r12
    pop rbx
    ret
.Lw6_spawn_fail:
    xor eax, eax
    pop r14
    pop r13
    pop r12
    pop rbx
    ret
.Lw6_child:
    mov rbx, [rsp - 8]
    mov r12, [rsp - 16]
    mov rax, [rbx]
    mov rdi, rbx
    call rax
    cmp qword ptr [r12 + 24], 0
    je .Lw6_child_int
    movq rax, xmm0
.Lw6_child_int:
    mov [r12 + 8], rax
    mov qword ptr [r12], 1
    mov rax, 202
    mov rdi, r12
    mov rsi, 1
    mov rdx, 2147483647
    syscall
    mov rax, 60
    xor edi, edi
    syscall

    .globl yev_rt_join_float
yev_rt_join_float:
    call yev_rt_join
    movq xmm0, rax
    ret
    .globl yev_rt_join
yev_rt_join:
    push rbx
    mov rbx, rdi
    test rbx, rbx
    jz .Lw6_join_zero
.Lw6_join_wait:
    cmp qword ptr [rbx], 0
    jne .Lw6_join_done
    mov rax, 202
    mov rdi, rbx
    xor esi, esi
    xor rdx, rdx
    xor r10, r10
    syscall
    jmp .Lw6_join_wait
.Lw6_join_done:
    mov rax, [rbx + 8]
    pop rbx
    ret
.Lw6_join_zero:
    xor eax, eax
    pop rbx
    ret

    .text

# ---- call-depth guard: deep recursion dies cleanly, no segfault ----
    .globl yev_rt_depth_enter
yev_rt_depth_enter:
    lock inc qword ptr [rip + yev_call_depth]
    mov rax, [rip + yev_call_depth]
    cmp rax, 60000
    jg .Ldepth_die
    ret
.Ldepth_die:
    lea rdi, [rip + .Lmsg_stack_overflow]
    jmp yev_rt_die
    .globl yev_rt_depth_exit
yev_rt_depth_exit:
    lock dec qword ptr [rip + yev_call_depth]
    ret
.Lmsg_stack_overflow: .asciz "stack overflow (call depth limit)"

    .text
# ---- wave 11 runtime primitives: UDP, socket timeouts, rename,
# ---- fsync (file + directory), advisory file locking.
# ---- Linux x86-64 syscalls; shared by the syscall and libc
# ---- runtimes (same pattern as the TCP/file code above).
# ---- Hosts are "localhost" or a strict dotted IPv4 literal,
# ---- exactly like tcp_connect (no DNS, no IPv6 yet).

# parse_ipv4: rdi = &String -> rax = packed addr (first octet in
# the low byte, as stored in sockaddr_in) or -1.
# Clobbers rcx, rdx, rsi, r8, r9, r10, r11.
yev_w11_parse_ipv4:
    mov r8, [rdi]
    mov r9, [rdi + 8]
    cmp r9, 9
    jne .Lw11_parse_init
    lea rsi, [rip + .Lstr_localhost]
    xor ecx, ecx
.Lw11_local_cmp:
    cmp rcx, 9
    jae .Lw11_localhost
    mov al, [r8 + rcx]
    cmp al, [rsi + rcx]
    jne .Lw11_parse_init
    inc rcx
    jmp .Lw11_local_cmp
.Lw11_localhost:
    mov rax, 16777343
    ret
.Lw11_parse_init:
    xor ecx, ecx
    xor edx, edx
    xor eax, eax
    xor r10d, r10d
    xor r11d, r11d
.Lw11_parse:
    cmp rcx, r9
    jae .Lw11_parsed
    movzx esi, byte ptr [r8 + rcx]
    cmp rsi, 46
    je .Lw11_dot
    cmp rsi, 48
    jb .Lw11_parse_fail
    cmp rsi, 57
    ja .Lw11_parse_fail
    sub rsi, 48
    push rsi
    mov rsi, rax
    shl rax, 3
    shl rsi, 1
    add rax, rsi
    pop rsi
    add rax, rsi
    cmp rax, 255
    ja .Lw11_parse_fail
    inc r11
    cmp r11, 3
    ja .Lw11_parse_fail
    inc rcx
    jmp .Lw11_parse
.Lw11_dot:
    test r11, r11
    jz .Lw11_parse_fail
    cmp rdx, 3
    jae .Lw11_parse_fail
    push rcx
    mov rcx, rdx
    shl rcx, 3
    shl rax, cl
    or r10, rax
    pop rcx
    inc rdx
    xor eax, eax
    xor r11d, r11d
    inc rcx
    jmp .Lw11_parse
.Lw11_parsed:
    test r11, r11
    jz .Lw11_parse_fail
    cmp rdx, 3
    jne .Lw11_parse_fail
    push rcx
    mov rcx, rdx
    shl rcx, 3
    shl rax, cl
    or r10, rax
    pop rcx
    mov rax, r10
    ret
.Lw11_parse_fail:
    mov rax, -1
    ret

# sockaddr: rdi = dest (16 bytes), rsi = packed addr, rdx = port.
# Clobbers rax, rcx.
yev_w11_sockaddr:
    mov rax, rdx
    and rax, 255
    shl rax, 8
    mov rcx, rdx
    shr rcx, 8
    and rcx, 255
    or rax, rcx
    shl rax, 16
    or rax, 2
    mov [rdi], rax
    mov [rdi + 4], rsi
    mov qword ptr [rdi + 8], 0
    ret

# peer table: 4096 direct-mapped slots of 16 bytes
#   +0  fd + 1 (0 = empty)
#   +8  packed addr (low 32) | port << 32
# Records the sender of the last datagram received on a socket
# so udp_peer_host/udp_peer_port can report it (the YEV surface
# returns only the payload). A slot collision (fds 4096 apart)
# evicts the older record; connected sockets are answered from
# getpeername first and never depend on the table.
yev_w11_peer_record:
    # rdi = fd, rsi = sockaddr_in*
    movzx eax, byte ptr [rsi]
    cmp rax, 2
    jne .Lw11_pr_done
    movzx eax, byte ptr [rsi + 1]
    test rax, rax
    jnz .Lw11_pr_done
    mov rax, rdi
    and rax, 4095
    shl rax, 4
    lea rcx, [rip + yev_w11_udp_peers]
    add rax, rcx
    lea rcx, [rdi + 1]
    mov [rax], rcx
    mov ecx, [rsi + 4]
    mov [rax + 8], rcx
    movzx ecx, byte ptr [rsi + 2]
    shl rcx, 8
    movzx edx, byte ptr [rsi + 3]
    or rcx, rdx
    shl rcx, 32
    or [rax + 8], rcx
.Lw11_pr_done:
    ret

# peer_lookup: rdi = fd -> rax = packed addr or -1, rdx = port
# or -1. Connected peer (getpeername) wins over the table.
yev_w11_peer_lookup:
    cmp rdi, 0
    jl .Lw11_pl_none
    push rbx
    sub rsp, 32
    mov rbx, rdi
    mov qword ptr [rsp + 16], 16
    mov rax, 52
    mov rsi, rsp
    lea rdx, [rsp + 16]
    syscall
    test rax, rax
    jnz .Lw11_pl_table
    movzx eax, byte ptr [rsp]
    cmp rax, 2
    jne .Lw11_pl_table
    movzx eax, byte ptr [rsp + 1]
    test rax, rax
    jnz .Lw11_pl_table
    mov eax, [rsp + 4]
    movzx edx, byte ptr [rsp + 2]
    shl rdx, 8
    movzx ecx, byte ptr [rsp + 3]
    or rdx, rcx
    add rsp, 32
    pop rbx
    ret
.Lw11_pl_table:
    mov rax, rbx
    and rax, 4095
    shl rax, 4
    lea rcx, [rip + yev_w11_udp_peers]
    add rax, rcx
    lea rcx, [rbx + 1]
    cmp [rax], rcx
    jne .Lw11_pl_none2
    mov rdx, [rax + 8]
    shr rdx, 32
    mov eax, [rax + 8]
    add rsp, 32
    pop rbx
    ret
.Lw11_pl_none2:
    add rsp, 32
    pop rbx
.Lw11_pl_none:
    mov rax, -1
    mov rdx, -1
    ret

# format_ipv4: rdi = packed addr -> rax = dotted String*
yev_w11_format_ipv4:
    push rbx
    push r12
    push r13
    sub rsp, 32
    mov rbx, rdi
    mov r12, rsp
    xor r13d, r13d
.Lw11_fmt_octet:
    mov rax, rbx
    and rax, 255
    shr rbx, 8
    cmp rax, 100
    jb .Lw11_fmt_check10
    xor edx, edx
    mov rcx, 100
    div rcx
    add al, 48
    mov [r12], al
    inc r12
    mov rax, rdx
    jmp .Lw11_fmt_tens
.Lw11_fmt_check10:
    cmp rax, 10
    jb .Lw11_fmt_single
.Lw11_fmt_tens:
    xor edx, edx
    mov rcx, 10
    div rcx
    add al, 48
    mov [r12], al
    inc r12
    mov rax, rdx
.Lw11_fmt_single:
    add al, 48
    mov [r12], al
    inc r12
    inc r13
    cmp r13, 4
    jae .Lw11_fmt_done
    mov byte ptr [r12], 46
    inc r12
    jmp .Lw11_fmt_octet
.Lw11_fmt_done:
    mov rdi, rsp
    mov rsi, r12
    sub rsi, rsp
    call yev_rt_string_from
    add rsp, 32
    pop r13
    pop r12
    pop rbx
    ret

yev_w11_empty_string:
    lea rdi, [rip + .Lw11_empty]
    xor esi, esi
    jmp yev_rt_string_from

# set_timeout: rdi = fd, rsi = timeout_ms -> Bool. Sets both
# SO_RCVTIMEO and SO_SNDTIMEO; 0 clears (blocking, the kernel
# convention), negative is refused. A receive that times out
# makes tcp_recv/udp_recv return "" (EAGAIN), like EOF/error.
yev_w11_set_timeout:
    cmp rdi, 0
    jl .Lw11_st_fail
    cmp rsi, 0
    jl .Lw11_st_fail
    push rbx
    sub rsp, 24
    mov rbx, rdi
    mov rax, rsi
    xor edx, edx
    mov rcx, 1000
    div rcx
    mov [rsp], rax
    imul rdx, rcx
    mov [rsp + 8], rdx
    mov rax, 54
    mov rdi, rbx
    mov rsi, 1
    mov rdx, 20
    mov r10, rsp
    mov r8, 16
    syscall
    test rax, rax
    jnz .Lw11_st_fail2
    mov rax, 54
    mov rdi, rbx
    mov rsi, 1
    mov rdx, 21
    mov r10, rsp
    mov r8, 16
    syscall
    test rax, rax
    jnz .Lw11_st_fail2
    mov rax, 1
    jmp .Lw11_st_ret
.Lw11_st_fail2:
    xor eax, eax
.Lw11_st_ret:
    add rsp, 24
    pop rbx
    ret
.Lw11_st_fail:
    xor eax, eax
    ret

    .globl yev_rt_tcp_set_timeout
yev_rt_tcp_set_timeout:
    jmp yev_w11_set_timeout
    .globl yev_rt_udp_set_timeout
yev_rt_udp_set_timeout:
    jmp yev_w11_set_timeout

# udp_bind: rdi = port (0 = ephemeral) -> fd or -1.
# Binds INADDR_ANY, like tcp_listen. No SO_REUSEADDR: a second
# bind of the same port fails, as in Rust/Go.
    .globl yev_rt_udp_bind
yev_rt_udp_bind:
    cmp rdi, 0
    jl .Lw11_ub_fail
    cmp rdi, 65535
    jg .Lw11_ub_fail
    push rbx
    push r12
    sub rsp, 24
    mov rbx, rdi
    mov rax, 41
    mov rdi, 2
    mov rsi, 2
    xor rdx, rdx
    syscall
    test rax, rax
    js .Lw11_ub_fail2
    mov r12, rax
    mov rdi, rsp
    xor esi, esi
    mov rdx, rbx
    call yev_w11_sockaddr
    mov rax, 49
    mov rdi, r12
    mov rsi, rsp
    mov rdx, 16
    syscall
    test rax, rax
    js .Lw11_ub_close_fail
    mov rax, r12
    jmp .Lw11_ub_ret
.Lw11_ub_close_fail:
    mov rax, 3
    mov rdi, r12
    syscall
.Lw11_ub_fail2:
    mov rax, -1
.Lw11_ub_ret:
    add rsp, 24
    pop r12
    pop rbx
    ret
.Lw11_ub_fail:
    mov rax, -1
    ret

# udp_connect: rdi = fd, rsi = &String host, rdx = port -> Bool.
# Sets the default peer (and the kernel source filter); does
# not send anything.
    .globl yev_rt_udp_connect
yev_rt_udp_connect:
    cmp rdi, 0
    jl .Lw11_uc_fail
    cmp rdx, 0
    jl .Lw11_uc_fail
    cmp rdx, 65535
    jg .Lw11_uc_fail
    push rbx
    push r12
    sub rsp, 24
    mov rbx, rdi
    mov r12, rdx
    mov rdi, rsi
    call yev_w11_parse_ipv4
    cmp rax, -1
    je .Lw11_uc_fail2
    mov rdi, rsp
    mov rsi, rax
    mov rdx, r12
    call yev_w11_sockaddr
    mov rax, 42
    mov rdi, rbx
    mov rsi, rsp
    mov rdx, 16
    syscall
    test rax, rax
    jnz .Lw11_uc_fail2
    mov rax, 1
    jmp .Lw11_uc_ret
.Lw11_uc_fail2:
    xor eax, eax
.Lw11_uc_ret:
    add rsp, 24
    pop r12
    pop rbx
    ret
.Lw11_uc_fail:
    xor eax, eax
    ret

# udp_send: rdi = fd, rsi = &String data -> Bool. One datagram
# to the connected peer; empty data sends a zero-length
# datagram. Oversize data fails (EMSGSIZE), never truncates.
    .globl yev_rt_udp_send
yev_rt_udp_send:
    cmp rdi, 0
    jl .Lw11_us_fail
    push rbx
    push r12
    mov rbx, rdi
    mov r12, rsi
.Lw11_us_again:
    mov rax, 44
    mov rdi, rbx
    mov rsi, [r12]
    mov rdx, [r12 + 8]
    xor r10d, r10d
    xor r8d, r8d
    xor r9d, r9d
    syscall
    cmp rax, -4
    je .Lw11_us_again
    cmp rax, [r12 + 8]
    jne .Lw11_us_fail2
    mov rax, 1
    jmp .Lw11_us_ret
.Lw11_us_fail2:
    xor eax, eax
.Lw11_us_ret:
    pop r12
    pop rbx
    ret
.Lw11_us_fail:
    xor eax, eax
    ret

# udp_send_to: rdi = fd, rsi = &String host, rdx = port,
# rcx = &String data -> Bool.
    .globl yev_rt_udp_send_to
yev_rt_udp_send_to:
    cmp rdi, 0
    jl .Lw11_ust_fail
    cmp rdx, 0
    jl .Lw11_ust_fail
    cmp rdx, 65535
    jg .Lw11_ust_fail
    push rbx
    push r12
    push r13
    sub rsp, 24
    mov rbx, rdi
    mov r12, rcx
    mov r13, rdx
    mov rdi, rsi
    call yev_w11_parse_ipv4
    cmp rax, -1
    je .Lw11_ust_fail2
    mov rdi, rsp
    mov rsi, rax
    mov rdx, r13
    call yev_w11_sockaddr
.Lw11_ust_again:
    mov rax, 44
    mov rdi, rbx
    mov rsi, [r12]
    mov rdx, [r12 + 8]
    xor r10d, r10d
    mov r8, rsp
    mov r9, 16
    syscall
    cmp rax, -4
    je .Lw11_ust_again
    cmp rax, [r12 + 8]
    jne .Lw11_ust_fail2
    mov rax, 1
    jmp .Lw11_ust_ret
.Lw11_ust_fail2:
    xor eax, eax
.Lw11_ust_ret:
    add rsp, 24
    pop r13
    pop r12
    pop rbx
    ret
.Lw11_ust_fail:
    xor eax, eax
    ret

# udp_recv / udp_recv_from: rdi = fd -> String, one whole
# datagram (up to the 65507-byte IPv4 maximum, binary-safe,
# embedded NUL preserved). "" on error or timeout; a
# zero-length datagram also reads as "" but still records the
# peer. Both record the sender for udp_peer_host/port.
    .globl yev_rt_udp_recv
yev_rt_udp_recv:
    jmp yev_w11_udp_recv_common
    .globl yev_rt_udp_recv_from
yev_rt_udp_recv_from:
    jmp yev_w11_udp_recv_common
yev_w11_udp_recv_common:
    cmp rdi, 0
    jl yev_w11_empty_string
    push rbx
    push r12
    push r13
    push r14
    sub rsp, 56
    mov rbx, rdi
    mov edi, 65536
    call yev_rt_alloc_zero
    mov r12, rax
.Lw11_ur_again:
    mov qword ptr [rsp + 16], 16
    mov rax, 45
    mov rdi, rbx
    mov rsi, r12
    mov rdx, 65536
    xor r10d, r10d
    mov r8, rsp
    lea r9, [rsp + 16]
    syscall
    cmp rax, -4
    je .Lw11_ur_again
    test rax, rax
    js .Lw11_ur_err
    mov r13, rax
    mov rdi, rbx
    mov rsi, rsp
    call yev_w11_peer_record
    mov rdi, r12
    mov rsi, r13
    call yev_rt_string_from
    mov r14, rax
    mov rdi, r12
    call yev_rt_free
    mov rax, r14
    jmp .Lw11_ur_ret
.Lw11_ur_err:
    mov rdi, r12
    call yev_rt_free
    call yev_w11_empty_string
.Lw11_ur_ret:
    add rsp, 56
    pop r14
    pop r13
    pop r12
    pop rbx
    ret

    .globl yev_rt_udp_peer_host
yev_rt_udp_peer_host:
    call yev_w11_peer_lookup
    cmp rax, -1
    je yev_w11_empty_string
    mov rdi, rax
    jmp yev_w11_format_ipv4

    .globl yev_rt_udp_peer_port
yev_rt_udp_peer_port:
    call yev_w11_peer_lookup
    mov rax, rdx
    ret

    .globl yev_rt_udp_local_port
yev_rt_udp_local_port:
    cmp rdi, 0
    jl .Lw11_ulp_fail
    sub rsp, 32
    mov qword ptr [rsp + 16], 16
    mov rax, 51
    mov rsi, rsp
    lea rdx, [rsp + 16]
    syscall
    test rax, rax
    jnz .Lw11_ulp_fail2
    movzx eax, byte ptr [rsp]
    cmp rax, 2
    jne .Lw11_ulp_fail2
    movzx eax, byte ptr [rsp + 1]
    test rax, rax
    jnz .Lw11_ulp_fail2
    movzx eax, byte ptr [rsp + 2]
    shl rax, 8
    movzx ecx, byte ptr [rsp + 3]
    or rax, rcx
    add rsp, 32
    ret
.Lw11_ulp_fail2:
    add rsp, 32
.Lw11_ulp_fail:
    mov rax, -1
    ret

    .globl yev_rt_udp_close
yev_rt_udp_close:
    cmp rdi, 0
    jl .Lw11_ucl_fail
    push rbx
    mov rbx, rdi
    mov rax, rdi
    and rax, 4095
    shl rax, 4
    lea rcx, [rip + yev_w11_udp_peers]
    add rax, rcx
    lea rcx, [rbx + 1]
    cmp [rax], rcx
    jne .Lw11_ucl_close
    mov qword ptr [rax], 0
.Lw11_ucl_close:
    mov rax, 3
    mov rdi, rbx
    syscall
    test rax, rax
    jnz .Lw11_ucl_fail2
    mov rax, 1
    jmp .Lw11_ucl_ret
.Lw11_ucl_fail2:
    xor eax, eax
.Lw11_ucl_ret:
    pop rbx
    ret
.Lw11_ucl_fail:
    xor eax, eax
    ret

# rename_file: rdi = &String old, rsi = &String new -> Bool.
# rename(2): atomic replace within one filesystem; a
# cross-filesystem rename fails (EXDEV) instead of copying.
    .globl yev_rt_rename_file
yev_rt_rename_file:
    mov rax, 82
    mov rdi, [rdi]
    mov rsi, [rsi]
    syscall
    test rax, rax
    jnz .Lw11_rn_fail
    mov rax, 1
    ret
.Lw11_rn_fail:
    xor eax, eax
    ret

# fsync_path: rdi = &String path, rsi = open flags,
# rdx = 1 to reject directories -> Bool. fsync + close must
# both succeed.
yev_w11_fsync_path:
    push rbx
    push r12
    push r13
    sub rsp, 160
    mov r12, rdx
    mov rax, 2
    mov rdi, [rdi]
    xor edx, edx
    syscall
    test rax, rax
    js .Lw11_fs_fail
    mov rbx, rax
    test r12, r12
    jz .Lw11_fs_sync
    mov rax, 5
    mov rdi, rbx
    mov rsi, rsp
    syscall
    test rax, rax
    js .Lw11_fs_close_fail
    mov eax, [rsp + 24]
    and eax, 61440
    cmp eax, 16384
    je .Lw11_fs_close_fail
.Lw11_fs_sync:
    mov rax, 74
    mov rdi, rbx
    syscall
    cmp rax, -4
    je .Lw11_fs_sync
    mov r13, rax
    mov rax, 3
    mov rdi, rbx
    syscall
    test r13, r13
    jnz .Lw11_fs_fail
    test rax, rax
    jnz .Lw11_fs_fail
    mov rax, 1
    jmp .Lw11_fs_ret
.Lw11_fs_close_fail:
    mov rax, 3
    mov rdi, rbx
    syscall
.Lw11_fs_fail:
    xor eax, eax
.Lw11_fs_ret:
    add rsp, 160
    pop r13
    pop r12
    pop rbx
    ret

    .globl yev_rt_fsync_file
yev_rt_fsync_file:
    xor esi, esi
    mov rdx, 1
    jmp yev_w11_fsync_path
    .globl yev_rt_fsync_dir
yev_rt_fsync_dir:
    mov rsi, 65536
    xor edx, edx
    jmp yev_w11_fsync_path

# file_try_lock: rdi = &String path -> handle (fd) or -1.
# Opens (creating if needed) and takes an exclusive
# non-blocking flock; -1 when another open file description
# holds it or the path cannot be opened. The lock is held
# until file_unlock or process exit. Directories are refused.
    .globl yev_rt_file_try_lock
yev_rt_file_try_lock:
    push rbx
    push r12
    sub rsp, 160
    mov r12, rdi
    mov rax, 2
    mov rdi, [r12]
    mov rsi, 66
    mov rdx, 420
    syscall
    test rax, rax
    jns .Lw11_lk_have
    # A read-only existing lock file can still be flocked
    # through a read-only descriptor.
    mov rax, 2
    mov rdi, [r12]
    xor esi, esi
    xor edx, edx
    syscall
    test rax, rax
    js .Lw11_lk_fail
.Lw11_lk_have:
    mov rbx, rax
    mov rax, 5
    mov rdi, rbx
    mov rsi, rsp
    syscall
    test rax, rax
    js .Lw11_lk_close_fail
    mov eax, [rsp + 24]
    and eax, 61440
    cmp eax, 16384
    je .Lw11_lk_close_fail
    mov rax, 73
    mov rdi, rbx
    mov rsi, 6
    syscall
    test rax, rax
    jnz .Lw11_lk_close_fail
    mov rax, rbx
    jmp .Lw11_lk_ret
.Lw11_lk_close_fail:
    mov rax, 3
    mov rdi, rbx
    syscall
.Lw11_lk_fail:
    mov rax, -1
.Lw11_lk_ret:
    add rsp, 160
    pop r12
    pop rbx
    ret

# file_unlock: rdi = handle from file_try_lock -> Bool.
# Releases the flock and closes the handle.
    .globl yev_rt_file_unlock
yev_rt_file_unlock:
    cmp rdi, 0
    jl .Lw11_ul_fail
    push rbx
    push r12
    mov rbx, rdi
    mov rax, 73
    mov rsi, 8
    syscall
    mov r12, rax
    mov rax, 3
    mov rdi, rbx
    syscall
    test r12, r12
    jnz .Lw11_ul_fail2
    test rax, rax
    jnz .Lw11_ul_fail2
    mov rax, 1
    jmp .Lw11_ul_ret
.Lw11_ul_fail2:
    xor eax, eax
.Lw11_ul_ret:
    pop r12
    pop rbx
    ret
.Lw11_ul_fail:
    xor eax, eax
    ret

    .section .rodata
.Lw11_empty: .asciz ""
    .section .bss
yev_w11_udp_peers: .zero 65536
    .text
