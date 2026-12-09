"""Write a vendor .BF back, if the file itself identifies this board.

  restore_stock.py vendor.BF COM3 SHA256_PREFIX

The boot screen must be 5RHNRFB-YP07. The decrypted file must contain that
text. This tree's own firmware does not, so it cannot be passed off as stock.
The MCU image that is running cannot be read out; this only works when you
still have the vendor file.
"""
import hashlib
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import bf_image

BF, PORT, EXPECT = sys.argv[1:4]
raw = open(BF, "rb").read()
sha = hashlib.sha256(raw).hexdigest()
if not sha.startswith(EXPECT):
    raise SystemExit(f"REFUSED: hash {sha[:16]} != {EXPECT}")
plain = bf_image.decrypt_bf(raw)
if bf_image.BOARD_ID.encode() not in plain:
    raise SystemExit(
        f"REFUSED: {BF} does not contain {bf_image.BOARD_ID}. "
        "The running firmware cannot be extracted from the chip, and a file that "
        "does not identify this boot screen will not be written."
    )
if bf_image.HW_TAG in plain:
    raise SystemExit("REFUSED: this is a custom image, not a stock restore file.")
print("stock image contains", bf_image.BOARD_ID)
os.execv(sys.executable, [
    sys.executable,
    os.path.join(os.path.dirname(__file__), "flash_bf.py"),
    BF,
    PORT,
    EXPECT,
    bf_image.BOARD_ID,
])
