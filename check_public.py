"""Check Git objects reachable from local refs and the index before publishing."""
from pathlib import Path, PurePosixPath
import subprocess

ROOT = Path(__file__).resolve().parent
TEXT = {'.c', '.h', '.s', '.inc', '.ld', '.py', '.json', '.txt', '.md'}
PRIVATE = {'sd-card', 'release-bins', 'verified-pair', 'firmware', 'build', 'dist'}


def git(*args):
    return subprocess.check_output(['git', *args], cwd=ROOT)


def inspect(records, seen):
    for record in records.split(b'\0'):
        if not record:
            continue
        meta, raw = record.split(b'\t', 1)
        mode, role, oid = meta.decode('ascii').split()
        if role != 'blob':  # ls-files --stage uses: mode, oid, stage
            if oid != '0':
                raise ValueError('Conflicted or non-file entry')
            oid = role
        name = raw.decode('utf-8')
        path = PurePosixPath(name.casefold())
        if (mode not in ('100644', '100755') or PRIVATE.intersection(path.parts)
                or (name != '.gitignore' and path.suffix not in TEXT)
                or any(part.endswith(('.bin', '.dat')) for part in path.parts)):
            raise ValueError('Non-source path: ' + name)
        if oid in seen:
            continue
        if int(git('cat-file', '-s', oid)) > 256 * 1024:
            raise ValueError('Review unexpectedly large object: ' + name)
        data = git('cat-file', 'blob', oid)
        if b'\0' in data or data.startswith(b'version https://git-lfs.github.com/spec/'):
            raise ValueError('Binary or LFS content: ' + name)
        data.decode('utf-8')
        seen.add(oid)


def main():
    seen = set()
    if git('rev-parse', '--is-shallow-repository').strip() != b'false':
        raise ValueError('History check requires a full clone')
    inspect(git('ls-files', '--stage', '-z'), seen)
    commits = git('rev-list', '--all').decode().splitlines()
    for commit in commits:
        inspect(git('ls-tree', '-r', '-z', commit), seen)
    print(f'Checked index, {len(commits)} commits and {len(seen)} unique UTF-8 blobs.')


if __name__ == '__main__':
    main()
