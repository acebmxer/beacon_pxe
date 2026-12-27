# ---------------------------------------------------------------------------
# Stage 1: build the iPXE network boot programs from source.
#   ipxe.pxe -> legacy BIOS clients (served as undionly.kpxe)
#   ipxe.efi -> UEFI clients
# An embedded script makes the binaries self-chaining: the instant iPXE starts
# it pulls http://${next-server}/boot.ipxe, so an existing DHCP server only needs
# next-server + filename. Building (vs downloading boot.ipxe.org binaries) is what
# lets us embed that script and guarantees matching BIOS + UEFI binaries.
#
# In the legacy BIOS build we enable iPXE's native USB host-controller and HID
# keyboard drivers (see the config override below), so iPXE
# drives the USB keyboard ITSELF instead of depending on the firmware's legacy
# USB support. On BIOS machines whose firmware never enumerates the USB keyboard
# pre-OS (no Caps/Num lock LEDs, dead keys at the boot menu), this is what makes
# the keyboard work. Because native USB needs real NIC + USB drivers, the BIOS
# target is ipxe.pxe, NOT undionly.kpxe: undionly is UNDI-only and carries no
# native drivers, so it can't drive USB. The UEFI build has no native USB: the
# firmware's own keyboard driver is used.
# ---------------------------------------------------------------------------
FROM debian:bookworm-slim AS ipxe
# Which iPXE revision to build (branch, tag, or commit).
#
# PINNED ON PURPOSE. This tracked "master" until 2026-08-24, which meant every
# rebuild silently swapped in whatever iPXE HEAD happened to be that day -- the
# bootloader changing underneath you is not something you want to discover while
# debugging a boot failure. This commit is the build verified to boot both a UEFI
# VM and a physical laptop (it reports itself as "iPXE/2.0.0+ (gd86e8)").
#
# To move the pin: build with --build-arg IPXE_REF=<ref>, verify a real client
# boots, then update this default to the full SHA of what you tested.
ARG IPXE_REF=d86e86dff8c0091bc16b79c3190e6e2f05d4eda9
RUN apt-get update && apt-get install -y --no-install-recommends \
        git make gcc gcc-multilib binutils perl liblzma-dev mtools ca-certificates \
    && rm -rf /var/lib/apt/lists/*
RUN git clone https://github.com/ipxe/ipxe.git /ipxe \
    && git -C /ipxe checkout "$IPXE_REF"
WORKDIR /ipxe/src
# ${next-server} alone is NOT safe here. Under proxyDHCP the client's own DHCP
# server owns that field and routers routinely stamp it with their own address,
# so iPXE would chain to the router and get a 403 instead of our menu. iPXE
# exposes the proxyDHCP offer separately as ${proxydhcp/*}, which is only set
# when a proxy actually answered -- so prefer it, and fall back to ${next-server}
# for the external-DHCP case where the admin points next-server at this box.
# Note we never chain ${filename}: with an external DHCP server that is
# "ipxe.efi", which would reload iPXE into an infinite loop.
RUN cat > chain.ipxe <<'IPXE'
#!ipxe
dhcp || dhcp
set menu-url http://${next-server}/boot.ipxe
isset ${proxydhcp/next-server} && set menu-url http://${proxydhcp/next-server}/boot.ipxe ||
chain ${menu-url} || shell
IPXE
# Enable iPXE's native USB stack + HID keyboard (BIOS build only) so the boot menu works on
# machines whose firmware doesn't hand a USB keyboard to the pre-OS environment.
# USB_HCD_* are the host-controller drivers (xHCI = USB3, the one modern desktops
# use; EHCI/UHCI for older ports); USB_KEYBOARD is the HID keyboard driver and is
# commented out in mainline iPXE by default.  config/local/ is iPXE's supported
# override dir, so we don't patch tracked headers.
# UEFI build: no native USB at all. iPXE's EFI build otherwise takes the USB
# controllers away from the firmware when it starts, and a NanoKVM PCIe keyboard
# that worked in the firmware went dead at the boot menu (#78). With iPXE leaving
# the controllers alone, the firmware's own USB keyboard driver keeps running. The cost: iPXE's own USB network drivers are not in the UEFI
# build, so a USB network adapter has to be one the firmware itself supports.
RUN mkdir -p config/local \
    && printf '#if defined ( PLATFORM_efi )\n#undef USB_HCD_XHCI\n#undef USB_HCD_EHCI\n#undef USB_HCD_UHCI\n#undef USB_KEYBOARD\n#else\n#define USB_HCD_XHCI\n#define USB_HCD_EHCI\n#define USB_HCD_UHCI\n#define USB_KEYBOARD\n#endif\n' \
        > config/local/usb.h
# Build with iPXE's default plain VGA text console.  CONSOLE_FRAMEBUFFER is left
# off on purpose: in framebuffer mode iPXE's keypress decoding drops the ANSI
# escape sequences the arrow keys emit, so only number keys move the boot-menu
# highlight.  Plain text mode decodes the arrow keys correctly.
# BIOS target is ipxe.pxe (full native drivers), not undionly.kpxe (UNDI-only,
# no native USB).  ipxe.efi already supports native drivers under UEFI.
#
# UEFI build leaves out iPXE's own "golan" driver (Mellanox ConnectX-4 and
# newer, e.g. ConnectX-4 Lx). With it, iPXE takes the card over from the
# firmware and then gets no DHCP answer ("No configuration methods succeeded"),
# although the card's own firmware driver works fine. Without it, iPXE uses the
# firmware's driver for those cards (as iPXE does for any card it has no driver
# for) and every other card keeps its native driver. Done with a wrapper
# makefile so no tracked iPXE file is patched. Do not add a second copy of this
# list elsewhere.
RUN printf 'include Makefile\nDRIVERS_ipxe := $(filter-out golan,$(DRIVERS_ipxe))\n' > nogolan.mk \
    && make -j"$(nproc)" EMBED=chain.ipxe bin/ipxe.pxe \
    && make -f nogolan.mk -j"$(nproc)" EMBED=chain.ipxe bin-x86_64-efi/ipxe.efi

# ---------------------------------------------------------------------------
# Stage 2: dnsmasq (proxyDHCP/DHCP + TFTP) with the binaries baked into /tftp.
# Config is read from /dnsmasq/dnsmasq.conf, generated by the web app onto a
# shared named volume.
# ---------------------------------------------------------------------------
FROM alpine:3.24
# Alpine's security fixes for the base packages, on every build rather than
# whenever the base image is refreshed.
RUN apk upgrade --no-cache && apk add --no-cache dnsmasq
# Served as undionly.kpxe so dnsmasq's pxe-service filename is unchanged; the
# bytes are the native-driver ipxe.pxe build (see stage 1).
COPY --from=ipxe /ipxe/src/bin/ipxe.pxe             /tftp/undionly.kpxe
COPY --from=ipxe /ipxe/src/bin-x86_64-efi/ipxe.efi  /tftp/ipxe.efi
# log-facility is set in the generated conf (a file on the shared volume) so the
# web app can read recent clients off it; don't override it to stderr here.
# The entrypoint runs dnsmasq and restarts it when the web app rewrites the conf.
COPY entrypoint.sh /entrypoint.sh
RUN sed -i 's/\r//' /entrypoint.sh && chmod +x /entrypoint.sh
ENTRYPOINT ["/entrypoint.sh"]
