/* ARM64 / ARM32 C ABI stack transfer. Keep in sync with Context in game_runtime.cc.
 * The Xu continuation runs on the same OS thread as the SDL host callbacks. */
#ifdef __APPLE__
#define SYMBOL(name) _##name
#else
#define SYMBOL(name) name
#endif
.text
.p2align 4
.globl SYMBOL(xu_phone_game_switch)
SYMBOL(xu_phone_game_switch):
#if defined(__aarch64__)
    stp x19, x20, [x0, #0]
    stp x21, x22, [x0, #16]
    stp x23, x24, [x0, #32]
    stp x25, x26, [x0, #48]
    stp x27, x28, [x0, #64]
    stp x29, x30, [x0, #80]
    mov x9, sp
    str x9, [x0, #96]
    stp d8, d9, [x0, #104]
    stp d10, d11, [x0, #120]
    stp d12, d13, [x0, #136]
    stp d14, d15, [x0, #152]
    mrs x9, fpcr
    str x9, [x0, #168]
    mrs x9, fpsr
    str x9, [x0, #176]
    ldp x19, x20, [x1, #0]
    ldp x21, x22, [x1, #16]
    ldp x23, x24, [x1, #32]
    ldp x25, x26, [x1, #48]
    ldp x27, x28, [x1, #64]
    ldp x29, x30, [x1, #80]
    ldr x9, [x1, #96]
    mov sp, x9
    ldp d8, d9, [x1, #104]
    ldp d10, d11, [x1, #120]
    ldp d12, d13, [x1, #136]
    ldp d14, d15, [x1, #152]
    ldr x9, [x1, #168]
    msr fpcr, x9
    ldr x9, [x1, #176]
    msr fpsr, x9
    ret
#elif defined(__arm__)
    str r4, [r0, #0]
    str r5, [r0, #8]
    str r6, [r0, #16]
    str r7, [r0, #24]
    str r8, [r0, #32]
    str r9, [r0, #40]
    str r10, [r0, #48]
    str r11, [r0, #56]
    str lr, [r0, #88]
    str sp, [r0, #96]
#ifdef __ARM_FP
    add r2, r0, #104
    vstmia r2, {d8-d15}
#endif
    ldr r4, [r1, #0]
    ldr r5, [r1, #8]
    ldr r6, [r1, #16]
    ldr r7, [r1, #24]
    ldr r8, [r1, #32]
    ldr r9, [r1, #40]
    ldr r10, [r1, #48]
    ldr r11, [r1, #56]
    ldr lr, [r1, #88]
    ldr sp, [r1, #96]
#ifdef __ARM_FP
    add r2, r1, #104
    vldmia r2, {d8-d15}
#endif
    bx lr
#else
#error Unsupported architecture for xu_phone_game_switch
#endif
#ifndef __APPLE__
.section .note.GNU-stack,"",@progbits
#endif
