# tools/k8s_tools.py
import subprocess
import json
from datetime import datetime

AUDIT_LOG_FILE = "audit.log"

def log_audit(action: str, details: str, status: str):
    """Enregistre chaque action dans le journal d'audit."""
    timestamp = datetime.now().isoformat()
    entry = f"[{timestamp}] ACTION: {action} | STATUS: {status} | DETAILS: {details}\n"
    with open(AUDIT_LOG_FILE, "a") as f:
        f.write(entry)

def run_cmd(command: list[str]) -> str:
    """Exécute une commande système de façon sécurisée."""
    res = subprocess.run(command, capture_output=True, text=True)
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

def test_patch_dry_run(deployment_name: str, new_image: str, namespace: str = "default") -> tuple[bool, str]:
    """GARDE-FOU: Teste le patch avec --dry-run=server."""
    cmd = ["kubectl", "set", "image", f"deployment/{deployment_name}", f"nginx={new_image}", "-n", namespace, "--dry-run=server"]
    result = run_cmd(cmd)
    passed = "image updated (server dry run)" in result
    log_audit("DRY_RUN", f"{deployment_name} avec {new_image}", "PASSED" if passed else "FAILED")
    return passed, result

def apply_fix_image(deployment_name: str, new_image: str, namespace: str = "default") -> str:
    """GARDE-FOU: Bloque la suppression de namespace et applique le patch."""
    if "namespace" in deployment_name.lower():
        log_audit("SECURITY_BLOCK", "Tentative d'action sur namespace", "BLOCKED")
        return "Action interdite par les garde-fous."

    cmd = ["kubectl", "set", "image", f"deployment/{deployment_name}", f"nginx={new_image}", "-n", namespace]
    res = run_cmd(cmd)
    log_audit("APPLY_FIX", f"Patch appliqué sur {deployment_name}", "APPLIED")
    return res