# Samba server exporting each Windows image's unpacked ISO tree to WinPE.
#
# WinPE (booted via wimboot) can't read the install media over iPXE sanhook under
# UEFI, so it mounts this SMB share instead and runs setup.exe from it. The share
# is read-only with guest access (no credentials) — it serves only public install
# media on a trusted boot network.
FROM alpine:3.24
# Alpine's security fixes for the base packages, on every build rather than
# whenever the base image is refreshed.
RUN apk upgrade --no-cache && apk add --no-cache samba-server
COPY smb.conf /etc/samba/smb.conf
COPY entrypoint.sh /entrypoint.sh
RUN sed -i 's/\r//' /entrypoint.sh && chmod +x /entrypoint.sh
ENTRYPOINT ["/entrypoint.sh"]
