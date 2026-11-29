#!/usr/bin/env bash
# Genere kubeconfig-agent.yaml : identite ai-agent uniquement (pas d'admin)
set -euo pipefail
CLUSTER="${1:-test}"
OUT="${2:-kubeconfig-agent.yaml}"

kubectl apply -f manifests/rbac.yaml
kind get kubeconfig --name "$CLUSTER" > "$OUT"
chmod 600 "$OUT"
TOKEN=$(kubectl create token ai-agent --duration=8h)
kubectl config set-credentials ai-agent --token="$TOKEN" --kubeconfig="$OUT"
kubectl config set-context agent --cluster="kind-$CLUSTER" --user=ai-agent --namespace=default --kubeconfig="$OUT"
kubectl config use-context agent --kubeconfig="$OUT"
kubectl config delete-context "kind-$CLUSTER" --kubeconfig="$OUT"
kubectl config delete-user "kind-$CLUSTER" --kubeconfig="$OUT"
echo "OK : $OUT genere pour le cluster $CLUSTER (jeton valable 8h)"
