"""Write a calibration sector back, and refuse a backup from a different model byte.

  restore_cal.py COM3 my-backup

Requires the custom firmware, because the stock protocol has no matching write
and the bootloader cannot see the external flash. The first chunk erases the
4 KB sector at 0xF000, so do not interrupt it.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
source = open(os.path.join(os.path.dirname(__file__), "cps_tool.py"), encoding="utf-8").read()
exec(source[:source.index("def do_logo")], globals())

PORT, FOLDER = sys.argv[1:3]
blob = open(os.path.join(FOLDER, "calibration.bin"), "rb").read()
if len(blob) != 0x400:
    raise SystemExit(f"REFUSED: calibration.bin is {len(blob)} bytes, not 1024.")
saved_model = open(os.path.join(FOLDER, "model.bin"), "rb").read() if os.path.exists(os.path.join(FOLDER, "model.bin")) else blob[0x255:0x265]

cps = Cps(PORT)
try:
    live = bytearray()
    for off in range(0, 0x400, 64):
        live += cps.send(0x44, (0xF000 + off) // 64)[2]
    live_model = bytes(live[0x255:0x265])
    if saved_model != live_model:
        raise SystemExit(
            "REFUSED: model bytes at 0xF255 do not match this radio.\n"
            f"  backup {saved_model.hex()}\n  radio  {live_model.hex()}"
        )
    for off in range(0, 0x400, 64):
        cps.send(0x43, off // 64, blob[off:off + 64], 20.0 if off == 0 else 2.0)
    check = bytearray()
    for off in range(0, 0x400, 64):
        check += cps.send(0x44, (0xF000 + off) // 64)[2]
    if bytes(check) != blob:
        raise SystemExit("RESTORE FAILED: the sector read back different.")
    print("calibration restored and read back")
finally:
    cps.end()
