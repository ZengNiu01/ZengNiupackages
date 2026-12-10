#!/usr/bin/env python3
"""Patch the verified round-six archive in its isolated cloud checkout."""
import hashlib
import json
import sys
from pathlib import Path

root = Path(sys.argv[1]) if len(sys.argv) > 1 else Path('round6-source')
evidence = []


def update(relative, transform):
    p = root / 'src/ios' / relative
    old = p.read_text()
    new = transform(old)
    assert new != old, relative
    p.write_text(new)
    evidence.append({'path': relative, 'before': hashlib.sha256(old.encode()).hexdigest(),
                     'after': hashlib.sha256(new.encode()).hexdigest()})


def replace(text, old, new, count=1):
    assert text.count(old) == count, (old, text.count(old))
    return text.replace(old, new)


update('Views/Settings/LogManagementView.swift', lambda t: replace(t,
    '        let textView = UITextView(usingTextLayoutManager: true)',
    '''        let textView: UITextView
        if #available(iOS 16.0, *) {
            textView = UITextView(usingTextLayoutManager: true)
        } else {
            textView = UITextView(frame: .zero)
        }'''))
update('Agent/BrowserUse/BrowserSheetView.swift', lambda t: replace(t,
    '.toolbar(isFullscreen ? .hidden : .visible, for: .navigationBar)',
    '.navigationBarHidden(isFullscreen)'))
for relative, count in [('Views/Chat/AIChatView/Toolbar/ChatToolbarHost.swift', 2),
                        ('Views/Chat/ChatInputBar.swift', 1)]:
    update(relative, lambda t, count=count: replace(t,
        '    func sizeThatFits(_ proposal: ProposedViewSize,',
        '    @available(iOS 16.0, *)\n    func sizeThatFits(_ proposal: ProposedViewSize,', count))


def guard_fitting(text):
    # These blocks contain no string literals with unbalanced braces.
    anchor = 'ViewThatFits(in: .horizontal) {'
    offset = 0
    while True:
        start = text.find(anchor, offset)
        if start < 0:
            break
        line_start = text.rfind('\n', 0, start) + 1
        indent = text[line_start:start]
        opening = start + len(anchor) - 1
        depth = 1
        end = opening + 1
        while depth:
            if text[end] == '{': depth += 1
            elif text[end] == '}': depth -= 1
            end += 1
        original = text[start:end]
        fallback_start = original.rfind('\n' + indent + '    VStack(')
        assert fallback_start >= 0
        fallback = original[fallback_start + 1:original.rfind('\n' + indent + '}')]
        # Strip one nested indentation level for the fallback branch.
        fallback = '\n'.join(line[4:] if line.startswith('    ') else line for line in fallback.splitlines())
        replacement = 'if #available(iOS 16.0, *) {\n' + indent + '    ' + original + '\n' + indent + '} else {\n' + fallback + '\n' + indent + '}'
        text = text[:start] + replacement + text[end:]
        offset = start + len(replacement)
    return text


for relative in ['Views/Chat/UserAskCardView.swift', 'Views/Providers/UnifiedModelPicker.swift']:
    update(relative, guard_fitting)


def flow_wrapper(text, name, parameters, arguments, spacing, alignment):
    text = replace(text, f'private struct {name}: Layout {{',
                   f'@available(iOS 16.0, *)\nprivate struct {name}Modern: Layout {{')
    wrapper = f'''
// iOS 15 keeps all children and actions in a non-clipping vertical list.
// iOS 16+ retains the original wrapping algorithm.
private struct {name}<Content: View>: View {{
{parameters}
    private let content: Content
    init({arguments}, @ViewBuilder content: () -> Content) {{
'''
    names = ['hSpacing', 'vSpacing', 'alignment'] if name == 'FlowLayout' else ['spacing']
    for field in names:
        wrapper += f'        self.{field} = {field}\n'
    call = ', '.join(f'{field}: {field}' for field in names)
    wrapper += f'''        self.content = content()
    }}
    @ViewBuilder var body: some View {{
        if #available(iOS 16.0, *) {{
            {name}Modern({call}) {{ content }}
        }} else {{
            VStack(alignment: {alignment}, spacing: {spacing}) {{ content }}
                .frame(maxWidth: .infinity, alignment: {'.trailing' if name == 'FlowLayout' else '.leading'})
        }}
    }}
}}
'''
    if name == 'FlowLayout':
        wrapper = wrapper.replace('alignment: .trailing)', 'alignment: alignment == .trailing ? .trailing : .leading)')
    return text + wrapper


update('Views/Chat/ChatInputBar.swift', lambda t: flow_wrapper(t, 'FlowLayout',
    '    var hSpacing: CGFloat\n    var vSpacing: CGFloat\n    var alignment: HorizontalAlignment',
    'hSpacing: CGFloat = 8, vSpacing: CGFloat = 8, alignment: HorizontalAlignment = .leading',
    'vSpacing', 'alignment'))
update('Views/Chat/AIChatView/Sheets/SubAgentRunDetail.swift', lambda t: flow_wrapper(t, 'ChipFlow',
    '    var spacing: CGFloat', 'spacing: CGFloat = 6', 'spacing', '.leading'))

update('Views/Chat/AssistantBlockView.swift', lambda t: replace(t,
    '                        .fontWeight(.semibold)',
    '                        .font(.body.weight(.semibold))'))
update('Views/Chat/WebPreviewSheet.swift', lambda t: replace(t,
    '        config.preferences.isElementFullscreenEnabled = true',
    '''        if #available(iOS 15.4, *) {
            config.preferences.isElementFullscreenEnabled = true
        }'''))
update('Views/Chat/AIChatView/Sheets/SpeechLanguagePickerSheet.swift', lambda t: replace(t,
    '.language.languageCode?.identifier', '.languageCode', 3))

# Keep the app, all three extensions, engine, package dependencies and binary
# validation on the same minimum. These scripts run only in the isolated copy.
for name in ('cloud-build.sh', 'cloud-prepare.py', 'cloud-package.py'):
    path = root / 'scripts' / name
    old = path.read_text()
    new = old.replace('15.0', '15.1')
    assert new != old, name
    if name == 'cloud-prepare.py':
        new = replace(new, "deployment(app, [target_name], '15.1')",
                      "deployment(app, [target_name], report['deploymentTarget'])")
        # SwiftPM supports a custom minor platform version string.
        new = replace(new, "'.iOS(.v15)'", "'.iOS(\"15.1\")'")
    path.write_text(new)
    evidence.append({'path': 'scripts/' + name,
                     'before': hashlib.sha256(old.encode()).hexdigest(),
                     'after': hashlib.sha256(new.encode()).hexdigest()})

output = root / 'cloud-output/evidence/ios15-additional-availability.json'
output.parent.mkdir(parents=True, exist_ok=True)
output.write_text(json.dumps(evidence, indent=2) + '\n')
print(f'Applied additional iOS 15 compatibility changes to {len(evidence)} source updates')
