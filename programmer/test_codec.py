"""Host tests for the policy codec and the RX/TX decision."""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import codec

SAMPLE = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "golden.hex"), encoding="ascii").read().strip()


def sample():
    return {
        "enforced": True,
        "pin": 1234,
        "theme": 4,
        "font": 1,
        "key_beep": 2,
        "boot_chirp": 1,
        "splash_mode": 3,
        "fg": 0xFFFF,
        "bg": 0,
        "accent": 0x07E0,
        "splash_text": "TEST",
        "ranges": [
            {"low_hz": 144_000_000, "high_hz": 148_000_000, "mode": 0, "name": "VHF2M"},
            {"low_hz": 430_000_000, "high_hz": 439_999_999, "mode": 1, "name": "BELOW40"},
        ],
    }


class CodecTest(unittest.TestCase):
    def test_golden_record_matches_firmware_crate(self):
        raw = codec.encode(sample())
        self.assertEqual(raw.hex(), SAMPLE)
        back = codec.decode(raw)
        self.assertTrue(back["enforced"])
        self.assertEqual(back["pin"], 1234)
        self.assertEqual(back["ranges"][1]["mode"], 1)
        self.assertEqual(back["splash_text"], "TEST")
        self.assertEqual(back["roger"], 0)

    def test_style_bytes_match_the_radio(self):
        p = sample()
        p["theme"] = 2
        p["font"] = 1
        p["key_beep"] = 3
        p["boot_chirp"] = 2
        p["splash_mode"] = 1
        p["roger"] = 4
        p["splash_text"] = "CALL"
        raw = codec.encode(p)
        self.assertEqual(raw[8], 2)
        self.assertEqual(raw[9], 1)
        self.assertEqual(raw[10], 3)
        self.assertEqual(raw[11], 2)
        self.assertEqual(raw[12], 1)
        self.assertEqual(raw[37], 4)
        self.assertEqual(raw[20:24], b"CALL")
        back = codec.decode(raw)
        self.assertEqual(back["roger"], 4)
        self.assertEqual(back["theme"], 2)

    def test_range_below_440_is_listen_only(self):
        p = sample()
        self.assertTrue(codec.may_receive(p, 435_000_000, 0))
        self.assertFalse(codec.may_transmit(p, 435_000_000, 0, True))
        self.assertFalse(codec.may_transmit(p, 445_000_000, 0, True))
        self.assertTrue(codec.may_transmit(p, 146_520_000, 0, False))

    def test_channel_mode_blocks_transmit_inside_an_open_range(self):
        p = sample()
        self.assertFalse(codec.may_transmit(p, 146_520_000, 1, True))
        self.assertTrue(codec.may_receive(p, 146_520_000, 1))
        self.assertTrue(codec.may_transmit(p, 146_520_000, 2, True))
        self.assertFalse(codec.may_receive(p, 146_520_000, 2))
        self.assertFalse(codec.may_transmit(None, 146_520_000, 1, True))
        self.assertTrue(codec.may_transmit(None, 146_520_000, 0, True))
        self.assertFalse(codec.may_transmit(None, 146_520_000, 0, False))

    def test_pin_and_channel_byte(self):
        self.assertTrue(codec.write_authorized(1234, 1234))
        self.assertFalse(codec.write_authorized(1234, 0))
        self.assertTrue(codec.write_authorized(codec.PIN_NONE, 0))
        rec = bytearray(32)
        rec[16] = 3
        rec[17] = 0x05
        rec[18] = 0xA0
        codec.set_channel_mode(rec, 1)
        self.assertEqual(rec[16:19], b"\x03\x05\xa0")
        self.assertEqual(codec.channel_mode(rec), 1)
        self.assertTrue(codec.board_id_ok("5RHNRFB-YP07"))
        self.assertFalse(codec.board_id_ok("5RHNRFB-YP07 "))

    def test_bad_crc_is_absent(self):
        raw = bytearray(codec.encode(sample()))
        raw[40] ^= 1
        self.assertIsNone(codec.decode(raw))


if __name__ == "__main__":
    unittest.main()
