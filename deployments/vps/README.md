# Plane MCP on the VPS

The client endpoint is `https://mcp-plane.alpacapurpura.lat/http/api-key/mcp`. Use
Streamable HTTP with a Plane personal access token in the
`Authorization: Bearer <token>` header and the workspace in
`X-Workspace-Slug: <workspace-slug>`. Store the token in the client's secret
store. OAuth-only clients require an OAuth integration before they can connect.

## Release and rollback

Pull requests to `main` run the Python test suite with locked dependencies.
Merging to `main` runs the suite again and builds the Linux amd64 image. GitHub
Actions starts the image as an unprivileged user and checks the MCP Bearer
challenge before publishing to GHCR. The deploy job sends the image digest and
its short-lived package read token over SSH. The VPS pulls the image before
replacing the container. It checks both the container and the Traefik route
before recording the release. If those checks fail, it restores the last
healthy image when available. Replacing the single container briefly interrupts
connections.

For an on-demand release, run **Plane MCP VPS** from `main` with `deploy`.
Use `status` to see both release digests and container health. Use `rollback`
to switch to the previous locally cached image. Keep the two recorded images
on the VPS for rollback. Revert the faulty commit on `main` to make a rollback
survive the next automatic release.

## VPS setup and ownership

The MCP deployment has its own Compose project. It joins Traefik's existing
`web_gateway` network, publishes no Docker host port, and calls Plane at
`https://plane.alpacapurpura.lat`. Traefik serves only the MCP API-key endpoint
on its new hostname. The server keeps no Plane token or application data on disk.

Install `compose.yml`, `deploy` and `probe` from this directory into
`/opt/plane-mcp-vps` as root. Keep the directory and files root-owned. Use mode
`0644` for Compose and `0755` for the scripts. Create a root-owned `0700`
`/var/lib/plane-mcp-vps` for the release state. Registry credentials use a
temporary directory under `/run`.
Apply changes to these host files over administrative SSH before relying on
them in a release.

Create a dedicated `plane-mcp-ci` system user with a locked password and a
root-owned home at `/var/lib/plane-mcp-ci`. Generate a dedicated SSH keypair for
the GitHub environment and put its public key into the account's root-owned
`authorized_keys`, prefixed with
`restrict,command="/usr/bin/sudo -n /opt/plane-mcp-vps/deploy"`. Grant it only
this sudo rule and validate it with `visudo`.

```sudoers
plane-mcp-ci ALL=(root) NOPASSWD: /opt/plane-mcp-vps/deploy ""
```

Limit the `plane-mcp-vps` GitHub environment to the `main` branch. Configure the
`MCP_SSH_KEY` environment secret and the `MCP_VPS_HOST` and
`MCP_KNOWN_HOSTS` environment variables. Obtain the host key over the trusted
administrative SSH connection and format it as a known-hosts entry for port
`22022`. GHCR publishing and pulling use the workflow token from this repo,
with write and read permissions in separate jobs.

## Cloudflare and verification

Create a proxied `A` record named `mcp-plane` pointing to `161.132.41.191`.
Traefik uses the existing Let's Encrypt resolver for the new hostname. Use
Full (strict) origin TLS and keep caching bypassed for the MCP endpoint.
Avoid an interactive Cloudflare challenge on the MCP path so clients can
complete the protocol exchange.

Once DNS and TLS are ready, run the probe from outside the VPS.

```bash
deployments/vps/probe https://mcp-plane.alpacapurpura.lat/http/api-key/mcp
```

An unauthenticated request should receive an MCP Bearer challenge. From a
client, initialize with a Plane token and list tools or projects to check
authenticated access.
