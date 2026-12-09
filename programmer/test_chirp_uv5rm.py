"""Channel records used by the CHIRP driver. CHIRP itself is not required."""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import chirp_uv5rm as drv


class ChirpRecordTest(unittest.TestCase):
    def test_simplex_and_receive_only_roundtrip(self):
        raw = drv.pack_memory(1, "CALL", 146.52, 146.52, False, 0, True, 0)
        got = drv.unpack_memory(raw)
        self.assertEqual(got["name"], "CALL")
        self.assertAlmostEqual(got["rx_mhz"], 146.52, places=5)
        self.assertAlmostEqual(got["tx_mhz"], 146.52, places=5)
        self.assertEqual(got["air"], 0)
        self.assertTrue(got["scan"])

        rx_only = drv.pack_memory(2, "AIR", 118.0, None, False, 1, False, 1)
        self.assertEqual(rx_only[4:8], b"\xff" * 4)
        self.assertEqual(rx_only[19], 1)
        got = drv.unpack_memory(rx_only)
        self.assertIsNone(got["tx_mhz"])
        self.assertEqual(got["air"], 1)
        self.assertFalse(got["scan"])

    def test_frame_crc_matches_the_programmer(self):
        import codec
        data = b"\x01\x02"
        built = drv.frame(0x52, 0x20, data)
        self.assertEqual(built[0], 0xA6)
        body = built[1:-2]
        self.assertEqual(built[-2:], codec.crc16(body).to_bytes(2, "big"))

    def test_offset_split(self):
        raw = drv.pack_memory(3, "RPT", 146.52, 146.52 + 0.6, True, 2, True, 2)
        got = drv.unpack_memory(raw)
        self.assertAlmostEqual(got["tx_mhz"] - got["rx_mhz"], 0.6, places=4)
        self.assertTrue(got["narrow"])
        self.assertEqual(got["air"], 2)
        self.assertEqual(got["power"], 2)


if __name__ == "__main__":
    unittest.main()
