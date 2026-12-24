#!/bin/sh
# Minimal HTTP/1.1 handler for CloudDeploy local verification.
# Never echoes APP_SECRET; only reports whether it is configured.

read -r request_line || exit 0
path=$(printf '%s' "$request_line" | awk '{print $2}')

# Drain remaining request headers.
while IFS= read -r line; do
  line=$(printf '%s' "$line" | tr -d '\r')
  [ -z "$line" ] && break
done

version="${APP_VERSION:-v1}"
greeting="${APP_GREETING:-hello-from-clouddeploy}"
if [ -n "${APP_SECRET:-}" ]; then
  secret_set="yes"
else
  secret_set="no"
fi

case "$path" in
  /health|/health/*)
    body="{\"status\":\"ok\",\"version\":\"${version}\"}"
    content_type="application/json"
    ;;
  *)
    body="version=${version} greeting=${greeting} secret_set=${secret_set}"
    content_type="text/plain"
    ;;
esac

body_len=$(printf '%s' "$body" | wc -c | tr -d ' ')
printf 'HTTP/1.1 200 OK\r\nContent-Type: %s\r\nContent-Length: %d\r\nConnection: close\r\n\r\n%s' \
  "$content_type" "$body_len" "$body"
