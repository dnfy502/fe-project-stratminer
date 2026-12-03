# Verification Scorecard — t1-passive_hist130-a4b342713755

- **Strategy:** passive_hist130
- **Family:** trend_defense
- **Rebalance / top-n:** M / 250

## Verdict: FAIL

| Statistic | Value |
| --- | --- |
| Deflated Sharpe Ratio (DSR) | 0.989 |
| Effective trials ($N_{\text{eff}}$) | 2.00 |
| CSCV PBO | 0.659 |
| Causality Gate | PASS |

## Cost Sensitivity

| Profile | CAGR | Sharpe | MaxDD | Turnover | Trades |
| --- | --- | --- | --- | --- | --- |
| `gross` | 26.3% | 1.62 | -21.0% | 1.56 | 3714 |
| `statutory` | 24.8% | 1.55 | -21.5% | 1.56 | 3748 |
| `base` | 23.1% | 1.45 | -22.3% | 1.56 | 3769 |
| `stress` | 21.3% | 1.36 | -23.2% | 1.55 | 3791 |

## Top-5% Best Trades Trimmed Comparison

| Metric | Base (full) | Trimmed top-5% |
| --- | --- | --- |
| CAGR | 23.1% | 11.8% |
| Sharpe | 1.45 | 0.23 |
| Profit Factor | 3.67 | 2.23 |
| Win Rate | 74.5% | 73.2% |

## Execution Delay

| Fill mode | CAGR | Sharpe | MaxDD |
| --- | --- | --- | --- |
| `next_open` | 23.1% | 1.45 | -22.3% |
| `next_close` | 23.0% | 1.45 | -22.1% |
| `t2_open` | 23.2% | 1.46 | -21.8% |

## Regime Breakdown

| Year | CAGR | Sharpe | MaxDD | Days |
| --- | --- | --- | --- | --- |
| 2020 | 25.6% | 2.10 | -8.6% | 250 |
| 2021 | 35.9% | 1.97 | -10.7% | 248 |
| 2022 | -3.8% | -0.10 | -21.9% | 248 |
| 2023 | 40.0% | 2.74 | -11.7% | 245 |

| Regime | CAGR | Sharpe | MaxDD | Days |
| --- | --- | --- | --- | --- |
| bull | 37.3% | 2.20 | -12.1% | 772 |
| bear_sideways | -17.8% | -1.19 | -19.6% | 216 |

## Full Gate Checklist

| Gate | Status | Summary |
| --- | --- | --- |
| causality_perturbation | PASS | pre-cutoff signals are invariant to future data corruption |
| trim_top_trades | FAIL | edge collapses without top 189/3769 trades (sharpe 0.23) |
| execution_delay | PASS | edge survives T+2 execution (100% of next_open sharpe) |
| parameter_stability | PASS | 100% of neighbours keep a positive Sharpe |
| base_cost_sharpe | PASS | base cost sharpe 1.45 vs threshold 0.00 |
| min_trades | PASS | 3769 trades vs minimum 30 |
| dsr | PASS | DSR 0.989 vs minimum 0.95 |
| pbo | FAIL | PBO 0.659 vs maximum 0.30 |

**Gates passed:** 6/8  •  **Overall:** FAIL
