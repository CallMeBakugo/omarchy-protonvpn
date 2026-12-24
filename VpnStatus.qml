pragma Singleton
pragma ComponentBehavior: Bound
import QtQuick
import Quickshell
import Quickshell.Io
import "." as Local
import "CliOutput.js" as Output

QtObject {
  id: root
  property var networkConnection: null
  property string client: ""
  property bool networkChecked: false
  readonly property bool checked: client === "cli" ? Local.CliStatus.checked : networkChecked
  readonly property var presentation: client === "cli" ? ({
    mode: "cli",
    rows: (Local.CliStatus.configuration || []).map(row => ({group: "CLI settings", label: row.label, value: row.value})),
    message: !Local.CliStatus.configuration && !Local.CliStatus.loadingConfiguration ? "CLI settings unavailable" : ""
  }) : snapshot
  property Process detectClient: Process {
    running: true
    command: ["/usr/bin/test", "-x", "/usr/bin/protonvpn-app"]
    onExited: function(code) {
      root.client = code === 0 ? "gtk" : "cli"
      if (root.client === "cli") {
        Local.CliStatus.enabled = true
        Local.CliStatus.refresh()
      }
    }
  }
  property var snapshot: ({})
  // This capability lives only in the panel and its private subprocess pipes.
  property string sessionKey: ""
  property string feedback: ""
  property var matches: []
  property bool searching: false
  property int searchRevision: 0
  readonly property bool busy: action.running || cooldown.running
  readonly property string helper: decodeURIComponent(Qt.resolvedUrl("controls.py").toString().slice(7))
  readonly property var connection: {
    if (client === "cli") return Local.CliStatus.connection
    return Output.confirmedConnection(networkConnection, snapshot.detail)
  }
  component ControlProcess: Process {
    property var params
    command: ["/usr/bin/python", "-B", root.helper]
    stdinEnabled: true
    onStarted: write(root.sessionKey + "\n" + JSON.stringify(params) + "\n")
  }
  function readResult(output) {
    try { return JSON.parse(output) } catch (e) { return {error: "Proton helper returned no usable response"} }
  }
  function refresh() {
    if (client === "cli") { Local.CliStatus.refresh(); return }
    if (client !== "gtk") return
    if (!probe.running) probe.running = true
    networkRefresh.restart()
  }
  function run(args) {
    if (busy) return
    feedback = "Working…"
    action.params = args
    action.running = true
  }
  function search(text) {
    searchRevision++
    matches = []
    searching = true
    debounce.query = text
    debounce.restart()
  }
  property Timer searchTimer: Timer {
    id: debounce
    property string query: ""
    interval: 180
    onTriggered: {
      if (finder.running) { restart(); return }
      finder.revision = root.searchRevision
      finder.params = ["search",query]
      finder.running = true
    }
  }
  property Process searchProcess: ControlProcess {
    id: finder
    property int revision: 0
    stdout: StdioCollector { id: found; waitForEnd: true }
    onExited: {
      if (revision !== root.searchRevision) return
      const result = root.readResult(found.text)
      root.searching = false
      root.matches = result.items || []
      if (result.error) root.feedback = result.error
    }
  }
  property Process configProcess: ControlProcess {
    id: probe
    params: ["view"]
    property bool pending: false
    stdout: StdioCollector { id: config; waitForEnd: true }
    onExited: {
      // A tunnel change invalidates even a view that was already in flight.
      if (pending) { pending = false; running = true; return }
      const result = root.readResult(config.text)
      // Preserve the last good data during a transient error, but disable its actions.
      const next = result.error ? Object.assign({},root.snapshot,{mode:"offline",detail:null,actions:[],locations:false,message:result.error}) : result
      if (JSON.stringify(next) !== JSON.stringify(root.snapshot)) root.snapshot = next
    }
  }
  property Timer cooldownTimer: Timer { id: cooldown; interval: 900; onTriggered: root.refresh() }
  property Process actionProcess: ControlProcess {
    id: action
    stdout: StdioCollector { id: actionOutput; waitForEnd: true }
    onExited: {
      const result = root.readResult(actionOutput.text)
      if (result.sessionKey) root.sessionKey = result.sessionKey
      root.feedback = result.error || result.message || ""
      cooldown.restart()
      root.refresh()
    }
  }
  property Timer networkRefreshTimer: Timer {
    id: networkRefresh
    interval: 100
    onTriggered: { if (networkProbe.running) restart(); else networkProbe.running = true }
  }
  property Timer monitorRetryTimer: Timer { id: monitorRetry; interval: 5000; onTriggered: monitor.running = true }
  property Process networkMonitorProcess: Process {
    id: monitor
    running: root.client === "gtk"
    command: ["/usr/bin/env","LC_ALL=C","/usr/bin/stdbuf","--output=L","/usr/bin/nmcli","monitor"]
    stdout: SplitParser { onRead: () => networkRefresh.restart() }
    onStarted: networkRefresh.start()
    onExited: { root.networkConnection = null; root.networkChecked = true; monitorRetry.restart() }
  }
  property Process networkProbeProcess: Process {
    id: networkProbe
    command: ["/usr/bin/env","LC_ALL=C","/usr/bin/nmcli","--wait","5","--terse","--fields","NAME,UUID,TYPE,STATE","connection","show","--active"]
    stdout: StdioCollector { id: network; waitForEnd: true }
    onExited: function(code) {
      const next = code === 0 && monitor.running ? Output.parseNetworkConnection(network.text) : null
      const previous = root.networkConnection
      if (next?.state === "Connected" && (previous?.state !== next.state || previous.id !== next.id)) {
        root.snapshot = Object.assign({}, root.snapshot, {detail: null})
        if (probe.running) probe.pending = true
        else probe.running = true
      }
      root.networkConnection = next
      root.networkChecked = true
    }
  }
}
