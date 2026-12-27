# Sidecar that restarts the dnsmasq container when the web app regenerates its
# config. Built on docker:cli (has `docker` + `stat`); the watch script is baked
# in so end users need only the compose file.
#
# No longer part of docker-compose.yml: the dnsmasq container now restarts
# dnsmasq itself (dnsmasq/entrypoint.sh), so nothing but this needed the socket.
# Still built and published so older compose files that list it keep working.
FROM docker:cli
# Alpine's security fixes for the base packages, on every build rather than
# whenever the base image is refreshed.
# The buildx and compose plugins are not used here, so they go.
RUN apk upgrade --no-cache && rm -rf /usr/local/libexec/docker/cli-plugins
COPY reload.sh /reload.sh
RUN sed -i 's/\r//' /reload.sh
ENTRYPOINT ["/bin/sh", "/reload.sh"]
