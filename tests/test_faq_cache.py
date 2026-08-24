"""
Tests for app/faq_cache.py — the class-scoped caching fix. A stale/incorrect
answer cached for one class must never be replayed to a different class,
which was a real bug found and fixed while live-testing this project.
"""
import sqlite3

import pytest

from app.faq_cache import FAQCache


@pytest.fixture
def cache():
    conn = sqlite3.connect(":memory:")
    return FAQCache(conn)


def _embedding(seed: float) -> list[float]:
    """A deterministic fake embedding — same seed = same vector = will match on lookup."""
    return [seed] * 768


class TestClassScopedLookup:
    def test_cached_answer_returned_for_same_class(self, cache):
        emb = _embedding(1.0)
        cache.record_question("Is there a special test?", "Yes, gymnasium test Friday.", emb, "SCH001", class_context="5")
        result = cache.lookup(emb, "SCH001", class_context="5")
        assert result == "Yes, gymnasium test Friday."

    def test_cached_answer_not_returned_for_different_class(self, cache):
        emb = _embedding(1.0)
        cache.record_question("Is there a special test?", "Yes, gymnasium test Friday.", emb, "SCH001", class_context="5")
        result = cache.lookup(emb, "SCH001", class_context="8")
        assert result is None

    def test_two_classes_cache_independently(self, cache):
        emb = _embedding(1.0)
        cache.record_question("Is there a special test?", "Class 5: gymnasium.", emb, "SCH001", class_context="5")
        cache.record_question("Is there a special test?", "Class 8: auditorium.", emb, "SCH001", class_context="8")

        assert cache.lookup(emb, "SCH001", class_context="5") == "Class 5: gymnasium."
        assert cache.lookup(emb, "SCH001", class_context="8") == "Class 8: auditorium."

    def test_class_agnostic_entry_matches_any_class(self, cache):
        """Admin FAQs / class_context="" should be visible to everyone."""
        emb = _embedding(1.0)
        cache.record_question("What are the school timings?", "8am to 4pm.", emb, "SCH001", class_context="")
        assert cache.lookup(emb, "SCH001", class_context="5") == "8am to 4pm."
        assert cache.lookup(emb, "SCH001", class_context="8") == "8am to 4pm."

    def test_different_school_never_matches(self, cache):
        emb = _embedding(1.0)
        cache.record_question("Is there a special test?", "Yes.", emb, "SCH001", class_context="5")
        assert cache.lookup(emb, "SCH002", class_context="5") is None

    def test_dissimilar_question_does_not_match(self, cache):
        cache.record_question("Is there a special test?", "Yes.", _embedding(1.0), "SCH001", class_context="5")
        result = cache.lookup(_embedding(-1.0), "SCH001", class_context="5")
        assert result is None
