"""In-memory public build from a newly compiled D34.2-R base."""
import struct

from . import codec, fast, policies, compose
from .inputs import sha

NAMES = ('FFINIT.BIN', 'FFBOOT.BIN')
TARGET = '5adac9ade4cb12f176f662702303ba3930ce4a0f2d19939fd2722864c65e59ef'
JPEG_TARGET = '153dcc72b099f0d8b21173b8fd09e94e0cd37d93c1668c2e34e79389763e5296'
STOCK = '0b91216e1c72dfc5a1f4489a2529b4a68db3d1b034fee197f8538d643f6ff17c'


def verify_regions(before, after):
    import numpy as np
    allowed = [(0x00898000, 0x00898400), (0x0089A000, 0x0089C000),
               *compose.ALLOWED_FACE_RANGES, *compose.ALLOWED_AF5_RANGES,
               *compose.ALLOWED_CROP_RANGES]
    changes = np.frombuffer(before, np.uint8) != np.frombuffer(after, np.uint8)
    count = int(changes.sum())
    for start, stop in allowed:
        changes[start:stop] = False
    if changes.any():
        raise ValueError('Changes outside the permitted intervals')
    return count


def pack(base, root, clang, *, dat, legacy=False):
    # gfx_sd is loaded only from the verified temporary upstream source tree.
    from gfx_sd.packing import PackedImage
    fi, fb = base
    original = codec.reference(fi, fb)
    if sha(original) != STOCK:
        raise ValueError('Incompatible diagnostic base')
    encoder = PackedImage(root)
    a, b, old_layout = encoder.pack(bytearray(fi), original)
    assert (a, b) == base
    del a, b
    app = policies.apply(original)
    del original
    trial, info = compose.compose(app, root, clang)
    changed = verify_regions(app, trial)
    if sha(trial) != TARGET:
        raise ValueError('Unexpected application digest')
    target = TARGET
    crop = None
    if not legacy:
        from . import crop_jpeg, crop_checks
        trial, crop = crop_jpeg.apply(trial, clang)
        target = JPEG_TARGET
        if sha(trial) != target:
            raise ValueError('JPEG application digest mismatch')
        crop['checks'] = crop_checks.verify(trial, root, dat)
        import numpy as np
        changed = int(np.count_nonzero(np.frombuffer(app, np.uint8) != np.frombuffer(trial, np.uint8)))
    del app
    x, y, layout = encoder.pack(bytearray(fi), trial)
    assert all(layout[k] == old_layout[k] for k in ('address', 'header', 'records', 'raw_bytes'))
    struct.pack_into('<I', x, codec.FAST_HEADER + 12, layout['size'])
    x, y = bytes(x), bytes(y)
    assert codec.reference(x, y) == trial
    codec.validate(x, y, trial, 0x6B)
    prepared = fast.prepare(x, y, 3)
    init, boot, counts = fast.build(x, y, prepared, 5)
    del prepared
    init, boot = bytes(init), bytes(boot)
    original_cp, original_z = codec.records(x, y)
    packed_cp, packed_z = codec.records(init, boot)
    assert [(d, n) for d, _, n in original_cp] == [(d, n) for d, _, n in packed_cp]
    assert original_z == packed_z
    cursor = codec.PREFIX + 65536 * 4
    for dest, offset, n in reversed(packed_cp):
        assert offset == cursor and offset + 4 <= len(boot)
        cursor += 4 + codec.WORD.unpack_from(boot, offset)[0]
        assert offset + 4 < cursor <= dest and cursor <= len(boot)
    assert 0 <= len(boot) - cursor < 4096 and not any(boot[cursor:])
    checks = fast.verify(init, boot, trial)
    assert checks['one_bit_damage_rejected'] and checks['restored_ram_sha256'] == target
    result = {'baseline': dict(zip(NAMES, map(sha, base))),
              'after_timer_and_kcf': info['app'], 'application': target,
              'parent_application': info['candidate'], 'crop_jpeg': crop,
              'changed_bytes': changed, 'outside_allowed_regions': 0,
              'emulator': checks, 'copies': len(packed_cp), 'zero_ranges': len(packed_z)}
    return (init, boot), result
