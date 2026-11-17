# agent.py
import time
import asyncio
import os
from tools.k8s_tools import list_unhealthy_pods, get_pod_diagnostics, test_patch_dry_run, apply_fix_image, log_audit
from llm_cascade import LLMCascade

SYSTEM_PROMPT = """
Tu es un ingénieur SRE Kubernetes Senior. Analyse la panne et réponds UNIQUEMENT sous forme d'un JSON strict :
{
  "cause": "Explication courte",
  "target_deployment": "nom_du_deploiement",
  "suggested_image": "image:tag"
}
"""

async def run_sre_agent():
    print("\n🔍 [1/5] Détection des pannes via tools/k8s_tools...")
    unhealthy = list_unhealthy_pods()
    if not unhealthy:
        print("✅ Aucun incident détecté sur le cluster.")
        return

    target = unhealthy[0]
    pod_name = target["pod"]
    print(f"🚨 Incident détecté sur {pod_name} ({target['reasons']})")

    print("\n📋 [2/5] Collecte des logs et événements...")
    diagnostics = get_pod_diagnostics(pod_name)

    print("\n🧠 [3/5] Résolution par la cascade de LLMs...")
    cascade = LLMCascade()
    user_prompt = f"Pod: {pod_name}\nErreurs: {target['reasons']}\nDétails:\n{diagnostics}"
    
    plan, provider_name = await cascade.generate(user_prompt, SYSTEM_PROMPT)
    print(f"📢 Diagnostic [{provider_name}] : {plan.get('cause')}")
    print(f"👉 Solution proposée : {plan.get('suggested_image')} pour {plan.get('target_deployment')}")

    target_deploy = plan.get("target_deployment", "app-test")
    suggested_img = plan.get("suggested_image", "nginx:latest")

    # Garde-fou
    print("\n🛡️ [4/5] Test de sécurité en mode Dry-Run...")
    passed, dry_run_msg = test_patch_dry_run(target_deploy, suggested_img)
    print(dry_run_msg.strip())
    if not passed:
        print("❌ Rejeté par Kubernetes. Arrêt d'urgence.")
        return

    # Validation Humaine
    print("\n👤 [5/5] VALIDATION HUMAINE REQUISE (Human-in-the-loop) :")
    choix = input(f"Autoriser l'application de '{suggested_img}' sur '{target_deploy}' ? (o/n) : ")
    
    if choix.lower() == 'o':
        print("⚙️ Application du correctif...")
        print(apply_fix_image(target_deploy, suggested_img))
        print("⏳ Attente du rétablissement...")
        time.sleep(10)
        os.system("kubectl get pods")
    else:
        print("🛑 Refusé par l'opérateur.")
        log_audit("HUMAN_REJECT", f"Annulé pour {target_deploy}", "REJECTED")

if __name__ == "__main__":
    asyncio.run(run_sre_agent())