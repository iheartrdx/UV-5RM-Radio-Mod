"""Back up what can actually be read.

Stock radio, on the main screen (read only, same handshake as radio_read.py):
  backup_full.py stock COM3 my-backup

Custom firmware, on the main screen:
  backup_full.py custom COM3 my-backup

The bootloader cannot be read. There is no command in the known flash protocol
that returns the application image, so this script never enters flash mode and
never writes. A vendor .BF file, if you have one, is the only copy of the
factory application that can be written back later.
"""
import os
import struct
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

try:
    import serial
except ImportError:
    raise SystemExit("Install pyserial first: python3 -m pip install pyserial")

MODE, PORT, FOLDER = sys.argv[1:4]
os.makedirs(FOLDER, exist_ok=True)


def stock():
    ident = b"PROGRAMBFNORMALU"
    magics = [
        (b"\x46", 16),
        (b"\x4d", 15),
        (b"\x53\x45\x4E\x44\x21\x05\x0D\x01\x01\x01\x04\x11\x08\x05\x0D\x0D\x01\x11\x0F\x09\x12\x09\x10\x04\x00", 1),
    ]
    key = b"CO 7"
    starts = [0x0000, 0x9000, 0xA000, 0xD000, 0xF000]
    sizes = [0x8040, 0x0040, 0x02C0, 0x0040, 0x0400]

    def crypt(buf):
        out = bytearray()
        for i, b in enumerate(buf):
            k = key[i % 4]
            out.append(b ^ k if k != 32 and b not in (0, 255) and b != k and b != (k ^ 255) else b)
        return bytes(out)

    port = serial.Serial(PORT, 115200, timeout=0.25)
    try:
        port.write(ident)
        ack = port.read(1)
        if ack != b"\x06":
            raise SystemExit("NO RESPONSE from a stock radio. Power-cycle it and leave it on the main screen.")
        notes = ["ident ack 06"]
        for magic, n in magics:
            port.write(magic)
            reply = port.read(n)
            notes.append(f"magic {magic[:1].hex()} {reply.hex()}")
        data = bytearray()
        cal_note = "calibration region not read"
        for start, size in zip(starts, sizes):
            chunk = bytearray()
            ok = True
            for addr in range(start, start + size, 0x40):
                port.write(struct.pack(">BHB", 0x52, addr, 0x40))
                d = port.read(0x44)
                if len(d) != 0x44:
                    ok = False
                    break
                chunk += crypt(d[4:])
            if start == 0xF000:
                if ok:
                    open(os.path.join(FOLDER, "calibration.bin"), "wb").write(chunk)
                    cal_note = f"calibration {len(chunk)} bytes"
                else:
                    cal_note = "calibration region did not answer on the stock protocol; the factory image in the chip cannot be read either"
                continue
            if not ok:
                raise SystemExit(f"Short read at {start:#x}")
            data += chunk
        open(os.path.join(FOLDER, "factory_memory.img"), "wb").write(data)
        notes.append(cal_note)
        notes.append(
            "The application in the MCU cannot be read back. Keep any vendor .BF file; that is the restore image."
        )
        open(os.path.join(FOLDER, "README.txt"), "w", encoding="utf-8").write("\n".join(notes) + "\n")
        print("\n".join(notes))
        print("wrote", FOLDER)
    finally:
        port.close()


def custom():
    source = open(os.path.join(os.path.dirname(__file__), "cps_tool.py"), encoding="utf-8").read()
    exec(source[:source.index("def do_logo")], globals())
    cps = Cps(PORT)
    try:
        channels = bytearray()
        for n in range(1000):
            channels += cps.send(0x52, n * 32)[2]
        settings = cps.send(0x52, 0x9000)[2]
        policy = cps.send(0x52, 0xB100)[2]
        cal = bytearray()
        for off in range(0, 0x400, 64):
            cal += cps.send(0x44, (0xF000 + off) // 64)[2]
        open(os.path.join(FOLDER, "radio_channels.bin"), "wb").write(channels)
        open(os.path.join(FOLDER, "radio_settings.bin"), "wb").write(settings)
        open(os.path.join(FOLDER, "policy.bin"), "wb").write(policy)
        open(os.path.join(FOLDER, "calibration.bin"), "wb").write(cal)
        model = cal[0x255:0x265]
        open(os.path.join(FOLDER, "model.bin"), "wb").write(model)
        note = (
            "Custom-firmware backup of channels, settings, the user range block, "
            "and the 0xF000 calibration sector.\n"
            "The MCU application still cannot be read out through the bootloader.\n"
            f"Model bytes at 0xF255: {model.hex()}\n"
        )
        open(os.path.join(FOLDER, "README.txt"), "w", encoding="utf-8").write(note)
        print(note)
        print("wrote", FOLDER)
    finally:
        cps.end()


if MODE == "stock":
    stock()
elif MODE == "custom":
    custom()
else:
    raise SystemExit("usage: backup_full.py stock|custom PORT FOLDER")
