"""Validate Intel HEX, compare the Keil load image, and check the build tree.
Run with Python 3, without -O, on the compiler-output directory and optionally
the F407 source root. Source hashes record the **raw checkout** at compile time.
"""
from pathlib import Path
import hashlib
import json
import struct
import sys

if not __debug__:
    raise ValueError("Run without -O")
output = Path(sys.argv[1])
image, = output.glob("*.hex")
memory = {}
base = 0
eof = False
for sequence, line in enumerate(image.read_text('ascii').splitlines(), 1):
    assert line.startswith(':') and not eof
    record = bytes.fromhex(line[1:])
    assert sum(record) % 256 == 0 and len(record) == record[0] + 5
    offset = int.from_bytes(record[1:3], 'big')
    kind = record[3]
    data = record[4:-1]
    if kind == 4:
        assert offset == 0 and len(data) == 2
        base = int.from_bytes(data, 'big') << 16
    elif kind == 0:
        for index, byte in enumerate(data):
            address = base + offset + index
            assert 0x08000000 <= address < 0x08100000 and address not in memory, hex(address)
            memory[address] = byte
    elif kind == 1:
        assert offset == 0 and not data
        eof = True
    else:
        assert kind == 5 and len(data) == 4 and offset == 0, kind
assert eof and min(memory) == 0x08000000
sp, reset = struct.unpack('<II', bytes(memory[0x08000000 + i] for i in range(8)))
assert 0x20000000 <= sp <= 0x20020000 and (reset & 1) and (reset - 1) in memory
result = {
    'file': image.name,
    'sha256': hashlib.sha256(image.read_bytes()).hexdigest(),
    'size': image.stat().st_size,
    'records': sequence,
    'flash_data_bytes': len(memory),
    'minimum_address': hex(min(memory)),
    'maximum_address': hex(max(memory)),
    'initial_SP': hex(sp),
    'reset_vector': hex(reset),
    'checksums_ok': True,
    'eof_ok': True,
}
payload = bytes(memory[i] for i in sorted(memory))
tags = ['POWER=%u LOSS=%lu', 'POWER_OFF', 'Z_REFERENCE', 'MCV1|INFO', 'BOOT=']
assert all(s.encode() in payload for s in tags)
result['protocol_strings'] = tags
# Cross-check each stored load byte. Zero-init RAM is deliberately excluded.
if image.with_suffix('.axf').exists():
    axf = image.with_suffix('.axf').read_bytes()
    assert axf[:6] == b'\x7fELF\x01\x01'
    assert struct.unpack_from('<H', axf, 18)[0] == 40  # ARM
    phoff, = struct.unpack_from('<I', axf, 28)
    size, count = struct.unpack_from('<HH', axf, 42)
    native = {}
    for i in range(count):
        kind, offset, _, loc, length, *_ = struct.unpack_from('<8I', axf, phoff + i * size)
        if kind == 1:
            assert len(axf) >= offset + length
            for j, value in enumerate(axf[offset:offset + length]):
                assert loc + j not in native
                native[loc + j] = value
    assert native == memory
    result.update(axf_sha256=hashlib.sha256(axf).hexdigest(), load_bytes_compared=len(native))

if len(sys.argv) > 2:
    source = Path(sys.argv[2])
    manifest = (output/'input-sha256.txt').read_text('ascii').splitlines()
    for line in manifest:
        expected, name = line.split('  ', 1)
        assert hashlib.sha256((source/name).read_bytes()).hexdigest() == expected, name
    result['inputs_verified'] = len(manifest)
print(json.dumps(result, indent=2))
