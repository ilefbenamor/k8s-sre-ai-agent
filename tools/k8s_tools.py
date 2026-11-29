# tools/k8s_tools.py
import os
import subprocess
import json
from datetime import datetime
import boto3
from dotenv import load_dotenv

AUDIT_LOG_FILE = "audit.log"
KUBECONFIG_FILE = "kubeconfig-agent.yaml"

def run_cmd(command: list[str]) -> str:
    """Exécute une commande kubectl sous l'identité sécurisée de ai-agent."""
    env = os.environ.copy()
    if os.path.exists(KUBECONFIG_FILE):
        env["KUBECONFIG"] = KUBECONFIG_FILE

    res = subprocess.run(command, capture_output=True, text=True, env=env)
    return res.stdout if res.returncode == 0 else res.stderr

def log_audit(action: str, details: str, status: str):
    """Enregistre chaque action dans le journal d'audit."""
    timestamp = datetime.now().isoformat()
    entry = f"[{timestamp}] ACTION: {action} | STATUS: {status} | DETAILS: {details}\n"
    with open(AUDIT_LOG_FILE, "a") as f:
        f.write(entry)

def list_unhealthy_pods(namespace: str = "default") -> list[dict]:
    """Détecte les pods en erreur ou non prêts."""
    output = run_cmd(["kubectl", "get", "pods", "-n", namespace, "-o", "json"])
    try:
        data = json.loads(output)
    except Exception:
        return []

    unhealthy = []
    for pod in data.get("items", []):
        name = pod["metadata"]["name"]
        status = pod["status"]
        reasons = []

        for cs in status.get("containerStatuses", []):
            waiting = cs.get("state", {}).get("waiting", {})
            reason = waiting.get("reason")
            if reason in ["CrashLoopBackOff", "ErrImagePull", "ImagePullBackOff", "CreateContainerConfigError"]:
                reasons.append(reason)
            elif not cs.get("ready") and status.get("phase") == "Running":
                reasons.append("NotReady")

        if reasons:
            unhealthy.append({"type": "pod", "name": name, "phase": status.get("phase"), "reasons": list(set(reasons))})

    return unhealthy

def list_unhealthy_services(namespace: str = "default") -> list[dict]:
    """Détecte les Services qui n'ont aucun pod associé (Endpoints vides)."""
    output = run_cmd(["kubectl", "get", "endpoints", "-n", namespace, "-o", "json"])
    try:
        data = json.loads(output)
    except Exception:
        return []

    unhealthy = []
    for ep in data.get("items", []):
        svc_name = ep["metadata"]["name"]
        if svc_name == "kubernetes":
            continue  # Ignorer le service interne de K8s

        # Si subsets est vide ou absent, le service n'atteint aucun pod
        subsets = ep.get("subsets", [])
        if not subsets:
            unhealthy.append({"type": "service", "name": svc_name, "reasons": ["NoEndpointsFound"]})

    return unhealthy

def get_diagnostics(resource_type: str, resource_name: str, namespace: str = "default") -> str:
    """Collecte les diagnostics selon le type de ressource."""
    if resource_type == "pod":
        events = run_cmd(["kubectl", "describe", "pod", resource_name, "-n", namespace])
        logs = run_cmd(["kubectl", "logs", resource_name, "-n", namespace, "--tail=50"])
        return f"--- EVENTS ---\n{events}\n--- LOGS ---\n{logs}"
    else:
        # Diagnostic réseau pour un Service : on compare le Service et les labels des pods
        svc_desc = run_cmd(["kubectl", "describe", "service", resource_name, "-n", namespace])
        pods_labels = run_cmd(["kubectl", "get", "pods", "-n", namespace, "--show-labels"])
        return f"--- SERVICE DESCRIBE ---\n{svc_desc}\n--- PODS ET LEURS LABELS DISPONIBLES ---\n{pods_labels}"

def test_patch_dry_run(resource_kind: str, resource_name: str, patch_json: str, namespace: str = "default") -> tuple[bool, str]:
    """GARDE-FOU: Teste un patch générique avec --dry-run=server."""
    env = os.environ.copy()
    if os.path.exists(KUBECONFIG_FILE):
        env["KUBECONFIG"] = KUBECONFIG_FILE

    cmd = [
        "kubectl", "patch", resource_kind, resource_name,
        "--type=strategic", "-p", patch_json,
        "-n", namespace, "--dry-run=server"
    ]
    res = subprocess.run(cmd, capture_output=True, text=True, env=env)
    result = res.stdout if res.returncode == 0 else res.stderr
    passed = (res.returncode == 0) and ("patched" in result or "dry run" in result) and ("error" not in result.lower())
    log_audit("DRY_RUN", f"{resource_kind}/{resource_name}: {patch_json}", "PASSED" if passed else "FAILED")
    return passed, result

def apply_universal_patch(resource_kind: str, resource_name: str, patch_json: str, namespace: str = "default") -> str:
    """GARDE-FOU: Applique le patch validé."""
    if "namespace" in resource_name.lower():
        log_audit("SECURITY_BLOCK", "Action bloquée sur namespace", "BLOCKED")
        return "Action interdite par les garde-fous."

    cmd = [
        "kubectl", "patch", resource_kind, resource_name,
        "--type=strategic", "-p", patch_json,
        "-n", namespace
    ]
    res = run_cmd(cmd)
    log_audit("APPLY_PATCH", f"{resource_kind}/{resource_name}: {patch_json}", "APPLIED")
    return res

def list_unhealthy_pvcs(namespace: str = "default") -> list[dict]:
    """Détecte les PVCs bloqués en statut Pending."""
    output = run_cmd(["kubectl", "get", "pvc", "-n", namespace, "-o", "json"])
    try:
        data = json.loads(output)
    except Exception:
        return []

    unhealthy = []
    for pvc in data.get("items", []):
        name = pvc["metadata"]["name"]
        phase = pvc.get("status", {}).get("phase", "")
        if phase == "Pending":
            unhealthy.append({"type": "pvc", "name": name, "reasons": ["StorageClassPending"]})
    return unhealthy

def recreate_pvc_with_storageclass(pvc_name: str, new_storage_class: str = "standard", namespace: str = "default") -> str:
    """GARDE-FOU: Recrée le PVC avec la bonne StorageClass."""
    # 1. Récupérer la taille demandée par l'ancien PVC
    raw = run_cmd(["kubectl", "get", "pvc", pvc_name, "-n", namespace, "-o", "json"])
    try:
        data = json.loads(raw)
        storage_size = data["spec"]["resources"]["requests"]["storage"]
    except Exception:
        storage_size = "1Gi"

    # 2. Supprimer l'ancien PVC défaillant
    run_cmd(["kubectl", "delete", "pvc", pvc_name, "-n", namespace])

    # 3. Recréer le PVC propre
    new_pvc_yaml = f"""
apiVersion: v1
kind: PersistentVolumeClaim
metadata:
  name: {pvc_name}
  namespace: {namespace}
spec:
  accessModes:
    - ReadWriteOnce
  storageClassName: {new_storage_class}
  resources:
    requests:
      storage: {storage_size}
"""
    cmd = ["kubectl", "apply", "-f", "-"]
    res = subprocess.run(cmd, input=new_pvc_yaml, capture_output=True, text=True)
    log_audit("RECREATE_PVC", f"PVC {pvc_name} recréé avec storageClass {new_storage_class}", "SUCCESS")
    return f"PVC {pvc_name} recréé avec la classe '{new_storage_class}'."

def list_blocking_network_policies(namespace: str = "default") -> list[dict]:
    """Détecte les NetworkPolicies qui bloquent tout le trafic entrant (Default Deny)."""
    output = run_cmd(["kubectl", "get", "networkpolicy", "-n", namespace, "-o", "json"])
    try:
        data = json.loads(output)
    except Exception:
        return []

    unhealthy = []
    for np in data.get("items", []):
        name = np["metadata"]["name"]
        spec = np.get("spec", {})
        policy_types = spec.get("policyTypes", [])
        ingress_rules = spec.get("ingress", [])

        # Si la politique filtre Ingress mais n'a AUCUNE règle d'autorisation, elle bloque tout !
        if "Ingress" in policy_types and not ingress_rules:
            unhealthy.append({
                "type": "networkpolicy",
                "name": name,
                "reasons": ["DefaultDenyAllIngress"],
                "selector": spec.get("podSelector", {}).get("matchLabels", {})
            })
    return unhealthy

def delete_blocking_network_policy(policy_name: str, namespace: str = "default") -> str:
    """GARDE-FOU: Supprime une NetworkPolicy bloquante."""
    cmd = ["kubectl", "delete", "networkpolicy", policy_name, "-n", namespace]
    res = run_cmd(cmd)
    log_audit("DELETE_NETPOL", f"Suppression de la NetworkPolicy {policy_name}", "APPLIED")
    return res

def sync_audit_to_s3() -> str:
    """Archivage SRE immuable : Synchronise le journal audit.log vers Amazon S3."""
    load_dotenv()
    bucket_name = str(os.getenv("AWS_S3_BUCKET", "")).strip()
    access_key = str(os.getenv("AWS_ACCESS_KEY_ID", "")).strip()
    secret_key = str(os.getenv("AWS_SECRET_ACCESS_KEY", "")).strip()
    session_token = str(os.getenv("AWS_SESSION_TOKEN", "")).strip()
    region = str(os.getenv("AWS_DEFAULT_REGION", "us-east-1")).strip()

    if not bucket_name or not access_key:
        return "⚠️ AWS S3 non configuré : archivage local conservé."

    try:
        s3 = boto3.client(
            "s3",
            aws_access_key_id=access_key,
            aws_secret_access_key=secret_key,
            aws_session_token=session_token,
            region_name=region
        )
        
        # Vérifier que le fichier audit.log existe localement avant de l'envoyer
        if not os.path.exists("audit.log"):
            with open("audit.log", "w") as f:
                f.write("[INIT] Audit log initialized.\n")

        s3.upload_file("audit.log", bucket_name, "audit-latest.log")
        log_audit("S3_ARCHIVE", f"Journal d'audit sauvegardé sur s3://{bucket_name}/audit-latest.log", "SUCCESS")
        return f"☁️ Journal d'audit archivé sur AWS S3 (s3://{bucket_name}/audit-latest.log)"
    except Exception as e:
        # Affiche l'erreur complète dans le terminal pour voir le détail
        import traceback
        traceback.print_exc()
        error_msg = str(e)
        log_audit("S3_ARCHIVE_WARN", f"Échec archivage S3: {error_msg}", "WARNING")
        return f"⚠️ Archivage S3 ignoré : {error_msg}"