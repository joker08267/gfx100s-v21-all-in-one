"""Local component check or complete public reconstruction. No network or device I/O."""
import argparse
from contextlib import redirect_stdout
import hashlib
import io
import json
import os
from pathlib import Path
from subprocess import CalledProcessError
import sys
import tempfile

ROOT = Path(__file__).resolve().parent
sys.path[:0] = [str(ROOT), str(ROOT / 'src')]
from rebuild.inputs import INPUTS, TEMPLATES, LOCK, prepare, rebuild_base, sha

# Comparison data only, not inputs to the composer or the compression algorithm.
EXPECTED = {
    'FFINIT.BIN': 'ccb26f58eecd406ef6911e77eb0b15b19632b834f894a2b88950d7ab8df5fc13',
    'FFBOOT.BIN': '7cad4d90d9f6d24883b44f538b4c59aa6fec8fa11519c4bc078b3d19067f39f8',
}
EXPECTED_V211 = {
    'FFINIT.BIN': '2d3442e3aec2a88d549827915a45275b600b502ad6f858ac91db928433011368',
    'FFBOOT.BIN': '2e1269acc5529325d0d092bd3b488229fb48a1dee4d387ea05dee5698b9f8591',
}


def check_dat(path, version):
    if not path.is_file() or path.stat().st_size != 50197040:
        raise ValueError('Unexpected DAT file or size')
    h = hashlib.sha256()
    with path.open('rb') as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b''):
            h.update(chunk)
    if h.hexdigest() != INPUTS[version]:
        raise ValueError('DAT does not match the GFX100S ' + version + ' reference')
    return h.hexdigest()


def full(args, clang, work, supplied):
    from rebuild import pipeline
    out = args.output.resolve()
    if out == ROOT or ROOT in out.parents or out.exists():
        raise ValueError('Choose a new output directory outside this repository')
    upstream = args.upstream.resolve(strict=True)
    if out == upstream or upstream in out.parents:
        raise ValueError('Keep outputs separate from upstream sources')
    root = work / 'v34'
    compiler = prepare(upstream, root, clang, args.allow_upstream_templates)
    pair = rebuild_base(root, work / 'diagnostic', clang,
                        args.native_dat.resolve(), args.firmware.resolve())
    result, stats = pipeline.pack(pair, root, clang, dat=args.firmware.resolve(), legacy=args.legacy_v211)
    files = dict(zip(pipeline.NAMES, result))
    actual = {name: sha(data) for name, data in files.items()}
    if actual != (EXPECTED_V211 if args.legacy_v211 else EXPECTED):
        raise ValueError('Reference mismatch. No files published. Computed: ' + str(actual))
    report = dict(target='full', verified_dat_sha256=supplied, compiler=compiler, upstream=LOCK['commit'],
                  version='v2.1.1' if args.legacy_v211 else 'v2.1.2-rc.1',
                  required_templates=list(TEMPLATES), source_only=False,
                  previous_release_inputs=[], sd_image_built=True, sha256=actual,
                  sizes={name: len(data) for name, data in files.items()}, **stats)
    # Use a new folder, never overwrite an existing build or card root.
    out.mkdir(parents=True, exist_ok=False)
    for name, data in files.items():
        with (out / name).open('xb') as stream:
            stream.write(data)
        if sha((out / name).read_bytes()) != actual[name]:
            raise OSError('Readback failed: ' + name)
    (out / 'report.json').write_text(json.dumps(report, indent=2) + '\n', encoding='utf8')
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('target', choices=('modules', 'audit', 'full'))
    parser.add_argument('--clang', required=True, type=Path, help='NDK r27d clang executable')
    parser.add_argument('--firmware', type=Path, help='local GFX100S 2.13 DAT')
    parser.add_argument('--native-dat', type=Path, help='local GFX100S 2.12 DAT')
    parser.add_argument('--upstream', type=Path, help='verified v34 dependency directory')
    parser.add_argument('--allow-upstream-templates', action='store_true',
                        help='allow the two pinned third-party compiled loader components')
    parser.add_argument('--output', type=Path, help='new output directory outside the repository')
    parser.add_argument('--legacy-v211', action='store_true', help='reproduce V2.1.1 without the JPEG fix')
    args = parser.parse_args()
    if args.legacy_v211 and args.target != 'full':
        parser.error('--legacy-v211 requires full')
    if not __debug__:
        parser.error('Do not disable checks with -O')
    if args.target in ('audit', 'full') and not args.firmware:
        parser.error('--firmware is required')
    if args.target == 'full' and not (args.native_dat and args.upstream and args.output):
        parser.error('full also requires --native-dat, --upstream and --output')
    if args.target != 'full' and (args.output or args.upstream or args.allow_upstream_templates):
        parser.error('output and upstream options require full')
    for key in ('CPATH', 'C_INCLUDE_PATH', 'CPLUS_INCLUDE_PATH', 'OBJC_INCLUDE_PATH',
                'COMPILER_PATH', 'LIBRARY_PATH', 'GCC_EXEC_PREFIX'):
        os.environ.pop(key, None)
    try:
        supplied = {}
        for version, path in [('2.12', args.native_dat), ('2.13', args.firmware)]:
            if path:
                supplied[version] = check_dat(path, version)
        clang = args.clang.resolve(strict=True)
        with tempfile.TemporaryDirectory(prefix='gfx21-local-') as folder:
            if args.target == 'full':
                log = io.StringIO()
                try:
                    with redirect_stdout(log):
                        report = full(args, clang, Path(folder), supplied)
                except Exception:
                    print(log.getvalue(), file=sys.stderr)
                    raise
            else:
                from package import build_modules
                report = build_modules(Path(folder), clang)
                report.update(target=args.target, sd_image_built=False)
                if args.target == 'audit':
                    report.update(missing_firmware_inputs=sorted(INPUTS.keys() - supplied.keys()),
                                  required_templates=list(TEMPLATES), source_only=False)
        if supplied:
            report['verified_dat_sha256'] = supplied
    except (OSError, ValueError, ImportError, CalledProcessError, AssertionError, RuntimeError) as exc:
        parser.exit(1, f'Build error: {type(exc).__name__}: {exc}\n')
    print(json.dumps(report, indent=2))
    if args.target == 'audit' and report['missing_firmware_inputs']:
        return 2
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
