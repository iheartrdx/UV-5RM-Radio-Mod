"""Policy and channel-mode codec. Byte layout matches firmware-source/policy."""
import struct

RECORD_LEN = 176
BODY_LEN = 168
WRITE_LEN = 178
MAX_RANGES = 8
PIN_NONE = 0xFFFF
WIRE_ADDR = 0xB100
BOARD_ID = "5RHNRFB-YP07"
MAGIC = b"U5PL"


def crc16(data: bytes) -> int:
    crc = 0
    for byte in data:
        crc ^= byte << 8
        for _ in range(8):
            crc = ((crc << 1) ^ 0x1021) & 0xFFFF if crc & 0x8000 else (crc << 1) & 0xFFFF
    return crc


def air_mode(value: int) -> int:
    return value if value in (1, 2) else 0


def channel_mode(record: bytes) -> int:
    return air_mode(record[19]) if len(record) > 19 else 0


def set_channel_mode(record: bytearray, mode: int) -> None:
    record[19] = air_mode(mode)


def encode(policy: dict) -> bytes:
    buf = bytearray(RECORD_LEN)
    buf[0:4] = MAGIC
    buf[4] = 1
    buf[5] = 1 if policy.get("enforced") else 0
    pin = PIN_NONE if policy.get("pin") is None else int(policy["pin"])
    struct.pack_into("<H", buf, 6, pin & 0xFFFF)
    buf[8] = min(int(policy.get("theme") or 0), 4)
    buf[9] = min(int(policy.get("font") or 0), 2)
    buf[10] = min(int(policy.get("key_beep") or 0), 4)
    buf[11] = min(int(policy.get("boot_chirp") or 0), 3)
    buf[12] = min(int(policy.get("splash_mode") or 0), 3)
    buf[37] = min(int(policy.get("roger") or 0), 6)
    ranges = list(policy.get("ranges") or [])[:MAX_RANGES]
    buf[13] = len(ranges)
    struct.pack_into("<HHH", buf, 14, int(policy.get("fg") if policy.get("fg") is not None else 0xFFFF), int(policy.get("bg") or 0), int(policy.get("accent") or 0))
    text = (policy.get("splash_text") or "").encode("ascii", "replace")[:16]
    buf[20:36] = text.ljust(16, b"\xff")
    for i, r in enumerate(ranges):
        at = 40 + i * 16
        struct.pack_into("<II", buf, at, int(r["low_hz"]) & 0xFFFFFFFF, int(r["high_hz"]) & 0xFFFFFFFF)
        buf[at + 8] = air_mode(int(r.get("mode") or 0))
        name = (r.get("name") or "").encode("ascii", "replace")[:7]
        buf[at + 9:at + 16] = name.ljust(7, b"\x00")
    struct.pack_into("<H", buf, BODY_LEN, crc16(buf[:BODY_LEN]))
    return bytes(buf)


def decode(blob: bytes):
    if len(blob) < RECORD_LEN or blob[0:4] != MAGIC or blob[4] != 1:
        return None
    if crc16(blob[:BODY_LEN]) != struct.unpack_from("<H", blob, BODY_LEN)[0]:
        return None
    ranges = []
    for i in range(min(blob[13], MAX_RANGES)):
        at = 40 + i * 16
        low, high = struct.unpack_from("<II", blob, at)
        name = blob[at + 9:at + 16].split(b"\x00", 1)[0].split(b"\xff", 1)[0].decode("ascii", "replace")
        ranges.append({"low_hz": low, "high_hz": high, "mode": air_mode(blob[at + 8]), "name": name})
    splash = blob[20:36].split(b"\x00", 1)[0].split(b"\xff", 1)[0].decode("ascii", "replace")
    pin = struct.unpack_from("<H", blob, 6)[0]
    fg, bg, accent = struct.unpack_from("<HHH", blob, 14)
    return {
        "enforced": blob[5] != 0,
        "pin": pin,
        "pin_required": blob[36] != 0,
        "theme": min(blob[8], 4),
        "font": min(blob[9], 2),
        "key_beep": min(blob[10], 4),
        "boot_chirp": min(blob[11], 3),
        "splash_mode": min(blob[12], 3),
        "fg": fg,
        "bg": bg,
        "accent": accent,
        "splash_text": splash,
        "roger": min(blob[37], 6),
        "ranges": ranges,
    }


def _covers(policy, hz, tx):
    for r in policy["ranges"]:
        if r["low_hz"] < r["high_hz"] and r["low_hz"] <= hz <= r["high_hz"]:
            if tx and r["mode"] != 1:
                return True
            if not tx and r["mode"] != 2:
                return True
    return False


def may_transmit(policy, tx_hz, channel, legacy_ok):
    if air_mode(channel) == 1 or not tx_hz:
        return False
    if policy and policy.get("enforced"):
        return _covers(policy, tx_hz, True)
    return bool(legacy_ok)


def may_receive(policy, rx_hz, channel):
    if air_mode(channel) == 2 or not rx_hz:
        return False
    if policy and policy.get("enforced"):
        return _covers(policy, rx_hz, False)
    return True


def write_authorized(stored_pin, presented):
    return stored_pin in (None, PIN_NONE) or stored_pin == presented


def board_id_ok(text: str) -> bool:
    return text == BOARD_ID
