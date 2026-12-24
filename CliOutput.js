function parseStatus(output) {
  const fields = {}
  for (const line of String(output).slice(0, 8192).split(/\r?\n/)) {
    const match = /^(Status|Server|Load|Protocol):\s*(\S.*)$/.exec(line.trim())
    if (match) fields[match[1]] = match[2].slice(0, 240)
  }

  const state = fields.Status
  if (!["Connected", "Disconnected", "Connecting", "Disconnecting"].includes(state)) return null

  return { state, server: fields.Server || "", load: fields.Load || "", protocol: fields.Protocol || "" }
}

const settingLabels = {
  "netshield": "NetShield",
  "kill-switch": "Kill switch",
  "port-forwarding": "Port forwarding",
  "custom-dns": "Custom DNS",
  "vpn-accelerator": "VPN Accelerator",
  "moderate-nat": "Moderate NAT",
  "ipv6": "IPv6",
  "anonymous-crash-reports": "Anonymous crash reports"
}

function parseConfiguration(output) {
  const lines = String(output).slice(0, 12288).split(/\r?\n/)
  const header = lines.findIndex(line => /^\s*Setting\s{2,}Value\s*$/.test(line))
  if (header < 0 || !/^\s*-+\s+-+\s*$/.test(lines[header + 1] || "")) return null

  const settings = []
  for (const line of lines.slice(header + 2, header + 32)) {
    const match = /^([a-z][a-z0-9-]*)\s{2,}(\S.*)$/.exec(line.trim())
    if (!match) break
    const key = match[1]
    if (!Object.prototype.hasOwnProperty.call(settingLabels, key)) continue
    settings.push({ label: settingLabels[key], value: match[2].slice(0, 512) })
  }
  return settings.length ? settings : null
}

function parseNetworkConnection(output) {
  const states = { activated: "Connected", activating: "Connecting", deactivating: "Disconnecting" }
  let connection = { id: "", state: "Disconnected", server: "" }

  for (const line of String(output).slice(0, 65536).split(/\r?\n/)) {
    const match = /^ProtonVPN ([^:]{1,240}):([^:]{0,64}):(?:wireguard|vpn|tun):(activated|activating|deactivating)$/.exec(line)
    if (!match) continue

    const candidate = { id: match[2], state: states[match[3]], server: match[1] === "Connection" ? "" : match[1] }
    if (candidate.state === "Connected") return candidate
    if (candidate.state === "Connecting" || connection.state === "Disconnected") connection = candidate
  }

  return connection
}

function confirmedConnection(live, detail) {
  if (!live || live.state !== "Connected") return live
  if (!detail || live.id !== detail.uuid || !/^[a-f0-9]{8}(-[a-f0-9]{4}){3}-[a-f0-9]{12}$/.test(live.id)) return null
  return { state: live.state, server: detail.server || live.server, protocol: detail.protocol || "" }
}
