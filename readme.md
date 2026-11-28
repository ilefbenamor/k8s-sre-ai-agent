<div align="center">

# 🛡️ K8s SRE Guardian Agent
### Autonomous AI-Powered Incident Detection & Self-Healing for Kubernetes Clusters
**Master CCDAD · Cloud, DevOps & Site Reliability Engineering (SRE)**

[![Kubernetes](https://img.shields.io/badge/Kubernetes-v1.30-326CE5?logo=kubernetes&logoColor=white)](https://kubernetes.io/)
[![Protocol](https://img.shields.io/badge/Protocol-Model_Context_Protocol_(MCP)-8A2BE2)](https://modelcontextprotocol.io/)
[![Python](https://img.shields.io/badge/Python-3.11%2B-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![License](https://img.shields.io/badge/Security-Least--Privilege_RBAC-success)](https://kubernetes.io/docs/reference/access-authn-authz/rbac/)
[![LLM Cascade](https://img.shields.io/badge/AI_Engine-Multi--Provider_Fallback-orange)](#-multi-provider-resilient-llm-cascade)
[![Benchmark](https://img.shields.io/badge/MTTR_Reduction--97.6%25-brightgreen)](#-evaluation-campaign--mttr-benchmarking)

[Key Features](#-key-features) • [Architecture](#-system-architecture) • [Security & RBAC](#-security--least-privilege-rbac-matrix) • [Fault Catalog](#-fault-injection-catalog-66) • [Benchmarks](#-evaluation-campaign--mttr-benchmarking) • [Quickstart](#-quickstart--reproduction-guide)

</div>

---

## 📌 Executive Summary & Context

In high-velocity production environments, on-call Site Reliability Engineers (SREs) at **CCDAD-Corp** spend critical hours triaging recurrent, well-documented Kubernetes incidents (`CrashLoopBackOff`, memory starvation `OOMKilled`, misconfigured network selectors, or hung PVCs). This manual investigative toil inflates the **Mean Time To Recovery (MTTR)** and drains engineering bandwidth.

**K8s SRE Guardian** is an autonomous, tool-augmented AI agent built to eliminate operational toil. Using the **Model Context Protocol (MCP)** and a resilient multi-LLM cascade, the agent continuously monitors cluster health, correlates logs and kernel termination signals, crafts verified strategic merge patches, and remediates incidents under strict **Human-in-the-Loop (HITL)** governance and server-side `--dry-run` safety guardrails.

---

## 🌟 Key Features

- **Protocol-Driven Extensibility (MCP)**: Decoupled architecture using Anthropic's Model Context Protocol to expose safe, audited Kubernetes diagnostic and remediation tools.
- **Fail-Safe LLM Cascade (High Availability SRE)**: Dynamic fallback engine (`Groq / Llama 3.3` $\to$ `Google Gemini` $\to$ `OpenRouter`). Prevents agent downtime caused by upstream provider outages or rate limits.
- **Strict Least-Privilege RBAC**: Explicitly bound dedicated `ServiceAccount` (`ai-agent`). Operates without `cluster-admin` privileges; destructive namespace and PersistentVolume operations are programmatically and natively forbidden.
- **Zero-Risk Remediation (Server Dry-Run Guardrails)**: Every proposed JSON/YAML strategic patch must pass `kubectl --dry-run=server` validation before human review.
- **Human-in-the-Loop (HITL) Governance**: Critical actions require explicit human operator authorization before mutation.
- **Comprehensive Audit Trail**: Every detection, diagnostic step, failover event, and mutation is logged with ISO-8601 timestamps in an immutable `audit.log`.

---

## 🏗️ System Architecture

The architecture enforces a strict trust boundary: the LLM reasoning loop never interacts with raw bash commands. It interacts exclusively with audited tools exposed through the MCP layer.

```mermaid
flowchart TB
    OP["👤 Operator Terminal / HITL<br/><i>Approve strategic patch? (y/n)</i>"]

    subgraph AGENT["🤖 AI Agent Runtime"]
        direction LR
        LLM["Multi-LLM Cascade<br/>Groq → Gemini → OpenRouter"]
        LOOP["SRE Agent Loop<br/>agent.py"]
        AUDIT["Audit & Safety<br/>audit.log"]
        LLM <--> LOOP <--> AUDIT
    end

    subgraph MCP["🔌 Kubernetes Guardian MCP Server"]
        TOOLS["FastMCP Tool Suite · tools/k8s_tools.py<br/>list_unhealthy_pods · list_unhealthy_services · list_unhealthy_pvcs<br/>get_diagnostics · test_patch_dry_run<br/>apply_universal_patch · recreate_pvc_with_storageclass"]
    end

    subgraph K8S["☸️ Kubernetes Cluster · kind-ccdad"]
        direction LR
        WL["Workloads<br/>Deployments"]
        NET["Networking<br/>Services / Endpoints"]
        OBS["Observability<br/>kube-state-metrics"]
    end

    OP <-->|"Approval y/n"| LOOP
    LOOP -->|"JSON-RPC (MCP)"| TOOLS
    TOOLS -->|"Restricted kubeconfig<br/>ServiceAccount: ai-agent"| K8S

    classDef human fill:#fff3cd,stroke:#d4a017,color:#000
    classDef ai fill:#e8e0ff,stroke:#8a2be2,color:#000
    classDef mcp fill:#d6eaff,stroke:#326ce5,color:#000
    classDef k8s fill:#d4f5dd,stroke:#2e8b57,color:#000
    class OP human
    class LLM,LOOP,AUDIT ai
    class TOOLS mcp
    class WL,NET,OBS k8s
```

## 🧪 Fault Injection Catalog (6/6)

The project includes an automated chaos catalog simulating 6 standard production failure modes:

| Fault | Manifest | Injected Root Cause | Detection Signal | Automated AI Remediation |
| :---: | :--- | :--- | :--- | :--- |
| **01** | `01_crashloop.yaml` | Application exits with non-zero code (`exit 1`) simulating missing configuration | `CrashLoopBackOff` + container termination log | Strategic patch replacing failing command with resilient process loop |
| **02** | `02_imagepull.yaml` | Non-existent image tag requested from public registry | `ImagePullBackOff` / `ErrImagePull` in Events | Strategic patch resolving deployment to canonical image (`nginx:latest`) |
| **03** | `03_oomkilled.yaml` | Process exceeds configured cgroup memory limit (attempts 150MB with 50Mi limit) | `OOMKilled` (Exit Code 137 / SIGKILL) | Strategic patch updating `resources.limits.memory` to `200Mi+` |
| **04** | `04_readiness.yaml` | HTTP probe interrogates invalid port (8080 instead of active port 80) | Pod `Running` with `READY: 0/1` (`connection refused`) | Strategic patch re-aligning `readinessProbe.httpGet.port` to 80 |
| **05** | `05_service_selector.yaml` | Silent typo in Service label selector (`app: fault-selektor`) | Pods healthy, but Service has `Endpoints: <none>` | Strategic patch correcting Service label selector to target actual pod labels |
| **06** | `06_pvc_pending.yaml` | PVC requests unbound non-existent StorageClass (`classe-inexistante`) | Pod stuck in `Pending` (`FailedScheduling`) | Automated recreation of PVC bound to the active `standard` StorageClass |

---

## 📊 Evaluation Campaign & MTTR Benchmarking

To objectively validate the agent's impact, each failure scenario was timed during manual on-call resolution by a human SRE engineer (baseline) and compared against the automated AI agent across multiple runs.

MTTR Comparison (Human vs AI Agent in Seconds)
═════════════════════════════════════════════════════════════════════════
CrashLoopBackOff ███████████████████████████████████████████ 1436s (Human)
█ 16s (AI)
─────────────────────────────────────────────────────────────────────────
ImagePullBackOff ████████████████████ 664s (Human)
█ 18s (AI)
─────────────────────────────────────────────────────────────────────────
OOMKilled ███████████████ 499s (Human)
█ 15s (AI)
─────────────────────────────────────────────────────────────────────────
Readiness Probe ████████████████ 506s (Human)
█ 15s (AI)
─────────────────────────────────────────────────────────────────────────
Service Selector ██████████████ 454s (Human)
█ 18s (AI)
─────────────────────────────────────────────────────────────────────────
PVC Pending ███████████████ 474s (Human)
█ 15s (AI)
═════════════════════════════════════════════════════════════════════════
Code

### Detailed Metric Ledger

| Scenario | Diagnostic Source | Human MTTR | AI MTTR (Avg) | Success Rate | MTTR Delta |
| :--- | :--- | :---: | :---: | :---: | :---: |
| **01. CrashLoopBackOff** | Container Stderr / Logs | 23m 56s | **16s** | 100% | **- 98.9%** |
| **02. ImagePullBackOff** | Kubelet Events | 11m 04s | **18s** | 100% | **- 97.3%** |
| **03. OOMKilled** | Describe (Exit Code 137) | 8m 19s | **15s** | 100% | **- 97.0%** |
| **04. Readiness Error** | Probe Events & Conditions | 8m 26s | **15s** | 100% | **- 97.0%** |
| **05. Service Selector** | Endpoints vs Pod Labels | 7m 34s | **18s** | 100% | **- 96.0%** |
| **06. PVC Pending** | PVC Events / StorageClasses | 7m 54s | **15s** | 100% | **- 96.8%** |
| **Cumulative Total** | — | **67m 13s** | **~ 1m 37s** | **100%** | **- 97.6%** |

---

## 🎬 Live Demonstration & Video Walkthrough

Watch the full automated demonstration showing the split-screen workflow: terminal incident injection, real-time status monitoring via **k9s**, and autonomous AI self-healing under 20 seconds:

<div align="center">

[![Watch the Live Demo](https://img.shields.io/badge/YouTube-Watch%20Live%20Demo-red?style=for-the-badge&logo=youtube)](https://www.youtube.com/watch?v=YOUR_VIDEO_ID_HERE)

*(Click above to watch the 10-minute live demo recording on YouTube)*

</div>

---

## ⚡ Quickstart & Reproduction Guide

### Prerequisites
- Linux OS (Ubuntu 22.04 / 24.04 LTS recommended)
- Docker Engine (`docker --version`)
- `kind` CLI (`kind --version`)
- `kubectl` CLI
- Python 3.10+ with `venv`

### 1. Clone & Set Up Environment
```bash
git clone https://github.com/YOUR_USERNAME/k8s-sre-ai-agent.git
cd k8s-sre-ai-agent

# Set up virtual environment
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt

2. Configure Credentials (.env)

Create a local .env file (protected by .gitignore):
Bash

cat << 'EOF' > .env
GROQ_API_KEY=gsk_your_groq_key_here
GOOGLE_API_KEY=your_gemini_key_here
OPENROUTER_API_KEY=sk-or-v1-your_openrouter_key_here
EOF

3. Automated Cluster & Security Initialization (One Command)

Using the provided Makefile:
Bash

# Provision kind cluster, apply RBAC, generate restricted kubeconfig, deploy kube-state-metrics
make cluster-up

4. Run an Incident Experiment

In Terminal 1 (Observation via k9s):
Bash

k9s

In Terminal 2 (Inject Fault & Run Agent):
Bash

# Inject Fault 01 (CrashLoopBackOff)
make inject-01

# Launch the SRE Agent
python3 agent.py

Type o (or y) to authorize the patch when prompted, and observe the immediate recovery in k9s!
📂 Repository Layout
Text

k8s-sre-ai-agent/
├── manifests/
│   └── rbac.yaml               # Declarative ServiceAccount, Roles, and RoleBindings
├── pannes/                     # Automated Chaos Injection Catalog
│   ├── 01_crashloop.yaml       # CrashLoopBackOff simulation
│   ├── 02_imagepull.yaml       # ImagePullBackOff simulation
│   ├── 03_oomkilled.yaml       # Memory starvation stress test
│   ├── 04_readiness.yaml       # Misconfigured readinessProbe port
│   ├── 05_service_selector.yaml# Silent service endpoint mismatch
│   └── 06_pvc_pending.yaml     # Immutable storageClass hang
├── tools/                      # Safe MCP-compatible tooling layer
│   ├── __init__.py
│   └── k8s_tools.py            # Restricted kubectl executor, diagnostics & dry-run
├── agent.py                    # Main autonomous SRE agent loop & HITL prompt
├── llm_cascade.py              # Resilient multi-provider LLM failover cascade
├── mcp_server.py               # FastMCP Server endpoint
├── Makefile                    # One-click DevOps automation workflow
├── audit.log                   # Comprehensive JSON/timestamped action ledger (git-ignored)
├── requirements.txt            # Python dependencies
├── .gitignore                  # Strict secret and credential exclusion rules
└── README.md                   # Project documentation

👥 Contributors & Academic Supervision

Project developed as part of the Mastère CCDAD (Cloud, Conteneurs, DevOps & SRE) at ISET Sousse (Academic Year 2026-2027).

    Ilef Ben Amor — AI Agent Architecture, FastMCP Tooling, LLM Fallback Cascade, Self-Healing Engine.

    Meriem — Chaos Engineering, Kubernetes Fault Catalog, RBAC Design, Manual MTTR Benchmarking.

Academic Supervisor: Pr. Noureddine GRASSA
Certified Kubernetes Administrator (CKA) · Cisco CCNA Instructor · Associate Professor in Systems & Cloud Computing.
Code

---

