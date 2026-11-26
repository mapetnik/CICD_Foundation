#!/usr/bin/env bash
set -euo pipefail

mode="${1:?Select encrypt or decrypt}"
plan="${2:?Provide the saved plan path}"
key="${PLAN_KEY:-}"
if [[ ${#key} -lt 32 || "$key" == *$'\n'* || "$key" == *$'\r'* ]]; then
  echo "Configure a protected, single-line plan encryption key with at least 32 characters." >&2
  exit 1
fi
unset PLAN_KEY
umask 077

case "$mode" in
  encrypt) source="$plan"; output="$plan.gpg"; args=(--symmetric --cipher-algo AES256) ;;
  decrypt) source="$plan.gpg"; output="$plan"; args=(--decrypt) ;;
  *) exit 2 ;;
esac
temporary=$(mktemp "$output.XXXXXXXX")
trap 'rm -f -- "$temporary"' EXIT
printf '%s\n' "$key" | gpg --batch --yes --no-symkey-cache --pinentry-mode loopback \
  --passphrase-fd 0 "${args[@]}" --output "$temporary" -- "$source"
mv -f -- "$temporary" "$output"
