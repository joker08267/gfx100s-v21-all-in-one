"""Build and inspect standalone ARM code. Never opens a firmware or SD image."""
from pathlib import Path
import hashlib
import json
import re
import subprocess
from elftools.elf.elffile import ELFFile

D = Path(__file__).resolve().parent
EYE = D / 'eye_search'
AF5 = D / 'af5'

# The compiler is supplied by the caller. No private folder, PATH search or downloads.
TOOL = None
AF5_CODE_ADDR  = 0x0085C000
AF5_CODE_LIMIT = 0x00860000
AF5_DATA_ADDR  = 0x04AC0000
AF5_DATA_LIMIT = 0x04B30000
RSZ_HOOK_ADDR     = 0x0229F8E8
RSZ_HOOK_LIMIT    = 0x0229F9A8  # 192 bytes dead Digital Teleconverter block
OSD_BODY_ADDR     = 0x03EB8980
OSD_BODY_LIMIT    = 0x03EB8E00

FN_MAIN_ADDR      = 0x020DF2BC
FN_MAIN_LIMIT     = 0x020DF320
FN_TAIL_ADDR      = 0x020B7194
FN_TAIL_LIMIT     = 0x020B71C0
FN_ALLOW_ADDR     = 0x020E2E60
FN_ALLOW_LIMIT    = 0x020E2E68

POSTVIEW_BODY_ADDR  = 0x03EB8E00
POSTVIEW_BODY_LIMIT = 0x03EB92D0
SOFTGLOW_BODY_ADDR  = 0x03EB92E0
SOFTGLOW_BODY_LIMIT = 0x03EB9600
MEIKE85_BODY_ADDR       = 0x03EB9600
MEIKE85_BODY_LIMIT      = 0x03EB9C30
STARBURST_BODY_ADDR     = 0x03EB9C48
STARBURST_BODY_LIMIT    = 0x03EBA59C


def cc(t, *args):
    subprocess.run([TOOL, '--target=armv7-none-eabi', '-mcpu=cortex-a7', '-mfloat-abi=soft',
                    '-ffreestanding', '-fno-builtin', '-DGFX100S_V25', '-I', EYE, '-I', D,
                    *args], cwd=t, check=True)


def module(t, name, files, addr, end, entry, layout, extra=''):
    (t / 'unit.ld').write_text(f'''
PHDRS {{ code PT_LOAD FLAGS(5); data PT_LOAD FLAGS(6); }}
SECTIONS {{
 {extra}
 .text {addr:#x} : {{ {layout} }} :code
 .bss (NOLOAD) : ALIGN({4096 if extra else 16}) {{ *(.bss*) *(COMMON) }} :data
 /DISCARD/ : {{ *(.ARM.exidx*) *(.comment*) *(.note*) }}
 ASSERT(ADDR(.bss)+SIZEOF(.bss)<={end:#x},"module over budget")
}}''')
    cc(t, '-nostdlib', '-fuse-ld=lld', '-Wl,-T,unit.ld', '-Wl,-e,' + entry, *files, '-o', name + '.elf')
    with (t / (name + '.elf')).open('rb') as f:
        e = ELFFile(f)
        symbols = {s.name: int(s['st_value']) for s in e.get_section_by_name('.symtab').iter_symbols() if s.name}
        assert not any(s.name and s['st_shndx'] == 'SHN_UNDEF' for s in e.get_section_by_name('.symtab').iter_symbols())
        assert all(not a['sh_size'] or not (a['sh_flags'] & 2) or a.name in ('.text', '.bss', '.retry') for a in e.iter_sections())
        assert symbols[entry] == addr
        data = e.get_section_by_name('.text').data()
        bss = e.get_section_by_name('.bss')
        assert addr + len(data) <= end and (not bss or bss['sh_addr'] + bss['sh_size'] <= end)
        if extra:
            return bytearray(data), symbols, int(bss['sh_size']), e.get_section_by_name('.retry').data()
        return bytearray(data), symbols, int(bss['sh_size']) if bss else 0


def link_af5(t):
    af5_elf = t / 'af5.elf'
    subprocess.run([
        str(TOOL), '--target=armv7-none-eabi', '-mcpu=cortex-a7', '-marm', '-mfloat-abi=soft',
        '-Os', '-ffreestanding', '-fno-builtin', '-fno-stack-protector', '-fstack-usage',
        '-nostdlib', '-fuse-ld=lld', '-Wl,-T,' + str(AF5 / 'af5_v34.ld'), '-Wl,-e,af5_pool',
        str(AF5 / 'af5.c'), str(AF5 / 'v34_af5.c'), str(AF5 / 'mask.S'), '-o', str(af5_elf)
    ], cwd=t, check=True)
    with af5_elf.open('rb') as f:
        e = ELFFile(f)
        symtab = list(e.get_section_by_name('.symtab').iter_symbols())
        undefs = [s.name for s in symtab if s.name and s['st_shndx'] == 'SHN_UNDEF']
        assert not undefs, f'Unexpected undefined symbols in AF5: {undefs}'
        af5_syms = {s.name: int(s['st_value']) for s in symtab if s.name}
        sizes = [[seg['p_filesz'], seg['p_memsz']] for seg in e.iter_segments()
                 if seg['p_type'] == 'PT_LOAD']
    target = af5_syms['infer40']
    assert AF5_CODE_ADDR <= target < AF5_CODE_LIMIT and target % 4 == 0
    return target, sizes


def link_imaging(t):
    """Reuse the V2.1 linker scripts, without writing the resulting code to an image."""

    cc(t, '-marm', '-c', D / 'crop_rsz.S', '-o', 'crop_rsz.o')
    (t / 'crop_rsz.ld').write_text(f'''
rsz_resume_0229f80c = 0x0229F80C;
SECTIONS {{
 .text {RSZ_HOOK_ADDR:#x} : {{ *(.text*) }}
 /DISCARD/ : {{ *(.ARM.exidx*) *(.comment*) *(.note*) }}
 ASSERT(. <= {RSZ_HOOK_LIMIT:#x}, "crop_rsz over budget")
}}''')
    cc(t, '-nostdlib', '-fuse-ld=lld', '-Wl,-T,crop_rsz.ld', '-Wl,-e,crop_rsz_hook', 'crop_rsz.o', '-o', 'crop_rsz.elf')
    with (t / 'crop_rsz.elf').open('rb') as f:
        e = ELFFile(f)
        rsz_code = e.get_section_by_name('.text').data()
    assert len(rsz_code) <= RSZ_HOOK_LIMIT - RSZ_HOOK_ADDR

    cc(t, '-O2', '-marm', '-fno-stack-protector', '-fstack-usage', '-c', D / 'crop_osd.c', '-o', 'crop_osd.o')
    (t / 'crop_osd.ld').write_text(f'''
osd_is_hidden      = 0x03C4FF8C;
osd_disp_custom_on = 0x03C50B9C;
osd_get_param      = 0x03C2C734;
osd_get_raw_param  = 0x01F395E8;
osd_rect_x         = 0x03C3D194;
osd_rect_y         = 0x03C3D2B4;
osd_rect_w         = 0x03C3D474;
osd_rect_h         = 0x03C3D594;
osd_scale_x        = 0x03C478B8;
osd_scale_y        = 0x03C47914;
osd_prep_line      = 0x03C31A80;
osd_commit         = 0x03BF6160;
SECTIONS {{
 .text {OSD_BODY_ADDR:#x} : {{ *(.text.draw_crop_box) *(.text*) *(.rodata*) }}
 /DISCARD/ : {{ *(.ARM.exidx*) *(.comment*) *(.note*) }}
 ASSERT(. <= {OSD_BODY_LIMIT:#x}, "crop_osd over budget")
}}''')
    cc(t, '-nostdlib', '-fuse-ld=lld', '-Wl,-T,crop_osd.ld', '-Wl,-e,draw_crop_box', 'crop_osd.o', '-o', 'crop_osd.elf')
    with (t / 'crop_osd.elf').open('rb') as f:
        e = ELFFile(f)
        syms = {s.name: int(s['st_value']) for s in e.get_section_by_name('.symtab').iter_symbols() if s.name}
        assert syms['draw_crop_box'] == OSD_BODY_ADDR
        osd_code = e.get_section_by_name('.text').data()
    assert len(osd_code) <= OSD_BODY_LIMIT - OSD_BODY_ADDR

    cc(t, '-marm', '-c', D / 'crop_fn.S', '-o', 'crop_fn.o')
    (t / 'crop_fn.ld').write_text(f'''
backup_get_01021470   = 0x01021470;
backup_set_01021450   = 0x01021450;
fn_redraw_020df320    = 0x020DF320;
fn_noop_020df328      = 0x020DF328;
can_exec_ret_020e2718 = 0x020E2718;
SECTIONS {{
 .fn_tail  {FN_TAIL_ADDR:#x}  : {{ *(.text.crop_fn_tail) }}
 .fn_main  {FN_MAIN_ADDR:#x}  : {{ *(.text.crop_fn_main) }}
 .fn_allow {FN_ALLOW_ADDR:#x} : {{ *(.text.crop_fn_allow) }}
 /DISCARD/ : {{ *(.ARM.exidx*) *(.comment*) *(.note*) }}
 ASSERT(ADDR(.fn_tail)  + SIZEOF(.fn_tail)  <= {FN_TAIL_LIMIT:#x},  "crop_fn_tail over budget")
 ASSERT(ADDR(.fn_main)  + SIZEOF(.fn_main)  <= {FN_MAIN_LIMIT:#x},  "crop_fn_main over budget")
 ASSERT(ADDR(.fn_allow) + SIZEOF(.fn_allow) <= {FN_ALLOW_LIMIT:#x}, "crop_fn_allow over budget")
}}''')
    cc(t, '-nostdlib', '-fuse-ld=lld', '-Wl,-T,crop_fn.ld', '-Wl,-e,crop_fn_cycle', 'crop_fn.o', '-o', 'crop_fn.elf')
    with (t / 'crop_fn.elf').open('rb') as f:
        e = ELFFile(f)
        fn_tail  = e.get_section_by_name('.fn_tail').data()
        fn_main  = e.get_section_by_name('.fn_main').data()
        fn_allow = e.get_section_by_name('.fn_allow').data()

    cc(t, '-O2', '-marm', '-fno-stack-protector', '-fstack-usage', '-c', D / 'crop_postview.c', '-o', 'crop_postview.o')
    (t / 'crop_postview.ld').write_text(f'''
sem_lock_02311fa8   = 0x02311FA8;
sem_unlock_02311fb8 = 0x02311FB8;
res_alloc_022937a0  = 0x022937A0;
res_free_022927c0   = 0x022927C0;
rsz_disp_022a0b1c   = 0x022A0B1C;
SECTIONS {{
 .text {POSTVIEW_BODY_ADDR:#x} : {{ *(.text.crop_postview_tramp) *(.text.crop_postview_body) *(.text*) *(.rodata*) }}
 /DISCARD/ : {{ *(.ARM.exidx*) *(.comment*) *(.note*) }}
 ASSERT(. <= {POSTVIEW_BODY_LIMIT:#x}, "crop_postview over budget")
}}''')
    cc(t, '-nostdlib', '-fuse-ld=lld', '-Wl,-T,crop_postview.ld', '-Wl,-e,crop_postview_tramp', 'crop_postview.o', '-o', 'crop_postview.elf')
    with (t / 'crop_postview.elf').open('rb') as f:
        e = ELFFile(f)
        pv_symtab = list(e.get_section_by_name('.symtab').iter_symbols())
        assert not [s.name for s in pv_symtab if s.name and s['st_shndx'] == 'SHN_UNDEF']
        pv_syms = {s.name: int(s['st_value']) for s in pv_symtab if s.name}
        assert pv_syms['crop_postview_tramp'] == POSTVIEW_BODY_ADDR
        pv_code = e.get_section_by_name('.text').data()
    assert len(pv_code) <= POSTVIEW_BODY_LIMIT - POSTVIEW_BODY_ADDR

    cc(t, '-O2', '-marm', '-fno-stack-protector', '-fstack-usage', '-c', D / 'clarity_softglow.c', '-o', 'clarity_softglow.o')
    (t / 'clarity_softglow.ld').write_text(f'''
clarity_synth_022ba358 = 0x022BA358;
SECTIONS {{
 .text {SOFTGLOW_BODY_ADDR:#x} : {{ *(.text.clarity_softglow_tramp) *(.text.clarity_softglow_body) *(.text*) *(.rodata*) }}
 /DISCARD/ : {{ *(.ARM.exidx*) *(.comment*) *(.note*) }}
 ASSERT(. <= {SOFTGLOW_BODY_LIMIT:#x}, "clarity_softglow over budget")
}}''')
    cc(t, '-nostdlib', '-fuse-ld=lld', '-Wl,-T,clarity_softglow.ld', '-Wl,-e,clarity_softglow_tramp', 'clarity_softglow.o', '-o', 'clarity_softglow.elf')
    with (t / 'clarity_softglow.elf').open('rb') as f:
        e = ELFFile(f)
        sg_symtab = list(e.get_section_by_name('.symtab').iter_symbols())
        assert not [s.name for s in sg_symtab if s.name and s['st_shndx'] == 'SHN_UNDEF']
        sg_syms = {s.name: int(s['st_value']) for s in sg_symtab if s.name}
        assert sg_syms['clarity_softglow_tramp'] == SOFTGLOW_BODY_ADDR
        sg_code = e.get_section_by_name('.text').data()
    assert len(sg_code) <= SOFTGLOW_BODY_LIMIT - SOFTGLOW_BODY_ADDR

    cc(t, '-O2', '-marm', '-fno-stack-protector', '-fstack-usage', '-c', D / 'lens_shading_meike85.c', '-o', 'lens_shading_meike85.o')
    (t / 'lens_shading_meike85.ld').write_text(f'''
SECTIONS {{
 .text {MEIKE85_BODY_ADDR:#x} : {{ *(.text.meike85_shading_wrap) *(.text*) *(.rodata*) }}
 /DISCARD/ : {{ *(.ARM.exidx*) *(.comment*) *(.note*) }}
 ASSERT(. <= {MEIKE85_BODY_LIMIT:#x}, "lens_shading_meike85 over budget")
}}''')
    cc(t, '-nostdlib', '-fuse-ld=lld', '-Wl,-T,lens_shading_meike85.ld', '-Wl,-e,meike85_shading_wrap', 'lens_shading_meike85.o', '-o', 'lens_shading_meike85.elf')
    with (t / 'lens_shading_meike85.elf').open('rb') as f:
        e = ELFFile(f)
        m85_symtab = list(e.get_section_by_name('.symtab').iter_symbols())
        assert not [s.name for s in m85_symtab if s.name and s['st_shndx'] == 'SHN_UNDEF']
        m85_syms = {s.name: int(s['st_value']) for s in m85_symtab if s.name}
        assert m85_syms['meike85_shading_wrap'] == MEIKE85_BODY_ADDR
        m85_code = e.get_section_by_name('.text').data()
    assert len(m85_code) <= MEIKE85_BODY_LIMIT - MEIKE85_BODY_ADDR

    cc(t, '-Oz', '-mthumb', '-fno-stack-protector', '-fstack-usage', '-c', D / 'starburst_cross4.c', '-o', 'starburst_cross4.o')
    (t / 'starburst_cross4.ld').write_text(f'''
post_clarity_022f4a74 = 0x022F4A74;
SECTIONS {{
 .text {STARBURST_BODY_ADDR:#x} : {{ *(.text.starburst_cross4_tramp) *(.text.starburst_cross4_body) *(.text*) *(.rodata*) }}
 /DISCARD/ : {{ *(.ARM.exidx*) *(.comment*) *(.note*) }}
 ASSERT(. <= {STARBURST_BODY_LIMIT:#x}, "starburst_cross4 over budget")
}}''')
    cc(t, '-nostdlib', '-fuse-ld=lld', '-Wl,-T,starburst_cross4.ld', '-Wl,-e,starburst_cross4_tramp', 'starburst_cross4.o', '-o', 'starburst_cross4.elf')
    with (t / 'starburst_cross4.elf').open('rb') as f:
        e = ELFFile(f)
        sb_symtab = list(e.get_section_by_name('.symtab').iter_symbols())
        assert not [s.name for s in sb_symtab if s.name and s['st_shndx'] == 'SHN_UNDEF']
        sb_syms = {s.name: int(s['st_value']) for s in sb_symtab if s.name}
        assert sb_syms['starburst_cross4_tramp'] == STARBURST_BODY_ADDR
        sb_code = e.get_section_by_name('.text').data()
    assert len(sb_code) <= STARBURST_BODY_LIMIT - STARBURST_BODY_ADDR


def link_eyes(t, target):
    # These layouts describe the v34 build, not a native 2.13 placement.
    start, end, entry = 0x00899000, 0x0089D000, 'gfx_eye_resample'
    retry, limit, main = 0x00898000, 0x00898400, 'gfx_native_eye_missing_retry'
    src = (EYE / 'native_eye_window36.c').read_text(encoding='utf8')
    old = '    d342_report(entry,1,before,d342_slots(output));'
    assert src.count(old) == 1
    call = '    r2_note(descriptor,image,width,height,output,seeds,entry,original_status,roll,(EyeCheck)EYE_SEARCH);'
    prototype = 'typedef int (*EyeCheck)(void *,const void *,u32,u32,u32,const void *,u32,u32);\nextern void r2_note(const u8 *,const u8 *,u32,u32,u16 *,const u16 *,u32,u32,u32,EyeCheck);'
    updated = src.replace(old, old + '\n' + call).replace('#include "d342_retry.h"', '#include "d342_retry.h"\n' + prototype)
    cancel = re.search(r'#define EYE_CANCEL (0x[0-9a-fA-F]+)', (EYE / 'native_eye_flow.c').read_text(encoding='utf8'))[1]
    (t / 'trial.c').write_text(updated, encoding='utf8')
    # Compile the trained tree parameters as C. Check their linked representation below.
    flow_src = (EYE / 'native_eye_flow.c').read_text(encoding='utf8')
    empty = 'volatile EyeRankModel gfx_eye_rank_model = {0};'
    assert flow_src.count(empty) == 1
    full = 'volatile EyeRankModel gfx_eye_rank_model = {\n#include "ranker.inc"\n};'
    (t / 'flow.c').write_text(flow_src.replace(empty, full), encoding='utf8')
    cc(t, '-O2', '-marm', '-fstack-usage', '-c', t / 'flow.c', '-o', 'flow.o')
    cc(t, '-Oz', '-marm', '-fstack-usage', '-c', t / 'trial.c', '-o', 'trial.o')
    clock = 0x012B7148  # v34 diagnostic tick function, used by carry21.
    (t / 'joined.c').write_text(
        f'#define AF5_INFER {target:#x}u\n#define DIAG_TICK {clock}u\n#include "side21.c"\n',
        encoding='utf8')
    cc(t, '-Oz', '-mthumb', '-fno-vectorize', '-fno-slp-vectorize', '-DEYE_CANCEL=' + cancel,
       '-I', D, '-fno-stack-protector', '-fstack-usage', '-c', t / 'joined.c', '-o', 'net.o')
    layout = 'flow.o(.text*) flow.o(.rodata*) flow.o(.data*) flow.o(.bss*)'
    native, fn, _ = module(t, 'flow', ['flow.o'], start, end, entry, layout)
    flow, sy, bss, after = module(t, 'combined', ['trial.o', 'flow.o', 'net.o'], start, end, entry, layout +
            ' FILL(0x00000000); . = ALIGN(4096); *(.text*) *(.rodata*) *(.data*)',
            f'.retry {retry:#x} : {{ trial.o(.text*) trial.o(.rodata*) trial.o(.data*) net.o(.shift_table) net.o(.carry_helper) }} :code')
    offset = sy['gfx_eye_rank_model'] - start
    ranker = flow[offset:offset + 2200]
    assert hashlib.sha256(ranker).hexdigest() == '728575805c3dc0ced8db2a63b2f0ccd347a7d24a5960c1c7f9aa6cf2dd576d00'
    assert all(sy[k] == v for k, v in fn.items() if k.startswith('gfx_'))
    assert flow[:len(native)] == native
    assert sy['r2_note'] & 1 and sy['single'] & 1
    assert sy[main] == retry and sy['work'] == start + 12288
    assert len(flow) <= 12288 and len(after) <= limit - retry and bss <= 4096
    return {'code': len(flow), 'retry': len(after), 'work': bss}


def inspect_elf(path):
    with path.open('rb') as stream:
        elf = ELFFile(stream)
        assert elf['e_machine'] == 'EM_ARM' and elf['e_type'] == 'ET_EXEC'
        missing = [sym.name for sym in elf.get_section_by_name('.symtab').iter_symbols()
                   if sym.name and sym['st_shndx'] == 'SHN_UNDEF']
        if missing:
            raise ValueError(f'{path.stem}: unresolved symbols {missing}')
        sections = [section for section in elf.iter_sections()
                    if section['sh_flags'] & 2 and section['sh_type'] != 'SHT_NOBITS'
                    and section['sh_size']]
        assert sections
        return {sec.name: {'bytes': sec['sh_size'],
                           'sha256': hashlib.sha256(sec.data()).hexdigest()}
                for sec in sections}


def build_modules(t, clang):
    """All outputs are temporary. Hashes refer to linked sections, never a firmware."""
    global TOOL
    if not __debug__:
        raise RuntimeError('Run without -O so that linker and model checks are enabled.')
    TOOL = clang
    version = subprocess.check_output([TOOL, '--version'], encoding='utf8').splitlines()[0]
    if not re.search(r'\bclang version 18\.0\.4\b', version):
        raise ValueError('Expected NDK r27d clang 18.0.4, got ' + version)
    target, sizes = link_af5(t)
    memory = link_eyes(t, target)
    link_imaging(t)
    from rebuild import crop_jpeg
    crop_jpeg.link(clang, t / 'crop_jpeg.elf')
    modules = ['crop_jpeg', 'af5', 'combined', 'crop_rsz', 'crop_osd', 'crop_fn', 'crop_postview',
               'clarity_softglow', 'lens_shading_meike85', 'starburst_cross4']
    sections = {name: inspect_elf(t / (name + '.elf')) for name in modules}
    ref = json.loads((D / 'reference.json').read_text(encoding='utf8'))
    if {k: v['sha256'] for k, v in sections['crop_jpeg'].items()} != ref['crop_jpeg_sha256']:
        raise ValueError('JPEG section digest differs')
    # Only six .text hashes were recorded by the original project. Other
    # comparisons below concern sizes, not byte identity or in-camera behavior.
    for name, expected in ref['text_sha256'].items():
        if sections[name]['.text']['sha256'] != expected:
            raise ValueError('Historical section digest differs for ' + name)
    fn_sizes = {name: row['bytes'] for name, row in sections['crop_fn'].items()}
    if (fn_sizes != ref['crop_fn_bytes'] or sizes != ref['af5_segments']
            or memory != ref['eye_bytes']):
        raise ValueError('Historical memory layout differs')
    return {'compiler': version, 'eye_bytes': memory, 'modules': sections,
            'matching_historical_digests': sorted(ref['text_sha256']),
            'matching_historical_sizes': ['af5', 'combined', 'crop_fn']}
