#!/usr/bin/env python3
"""Rebuild the VAD device slice from pinned source; never lower binary metadata."""
import argparse
import hashlib
import importlib.util
import io
import json
import os
from pathlib import Path, PurePosixPath
import plistlib
import re
import shutil
import struct
import subprocess
import tarfile
import urllib.request
import zipfile

NAME = 'RealTimeCutVADCXXLibrary'
COMMIT = '1648fc13a04a90521a2ef3887885ef2506208605'
BASE = 'https://github.com/helloooideeeeea/RealTimeCutVADLibraryForXCFramework/releases/download/'
INPUTS = {
    'source.tar.gz': ('https://codeload.github.com/helloooideeeeea/RealTimeCutVADCXXLibrary/tar.gz/' + COMMIT, 'acdb1151ed10fe53fc23741c45ad9fc21e7ac4e4e76423d7544463b9a2152fe1'),
    'webrtc.xcframework.zip': (BASE + 'v1.0.0/webrtc_audio_processing.xcframework.zip', '3ee3d36e9207a09fa3133c405f08a49a0d023f173ee5b4a47c047362aba56856'),
    'onnx-1.20.0.zip': (BASE + 'v1.0.0/onnxruntime.xcframework.zip', '498ba860229e0ce45e6983ce44478a836b0c0763451ed37a8b1f8e74a8a0dc1f'),
}


def require(condition, message):
    if not condition:
        raise ValueError(message)


def unpack(archive, destination):
    destination.mkdir(parents=True, exist_ok=False)
    if archive.name.endswith('.tar.gz'):
        with tarfile.open(archive) as source:
            for item in source.getmembers():
                rel = PurePosixPath(item.name)
                require(not rel.is_absolute() and '..' not in rel.parts, 'Unsafe tar path')
                require(item.isdir() or item.isfile(), 'Unsupported tar member')
                target = destination.joinpath(*rel.parts[1:])
                if item.isdir():
                    target.mkdir(parents=True, exist_ok=True)
                elif item.isfile():
                    target.parent.mkdir(parents=True, exist_ok=True)
                    target.write_bytes(source.extractfile(item).read())
    else:
        with zipfile.ZipFile(archive) as source:
            for item in source.infolist():
                rel = PurePosixPath(item.filename)
                require(not rel.is_absolute() and '..' not in rel.parts, 'Unsafe zip path')
                if '__MACOSX' in rel.parts or not ('ios-arm64' in rel.parts):
                    continue
                require((item.external_attr >> 16) & 0o170000 != 0o120000, 'Unexpected device-slice symlink')
                target = destination.joinpath(*rel.parts)
                if item.is_dir():
                    target.mkdir(parents=True, exist_ok=True)
                else:
                    target.parent.mkdir(parents=True, exist_ok=True)
                    target.write_bytes(source.read(item))


def archive_floor(path):
    data = path.read_bytes()
    if data[:4] == b'\xca\xfe\xba\xbe':
        count = struct.unpack_from('>I', data, 4)[0]
        slices = [struct.unpack_from('>5I', data, 8 + 20 * i) for i in range(count)]
        matches = [s for s in slices if s[0] == 0x100000c]
        require(len(matches) == 1, 'Missing unique arm64 static slice')
        _, _, offset, size, _ = matches[0]
        data = data[offset:offset + size]
    require(data[:8] == b'!<arch>\n', 'Dependency must be a static archive')
    cursor, count, floors = 8, 0, set()
    while cursor < len(data):
        header = data[cursor:cursor + 60]
        require(len(header) == 60 and header[58:] == b'`\n', 'Invalid archive member')
        size = int(header[48:58])
        member = data[cursor + 60:cursor + 60 + size]
        require(len(member) == size, 'Truncated archive')
        cursor += 60 + size + size % 2
        name = header[:16].decode().strip()
        if name.startswith('#1/'):
            member = member[int(name[3:]):]
        if member[:4] != b'\xcf\xfa\xed\xfe':
            continue
        require(struct.unpack_from('<I', member, 4)[0] == 0x100000c, 'Non-arm64 static object')
        require(struct.unpack_from('<I', member, 12)[0] == 1, 'Expected MH_OBJECT')
        offset, versions = 32, []
        for _ in range(struct.unpack_from('<I', member, 16)[0]):
            command, length = struct.unpack_from('<II', member, offset)
            require(length >= 8 and offset + length <= len(member), 'Invalid object command')
            if command == 0x32:
                platform, minimum = struct.unpack_from('<II', member, offset + 8)
                require(platform == 2, 'Non-device static object')
                versions.append(minimum)
            elif command == 0x25:
                versions.append(struct.unpack_from('<I', member, offset + 8)[0])
            offset += length
        require(versions and max(versions) <= 15 << 16, 'Static object exceeds iOS 15.0')
        floors.update(versions)
        count += 1
    require(count > 0, 'No auditable static objects')
    return {'objects': count, 'packedMinimumVersions': sorted(floors)}


def exported_symbols(path):
    data = path.read_bytes()
    offset = 32
    for _ in range(struct.unpack_from('<I', data, 16)[0]):
        command, size = struct.unpack_from('<II', data, offset)
        if command == 2:
            symbols, count, strings, _ = struct.unpack_from('<IIII', data, offset + 8)
            result = set()
            for index in range(count):
                name, kind, _, _, _ = struct.unpack_from('<IBBHQ', data, symbols + index * 16)
                if kind & 1 and kind & 0x0e == 0x0e:
                    start = strings + name
                    result.add(data[start:data.index(b'\0', start)].decode())
            return result
        offset += size
    raise ValueError('Missing dynamic symbol table')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root', type=Path, required=True)
    parser.add_argument('--cache', type=Path)
    parser.add_argument('--products', type=Path, help='Isolated product copy, outside cached DerivedData')
    parser.add_argument('--resolver', type=Path, help='Resolver artifacts containing the original ABI header')
    parser.add_argument('--local-compiler', action='store_true', help='Use the prepared device clang; compile only, never execute')
    args = parser.parse_args()
    root = args.root.resolve(strict=True)
    out = root / 'cloud-output'
    work = out / 'vad-ios15'
    work.mkdir(parents=True, exist_ok=False)
    records = {}
    for name, (url, digest) in INPUTS.items():
        archive = work / name
        cached = args.cache / name if args.cache else None
        if cached and cached.is_file():
            shutil.copyfile(cached, archive)
        else:
            with urllib.request.urlopen(url, timeout=90) as response, archive.open('wb') as stream:
                shutil.copyfileobj(response, stream)
        require(hashlib.sha256(archive.read_bytes()).hexdigest() == digest, 'Input checksum mismatch: ' + name)
        records[name] = {'url': url, 'sha256': digest}
        if cached and not cached.exists():
            cached.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(archive, cached)
        unpack(archive, work / name.split('.')[0])
    source = work / 'source' / NAME
    web = work / 'webrtc' / 'webrtc_audio_processing.xcframework/ios-arm64'
    onnx = work / 'onnx-1' / 'onnxruntime.xcframework/ios-arm64'
    records['staticArchives'] = {n: archive_floor(p) for n, p in {
        'webrtc': web / 'webrtc_audio_processing.framework/webrtc_audio_processing',
        'onnx': onnx / 'onnxruntime.framework/onnxruntime',
    }.items()}
    products = args.products or out / 'work/app-derived/Build/Products/Release-iphoneos'
    artifacts = [p for p in products.rglob(NAME + '.framework')
                 if p.parent.name == 'Frameworks' and p.parent.parent.suffix == '.app']
    require(len(artifacts) == 1, 'Expected exactly one built app VAD framework: ' + repr([str(p) for p in artifacts]))
    artifact = artifacts[0]
    # Xcode removes Headers when embedding frameworks into the application.
    # Validate the public ABI against the unstripped resolver device slice.
    resolver = args.resolver or out / 'work/app-packages/artifacts'
    headers = [p for p in resolver.rglob('c_wrapper.h')
               if p.parent.name == 'Headers'
               and p.parent.parent.name == NAME + '.framework'
               and p.parent.parent.parent.name == 'ios-arm64']
    require(len(headers) == 1, 'Expected exactly one resolver VAD device header: ' + repr([str(p) for p in headers]))
    require(headers[0].read_bytes() == (source / 'c_wrapper.h').read_bytes(), 'VAD public ABI differs')
    spec = importlib.util.spec_from_file_location('vad_dyld', root / 'tools/devkit-dyld.py')
    dyld = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(dyld)
    original = dyld.read_image(artifact / NAME, '15.6')
    rebuilt = work / (NAME + '.framework')
    shutil.copytree(artifact, rebuilt)
    signature = rebuilt / '_CodeSignature'
    if signature.exists():
        shutil.rmtree(signature)
    binary = rebuilt / NAME
    # The C++ driver links libc++ automatically on both device and macOS.
    compiler = ['clang++'] if args.local_compiler else ['xcrun', '--sdk', 'iphoneos', 'clang++']
    command = compiler + ['-arch', 'arm64', '-miphoneos-version-min=15.0', '-std=c++17', '-O2', '-fPIC', '-dynamiclib',
        '-Werror=unguarded-availability', '-Wl,-fatal_warnings', '-Wl,-install_name,@rpath/' + NAME + '.framework/' + NAME,
        '-Wl,-compatibility_version,1.0', '-Wl,-current_version,1.0', '-F', str(web), '-F', str(onnx),
        '-I', str(web / 'webrtc_audio_processing.framework/Headers'),
        '-I', str(web / 'webrtc_audio_processing.framework/Headers/webrtc-audio-processing-1'),
        '-framework', 'webrtc_audio_processing', '-framework', 'onnxruntime', '-framework', 'Foundation',
        '-framework', 'CoreFoundation', '-framework', 'CoreML',
        '-Wl,-rpath,@executable_path/Frameworks', '-Wl,-rpath,@loader_path/Frameworks',
        '-o', str(binary)] + [str(p) for p in sorted(source.glob('*.cpp'))]
    # Relative compiler paths work in both the device vroot shell and macOS.
    command = [os.path.relpath(value, root) if value.startswith(str(work) + os.sep) else value for value in command]
    subprocess.run(command, check=True, cwd=root)
    image = dyld.read_image(binary, '15.0')
    require(image['installNames'] == original['installNames'], 'VAD install name changed')
    require(image['rpaths'] == original['rpaths'], 'VAD rpaths changed')
    require({x['name'] for x in image['loads']} <= {x['name'] for x in original['loads']}, 'Unexpected new runtime dependency')
    public = {'_' + name for name in re.findall(r'\b((?:create|destroy|process|set)_vad_\w+)\s*\([^;{}]*\)\s*;', (source / 'c_wrapper.h').read_text())}
    require(public and public <= exported_symbols(artifact / NAME), 'Public C interface extraction failed')
    require(public <= exported_symbols(binary), 'Rebuilt VAD is missing public C exports')
    records['publicCExports'] = sorted(public)
    metadata = plistlib.loads((rebuilt / 'Info.plist').read_bytes())
    metadata['MinimumOSVersion'] = '15.0'
    (rebuilt / 'Info.plist').write_bytes(plistlib.dumps(metadata))
    records.update({'sourceCommit': COMMIT, 'before': original, 'after': image,
        'rebuiltSHA256': hashlib.sha256(binary.read_bytes()).hexdigest(), 'deviceRuntimeVerified': False})
    (out / 'evidence').mkdir(parents=True, exist_ok=True)
    (out / 'evidence/vad-ios15-rebuild.json').write_text(json.dumps(records, indent=2) + '\n')
    # Replace only this isolated resolver artifact, after compilation and audits pass.
    shutil.copyfile(binary, artifact / NAME)
    shutil.copyfile(rebuilt / 'Info.plist', artifact / 'Info.plist')
    if (artifact / '_CodeSignature').exists():
        shutil.rmtree(artifact / '_CodeSignature')
    print('Rebuilt VAD from pinned source for iOS 15.0; audited static inputs and dynamic output. Runtime unverified.')


if __name__ == '__main__':
    main()
