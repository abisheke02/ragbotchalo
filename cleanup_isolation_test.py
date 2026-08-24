"""Removes the temporary isolation-test chunks inserted by insert_isolation_test.py."""
from app.ingest import get_table

SCHOOL_ID = "SCH001"
table = get_table(SCHOOL_ID)

for source in ["TEST_ISOLATION_CLASS5", "TEST_ISOLATION_CLASS8", "TEST_ISOLATION_STUDENT1"]:
    table.delete(f"source = '{source}'")

print("Cleaned up isolation test chunks.")
