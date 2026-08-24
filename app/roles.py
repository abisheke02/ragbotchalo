"""
Role-based access control.
Filters retrieved chunks based on user role and class/section metadata.
"""
import json


def filter_chunks_by_role(chunks: list[dict], role: str, user_metadata: dict) -> list[dict]:
    """
    Filter retrieved chunks based on user's role and class/section.
    
    Args:
        chunks: List of retrieved chunk dicts (from LanceDB)
        role: User role (parent, teacher, admin, super_admin)
        user_metadata: Dict with class, section info (from request)
    
    Returns:
        Filtered list of chunks the user is allowed to see.
    """
    if role in ("admin", "super_admin"):
        return chunks  # Full access

    user_class = str(user_metadata.get("class", "")).strip()
    user_student_id = str(user_metadata.get("student_id", "")).strip()
    user_branch = str(user_metadata.get("branch", "")).strip()

    filtered = []
    for chunk in chunks:
        # Parse classes list from chunk metadata
        try:
            chunk_classes = json.loads(chunk.get("classes", '["all"]'))
        except (json.JSONDecodeError, TypeError):
            chunk_classes = ["all"]

        # Parse student_ids list from chunk metadata (defaults to class-wide for
        # chunks indexed before this field existed / documents that don't set it)
        try:
            chunk_student_ids = json.loads(chunk.get("student_ids", '["all"]'))
        except (json.JSONDecodeError, TypeError):
            chunk_student_ids = ["all"]

        # Parse branch list from chunk metadata (defaults to every-branch for
        # chunks indexed before this field existed)
        try:
            chunk_branches = json.loads(chunk.get("branch", '["all"]'))
        except (json.JSONDecodeError, TypeError):
            chunk_branches = ["all"]

        category = chunk.get("category", "general")

        if role == "parent":
            # Parents can access:
            # - Documents marked "all" classes / "all" branches
            # - Documents specifically for their child's class and branch
            # - General categories: circular, policy, fees, general
            # Cannot access: admin_only, teacher_only, other classes, other branches,
            #   another child's student-specific content (e.g. a sibling/classmate's homework)

            if category in ("admin_only", "teacher_only"):
                continue

            if "all" not in chunk_student_ids and (
                not user_student_id or user_student_id not in chunk_student_ids
            ):
                continue

            if "all" not in chunk_branches and (
                not user_branch or user_branch not in chunk_branches
            ):
                continue

            if "all" in chunk_classes:
                filtered.append(chunk)
            elif user_class and user_class in chunk_classes:
                filtered.append(chunk)
            # else: skip - not their class

        elif role == "teacher":
            # Teachers can access everything except admin_only
            if category == "admin_only":
                continue
            filtered.append(chunk)

    return filtered


def get_role_instruction(role: str) -> str:
    """
    Get additional system prompt instruction based on role.
    """
    instructions = {
        "parent": (
            "You are speaking to a parent. "
            "Only provide information relevant to their child's class and section. "
            "Do not share internal administrative details or staff-related information. "
            "If they ask about another class, politely say the information pertains to a different class."
        ),
        "teacher": (
            "You are speaking to a teacher. "
            "You can share academic policies, curriculum details, and school procedures. "
            "Do not share confidential financial or administrative details."
        ),
        "admin": (
            "You are speaking to a school administrator. "
            "You can share all available information."
        ),
        "super_admin": (
            "You are speaking to a super administrator. "
            "You have full access to all information."
        ),
    }
    return instructions.get(role, "")
