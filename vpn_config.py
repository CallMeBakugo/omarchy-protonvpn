"""Shared, bounded presentation of Proton GTK's settings and connection cache."""

import hmac
import json
import os
import re
from pathlib import Path

APP_ID = "proton.vpn.app.gtk"
BRIDGE = "org.omarchy.ProtonControls"
OBJECT = "/org/omarchy/ProtonControls"
TARGET = re.compile(r"[A-Z]{2}(?:[-\w]*#[0-9]+)?", re.ASCII)
BOOL = [(False, "Off"), (True, "On")]
KILL = [(0, "Off"), (1, "Standard"), (2, "Advanced")]
SHIELD = [(0, "Off"), (1, "Block malware"), (2, "Block ads, trackers and malware")]
# Keys match Proton's persisted schema. A missing key is distinct from Off.
FIELDS = [
    ("Protection", "killswitch", "Kill switch", KILL),
    ("Protection", "features.netshield", "NetShield", SHIELD),
    ("Protection", "features.split_tunneling.enabled", "Split tunneling", BOOL),
    ("Protection", "features.split_tunneling.mode", "Split tunnel mode", None),
    ("Connection", "protocol", "VPN protocol", []),
    ("Connection", "features.vpn_accelerator", "VPN Accelerator", BOOL),
    ("Connection", "ipv6", "IPv6", BOOL),
    ("Connection", "features.moderate_nat", "Moderate NAT", BOOL),
    ("Connection", "features.port_forwarding", "Port forwarding", BOOL),
    ("Connection", "custom_dns.enabled", "Custom DNS", BOOL),
    ("App", "app.connect_at_app_startup", "Connect at app startup", "text"),
    ("App", "app.tray_pinned_servers", "Pinned locations", "text"),
    ("App", "app.start_app_minimized", "Start minimized", BOOL),
    ("App", "anonymous_crash_reports", "Anonymous crash reports", BOOL),
    ("App", "telemetry", "Usage statistics", BOOL),
]
MISSING = object()


def signature(secret, sender, payload):
    """Bind each request to the helper's unique bus connection and exact bytes."""
    return hmac.digest(secret, (sender + "\0" + payload).encode(), "sha256").hex()


def get(tree, path):
    for part in path.split("."):
        if not isinstance(tree, dict) or part not in tree:
            return MISSING
        tree = tree[part]
    return tree


def label(value):
    if value is MISSING:
        return "Unknown"
    if value is None:
        return "Off"
    if isinstance(value, bool):
        return "On" if value else "Off"
    if isinstance(value, list):
        return ", ".join(label(item) for item in value[:32])[:512] or "None"
    return str(value)[:512]


def rows(tree, protocols=(), restrictions=None):
    result = []
    known = set()

    def add(group, key, name, val, options=None):
        known.add(key)
        if key == "protocol":
            options = [(p, p) for p in protocols]
        choices = options if isinstance(options, list) else []
        shown = next(
            (v for k, v in choices if type(k) is type(val) and k == val), label(val)
        )
        reason = (restrictions or {}).get(key, "")
        editable = restrictions is not None and not reason and val is not MISSING
        result.append(
            dict(
                group=group,
                key=key,
                label=name,
                value=shown,
                raw=None if val is MISSING else val,
                choices=[dict(raw=k, text=v) for k, v in choices] if editable else [],
                entry=editable and options == "text",
                reason=reason,
            )
        )

    for group, key, name, options in FIELDS:
        add(group, key, name, get(tree, key), options)
    dns = get(tree, "custom_dns.ip_list")
    if isinstance(dns, list):
        dns = [
            f"{label(v.get('ip', MISSING))} ({label(v.get('enabled', MISSING))})"
            for v in dns
            if isinstance(v, dict)
        ]
    add("Connection", "custom_dns.ip_list", "DNS addresses", dns)

    def remaining(obj, prefix=""):
        for part, val in obj.items():
            key = prefix + part
            if key in known:
                continue
            if isinstance(val, dict):
                remaining(val, key + ".")
            else:
                chunks = key.split(".")
                if "config_by_mode" in chunks and part == "mode":
                    continue
                name = part.replace("_", " ").capitalize()
                if "config_by_mode" in chunks:
                    name = f"{chunks[-2].capitalize()} · {name}"
                add("Other settings", key, name, val)

    remaining(tree)
    proto = get(tree, "protocol")
    add(
        "Connection",
        "proton_protocols",
        "Use Proton protocols",
        proto.startswith("protun-") if isinstance(proto, str) else MISSING,
    )
    add("App", "packet_capture", "Troubleshooting capture", "Status unavailable")
    add("App", "early_access", "Early access", "Unavailable on Arch")
    order = ["Protection", "Connection", "App", "Other settings"]
    return sorted(result, key=lambda row: order.index(row["group"]))


def read_object(path):
    try:
        with path.open("rb") as f:
            raw = f.read(131073)
        if len(raw) > 131072:
            return None
        obj = json.loads(raw)
        return obj if isinstance(obj, dict) else None
    except (OSError, ValueError):
        return None


def xdg(kind):
    return (
        Path(
            os.environ.get("XDG_" + kind + "_HOME")
            or Path.home() / ("." + kind.lower())
        )
        / "Proton/VPN"
    )


def snapshot():
    cfg = xdg("CONFIG")
    settings = read_object(cfg / "settings.json")
    app = read_object(cfg / "app-config.json")
    tree = dict(settings or {}, app=app or {})
    conn = read_object(xdg("CACHE") / "connection/connection_persistence.json") or {}
    server = conn.get("server")
    return dict(
        rows=rows(tree),
        pins=(app or {}).get("tray_pinned_servers") or [],
        message=" · ".join(
            msg
            for missing, msg in [
                (settings is None, "VPN settings unavailable"),
                (app is None, "App preferences unavailable"),
            ]
            if missing
        ),
        detail=dict(
            uuid=label(conn.get("connection_id", "")),
            protocol=label(conn.get("protocol", "")),
            server=label(server.get("server_name", ""))
            if isinstance(server, dict)
            else "",
        ),
    )
