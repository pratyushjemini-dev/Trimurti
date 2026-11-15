"""
Krīya Smṛti Memory Operations.
Provides durable fact retention, retrieval, deletion, and listing through smriti_service.
"""

from typing import Dict, Any, Optional
from app.services.smriti import smriti_service


def save_memory(key: str, value: str, category: Optional[str] = "general") -> Dict[str, Any]:
    """Save or update a persistent fact or preference in Smṛti memory."""
    clean_key = str(key).strip() if key is not None else ""
    clean_val = str(value).strip() if value is not None else ""
    clean_category = "general"
    if category is not None:
        cat_str = str(category).strip()
        if cat_str and cat_str.lower() not in ("null", "none", "undefined"):
            clean_category = cat_str
    return smriti_service.save_memory(key=clean_key, value=clean_val, category=clean_category)


def retrieve_memory(key: str) -> Dict[str, Any]:
    """Retrieve a persistent memory fact by key from Smṛti."""
    clean_key = str(key).strip() if key is not None else ""
    return smriti_service.retrieve_memory(key=clean_key)


def delete_memory(key: str) -> Dict[str, Any]:
    """Delete or forget a persistent memory from Smṛti."""
    clean_key = str(key).strip() if key is not None else ""
    return smriti_service.delete_memory(key=clean_key)


def list_memories(category: Optional[str] = None) -> Dict[str, Any]:
    """
    List saved persistent memories from Smṛti vault.
    Supports both list_memories() and list_memories(category="...")
    and safely normalizes null/none optional arguments.
    """
    clean_cat = category
    if clean_cat is not None:
        cat_str = str(clean_cat).strip()
        if not cat_str or cat_str.lower() in ("null", "none", "undefined"):
            clean_cat = None
        else:
            clean_cat = cat_str

    records = smriti_service.list_memories(category=clean_cat)
    return {
        "count": len(records),
        "memories": records,
    }
