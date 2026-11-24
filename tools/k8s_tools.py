# tools/k8s_tools.py
import os
import subprocess
import json
from datetime import datetime

AUDIT_LOG_FILE = "audit.log"
KUBECONFIG_FILE = "kubeconfig-agent.yaml"

def log_audit(action: str, details: str, status: str):
    """Enregistre chaque action dans le journal d'audit."""
    timestamp = datetime.now().isoformat()
    entry = f"[{timestamp}] ACTION: {action} | STATUS: {status} | DETAILS: {details}\n"
    with open(AUDIT_LOG_FILE, "a") as f:
        f.write(entry)



def run_cmd(command: list[str]) -> str:
    """Exécute une commande kubectl sous l'identité sécurisée de ai-agent."""
    env = os.environ.copy()
    if os.path.exists(KUBECONFIG_FILE):
        env["KUBECONFIG"] = KUBECONFIG_FILE

    res = subprocess.run(command, capture_output=True, text=True, env=env)
    return res.stdout if res.returncode == 0 else res.stderr

def list_unhealthy_pods(namespace: str = "default") -> list[dict]:
    """Détecte les pods anormaux dans le cluster."""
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
            unhealthy.append({"pod": name, "phase": status.get("phase"), "reasons": list(set(reasons))})

    log_audit("DETECT", f"{len(unhealthy)} pod(s) en erreur trouvés", "SUCCESS")
    return unhealthy

def get_pod_diagnostics(pod_name: str, namespace: str = "default") -> str:
    """Récupère les événements et les logs du pod."""
    events = run_cmd(["kubectl", "describe", "pod", pod_name, "-n", namespace])
    logs = run_cmd(["kubectl", "logs", pod_name, "-n", namespace, "--tail=50"])
    log_audit("DIAGNOSTIC", f"Collecte pour {pod_name}", "SUCCESS")
    return f"--- EVENTS ---\n{events}\n--- LOGS ---\n{logs}"

# tools/k8s_tools.py (extrait à remplacer à la fin du fichier)

def test_patch_dry_run(deployment_name: str, patch_json: str, namespace: str = "default") -> tuple[bool, str]:
    """GARDE-FOU: Teste un patch générique avec --dry-run=server."""
    cmd = [
        "kubectl", "patch", "deployment", deployment_name,
        "--type=strategic", "-p", patch_json,
        "-n", namespace, "--dry-run=server"
    ]
    res = subprocess.run(cmd, capture_output=True, text=True)
    result = res.stdout if res.returncode == 0 else res.stderr
    
    # Valide si le code retour est 0 et que le mot "patched" apparaît sans erreur
    passed = (res.returncode == 0) and ("patched" in result or "dry run" in result) and ("error" not in result.lower())
    
    log_audit("DRY_RUN", f"Patch testé sur {deployment_name}: {patch_json}", "PASSED" if passed else "FAILED")
    return passed, result

def apply_universal_patch(deployment_name: str, patch_json: str, namespace: str = "default") -> str:
    """GARDE-FOU: Applique le patch validé sur le déploiement."""
    # Règle de sécurité stricte : interdiction de toucher aux namespaces ou PV
    if "namespace" in deployment_name.lower() or "pv" in deployment_name.lower():
        log_audit("SECURITY_BLOCK", "Action bloquée sur namespace/pv", "BLOCKED")
        return "Action interdite par les garde-fous de sécurité."

    cmd = [
        "kubectl", "patch", "deployment", deployment_name,
        "--type=strategic", "-p", patch_json,
        "-n", namespace
    ]
    res = run_cmd(cmd)
    log_audit("APPLY_PATCH", f"Patch appliqué sur {deployment_name}: {patch_json}", "APPLIED")
    return res