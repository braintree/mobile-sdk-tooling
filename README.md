# mobile-sdk-tooling
Workflows and cross-platform tooling for Braintree Mobile SDK repositories

## Tools

- [`.claude/skills/dropoff-csv-cleaner`](.claude/skills/dropoff-csv-cleaner/README.md): cleans raw Insightly Venmo/PayPal drop-off CSV exports into the aggregated-by-error format. It is a Claude skill, and **using the skill is preferred over running its script by hand** (see its README for step-by-step instructions).
  - **Do not commit the raw Insightly CSVs, the cleaned CSVs or the audit files to GitHub.** They contain sensitive internal data (app names, Braintree merchant IDs, error volumes). Keep them outside this repo and share them only through approved internal channels.
