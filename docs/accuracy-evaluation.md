# Accuracy evaluation

## Purpose and method

`backend/benchmarks/accuracy_cases.json` contains 31 synthetic resume and job
description pairs with expected skill, required-skill, and preferred-skill
labels written independently of the matcher. The cases span frontend, backend,
full stack, Python, analytics, machine learning, DevOps, Java, mobile, language
alias boundaries, and an incomplete description. They include entry-level and
experienced profiles, strong/partial/weak/unrelated matches, bullet sections,
inline requirements, aliases, and an ambiguous description with no listed
technical requirements.

From `backend`, run:

```powershell
python accuracy_benchmark.py
```

The command invokes the existing `skill_extractor` and
`classify_skill_requirements` implementations. Extraction and classification
metrics are micro-averaged over canonical skill labels qualified by case ID, so
the same skill in two cases counts as two decisions. Precision is TP/(TP+FP),
recall is TP/(TP+FN), and F1 is their harmonic mean. Empty predictions receive
precision 1 only when the expected set is also empty; otherwise it is 0. The
report lists false-positive/false-negative labels and failed case IDs.
Required and preferred sets are scored separately. Alias-case extraction is
reported as a separate subset.

The runner also checks score boundaries (0 and 100), null components, weight
normalization, and the sum of weighted contributions using the production
scoring helper. It writes JSON to
`backend/benchmark-results/accuracy-report.json` by default; use
`--output path.json` to choose another location. Reports contain fixture IDs,
skill labels, and aggregate numbers only, not resume or job-description text.

For the separate semantic ranking experiment, run:

```powershell
python semantic_benchmark.py
```

`backend/benchmarks/semantic_cases.json` contains 20 manually labeled synthetic
comparison groups. Each group has a target description and relevant, partial,
and unrelated candidate text. The runner uses the configured
sentence-transformers model and local-files-only setting. It reports the
relevant-over-unrelated ranking rate, strict three-way ordering rate, average
cosine similarity by label, failed IDs, model, and runtime settings. It does
not use a universal pass threshold. Inputs are short enough for the configured
single-sequence evaluator; the result measures semantic ordering in this
fixture only, not the full match score.

## Results and limitations

On the 31-case synthetic set after the classifier corrections, the measured
results were:

| Evaluation | Result |
| --- | ---: |
| Skill extraction precision / recall / F1 | 1.000 / 1.000 / 1.000 |
| Required classification precision / recall / F1 | 1.000 / 1.000 / 1.000 |
| Preferred classification precision / recall / F1 | 1.000 / 1.000 / 1.000 |
| Exact classification cases | 31 / 31 |
| Score boundary and contribution consistency | Passed |
| Semantic model evaluation | Unavailable in this environment |

The earlier DA-02 miss was a standalone `R` under a labeled requirements
heading; its programming-language context was on the previous line, while the
extractor only looked for the ambiguity clue on the same line. The extractor
now accepts a standalone `R` only when it is an item in a labeled skills or
language list. DO-03 used `Bonus skills:`; the heading parser recognized
`Bonus` but not that qualified heading. The parser now accepts qualified
`bonus`, `optional`, and `desirable` headings. Regression tests cover the
standalone language item and multiple preference heading forms. The corrected
31-case benchmark reports no classification failures.

The semantic script recorded `ModuleNotFoundError` for the embedding runtime;
it did not run inference or report similarity scores. A missing package is
reported as unavailable rather than replaced by a second implementation. The
dataset is small, synthetic, and authored by one project team. It is a
regression set, not an estimate of performance on real applicants or
labor-market data. Expected labels can themselves be wrong and should receive
independent review before being treated as a release gate.

This offline benchmark deliberately does not load embedding models. Semantic
similarity behavior remains covered by unit tests and must be assessed
separately with a versioned, manually reviewed corpus. The deterministic
scoring checks do not measure whether the selected weights are useful.

## Local Ollama output review

Ordinary tests should keep using mocked Ollama responses. For an optional local
qualitative check with synthetic demo inputs, run `python recommendation_demo.py`
and `python interview_demo.py` from `backend`. Record model, source, diagnostics,
and the synthetic scenario reviewed. Inspect whether recommendations are
supported by the displayed missing/known skills, whether questions fit their
assigned topic and difficulty, and whether sample answers are technically
accurate and free of invented candidate experience. A person must review
factual and subjective answer quality; these demos do not prove correctness.
Fallback output must be labeled as fallback, not AI output.

## Reliability checks

The backend suite includes focused checks for score bounds and contribution
arithmetic, optional embedding failures, empty requirements, snapshot
round-trips, deterministic topic and skill handling, malformed snapshots, and
saved/unsaved response behavior. Run `python -m pytest -q` from `backend` to
exercise the ordinary suite. Live PostgreSQL tests remain opt-in and require the
isolated test database guard; do not point them at the development database.
