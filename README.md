# An Interpretable Pharmacogenomics Psychotropic Metabolizer Engine

</br>

<div align="center">
  <img src="client/src/main/resources/brand/logo.png" align="center" width="75%"/>
</div>

</br>
</br>

> BMI 530: Software Development in Biomedical Informatics

A pharmacogenomics prototype that maps a reported star-allele diplotype to a
metabolizer phenotype, then matches that phenotype to published gene–drug
recommendations. It covers **CYP2C19, CYP2D6 and CYP2B6**, and answers for
every drug CPIC covers for those genes — 2,159 recommendations over 18,678
diplotypes, built from CPIC v1.61.0. The written analysis focuses on various
psychotropics.

What it deliberately does **not** do is fold genes together into a composite
drug score the way a commercial combinatorial test does. Where several genes
bear on one drug, the combination is CPIC's own multi-gene lookup key, not an
arithmetic of ours. The engine reports the cited recommendation, names the
genes that decided it, links the guideline, and stops — including when the
guideline's answer is "no recommendation", which is reported as a result
rather than hidden as a blank.

There is one derived layer, and it is opt-in: supply a medication list and the
engine will review it (see [Medication review](#medication-review)). That
layer scores and orders drugs, which is exactly the thing this project is
sceptical of — so every term, weight and abstention in it is printed on the
card that carries the number, and the guideline text is quoted above it.

> [!IMPORTANT]
> *Educational prototype — not for clinical use or medical decisions.*

> [!NOTE]
> Coursework for BMI 530 at Stony Brook University. Not a product of,
> reviewed by, or endorsed by Stony Brook University or Stony Brook
> Medicine, and not affiliated with either beyond being written for that
> course. The mark in the application header and the banner above identify
> the course, not an endorsement.

---

## License

MIT — see [LICENSE](LICENSE).

MIT does **not** cover the data. `data/cypgx.db` is generated at build time and
is copied into the packaged distributions, so a release you download carries
material this licence does not govern — principally the ClinPGx clinical
annotations, which are **CC BY-SA 4.0** and share-alike. Bundled typefaces are
SIL OFL 1.1. Full detail in [NOTICE.md](NOTICE.md).

## Overview

### UI - Medication Review, Phenotypes

<img width="2559" height="1388" src="https://github.com/user-attachments/assets/e03bd26d-c0c7-4a55-a54f-a02a6b7974d2" />

<img width="2559" height="1388" src="https://github.com/user-attachments/assets/1be8138f-b471-4d64-8362-8e1bc78ce0b3" />

### UI - Individual Cards

<img width="2169" height="1092" src="https://github.com/user-attachments/assets/04c574e1-daa4-46fd-b982-12a8f0e42572" />

## Where to download

A packaged build needs nothing installed — no Java, no Python, and is located under [releases](https://github.com/PrideInt/CYPGxEngine/releases).

It starts its own engine on the loopback interface, picks a free port, and
stops the engine when the window closes. To build it, see
[Build Distributions](#build-distributions).

---

## Running from source

You could also run the engine application directly from source rather than using a packaged build.

### Requirements

| | |
| --- | --- |
| Python | 3.11 or newer |
| Java | JDK 17 or newer (client only) |
| Everything else | `pip install -r requirements.txt` |

JavaFX is fetched by Apache Maven; nothing to install by hand.

### 1a. Build the knowledge base

The database is generated, not committed. Building it needs network access to
`api.cpicpgx.org`.

```bash
# Optional: check the live column names before trusting the schema
python -m pgx.query.cpic --inspect

python -m pgx.query.cpic \
    --genes CYP2C19 CYP2D6 CYP2B6 \
    --cpic-version v1.61.0 \
    --pharmvar-version "via CPIC v1.61.0 (API import)" \
    --out data/cypgx.db
```

Pin the versions. They are stamped into the database's `meta` table and
surface in every report's provenance block, which is what makes a result
reproducible months later.

### 1b. Load the ClinPGx clinical annotations (optional)

The toxicity term of the medication review reads ClinPGx annotations. Without
them the term is `None` and the card says so rather than reporting "no
toxicity found" — an absent table and an absent finding are different claims.

```bash
bash packaging/fetch-clinpgx.sh      # downloads and unpacks the TSVs
python -m pgx.query.clinpgx --db data/cypgx.db
```

Adds 264 annotations, 1,296 genotype rows and 291 drug links. The data is
CC BY-SA 4.0; see [Sources and licences](#sources-and-licences).

### 2. Query it

**Command line** — one patient at a time, or a CSV batch:

Example:

```bash
python -m pgx.cli --db data/cypgx.db --gene CYP2C19=*2/*5 --gene CYP2D6=*4/*4 --pretty
```

```bash
python -m pgx.cli --db data/cypgx.db --batch data/cohort.csv --out reports.jsonl
```

```bash
python -m pgx.cli --db data/cypgx.db --gene CYP2D6=*1/*4 \
    --medication amitriptyline --medication paroxetine --pretty
```

**HTTP service** — FastAPI on loopback:

```bash
CYPGX_DB=data/cypgx.db python -m pgx.service --port 8000
# PowerShell: $env:CYPGX_DB = "data/cypgx.db"
```

| Endpoint | |
| --- | --- |
| `GET /health` | status, row counts, source versions |
| `GET /genes` | loaded genes and their diplotype counts |
| `GET /genes/{gene}/diplotypes?q=&limit=` | searched, never listed whole |
| `GET /drugs?all=` | answerable drugs, or all of them |
| `POST /report` | `{"diplotypes": {"CYP2C19": "*2/*5"}}` |

**Desktop client** — JavaFX, talks to the service over HTTP. Build with Apache Maven:

```bash
cd client
mvn -q clean compile javafx:run
```

`compile` matters: the fonts and stylesheet are resources, and `javafx:run`
alone will not copy them. The client opens on an offline stub if it finds no
engine, so it runs with nothing else started.

---

## Build Distributions

```bash
bash packaging/build.sh  # any Linux or macOS (UNIX-based) system
```

```bash
powershell -ExecutionPolicy Bypass -File packaging\build.ps1  # Windows only
```

| Output | Needs installed | Runs on |
| --- | --- | --- |
| `dist/CYPGxEngine-portable/` | Java 17+ | Windows, Linux, Apple Silicon |
| `dist/CYPGxEngine/` | nothing | the platform it was built on |

Both carry their own frozen engine and a copy of the knowledge base, and both
start the engine themselves. Neither cross-builds: run the script on the
platform you are targeting.

---

## Source

```
pgx/
  models.py           the report contract — schema 1.1
  core/engine.py      resolution and matching. Imports pgx.models and nothing else
  query/cpic.py       build step: CPIC API -> SQLite
  api/main.py         FastAPI wrapper
  service.py          runnable entry point, frozen by PyInstaller
  cli.py              single and batch reports
  notation.py         GeT-RM -> CPIC diplotype notation
  activity.py         CYP2D6 activity-score parsing and banding
  panel.py            masking a diplotype to what a limited assay would report
  frequency.py        Hardy-Weinberg priors and phenotype posteriors
  plan.py             medication review: phenoconversion, scoring, alternatives
  query/clinpgx.py    build step: ClinPGx annotation TSVs -> SQLite
client/               JavaFX client (Java 17, JavaFX 21)
packaging/            build scripts and PyInstaller spec
tools/                validation experiments and verify_contract.py
```

## Tests

```bash
python -m unittest discover -s tests -q
```

No network and no `data/cypgx.db` required, the suite builds its own fixture.

### The client contract

The service and the desktop client are checked against each other separately.
This one needs the knowledge base built, because it starts a real engine:

```bash
python tools/verify_contract.py
```

It reads the expected schema versions out of `PgxReport.java` and
`PgxPlan.java` rather than restating them. Hardcoding them meant the client
could be bumped to a version the engine does not speak while this tool still
passed, which is the one failure it most needs to catch — the client throws on
a schema mismatch, so a drift of one digit makes every report fail at runtime.

### The k-NN fallback

`pgx/plan.py` uses scikit-learn for the same-class alternatives when it is
installed and a hand-rolled implementation when it is not. The two must agree,
or the suggestions would depend on what happens to be in the environment:

```bash
python tools/compare_knn.py --db data/cypgx.db
```

## Medication review

Opt-in. Name the medications someone is taking and the engine reviews them
against the report — in the client's medication box, as `--medication` on the
CLI, or as `POST /plan`. With no medications it stays the plain report.

It can only discuss drugs the report already covers; anything else comes back
in `not_covered`.

**Each card leads with CPIC's own words**: the recommendation and its
implications, quoted with a link to the guideline, under a heading that says
whose they are. Where CPIC declines to advise, the card says so rather than
reprinting the literal "No recommendation" the table carries.

**Below that, separately headed, is a derived score.** A strong inhibitor in
the list drops its gene to the bottom rung of the phenotype ladder and a
moderate one steps it down a rung. Then four terms:

| Term | Weight | Source |
| --- | --- | --- |
| `classification` | 3.0 | CPIC strength: Strong 1.0, Moderate 0.6, Optional 0.3 |
| `evidence` | 1.0 | CPIC level: A 1.0 down to D 0.1 |
| `toxicity` | 2.0 | Strongest ClinPGx toxicity annotation: 1A 1.0 down to 4 0.1 |
| `phenoconversion` | 2.5 | Flat, if an inhibitor moved a gene CPIC pairs with this drug |

Maximum 8.5, every term printed beside the total. A high total means more to
discuss, never a better drug. Where CPIC declines to advise, the
classification term is undefined rather than zero and no total is printed, and
an abstention is a result, not a low score.

Cards scoring 3.0 or above, or abstaining, also list same-class candidates to
raise in conversation.

## Predictive analytics

## k-Nearest neighbours

The machine learning in the engine is a k-nearest-neighbour (k-NN) lookup, and
it ranks candidates rather than predicting anything.

When a reviewed drug scores 3.0 or above, or the guideline declines to advise,
the card offers same-class candidates. The pool is a hand-maintained table of
32 drugs across 9 therapeutic classes, minus anything already in the
medication list. Ranking is Euclidean distance over six features: three flags
for which of CYP2C19, CYP2D6 and CYP2B6 CPIC pairs the drug with, the CPIC
evidence weight, the strongest ClinPGx toxicity weight, and the annotation
count capped at five.

It's retrieval, not inference. Nothing there is fitted; the features are published
metadata. Distance measures how alike two drugs are in how well they have been
studied and which enzymes clear them, not how likely either is to work, so a
candidate is a reason to raise something in conversation and nothing more.

## Panel restriction

A reported diplotype is not an observation of a genome. It is an observation of
whichever alleles the assay interrogated, with `*1` filled in everywhere else —
so `*1/*1` from a two-allele panel and `*1/*1` from sequencing print
identically and mean different things. Two experiments measure that gap against
GeT-RM, whose true diplotypes are known.

Phenotype accuracy when each true diplotype is masked down to what a given
panel would have reported, then re-resolved. The posterior is deliberately 
not exposed through the report contract: on these
results it would improve one gene of three and degrade another.

## The model

### Inference

Write $A$ for the gene's alleles, $f_a$ for the frequency of allele $a$ in a
given population, $S \subseteq A$ for the panel an assay carries, $m_S$ for the
masking map it induces, and $g$ for the map from diplotype to phenotype.

Alleles combine independently within an individual, so diplotype probabilities
follow Hardy-Weinberg:

$$
P(a/b) = \begin{cases}
f_a^2 & a = b \\
2 f_a f_b & a \neq b
\end{cases}
$$

With $n$ alleles that is $n(n+1)/2$ unordered pairs — the triangular number the
build already uses to check the diplotype table is complete.

An assay is a deterministic many-to-one map. Masking under panel $S$ replaces
every allele outside $S$ with `*1`, so the likelihood is an indicator, not a
density:

$$
P(o \mid a/b,\, S) = \mathbf{1}\!\left[\, m_S(a/b) = o \,\right]
$$

Bayes therefore reduces to conditioning on a set: the posterior is the prior
restricted to the preimage of the observation, renormalised.

$$
P(a/b \mid o,\, S) = \frac{P(a/b)\;\mathbf{1}\!\left[\, m_S(a/b) = o \,\right]}
{\displaystyle\sum_{c/d \,\in\, m_S^{-1}(o)} P(c/d)}
$$

Phenotype is itself a deterministic map $g$, so the phenotype posterior is a
pushforward — the diplotype posterior summed over each fibre of $g$:

$$
P(k \mid o,\, S) = \sum_{a/b \,\in\, g^{-1}(k)} P(a/b \mid o,\, S)
$$

Two limits fall out of this and are asserted as tests. With $S = \varnothing$
every diplotype masks to `*1/*1`, the preimage $m_S^{-1}(o)$ is everything, and
the posterior is the prior marginal. With $S = A$ the mask is the identity, the
preimage is a singleton, and the posterior is a point mass on the truth.

### Scoring

Brier and log loss are both *strictly proper*: expected score is minimised by
reporting your actual beliefs, so a forecast cannot win by hedging. Brier is
the headline because it is bounded.

$$
\mathrm{BS}(p,\, k) = \sum_{j} \left( p_j - \mathbf{1}\!\left[\, j = k \,\right] \right)^{2}
\qquad \mathrm{BS} \in [0,\, 2]
$$

A confidently wrong point call costs 2.0. The same call costs log loss
infinity, which is why that metric is floored — and why, once floored, it is
largely counting misses.

Propriety carries one consequence worth stating. Under a strictly proper rule,
a correctly specified prior makes the posterior the Bayes-optimal forecast, and
no other predictor — the point call included — can beat it in expectation. So
CYP2B6 scoring *worse* than the point call is evidence that the prior is
misspecified for this cohort, not that the method fails. GeT-RM was assembled
to be rich in variant alleles and is not drawn from the frequencies the prior
describes.

### Limitations / What is not learned

Nothing here is fitted: 652 samples against 16,836 CYP2D6 diplotypes 
leaves nothing to fit that would not be fitting noise. The prior is 
CPIC's published allele frequencies, the likelihood is the definition of 
the assay, and no parameter is estimated from data.

A panel induces a partition of diplotype space; a narrower panel is a coarser
partition; the Brier gain tracks how much phenotype uncertainty survives the
observation. It is largest where the partition is coarsest and vanishes when
the mask becomes injective.

## Validation

Diplotypes from the CDC's GeT-RM reference panel resolved 652 of 663 (98.3%),
or 99.4% excluding the seven where GeT-RM itself reports no consensus.
Activity-score banding was checked against CPIC across all 16,836 CYP2D6
diplotypes. A rebuild five weeks later against CPIC v1.61.0 changed no
phenotype and no recommendation for the six drugs in scope.

## Sources and licences

- Gene–drug recommendations, diplotype–phenotype tables and allele functions:
  [CPIC / ClinPGx](https://cpicpgx.org), retrieved through their public REST
  API. Clinical annotations and drug labels: ClinPGx bulk downloads, licensed
  **CC BY-SA 4.0**. Guideline and annotation text is reproduced verbatim and
  attributed in every report.
- Reference diplotypes: [CDC GeT-RM](https://www.cdc.gov/labquality/get-rm.html).
- Typefaces: Cascadia Mono and Courier Prime, both SIL OFL 1.1 — see
  `client/src/main/resources/fonts/NOTICE.txt`.

## AI Disclosure

This engine was built with assistance from Claude (Anthropic),
used as a coding agent with GitHub Copilot,
and a writing assistant (generally assisting in populating this README.md 
from a drafted MS) across sessions between October and November 2026. 

Responsibility for the correctness of what is here is mine.