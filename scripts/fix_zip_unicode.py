#!/usr/bin/env python3
"""Mark UTF-8 ZIP entry names so Archive Utility and Python agree on 桃歌.app."""
from __future__ import annotations

import struct
import sys
from pathlib import Path

LOCAL = b"PK\x03\x04"
CENTRAL = b"PK\x01\x02"


def patch(data: bytearray, offset: int, filename_offset: int, length_offset: int) -> None:
    flag_offset = offset + (6 if data[offset:offset + 4] == LOCAL else 8)
    flags = struct.unpack_from("<H", data, flag_offset)[0]
    name_len = struct.unpack_from("<H", data, length_offset)[0]
    name = bytes(data[filename_offset:filename_offset + name_len])
    if any(byte >= 0x80 for byte in name):
        struct.pack_into("<H", data, flag_offset, flags | 0x800)


def main(path: str) -> int:
    p = Path(path)
    data = bytearray(p.read_bytes())
    # ditto may already mark local headers; central-directory entries are what
    # most readers consult. Patch every central entry up to the EOCD record.
    central = data.find(CENTRAL)
    while central >= 1 and data[central:central + 4] == CENTRAL:
        name_len = struct.unpack_from("<H", data, central + 28)[0]
        extra_len = struct.unpack_from("<H", data, central + 30)[0]
        comment_len = struct.unpack_from("<H", data, central + 32)[0]
        local_offset = struct.unpack_from("<I", data, central + 42)[0]
        patch(data, central, 46, 28)
        if local_offset != 0xFFFFFFFF and data[local_offset:local_offset + 4] == LOCAL:
            patch(data, local_offset, 30, 26)
        central += 46 + name_len + extra_len + comment_len
    p.write_bytes(data)
    return 0


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit("usage: fix_zip_unicode.py <zip>")
    raise SystemExit(main(sys.argv[1]))
