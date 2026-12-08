#!/usr/bin/env python3
"""Adapt two Swift call sites identified by round-3 macOS compilation."""
import hashlib
import json
from pathlib import Path
import sys

root = Path(sys.argv[1])
changes = [
    ('src/ios/Views/ContentView/Support/MacOS27GlassWorkaround.swift',
     '.minisToolbarBackground(background, for: .navigationBar)',
     '.toolbarBackground(background, for: .navigationBar)'),
    ('src/ios/Views/ContentView/ContentView.swift',
     '                shareLog.info("[Share] .task: cold launch — opening new session \\(target.prefix(16)) for share")',
     '                let shareTargetPrefix = String(target.prefix(16))\n'
     '                shareLog.info("[Share] .task: cold launch — opening new session \\(shareTargetPrefix) for share")'),
]
reports = []
for relative, old, new in changes:
    path = root / relative
    original = path.read_bytes()
    text = original.decode()
    if text.count(old) != 1:
        raise SystemExit(f'Swift call-site anchor changed: {relative}')
    if relative.endswith('MacOS27GlassWorkaround.swift'):
        assert 'if #available(iOS 26.0, *), MacOS27GlassWorkaround.isActive {' in text
    path.write_text(text.replace(old, new))
    reports.append({'path': relative, 'before': hashlib.sha256(original).hexdigest(),
                    'after': hashlib.sha256(path.read_bytes()).hexdigest()})
evidence = root / 'cloud-output/evidence'
evidence.mkdir(parents=True, exist_ok=True)
(evidence / 'swift-call-sites-adapter.json').write_text(json.dumps(reports, indent=2) + '\n')
print(json.dumps(reports, indent=2))
