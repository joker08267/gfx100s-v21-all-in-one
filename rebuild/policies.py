"""Apply the original timing policy and KCF2 from source to the fresh v34 RAM image."""
from .fast import assemble
from .inputs import sha

entry=0x253dbec
end=0x253e5d4
sites=(0x253df2c,0x253dfcc,0x253e060,0x253e0c8,0x253e174,0x253e20c,0x253e2a0,0x253e308)


def model_app(baseline):
    # Exercise only the effective boost paths. Reuse the final branch body for
    # the two bank-specific boost off cases. All normal and invalid cases are
    # compared to the untouched image. No device I/O.
    a=0x20aece0;b=0x20aedc0
    policy=assemble("""
       push {r4, r5, fp, lr}
       add fp, sp, #12
       cmp r0, #1
       bhi other
       cmp r1, #0
       beq choose
       cmp r1, #2
       bne other
    choose:
       mov r5, r1
       add r4, r0, r0, lsl #1
       lsl r4, r4, #1
       mov r1, #0
       mov r0, #0x130
       bl #0x1021470
       cmp r5, #2
       beq fast
       cmp r0, #0
       bne other
       movw r0, #0x1142
       b read_plain
    fast:
       cmp r0, #1
       beq boost_off
       movw r0, #0x1140
    read_plain:
       add r0, r0, r4
       bl #0x20aecb8
       pop {r4, r5, fp, pc}
    boost_off:
       movw r0, #0x1144
       add r0, r0, r4
       bl #0x20aecb8
       cmp r0, #12
       moveq r0, #30
       pop {r4, r5, fp, pc}
    other:
       mov r0, #0
       pop {r4, r5, fp, pc}
    """,a)
    assert len(policy)<=b-a
    alt=baseline.copy()
    alt[a:a+len(policy)]=policy
    return alt


def apply(ram):
    if sha(ram[entry:end]) != '1e069bba4ffe86f9742c0df658fe9c8c2b3bc4ca93255d71223a641c4ce02e6a':
        raise ValueError('KCF implementation differs from the tested input')
    out = model_app(ram)
    for pc in sites:
        if out[pc:pc+4] != assemble('adds r2,r0,#1', pc):
            raise ValueError('Unexpected KCF operand')
        out[pc:pc+4] = assemble('adds r2,r0,#2', pc)
    if sha(out) != '51708493c551f1f2d47bb064a893bf3a809dd9c5e73cb831b16dfcc007b4fb9a':
        raise ValueError('Timer and KCF combination differs from the reference')
    return out
