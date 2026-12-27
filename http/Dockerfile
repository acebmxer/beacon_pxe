# nginx serving the HTTP boot root to iPXE clients, with the Beacon config baked
# in so end users need only the compose file (no repo checkout).
FROM nginx:alpine
# Alpine's security fixes for the base packages, on every build rather than
# whenever the base image is refreshed.
RUN apk upgrade --no-cache
COPY nginx.conf /etc/nginx/conf.d/default.conf
