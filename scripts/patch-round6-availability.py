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

# Errors exposed by the next complete Xcode compile (run 9).
def patch(name, replacements):
    def transform(text):
        for old, new in replacements:
            text = replace(text, old, new)
        return text
    update(name, transform)

patch('Views/Chat/AIChatView/Sheets/SpeechLanguagePickerSheet.swift', [
    ('.fontWeight(.semibold)', '.font(.body.weight(.semibold))'),
])
patch('Views/Settings/AppearanceSettingsView.swift', [
    ('.fontWeight(.semibold)', '.font(.body.weight(.semibold))'),
])
patch('Views/Settings/BackupSettingsView.swift', [
    ('.fontWeight(.medium)', '.font(.body.weight(.medium))'),
])
patch('Shared/Config/Confirm/ConfigConfirmSheet.swift', [
    ('.bold()', '.font(.body.bold())'),
    ('.fontWeight(.medium)', '.font(.system(.footnote, design: .monospaced).weight(.medium))'),
])
patch('Views/Providers/ModelGroupDetailView.swift', [
    ('.secondaryAction', '.navigationBarTrailing'),
])
for name in ('KimiDeviceLoginSheet', 'CopilotDeviceLoginSheet'):
    patch('Views/Providers/' + name + '.swift', [
        ('@available(iOS 16.0, *)\nstruct ' + name, 'struct ' + name),
    ])

for name, count in (('Agent/Speech/SpeechRecognitionManager.swift', 6),
                    ('Providers/Voice/VoiceProvider.swift', 1)):
    update(name, lambda t, count=count: replace(t, '.language.languageCode?.identifier', '.languageCode', count))
update('Providers/Voice/SystemVoiceCatalog.swift', lambda t: replace(replace(t,
    '.language.languageCode?.identifier', '.languageCode'),
    '.languageCode.lowercased()', '.languageCode?.lowercased()'))
update('Views/Chat/Voice/VoiceInputPanel.swift', lambda t: replace(t,
    '.language.languageCode?.identifier', '.languageCode', 2))
patch('Views/Chat/Voice/VoiceInputPanel.swift', [
    ('.region?.identifier', '.regionCode'),
    ('loc.language.languageCode.map { current.localizedString(forLanguageCode: $0.identifier) ?? $0.identifier }',
     'loc.languageCode.map { current.localizedString(forLanguageCode: $0) ?? $0 }'),
])
patch('Providers/Voice/VoiceProvider+System.swift', [
    ('recognitionRequest.addsPunctuation = true',
     'if #available(iOS 16.0, *) { recognitionRequest.addsPunctuation = true }'),
])
patch('Shared/EnvVarStore.swift', [
    ('static let keyRegex = /^[A-Za-z][A-Za-z0-9_]*$/',
     'static let keyRegex = try! NSRegularExpression(pattern: "^[A-Za-z][A-Za-z0-9_]*$", options: [])'),
    ('key.wholeMatch(of: keyRegex) != nil',
     'keyRegex.firstMatch(in: key, range: NSRange(key.startIndex..., in: key))?.range == NSRange(key.startIndex..., in: key)'),
])
patch('Agent/Background/BackgroundKeepAliveManager.swift', [
    ('''        UNUserNotificationCenter.current().setBadgeCount(total) { err in
            if let err {
                logger.error("[Badge] setBadgeCount failed: \\(err.localizedDescription)")
            }
        }''', '''        if #available(iOS 16.0, *) {
            UNUserNotificationCenter.current().setBadgeCount(total) { err in
                if let err {
                    logger.error("[Badge] setBadgeCount failed: \\(err.localizedDescription)")
                }
            }
        } else {
            Task { @MainActor in
                UIApplication.shared.applicationIconBadgeNumber = total
            }
        }'''),
    ('Color.orange.gradient',
     'LinearGradient(colors: [Color.orange, Color.orange.opacity(0.6)], startPoint: .top, endPoint: .bottom)'),
])

# ToolbarContentBuilder's optional/either branches require iOS 16. Keep
# ToolbarItems unconditional; ViewBuilder inside each item works on iOS 15.
def conditional_toolbar(name, condition):
    path = root / 'src/ios' / name
    old = path.read_text()
    lines = old.splitlines(keepends=True)
    matches = [i for i, line in enumerate(lines)
               if line.strip() == 'if ' + condition + ' {'
               and i + 1 < len(lines) and lines[i+1].lstrip().startswith('ToolbarItem(')]
    assert len(matches) == 1, (name, condition, matches)
    i = matches[0]
    indent = lines[i][:len(lines[i]) - len(lines[i].lstrip())]
    end = next(j for j in range(i+2, len(lines)) if lines[j] == indent + '}\n')
    if end == i + 2:  # Single-line ToolbarItem content, e.g. trailing().
        inline = lines[i+1].strip()
        header, content = inline.split(' { ', 1)
        assert content.endswith(' }'), name
        new_lines = [indent + header + ' {\n',
                     indent + '    if ' + condition + ' {\n',
                     indent + '        ' + content[:-2] + '\n',
                     indent + '    }\n', indent + '}\n']
    else:
        assert lines[end-1] == indent + '    }\n', name
        item = lines[i+1][4:]
        body = lines[i+2:end-1]
        new_lines = [item, indent + '    if ' + condition + ' {\n', *body,
                     indent + '    }\n', indent + '}\n']
    new = ''.join(lines[:i] + new_lines + lines[end+1:])
    path.write_text(new)
    evidence.append({'path': 'src/ios/' + name,
                     'before': hashlib.sha256(old.encode()).hexdigest(),
                     'after': hashlib.sha256(new.encode()).hexdigest()})

for name, condition in (
    ('Views/Chat/AIChatView/Toolbar/ChatToolbarHost.swift', 'showsTrailing'),
    ('Views/Settings/LogManagementView.swift', '!vm.logFiles.isEmpty && tab == "logs"'),
    ('Views/Skills/SkillsManagementView.swift', 'hasChanges'),
    ('Views/Settings/MemoryManagementView.swift', 'showsForceSync'),
    ('Views/Chat/SessionMemoryView.swift', 'fileURL != nil'),
    ('Views/Settings/RcloneAddServerView.swift', 'connectedRemote != nil'),
    ('Views/Settings/BackupHistoryDetailView.swift', '!isLive'),
    ('Views/Providers/ProviderInstancesView.swift', '!store.instances.isEmpty'),
):
    conditional_toolbar(name, condition)

patch('Views/Providers/UnifiedModelPicker.swift', [
    ('''        if isMulti {
            ToolbarItem(placement: .navigationBarLeading) {
                Button("Cancel") { dismiss() }
            }
            ToolbarItem(placement: .navigationBarTrailing) {
                Button("Add (\\(selectedEntryIds.count))") {
                    config.onAddMulti?(selectedEntryIds)
                    dismiss()
                }
                .font(.body.weight(.semibold))
                .disabled(selectedEntryIds.isEmpty)
            }
        } else {
            ToolbarItem(placement: .navigationBarTrailing) {
                Button("Done") { dismiss() }
            }
        }''', '''        ToolbarItem(placement: .navigationBarLeading) {
            if isMulti {
                Button("Cancel") { dismiss() }
            }
        }
        ToolbarItem(placement: .navigationBarTrailing) {
            if isMulti {
                Button("Add (\\(selectedEntryIds.count))") {
                    config.onAddMulti?(selectedEntryIds)
                    dismiss()
                }
                .font(.body.weight(.semibold))
                .disabled(selectedEntryIds.isEmpty)
            } else {
                Button("Done") { dismiss() }
            }
        }'''),
])

# Split the large list expression into its existing section bodies so the
# compiler can diagnose and type-check each section independently.
path = root / 'src/ios/Views/Providers/ProviderInstancesView.swift'
old = path.read_text()
start = old.index('            ForEach(ProviderType.allCases,')
end = old.index('            // [T-mimo-shadow-voice]', start)
section = old[start:end]
new = old[:start] + '            providerSections\n' + old[end:]
marker = '    @available(iOS 17.0, *)\n    private func forceSyncProviders()'
helper = '    @ViewBuilder\n    private var providerSections: some View {\n' + section + '    }\n\n'
new = replace(new, marker, helper + marker)
path.write_text(new)
evidence.append({'path': 'src/ios/Views/Providers/ProviderInstancesView.swift',
                 'before': hashlib.sha256(old.encode()).hexdigest(),
                 'after': hashlib.sha256(new.encode()).hexdigest()})

output = root / 'cloud-output/evidence/ios15-additional-availability.json'
output.parent.mkdir(parents=True, exist_ok=True)
output.write_text(json.dumps(evidence, indent=2) + '\n')
print(f'Applied additional iOS 15 compatibility changes to {len(evidence)} source updates')
