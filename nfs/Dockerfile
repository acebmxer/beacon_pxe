FROM alpine:3.24
# Kernel NFS server (nfsd) used to serve each image's live filesystem to clients
# without copying the whole ISO into client RAM. Runs privileged with host
# networking (see docker-compose.yml) because nfsd needs /proc/fs/nfsd and the
# host's nfsd kernel module.
# Alpine's security fixes for the base packages, on every build rather than
# whenever the base image is refreshed.
RUN apk upgrade --no-cache && apk add --no-cache nfs-utils
# A template: entrypoint.sh writes /etc/exports from it, with `*` replaced by
# the boot interface's subnet(s).
COPY exports /etc/beacon/exports.template
COPY entrypoint.sh /entrypoint.sh
RUN sed -i 's/\r//' /entrypoint.sh && chmod +x /entrypoint.sh
ENTRYPOINT ["/entrypoint.sh"]
