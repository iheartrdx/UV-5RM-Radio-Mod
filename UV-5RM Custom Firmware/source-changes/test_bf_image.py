"""Board-id checks for update files. No radio and no serial port."""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import bf_image

HERE = os.path.dirname(os.path.abspath(__file__))
SHIPPED = os.path.join(os.path.dirname(HERE), "UV-5RM_Custom_Firmware.BF")


class ImageTest(unittest.TestCase):
    def test_cipher_roundtrip_and_historical_file(self):
        blob = bytes(range(256)) * 8
        self.assertEqual(bf_image.crypt(bf_image.crypt(blob)), blob)
        with open(SHIPPED, "rb") as handle:
            raw = handle.read()
        plain = bf_image.decrypt_bf(raw)
        self.assertEqual(bf_image.crypt(plain), raw[16:16 + len(plain)])
        self.assertEqual(
            bf_image.image_matches_board(plain, bf_image.BOARD_ID, known_historical=True),
            "historical",
        )
        with self.assertRaises(SystemExit):
            bf_image.image_matches_board(plain, bf_image.BOARD_ID, known_historical=False)
        with self.assertRaises(SystemExit):
            bf_image.image_matches_board(plain, "OTHER-BOARD", known_historical=True)

    def test_custom_tag_is_accepted(self):
        plain = bytearray(64)
        plain[0:8] = b"\x00\x20\x00\x20\x21\x10\x00\x08"  # not a valid vector; set properly
        import struct
        plain[0:8] = struct.pack("<II", 0x20002000, 0x08001101)
        plain[16:16 + len(bf_image.HW_TAG)] = bf_image.HW_TAG
        self.assertEqual(bf_image.image_matches_board(bytes(plain), bf_image.BOARD_ID), "custom")
        plain[16:32] = b"\x00" * 16
        plain[20:20 + len(bf_image.BOARD_ID)] = bf_image.BOARD_ID.encode()
        self.assertEqual(
            bf_image.image_matches_board(bytes(plain), bf_image.BOARD_ID),
            "stock-or-tagged",
        )


if __name__ == "__main__":
    unittest.main()
