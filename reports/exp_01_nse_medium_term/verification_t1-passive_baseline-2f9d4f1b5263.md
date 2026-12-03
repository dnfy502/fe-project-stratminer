# Verification Scorecard — t1-passive_baseline-2f9d4f1b5263

- **Strategy:** passive_baseline
- **Family:** trend_defense
- **Rebalance / top-n:** M / 250

## Verdict: FAIL

| Statistic | Value |
| --- | --- |
| Deflated Sharpe Ratio (DSR) | 0.945 |
| Effective trials ($N_{\text{eff}}$) | 2.00 |
| CSCV PBO | 0.905 |
| Causality Gate | PASS |

## Cost Sensitivity

| Profile | CAGR | Sharpe | MaxDD | Turnover | Trades |
| --- | --- | --- | --- | --- | --- |
| `gross` | 17.8% | 1.27 | -20.4% | 1.31 | 2969 |
| `statutory` | 16.4% | 1.19 | -21.0% | 1.31 | 2993 |
| `base` | 15.1% | 1.11 | -21.5% | 1.31 | 3014 |
| `stress` | 13.7% | 1.02 | -22.1% | 1.31 | 3019 |

## Top-5% Best Trades Trimmed Comparison

| Metric | Base (full) | Trimmed top-5% |
| --- | --- | --- |
| CAGR | 15.1% | 6.9% |
| Sharpe | 1.11 | 0.19 |
| Profit Factor | 3.22 | 1.90 |
| Win Rate | 69.4% | 67.8% |

## Execution Delay

| Fill mode | CAGR | Sharpe | MaxDD |
| --- | --- | --- | --- |
| `next_open` | 15.1% | 1.11 | -21.5% |
| `next_close` | 15.1% | 1.10 | -20.9% |
| `t2_open` | 15.2% | 1.12 | -21.0% |

## Regime Breakdown

| Year | CAGR | Sharpe | MaxDD | Days |
| --- | --- | --- | --- | --- |
| 2020 | 0.0% | 0.00 | 0.0% | 250 |
| 2021 | 30.3% | 1.83 | -10.0% | 248 |
| 2022 | -2.7% | -0.05 | -21.4% | 248 |
| 2023 | 39.0% | 2.71 | -11.5% | 245 |

| Regime | CAGR | Sharpe | MaxDD | Days |
| --- | --- | --- | --- | --- |
| bull | 25.7% | 1.83 | -11.8% | 772 |
| bear_sideways | -17.2% | -1.16 | -19.2% | 216 |

## Full Gate Checklist

| Gate | Status | Summary |
| --- | --- | --- |
| causality_perturbation | PASS | pre-cutoff signals are invariant to future data corruption |
| trim_top_trades | FAIL | edge collapses without top 151/3014 trades (sharpe 0.19) |
| execution_delay | PASS | edge survives T+2 execution (101% of next_open sharpe) |
| parameter_stability | PASS | 100% of neighbours keep a positive Sharpe |
| base_cost_sharpe | PASS | base cost sharpe 1.11 vs threshold 0.00 |
| min_trades | PASS | 3014 trades vs minimum 30 |
| dsr | FAIL | DSR 0.945 vs minimum 0.95 |
| pbo | FAIL | PBO 0.905 vs maximum 0.30 |

**Gates passed:** 5/8  •  **Overall:** FAIL
