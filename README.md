# cost-alloc

Cloud cost allocation and showback from billing CSV exports, for small FinOps and IT teams. Give it a billing export, a column mapping and a rules file; it tells you which team owns every line and why, splits shared costs (support plans, networking, shared clusters), and proves the result adds back to the bill to the cent. It also reports untagged and unallocated spend, month-over-month showback with budgets, daily cost anomalies, and unblended vs amortized views of upfront commitments.

Pure Python standard library at runtime. `openpyxl` is optional, for the xlsx workbook.

![Overview of the HTML report](docs/overview.png)

## What it does

- **Rules as data (TOML), first match wins, every decision explained.** Rule types: tag (team/app/env, with value maps), account or project, resource id regex (with an optional `(?P<team>...)` group), service, and default. `--explain` writes one row per billing line with the rule that claimed it and why, including the rules it fell through (for example `tag team='paymnts' is not a known team`).
- **Shared costs** in pools, split four ways: `even`, `proportional` (to each team's directly allocated spend that month), `fixed` percentages, and `driver` (a usage table such as vCPU-hours per team). Pools can feed other pools (multi-step), processed in topological order; cycles are rejected with the path named.
- **Reconciliation to the cent.** Line costs are summed as exact Decimals, splits are exact fractions, and only the final per-month team figures are rounded, with the largest remainder method. Each month's allocated cents equal the billed total in cents, and the report says so per month and view.
- **Untagged and unallocated spend:** top offenders (bounded top-k, with an error bound), tag coverage % by team, by service and by month.
- **Showback** per team per month: direct, shared, total, month-over-month delta, and budget vs actual if a budget file is given.
- **Anomalies** on daily cost per team and service: spikes (robust z-score with median and MAD, plus a dollar floor), slow ramps (last 7 days vs the 21 before), and new services.
- **Amortization** of upfront commitment fees (reservation or savings-plan style) by day across the term, assigned to the fee's owner or spread by covered usage. Unblended and amortized views side by side.
- **Outputs:** CSV tables, JSON, an xlsx workbook, and a self-contained frosted-glass HTML report (light and dark, no external URLs). Text cells are guarded against spreadsheet formula injection and HTML-escaped, because tag values are untrusted.
- **Streaming:** one pass over the file, aggregates bounded by months, teams, services and days, not by rows. 3.15 million generated rows peaked at 0.9 MiB of traced allocation (see Performance).

## Quickstart

```bash
pip install -e ".[xlsx]"            # or ".[dev,xlsx]" to run the tests

# a 90-day synthetic billing set with ground truth (fictional teams, accounts end in -example)
cost-alloc generate --out out/sample

cost-alloc lint-rules out/sample/rules.toml
cost-alloc allocate out/sample/billing.csv --rules out/sample/rules.toml --mapping out/sample/mapping.toml \
  --drivers out/sample/drivers.csv --budgets out/sample/budgets.csv --out out/report --explain
cost-alloc showback out/sample/billing.csv --rules out/sample/rules.toml --mapping out/sample/mapping.toml \
  --drivers out/sample/drivers.csv --budgets out/sample/budgets.csv --month 2026-02
cost-alloc anomalies out/sample/billing.csv --rules out/sample/rules.toml --mapping out/sample/mapping.toml
cost-alloc eval --markdown docs/eval.md
```

`python -m cost_alloc ...` works the same. A tiny hand-written example lives in `examples/tiny/` (`cost-alloc showback examples/tiny/billing.csv --rules examples/tiny/rules.toml`). The HTML report from the synthetic set is in `docs/sample-report.html`.

Exit codes: 0 ok, 1 lint errors or a reconciliation failure, 2 bad input (missing columns, bad rules, unreadable file).

## Input: the generic schema and column mapping

Billing lines are read in a generic schema. Only `date` and `cost` are required.

| Canonical column | Meaning |
|---|---|
| `date` | Usage date; the first 10 characters must be `YYYY-MM-DD` unless `[date] format` is set |
| `account` | Account, subscription or project id |
| `service`, `usage_type`, `resource_id` | What was used |
| `cost` | Cost of the line. Accepts `1,234.50`, `$12`, `(3.20)` for negatives, scientific notation |
| `tags` | A JSON object, a bare `"k": "v", ...` list, `k=v;k2=v2`, or a JSON array of `{"key", "value"}` objects. Keys are lowercased |
| `tag_*` columns | One column per tag: `tag_` when no mapping file is given; in a mapping, set `[tags] prefix = "..."` |
| `charge_type` | Mapped to `usage`, `upfront`, `covered`, `credit`, `tax` or `fee` via `[charge_types]` |
| `commitment_id`, `term_months`, `list_cost` | For amortization: which commitment, its term, and the on-demand equivalent of covered usage |

Bad rows (unparseable date or cost) are counted, listed (first 50) and skipped, never guessed. A missing required column stops the run with the file's real header in the message. Gzipped input is detected by magic bytes. Files are opened as UTF-8 with or without a BOM, and all paths go through `pathlib`, so spaces and Windows drive letters are fine.

A mapping file renames your provider's columns to the canonical ones:

```toml
[columns]
date = "line_item_usage_start_date"
account = "line_item_usage_account_id"
cost = "line_item_unblended_cost"
charge_type = "line_item_line_item_type"

[charge_types]
upfront = ["Fee", "SavingsPlanUpfrontFee"]

[amortization]
default_term_months = 12
allocate_by = "owner"        # or "covered": spread by covered usage per commitment
```

`examples/mappings/` has starting points for the general shape of three provider exports. Each file names the page it was written from and what it does not verify:

- `aws-cur2.toml`: AWS Data Exports CUR 2.0 line item columns, from the [CUR 2.0 line item data dictionary](https://docs.aws.amazon.com/cur/latest/userguide/table-dictionary-cur2-line-item.html). Tag and commitment ARN columns are left for you to fill in.
- `azure-cost-details.toml`: Azure cost details fields, from [Understand usage details fields](https://learn.microsoft.com/en-us/azure/cost-management-billing/automate/understand-usage-details-fields). Field casing differs by account type; the Tags text format is not verified.
- `gcp-billing-flattened.toml`: a flattened CSV of the BigQuery standard usage cost export, from the [standard usage cost data schema](https://docs.cloud.google.com/billing/docs/how-to/export-data-bigquery-tables/standard-usage). The export is nested, so the file includes a flattening query (not run against BigQuery here). That page says the standard export has no resource-level cost data.

None of these were tested against a real export.

## Rule language

```toml
[settings]
teams = ["payments", "search", "growth"]   # optional; enables "is this a known team" checks
required_tag = "team"                        # what tag coverage measures

[[rule]]                                     # rules run top to bottom, first match wins
name = "support plan"
type = "service"
services = ["Support"]                       # or pattern = "regex"
pool = "support"                             # send to a shared pool...

[[rule]]
name = "team tag"
type = "tag"
key = "team"                                 # tag value is the team (case and spaces ignored)

[[rule]]
name = "app tag"
type = "tag"
key = "app"
map = { checkout = "payments", indexer = "search" }

[[rule]]
name = "team accounts"
type = "account"
map = { "100000000003-example" = "search" }  # or accounts = [...] with team = "..."

[[rule]]
name = "node groups"
type = "resource"
pattern = "^eks-node-(?P<team>[a-z-]+?)-[0-9]"   # team from the named group, or team = "..."

[[rule]]
name = "cdn default"
type = "service"
services = ["CDN"]
team = "growth"                              # ...or straight to a team
when_account = ["100000000001-example"]      # optional filters on any rule: when_service, when_account, when_charge_type

[[pool]]
name = "support"
method = "proportional"                      # even | proportional | fixed | driver

[[pool]]
name = "network"
method = "fixed"
shares = { "pool:cluster" = 40, payments = 30, search = 30 }   # a pool can feed another pool

[[pool]]
name = "cluster"
method = "driver"
driver = "vcpu_hours"                        # rows in the driver CSV: month, driver, target, value
targets = ["payments", "search"]             # optional; default is every team with direct spend that month
```

A tag value that is not a known team (a typo like `paymnts`) does not match; the line falls through to later rules and the explanation records why. A line nothing claims goes to `unallocated`, which is a visible row in every table, so totals still add up.

`cost-alloc lint-rules` reports errors (exit 1): unknown rule types, missing fields, bad regexes, targets that name an undefined pool or an undeclared team, fixed shares that do not sum to 100, driver pools without a driver, pool cycles (with the path), and warnings: unknown keys (typos), duplicate rule names, rules after a default (unreachable), pools nothing sends cost to. `--strict` fails on warnings too.

## Allocation math

For each month:

1. **Direct.** Every line's cost is added to its target (team, pool or `unallocated`) as an exact Decimal. The run uses a 60-digit context that traps `Inexact`, so a sum is exact or the run stops.
2. **Pools.** Pools are emptied upstream first (topological order of the pool graph; cycles are rejected at load time). A pool's balance is split by weights:
   - `even`: 1 per target;
   - `proportional`: each target's *direct* spend that month (before any shared cost lands), targets with zero or negative direct spend excluded;
   - `fixed`: the configured percentages;
   - `driver`: the driver table's values for that month.

   Splits are `Fraction` arithmetic, so 100.00 over three teams is exactly 100/3 each. Fallbacks are explicit and noted in the report: a driver pool with no rows for the month falls back to proportional; a proportional pool whose targets have no positive spend falls back to even; a pool with no targets at all goes to `unallocated`. After the splits, the code checks that the month total is unchanged as an exact fraction.
3. **Rounding.** The month total is rounded to cents, half away from zero (the usual invoice convention). Each team's exact amount is floored to a cent; the leftover cents (always between 0 and the number of teams) go one each to the teams with the largest fractional cent, ties broken by team name. So the rounded team amounts sum exactly to the rounded month total, and no team moves by a cent or more from its exact amount. The reconciliation table shows how many cents the remainder step placed.
4. **Credits** (negative lines) flow through the same arithmetic; floor-based rounding handles negative amounts.

Reconciliation is per month, because invoices are monthly. The grand total across months is the sum of the monthly rounded totals, which can differ from rounding the multi-month exact sum by up to half a cent per month. In the showback table, `direct` is the team's direct spend rounded on its own (for display) and `shared` is total minus direct, so `direct + shared = total` always holds.

**Amortized view.** Each upfront fee is removed from its purchase month and spread straight-line by day over `[purchase date, purchase date + term months)`. Each month in the data window gets `fee * days_in_month_in_term / term_days`; the part after the window is reported as a prepaid balance. With `allocate_by = "covered"`, a month's slice is split by that commitment's covered usage per team (weighted by `list_cost`, falling back to absolute cost); otherwise it goes to whoever the rules assign the fee line. The amortized reconciliation expects billed minus upfront fees plus their amortized share in the month.

**Top offenders** use Space-Saving with batched eviction (at most 2k keys for top-k). Every reported cost is an upper bound and `cost - error_bound` a lower bound; any resource whose true total exceeds the eviction floor is guaranteed to be listed. Error 0.00 means the list is exact. Only positive charges are counted there; credits are not netted.

**Anomalies.** Per (team, service) daily direct cost, skipping shared pools (monthly fees look like spikes; `--include-pools` scans them):
- spike: `z = (x - median) / (1.4826 * MAD)` over the trailing 14 days, MAD floored at 1% of the median and at one cent so a perfectly flat series cannot produce an infinite z; flagged when `z >= 3.5` and `x - median >= $50`. Consecutive flagged days are one episode.
- ramp: the median of the last 7 days is at least 1.5x the median of the 21 days before, and the extra spend is at least $50 a week. One flag per ramp, then 28 quiet days for that series. Slow ramps drag the trailing median up with them, which is why the z-score alone misses them.
- new: a series that first appears after the first 7 days of data and reaches $50 in a day within its first week.

Only increases are flagged. All thresholds are CLI flags.

## Eval

`cost-alloc eval` generates three 90-day data sets (seeds 1 to 3) with known true owners and planted anomalies, runs the full pipeline from CSV, and scores it. The generator tags most resources correctly, leaves some with only an app tag, gives some a typo or the wrong team, and leaves the rest untagged in shared or team accounts; it plants single and two-day spikes (2.2x to 5x), slow ramps (to 1.8x to 2.6x over 14 to 21 days) and new services. Full output: [docs/eval.md](docs/eval.md).

**Allocation accuracy by rule type** (a line is correct when its assigned owner equals the true owner; 20,137 lines):

| Rule type | Lines | Cost | Line accuracy | Cost accuracy |
|---|---:|---:|---:|---:|
| service | 1,362 | $148,720 | 86.8% | 95.4% |
| tag | 13,555 | $627,456 | 98.0% | 98.4% |
| account | 1,530 | $99,945 | 100.0% | 100.0% |
| resource | 2,160 | $113,137 | 100.0% | 100.0% |
| unallocated | 1,530 | $67,580 | 0.0% | 0.0% |
| **all** | 20,137 | $1,056,839 | 90.2% | 92.0% |

| Tag status in the generator | Lines | Line accuracy | Cost accuracy |
|---|---:|---:|---:|
| tagged | 11,665 | 100.0% | 100.0% |
| app-only | 1,620 | 100.0% | 100.0% |
| typo | 810 | 33.3% | 41.5% |
| wrong | 270 | 0.0% | 0.0% |
| untagged | 3,600 | 67.5% | 74.7% |
| shared | 2,172 | 100.0% | 100.0% |

The tag rule's 2% miss is entirely wrong tags: a tag that names a real team is trusted, and nothing in the billing data can contradict it. The service rule's misses are the service defaults (a best-guess team for a service several teams use); the shared-service rules that route to pools are always right in this data.

**Reconciliation:** residual 0.00 in every month of every seed, in both views, and the unrounded allocation equals the unrounded total as exact fractions in 18 of 18 month-views.

| Seed | View | Billed | Expected | Allocated | Max abs residual | Exact months |
|---:|---|---:|---:|---:|---:|---:|
| 1 | unblended | $354,899.43 | $354,899.43 | $354,899.43 | 0.00 | 3/3 |
| 1 | amortized | $354,899.43 | $341,149.43 | $341,149.43 | 0.00 | 3/3 |
| 2 | unblended | $354,482.52 | $354,482.52 | $354,482.52 | 0.00 | 3/3 |
| 2 | amortized | $354,482.52 | $340,732.52 | $340,732.52 | 0.00 | 3/3 |
| 3 | unblended | $346,107.66 | $346,107.66 | $346,107.66 | 0.00 | 3/3 |
| 3 | amortized | $346,107.66 | $332,357.66 | $332,357.66 | 0.00 | 3/3 |

(The amortized totals are lower because 9 of the 12 months of an $18,250 upfront fee fall after the window.)

**Anomalies** (recall: planted events found by a flag of any kind; precision: flags that land on a planted event in the same team and service):

| Kind | Planted | Recall | Same-kind recall | Flags | Precision |
|---|---:|---:|---:|---:|---:|
| spike | 21 | 95.2% | 95.2% | 32 | 75.0% |
| ramp | 9 | 100.0% | 100.0% | 9 | 100.0% |
| new | 9 | 100.0% | 100.0% | 9 | 100.0% |

Of the 8 spike flags that miss a planted event, 7 are the planted spike showing up again under the wrong owner: part of the spiking series is unallocated or carries a wrong team tag, so the same day spikes in `unallocated` or another team. That is a real cost change, reported against the wrong team, and it disappears when allocation is fixed. The eighth is noise on a large GPU series where a $50 floor is small relative to normal day-to-day swing.

**Tag coverage estimate** (true coverage groups cost by true owner; the tool can only group by the owner its rules assigned):

| Team-months | Mean abs error | Median | Max |
|---:|---:|---:|---:|
| 54 | 8.65 pp | 0.81 pp | 48.35 pp |

Overall coverage is estimated exactly (within 0.01 pp in all three seeds; it does not depend on who owns what). Per team, the median error is under 1 point, but the mean is pulled up by teams whose untagged spend lands in `unallocated` or under another team's service default: those teams look better tagged than they are (one team read 100% when its true coverage was 60%). Per-team coverage is only as good as the non-tag rules behind it.

## Performance

| Run | Rows | Peak traced allocation | Time |
|---|---:|---:|---:|
| test, 10x resources | 21,092 | 0.59 MiB | under 1 s |
| test, 100x resources | 210,092 | 0.73 MiB | about 8 s with tracemalloc |
| opt-in, 1,500x resources (`COST_ALLOC_BIG=1`) | 3,150,092 | 0.90 MiB | 131 s with tracemalloc, 26.5 s without |

Rows come straight from the generator (no disk), and resources are built before tracing starts, so the peak measures the allocator. Throughput without tracemalloc was about 119,000 rows/s including row generation, on one desktop core; the CSV path in `eval` ran 80,000 to 90,000 lines/s including parsing. The default test asserts 10x the rows grows the peak by less than 50% plus 2 MiB.

## Limits

- **One author wrote the generator and the tool.** The eval checks the mechanics against the world the generator models (its tagging mistakes, its anomaly shapes, its noise). It says nothing about accuracy on a real bill. Real exports have more charge types, amortized columns the provider already computed, and tags spread across more keys.
- Provider mappings are starting points written from the providers' public field lists, not tested against real exports. AWS tag and commitment columns, Azure's Tags text format, and the GCP flattening query are unverified.
- Wrong tags are trusted. Nothing in billing data can tell a mislabeled resource from a correct one.
- Per-team tag coverage inherits the rules' mistakes (see the eval).
- Proportional splits use direct spend only, not spend after other pools have landed. Driver tables are monthly; there is no daily driver.
- Amortization is straight-line by day over a calendar-month term. It does not model partial-upfront recurring fees beyond treating them as ordinary lines, exchanges, refunds of commitments, or provider-computed amortized columns. Term months come from a column or one default per mapping.
- Anomaly detection flags increases only, uses one dollar floor for every series (large series can trip it on noise), and needs 7 days of history for spikes and 28 for ramps. It runs on direct cost per team and service, not on shared pools by default.
- Top offenders count positive charges only. Upfront fee lines are kept in memory until the end (one entry per fee line, which is fine for normal bills and not bounded in theory).
- Single currency. Nothing converts or checks currency codes.

## Synthetic data

Everything in `examples/`, `docs/` and the tests is generated or hand-written. Team and app names are generic, every account id ends in `-example`, and resource ids are random hex. No real cloud account, export or credential was used to build or test this.

## Development

```bash
pip install -e ".[dev,xlsx]"
ruff check .
pytest -q                      # COST_ALLOC_BIG=1 adds the 3M-row memory test
```

CI runs ruff and pytest on Ubuntu and Windows with Python 3.11 and 3.14.

## Related projects

- [budget-var](https://github.com/chasebuilds/budget-var): budget vs actual variance for small businesses

## License

MIT
