# stratminer

A zero-budget, two-stage strategy mining and verification platform for
**Track 1: Indian NSE cash equities** (medium-term, daily bars).

The core scientific goal is honest overfitting control: every trial is logged,
Tier 1 mining is fast and loose, and only Tier 2 verification (exact Indian
statutory costs, DP charges, slippage stress, causality and DSR/PBO gates) can
promote a strategy. A physical holdout partition is unlocked exactly once.

## Layout

```text
configs/                 # cost schedule + pre-registered experiment configs
src/stratminer/
  types.py               # shared Pydantic contracts + canonical panel schema
  config.py              # YAML loaders and project path helpers
  cli.py                 # argparse entrypoint
  ingest/ backtest/ registry/ stats/ verify/ sandbox/ strategies/ mining/
tests/
```

Data (`data/`), the trial registry (`registry/`) and generated `reports/` are
gitignored.

## Environment

Requires Python 3.12 and [uv](https://docs.astral.sh/uv/):

```bash
uv sync --python 3.12 --extra dev
uv run pytest
uv run ruff check .
```

## CLI quickstart

Every subcommand accepts `--config path/to/experiment.yaml` (default:
`configs/experiment_01.yaml`) and `--help`.

```bash
# 1. Where am I? Data splits, sandbox capabilities, Kite + registry status.
uv run stratminer status

# 2. Download immutable raw NSE archives (resumable, throttled, holiday-aware).
uv run stratminer ingest --start 2020-01-01 --end 2023-12-31 --rate-limit 1.0

# 3. Build the adjusted panel, masks, features and the physical train/holdout
#    partitions under data/splits/.
uv run stratminer etl

# 4. Tier 1 mining: vectorised sweep, every trial logged to registry/trials.sqlite.
uv run stratminer mine --max-trials 50 --seed 42
uv run stratminer mine --families momentum_skip low_vol_momentum --max-trials 20

# 5. Run an untrusted custom candidate .py inside the bubblewrap sandbox.
uv run stratminer mine --candidate path/to/my_strategy.py
#    ...or force AST-check + direct import on hosts without bwrap:
uv run stratminer mine --candidate path/to/my_strategy.py --no-sandbox

# 6. Tier 2 verification: causality, 4 cost regimes, top-5% trade trimming,
#    execution delay, parameter stability, regimes, DSR/PBO/ONC gates.
uv run stratminer verify --top-k 3
uv run stratminer verify --trial-id t1-momentum_skip__...__W__top15-ab12cd34ef56

# 7. One-shot frozen holdout. Refuses to run until the experiment is frozen.
uv run stratminer holdout --freeze --trial-id t1-momentum_skip__...__W__top15-ab12cd34ef56
uv run stratminer holdout --freeze --cost-profile base
```

### What each stage writes

| Stage | Artifact |
| --- | --- |
| `ingest` | `data/raw/{nse_full_bhav,nse_udiff_cm,nse_legacy_cm,nse_indices,nse_ca_snapshots}/` |
| `etl` | `data/curated/equity_daily.parquet/`, `security_master.parquet`, `corporate_actions.parquet`, `ca_audit_report.csv`; splits at `data/splits/{train,holdout}_{start}_{end}/equity_daily.parquet` |
| `mine` | `registry/trials.sqlite`, `registry/returns_<experiment>.parquet`, `reports/<experiment>/mining_summary.{md,json}` |
| `verify` | `reports/<experiment>/verification_<trial>.{md,json}` |
| `holdout` | `reports/<experiment>/holdout_comparison.md`, `holdout_results.json` |

### Guardrails enforced in code

- The registry is append-only; a `trial_id` can never be logged twice.
- Mining after `holdout --freeze` raises `RegistryFrozenError`.
- The holdout is sealed until freeze: evaluating it earlier raises
  `HoldoutAccessError`.
- Each trial consumes its holdout read exactly once; repeating it raises
  `HoldoutAccessError`.
- Verification always deflates against the **full** Tier 1 trial-return matrix,
  never a hand-picked subset.

The scorecard Markdown starts with an executive `PASS` / `FAIL` verdict and then
shows DSR, effective trials, CSCV PBO, cost sensitivity, top-5% trade trimming,
execution delay, regime breakdown and the full gate checklist.

## Cost profiles

`configs/india_costs_2026.yaml` defines the exact 2026 NSE cash-equity
statutory schedule (delivery CNC and intraday MIS) plus five evaluation
profiles: `gross`, `mining_light`, `statutory`, `base`, and `stress`.

## Experiment 1

`configs/experiment_01.yaml` pre-registers the medium-term experiment:
train 2020-01-01 to 2023-12-31, locked holdout 2024-01-01 to 2026-11-30,
top-300 liquid EQ universe, ₹10 lakh initial capital, and verification gates
(`min_dsr` 0.95, `max_pbo` 0.30, top-5% trade trimming, causality pass).
