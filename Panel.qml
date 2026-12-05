import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import qs.Commons
import qs.Ui
import qs.Ui as Kit
import Quickshell
import "." as Local

Panel {
  id: root
  moduleName: "bakugo.protonvpn"
  ipcTarget: moduleName

  readonly property var vpn: Local.VpnStatus.connection
  readonly property var backend: Local.VpnStatus
  readonly property var sessionData: backend.presentation
  property bool picking: false
  property var editor: null
  property string query: ""
  property string draft: ""
  readonly property var visibleRows: (sessionData.rows || []).filter(row => (row.group + " " + row.label).toLowerCase().includes(query.trim().toLowerCase()))
  readonly property string mainAction: connected ? "disconnect" : "connect"
  readonly property bool canEdit: sessionData.mode === "full"
  function back() {
    picking = false
    editor = null
    query = ""
  }
  function edit(row) {
    draft = Array.isArray(row.raw) ? row.raw.join(", ") : (row.raw ?? "")
    editor = row
  }
  function applyValue(value) {
    backend.run(["set",editor.key,JSON.stringify(editor.raw),value])
    editor = null
  }
  function chooseLocation() {
    query = ""
    editor = null
    picking = true
    if (canEdit) backend.search("")
  }
  Timer { running: root.opened && root.backend.client === "gtk"; repeat: true; interval: 3500; onTriggered: root.backend.refresh() }

  readonly property bool connected: vpn?.state === "Connected"
  readonly property bool disconnected: vpn?.state === "Disconnected"
  readonly property string stateText: vpn?.state || (Local.VpnStatus.checked ? "Status unavailable" : "Checking status")
  readonly property string badgeText: connected ? "ON" : disconnected ? "OFF" : vpn || !Local.VpnStatus.checked ? "···" : "?"
  readonly property color foreground: barForeground
  readonly property color stateColor: connected ? "#b9adff" : disconnected ? "#ffc187" : foreground
  readonly property string fontFamily: bar ? bar.fontFamily : Style.font.family

  implicitWidth: button.implicitWidth
  implicitHeight: button.implicitHeight
  onOpenedChanged: {
    if (opened) { backend.feedback = ""; backend.refresh() }
    else back()
  }

  WidgetButton {
    id: button
    anchors.fill: parent
    bar: root.bar
    hasVisualContent: true
    labelVisible: false
    fixedWidth: vertical ? -1 : Style.bar.iconSlot
    fixedHeight: vertical ? Style.bar.iconSlot : -1
    tooltipText: "Proton VPN · " + root.stateText

    onPressed: function(mouseButton) {
      if (mouseButton === Qt.LeftButton) root.toggle()
      else if (mouseButton === Qt.RightButton) Local.VpnStatus.refresh()
    }

    BorderSurface {
      anchors.centerIn: parent
      width: Math.max(height, badgeLabel.implicitWidth + 10)
      height: Style.bar.iconSize
      radius: height / 2
      scale: button.pressScale
      color: Qt.rgba(root.stateColor.r, root.stateColor.g, root.stateColor.b, 0.14)
      borderSpec: Border.flat(Qt.rgba(root.stateColor.r, root.stateColor.g, root.stateColor.b, 0.68), 1)

      Text {
        id: badgeLabel
        anchors.centerIn: parent
        textFormat: Text.PlainText
        text: root.badgeText
        color: root.stateColor
        font.family: root.fontFamily
        font.pixelSize: 12
        font.bold: true
        renderType: Text.NativeRendering
      }
    }
  }

  KeyboardPanel {
    id: panel
    anchorItem: button
    owner: root
    bar: root.bar
    open: root.opened
    focusTarget: body
    contentWidth: panel.fittedContentWidth(Style.space(435))
    contentHeight: panel.fittedContentHeight(Style.space(510), Style.space(510))
    FocusScope {
      id: body
      anchors.fill: parent
      Keys.onPressed: event => {
        if (root.backend.client === "cli" && event.key === Qt.Key_R && !event.accepted) {
          root.backend.refresh()
          event.accepted = true
        }
      }
      Keys.onEscapePressed: { if (root.picking || root.editor) root.back(); else root.close() }
      ColumnLayout {
        anchors.fill: parent
        spacing: Style.space(6)
        PanelHero {
          Layout.fillWidth: true
          title: "Proton VPN"
          meta: root.stateText
          foreground: root.stateColor
          fontFamily: root.fontFamily
        }
        Caption {
          visible: root.connected && text !== ""
          text: [root.vpn?.server,root.vpn?.protocol,root.vpn?.load].filter(Boolean).join("  ·  ")
        }
        Caption {
          readonly property var live: root.sessionData.live
          visible: root.connected && !!live?.server && root.vpn?.server === live?.server
          text: visible ? [live.city, "Load " + live.load + "%", "Secure Core " + (live.secureCore ? "on" : "off")].filter(Boolean).join("  ·  ") : ""
        }
        Flow {
          Layout.fillWidth: true
          spacing: Style.space(5)
          Action {
            visible: root.sessionData.mode === "stopped"
            text: "Start Proton VPN"
            onClicked: root.backend.run(["start"])
          }
          Action {
            visible: (root.sessionData.actions || []).includes(root.mainAction)
            enabled: !root.backend.busy && (root.connected || root.disconnected)
            text: root.connected ? "Disconnect" : "Quick connect"
            onClicked: root.backend.run(["action",root.mainAction])
          }
          Action {
            visible: root.sessionData.locations === true || (root.sessionData.actions || []).some(a => a !== "connect" && a !== "disconnect")
            enabled: !root.backend.busy
            text: root.picking ? "Back to settings" : "Switch location"
            onClicked: root.picking ? root.back() : root.chooseLocation()
          }
          Action {
            visible: root.sessionData.mode === "tray" && root.disconnected && !!root.sessionData.handoff
            enabled: !root.backend.busy
            text: "Enable editing"
            onClicked: root.backend.run(["handoff"])
          }
          Action {
            visible: root.sessionData.mode === "signedout"
            text: "Sign in"
            onClicked: Quickshell.execDetached(["/usr/bin/protonvpn-app"])
          }
        }
        Caption {
          visible: text !== ""
          text: root.backend.feedback || root.sessionData.message || ""
        }
        Caption {
          visible: root.sessionData.mode === "tray"
          text: root.connected ? "Saved settings · Disconnect to enable editing." : "Saved settings · Enable editing to relaunch Proton in the tray."
        }
        PanelSeparator { Layout.fillWidth: true; foreground: root.foreground }
        RowLayout {
          Layout.fillWidth: true
          Caption {
            Layout.fillWidth: true
            font.bold: true
            text: root.editor ? root.editor.label : root.picking ? "Locations" : "Settings"
          }
          Action { visible: !!root.editor; text: "Back"; onClicked: root.editor = null }
        }
        Kit.TextField {
          visible: !root.editor
          Layout.fillWidth: true
          placeholderText: root.picking ? "Country, city, or server" : "Filter settings"
          text: root.query
          maximumLength: 100
          onTextEdited: {
            root.query = text
            if (root.picking && root.canEdit) root.backend.search(text)
          }
        }
        ListView {
          id: rows
          visible: !root.picking && !root.editor
          Layout.fillWidth: true
          Layout.fillHeight: true
          clip: true
          model: root.visibleRows
          ScrollBar.vertical: ScrollBar {}
          delegate: Column {
            id: item
            required property var modelData
            required property int index
            width: ListView.view.width - Style.space(9)
            spacing: Style.space(2)
            readonly property bool editable: root.canEdit && (!!modelData.entry || (modelData.choices || []).length > 0)
            Caption {
              visible: item.index === 0 || root.visibleRows[item.index - 1]?.group !== item.modelData.group
              text: item.modelData.group
              font.bold: true
              color: root.stateColor
              topPadding: Style.space(7)
            }
            RowLayout {
              width: parent.width
              Caption { Layout.fillWidth: true; text: item.modelData.label }
              Caption {
                Layout.maximumWidth: item.width * 0.48
                horizontalAlignment: Text.AlignRight
                text: item.modelData.value
                font.bold: true
              }
              Action {
                visible: item.editable
                text: "Edit"
                Accessible.name: "Edit " + item.modelData.label
                enabled: !root.backend.busy
                onClicked: root.edit(item.modelData)
              }
            }
            Caption {
              visible: text !== ""
              text: item.modelData.reason || ""
              opacity: 0.78
            }
            PanelSeparator { width: parent.width; foreground: root.foreground }
          }
          Caption { visible: !rows.count; text: root.sessionData.rows ? "No matching settings" : "Reading settings…" }
        }
        ListView {
          id: locations
          visible: root.picking
          Layout.fillWidth: true
          Layout.fillHeight: true
          clip: true
          ScrollBar.vertical: ScrollBar {}
          model: root.picking ? (root.canEdit ? root.backend.matches : (root.sessionData.actions || []).filter(a => !["connect","disconnect"].includes(a) && a.toLowerCase().includes(root.query.toLowerCase())).map(a => ({label:a,target:a,detail:"Pinned"}))) : []
          spacing: Style.space(2)
          delegate: Action {
            required property var modelData
            width: ListView.view.width - Style.space(9)
            leftAlign: true
            text: modelData.label + "  ·  " + modelData.detail
            enabled: !root.backend.busy
            onClicked: { root.backend.run(["action",modelData.target]); root.back() }
          }
          Caption { visible: !locations.count; text: root.canEdit && root.backend.searching ? "Searching…" : "No matching locations" }
        }
        ColumnLayout {
          visible: !!root.editor
          Layout.fillWidth: true
          Layout.fillHeight: true
          Caption { text: "Current value · " + (root.editor?.value || "") }
          Repeater {
            model: root.editor?.choices || []
            delegate: Action {
              required property var modelData
              text: modelData.text
              selected: modelData.raw === root.editor?.raw
              enabled: !root.backend.busy
              onClicked: root.applyValue(JSON.stringify(modelData.raw))
            }
          }
          Kit.TextField {
            visible: !!root.editor?.entry
            Layout.fillWidth: true
            placeholderText: root.editor?.key === "app.tray_pinned_servers" ? "NL, JP, US-CA#554" : "Off, FASTEST, country, or server"
            maximumLength: 512
            text: root.draft
            onTextEdited: root.draft = text
            onAccepted: if (!root.backend.busy && root.editor) root.applyValue(root.draft)
          }
          Action {
            visible: !!root.editor?.entry
            text: "Save"
            enabled: !root.backend.busy
            onClicked: root.applyValue(root.draft)
          }
          Item { Layout.fillHeight: true }
        }
      }
    }
  }

  component Action: Kit.Button {
    bordered: true
    focusable: true
    fontFamily: root.fontFamily
    foreground: root.foreground
  }
  component Caption: Text {
    textFormat: Text.PlainText
    color: root.foreground
    font.family: root.fontFamily
    font.pixelSize: Style.font.bodySmall
    wrapMode: Text.Wrap
    Layout.fillWidth: true
  }
}
