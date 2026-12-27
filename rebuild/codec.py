"""Word-aligned compression and host-side verification, with dynamic v34 tables."""
import hashlib
import struct
import zlib

from unicorn import Uc, UC_ARCH_ARM, UC_MODE_ARM, UC_PROT_READ, UC_PROT_WRITE, UC_PROT_EXEC, UC_HOOK_BLOCK
from unicorn import arm_const as arm


BASE = 0xFFF10000
CONFIG = 0x4780
COPY_LOOP = 0x331C
DECODER = 0x3500
FAST_HEADER = 0x2000 + 5100 + 20
FAST_ENTRY = BASE + 0x3380
RAM_ENTRY = BASE + 0x4340
HALT = BASE + 0x4348
RAM_LENGTH = 0x4B30000
STAGE = 0xD000
RECORDS = STAGE + 0x100
PREFIX = 0x5C000
WORD = struct.Struct("<I")


def check(ok, message):
    if not ok:
        raise ValueError(message)


def digest(data):
    return hashlib.sha256(data).hexdigest()


def encode(data, minimum=4):
    """Encode independent word-aligned runs with a 256 KiB history window."""
    words = memoryview(data).cast("I")
    n = len(words)
    previous = {}
    older = [None] * 65536
    encoded = bytearray()
    start = cursor = 0

    def write_token(count, distance):
        nonlocal start
        while cursor - start > 255:
            encoded.extend(WORD.pack(255))
            encoded.extend(data[start * 4:(start + 255) * 4])
            start += 255
        encoded.extend(WORD.pack((distance << 16) | (count << 8) | (cursor - start)))
        encoded.extend(data[start * 4:cursor * 4])

    # Keep multiple candidates on the PC. The camera only needs the single
    # best offset. The original SD experiment uses 16-byte matches.
    check(minimum in (3, 4), "Unsupported minimum match")
    while cursor + minimum <= n:
        key = data[cursor * 4:(cursor + minimum) * 4]
        position = previous.get(key)
        older[cursor & 65535] = position
        previous[key] = cursor
        if position is None or cursor - position > 65535:
            cursor += 1
            continue
        length = minimum
        limit = min(255, n - cursor)
        while length < limit and words[position + length] == words[cursor + length]:
            length += 1
        best = position
        for _ in range(15):
            if length == limit:
                break
            position = older[position & 65535]
            if position is None or cursor - position > 65535:
                break
            if words[position + length] != words[cursor + length]:
                continue
            run = minimum
            while run < limit and words[position + run] == words[cursor + run]:
                run += 1
            if run > length:
                length, best = run, position
        write_token(length, cursor - best)
        cursor += length
        start = cursor
    if start < n:
        cursor = n
        write_token(0, 0)
    return WORD.pack(len(encoded)) + encoded


def records(init, boot):
    """Parse a newly packed standard image before compression."""
    check(len(init) == 41096, 'Unexpected init size')
    check(struct.unpack_from('<II', init, CONFIG + 4) == (len(boot), zlib.crc32(boot)), 'Pair mismatch')
    table = struct.unpack_from('<4I', init, FAST_HEADER)
    stage = struct.unpack_from('<8I', boot, STAGE + 224)
    count, clear = stage[-2:]
    total = (256 + 12 * count + 8 * clear + 31) & ~31
    check(table == (STAGE, 224, 256, total) and total <= 8192, 'Bad layout')
    check(stage[:6] == (0xA306000, total, STAGE, 256, 32, 256), 'Unexpected stage')
    check(WORD.unpack_from(boot, 32)[0] == STAGE, 'Unexpected entry')
    end = RECORDS + count * 12
    copies = list(struct.iter_unpack('<III', boot[RECORDS:end]))
    zeros = list(struct.iter_unpack('<II', boot[end:end + clear * 8]))
    check(not any(boot[end + clear * 8:STAGE + total]), 'Unexpected table padding')
    return copies, zeros


def reference(init, boot):
    """Build the expected full RAM image independently using the freshly built pair."""
    copies, zeros = records(init, boot)
    ram = bytearray(RAM_LENGTH)
    ram[:PREFIX] = boot[:PREFIX]
    sections = [(0, PREFIX)] + zeros
    for dest, source, length in copies:
        check(source + length <= len(boot), "Source outside FFBOOT")
        sections.append((dest, length))
        ram[dest:dest + length] = boot[source:source + length]
    cursor = 0
    for offset, length in sorted(sections):
        check(offset == cursor and length % 32 == 0, "Overlapping or missing RAM range")
        cursor += length
    check(cursor == RAM_LENGTH, "Incomplete RAM coverage")
    size = WORD.unpack_from(init, FAST_HEADER + 12)[0]
    ram[STAGE:STAGE + size] = bytes(size)
    WORD.pack_into(ram, 32, 256)
    return ram


def emulator(init):
    cpu = Uc(UC_ARCH_ARM, UC_MODE_ARM)
    cpu.ctl_set_cpu_model(arm.UC_CPU_ARM_CORTEX_A7)
    # Only loader SRAM is executable. No peripherals or flash are mapped.
    cpu.mem_map(BASE, 0xB000, UC_PROT_READ | UC_PROT_EXEC)
    cpu.mem_write(BASE, init)
    cpu.mem_map(0xFFF2B000, 0x2000, UC_PROT_READ | UC_PROT_WRITE)
    cpu.reg_write(arm.UC_ARM_REG_SP, 0xFFF2D000)
    return cpu


def validate(init, boot, expected, fill, profile=False):
    """Run the actual Fast RAM-entry hook up to the RAM hand-off, not the camera OS."""
    records(init, boot)
    cpu = emulator(init)
    cpu.mem_map(0, RAM_LENGTH, UC_PROT_READ | UC_PROT_WRITE)
    cpu.mem_map(0xA303000, 0x2000, UC_PROT_READ | UC_PROT_WRITE)
    cpu.mem_write(0, boot)
    for pos in range(len(boot), RAM_LENGTH, 0x100000):
        cpu.mem_write(pos, bytes([fill]) * min(RAM_LENGTH - pos, 0x100000))
    slots = 0
    if profile:
        def count_block(_cpu, _pc, size, _data):
            nonlocal slots
            slots += size // 4
        cpu.hook_add(UC_HOOK_BLOCK, count_block)
    cpu.emu_start(FAST_ENTRY, RAM_ENTRY, timeout=120_000_000 if profile else 30_000_000)
    check(cpu.reg_read(arm.UC_ARM_REG_PC) == RAM_ENTRY, "Failed to reach RAM hand-off")
    check(cpu.reg_read(arm.UC_ARM_REG_SP) == 0xFFF2D000, "Stack changed")
    for pos in range(0, RAM_LENGTH, 0x100000):
        part = expected[pos:pos + 0x100000]
        check(cpu.mem_read(pos, len(part)) == part, f"Restored RAM mismatch around {pos:#x}")
    return slots if profile else None


def test_crc_path(init, boot, expected, damage=False):
    """Test the v24 CRC fallback from the point after close, with no cached reader result."""
    records(init, boot)
    cpu = emulator(init)
    # Fast keeps mutable CRC state in the same page as its code.
    cpu.mem_protect(BASE + 0x3000, 0x1000, UC_PROT_READ | UC_PROT_WRITE | UC_PROT_EXEC)
    cpu.mem_protect(BASE + 0xA000, 0x1000, UC_PROT_READ | UC_PROT_WRITE)
    cpu.mem_map(0, RAM_LENGTH, UC_PROT_READ | UC_PROT_WRITE)
    cpu.mem_map(0xA303000, 0x2000, UC_PROT_READ | UC_PROT_WRITE)
    cpu.mem_write(0, boot)
    if damage:
        # Only corrupt an emulator copy, never a file on disk.
        cpu.mem_write(len(boot) - 1, bytes([boot[-1] ^ 1]))
    progress = BASE + 0xA078
    cpu.reg_write(arm.UC_ARM_REG_R5, BASE + CONFIG)
    cpu.reg_write(arm.UC_ARM_REG_R6, progress)
    cpu.reg_write(arm.UC_ARM_REG_R8, len(boot))
    cpu.reg_write(arm.UC_ARM_REG_R10, 0)
    stop = HALT if damage else RAM_ENTRY
    cpu.emu_start(BASE + 0x42B8, stop, timeout=30_000_000)
    check(cpu.reg_read(arm.UC_ARM_REG_PC) == stop, "Unexpected CRC path")
    step, error, _, actual_crc = struct.unpack("<4I", cpu.mem_read(progress, 16))
    if damage:
        check((step, error) == (0xFFFFFFFF, 0x700) and actual_crc != zlib.crc32(boot),
              "Corrupted payload was not rejected by v24")
    else:
        check((step, error, actual_crc) == (6, 0, zlib.crc32(boot)), "CRC failed")
        check(cpu.mem_read(0, RAM_LENGTH) == expected, "RAM mismatch after CRC")


def reject_bad_runs(init):
    """Deliberately malformed streams must stop before any RAM hand-off."""
    for bad in (WORD.pack(3), WORD.pack(0xFFFFFFFC), struct.pack("<II", 4, 1),
                struct.pack("<II", 4, 0x10300), struct.pack("<II", 4, 0x0300),
                struct.pack("<II", 4, 0x0100), WORD.pack(0), struct.pack("<II", 4, 0xFF)):
        cpu = emulator(init)
        cpu.mem_map(0x10000, 0x1000, UC_PROT_READ)
        cpu.mem_write(0x10000, bad)
        cpu.reg_write(arm.UC_ARM_REG_R0, 0x20000)
        cpu.reg_write(arm.UC_ARM_REG_R1, 32)
        cpu.reg_write(arm.UC_ARM_REG_R12, 0x10000)
        cpu.emu_start(BASE + COPY_LOOP, HALT, count=120)
        check(cpu.reg_read(arm.UC_ARM_REG_PC) == HALT, "Invalid stream accepted")
