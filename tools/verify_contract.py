"""Check the running service against the contract the Java client expects.

The unit tests cover the engine's logic, but the client talks to it over HTTP
and reads the JSON with Jackson. That seam has its own failure modes, and both
of the ones already seen were invisible to the test suite: the JDK HTTP client
negotiating HTTP/2 against an HTTP/1.1-only server and losing the request body,
and a `null` sent for a field whose default only covers an *absent* key. Both
presented as 422 with a healthy engine and passing tests.

So this starts the service the way the client does, sends the same bodies the
client sends, and asserts that every field named in PgxReport.java is present
with the JSON name Jackson will look for. A field renamed or dropped in
pgx/models.py fails here rather than silently deserialising to null.

    python tools/verify_contract.py --db data/cypgx.db

Exits non-zero on the first category that fails. Nothing is written.
"""

import argparse
import io
import json
import os
import re
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request

# Field names exactly as PgxReport.java asks Jackson for them. Keep the two
# files in step: this list is the contract, not a description of it.
REPORT_FIELDS = {
    "engine_version", "schema_version", "sources", "genes", "drugs",
    "warnings", "disclaimer"
}
SOURCES_FIELDS = {"cpic_db", "pharmvar", "retrieved_at"}
GENE_FIELDS = {
    "gene", "diplotype", "phenotype", "activity_score", "ehr_priority",
    "consultation_text", "allele_functions", "lookup_key"
}
DRUG_FIELDS = {
    "drug", "genes", "classification", "recommendation", "implications",
    "comments", "population", "source", "cpic_level", "guideline_url"
}
DRUG_SUMMARY_FIELDS = {
    "drug", "genes", "cpic_level", "recommendation_count", "answerable"
}
DIPLOTYPE_SEARCH_FIELDS = {"gene", "query", "total", "limit", "diplotypes"}
DIPLOTYPE_OPTION_FIELDS = {
    "diplotype", "phenotype", "activity_score", "ehr_priority"
}

# PgxReport.SUPPORTED_SCHEMA. The client refuses to render anything else.
def supported_schema():
    """Read the constant out of PgxReport.java rather than restating it here.

    Hardcoding it meant the client could be bumped to a version the engine does
    not speak and this tool would still pass, which is the one failure it most
    needs to catch.
    """
    source = os.path.join("client", "src", "main", "java", "pgx", "client",
                          "PgxReport.java")

    try:
        with io.open(source, encoding="utf-8") as handle:
            found = re.search(r'SUPPORTED_SCHEMA\s*=\s*"([^"]+)"', handle.read())
    except OSError:
        return "1.1", "fallback: PgxReport.java not readable"

    if not found:
        return "1.1", "fallback: constant not found in PgxReport.java"

    return found.group(1), "read from PgxReport.java"

SUPPORTED_SCHEMA, SCHEMA_SOURCE = supported_schema()

# The same hole existed for the plan: the client can refuse a payload the engine
# is happily serving, so read its constant too rather than restating it
def supported_plan_schema():
    source = os.path.join("client", "src", "main", "java", "pgx", "client",
                          "PgxPlan.java")

    try:
        with io.open(source, encoding="utf-8") as handle:
            found = re.search(r'SUPPORTED_SCHEMA\s*=\s*"([^"]+)"', handle.read())
    except OSError:
        return "1.1", "fallback: PgxPlan.java not readable"

    if not found:
        return "1.1", "fallback: constant not found in PgxPlan.java"

    return found.group(1), "read from PgxPlan.java"

SUPPORTED_PLAN_SCHEMA, PLAN_SCHEMA_SOURCE = supported_plan_schema()

# /plan is a separate shape with its own version: the report contract itself
# is unchanged, which is why SUPPORTED_SCHEMA stays at 1.1
PLAN_FIELDS = {"plan_schema", "report", "plan"}
PLAN_ENTRY_FIELDS = {
    "drug", "classification", "population", "guideline_url",
    "recommendation", "implications", "assessment", "alternatives"
}
PLAN_BODY_FIELDS = {
    "phenoconversion", "current", "not_covered", "weights", "disclaimer"
}

results = []

def check(name, condition, detail=""):
    results.append((name, bool(condition), detail))
    mark = "PASS" if condition else "FAIL"

    print(f"  [{mark}] {name}" + (f"  --  {detail}" if detail else ""))

    return bool(condition)

def missing(expected, got, label):
    absent = sorted(expected - set(got))

    return check(
        f"{label}: every field the client reads is present",
        not absent,
        f"missing {absent}" if absent else f"{len(expected)} fields"
    )

def free_port():
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    sock.close()

    return port

def get(base, path):
    request = urllib.request.Request(base + path, method="GET")

    with urllib.request.urlopen(request, timeout=20) as response:
        return response.status, json.load(response)

def post(base, path, body, content_type="application/json"):
    # Send a body the way the client does: raw bytes, explicit content type
    request = urllib.request.Request(
        base + path,
        data=json.dumps(body).encode("utf-8"),
        headers={"Content-Type": content_type},
        method="POST"
    )
    try:
        with urllib.request.urlopen(request, timeout=60) as response:
            return response.status, json.load(response)
    except urllib.error.HTTPError as error:
        return error.code, error.read().decode("utf-8", "replace")

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", default="data/cypgx.db")
    parser.add_argument("--host", default="127.0.0.1")
    arguments = parser.parse_args()

    port = free_port()
    base = f"http://{arguments.host}:{port}"

    print(f"Starting the engine on {base} with {arguments.db}")
    print(f"Client schema {SUPPORTED_SCHEMA} ({SCHEMA_SOURCE})")
    print(f"Client plan schema {SUPPORTED_PLAN_SCHEMA} ({PLAN_SCHEMA_SOURCE})\n")
    engine = subprocess.Popen(
        [sys.executable, "-m", "pgx.service",
         "--host", arguments.host, "--port", str(port), "--db", arguments.db],
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True
    )

    try:
        print("Startup")
        health = None

        for _ in range(60):
            if engine.poll() is not None:
                print("  [FAIL] engine exited before answering /health")
                print("\n--- engine output ---")
                print(engine.stdout.read()[:4000])
                return 1
            try:
                status, health = get(base, "/health")
                break
            except Exception:
                time.sleep(0.5)

        if health is None:
            check("engine answers /health within 30s", False)
            return 1

        check("engine answers /health", status == 200, f"HTTP {status}")
        check("health reports ok", health.get("status") == "ok",
              str(health.get("status")))
        check("knowledge base is loaded",
              (health.get("diplotypes_loaded") or 0) > 0,
              f"{health.get('diplotypes_loaded')} diplotypes")
        missing(SOURCES_FIELDS, health.get("sources", {}), "health.sources")

        # The two bugs that actually happened, as explicit cases.
        print("\nRequest encoding (the 422 class of bug)")
        status, report = post(base, "/report", {"diplotypes": {"CYP2C19": "*2/*2"}})

        if not check("body with specific_only ABSENT is accepted",
                     status == 200,
                     f"HTTP {status}" + ("" if status == 200 else f" {report}")):
            return 1

        status, _ = post(base, "/report",
                         {"diplotypes": {"CYP2C19": "*2/*2"},
                          "drugs": None, "specific_only": None})
        check("body with explicit nulls is rejected, not silently wrong",
              status == 422,
              f"HTTP {status} (422 expected: the client must omit nulls, "
              "which @JsonInclude(NON_NULL) does)")

        status, _ = post(base, "/report", {"diplotypes": {}})
        check("empty diplotypes is refused", status == 400, f"HTTP {status}")

        print("\nReport contract")
        check(f"schema_version is {SUPPORTED_SCHEMA}",
              report.get("schema_version") == SUPPORTED_SCHEMA,
              str(report.get("schema_version")))
        missing(REPORT_FIELDS, report, "report")
        missing(SOURCES_FIELDS, report.get("sources", {}), "report.sources")

        if report.get("genes"):
            missing(GENE_FIELDS, report["genes"][0], "report.genes[]")

        status, full = post(base, "/report",
                            {"diplotypes": {"CYP2C19": "*2/*2",
                                            "CYP2D6": "*1/*1"}})
        check("multi-gene report returns drugs", bool(full.get("drugs")), f"{len(full.get('drugs', []))} rows")
        
        if full.get("drugs"):
            missing(DRUG_FIELDS, full["drugs"][0], "report.drugs[]")

        print("\nBehaviour the UI depends on")
        drugs = full.get("drugs", [])
        names = {}

        for drug in drugs:
            names.setdefault(drug.get("drug"), []).append(
                drug.get("population"))

        repeated = {k: v for k, v in names.items() if len(v) > 1}
        check("rows sharing a drug name are distinguishable by population",
              all(len(set(v)) == len(v) for v in repeated.values()),
              f"{repeated}" if repeated else "no repeated names in this report")

        status, venla = post(base, "/report",
                             {"diplotypes": {"CYP2D6": "*1/*1"},
                              "drugs": ["venlafaxine"]})
        check("a named drug resolves", status == 200 and bool(venla.get("drugs")),
              f"HTTP {status}")

        # The project's central claim, asserted rather than remarked on.
        # A genotype with no abstention proves nothing here,
        # so this deliberately picks one that must produce one
        status, abstain = post(base, "/report",
                               {"diplotypes": {"CYP2D6": "*1/*4"},
                                "drugs": ["venlafaxine"]})
        rows = abstain.get("drugs", []) if status == 200 else []
        classes = [d.get("classification") for d in rows]

        check("an abstention comes back as a result, not an empty report",
              status == 200 and classes == ["No Recommendation"],
              f"HTTP {status}, CYP2D6 *1/*4 + venlafaxine -> {classes}")
        check("it matches the string PgxReport.isAbstention() compares",
              any(d.get("classification") == "No Recommendation" for d in rows),
              "exactly 'No Recommendation'")
        check("the abstention carries the guideline's own text, not a blank",
              bool(rows and (rows[0].get("recommendation") or "").strip()),
              f"{len((rows[0].get('recommendation') or '') if rows else '')} chars")
        check("the phenotype behind the abstention resolved",
              (abstain.get("genes") or [{}])[0].get("phenotype")
              == "Intermediate Metabolizer",
              str((abstain.get("genes") or [{}])[0].get("phenotype")))

        status, unresolved = post(base, "/report",
                                  {"diplotypes": {"CYP2C19": "*999/*999"}})
        if status == 200:
            genes = unresolved.get("genes") or [{}]
            # All three must hold: an error on the gene, no phenotype, and a
            # warning on the report. Any one alone would let a half-failure
            # through, and GeneResult.resolved() reads the first two
            check("an unknown diplotype is marked, not passed off as a result",
                  genes[0].get("error") is not None
                  and genes[0].get("phenotype") is None
                  and bool(unresolved.get("warnings")),
                  f"error={genes[0].get('error')!r} "
                  f"phenotype={genes[0].get('phenotype')!r} "
                  f"warnings={unresolved.get('warnings')}")
        else:
            check("an unknown diplotype is refused outright", status in (400, 422),
                  f"HTTP {status}")

        print("\nThe plan endpoint")
        status, body = post(base, "/plan", {
            "diplotypes": {"CYP2C19": "*2/*2", "CYP2D6": "*1/*4"},
            "medications": ["amitriptyline", "paroxetine", "omeprazole"]
        })

        if check("POST /plan", status == 200, f"HTTP {status}"):
            missing(PLAN_FIELDS, body, "plan response")
            missing(PLAN_BODY_FIELDS, body.get("plan", {}), "plan")
            check(f"plan_schema is {SUPPORTED_PLAN_SCHEMA}",
                  body.get("plan_schema") == SUPPORTED_PLAN_SCHEMA,
                  f"engine says {body.get('plan_schema')}")
            check("the report inside it still honours the report contract",
                  (body.get("report") or {}).get("schema_version") == SUPPORTED_SCHEMA,
                  str((body.get("report") or {}).get("schema_version")))

            # A strong CYP2D6 inhibitor in the medication list must convert an
            # Intermediate metabolizer; this is the whole point of the feature
            conversion = (body.get("plan") or {}).get("phenoconversion", {})
            cyp2d6 = conversion.get("CYP2D6", {})
            check("a strong inhibitor in the list converts the phenotype",
                  cyp2d6.get("converted") is True
                  and cyp2d6.get("effective") == "Poor Metabolizer",
                  f"{cyp2d6.get('observed')} -> {cyp2d6.get('effective')} "
                  f"by {cyp2d6.get('caused_by')}")

            entries = (body.get("plan") or {}).get("current", [])
            check("every assessed drug carries its full ledger",
                  all(len(e.get("assessment", {}).get("terms", [])) == 4 for e in entries),
                  f"{len(entries)} entries")
            # The total is rounded to three places, so the tolerance has to
            # be looser than the rounding, not tighter
            check("the ledger sums to the score it reports",
                  all(abs(sum(t["value"] for t in e["assessment"]["terms"])
                          - e["assessment"]["total"]) < 1e-3 for e in entries),
                  "terms add up")
            check("the plan says it is derived, not a guideline",
                  "Not a guideline" in ((body.get("plan") or {}).get("disclaimer") or ""),
                  "disclaimer present")
            check("the plan states which way the total runs",
                  "more reason for caution"
                  in ((body.get("plan") or {}).get("disclaimer") or ""),
                  "direction stated")

            for entry in entries:
                missing(PLAN_ENTRY_FIELDS, entry, f"entry {entry.get('drug')}")

            # The cited text is the half of the card that can be checked against
            # a source. A plan that carries only the arithmetic is the failure
            # mode this project is an argument against
            quoted = [e for e in entries if e.get("recommendation")]
            check("at least one entry quotes CPIC rather than only scoring it",
                  bool(quoted),
                  f"{len(quoted)} of {len(entries)} entries carry guideline text")
            check("no entry passes off CPIC's non-answer as advice",
                  all((e.get("recommendation") or "").strip().lower().rstrip(".")
                      != "no recommendation" for e in entries),
                  "placeholder text normalised away")

        status, _ = post(base, "/plan", {"diplotypes": {}, "medications": []})
        check("/plan refuses an empty genotype", status == 400, f"HTTP {status}")

        print("\nThe endpoints the UI populates itself from")
        status, listing = get(base, "/drugs")
        check("GET /drugs", status == 200 and bool(listing.get("drugs")),
              f"HTTP {status}, {len(listing.get('drugs', []))} drugs")
        
        if listing.get("drugs"):
            missing(DRUG_SUMMARY_FIELDS, listing["drugs"][0], "drugs[]")

        status, genes_listing = get(base, "/genes")
        check("GET /genes", status == 200 and bool(genes_listing.get("genes")),
              f"HTTP {status}")

        status, search = get(base, "/genes/CYP2D6/diplotypes?limit=5")
        check("GET /genes/{gene}/diplotypes", status == 200, f"HTTP {status}")

        if status == 200:
            missing(DIPLOTYPE_SEARCH_FIELDS, search, "diplotype search")
            if search.get("diplotypes"):
                missing(DIPLOTYPE_OPTION_FIELDS, search["diplotypes"][0],
                        "diplotype search .diplotypes[]")
            page = search.get("diplotypes", [])
            check("the page honours limit and total exceeds it, so "
                  "DiplotypeSearch.truncated() is true",
                  len(page) == 5 and search.get("total", 0) > len(page),
                  f"total={search.get('total')} page={len(page)} limit=5")

        status, _ = get(base, "/genes")

        try:
            get(base, "/genes/NOTAGENE/diplotypes")
            check("an unknown gene is a 404", False, "no error raised")
        except urllib.error.HTTPError as error:
            check("an unknown gene is a 404", error.code == 404,
                  f"HTTP {error.code}")

        failed = [name for name, ok, _ in results if not ok]
        print(f"\n{len(results) - len(failed)}/{len(results)} checks passed")

        if failed:
            print("\nFailed:")

            for name in failed:
                print(f"  - {name}")
            return 1

        print("The service matches the contracts PgxReport.java and PgxPlan.java read.")
        return 0
    finally:
        engine.terminate()

        try:
            engine.wait(timeout=5)
        except Exception:
            engine.kill()

if __name__ == "__main__":
    sys.exit(main())
