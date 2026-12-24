import json
import unittest
from io import BytesIO
from unittest.mock import patch

from controls import read_request, request
from vpn_config import rows


class PrivacyTests(unittest.TestCase):
    def test_key_and_arguments_use_separate_lines(self):
        key = bytes(range(32))
        args = ["search", "Hà Nội\n"]
        body = json.dumps(args, ensure_ascii=False).encode()
        self.assertEqual(read_request(BytesIO(key.hex().encode() + b"\n" + body + b"\n")), (args, key))
        self.assertEqual(read_request(BytesIO(b'\n["view"]\n')), (["view"], b""))

    def test_incomplete_oversized_or_invalid_requests_are_rejected(self):
        for body in (b'["view"]', b'["view"]' + b" " * 8192 + b"\n", b"[]\n",
                     b"{}\n", b'["search", 1]\n', b'["a","b","c","d","e"]\n'):
            with self.subTest(size=len(body)), self.assertRaises(ValueError):
                read_request(BytesIO(b"\n" + body))

    def test_unlisted_gtk_preferences_never_reach_rows(self):
        tree = {"ipv6": True, "future": "private", "features": {"future": ["private"]},
                "app": {"future": {"nested": "private"}}}
        for restrictions in (None, {}):
            self.assertEqual(rows(tree, restrictions=restrictions),
                             rows({"ipv6": True}, restrictions=restrictions))

    @patch("controls.snapshot", return_value={"rows": rows({})})
    @patch("controls.dbus.SessionBus")
    @patch("controls.dbus.Interface")
    def test_older_bridge_cannot_restore_unlisted_rows(self, interface, bus, _):
        bus.return_value.get_name_owner.return_value = ":1.10"
        proxy = interface.return_value
        proxy.GetConnectionUnixProcessID.return_value = 42
        known = {"key": "ipv6", "raw": True}
        proxy.AuthorizedRequest.return_value = json.dumps({
            "rows": [known, {"key": "future", "raw": "private"}]
        })
        self.assertEqual(request(["view"])["rows"], [known])
