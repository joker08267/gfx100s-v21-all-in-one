"""Fast V2 deterministic compression, CRC and local emulation checks."""
from collections import Counter
from pathlib import Path
import random
import struct
import zlib

from keystone import Ks, KS_ARCH_ARM, KS_MODE_ARM
from unicorn import arm_const as arm, UC_PROT_READ, UC_PROT_WRITE, UC_HOOK_BLOCK
from . import codec as v1
from .codec import check, digest, WORD, BASE, PREFIX

CRC_TABLE = 0x3c00
CRC_CORE = BASE + 0x23c8
ASM = Ks(KS_ARCH_ARM, KS_MODE_ARM)


def assemble(source, at):
    return bytes(ASM.asm(source, addr=at)[0])


def crc2(init):
    """Keep the CRC32 contract and comparison. Process two input bytes per step."""
    table = struct.unpack_from('<256I', init, 0x4380)
    check(WORD.unpack_from(init, 0x33f8)[0] == BASE + 0x4380, 'Wrong CRC pointer')
    check(not any(init[CRC_TABLE:0x4000]), 'CRC table would overlap loader')
    table2 = [(n >> 8) ^ table[n & 255] for n in table]
    out = bytearray(init)
    struct.pack_into('<256I', out, CRC_TABLE, *table2)
    # The input assembler source is split around the original v24 tail
    # code. The original unaligned prefix and 0..15 byte tail stay intact.
    prefix, body = Path(__file__).with_name('v24_sd_crc2.s').read_text('utf-8').split('@ BODY')
    half = '''
        uxtb r9, r0
        ubfx r10, r0, #8, #8
        ldr r9, [r8, r9, lsl #2]
        ldr r10, [r3, r10, lsl #2]
        eor r0, r9, r0, lsr #16
        eor r0, r0, r10
    '''
    words = ''.join(f'    eor r0, r0, r{i}\n' + half * 2 for i in range(4, 8))
    header = assemble(prefix, 0x23e8)
    vector = assemble(body.replace('@ EXPAND_FOUR_WORDS', words), 0x2458)
    check(len(header) == 32 and len(vector) == 0x2538 - 0x2458, 'Unexpected CRC code size')
    out[0x23e8:0x23e8 + len(header)] = header
    out[0x2458:0x2538] = vector
    return bytes(out)


def crc_selftest(init, boot):
    """Compare incremental CRCs to zlib for arbitrary starts, splits and tails."""
    cpu = v1.emulator(init)
    cpu.mem_write(BASE + 0x3410, WORD.pack(BASE + 0x4380))
    cpu.mem_map(0, (len(boot)+4095) & ~4095, UC_PROT_READ)
    cpu.mem_write(0, boot)
    rng = random.Random(241213)
    preserved = [getattr(arm, f'UC_ARM_REG_R{i}') for i in range(4, 12)]
    for i, reg in enumerate(preserved):
        cpu.reg_write(reg, 0x12345600+i)
    def run(offset, size, crc):
        cpu.reg_write(arm.UC_ARM_REG_R0, crc ^ 0xffffffff)
        cpu.reg_write(arm.UC_ARM_REG_R1, offset)
        cpu.reg_write(arm.UC_ARM_REG_R2, size)
        cpu.reg_write(arm.UC_ARM_REG_LR, v1.HALT)
        cpu.emu_start(CRC_CORE, v1.HALT, timeout=10000000)
        check(cpu.reg_read(arm.UC_ARM_REG_PC)==v1.HALT, 'CRC did not return')
        check(cpu.reg_read(arm.UC_ARM_REG_SP)==0xfff2d000, 'CRC stack changed')
        check(all(cpu.reg_read(reg)==0x12345600+i for i,reg in enumerate(preserved)), 'CRC clobber')
        return cpu.reg_read(arm.UC_ARM_REG_R0) ^ 0xffffffff
    count = 0
    for start in range(4):
        for n in list(range(81))+[127,128,129,511,512,513,4095,4096,4097,65535,65536,65537]:
            seed = rng.getrandbits(32)
            offset = (rng.randrange(len(boot)-n-8)&~3)+start
            check(run(offset,n,seed)==zlib.crc32(boot[offset:offset+n],seed),
                  f'CRC mismatch offset={offset} length={n}')
            count += 1
    pos = crc = chunks = 0
    while pos < len(boot):
        n = min(len(boot)-pos,rng.choice([512,32768,65536,131072,262144,524288,1048576]))
        crc = run(pos,n,crc)
        pos += n
        chunks += 1
    check(crc==zlib.crc32(boot), 'Streaming CRC mismatch')
    # Measure the marginal cost of a full loop iteration on this binary.
    slots=[]
    cpu.ctl_flush_tb()
    cpu.hook_add(UC_HOOK_BLOCK,lambda cpu,pc,size,data: slots.append(size//4))
    costs=[]
    for size in (4096,4112):
        slots.clear()
        check(run(0,size,0)==zlib.crc32(boot[:size]),'CRC profile mismatch')
        costs.append(sum(slots))
    check(costs[1]>costs[0]>0, 'CRC block counter inactive')
    return dict(cases=count, streaming_chunks=chunks, crc32=f'{crc:08x}',
                crc_slots_per_16_bytes=costs[1]-costs[0])


def literal_runs(stream):
    data = memoryview(stream).cast('I')
    end = len(data)
    p = 1
    while p < end:
        token = data[p]
        n = token & 255
        yield data[p+1:p+1+n], token & ~255
        p += 1+n
    check(p == end, 'Invalid source run')


def prepare(init, boot, minimum):
    streams = []
    frequencies = Counter()
    copies, _ = v1.records(init, boot)
    consumed = PREFIX
    for i in reversed(range(len(copies))):
        dest, source, n = copies[i]
        check(consumed == source, 'Gap in copy table')
        consumed += n
        stream = v1.encode(boot[source:consumed], minimum)
        streams.append((i,dest,stream))
        for words, _ in literal_runs(stream):
            frequencies.update(words)
    check(consumed == len(boot), 'Extra boot data')
    keys = [k for k,n in frequencies.most_common(65536)]
    check(len(keys)==65536, 'Unexpected dictionary size')
    return streams, {key:i for i,key in enumerate(keys)}


def encode_pairs(stream, book, threshold, stats):
    out = bytearray()
    for words, match in literal_runs(stream):
        raw = bytearray()
        def flush_raw(final):
            if raw or final:
                out.extend(WORD.pack((match if final else 0) | (len(raw)//4)))
                out.extend(raw)
                raw.clear()
        if len(words)<2*threshold:
            out.extend(WORD.pack(match | len(words)))
            out.extend(words.cast('B'))
            continue
        start = 0
        while start < len(words):
            cursor, mask, pairs = start, 0, 0
            codes = []
            while cursor < len(words) and len(codes)<32:
                value = words[cursor]
                cursor += 1
                key = book.get(value)
                if key is not None and cursor<len(words) and words[cursor] in book:
                    mask |= 1 << len(codes)
                    value = key | (book[words[cursor]] << 16)
                    cursor += 1
                    pairs += 1
                codes.append(value)
            last = cursor == len(words)
            if pairs >= threshold and pairs * 10 >= 3 * len(codes):
                flush_raw(False)
                out.extend(WORD.pack((match if last else 0) | 128 | len(codes)))
                out.extend(WORD.pack(mask))
                out.extend(struct.pack(f'<{len(codes)}I', *codes))
                stats['paired_words'] += pairs*2
                stats['mask_words'] += 1
                stats['direct_in_mask'] += len(codes)-pairs
            else:
                if len(raw)//4 + cursor-start > 127:
                    flush_raw(False)
                raw.extend(words[start:cursor].cast('B'))
                if last:
                    flush_raw(True)
            start = cursor
    return WORD.pack(len(out))+out


def build(init, boot, prepared, threshold):
    streams, book = prepared
    stats = Counter()
    compact = bytearray(boot[:PREFIX])
    if threshold:
        compact.extend(struct.pack('<65536I', *book))
    for i, dest, stream in streams:
        offset = len(compact)
        encoded = encode_pairs(stream,book,threshold,stats) if threshold else stream
        compact.extend(encoded)
        check(len(compact) <= dest, 'Decode would overlap pending input')
        WORD.pack_into(compact, v1.RECORDS+12*i+4, offset)
    compact.extend(bytes(-len(compact)%4096))
    check(len(compact)<22409216, 'Payload exceeds first experiment')
    fi = bytearray(crc2(init))
    check(not any(fi[v1.DECODER:CRC_TABLE]), 'No room in Fast gap')
    check(fi[v1.COPY_LOOP:v1.COPY_LOOP+16].hex()=='f807bce8f807a0e8201051e2fbffff1a',
          'Unexpected copy loop')
    check(fi[0x3348:0x334c]==assemble('bl #0x259c',0x3348), 'Unexpected clearing loop')
    def asm_file(name):
        return Path(__file__).with_name(name).read_text('utf-8')
    code = asm_file('v24_sd_copy.s')
    # Common short runs can skip the block loop and the generic tail.
    code = code.replace('    subs r5, r5, #0x08000000', '''
    cmp r6, #1
    bls tiny_literal
    subs r5, r5, #0x08000000''', 1)
    code = code.replace('    ands r7, r5, #255', 'match_start:\n    ands r7, r5, #255')
    code = code.replace('    subs r7, r7, #4', '''
    subs r7, r7, #4
    beq four_words''', 1)
    code += '''
tiny_literal:
    ldreq r8, [r1], #4
    streq r8, [r0], #4
    b match_start
four_words:
    ldmia r12!, {r8-r11}
    stmia r0!, {r8-r11}
    b token
'''
    if threshold:
        code = code.replace('    uxtb r6, r5', '    tst r5, #128\n    bne packed_literals\n    uxtb r6, r5')
        code += '\n'+asm_file('v24_sd_pairs.s')
    routine = assemble(code, v1.DECODER)
    zero_at = 0x3800
    clear = assemble(asm_file('v24_sd_zero.s'),zero_at)
    check(v1.DECODER+len(routine)<=zero_at and zero_at+len(clear)<=CRC_TABLE,'Layout')
    fi[v1.DECODER:v1.DECODER+len(routine)] = routine
    fi[zero_at:zero_at+len(clear)] = clear
    fi[v1.COPY_LOOP:v1.COPY_LOOP+4] = assemble(f'b #{v1.DECODER}',v1.COPY_LOOP)
    fi[0x3348:0x334c] = assemble(f'bl #{zero_at}',0x3348)
    struct.pack_into('<II',fi,v1.CONFIG+4,len(compact),zlib.crc32(compact))
    check(len(fi)==len(init), 'FFINIT length changed')
    allowed = [(0x23e8,0x2410),(0x2458,0x253c),(0x331c,0x3320),(0x3348,0x334c),
               (0x3500,0x4000),(0x4784,0x478c)]
    for pos,(before,after) in enumerate(zip(init,fi)):
        if before!=after:
            check(any(a<=pos<b for a,b in allowed), 'Unexpected change to loader')
    return bytes(fi),bytes(compact),dict(stats)


def test_pairs(init,boot):
    """Exercise all mask lengths including 32, both dictionary ends, and guard words."""
    cpu=v1.emulator(init)
    src,dst=0x100000,0x110000
    cpu.mem_map(src,4096,UC_PROT_READ)
    cpu.mem_map(dst,4096,UC_PROT_READ|UC_PROT_WRITE)
    cpu.mem_map(PREFIX,0x40000,UC_PROT_READ)
    cpu.mem_write(PREFIX,boot[PREFIX:PREFIX+0x40000])
    def run(code,output_size,expected):
        cpu.mem_write(src,WORD.pack(len(code))+code)
        cpu.mem_write(dst,b'\xd3'*512)
        cpu.reg_write(arm.UC_ARM_REG_R0,dst)
        cpu.reg_write(arm.UC_ARM_REG_R1,output_size)
        cpu.reg_write(arm.UC_ARM_REG_R12,src)
        stop=BASE+0x332c if expected is not None else v1.HALT
        cpu.emu_start(BASE+v1.COPY_LOOP,stop,count=5000)
        check(cpu.reg_read(arm.UC_ARM_REG_PC)==stop,'Bad mask handling')
        check(cpu.reg_read(arm.UC_ARM_REG_SP)==0xfff2d000,'Mask stack changed')
        check(cpu.mem_read(dst+output_size,32)==b'\xd3'*32,'Overrun')
        if expected is not None:
            check(cpu.mem_read(dst,output_size)==expected,'Mask data mismatch')
    good=0
    for n in range(1,33):
        for pattern in [0,0xffffffff,0x55555555,0xaaaaaaaa]:
            mask=pattern & ((1<<n)-1)
            code=WORD.pack(128+n)+WORD.pack(mask)+WORD.pack(0xffff0000)*n
            pair=boot[PREFIX:PREFIX+4]+boot[PREFIX+0x3fffc:PREFIX+0x40000]
            expected=b''.join(pair if mask&(1<<i) else WORD.pack(0xffff0000) for i in range(n))
            run(code,len(expected),expected)
            good+=1
    bad=[([128],4),([161],4),([129],4),([129,1],8),([129,1,0],4),
         ([129,2,0],4),([130,0,0],8),([0x10381,1,0],8)]
    for values,size in bad:
        run(b''.join(WORD.pack(i) for i in values),size,None)
    return dict(valid_masks=good,invalid_masks=len(bad))


def verify(init,boot,expected,profile=False):
    stats=crc_selftest(init,boot)
    stats.update(test_pairs(init,boot))
    v1.reject_bad_runs(init)
    stats['original_negative_cases']=8
    v1.test_crc_path(init,boot,expected)
    v1.test_crc_path(init,boot,expected,damage=True)
    stats['one_bit_damage_rejected']=True
    slots=v1.validate(init,boot,expected,0xCC,profile)
    stats['restored_ram_bytes']=len(expected)
    stats['restored_ram_sha256']=digest(expected)
    if profile:
        stats['restore_A32_slots']=slots
        stats['bulk_crc_A32_slots_estimate']=stats['crc_slots_per_16_bytes']*(len(boot)//16)
    return stats
