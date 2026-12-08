#!/usr/bin/env python3
"""Disambiguate agent tool arguments from ApelinCore's configuration JSON."""
import hashlib
import json
from pathlib import Path
import re
import sys

root = Path(sys.argv[1])
paths = [
    'DevKit/Apelin/Packages/ApelinAgent/Sources/ApelinAgent/Tools/ToolRunner.swift',
    'deps/agent-port59/agent-kwwk/overlay/ApelinAgent/Sources/ApelinAgent/Tools/ToolRunner.swift',
]
reports = []
for relative in paths:
    path = root / relative
    original = path.read_bytes()
    text = original.decode()
    assert 'import struct ApelinCore.MemoryStore\n' in text and 'import KWWKAI\n' in text, relative
    text, count = re.subn(r'(?<![\w.])JSONValue\b', 'KWWKAI.JSONValue', text)
    assert count == 8, (relative, count)
    path.write_text(text)
    reports.append({'path': relative, 'qualifiedReferences': count,
                    'before': hashlib.sha256(original).hexdigest(),
                    'after': hashlib.sha256(path.read_bytes()).hexdigest()})
evidence = root / 'cloud-output/evidence'
evidence.mkdir(parents=True, exist_ok=True)
(evidence / 'engine-json-adapter.json').write_text(json.dumps(reports, indent=2) + '\n')
print(json.dumps(reports, indent=2))
