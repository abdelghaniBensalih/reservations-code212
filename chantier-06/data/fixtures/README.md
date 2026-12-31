# Synthetic Test Fixtures — Chantier 06

> **WARNING:** Files in this directory are **synthetic software-test fixtures only**.
> They are **NOT** the professor's original supplied CSV, **NOT** copied from any
> external repository (`exemple-reconstitue.csv` was NOT used), and **NOT** genuine
> Jenkins-to-recette delivery records.

- `synthetic_validation_example.csv`: minimal synthetic canonical CSV used by
  `chantier-06/tests/test_delivery_metrics.py` to test CSV parsing, timezone
  normalization (`+01:00` → `UTC`), V1 build-failure exclusion, V3
  deployment-failure exclusion, and commit-to-READY calculation (`V2 = 13 min`).

Once the professor's original CSV is available, validate it directly with:

```sh
python3 chantier-06/scripts/validate_csv.py /path/to/original-supplied.csv
```
