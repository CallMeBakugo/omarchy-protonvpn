"""Launch Proton's GTK application with a session-bus interface for its Omarchy panel."""

import copy
import hmac
import re
import json
import sys
from enum import Enum

import dbus
import dbus.service
from dbus.mainloop.glib import DBusGMainLoop
from gi.repository import GLib
from vpn_config import BRIDGE, FIELDS, OBJECT, TARGET, rows, signature

PAID = {
    "features.netshield",
    "features.vpn_accelerator",
    "features.moderate_nat",
    "features.port_forwarding",
    "features.split_tunneling.enabled",
    "custom_dns.enabled",
}
IDLE_ONLY = {"killswitch", "protocol", "features.split_tunneling.enabled"}


def restrictions(c):
    limits = {}
    if not c.connection_disconnected:
        limits.update(dict.fromkeys(IDLE_ONLY, "Disconnect to change"))
    if c.user_tier < 1:
        limits.update(dict.fromkeys(PAID, "Requires a paid plan"))
    if not c.split_tunneling_available:
        limits["features.split_tunneling.enabled"] = "Unavailable on this system"
    if not c.feature_flags.get("LinuxTelemetry"):
        limits["telemetry"] = "Unavailable in this client"
    if c.server_selection_requires_upgrade:
        limits.update(
            dict.fromkeys(
                ["app.tray_pinned_servers", "app.connect_at_app_startup"],
                "Requires a paid plan",
            )
        )
    return limits


def protocols(c):
    groups = ["generic", "protun"] if c.feature_flags.get("ProTunV1") else ["generic"]
    return [
        str(item.protocol)
        for group in groups
        for item in c.get_available_protocols(group)
    ]


def view(c):
    if not c.user_logged_in:
        return dict(
            mode="signedout",
            actions=[],
            message="Sign in to Proton VPN to use bar controls.",
        )
    current = c.get_settings()
    settings = current.to_dict()
    # Current Proton clients omit implicit defaults from the persisted dictionary.
    # Read effective values from the controller while a live session is available.
    for _, key, _, _ in FIELDS:
        if key.startswith("app."):
            continue
        value = current
        parts = key.split(".")
        for part in parts:
            value = getattr(value, part, None)
        if value is None:
            continue
        branch = settings
        for part in parts[:-1]:
            branch = branch.setdefault(part, {})
        branch[parts[-1]] = value.value if isinstance(value, Enum) else value
    settings["app"] = c.get_app_configuration().to_dict()
    table = rows(settings, protocols(c), restrictions(c))
    from proton.vpn.session.exceptions import ServerNotFoundError

    live = {}
    if c.is_connection_active and c.current_server_id:
        try:
            server = c.server_list.get_by_id(c.current_server_id)
            live = dict(
                server=server.name,
                load=server.load,
                city=server.city,
                secureCore=any(
                    feature.name == "SECURE_CORE" for feature in server.features
                ),
            )
        except (LookupError, RuntimeError, ServerNotFoundError):
            pass
    return dict(
        mode="full",
        rows=table,
        live=live,
        actions=["connect" if c.connection_disconnected else "disconnect"],
        locations=not c.server_selection_requires_upgrade,
        message="",
    )


def locations(c, query):
    query = query.strip().casefold()
    if c.server_selection_requires_upgrade:
        raise ValueError("Server selection requires a paid plan")
    catalog = c.server_list
    countries = {}
    matches = []
    for server in catalog.get_available_servers(catalog.logicals, c.user_tier):
        code = server.exit_country
        country = server.exit_country_name or code
        if not query or query in code.casefold() or query in country.casefold():
            countries[code] = dict(
                target=code, label=country, detail="Fastest in country"
            )
        if (
            query
            and len(matches) < 50
            and any(
                query in str(v or "").casefold()
                for v in (server.name, server.city, country)
            )
        ):
            matches.append(
                dict(
                    target=server.name, label=server.name, detail=server.city or country
                )
            )
    return sorted(countries.values(), key=lambda v: v["label"]) + matches


def update(c, app, key, expected, text):
    specs = {k: options for _, k, _, options in FIELDS}
    if key not in specs or specs[key] is None:
        raise ValueError("Read-only setting")
    limit = restrictions(c).get(key)
    if limit:
        raise ValueError(limit)
    app_setting = key.startswith("app.")
    source = c.get_app_configuration() if app_setting else c.get_settings()
    obj = copy.deepcopy(source)
    path = key.removeprefix("app.")
    current = obj
    parts = path.split(".")
    for part in parts[:-1]:
        current = getattr(current, part)
    if json.dumps(getattr(current, parts[-1])) != json.dumps(json.loads(expected)):
        raise ValueError(
            "The value changed in Proton. Reopen the setting and try again."
        )
    if specs[key] == "text":
        entries = [s.strip().upper() for s in text.split(",") if s.strip()]
        if key == "app.connect_at_app_startup":
            value = (entries or [None])[0]
            if value == "OFF":
                value = None
            if (
                len(entries) > 1
                or value
                and value != "FASTEST"
                and not TARGET.fullmatch(value)
            ):
                raise ValueError("Enter Off, FASTEST, a country code, or a server name")
        else:
            if len(entries) > 32 or any(not TARGET.fullmatch(s) for s in entries):
                raise ValueError("Enter comma-separated country codes or server names")
            value = entries
    else:
        value = json.loads(text)
        allowed = protocols(c) if key == "protocol" else [v for v, _ in specs[key]]
        if not any(type(v) is type(value) and v == value for v in allowed):
            raise ValueError("Unsupported value")
    if not app_setting:
        conflict = c.setting_attr_has_conflict("settings." + key, value)
        if conflict:
            raise ValueError(
                conflict.description.replace(
                    "This will", "Change the conflicting setting first. This would"
                )
            )
        if key == "custom_dns.enabled" and value:
            if obj.features.netshield:
                raise ValueError("Turn off NetShield before enabling custom DNS")
            if not any(item.enabled for item in obj.custom_dns.ip_list):
                raise ValueError("Add a DNS address in Proton settings first")
        if key == "features.netshield" and value and obj.custom_dns.enabled:
            raise ValueError("Turn off custom DNS before enabling NetShield")
    setattr(current, parts[-1], value)
    if app_setting:
        c.save_app_configuration(obj)
        if key == "app.tray_pinned_servers" and app.tray_indicator:
            app.tray_indicator.reload_pinned_servers()
        return None
    return c.save_settings(obj, bubble_up_errors=False)


class Controls(dbus.service.Object):
    def __init__(self, bus, controller, application, secret):
        self.name = dbus.service.BusName(BRIDGE, bus=bus, do_not_queue=True)
        super().__init__(self.name, OBJECT)
        self.secret = secret
        self.controller = controller
        self.application = application
        self.busy = False

    @dbus.service.method(
        BRIDGE,
        in_signature="ss",
        sender_keyword="sender",
        out_signature="s",
        async_callbacks=("reply", "failure"),
    )
    def AuthorizedRequest(self, payload, proof, reply, failure, sender=None):
        try:
            if len(payload) > 8192:
                raise ValueError("Request too long")
            args = json.loads(payload)
            if not isinstance(args, list) or not all(isinstance(x, str) for x in args):
                raise ValueError("Invalid request")
            c = self.controller
            authorized = (bool(sender) and len(proof) == 64 and proof.isascii()
                          and hmac.compare_digest(signature(self.secret, sender, payload), str(proof)))
            if args == ["view"] and not authorized:
                reply(json.dumps(dict(mode="readonly", actions=[], message=
                    "To enable editing after a bar restart, quit Proton and start it from the panel.")))
                return
            if not authorized:
                raise ValueError("Only the panel that started Proton can change this session")
            if args == ["view"]:
                reply(json.dumps(view(c)))
                return
            if not c.user_logged_in:
                raise ValueError("Sign in to Proton VPN first")
            if len(args) == 2 and args[0] == "search":
                reply(json.dumps({"items": locations(c, args[1])}))
                return
            if self.busy:
                raise ValueError("Another Proton operation is in progress")
            if args == ["action", "disconnect"]:
                future = c.disconnect()
            elif args == ["action", "connect"]:
                future = c.connect_to_fastest_server()
            elif (
                len(args) == 2
                and args[0] == "action"
                and TARGET.fullmatch(args[1])
                and not c.server_selection_requires_upgrade
            ):
                target = args[1]
                if "#" in target:
                    server = c.server_list.get_by_name(target)
                    if not server.enabled or server.tier > c.user_tier:
                        raise ValueError("Server unavailable for this account")
                    future = c.connect_to_server(target)
                else:
                    future = c.connect_to_country(target)
            elif len(args) == 4 and args[0] == "set":
                future = update(c, self.application, *args[1:])
            else:
                raise ValueError("Action unavailable")
            message = "Saved" if args[0] == "set" else "Connection updated"
            if (
                args[0] == "set"
                and not c.connection_disconnected
                and args[1]
                in ("ipv6", "custom_dns.enabled", "features.port_forwarding")
            ):
                message = "Saved · reconnect to use the new setting"
            if future is None:
                reply(json.dumps({"message": message}))
                return
            self.busy = True

            def finished(done):
                self.busy = False
                try:
                    done.result()
                    reply(json.dumps({"message": message}))
                except Exception as exc:
                    reply(
                        json.dumps(
                            {
                                "error": "Proton could not apply the change · "
                                + type(exc).__name__
                            }
                        )
                    )
                return False

            future.add_done_callback(lambda done: GLib.idle_add(finished, done))
        except Exception as exc:
            reply(json.dumps({"error": str(exc)[:300] or type(exc).__name__}))


def main():
    from proton.vpn.app.gtk.app import App
    from proton.vpn.app.gtk.controller import Controller
    from proton.vpn.app.gtk.utils.exception_handler import ExceptionHandler
    from proton.vpn.app.gtk.utils.executor import AsyncExecutor

    encoded = sys.stdin.buffer.readline(66).strip()
    if not re.fullmatch(b"[0-9a-f]{64}", encoded):
        raise ValueError("Start this editing session from the Omarchy panel")
    secret = bytes.fromhex(encoded.decode("ascii"))
    DBusGMainLoop(set_as_default=True)
    bus = dbus.SessionBus()
    with AsyncExecutor() as executor, ExceptionHandler() as handler:
        controller = Controller(executor, handler)
        if "--bar-handoff" in sys.argv:
            # This action is offered after an explicit disconnect. Preserve that state.
            sys.argv.remove("--bar-handoff")
            controller.run_startup_actions = lambda *_: None
        app = App(controller)
        # Claim the official GTK application ID before initializing a tunnel controller.
        app.register(None)
        if app.get_is_remote():
            if "--start-minimized" not in sys.argv:
                app.activate()
            return 0
        executor.submit(controller.initialize_vpn_connector).result()
        controls = Controls(bus, controller, app, secret)
        try:
            return app.run(["protonvpn-app", *sys.argv[1:]])
        finally:
            controls.remove_from_connection()


if __name__ == "__main__":
    sys.exit(main())
