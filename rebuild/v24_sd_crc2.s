@ Input r0 is the running reflected CRC, r1 is the byte pointer, r2 is
@ length. The v24 prefix has already byte-aligned the pointer to 4 bytes,
@ loaded table 0 into r3 and saved r4-r7 and lr. Keep the remainder
@ handling from v24. Table 1 advances table 0 through one more zero byte.
    subs r2, r2, #16
    blo #0x2400
    push {r8, r9, r10, r11}
    sub r8, r3, #0x780
    b #0x2458
    pop {r8, r9, r10, r11}
    add r2, r2, #16
    b #0x2410
@ BODY
loop16:
    ldmia r1!, {r4-r7}
@ EXPAND_FOUR_WORDS
    subs r2, r2, #16
    bhs loop16
    b #0x23fc
