# Caddy with a DNS provider plugin, needed for the Let's Encrypt DNS-01 challenge (the hub is not
# reachable from the internet, so the HTTP challenge cannot work). Default plugin: DuckDNS (free *.duckdns.org name, see #457); build
# with CADDY_DNS_PLUGIN=github.com/caddy-dns/<provider> and change the `dns` line in the Caddyfile.
ARG CADDY_VERSION=2.10
FROM caddy:${CADDY_VERSION}-builder AS builder
ARG CADDY_DNS_PLUGIN=github.com/caddy-dns/duckdns
RUN xcaddy build --with ${CADDY_DNS_PLUGIN}

FROM caddy:${CADDY_VERSION}
COPY --from=builder /usr/bin/caddy /usr/bin/caddy
