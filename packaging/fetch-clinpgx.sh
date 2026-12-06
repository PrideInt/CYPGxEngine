#!/usr/bin/env bash
#
# Fetch the ClinPGx (formerly PharmGKB) clinical annotations into data/clinpgx/.
#
# ClinPGx is PharmGKB, CPIC and PharmCAT merged into one resource; pharmgkb.org
# now redirects to clinpgx.org. No account and no API key are needed.
#
#   bash packaging/fetch-clinpgx.sh            # fetch if not already present
#   bash packaging/fetch-clinpgx.sh --force    # re-fetch over what is there
#
# The data is NOT committed, deliberately. ClinPGx is CC BY-SA 4.0 and this
# repository is MIT: redistributing the files would drag ShareAlike onto them.
# Same pattern as the knowledge base — generated at build time, never stored.
# Attribution still applies to anything derived from it; see the README.

set -euo pipefail

# ---------------------------------------------------------------- locations --
script_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
repo_root="$(cd "${script_dir}/.." && pwd)"
dest="${repo_root}/data/clinpgx"

cd "${repo_root}"

force=0
if [ "${1:-}" = "--force" ]; then
  force=1
fi

# ------------------------------------------------------------- interpreters --
# Git Bash on Windows ships curl but NOT unzip, so Python does the extracting.
python_bin=""
for candidate in "${PYTHON:-}" python3 python; do
  [ -n "${candidate}" ] || continue
  if command -v "${candidate}" >/dev/null 2>&1; then
    python_bin="${candidate}"
    break
  fi
done

if [ -z "${python_bin}" ]; then
  echo "No Python found. Set PYTHON=/path/to/python and re-run." >&2
  exit 1
fi

if ! command -v curl >/dev/null 2>&1; then
  echo "curl not found. Install it, or download the zip by hand into ${dest}." >&2
  exit 1
fi

mkdir -p "${dest}"

# ------------------------------------------------------------------- fetch --
# One entry per dataset: "name|filename|required".
# clinicalAnnotations is what the plan feature reads. drugLabels is a bonus:
# regulator-annotated PGx labels, useful for adverse-effect context. If the
# bonus 404s the script carries on, because only the first one is load-bearing.
datasets=(
  "clinicalAnnotations|clinicalAnnotations.zip|required"
  "drugLabels|drugLabels.zip|optional"
)

hosts=(
  "https://api.pharmgkb.org/v1/download/file/data"
  "https://api.clinpgx.org/v1/download/file/data"
)

fetch_one() {
  local filename="$1" required="$2" target="${dest}/$1" host url

  if [ -s "${target}" ] && [ "${force}" -eq 0 ]; then
    echo "  have    ${filename} (use --force to re-fetch)"
    return 0
  fi

  for host in "${hosts[@]}"; do
    url="${host}/${filename}"
    if curl -fsSL --max-time 300 -o "${target}.part" "${url}" 2>/dev/null; then
      # A redirect to an error page still exits 0 on some setups, so check that
      # what landed is really a zip (PK magic bytes) before trusting it.
      if [ "$(head -c 2 "${target}.part" 2>/dev/null || true)" = "PK" ]; then
        mv -f "${target}.part" "${target}"
        echo "  fetched ${filename}  ($(wc -c < "${target}" | tr -d ' ') bytes)  from ${host}"
        return 0
      fi
      echo "  warn    ${host} returned something that is not a zip"
    fi
    rm -f "${target}.part"
  done

  if [ "${required}" = "required" ]; then
    echo "Could not fetch ${filename} from any known host." >&2
    exit 1
  fi
  echo "  skip    ${filename} (optional, not available)"
  return 0
}

echo "Fetching ClinPGx data into data/clinpgx/"
for entry in "${datasets[@]}"; do
  IFS='|' read -r _name filename required <<< "${entry}"
  fetch_one "${filename}" "${required}"
done

# ----------------------------------------------------------------- extract --
echo
echo "Extracting"
"${python_bin}" - "${dest}" <<'PY'
import os
import sys
import zipfile

dest = sys.argv[1]

for name in sorted(os.listdir(dest)):
    if not name.endswith(".zip"):
        continue
    path = os.path.join(dest, name)
    with zipfile.ZipFile(path) as archive:
        members = [m for m in archive.namelist() if not m.endswith("/")]
        for member in members:
            # Flatten: the archives nest files under a folder, and the rest of
            # the pipeline wants them straight under data/clinpgx/.
            leaf = os.path.basename(member)
            if not leaf:
                continue
            with archive.open(member) as source:
                with open(os.path.join(dest, leaf), "wb") as handle:
                    handle.write(source.read())
    print(f"  {name}: {len(members)} file(s)")
PY

# ------------------------------------------------------------------ report --
# Print the headers and the counts that decide whether this is usable, so a
# failed assumption shows up now rather than in the middle of writing the join.
echo
"${python_bin}" - "${dest}" <<'PY'
import csv
import io
import os
import sys

dest = sys.argv[1]
GENES = ("CYP2D6", "CYP2C19", "CYP2B6")


def rows(path):
    with io.open(path, encoding="utf-8-sig", newline="") as handle:
        return list(csv.DictReader(handle, delimiter="\t"))


print("Files")
for name in sorted(os.listdir(dest)):
    if name.endswith(".tsv"):
        size = os.path.getsize(os.path.join(dest, name))
        print(f"  {name:36} {size:>10,} bytes")

main = os.path.join(dest, "clinical_annotations.tsv")

if not os.path.exists(main):
    print("\nNo clinical_annotations.tsv — check the file names above.")
    raise SystemExit(0)

data = rows(main)
print(f"\nColumns in clinical_annotations.tsv ({len(data):,} rows)")
for column in (data[0].keys() if data else []):
    print(f"  {column}")


def pick(*candidates):
    """Column names have changed across releases; find one that exists."""
    if not data:
        return None
    for candidate in candidates:
        for column in data[0]:
            if column.strip().lower() == candidate.lower():
                return column
    return None


variant = pick("Variant/Haplotypes", "Variant", "Haplotypes")
gene = pick("Gene")
phenotype = pick("Phenotype Category", "Phenotype(s)")
level = pick("Level of Evidence", "Level")

print("\nUsable subset")
if not variant or not gene:
    print("  Could not find the variant/gene columns — read the list above.")
    raise SystemExit(0)

# A star-allele annotation is keyed on a haplotype rather than an rs number,
# so it joins straight onto a diplotype with no variant-to-allele mapping.
haplotype = [r for r in data if "rs" not in (r[variant] or "").lower()]
mine = [r for r in haplotype if any(g in (r[gene] or "") for g in GENES)]

print(f"  total annotations        {len(data):>6,}")
print(f"  keyed on a haplotype     {len(haplotype):>6,}")
print(f"  ...in CYP2D6/2C19/2B6    {len(mine):>6,}")

if phenotype:
    print(f"\nPhenotype categories, your three genes ({phenotype})")
    counts = {}
    for row in mine:
        for part in (row[phenotype] or "unspecified").split(";"):
            part = part.strip() or "unspecified"
            counts[part] = counts.get(part, 0) + 1
    for key, value in sorted(counts.items(), key=lambda kv: -kv[1]):
        print(f"  {value:>5}  {key}")
    if not any("toxic" in k.lower() for k in counts):
        print("\n  NOTE: no Toxicity rows for these genes. Score on Level of")
        print("  Evidence plus the CPIC classification instead, and say so.")

if level:
    print(f"\nEvidence levels, your three genes ({level})")
    counts = {}
    for row in mine:
        key = (row[level] or "unspecified").strip() or "unspecified"
        counts[key] = counts.get(key, 0) + 1
    for key, value in sorted(counts.items()):
        print(f"  {value:>5}  {key}")
PY

# --------------------------------------------------------------- git safety --
echo
if git -C "${repo_root}" rev-parse --git-dir >/dev/null 2>&1; then
  if git -C "${repo_root}" check-ignore -q data/clinpgx 2>/dev/null; then
    echo "git: data/clinpgx is ignored — good, the CC BY-SA files stay out."
  else
    echo "git: WARNING — data/clinpgx is NOT ignored."
    echo "     Add 'data/clinpgx/' to .gitignore before committing: ClinPGx is"
    echo "     CC BY-SA 4.0 and this repository is MIT."
  fi
fi

echo
echo "Done. Source: ClinPGx (PharmGKB/CPIC/PharmCAT), CC BY-SA 4.0."
echo "Attribute it in the README for anything derived from these files."
