# Panne 01 : CrashLoopBackOff

**Auteur :** Meriem · **Date :** 18/11/2026 · **Cluster :** kind `test`

## 1. Description
Un conteneur démarre, affiche une erreur applicative puis s'arrête (exit 1).
Kubernetes le relance en boucle avec un délai croissant.

## 2. Cause injectée
Fichier de config `/etc/app/config.yaml` « manquant » (simulé par `exit 1`).
Fichier d'injection : `pannes/01_crashloop.yaml`.

## 3. Symptômes
- `kubectl get pods` : statut ..., RESTARTS = ...
- ![symptôme](captures/03-symptome-crashloop.png)

## 4. Diagnostic
| Outil | Information obtenue |
|---|---|
| `kubectl get pods` | ... |
| `kubectl describe pod` | ... |
| `kubectl logs` | ... |

![describe](captures/04-describe.png)
![logs](captures/05-logs-cause.png)

## 5. Correctif
Commande : `kubectl patch deployment ...`
Résultat : ...
![réparation](captures/06-reparation.png)

## 6. Chronométrage
| Jalon | Heure |
|---|---|
| T0 injection | ... |
| T1 cause identifiée | ... |
| T3 service rétabli | ... |

Temps de diagnostic : ... · MTTR : ...
⚠ Passage d'apprentissage : la cause était connue à l'avance, donc cette
mesure n'est pas le MTTR humain de référence.

## 7. Enseignements pour l'agent IA
- `describe` donne le symptôme, `logs` donne la cause : l'agent doit utiliser les deux.
- Le correctif dépend de la cause réelle (ici, config manquante).
- ...

## 8. Nettoyage
`kubectl delete -f pannes/01_crashloop.yaml`
