import json
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

from controls import tray_actions
from proton_bar import Controls
from vpn_config import APP_ID, signature


class AuthorizationTests(unittest.TestCase):
    def test_only_the_paired_sender_and_payload_can_change_state(self):
        controller = Mock(user_logged_in=True)
        controller.disconnect.return_value = None
        controls = SimpleNamespace(secret=bytes(range(32)), controller=controller, busy=False)
        payload = json.dumps(["action", "disconnect"])
        sender = ":1.42"
        proof = signature(controls.secret, sender, payload)
        reply = Mock()
        for wrong in ("", signature(controls.secret, ":1.43", payload),
                      signature(controls.secret, sender, json.dumps(["action", "connect"]))):
            Controls.AuthorizedRequest(controls, payload, wrong, reply, None, sender)
            self.assertIn("error", json.loads(reply.call_args.args[0]))
            controller.disconnect.assert_not_called()
        Controls.AuthorizedRequest(controls, payload, proof, reply, None, sender)
        controller.disconnect.assert_called_once()
        self.assertIn("message", json.loads(reply.call_args.args[0]))

    @patch("controls.process_id", return_value=100)
    def test_tray_uses_only_the_proton_process_and_pins_the_proxy(self, _):
        bus = Mock()
        bus.name_has_owner.return_value = True
        bus.get_name_owner.side_effect = [":1.60", ":1.59"]
        with patch("controls.dbus.Interface") as interface:
            interface.return_value.GetLayout.return_value = (0, (0, {}, [(1, {"label": "Connect"}, [])]))
            actions, menu = tray_actions(bus, [], ":1.59", 100)
        bus.name_has_owner.assert_called_once_with(f"org.kde.StatusNotifierItem-{APP_ID}-100")
        bus.get_object.assert_called_once_with(":1.60", "/MenuBar", introspect=False)
        self.assertEqual(actions, {"connect": 1})
        self.assertIs(menu, interface.return_value)

    @patch("controls.process_id", return_value=101)
    def test_unrelated_tray_process_is_rejected_before_contact(self, _):
        bus = Mock()
        bus.get_name_owner.return_value = ":1.60"
        with self.assertRaises(ValueError):
            tray_actions(bus, [], ":1.59", 100)
        bus.get_object.assert_not_called()
