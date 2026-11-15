"""
Krīya Search & Knowledge Retrieval Tools.
Provides web search intelligence and local RAG document knowledge base searching.
"""

from typing import Dict, Any, Optional


async def web_search(query: str, max_results: Optional[int] = 5) -> Dict[str, Any]:
    """
    Search the live web for current information, latest news, documentation, or external facts.
    Returns structured results including title, url, source domain, and snippet.
    """
    from app.services.search import web_search_service
    limit = 5
    if max_results is not None:
        try:
            limit = int(max_results)
        except (ValueError, TypeError):
            limit = 5
    return await web_search_service.search(query=query, max_results=limit)


async def search_knowledge(query: str, max_results: Optional[int] = 4) -> Dict[str, Any]:
    """
    Search indexed local documents in the Knowledge Base for facts, project details,
    specifications, and answers contained within uploaded local files (PDF, TXT, MD, DOCX).
    Returns ranked passages, document names, and citations.
    """
    from app.services.knowledge import knowledge_service
    limit = 4
    if max_results is not None:
        try:
            limit = int(max_results)
        except (ValueError, TypeError):
            limit = 4
    return knowledge_service.search_knowledge(query=query, max_results=limit)
