"""
Check scikit-learn's k-NN against the hand-rolled fallback over every drug in the KB
"""

import argparse
import sys

sys.path.insert(0, ".")

from pgx.core.engine import open_database
from pgx.plan import THERAPEUTIC_CLASS, classmates, feature_vector, neighbours

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", default="data/cypgx.db")
    parser.add_argument("--k", type=int, default=3)
    arguments = parser.parse_args()

    connection = open_database(arguments.db)

    try:
        import sklearn

        print(f"scikit-learn {sklearn.__version__}", file=sys.stderr)
    except ImportError:
        print("scikit-learn is not installed: nothing to compare against.", file=sys.stderr)
        print("  pip install scikit-learn", file=sys.stderr)
        
        return 2

    drugs = sorted(THERAPEUTIC_CLASS)
    checked = 0
    skipped = 0
    mismatches = []

    for drug in drugs:
        pool = classmates(drug)

        if not pool:
            skipped += 1
            continue

        learned = neighbours(connection, drug, pool, arguments.k, backend="sklearn")
        rolled = neighbours(connection, drug, pool, arguments.k, backend="hand")
        checked += 1

        if learned != rolled:
            mismatches.append((drug, learned, rolled))

    print(f"\n{checked} drugs compared, {skipped} with no classmate to rank",
          file=sys.stderr)

    if mismatches:
        print(f"\n{len(mismatches)} DISAGREEMENTS", file=sys.stderr)

        for drug, learned, rolled in mismatches:
            print(f"  {drug}", file=sys.stderr)
            print(f"    sklearn : {learned}", file=sys.stderr)
            print(f"    fallback: {rolled}", file=sys.stderr)
            print(f"    target  : {feature_vector(connection, drug)}", file=sys.stderr)
        return 1

    print("the two backends agree on every drug", file=sys.stderr)
    return 0

if __name__ == "__main__":
    sys.exit(main())
