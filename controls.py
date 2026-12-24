"""Local command adapter. The stock GTK session is only controlled through its tray."""

import gettext
import json
import secrets
import subprocess
import sys
import time
from pathlib import Path

import dbus
from vpn_config import APP_ID, BRIDGE, OBJECT, TARGET, signature, snapshot


def process_id(bus, owner):
    daemon = bus.get_object("org.freedesktop.DBus", "/org/freedesktop/DBus", introspect=False)
    return int(dbus.Interface(daemon, "org.freedesktop.DBus").GetConnectionUnixProcessID(owner, timeout=2))


def bound_owner(bus, name, app_owner, app_pid):
    # GTK and dbus-python may open separate connections in the same process.
    # Keep the unique name for the proxy, including the eventual Event call.
    owner = str(bus.get_name_owner(name))
    if process_id(bus, owner) != app_pid or str(bus.get_name_owner(APP_ID)) != app_owner:
        raise ValueError("Endpoint does not belong to the running Proton application")
    return owner


def tray_actions(bus, pins, app_owner, app_pid):
    name = f"org.kde.StatusNotifierItem-{APP_ID}-{app_pid}"
    if not bus.name_has_owner(name):
        return {}, None
    owner = bound_owner(bus, name, app_owner, app_pid)
    proxy = bus.get_object(owner, "/MenuBar", introspect=False)
    menu = dbus.Interface(proxy, "com.canonical.dbusmenu")
    _, (_, _, items) = menu.GetLayout(
        0, 1, dbus.Array(["label", "visible", "enabled"], signature="s"), timeout=2
    )
    locale = (
        Path("/usr/lib")
        / f"python{sys.version_info.major}.{sys.version_info.minor}"
        / "site-packages/proton/vpn/app/gtk/locale/binaries"
    )
    catalog = gettext.translation("proton-vpn-gtk-app", locale, fallback=True)
    labels = {"Connect": "connect", "Disconnect": "disconnect"}
    for label, action in list(labels.items()):
        labels[catalog.pgettext("button", label)] = action
    labels["Quit"] = "quit"
    labels[catalog.pgettext("menu", "Quit")] = "quit"
    actions = {}
    for ident, props, _ in items:
        name = str(props.get("label", ""))
        if not props.get("visible", True) or not props.get("enabled", True):
            continue
        if name in labels:
            actions[labels[name]] = int(ident)
        elif name in pins and TARGET.fullmatch(name):
            actions[name] = int(ident)
    return actions, menu


def request(args, secret=b""):
    op = args[0]
    data = snapshot()
    try:
        bus = dbus.SessionBus()
        bridged = bus.name_has_owner(BRIDGE)
        running = bus.name_has_owner(APP_ID)
    except dbus.DBusException:
        if op == "view":
            return dict(
                data,
                mode="offline",
                actions=[],
                message="Desktop session bus unavailable",
            )
        raise ValueError("Desktop session bus unavailable")
    if bridged:
        if not running:
            raise ValueError("Proton application is unavailable")
        app_owner = str(bus.get_name_owner(APP_ID))
        owner = bound_owner(bus, BRIDGE, app_owner, process_id(bus, app_owner))
        proxy = bus.get_object(owner, OBJECT, introspect=False)
        payload = json.dumps(args)
        proof = signature(secret, bus.get_unique_name(), payload) if secret else ""
        try:
            raw = dbus.Interface(proxy, BRIDGE).AuthorizedRequest(payload, proof, timeout=100)
        except dbus.DBusException as error:
            if error.get_dbus_name() != "org.freedesktop.DBus.Error.UnknownMethod":
                raise
            message = "Quit Proton and start it from the panel to load the updated controls."
            if op == "view":
                return dict(data, mode="readonly", actions=[], message=message)
            raise ValueError(message) from error
        result = json.loads(str(raw))
        if op == "view":
            # A running bridge may still use the previous, broader settings schema.
            if "rows" in result:
                allowed = {row["key"] for row in data["rows"]}
                result["rows"] = [row for row in result["rows"] if row.get("key") in allowed]
            data.update(result)
            return data
        return result
    actions, menu = {}, None
    if running:
        try:
            app_owner = str(bus.get_name_owner(APP_ID))
            actions, menu = tray_actions(bus, data["pins"], app_owner, process_id(bus, app_owner))
        except (dbus.DBusException, ValueError):
            pass
    if op == "view":
        return dict(
            data,
            mode="tray" if running else "stopped",
            actions=[k for k in actions if k != "quit"],
            handoff="quit" in actions and "connect" in actions,
        )
    if op in {"start", "handoff"}:
        if op == "handoff":
            if "connect" not in actions or "quit" not in actions:
                raise ValueError("Disconnect in Proton before enabling full editing")
            active = subprocess.run(
                [
                    "/usr/bin/nmcli",
                    "--wait",
                    "4",
                    "--terse",
                    "--fields",
                    "NAME,TYPE",
                    "connection",
                    "show",
                    "--active",
                ],
                check=True,
                capture_output=True,
                text=True,
                timeout=5,
            )
            if any(
                name.startswith("ProtonVPN ")
                and name.endswith((":vpn", ":wireguard", ":tun"))
                for name in active.stdout.splitlines()
            ):
                raise ValueError("Disconnect in Proton before enabling full editing")
            menu.Event(
                dbus.Int32(actions["quit"]),
                "clicked",
                dbus.String("", variant_level=1),
                dbus.UInt32(0),
                timeout=3,
            )
            for _ in range(60):
                if not bus.name_has_owner(APP_ID):
                    break
                time.sleep(0.1)
            else:
                raise ValueError(
                    "Proton is still running. Finish quitting it and select Start Proton VPN."
                )
        elif running:
            raise ValueError("Proton is already running")
        argv = [
            sys.executable,
            "-B",
            str(Path(__file__).with_name("proton_bar.py")),
            "--start-minimized",
        ]
        if op == "handoff":
            argv.append("--bar-handoff")
        secret = secrets.token_bytes(32)
        process = subprocess.Popen(
            argv,
            start_new_session=True,
            stdin=subprocess.PIPE,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        with process.stdin as pipe:
            pipe.write(secret.hex().encode("ascii") + b"\n")
        return {"message": "Starting Proton VPN…", "sessionKey": secret.hex()}
    if op == "action" and len(args) == 2 and args[1] != "quit" and args[1] in actions:
        menu.Event(
            dbus.Int32(actions[args[1]]),
            "clicked",
            dbus.String("", variant_level=1),
            dbus.UInt32(0),
            timeout=3,
        )
        return {"message": "Request sent to Proton VPN"}
    raise ValueError("Action unavailable in the current Proton session")


def read_request(stream):
    key = stream.readline(66)
    if not key.endswith(b"\n") or len(key) not in (1, 65):
        raise ValueError("Invalid session key")
    secret = bytes.fromhex(key[:-1].decode("ascii"))
    # Match the bridge's 8192 limit and require a complete line.
    line = stream.readline(8193)
    if not line.endswith(b"\n"):
        raise ValueError("Invalid request length")
    args = json.loads(line.decode("utf-8"))
    if (not isinstance(args, list) or not 1 <= len(args) <= 4
            or not all(isinstance(x, str) for x in args)):
        raise ValueError("Invalid request")
    return args, secret


if __name__ == "__main__":
    try:
        print(json.dumps(request(*read_request(sys.stdin.buffer))))
    except Exception as exc:
        print(json.dumps({"error": str(exc)[:300] or type(exc).__name__}))
        sys.exit(1)
