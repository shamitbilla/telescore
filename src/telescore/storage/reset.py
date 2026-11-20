"""Reset the demo: delete every paper, attempt, response and report from Firestore.

Reference data (questions, blueprints, config) is never touched. The caller passes the Firestore
client, so the logic runs against a fake in tests. Default is a dry run that only counts.
"""

from typing import Any

from telescore.storage.firestore import ATTEMPTS, PAPERS, REPORTS, RESPONSES

COUNT_KEYS = ("papers", "attempts", "responses", "reports")


def reset_runtime_data(db: Any, delete: bool = False) -> dict[str, int]:
    """Count (and with delete=True, remove) papers, attempts, responses and reports.

    Responses are the `responses` subcollection of each attempt and go before the attempt.
    Returns the counts keyed by COUNT_KEYS; with delete=False nothing is changed.
    """
    counts = dict.fromkeys(COUNT_KEYS, 0)
    for snapshot in list(db.collection(ATTEMPTS).stream()):
        for response in list(snapshot.reference.collection(RESPONSES).stream()):
            counts["responses"] += 1
            if delete:
                response.reference.delete()
        counts["attempts"] += 1
        if delete:
            snapshot.reference.delete()
    for key, collection in (("papers", PAPERS), ("reports", REPORTS)):
        for snapshot in list(db.collection(collection).stream()):
            counts[key] += 1
            if delete:
                snapshot.reference.delete()
    return counts
