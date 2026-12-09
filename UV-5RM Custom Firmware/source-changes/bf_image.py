"""Shared checks for encrypted .BF update files.

The bootloader this tree knows is write-only. It does not report which board
answered, so a flash is refused unless the operator names the boot screen and
the file itself is an application for this memory map.
"""
import struct

BOARD_ID = "5RHNRFB-YP07"
HW_TAG = b"HW:5RHNRFB-YP07"
K1, K2, PKG = b"KDHT", b"RBGI", 1024


def xor_block(data, key):
    out = bytearray()
    for i, value in enumerate(data):
        k = key[i % 4]
        out.append(value ^ k if value not in (0, 0xFF) and value != k and value != k ^ 0xFF else value)
    return bytes(out)


def crypt(data: bytes) -> bytes:
    """The UV-5RM update cipher. It is its own inverse."""
    n = len(data) // PKG + (1 if len(data) % PKG else 0)
    out = bytearray()
    for i in range(n):
        block = data[i * PKG:(i + 1) * PKG]
        if 2 <= i < n - 2 and i % 3 == 1:
            block = xor_block(block, K1)
        elif 2 <= i < n - 2 and i % 3 == 2:
            block = xor_block(block, K2)
        out += block
    return bytes(out)


def decrypt_bf(raw: bytes) -> bytes:
    count, length, extra = struct.unpack(">BLL", raw[:9])
    if count != 1 or extra != 0 or len(raw) < 16 + length:
        raise ValueError(f"not a one-region update file ({count}, {length}, {extra})")
    return crypt(raw[16:16 + length])


# The firmware file shipped before this tree embedded HW_TAG. Its SHA-256 prefix
# is the one the install instructions already require. It is not a way to skip
# the board check for any other file.
HISTORICAL_SHA_PREFIX = "e76b5a605732f523"


def image_matches_board(plain: bytes, board: str, known_historical: bool = False) -> str:
    """Return why the file was accepted. Refuse a mismatched board."""
    if board != BOARD_ID:
        raise SystemExit(
            f"REFUSED: this flasher only accepts boot screen {BOARD_ID}. "
            f"You passed {board!r}. Turn the radio on while holding 8 and read the screen."
        )
    if len(plain) < 8:
        raise SystemExit("REFUSED: the update file is too small to be an application.")
    sp, reset = struct.unpack("<II", plain[:8])
    if not (0x20000000 < sp <= 0x20004000 and 0x08001000 < (reset & ~1) < 0x08010000 and reset & 1):
        raise SystemExit("REFUSED: the file is not an application for this radio's memory map.")
    if HW_TAG in plain:
        return "custom"
    if BOARD_ID.encode() in plain:
        return "stock-or-tagged"
    if known_historical:
        return "historical"
    raise SystemExit(
        "REFUSED: the decrypted file does not contain "
        f"{BOARD_ID} or {HW_TAG.decode()}. "
        "A file for a different UV-5RM board must not be written. "
        "A new build of this tree carries the HW tag. A vendor file is accepted only when that boot text is inside it."
    )
