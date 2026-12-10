# Proton VPN for Omarchy

Check your VPN connection from the bar. With Proton's Linux GTK app, the panel can also connect, disconnect, switch locations and edit supported settings. CLI-only installations keep the read-only status and configuration view.

[![Proton VPN controls and settings in Omarchy](preview.png)](docs/panel.png)

## Install

Requires the Omarchy Quickshell bar and either Proton's native Linux GTK app or its official Linux CLI. Sign in using your chosen client first.

```sh
omarchy plugin add https://github.com/CallMeBakugo/omarchy-protonvpn.git --enable
```

- **GTK** uses the native Arch package providing `/usr/bin/protonvpn-app`, its Python modules, Python D-Bus and PyGObject, and NetworkManager's `nmcli`. The GTK integration was checked with proton-vpn-gtk-app 4.19.1 and python-proton-vpn-api-core 6.1.2. Flatpak packages do not provide those host modules.
- **CLI** uses `protonvpn status`, `protonvpn config list` and GNU `timeout` when the native GTK executable is absent.

## Use

The badge shows **ON** for a confirmed connection, **OFF** for a disconnected client and **?** when status is unavailable. Left-click for details. Right-click to refresh.

With GTK running normally, the panel reads saved preferences and shows the actions available in Proton's tray. **Enable editing** becomes available while disconnected. It asks the stock app to quit and relaunches it with the plugin's local session-bus helper. **Start Proton VPN** starts the same integration when the app is closed. A normal launch of the stock app restores tray-only controls. The plugin does not replace your application launcher.

In editing mode, use **Switch location** to search your account's available servers, or filter the settings and choose **Edit**. Settings that depend on the plan, client capabilities or a disconnected tunnel show the reason. Proton handles authentication and changes to its connection. The editing session accepts changes signed by the panel that started it. Its key stays in memory. If you restart the bar, quit Proton and start it from the panel to enable editing again. The panel checks that the tray belongs to the running Proton process before sending an action.

In CLI mode the badge polls status every 15 seconds. Opening the panel or refreshing reads the CLI settings. Use the CLI to change the connection or its settings.

## Remove

```sh
omarchy plugin remove bakugo.protonvpn --yes
```

If the GTK app was started from the panel, quit it and open Proton normally to end the helper session.

[MIT license](LICENSE).
