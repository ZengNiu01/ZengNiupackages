#!/usr/bin/env python3
"""Move availability dispatch out of WidgetBundleBuilder's implicit builder."""
import hashlib
import json
from pathlib import Path
import sys

root = Path(sys.argv[1])
p = root / 'src/ios/AgentWidget/AgentWidgetBundle.swift'
original = p.read_bytes()
text = original.decode()
old = '''    var body: some Widget {
        if #available(iOSApplicationExtension 16.1, *) {
            AgentLiveActivityWidget()
        } else {
            MinisLegacyLaunchWidget()
        }
    }
'''
new = '''    var body: some Widget {
        availableWidgets()
    }

    // Explicit returns disable result-builder inference here. Swift permits
    // distinct opaque return types across a runtime availability boundary.
    private func availableWidgets() -> some Widget {
        if #available(iOSApplicationExtension 16.1, *) {
            return WidgetBundleBuilder.buildBlock(AgentLiveActivityWidget())
        } else {
            return WidgetBundleBuilder.buildBlock(MinisLegacyLaunchWidget())
        }
    }
'''
if text.count(old) != 1:
    raise SystemExit('Widget bundle anchor changed; review required')
p.write_text(text.replace(old, new))
evidence = root / 'cloud-output/evidence'
evidence.mkdir(parents=True, exist_ok=True)
report = {
    'path': str(p.relative_to(root)),
    'before': hashlib.sha256(original).hexdigest(),
    'after': hashlib.sha256(p.read_bytes()).hexdigest(),
    'change': 'Explicit-return availability helper preserves exclusive legacy/Live Activity selection without builder buildEither.'
}
(evidence / 'widget-adapter.json').write_text(json.dumps(report, indent=2) + '\n')
print(json.dumps(report, indent=2))
