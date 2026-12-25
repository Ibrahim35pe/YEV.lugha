# YEV runtime (yev_rt_*) — AArch64 Android/Linux, bionic/glibc libc.
# String/List layout per ABI 0: { ptr, len, cap }, 8-byte elements.
    .text

yev_rt_die:
    stp x29, x30, [sp, -16]!
    mov x29, sp
    mov x2, x0
    adrp x1, .Lfmt_die
    add x1, x1, :lo12:.Lfmt_die
    adrp x0, :got:stderr
    ldr x0, [x0, :got_lo12:stderr]
    ldr x0, [x0]
    bl fprintf
    mov x0, 101
    bl exit

    .globl yev_rt_alloc_zero
yev_rt_alloc_zero:
    stp x29, x30, [sp, -16]!
    mov x29, sp
    mov x1, x0
    mov x0, 1
    bl calloc
    cbz x0, .Loom
    ldp x29, x30, [sp], 16
    ret
.Loom:
    adrp x0, .Lmsg_oom
    add x0, x0, :lo12:.Lmsg_oom
    bl yev_rt_die

    .globl yev_rt_string_from
yev_rt_string_from:
    stp x29, x30, [sp, -32]!
    mov x29, sp
    str x19, [sp, 16]
    str x20, [sp, 24]
    mov x19, x0
    mov x20, x1
    mov x0, 24
    bl yev_rt_alloc_zero
    str x0, [sp, 8]
    add x0, x20, 1
    bl malloc
    cbz x0, .Loom
    ldr x2, [sp, 8]
    str x0, [x2]
    str x20, [x2, 8]
    str x20, [x2, 16]
    mov x1, x19
    mov x2, x20
    bl memcpy
    ldr x0, [sp, 8]
    ldr x1, [x0]
    strb wzr, [x1, x20]
    ldr x19, [sp, 16]
    ldr x20, [sp, 24]
    ldp x29, x30, [sp], 32
    ret

    .globl yev_rt_string_concat
yev_rt_string_concat:
    stp x29, x30, [sp, -48]!
    mov x29, sp
    str x19, [sp, 16]
    str x20, [sp, 24]
    str x21, [sp, 32]
    str x22, [sp, 40]
    mov x19, x0
    mov x20, x1
    mov x0, 24
    bl yev_rt_alloc_zero
    mov x21, x0
    ldr x22, [x19, 8]
    ldr x0, [x20, 8]
    add x22, x22, x0
    add x0, x22, 1
    bl malloc
    cbz x0, .Loom
    str x0, [x21]
    str x22, [x21, 8]
    str x22, [x21, 16]
    ldr x1, [x19]
    ldr x2, [x19, 8]
    bl memcpy
    ldr x0, [x21]
    ldr x1, [x19, 8]
    add x0, x0, x1
    ldr x1, [x20]
    ldr x2, [x20, 8]
    bl memcpy
    ldr x0, [x21]
    strb wzr, [x0, x22]
    mov x0, x21
    ldr x19, [sp, 16]
    ldr x20, [sp, 24]
    ldr x21, [sp, 32]
    ldr x22, [sp, 40]
    ldp x29, x30, [sp], 48
    ret

    .globl yev_rt_string_eq
yev_rt_string_eq:
    stp x29, x30, [sp, -16]!
    mov x29, sp
    ldr x2, [x0, 8]
    ldr x3, [x1, 8]
    cmp x2, x3
    b.ne .Leq_no
    ldr x0, [x0]
    ldr x1, [x1]
    bl memcmp
    cmp x0, 0
    cset x0, eq
    ldp x29, x30, [sp], 16
    ret
.Leq_no:
    mov x0, 0
    ldp x29, x30, [sp], 16
    ret

    .globl yev_rt_string_cmp
yev_rt_string_cmp:
    ldr x2, [x0, 8]
    ldr x3, [x1, 8]
    ldr x0, [x0]
    ldr x1, [x1]
    mov x4, 0
.La64_scmp_loop:
    cmp x4, x2
    b.hs .La64_scmp_len
    cmp x4, x3
    b.hs .La64_scmp_len
    ldrb w5, [x0, x4]
    ldrb w6, [x1, x4]
    cmp w5, w6
    b.lo .La64_scmp_neg
    b.hi .La64_scmp_pos
    add x4, x4, 1
    b .La64_scmp_loop
.La64_scmp_len:
    cmp x2, x3
    b.lo .La64_scmp_neg
    b.hi .La64_scmp_pos
    mov x0, 0
    ret
.La64_scmp_neg:
    mov x0, -1
    ret
.La64_scmp_pos:
    mov x0, 1
    ret

    .globl yev_rt_string_len
yev_rt_string_len:
    ldr x0, [x0, 8]
    ret

    .globl yev_rt_list_new
yev_rt_list_new:
    mov x0, 24
    b yev_rt_alloc_zero

    .globl yev_rt_list_push
yev_rt_list_push:
    stp x29, x30, [sp, -32]!
    mov x29, sp
    str x19, [sp, 16]
    str x20, [sp, 24]
    mov x19, x0
    mov x20, x1
    ldr x0, [x19, 8]
    ldr x1, [x19, 16]
    cmp x0, x1
    b.lo .Lpush_store
    cbz x1, .Lpush_init
    lsl x1, x1, 1
    b .Lpush_grow
.Lpush_init:
    mov x1, 4
.Lpush_grow:
    str x1, [x19, 16]
    ldr x0, [x19]
    lsl x1, x1, 3
    bl realloc
    cbz x0, .Loom
    str x0, [x19]
.Lpush_store:
    ldr x0, [x19]
    ldr x1, [x19, 8]
    str x20, [x0, x1, lsl 3]
    add x1, x1, 1
    str x1, [x19, 8]
    mov x0, 0
    ldr x19, [sp, 16]
    ldr x20, [sp, 24]
    ldp x29, x30, [sp], 32
    ret

    .globl yev_rt_list_len
yev_rt_list_len:
    ldr x0, [x0, 8]
    ret

yev_rt_list_bounds:
    cmp x1, 0
    b.lt .Loob
    ldr x2, [x0, 8]
    cmp x1, x2
    b.ge .Loob
    ret
.Loob:
    stp x29, x30, [sp, -16]!
    adrp x0, .Lmsg_oob
    add x0, x0, :lo12:.Lmsg_oob
    bl yev_rt_die

    .globl yev_rt_list_get
yev_rt_list_get:
    stp x29, x30, [sp, -16]!
    mov x29, sp
    bl yev_rt_list_bounds
    ldr x0, [x0]
    ldr x0, [x0, x1, lsl 3]
    ldp x29, x30, [sp], 16
    ret

    .globl yev_rt_list_set
yev_rt_list_set:
    stp x29, x30, [sp, -16]!
    mov x29, sp
    bl yev_rt_list_bounds
    ldr x0, [x0]
    str x2, [x0, x1, lsl 3]
    mov x0, 0
    ldp x29, x30, [sp], 16
    ret

    .globl yev_rt_list_elem_ptr
yev_rt_list_elem_ptr:
    stp x29, x30, [sp, -16]!
    mov x29, sp
    bl yev_rt_list_bounds
    ldr x0, [x0]
    add x0, x0, x1, lsl 3
    ldp x29, x30, [sp], 16
    ret

    .globl yev_rt_print_int
yev_rt_print_int:
    stp x29, x30, [sp, -16]!
    mov x29, sp
    cbz x1, .Lpi_nonl
    adrp x1, .Lfmt_int_nl
    add x1, x1, :lo12:.Lfmt_int_nl
    b .Lpi_go
.Lpi_nonl:
    adrp x1, .Lfmt_int
    add x1, x1, :lo12:.Lfmt_int
.Lpi_go:
    mov x2, x0
    adrp x0, :got:stdout
    ldr x0, [x0, :got_lo12:stdout]
    ldr x0, [x0]
    bl fprintf
    ldp x29, x30, [sp], 16
    ret

    .globl yev_rt_print_uint
yev_rt_print_uint:
    stp x29, x30, [sp, -16]!
    mov x29, sp
    cbz x1, .Lpui_nonl
    adrp x1, .Lfmt_uint_nl
    add x1, x1, :lo12:.Lfmt_uint_nl
    b .Lpui_go
.Lpui_nonl:
    adrp x1, .Lfmt_uint
    add x1, x1, :lo12:.Lfmt_uint
.Lpui_go:
    mov x2, x0
    adrp x0, :got:stdout
    ldr x0, [x0, :got_lo12:stdout]
    ldr x0, [x0]
    bl fprintf
    ldp x29, x30, [sp], 16
    ret

    .globl yev_rt_print_float
yev_rt_print_float:
    stp x29, x30, [sp, -32]!
    mov x29, sp
    str x19, [sp, 16]
    mov x19, x0
    bl yev_rt_float_to_string
    mov x1, x19
    bl yev_rt_print_string
    ldr x19, [sp, 16]
    ldp x29, x30, [sp], 32
    ret

    .globl yev_rt_fmod
yev_rt_fmod:
    fdiv d2, d0, d1
    frintz d2, d2
    fmul d2, d2, d1
    fsub d0, d0, d2
    ret

    .globl yev_rt_print_bool
yev_rt_print_bool:
    stp x29, x30, [sp, -32]!
    mov x29, sp
    str x19, [sp, 16]
    mov x19, x1
    cbz x0, .Lpb_false
    adrp x0, .Lstr_true
    add x0, x0, :lo12:.Lstr_true
    b .Lpb_go
.Lpb_false:
    adrp x0, .Lstr_false
    add x0, x0, :lo12:.Lstr_false
.Lpb_go:
    bl printf
    cbz x19, .Lpb_done
    mov x0, 10
    bl putchar
.Lpb_done:
    ldr x19, [sp, 16]
    ldp x29, x30, [sp], 32
    ret

    .globl yev_rt_print_string
yev_rt_print_string:
    stp x29, x30, [sp, -32]!
    mov x29, sp
    str x19, [sp, 16]
    mov x19, x1
    ldr x2, [x0, 8]
    ldr x0, [x0]
    mov x1, 1
    adrp x3, :got:stdout
    ldr x3, [x3, :got_lo12:stdout]
    ldr x3, [x3]
    bl fwrite
    cbz x19, .Lps_done
    mov x0, 10
    bl putchar
.Lps_done:
    ldr x19, [sp, 16]
    ldp x29, x30, [sp], 32
    ret

    .globl yev_rt_panic
yev_rt_panic:
    stp x29, x30, [sp, -16]!
    mov x29, sp
    ldr x2, [x0, 8]
    ldr x3, [x0]
    adrp x1, .Lfmt_panic
    add x1, x1, :lo12:.Lfmt_panic
    adrp x0, :got:stderr
    ldr x0, [x0, :got_lo12:stderr]
    ldr x0, [x0]
    bl fprintf
    mov x0, 101
    bl exit

    .globl yev_rt_overflow
yev_rt_overflow:
    adrp x0, .Lmsg_overflow
    add x0, x0, :lo12:.Lmsg_overflow
    b yev_rt_die
    .globl yev_rt_div_zero
yev_rt_div_zero:
    adrp x0, .Lmsg_div_zero
    add x0, x0, :lo12:.Lmsg_div_zero
    b yev_rt_die
    .globl yev_rt_shift_overflow
yev_rt_shift_overflow:
    adrp x0, .Lmsg_shift
    add x0, x0, :lo12:.Lmsg_shift
    b yev_rt_die
    .globl yev_rt_conversion_overflow
yev_rt_conversion_overflow:
    adrp x0, .Lmsg_conversion
    add x0, x0, :lo12:.Lmsg_conversion
    b yev_rt_die

    .globl yev_rt_drop_string
yev_rt_drop_string:
    stp x29, x30, [sp, -32]!
    mov x29, sp
    str x19, [sp, 16]
    cbz x0, .Lds_done
    mov x19, x0
    ldr x0, [x19]
    bl free
    mov x0, x19
    bl free
.Lds_done:
    ldr x19, [sp, 16]
    ldp x29, x30, [sp], 32
    ret

    .globl yev_rt_drop_list
yev_rt_drop_list:
    b yev_rt_drop_string

    .globl yev_rt_drop_box
yev_rt_drop_box:
    b free

# ---- M5 additions ----
    .globl yev_rt_exit
yev_rt_exit:
    b exit
    .globl yev_rt_arg_count
yev_rt_arg_count:
    mov x0, 0
    ret
    .globl yev_rt_arg
yev_rt_arg:
    adrp x0, .Lstr_empty
    add x0, x0, :lo12:.Lstr_empty
    mov x1, 0
    b yev_rt_string_from
    .globl yev_rt_string_byte_at
yev_rt_string_byte_at:
    cmp x1, 0
    b.lt .Loob
    ldr x2, [x0, 8]
    cmp x1, x2
    b.ge .Loob
    ldr x0, [x0]
    ldrb w0, [x0, x1]
    ret
    .globl yev_rt_string_slice
yev_rt_string_slice:
    cmp x1, 0
    b.lt .Loob
    cmp x2, x1
    b.lt .Loob
    ldr x3, [x0, 8]
    cmp x2, x3
    b.gt .Loob
    ldr x0, [x0]
    add x0, x0, x1
    sub x1, x2, x1
    b yev_rt_string_from
    .globl yev_rt_eprint_string
yev_rt_eprint_string:
    stp x29, x30, [sp, -32]!
    mov x29, sp
    str x19, [sp, 16]
    mov x19, x1
    ldr x2, [x0, 8]
    ldr x0, [x0]
    mov x1, 1
    adrp x3, :got:stderr
    ldr x3, [x3, :got_lo12:stderr]
    ldr x3, [x3]
    bl fwrite
    cbz x19, .Lpes_done
    mov x0, 10
    adrp x1, :got:stderr
    ldr x1, [x1, :got_lo12:stderr]
    ldr x1, [x1]
    bl fputc
.Lpes_done:
    ldr x19, [sp, 16]
    ldp x29, x30, [sp], 32
    ret
    .globl yev_rt_eprint_int
yev_rt_eprint_int:
    stp x29, x30, [sp, -16]!
    mov x29, sp
    cbz x1, .Lpei_nonl
    adrp x1, .Lfmt_int_nl
    add x1, x1, :lo12:.Lfmt_int_nl
    b .Lpei_go
.Lpei_nonl:
    adrp x1, .Lfmt_int
    add x1, x1, :lo12:.Lfmt_int
.Lpei_go:
    mov x2, x0
    adrp x0, :got:stderr
    ldr x0, [x0, :got_lo12:stderr]
    ldr x0, [x0]
    bl fprintf
    ldp x29, x30, [sp], 16
    ret
    .globl yev_rt_eprint_uint
yev_rt_eprint_uint:
    stp x29, x30, [sp, -16]!
    mov x29, sp
    cbz x1, .Lpeui_nonl
    adrp x1, .Lfmt_uint_nl
    add x1, x1, :lo12:.Lfmt_uint_nl
    b .Lpeui_go
.Lpeui_nonl:
    adrp x1, .Lfmt_uint
    add x1, x1, :lo12:.Lfmt_uint
.Lpeui_go:
    mov x2, x0
    adrp x0, :got:stderr
    ldr x0, [x0, :got_lo12:stderr]
    ldr x0, [x0]
    bl fprintf
    ldp x29, x30, [sp], 16
    ret

    .globl yev_rt_eprint_bool
yev_rt_eprint_bool:
    stp x29, x30, [sp, -32]!
    mov x29, sp
    str x19, [sp, 16]
    mov x19, x1
    cbz x0, .Lpeb_false
    adrp x0, .Lstr_true
    add x0, x0, :lo12:.Lstr_true
    b .Lpeb_go
.Lpeb_false:
    adrp x0, .Lstr_false
    add x0, x0, :lo12:.Lstr_false
.Lpeb_go:
    adrp x1, :got:stderr
    ldr x1, [x1, :got_lo12:stderr]
    ldr x1, [x1]
    bl fputs
    cbz x19, .Lpeb_done
    mov x0, 10
    adrp x1, :got:stderr
    ldr x1, [x1, :got_lo12:stderr]
    ldr x1, [x1]
    bl fputc
.Lpeb_done:
    ldr x19, [sp, 16]
    ldp x29, x30, [sp], 32
    ret
    .globl yev_rt_eprint_float
yev_rt_eprint_float:
    stp x29, x30, [sp, -32]!
    mov x29, sp
    str x19, [sp, 16]
    mov x19, x0
    bl yev_rt_float_to_string
    mov x1, x19
    bl yev_rt_eprint_string
    ldr x19, [sp, 16]
    ldp x29, x30, [sp], 32
    ret
    .globl yev_rt_read_file
yev_rt_read_file:
    stp x29, x30, [sp, -64]!
    mov x29, sp
    str x19, [sp, 16]
    str x20, [sp, 24]
    str x21, [sp, 32]
    str x22, [sp, 40]
    ldr x0, [x0]
    adrp x1, .Lmode_rb
    add x1, x1, :lo12:.Lmode_rb
    bl fopen
    cbz x0, .Lrf_err
    mov x19, x0
    mov x0, 4096
    bl malloc
    cbz x0, .Loom
    mov x20, x0
    mov x21, 0
    mov x22, 4096
.Lrf_loop:
    cmp x21, x22
    b.lo .Lrf_read
    mov x0, x20
    lsl x1, x22, 1
    bl realloc
    cbz x0, .Loom
    mov x20, x0
    lsl x22, x22, 1
.Lrf_read:
    add x0, x20, x21
    mov x1, 1
    sub x2, x22, x21
    mov x3, x19
    bl fread
    cbz x0, .Lrf_eof
    add x21, x21, x0
    b .Lrf_loop
.Lrf_eof:
    mov x0, x19
    bl ferror
    cbnz w0, .Lrf_close_err
    mov x0, x19
    bl fclose
    mov x0, 24
    bl yev_rt_alloc_zero
    str x20, [x0]
    str x21, [x0, 8]
    str x22, [x0, 16]
    strb wzr, [x20, x21]
    mov x19, x0
    mov x0, 16
    bl yev_rt_alloc_zero
    str xzr, [x0]
    str x19, [x0, 8]
    b .Lrf_ret
.Lrf_close_err:
    mov x0, x19
    bl fclose
.Lrf_err:
    adrp x0, .Lmsg_cannot_read
    add x0, x0, :lo12:.Lmsg_cannot_read
    mov x1, 16
    bl yev_rt_string_from
    mov x19, x0
    mov x0, 16
    bl yev_rt_alloc_zero
    mov x1, 1
    str x1, [x0]
    str x19, [x0, 8]
.Lrf_ret:
    ldr x19, [sp, 16]
    ldr x20, [sp, 24]
    ldr x21, [sp, 32]
    ldr x22, [sp, 40]
    ldp x29, x30, [sp], 64
    ret
    .globl yev_rt_write_file
yev_rt_write_file:
    stp x29, x30, [sp, -48]!
    mov x29, sp
    str x19, [sp, 16]
    str x20, [sp, 24]
    mov x19, x1
    ldr x0, [x0]
    adrp x1, .Lmode_wb
    add x1, x1, :lo12:.Lmode_wb
    bl fopen
    cbz x0, .Lwf_fail
    str x0, [sp, 32]
    ldr x0, [x19]
    mov x1, 1
    ldr x2, [x19, 8]
    ldr x3, [sp, 32]
    bl fwrite
    ldr x2, [x19, 8]
    cmp x0, x2
    cset x20, eq
    ldr x0, [sp, 32]
    bl fclose
    cmp w0, 0
    b.eq .Lwf_close_ok
    mov x20, 0
.Lwf_close_ok:
    mov x0, x20
    b .Lwf_ret
.Lwf_fail:
    mov x0, 0
.Lwf_ret:
    ldr x19, [sp, 16]
    ldr x20, [sp, 24]
    ldp x29, x30, [sp], 48
    ret

    .section .rodata
.Lfmt_die:      .asciz "yev: %s\n"
.Lfmt_panic:    .asciz "yev panic: %.*s\n"
.Lfmt_int:      .asciz "%lld"
.Lfmt_int_nl:   .asciz "%lld\n"
.Lfmt_uint:     .asciz "%llu"
.Lfmt_uint_nl:  .asciz "%llu\n"
.Lfmt_float:    .asciz "%g"
.Lfmt_float_nl: .asciz "%g\n"
.Lstr_true:     .asciz "true"
.Lstr_false:    .asciz "false"
.Lstr_empty:    .asciz ""
.Lmode_rb:      .asciz "rb"
.Lmode_wb:      .asciz "wb"
.Lmsg_oom:      .asciz "out of memory"
.Lmsg_oob:      .asciz "list index out of bounds"
.Lmsg_overflow: .asciz "integer overflow"
.Lmsg_div_zero: .asciz "division by zero"
.Lmsg_cannot_read: .asciz "cannot read file"
.Lmsg_shift:    .asciz "shift amount out of range"
.Lmsg_conversion: .asciz "conversion overflow"
.La64_str_localhost: .asciz "localhost"


    .text
# ---- to_string conversions ----
    .globl yev_rt_string_clone
yev_rt_string_clone:
    ldr x1, [x0, 8]
    ldr x0, [x0]
    b yev_rt_string_from

    .globl yev_rt_bool_to_string
yev_rt_bool_to_string:
    cmp x0, 0
    b.eq .La64_false
    adrp x0, .Lstr_true
    add x0, x0, :lo12:.Lstr_true
    mov x1, 4
    b yev_rt_string_from
.La64_false:
    adrp x0, .Lstr_false
    add x0, x0, :lo12:.Lstr_false
    mov x1, 5
    b yev_rt_string_from

    .globl yev_rt_int_to_string
yev_rt_int_to_string:
    stp x29, x30, [sp, -48]!
    mov x29, sp
    mov x2, x0
    add x0, sp, 16
    mov x1, 32
    adrp x3, .Lfmt_int
    add x3, x3, :lo12:.Lfmt_int
    mov x4, x2
    mov x2, x3
    mov x3, x4
    bl snprintf
    add x0, sp, 16
    bl strlen
    mov x1, x0
    add x0, sp, 16
    bl yev_rt_string_from
    ldp x29, x30, [sp], 48
    ret

    .globl yev_rt_uint_to_string
yev_rt_uint_to_string:
    stp x29, x30, [sp, -48]!
    mov x29, sp
    mov x2, x0
    add x0, sp, 16
    mov x1, 32
    adrp x3, .Lfmt_uint
    add x3, x3, :lo12:.Lfmt_uint
    mov x4, x2
    mov x2, x3
    mov x3, x4
    bl snprintf
    add x0, sp, 16
    bl strlen
    mov x1, x0
    add x0, sp, 16
    bl yev_rt_string_from
    ldp x29, x30, [sp], 48
    ret

    .globl yev_rt_float_to_string
yev_rt_float_to_string:
    stp x29, x30, [sp, -160]!
    mov x29, sp
    str x19, [sp, 144]
    str x20, [sp, 152]
    fmov x19, d0
    // NaN?
    fcmp d0, d0
    b.vs .La64_ft_nan
    // inf? exponent all ones, mantissa zero (NaN already handled)
    mov x1, 0x7ff0000000000000
    and x2, x19, x1
    cmp x2, x1
    b.eq .La64_ft_inf
    fabs d1, d0
    ldr x1, =0x4341c37937e08000
    fmov d2, x1
    fcmp d1, d2
    b.hs .La64_ft_sci
    fcmp d1, 0.0
    b.eq .La64_ft_plain
    ldr x1, =0x3f1a36e2eb1c432d
    fmov d2, x1
    fcmp d1, d2
    b.lo .La64_ft_sci
.La64_ft_plain:
    add x0, sp, 16
    mov x1, 64
    adrp x2, .La64_fmt_float6
    add x2, x2, :lo12:.La64_fmt_float6
    bl snprintf
    add x0, sp, 16
    bl strlen
    mov x2, x0
    // trim trailing zeros, then a trailing dot
.La64_ft_trim:
    cmp x2, 0
    b.le .La64_ft_make
    add x1, sp, 16
    sub x3, x2, 1
    ldrb w4, [x1, x3]
    cmp w4, 48
    b.ne .La64_ft_dot
    sub x2, x2, 1
    b .La64_ft_trim
.La64_ft_dot:
    cmp w4, 46
    b.ne .La64_ft_make
    sub x2, x2, 1
.La64_ft_make:
    cmp x2, 0
    b.gt .La64_ft_len_ok
    mov x2, 1
.La64_ft_len_ok:
    // "-0" keeps its sign; plain "0" from a tiny negative keeps '-'
    mov x1, x2
    add x0, sp, 16
    bl yev_rt_string_from
    b .La64_ft_ret
.La64_ft_sci:
    add x0, sp, 16
    mov x1, 64
    adrp x2, .La64_fmt_float_e
    add x2, x2, :lo12:.La64_fmt_float_e
    bl snprintf
    // find 'e' -> x20 = index
    add x19, sp, 16
    mov x20, 0
.La64_ft_find_e:
    ldrb w1, [x19, x20]
    cmp w1, 101
    b.eq .La64_ft_trim_mant
    add x20, x20, 1
    b .La64_ft_find_e
.La64_ft_trim_mant:
    // trim mantissa zeros/dot before e; x2 = mantissa length
    mov x2, x20
.La64_ft_tm_loop:
    sub x3, x2, 1
    ldrb w4, [x19, x3]
    cmp w4, 48
    b.ne .La64_ft_tm_dot
    sub x2, x2, 1
    b .La64_ft_tm_loop
.La64_ft_tm_dot:
    cmp w4, 46
    b.ne .La64_ft_copy_mant
    sub x2, x2, 1
.La64_ft_copy_mant:
    add x0, sp, 80
    mov x1, x19
    bl memcpy
    add x0, sp, 80
    add x0, x0, x2
    mov w1, 101
    strb w1, [x0], 1
    // exponent: sign at e+1, digits after; strip '+' and leading zeros
    add x3, x20, 1
    ldrb w4, [x19, x3]
    cmp w4, 45
    b.ne .La64_ft_exp_digits
    strb w4, [x0], 1
.La64_ft_exp_digits:
    add x3, x3, 1
    // skip leading zeros but keep the last digit
.La64_ft_exp_skip:
    ldrb w4, [x19, x3]
    cmp w4, 48
    b.ne .La64_ft_exp_copy
    add x5, x3, 1
    ldrb w6, [x19, x5]
    cbz w6, .La64_ft_exp_copy
    mov x3, x5
    b .La64_ft_exp_skip
.La64_ft_exp_copy:
    ldrb w4, [x19, x3]
    cbz w4, .La64_ft_sci_make
    strb w4, [x0], 1
    add x3, x3, 1
    b .La64_ft_exp_copy
.La64_ft_sci_make:
    strb wzr, [x0]
    add x0, sp, 80
    bl strlen
    mov x1, x0
    add x0, sp, 80
    bl yev_rt_string_from
    b .La64_ft_ret
.La64_ft_nan:
    adrp x0, .La64_str_nan
    add x0, x0, :lo12:.La64_str_nan
    mov x1, 3
    bl yev_rt_string_from
    b .La64_ft_ret
.La64_ft_inf:
    cmp x19, 0
    b.lt .La64_ft_neg_inf
    adrp x0, .La64_str_inf
    add x0, x0, :lo12:.La64_str_inf
    mov x1, 3
    bl yev_rt_string_from
    b .La64_ft_ret
.La64_ft_neg_inf:
    adrp x0, .La64_str_neg_inf
    add x0, x0, :lo12:.La64_str_neg_inf
    mov x1, 4
    bl yev_rt_string_from
.La64_ft_ret:
    ldr x19, [sp, 144]
    ldr x20, [sp, 152]
    ldp x29, x30, [sp], 160
    ret

# ---- platform builtins ----
    .globl yev_rt_input
yev_rt_input:
    stp x29, x30, [sp, -32]!
    mov x29, sp
    str x19, [sp, 16]
    mov x0, 4097
    bl malloc
    mov x19, x0
    adrp x2, :got:stdin
    ldr x2, [x2, :got_lo12:stdin]
    ldr x2, [x2]
    mov x1, 4097
    bl fgets
    cbz x0, .La64_in_empty
    mov x0, x19
    bl strlen
    mov x2, x0
.La64_in_strip:
    cmp x2, 0
    b.le .La64_in_make
    sub x3, x2, 1
    ldrb w4, [x19, x3]
    cmp w4, 10
    b.eq .La64_in_dec
    cmp w4, 13
    b.ne .La64_in_make
.La64_in_dec:
    sub x2, x2, 1
    b .La64_in_strip
.La64_in_make:
    mov x0, x19
    mov x1, x2
    bl yev_rt_string_from
    b .La64_in_ret
.La64_in_empty:
    adrp x0, .Lstr_empty
    add x0, x0, :lo12:.Lstr_empty
    mov x1, 0
    bl yev_rt_string_from
.La64_in_ret:
    str x0, [sp, 24]
    mov x0, x19
    bl free
    ldr x0, [sp, 24]
    ldr x19, [sp, 16]
    ldp x29, x30, [sp], 32
    ret

    .globl yev_rt_env
yev_rt_env:
    stp x29, x30, [sp, -32]!
    mov x29, sp
    str x19, [sp, 16]
    ldr x0, [x0]
    bl getenv
    cbz x0, .La64_env_none
    mov x19, x0
    bl strlen
    mov x1, x0
    mov x0, x19
    bl yev_rt_string_from
    mov x19, x0
    mov x0, 16
    bl yev_rt_alloc_zero
    mov x1, 1
    str x1, [x0]
    str x19, [x0, 8]
    b .La64_env_ret
.La64_env_none:
    mov x0, 16
    bl yev_rt_alloc_zero
    str xzr, [x0]
.La64_env_ret:
    ldr x19, [sp, 16]
    ldp x29, x30, [sp], 32
    ret

    .globl yev_rt_time_ms
yev_rt_time_ms:
    stp x29, x30, [sp, -32]!
    mov x29, sp
    mov x0, 0
    add x1, sp, 16
    bl clock_gettime
    ldr x0, [sp, 16]
    mov x2, 1000
    mul x0, x0, x2
    ldr x1, [sp, 24]
    mov x2, 0x4240
    movk x2, 0xF, lsl 16
    udiv x1, x1, x2
    add x0, x0, x1
    ldp x29, x30, [sp], 32
    ret

    .globl yev_rt_os_random
yev_rt_os_random:
    // x0 = n -> String of n bytes from the OS CSPRNG
    // (getrandom syscall 278 on AArch64 Linux/Android, flags=0).
    // n <= 0 or n > 1048576, or any failure, returns the empty
    // string; callers MUST check the length (std/crypto.yev does).
    stp x29, x30, [sp, -48]!
    mov x29, sp
    str x19, [sp, 16]
    str x20, [sp, 24]
    str x21, [sp, 32]
    cmp x0, 0
    b.le .La64_osr_empty
    mov x1, 1048576
    cmp x0, x1
    b.gt .La64_osr_empty
    mov x19, x0
    bl yev_rt_alloc_zero
    mov x20, x0
    mov x21, 0
.La64_osr_loop:
    cmp x21, x19
    b.hs .La64_osr_done
    add x0, x20, x21
    sub x1, x19, x21
    mov x2, 0
    mov x8, 278
    svc 0
    cmn x0, 4
    b.eq .La64_osr_loop
    cmp x0, 0
    b.le .La64_osr_empty
    add x21, x21, x0
    b .La64_osr_loop
.La64_osr_done:
    mov x0, x20
    mov x1, x19
    bl yev_rt_string_from
    b .La64_osr_ret
.La64_osr_empty:
    adrp x0, .La64_osr_empty_str
    add x0, x0, :lo12:.La64_osr_empty_str
    mov x1, 0
    bl yev_rt_string_from
.La64_osr_ret:
    ldr x19, [sp, 16]
    ldr x20, [sp, 24]
    ldr x21, [sp, 32]
    ldp x29, x30, [sp], 48
    ret
    .section .rodata
.La64_osr_empty_str: .asciz ""
    .text

    .globl yev_rt_sleep_ms
yev_rt_sleep_ms:
    stp x29, x30, [sp, -32]!
    mov x29, sp
    cmp x0, 0
    b.le .La64_sleep_done
    mov x2, 1000
    udiv x1, x0, x2
    msub x3, x1, x2, x0
    str x1, [sp, 16]
    mov x2, 0x4240
    movk x2, 0xF, lsl 16
    mul x3, x3, x2
    str x3, [sp, 24]
    add x0, sp, 16
    mov x1, 0
    bl nanosleep
.La64_sleep_done:
    mov x0, 0
    ldp x29, x30, [sp], 32
    ret

    .globl yev_rt_file_exists
yev_rt_file_exists:
    stp x29, x30, [sp, -16]!
    mov x29, sp
    ldr x0, [x0]
    mov x1, 0
    bl access
    cmp x0, 0
    cset x0, eq
    ldp x29, x30, [sp], 16
    ret

    .globl yev_rt_append_file
yev_rt_append_file:
    stp x29, x30, [sp, -32]!
    mov x29, sp
    str x19, [sp, 16]
    mov x19, x1
    ldr x0, [x0]
    adrp x1, .La64_mode_ab
    add x1, x1, :lo12:.La64_mode_ab
    bl fopen
    cbz x0, .La64_af_fail
    str x0, [sp, 24]
    ldr x0, [x19]
    mov x1, 1
    ldr x2, [x19, 8]
    ldr x3, [sp, 24]
    bl fwrite
    ldr x2, [x19, 8]
    cmp x0, x2
    cset x19, eq
    ldr x0, [sp, 24]
    bl fclose
    cmp w0, 0
    b.eq .La64_af_close_ok
    mov x19, 0
.La64_af_close_ok:
    mov x0, x19
    b .La64_af_ret
.La64_af_fail:
    mov x0, 0
.La64_af_ret:
    ldr x19, [sp, 16]
    ldp x29, x30, [sp], 32
    ret

    .globl yev_rt_remove_file
yev_rt_remove_file:
    stp x29, x30, [sp, -16]!
    mov x29, sp
    ldr x0, [x0]
    bl remove
    cmp x0, 0
    cset x0, eq
    ldp x29, x30, [sp], 16
    ret

    .globl yev_rt_byte_string
yev_rt_byte_string:
    stp x29, x30, [sp, -32]!
    mov x29, sp
    strb w0, [sp, 16]
    add x0, sp, 16
    mov x1, 1
    bl yev_rt_string_from
    ldp x29, x30, [sp], 32
    ret
    .globl yev_rt_char_string
yev_rt_char_string:
    stp x29, x30, [sp, -32]!
    mov x29, sp
    // invalid code points become U+FFFD
    cmp x0, 0
    b.lt .La64_char_repl
    ldr x1, =0x10FFFF
    cmp x0, x1
    b.gt .La64_char_repl
    mov x1, 0xD800
    cmp x0, x1
    b.lt .La64_char_encode
    mov x1, 0xDFFF
    cmp x0, x1
    b.gt .La64_char_encode
.La64_char_repl:
    mov x0, 0xFFFD
.La64_char_encode:
    cmp x0, 0x80
    b.lt .La64_char_1
    cmp x0, 0x800
    b.lt .La64_char_2
    mov x1, 0x10000
    cmp x0, x1
    b.lt .La64_char_3
    // 4 bytes
    lsr x1, x0, 18
    orr x1, x1, 0xF0
    strb w1, [sp, 16]
    lsr x1, x0, 12
    and x1, x1, 0x3F
    orr x1, x1, 0x80
    strb w1, [sp, 17]
    lsr x1, x0, 6
    and x1, x1, 0x3F
    orr x1, x1, 0x80
    strb w1, [sp, 18]
    and x1, x0, 0x3F
    orr x1, x1, 0x80
    strb w1, [sp, 19]
    mov x1, 4
    b .La64_char_make
.La64_char_3:
    lsr x1, x0, 12
    orr x1, x1, 0xE0
    strb w1, [sp, 16]
    lsr x1, x0, 6
    and x1, x1, 0x3F
    orr x1, x1, 0x80
    strb w1, [sp, 17]
    and x1, x0, 0x3F
    orr x1, x1, 0x80
    strb w1, [sp, 18]
    mov x1, 3
    b .La64_char_make
.La64_char_2:
    lsr x1, x0, 6
    orr x1, x1, 0xC0
    strb w1, [sp, 16]
    and x1, x0, 0x3F
    orr x1, x1, 0x80
    strb w1, [sp, 17]
    mov x1, 2
    b .La64_char_make
.La64_char_1:
    strb w0, [sp, 16]
    mov x1, 1
.La64_char_make:
    add x0, sp, 16
    bl yev_rt_string_from
    ldp x29, x30, [sp], 32
    ret

# ---- TCP (real, via libc sockets) ----
    .globl yev_rt_tcp_connect
yev_rt_tcp_connect:
    b yev_a64_tcp_connect_impl

inet_pton_wrap:
    stp x29, x30, [sp, -16]!
    mov x29, sp
    mov x2, x1
    mov x1, x0
    mov x0, 2
    bl inet_pton
    ldp x29, x30, [sp], 16
    ret

    .globl yev_rt_tcp_listen
yev_rt_tcp_listen:
    b yev_a64_tcp_listen_impl

    .globl yev_rt_tcp_accept
yev_rt_tcp_accept:
    stp x29, x30, [sp, -16]!
    mov x29, sp
    mov x1, 0
    mov x2, 0
    bl accept
    ldp x29, x30, [sp], 16
    ret

    .globl yev_rt_tcp_send
yev_rt_tcp_send:
    stp x29, x30, [sp, -48]!
    mov x29, sp
    str x19, [sp, 16]
    str x20, [sp, 24]
    str x21, [sp, 32]
    mov x19, x0
    ldr x20, [x1]
    ldr x21, [x1, 8]
.La64_ts_loop:
    cbz x21, .La64_ts_ok
    mov x0, x19
    mov x1, x20
    mov x2, x21
    mov x3, 0
    bl send
    cmp x0, 0
    b.le .La64_ts_fail
    add x20, x20, x0
    sub x21, x21, x0
    b .La64_ts_loop
.La64_ts_ok:
    mov x0, 1
    b .La64_ts_ret
.La64_ts_fail:
    mov x0, 0
.La64_ts_ret:
    ldr x19, [sp, 16]
    ldr x20, [sp, 24]
    ldr x21, [sp, 32]
    ldp x29, x30, [sp], 48
    ret

    .globl yev_rt_tcp_recv
yev_rt_tcp_recv:
    stp x29, x30, [sp, -32]!
    mov x29, sp
    str x19, [sp, 16]
    str x0, [sp, 24]
    mov x0, 4096
    bl malloc
    mov x19, x0
    ldr x0, [sp, 24]
    mov x1, x19
    mov x2, 4096
    mov x3, 0
    bl recv
    cmp x0, 0
    b.ge .La64_tr_ok
    mov x0, 0
.La64_tr_ok:
    mov x1, x0
    mov x0, x19
    bl yev_rt_string_from
    str x0, [sp, 24]
    mov x0, x19
    bl free
    ldr x0, [sp, 24]
    ldr x19, [sp, 16]
    ldp x29, x30, [sp], 32
    ret

    .globl yev_rt_tcp_close
yev_rt_tcp_close:
    stp x29, x30, [sp, -16]!
    mov x29, sp
    bl close
    cmp x0, 0
    cset x0, eq
    ldp x29, x30, [sp], 16
    ret

# ---- list methods ----
.La64_none_box:
    stp x29, x30, [sp, -16]!
    mov x29, sp
    mov x0, 16
    bl yev_rt_alloc_zero
    str xzr, [x0]
    ldp x29, x30, [sp], 16
    ret

    .globl yev_rt_list_pop
yev_rt_list_pop:
    stp x29, x30, [sp, -32]!
    mov x29, sp
    str x19, [sp, 16]
    ldr x1, [x0, 8]
    cbz x1, .La64_pop_none
    sub x1, x1, 1
    str x1, [x0, 8]
    ldr x2, [x0]
    ldr x19, [x2, x1, lsl 3]
    mov x0, 16
    bl yev_rt_alloc_zero
    mov x1, 1
    str x1, [x0]
    str x19, [x0, 8]
    b .La64_pop_ret
.La64_pop_none:
    bl .La64_none_box
.La64_pop_ret:
    ldr x19, [sp, 16]
    ldp x29, x30, [sp], 32
    ret

    .globl yev_rt_list_get_opt
yev_rt_list_get_opt:
    stp x29, x30, [sp, -32]!
    mov x29, sp
    str x19, [sp, 16]
    cmp x1, 0
    b.lt .La64_go_none
    ldr x2, [x0, 8]
    cmp x1, x2
    b.ge .La64_go_none
    ldr x2, [x0]
    ldr x19, [x2, x1, lsl 3]
    mov x0, 16
    bl yev_rt_alloc_zero
    mov x1, 1
    str x1, [x0]
    str x19, [x0, 8]
    b .La64_go_ret
.La64_go_none:
    bl .La64_none_box
.La64_go_ret:
    ldr x19, [sp, 16]
    ldp x29, x30, [sp], 32
    ret

    .globl yev_rt_list_remove
yev_rt_list_remove:
    stp x29, x30, [sp, -48]!
    mov x29, sp
    str x19, [sp, 16]
    str x20, [sp, 24]
    str x21, [sp, 32]
    mov x19, x0
    mov x20, x1
    cmp x20, 0
    b.lt .La64_rm_none
    ldr x2, [x19, 8]
    cmp x20, x2
    b.ge .La64_rm_none
    ldr x2, [x19]
    ldr x21, [x2, x20, lsl 3]
.La64_rm_shift:
    add x3, x20, 1
    ldr x2, [x19, 8]
    cmp x3, x2
    b.ge .La64_rm_done
    ldr x2, [x19]
    ldr x4, [x2, x3, lsl 3]
    str x4, [x2, x20, lsl 3]
    add x20, x20, 1
    b .La64_rm_shift
.La64_rm_done:
    ldr x2, [x19, 8]
    sub x2, x2, 1
    str x2, [x19, 8]
    mov x0, 16
    bl yev_rt_alloc_zero
    mov x1, 1
    str x1, [x0]
    str x21, [x0, 8]
    b .La64_rm_ret
.La64_rm_none:
    bl .La64_none_box
.La64_rm_ret:
    ldr x19, [sp, 16]
    ldr x20, [sp, 24]
    ldr x21, [sp, 32]
    ldp x29, x30, [sp], 48
    ret

    .globl yev_rt_list_insert
yev_rt_list_insert:
    stp x29, x30, [sp, -48]!
    mov x29, sp
    str x19, [sp, 16]
    str x20, [sp, 24]
    str x21, [sp, 32]
    mov x19, x0
    mov x20, x1
    mov x21, x2
    cmp x20, 0
    b.lt .La64_ins_oob
    ldr x2, [x19, 8]
    cmp x20, x2
    b.le .La64_ins_hi
.La64_ins_oob:
    adrp x0, .Lmsg_oob
    add x0, x0, :lo12:.Lmsg_oob
    bl yev_rt_die
.La64_ins_hi:
    mov x0, x19
    mov x1, 0
    bl yev_rt_list_push
    ldr x3, [x19, 8]
    sub x3, x3, 1
.La64_ins_shift:
    cmp x3, x20
    b.le .La64_ins_store
    ldr x2, [x19]
    sub x4, x3, 1
    ldr x4, [x2, x4, lsl 3]
    str x4, [x2, x3, lsl 3]
    sub x3, x3, 1
    b .La64_ins_shift
.La64_ins_store:
    ldr x2, [x19]
    str x21, [x2, x20, lsl 3]
    mov x0, 0
    ldr x19, [sp, 16]
    ldr x20, [sp, 24]
    ldr x21, [sp, 32]
    ldp x29, x30, [sp], 48
    ret

    .globl yev_rt_list_clear
yev_rt_list_clear:
    str xzr, [x0, 8]
    mov x0, 0
    ret

    .globl yev_rt_list_contains_int
yev_rt_list_contains_int:
    mov x2, 0
    ldr x3, [x0, 8]
    ldr x0, [x0]
.La64_lci_loop:
    cmp x2, x3
    b.ge .La64_lci_no
    ldr x4, [x0, x2, lsl 3]
    cmp x4, x1
    b.eq .La64_lci_yes
    add x2, x2, 1
    b .La64_lci_loop
.La64_lci_yes:
    mov x0, 1
    ret
.La64_lci_no:
    mov x0, 0
    ret

    .globl yev_rt_list_contains_string
yev_rt_list_contains_string:
    stp x29, x30, [sp, -48]!
    mov x29, sp
    str x19, [sp, 16]
    str x20, [sp, 24]
    str x21, [sp, 32]
    mov x19, x0
    mov x20, x1
    mov x21, 0
.La64_lcs_loop:
    ldr x2, [x19, 8]
    cmp x21, x2
    b.ge .La64_lcs_no
    ldr x2, [x19]
    ldr x0, [x2, x21, lsl 3]
    mov x1, x20
    bl yev_rt_string_eq
    cbnz x0, .La64_lcs_yes
    add x21, x21, 1
    b .La64_lcs_loop
.La64_lcs_yes:
    mov x0, 1
    b .La64_lcs_ret
.La64_lcs_no:
    mov x0, 0
.La64_lcs_ret:
    ldr x19, [sp, 16]
    ldr x20, [sp, 24]
    ldr x21, [sp, 32]
    ldp x29, x30, [sp], 48
    ret

# ---- string methods ----
    .globl yev_rt_string_starts_with
yev_rt_string_starts_with:
    stp x29, x30, [sp, -32]!
    mov x29, sp
    str x19, [sp, 16]
    ldr x2, [x1, 8]
    ldr x3, [x0, 8]
    cmp x2, x3
    b.hi .La64_sw_no
    mov x19, x2
    ldr x0, [x0]
    ldr x1, [x1]
    mov x2, x19
    bl memcmp
    cmp x0, 0
    cset x0, eq
    b .La64_sw_ret
.La64_sw_no:
    mov x0, 0
.La64_sw_ret:
    ldr x19, [sp, 16]
    ldp x29, x30, [sp], 32
    ret

    .globl yev_rt_string_ends_with
yev_rt_string_ends_with:
    stp x29, x30, [sp, -32]!
    mov x29, sp
    str x19, [sp, 16]
    ldr x2, [x1, 8]
    ldr x3, [x0, 8]
    cmp x2, x3
    b.hi .La64_ew_no
    mov x19, x2
    ldr x0, [x0]
    sub x3, x3, x2
    add x0, x0, x3
    ldr x1, [x1]
    mov x2, x19
    bl memcmp
    cmp x0, 0
    cset x0, eq
    b .La64_ew_ret
.La64_ew_no:
    mov x0, 0
.La64_ew_ret:
    ldr x19, [sp, 16]
    ldp x29, x30, [sp], 32
    ret

    .globl yev_rt_string_contains
yev_rt_string_contains:
    stp x29, x30, [sp, -16]!
    mov x29, sp
    ldr x2, [x1, 8]
    cbz x2, .La64_sc_yes
    ldr x0, [x0]
    ldr x1, [x1]
    bl strstr
    cmp x0, 0
    cset x0, ne
    b .La64_sc_ret
.La64_sc_yes:
    mov x0, 1
.La64_sc_ret:
    ldp x29, x30, [sp], 16
    ret

    .globl yev_rt_string_trim
yev_rt_string_trim:
    stp x29, x30, [sp, -48]!
    mov x29, sp
    str x19, [sp, 16]
    str x20, [sp, 24]
    str x21, [sp, 32]
    mov x19, x0
    mov x20, 0
    ldr x21, [x19, 8]
.La64_trim_lo:
    cmp x20, x21
    b.ge .La64_trim_make
    ldr x0, [x19]
    ldrb w1, [x0, x20]
    cmp w1, 32
    b.eq .La64_trim_lo_inc
    cmp w1, 9
    b.eq .La64_trim_lo_inc
    cmp w1, 10
    b.eq .La64_trim_lo_inc
    cmp w1, 13
    b.ne .La64_trim_hi
.La64_trim_lo_inc:
    add x20, x20, 1
    b .La64_trim_lo
.La64_trim_hi:
    cmp x21, x20
    b.le .La64_trim_make
    ldr x0, [x19]
    sub x2, x21, 1
    ldrb w1, [x0, x2]
    cmp w1, 32
    b.eq .La64_trim_hi_dec
    cmp w1, 9
    b.eq .La64_trim_hi_dec
    cmp w1, 10
    b.eq .La64_trim_hi_dec
    cmp w1, 13
    b.ne .La64_trim_make
.La64_trim_hi_dec:
    sub x21, x21, 1
    b .La64_trim_hi
.La64_trim_make:
    ldr x0, [x19]
    add x0, x0, x20
    sub x1, x21, x20
    bl yev_rt_string_from
    ldr x19, [sp, 16]
    ldr x20, [sp, 24]
    ldr x21, [sp, 32]
    ldp x29, x30, [sp], 48
    ret

    .globl yev_rt_string_upper
yev_rt_string_upper:
    stp x29, x30, [sp, -32]!
    mov x29, sp
    str x19, [sp, 16]
    bl yev_rt_string_clone
    mov x19, x0
    mov x2, 0
.La64_up_loop:
    ldr x3, [x19, 8]
    cmp x2, x3
    b.ge .La64_up_done
    ldr x0, [x19]
    ldrb w1, [x0, x2]
    cmp w1, 97
    b.lo .La64_up_next
    cmp w1, 122
    b.hi .La64_up_next
    sub w1, w1, 32
    strb w1, [x0, x2]
.La64_up_next:
    add x2, x2, 1
    b .La64_up_loop
.La64_up_done:
    mov x0, x19
    ldr x19, [sp, 16]
    ldp x29, x30, [sp], 32
    ret

    .globl yev_rt_string_lower
yev_rt_string_lower:
    stp x29, x30, [sp, -32]!
    mov x29, sp
    str x19, [sp, 16]
    bl yev_rt_string_clone
    mov x19, x0
    mov x2, 0
.La64_lo_loop:
    ldr x3, [x19, 8]
    cmp x2, x3
    b.ge .La64_lo_done
    ldr x0, [x19]
    ldrb w1, [x0, x2]
    cmp w1, 65
    b.lo .La64_lo_next
    cmp w1, 90
    b.hi .La64_lo_next
    add w1, w1, 32
    strb w1, [x0, x2]
.La64_lo_next:
    add x2, x2, 1
    b .La64_lo_loop
.La64_lo_done:
    mov x0, x19
    ldr x19, [sp, 16]
    ldp x29, x30, [sp], 32
    ret

    .globl yev_rt_string_repeat
yev_rt_string_repeat:
    stp x29, x30, [sp, -64]!
    mov x29, sp
    str x19, [sp, 16]
    str x20, [sp, 24]
    str x21, [sp, 32]
    str x22, [sp, 40]
    mov x19, x0
    mov x20, x1
    cmp x20, 0
    b.gt .La64_rep_pos
    ldr x0, [x19]
    mov x1, 0
    bl yev_rt_string_from
    b .La64_rep_ret
.La64_rep_pos:
    ldr x0, [x19, 8]
    cbz x0, .La64_rep_zero_len
    mov x1, 2147483647
    udiv x1, x1, x0
    cmp x20, x1
    b.hi .Loom
    mul x0, x0, x20
    b .La64_rep_len_ok
.La64_rep_zero_len:
    mov x0, 0
.La64_rep_len_ok:
    str x0, [sp, 48]
    mov x0, 24
    bl yev_rt_alloc_zero
    mov x21, x0
    ldr x0, [sp, 48]
    str x0, [x21, 8]
    str x0, [x21, 16]
    add x0, x0, 1
    bl malloc
    cbz x0, .Loom
    str x0, [x21]
    mov x22, 0
.La64_rep_loop:
    cmp x22, x20
    b.ge .La64_rep_done
    ldr x0, [x21]
    ldr x1, [x19, 8]
    mul x1, x1, x22
    add x0, x0, x1
    ldr x1, [x19]
    ldr x2, [x19, 8]
    bl memcpy
    add x22, x22, 1
    b .La64_rep_loop
.La64_rep_done:
    ldr x0, [x21]
    ldr x1, [x21, 8]
    strb wzr, [x0, x1]
    mov x0, x21
.La64_rep_ret:
    ldr x19, [sp, 16]
    ldr x20, [sp, 24]
    ldr x21, [sp, 32]
    ldr x22, [sp, 40]
    ldp x29, x30, [sp], 64
    ret

# ---- spawn/join via pthreads ----
# handle: { done, result, closure, pthread_t }
.La64_thread_main:
    stp x29, x30, [sp, -32]!
    mov x29, sp
    str x19, [sp, 16]
    mov x19, x0
    ldr x0, [x19, 16]
    ldr x1, [x0]
    blr x1
    ldr x2, [x19, 32]
    cbz x2, .La64_tm_int
    fmov x0, d0
.La64_tm_int:
    str x0, [x19, 8]
    mov x0, 1
    str x0, [x19]
    mov x0, 0
    ldr x19, [sp, 16]
    ldp x29, x30, [sp], 32
    ret

    .globl yev_rt_spawn
yev_rt_spawn:
    mov x9, 0
    b .La64_spawn_common
    .globl yev_rt_spawn_float
yev_rt_spawn_float:
    mov x9, 1
.La64_spawn_common:
    stp x29, x30, [sp, -32]!
    mov x29, sp
    str x19, [sp, 16]
    mov x19, x0
    str x9, [sp, 24]
    mov x0, 40
    bl yev_rt_alloc_zero
    str x19, [x0, 16]
    ldr x9, [sp, 24]
    str x9, [x0, 32]
    str x0, [sp, 24]
    add x0, x0, 24
    mov x1, 0
    adrp x2, .La64_thread_main
    add x2, x2, :lo12:.La64_thread_main
    ldr x3, [sp, 24]
    bl pthread_create
    cmp x0, 0
    b.ne .La64_spawn_fail
    ldr x0, [sp, 24]
    b .La64_spawn_ret
.La64_spawn_fail:
    mov x0, 0
.La64_spawn_ret:
    ldr x19, [sp, 16]
    ldp x29, x30, [sp], 32
    ret

    .globl yev_rt_join_float
yev_rt_join_float:
    stp x29, x30, [sp, -16]!
    mov x29, sp
    bl yev_rt_join
    fmov d0, x0
    ldp x29, x30, [sp], 16
    ret

    .globl yev_rt_join
yev_rt_join:
    stp x29, x30, [sp, -32]!
    mov x29, sp
    str x19, [sp, 16]
    mov x19, x0
    cbz x19, .La64_join_zero
    ldr x0, [x19, 24]
    mov x1, 0
    bl pthread_join
    ldr x0, [x19, 8]
    b .La64_join_ret
.La64_join_zero:
    mov x0, 0
.La64_join_ret:
    ldr x19, [sp, 16]
    ldp x29, x30, [sp], 32
    ret

    .section .rodata
.La64_fmt_float6: .asciz "%.6f"
.La64_fmt_float_e: .asciz "%.6e"
.La64_str_nan: .asciz "NaN"
.La64_str_inf: .asciz "inf"
.La64_str_neg_inf: .asciz "-inf"
.La64_mode_ab:    .asciz "ab"

# ---- wave 11 runtime primitives: UDP, socket timeouts, rename,
# ---- fsync (file + directory), advisory file locking.
# ---- AArch64 via libc (bionic/glibc), same surface and
# ---- semantics as the x86-64 runtimes. Hosts are "localhost"
# ---- or a dotted IPv4 literal, exactly like tcp_connect here
# ---- (inet_pton; no DNS, no IPv6 yet).
    .text

# sockaddr: x0 = dest (16 bytes), x1 = packed addr, x2 = port.
# Clobbers x3. Leaf.
yev_w11_sockaddr:
    str xzr, [x0]
    str xzr, [x0, 8]
    mov w3, 2
    strh w3, [x0]
    rev16 w3, w2
    strh w3, [x0, 2]
    str w1, [x0, 4]
    ret

# parse_host: x0 = &String host, x1 = dest addr (4 bytes)
# -> x0 = Bool. "localhost" or inet_pton dotted IPv4.
yev_w11_parse_host:
    stp x29, x30, [sp, -32]!
    mov x29, sp
    str x19, [sp, 16]
    str x20, [sp, 24]
    mov x19, x0
    mov x20, x1
    ldr x0, [x19, 8]
    cmp x0, 9
    b.ne .La64_w11_pton
    ldr x0, [x19]
    adrp x1, .La64_str_localhost
    add x1, x1, :lo12:.La64_str_localhost
    mov x2, 9
    bl memcmp
    cbnz w0, .La64_w11_pton
    ldr w0, =0x0100007f
    str w0, [x20]
    mov x0, 1
    b .La64_w11_ph_ret
.La64_w11_pton:
    ldr x0, [x19]
    mov x1, x20
    bl inet_pton_wrap
    cmp w0, 1
    cset x0, eq
.La64_w11_ph_ret:
    ldr x19, [sp, 16]
    ldr x20, [sp, 24]
    ldp x29, x30, [sp], 32
    ret

# peer table: 4096 direct-mapped slots of 16 bytes
#   +0  fd + 1 (0 = empty)
#   +8  packed addr (low 32) | port << 32
# Same design as x86-64: records the sender of the last
# datagram received on a socket; connected sockets are
# answered from getpeername first.
yev_w11_peer_record:
    # x0 = fd, x1 = sockaddr_in*
    ldrh w2, [x1]
    cmp w2, 2
    b.ne .La64_w11_pr_done
    and x2, x0, 4095
    adrp x3, yev_w11_udp_peers
    add x3, x3, :lo12:yev_w11_udp_peers
    add x2, x3, x2, lsl 4
    add x3, x0, 1
    str x3, [x2]
    ldr w3, [x1, 4]
    str x3, [x2, 8]
    ldrh w3, [x1, 2]
    rev16 w3, w3
    lsl x3, x3, 32
    ldr x4, [x2, 8]
    orr x4, x4, x3
    str x4, [x2, 8]
.La64_w11_pr_done:
    ret

# peer_lookup: x0 = fd -> x0 = packed addr or -1,
# x1 = port or -1.
yev_w11_peer_lookup:
    stp x29, x30, [sp, -48]!
    mov x29, sp
    str x19, [sp, 16]
    mov x19, x0
    cmp x19, 0
    b.lt .La64_w11_pl_none
    mov x0, 16
    str x0, [sp, 40]
    mov x0, x19
    add x1, sp, 24
    add x2, sp, 40
    bl getpeername
    cbnz w0, .La64_w11_pl_table
    ldrh w0, [sp, 24]
    cmp w0, 2
    b.ne .La64_w11_pl_table
    ldr w0, [sp, 28]
    ldrh w1, [sp, 26]
    rev16 w1, w1
    b .La64_w11_pl_ret
.La64_w11_pl_table:
    and x0, x19, 4095
    adrp x1, yev_w11_udp_peers
    add x1, x1, :lo12:yev_w11_udp_peers
    add x0, x1, x0, lsl 4
    ldr x1, [x0]
    add x2, x19, 1
    cmp x1, x2
    b.ne .La64_w11_pl_none
    ldr x1, [x0, 8]
    lsr x1, x1, 32
    ldr w0, [x0, 8]
    b .La64_w11_pl_ret
.La64_w11_pl_none:
    mov x0, -1
    mov x1, -1
.La64_w11_pl_ret:
    ldr x19, [sp, 16]
    ldp x29, x30, [sp], 48
    ret

# format_ipv4: x0 = packed addr -> dotted String*
yev_w11_format_ipv4:
    stp x29, x30, [sp, -64]!
    mov x29, sp
    str x19, [sp, 16]
    str x20, [sp, 24]
    str x21, [sp, 32]
    mov x19, x0
    add x20, sp, 40
    mov x21, 0
.La64_w11_fmt_octet:
    and x0, x19, 255
    lsr x19, x19, 8
    cmp x0, 100
    b.lo .La64_w11_fmt_check10
    mov x1, 100
    udiv x2, x0, x1
    msub x0, x2, x1, x0
    add w2, w2, 48
    strb w2, [x20], 1
    b .La64_w11_fmt_tens
.La64_w11_fmt_check10:
    cmp x0, 10
    b.lo .La64_w11_fmt_single
.La64_w11_fmt_tens:
    mov x1, 10
    udiv x2, x0, x1
    msub x0, x2, x1, x0
    add w2, w2, 48
    strb w2, [x20], 1
.La64_w11_fmt_single:
    add w0, w0, 48
    strb w0, [x20], 1
    add x21, x21, 1
    cmp x21, 4
    b.hs .La64_w11_fmt_done
    mov w0, 46
    strb w0, [x20], 1
    b .La64_w11_fmt_octet
.La64_w11_fmt_done:
    add x0, sp, 40
    sub x1, x20, x0
    bl yev_rt_string_from
    ldr x19, [sp, 16]
    ldr x20, [sp, 24]
    ldr x21, [sp, 32]
    ldp x29, x30, [sp], 64
    ret

yev_w11_empty_string:
    stp x29, x30, [sp, -16]!
    mov x29, sp
    adrp x0, .La64_w11_empty
    add x0, x0, :lo12:.La64_w11_empty
    mov x1, 0
    bl yev_rt_string_from
    ldp x29, x30, [sp], 16
    ret

# set_timeout: x0 = fd, x1 = timeout_ms -> Bool. Sets both
# SO_RCVTIMEO and SO_SNDTIMEO; 0 clears (blocking), negative
# is refused.
yev_w11_set_timeout:
    stp x29, x30, [sp, -48]!
    mov x29, sp
    str x19, [sp, 16]
    cmp x0, 0
    b.lt .La64_w11_st_fail
    cmp x1, 0
    b.lt .La64_w11_st_fail
    mov x19, x0
    mov x2, 1000
    udiv x3, x1, x2
    msub x4, x3, x2, x1
    mul x4, x4, x2
    str x3, [sp, 24]
    str x4, [sp, 32]
    mov x0, x19
    mov x1, 1
    mov x2, 20
    add x3, sp, 24
    mov x4, 16
    bl setsockopt
    cbnz w0, .La64_w11_st_fail
    mov x0, x19
    mov x1, 1
    mov x2, 21
    add x3, sp, 24
    mov x4, 16
    bl setsockopt
    cbnz w0, .La64_w11_st_fail
    mov x0, 1
    b .La64_w11_st_ret
.La64_w11_st_fail:
    mov x0, 0
.La64_w11_st_ret:
    ldr x19, [sp, 16]
    ldp x29, x30, [sp], 48
    ret

    .globl yev_rt_tcp_set_timeout
yev_rt_tcp_set_timeout:
    b yev_w11_set_timeout
    .globl yev_rt_udp_set_timeout
yev_rt_udp_set_timeout:
    b yev_w11_set_timeout

# udp_bind: x0 = port (0 = ephemeral) -> fd or -1.
# INADDR_ANY, no SO_REUSEADDR (as Rust/Go).
    .globl yev_rt_udp_bind
yev_rt_udp_bind:
    b yev_a64_udp_bind_impl

# udp_connect: x0 = fd, x1 = &String host, x2 = port -> Bool
    .globl yev_rt_udp_connect
yev_rt_udp_connect:
    b yev_a64_udp_connect_impl

# udp_send: x0 = fd, x1 = &String data -> Bool, one datagram
# to the connected peer (empty data = zero-length datagram).
    .globl yev_rt_udp_send
yev_rt_udp_send:
    stp x29, x30, [sp, -32]!
    mov x29, sp
    str x19, [sp, 16]
    str x20, [sp, 24]
    cmp x0, 0
    b.lt .La64_w11_us_fail
    ldr x20, [x1, 8]
    ldr x1, [x1]
    mov x2, x20
    mov x3, 0
    mov x4, 0
    mov x5, 0
    bl sendto
    cmp x0, x20
    cset x0, eq
    b .La64_w11_us_ret
.La64_w11_us_fail:
    mov x0, 0
.La64_w11_us_ret:
    ldr x19, [sp, 16]
    ldr x20, [sp, 24]
    ldp x29, x30, [sp], 32
    ret

# udp_send_to: x0 = fd, x1 = &String host, x2 = port,
# x3 = &String data -> Bool
    .globl yev_rt_udp_send_to
yev_rt_udp_send_to:
    b yev_a64_udp_send_to_impl

# udp_recv / udp_recv_from: x0 = fd -> String, one whole
# datagram (binary-safe); "" on error/timeout. Both record
# the sender for udp_peer_host/port.
    .globl yev_rt_udp_recv
yev_rt_udp_recv:
    b yev_a64_udp_recv_impl
    .globl yev_rt_udp_recv_from
yev_rt_udp_recv_from:
    b yev_a64_udp_recv_impl

    .globl yev_rt_udp_peer_host
yev_rt_udp_peer_host:
    b yev_a64_udp_peer_host_impl

    .globl yev_rt_udp_peer_port
yev_rt_udp_peer_port:
    b yev_a64_udp_peer_port_impl

    .globl yev_rt_udp_local_port
yev_rt_udp_local_port:
    b yev_a64_udp_local_port_impl

    .globl yev_rt_udp_close
yev_rt_udp_close:
    b yev_a64_udp_close_impl

# rename_file: x0 = &String old, x1 = &String new -> Bool.
# rename(2): atomic replace within one filesystem.
    .globl yev_rt_rename_file
yev_rt_rename_file:
    stp x29, x30, [sp, -16]!
    mov x29, sp
    ldr x0, [x0]
    ldr x1, [x1]
    bl rename
    cmp w0, 0
    cset x0, eq
    ldp x29, x30, [sp], 16
    ret

# is_dir: x0 = &String path -> Bool (O_DIRECTORY probe; the
# asm-generic O_DIRECTORY value is 16384, not x86-64's 65536).
yev_w11_is_dir:
    stp x29, x30, [sp, -32]!
    mov x29, sp
    str x19, [sp, 16]
    ldr x0, [x0]
    mov x1, 16384
    bl open
    cmp x0, 0
    b.lt .La64_w11_id_no
    bl close
    mov x0, 1
    b .La64_w11_id_ret
.La64_w11_id_no:
    mov x0, 0
.La64_w11_id_ret:
    ldr x19, [sp, 16]
    ldp x29, x30, [sp], 32
    ret

# fsync_path: x0 = &String path, x1 = open flags,
# x2 = 1 to reject directories -> Bool.
yev_w11_fsync_path:
    stp x29, x30, [sp, -48]!
    mov x29, sp
    str x19, [sp, 16]
    str x20, [sp, 24]
    str x21, [sp, 32]
    mov x19, x0
    mov x20, x1
    mov x21, x2
    cbz x21, .La64_w11_fs_open
    mov x0, x19
    bl yev_w11_is_dir
    cbnz x0, .La64_w11_fs_fail
.La64_w11_fs_open:
    ldr x0, [x19]
    mov x1, x20
    bl open
    cmp x0, 0
    b.lt .La64_w11_fs_fail
    mov x19, x0
    bl fsync
    mov x20, x0
    mov x0, x19
    bl close
    cbnz w20, .La64_w11_fs_fail
    cbnz w0, .La64_w11_fs_fail
    mov x0, 1
    b .La64_w11_fs_ret
.La64_w11_fs_fail:
    mov x0, 0
.La64_w11_fs_ret:
    ldr x19, [sp, 16]
    ldr x20, [sp, 24]
    ldr x21, [sp, 32]
    ldp x29, x30, [sp], 48
    ret

    .globl yev_rt_fsync_file
yev_rt_fsync_file:
    mov x1, 0
    mov x2, 1
    b yev_w11_fsync_path
    .globl yev_rt_fsync_dir
yev_rt_fsync_dir:
    mov x1, 16384
    mov x2, 0
    b yev_w11_fsync_path

# file_try_lock: x0 = &String path -> handle (fd) or -1.
# Exclusive non-blocking flock on a file created if needed;
# held until file_unlock or process exit. Directories are
# refused.
    .globl yev_rt_file_try_lock
yev_rt_file_try_lock:
    stp x29, x30, [sp, -48]!
    mov x29, sp
    str x19, [sp, 16]
    str x20, [sp, 24]
    mov x19, x0
    bl yev_w11_is_dir
    cbnz x0, .La64_w11_lk_fail
    ldr x0, [x19]
    mov x1, 66
    mov x2, 420
    bl open
    cmp x0, 0
    b.ge .La64_w11_lk_have
    ldr x0, [x19]
    mov x1, 0
    bl open
    cmp x0, 0
    b.lt .La64_w11_lk_fail
.La64_w11_lk_have:
    mov x20, x0
    mov x1, 6
    bl flock
    cbnz w0, .La64_w11_lk_close_fail
    mov x0, x20
    b .La64_w11_lk_ret
.La64_w11_lk_close_fail:
    mov x0, x20
    bl close
.La64_w11_lk_fail:
    mov x0, -1
.La64_w11_lk_ret:
    ldr x19, [sp, 16]
    ldr x20, [sp, 24]
    ldp x29, x30, [sp], 48
    ret

# file_unlock: x0 = handle from file_try_lock -> Bool.
    .globl yev_rt_file_unlock
yev_rt_file_unlock:
    stp x29, x30, [sp, -32]!
    mov x29, sp
    str x19, [sp, 16]
    str x20, [sp, 24]
    mov x19, x0
    cmp x19, 0
    b.lt .La64_w11_ul_fail
    mov x1, 8
    bl flock
    mov x20, x0
    mov x0, x19
    bl close
    cbnz w20, .La64_w11_ul_fail
    cbnz w0, .La64_w11_ul_fail
    mov x0, 1
    b .La64_w11_ul_ret
.La64_w11_ul_fail:
    mov x0, 0
.La64_w11_ul_ret:
    ldr x19, [sp, 16]
    ldr x20, [sp, 24]
    ldp x29, x30, [sp], 32
    ret

    .section .rodata
.La64_w11_empty: .asciz ""
    .section .bss
yev_w11_udp_peers: .zero 65536
    .text

# ---- wave 12 networking (AArch64, via libc): IPv6 +
# ---- hostname resolution (getaddrinfo: literals, localhost,
# ---- /etc/hosts and DNS via the platform resolver), UDP
# ---- data path/options, TCP options/timeouts/shutdown.
# ---- Same builtin surface and semantics as x86-64
# ---- (docs/deepen12-net.md); net_error_string wording is
# ---- the platform strerror here. Emission + clang assembly
# ---- are verified on the build host; execution needs an
# ---- AArch64 device/emulator (externally blocked here).
    .text

yev_a64_record_errno:
    stp x29, x30, [sp, -16]!
    mov x29, sp
    bl __errno_location
    ldr w0, [x0]
    adrp x1, yev_w12_last_error
    add x1, x1, :lo12:yev_w12_last_error
    str x0, [x1]
    ldp x29, x30, [sp], 16
    ret

yev_a64_clear_err:
    adrp x0, yev_w12_last_error
    add x0, x0, :lo12:yev_w12_last_error
    str xzr, [x0]
    ret

# host_cstr: x0 = &String, x1 = buf (256), x2 = want family
# -> x0 = NUL-terminated host ptr or 0. Strips [brackets];
# unwraps ::ffff:a.b.c.d to a.b.c.d when want family is IPv4.
yev_a64_host_cstr:
    ldr x3, [x0, 8]
    ldr x0, [x0]
    cmp x3, 255
    b.hi .La64_hc_fail
    cbz x3, .La64_hc_fail
    ldrb w4, [x0]
    cmp w4, 91
    b.ne .La64_hc_unwrap_check
    sub x4, x3, 1
    ldrb w5, [x0, x4]
    cmp w5, 93
    b.ne .La64_hc_unwrap_check
    add x0, x0, 1
    sub x3, x3, 2
.La64_hc_unwrap_check:
    cmp x2, 2
    b.ne .La64_hc_copy
    cmp x3, 8
    b.lo .La64_hc_copy
    // prefix "::ffff:" (case-insensitive f)
    ldrb w4, [x0]
    cmp w4, 58
    b.ne .La64_hc_copy
    ldrb w4, [x0, 1]
    cmp w4, 58
    b.ne .La64_hc_copy
    mov x4, 2
.La64_hc_ffff:
    cmp x4, 6
    b.hs .La64_hc_colon
    ldrb w5, [x0, x4]
    cmp w5, 102
    b.eq .La64_hc_ffff_next
    cmp w5, 70
    b.ne .La64_hc_copy
.La64_hc_ffff_next:
    add x4, x4, 1
    b .La64_hc_ffff
.La64_hc_colon:
    ldrb w4, [x0, 6]
    cmp w4, 58
    b.ne .La64_hc_copy
    add x0, x0, 7
    sub x3, x3, 7
.La64_hc_copy:
    mov x4, 0
.La64_hc_copy_loop:
    cmp x4, x3
    b.hs .La64_hc_done
    ldrb w5, [x0, x4]
    strb w5, [x1, x4]
    add x4, x4, 1
    b .La64_hc_copy_loop
.La64_hc_done:
    strb wzr, [x1, x3]
    mov x0, x1
    ret
.La64_hc_fail:
    mov x0, 0
    ret

# resolve: x0 = &String host or 0 (passive any), x1 = port,
# x2 = family (0/2/10), x3 = socktype, x4 = passive (0/1)
# -> x0 = addrinfo* (freeaddrinfo by caller) or 0.
# Frame: hints sp+16 (48), result sp+64, host buf sp+80
# (256), service buf sp+336 (16).
yev_a64_resolve:
    stp x29, x30, [sp, -368]!
    mov x29, sp
    str x19, [sp, 352]
    str x20, [sp, 360]
    mov x19, x0
    mov x20, x2
    str xzr, [sp, 16]
    str xzr, [sp, 24]
    str xzr, [sp, 32]
    str xzr, [sp, 40]
    str xzr, [sp, 48]
    str xzr, [sp, 56]
    mov x5, 0
    cbz x4, .La64_res_flags
    mov x5, 1
.La64_res_flags:
    cmp x20, 10
    b.ne .La64_res_hints
    orr x5, x5, 8
.La64_res_hints:
    str w5, [sp, 16]
    str w20, [sp, 20]
    str w3, [sp, 24]
    // service = decimal port
    add x6, sp, 336
    mov x7, x1
    mov x8, 10
    add x9, sp, 352
    strb wzr, [x9, -1]
    sub x9, x9, 1
.La64_res_svc:
    udiv x10, x7, x8
    msub x11, x10, x8, x7
    add w11, w11, 48
    sub x9, x9, 1
    strb w11, [x9]
    mov x7, x10
    cbnz x7, .La64_res_svc
    cbz x19, .La64_res_call_any
    mov x0, x19
    add x1, sp, 80
    mov x2, x20
    bl yev_a64_host_cstr
    cbz x0, .La64_res_fail
    // Dotted-quad lookalike that inet_pton rejects is not
    // a hostname (wildcard DNS would invent an answer).
    add x10, sp, 80
    mov x11, 0
.La64_res_quad:
    ldrb w12, [x10]
    cbz w12, .La64_res_quad_done
    cmp w12, 46
    b.eq .La64_res_quad_dot
    cmp w12, 48
    b.lo .La64_res_quad_no
    cmp w12, 57
    b.hi .La64_res_quad_no
    add x10, x10, 1
    b .La64_res_quad
.La64_res_quad_dot:
    mov x11, 1
    add x10, x10, 1
    b .La64_res_quad
.La64_res_quad_done:
    cbz x11, .La64_res_quad_no
    str x9, [sp, 48]
    mov x0, 2
    add x1, sp, 80
    add x2, sp, 56
    bl inet_pton
    ldr x9, [sp, 48]
    cmp w0, 1
    b.ne .La64_res_fail
.La64_res_quad_no:
    mov x1, x9
    add x2, sp, 16
    add x3, sp, 64
    bl getaddrinfo
    cbnz w0, .La64_res_fail
    ldr x0, [sp, 64]
    b .La64_res_ret
.La64_res_call_any:
    mov x0, 0
    mov x1, x9
    add x2, sp, 16
    add x3, sp, 64
    bl getaddrinfo
    cbnz w0, .La64_res_fail
    ldr x0, [sp, 64]
    b .La64_res_ret
.La64_res_fail:
    mov x0, 0
.La64_res_ret:
    ldr x19, [sp, 352]
    ldr x20, [sp, 360]
    ldp x29, x30, [sp], 368
    ret

# sock_family: x0 = fd -> family or 0
yev_a64_sock_family:
    stp x29, x30, [sp, -64]!
    mov x29, sp
    mov x1, 28
    str x1, [sp, 48]
    add x1, sp, 16
    add x2, sp, 48
    bl getsockname
    cbnz w0, .La64_sf_fail
    ldrh w0, [sp, 16]
    b .La64_sf_ret
.La64_sf_fail:
    mov x0, 0
.La64_sf_ret:
    ldp x29, x30, [sp], 64
    ret

# set_opt: x0 fd, x1 level, x2 opt, x3 value -> Bool
yev_a64_set_opt:
    stp x29, x30, [sp, -32]!
    mov x29, sp
    cmp x0, 0
    b.lt .La64_so_fail
    str x3, [sp, 16]
    add x3, sp, 16
    mov x4, 4
    bl setsockopt
    cbnz w0, .La64_so_err
    mov x0, 1
    b .La64_so_ret
.La64_so_err:
    bl yev_a64_record_errno
.La64_so_fail:
    mov x0, 0
.La64_so_ret:
    ldp x29, x30, [sp], 32
    ret

# get_opt: x0 fd, x1 level, x2 opt -> Int or -1
yev_a64_get_opt:
    stp x29, x30, [sp, -32]!
    mov x29, sp
    cmp x0, 0
    b.lt .La64_w12go_fail
    str xzr, [sp, 16]
    mov x3, 4
    str x3, [sp, 24]
    add x3, sp, 16
    add x4, sp, 24
    bl getsockopt
    cbnz w0, .La64_w12go_err
    ldr w0, [sp, 16]
    b .La64_w12go_ret
.La64_w12go_err:
    bl yev_a64_record_errno
.La64_w12go_fail:
    mov x0, -1
.La64_w12go_ret:
    ldp x29, x30, [sp], 32
    ret

# set_timeout_opt: x0 fd, x1 opt (20/21), x2 ms -> Bool
yev_a64_set_timeout_opt:
    stp x29, x30, [sp, -48]!
    mov x29, sp
    str x19, [sp, 16]
    cmp x0, 0
    b.lt .La64_sto_fail
    cmp x2, 0
    b.lt .La64_sto_fail
    mov x19, x0
    mov x3, 1000
    udiv x4, x2, x3
    msub x5, x4, x3, x2
    mul x5, x5, x3
    str x4, [sp, 24]
    str x5, [sp, 32]
    mov x2, x1
    mov x0, x19
    mov x1, 1
    add x3, sp, 24
    mov x4, 16
    bl setsockopt
    cbnz w0, .La64_sto_err
    mov x0, 1
    b .La64_sto_ret
.La64_sto_err:
    bl yev_a64_record_errno
.La64_sto_fail:
    mov x0, 0
.La64_sto_ret:
    ldr x19, [sp, 16]
    ldp x29, x30, [sp], 48
    ret

# format_sockaddr: x0 = sockaddr, x1 = unwrap -> String*
yev_a64_format_sockaddr:
    stp x29, x30, [sp, -128]!
    mov x29, sp
    str x19, [sp, 16]
    str x20, [sp, 24]
    mov x19, x0
    mov x20, x1
    ldrh w0, [x19]
    cmp w0, 2
    b.eq .La64_fs_v4
    cmp w0, 10
    b.ne .La64_fs_empty
    cbz x20, .La64_fs_v6
    // mapped? bytes 8..17 zero, 18/19 = ff
    mov x2, 8
.La64_fs_map_check:
    cmp x2, 18
    b.hs .La64_fs_map_ff
    ldrb w3, [x19, x2]
    cbnz w3, .La64_fs_v6
    add x2, x2, 1
    b .La64_fs_map_check
.La64_fs_map_ff:
    ldrb w3, [x19, 18]
    cmp w3, 255
    b.ne .La64_fs_v6
    ldrb w3, [x19, 19]
    cmp w3, 255
    b.ne .La64_fs_v6
    mov x0, 2
    add x1, x19, 20
    add x2, sp, 32
    mov x3, 64
    bl inet_ntop
    cbz x0, .La64_fs_empty
    b .La64_fs_make
.La64_fs_v4:
    mov x0, 2
    add x1, x19, 4
    add x2, sp, 32
    mov x3, 64
    bl inet_ntop
    cbz x0, .La64_fs_empty
    b .La64_fs_make
.La64_fs_v6:
    mov x0, 10
    add x1, x19, 8
    add x2, sp, 32
    mov x3, 64
    bl inet_ntop
    cbz x0, .La64_fs_empty
    ldr w2, [x19, 24]
    cbz w2, .La64_fs_make
    // append %scope
    add x0, sp, 32
    bl strlen
    add x3, sp, 32
    add x3, x3, x0
    mov w4, 37
    strb w4, [x3], 1
    ldr w2, [x19, 24]
    add x5, sp, 112
    mov x6, 10
.La64_fs_scope:
    udiv x7, x2, x6
    msub x8, x7, x6, x2
    add w8, w8, 48
    sub x5, x5, 1
    strb w8, [x5]
    mov x2, x7
    cbnz x2, .La64_fs_scope
.La64_fs_scope_copy:
    add x6, sp, 112
    cmp x5, x6
    b.hs .La64_fs_scope_done
    ldrb w7, [x5], 1
    strb w7, [x3], 1
    b .La64_fs_scope_copy
.La64_fs_scope_done:
    strb wzr, [x3]
.La64_fs_make:
    add x0, sp, 32
    bl strlen
    mov x1, x0
    add x0, sp, 32
    bl yev_rt_string_from
    b .La64_fs_ret
.La64_fs_empty:
    bl yev_w11_empty_string
.La64_fs_ret:
    ldr x19, [sp, 16]
    ldr x20, [sp, 24]
    ldp x29, x30, [sp], 128
    ret

# peer_local: x0 fd, x1 which (0 local, 1 peer),
# x2 out sockaddr (28) -> x0 family or 0, x1 port or -1
yev_a64_peer_local:
    stp x29, x30, [sp, -48]!
    mov x29, sp
    str x19, [sp, 16]
    str x20, [sp, 24]
    mov x19, x2
    mov x20, x1
    mov x3, 28
    str x3, [sp, 32]
    mov x1, x19
    add x2, sp, 32
    cbz x20, .La64_pl_local
    bl getpeername
    b .La64_pl_check
.La64_pl_local:
    bl getsockname
.La64_pl_check:
    cbnz w0, .La64_pl_err
    ldrh w0, [x19]
    ldrh w1, [x19, 2]
    rev16 w1, w1
    b .La64_pl_ret
.La64_pl_err:
    bl yev_a64_record_errno
    mov x0, 0
    mov x1, -1
.La64_pl_ret:
    ldr x19, [sp, 16]
    ldr x20, [sp, 24]
    ldp x29, x30, [sp], 48
    ret

# dial_tcp: x0 &String host, x1 port, x2 timeout_ms -> fd/-1
yev_a64_dial_tcp:
    stp x29, x30, [sp, -112]!
    mov x29, sp
    str x19, [sp, 16]
    str x20, [sp, 24]
    str x21, [sp, 32]
    str x22, [sp, 40]
    str x23, [sp, 48]
    mov x19, x0
    mov x20, x1
    mov x21, x2
    cmp x20, 0
    b.lt .La64_dt_fail
    mov x0, 65535
    cmp x20, x0
    b.gt .La64_dt_fail
    cmp x21, 0
    b.lt .La64_dt_fail
    bl yev_a64_clear_err
    mov x0, x19
    mov x1, x20
    mov x2, 0
    mov x3, 1
    mov x4, 0
    bl yev_a64_resolve
    cbz x0, .La64_dt_noaddr
    mov x22, x0
    mov x23, x0
.La64_dt_try:
    cbz x23, .La64_dt_exhausted
    ldr w0, [x23, 4]
    ldr w1, [x23, 8]
    ldr w2, [x23, 12]
    bl socket
    cmp x0, 0
    b.lt .La64_dt_try_next_err
    str x0, [sp, 56]
    cbz x21, .La64_dt_connect
    mov x1, 3
    mov x2, 0
    bl fcntl
    cmp x0, 0
    b.lt .La64_dt_try_close_err
    str x0, [sp, 64]
    ldr x0, [sp, 56]
    mov x1, 4
    ldr x2, [sp, 64]
    orr x2, x2, 2048
    bl fcntl
    cmp x0, 0
    b.lt .La64_dt_try_close_err
.La64_dt_connect:
    ldr x0, [sp, 56]
    ldr x1, [x23, 24]
    ldr w2, [x23, 16]
    bl connect
    cbz w0, .La64_dt_connected
    bl yev_a64_record_errno
    cmp x0, 115
    b.ne .La64_dt_try_close
    cbz x21, .La64_dt_try_close
    ldr x0, [sp, 56]
    str w0, [sp, 72]
    mov w0, 4
    strh w0, [sp, 76]
    strh wzr, [sp, 78]
.La64_dt_poll:
    add x0, sp, 72
    mov x1, 1
    mov x2, x21
    bl poll
    cmp x0, 0
    b.gt .La64_dt_so_error
    b.eq .La64_dt_timeout
    bl yev_a64_record_errno
    cmp x0, 4
    b.eq .La64_dt_poll
    b .La64_dt_try_close
.La64_dt_timeout:
    adrp x0, yev_w12_last_error
    add x0, x0, :lo12:yev_w12_last_error
    mov x1, 110
    str x1, [x0]
    b .La64_dt_try_close
.La64_dt_so_error:
    str xzr, [sp, 80]
    mov x0, 4
    str x0, [sp, 88]
    ldr x0, [sp, 56]
    mov x1, 1
    mov x2, 4
    add x3, sp, 80
    add x4, sp, 88
    bl getsockopt
    cbnz w0, .La64_dt_try_close_err
    ldr w0, [sp, 80]
    cbz w0, .La64_dt_connected
    adrp x1, yev_w12_last_error
    add x1, x1, :lo12:yev_w12_last_error
    str x0, [x1]
    b .La64_dt_try_close
.La64_dt_connected:
    cbz x21, .La64_dt_done
    ldr x0, [sp, 56]
    mov x1, 4
    ldr x2, [sp, 64]
    bl fcntl
.La64_dt_done:
    mov x0, x22
    bl freeaddrinfo
    ldr x0, [sp, 56]
    b .La64_dt_ret
.La64_dt_try_next_err:
    bl yev_a64_record_errno
    ldr x23, [x23, 40]
    b .La64_dt_try
.La64_dt_try_close_err:
    bl yev_a64_record_errno
.La64_dt_try_close:
    ldr x0, [sp, 56]
    bl close
    ldr x23, [x23, 40]
    b .La64_dt_try
.La64_dt_exhausted:
    mov x0, x22
    bl freeaddrinfo
    b .La64_dt_fail
.La64_dt_noaddr:
    adrp x0, yev_w12_last_error
    add x0, x0, :lo12:yev_w12_last_error
    mov x1, 2
    str x1, [x0]
.La64_dt_fail:
    mov x0, -1
.La64_dt_ret:
    ldr x19, [sp, 16]
    ldr x20, [sp, 24]
    ldr x21, [sp, 32]
    ldr x22, [sp, 40]
    ldr x23, [sp, 48]
    ldp x29, x30, [sp], 112
    ret

# bind_resolved: x0 addrinfo node, x1 type, x2 reuse,
# x3 listen, x4 v6only (-1 leave) -> fd or -1
yev_a64_bind_node:
    stp x29, x30, [sp, -80]!
    mov x29, sp
    str x19, [sp, 16]
    str x20, [sp, 24]
    str x21, [sp, 32]
    str x22, [sp, 40]
    mov x19, x0
    mov x20, x2
    mov x21, x3
    mov x22, x4
    ldr w0, [x19, 4]
    mov x2, 0
    bl socket
    cmp x0, 0
    b.lt .La64_bn_err
    str x0, [sp, 48]
    ldr w0, [x19, 4]
    cmp w0, 10
    b.ne .La64_bn_reuse
    cmp x22, -1
    b.eq .La64_bn_reuse
    ldr x0, [sp, 48]
    mov x1, 41
    mov x2, 26
    mov x3, x22
    bl yev_a64_set_opt
    cbz x0, .La64_bn_close_fail
.La64_bn_reuse:
    cbz x20, .La64_bn_bind
    ldr x0, [sp, 48]
    mov x1, 1
    mov x2, 2
    mov x3, 1
    bl yev_a64_set_opt
    ldr w0, [x19, 8]
    cmp w0, 2
    b.ne .La64_bn_bind
    ldr x0, [sp, 48]
    mov x1, 1
    mov x2, 15
    mov x3, 1
    bl yev_a64_set_opt
.La64_bn_bind:
    ldr x0, [sp, 48]
    ldr x1, [x19, 24]
    ldr w2, [x19, 16]
    bl bind
    cbnz w0, .La64_bn_close_err
    cbz x21, .La64_bn_done
    ldr x0, [sp, 48]
    mov x1, 128
    bl listen
    cbnz w0, .La64_bn_close_err
.La64_bn_done:
    ldr x0, [sp, 48]
    b .La64_bn_ret
.La64_bn_close_err:
    bl yev_a64_record_errno
.La64_bn_close_fail:
    ldr x0, [sp, 48]
    bl close
    b .La64_bn_fail
.La64_bn_err:
    bl yev_a64_record_errno
.La64_bn_fail:
    mov x0, -1
.La64_bn_ret:
    ldr x19, [sp, 16]
    ldr x20, [sp, 24]
    ldr x21, [sp, 32]
    ldr x22, [sp, 40]
    ldp x29, x30, [sp], 80
    ret

# bind_any: x0 port, x1 type, x2 reuse, x3 listen,
# x4 mode (0 dual, 1 v6-only, 2 v4-only) -> fd or -1
yev_a64_bind_any:
    stp x29, x30, [sp, -80]!
    mov x29, sp
    str x19, [sp, 16]
    str x20, [sp, 24]
    str x21, [sp, 32]
    str x22, [sp, 40]
    str x23, [sp, 48]
    mov x19, x0
    mov x20, x1
    mov x21, x2
    mov x22, x3
    mov x23, x4
    cmp x19, 0
    b.lt .La64_ba_fail
    mov x0, 65535
    cmp x19, x0
    b.gt .La64_ba_fail
    cmp x23, 2
    b.eq .La64_ba_v4
    mov x0, 0
    mov x1, x19
    mov x2, 10
    mov x3, x20
    mov x4, 1
    bl yev_a64_resolve
    cbz x0, .La64_ba_v4_fallback
    str x0, [sp, 56]
    mov x1, x20
    mov x2, x21
    mov x3, x22
    mov x4, 0
    cmp x23, 1
    b.ne .La64_ba_call
    mov x4, 1
.La64_ba_call:
    bl yev_a64_bind_node
    str x0, [sp, 64]
    ldr x0, [sp, 56]
    bl freeaddrinfo
    ldr x0, [sp, 64]
    cmp x0, -1
    b.ne .La64_ba_ret
    cmp x23, 1
    b.eq .La64_ba_ret
.La64_ba_v4_fallback:
    cmp x23, 1
    b.eq .La64_ba_fail
.La64_ba_v4:
    mov x0, 0
    mov x1, x19
    mov x2, 2
    mov x3, x20
    mov x4, 1
    bl yev_a64_resolve
    cbz x0, .La64_ba_fail
    str x0, [sp, 56]
    mov x1, x20
    mov x2, x21
    mov x3, x22
    mov x4, -1
    bl yev_a64_bind_node
    str x0, [sp, 64]
    ldr x0, [sp, 56]
    bl freeaddrinfo
    ldr x0, [sp, 64]
    b .La64_ba_ret
.La64_ba_fail:
    mov x0, -1
.La64_ba_ret:
    ldr x19, [sp, 16]
    ldr x20, [sp, 24]
    ldr x21, [sp, 32]
    ldr x22, [sp, 40]
    ldr x23, [sp, 48]
    ldp x29, x30, [sp], 80
    ret

# bind_host: x0 &String, x1 port, x2 type, x3 reuse,
# x4 listen -> fd or -1. Empty host = dual-stack any.
yev_a64_bind_host:
    stp x29, x30, [sp, -80]!
    mov x29, sp
    str x19, [sp, 16]
    str x20, [sp, 24]
    str x21, [sp, 32]
    str x22, [sp, 40]
    str x23, [sp, 48]
    mov x19, x0
    mov x20, x1
    mov x21, x2
    mov x22, x3
    mov x23, x4
    ldr x0, [x19, 8]
    cbnz x0, .La64_bh_resolve
    mov x0, x20
    mov x1, x21
    mov x2, x22
    mov x3, x23
    mov x4, 0
    bl yev_a64_bind_any
    b .La64_bh_ret
.La64_bh_resolve:
    mov x0, x19
    mov x1, x20
    mov x2, 0
    mov x3, x21
    mov x4, 1
    bl yev_a64_resolve
    cbz x0, .La64_bh_noaddr
    str x0, [sp, 56]
    ldr w1, [x0, 4]
    mov x4, -1
    cmp w1, 10
    b.ne .La64_bh_call
    mov x4, 1
.La64_bh_call:
    mov x1, x21
    mov x2, x22
    mov x3, x23
    bl yev_a64_bind_node
    str x0, [sp, 64]
    ldr x0, [sp, 56]
    bl freeaddrinfo
    ldr x0, [sp, 64]
    b .La64_bh_ret
.La64_bh_noaddr:
    adrp x0, yev_w12_last_error
    add x0, x0, :lo12:yev_w12_last_error
    mov x1, 2
    str x1, [x0]
    mov x0, -1
.La64_bh_ret:
    ldr x19, [sp, 16]
    ldr x20, [sp, 24]
    ldr x21, [sp, 32]
    ldr x22, [sp, 40]
    ldr x23, [sp, 48]
    ldp x29, x30, [sp], 80
    ret

# UDP peer table v2: 4096 slots of 48 bytes:
# +0 fd+1, +8 family, +16 port, +24 address (16), +40 scope
yev_a64_peer_record:
    // x0 fd, x1 sockaddr
    ldrh w2, [x1]
    cmp w2, 2
    b.eq .La64_pr2_ok
    cmp w2, 10
    b.ne .La64_pr2_done
.La64_pr2_ok:
    and x3, x0, 4095
    mov x4, 48
    mul x3, x3, x4
    adrp x4, yev_w12_udp_peers
    add x4, x4, :lo12:yev_w12_udp_peers
    add x3, x4, x3
    add x4, x0, 1
    str x4, [x3]
    str x2, [x3, 8]
    ldrh w4, [x1, 2]
    rev16 w4, w4
    str x4, [x3, 16]
    str xzr, [x3, 24]
    str xzr, [x3, 32]
    str xzr, [x3, 40]
    cmp w2, 2
    b.eq .La64_pr2_v4
    ldr x4, [x1, 8]
    str x4, [x3, 24]
    ldr x4, [x1, 16]
    str x4, [x3, 32]
    ldr w4, [x1, 24]
    str x4, [x3, 40]
    ret
.La64_pr2_v4:
    ldr w4, [x1, 4]
    str w4, [x3, 24]
.La64_pr2_done:
    ret

# udp_peer_sockaddr: x0 fd, x1 out sockaddr (28)
# -> x0 family or 0, x1 port or -1
yev_a64_udp_peer_sockaddr:
    stp x29, x30, [sp, -48]!
    mov x29, sp
    str x19, [sp, 16]
    str x20, [sp, 24]
    mov x19, x0
    mov x20, x1
    mov x1, 1
    mov x2, x20
    bl yev_a64_peer_local
    cbnz x0, .La64_ups_ret
    and x0, x19, 4095
    mov x1, 48
    mul x0, x0, x1
    adrp x1, yev_w12_udp_peers
    add x1, x1, :lo12:yev_w12_udp_peers
    add x0, x1, x0
    ldr x1, [x0]
    add x2, x19, 1
    cmp x1, x2
    b.ne .La64_ups_none
    str xzr, [x20]
    str xzr, [x20, 8]
    str xzr, [x20, 16]
    str xzr, [x20, 24]
    ldr x1, [x0, 8]
    strh w1, [x20]
    ldr x1, [x0, 16]
    rev16 w1, w1
    strh w1, [x20, 2]
    ldr x1, [x0, 8]
    cmp x1, 2
    b.eq .La64_ups_v4
    ldr x1, [x0, 24]
    str x1, [x20, 8]
    ldr x1, [x0, 32]
    str x1, [x20, 16]
    ldr x1, [x0, 40]
    str w1, [x20, 24]
    b .La64_ups_family
.La64_ups_v4:
    ldr w1, [x0, 24]
    str w1, [x20, 4]
.La64_ups_family:
    ldr x1, [x0, 16]
    ldr x0, [x0, 8]
    b .La64_ups_ret
.La64_ups_none:
    mov x0, 0
    mov x1, -1
.La64_ups_ret:
    ldr x19, [sp, 16]
    ldr x20, [sp, 24]
    ldp x29, x30, [sp], 48
    ret

# udp_recv_common: x0 fd, x1 flags -> String
yev_a64_udp_recv_common:
    stp x29, x30, [sp, -96]!
    mov x29, sp
    str x19, [sp, 16]
    str x20, [sp, 24]
    str x21, [sp, 32]
    str x22, [sp, 40]
    mov x19, x0
    mov x22, x1
    cmp x19, 0
    b.lt .La64_ur2_empty
    mov x0, 65536
    bl malloc
    cbz x0, .La64_ur2_empty
    mov x20, x0
.La64_ur2_again:
    mov x0, 28
    str x0, [sp, 80]
    mov x0, x19
    mov x1, x20
    mov x2, 65536
    mov x3, x22
    add x4, sp, 48
    add x5, sp, 80
    bl recvfrom
    cmp x0, 0
    b.ge .La64_ur2_got
    bl yev_a64_record_errno
    cmp x0, 4
    b.eq .La64_ur2_again
    mov x0, x20
    bl free
    b .La64_ur2_empty
.La64_ur2_got:
    mov x21, x0
    mov x0, x19
    add x1, sp, 48
    bl yev_a64_peer_record
    mov x0, x20
    mov x1, x21
    bl yev_rt_string_from
    mov x21, x0
    mov x0, x20
    bl free
    mov x0, x21
    b .La64_ur2_ret
.La64_ur2_empty:
    bl yev_w11_empty_string
.La64_ur2_ret:
    ldr x19, [sp, 16]
    ldr x20, [sp, 24]
    ldr x21, [sp, 32]
    ldr x22, [sp, 40]
    ldp x29, x30, [sp], 96
    ret

# udp_sockaddr_for_fd: x0 fd, x1 &String host, x2 port,
# x3 out sockaddr (28) -> x0 length or 0
yev_a64_udp_sockaddr_for_fd:
    stp x29, x30, [sp, -80]!
    mov x29, sp
    str x19, [sp, 16]
    str x20, [sp, 24]
    str x21, [sp, 32]
    str x22, [sp, 40]
    mov x19, x0
    mov x20, x1
    mov x21, x2
    mov x22, x3
    cmp x21, 0
    b.lt .La64_usf_fail
    mov x0, 65535
    cmp x21, x0
    b.gt .La64_usf_fail
    mov x0, x19
    bl yev_a64_sock_family
    cbz x0, .La64_usf_fail
    mov x2, x0
    mov x0, x20
    mov x1, x21
    mov x3, 2
    mov x4, 0
    bl yev_a64_resolve
    cbz x0, .La64_usf_noaddr
    str x0, [sp, 48]
    ldr x1, [x0, 24]
    ldr w2, [x0, 16]
    str x2, [sp, 56]
    mov x0, x22
    bl memcpy
    ldr x0, [sp, 48]
    bl freeaddrinfo
    ldr x0, [sp, 56]
    b .La64_usf_ret
.La64_usf_noaddr:
    adrp x0, yev_w12_last_error
    add x0, x0, :lo12:yev_w12_last_error
    mov x1, 2
    str x1, [x0]
.La64_usf_fail:
    mov x0, 0
.La64_usf_ret:
    ldr x19, [sp, 16]
    ldr x20, [sp, 24]
    ldr x21, [sp, 32]
    ldr x22, [sp, 40]
    ldp x29, x30, [sp], 80
    ret

# ---- public wave-12 builtins ----
    .globl yev_rt_tcp_connect_timeout
yev_rt_tcp_connect_timeout:
    b yev_a64_dial_tcp
    .globl yev_rt_tcp_listen_addr
yev_rt_tcp_listen_addr:
    mov x2, 1
    mov x3, 1
    mov x4, 1
    b yev_a64_bind_host
    .globl yev_rt_tcp_listen6
yev_rt_tcp_listen6:
    mov x1, 1
    mov x2, 1
    mov x3, 1
    mov x4, 1
    b yev_a64_bind_any
    .globl yev_rt_udp_bind_addr
yev_rt_udp_bind_addr:
    mov x2, 2
    mov x3, 0
    mov x4, 0
    b yev_a64_bind_host
    .globl yev_rt_udp_bind_reuse_addr
yev_rt_udp_bind_reuse_addr:
    mov x2, 2
    mov x3, 1
    mov x4, 0
    b yev_a64_bind_host
    .globl yev_rt_udp_bind6
yev_rt_udp_bind6:
    mov x1, 2
    mov x2, 0
    mov x3, 0
    mov x4, 1
    b yev_a64_bind_any

    .globl yev_rt_tcp_accept_timeout
yev_rt_tcp_accept_timeout:
    stp x29, x30, [sp, -48]!
    mov x29, sp
    str x19, [sp, 16]
    str x20, [sp, 24]
    mov x19, x0
    mov x20, x1
    cmp x19, 0
    b.lt .La64_at_fail
    cmp x20, 0
    b.lt .La64_at_fail
    str w19, [sp, 32]
    mov w0, 1
    strh w0, [sp, 36]
    strh wzr, [sp, 38]
.La64_at_poll:
    add x0, sp, 32
    mov x1, 1
    mov x2, x20
    bl poll
    cmp x0, 0
    b.gt .La64_at_accept
    b.eq .La64_at_timeout
    bl yev_a64_record_errno
    cmp x0, 4
    b.eq .La64_at_poll
    b .La64_at_fail
.La64_at_timeout:
    adrp x0, yev_w12_last_error
    add x0, x0, :lo12:yev_w12_last_error
    mov x1, 110
    str x1, [x0]
    b .La64_at_fail
.La64_at_accept:
    mov x0, x19
    mov x1, 0
    mov x2, 0
    bl accept
    cmp x0, 0
    b.ge .La64_at_ret
    bl yev_a64_record_errno
.La64_at_fail:
    mov x0, -1
.La64_at_ret:
    ldr x19, [sp, 16]
    ldr x20, [sp, 24]
    ldp x29, x30, [sp], 48
    ret

yev_a64_host_of:
    // x0 fd, x1 which -> String
    stp x29, x30, [sp, -64]!
    mov x29, sp
    add x2, sp, 16
    bl yev_a64_peer_local
    cbz x0, .La64_ho_empty
    add x0, sp, 16
    mov x1, 1
    bl yev_a64_format_sockaddr
    b .La64_ho_ret
.La64_ho_empty:
    bl yev_w11_empty_string
.La64_ho_ret:
    ldp x29, x30, [sp], 64
    ret

yev_a64_port_of:
    stp x29, x30, [sp, -64]!
    mov x29, sp
    add x2, sp, 16
    bl yev_a64_peer_local
    cbz x0, .La64_po_fail
    mov x0, x1
    b .La64_po_ret
.La64_po_fail:
    mov x0, -1
.La64_po_ret:
    ldp x29, x30, [sp], 64
    ret

    .globl yev_rt_tcp_peer_host
yev_rt_tcp_peer_host:
    mov x1, 1
    b yev_a64_host_of
    .globl yev_rt_tcp_local_host
yev_rt_tcp_local_host:
    mov x1, 0
    b yev_a64_host_of
    .globl yev_rt_udp_local_host
yev_rt_udp_local_host:
    mov x1, 0
    b yev_a64_host_of
    .globl yev_rt_tcp_peer_port
yev_rt_tcp_peer_port:
    mov x1, 1
    b yev_a64_port_of
    .globl yev_rt_tcp_local_port
yev_rt_tcp_local_port:
    mov x1, 0
    b yev_a64_port_of

    .globl yev_rt_tcp_recv_n
yev_rt_tcp_recv_n:
    stp x29, x30, [sp, -64]!
    mov x29, sp
    str x19, [sp, 16]
    str x20, [sp, 24]
    str x21, [sp, 32]
    mov x19, x0
    mov x20, x1
    cmp x19, 0
    b.lt .La64_rn_empty
    cmp x20, 1
    b.lt .La64_rn_empty
    mov x0, 16777216
    cmp x20, x0
    b.gt .La64_rn_empty
    mov x0, x20
    bl malloc
    cbz x0, .La64_rn_empty
    mov x21, x0
.La64_rn_again:
    mov x0, x19
    mov x1, x21
    mov x2, x20
    mov x3, 0
    bl recv
    cmp x0, 0
    b.ge .La64_rn_got
    bl yev_a64_record_errno
    cmp x0, 4
    b.eq .La64_rn_again
    mov x0, x21
    bl free
    b .La64_rn_empty
.La64_rn_got:
    mov x1, x0
    mov x0, x21
    bl yev_rt_string_from
    str x0, [sp, 40]
    mov x0, x21
    bl free
    ldr x0, [sp, 40]
    b .La64_rn_ret
.La64_rn_empty:
    bl yev_w11_empty_string
.La64_rn_ret:
    ldr x19, [sp, 16]
    ldr x20, [sp, 24]
    ldr x21, [sp, 32]
    ldp x29, x30, [sp], 64
    ret

    .globl yev_rt_tcp_shutdown
yev_rt_tcp_shutdown:
    stp x29, x30, [sp, -16]!
    mov x29, sp
    cmp x0, 0
    b.lt .La64_sh_fail
    cmp x1, 0
    b.lt .La64_sh_fail
    cmp x1, 2
    b.gt .La64_sh_fail
    bl shutdown
    cbnz w0, .La64_sh_err
    mov x0, 1
    b .La64_sh_ret
.La64_sh_err:
    bl yev_a64_record_errno
.La64_sh_fail:
    mov x0, 0
.La64_sh_ret:
    ldp x29, x30, [sp], 16
    ret

    .globl yev_rt_tcp_set_read_timeout
yev_rt_tcp_set_read_timeout:
    mov x2, x1
    mov x1, 20
    b yev_a64_set_timeout_opt
    .globl yev_rt_udp_set_read_timeout
yev_rt_udp_set_read_timeout:
    mov x2, x1
    mov x1, 20
    b yev_a64_set_timeout_opt
    .globl yev_rt_tcp_set_write_timeout
yev_rt_tcp_set_write_timeout:
    mov x2, x1
    mov x1, 21
    b yev_a64_set_timeout_opt
    .globl yev_rt_udp_set_write_timeout
yev_rt_udp_set_write_timeout:
    mov x2, x1
    mov x1, 21
    b yev_a64_set_timeout_opt

yev_a64_bool_opt:
    // x0 fd, x1 level, x2 opt, x3 Bool
    cmp x3, 0
    b.lt .La64_bo_fail
    cmp x3, 1
    b.gt .La64_bo_fail
    b yev_a64_set_opt
.La64_bo_fail:
    mov x0, 0
    ret

    .globl yev_rt_tcp_set_nodelay
yev_rt_tcp_set_nodelay:
    mov x3, x1
    mov x1, 6
    mov x2, 1
    b yev_a64_bool_opt
    .globl yev_rt_tcp_get_nodelay
yev_rt_tcp_get_nodelay:
    mov x1, 6
    mov x2, 1
    b yev_a64_get_opt
    .globl yev_rt_tcp_set_keepalive
yev_rt_tcp_set_keepalive:
    mov x3, x1
    mov x1, 1
    mov x2, 9
    b yev_a64_bool_opt
    .globl yev_rt_tcp_get_keepalive
yev_rt_tcp_get_keepalive:
    mov x1, 1
    mov x2, 9
    b yev_a64_get_opt
    .globl yev_rt_udp_set_broadcast
yev_rt_udp_set_broadcast:
    mov x3, x1
    mov x1, 1
    mov x2, 6
    b yev_a64_bool_opt
    .globl yev_rt_udp_get_broadcast
yev_rt_udp_get_broadcast:
    mov x1, 1
    mov x2, 6
    b yev_a64_get_opt
    .globl yev_rt_sock_set_reuseaddr
yev_rt_sock_set_reuseaddr:
    mov x3, x1
    mov x1, 1
    mov x2, 2
    b yev_a64_bool_opt
    .globl yev_rt_sock_get_reuseaddr
yev_rt_sock_get_reuseaddr:
    mov x1, 1
    mov x2, 2
    b yev_a64_get_opt

    .globl yev_rt_tcp_set_keepalive_params
yev_rt_tcp_set_keepalive_params:
    stp x29, x30, [sp, -64]!
    mov x29, sp
    str x19, [sp, 16]
    str x20, [sp, 24]
    str x21, [sp, 32]
    str x22, [sp, 40]
    mov x19, x0
    mov x20, x1
    mov x21, x2
    mov x22, x3
    cmp x20, 0
    b.lt .La64_kp_fail
    cmp x21, 0
    b.lt .La64_kp_fail
    cmp x22, 1
    b.lt .La64_kp_fail
    mov x0, x19
    mov x1, 6
    mov x2, 4
    mov x3, x20
    bl yev_a64_set_opt
    cbz x0, .La64_kp_ret
    mov x0, x19
    mov x1, 6
    mov x2, 5
    mov x3, x21
    bl yev_a64_set_opt
    cbz x0, .La64_kp_ret
    mov x0, x19
    mov x1, 6
    mov x2, 6
    mov x3, x22
    bl yev_a64_set_opt
    b .La64_kp_ret
.La64_kp_fail:
    mov x0, 0
.La64_kp_ret:
    ldr x19, [sp, 16]
    ldr x20, [sp, 24]
    ldr x21, [sp, 32]
    ldr x22, [sp, 40]
    ldp x29, x30, [sp], 64
    ret

    .globl yev_rt_sock_set_recv_buffer
yev_rt_sock_set_recv_buffer:
    cmp x1, 1
    b.lt .La64_buf_fail
    mov x3, x1
    mov x1, 1
    mov x2, 8
    b yev_a64_set_opt
    .globl yev_rt_sock_set_send_buffer
yev_rt_sock_set_send_buffer:
    cmp x1, 1
    b.lt .La64_buf_fail
    mov x3, x1
    mov x1, 1
    mov x2, 7
    b yev_a64_set_opt
.La64_buf_fail:
    mov x0, 0
    ret
    .globl yev_rt_sock_get_recv_buffer
yev_rt_sock_get_recv_buffer:
    mov x1, 1
    mov x2, 8
    b yev_a64_get_opt
    .globl yev_rt_sock_get_send_buffer
yev_rt_sock_get_send_buffer:
    mov x1, 1
    mov x2, 7
    b yev_a64_get_opt

# ttl_opt: x0 fd, x1 value, x2 kind (0 ttl, 1 mcast ttl,
# 2 mcast loop) -> Bool
yev_a64_ttl_opt:
    stp x29, x30, [sp, -64]!
    mov x29, sp
    str x19, [sp, 16]
    str x20, [sp, 24]
    str x21, [sp, 32]
    mov x19, x0
    mov x20, x1
    mov x21, x2
    cmp x21, 2
    b.eq .La64_to_bool
    cmp x20, 0
    b.lt .La64_to_fail
    cmp x20, 255
    b.gt .La64_to_fail
    cbnz x21, .La64_to_family
    cmp x20, 1
    b.lt .La64_to_fail
    b .La64_to_family
.La64_to_bool:
    cmp x20, 0
    b.lt .La64_to_fail
    cmp x20, 1
    b.gt .La64_to_fail
.La64_to_family:
    mov x0, x19
    bl yev_a64_sock_family
    cmp x0, 2
    b.eq .La64_to_v4
    cmp x0, 10
    b.eq .La64_to_v6
    b .La64_to_fail
.La64_to_v4:
    mov x1, 0
    mov x2, 2
    cmp x21, 1
    b.ne .La64_to_v4_loop
    mov x2, 33
    b .La64_to_set
.La64_to_v4_loop:
    cmp x21, 2
    b.ne .La64_to_set
    mov x2, 34
    b .La64_to_set
.La64_to_v6:
    mov x1, 41
    mov x2, 16
    cmp x21, 1
    b.ne .La64_to_v6_loop
    mov x2, 18
    b .La64_to_set
.La64_to_v6_loop:
    cmp x21, 2
    b.ne .La64_to_set
    mov x2, 19
.La64_to_set:
    mov x0, x19
    mov x3, x20
    bl yev_a64_set_opt
    b .La64_to_ret
.La64_to_fail:
    mov x0, 0
.La64_to_ret:
    ldr x19, [sp, 16]
    ldr x20, [sp, 24]
    ldr x21, [sp, 32]
    ldp x29, x30, [sp], 64
    ret

    .globl yev_rt_udp_set_ttl
yev_rt_udp_set_ttl:
    mov x2, 0
    b yev_a64_ttl_opt
    .globl yev_rt_udp_set_multicast_ttl
yev_rt_udp_set_multicast_ttl:
    mov x2, 1
    b yev_a64_ttl_opt
    .globl yev_rt_udp_set_multicast_loop
yev_rt_udp_set_multicast_loop:
    mov x2, 2
    b yev_a64_ttl_opt

    .globl yev_rt_udp_get_ttl
yev_rt_udp_get_ttl:
    stp x29, x30, [sp, -32]!
    mov x29, sp
    str x19, [sp, 16]
    mov x19, x0
    bl yev_a64_sock_family
    cmp x0, 2
    b.eq .La64_gt_v4
    cmp x0, 10
    b.eq .La64_gt_v6
    mov x0, -1
    b .La64_gt_ret
.La64_gt_v4:
    mov x0, x19
    mov x1, 0
    mov x2, 2
    bl yev_a64_get_opt
    b .La64_gt_ret
.La64_gt_v6:
    mov x0, x19
    mov x1, 41
    mov x2, 16
    bl yev_a64_get_opt
.La64_gt_ret:
    ldr x19, [sp, 16]
    ldp x29, x30, [sp], 32
    ret

# multicast: x0 fd, x1 &String group, x2 join -> Bool
yev_a64_multicast:
    stp x29, x30, [sp, -384]!
    mov x29, sp
    str x19, [sp, 16]
    str x20, [sp, 24]
    mov x19, x0
    mov x20, x2
    add x1, sp, 48
    mov x2, 0
    bl yev_a64_host_cstr
    cbz x0, .La64_mc_fail
    str x0, [sp, 32]
    mov x0, 2
    ldr x1, [sp, 32]
    add x2, sp, 320
    bl inet_pton
    cmp w0, 1
    b.eq .La64_mc_v4
    mov x0, 10
    ldr x1, [sp, 32]
    add x2, sp, 320
    bl inet_pton
    cmp w0, 1
    b.ne .La64_mc_fail
    ldrb w0, [sp, 320]
    cmp w0, 255
    b.ne .La64_mc_fail
    // ip6_mreq at sp+64 already holds group; ifindex after
    str wzr, [sp, 336]
    mov x0, x19
    mov x1, 41
    mov x2, 20
    cbnz x20, .La64_mc_v6_call
    mov x2, 21
.La64_mc_v6_call:
    add x3, sp, 320
    mov x4, 20
    bl setsockopt
    b .La64_mc_result
.La64_mc_v4:
    ldrb w0, [sp, 320]
    cmp w0, 224
    b.lo .La64_mc_fail
    cmp w0, 239
    b.hi .La64_mc_fail
    str wzr, [sp, 324]
    mov x0, x19
    mov x1, 0
    mov x2, 35
    cbnz x20, .La64_mc_v4_call
    mov x2, 36
.La64_mc_v4_call:
    add x3, sp, 320
    mov x4, 8
    bl setsockopt
.La64_mc_result:
    cbnz w0, .La64_mc_err
    mov x0, 1
    b .La64_mc_ret
.La64_mc_err:
    bl yev_a64_record_errno
.La64_mc_fail:
    mov x0, 0
.La64_mc_ret:
    ldr x19, [sp, 16]
    ldr x20, [sp, 24]
    ldp x29, x30, [sp], 384
    ret

    .globl yev_rt_udp_join_multicast
yev_rt_udp_join_multicast:
    mov x2, 1
    b yev_a64_multicast
    .globl yev_rt_udp_leave_multicast
yev_rt_udp_leave_multicast:
    mov x2, 0
    b yev_a64_multicast

    .globl yev_rt_udp_disconnect
yev_rt_udp_disconnect:
    stp x29, x30, [sp, -48]!
    mov x29, sp
    cmp x0, 0
    b.lt .La64_dc_fail
    str xzr, [sp, 16]
    str xzr, [sp, 24]
    add x1, sp, 16
    mov x2, 16
    bl connect
    cbnz w0, .La64_dc_err
    mov x0, 1
    b .La64_dc_ret
.La64_dc_err:
    bl yev_a64_record_errno
.La64_dc_fail:
    mov x0, 0
.La64_dc_ret:
    ldp x29, x30, [sp], 48
    ret

    .globl yev_rt_udp_peek
yev_rt_udp_peek:
    mov x1, 2
    b yev_a64_udp_recv_common

# net_resolve: space-separated canonical addresses,
# deduplicated, platform resolver order.
    .globl yev_rt_net_resolve
yev_rt_net_resolve:
    sub sp, sp, 1408
    stp x29, x30, [sp]
    mov x29, sp
    str x19, [sp, 16]
    str x20, [sp, 24]
    str x21, [sp, 32]
    str x22, [sp, 40]
    mov x1, 0
    mov x2, 0
    mov x3, 1
    mov x4, 0
    bl yev_a64_resolve
    cbz x0, .La64_nr_empty
    mov x19, x0
    mov x20, x0
    add x21, sp, 384
    mov x22, x21
    str xzr, [sp, 48]
    // seen strings at sp+64, 16 slots of 64 -> up to sp+1088
    // output at sp+384 overlaps seen; move output to sp+1088
    add x21, sp, 1088
    mov x22, x21
.La64_nr_loop:
    cbz x20, .La64_nr_done
    cmp x22, x21
    b.hi .La64_nr_check_room
    b .La64_nr_fmt
.La64_nr_check_room:
    add x0, sp, 1400
    cmp x22, x0
    b.hs .La64_nr_done
.La64_nr_fmt:
    ldr x0, [x20, 24]
    mov x1, 0
    bl yev_a64_format_sockaddr
    // x0 String*; copy its bytes to a seen slot, dedup
    ldr x1, [x0]
    ldr x2, [x0, 8]
    str x0, [sp, 56]
    mov x3, 0
.La64_nr_dedup:
    ldr x4, [sp, 48]
    cmp x3, x4
    b.hs .La64_nr_new
    add x5, sp, 64
    add x5, x5, x3, lsl 6
    mov x6, 0
.La64_nr_dedup_cmp:
    cmp x6, x2
    b.hs .La64_nr_dedup_len
    ldrb w7, [x1, x6]
    ldrb w8, [x5, x6]
    cmp w7, w8
    b.ne .La64_nr_dedup_next
    add x6, x6, 1
    b .La64_nr_dedup_cmp
.La64_nr_dedup_len:
    ldrb w7, [x5, x6]
    cbz w7, .La64_nr_next
.La64_nr_dedup_next:
    add x3, x3, 1
    b .La64_nr_dedup
.La64_nr_new:
    ldr x4, [sp, 48]
    cmp x4, 16
    b.hs .La64_nr_next
    add x5, sp, 64
    add x5, x5, x4, lsl 6
    mov x6, 0
.La64_nr_seen_copy:
    cmp x6, x2
    b.hs .La64_nr_seen_done
    ldrb w7, [x1, x6]
    strb w7, [x5, x6]
    add x6, x6, 1
    b .La64_nr_seen_copy
.La64_nr_seen_done:
    strb wzr, [x5, x6]
    add x4, x4, 1
    str x4, [sp, 48]
    cmp x22, x21
    b.eq .La64_nr_append
    mov w7, 32
    strb w7, [x22], 1
.La64_nr_append:
    mov x6, 0
.La64_nr_append_loop:
    cmp x6, x2
    b.hs .La64_nr_next
    ldrb w7, [x1, x6]
    strb w7, [x22], 1
    add x6, x6, 1
    b .La64_nr_append_loop
.La64_nr_next:
    ldr x20, [x20, 40]
    b .La64_nr_loop
.La64_nr_done:
    mov x0, x19
    bl freeaddrinfo
    mov x0, x21
    sub x1, x22, x21
    bl yev_rt_string_from
    b .La64_nr_ret
.La64_nr_empty:
    bl yev_w11_empty_string
.La64_nr_ret:
    ldr x19, [sp, 16]
    ldr x20, [sp, 24]
    ldr x21, [sp, 32]
    ldr x22, [sp, 40]
    ldp x29, x30, [sp]
    add sp, sp, 1408
    ret

# net_parse_ip: literal -> canonical or ""
    .globl yev_rt_net_parse_ip
yev_rt_net_parse_ip:
    stp x29, x30, [sp, -432]!
    mov x29, sp
    str x19, [sp, 16]
    add x1, sp, 32
    mov x2, 0
    bl yev_a64_host_cstr
    cbz x0, .La64_np_empty
    str x0, [sp, 24]
    // split %scope: remember suffix pointer
    mov x19, 0
    mov x1, x0
.La64_np_scan:
    ldrb w2, [x1]
    cbz w2, .La64_np_pton
    cmp w2, 37
    b.eq .La64_np_zone
    add x1, x1, 1
    b .La64_np_scan
.La64_np_zone:
    mov x19, x1
    strb wzr, [x1]
.La64_np_pton:
    mov x0, 2
    ldr x1, [sp, 24]
    add x2, sp, 288
    bl inet_pton
    cmp w0, 1
    b.eq .La64_np_v4
    mov x0, 10
    ldr x1, [sp, 24]
    add x2, sp, 288
    bl inet_pton
    cmp w0, 1
    b.ne .La64_np_empty
    mov x0, 10
    add x1, sp, 288
    add x2, sp, 304
    mov x3, 64
    bl inet_ntop
    cbz x0, .La64_np_empty
    cbz x19, .La64_np_make
    // append %scope suffix (x19 points at '%')
    add x0, sp, 304
    bl strlen
    add x1, sp, 304
    add x1, x1, x0
.La64_np_scope_copy:
    ldrb w2, [x19], 1
    strb w2, [x1], 1
    cbnz w2, .La64_np_scope_copy
    b .La64_np_make
.La64_np_v4:
    cbnz x19, .La64_np_empty
    mov x0, 2
    add x1, sp, 288
    add x2, sp, 304
    mov x3, 64
    bl inet_ntop
    cbz x0, .La64_np_empty
.La64_np_make:
    add x0, sp, 304
    bl strlen
    mov x1, x0
    add x0, sp, 304
    bl yev_rt_string_from
    b .La64_np_ret
.La64_np_empty:
    bl yev_w11_empty_string
.La64_np_ret:
    ldr x19, [sp, 16]
    ldp x29, x30, [sp], 432
    ret

    .globl yev_rt_net_last_error
yev_rt_net_last_error:
    adrp x0, yev_w12_last_error
    add x0, x0, :lo12:yev_w12_last_error
    ldr x0, [x0]
    ret

# net_error_string: "errno N: <strerror>"
    .globl yev_rt_net_error_string
yev_rt_net_error_string:
    stp x29, x30, [sp, -176]!
    mov x29, sp
    str x19, [sp, 16]
    mov x19, x0
    bl strerror
    mov x4, x0
    add x0, sp, 32
    mov x1, 128
    adrp x2, .La64_es_fmt
    add x2, x2, :lo12:.La64_es_fmt
    mov x3, x19
    bl snprintf
    add x0, sp, 32
    bl strlen
    mov x1, x0
    add x0, sp, 32
    bl yev_rt_string_from
    ldr x19, [sp, 16]
    ldp x29, x30, [sp], 176
    ret

    .globl yev_rt_net_hostname
yev_rt_net_hostname:
    stp x29, x30, [sp, -112]!
    mov x29, sp
    add x0, sp, 16
    mov x1, 64
    bl gethostname
    cbnz w0, .La64_hn_empty
    strb wzr, [sp, 79]
    add x0, sp, 16
    bl strlen
    mov x1, x0
    add x0, sp, 16
    bl yev_rt_string_from
    b .La64_hn_ret
.La64_hn_empty:
    bl yev_w11_empty_string
.La64_hn_ret:
    ldp x29, x30, [sp], 112
    ret

# ---- wave-11 entry points, reimplemented ----
yev_a64_tcp_connect_impl:
    mov x2, 0
    b yev_a64_dial_tcp
yev_a64_tcp_listen_impl:
    mov x1, 1
    mov x2, 1
    mov x3, 1
    mov x4, 0
    b yev_a64_bind_any
yev_a64_udp_bind_impl:
    mov x1, 2
    mov x2, 0
    mov x3, 0
    mov x4, 2
    b yev_a64_bind_any

yev_a64_udp_connect_impl:
    stp x29, x30, [sp, -64]!
    mov x29, sp
    str x19, [sp, 16]
    mov x19, x0
    add x3, sp, 32
    bl yev_a64_udp_sockaddr_for_fd
    cbz x0, .La64_uc2_fail
    mov x2, x0
    mov x0, x19
    add x1, sp, 32
    bl connect
    cbnz w0, .La64_uc2_err
    mov x0, 1
    b .La64_uc2_ret
.La64_uc2_err:
    bl yev_a64_record_errno
.La64_uc2_fail:
    mov x0, 0
.La64_uc2_ret:
    ldr x19, [sp, 16]
    ldp x29, x30, [sp], 64
    ret

yev_a64_udp_send_to_impl:
    stp x29, x30, [sp, -80]!
    mov x29, sp
    str x19, [sp, 16]
    str x20, [sp, 24]
    mov x19, x0
    mov x20, x3
    add x3, sp, 32
    bl yev_a64_udp_sockaddr_for_fd
    cbz x0, .La64_ust2_fail
    str x0, [sp, 64]
.La64_ust2_again:
    mov x0, x19
    ldr x1, [x20]
    ldr x2, [x20, 8]
    mov x3, 0
    add x4, sp, 32
    ldr x5, [sp, 64]
    bl sendto
    cmp x0, 0
    b.ge .La64_ust2_sent
    bl yev_a64_record_errno
    cmp x0, 4
    b.eq .La64_ust2_again
    b .La64_ust2_fail
.La64_ust2_sent:
    ldr x1, [x20, 8]
    cmp x0, x1
    cset x0, eq
    b .La64_ust2_ret
.La64_ust2_fail:
    mov x0, 0
.La64_ust2_ret:
    ldr x19, [sp, 16]
    ldr x20, [sp, 24]
    ldp x29, x30, [sp], 80
    ret

yev_a64_udp_recv_impl:
    mov x1, 0
    b yev_a64_udp_recv_common

yev_a64_udp_peer_host_impl:
    stp x29, x30, [sp, -64]!
    mov x29, sp
    add x1, sp, 16
    bl yev_a64_udp_peer_sockaddr
    cbz x0, .La64_uph_empty
    add x0, sp, 16
    mov x1, 1
    bl yev_a64_format_sockaddr
    b .La64_uph_ret
.La64_uph_empty:
    bl yev_w11_empty_string
.La64_uph_ret:
    ldp x29, x30, [sp], 64
    ret

yev_a64_udp_peer_port_impl:
    stp x29, x30, [sp, -64]!
    mov x29, sp
    add x1, sp, 16
    bl yev_a64_udp_peer_sockaddr
    cbz x0, .La64_upp_fail
    mov x0, x1
    b .La64_upp_ret
.La64_upp_fail:
    mov x0, -1
.La64_upp_ret:
    ldp x29, x30, [sp], 64
    ret

yev_a64_udp_local_port_impl:
    mov x1, 0
    b yev_a64_port_of

yev_a64_udp_close_impl:
    stp x29, x30, [sp, -32]!
    mov x29, sp
    str x19, [sp, 16]
    mov x19, x0
    cmp x19, 0
    b.lt .La64_ucl2_fail
    and x0, x19, 4095
    mov x1, 48
    mul x0, x0, x1
    adrp x1, yev_w12_udp_peers
    add x1, x1, :lo12:yev_w12_udp_peers
    add x0, x1, x0
    ldr x1, [x0]
    add x2, x19, 1
    cmp x1, x2
    b.ne .La64_ucl2_close
    str xzr, [x0]
.La64_ucl2_close:
    mov x0, x19
    bl close
    cbnz w0, .La64_ucl2_err
    mov x0, 1
    b .La64_ucl2_ret
.La64_ucl2_err:
    bl yev_a64_record_errno
.La64_ucl2_fail:
    mov x0, 0
.La64_ucl2_ret:
    ldr x19, [sp, 16]
    ldp x29, x30, [sp], 32
    ret

    .section .rodata
.La64_es_fmt: .asciz "errno %lld: %s"
    .section .bss
yev_w12_last_error: .zero 8
yev_w12_udp_peers: .zero 196608
    .text

    .text

# ---- directory listing / path kind (wave 12) ----
# list_dir: x0=&String path -> Result<List<String>, String>.
# Entry names only (no "." or ".."), in OS order.
    .globl yev_rt_list_dir
yev_rt_list_dir:
    stp x29, x30, [sp, -48]!
    mov x29, sp
    str x19, [sp, 16]
    str x20, [sp, 24]
    str x21, [sp, 32]
    ldr x0, [x0]
    bl opendir
    cbz x0, .La64_w12_ld_err
    mov x19, x0
    bl yev_rt_list_new
    mov x20, x0
.La64_w12_ld_loop:
    mov x0, x19
    bl readdir
    cbz x0, .La64_w12_ld_done
    add x21, x0, 19
    ldrb w9, [x21]
    cmp w9, 46
    b.ne .La64_w12_ld_name
    ldrb w9, [x21, 1]
    cbz w9, .La64_w12_ld_loop
    cmp w9, 46
    b.ne .La64_w12_ld_name
    ldrb w9, [x21, 2]
    cbz w9, .La64_w12_ld_loop
.La64_w12_ld_name:
    mov x0, x21
    bl strlen
    mov x1, x0
    mov x0, x21
    bl yev_rt_string_from
    mov x1, x0
    mov x0, x20
    bl yev_rt_list_push
    b .La64_w12_ld_loop
.La64_w12_ld_done:
    mov x0, x19
    bl closedir
    mov x0, 16
    bl yev_rt_alloc_zero
    str xzr, [x0]
    str x20, [x0, 8]
    b .La64_w12_ld_ret
.La64_w12_ld_err:
    adrp x0, .La64_w12_msg_cannot_read_dir
    add x0, x0, :lo12:.La64_w12_msg_cannot_read_dir
    mov x1, 21
    bl yev_rt_string_from
    mov x19, x0
    mov x0, 16
    bl yev_rt_alloc_zero
    mov x9, 1
    str x9, [x0]
    str x19, [x0, 8]
.La64_w12_ld_ret:
    ldr x19, [sp, 16]
    ldr x20, [sp, 24]
    ldr x21, [sp, 32]
    ldp x29, x30, [sp], 48
    ret

# is_dir: x0=&String path -> Bool (follows symlinks).
    .globl yev_rt_is_dir
yev_rt_is_dir:
    mov x1, 16384
    mov x2, 0
    b yev_w12_path_kind
# is_symlink: x0=&String path -> Bool (the link itself).
    .globl yev_rt_is_symlink
yev_rt_is_symlink:
    mov x1, 40960
    mov x2, 1
    b yev_w12_path_kind
# x0=&String, x1=S_IFMT value, x2=0 stat / 1 lstat.
# struct stat st_mode is at offset 16 on aarch64.
yev_w12_path_kind:
    stp x29, x30, [sp, -176]!
    mov x29, sp
    str x19, [sp, 16]
    str x20, [sp, 24]
    mov x19, x1
    ldr x0, [x0]
    add x1, sp, 32
    cbz x2, .La64_w12_pk_stat
    bl lstat
    b .La64_w12_pk_check
.La64_w12_pk_stat:
    bl stat
.La64_w12_pk_check:
    cbnz w0, .La64_w12_pk_no
    ldr w9, [sp, 48]
    and w9, w9, 61440
    cmp x9, x19
    b.ne .La64_w12_pk_no
    mov x0, 1
    b .La64_w12_pk_ret
.La64_w12_pk_no:
    mov x0, 0
.La64_w12_pk_ret:
    ldr x19, [sp, 16]
    ldr x20, [sp, 24]
    ldp x29, x30, [sp], 176
    ret

    .section .rodata
.La64_w12_msg_cannot_read_dir: .ascii "cannot read directory"
    .text

# make_dir: x0=&String path -> Bool. Creates one directory
# level; true when the directory exists after the call.
    .globl yev_rt_make_dir
yev_rt_make_dir:
    stp x29, x30, [sp, -32]!
    mov x29, sp
    str x19, [sp, 16]
    mov x19, x0
    ldr x0, [x0]
    mov x1, 511
    bl mkdir
    cbz w0, .La64_w12_md_yes
    mov x0, x19
    bl yev_rt_is_dir
    b .La64_w12_md_ret
.La64_w12_md_yes:
    mov x0, 1
.La64_w12_md_ret:
    ldr x19, [sp, 16]
    ldp x29, x30, [sp], 32
    ret

# remove_dir: x0=&String path -> Bool.
    .globl yev_rt_remove_dir
yev_rt_remove_dir:
    stp x29, x30, [sp, -16]!
    mov x29, sp
    ldr x0, [x0]
    bl rmdir
    cmp w0, 0
    cset x0, eq
    ldp x29, x30, [sp], 16
    ret
