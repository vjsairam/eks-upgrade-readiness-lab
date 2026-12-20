#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
mkdir -p .local/bin
[[ $(uname -sm) == 'Linux x86_64' ]] || { echo "Install kind v0.33.0 for your OS and architecture"; exit 1; }
file=$(mktemp .local/bin/kind.XXXXXX)
trap 'rm -f "$file"' EXIT
curl -fsSL --retry 2 -o "$file" https://github.com/kubernetes-sigs/kind/releases/download/v0.33.0/kind-linux-amd64
echo "aee6151561422756b764a4ae28e7f44cda5af5a9eead3cc9985112b1de8d8e0d  $file" | sha256sum -c -
chmod 755 "$file"
mv "$file" .local/bin/kind
