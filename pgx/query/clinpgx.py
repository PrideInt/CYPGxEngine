"""
Load ClinPGx clinical annotations into the knowledge base.
Source: ClinPGx (PharmGKB/CPIC/PharmCAT), CC BY-SA 4.0. The TSVs are not
committed; see packaging/fetch-clinpgx.sh.
"""

import argparse
import csv
import glob
import io
import os
import sqlite3
import sys
from datetime import datetime, timezone

sys.path.insert(0, ".")

DEFAULT_GENES = ("CYP2C19", "CYP2D6", "CYP2B6")
CLINPGX_SCHEMA = "1.0"

SCHEMA = """
CREATE TABLE IF NOT EXISTS clinpgx_annotation (
    annotation_id        TEXT PRIMARY KEY,
    gene                 TEXT,
    variant              TEXT,
    is_haplotype         INTEGER,
    level                TEXT,
    score                REAL,
    phenotype_category   TEXT,
    phenotypes           TEXT,
    pmid_count           INTEGER,
    evidence_count       INTEGER,
    url                  TEXT,
    specialty_population TEXT
);

CREATE TABLE IF NOT EXISTS clinpgx_annotation_drug (
    annotation_id TEXT NOT NULL,
    drug          TEXT NOT NULL,
    PRIMARY KEY (annotation_id, drug)
);

CREATE TABLE IF NOT EXISTS clinpgx_allele (
    annotation_id   TEXT NOT NULL,
    genotype        TEXT NOT NULL,
    allele_function TEXT,
    annotation_text TEXT,
    PRIMARY KEY (annotation_id, genotype)
);

CREATE TABLE IF NOT EXISTS clinpgx_label (
    label_id          TEXT PRIMARY KEY,
    name              TEXT,
    source            TEXT,
    testing_level     TEXT,
    prescribing_info  INTEGER,
    dosing_info       INTEGER,
    alternate_drug    INTEGER,
    chemicals         TEXT,
    genes             TEXT
);

CREATE INDEX IF NOT EXISTS idx_clinpgx_drug ON clinpgx_annotation_drug(drug);
CREATE INDEX IF NOT EXISTS idx_clinpgx_gene ON clinpgx_annotation(gene);
CREATE INDEX IF NOT EXISTS idx_clinpgx_allele ON clinpgx_allele(annotation_id);
"""

TABLES = (
    "clinpgx_annotation",
    "clinpgx_annotation_drug",
    "clinpgx_allele",
    "clinpgx_label"
)

def read_tsv(path):
    if not os.path.exists(path):
        return None

    with io.open(path, encoding="utf-8-sig", newline="") as handle:
        return list(csv.DictReader(handle, delimiter="\t"))

def split_values(text):
    if not text:
        return []

    return [part.strip() for part in text.split(";") if part.strip()]

def as_number(text, cast):
    try:
        return cast(text)
    except (TypeError, ValueError):
        return None

def flag(text):
    return 1 if (text or "").strip().lower() in ("yes", "true", "1") else 0


def mentions_gene(value, genes):
    # The gene column can name more than one gene, so this is a containment
    # test rather than equality. CYP2C19 contains no other gene's name as a
    # substring, and neither do the others, so this is safe for these three
    return any(gene in (value or "") for gene in genes)

def source_dates(directory):
    dates = []

    for path in sorted(glob.glob(os.path.join(directory, "CREATED_*.txt"))):
        stem = os.path.basename(path)
        dates.append(stem[len("CREATED_"):-len(".txt")])

    return ",".join(dates)

def load(connection, directory, genes):
    annotations = read_tsv(os.path.join(directory, "clinical_annotations.tsv"))

    if annotations is None:
        raise SystemExit(
            f"No clinical_annotations.tsv in {directory}. "
            "Run: bash packaging/fetch-clinpgx.sh"
        )

    kept, drug_rows = [], []

    for row in annotations:
        if genes and not mentions_gene(row.get("Gene"), genes):
            continue

        annotation_id = (row.get("Clinical Annotation ID") or "").strip()

        if not annotation_id:
            continue

        variant = row.get("Variant/Haplotypes") or ""

        kept.append((
            annotation_id,
            row.get("Gene"),
            variant,

            # A haplotype-keyed annotation joins straight onto a diplotype.
            # An rs-keyed one needs a variant-to-allele mapping this project
            # does not have, so the flag is stored and the caller decides

            0 if "rs" in variant.lower() else 1,

            row.get("Level of Evidence"),
            as_number(row.get("Score"), float),
            row.get("Phenotype Category"),
            row.get("Phenotype(s)"),
            as_number(row.get("PMID Count"), int),
            as_number(row.get("Evidence Count"), int),
            row.get("URL"),
            row.get("Specialty Population")
        ))

        for drug in split_values(row.get("Drug(s)")):
            drug_rows.append((annotation_id, drug.lower()))

    connection.executemany(
        "INSERT OR REPLACE INTO clinpgx_annotation VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
        kept
    )
    # Upstream can repeat a drug within one annotation; the primary key would
    # reject the second copy, so collapse them first
    connection.executemany(
        "INSERT OR REPLACE INTO clinpgx_annotation_drug VALUES (?,?)",
        sorted(set(drug_rows))
    )

    wanted = {row[0] for row in kept}
    alleles = read_tsv(os.path.join(directory, "clinical_ann_alleles.tsv")) or []
    allele_rows = []

    for row in alleles:
        annotation_id = (row.get("Clinical Annotation ID") or "").strip()

        if annotation_id not in wanted:
            continue

        allele_rows.append((
            annotation_id,
            row.get("Genotype/Allele"),
            row.get("Allele Function"),
            row.get("Annotation Text")
        ))

    connection.executemany(
        "INSERT OR REPLACE INTO clinpgx_allele VALUES (?,?,?,?)",
        allele_rows
    )

    labels = read_tsv(os.path.join(directory, "drugLabels.tsv")) or []
    label_rows = []

    for row in labels:
        if genes and not mentions_gene(row.get("Genes"), genes):
            continue

        label_rows.append((
            row.get("PharmGKB ID"),
            row.get("Name"),
            row.get("Source"),
            row.get("Testing Level"),
            flag(row.get("Has Prescribing Info")),
            flag(row.get("Has Dosing Info")),
            flag(row.get("Has Alternate Drug")),
            row.get("Chemicals"),
            row.get("Genes")
        ))

    connection.executemany(
        "INSERT OR REPLACE INTO clinpgx_label VALUES (?,?,?,?,?,?,?,?,?)",
        label_rows
    )

    return len(kept), len(set(drug_rows)), len(allele_rows), len(label_rows)

def report(connection, genes):
    """Print what landed, so a thin result is visible now and not at query time."""
    total = connection.execute("SELECT COUNT(*) FROM clinpgx_annotation").fetchone()[0]
    haplotype = connection.execute("SELECT COUNT(*) FROM clinpgx_annotation WHERE is_haplotype = 1").fetchone()[0]

    print(f"\n  {total} annotations stored, {haplotype} keyed on a haplotype", file=sys.stderr)

    print("\n  by phenotype category", file=sys.stderr)
    rows = connection.execute(
        "SELECT phenotype_category, COUNT(*) FROM clinpgx_annotation "
        "GROUP BY phenotype_category ORDER BY 2 DESC"
    )
    for category, count in rows:
        print(f"    {count:>5}  {category or 'unspecified'}", file=sys.stderr)

    print("\n  by evidence level", file=sys.stderr)
    rows = connection.execute("SELECT level, COUNT(*) FROM clinpgx_annotation GROUP BY level ORDER BY 1")

    for level, count in rows:
        print(f"    {count:>5}  {level or 'unspecified'}", file=sys.stderr)

    try:
        overlap = connection.execute(
            "SELECT COUNT(DISTINCT d.drug) FROM clinpgx_annotation_drug d "
            "JOIN recommendation r ON LOWER(r.drug_name) = d.drug"
        ).fetchone()[0]
        drugs = connection.execute("SELECT COUNT(DISTINCT drug) FROM clinpgx_annotation_drug").fetchone()[0]
        
        print(f"\n  {overlap} of {drugs} annotated drugs also carry a CPIC "
              f"recommendation in this knowledge base", file=sys.stderr)
        
    except sqlite3.OperationalError:
        print("\n  (no recommendation table yet: run the CPIC build first)", file=sys.stderr)

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", default="data/cypgx.db")
    parser.add_argument("--dir", default="data/clinpgx")
    parser.add_argument("--genes", nargs="+", default=list(DEFAULT_GENES),
                        help="Restrict to these genes; --all overrides.")
    parser.add_argument("--all", action="store_true",
                        help="Load every gene, not just the engine's.")
    arguments = parser.parse_args()

    if not os.path.exists(arguments.db):
        raise SystemExit(
            f"No knowledge base at {arguments.db}. Build it first:\n"
            "  python -m pgx.query.cpic --genes CYP2C19 CYP2D6 CYP2B6 "
            "--out data/cypgx.db"
        )

    genes = None if arguments.all else tuple(arguments.genes)
    connection = sqlite3.connect(arguments.db)

    for table in TABLES:
        connection.execute(f"DROP TABLE IF EXISTS {table}")

    connection.executescript(SCHEMA)

    counts = load(connection, arguments.dir, genes)

    created = source_dates(arguments.dir)
    connection.executemany(
        "INSERT OR REPLACE INTO meta VALUES (?,?)",
        [
            ("clinpgx_schema", CLINPGX_SCHEMA),
            ("clinpgx_created", created or "unknown"),
            ("clinpgx_loaded_at",
             datetime.now(timezone.utc).isoformat(timespec="seconds")),
            ("clinpgx_genes", "all" if genes is None else ",".join(genes)),
            ("clinpgx_license", "CC BY-SA 4.0 (ClinPGx)")
        ]
    )
    connection.commit()

    annotations, drugs, alleles, labels = counts
    print(f"Loaded into {arguments.db}: {annotations} annotations, "
          f"{drugs} annotation-drug links, {alleles} genotype rows, "
          f"{labels} drug labels", file=sys.stderr)

    report(connection, genes)

    print("\n  source: ClinPGx, CC BY-SA 4.0 · release " f"{created or 'unknown'}", file=sys.stderr)

    connection.close()
    return 0

if __name__ == "__main__":
    sys.exit(main())
