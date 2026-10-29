"""Verify transferred application inputs against a reviewed GitHub Git tree."""
import argparse
import hashlib
import json
from pathlib import Path


def blob_sha(data):
    return hashlib.sha1(b'blob ' + str(len(data)).encode('ascii') + b'\0' + data).hexdigest()


def verify(root, manifest):
    root = Path(root).resolve()
    failures = []
    checked = 0
    for relative, expected in manifest['files'].items():
        path = (root / relative).resolve()
        if not path.is_relative_to(root) or not path.is_file():
            failures.append({'path': relative, 'error': 'missing or outside source root'})
            continue
        data = path.read_bytes()
        matches = blob_sha(data) == expected
        if not matches and b'\0' not in data:
            try:
                data.decode('utf-8')
            except UnicodeDecodeError:
                pass
            else:
                matches = blob_sha(data.replace(b'\r\n', b'\n')) == expected
        if not matches:
            failures.append({'path': relative, 'error': 'Git blob hash mismatch'})
        checked += 1
    return {'github_commit': manifest['commit'], 'github_tree': manifest['tree'],
            'checked': checked, 'expected': len(manifest['files']), 'failures': failures}


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root', type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument('--manifest', type=Path, required=True)
    parser.add_argument('--report', type=Path, required=True)
    args = parser.parse_args()
    result = verify(args.root, json.loads(args.manifest.read_text(encoding='utf-8-sig')))
    args.report.parent.mkdir(parents=True, exist_ok=True)
    args.report.write_text(json.dumps(result, indent=2) + '\n', encoding='utf-8')
    print(json.dumps(result, indent=2))
    raise SystemExit(1 if result['failures'] else 0)
