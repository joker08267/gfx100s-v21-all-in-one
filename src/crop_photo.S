/* SPDX-License-Identifier: GPL-2.0-only
 * GFX100S 2.13 still JPEG output, experimental. Adapted from Zane0227
 * GFX100S-LiveCrop T7.1 (0f626e8863), live.S and jpeg_profiles.S.
 * V2.1.1 Fn order, four sizes, record layout and L-only shot selection.
 */
.syntax unified
.cpu cortex-a7
.arm
.section .core,"ax"
.global choose, cap, rawcap, multi, ratio, profile
choose:
    push {r4,lr}
    ldr ip,=0x012e13a0
    blx ip
    cmp r0,#0
    bne done
    ldrb r1,[r4,#0x8da]
    cmp r1,#0
    ldrbeq r1,[r4,#0x8d8]
    bne done
    cmp r1,#4
    beq done
    ldrb r1,[r4,#0x8cc]
    cmp r1,#0x2c
    cmpne r1,#0x1d
    cmpne r1,#0x20
    beq done
    ldrb r1,[r4,#0x947]
    cmp r1,#2
    ldrbne r1,[r4,#0x8ca]
    cmpne r1,#1
    beq done
    ldr ip,=0x01c97eb8
    ldrb r1,[ip]
    sub r1,r1,#33
    cmp r1,#3
    bhi done
    ldrb r1,[ip,#0x70]
    cmp r1,#0
    ldrbeq r1,[ip,#0x58d]
    cmpeq r1,#0
    bne done
    ldr ip,=0x032bd1b8
    ldr r1,[ip,#0xc4]
    cmp r1,#0
    ldrbeq r1,[ip,#0x155]
    cmpeq r1,#0
    bne done
    ldrb r1,[ip,#0x154]
    sub r1,r1,#0x35
    cmp r1,#3
    bls done
    ldr ip,=0x01c7373a
    ldrb r2,[ip,#13]
    cmp r2,#0
    bne done
    ldrb r2,[ip]
    cmp r2,#3
    adrls r1,slots
    ldrbls r0,[r1,r2]
done:
    pop {r4,pc}
slots: .byte 15,17,14,16
cap:
    sub ip,r0,#14
    cmp ip,#3
    movls r0,#0
    ldr pc,=0x012dca44
rawcap:
    sub ip,r0,#14
    cmp ip,#3
    movls r0,#0
    ldr pc,=0x012dc9dc
multi:
    ldrb r3,[r4,#0xd46]
    sub ip,r3,#14
    cmp ip,#3
    movls r3,#0
    bx lr
.ltorg

/* Only exact main-image pairs at valid qualities. Return r3 = 0..3
 * and Z=1. All other keys retain their three input registers. */
key:
    cmp r2,#1
    bxne lr
    cmp r4,#2
    bxhi lr
    add ip,r0,r0,lsl #1
    cmp r1,ip,lsr #2
    bxne lr
    adr ip,widths
    mov r3,#3
1:  ldr r12,[ip,r3,lsl #2]
    cmp r0,r12
    bxeq lr
    adr ip,widths
    subs r3,r3,#1
    bpl 1b
    bx lr
widths: .word 10368,8960,7296,5664
ratio:
    push {r4,lr}
    bl key
    pop {r4,lr}
    moveq r0,#2
    bxeq lr
stock:
    ldr pc,=0x042f49f4
profile:
    push {r4,lr}
    bl key
    pop {r4,lr}
    bne stock
    /* 12 quality-3 cells across rows 2..13. r4 still means Q0..Q2. */
    add r3,r3,r3,lsl #1
    add r3,r3,r4
    mov r1,#11
    add r3,r1,r3,lsl #2
    add r4,r4,#8
    ldr ip,=0x03adf22c
    mov r0,#12
    mla ip,r3,r0,ip
    str ip,[r5]
    ldr r0,[ip,#4]
    cmp r0,#0
    moveq r0,#0xa00
    streq r0,[ip,#4]
    sub r0,r9,#2
    cmp r0,#1
    ldrls ip,=0x03ae09f0
    ldrhi ip,=0x03adfcac
    mov r0,#20
    mla r5,r3,r0,ip
    str r5,[r8]
    ldr r1,[r5,#16]
    cmp r1,#0
    ldrne pc,=0x042f4f8c
    mla ip,r4,r0,ip
    ldr r1,[ip]
    str r1,[r5]
    mov r1,#0xa00
    str r1,[r5,#8]
    ldr pc,=0x042f4eac
.ltorg

/* Branch only from the ordinary still route. Keep the whole V2.1.1 RSZ
 * block including the scene-specific entries and the centering math. */
.section .rsz,"ax"
.global window
window:
    ldrb r2,[r5,#0xd46]
    cmp r2,#0
    beq resume
    sub r3,r2,#14
    cmp r3,#3
    bhi previous
    ldr ip,[fp,#-0x2c]
    ldr r1,[fp,#-0x28]
    cmp ip,#11648
    movw r0,#8736
    cmpeq r1,r0
    bne resume
    adr r2,shape
    ldr lr,[r2,r3,lsl #2]
    add r0,lr,lr,lsl #1
    lsr r0,r0,#2
    b center
shape: .word 10368,8960,7296,5664
