#!/usr/bin/env python3
"""Apply reviewed round 2 source corrections after archive verification."""
import hashlib
import json
from pathlib import Path

root = Path('round2-source')
path = root / 'src/ios/Providers/ProviderMigration.swift'
before = path.read_bytes()
text = before.decode()
duplicate = '''  ]
        var result: AnyObject?
        guard SecItemCopyMatching(query as CFDictionary, &result) == errSecSuccess,
              let data = result as? Data,
              let raw = String(data: data, encoding: .utf8) else { return false }
        return raw == rawValue
    }
}
'''
assert text.endswith(duplicate), 'ProviderMigration trailing duplicate changed; review required'
fixed = text[:-len(duplicate)]
assert fixed.endswith('        return raw == rawValue\n    }\n}\n'), 'Expected complete original function and type'
path.write_text(fixed)
report = {
    'path': str(path.relative_to(root)),
    'reason': 'Remove duplicate function tail after the type closing brace; Xcode run 47977647025 syntax errors at lines 321-328',
    'beforeSHA256': hashlib.sha256(before).hexdigest(),
    'afterSHA256': hashlib.sha256(path.read_bytes()).hexdigest(),
    'removedLines': len(duplicate.splitlines()),
    'buildVerified': False,
}
evidence = root / 'cloud-output/evidence/source-corrections.json'
evidence.write_text(json.dumps([report], indent=2) + '\n')
print(json.dumps(report))
