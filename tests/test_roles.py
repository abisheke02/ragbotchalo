"""
Tests for app/roles.py — the access-control filter that's the most
security-critical piece of this project. Covers school-internal isolation:
category, class, student, and branch — the exact scenarios manually verified
live earlier in this project (sibling data leak, class 5 vs class 8, etc).
"""
from app.roles import filter_chunks_by_role


def make_chunk(text, classes="all", category="general", student_ids="all", branch="all"):
    import json
    return {
        "text": text,
        "classes": json.dumps([classes] if isinstance(classes, str) else classes),
        "category": category,
        "student_ids": json.dumps([student_ids] if isinstance(student_ids, str) else student_ids),
        "branch": json.dumps([branch] if isinstance(branch, str) else branch),
    }


class TestAdminAccess:
    def test_admin_sees_everything(self):
        chunks = [make_chunk("secret", category="admin_only"), make_chunk("also secret", student_ids="STU1")]
        result = filter_chunks_by_role(chunks, "admin", {})
        assert len(result) == 2

    def test_super_admin_sees_everything(self):
        chunks = [make_chunk("secret", category="admin_only")]
        result = filter_chunks_by_role(chunks, "super_admin", {})
        assert len(result) == 1


class TestCategoryIsolation:
    def test_parent_cannot_see_admin_only(self):
        chunks = [make_chunk("admin stuff", category="admin_only")]
        result = filter_chunks_by_role(chunks, "parent", {"class": "5"})
        assert result == []

    def test_parent_cannot_see_teacher_only(self):
        chunks = [make_chunk("teacher stuff", category="teacher_only")]
        result = filter_chunks_by_role(chunks, "parent", {"class": "5"})
        assert result == []

    def test_teacher_can_see_teacher_only_but_not_admin_only(self):
        chunks = [make_chunk("teacher stuff", category="teacher_only"),
                  make_chunk("admin stuff", category="admin_only")]
        result = filter_chunks_by_role(chunks, "teacher", {})
        texts = [c["text"] for c in result]
        assert "teacher stuff" in texts
        assert "admin stuff" not in texts


class TestClassIsolation:
    def test_general_content_visible_to_any_class(self):
        chunks = [make_chunk("general policy", classes="all")]
        result = filter_chunks_by_role(chunks, "parent", {"class": "5"})
        assert len(result) == 1

    def test_class_specific_content_hidden_from_other_class(self):
        chunks = [make_chunk("class 5 content", classes="5")]
        result = filter_chunks_by_role(chunks, "parent", {"class": "8"})
        assert result == []

    def test_class_specific_content_visible_to_matching_class(self):
        chunks = [make_chunk("class 5 content", classes="5")]
        result = filter_chunks_by_role(chunks, "parent", {"class": "5"})
        assert len(result) == 1

    def test_two_classes_never_cross_contaminate(self):
        chunks = [make_chunk("gymnasium test", classes="5"), make_chunk("auditorium test", classes="8")]
        class5_view = [c["text"] for c in filter_chunks_by_role(chunks, "parent", {"class": "5"})]
        class8_view = [c["text"] for c in filter_chunks_by_role(chunks, "parent", {"class": "8"})]
        assert class5_view == ["gymnasium test"]
        assert class8_view == ["auditorium test"]


class TestStudentIsolation:
    """The sibling/classmate data leak scenario — the highest-priority fix this project made."""

    def test_matching_student_sees_their_own_private_content(self):
        chunks = [make_chunk("Rahul's remedial project", classes="5", student_ids="STU_RAHUL")]
        result = filter_chunks_by_role(chunks, "parent", {"class": "5", "student_id": "STU_RAHUL"})
        assert len(result) == 1

    def test_different_student_same_class_cannot_see_private_content(self):
        chunks = [make_chunk("Rahul's remedial project", classes="5", student_ids="STU_RAHUL")]
        result = filter_chunks_by_role(chunks, "parent", {"class": "5", "student_id": "STU_PRIYA"})
        assert result == []

    def test_missing_student_id_cannot_see_private_content(self):
        chunks = [make_chunk("Rahul's remedial project", classes="5", student_ids="STU_RAHUL")]
        result = filter_chunks_by_role(chunks, "parent", {"class": "5"})
        assert result == []

    def test_class_wide_content_still_visible_without_student_match(self):
        chunks = [
            make_chunk("Rahul's remedial project", classes="5", student_ids="STU_RAHUL"),
            make_chunk("Common class 5 homework", classes="5", student_ids="all"),
        ]
        result = filter_chunks_by_role(chunks, "parent", {"class": "5", "student_id": "STU_PRIYA"})
        texts = [c["text"] for c in result]
        assert texts == ["Common class 5 homework"]


class TestBranchIsolation:
    def test_general_content_visible_regardless_of_branch(self):
        chunks = [make_chunk("school-wide policy", branch="all")]
        result = filter_chunks_by_role(chunks, "parent", {"class": "5", "branch": "Main Campus"})
        assert len(result) == 1

    def test_branch_specific_content_hidden_from_other_branch(self):
        chunks = [make_chunk("Main Campus notice", branch="Main Campus")]
        result = filter_chunks_by_role(chunks, "parent", {"class": "5", "branch": "North Campus"})
        assert result == []

    def test_branch_specific_content_visible_to_matching_branch(self):
        chunks = [make_chunk("Main Campus notice", branch="Main Campus")]
        result = filter_chunks_by_role(chunks, "parent", {"class": "5", "branch": "Main Campus"})
        assert len(result) == 1

    def test_missing_branch_cannot_see_branch_specific_content(self):
        chunks = [make_chunk("Main Campus notice", branch="Main Campus")]
        result = filter_chunks_by_role(chunks, "parent", {"class": "5"})
        assert result == []
