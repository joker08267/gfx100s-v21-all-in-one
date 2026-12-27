@ GFX100S v24 Fast, A32. Decode directly into the current RAM copy region.
@ On entry r0 = destination, r1 = original size, r12 = original source.
@ The original outer loop owns r2 (header), r11 (zero index), lr (copy index).
@ Retain its loop, zeroing, vector restore, SD I/O, and CRC check.
@ Only aligned RAM words are accessed. No peripheral or flash operations.
    push {r2, r4, r11, lr}
    mov r2, r0
    add r3, r0, r1
    mov r1, r12
    ldr r4, [r1], #4
    tst r4, #3
    bne invalid
    adds r4, r1, r4
    bcs invalid
    cmp r4, r0
    bhi invalid

@ Each token gives literal words, match words, and backward distance in words.
@ Check the whole output range and literal source before storing either run.
token:
    cmp r1, r4
    beq complete
    ldr r5, [r1], #4
    uxtb r6, r5
    ubfx r7, r5, #8, #8
    add r8, r6, r7
    add r8, r0, r8, lsl #2
    cmp r8, r3
    bhi invalid
    add r8, r1, r6, lsl #2
    cmp r8, r4
    bhi invalid
@ Rotate the literal count to the high byte. This frees eight registers
@ for a full 32-byte transfer. Subtracting eight from the high byte leaves
@ its low three bits (the tail) and the other two fields intact.
    ror r5, r5, #8
    subs r5, r5, #0x08000000
    blo literal_tail
literal_block:
    ldmia r1!, {r6-r12, lr}
    stmia r0!, {r6-r12, lr}
    subs r5, r5, #0x08000000
    bhs literal_block
literal_tail:
    tst r5, #0x04000000
    ldmne r1!, {r8-r11}
    stmne r0!, {r8-r11}
    tst r5, #0x02000000
    ldmne r1!, {r8, r9}
    stmne r0!, {r8, r9}
    tst r5, #0x01000000
    ldrne r8, [r1], #4
    strne r8, [r0], #4
    ands r7, r5, #255
    beq token
    ubfx r5, r5, #8, #16
    cmp r5, #0
    beq invalid
    subs r12, r0, r5, lsl #2
    bcc invalid
    cmp r12, r2
    blo invalid
    cmp r5, #4
    blo match_word
    subs r7, r7, #4
    blo match_tail
match_block:
    ldmia r12!, {r8-r11}
    stmia r0!, {r8-r11}
    subs r7, r7, #4
    bhs match_block
match_tail:
    tst r7, #2
    ldmne r12!, {r8, r9}
    stmne r0!, {r8, r9}
    tst r7, #1
    ldrne r8, [r12], #4
    strne r8, [r0], #4
    b token

@ Short distances may overlap. Copy in ascending order one word at a time.
match_word:
    ldr r8, [r12], #4
    str r8, [r0], #4
    subs r7, r7, #1
    bne match_word
    b token
complete:
    cmp r0, r3
    bne invalid
    pop {r2, r4, r11, lr}
    b #0x332c
invalid:
    pop {r2, r4, r11, lr}
    b #0x4348
