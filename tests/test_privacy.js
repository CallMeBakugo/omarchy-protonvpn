const assert = require("node:assert/strict")
const fs = require("node:fs")
const vm = require("node:vm")
const test = require("node:test")

const output = {}
vm.runInNewContext(fs.readFileSync(require.resolve("../CliOutput.js"), "utf8"), output)

test("only a confirmed tunnel can show ON", () => {
  const uuid = "12345678-1234-1234-1234-123456789abc"
  const tunnel = id => output.parseNetworkConnection("ProtonVPN Test:" + id + ":wireguard:activated")
  const live = tunnel(uuid)
  for (const detail of [undefined, null, {}, {uuid: ""}, {uuid: uuid.replace("1", "2")}]) {
    assert.equal(output.confirmedConnection(live, detail), null)
  }
  for (const invalid of ["", "invalid"]) {
    assert.equal(output.confirmedConnection(tunnel(invalid), {uuid: invalid}), null)
  }
  assert.equal(output.confirmedConnection(live, {uuid}).state, "Connected")
  assert.equal(output.confirmedConnection(output.parseNetworkConnection(""), {uuid}).state, "Disconnected")
})

test("CLI settings skip unlisted keys and retain subsequent approved fields", () => {
  const header = "Setting  Value\n-------  -----\n"
  const unknown = "future-key  private\nconstructor  private\n"
  assert.equal(output.parseConfiguration(header + unknown), null)
  const rows = output.parseConfiguration(header + unknown + "ipv6  On")
  assert.equal(JSON.stringify(rows), JSON.stringify([{label: "IPv6", value: "On"}]))
})

test("control requests change only stdin", () => {
  // Exercise the shared process bindings without launching Quickshell or Proton.
  const qml = fs.readFileSync(require.resolve("../VpnStatus.qml"), "utf8")
  const control = qml.split("component ControlProcess: Process {")[1].split("\n  }")[0]
  const command = control.match(/command: (.+)/)[1]
  const started = control.match(/onStarted: (.+)/)[1]
  const root = {helper: "controls.py", sessionKey: "ab".repeat(32)}
  const requests = [
    ["view"], ["search", "Hà Nội\n"], ["action", "NL#1"], ["set", "protocol", '"old"', '"new"']
  ]
  for (const params of requests) {
    const context = {root, params, write: data => data}
    assert.equal(JSON.stringify(vm.runInNewContext(command, context)), '["/usr/bin/python","-B","controls.py"]')
    assert.equal(vm.runInNewContext(started, context), root.sessionKey + "\n" + JSON.stringify(params) + "\n")
  }
})
