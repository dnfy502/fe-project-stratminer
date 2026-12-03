# Verification Scorecard — t1-calm_tape_trend-954ae3ca1410

- **Strategy:** calm_tape_trend
- **Family:** trend_defense
- **Rebalance / top-n:** M / 80

## Verdict: FAIL

| Statistic | Value |
| --- | --- |
| Deflated Sharpe Ratio (DSR) | 0.973 |
| Effective trials ($N_{\text{eff}}$) | 2.00 |
| CSCV PBO | 0.723 |
| Causality Gate | PASS |

## Cost Sensitivity

| Profile | CAGR | Sharpe | MaxDD | Turnover | Trades |
| --- | --- | --- | --- | --- | --- |
| `gross` | 19.6% | 1.50 | -21.4% | 3.52 | 1602 |
| `statutory` | 18.3% | 1.41 | -22.2% | 3.52 | 1627 |
| `base` | 15.5% | 1.23 | -23.2% | 3.50 | 1627 |
| `stress` | 12.8% | 1.03 | -24.7% | 3.47 | 1607 |

## Top-5% Best Trades Trimmed Comparison

| Metric | Base (full) | Trimmed top-5% |
| --- | --- | --- |
| CAGR | 15.5% | 5.7% |
| Sharpe | 1.23 | 0.16 |
| Profit Factor | 2.02 | 1.33 |
| Win Rate | 65.9% | 64.1% |

## Execution Delay

| Fill mode | CAGR | Sharpe | MaxDD |
| --- | --- | --- | --- |
| `next_open` | 15.5% | 1.23 | -23.2% |
| `next_close` | 15.8% | 1.24 | -22.0% |
| `t2_open` | 16.4% | 1.28 | -21.6% |

## Regime Breakdown

| Year | CAGR | Sharpe | MaxDD | Days |
| --- | --- | --- | --- | --- |
| 2020 | 17.8% | 1.92 | -5.6% | 250 |
| 2021 | 30.5% | 2.11 | -10.5% | 248 |
| 2022 | -9.3% | -0.50 | -21.4% | 248 |
| 2023 | 27.9% | 2.67 | -6.7% | 245 |

| Regime | CAGR | Sharpe | MaxDD | Days |
| --- | --- | --- | --- | --- |
| bull | 27.0% | 2.07 | -12.7% | 772 |
| bear_sideways | -18.5% | -1.40 | -18.1% | 216 |

## Full Gate Checklist

| Gate | Status | Summary |
| --- | --- | --- |
| causality_perturbation | PASS | pre-cutoff signals are invariant to future data corruption |
| trim_top_trades | FAIL | edge collapses without top 82/1627 trades (sharpe 0.16) |
| execution_delay | PASS | edge survives T+2 execution (105% of next_open sharpe) |
| parameter_stability | PASS | 100% of neighbours keep a positive Sharpe |
| base_cost_sharpe | PASS | base cost sharpe 1.23 vs threshold 0.00 |
| min_trades | PASS | 1627 trades vs minimum 30 |
| dsr | PASS | DSR 0.973 vs minimum 0.95 |
| pbo | FAIL | PBO 0.723 vs maximum 0.30 |

**Gates passed:** 6/8  •  **Overall:** FAIL
