---
name: dropoff-csv-cleaner
description: Clean raw Insightly drop-off CSV exports (accepts .numbers and .xlsx formats) for Venmo or PayPal, iOS or Android (columns Segment, Row Average, "App Name;error Desc", one column per day) into an aggregated-by-error CSV. Use when the user provides one or more raw drop-off CSVs and wants the cleaned/aggregated version. Handles several files at once, never edits the raw file, and writes an audit file.
---

# Insightly drop-off CSV cleaner (Venmo + PayPal, iOS + Android)

Turns raw Insightly segmentation exports into the "Aggregated by Error" format.

## Workflow
0. **Check required libraries BEFORE doing anything else** (before reading, converting or cleaning any file). Required: `python3`, plus per input format: `.csv` needs nothing extra (script is standard library only); `.xlsx` needs `pandas` and `openpyxl`; `.numbers` needs `numbers-parser` (and `pandas`). Check only what the given files need:
   - `python3 --version`
   - `.xlsx`: `python3 -c "import pandas, openpyxl"`
   - `.numbers`: `python3 -c "import numbers_parser, pandas"`

   If anything is missing (command not found or ImportError), STOP ENTIRELY: do not install anything, do not convert or process any file (even the ones that would work), do not fall back to another method. Tell the user which libraries are missing and that they need to install them (e.g. `pip3 install pandas openpyxl numbers-parser`), then end. They can rerun the skill once installed.
1. Get the raw CSV path(s). If given .numbers/.xlsx, export to CSV first (numbers-parser / pandas) into a scratch folder; never touch the original.
2. Run `python3 scripts/clean_dropoff.py raw1.csv raw2.csv [--product venmo|paypal] [--platform ios|android] [--outdir DIR]` (path relative to this folder). Product and platform are detected from the file name.
3. Per raw file `X.csv` it writes to `cleaned/` beside the raw file (or `--outdir`): `X - Aggregated.csv` and `X - Audit.txt`. The raw file is never modified.
4. Read each audit file and report: rows in, errors out, exclusions, status (OK/CHECK). If the product can't be detected the script stops: ask the user. If the platform can't be detected it warns and uses the base profile: confirm with the user. If columns differ from the expected ones, stop and ask rather than inventing a format. On unmapped non-English messages (CHECK), tell the user and add the translations to `PHRASES` / `PREFIXES` / `ASWEB_LANG` in the script.

## Data handling (important)
The raw exports, cleaned files and audit files contain sensitive internal data (app names, Braintree merchant IDs, error volumes). NEVER commit or push them to GitHub, never `git add` them, and never place them inside a git checkout; keep them in a folder outside the repo and write outputs there. If the user's files are inside a repo, tell them and use `--outdir` to write outside it. Before any commit in a repo, check `git status` for stray data files. Using this skill is preferred over running the script by hand; the script is only a fallback.

## Rules
Common:
- Raw columns: `Segment`, `Row Average`, `App Name;error Desc`, then one column per day. Split `App Name;error Desc` on the FIRST `;`; trim whitespace.
- Unwrap Braintree errors: `[Request for configuration has failed: ]Unexpected code Response{...url=.../merchants/<id>/...} with body {json}` becomes the inner message; the merchant ID goes in a merchant column (distinct, comma-separated). Non-JSON bodies (e.g. HTML) or no body: left as is.
- Rows whose error text mentions `sandbox` (test traffic) are EXCLUDED for both Venmo and PayPal and listed in the audit file.
- Group by (unwrapped) error; sort by total, descending. Optional columns (merchant, languages) appear only when they have data.

Venmo (iOS and Android):
- Columns: `Error instance per day`, `App Name`, `Error Desc`, plus `Merchant ID` when present
- Value = sum of `Row Average`, rounded to 2 decimals; apps = distinct, largest contributor first
- Unwrap uses `fieldErrors[0].message` when fieldErrors is non-empty (if that entry has no direct message, leave the text as is); otherwise `error.message`

PayPal (iOS and Android):
- Columns: `Error instance per day`, `App Name`, `error Desc` (lowercase e on Android), plus `Merchant IDs` when present
- Value = sum of each row's exact per-day average (sum of day columns / number of day columns), not rounded
- Apps = distinct, sorted alphabetically (case-sensitive: uppercase before lowercase)
- Unwrap uses `error.message`
- PayPal iOS only: header `Error Desc`; values rounded to 4 decimals; localized iOS system messages (German, Spanish, Italian, French, Portuguese, Chinese, Arabic) are translated to English and merged; `ASWebAuthenticationSession failed with ...` variants map to one English message with the error number; extra `Languages` column (order of first appearance in the raw file)

These rules were inferred from hand-made cleaned files (one raw/cleaned pair per case) and reproduced them on every value, app list, merchant ID and header, except `Languages` ordering in 2 cells and tie order among equal 0.01 values. The one deliberate deviation: the PayPal reference files kept sandbox rows, but sandbox rows are now removed for PayPal too (a later request), so PayPal output no longer matches those reference files on those rows. If the user says a rule is wrong, change the profile in the script and the matching test.
