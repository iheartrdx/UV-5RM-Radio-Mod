"""CHIRP driver for this firmware's programming port.

Speaks PROGRAMBF-5RH. It does not add anything to the radio image.

Install by copying this file into CHIRP's driver folder (the chirp package's
``chirp/drivers`` directory) and restarting CHIRP. The radio model is
``UV-5RM custom``.

Channel mode is stored in byte 19, the same byte the firmware reads:
0 both, 1 receive only, 2 transmit only. CHIRP shows that as a leading
``RX`` or ``TX`` in the comment.
"""
import struct

HANDSHAKE = b"PROGRAMBF-5RH"
HEADER = 0xA6
CMD_READ = 0x52
CMD_WRITE = 0x57
CMD_END = 0x45
MEMORIES = 128
RECORD = 32


def crc16(data: bytes) -> int:
    crc = 0
    for byte in data:
        crc ^= byte << 8
        for _ in range(8):
            crc = ((crc << 1) ^ 0x1021) & 0xFFFF if crc & 0x8000 else (crc << 1) & 0xFFFF
    return crc


def frame(cmd: int, addr: int, data: bytes = b"") -> bytes:
    body = struct.pack(">BHH", cmd, addr, len(data)) + data
    return bytes([HEADER]) + body + struct.pack(">H", crc16(body))


def bcd_mhz(mhz: float) -> bytes:
    v = int(round(mhz * 1e5))
    digits = f"{v:08d}"
    return bytes(int(digits[i:i + 2], 16) for i in (6, 4, 2, 0))


def mhz_from_bcd(raw: bytes) -> float:
    value = 0
    for byte in reversed(raw):
        value = value * 100 + (byte >> 4) * 10 + (byte & 0x0F)
    return value / 1e5


def pack_memory(number, name, rx_mhz, tx_mhz, narrow, power, scan, air) -> bytes:
    """One 32-byte channel. ``tx_mhz`` None means receive only (blank TX)."""
    buf = bytearray(b"\xff" * RECORD)
    buf[0:4] = bcd_mhz(rx_mhz)
    if tx_mhz is None:
        buf[4:8] = b"\xff\xff\xff\xff"
    else:
        buf[4:8] = bcd_mhz(tx_mhz)
    buf[14] = power & 0xFF
    flags = 0x04 if scan else 0
    if narrow:
        flags |= 0x40
    buf[15] = flags
    buf[19] = air if air in (1, 2) else 0
    text = name.encode("ascii", "replace")[:12]
    buf[20:20 + len(text)] = text
    return bytes(buf)


def unpack_memory(raw: bytes):
    if len(raw) < RECORD or raw == b"\xff" * RECORD:
        return None
    rx = mhz_from_bcd(raw[0:4])
    tx_blank = raw[4:8] == b"\xff" * 4
    tx = None if tx_blank else mhz_from_bcd(raw[4:8])
    name = raw[20:32].split(b"\x00", 1)[0].split(b"\xff", 1)[0].decode("ascii", "replace")
    return {
        "rx_mhz": rx,
        "tx_mhz": tx,
        "name": name,
        "narrow": bool(raw[15] & 0x40),
        "power": raw[14],
        "scan": bool(raw[15] & 0x04),
        "air": raw[19] if raw[19] in (1, 2) else 0,
    }


def _register():
    try:
        from chirp import chirp_common, directory, errors, memmap
    except ImportError:
        return

    class _Power:
        def __init__(self, label, watts):
            self._label = label
            self._watts = watts

    try:
        PowerLevel = chirp_common.PowerLevel
    except AttributeError:
        PowerLevel = _Power

    POWERS = [
        PowerLevel("High", watts=5),
        PowerLevel("Low", watts=1),
        PowerLevel("Mid", watts=2),
    ]
    POWER_RAW = {0: 0, 1: 1, 2: 2}

    @directory.register
    class UV5RMCustom(chirp_common.CloneModeRadio):
        VENDOR = "Baofeng"
        MODEL = "UV-5RM custom"
        BAUD_RATE = 115200
        NEEDS_COMPAT_SERIAL = False

        def get_features(self):
            rf = chirp_common.RadioFeatures()
            rf.memory_bounds = (1, MEMORIES)
            rf.valid_bands = [(18000000, 600000000), (740000000, 1000000000)]
            rf.valid_modes = ["FM", "NFM"]
            rf.valid_power_levels = POWERS
            rf.valid_duplexes = ["", "+", "-", "off"]
            rf.has_ctone = False
            rf.has_dtcs = False
            rf.has_rx_dtcs = False
            rf.has_cross = False
            rf.can_odd_split = True
            return rf

        def _read_exact(self, n):
            buf = b""
            while len(buf) < n:
                got = self.pipe.read(n - len(buf))
                if not got:
                    raise errors.RadioError("the radio stopped answering")
                buf += got
            return buf

        def _exchange(self, cmd, addr, data=b""):
            self.pipe.write(frame(cmd, addr, data))
            while True:
                b = self._read_exact(1)
                if b[0] == HEADER:
                    break
            head = self._read_exact(5)
            length = struct.unpack(">H", head[3:5])[0]
            payload = self._read_exact(length) if length else b""
            crc_bytes = self._read_exact(2)
            body = head + payload
            if struct.unpack(">H", crc_bytes)[0] != crc16(body):
                raise errors.RadioError("bad checksum from the radio")
            if head[0] == 0xEE:
                raise errors.RadioError("the radio refused the command")
            return payload

        def sync_in(self):
            self.pipe.timeout = 2
            self.pipe.write(HANDSHAKE)
            if self.pipe.read(1) != b"\x06":
                raise errors.RadioError("no answer; leave the radio on its main screen")
            blob = bytearray()
            for n in range(MEMORIES):
                blob += self._exchange(CMD_READ, n * RECORD)
            self._exchange(CMD_END, 0)
            self._mmap = memmap.MemoryMapBytes(bytes(blob))

        def sync_out(self):
            self.pipe.timeout = 2
            self.pipe.write(HANDSHAKE)
            if self.pipe.read(1) != b"\x06":
                raise errors.RadioError("no answer; leave the radio on its main screen")
            packed = self._mmap.get_packed()
            for n in range(MEMORIES):
                chunk = packed[n * RECORD:(n + 1) * RECORD]
                self._exchange(CMD_WRITE, n * RECORD, chunk)
            self._exchange(CMD_END, 0)

        def get_memory(self, number):
            mem = chirp_common.Memory()
            mem.number = number
            raw = self._mmap.get_packed()[(number - 1) * RECORD:number * RECORD]
            parsed = unpack_memory(raw)
            if parsed is None:
                mem.empty = True
                return mem
            mem.name = parsed["name"]
            mem.freq = int(parsed["rx_mhz"] * 1e6)
            mem.mode = "NFM" if parsed["narrow"] else "FM"
            mem.power = POWERS[POWER_RAW.get(parsed["power"], 0)]
            mem.skip = "" if parsed["scan"] else "S"
            if parsed["tx_mhz"] is None:
                mem.duplex = "off"
                mem.offset = 0
            elif abs(parsed["tx_mhz"] - parsed["rx_mhz"]) < 0.00001:
                mem.duplex = ""
                mem.offset = 0
            elif parsed["tx_mhz"] > parsed["rx_mhz"]:
                mem.duplex = "+"
                mem.offset = int(round((parsed["tx_mhz"] - parsed["rx_mhz"]) * 1e6))
            else:
                mem.duplex = "-"
                mem.offset = int(round((parsed["rx_mhz"] - parsed["tx_mhz"]) * 1e6))
            if parsed["air"] == 1:
                mem.comment = "RX"
            elif parsed["air"] == 2:
                mem.comment = "TX"
            return mem

        def set_memory(self, mem):
            mmap = self._mmap.get_packed()
            buf = bytearray(mmap)
            at = (mem.number - 1) * RECORD
            if mem.empty:
                buf[at:at + RECORD] = b"\xff" * RECORD
            else:
                rx = mem.freq / 1e6
                if mem.duplex == "off":
                    tx = None
                elif mem.duplex == "+":
                    tx = (mem.freq + mem.offset) / 1e6
                elif mem.duplex == "-":
                    tx = (mem.freq - mem.offset) / 1e6
                else:
                    tx = rx
                power = 0
                if mem.power is not None:
                    label = str(mem.power).lower()
                    power = 1 if "low" in label else 2 if "mid" in label else 0
                comment = (mem.comment or "").upper()
                air = 1 if comment.startswith("RX") else 2 if comment.startswith("TX") else 0
                buf[at:at + RECORD] = pack_memory(
                    mem.number, mem.name or "", rx, tx, mem.mode == "NFM", power, mem.skip != "S", air,
                )
            self._mmap = memmap.MemoryMapBytes(bytes(buf))


_register()
