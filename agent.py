# agent.py
import time
import asyncio
import os
import json
from tools.k8s_tools import (
    list_unhealthy_pods,
    list_unhealthy_services,
    get_diagnostics,
    test_patch_dry_run,
    apply_universal_patch,
    log_audit
)
from llm_cascade import LLMCascade

SYSTEM_PROMPT = """
Tu es un ingénieur SRE Kubernetes Senior. Tu analyses un incident d'infrastructure.
Si c'est un Service sans Endpoints, compare le Selector du Service avec les labels réels des pods et corrige le sélecteur.
Réponds UNIQUEMENT sous forme d'un JSON strict :
{
  "cause": "Explication courte de la cause racine",
  "resource_kind": "deployment ou service",
  "target_resource": "nom_de_la_ressource",
  "patch_json": "Le patch JSON strategic à appliquer"
}
"""

async def run_sre_agent():
    print("\n🔍 [1/5] Surveillance du cluster (Pods & Services)...")
    
    # 1. Scanner les pods, puis les services
    incidents = list_unhealthy_pods()
    if not incidents:
        incidents = list_unhealthy_services()

    if not incidents:
        print("✅ Aucun incident détecté sur le cluster.")
        return

    cible = incidents[0]
    r_type = cible["type"]
    r_name = cible["name"]
    print(f"🚨 Incident détecté sur {r_type.upper()} : {r_name} (Symptômes: {cible['reasons']})")

    print("\n📋 [2/5] Collecte des indices techniques...")
    diagnostics = get_diagnostics(r_type, r_name)

    print("\n🧠 [3/5] Résolution par la cascade de LLMs...")
    cascade = LLMCascade()
    user_prompt = f"Ressource: {r_type} {r_name}\nSymptômes: {cible['reasons']}\nDétails:\n{diagnostics}"
    
    plan, provider_name = await cascade.generate(user_prompt, SYSTEM_PROMPT)
    print(f"\n📢 Diagnostic [{provider_name}] : {plan.get('cause')}")
    
    res_kind = plan.get("resource_kind", "deployment").lower()
    res_target = plan.get("target_resource", r_name)
    patch_to_apply = plan.get("patch_json")
    if isinstance(patch_to_apply, dict):
        patch_to_apply = json.dumps(patch_to_apply)

    print(f"👉 Ressource cible : {res_kind}/{res_target}")
    print(f"👉 Patch proposé   : {patch_to_apply}")

    # Garde-fou Dry-Run
    print("\n🛡️ [4/5] Test de sécurité en mode Dry-Run...")
    passed, dry_run_msg = test_patch_dry_run(res_kind, res_target, patch_to_apply)
    print(dry_run_msg.strip())
    if not passed:
        print("❌ Rejeté par Kubernetes lors du test dry-run. Arrêt d'urgence.")
        return

    # Validation humaine
    print("\n👤 [5/5] VALIDATION HUMAINE REQUISE (Human-in-the-loop) :")
    choix = input(f"Autoriser l'application du patch sur '{res_kind}/{res_target}' ? (o/n) : ")
    
    if choix.lower() == 'o':
        print(f"⚙️ Application du correctif sur {res_kind}/{res_target}...")
        print(apply_universal_patch(res_kind, res_target, patch_to_apply))
        print("⏳ Attente du rétablissement (10 secondes)...")
        time.sleep(10)
        os.system("kubectl get endpoints")
    else:
        print("🛑 Refusé par l'opérateur.")
        log_audit("HUMAN_REJECT", f"Annulé pour {res_target}", "REJECTED")

if __name__ == "__main__":
    asyncio.run(run_sre_agent())