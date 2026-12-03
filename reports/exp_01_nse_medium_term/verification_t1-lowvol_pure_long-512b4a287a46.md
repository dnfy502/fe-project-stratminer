# Verification Scorecard — t1-lowvol_pure_long-512b4a287a46

- **Strategy:** lowvol_pure_long
- **Family:** trend_defense
- **Rebalance / top-n:** M / 200

## Verdict: FAIL

| Statistic | Value |
| --- | --- |
| Deflated Sharpe Ratio (DSR) | 0.972 |
| Effective trials ($N_{\text{eff}}$) | 2.00 |
| CSCV PBO | 0.711 |
| Causality Gate | PASS |

## Cost Sensitivity

| Profile | CAGR | Sharpe | MaxDD | Turnover | Trades |
| --- | --- | --- | --- | --- | --- |
| `gross` | 23.5% | 1.45 | -21.3% | 2.63 | 3463 |
| `statutory` | 21.8% | 1.37 | -21.5% | 2.62 | 3439 |
| `base` | 19.2% | 1.22 | -22.9% | 2.60 | 3455 |
| `stress` | 16.5% | 1.07 | -24.3% | 2.59 | 3452 |

## Top-5% Best Trades Trimmed Comparison

| Metric | Base (full) | Trimmed top-5% |
| --- | --- | --- |
| CAGR | 19.2% | 9.4% |
| Sharpe | 1.22 | 0.23 |
| Profit Factor | 2.34 | 1.58 |
| Win Rate | 67.4% | 65.7% |

## Execution Delay

| Fill mode | CAGR | Sharpe | MaxDD |
| --- | --- | --- | --- |
| `next_open` | 19.2% | 1.22 | -22.9% |
| `next_close` | 19.7% | 1.25 | -22.3% |
| `t2_open` | 20.8% | 1.32 | -22.1% |

## Regime Breakdown

| Year | CAGR | Sharpe | MaxDD | Days |
| --- | --- | --- | --- | --- |
| 2020 | 19.5% | 1.64 | -7.6% | 250 |
| 2021 | 33.4% | 1.98 | -11.1% | 248 |
| 2022 | -1.5% | 0.03 | -22.4% | 248 |
| 2023 | 28.5% | 2.11 | -12.7% | 245 |

| Regime | CAGR | Sharpe | MaxDD | Days |
| --- | --- | --- | --- | --- |
| bull | 31.5% | 1.94 | -13.8% | 772 |
| bear_sideways | -17.2% | -1.02 | -21.1% | 216 |

## Full Gate Checklist

| Gate | Status | Summary |
| --- | --- | --- |
| causality_perturbation | PASS | pre-cutoff signals are invariant to future data corruption |
| trim_top_trades | FAIL | edge collapses without top 173/3455 trades (sharpe 0.23) |
| execution_delay | PASS | edge survives T+2 execution (108% of next_open sharpe) |
| parameter_stability | PASS | 100% of neighbours keep a positive Sharpe |
| base_cost_sharpe | PASS | base cost sharpe 1.22 vs threshold 0.00 |
| min_trades | PASS | 3455 trades vs minimum 30 |
| dsr | PASS | DSR 0.972 vs minimum 0.95 |
| pbo | FAIL | PBO 0.711 vs maximum 0.30 |

**Gates passed:** 6/8  •  **Overall:** FAIL
