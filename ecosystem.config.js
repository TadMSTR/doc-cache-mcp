// PM2 process definition for forge deployment.
// Runs the installed entry point over streamable-http bound to loopback. No secrets here —
// the server holds no credentials; its only write surface is doc-sync.yml + the docs cache.
// Deploy (sysadmin): `forge-deploy doc-cache-mcp` builds each release from uv.lock (with the
// telemetry extra) into /opt/venvs/doc-cache-mcp/releases/<sha>, moves `current` and restarts
// this process; README.md "Deploy". A change to this file needs a delete + start (PM2 keeps
// the exec path and env of the process it started), not a restart.
// cwd is the venv root, not the agent-writable checkout.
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
      // Optional telemetry (off unless set):
      // OTEL_EXPORTER_OTLP_ENDPOINT: "http://127.0.0.1:4317",
    },
    restart_delay: 5000,
    max_restarts: 10,
    watch: false,
  }]
};
