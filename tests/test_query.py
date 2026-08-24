"""
Tests for app/query.py — confidence threshold enforcement and system prompt
content (stale-date awareness, academic year rule).
"""
import json

from app.query import retrieve, build_system_prompt, build_intro_message


class _FakeSearch:
    def __init__(self, results):
        self._results = results

    def limit(self, n):
        return self

    def to_list(self):
        return self._results


class _FakeTable:
    def __init__(self, results):
        self._results = results

    def search(self, embedding):
        return _FakeSearch(self._results)


def _chunk(text, distance, **overrides):
    row = {
        "text": text, "classes": '["all"]', "student_ids": '["all"]', "branch": '["all"]',
        "category": "general", "source": "test.pdf", "_distance": distance,
    }
    row.update(overrides)
    return row


class TestConfidenceThreshold:
    def test_weak_match_treated_as_not_found(self, monkeypatch):
        # Large distance -> similarity well below MIN_SIMILARITY (0.1)
        monkeypatch.setattr("app.query.get_table", lambda school_id: _FakeTable([_chunk("barely related", 20.0)]))
        chunks, score = retrieve("vague question", "SCH001", "parent", {"class": "5"})
        assert chunks == []
        assert score < 0.1

    def test_strong_match_passes_through(self, monkeypatch):
        # Small distance -> high similarity
        monkeypatch.setattr("app.query.get_table", lambda school_id: _FakeTable([_chunk("directly relevant", 0.1)]))
        chunks, score = retrieve("well matched question", "SCH001", "parent", {"class": "5"})
        assert len(chunks) == 1
        assert score > 0.1

    def test_no_results_at_all(self, monkeypatch):
        monkeypatch.setattr("app.query.get_table", lambda school_id: _FakeTable([]))
        chunks, score = retrieve("nothing matches", "SCH001", "parent", {"class": "5"})
        assert chunks == []
        assert score == 0.0

    def test_search_exception_fails_safe(self, monkeypatch):
        class _BrokenTable:
            def search(self, embedding):
                raise RuntimeError("db unavailable")
        monkeypatch.setattr("app.query.get_table", lambda school_id: _BrokenTable())
        chunks, score = retrieve("anything", "SCH001", "parent", {"class": "5"})
        assert chunks == []
        assert score == 0.0


class TestSystemPrompt:
    def test_includes_todays_date(self):
        import datetime
        prompt = build_system_prompt("SCH001", "parent")
        assert "Today's date is" in prompt
        assert datetime.datetime.now().strftime("%d-%m-%Y") in prompt

    def test_tells_ai_to_recognize_past_events(self):
        prompt = build_system_prompt("SCH001", "parent")
        assert "already passed" in prompt

    def test_includes_academic_year_rule(self):
        prompt = build_system_prompt("SCH001", "parent")
        assert "academic year" in prompt

    def test_never_invent_information_rule_present(self):
        prompt = build_system_prompt("SCH001", "parent")
        assert "Never invent" in prompt


class TestIntroMessage:
    def test_mentions_what_it_can_and_cannot_help_with(self):
        intro = build_intro_message("SCH001")
        assert "can help with" in intro.lower()
        assert "siblings" in intro.lower()
