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
    stp x29, x30, [sp, -64]!
    mov x29, sp
    str x19, [sp, 16]
    str x20, [sp, 24]
    mov x19, x0
    mov x20, x1
    cmp x20, 0
    b.lt .La64_tc_fail_early
    mov x1, 65535
    cmp x20, x1
    b.gt .La64_tc_fail_early
    mov x0, 2
    mov x1, 1
    mov x2, 0
    bl socket
    cmp x0, 0
    b.lt .La64_tc_fail
    str x0, [sp, 32]
    str xzr, [sp, 40]
    str xzr, [sp, 48]
    mov w1, 2
    strh w1, [sp, 40]
    mov x0, x20
    bl htons
    strh w0, [sp, 42]
    // "localhost" -> 127.0.0.1 without DNS
    ldr x0, [x19, 8]
    cmp x0, 9
    b.ne .La64_tc_pton
    ldr x0, [x19]
    adrp x1, .La64_str_localhost
    add x1, x1, :lo12:.La64_str_localhost
    mov x2, 9
    bl memcmp
    cbnz w0, .La64_tc_pton
    ldr w0, =0x0100007f
    str w0, [sp, 44]
    b .La64_tc_connect
.La64_tc_pton:
    ldr x0, [x19]
    add x1, sp, 44
    bl inet_pton_wrap
    cmp w0, 1
    b.ne .La64_tc_close_fail
.La64_tc_connect:
    ldr x0, [sp, 32]
    add x1, sp, 40
    mov x2, 16
    bl connect
    cmp x0, 0
    b.ne .La64_tc_close_fail
    ldr x0, [sp, 32]
    b .La64_tc_ret
.La64_tc_close_fail:
    ldr x0, [sp, 32]
    bl close
.La64_tc_fail:
    mov x0, -1
    b .La64_tc_ret
.La64_tc_fail_early:
    mov x0, -1
.La64_tc_ret:
    ldr x19, [sp, 16]
    ldr x20, [sp, 24]
    ldp x29, x30, [sp], 64
    ret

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
    stp x29, x30, [sp, -64]!
    mov x29, sp
    str x19, [sp, 16]
    mov x19, x0
    mov x0, 2
    mov x1, 1
    mov x2, 0
    bl socket
    cmp x0, 0
    b.lt .La64_tl_fail
    str x0, [sp, 24]
    mov x1, 1
    str x1, [sp, 32]
    mov x1, 1
    mov x2, 2
    add x3, sp, 32
    mov x4, 4
    bl setsockopt
    str xzr, [sp, 40]
    str xzr, [sp, 48]
    mov w1, 2
    strh w1, [sp, 40]
    mov x0, x19
    bl htons
    strh w0, [sp, 42]
    ldr x0, [sp, 24]
    add x1, sp, 40
    mov x2, 16
    bl bind
    cmp x0, 0
    b.ne .La64_tl_close_fail
    ldr x0, [sp, 24]
    mov x1, 128
    bl listen
    cmp x0, 0
    b.ne .La64_tl_close_fail
    ldr x0, [sp, 24]
    b .La64_tl_ret
.La64_tl_close_fail:
    ldr x0, [sp, 24]
    bl close
.La64_tl_fail:
    mov x0, -1
.La64_tl_ret:
    ldr x19, [sp, 16]
    ldp x29, x30, [sp], 64
    ret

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
    stp x29, x30, [sp, -48]!
    mov x29, sp
    str x19, [sp, 16]
    str x20, [sp, 24]
    mov x19, x0
    cmp x19, 0
    b.lt .La64_w11_ub_fail
    mov x0, 65535
    cmp x19, x0
    b.gt .La64_w11_ub_fail
    mov x0, 2
    mov x1, 2
    mov x2, 0
    bl socket
    cmp x0, 0
    b.lt .La64_w11_ub_fail
    mov x20, x0
    add x0, sp, 32
    mov x1, 0
    mov x2, x19
    bl yev_w11_sockaddr
    mov x0, x20
    add x1, sp, 32
    mov x2, 16
    bl bind
    cbnz w0, .La64_w11_ub_close_fail
    mov x0, x20
    b .La64_w11_ub_ret
.La64_w11_ub_close_fail:
    mov x0, x20
    bl close
.La64_w11_ub_fail:
    mov x0, -1
.La64_w11_ub_ret:
    ldr x19, [sp, 16]
    ldr x20, [sp, 24]
    ldp x29, x30, [sp], 48
    ret

# udp_connect: x0 = fd, x1 = &String host, x2 = port -> Bool
    .globl yev_rt_udp_connect
yev_rt_udp_connect:
    stp x29, x30, [sp, -64]!
    mov x29, sp
    str x19, [sp, 16]
    str x20, [sp, 24]
    str x21, [sp, 32]
    mov x19, x0
    mov x20, x1
    mov x21, x2
    cmp x19, 0
    b.lt .La64_w11_uc_fail
    cmp x21, 0
    b.lt .La64_w11_uc_fail
    mov x0, 65535
    cmp x21, x0
    b.gt .La64_w11_uc_fail
    mov x0, x20
    add x1, sp, 44
    bl yev_w11_parse_host
    cbz x0, .La64_w11_uc_fail
    add x0, sp, 40
    ldr w1, [sp, 44]
    mov x2, x21
    bl yev_w11_sockaddr
    mov x0, x19
    add x1, sp, 40
    mov x2, 16
    bl connect
    cmp w0, 0
    cset x0, eq
    b .La64_w11_uc_ret
.La64_w11_uc_fail:
    mov x0, 0
.La64_w11_uc_ret:
    ldr x19, [sp, 16]
    ldr x20, [sp, 24]
    ldr x21, [sp, 32]
    ldp x29, x30, [sp], 64
    ret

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
    cmp x19, 0
    b.lt .La64_w11_ust_fail
    cmp x21, 0
    b.lt .La64_w11_ust_fail
    mov x0, 65535
    cmp x21, x0
    b.gt .La64_w11_ust_fail
    mov x0, x20
    add x1, sp, 52
    bl yev_w11_parse_host
    cbz x0, .La64_w11_ust_fail
    add x0, sp, 48
    ldr w1, [sp, 52]
    mov x2, x21
    bl yev_w11_sockaddr
    mov x0, x19
    ldr x1, [x22]
    ldr x2, [x22, 8]
    mov x3, 0
    add x4, sp, 48
    mov x5, 16
    bl sendto
    ldr x1, [x22, 8]
    cmp x0, x1
    cset x0, eq
    b .La64_w11_ust_ret
.La64_w11_ust_fail:
    mov x0, 0
.La64_w11_ust_ret:
    ldr x19, [sp, 16]
    ldr x20, [sp, 24]
    ldr x21, [sp, 32]
    ldr x22, [sp, 40]
    ldp x29, x30, [sp], 80
    ret

# udp_recv / udp_recv_from: x0 = fd -> String, one whole
# datagram (binary-safe); "" on error/timeout. Both record
# the sender for udp_peer_host/port.
    .globl yev_rt_udp_recv
yev_rt_udp_recv:
    b yev_w11_udp_recv_common
    .globl yev_rt_udp_recv_from
yev_rt_udp_recv_from:
    b yev_w11_udp_recv_common
yev_w11_udp_recv_common:
    stp x29, x30, [sp, -80]!
    mov x29, sp
    str x19, [sp, 16]
    str x20, [sp, 24]
    str x21, [sp, 32]
    mov x19, x0
    cmp x19, 0
    b.lt .La64_w11_ur_empty
    mov x0, 65536
    bl malloc
    cbz x0, .La64_w11_ur_empty
    mov x20, x0
    mov x0, 16
    str x0, [sp, 56]
    mov x0, x19
    mov x1, x20
    mov x2, 65536
    mov x3, 0
    add x4, sp, 40
    add x5, sp, 56
    bl recvfrom
    cmp x0, 0
    b.lt .La64_w11_ur_err
    mov x21, x0
    mov x0, x19
    add x1, sp, 40
    bl yev_w11_peer_record
    mov x0, x20
    mov x1, x21
    bl yev_rt_string_from
    mov x21, x0
    mov x0, x20
    bl free
    mov x0, x21
    b .La64_w11_ur_ret
.La64_w11_ur_err:
    mov x0, x20
    bl free
.La64_w11_ur_empty:
    bl yev_w11_empty_string
.La64_w11_ur_ret:
    ldr x19, [sp, 16]
    ldr x20, [sp, 24]
    ldr x21, [sp, 32]
    ldp x29, x30, [sp], 80
    ret

    .globl yev_rt_udp_peer_host
yev_rt_udp_peer_host:
    stp x29, x30, [sp, -16]!
    mov x29, sp
    bl yev_w11_peer_lookup
    cmp x0, -1
    b.eq .La64_w11_uph_empty
    bl yev_w11_format_ipv4
    b .La64_w11_uph_ret
.La64_w11_uph_empty:
    bl yev_w11_empty_string
.La64_w11_uph_ret:
    ldp x29, x30, [sp], 16
    ret

    .globl yev_rt_udp_peer_port
yev_rt_udp_peer_port:
    stp x29, x30, [sp, -16]!
    mov x29, sp
    bl yev_w11_peer_lookup
    mov x0, x1
    ldp x29, x30, [sp], 16
    ret

    .globl yev_rt_udp_local_port
yev_rt_udp_local_port:
    stp x29, x30, [sp, -48]!
    mov x29, sp
    cmp x0, 0
    b.lt .La64_w11_ulp_fail
    mov x1, 16
    str x1, [sp, 32]
    add x1, sp, 16
    add x2, sp, 32
    bl getsockname
    cbnz w0, .La64_w11_ulp_fail
    ldrh w0, [sp, 16]
    cmp w0, 2
    b.ne .La64_w11_ulp_fail
    ldrh w0, [sp, 18]
    rev16 w0, w0
    b .La64_w11_ulp_ret
.La64_w11_ulp_fail:
    mov x0, -1
.La64_w11_ulp_ret:
    ldp x29, x30, [sp], 48
    ret

    .globl yev_rt_udp_close
yev_rt_udp_close:
    stp x29, x30, [sp, -32]!
    mov x29, sp
    str x19, [sp, 16]
    mov x19, x0
    cmp x19, 0
    b.lt .La64_w11_ucl_fail
    and x0, x19, 4095
    adrp x1, yev_w11_udp_peers
    add x1, x1, :lo12:yev_w11_udp_peers
    add x0, x1, x0, lsl 4
    ldr x1, [x0]
    add x2, x19, 1
    cmp x1, x2
    b.ne .La64_w11_ucl_close
    str xzr, [x0]
.La64_w11_ucl_close:
    mov x0, x19
    bl close
    cmp w0, 0
    cset x0, eq
    b .La64_w11_ucl_ret
.La64_w11_ucl_fail:
    mov x0, 0
.La64_w11_ucl_ret:
    ldr x19, [sp, 16]
    ldp x29, x30, [sp], 32
    ret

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
