// PM2 process definition for forge deployment.
// Runs the installed entry point over streamable-http bound to loopback. No secret is
// written in this file, but it READS one: INFLUXDB_URL and INFLUXDB_TOKEN come from
// ~/.secrets/forge.env, parsed here at load time (PM2 6.x has no --env-file; same pattern
// as dockhand-mcp's ecosystem.config.js). Only those two names pass, through the named-key
// list below; nothing else in forge.env reaches the process. A missing or unreadable file,
// or a missing key, leaves the var unset: the server still starts, metrics stay off and it logs `influx_disabled`
// once (vikunja#1298). Before 0.4.2 these vars arrived only by leaking from an interactive
// shell, so a clean recreate turned metrics off without a word.
// Deploy (sysadmin): `forge-deploy doc-cache-mcp` builds each release from uv.lock (with the
// telemetry extra) into /opt/venvs/doc-cache-mcp/releases/<sha>, moves `current` and restarts
// this process; README.md "Deploy". A change to this file needs a delete + start (PM2 keeps
// the exec path and env of the process it started), not a restart.
// cwd is the venv root, not the agent-writable checkout.
"use strict";

const fs = require("fs");
const os = require("os");
const path = require("path");

function parseEnvFile(filePath) {
  const env = {};
  // A missing or unreadable file (a mode or owner change, a directory) leaves every key
  // unset. Throwing here would stop PM2 loading this file, and the server with it, for an
  // optional metrics credential.
  let text;
  try {
    text = fs.readFileSync(filePath, "utf8");
  } catch {
    return env;
  }
  for (const line of text.split("\n")) {
    const trimmed = line.trim();
    if (!trimmed || trimmed.startsWith("#") || !trimmed.includes("=")) continue;
    const idx = trimmed.indexOf("=");
    let value = trimmed.slice(idx + 1).trim();
    // A quoted value keeps everything inside its quotes, `#` included; an unquoted one
    // ends at ` #`, an inline comment. Without this a commented line would hand the
    // comment text to the client as part of the URL or token.
    // A value that opens a quote it never closes (a multi-line quoted value, cut by the
    // line split) is dropped: the key stays unset, which the server reports at startup.
    const quoted = value.match(/^(["'])(.*?)\1(\s+#.*)?$/);
    if (!quoted && /^["']/.test(value)) continue;
    value = quoted ? quoted[2] : value.replace(/\s+#.*$/, "");
    env[trimmed.slice(0, idx).trim()] = value;
  }
  return env;
}

const sharedEnv = parseEnvFile(path.join(os.homedir(), ".secrets", "forge.env"));

// The ONLY forge.env names this process gets. Never spread sharedEnv into env:
// tests/test_ecosystem_env.py fails if any other key gets through.
const influxEnv = {};
for (const key of ["INFLUXDB_URL", "INFLUXDB_TOKEN"]) {
  if (sharedEnv[key]) influxEnv[key] = sharedEnv[key];
}

module.exports = {
  apps: [{
    name: "doc-cache-mcp",
    script: "/opt/venvs/doc-cache-mcp/current/bin/doc-cache-mcp",
    cwd: "/opt/venvs/doc-cache-mcp",
    interpreter: "none",
    env: {
      LOG_LEVEL: "INFO",
      DOC_CACHE_MCP_TRANSPORT: "http",
      DOC_CACHE_MCP_HOST: "127.0.0.1",
      DOC_CACHE_MCP_PORT: "8503",
      DOC_CACHE_MCP_DOCSYNC_PATH: "/home/ted/scripts/doc-sync.py",
      DOC_CACHE_MCP_CONFIG_PATH: "/home/ted/docs/doc-sync.yml",
      // The deploy-only clone (deploy-standard p4), not the agents' working clone: the
      // allowlist is a control, so by policy it moves only through forge-deploy (the
      // edit tools are gated; shell writes as the same user are not yet).
      DOC_CACHE_MCP_ALLOWLIST_PATH: "/home/ted/deploy/host-forge-scripts/doc-cache-allowlist.yml",
      // Push capability (vikunja#363) — enabled 2026-08-13 so research can
      // complete docs-cache preflights unaided. The commit repo is the one
      // CONFIG_PATH resolves into: since 2026-11-11 that is the dedicated
      // host-forge/doc-cache repo, and the deploy key is write-scoped to
      // that repo only. It has no access to host-forge/scripts.
      DOC_CACHE_MCP_GIT_PUSH: "true",
      DOC_CACHE_MCP_DEPLOY_KEY_PATH: "/home/ted/.secrets/doc-cache-mcp-deploy",
      DOC_CACHE_MCP_AUDIT_LOG_DIR: "/home/ted/.claude/comms/logs",
      // Metrics. The database is the one Grafana reads (vikunja#1172); URL and token
      // come from forge.env above.
      INFLUXDB_DATABASE: "forge",
      ...influxEnv,
      // Optional telemetry (off unless set):
      // OTEL_EXPORTER_OTLP_ENDPOINT: "http://127.0.0.1:4317",
    },
    restart_delay: 5000,
    max_restarts: 10,
    watch: false,
  }]
};
