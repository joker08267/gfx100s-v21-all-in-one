@ Same zero ranges and ordering as Fast. Use a single loop back-edge
@ per 256 bytes. Other sizes still use the original Fast subroutine.
    tst r1, #255
    bne #0x259c
    cmp r1, #0
    bxeq lr
    push {r4-r10, lr}
    mov r3, #0
    mov r4, #0
    mov r5, #0
    mov r6, #0
    mov r7, #0
    mov r8, #0
    mov r9, #0
    mov r10, #0
clear256:
    stmia r0!, {r3-r10}
    stmia r0!, {r3-r10}
    stmia r0!, {r3-r10}
    stmia r0!, {r3-r10}
    stmia r0!, {r3-r10}
    stmia r0!, {r3-r10}
    stmia r0!, {r3-r10}
    stmia r0!, {r3-r10}
    subs r1, r1, #256
    bne clear256
    pop {r4-r10, pc}
