# dropoff-csv-cleaner

Cleans raw Insightly drop-off exports (Venmo or PayPal, iOS or Android) into the "Aggregated by Error" format used for drop-off analysis. Python 3 standard library only.

## Use it

1. In Insightly, export the segmentation results as CSV. Keep the product and platform in the file name (for example `PayPal Drop Off - iOS - 2026-09-22T20_49_47.847Z.csv`); the script uses "Venmo"/"PayPal" and "iOS"/"Android" to pick the rules.
2. Run (from this folder, or adjust the path):

   ```
   python3 scripts/clean_dropoff.py "path/to/raw1.csv" "path/to/raw2.csv"
   ```

   Options: `--product venmo|paypal`, `--platform ios|android` (override file-name detection), `--outdir DIR` (default: a `cleaned/` folder next to each raw file).
3. For each raw file `X.csv` you get, in `cleaned/`:
   - `X - Aggregated.csv`: the cleaned file
   - `X - Audit.txt`: row counts, excluded sandbox rows, translated rows, unmapped messages, and a check that the raw and cleaned totals agree
4. **Read the audit file.** `OK` means totals reconcile and nothing needs review. `CHECK` means look at the listed lines (usually a non-English error message the script doesn't know yet: add its translation to `PHRASES`, `PREFIXES` or `ASWEB_LANG` in `scripts/clean_dropoff.py`).

The raw file is never modified, so the original stays next to the cleaned one for spot-checking. Don't commit raw or cleaned exports to the repo; they contain internal app and merchant data.

## Use it with Claude

This folder is a Claude skill (`SKILL.md`). In Claude Code it is picked up from `.claude/skills/`. Give Claude the raw CSVs and ask it to clean them; it runs the script and summarizes the audit.

## Rules per case

See `SKILL.md`. Short version: Venmo sums the 2-decimal `Row Average` and drops sandbox rows; PayPal uses exact per-day averages and keeps sandbox rows; PayPal iOS additionally translates localized iOS messages to English, adds a `Languages` column and rounds to 4 decimals.

## Tests

```
python3 -m unittest discover -s tests
```

The tests use small synthetic fixtures built in the test file (no real data) and cover each profile's rules.
