"""Run in a Windows x64 developer shell after changing the version/icon/manifest."""
from pathlib import Path
from struct import pack, pack_into, unpack_from
import subprocess
import tempfile

base = Path(__file__).resolve().parents[1]


def resource_object(data):
    # cvtres also emits MSVC-only @comp.id and debug sections not supported
    # by Go's PE loader. Keep only resources and their relative relocations.
    machine, count, _, symbols = unpack_from("<HHII", data)
    sections = [unpack_from("<8sIIIIIIHHI", data, 20 + i*40) for i in range(count)]
    first, second = [s for s in sections if s[0].startswith(b".rsrc$")]
    if machine != 0x8664 or first[0] != b".rsrc$01" or second[0] != b".rsrc$02" or second[7]:
        raise ValueError("Expected split AMD64 resources")
    body = bytearray(data[first[4]:first[4]+first[3]] + data[second[4]:second[4]+second[3]])
    reloc = bytearray()
    for i in range(first[7]):
        pos, index, kind = unpack_from("<IIH", data, first[5]+10*i)
        offset, section = unpack_from("<IH", data, symbols+18*index+8)
        if kind != 3 or pos+4 > first[3] or section != sections.index(second)+1 or offset >= second[3]:
            raise ValueError("Unexpected resource relocation")
        pack_into("<I", body, pos, first[3]+offset)
        reloc.extend(pack("<IIH", pos, 0, kind))
    header = pack("<HHIIIHH", machine, 1, 0, 60+len(body)+len(reloc), 1, 0, 0)
    section = pack("<8sIIIIIIHHI", b".rsrc", 0, 0, len(body), 60, 60+len(body), 0, first[7], 0, 0x40000040)
    symbol = pack("<8sIhHBBI", b".rsrc", 0, 1, 0, 3, 0, 4)
    return header + section + body + reloc + symbol


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        res, obj = Path(tmp)/"app.res", Path(tmp)/"app.obj"
        subprocess.run(["rc", "/nologo", "/fo", res, "resources/shiguang.rc"], cwd=base, check=True)
        subprocess.run(["cvtres", "/nologo", "/machine:x64", f"/out:{obj}", res], cwd=base, check=True)
        (base/"resource_windows_amd64.syso").write_bytes(resource_object(obj.read_bytes()))
