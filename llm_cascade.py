# llm_cascade.py
import os
import re
import json
import logging
from typing import Optional
from dotenv import load_dotenv
from openai import AsyncOpenAI
from groq import AsyncGroq
import google.generativeai as genai
from tools.k8s_tools import log_audit

load_dotenv()
logger = logging.getLogger("LLM-Cascade")

# Initialisation Google si la clé existe
if os.getenv("GOOGLE_API_KEY"):
    genai.configure(api_key=os.getenv("GOOGLE_API_KEY"))


def clean_json_output(raw_text: str) -> str:
    """Nettoie les balises Markdown et les balises de réflexion."""
    cleaned = re.sub(r"<think>.*?</think>", "", raw_text, flags=re.DOTALL).strip()
    if "```json" in cleaned:
        cleaned = cleaned.split("```json")[1].split("```")[0].strip()
    elif "```" in cleaned:
        cleaned = cleaned.split("```")[1].split("```")[0].strip()
    return cleaned


class LLMCascade:
    def __init__(self):
        self.providers = []

        # 1. Groq (Llama 3.3 70B - Rapide et stable)
                # 1. Groq
        if os.getenv("GROQ_API_KEY"):
            self.providers.append({
                "name": "Groq (gpt-oss-120b)",
                "type": "groq",
                "client": AsyncGroq(api_key=os.getenv("GROQ_API_KEY")),
                "model": os.getenv("GROQ_MODEL", "openai/gpt-oss-120b")
            })

        # 2. Google Gemini
        if os.getenv("GOOGLE_API_KEY"):
            self.providers.append({
                "name": "Google Gemini",
                "type": "gemini",
                "model": "gemini-2.5-flash"
            })

        # 3. OpenRouter (Modèle gratuit)
        if os.getenv("OPENROUTER_API_KEY"):
            self.providers.append({
                "name": "OpenRouter (Free)",
                "type": "openai_compat",
                "client": AsyncOpenAI(
                    api_key=os.getenv("OPENROUTER_API_KEY"),
                    base_url="https://openrouter.ai/api/v1"
                ),
                               "model": os.getenv("OPENROUTER_MODEL", "meta-llama/llama-3.3-70b-instruct:free")
            })

    async def call_provider(self, provider: dict, prompt: str, system: Optional[str]) -> str:
        p_type = provider["type"]

        if p_type in ["groq", "openai_compat"]:
            messages = []
            if system:
                messages.append({"role": "system", "content": system})
            messages.append({"role": "user", "content": prompt})

            resp = await provider["client"].chat.completions.create(
                model=provider["model"],
                messages=messages,
                temperature=0.1,
                timeout=15.0
            )
            return resp.choices[0].message.content

        elif p_type == "gemini":
            model = genai.GenerativeModel(provider["model"])
            full_prompt = f"SYSTEM: {system}\n\nUSER: {prompt}" if system else prompt
            resp = await model.generate_content_async(full_prompt)
            return resp.text

        raise ValueError("Fournisseur non supporté")

    async def generate(self, prompt: str, system: Optional[str] = None) -> tuple[dict, str]:
        """Tente les LLMs en cascade l'un après l'autre."""
        if not self.providers:
            raise RuntimeError("Aucune clé API configurée dans le fichier .env !")

        for provider in self.providers:
            name = provider["name"]
            logger.info(f"🤖 Tentative avec {name}...")
            try:
                raw_response = await self.call_provider(provider, prompt, system)
                cleaned = clean_json_output(raw_response)
                data = json.loads(cleaned)
                log_audit("LLM_CASCADE", f"Résolu par {name}", "SUCCESS")
                return data, name
            except Exception as e:
                logger.warning(f"⚠️ Échec {name} ({str(e)[:50]}). Bascule vers le niveau suivant...")
                log_audit("LLM_FAILOVER", f"Échec {name}: {str(e)[:50]}", "SWITCH")

        raise RuntimeError("🚨 Tous les LLMs de la cascade ont échoué !")