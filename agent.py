# agent.py
import time
import asyncio
import os
import json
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
    log_audit,
    run_cmd,
    sync_audit_to_s3
)
from llm_cascade import LLMCascade

SYSTEM_PROMPT = """
Tu es un ingénieur SRE Kubernetes Senior. Tu analyses un incident d'infrastructure.
- Si c'est un Pod ou Service : donne le patch JSON strategic à appliquer.
- Si c'est un PVC bloqué par une StorageClass inexistante : indique la StorageClass valide (standard).
- Si c'est une NetworkPolicy qui bloque tout le trafic entrant (Default Deny sans ingress) : indique d'annuler ou supprimer la règle bloquante.
Réponds UNIQUEMENT sous forme d'un JSON strict :
{
  "cause": "Explication courte de la cause racine",
  "resource_kind": "deployment, service, pvc ou networkpolicy",
  "target_resource": "nom_de_la_ressource",
  "patch_json": "Le patch JSON (si deployment/service)",
  "storage_class": "standard (si pvc)"
}
"""

async def run_sre_agent():
    print("\n🔍 [1/5] Surveillance du cluster (NetworkPolicies, PVCs, Pods, Services)...")
    
    incidents = list_blocking_network_policies()
    if not incidents:
        incidents = list_unhealthy_pvcs()
    if not incidents:
        incidents = list_unhealthy_pods()
    if not incidents:
        incidents = list_unhealthy_services()

    if not incidents:
        print("✅ Aucun incident détecté sur le cluster.")
        return

    cible = incidents[0]
    r_type = cible["type"]
    r_name = cible["name"]
    
    # ─── 1. TRACE D'AUDIT : DÉTECTION ───
    log_audit("DETECTION", f"Incident détecté sur {r_type.upper()} : {r_name} (Symptômes: {cible['reasons']})", "ALERT")
    print(f"🚨 Incident détecté sur {r_type.upper()} : {r_name} (Symptômes: {cible['reasons']})")

    print("\n📋 [2/5] Collecte des indices techniques...")
    if r_type == "networkpolicy":
        diagnostics = run_cmd(["kubectl", "describe", "networkpolicy", r_name])
    elif r_type == "pvc":
        diagnostics = run_cmd(["kubectl", "describe", "pvc", r_name])
        sc_list = run_cmd(["kubectl", "get", "storageclass"])
        diagnostics += f"\n--- STORAGECLASSES DISPONIBLES ---\n{sc_list}"
    else:
        diagnostics = get_diagnostics(r_type, r_name)

    print("\n🧠 [3/5] Résolution par la cascade de LLMs...")
    cascade = LLMCascade()
    user_prompt = f"Ressource: {r_type} {r_name}\nSymptômes: {cible['reasons']}\nDétails:\n{diagnostics}"
    
    plan, provider_name = await cascade.generate(user_prompt, SYSTEM_PROMPT)
    
    cause_racine = plan.get('cause', 'Inconnue')
    # ─── 2. TRACE D'AUDIT : PROPOSITION / DIAGNOSTIC ───
    log_audit("PROPOSITION", f"Diagnostiqué par [{provider_name}] - Cause: {cause_racine}", "SUCCESS")
    print(f"\n📢 Diagnostic [{provider_name}] : {cause_racine}")
    
    res_kind = plan.get("resource_kind", r_type).lower()
    res_target = plan.get("target_resource", r_name)

    # ─── CAS 1 : NETWORKPOLICIES (PANNE 07) ───
    if res_kind == "networkpolicy":
        print(f"👉 Action recommandée : Supprimer le pare-feu bloquant '{res_target}'")
        print("\n👤 [4/5] VALIDATION HUMAINE REQUISE (Sécurité Réseau) :")
        choix = input(f"Autoriser la suppression de la NetworkPolicy '{res_target}' ? (o/n) : ")
        if choix.lower() == 'o':
            log_audit("AUTORISATION", f"Opérateur a validé la suppression de la NetworkPolicy {res_target}", "APPROVED")
            print("⚙️ Rétablissement des flux réseau en cours...")
            print(delete_blocking_network_policy(res_target))
            print("⏳ Flux rétabli ! Synchronisation S3...")
            print(sync_audit_to_s3())
            time.sleep(5)
            os.system("kubectl get networkpolicy,pods,svc")
        else:
            log_audit("REFUS", f"Opérateur a refusé la suppression de la NetworkPolicy {res_target}", "REJECTED")
            print("🛑 Annulé par l'opérateur.")
        return

    # ─── CAS 2 : PVCS (PANNE 06) ───
    if res_kind == "pvc":
        target_sc = plan.get("storage_class", "standard")
        print(f"👉 Action recommandée : Recréer le PVC avec la StorageClass '{target_sc}'")
        
        print("\n👤 [4/5] VALIDATION HUMAINE REQUISE (Action sur stockage) :")
        choix = input(f"Autoriser l'agent à recréer le PVC '{res_target}' avec '{target_sc}' ? (o/n) : ")
        if choix.lower() == 'o':
            log_audit("AUTORISATION", f"Opérateur a validé la recréation du PVC {res_target}", "APPROVED")
            print("⚙️ Recréation du PVC en cours...")
            print(recreate_pvc_with_storageclass(res_target, target_sc))
            print("⏳ Synchronisation S3...")
            print(sync_audit_to_s3())
            time.sleep(15)
            os.system("kubectl get pvc,pods")
        else:
            log_audit("REFUS", f"Opérateur a refusé la recréation du PVC {res_target}", "REJECTED")
            print("🛑 Annulé par l'opérateur.")
        return

    # ─── CAS 3 : DEPLOYMENTS & SERVICES (PANNES 01 À 05) ───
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
        log_audit("DRY_RUN_REJECT", f"Dry-run rejeté par Kubernetes pour {res_target}", "FAILED")
        print("❌ Rejeté par Kubernetes lors du test dry-run. Arrêt d'urgence.")
        return

    # Validation humaine
    print("\n👤 [5/5] VALIDATION HUMAINE REQUISE (Human-in-the-loop) :")
    choix = input(f"Autoriser l'application du patch sur '{res_kind}/{res_target}' ? (o/n) : ")
    
    if choix.lower() == 'o':
        # ─── 3. TRACE D'AUDIT : AUTORISATION HUMAINE ───
        log_audit("AUTORISATION", f"Opérateur a validé l'application du patch sur {res_target}", "APPROVED")
        print(f"⚙️ Application du correctif sur {res_kind}/{res_target}...")
        print(apply_universal_patch(res_kind, res_target, patch_to_apply))
        print("⏳ Synchronisation du journal d'audit vers AWS S3...")
        print(sync_audit_to_s3())
        time.sleep(10)
        os.system("kubectl get pods,endpoints")
    else:
        # ─── 4. TRACE D'AUDIT : REFUS HUMAIN ───
        log_audit("REFUS", f"Opérateur a refusé l'application du patch sur {res_target}", "REJECTED")
        print("🛑 Refusé par l'opérateur.")

if __name__ == "__main__":
    asyncio.run(run_sre_agent())