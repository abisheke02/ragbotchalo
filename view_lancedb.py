"""
Dev helper: inspect what's actually stored in LanceDB for a school.
Prints a summary (counts by source_type/category) and a sample of rows.

Usage:
    python view_lancedb.py               # summary for all configured schools
    python view_lancedb.py SCH001        # summary + sample rows for one school
    python view_lancedb.py SCH001 --full # print every row's full text (long!)
"""
import argparse
import json

from app.config import SCHOOLS
from app.ingest import get_table


def summarize(school_id: str):
    try:
        table = get_table(school_id)
    except Exception as e:
        print(f"  Could not open table for {school_id}: {e}")
        return
    rows = table.to_arrow().to_pylist()
    print(f"\n=== {school_id} ({SCHOOLS.get(school_id, {}).get('name', '?')}) — {len(rows)} chunks ===")
    if not rows:
        return

    by_source_type = {}
    by_category = {}
    sources = set()
    for r in rows:
        by_source_type[r.get("source_type", "?")] = by_source_type.get(r.get("source_type", "?"), 0) + 1
        by_category[r.get("category", "?")] = by_category.get(r.get("category", "?"), 0) + 1
        sources.add(r.get("source", "?"))

    print(f"  Source documents: {len(sources)}")
    print(f"  By source_type: {by_source_type}")
    print(f"  By category: {by_category}")
    return rows


def show_rows(rows: list[dict], full: bool = False):
    print(f"\n  --- {'All' if full else 'First 10'} rows ---")
    for r in rows if full else rows[:10]:
        text = r.get("text", "")
        preview = text if full else (text[:120] + ("…" if len(text) > 120 else ""))
        print(f"  [{r.get('source', '?')}] classes={r.get('classes')} student_ids={r.get('student_ids')} "
              f"branch={r.get('branch')} category={r.get('category')}\n    {preview}\n")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("school_id", nargs="?", default=None, help="School to inspect (omit for a summary of all)")
    parser.add_argument("--full", action="store_true", help="Print every row's full text, not just a preview of 10")
    args = parser.parse_args()

    if args.school_id:
        rows = summarize(args.school_id)
        if rows:
            show_rows(rows, full=args.full)
    else:
        for school_id in SCHOOLS:
            summarize(school_id)
        print("\nRun `python view_lancedb.py <SCHOOL_ID>` to see sample rows for one school.")


if __name__ == "__main__":
    main()
