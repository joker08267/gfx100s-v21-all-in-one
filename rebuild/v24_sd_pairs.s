@ Additional literal path for the SD v2 A32 restore loop.
@ Each mask bit describes one aligned input word. A set bit expands
@ two 16-bit dictionary indices. The 64K-word dictionary is in the
@ payload prefix, before all compressed streams and all destinations.
packed_literals:
    and r6, r5, #0x7f
    sub r7, r6, #1
    cmp r7, #31
    bhi invalid
    add r8, r1, r6, lsl #2
    add r8, r8, #4
    cmp r8, r4
    bhi invalid
    ldr r7, [r1], #4
    mov r9, #0x5c000
@ Reserve space for twice the number of inputs. Only near the end
@ of a region do we need an exact popcount for a partially filled mask.
    add r8, r0, r6, lsl #3
    cmp r8, r3
    bls packed_step
    add r8, r0, r6, lsl #2
    mov r10, r7
count_pairs:
    lsrs r10, r10, #1
    addcs r8, r8, #4
    bne count_pairs
    cmp r8, r3
    bhi invalid
packed_step:
    ldr r8, [r1], #4
    lsrs r7, r7, #1
    strcc r8, [r0], #4
    bcc packed_next
    uxth r10, r8
    lsr r11, r8, #16
    ldr r10, [r9, r10, lsl #2]
    ldr r11, [r9, r11, lsl #2]
    stmia r0!, {r10, r11}
packed_next:
    subs r6, r6, #1
    bne packed_step
    cmp r7, #0
    bne invalid
    ubfx r7, r5, #8, #8
    add r8, r0, r7, lsl #2
    cmp r8, r3
    bhi invalid
    ror r5, r5, #8
    b match_start
