"""
Question Suggestions Module.

When the chatbot can't answer a question (low confidence or fallback triggered),
this module suggests similar questions that CAN be answered based on available chunks.

Strategy:
  1. Take the user's query embedding
  2. Find top-K nearest chunks from LanceDB
  3. Generate suggested questions from those chunks using keyword extraction
  4. Return 2-3 suggestions the user might have meant
"""
import re
import json
import httpx
from app.config import LLM_URL, SCHOOLS
from app.ingest import embed_texts, get_table
from app.roles import filter_chunks_by_role


def get_suggestions(query: str, school_id: str, role: str = "parent",
                    user_metadata: dict | None = None, top_k: int = 5) -> list[str]:
    """
    Given a query that got no good answer, suggest related questions
    that the chatbot CAN answer based on available document chunks.

    Suggestions must only ever be built from content this specific parent is
    allowed to see — never suggest a question that hints at another class's
    or another student's private content, even if the main answer correctly
    refused to reveal it.

    Returns list of 2-3 suggested question strings.
    """
    try:
        # Embed the user's query
        query_embedding = embed_texts([query])[0]

        # Search LanceDB, then apply the SAME access-control filter used for
        # real answers — a fallback shouldn't leak what real retrieval hides.
        table = get_table(school_id)
        raw_results = table.search(query_embedding).limit(top_k * 3).to_list()
        results = filter_chunks_by_role(raw_results, role, user_metadata or {})[:top_k]

        if not results:
            return []

        # Extract text snippets from top chunks
        chunk_texts = [r.get("text", "")[:300] for r in results[:3]]
        combined_context = "\n---\n".join(chunk_texts)

        # Ask LLM to generate relevant questions from these chunks
        prompt = f"""Based on the following school document excerpts, suggest 3 short questions that a parent might ask and that can be answered from this content.

Document excerpts:
---
{combined_context}
---

The parent originally asked: "{query}" but we couldn't find a good answer.
Suggest 3 related questions that ARE answerable from the above content.

Respond ONLY with a JSON array of 3 question strings. No other text.
Example: ["What are the school timings?", "What is the fee for Class 5?", "When is the next holiday?"]"""

        response = httpx.post(
            LLM_URL,
            json={
                "messages": [{"role": "user", "content": prompt}],
                "temperature": 0.3,
                "max_tokens": 200
            },
            timeout=30.0
        )
        response.raise_for_status()
        content = response.json()["choices"][0]["message"]["content"]

        # Parse JSON array from response
        # Handle markdown code blocks
        if "```" in content:
            content = content.split("```")[1].strip()
            if content.startswith("json"):
                content = content[4:].strip()

        # Find JSON array in response
        match = re.search(r'\[.*?\]', content, re.DOTALL)
        if match:
            suggestions = json.loads(match.group())
            # Filter: only keep strings, max 3
            suggestions = [s for s in suggestions if isinstance(s, str)][:3]
            return suggestions

        return []

    except Exception:
        # Never crash on suggestions - they're optional
        return []


def get_keyword_suggestions(query: str, school_id: str, role: str = "parent",
                            user_metadata: dict | None = None) -> list[str]:
    """
    Lightweight fallback: extract keywords from query, match against
    chunk sources/categories, suggest general topics.
    No LLM call - just keyword matching.
    """
    try:
        table = get_table(school_id)
        query_embedding = embed_texts([query])[0]
        raw_results = table.search(query_embedding).limit(15).to_list()
        results = filter_chunks_by_role(raw_results, role, user_metadata or {})[:5]

        if not results:
            return []

        # Collect unique sources and categories
        sources = set()
        categories = set()
        for r in results:
            src = r.get("source", "")
            cat = r.get("category", "")
            if src:
                # Clean filename: "fee_circular_2026.pdf" → "fee circular 2026"
                clean = re.sub(r'[_\-.]', ' ', src.rsplit('.', 1)[0]).strip()
                sources.add(clean)
            if cat and cat != "general":
                categories.add(cat)

        suggestions = []
        for src in list(sources)[:2]:
            suggestions.append(f"What does the {src} document say?")
        for cat in list(categories)[:1]:
            suggestions.append(f"Tell me about {cat} information")

        return suggestions[:3]

    except Exception:
        return []
