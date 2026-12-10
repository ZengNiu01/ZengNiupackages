#!/usr/bin/env python3
"""Configure round6 caching without reusing the isolated native build workspace."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil


def replace_once(text, old, new):
    if text.count(old) != 1:
        raise ValueError('Cloud build cache anchor changed: ' + old[:120])
    return text.replace(old, new)


def configure(root):
    target = root / 'scripts/cloud-build.sh'
    text = target.read_text()
    text = replace_once(text, 'rsync -a --exclude .git --exclude cloud-output ./',
                        'rsync -a --exclude .git --exclude cloud-output --exclude .cloud-cache ./')
    text = replace_once(text, 'DERIVED_APP="$OUT/work/app-derived"',
                        'DERIVED_APP="$ROOT/.cloud-cache/xcode/app-derived"')
    text = replace_once(text, 'DERIVED_ENGINE="$OUT/work/engine-derived"',
                        'DERIVED_ENGINE="$ROOT/.cloud-cache/xcode/engine-derived"')
    text = text.replace('$OUT/work/app-packages', '$ROOT/.cloud-cache/swiftpm/app-packages')
    text = text.replace('$OUT/work/engine-packages', '$ROOT/.cloud-cache/swiftpm/engine-packages')
    # Stable mtimes are restored by content, never by assuming sources are unchanged.
    text = replace_once(text, 'COMMON=(-configuration Release',
        'python3 "$ROOT/tools/configure-round6-cache.py" "$ROOT" --timestamps\nCOMMON=(-configuration Release')
    app = '"${COMMON[@]}" build 2>&1 | tee "$OUT/logs/app-build.log"'
    text = replace_once(text, app, app + '\n'
        'mkdir -p "$OUT/work/app-products"\n'
        'rsync -a "$DERIVED_APP/Build/Products/Release-iphoneos/" "$OUT/work/app-products/"\n'
        'python3 "$ROOT/tools/rebuild-vad-ios15.py" --root "$ROOT" '
        '--products "$OUT/work/app-products" '
        '--resolver "$ROOT/.cloud-cache/swiftpm/app-packages/artifacts" '
        '--cache "$ROOT/.cloud-cache/downloads/vad" >"$OUT/logs/vad-rebuild.log" 2>&1')
    engine = '"${COMMON[@]}" build 2>&1 | tee "$OUT/logs/engine-build.log"'
    text = replace_once(text, engine, engine + '\n'
        'mkdir -p "$OUT/work/engine-products"\n'
        'rsync -a "$DERIVED_ENGINE/Build/Products/Release-iphoneos/" "$OUT/work/engine-products/"')
    # Do not thin, sign or replace binaries inside cached DerivedData.
    text = text.replace('"$DERIVED_APP/Build/Products/Release-iphoneos"', '"$OUT/work/app-products"')
    text = text.replace('"$DERIVED_ENGINE/Build/Products/Release-iphoneos"', '"$OUT/work/engine-products"')
    # Resolver-produced locks live outside the fresh work directory now.
    text = replace_once(text, "for path in root.rglob('Package.resolved'):",
        "for path in list(root.rglob('Package.resolved')) + list((out.parent / '.cloud-cache/swiftpm').rglob('Package.resolved')):")
    text = replace_once(text, 'rel=path.relative_to(root);dest=',
        "rel=path.relative_to(root) if path.is_relative_to(root) else Path('cached-resolvers')/path.relative_to(out.parent / '.cloud-cache/swiftpm');dest=")
    target.write_text(text)
    shutil.copyfile(Path(__file__), root / 'tools/configure-round6-cache.py')


def timestamps(root):
    """Preserve mtimes only for byte-identical prepared inputs at the same path."""
    ledger = root / '.cloud-cache/xcode/input-timestamps.json'
    old = json.loads(ledger.read_text()) if ledger.exists() else {}
    current = {}
    restored = 0
    # Includes freshly rebuilt native libraries: identical bytes can reuse Xcode work.
    work = root / 'cloud-output/work/source'
    for base, dirs, files in os.walk(work):
        dirs[:] = sorted(d for d in dirs if d not in ('.git', '.build', 'cloud-output', 'build'))
        for name in sorted(files):
            path = Path(base) / name
            if path.is_symlink() or not path.is_file():
                continue
            key = path.relative_to(work).as_posix()
            with path.open('rb') as stream:
                digest = hashlib.sha256(stream.read()).hexdigest()
            previous = old.get(key, {})
            if previous.get('sha256') == digest and isinstance(previous.get('mtime_ns'), int):
                stamp = previous['mtime_ns']
                os.utime(path, ns=(stamp, stamp))
                restored += 1
            current[key] = {'sha256': digest, 'mtime_ns': path.stat().st_mtime_ns}
    ledger.parent.mkdir(parents=True, exist_ok=True)
    ledger.write_text(json.dumps(current, sort_keys=True) + '\n')
    report = {'files': len(current), 'restoredIdenticalInputs': restored,
              'changedOrNewInputs': len(current) - restored}
    evidence = root / 'cloud-output/evidence/cache-inputs.json'
    evidence.parent.mkdir(parents=True, exist_ok=True)
    evidence.write_text(json.dumps(report, indent=2) + '\n')
    print(json.dumps(report))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('root', type=Path)
    parser.add_argument('--timestamps', action='store_true')
    args = parser.parse_args()
    if args.timestamps:
        timestamps(args.root)
    else:
        configure(args.root)
