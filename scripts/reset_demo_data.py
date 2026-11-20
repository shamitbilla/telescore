"""Delete all papers, attempts, responses and reports from Firestore. Keeps questions, blueprints, config.

    python scripts/reset_demo_data.py          # dry run: shows what would be deleted
    python scripts/reset_demo_data.py --yes    # really delete

Uses application default credentials (gcloud auth application-default login).
"""

import argparse
import sys

from google.cloud import firestore

from telescore.core.config import load_settings
from telescore.storage.reset import reset_runtime_data


def main(argv: list[str]) -> int:
    """Run the reset. Returns a process exit code."""
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--project", default=load_settings().google_cloud_project or "telescore-buildathon")
    parser.add_argument("--yes", action="store_true", help="really delete (without it, nothing is changed)")
    args = parser.parse_args(argv)
    counts = reset_runtime_data(firestore.Client(project=args.project), delete=args.yes)
    verb = "Deleted" if args.yes else "Would delete (dry run, pass --yes to delete)"
    print(f"{verb} in project {args.project}: " + ", ".join(f"{n} {name}" for name, n in counts.items()))
    print("Kept: questions, blueprints, config.")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
