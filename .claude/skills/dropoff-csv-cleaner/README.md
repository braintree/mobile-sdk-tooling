# dropoff-csv-cleaner

Cleans raw Insightly drop-off exports (Venmo or PayPal, iOS or Android) into the "Aggregated by Error" format used for drop-off analysis.

> ## Do not commit the raw or cleaned files
>
> **Never commit the original (raw) Insightly CSV exports, the cleaned/aggregated CSVs, or the audit files to GitHub** (this repo or any other, including branches, PRs, issues and gists). They contain sensitive internal data: merchant app names, Braintree merchant IDs, error volumes and usage patterns.
>
> - Keep the files **outside** this repository checkout (for example `~/Documents/dropoff-data/`), and don't attach them to PRs.
> - This folder's `.gitignore` blocks `*.csv`, `*.numbers`, `*.xlsx`, `*.xls`, `cleaned/` and audit files as a safety net. It only covers this folder, so don't rely on it.
> - Before every commit, check `git status` for stray data files.
> - If a data file is committed or pushed by mistake, tell the repo owners immediately; deleting it in a later commit does not remove it from git history.
>
> The tests use small made-up data built inside the test file. Don't add real data as test fixtures.

## Recommended: use the skill with Claude

Using the skill is the preferred way to run this. The script alone only does the number crunching. With the skill, Claude also:

- converts `.numbers` / `.xlsx` exports to CSV for you,
- detects Venmo vs PayPal and iOS vs Android from the file names and asks you when it can't tell,
- reads the audit file and tells you in plain language whether the totals reconcile,
- stops and asks instead of guessing when an export doesn't look the way the rules expect,
- helps you add translations when a new non-English error message shows up (PayPal iOS).

### One-time setup

- **Claude Code:** nothing to install. Start `claude` inside a checkout of this repo and the skill is loaded from `.claude/skills/dropoff-csv-cleaner/`.
- **Claude desktop app / Cowork:** zip the `dropoff-csv-cleaner` folder and upload it as a custom skill (Customize, then Skills). See Anthropic's [help article on using skills](https://support.claude.com/en/articles/12512180-use-skills-in-claude).

### Every time

1. **Export from Insightly.** Open the segmentation, download the results as CSV, and keep the default file name (or at least keep the product and platform in it), for example `PayPal Drop Off - iOS - 2026-09-22T20_49_47.847Z.csv`. The cleaner reads "Venmo" / "PayPal" and "iOS" / "Android" from the name. Download several files at once if you want to process them together.
2. **Put the files in a folder outside the repo**, such as `~/Documents/dropoff-data/`. Do not save them inside this repository.
3. **Ask Claude.** Open Claude (Claude Code from the repo, or the desktop app with the skill installed), give it the files or their folder, and say something like:

   > Clean these drop-off CSVs: `~/Documents/dropoff-data/PayPal Drop Off - iOS - ….csv` and `~/Documents/dropoff-data/Venmo Drop Off - Android - ….csv`

   In the desktop app, grant Claude access to the data folder (or attach the files) when it asks.
4. **Review what Claude reports.** For each file it tells you the rows read, the number of errors in the cleaned output, anything excluded (sandbox rows for Venmo), and the audit status:
   - `OK`: totals reconcile and nothing needs review.
   - `CHECK`: something needs a look, most often an error message in a language the cleaner doesn't know yet. Send Claude the flagged text or let it translate it, and it will update the translation tables in `scripts/clean_dropoff.py`. Rerun afterwards.
5. **Find the results.** For each raw file `X.csv`, Claude writes two new files into a `cleaned/` folder next to it, inside your data folder (not the repo):
   - `X - Aggregated.csv`: the cleaned file
   - `X - Audit.txt`: row counts, excluded rows, translated rows, unmapped messages, and the raw-vs-cleaned totals check

   The raw file is never modified, so you can always open it next to the cleaned file and spot-check Claude's work.
6. **Share carefully.** Share results through approved internal channels only, never GitHub.

## Fallback: run the script directly

Use this only when you can't use Claude (for example in an automated job). Python 3 standard library only.

```
python3 .claude/skills/dropoff-csv-cleaner/scripts/clean_dropoff.py "path/to/raw1.csv" "path/to/raw2.csv"
```

Options: `--product venmo|paypal` and `--platform ios|android` (override file-name detection), `--outdir DIR` (default: a `cleaned/` folder next to each raw file). The script does not convert `.numbers` / `.xlsx` files and will not prompt you: if it can't detect the product it stops with an error, and if it can't detect the platform it warns and applies the base rules, which can give wrong output for PayPal iOS. **You must read each `... - Audit.txt` yourself**: `OK` means the totals reconcile, `CHECK` means look at the listed lines before using the output.

## Rules per case

See `SKILL.md`. Short version: both products drop sandbox rows (test traffic) and list them in the audit file; Venmo sums the 2-decimal `Row Average`; PayPal uses exact per-day averages; PayPal iOS additionally translates localized iOS messages to English, adds a `Languages` column and rounds to 4 decimals. These rules were inferred from hand-made cleaned files, so if a result looks wrong, check the rule before trusting the output.

## Tests

```
python3 -m unittest discover -s tests
```

The tests use small synthetic fixtures built in the test file (no real data) and cover each profile's rules.
