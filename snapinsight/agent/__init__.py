"""The content agent: the editor decides, the writer drafts, the checker gates.

See docs/build-plan.md (phase 5). Nothing here is allowed to publish a number that is not in
the stored snapshots: the writer only sees a small facts dict, and the Phase 4 checker reads
every draft before a pull request is opened.
"""
