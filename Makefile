cat << 'EOF' > Makefile
# ==============================================================================
# Makefile - K8s SRE Guardian Agent Automation
# Master CCDAD · ISET Sousse · Pr Noureddine GRASSA
# ==============================================================================

CLUSTER_NAME ?= ccdad

.PHONY: help install cluster-up cluster-down rbac-test run-agent clean-pannes \
        inject-01 inject-02 inject-03 inject-04 inject-05 inject-06 inject-07

help:
	@echo "Commandes disponibles pour le lab SRE CCDAD-Corp :"
	@echo "  make install       -> Installe les dépendances Python"
	@echo "  make cluster-up    -> Provisionne le cluster kind, RBAC, Observabilité et App Demo"
	@echo "  make cluster-down  -> Supprime le cluster kind et nettoie les identifiants locaux"
	@echo "  make rbac-test     -> Vérifie les permissions du ServiceAccount ai-agent"
	@echo "  make run-agent     -> Démarre l'agent IA de détection et remédiation"
	@echo "  make inject-01..07 -> Raccourcis pour injecter les 7 scénarios de chaos"
	@echo "  make clean-pannes  -> Supprime toutes les pannes actives du cluster"

install:
	pip install --upgrade pip
	pip install -r requirements.txt

cluster-up:
	@echo "1. Création du cluster kind $(CLUSTER_NAME)..."
	kind create cluster --name $(CLUSTER_NAME) --image kindest/node:v1.30.0 || true
	@echo "2. Déploiement de la sécurité RBAC..."
	kubectl apply -f manifests/rbac.yaml
	@echo "3. Liaison des permissions de remédiation (PVC et NetworkPolicies)..."
	kubectl create rolebinding ai-agent-pvc-binding --role=ai-agent-pvc-recreate --serviceaccount=default:ai-agent -n default || true
	kubectl create role ai-agent-netpol-reader --verb=get,list,watch --resource=networkpolicies.networking.k8s.io -n default || true
	kubectl create rolebinding ai-agent-netpol-reader-binding --role=ai-agent-netpol-reader --serviceaccount=default:ai-agent -n default || true
	kubectl create role ai-agent-netpol-writer --verb=delete,patch --resource=networkpolicies.networking.k8s.io -n default || true
	kubectl create rolebinding ai-agent-netpol-writer-binding --role=ai-agent-netpol-writer --serviceaccount=default:ai-agent -n default || true
	@echo "4. Génération de l'identité restreinte kubeconfig-agent.yaml..."
	TOKEN=$$(kubectl create token ai-agent --duration=168h) && \
	APISERVER=$$(kubectl config view --minify -o jsonpath='{.clusters[0].cluster.server}') && \
	kubectl config set-cluster $(CLUSTER_NAME)-cluster --server=$$APISERVER --insecure-skip-tls-verify=true --kubeconfig=kubeconfig-agent.yaml && \
	kubectl config set-credentials ai-agent --token=$$TOKEN --kubeconfig=kubeconfig-agent.yaml && \
	kubectl config set-context ai-agent-context --cluster=$(CLUSTER_NAME)-cluster --user=ai-agent --namespace=default --kubeconfig=kubeconfig-agent.yaml && \
	kubectl config use-context ai-agent-context --kubeconfig=kubeconfig-agent.yaml
	@echo "5. Déploiement de l'application de démonstration (CCDAD Core App)..."
	kubectl apply -f manifests/app-demo.yaml || true
	@echo "6. Déploiement de l'observabilité minimale (kube-state-metrics)..."
	kubectl apply -f https://raw.githubusercontent.com/kubernetes/kube-state-metrics/main/examples/standard/service-account.yaml
	kubectl apply -f https://raw.githubusercontent.com/kubernetes/kube-state-metrics/main/examples/standard/cluster-role.yaml
	kubectl apply -f https://raw.githubusercontent.com/kubernetes/kube-state-metrics/main/examples/standard/cluster-role-binding.yaml
	kubectl apply -f https://raw.githubusercontent.com/kubernetes/kube-state-metrics/main/examples/standard/deployment.yaml
	kubectl apply -f https://raw.githubusercontent.com/kubernetes/kube-state-metrics/main/examples/standard/service.yaml
	@echo "✅ Infrastructure CCDAD-Corp prête et sécurisée !"

cluster-down:
	kind delete cluster --name $(CLUSTER_NAME)
	rm -f kubeconfig-agent.yaml

rbac-test:
	@echo "Vérification de la matrice RBAC (ai-agent) :"
	@printf "• Lecture pods/services : " && kubectl auth can-i get pods --kubeconfig=kubeconfig-agent.yaml
	@printf "• Patch deployments     : " && kubectl auth can-i patch deployments --kubeconfig=kubeconfig-agent.yaml
	@printf "• Lecture NetworkPolicy : " && kubectl auth can-i get networkpolicies --kubeconfig=kubeconfig-agent.yaml
	@printf "• Suppression namespace (doit être NO) : " && kubectl auth can-i delete namespaces --kubeconfig=kubeconfig-agent.yaml

# --- RACCOURCIS DE CHAOS ENGINEERING (PANNES 01 À 07) ---
inject-01:
	kubectl apply -f pannes/01_crashloop.yaml

inject-02:
	kubectl apply -f pannes/02_imagepull.yaml

inject-03:
	kubectl apply -f pannes/03_oomkilled.yaml

inject-04:
	kubectl apply -f pannes/04_readiness.yaml

inject-05:
	kubectl apply -f pannes/05_service_selector.yaml

inject-06:
	kubectl apply -f pannes/06_pvc_pending.yaml

inject-07:
	kubectl apply -f pannes/07_networkpolicy.yaml

clean-pannes:
	kubectl delete -f pannes/ --ignore-not-found

run-agent:
	python3 agent.py
EOF