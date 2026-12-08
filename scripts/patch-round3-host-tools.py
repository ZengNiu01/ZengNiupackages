#!/usr/bin/env python3
"""Adapt only the FFmpeg build recipe; retain original archive provenance."""
import hashlib
import json
from pathlib import Path
import sys

root = Path(sys.argv[1])
p = root / 'deps/build_ffmpeg.sh'
text = p.read_text()
before = hashlib.sha256(p.read_bytes()).hexdigest()
old = '        --cc="$CC" \\\n'
new = old + '''        --host-cc="$(xcrun --sdk macosx -f clang)" \\
        --host-ld="$(xcrun --sdk macosx -f clang)" \\
        --host-cflags="-target $(uname -m)-apple-macos11 -isysroot $(xcrun --sdk macosx --show-sdk-path) -O2" \\
        --host-ldflags="-target $(uname -m)-apple-macos11 -isysroot $(xcrun --sdk macosx --show-sdk-path) -Wl,-adhoc_codesign" \\
'''
if text.count(old) != 1:
    raise SystemExit('FFmpeg configure anchor changed; review required')
text = text.replace(old, new)
old = '    make -j$(sysctl -n hw.ncpu)\n'
new = '''    # Validate the macOS generator before the expensive parallel iOS build.
    make V=1 ffbuild/bin2c
    file ffbuild/bin2c
    xcrun vtool -show-build ffbuild/bin2c
    codesign --force --sign - ffbuild/bin2c
    codesign --verify --verbose=2 ffbuild/bin2c
    printf 'Minis bin2c host probe\\n' > ffbuild/cloud-host-probe.bin
    ffbuild/bin2c ffbuild/cloud-host-probe.bin ffbuild/cloud-host-probe.c cloud_host_probe
    test -s ffbuild/cloud-host-probe.c
    make -j$(sysctl -n hw.ncpu)
'''
if text.count(old) != 1:
    raise SystemExit('FFmpeg build anchor changed; review required')
text = text.replace(old, new)
p.write_text(text)
evidence = root / 'cloud-output/evidence'
evidence.mkdir(parents=True, exist_ok=True)
report = {'path': 'deps/build_ffmpeg.sh', 'before': before,
          'after': hashlib.sha256(p.read_bytes()).hexdigest(),
          'change': 'Explicit macOS host compiler/SDK, ad-hoc signature and bin2c execution probe; iOS target configuration retained.'}
(evidence / 'host-tools-adapter.json').write_text(json.dumps(report, indent=2) + '\n')
print(json.dumps(report, indent=2))
