from typing import Dict, List, Any, Optional
from app.providers.base import BaseLLMProvider
from app.providers.gemini import GeminiProvider
from app.providers.groq import GroqProvider
from app.providers.nvidia import NvidiaProvider
from app.providers.openrouter import OpenRouterProvider
from app.providers.openai import OpenAIProvider
from app.providers.anthropic import AnthropicProvider
from app.core.config import settings

# NOTE: There is deliberately NO stub/simulated provider. When no real
# provider is configured or all fail, routing returns an honest error
# instead of a fabricated successful response.

# Legacy / alias provider ids -> canonical id
PROVIDER_ALIASES = {"claude": "anthropic", "gpt": "openai"}


class ProviderManager:
    """
    Central registry and dispatcher for AI model providers in NARAD.
    Manages Groq, NVIDIA NIM, Gemini, and OpenRouter with unified health and lifecycle.
    """

    def __init__(self):
        self._providers: Dict[str, BaseLLMProvider] = {}
        self._active_provider_id: str = settings.NARAD_DEFAULT_PROVIDER or "groq"
        
        # 1. Register Groq Provider (Primary Ultra-Fast Inference)
        self.register_provider(GroqProvider())

        # 2. Register NVIDIA NIM Provider (High-Throughput Open Models)
        self.register_provider(NvidiaProvider())

        # 3. Register Gemini Provider (Multimodal & Long-Context)
        self.register_provider(GeminiProvider())

        # 4. Register OpenRouter Provider (Universal Multi-Vendor Gateway)
        self.register_provider(OpenRouterProvider())

        # 5. Register OpenAI + Anthropic (real API providers; honest
        #    "unconfigured" error when their API keys are absent)
        self.register_provider(OpenAIProvider())
        self.register_provider(AnthropicProvider())

        # 6. Register Local Hugging Face Provider (On-Device Inference)
        from app.providers.huggingface import LocalHuggingFaceProvider
        self.register_provider(LocalHuggingFaceProvider())

        # 7. Register Native Ollama Provider (On-Device Fast Inference)
        from app.providers.ollama import OllamaProvider
        self.register_provider(OllamaProvider())

        # 8. Register Configured OpenAI-Compatible Interchangeable Gateway
        from app.providers.openai_compatible import OpenAICompatibleProvider
        custom_base = getattr(settings, "OPENAI_COMPATIBLE_BASE_URL", "")
        custom_key = getattr(settings, "OPENAI_COMPATIBLE_API_KEY", "")
        custom_model = getattr(settings, "OPENAI_COMPATIBLE_MODEL", "") or "default-model"
        custom_name = getattr(settings, "OPENAI_COMPATIBLE_NAME", "") or "OpenAI-Compatible Gateway"
        self.register_provider(
            OpenAICompatibleProvider(
                provider_id="custom_gateway",
                display_name=custom_name,
                base_url=custom_base,
                api_key=custom_key,
                default_model=custom_model,
                available_models=[custom_model] if custom_model else ["default-model"]
            )
        )

    def register_provider(self, provider: BaseLLMProvider):
        self._providers[provider.provider_id] = provider

    def has_provider(self, provider_id: Optional[str]) -> bool:
        if not provider_id:
            return False
        pid = provider_id.lower().strip()
        return PROVIDER_ALIASES.get(pid, pid) in self._providers

    def get_provider(self, provider_id: Optional[str] = None) -> Optional[BaseLLMProvider]:
        """None argument -> active provider (fallback chain). An explicit
        unknown id returns None: silently substituting another provider
        would misreport which model answered."""
        if provider_id is None:
            pid = (self._active_provider_id or "").lower().strip()
            pid = PROVIDER_ALIASES.get(pid, pid)
            return (self._providers.get(pid)
                    or self._providers.get("groq")
                    or self._providers.get("nvidia")
                    or self._providers.get("gemini")
                    or self._providers.get("openrouter")
                    or self._providers.get("ollama"))
        pid = provider_id.lower().strip()
        pid = PROVIDER_ALIASES.get(pid, pid)
        return self._providers.get(pid)

    def set_active_provider(self, provider_id: str) -> bool:
        pid = provider_id.lower().strip()
        pid = PROVIDER_ALIASES.get(pid, pid)
        if pid in self._providers:
            self._active_provider_id = pid
            return True
        return False

    def list_providers(self) -> List[Dict[str, Any]]:
        return [
            {
                "id": p.provider_id,
                "display_name": p.display_name,
                "is_configured": p.is_configured(),
                "is_active": p.provider_id == self._active_provider_id,
                "health": p.get_health_status()
            }
            for p in self._providers.values()
        ]

    def get_all_providers(self) -> Dict[str, BaseLLMProvider]:
        return dict(self._providers)

    def get_configured_providers(self) -> List[BaseLLMProvider]:
        """Return all providers with valid credentials."""
        return [p for p in self._providers.values() if p.is_configured()]

# Global singleton provider manager instance
provider_manager = ProviderManager()

