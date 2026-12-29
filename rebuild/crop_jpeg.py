# SPDX-License-Identifier: GPL-2.0-only
"""Link the four still-JPEG sections against the exact V2.1.1 application."""
from pathlib import Path
import struct
import subprocess
import tempfile

from elftools.elf.elffile import ELFFile

from .inputs import sha

SRC = Path(__file__).resolve().parents[1] / 'src'
BASELINE = '5adac9ade4cb12f176f662702303ba3930ce4a0f2d19939fd2722864c65e59ef'
SIZES = {14: (10368, 7776), 15: (8960, 6720), 16: (7296, 5472), 17: (5664, 4248)}
# The four bytes following .rsz belong to a retired branch, handled separately.
RANGES = {'.core': (0x03EB8BE4, 540), '.rsz': (0x03EBA5A8, 108),
          '.guard': (0x03EBA670, 628), '.tail': (0x03EBAD08, 224)}

# Destination, exact input instruction, branch type.
SITES = {
    0x022E9228: ('choose', 0xEBBFE05C, 'bl'),
    0x022EFC50: ('cap', 0xEBBFB37B, 'bl'),
    0x02301064: ('cap', 0xEBBF6E76, 'bl'),
    0x022F2A38: ('rawcap', 0xEBBFA7E7, 'bl'),
    0x022CE6D8: ('multi', 0xE5D43D46, 'bl'),
    0x042F5080: ('ratio', 0xEBFFFE5B, 'bl'),
    0x042F4E1C: ('profile', 0xEBFFFEF4, 'bl'),
    0x0229F9C8: ('window', 0x1AFFFFC6, 'bne'),
    0x022F9C80: ('check_io', 0xEBFFEB2D, 'blx'),
    0x022F9D58: ('check_io', 0xEBFFEB45, 'blx'),
    0x022F9D1C: ('check_submit', 0xEBFE8BA9, 'blx'),
    0x02306B2C: ('dispatch', 0xE24DD00C, 'b'),
    0x022F7CA0: ('scaled', 0xE594E000, 'b'),
    0x02306E88: ('returned', 0xE1A07000, 'b'),
    0x02307134: ('checked_header', 0xEBFFE6F2, 'blx'),
    0x02307044: ('checked_jpeg', 0xEBFFCABD, 'blx'),
}


def branch(site, address, kind):
    delta = (address & ~1) - site - 8
    if not -(1 << 25) <= delta < (1 << 25):
        raise ValueError(f'Branch out of range at {site:#x}')
    if kind == 'blx':
        if not address & 1:
            raise ValueError('Expected Thumb entry point')
        op = 0xFA000000 | ((delta & 2) << 23)
    else:
        if address & 3:
            raise ValueError('Unaligned ARM target')
        op = {'b': 0xEA000000, 'bne': 0x1A000000, 'bl': 0xEB000000}[kind]
    return op | ((delta >> 2) & 0xFFFFFF)


def link(clang, destination):
    subprocess.run([clang, '--target=armv7-none-eabi', '-mcpu=cortex-a7', '-marm',
                    '-mfloat-abi=soft', '-nostdlib', '-fuse-ld=lld', '-Wl,-T,crop_jpeg.ld',
                    '-Wl,-e,choose', 'crop_photo.S', 'crop_guard.S', '-o', destination],
                   cwd=SRC, check=True)
    with destination.open('rb') as f:
        elf = ELFFile(f)
        sections = {s.name: (s['sh_addr'], s.data()) for s in elf.iter_sections()
                    if s['sh_flags'] & 2 and s.data_size}
        symbols = {s.name: s['st_value'] for s in elf.get_section_by_name('.symtab').iter_symbols()}
    if sections.keys() != RANGES.keys():
        raise ValueError('Unexpected JPEG sections')
    for name, (address, data) in sections.items():
        start, budget = RANGES[name]
        if address != start or len(data) > budget:
            raise ValueError(f'Invalid JPEG section {name}')
    for entry, _, _ in SITES.values():
        dest = symbols[entry] & ~1
        if not any(a <= dest < a + len(s) for a, s in sections.values()):
            raise ValueError(f'Invalid entry {entry}')
    return sections, symbols


def apply(original, clang):
    if sha(original) != BASELINE:
        raise ValueError('JPEG changes require the original V2.1.1 image')
    with tempfile.TemporaryDirectory() as temp:
        parts, symbols = link(clang, Path(temp) / 'crop_jpeg.elf')
    changes = {}

    def word(addr):
        return struct.unpack_from('<I', original, addr)[0]

    def insert(addr, data):
        if not 0 <= addr < addr + len(data) <= len(original):
            raise ValueError('JPEG change exceeds application range')
        if any(addr < b + len(buf) and b < addr + len(data) for b, buf in changes.items()):
            raise ValueError(f'Overlapping JPEG change at {addr:#x}')
        changes[addr] = data

    # Both legacy painters already exit before the reused space.
    if (word(0x03EB8BD0) != 0xEAF4F562 or word(0x03EBA5A4) != 0xEAFFF8F5
            or word(0x03EBA614) != 0x1A000015 or word(0x03EBA66C) != 0xE8BD8FF0):
        raise ValueError('Unexpected OSD layout')
    insert(0x03EBA614, struct.pack('<I', 0xE1A00000))
    for address, data in parts.values():
        insert(address, data)
    for site, (name, expected, kind) in SITES.items():
        if word(site) != expected:
            raise ValueError(f'Unexpected instruction at {site:#x}')
        insert(site, struct.pack('<I', branch(site, symbols[name], kind)))
    for sid, size in SIZES.items():
        for base, value in zip((0x0175A530, 0x0175A830), size):
            address = base + sid * 32
            if any(original[address:address + 32]):
                raise ValueError(f'Occupied size record {sid}')
            insert(address, struct.pack('<I', value))
    result = bytearray(original)
    count = 0
    for pos, data in changes.items():
        count += sum(a != b for a, b in zip(original[pos:pos + len(data)], data))
        result[pos:pos + len(data)] = data
    return bytes(result), dict(changed=count, sizes=SIZES,
                               sections={k: len(v) for k, (_, v) in parts.items()})
