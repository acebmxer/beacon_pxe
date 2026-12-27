# Security policy

## Supported versions

| Version | Supported |
| --- | --- |
| Latest release | :white_check_mark: |
| Older releases | :x: |

Beacon is pre-1.0. Fixes go into the next release rather than being backported.
Update under **Settings → Updates**, or with
`docker compose pull && docker compose up -d`.

## Reporting a vulnerability

Report privately through GitHub, not in a public issue:

1. Open the [Security tab](https://github.com/acebmxer/beacon_pxe/security) of
   this repository.
2. Choose **Report a vulnerability**.
3. Describe the issue, how to reproduce it, and what an attacker gains.

Expect an acknowledgement within a few days. Please give a reasonable window
for a fix before disclosing publicly.

## Scope

In scope: signing in, two-factor codes, user roles and API tokens; anything
that lets someone without an admin login change settings, images or boot
entries; uploading and unpacking ISOs and drivers; restoring a backup; the
update button; and anything that reaches the host through the Docker socket
without an admin login.

Out of scope, because Beacon works this way on purpose:

- Boot files, uploaded images and the Windows install share can be read without
  a login by anyone who can reach Beacon's boot services. A PC that is network
  booting has no login to give.
- The web console is plain HTTP. Put it behind a TLS reverse proxy for anything
  past a trusted LAN.
- The `web` container has the Docker socket, so an admin of Beacon can control
  the host. The README's Security section says how to opt out.

Also out of scope: problems in iPXE, dnsmasq, Samba or an installer itself
(report those to their projects), and anything requiring an attacker to already
have root on the host.
