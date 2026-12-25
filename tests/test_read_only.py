import pathlib, sys, unittest
sys.path.insert(0, str(pathlib.Path(__file__).parent.parent))
import atom_check as a


class ReadOnly(unittest.TestCase):
    def test_only_listed_commands_can_be_framed(self):
        for cmd in range(256):
            if cmd in a.READ_ONLY:
                a.frame(bytes([cmd]))
            else:
                with self.assertRaises(PermissionError):
                    a.frame(bytes([cmd]))

    def test_known_dangerous_commands_are_not_listed(self):
        # firmware erase/write/jump, set duty/current/rpm, set motor/app config, terminal, custom data, set package config
        for cmd in (1, 2, 3, 5, 6, 7, 8, 13, 16, 20, 36, 95):
            self.assertNotIn(cmd, a.READ_ONLY)

    def test_crc_and_round_trip(self):
        self.assertEqual(a.crc16(b"123456789"), 0x31C3)
        link = a.Link(None); f = a.frame(bytes([a.GET_CUSTOM, 0]))
        for b in b"\x00\x07" + f:
            link.on_data(None, bytes([b]))
        self.assertEqual(link.q.get_nowait(), bytes([a.GET_CUSTOM, 0]))


if __name__ == "__main__":
    unittest.main()
