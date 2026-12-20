#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
umask 077
export PATH="$PWD/.local/bin:$PATH"
mkdir -p results .local
scratch=$(mktemp -d "$PWD/.local/run.XXXXXXXX")
export KUBECONFIG="$scratch/kubeconfig"
run="results/$(date -u +%Y%m%dT%H%M%SZ)"
mkdir "$run"
name=""
cleanup() {
    if [[ -n "$name" ]]; then
        kind delete cluster --name "$name" --kubeconfig "$KUBECONFIG" || return 1
        name=""
    fi
}
trap 'cleanup && rm -rf -- "$scratch"' EXIT
img=nginx@sha256:83cc137be6094da4a311e2882a048eb15d463ff06250f4c05dd611d27468bdce
docker image inspect "$img" >/dev/null 2>&1 || docker pull -q "$img"
docker tag "$img" nginx:rehearsal-11d27468bdce
while read -r version digest <&3; do
    name="upgrade-$(openssl rand -hex 5)"
    kind create cluster --name "$name" --kubeconfig "$KUBECONFIG" --wait 120s --image "kindest/node:v$version@sha256:$digest"
    kind load docker-image --name "$name" nginx:rehearsal-11d27468bdce
    k=(kubectl --context "kind-$name")
    "${k[@]}" create namespace checkout
    "${k[@]}" apply --dry-run=server -f fixtures/checkout.yaml
    if "${k[@]}" apply --dry-run=server -f fixtures/removed.yaml 2>"$scratch/rejection"; then
        echo "Removed API was accepted" >&2
        exit 1
    fi
    grep -Eq 'no matches for kind "Deployment".*extensions/v1beta1' "$scratch/rejection" || { cat "$scratch/rejection"; exit 1; }
    h=(helm --kube-context "kind-$name" -n checkout)
    "${h[@]}" install orders chart --wait --timeout 90s
    probe() {
        local body
        for i in {1..20}; do
            if body=$("${k[@]}" get --raw '/api/v1/namespaces/checkout/services/http:orders:http/proxy/order' --request-timeout=5s) && [[ "$body" == "$1" ]]; then return 0; fi
            sleep 1
        done
        echo "Unexpected response" >&2
        return 1
    }
    probe 'order-42-ready'
    "${h[@]}" upgrade orders chart --set response=wrong-order --wait --timeout 90s
    probe 'wrong-order'
    "${h[@]}" rollback orders 1 --wait --timeout 90s
    probe 'order-42-ready'
    actual=$("${k[@]}" get --raw /version | python3 -c 'import json,sys; print(json.load(sys.stdin)["gitVersion"])')
    [[ "$actual" == "v$version" ]]
    printf '{"kubernetes":"%s","server_validation":true,"removed_api_rejected":true,"initial":"order-42-ready","injected":"wrong-order","recovered":"order-42-ready"}\n' "$actual" > "$run/$version.json"
    cleanup
done 3< nodes.lock
echo "$run"
