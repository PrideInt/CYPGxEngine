import sqlite3
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from pgx.plan import (
    LADDER,
    WEIGHTS,
    build_plan,
    classmates,
    feature_vector,
    nearest_by_hand,
    neighbours,
    placement,
    phenoconvert,
    score_drug,
    step_down
)
from pgx.query.clinpgx import SCHEMA as CLINPGX_SCHEMA
from pgx.query.cpic import SCHEMA

NORMAL = "Normal Metabolizer"
INTERMEDIATE = "Intermediate Metabolizer"
POOR = "Poor Metabolizer"
ULTRARAPID = "Ultrarapid Metabolizer"

PAIRS = [
    ("CYP2D6", "D1", "amitriptyline", "A"),
    ("CYP2C19", "D1", "amitriptyline", "A"),
    ("CYP2D6", "D2", "nortriptyline", "A"),
    ("CYP2D6", "D3", "desipramine", "B"),
    ("CYP2D6", "D4", "paroxetine", "A"),
    ("CYP2C19", "D5", "citalopram", "A")
]

# amitriptyline carries a strong toxicity annotation, nortriptyline a weak
# efficacy one, so the two are distinguishable in both score and feature space
ANNOTATIONS = [
    ("A1", "CYP2D6", "CYP2D6*4", 1, "1A", 10.0, "Toxicity"),
    ("A2", "CYP2D6", "CYP2D6*5", 1, "3", 2.0, "Efficacy")
]

ANNOTATION_DRUGS = [("A1", "amitriptyline"), ("A2", "nortriptyline")]

def toy_connection(with_clinpgx=True):
    connection = sqlite3.connect(":memory:")
    connection.executescript(SCHEMA)

    for gene, drug_id, drug_name, level in PAIRS:
        connection.execute("INSERT INTO pair VALUES (?,?,?,?)",
                           (gene, drug_id, drug_name, level))

    if with_clinpgx:
        connection.executescript(CLINPGX_SCHEMA)

        for row in ANNOTATIONS:
            connection.execute(
                "INSERT INTO clinpgx_annotation VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                row + (None, None, None, "http://example.test", None)
            )

        connection.executemany(
            "INSERT INTO clinpgx_annotation_drug VALUES (?,?)", ANNOTATION_DRUGS)

    connection.commit()
    return connection

def report_for(**phenotypes):
    return {
        "genes": [{"gene": gene, "phenotype": phenotype}
                  for gene, phenotype in phenotypes.items()],
        "drugs": []
    }

class PlanTestCase(unittest.TestCase):

    def setUp(self):
        self.connection = toy_connection()

    def tearDown(self):
        self.connection.close()

class TestStepDown(unittest.TestCase):

    def test_moves_one_rung(self):
        self.assertEqual(step_down("CYP2D6", NORMAL, 1), INTERMEDIATE)

    def test_cannot_fall_off_the_bottom(self):
        self.assertEqual(step_down("CYP2D6", POOR, 3), POOR)

    def test_unknown_gene_is_unchanged(self):
        self.assertEqual(step_down("NOTAGENE", NORMAL, 1), NORMAL)

    def test_unknown_phenotype_is_unchanged(self):
        self.assertEqual(step_down("CYP2D6", "Indeterminate", 1), "Indeterminate")

class TestPhenoconversion(unittest.TestCase):

    def test_no_interacting_drug_leaves_the_phenotype_alone(self):
        converted = phenoconvert({"CYP2D6": NORMAL}, ["aspirin"])

        self.assertEqual(converted["CYP2D6"]["effective"], NORMAL)
        self.assertFalse(converted["CYP2D6"]["converted"])

    def test_strong_inhibitor_drops_to_the_bottom(self):
        converted = phenoconvert({"CYP2D6": NORMAL}, ["paroxetine"])

        self.assertEqual(converted["CYP2D6"]["effective"], POOR)
        self.assertTrue(converted["CYP2D6"]["converted"])
        self.assertEqual(converted["CYP2D6"]["caused_by"], ["paroxetine"])

    def test_moderate_inhibitor_drops_one_rung(self):
        converted = phenoconvert({"CYP2D6": ULTRARAPID}, ["duloxetine"])

        self.assertEqual(converted["CYP2D6"]["effective"], NORMAL)

    def test_strong_beats_moderate_when_both_present(self):
        converted = phenoconvert({"CYP2D6": NORMAL}, ["duloxetine", "paroxetine"])

        self.assertEqual(converted["CYP2D6"]["strength"], "strong")
        self.assertEqual(converted["CYP2D6"]["effective"], POOR)

    def test_a_poor_metabolizer_cannot_be_converted_further(self):
        converted = phenoconvert({"CYP2D6": POOR}, ["paroxetine"])

        self.assertEqual(converted["CYP2D6"]["effective"], POOR)
        self.assertFalse(converted["CYP2D6"]["converted"])

    def test_drug_names_are_matched_case_and_space_insensitively(self):
        converted = phenoconvert({"CYP2D6": NORMAL}, ["  ParOxetine "])

        self.assertEqual(converted["CYP2D6"]["effective"], POOR)

    def test_an_inhibitor_of_another_gene_does_not_convert_this_one(self):
        # omeprazole inhibits CYP2C19, not CYP2D6
        converted = phenoconvert({"CYP2D6": NORMAL}, ["omeprazole"])

        self.assertFalse(converted["CYP2D6"]["converted"])

    def test_each_gene_is_converted_independently(self):
        converted = phenoconvert(
            {"CYP2D6": NORMAL, "CYP2C19": NORMAL}, ["omeprazole"])

        self.assertFalse(converted["CYP2D6"]["converted"])
        self.assertTrue(converted["CYP2C19"]["converted"])
        self.assertEqual(converted["CYP2C19"]["effective"], INTERMEDIATE)

    def test_the_observed_phenotype_is_always_kept(self):
        converted = phenoconvert({"CYP2D6": NORMAL}, ["paroxetine"])

        self.assertEqual(converted["CYP2D6"]["observed"], NORMAL)

class TestScoring(PlanTestCase):

    def plain(self):
        return phenoconvert({"CYP2D6": NORMAL}, [])

    def test_terms_sum_to_the_total(self):
        assessment = score_drug(
            self.connection, "amitriptyline", "Strong", ["CYP2D6"], self.plain())
        total = sum(entry["value"] for entry in assessment["terms"])

        self.assertAlmostEqual(assessment["total"], round(total, 3), places=9)

    def test_every_term_is_present_even_at_zero(self):
        assessment = score_drug(
            self.connection, "amitriptyline", "Strong", ["CYP2D6"], self.plain())
        names = [entry["name"] for entry in assessment["terms"]]

        self.assertEqual(
            names, ["classification", "evidence", "toxicity", "phenoconversion"])

    def test_an_abstention_contributes_nothing_and_is_flagged(self):
        assessment = score_drug(self.connection, "amitriptyline",
                                "No Recommendation", ["CYP2D6"], self.plain())
        classification = assessment["terms"][0]

        self.assertTrue(assessment["unknown"])
        self.assertEqual(classification["value"], 0.0)

    def test_an_abstention_never_reads_as_a_low_risk_result(self):
        # The flag is the point: a zero classification term must not be
        # mistaken for a drug the guideline cleared
        abstained = score_drug(self.connection, "amitriptyline",
                               "No Recommendation", ["CYP2D6"], self.plain())
        optional = score_drug(self.connection, "amitriptyline",
                              "Optional", ["CYP2D6"], self.plain())

        self.assertTrue(abstained["unknown"])
        self.assertFalse(optional["unknown"])

    def test_a_stronger_classification_scores_higher(self):
        strong = score_drug(self.connection, "amitriptyline", "Strong",
                            ["CYP2D6"], self.plain())
        optional = score_drug(self.connection, "amitriptyline", "Optional",
                              ["CYP2D6"], self.plain())

        self.assertGreater(strong["total"], optional["total"])

    def test_phenoconversion_adds_its_weight_once(self):
        without = score_drug(self.connection, "amitriptyline", "Strong",
                             ["CYP2D6"], self.plain())
        converted = phenoconvert({"CYP2D6": NORMAL}, ["paroxetine"])
        with_conversion = score_drug(self.connection, "amitriptyline", "Strong",
                                     ["CYP2D6"], converted)

        self.assertAlmostEqual(with_conversion["total"] - without["total"],
                               WEIGHTS["phenoconversion"], places=9)

    def test_a_toxicity_annotation_raises_the_score(self):
        annotated = score_drug(self.connection, "amitriptyline", "Optional",
                               ["CYP2D6"], self.plain())
        bare = score_drug(self.connection, "desipramine", "Optional",
                          ["CYP2D6"], self.plain())

        self.assertGreater(annotated["total"], bare["total"])

class TestDegradation(unittest.TestCase):

    def setUp(self):
        self.connection = toy_connection(with_clinpgx=False)

    def tearDown(self):
        self.connection.close()

    def test_a_missing_clinpgx_table_does_not_raise(self):
        assessment = score_drug(self.connection, "amitriptyline", "Strong",
                                ["CYP2D6"], phenoconvert({"CYP2D6": NORMAL}, []))

        self.assertIsInstance(assessment["total"], float)

    def test_absent_data_is_not_reported_as_an_absence_of_toxicity(self):
        # "0 annotations" would be a finding; "not loaded" is the truth
        assessment = score_drug(self.connection, "amitriptyline", "Strong",
                                ["CYP2D6"], phenoconvert({"CYP2D6": NORMAL}, []))
        note = [e["note"] for e in assessment["terms"] if e["name"] == "toxicity"][0]

        self.assertIn("not loaded", note)
        self.assertNotIn("0 ClinPGx", note)

    def test_the_feature_vector_still_builds(self):
        self.assertEqual(len(feature_vector(self.connection, "amitriptyline")), 6)

class TestAlternatives(PlanTestCase):

    def test_classmates_stay_inside_the_therapeutic_class(self):
        for name in classmates("amitriptyline"):
            self.assertIn(name, classmates("nortriptyline") + ["nortriptyline"])

    def test_a_drug_is_never_its_own_classmate(self):
        self.assertNotIn("amitriptyline", classmates("amitriptyline"))

    def test_an_unclassified_drug_has_no_alternatives(self):
        self.assertEqual(classmates("notadrug"), [])

    def test_neighbours_never_returns_the_query_drug(self):
        found = neighbours(self.connection, "amitriptyline",
                           classmates("amitriptyline"))

        self.assertNotIn("amitriptyline", found)

    def test_neighbours_respects_k(self):
        found = neighbours(self.connection, "amitriptyline",
                           classmates("amitriptyline"), k=2)

        self.assertEqual(len(found), 2)

    def test_an_empty_pool_gives_no_neighbours(self):
        self.assertEqual(neighbours(self.connection, "amitriptyline", []), [])

class TestBackends(PlanTestCase):

    def test_the_fallback_is_deterministic(self):
        pool = classmates("amitriptyline")
        first = neighbours(self.connection, "amitriptyline", pool, backend="hand")
        second = neighbours(self.connection, "amitriptyline", pool, backend="hand")

        self.assertEqual(first, second)

    def test_sklearn_and_the_fallback_agree(self):
        # They only agree because distances are rounded and ties broken by
        # name; without both, kneighbors orders ties arbitrarily
        try:
            import sklearn  # noqa: F401
        except ImportError:
            self.skipTest("scikit-learn is not installed")

        for drug in ("amitriptyline", "nortriptyline", "desipramine", "paroxetine"):
            pool = classmates(drug)

            if not pool:
                continue

            self.assertEqual(
                neighbours(self.connection, drug, pool, backend="sklearn"),
                neighbours(self.connection, drug, pool, backend="hand"),
                drug
            )

    def test_ties_are_broken_by_name(self):
        names = ["zeta", "alpha", "mu"]
        vectors = [[1.0], [1.0], [1.0]]

        self.assertEqual(nearest_by_hand([0.0], vectors, names, 3),
                         ["alpha", "mu", "zeta"])

class TestBuildPlan(PlanTestCase):

    def plan(self, medications, drugs=None):
        report = report_for(CYP2D6=NORMAL, CYP2C19=NORMAL)
        report["drugs"] = drugs or [
            {"drug": "amitriptyline", "genes": ["CYP2D6"],
             "classification": "Strong", "population": "general",
             "recommendation": "Consider a 25% reduction of recommended starting dose.",
             "implications": "Higher plasma concentrations of active drug"},
            {"drug": "citalopram", "genes": ["CYP2C19"],
             "classification": "Optional", "population": "general",
             "recommendation": "Initiate therapy with recommended starting dose.",
             "implications": "Normal metabolism"}
        ]
        return build_plan(self.connection, report, medications)

    def test_a_blocked_inhibitor_is_reported_not_hidden(self):
        # omeprazole inhibits CYP2C19 and is in the list, but the patient is
        # already a poor metabolizer, so the phenotype cannot step down. The
        # term is correctly zero; the note must not claim there was no inhibitor
        report = report_for(CYP2C19=POOR)
        report["drugs"] = [
            {"drug": "omeprazole", "genes": ["CYP2C19"],
             "classification": "Moderate", "population": "general",
             "recommendation": "Initiate standard starting daily dose.",
             "implications": "Increased plasma concentration of PPI"}
        ]
        plan = build_plan(self.connection, report, ["omeprazole"])
        note = [t for t in plan["current"][0]["assessment"]["terms"]
                if t["name"] == "phenoconversion"][0]

        self.assertEqual(note["value"], 0.0)
        self.assertIn("omeprazole inhibits CYP2C19", note["note"])
        self.assertNotIn("no interacting drug", note["note"])

    def test_no_inhibitor_still_says_so_plainly(self):
        report = report_for(CYP2D6=NORMAL)
        report["drugs"] = [
            {"drug": "amitriptyline", "genes": ["CYP2D6"],
             "classification": "Strong", "population": "general",
             "recommendation": "Use at standard dose.", "implications": "Normal"}
        ]
        plan = build_plan(self.connection, report, ["amitriptyline"])
        note = [t for t in plan["current"][0]["assessment"]["terms"]
                if t["name"] == "phenoconversion"][0]

        self.assertEqual(note["note"], "no interacting drug in the list")

    def test_an_abstention_is_placed_by_its_defined_terms_only(self):
        # The classification zero of an abstention is a placeholder, so it must
        # not be what positions the entry
        entry = {"assessment": {"unknown": True, "total": 99.0, "terms": [
            {"name": "classification", "value": 99.0, "note": "placeholder"},
            {"name": "evidence", "value": 0.6, "note": ""},
            {"name": "toxicity", "value": 2.0, "note": ""},
            {"name": "phenoconversion", "value": 2.5, "note": ""}
        ]}}

        self.assertAlmostEqual(placement(entry), 5.1)

    def test_a_scored_entry_is_placed_by_its_total(self):
        entry = {"assessment": {"unknown": False, "total": 6.4, "terms": []}}

        self.assertAlmostEqual(placement(entry), 6.4)

    def test_cpic_text_is_carried_onto_the_entry(self):
        entry = self.plan(["amitriptyline"])["current"][0]

        self.assertEqual(entry["recommendation"],
                         "Consider a 25% reduction of recommended starting dose.")
        self.assertEqual(entry["implications"],
                         "Higher plasma concentrations of active drug")

    def test_cpic_placeholder_is_not_passed_off_as_advice(self):
        # CPIC writes the literal string "No recommendation" in rows it declines
        # to advise on, which reads as guidance on a card
        plan = self.plan(["amitriptyline"], drugs=[
            {"drug": "amitriptyline", "genes": ["CYP2D6"],
             "classification": "No Recommendation", "population": "general",
             "recommendation": "No recommendation",
             "implications": "Reduced metabolism of tertiary amines"}
        ])
        entry = plan["current"][0]

        self.assertIsNone(entry["recommendation"])
        self.assertEqual(entry["implications"], "Reduced metabolism of tertiary amines")
        self.assertTrue(entry["assessment"]["unknown"])

    def test_missing_cpic_text_is_none_not_empty(self):
        plan = self.plan(["amitriptyline"], drugs=[
            {"drug": "amitriptyline", "genes": ["CYP2D6"],
             "classification": "Strong", "population": "general",
             "recommendation": "   ", "implications": None}
        ])
        entry = plan["current"][0]

        self.assertIsNone(entry["recommendation"])
        self.assertIsNone(entry["implications"])

    def test_disclaimer_states_which_way_the_total_runs(self):
        self.assertIn("more reason for caution",
                      self.plan(["amitriptyline"])["disclaimer"])

    def test_only_drugs_the_patient_takes_are_assessed(self):
        plan = self.plan(["amitriptyline"])

        self.assertEqual([e["drug"] for e in plan["current"]], ["amitriptyline"])

    def test_entries_are_ordered_by_score(self):
        plan = self.plan(["amitriptyline", "citalopram"])
        totals = [e["assessment"]["total"] for e in plan["current"]]

        self.assertEqual(totals, sorted(totals, reverse=True))

    def test_a_medication_the_kb_does_not_cover_is_reported_not_dropped(self):
        plan = self.plan(["amitriptyline", "warfarin"])

        self.assertEqual(plan["not_covered"], ["warfarin"])

    def test_the_weights_travel_with_the_plan(self):
        self.assertEqual(self.plan(["amitriptyline"])["weights"], dict(WEIGHTS))

    def test_the_plan_says_it_is_derived(self):
        self.assertIn("Not a guideline", self.plan(["amitriptyline"])["disclaimer"])

    def test_phenoconversion_is_reported_for_every_typed_gene(self):
        plan = self.plan(["amitriptyline", "paroxetine"])

        self.assertEqual(set(plan["phenoconversion"]), {"CYP2D6", "CYP2C19"})
        self.assertTrue(plan["phenoconversion"]["CYP2D6"]["converted"])

    def test_an_empty_medication_list_assesses_nothing(self):
        plan = self.plan([])

        self.assertEqual(plan["current"], [])
        self.assertEqual(plan["not_covered"], [])

if __name__ == "__main__":
    unittest.main()
