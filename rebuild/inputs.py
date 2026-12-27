"""Materialize an allow-listed v34 build tree. No release files or previous builds."""
from pathlib import Path
import hashlib
import json
import shutil
import subprocess

from elftools.elf.elffile import ELFFile

HERE = Path(__file__).resolve().parent
PROJECT = HERE.parent
LOCK = json.loads((HERE / 'v34.lock.json').read_text('utf-8'))
INPUTS = {'2.12': 'd3919849a5615fb349715c4f0570673eaa8b502d270cb24eabdaf1d9155da58b',
          '2.13': 'ea997915ac5accc79699392b47909bb29506f66ec8d571e5804dd1fb0408fd12'}
TEMPLATES = tuple(name for name in LOCK['files'] if name.endswith('.bin'))


def sha(data):
    return hashlib.sha256(data).hexdigest()


def prepare(src, dest, clang, allow_templates):
    if not __debug__:
        raise RuntimeError('Enable Python assertions')
    if not allow_templates:
        raise ValueError('The upstream v34 recipe requires two precompiled FujiMod inputs: '
                         + ', '.join(TEMPLATES))
    clang_info = subprocess.check_output([clang, '--version'], encoding='utf8').splitlines()[0]
    if 'clang version 18.0.4' not in clang_info:
        raise RuntimeError('Use the Android NDK r27d compiler')
    dest.mkdir()
    for name, expected in LOCK['files'].items():
        if name.startswith(('/', '\\')) or '..' in Path(name).parts or ':' in name:
            raise ValueError('Invalid dependency path')
        data = (src / name).read_bytes()
        if sha(data) != expected:
            raise ValueError('Unexpected file or line endings: ' + name)
        path = dest / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)

    # The three D34.2-R diagnostic sources are part of this project.
    for file in ('native_eye_window36.c', 'd342_public.h', 'd342_retry.h'):
        shutil.copyfile(PROJECT / 'src/eye_search' / file, dest / 'src/eye_search' / file)

    # Link before extracting the section. The unlinked .o contains relocations.
    elf = dest / 'stage.elf'
    subprocess.run([clang, '--target=armv7-none-eabi', '-mcpu=cortex-a7', '-marm',
                    '-nostdlib', '-fuse-ld=lld', '-Wl,-Ttext=0,-e,gfx_packed_entry',
                    dest / 'src/loader/packed_stage.S', '-o', elf], cwd=dest, check=True)
    with elf.open('rb') as stream:
        stage = ELFFile(stream).get_section_by_name('.text').data()
    if sha(stage) != LOCK['local_stage_sha256']:
        raise ValueError('Local packed_stage.S result differs from reference')
    (dest / 'assets/boot/packed-stage.bin').write_bytes(stage)
    return clang_info


def rebuild_base(root, out, clang, dat212, dat213):
    for version, path in [('2.12', dat212), ('2.13', dat213)]:
        if path.stat().st_size != 50197040 or sha(path.read_bytes()) != INPUTS[version]:
            raise ValueError('Invalid GFX100S ' + version + ' file')
    import sys
    sys.path.insert(0, str(root / 'scripts'))
    try:
        import build_v34
        from build_v25 import build
        build(dat213, dat212, out, str(clang), revision='v34',
              apply_features=build_v34.install_detection)
    finally:
        sys.path.pop(0)
    result = tuple((out / name).read_bytes() for name in ('FFINIT.BIN', 'FFBOOT.BIN'))
    expected = ('123c3e9c9dc0b5559918f5f553bfe0388c73e1a5b8ee515f272dca79a139d311',
                'c9924fb4d8e5c15baf937fd52fc856370295f5da0e129274201b2f48758afd90')
    if tuple(map(sha, result)) != expected:
        raise RuntimeError('Source-built diagnostic baseline differs: ' + str(tuple(map(sha, result))))
    return result
