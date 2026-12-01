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
```

## CLI usage

```bash
uv run stratminer --help
uv run stratminer ingest --help     # download immutable raw NSE archives
uv run stratminer etl --help        # build the adjusted equity panel + masks
uv run stratminer mine --help       # Tier 1 vectorized mining -> trial registry
uv run stratminer verify --help     # Tier 2 event-driven verification + gates
uv run stratminer holdout --help    # one-shot frozen holdout evaluation
```

Wave 1 ships the foundation only: contracts, configuration, and the CLI
skeleton. The subcommands currently parse their arguments and exit cleanly.

## Cost profiles

`configs/india_costs_2026.yaml` defines the exact 2026 NSE cash-equity
statutory schedule (delivery CNC and intraday MIS) plus five evaluation
profiles: `gross`, `mining_light`, `statutory`, `base`, and `stress`.

## Experiment 1

`configs/experiment_01.yaml` pre-registers the medium-term experiment:
train 2020-01-01 to 2023-12-31, locked holdout 2024-01-01 to 2026-11-30,
top-300 liquid EQ universe, ₹10 lakh initial capital, and verification gates
(`min_dsr` 0.95, `max_pbo` 0.30, top-5% trade trimming, causality pass).
