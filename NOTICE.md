# Notices and attribution

CYPGxEngine bundles material under three different licences. This file states
which is which, for the repository and for the packaged distributions.

## This project's own code

MIT, see [LICENSE](LICENSE). Covers everything under `pgx/`, `client/src/`,
`tests/`, `tools/` and `packaging/`.

## Guideline and annotation data

**Not committed to this repository.** `data/cypgx.db` is generated at build
time by `pgx.query.cpic` and `pgx.query.clinpgx`, and it *is* copied into the
packaged distributions — so a downloaded release contains this material even
though a clone of the repository does not.

- **CPIC** — gene–drug recommendations, diplotype–phenotype tables, allele
  functions and allele frequencies, retrieved through the public REST API at
  `https://api.cpicpgx.org/v1`. Guideline text is reproduced verbatim and
  attributed, with a link to the source guideline, in every report that cites
  it. The CPIC release and the retrieval timestamp are stored in the database's
  `meta` table and surface in each report's provenance block.
- **ClinPGx** — clinical annotations and drug labels, from the ClinPGx bulk
  downloads, fetched by `packaging/fetch-clinpgx.sh`. Licensed
  **CC BY-SA 4.0** (https://creativecommons.org/licenses/by-sa/4.0/). Annotation
  text is reproduced verbatim and attributed. The licence is recorded in the
  database's `meta` table under `clinpgx_license`.
- **PharmVar** — allele definitions reach this project through CPIC's import of
  PharmVar rather than directly.
- **CDC GeT-RM** — reference diplotypes, used only to validate resolution. See
  https://www.cdc.gov/labquality/get-rm.html.

CC BY-SA 4.0 is a share-alike licence. Anyone redistributing the knowledge base,
or a work derived from it, carries the same attribution and share-alike
obligation. That obligation attaches to the ClinPGx-derived tables, not to this
project's source code, which remains MIT.

## Bundled typefaces

Cascadia Mono, under the SIL Open Font License 1.1. Full text and per-font
detail in [`client/src/main/resources/fonts/NOTICE.txt`](client/src/main/resources/fonts/NOTICE.txt)
and `OFL.txt` alongside it.

## Status

Educational prototype. Coursework for BMI 530 at Stony Brook University. Not a
product of, reviewed by, or endorsed by Stony Brook University or Stony Brook
Medicine. Not clinical decision support, and not validated for patient care.
