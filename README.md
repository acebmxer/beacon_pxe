# Beacon

[![CI](https://github.com/acebmxer/beacon_pxe/actions/workflows/ci.yml/badge.svg)](https://github.com/acebmxer/beacon_pxe/actions/workflows/ci.yml)
[![Publish images](https://github.com/acebmxer/beacon_pxe/actions/workflows/publish.yml/badge.svg)](https://github.com/acebmxer/beacon_pxe/actions/workflows/publish.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)
[![Version](https://img.shields.io/github/v/release/acebmxer/beacon_pxe?label=version&color=brightgreen)](https://github.com/acebmxer/beacon_pxe/releases/latest)
[![Last commit](https://img.shields.io/github/last-commit/acebmxer/beacon_pxe)](https://github.com/acebmxer/beacon_pxe/commits)
[![Issues](https://img.shields.io/github/issues/acebmxer/beacon_pxe)](https://github.com/acebmxer/beacon_pxe/issues)
[![Stars](https://img.shields.io/github/stars/acebmxer/beacon_pxe)](https://github.com/acebmxer/beacon_pxe/stargazers)
[![Forks](https://img.shields.io/github/forks/acebmxer/beacon_pxe)](https://github.com/acebmxer/beacon_pxe/forks)
[![Unique cloners](https://img.shields.io/badge/unique%20cloners-59-brightgreen)](https://github.com/acebmxer/beacon_pxe/graphs/traffic)
[![Python](https://img.shields.io/badge/python-3.12-3776AB?logo=python&logoColor=white)](web/Dockerfile)
[![FastAPI](https://img.shields.io/badge/fastapi-web%20console-009688?logo=fastapi&logoColor=white)](web/requirements.txt)
[![Docker](https://img.shields.io/badge/docker-compose-2496ED?logo=docker&logoColor=white)](docker-compose.yml)
[![Platform: Linux](https://img.shields.io/badge/platform-linux-333333?logo=linux&logoColor=white)](#quick-start)
[![Tests](https://img.shields.io/badge/tests-373%20unit-informational)](https://github.com/acebmxer/beacon_pxe/actions/workflows/ci.yml)
[![Lint: Ruff](https://img.shields.io/badge/lint-ruff-D7FF64?logo=ruff&logoColor=black)](web/ruff.toml)
[![Security: Trivy](https://img.shields.io/badge/security-trivy%20scanned-1904DA?logo=aqua&logoColor=white)](https://github.com/acebmxer/beacon_pxe/actions/workflows/ci.yml)
[![PXE: BIOS + UEFI](https://img.shields.io/badge/pxe-BIOS%20%2B%20UEFI-informational)](#dhcp-modes)

**Website:** [beaconpxe.pozzatech.com](https://beaconpxe.pozzatech.com/)

A self-hosted PXE/iPXE boot server with a login-protected web console. It
netboots **BIOS and UEFI** clients from a single menu, turns uploaded **ISOs**
into boot entries (Linux, Windows, XCP-NG, ReactOS/LiberNT), and runs as a small Docker Compose
stack.

## Quick start

Prebuilt images are on GHCR, so you only need the compose file and an `.env`:

```bash
mkdir beacon && cd beacon
curl -O https://raw.githubusercontent.com/acebmxer/beacon_pxe/main/docker-compose.yml
curl -o .env https://raw.githubusercontent.com/acebmxer/beacon_pxe/main/.env.example
sed -i "s|^PROJECT_DIR=.*|PROJECT_DIR=$(pwd)|" .env  # this folder; the Update button restarts the stack from it
sed -i "s|^SECRET_KEY=.*|SECRET_KEY=$(openssl rand -hex 32)|" .env  # else everyone is signed out on each restart
# edit .env: SERVER_IP, BOOT_INTERFACE, ADMIN_PASSWORD (leave blank to auto-generate)
mkdir -p data/drivers
docker compose up -d
```

If you left `ADMIN_PASSWORD` blank, read the generated one from the data folder
(it is deleted once you change the admin password):

```bash
docker compose exec web cat /data/initial-admin-password
```

Open **http://&lt;server-ip&gt;:8080**, log in, and finish the first-run wizard
(server IP, boot interface, DHCP mode). Cloning the repo instead? `./setup.sh`
does all of the above.

## DHCP modes

Chosen in the wizard, changeable under **Server Settings**:

- **proxyDHCP** (recommended) — runs alongside your existing DHCP server (e.g. a
  router); answers only the PXE/boot part, never hands out IPs.
- **Full DHCP** — Beacon *is* the DHCP server. Use only if nothing else serves
  DHCP on the segment.
- **External DHCP** — your DHCP server points clients at Beacon; Beacon serves
  only the iPXE binaries over TFTP.

## Images

Upload an `.iso` in the web UI and it becomes a boot-menu entry — the kernel and
initrd are extracted automatically. Linux, **Windows** (installer via WinPE),
**XCP-NG** and **ReactOS-family** ISOs such as LiberNT (booted whole) are
supported. Entries can be enabled/disabled and have their boot
args edited, and several can be ticked to reprocess or delete together. For an installer or live desktop without keeping an ISO, **Add from a
netboot catalog** keeps just the boot files (and, for a live desktop, its root
filesystem) for Debian, Ubuntu and its flavours, Fedora and its spins, Rocky Linux,
AlmaLinux, CentOS Stream, openSUSE Leap and Tumbleweed, Linux Mint, Kali, Arch (with
EndeavourOS and CachyOS), Alpine and XCP-ng; custom entries add other distros' installers — see the
[guide](docs/guide.md#netboot-installers-no-iso).

**Windows** needs SMB ports **139 + 445** reachable, and on Intel VMD / AMD RAID
machines needs a storage driver or Setup shows an empty disk list. Stage storage
*and* NIC drivers on the **Windows Drivers** page — the built-in catalog can
fetch known-good Intel/AMD packs in one click.

Drag entries to set the boot-menu order, and mark one as the **default** — it's
highlighted, flagged with a ★, and is the only thing that starts the countdown
(timeout set under **Server Settings**, `0` disables it). With nothing marked,
the menu waits for a human instead of booting anything on its own.

Details — per-distro boot args, how Windows/XCP-NG/ReactOS boot, driver staging, the
service architecture — are in **[docs/guide.md](docs/guide.md)**.

## Updating

```bash
docker compose pull && docker compose up -d   # update
docker compose down                           # stop (data kept)
docker compose down -v                        # stop + drop unpacked-image volumes
```

The admin UI can self-update too (**Settings → Updates**). `BEACON_TAG` in `.env`
selects the channel: `stable` or `latest`, which are the same (releases). Turn on
**Include beta versions** under **Settings → Updates** to also be offered the beta
builds published by hand from `dev` (pre-release): whichever of the latest beta
and the latest release is newer.

**Server Settings → Backup & restore** downloads the database (users, settings,
image metadata) as `beacon-backup.db`, and restores one. It is a configuration
snapshot: uploaded ISOs live in `./data` and aren't part of it, so images come
back listed but marked *needs reprocess* until you reprocess them from the ISO.
Restoring shows a preview of every change first, then swaps the database in and
restarts Beacon — see the [guide](docs/guide.md#backup-and-restore) for what it
keeps from the current host and how to undo one. `GET /healthz` is an
unauthenticated liveness probe for monitoring.

> **Updates never touch `docker-compose.yml` or `.env`.** When a release changes
> either, the [CHANGELOG](CHANGELOG.md) says so — re-fetch the file and re-run
> `docker compose up -d`.

## Troubleshooting

- **Client times out fetching the boot file while every container shows `Up`** —
  the host firewall is dropping it. Beacon's services listen below port 1025,
  which firewalld/ufw block by default. Open **69/udp** (TFTP), **67 + 4011/udp**
  (DHCP), **80/tcp** (HTTP), **139 + 445/tcp** (SMB, Windows), and
  **111 / 2049 / 20048** (NFS, live Linux and Fedora/RHEL installers).
- **Windows Setup fails partway (`0x80070035`) on a disk with old partitions** —
  delete them at Setup's disk screen. Standard dirty-disk behaviour, not a Beacon
  bug.

More cases (DHCP conflicts, Xen link-up, NFS, SMB) are in
**[docs/troubleshooting.md](docs/troubleshooting.md)**.

## Accounts and API access

Each user can turn on **two-factor authentication** from **My Profile**: scan the
QR code with any authenticator app (or type the secret in), confirm a code, and
logins then require the 6-digit code as well as the password. Disabling it asks
for the account password.

**My Profile** also issues a Bearer token for scripts, so automation doesn't need
a browser session or a stored password:

```bash
curl -H "Authorization: Bearer $TOKEN" http://<server-ip>:8080/api/events
```

The token carries its account's role and can be revoked or regenerated at any
time. See **[docs/guide.md](docs/guide.md)** for the API endpoints.

## Security

The UI is HTTP on port 8080 — put it behind a TLS reverse proxy for anything past
a trusted LAN. The `web` container mounts the Docker socket (for self-update and
the restart after a restore), which is **root-equivalent on the host** — an
accepted trade-off; remove the mount to opt out. NFS exports only to the boot
interface's subnet, and Samba listens only on the boot interface. Passwords must be ≥ 12
characters, login is rate-limited per client IP (the lockout is persisted, so
restarting the stack doesn't clear it), and accounts can require a TOTP second
factor.

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md) and the
[Code of Conduct](CODE_OF_CONDUCT.md). Pull requests target `dev`. Bugs and
ideas go in the [issues](https://github.com/acebmxer/beacon_pxe/issues); to
report a security problem, see [SECURITY.md](SECURITY.md).

## License

Beacon's code is [MIT](LICENSE). Bundled components (dnsmasq, samba, iPXE,
wimboot, …) keep their own licenses — see
[THIRD_PARTY_LICENSES.md](THIRD_PARTY_LICENSES.md).
