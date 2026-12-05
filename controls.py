"""Local command adapter. The stock GTK session is only controlled through its tray."""

import gettext
import json
import subprocess
import sys
import time
from pathlib import Path

import dbus
from vpn_config import APP_ID, BRIDGE, OBJECT, TARGET, snapshot


def tray_actions(bus, pins):
    names = [
        n
        for n in bus.list_names()
        if n.startswith("org.kde.StatusNotifierItem-" + APP_ID + "-")
    ]
    if len(names) != 1:
        return {}, None
    proxy = bus.get_object(names[0], "/MenuBar", introspect=False)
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


def request(args):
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
        proxy = bus.get_object(BRIDGE, OBJECT, introspect=False)
        result = json.loads(
            str(dbus.Interface(proxy, BRIDGE).Request(json.dumps(args), timeout=100))
        )
        if op == "view":
            data.update(result)
            return data
        return result
    actions, menu = {}, None
    if running:
        try:
            actions, menu = tray_actions(bus, data["pins"])
        except dbus.DBusException:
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
        subprocess.Popen(
            argv,
            start_new_session=True,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        return {"message": "Starting Proton VPN…"}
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


if __name__ == "__main__":
    try:
        print(json.dumps(request(sys.argv[1:])))
    except Exception as exc:
        print(json.dumps({"error": str(exc)[:300] or type(exc).__name__}))
        sys.exit(1)
