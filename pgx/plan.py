"""
Review a report against the patient's current medications;

Derived, not guideline: every term is decomposed in the ledger so it can be checked
"""

import math
import sqlite3

LADDER = {
    "CYP2D6": (
        "Ultrarapid Metabolizer",
        "Normal Metabolizer",
        "Intermediate Metabolizer",
        "Poor Metabolizer"
    ),
    "CYP2C19": (
        "Ultrarapid Metabolizer",
        "Rapid Metabolizer",
        "Normal Metabolizer",
        "Intermediate Metabolizer",
        "Poor Metabolizer"
    ),
    "CYP2B6": (
        "Rapid Metabolizer",
        "Normal Metabolizer",
        "Intermediate Metabolizer",
        "Poor Metabolizer"
    )
}

INHIBITORS = {
    "CYP2D6": {
        "fluoxetine": "strong",
        "paroxetine": "strong",
        "bupropion": "strong",
        "quinidine": "strong",
        "terbinafine": "strong",
        "duloxetine": "moderate",
        "sertraline": "moderate",
        "cinacalcet": "strong",
        "mirabegron": "moderate"
    },
    "CYP2C19": {
        "fluvoxamine": "strong",
        "ticlopidine": "strong",
        "fluconazole": "moderate",
        "omeprazole": "moderate",
        "esomeprazole": "moderate"
    }
}

THERAPEUTIC_CLASS = {
    "amitriptyline": "tricyclic",
    "clomipramine": "tricyclic",
    "desipramine": "tricyclic",
    "doxepin": "tricyclic",
    "imipramine": "tricyclic",
    "nortriptyline": "tricyclic",
    "trimipramine": "tricyclic",
    "citalopram": "ssri",
    "escitalopram": "ssri",
    "fluvoxamine": "ssri",
    "paroxetine": "ssri",
    "sertraline": "ssri",
    "fluoxetine": "ssri",
    "venlafaxine": "snri",
    "vortioxetine": "other_antidepressant",
    "atomoxetine": "adhd",
    "methylphenidate": "adhd",
    "aripiprazole": "antipsychotic",
    "haloperidol": "antipsychotic",
    "risperidone": "antipsychotic",
    "olanzapine": "antipsychotic",
    "codeine": "opioid",
    "tramadol": "opioid",
    "hydrocodone": "opioid",
    "oxycodone": "opioid",
    "omeprazole": "ppi",
    "esomeprazole": "ppi",
    "lansoprazole": "ppi",
    "pantoprazole": "ppi",
    "dexlansoprazole": "ppi",
    "ondansetron": "antiemetic",
    "tropisetron": "antiemetic"
}

WEIGHTS = {
    "classification": 3.0,
    "evidence": 1.0,
    "toxicity": 2.0,
    "phenoconversion": 2.5
}

CLASSIFICATION_RISK = {
    "Strong": 1.0,
    "Moderate": 0.6,
    "Optional": 0.3,
    "No Recommendation": None
}

CPIC_LEVEL_WEIGHT = {"A": 1.0, "A/B": 0.8, "B": 0.6, "B/C": 0.4, "C": 0.2, "D": 0.1}

CLINPGX_LEVEL_WEIGHT = {"1A": 1.0, "1B": 0.8, "2A": 0.6, "2B": 0.5, "3": 0.2, "4": 0.1}

def step_down(gene, phenotype, rungs):
    ladder = LADDER.get(gene)

    if not ladder or phenotype not in ladder:
        return phenotype

    return ladder[min(ladder.index(phenotype) + rungs, len(ladder) - 1)]

def phenoconvert(phenotypes, medications):
    # Genotype says one thing, a co-prescribed inhibitor can make the patient behave as another.
    converted = {}

    for gene, phenotype in phenotypes.items():
        table = INHIBITORS.get(gene, {})
        hits = []

        for medication in medications:
            name = medication.strip().lower()

            if name in table:
                hits.append((name, table[name]))

        strength = None

        if any(s == "strong" for _, s in hits):
            strength = "strong"
        elif any(s == "moderate" for _, s in hits):
            strength = "moderate"

        if strength == "strong":
            effective = LADDER.get(gene, (phenotype,))[-1]
        elif strength == "moderate":
            effective = step_down(gene, phenotype, 1)
        else:
            effective = phenotype

        converted[gene] = {
            "observed": phenotype,
            "effective": effective,
            "converted": effective != phenotype,
            "caused_by": sorted({drug for drug, _ in hits}),
            "strength": strength
        }

    return converted

# The ClinPGx tables are an optional enrichment. A count of None means they
# were never loaded, which must not be read as "no toxicity reported"
def toxicity_evidence(connection, drug):
    try:
        hits = connection.execute(
            "SELECT level, url FROM clinpgx_annotation a "
            "JOIN clinpgx_annotation_drug d ON d.annotation_id = a.annotation_id "
            "WHERE d.drug = ? AND a.phenotype_category LIKE '%Toxicity%'",
            (drug.lower(),)
        ).fetchall()
    except sqlite3.OperationalError:
        return 0.0, None, None, None

    best = 0.0
    level = None
    url = None

    for row in hits:
        weight = CLINPGX_LEVEL_WEIGHT.get((row[0] or "").strip(), 0.0)

        if weight > best:
            best, level, url = weight, row[0], row[1]

    return best, level, len(hits), url

def cpic_level(connection, drug):
    row = connection.execute(
        "SELECT cpic_level FROM pair WHERE LOWER(drug_name) = ? "
        "ORDER BY cpic_level LIMIT 1",
        (drug.lower(),)
    ).fetchone()

    return row[0] if row else None

# A term crosses the wire to a Java record, so it is an object rather than a
# positional triple
def term(name, value, note):
    return {"name": name, "value": value, "note": note}

# An inhibitor can be present and still move nothing: a patient already at the
# bottom rung cannot be stepped down. Reporting that as "no interacting drug"
# hides a real interaction behind a zero, which is the kind of quiet omission
# this engine exists to argue against
def no_conversion_note(genes, conversion):
    blocked = []

    for gene in genes:
        record = conversion.get(gene) or {}
        causes = record.get("caused_by") or []

        if causes:
            blocked.append("%s inhibits %s, already %s"
                           % (", ".join(causes), gene, record.get("observed")))

    if blocked:
        return "; ".join(sorted(blocked)) + " — no further step down available"

    return "no interacting drug in the list"

# Returns the total and every term that produced it, so the number is never bare
def score_drug(connection, drug, classification, genes, conversion):
    terms = []
    total = 0.0
    unknown = False

    risk = CLASSIFICATION_RISK.get(classification)

    if risk is None:
        unknown = True
        terms.append(term("classification", 0.0, f"{classification} — guideline declines to advise"))
    else:
        value = risk * WEIGHTS["classification"]
        total += value
        terms.append(term("classification", value, f"CPIC {classification}"))

    level = cpic_level(connection, drug)
    value = CPIC_LEVEL_WEIGHT.get((level or "").strip(), 0.0) * WEIGHTS["evidence"]
    total += value
    terms.append(term("evidence", value, f"CPIC level {level or 'unknown'}"))

    best, tox_level, count, url = toxicity_evidence(connection, drug)
    value = best * WEIGHTS["toxicity"]
    total += value
    if count is None:
        note = "ClinPGx annotations not loaded: run python -m pgx.query.clinpgx"
    else:
        note = f"{count} ClinPGx toxicity annotation(s), best level {tox_level or 'none'}"

    terms.append(term("toxicity", value, note))

    converted = [g for g in genes if conversion.get(g, {}).get("converted")]

    if converted:
        causes = sorted({d for g in converted for d in conversion[g]["caused_by"]})
        value = WEIGHTS["phenoconversion"]
        total += value
        terms.append(term(
            "phenoconversion",
            value,
            f"{', '.join(converted)} inhibited by {', '.join(causes)}"
        ))
    else:
        terms.append(term("phenoconversion", 0.0, no_conversion_note(genes, conversion)))

    return {"total": round(total, 3), "terms": terms, "unknown": unknown, "source": url}

def feature_vector(connection, drug):
    genes = ("CYP2C19", "CYP2D6", "CYP2B6")
    vector = []

    for gene in genes:
        row = connection.execute(
            "SELECT COUNT(*) FROM pair WHERE LOWER(drug_name) = ? AND gene = ?",
            (drug.lower(), gene)
        ).fetchone()
        vector.append(1.0 if row and row[0] else 0.0)

    vector.append(CPIC_LEVEL_WEIGHT.get((cpic_level(connection, drug) or "").strip(), 0.0))

    best, _level, count, _url = toxicity_evidence(connection, drug)
    vector.append(best)
    vector.append(min((count or 0) / 5.0, 1.0))

    return vector

# Distances are rounded before sorting and ties broken by name. Without both,
# scikit-learn and the fallback disagree on roughly 2% of lookups: this feature
# space is full of exact ties, kneighbors promises no stable order among them,
# and its dot-product expansion rounds differently from a direct sum of squares
PRECISION = 9

def distance(left, right):
    return round(math.sqrt(sum((a - b) ** 2 for a, b in zip(left, right))), PRECISION)

def nearest_by_hand(target, vectors, names, k):
    scored = [(distance(target, vector), name) for vector, name in zip(vectors, names)]

    return [name for _d, name in sorted(scored)[:k]]

def nearest_by_sklearn(target, vectors, names, k):
    from sklearn.neighbors import NearestNeighbors

    model = NearestNeighbors(n_neighbors=len(names), metric="euclidean").fit(vectors)
    found, indices = model.kneighbors([target])
    pairs = sorted((round(float(d), PRECISION), names[index])
                   for d, index in zip(found[0], indices[0]))

    return [name for _d, name in pairs[:k]]

# Fallback to hand-coded nearest neighbour if scikit-learn is not available
def neighbours(connection, drug, candidates, k=3, backend=None):
    names = sorted(name for name in candidates if name != drug)

    if not names:
        return []

    target = feature_vector(connection, drug)
    vectors = [feature_vector(connection, name) for name in names]

    if backend != "hand":
        try:
            return nearest_by_sklearn(target, vectors, names, k)
        except ImportError:
            pass

    return nearest_by_hand(target, vectors, names, k)

def classmates(drug):
    therapeutic = THERAPEUTIC_CLASS.get(drug.lower())

    if not therapeutic:
        return []

    return sorted(name for name, value in THERAPEUTIC_CLASS.items()
                  if value == therapeutic and name != drug.lower())

def guideline_text(value):
    text = (value or "").strip()

    if not text or text.lower().rstrip(".") == "no recommendation":
        return None

    return text

def placement(entry):
    """What positions an entry in the list.

    For a scored drug this is its total. An abstention has no classification
    term — the zero in its ledger stands in for undefined — so only the terms
    that are defined place it. The two are not the same quantity, which is why
    an abstention's position is a placement among the others and not a rank
    against them. Sorting on "total" alone happens to give the same order while
    that placeholder is zero, and would quietly stop doing so if it ever
    were not.
    """
    assessment = entry["assessment"]

    if assessment["unknown"]:
        return sum(t["value"] for t in assessment["terms"]
                   if t["name"] != "classification")

    return assessment["total"]

def build_plan(connection, report, medications):
    phenotypes = {g["gene"]: g["phenotype"] for g in report.get("genes", [])
                  if g.get("phenotype")}
    conversion = phenoconvert(phenotypes, medications)

    current = []
    taken = {m.lower() for m in medications}

    for row in report.get("drugs", []):
        name = (row.get("drug") or "").lower()

        if name not in taken:
            continue

        genes = row.get("genes") or []
        assessment = score_drug(connection, name, row.get("classification"), genes, conversion)

        alternatives = []

        if assessment["total"] >= WEIGHTS["classification"] or assessment["unknown"]:
            pool = [d for d in classmates(name) if d not in taken]
            alternatives = neighbours(connection, name, pool) if pool else []

        current.append({
            "drug": name,
            "classification": row.get("classification"),
            "population": (row.get("population") or "").strip(),
            "guideline_url": row.get("guideline_url"),
            "recommendation": guideline_text(row.get("recommendation")),
            "implications": guideline_text(row.get("implications")),
            "assessment": assessment,
            "alternatives": alternatives
        })

    unmatched = sorted(taken - {entry["drug"] for entry in current})

    return {
        "phenoconversion": conversion,
        "current": sorted(current, key=lambda e: -placement(e)),
        "not_covered": unmatched,
        "weights": dict(WEIGHTS),
        "disclaimer": (
            "Derived from CPIC and ClinPGx by a weighted model defined in "
            "pgx/plan.py. A higher total means more reason for caution, not a "
            "better drug. Not a guideline recommendation. Educational use only."
        )
    }
