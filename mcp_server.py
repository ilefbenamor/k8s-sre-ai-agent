import subprocess
import json
from datetime import datetime
from fastmcp import FastMCP

# Initialisation du serveur MCP
mcp = FastMCP("Kubernetes-SRE-Guardian")

AUDIT_LOG_FILE = "audit.log"

def log_audit(action: str, details: str, status: str):
    """Enregistre chaque action dans un journal d'audit."""
    timestamp = datetime.now().isoformat()
    entry = f"[{timestamp}] ACTION: {action} | STATUS: {status} | DETAILS: {details}\n"
    with open(AUDIT_LOG_FILE, "a") as f:
        f.write(entry)

def run_command(command: list[str]) -> str:
    """Exécute une commande système de façon sécurisée."""
    res = subprocess.run(command, capture_output=True, text=True)
    return res.stdout if res.returncode == 0 else res.stderr

# --- OUTILS EXPOSÉS À L'AGENT IA VIA MCP ---

@mcp.tool()
def list_unhealthy_pods(namespace: str = "default") -> str:
    """Recherche tous les pods en erreur dans le namespace."""
    cmd = ["kubectl", "get", "pods", "-n", namespace, "-o", "json"]
    output = run_command(cmd)
    
    try:
        data = json.loads(output)
    except Exception:
        return "Erreur lors de la lecture des pods."

    unhealthy = []
    for pod in data.get("items", []):
        name = pod["metadata"]["name"]
        status = pod["status"]
        phase = status.get("phase", "")
        
        container_statuses = status.get("containerStatuses", [])
        is_bad = False
        reasons = []

        for cs in container_statuses:
            waiting = cs.get("state", {}).get("waiting", {})
            if waiting:
                reason = waiting.get("reason", "")
                if reason in ["CrashLoopBackOff", "ErrImagePull", "ImagePullBackOff", "CreateContainerConfigError"]:
                    is_bad = True
                    reasons.append(reason)
            if not cs.get("ready") and phase == "Running":
                is_bad = True
                reasons.append("NotReady")

        if is_bad or phase in ["Failed", "CrashLoopBackOff"]:
            unhealthy.append({"pod": name, "phase": phase, "reasons": list(set(reasons))})

    log_audit("list_unhealthy_pods", f"Trouvé {len(unhealthy)} pods malades", "SUCCESS")
    return json.dumps(unhealthy, indent=2)

@mcp.tool()
def get_pod_diagnostics(pod_name: str, namespace: str = "default") -> str:
    """Récupère les logs et les événements d'un pod malade."""
    events_cmd = ["kubectl", "describe", "pod", pod_name, "-n", namespace]
    logs_cmd = ["kubectl", "logs", pod_name, "-n", namespace, "--tail=50"]

    events = run_command(events_cmd)
    logs = run_command(logs_cmd)

    log_audit("get_pod_diagnostics", f"Diagnostic collecté pour {pod_name}", "SUCCESS")
    return f"--- EVENTS ET DESCRIPTION ---\n{events}\n\n--- DERNIERS LOGS ---\n{logs}"

@mcp.tool()
def test_patch_dry_run(deployment_name: str, new_image: str, namespace: str = "default") -> str:
    """GARDE-FOU: Teste un correctif d'image en mode --dry-run=server."""
    cmd = [
        "kubectl", "set", "image", f"deployment/{deployment_name}",
        f"nginx={new_image}", "-n", namespace, "--dry-run=server"
    ]
    result = run_command(cmd)
    if "image updated (server dry run)" in result:
        log_audit("test_patch_dry_run", f"Dry-run réussi pour {deployment_name}", "PASSED")
        return f"OK: Le dry-run valide la modification.\n{result}"
    else:
        log_audit("test_patch_dry_run", f"Dry-run rejeté: {result}", "FAILED")
        return f"ÉCHEC DU DRY-RUN: Kubernetes refuse cette modification.\n{result}"

@mcp.tool()
def apply_fix_image(deployment_name: str, new_image: str, namespace: str = "default") -> str:
    """Applique la modification d'image sur le déploiement après accord humain."""
    if "namespace" in deployment_name.lower():
        log_audit("apply_fix_image", "Tentative d'action sur namespace bloquée", "BLOCKED")
        return "ERREUR CRITIQUE: Action interdite par les garde-fous."

    cmd = ["kubectl", "set", "image", f"deployment/{deployment_name}", f"nginx={new_image}", "-n", namespace]
    result = run_command(cmd)
    log_audit("apply_fix_image", f"Patch appliqué sur {deployment_name}", "APPLIED")
    return f"Correctif appliqué: {result}"

if __name__ == "__main__":
    mcp.run()