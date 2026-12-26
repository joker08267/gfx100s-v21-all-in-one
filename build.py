"""Compile the portable V2.1 modules and audit the complete build's inputs."""
import argparse
import hashlib
import json
from pathlib import Path
from subprocess import CalledProcessError
import sys
import os
import tempfile

ROOT = Path(__file__).resolve().parent
# Python -I excludes the current directory. Use only the source tree next to this file.
sys.path.insert(0, str(ROOT / 'src'))

# Reference hashes from local source records, not publisher signatures.
DAT_SIZE = 50197040
INPUTS = {
    'GFX100S 2.13': 'ea997915ac5accc79699392b47909bb29506f66ec8d571e5804dd1fb0408fd12',
    'v34 native application (GFX100S 2.12)': 'd3919849a5615fb349715c4f0570673eaa8b502d270cb24eabdaf1d9155da58b',
}


def digest(path):
    if not path.is_file() or path.stat().st_size != DAT_SIZE:
        raise ValueError('Unexpected DAT file or size')
    h = hashlib.sha256()
    with path.open('rb') as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b''):
            h.update(chunk)
    return h.hexdigest()


def audit(path):
    value = digest(path)
    if value != INPUTS['GFX100S 2.13']:
        raise ValueError('DAT does not match the GFX100S 2.13 reference')
    return {
        'firmware_sha256': value,
        'missing_firmware_inputs': [name for name, sha in INPUTS.items() if value != sha],
        'legacy_dependencies': [
            'v34/v25 baseline recipe, separate application input and non-source resources',
            'V2.1 historical packager depends on earlier prebuilt pairs and verification data',
        ],
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('target', choices=('modules', 'audit'),
                        help='audit also checks prerequisites for the historical SD image')
    parser.add_argument('--clang', required=True, type=Path, help='NDK r27d clang executable')
    parser.add_argument('--firmware', type=Path, help='local GFX100S 2.13 DAT, required for audit')
    args = parser.parse_args()
    if args.target == 'audit' and not args.firmware:
        parser.error('audit requires --firmware')
    if not __debug__:
        parser.error('Do not disable checks with -O')
    try:
        # Prevent environment flags from injecting external project headers.
        for name in ('CPATH', 'C_INCLUDE_PATH', 'CPLUS_INCLUDE_PATH', 'OBJC_INCLUDE_PATH',
                     'COMPILER_PATH', 'LIBRARY_PATH', 'GCC_EXEC_PREFIX'):
            os.environ.pop(name, None)
        from package import build_modules
        report = audit(args.firmware) if args.firmware else {}
        clang = args.clang.resolve(strict=True)
        with tempfile.TemporaryDirectory(prefix='gfx21-modules-') as folder:
            report.update(build_modules(Path(folder), clang))
    except (OSError, ValueError, ImportError, CalledProcessError, AssertionError) as exc:
        parser.exit(1, f'Build error: {type(exc).__name__}: {exc}\n')
    report['target'] = args.target
    report['sd_image_built'] = False
    print(json.dumps(report, indent=2))
    if args.target == 'audit' and report['missing_firmware_inputs']:
        print('Module checks passed. Full image blocked by the v34 native input. See README.', file=sys.stderr)
        return 2
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
