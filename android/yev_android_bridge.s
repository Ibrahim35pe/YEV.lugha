# YEV Android bridge (M6): NativeActivity entry, runs YEV main(),
# logs the result, and paints the window YEV green on creation.
    .text
    .globl ANativeActivity_onCreate
ANativeActivity_onCreate:
    stp x29, x30, [sp, -32]!
    mov x29, sp
    str x19, [sp, 16]
    mov x19, x0
    # Fill the framework-owned callback table in place:
    # activity->callbacks->onNativeWindowCreated (offset 56).
    # The NDK header forbids replacing activity->callbacks
    # itself; the previous version did, which is undefined.
    ldr x1, [x19]
    adrp x2, yev_on_window_created
    add x2, x2, :lo12:yev_on_window_created
    str x2, [x1, 56]
    bl main
    mov x3, x0
    mov x0, 4
    adrp x1, .Ltag
    add x1, x1, :lo12:.Ltag
    adrp x2, .Lfmt_result
    add x2, x2, :lo12:.Lfmt_result
    bl __android_log_print
    ldr x19, [sp, 16]
    ldp x29, x30, [sp], 32
    ret

# onNativeWindowCreated(activity, window): fill window green.
yev_on_window_created:
    stp x29, x30, [sp, -64]!
    mov x29, sp
    str x19, [sp, 48]
    mov x19, x1
    # ANativeWindow_lock(window, &buffer, NULL); buffer at sp+16 (32 bytes)
    mov x0, x19
    add x1, sp, 16
    mov x2, 0
    bl ANativeWindow_lock
    cbnz x0, .Lwin_done
    ldr w0, [sp, 16]
    ldr w1, [sp, 20]
    ldr w2, [sp, 24]
    ldr x3, [sp, 32]
    mul w4, w1, w2
    mov w5, 0
    ldr w6, =0xFF00C853
.Lwin_fill:
    cmp w5, w4
    b.ge .Lwin_post
    str w6, [x3, x5, lsl 2]
    add w5, w5, 1
    b .Lwin_fill
.Lwin_post:
    mov x0, x19
    bl ANativeWindow_unlockAndPost
.Lwin_done:
    ldr x19, [sp, 48]
    ldp x29, x30, [sp], 64
    ret

    .section .rodata
.Ltag:        .asciz "YEV"
.Lfmt_result: .asciz "YEV main returned %lld"

