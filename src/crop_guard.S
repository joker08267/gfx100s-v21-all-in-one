/* SPDX-License-Identifier: GPL-2.0-only
 * JPEG ownership checks. No modification of native task flags. Private dispatch
 * frame (72 bytes): phase/handle/job/key/slot/id/descriptor[48].
 * Phase 0 fresh, 1 scaled, 2 header, 3 resize failure, 4 stock.
 */
.syntax unified
.cpu cortex-a7
.arm
.section .guard,"ax"
.global dispatch, checked_header, checked_jpeg, scaled, returned
dispatch:
    sub sp,sp,#84
    mov r2,#0
    str r2,[sp]
    str r0,[sp,#4]
    b resume_dispatch
scaled:
    ldr lr,[fp]
    ldr r1,=0x02306e88
    cmp lr,r1
    bne 1f
    ldr r1,[fp,#8]
    cmp r4,r1
    bne 1f
    cmp r0,#1
    moveq r1,#1
    movne r1,#3
    str r1,[fp,#4]
1:  ldr lr,[r4]
    b resume_scaled
returned:
    mov r7,r0
    ldr r2,[sp]
    cmp r2,#3
    bne 1f
    ldr r2,[r5]
    ldrb r2,[r2,#0xd46]
    sub r2,r2,#14
    cmp r2,#3
    movls r7,#3
1:  b resume_returned
.ltorg
.thumb
.thumb_func
checked_header:
    mov r2,sp
    push {r0-r2,r4-r7,lr}
    mov r4,r2
    ldr r5,[r0]
    ldrb.w r6,[r5,#0xd46]
    subs r6,#14
    cmp r6,#3
    bhi stock_head
    ldr r3,[r4]
    cmp r3,#1
    beq has_frame
    /* A split dispatch begins at 22 with its own native descriptor. */
    cbnz r3,early_fail
    ldrb r3,[r0,#4]
    cmp r3,#0x22
    bne early_fail
has_frame:
    str r5,[r4,#8]
    ldrsh r7,[r5,#0x2c]
    cmp r7,#0
    ble early_fail
    str r7,[r4,#12]
    str r6,[r4,#20]
    bl plane
    str r0,[r4,#16]
    mov r7,r0
    ldr r0,=0x0175a6f0
    add.w r0,r0,r6,lsl #5
    ldr r1,[r0]
    ldr r2,[r7,#32]
    cmp.w r2,r1,lsl #1
    bne early_fail
    ldr r3,[r7,#28]
    cmp r3,r2
    blo early_fail
    cmp.w r3,#32768
    bhi early_fail
    add.w r1,r1,r1,lsl #1
    lsrs r1,#2
    ldr r2,[r7,#36]
    cmp r2,r1
    bne early_fail
    muls r3,r1
    ldr r2,[r7,#24]
    cmp r3,r2
    bne early_fail
    ldr r1,[r7,#40]
    ldr r2,=0x01000002
    cmp r1,r2
    bne early_fail
    add r0,r4,#24
    mov r3,r0
    movs r1,#12
2:  ldr r2,[r7],#4
    str r2,[r3],#4
    subs r1,#1
    bne 2b
    bl check_snapshot
    cmp r0,#1
    beq early_fail
    movs r3,#2
    b save_phase
stock_head:
    movs r3,#4
save_phase:
    str r3,[r4]
    pop {r0-r2,r4-r7,lr}
    ldr pc,=0x02300d04
early_fail:
    pop {r0-r2,r4-r7,lr}
    movs r0,#3
    bx lr
.ltorg

.thumb_func
checked_jpeg:
    mov r3,sp
    push {r0-r2,r4-r7,lr}
    mov r4,r3
    ldr r5,[r0]
    ldrb.w r6,[r5,#0xd46]
    subs r6,#14
    ldr r7,[r4]
    cmp r7,#2
    beq committed
    cmp r6,#3
    bls early_fail
    b forward
committed:
    bl verify_main
    cmp r0,#1
    beq cancel
    b forward
.thumb_func
verify_main:
    push {r3,lr}
    ldr r2,[r4,#8]
    cmp r2,r5
    bne different
    ldrsh r2,[r5,#0x2c]
    ldr r1,[r4,#12]
    cmp r2,r1
    bne different
    ldr r2,[r4,#20]
    cmp r2,r6
    bne different
    bl plane
    ldr r2,[r4,#16]
    cmp r2,r0
    bne different
    add r1,r4,#24
    movs r2,#12
3:  ldr r3,[r1],#4
    ldr r7,[r0],#4
    cmp r3,r7
    bne different
    subs r2,#1
    bne 3b
    add.w r1,r5,#0x3400
    ldr r2,[r4,#56]
    ldr r3,[r1,#0x44]
    cmp.w r2,r3,lsl #1
    bne different
    ldr r2,[r4,#60]
    ldr r3,[r1,#0x40]
    cmp r2,r3
    bne different
    add r0,r4,#24
    bl check_snapshot
    pop {r3,pc}
different:
    movs r0,#1
    pop {r3,pc}
forward:
    pop {r0-r2,r4-r7,lr}
    ldr pc,=0x022f9b40
cancel:
    add r0,r4,#12
    movs r1,#44
    movs r2,#0
    movs r3,#0
    ldr r7,=0x0229255c
    blx r7
    b early_fail
.ltorg
.thumb_func
plane:
    add.w r0,r5,#0x128
    ldrb.w r2,[r5,#0x8ca]
    cmp r2,#1
    bne 1f
    ldrb.w r2,[r5,#0x8cc]
    cmp r2,#0x19
    beq 1f
    cmp r2,#0x1a
    beq 1f
    ldr.w r2,[r5,#0xe64]
    tst r2,#0x400
    bne 1f
    add.w r0,r5,#0x2a8
1:  bx lr
.ltorg
/* Repeat the check at the native get, submit and return boundaries. */
.global check_io, check_submit
.thumb_func
check_io:
    push {r0-r8,lr}
    mov r2,r8
    bl recent
    cmp r0,#1
    pop {r0-r8,lr}
    beq.w io_fail
    tst lr,#0x100
    bne 1f
    ldr pc,=0x022f493c
1:  ldr pc,=0x022f4a74
.thumb_func
check_submit:
    push {r0-r8,lr}
    bl recent
    cmp r0,#1
    pop {r0-r8,lr}
    beq.w give_both
    ldr pc,=0x0229cbc8
.thumb_func
recent:
    ldr r3,[fp]
    ldr r1,=0x02307048
    cmp r3,r1
    bne 2f
    add.w r4,fp,#4
    ldr r3,[r4]
    cmp r3,#2
    bne 2f
    ldr r3,[r4,#16]
    cmp r3,r2
    bne 3f
    ldr r5,[r5]
    ldrb.w r6,[r5,#0xd46]
    subs r6,#14
    b verify_main
2:  movs r0,#0
    bx lr
3:  movs r0,#1
    bx lr
.ltorg
.section .tail,"ax"
.thumb
/* Snapshot only. No registration writes or speculative waits. Require
 * a sufficient-capacity record owned by this job. Fail on any other overlapping
 * record, including a foreign lower interval crossing a 32-bit carry. */
.thumb_func
check_snapshot:
    push {r4-r7,lr}
pool_view:
    push {r0-r3}
    mov r7,r0
    ldrsh r5,[r7,#-12]
    movs r0,#1
    str r0,[sp]
    ldr r4,=0x0399daa0
    ldr r2,=0x039a6c68
    ldr r6,[r2]
    cmp r6,#148
    bhi conflict
    bl scan_pool
    ldr r4,=0x0399fb00
    ldr r2,=0x039a6c68
    ldr r6,[r2,#4]
    cmp.w r6,#512
    bhi conflict
    bl scan_pool
    pop {r0-r7,pc}
scan_pool:
    cbz r6,finish
1:  ldrd r0,r1,[r4,#16]
    ldrd r2,r3,[r7,#8]
    subs r0,r2
    sbcs r1,r3
    bcc below
    cbnz r1,advance
    ldr r2,[r7,#24]
    cmp r0,r2
    bhs advance
    cbnz r0,conflict
    ldr r3,[r4,#32]
    cmp r3,r2
    blo conflict
    ldrsh r3,[r4]
    cmp r3,r5
    bne conflict
    ldr r3,[sp]
    cmp r3,#1
    bne conflict
    str r7,[sp]
    b advance
below:
    adds r1,#1
    bne advance
    ldr r3,[r4,#32]
    adds r0,r3
    bhi conflict
advance:
    adds r4,#56
    subs r6,#1
    bne 1b
finish: bx lr
conflict:
    movs r0,#1
    str r0,[sp]
    pop {r0-r7,pc}
.ltorg


.thumb
io_fail:
    tst lr,#0x100
    beq give_one
give_both:
    ldr r0,[r7,#8]
    ldr r3,=0x02311fb8
    blx r3
    add.w r0,fp,#16
    movs r1,#14
    bl release_key
give_one:
    add.w r0,fp,#16
    movs r1,#44
    bl release_key
    ldr pc,=0x022fa204
.thumb_func
release_key:
    movs r2,#0
    movs r3,#0
    ldr pc,=0x0229255c
.ltorg
