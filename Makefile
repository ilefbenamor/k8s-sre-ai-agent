# ==============================================================================
# Makefile - K8s SRE Guardian Agent Automation
# Master CCDAD · ISET Sousse · Pr Noureddine GRASSA
# ==============================================================================

.PHONY: help install cluster-up cluster-down rbac-test run-agent clean-pannes

help:
	@echo "Commandes disponibles pour le lab SRE :"
	@echo "  make install       -> Installe les dépendances Python (requirements.txt)"
	@echo "  make cluster-up    -> Crée le cluster kind, applique le RBAC et KSM"
	@echo "  make cluster-down  -> Supprime le cluster kind"
	@echo "  make rbac-test     -> Vérifie les permissions du ServiceAccount ai-agent"
	@echo "  make run-agent     -> Démarre l'agent SRE de détection et guérison"
	@echo "  make clean-pannes  -> Supprime toutes les pannes actives du cluster"

install:
	pip install --upgrade pip
	pip install -r requirements.txt

cluster-up:
	@echo "Création du cluster kind ccdad..."
	kind create cluster --name ccdad --image kindest/node:v1.30.0 || true
	@echo "Déploiement de la sécurité RBAC..."
	kubectl apply -f manifests/rbac.yaml
	@echo "Configuration du compte sécurisé ai-agent..."
	TOKEN=$$(kubectl create token ai-agent --duration=168h) && \
	APISERVER=$$(kubectl config view --minify -o jsonpath='{.clusters[0].cluster.server}') && \
	kubectl config set-cluster ccdad-cluster --server=$$APISERVER --insecure-skip-tls-verify=true --kubeconfig=kubeconfig-agent.yaml && \
	kubectl config set-credentials ai-agent --token=$$TOKEN --kubeconfig=kubeconfig-agent.yaml && \
	kubectl config set-context ai-agent-context --cluster=ccdad-cluster --user=ai-agent --namespace=default --kubeconfig=kubeconfig-agent.yaml && \
	kubectl config use-context ai-agent-context --kubeconfig=kubeconfig-agent.yaml
	@echo "Déploiement de l'observabilité minimale (kube-state-metrics)..."
	kubectl apply -f https://raw.githubusercontent.com/kubernetes/kube-state-metrics/main/examples/standard/service-account.yaml
	kubectl apply -f https://raw.githubusercontent.com/kubernetes/kube-state-metrics/main/examples/standard/cluster-role.yaml
	kubectl apply -f https://raw.githubusercontent.com/kubernetes/kube-state-metrics/main/examples/standard/cluster-role-binding.yaml
	kubectl apply -f https://raw.githubusercontent.com/kubernetes/kube-state-metrics/main/examples/standard/deployment.yaml
	kubectl apply -f https://raw.githubusercontent.com/kubernetes/kube-state-metrics/main/examples/standard/service.yaml
	@echo "✅ Cluster prêt et sécurisé !"

cluster-down:
	kind delete cluster --name ccdad
	rm -f kubeconfig-agent.yaml

rbac-test:
	@echo "Vérification des droits du compte ai-agent :"
	@printf "Lecture pods : " && kubectl auth can-i get pods --kubeconfig=kubeconfig-agent.yaml
	@printf "Patch deployments : " && kubectl auth can-i patch deployments --kubeconfig=kubeconfig-agent.yaml
	@printf "Suppression namespaces (doit être NO) : " && kubectl auth can-i delete namespaces --kubeconfig=kubeconfig-agent.yaml

run-agent:
	python3 agent.py

clean-pannes:
	kubectl delete -f pannes/ --ignore-not-found
