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
    text = text.replace(old, new)
    if relative.endswith('/ContentView.swift'):
        start_anchor = '        .task {\n            // [T-p1-delegate-task]'
        end_anchor = '\n        }\n        .onReceive(NotificationCenter.default.publisher(for: .cloudSyncDidFetchChanges))'
        assert text.count(start_anchor) == 1 and text.count(end_anchor) == 1
        start = text.index(start_anchor)
        body_start = start + len('        .task {\n')
        end = text.index(end_anchor, body_start)
        task_body = text[body_start:end]
        task_body = task_body.replace(
            '            sessions = await ChatStore.shared.listSessions().filter { !$0.isChild }',
            '            let loadedSessions: [ChatSession] = await ChatStore.shared.listSessions()\n'
            '            sessions = loadedSessions.filter { session in !session.isChild }')
        task_body = task_body.replace('\\(notificationTarget.prefix(8))', '\\(String(notificationTarget.prefix(8)))')
        method = '\n    @MainActor\n    private func performInitialLoad() async {\n'
        method += '\n'.join(line[4:] if line.startswith('    ') else line for line in task_body.splitlines())
        method += '\n    }\n\n'
        text = text[:start] + '        .task { await performInitialLoad() }' + text[end + len('\n        }'):]
        insertion = '    // MARK: Stored state used by the extension files'
        assert text.count(insertion) == 1
        text = text.replace(insertion, method + insertion)
    path.write_text(text)
    reports.append({'path': relative, 'before': hashlib.sha256(original).hexdigest(),
                    'after': hashlib.sha256(path.read_bytes()).hexdigest()})
evidence = root / 'cloud-output/evidence'
evidence.mkdir(parents=True, exist_ok=True)
(evidence / 'swift-call-sites-adapter.json').write_text(json.dumps(reports, indent=2) + '\n')
print(json.dumps(reports, indent=2))
