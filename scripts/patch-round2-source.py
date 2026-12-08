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
reports = [report]
path = root / 'src/ios/DevelopmentKit/DevelopmentRuntime.swift'
before = path.read_bytes()
text = before.decode()
corrections = [
    ('let data = try await MinisDevCall.$current.withValue(ticket) {',
     'let data: Any = try await MinisDevCall.$current.withValue(ticket) { () async throws -> Any in'),
    ('guard error.details["errno"] as? Int == ENOENT else { throw error }',
     'guard let code = error.details["errno"] as? Int, code == Int(ENOENT) else { throw error }'),
]
for old, new in corrections:
    assert text.count(old) == 1, 'DevelopmentRuntime source changed; review required: ' + old
    text = text.replace(old, new)
path.write_text(text)
reports.append({
    'path': str(path.relative_to(root)),
    'reason': 'Declare heterogeneous operation result as Any and explicitly unwrap errno; Xcode run 47982236503 errors at lines 78 and 286',
    'beforeSHA256': hashlib.sha256(before).hexdigest(),
    'afterSHA256': hashlib.sha256(path.read_bytes()).hexdigest(),
    'buildVerified': False,
})
evidence.write_text(json.dumps(reports, indent=2) + '\n')
print(json.dumps(reports))
