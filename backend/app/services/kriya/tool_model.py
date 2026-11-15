"""
Krīya Tool Model — Schema representations for OpenAI, Groq, and Gemini.
"""

from typing import Dict, Any, Callable


class KriyaTool:
    """Represents a single executable tool with multi-provider schema export."""

    def __init__(
        self,
        name: str,
        description: str,
        parameters: Dict[str, Any],
        handler: Callable,
        permission_level: int = 0,
        timeout: int = 15,
    ):
        self.name = name
        self.description = description
        self.parameters = parameters
        self.handler = handler
        self.permission_level = permission_level
        self.timeout = timeout

    def to_openai_schema(self) -> Dict[str, Any]:
        """Format as OpenAI / Groq function calling tool schema."""
        return {
            "type": "function",
            "function": {
                "name": self.name,
                "description": self.description,
                "parameters": self.parameters,
            },
        }

    def to_gemini_schema(self) -> Dict[str, Any]:
        """
        Format as Gemini function declaration schema.
        Converts array types like ['string', 'null'] to single enum type with nullable=True,
        since Google GenAI SDK strictly enforces single-type enum values.
        """
        gemini_parameters: Dict[str, Any] = {}
        if isinstance(self.parameters, dict):
            for k, v in self.parameters.items():
                if k == "properties" and isinstance(v, dict):
                    props: Dict[str, Any] = {}
                    for prop_name, prop_def in v.items():
                        p = dict(prop_def)
                        p_type = p.get("type")
                        if isinstance(p_type, list):
                            non_null = [t for t in p_type if t != "null"]
                            p["type"] = (non_null[0] if non_null else "string").upper()
                            p["nullable"] = True
                        elif isinstance(p_type, str):
                            p["type"] = p_type.upper()
                        props[prop_name] = p
                    gemini_parameters["properties"] = props
                elif k == "type" and isinstance(v, str):
                    gemini_parameters["type"] = v.upper()
                else:
                    gemini_parameters[k] = v
        else:
            gemini_parameters = self.parameters

        return {
            "name": self.name,
            "description": self.description,
            "parameters": gemini_parameters,
        }
