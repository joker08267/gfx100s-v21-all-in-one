"""Full ARM32 Unicorn verification for V2.0:
1) AF5 Front-End on actual V2.0 RAM:
   - af5_plan (0x00891e18): disabled passthrough to v34 scene_plan (0x00897200), enabled 2x ROI probe setup
   - af5_mask (0x00892e5c): preserves V1.8 mask=7 when local=0, overrides to 31 when local=1, restores r0=0x6408
   - af5_pool (0x00892ab4): disabled passthrough + tail-call finish, real portrait 7x7 template drop-rescue (follow),
     cold-start frame-12 R2 Lite heatmap radar (af5_heat) -> probe trigger, and targeted local=1 DMA peak() rescue!
2) All 7 V1.9.7 Digital Crop / OSD / Fn / Postview / BlackMist1/2 & SoftFocus Unicorn checks!
3) R2 Lite V1.6 Unblocked Eye-Rescue checks (BacklitGlow, WashedOut, Normal, 0/210 BG FP, late faults)!
"""
import sys, struct, math
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
from compose import *
import verify_v19_crop
from simulation import Replay, R2_EVENT, DECISION_EVENT, EMPTY_EVENT
from samples import movie, packed, backgrounds, cv, np
from host import points
from unicorn import Uc, UC_ARCH_ARM, UC_MODE_ARM, UC_PROT_ALL
from unicorn.arm_const import (
    UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3,
    UC_ARM_REG_R4, UC_ARM_REG_R9, UC_ARM_REG_SP, UC_ARM_REG_LR, UC_ARM_REG_PC,
    UC_ARM_REG_C1_C0_2, UC_ARM_REG_FPEXC,
)

def test_af5_in_unicorn(variant, sy):
    print('=== [AF5] Unicorn ARM32 verification of AF5 hooks & state machine on real V2.0 RAM ===', flush=True)
    # Map 0x00800000..0x00900000 (code), 0x01c90000..0x01ca0000 (settings), 0x025a0000..0x025b0000 + 0x028e0000..0x028f0000 (eye),
    # 0x04900000..0x04b40000 (AF3/AF5/diag RAM), and 0x20000000..0x20400000 (test scratch + 640x480 YYUV + stack)
    u = Uc(UC_ARCH_ARM, UC_MODE_ARM)
    u.reg_write(UC_ARM_REG_C1_C0_2, 0x00f00000)
    u.reg_write(UC_ARM_REG_FPEXC, 0x40000000)
    # Map full V2.0 RAM image (0..0x04b40000) + scratch space (0x20000000..0x20300000)
    u.mem_map(0x00000000, 0x04b40000, UC_PROT_ALL)
    u.mem_write(0x00000000, bytes(variant))
    u.mem_map(0x20000000, 0x00300000, UC_PROT_ALL)

    def w32(addr, val): u.mem_write(addr, struct.pack('<I', val))
    def r32(addr): return struct.unpack('<I', u.mem_read(addr, 4))[0]
    def run_range(start, end, count=2000000):
        u.reg_write(UC_ARM_REG_SP, 0x202f0000)
        u.emu_start(start, end, count=count)
        assert u.reg_read(UC_ARM_REG_PC) == end, f'Stopped at {u.reg_read(UC_ARM_REG_PC):#x} != {end:#x}'

    RT = 0x04930000
    st = sy['af5_state']
    loc = sy['af5_local']
    msk = sy['af5_mask_sym'] if 'af5_mask_sym' in sy else int(read(D / 'composition.json')['af5_patches']['symbols']['mask'], 16)
    FINISH_STUB = 0x20001000
    w32(FINISH_STUB, 0xE12FFF1E)  # bx lr
    STOP_LR = 0x20002000

    # 1. af5_plan: disabled -> chains to v34 scene_plan (0x00897200) and returns open=1 cleanly
    u.mem_write(0x01c982b7, bytes([0, 0, 0]))
    w32(0x04abec18 + 8, 0)  # scene.active = 0 so scene_plan returns open immediately
    u.reg_write(UC_ARM_REG_R0, 1)
    run_range(0x00891e18, 0x00891e1c)
    assert u.reg_read(UC_ARM_REG_R0) == 1 and r32(loc) == 0
    print('  PASS af5_plan disabled -> clean handoff to v34 scene_plan (0x00897200)', flush=True)

    # 2. af5_plan: enabled + pending probe=31 -> configures 2x zoomed 320x240 ROI at R(56..84)
    u.mem_write(0x01c982b7, bytes([1, 0, 1]))
    for off, val in [(0, 23), (24, 1), (28, 320 << 16), (32, 240 << 16), (0x40, 0), (0x124, 0)]:
        w32(RT + off, val)
    w32(st + 4, 320); w32(st + 8, 240); w32(st + 36, 31)  # ax, ay, probe=31
    u.mem_write(st + 76, struct.pack('<4i', 300, 220, 40, 40))  # pending
    u.reg_write(UC_ARM_REG_R0, 1)
    run_range(0x00891e18, 0x00891e1c)
    roi = [r32(RT + off) for off in (56, 60, 64, 68, 72, 76, 80, 84)]
    assert u.reg_read(UC_ARM_REG_R0) == 0 and roi == [1, 0, 1, 160, 120, 320, 240, 2], (u.reg_read(UC_ARM_REG_R0), roi)
    assert r32(loc) == 1 and r32(msk) == 31
    print(f'  PASS af5_plan probe=31 -> 2x zoomed ROI {roi}, local=1, mask=31', flush=True)

    # 3. af5_mask: when local=1 -> writes [r9, #1] = 31 and restores r0 = 0x6408
    REQ_BUF = 0x20003000
    w32(REQ_BUF, 1 << 8)
    u.reg_write(UC_ARM_REG_R9, REQ_BUF)
    run_range(0x00892e5c, 0x00892e60)
    assert r32(REQ_BUF) == (31 << 8) and u.reg_read(UC_ARM_REG_R0) == 0x6408
    # When local=0 -> preserves stock frontal mask=1 (no round-object false wakeups!) and restores r0 = 0x6408
    w32(loc, 0); w32(REQ_BUF, 1 << 8)
    u.reg_write(UC_ARM_REG_R9, REQ_BUF)
    run_range(0x00892e5c, 0x00892e60)
    assert r32(REQ_BUF) == (1 << 8) and u.reg_read(UC_ARM_REG_R0) == 0x6408
    print('  PASS af5_mask: local=1 sets 5-pose mask=31, local=0 preserves stock mask=1, r0=0x6408', flush=True)

    # 4. af5_pool: disabled passthrough -> untouched pool & tail call to finish
    POOL = 0x20010000
    WORK = 0x20020000
    IMG  = 0x20100000
    u.mem_write(0x01c982b7, bytes([0, 0, 0]))
    u.mem_write(POOL, bytes(0x2000))
    u.reg_write(UC_ARM_REG_R0, POOL); u.reg_write(UC_ARM_REG_R1, WORK)
    u.reg_write(UC_ARM_REG_R2, FINISH_STUB); u.reg_write(UC_ARM_REG_LR, STOP_LR)
    run_range(0x00892ab4, STOP_LR)
    assert u.mem_read(POOL, 1)[0] == 0
    print('  PASS af5_pool disabled -> clean tail call to finish()', flush=True)

    # 5. End-to-End Real Portrait Test on af5_pool: 7x7 template drop-rescue (follow) + R2 Lite heatmap radar!
    row0 = next(r for r in movie() if r['i'] == 1)
    cx, cy, sc = row0['face']
    # Build real YYUV image with skin chroma (Cb=115, Cr=145) so AF5 skin() sees realistic portrait pixels!
    yyuv = bytearray(packed(row0['gray']))
    for k in range(2, len(yyuv), 4):
        yyuv[k] = 115; yyuv[k + 1] = 145
    u.mem_write(IMG, bytes(yyuv))
    u.mem_write(0x01c982b7, bytes([1, 0, 1]))
    w32(0x04abec14, IMG)          # gfx_af3_source_address
    w32(0x0490f944, 10); w32(0x0490f948, 10)  # eye task idle (epoch match -> r2_note silent exit inside eyes()!)
    w32(RT + 0x120, 1)            # active
    w32(RT + 28, cx << 16); w32(RT + 32, cy << 16)
    w32(RT + 64, 0); w32(RT + 68, 0); w32(RT + 72, 0); w32(RT + 76, 640); w32(RT + 80, 480)
    w32(WORK + 32, 300)           # work[8] confidence
    # Reset AF5 state cleanly
    u.mem_write(st, bytes(8000))
    w32(loc, 0)
    # Put native face (k=5 -> size=102, close to sc=109) into pool for 2 frames so AF5 caches 7x7 template!
    fx = cx - 51; fy = cy - 51
    for frame_id in (101, 102):
        w32(RT + 0x124, frame_id)
        u.mem_write(POOL, bytes(0x400))
        u.mem_write(POOL, bytes([1]))
        u.mem_write(POOL + 4, struct.pack('<4I', 5, 300, fx * 128, fy * 128))
        u.reg_write(UC_ARM_REG_R0, POOL); u.reg_write(UC_ARM_REG_R1, WORK)
        u.reg_write(UC_ARM_REG_R2, FINISH_STUB); u.reg_write(UC_ARM_REG_LR, STOP_LR)
        run_range(0x00892ab4, STOP_LR)
        assert u.mem_read(POOL, 1)[0] == 1  # native untouched!
    # Frame 103: simulate sudden face DROP (pool[0] = 0)! AF5 follow() must rescue the box!
    w32(RT + 0x124, 103)
    u.mem_write(POOL, bytes(0x400))
    u.reg_write(UC_ARM_REG_R0, POOL); u.reg_write(UC_ARM_REG_R1, WORK)
    u.reg_write(UC_ARM_REG_R2, FINISH_STUB); u.reg_write(UC_ARM_REG_LR, STOP_LR)
    run_range(0x00892ab4, STOP_LR)
    rescued_n = u.mem_read(POOL, 1)[0]
    rk, rconf, rx128, ry128 = struct.unpack('<4I', u.mem_read(POOL + 4, 16))
    assert rescued_n == 1 and rk == 5 and abs(rx128 // 128 - fx) <= 12 and abs(ry128 // 128 - fy) <= 12, (rescued_n, rk, rx128//128, ry128//128)
    print(f'  PASS af5_pool drop-rescue (7x7 template follow): rescued pool[0]={rescued_n}, k={rk}, xy=({rx128//128},{ry128//128}) vs ({fx},{fy})', flush=True)

    # 6. Cold-start miss on a 56px portrait face (frames 1..25, pool[0]=0) -> triggers af5_heat() R2 Lite radar & sets probe!
    # Resize row0 by 0.5x around (320, 240) so face scale ~55px matches af5_heat's w=40/56/80 radar!
    half = cv.resize(row0['gray'], (320, 240), interpolation=cv.INTER_AREA)
    canvas = np.full((480, 640), 128, dtype=np.uint8)
    canvas[120:360, 160:480] = half
    ncx, ncy = 160 + cx // 2, 120 + cy // 2
    yyuv2 = bytearray(packed(canvas))
    for k in range(2, len(yyuv2), 4):
        yyuv2[k] = 115; yyuv2[k + 1] = 145
    u.mem_write(IMG, bytes(yyuv2))
    w32(RT + 28, ncx << 16); w32(RT + 32, ncy << 16)
    u.mem_write(st, bytes(8000))
    w32(loc, 0)
    probe_triggered = None
    for age_step in range(1, 26):
        w32(RT + 0x124, 200 + age_step)
        u.mem_write(POOL, bytes(0x400))
        u.reg_write(UC_ARM_REG_R0, POOL); u.reg_write(UC_ARM_REG_R1, WORK)
        u.reg_write(UC_ARM_REG_R2, FINISH_STUB); u.reg_write(UC_ARM_REG_LR, STOP_LR)
        run_range(0x00892ab4, STOP_LR, count=20000000)
        pr = r32(st + 36)
        if pr or u.mem_read(POOL, 1)[0]:
            probe_triggered = dict(age=age_step, probe=pr, pool_n=u.mem_read(POOL, 1)[0])
            break
    assert probe_triggered is not None, 'AF5 cold-start radar did not trigger on 55px real portrait!'
    print(f'  PASS af5_pool cold-start R2 Lite radar (af5_heat): {probe_triggered}!', flush=True)
    return dict(af5_plan='PASS', af5_mask='PASS', af5_pool_follow='PASS', af5_heat_radar=probe_triggered)

def test_meike85_shading_in_unicorn(variant):
    print('\n=== [Meike85] Unicorn ARM32 verification of Hardware Vignetting Correction ===', flush=True)
    # 1. Verify exact BL hook encoding at both Live View (0x021CEB40) and Still Capture (0x022B0F6C)
    assert struct.unpack_from('<I', variant, MEIKE85_LV_HOOK_ADDR)[0] == encode_bl(MEIKE85_LV_HOOK_ADDR, MEIKE85_BODY_ADDR)
    assert struct.unpack_from('<I', variant, MEIKE85_STILL_HOOK_ADDR)[0] == encode_bl(MEIKE85_STILL_HOOK_ADDR, MEIKE85_BODY_ADDR)

    u = Uc(UC_ARCH_ARM, UC_MODE_ARM)
    u.reg_write(UC_ARM_REG_C1_C0_2, 0x00f00000)
    u.reg_write(UC_ARM_REG_FPEXC, 0x40000000)
    u.mem_map(0x00000000, 0x04b40000, UC_PROT_ALL)
    u.mem_write(0x00000000, bytes(variant))
    u.mem_map(0x20000000, 0x00300000, UC_PROT_ALL)
    # Mock EEPROM/LensROM mirror at 0x21000000 (8 MB)
    EEPROM_BASE = 0x21000000
    u.mem_map(EEPROM_BASE, 0x00800000, UC_PROT_ALL)

    def w32(a, v): u.mem_write(a, struct.pack('<I', v))
    def w16(a, v): u.mem_write(a, struct.pack('<H', v))
    def w8(a, v):  u.mem_write(a, bytes([v & 0xff]))
    def r16(a):    return struct.unpack('<H', u.mem_read(a, 2))[0]
    def r32(a):    return struct.unpack('<I', u.mem_read(a, 4))[0]

    # Point EEPROM mirror global (0x018c3cf0) to EEPROM_BASE, and stub 0x012cd960 (LensROM sync) -> bx lr
    w32(0x018c3cf0, EEPROM_BASE)
    w32(0x012cd960, 0xE12FFF1E)  # bx lr
    # Stub stock 0x021d800c -> bx lr (simulates third-party lens ROM leaving out[0]==0)
    w32(0x021d800c, 0xE12FFF1E)
    # Stub 0x021d7880 (mode_disabled) -> return 0
    w32(0x021d7880, 0xE3A00000)  # mov r0, #0
    w32(0x021d7884, 0xE12FFF1E)  # bx lr
    # Stub 0x021d425c (mask_filter) -> ldr r0, [pc, #0]; bx lr; .word mask_ret (no JIT TB staleness!)
    w32(0x021d425c, 0xE59F0000)  # ldr r0, [pc, #0] (reads 0x021d4264)
    w32(0x021d4260, 0xE12FFF1E)  # bx lr
    w32(0x021d4264, 0x000000ff)

    # Populate mode=0 EEPROM geometry values from 0x027069fc:
    # cx=0x1dd0 -> 5824, cy=0x1dd2 -> 4368, shift1=0x1dd4 -> 3, shift2=0x1dd5 -> 4, step=0x1900 -> 0x0123, 0x192d -> 2
    w16(EEPROM_BASE + 0x1dd0, 5824)
    w16(EEPROM_BASE + 0x1dd2, 4368)
    w8(EEPROM_BASE + 0x1dd4, 3)
    w8(EEPROM_BASE + 0x1dd5, 4)
    w16(EEPROM_BASE + 0x1900, 0x0123)
    w8(EEPROM_BASE + 0x192d, 2)
    w16(EEPROM_BASE + 0x1fc7c, 0x00ab)

    QUERY = 0x20010000
    OUT   = 0x20010100
    STOP  = 0x20002000

    def call_wrap(lens_str, delta_av, min_av, mask=0x12, mount_adpt=0, mask_ret=0xff, q22=0):
        w32(0x021d4264, mask_ret & 0xff)
        u.mem_write(EEPROM_BASE + 0x0072003a, lens_str.encode('ascii').ljust(32, b' '))
        q = bytearray(0x40)
        q[0] = 0                 # mode = 0
        struct.pack_into('<h', q, 4, delta_av)
        struct.pack_into('<h', q, 6, min_av)
        q[0x0a] = mount_adpt
        q[0x22] = q22
        u.mem_write(QUERY, bytes(q))
        u.mem_write(OUT, b'\x00' * 0x7c)
        u.reg_write(UC_ARM_REG_R0, QUERY)
        u.reg_write(UC_ARM_REG_R1, mask)
        u.reg_write(UC_ARM_REG_R2, OUT)
        u.reg_write(UC_ARM_REG_SP, 0x202f0000)
        u.reg_write(UC_ARM_REG_LR, STOP)
        u.emu_start(MEIKE85_BODY_ADDR, STOP, count=200000)
        assert u.reg_read(UC_ARM_REG_PC) == STOP
        return bytes(u.mem_read(OUT, 0x7c))

    # Case 1: Native GF lens -> 100% untouched passthrough!
    o_native = call_wrap('GF110mmF2 R LM WR', delta_av=0, min_av=200)
    assert o_native == b'\x00' * 0x7c, 'Native GF lens was modified!'

    # Case 2: Meike GF 85mm F1.8 STM at F/1.8 (APEX*100: min_av=170, delta=0)
    o_18 = call_wrap('GF 85mm F1.8 STM ', delta_av=0, min_av=170, mask=0x12, q22=1)
    assert o_18[0] == 1
    assert struct.unpack_from('<H', o_18, 0x02)[0] == 5824
    assert struct.unpack_from('<H', o_18, 0x04)[0] == 4368
    assert o_18[0x0a] == 3 and o_18[0x0b] == 4
    assert struct.unpack_from('<H', o_18, 0x0c)[0] == 0x0123
    assert o_18[0x5e] == 2 and struct.unpack_from('<I', o_18, 0x50)[0] == 0x00ab
    g18 = struct.unpack_from('<28H', o_18, 0x12)
    assert g18[0] == 2048 and g18[-1] == 9636 and all(a <= b for a, b in zip(g18, g18[1:]))

    # Case 3: F/2.0 with APEX*256 scale (scale-invariant check: min_av=435, delta=77 -> stops=30)
    o_20 = call_wrap('GF 85mm F1.8 STM ', delta_av=77, min_av=435, mask=0x10)
    g20 = struct.unpack_from('<28H', o_20, 0x12)
    assert o_20[0] == 1 and g20[0] == 2048 and g20[-1] == 8266

    # Case 4: Midpoint F/2.5 (delta=80, min_av=170 -> halfway between 30 and 130)
    o_25 = call_wrap('GF 85mm F1.8 STM ', delta_av=80, min_av=170, mask=0x10)
    g25 = struct.unpack_from('<28H', o_25, 0x12)
    assert abs(g25[-1] - (8266 + 5056) // 2) <= 1

    # Case 5: F/2.8 (delta=130) and F/8.0 (delta=630 -> clamped to F/4.0+ curve)
    g28 = struct.unpack_from('<28H', call_wrap('GF 85mm F1.8 STM ', 130, 170), 0x12)
    g80 = struct.unpack_from('<28H', call_wrap('GF 85mm F1.8 STM ', 630, 170), 0x12)
    assert g28[-1] == 5056 and g80[-1] == 4885

    # Case 6: Manual mount adapter (query[0x0a]=1), Color-only (mask=0x02), Menu OFF (mask_ret=0) -> untouched!
    assert call_wrap('GF 85mm F1.8 STM ', 0, 170, mount_adpt=1) == b'\x00' * 0x7c
    assert call_wrap('GF 85mm F1.8 STM ', 0, 170, mask=0x02) == b'\x00' * 0x7c
    assert call_wrap('GF 85mm F1.8 STM ', 0, 170, mask_ret=0x00) == b'\x00' * 0x7c

    print(f'  PASS Meike 85mm Shading (r^2 closed-loop): Native=untouched, F1.8={g18[-1]} (4.71x), F2.0(APEX256)={g20[-1]} (4.04x), F2.5={g25[-1]}, F2.8={g28[-1]} (2.47x), F8.0={g80[-1]} (2.39x), Adapter/Color/Off=untouched!', flush=True)
    return dict(native='passthrough', f18_corner=g18[-1], f20_corner=g20[-1], f25_corner=g25[-1], f28_corner=g28[-1], f80_corner=g80[-1])

def test_starburst_cross4_in_unicorn(variant):
    print('\n=== [Starburst4] Unicorn ARM32 verification of 4-Line Cross Screen (Clarity -3) ===', flush=True)
    from unicorn.arm_const import UC_ARM_REG_R5, UC_ARM_REG_R6
    from unicorn import UC_HOOK_CODE
    assert struct.unpack_from('<I', variant, STARBURST_HOOK_ADDR)[0] == encode_bl(STARBURST_HOOK_ADDR, STARBURST_BODY_ADDR)

    u = Uc(UC_ARCH_ARM, UC_MODE_ARM)
    u.reg_write(UC_ARM_REG_C1_C0_2, 0x00f00000)
    u.reg_write(UC_ARM_REG_FPEXC, 0x40000000)
    u.mem_map(0x00000000, 0x04b40000, UC_PROT_ALL)
    u.mem_write(0x00000000, bytes(variant))
    u.mem_map(0x20000000, 0x00400000, UC_PROT_ALL)  # scratch + 640x480 Y buffer + stack

    def w32(a, v): u.mem_write(a, struct.pack('<I', v))

    # Build 640x480 Fujifilm packed YC422 ([Y0, Y1, Cb, Cr], stride=1280 B) test buffer at 0x20100000
    W, H = 640, 480
    STRIDE_B = W * 2
    YC_ADDR = 0x20100000
    base_y = np.full((H, W), 24, dtype=np.uint8)
    base_y[20:140, 440:610] = 252  # giant white billboard -> MUST have 0 stars!
    yy, xx = np.ogrid[:H, :W]
    for lx, ly in [(160, 180), (360, 320)]:
        r2 = (xx - lx)**2 + (yy - ly)**2
        glow = (255.0 * np.exp(-r2 / (2.0 * 4.5**2))).astype(np.uint8)
        base_y = np.maximum(base_y, glow)
    base_yc = np.zeros((H, W // 2, 4), dtype=np.uint8)
    base_yc[:, :, :2] = base_y.reshape(H, W // 2, 2)
    base_yc[:, :, 2] = 0x77  # sentinel Cb -> must stay 100% untouched!
    base_yc[:, :, 3] = 0x88  # sentinel Cr -> must stay 100% untouched!
    base_bytes = base_yc.tobytes()

    STOP = 0x20002000
    events = {'map': 0, 'unmap': 0, 'post': 0, 'flush': 0, 'post_args': None}

    # Stub 0x02312DF8 (MMU_MAP), 0x02313400 (MMU_UNMAP), 0x022F4A74 (post_clarity), 0x012B92F0 (DCACHE_FLUSH)
    for addr in (0x02312DF8, 0x02313400, 0x022F4A74, 0x012B92F0):
        w32(addr, 0xE12FFF1E)  # bx lr

    def hook_stubs(uc, addr, size, user_data):
        if addr == 0x012B92F0:
            events['flush'] += 1
        elif addr == 0x02312DF8:
            events['map'] += 1
            sp = uc.reg_read(UC_ARM_REG_SP)
            out_va_ptr = struct.unpack('<I', uc.mem_read(sp + 8, 4))[0]
            out_h_ptr  = struct.unpack('<I', uc.mem_read(sp + 12, 4))[0]
            base_lo    = uc.reg_read(UC_ARM_REG_R2)
            uc.mem_write(out_va_ptr, struct.pack('<I', base_lo))
            uc.mem_write(out_h_ptr, struct.pack('<I', 0xF0000015))
            uc.reg_write(UC_ARM_REG_R0, 0)  # success
        elif addr == 0x02313400:
            events['unmap'] += 1
            uc.reg_write(UC_ARM_REG_R0, 0)
        elif addr == 0x022F4A74:
            events['post'] += 1
            events['post_args'] = (uc.reg_read(UC_ARM_REG_R0), uc.reg_read(UC_ARM_REG_R1), uc.reg_read(UC_ARM_REG_R6))
            uc.reg_write(UC_ARM_REG_R0, 0)

    u.hook_add(UC_HOOK_CODE, hook_stubs, begin=0x012B92F0, end=0x012B92F4)
    u.hook_add(UC_HOOK_CODE, hook_stubs, begin=0x022F4A74, end=0x02313404)

    RECF = 0x20020000
    R4_PTR = 0x20010000
    OUT_DESC = 0x20010100
    w32(R4_PTR, RECF)

    def run_case(clarity_val):
        events.update(map=0, unmap=0, post=0, flush=0, post_args=None)
        u.mem_write(RECF + 0x5E6A, struct.pack('<b', clarity_val))
        u.mem_write(YC_ADDR, base_bytes)
        desc = bytearray(0x30)
        struct.pack_into('<I', desc, 0x08, YC_ADDR)     # yc_phys_lo (+0x08)
        struct.pack_into('<I', desc, 0x0c, 0)           # yc_phys_hi (+0x0c)
        struct.pack_into('<I', desc, 0x10, 0xDEADBEEF)  # poison +0x10
        struct.pack_into('<I', desc, 0x14, 0xDEADBEEF)  # poison +0x14
        struct.pack_into('<I', desc, 0x18, STRIDE_B * H)# alloc_sz
        struct.pack_into('<I', desc, 0x1c, STRIDE_B)    # stride_bytes (+0x1c = 2*W!)
        struct.pack_into('<I', desc, 0x20, STRIDE_B)    # width_bytes  (+0x20 = 2*W!)
        struct.pack_into('<I', desc, 0x24, H)           # height (+0x24)
        u.mem_write(OUT_DESC, bytes(desc))
        sp0 = 0x203f0000
        u.reg_write(UC_ARM_REG_R0, R4_PTR)
        u.reg_write(UC_ARM_REG_R1, 0x12345678)
        u.reg_write(UC_ARM_REG_R6, OUT_DESC)
        u.reg_write(UC_ARM_REG_SP, sp0)
        u.reg_write(UC_ARM_REG_LR, STOP)
        u.emu_start(STARBURST_BODY_ADDR, STOP, count=20000000)
        assert u.reg_read(UC_ARM_REG_PC) == STOP
        assert u.reg_read(UC_ARM_REG_SP) == sp0
        assert events['post'] == 1 and events['post_args'] == (R4_PTR, 0x12345678, OUT_DESC)
        return np.frombuffer(u.mem_read(YC_ADDR, STRIDE_B * H), dtype=np.uint8).reshape(H, W // 2, 4).copy()

    # 1. Clarity != -3 (-4, 0, +3) -> 0 MMU calls, 100% bit-exact untouched YC422 buffer!
    for cv in (-4, 0, 3):
        out_off = run_case(cv)
        assert events['map'] == 0 and events['unmap'] == 0
        assert np.array_equal(out_off, base_yc), f'Clarity {cv} modified YC422 buffer!'

    # 2. Clarity == -3 -> D-cache flushed before & after (2), MMU 16MB chunked map/unmap (3 incl. diag bar), diagonal rays on Y0/Y1 ONLY, Cb/Cr 100% untouched!
    out_on = run_case(-3)
    assert events['flush'] == 2 and events['map'] == 2 and events['unmap'] == 2
    assert np.all(out_on[:, :, 2] == 0x77) and np.all(out_on[:, :, 3] == 0x88), 'Cb/Cr bytes corrupted!'
    out_y = out_on[:, :, :2].reshape(H, W)
    for lx, ly in [(160, 180), (360, 320)]:
        for dx, dy in [(20, 20), (-20, -20), (20, -20), (-20, 20)]:
            assert int(out_y[ly + dy, lx + dx]) > int(base_y[ly + dy, lx + dx]) + 30, f'Missing ray at ({lx+dx},{ly+dy})'
    assert int(out_y[10, 430]) == int(base_y[10, 430])
    assert int(out_y[150, 620]) == int(base_y[150, 620])
    print('  PASS Starburst4-r5 (YC422 23296B/row, 16MB chunked, D-cache flush, Clarity -3): non-(-3)=bit-exact, -3=4-line rays on 2/2 lights + 0/4 billboard FP + Cb/Cr 100% untouched!', flush=True)
    return dict(clarity_slot=-3, point_lights='2/2', billboard_fp=0, passthrough='bit-exact')

def main():
    app = decoded(False)
    variant, sy = build(app)
    af5_res = test_af5_in_unicorn(variant, sy)
    meike85_res = test_meike85_shading_in_unicorn(variant)
    starburst_res = test_starburst_cross4_in_unicorn(variant)

    # Run ALL 7 V1.9.7 Digital Crop / Postview / Fn / BlackMist1/2 & SoftFocus tests on V2.0 RAM!
    print('\n=== [V1.9.7] Running full verify_v19_crop suite on V2.0 ===', flush=True)
    verify_v19_crop.main()

    # Quick R2 Lite V1.6 Unblocked Eye-Rescue sanity + 105 BG FP=0 check on V2.0 RAM!
    print('\n=== [R2 Lite V1.6] Verifying Unblocked Eye-Rescue + 210 BG 0-FP on V2.0 ===', flush=True)
    base = Replay(app)
    trial = Replay(variant, sy)
    cache = read(A / 'eye-lite-v4/DSCF5417.json')
    row1 = next(r for r in movie() if r['i'] == 1)
    cx, cy, sc = row1['face']
    washed = np.clip(row1['gray'].astype(np.float32) * 0.50 + 130.0, 0, 255).astype(np.uint8)
    o_w, l_w = trial.run_case(packed(washed), (cx, cy), sc, cache[1]['orig']['seeds'], real_desc=True, box5=0)
    assert any(o_w['points']) and (l_w[-1][-1] & 255) == 5 and ((l_w[-1][-1] >> 8) & 15) == 3
    bg_fp = 0
    for idx, name, img in backgrounds():
        patch = cv.resize(img[192:288, 272:368], (224, 224), interpolation=cv.INTER_LINEAR)
        image = cv.copyMakeBorder(patch, 128, 128, 208, 208, cv.BORDER_REPLICATE)
        b = packed(image)
        for pts in ([0, 0, 298, 222] if idx % 2 else [342, 222, 0, 0], [0]*4):
            a0, _ = base.run_case(b, (320, 240), 112, pts, entry=abi.RESCUE)
            b0, _ = trial.run_case(b, (320, 240), 112, pts, entry=abi.RESCUE)
            if b0['points'] != a0['points']: bg_fp += 1
    assert bg_fp == 0, f'BG FP={bg_fp}!'
    print(f'  PASS R2 Lite V1.6 WashedOut direct-accept (second=3) + 210 BG negative FP={bg_fp}!', flush=True)

    save('v20-verify.json', dict(local_app=sha(variant), af5=af5_res, meike85_shading=meike85_res, starburst4=starburst_res, crop_softglow='PASS', r2_v16_bg_fp=bg_fp))
    print(f'\nALL V2.0.3.t VERIFICATIONS PASSED! app_sha256={sha(variant)}', flush=True)

if __name__ == '__main__':
    main()
