"""Which revision of speech recognition made a project's words.

`REVISION` is raised by hand, when a video recognized before a change would get different words or
cues after it. It is in no cache key, so raising it runs nothing. A change to recognition fails
`tests/test_recognition_revision.py` until `scripts/recognition_ledger.py accept` records which of
the two it was. Read it as `recognition.REVISION`, so that one value answers everywhere."""

REVISION = 1


def is_older(revision: int) -> bool:
    """Whether words recorded with `revision` came from an earlier recognition. A project that
    recorded none has 0."""
    return revision < REVISION


def notice_due(revision: int, dismissed: int) -> bool:
    """Whether to point such a project out: the person has not dismissed it since `REVISION`
    last rose. `dismissed` is the revision that was current when they did, 0 for never."""
    return is_older(revision) and dismissed < REVISION
