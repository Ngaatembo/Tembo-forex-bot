#!/bin/sh
# Tembo family access gate.
#
# The public Cloudflare tunnel points at this nginx front door. Without a
# password gate, anyone holding the (random) tunnel URL could use Tembo.
# This entrypoint writes the HTTP Basic Auth file from environment
# variables supplied by docker-compose (.env.selfhost, gitignored), using
# the RFC 2307 "{SHA}" format that nginx supports natively.
set -eu

if [ -z "${TEMBO_FAMILY_USER:-}" ] || [ -z "${TEMBO_FAMILY_PASSWORD:-}" ]; then
    echo "FATAL: TEMBO_FAMILY_USER / TEMBO_FAMILY_PASSWORD are not set." >&2
    echo "Refusing to serve Tembo without a password gate (see SELFHOST.md)." >&2
    exit 1
fi

hash=$(printf '%s' "$TEMBO_FAMILY_PASSWORD" | openssl dgst -sha1 -binary | openssl base64)
printf '%s:{SHA}%s\n' "$TEMBO_FAMILY_USER" "$hash" > /etc/nginx/.htpasswd
# Readable by the nginx worker user (it contains a hash, never the password).
chmod 644 /etc/nginx/.htpasswd
echo "Tembo family password gate enabled for user '$TEMBO_FAMILY_USER'."
