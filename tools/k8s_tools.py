# tools/k8s_tools.py
import os
import subprocess
import json
from datetime import datetime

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