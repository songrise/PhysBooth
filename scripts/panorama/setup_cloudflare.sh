#!/usr/bin/env bash
# Run with bash, then source ~/.config/physbooth/cloudflare.env in the deploy shell.
set +x
set -euo pipefail
umask 077

if [[ $# != 1 || ! $1 =~ ^[[:xdigit:]]{32}$ ]]; then
    echo 'Usage: bash scripts/panorama/setup_cloudflare.sh ACCOUNT_ID' >&2
    exit 2
fi
dir="$HOME/.config/physbooth"
dest="$dir/cloudflare.env"
if [[ -e "$dest" || -L "$dest" ]]; then
    read -r -p "Replace $dest? [y/N] " answer
    [[ $answer == [yY] ]] || exit 1
fi

IFS= read -rs -p 'Cloudflare API Token (hidden): ' token
printf '\n'
if [[ -z $token || $token == *[[:space:]]* ]]; then
    echo 'Empty token or unexpected whitespace. Nothing saved.' >&2
    exit 1
fi

mkdir -p -- "$dir"
tmp=$(mktemp "$dir/.cloudflare.XXXXXXXX")
trap 'rm -f -- "$tmp"' EXIT
{
    printf 'export CLOUDFLARE_ACCOUNT_ID=%q\n' "$1"
    printf 'export CLOUDFLARE_API_TOKEN=%q\n' "$token"
} > "$tmp"
unset token
mv -fT -- "$tmp" "$dest"
trap - EXIT
printf 'Saved %s (600). To load in Bash, run:\n  source ~/.config/physbooth/cloudflare.env\n' "$dest"
