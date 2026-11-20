"""One-time (and re-runnable) seed of reference data into Firestore and Cloud Storage.

    python scripts/seed_reference_data.py                # validate, upload, write
    python scripts/seed_reference_data.py --dry-run      # validate only
    python scripts/seed_reference_data.py --prune        # also delete questions no longer in the file

Steps:
1. Validate data/question_bank_clean.json and data/blueprint.json against the models, and check
   every referenced diagram file exists. Nothing is written if anything is wrong.
2. Upload data/diagrams/ to gs://<bucket>/diagrams/<question_id>.
3. Write questions/{id}, blueprints/{blueprint_id}, and config/active_blueprint.
4. Print what is now in Firestore and the bucket.

Safe to re-run: every write is keyed by id, so it overwrites instead of duplicating.
Uses application default credentials (gcloud auth application-default login).
"""

import argparse
import logging
import sys
from pathlib import Path

from google.cloud import firestore, storage

from telescore.core.config import load_settings
from telescore.core.errors import DataFileError
from telescore.storage.diagrams import GCS_PREFIX, GcsDiagramStore
from telescore.storage.firestore import BLUEPRINTS, QUESTIONS, FirestoreStore
from telescore.storage.reference_data import prepare_reference_data, seed_reference_data


def parse_args(argv: list[str]) -> argparse.Namespace:
    """Command-line options; defaults come from the same env vars the app uses."""
    settings = load_settings()
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--bank", type=Path, default=settings.question_bank_path)
    parser.add_argument("--blueprint", type=Path, default=settings.blueprint_path)
    parser.add_argument("--diagrams-dir", type=Path, default=settings.diagrams_dir)
    parser.add_argument("--bucket", default=settings.diagrams_bucket)
    parser.add_argument("--project", default=settings.google_cloud_project or "telescore-buildathon")
    parser.add_argument("--dry-run", action="store_true", help="validate only; write nothing")
    parser.add_argument("--prune", action="store_true", help="delete questions in Firestore that are not in the file")
    return parser.parse_args(argv)


def main(argv: list[str]) -> int:
    """Run the seed. Returns a process exit code."""
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    log = logging.getLogger("seed")
    args = parse_args(argv)

    try:
        data = prepare_reference_data(args.bank, args.blueprint, args.diagrams_dir)
    except DataFileError as exc:
        log.error("Validation failed, nothing written.\n%s", exc)
        return 1
    log.info(
        "Valid: %d questions, %d with diagrams, blueprint %s (%d chapters).",
        len(data.questions), len(data.diagram_files), data.blueprint.blueprint_id, len(data.blueprint.chapters),
    )
    if args.dry_run:
        log.info("Dry run: nothing written.")
        return 0

    db = firestore.Client(project=args.project)
    gcs = storage.Client(project=args.project)
    report = seed_reference_data(FirestoreStore(client=db), GcsDiagramStore(args.bucket, client=gcs), data, prune=args.prune)
    log.info(
        "Wrote %d questions, blueprint %s (active), uploaded %d diagrams.",
        report.questions_written, report.blueprint_id, report.diagrams_uploaded,
    )
    if report.stale_question_ids:
        action = "deleted" if report.pruned else "left in place (use --prune to delete)"
        log.warning("%d question(s) in Firestore are not in the file, %s: %s",
                    len(report.stale_question_ids), action, ", ".join(report.stale_question_ids))

    questions = db.collection(QUESTIONS).count().get()[0][0].value
    blueprints = db.collection(BLUEPRINTS).count().get()[0][0].value
    active = (db.collection("config").document("active_blueprint").get().to_dict() or {}).get("blueprint_id")
    objects = sum(1 for _ in gcs.bucket(args.bucket).list_blobs(prefix=GCS_PREFIX))
    log.info("Now in Firestore: questions=%d, blueprints=%d, config/active_blueprint=%s", questions, blueprints, active)
    log.info("Now in gs://%s/%s: %d objects", args.bucket, GCS_PREFIX, objects)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
