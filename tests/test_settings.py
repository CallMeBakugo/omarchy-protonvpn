import unittest
from types import SimpleNamespace

from proton.vpn.app.gtk.config import AppConfig
from proton.vpn.core.settings import Settings
from proton_bar import view


class EffectiveSettingsTest(unittest.TestCase):
    def test_unset_preferences_show_the_live_controller_defaults(self):
        settings = Settings.from_dict({})
        settings.set_defaults(2)
        controller = SimpleNamespace(
            user_logged_in=True,
            user_tier=2,
            connection_disconnected=True,
            server_selection_requires_upgrade=False,
            split_tunneling_available=True,
            feature_flags={},
            is_connection_active=False,
            get_settings=lambda: settings,
            get_app_configuration=AppConfig.default,
            get_available_protocols=lambda group: [],
        )
        table = {row["key"]: row for row in view(controller)["rows"]}
        self.assertIs(table["ipv6"]["raw"], settings.ipv6)
        self.assertEqual(
            table["features.netshield"]["raw"], settings.features.netshield
        )
        self.assertEqual(
            table["features.split_tunneling.mode"]["raw"],
            settings.features.split_tunneling.mode.value,
        )
        self.assertTrue(table["ipv6"]["choices"])
