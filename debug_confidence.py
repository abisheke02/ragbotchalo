"""
Diagnostic: compare a freshly-generated query embedding against an already-stored
chunk embedding, to check whether the new engine (llama-cpp-python) is producing
vectors at a different scale/normalization than whatever embedded the existing data.

Run from the project root with venv_linux active:
    python debug_confidence.py
"""
import httpx
import numpy as np
import lancedb

EMBEDDING_URL = "http://localhost:8080/v1/embeddings"
SCHOOL_ID = "SCH001"
TEST_QUERY = "What are the school policies?"

# 1. Get a fresh embedding from the live embedding server
resp = httpx.post(EMBEDDING_URL, json={"input": [TEST_QUERY]}, timeout=60)
resp.raise_for_status()
data = resp.json()
fresh_vec = data["data"][0]["embedding"]
if isinstance(fresh_vec[0], list):
    fresh_vec = fresh_vec[0]
fresh_vec = np.array(fresh_vec, dtype=np.float32)

print(f"Fresh query embedding:  dim={len(fresh_vec)}  norm={np.linalg.norm(fresh_vec):.4f}  "
      f"min={fresh_vec.min():.4f}  max={fresh_vec.max():.4f}")

# 2. Grab a real stored chunk's vector straight out of LanceDB (no pandas needed)
db = lancedb.connect("data/lancedb")
table = db.open_table(f"school_{SCHOOL_ID}")
row = table.head(1).to_pylist()[0]
stored_vec = np.array(row["vector"], dtype=np.float32)

print(f"Stored chunk embedding: dim={len(stored_vec)}  norm={np.linalg.norm(stored_vec):.4f}  "
      f"min={stored_vec.min():.4f}  max={stored_vec.max():.4f}")
print(f"  (source: {row['source']}, text preview: {row['text'][:80]!r})")

# 3. Compare them directly
l2_dist = float(np.linalg.norm(fresh_vec - stored_vec))
cos_sim = float(np.dot(fresh_vec, stored_vec) / (np.linalg.norm(fresh_vec) * np.linalg.norm(stored_vec)))
print(f"\nL2 distance (fresh vs this one stored chunk): {l2_dist:.4f}")
print(f"Cosine similarity:                             {cos_sim:.4f}")
print(f"\nnorm ratio (fresh / stored): {np.linalg.norm(fresh_vec) / np.linalg.norm(stored_vec):.4f}")
print("(if this ratio is far from 1.0, that's the scale mismatch causing the bad confidence score)")
