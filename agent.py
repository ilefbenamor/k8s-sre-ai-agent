# agent.py
import time
import asyncio
import os
import json
from tools.k8s_tools import (
    list_unhealthy_pods,
    get_pod_diagnostics,
    test_patch_dry_run,
    apply_universal_patch,
    log_audit
)
from llm_cascade import LLMCascade

SYSTEM_PROMPT = """
Tu es un ingénieur SRE Kubernetes Senior. Analyse la panne et réponds UNIQUEMENT sous forme d'un JSON strict :
{
  "cause": "Explication courte de la cause racine",
  "target_deployment": "nom_du_deploiement",
  "patch_json": "Le patch JSON strategic à appliquer via kubectl patch (ex: pour la mémoire: '{\\"spec\\":{\\"template\\":{\\"spec\\":{\\"containers\\":[{\\"name\\":\\"app\\",\\"resources\\":{\\"limits\\":{\\"memory\\":\\"300Mi\\"}}}]}}}}')"
}
"""

async def run_sre_agent():
    print("\n🔍 [1/5] Surveillance du cluster (tools/k8s_tools)...")
    unhealthy = list_unhealthy_pods()
    if not unhealthy:
        print("✅ Aucun incident détecté sur le cluster.")
        return

    target = unhealthy[0]
    pod_name = target["pod"]
    print(f"🚨 Incident détecté sur {pod_name} (Symptômes: {target['reasons']})")

    print("\n📋 [2/5] Collecte des indices (Logs + describe)...")
    diagnostics = get_pod_diagnostics(pod_name)

    print("\n🧠 [3/5] Raisonnement de l'agent via la cascade...")
    cascade = LLMCascade()
    user_prompt = f"Pod: {pod_name}\nSymptômes: {target['reasons']}\nDétails:\n{diagnostics}"
    
    plan, provider_name = await cascade.generate(user_prompt, SYSTEM_PROMPT)
    print(f"\n📢 Diagnostic [{provider_name}] : {plan.get('cause')}")
    
    target_deploy = plan.get("target_deployment")
    patch_to_apply = plan.get("patch_json")
    if isinstance(patch_to_apply, dict):
        patch_to_apply = json.dumps(patch_to_apply)

    print(f"👉 Déploiement cible : {target_deploy}")
    print(f"👉 Patch proposé : {patch_to_apply}")

    # Garde-fou 1 : Test Dry-run
    print("\n🛡️ [4/5] Test de sécurité en mode Dry-Run...")
    passed, dry_run_msg = test_patch_dry_run(target_deploy, patch_to_apply)
    print(dry_run_msg.strip())
    if not passed:
        print("❌ Rejeté par Kubernetes lors du test dry-run. Arrêt d'urgence.")
        return

    # Garde-fou 2 : Validation humaine
    print("\n👤 [5/5] VALIDATION HUMAINE REQUISE (Human-in-the-loop) :")
    choix = input(f"Autoriser l'application du patch sur '{target_deploy}' ? (o/n) : ")
    
    if choix.lower() == 'o':
        print("⚙️ Application du correctif en production...")
        print(apply_universal_patch(target_deploy, patch_to_apply))
        print("⏳ Attente du rétablissement du pod (15 secondes)...")
        time.sleep(15)
        os.system("kubectl get pods")
    else:
        print("🛑 Refusé par l'opérateur.")
        log_audit("HUMAN_REJECT", f"Annulé pour {target_deploy}", "REJECTED")

if __name__ == "__main__":
    asyncio.run(run_sre_agent())