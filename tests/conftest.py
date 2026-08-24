"""
Shared test setup. Stubs out app.ingest's dependency on the real `lancedb`
package (blocked by Windows Smart App Control on this dev machine, and not
needed to test pure business logic like guardrails/roles/query anyway).

This MUST run as module-level code (not inside a fixture) — pytest imports
every test module during collection, before any fixture executes, and
app.query/app.suggestions/app.erp_sync all do `from app.ingest import ...`
at their own import time. A fixture-based stub would apply too late; by
then the real (network-calling) embed_texts would already be bound into
those modules' namespaces.
"""
import sys
import types

_fake_ingest = types.ModuleType("app.ingest")
_fake_ingest.embed_texts = lambda texts: [[0.0] * 768 for _ in texts]
_fake_ingest.get_table = lambda school_id: None
sys.modules["app.ingest"] = _fake_ingest
