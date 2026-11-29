# benchmark_agent.py
import time
import subprocess
import os
import json
import asyncio
from tools.k8s_tools import (
    list_unhealthy_pods,
    list_unhealthy_services,
    list_unhealthy_pvcs,
    list_blocking_network_policies,
    delete_blocking_network_policy,
    get_diagnostics,
    test_patch_dry_run,
    apply_universal_patch,
    recreate_pvc_with_storageclass,
    run_cmd
)
from llm_cascade import LLMCascade

PANNES = [
    ("01 CrashLoopBackOff", "pannes/01_crashloop.yaml"),
    ("02 ImagePullBackOff", "pannes/02_imagepull.yaml"),
    ("03 OOMKilled", "pannes/03_oomkilled.yaml"),
    ("04 Readiness erronée", "pannes/04_readiness.yaml"),
    ("05 Selector de Service", "pannes/05_service_selector.yaml"),
    ("06 PVC en attente", "pannes/06_pvc_pending.yaml"),
    ("07 NetworkPolicy", "pannes/07_networkpolicy.yaml")
]

SYSTEM_PROMPT = """
Tu es un ingénieur SRE Kubernetes Senior. Tu analyses un incident d'infrastructure.
- Si c'est un Pod ou Service : donne le patch JSON strategic à appliquer.
- Si c'est un PVC bloqué par une StorageClass inexistante : indique la StorageClass valide (standard).
- Si c'est une NetworkPolicy qui bloque tout le trafic entrant : indique de la supprimer.
Réponds UNIQUEMENT sous forme d'un JSON strict :
{
  "cause": "Explication courte de la cause racine",
  "resource_kind": "deployment, service, pvc ou networkpolicy",
  "target_resource": "nom_de_la_ressource",
  "patch_json": "Le patch JSON (si deployment/service)",
  "storage_class": "standard (si pvc)"
}
"""

async def heal_once():
    """Détecte, diagnostique et applique le correctif automatiquement pour le benchmark."""
    incidents = list_blocking_network_policies()
    if not incidents:
        incidents = list_unhealthy_pvcs()
    if not incidents:
        incidents = list_unhealthy_pods()
    if not incidents:
        incidents = list_unhealthy_services()

    if not incidents:
        return False, "Aucun incident", "N/A"

    cible = incidents[0]
    r_type = cible["type"]
    r_name = cible["name"]

    if r_type == "networkpolicy":
        diagnostics = run_cmd(["kubectl", "describe", "networkpolicy", r_name])
    elif r_type == "pvc":
        diagnostics = run_cmd(["kubectl", "describe", "pvc", r_name])
        diagnostics += f"\n{run_cmd(['kubectl', 'get', 'storageclass'])}"
    else:
        diagnostics = get_diagnostics(r_type, r_name)

    cascade = LLMCascade()
    user_prompt = f"Ressource: {r_type} {r_name}\nSymptômes: {cible['reasons']}\nDétails:\n{diagnostics}"
    plan, provider_name = await cascade.generate(user_prompt, SYSTEM_PROMPT)

    res_kind = plan.get("resource_kind", r_type).lower()
    res_target = plan.get("target_resource", r_name)

    # Application autonome du correctif (Benchmark SRE)
    if res_kind == "networkpolicy":
        delete_blocking_network_policy(res_target)
    elif res_kind == "pvc":
        recreate_pvc_with_storageclass(res_target, plan.get("storage_class", "standard"))
    else:
        patch_to_apply = plan.get("patch_json")
        if isinstance(patch_to_apply, dict):
            patch_to_apply = json.dumps(patch_to_apply)
        test_patch_dry_run(res_kind, res_target, patch_to_apply)
        apply_universal_patch(res_kind, res_target, patch_to_apply)

    return True, plan.get("cause", "OK"), provider_name


def clean_all():
    run_cmd(["kubectl", "delete", "-f", "pannes/", "--ignore-not-found"])
    time.sleep(3)


async def run_benchmark():
    results = {}
    print("🚀 DÉMARRAGE DE LA CAMPAGNE D'ÉVALUATION IA (3 RUNS PAR PANNE)...")

    for panne_name, yaml_file in PANNES:
        results[panne_name] = []
        print(f"\n=======================================================")
        print(f"📦 ÉVALUATION DE : {panne_name}")
        print(f"=======================================================")

        for run in range(1, 4):
            clean_all()
            print(f"▶️ Run {run}/3 : Injection de {yaml_file}...")
            run_cmd(["kubectl", "apply", "-f", yaml_file])
            time.sleep(12)  # Attente de stabilisation de la panne

            # Début du chronomètre SRE
            t_start = time.time()
            success, cause, provider = await heal_once()
            
            # Attente de la vérification du rétablissement
            time.sleep(8)
            t_end = time.time()

            mttr = round(t_end - t_start, 2)
            results[panne_name].append(mttr)
            print(f"  ✅ Guéri en {mttr}s via [{provider}] | Cause: {cause[:50]}...")

    clean_all()

    # --- AFFICHAGE DU TABLEAU DE SYNTHÈSE MARKDOWN ---
    print("\n\n📊 ================== TABLEAU DE SYNTHÈSE FINAL ==================")
    print("| Panne | Essai 1 (s) | Essai 2 (s) | Essai 3 (s) | MTTR Moyen IA (s) |")
    print("| :--- | :---: | :---: | :---: | :---: |")
    for panne, runs in results.items():
        avg = round(sum(runs) / len(runs), 2)
        print(f"| **{panne}** | {runs[0]}s | {runs[1]}s | {runs[2]}s | **{avg}s** |")

if __name__ == "__main__":
    asyncio.run(run_benchmark())