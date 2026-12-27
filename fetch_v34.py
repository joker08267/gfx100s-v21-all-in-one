"""Optional, explicit HTTPS download of the locked public v34 inputs only."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
import json
from pathlib import Path, PurePosixPath
import tempfile
import time
from urllib.error import URLError
from urllib.parse import quote
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parent
LOCK = json.loads((ROOT / 'rebuild/v34.lock.json').read_text(encoding='utf8'))
URL = 'https://raw.githubusercontent.com/xlxsui/gfx100s-firmware/' + LOCK['commit'] + '/'
BINARY = {'third_party/fujimod/sd-boot-v1-xp4-loader.generated.bin',
          'third_party/fujimod/sd-boot-v1-xp4-sd-card-fast-read.generated.bin'}


def download(dest, name, expected):
    path = PurePosixPath(name)
    if (not name.startswith(('assets/', 'scripts/', 'src/', 'third_party/', 'configs/'))
            or '..' in path.parts or '\\' in name or ':' in name
            or (name not in BINARY and name != 'assets/v25/baseline-edits.json.gz'
                and path.suffix.lower() not in {'.py', '.s', '.h', '.c', '.ld', '.json'})):
        raise ValueError('Unexpected dependency path: ' + name)
    req = Request(URL + quote(name), headers={'User-Agent': 'gfx21-source-setup'})
    for attempt in range(3):
        try:
            with urlopen(req, timeout=30) as remote:
                data = remote.read(2 * 1024 * 1024)
            break
        except (URLError, TimeoutError):
            if attempt == 2:
                raise
            time.sleep(1 + attempt)
    if sha256(data).hexdigest() != expected:
        raise ValueError('SHA-256 mismatch for ' + name)
    target = dest / name
    target.parent.mkdir(parents=True, exist_ok=True)
    with target.open('xb') as f:
        f.write(data)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--dest', type=Path, required=True)
    parser.add_argument('--allow-upstream-templates', action='store_true',
                        help='also download the two published compiled FujiMod components')
    args = parser.parse_args()
    if not args.allow_upstream_templates:
        parser.error('v34 needs the two compiled components listed in BUILD.md. No network request made.')
    dest = args.dest.resolve()
    if dest.exists() or dest == ROOT or ROOT in dest.parents:
        parser.error('--dest must be a new directory outside the repository')
    dest.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=dest.parent, prefix='v34-download-') as folder:
        tmp = Path(folder) / 'inputs'
        with ThreadPoolExecutor(max_workers=4) as pool:
            tasks = [pool.submit(download, tmp, name, digest)
                     for name, digest in LOCK['files'].items()]
            for task in tasks:
                task.result()
        if dest.exists():
            raise FileExistsError(dest)
        tmp.rename(dest)
    print(f"Verified {len(LOCK['files'])} dependencies at {LOCK['commit']}")


if __name__ == '__main__':
    main()
