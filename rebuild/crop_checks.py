# SPDX-License-Identifier: GPL-2.0-only
"""Exercise the linked Fn, shot, crop and JPEG profile code on a PC.

No device calls. Settings, UI events and OS services are simulated. This
test does not execute a physical encoder, a DMA transfer or a card write.
"""
import json
import struct

import unicorn as uc
from unicorn import arm_const as arm

from .crop_jpeg import SIZES

JOB = 0x70000000
SP = JOB + 0x18000
END = SP + 0x1000
LEVEL = 0x01C7373A
GUIDE = LEVEL + 13
RATIO = 0x03ADF084
AUX = 0x03ADF22C
CYCLE = [(2, 14), (0, 15), (3, 16), (1, 17), (None, 0)]


def verify(image, upstream, dat):
    # Use the same verified, local v34 sources and DAT as the main build.
    from gfx_sd.image import FirmwareImage
    cfg = json.loads((upstream / 'configs/gfx100s-2.13.json').read_text('utf8'))
    calibration = bytes(FirmwareImage(dat, cfg).data[0xC0274:0x132274])
    assert len(calibration) == 0x72000
    m = uc.Uc(uc.UC_ARCH_ARM, uc.UC_MODE_ARM)
    m.ctl_set_cpu_model(arm.UC_CPU_ARM_CORTEX_A7)
    m.mem_map(0, 0x5000000)
    m.mem_write(0, image)
    m.mem_map(JOB, 0x20000)
    m.mem_map(0xfff00000, 0x100000)
    m.mem_write(0x4e08000, calibration)
    m.mem_write(0x18c3cf0, struct.pack('<I', 0x4e08000))
    r, w = m.reg_read, m.reg_write
    events = []

    def read(addr, fmt='I'):
        return struct.unpack('<' + fmt, m.mem_read(addr, struct.calcsize('<' + fmt)))

    def byte(addr, value):
        m.mem_write(addr, bytes([value]))

    def service(cpu, pc, size, data):
        key = r(arm.UC_ARM_REG_R0)
        if pc in (0x1021470, 0x1021450):
            addr = {0x294: LEVEL, 0x5a1: GUIDE}[key]
            if pc == 0x1021470:
                w(arm.UC_ARM_REG_R0, read(addr, 'B')[0])
            else:
                byte(addr, r(arm.UC_ARM_REG_R1))
                w(arm.UC_ARM_REG_R0, 0)
        elif pc == 0x2123e70:
            events.append(key)
            w(arm.UC_ARM_REG_R0, 0)
        elif pc == 0x12c8910:
            w(arm.UC_ARM_REG_R0, 0)
        w(arm.UC_ARM_REG_PC, r(arm.UC_ARM_REG_LR))

    for addr in (0x1021470, 0x1021450, 0x2123e70, 0x1328ee4, 0x1328f1c,
                 0x12b8f14, 0x12b8f60, 0x12c8910, 0x2321fe0):
        m.hook_add(uc.UC_HOOK_CODE, service, begin=addr, end=addr)

    def run(pc, *args, end=END):
        for i, value in enumerate(args[:4]):
            w(arm.UC_ARM_REG_R0 + i, value)
        if len(args) > 4:
            m.mem_write(SP, struct.pack('<%dI' % (len(args) - 4), *args[4:]))
        w(arm.UC_ARM_REG_SP, SP)
        w(arm.UC_ARM_REG_LR, END)
        m.emu_start(pc, end, count=180000)
        assert r(arm.UC_ARM_REG_PC) == end, f'Unexpected return at {pc:#x}'
        return r(arm.UC_ARM_REG_R0)

    run(0x42f4a70)
    assert read(0x3adf06d, 'B') == (1,)
    for addr, value in ((0x1c97eb8, 33), (0x1c97f28, 0), (0x1c98445, 0),
                        (0x32bd30c, 0), (0x32bd30d, 0), (GUIDE, 1)):
        byte(addr, value)
    m.mem_write(0x32bd27c, bytes(4))

    def press():
        m.mem_write(SP, struct.pack('<4I', 0, 0, 0, END))
        w(arm.UC_ARM_REG_FP, SP + 12)
        run(0x20df2bc)
        assert events.pop() == 0x50a and not events

    # Capture a size, change the setting with Fn, then finish the first
    # shot. Its crop window must follow its own ID, never the new setting.
    press()
    for level, sid in CYCLE:
        assert read(GUIDE, 'B') == (int(level is None),)
        if level is not None:
            assert read(LEVEL, 'B') == (level,)
        w(arm.UC_ARM_REG_R4, JOB)
        run(0x22e9228, 0, 0, end=0x22e9230)
        assert read(JOB + 0xd46, 'B') == (sid,)
        press()
        fp = SP - 0x100
        m.mem_write(fp - 0x34, struct.pack('<4I', 16, 12, 11648, 8736))
        w(arm.UC_ARM_REG_FP, fp)
        w(arm.UC_ARM_REG_R5, JOB)
        w(arm.UC_ARM_REG_CPSR, r(arm.UC_ARM_REG_CPSR) & ~(1 << 30))  # ordinary still path
        run(0x229f9c8, end=0x229f80c)
        x, y = SIZES.get(sid, (11648, 8736))
        assert read(fp - 0x34, '4I') == (11664 - x, 8748 - y, x, y)
        assert read(JOB + 0xd46, 'B') == (sid,)

    profiles = 0
    p = JOB + 0xa000
    for bank in range(4):
        base = 0x3ae09f0 if bank >= 2 else 0x3adfcac
        for q in range(3):
            for sid, (width, height) in SIZES.items():
                m.mem_write(p, bytes(16))
                assert run(0x42f5058, bank, width, height, 1, q, 0, p) == 0
                assert run(0x42f4de8, bank, width, height, 1, q, 0, p+4, p+8, p+12) == 0
                ratio, main, aux, _ = read(p, '4I')
                slot = 11 + 4 * (3 * (sid - 14) + q)
                assert (ratio, main, aux) == (RATIO + 2*(8+q), base + 20*slot, AUX + 12*slot)
                assert read(main, '4I') == read(base + 20*(8+q), '4I')
                expected = width * height * read(ratio, 'B')[0] // 80
                assert expected and read(main + 16) == (expected,)
                profiles += 1
    return {'fn_transitions': len(CYCLE), 'jpeg_profiles': profiles, 'hardware_tested': False}
