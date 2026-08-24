"""
Inserts a few clearly-labeled TEST chunks into the live SCH001 table, with real
class and student_id tags, so isolation can be verified end-to-end through the
actual running API (not just a unit test with fake in-memory data).

Run: python insert_isolation_test.py
Clean up afterward with: python cleanup_isolation_test.py
"""
from app.ingest import embed_texts, get_table

SCHOOL_ID = "SCH001"

test_items = [
    {
        "source": "TEST_ISOLATION_CLASS5",
        "text": "TESTMARKER: Class 5 has a special assembly test in the gymnasium this Friday.",
        "classes": '["5"]',
        "student_ids": '["all"]',
    },
    {
        "source": "TEST_ISOLATION_CLASS8",
        "text": "TESTMARKER: Class 8 has a special assembly test in the auditorium this Monday.",
        "classes": '["8"]',
        "student_ids": '["all"]',
    },
    {
        "source": "TEST_ISOLATION_STUDENT1",
        "text": "TESTMARKER: Roll number 7 has an individual remedial project due this Friday.",
        "classes": '["5"]',
        "student_ids": '["STU_TEST_1"]',
    },
]

table = get_table(SCHOOL_ID)
texts = [item["text"] for item in test_items]
embeddings = embed_texts(texts)

records = []
for item, embedding in zip(test_items, embeddings):
    records.append({
        "id": f"{SCHOOL_ID}_{item['source']}_chunk_0",
        "text": item["text"],
        "source": item["source"],
        "school_id": SCHOOL_ID,
        "category": "general",
        "classes": item["classes"],
        "page": 0,
        "chunk_index": 0,
        "vector": embedding,
        "source_type": "document",
        "student_ids": item["student_ids"],
    })

table.add(records)
print(f"Inserted {len(records)} test chunks into school_{SCHOOL_ID}.")
