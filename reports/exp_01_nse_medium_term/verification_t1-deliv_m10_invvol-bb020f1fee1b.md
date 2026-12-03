# Verification Scorecard — t1-deliv_m10_invvol-bb020f1fee1b

- **Strategy:** deliv_m10_invvol
- **Family:** delivery_flow
- **Rebalance / top-n:** M / 10

## Verdict: FAIL

| Statistic | Value |
| --- | --- |
| Deflated Sharpe Ratio (DSR) | 0.991 |
| Effective trials ($N_{\text{eff}}$) | 2.00 |
| CSCV PBO | 0.547 |
| Causality Gate | PASS |

## Cost Sensitivity

| Profile | CAGR | Sharpe | MaxDD | Turnover | Trades |
| --- | --- | --- | --- | --- | --- |
| `gross` | 25.2% | 1.72 | -15.6% | 3.38 | 233 |
| `statutory` | 24.3% | 1.67 | -16.0% | 3.37 | 234 |
| `base` | 21.8% | 1.52 | -17.5% | 3.36 | 233 |
| `stress` | 19.3% | 1.36 | -19.0% | 3.34 | 233 |

## Top-5% Best Trades Trimmed Comparison

| Metric | Base (full) | Trimmed top-5% |
| --- | --- | --- |
| CAGR | 21.8% | 11.5% |
| Sharpe | 1.52 | 0.88 |
| Profit Factor | 3.31 | 1.21 |
| Win Rate | 62.2% | 43.9% |

## Execution Delay

| Fill mode | CAGR | Sharpe | MaxDD |
| --- | --- | --- | --- |
| `next_open` | 21.8% | 1.52 | -17.5% |
| `next_close` | 19.8% | 1.43 | -16.5% |
| `t2_open` | 22.0% | 1.63 | -15.8% |

## Regime Breakdown

| Year | CAGR | Sharpe | MaxDD | Days |
| --- | --- | --- | --- | --- |
| 2020 | 26.7% | 2.52 | -4.1% | 250 |
| 2021 | 25.9% | 1.85 | -7.6% | 248 |
| 2022 | 2.5% | 0.23 | -16.3% | 248 |
| 2023 | 34.9% | 2.34 | -10.3% | 245 |

| Regime | CAGR | Sharpe | MaxDD | Days |
| --- | --- | --- | --- | --- |
| bull | 32.6% | 2.25 | -11.3% | 772 |
| bear_sideways | -10.9% | -0.66 | -17.2% | 216 |

## Full Gate Checklist

| Gate | Status | Summary |
| --- | --- | --- |
| causality_perturbation | PASS | pre-cutoff signals are invariant to future data corruption |
| trim_top_trades | PASS | edge survives removing top 12/233 trades (sharpe 0.88) |
| execution_delay | PASS | edge survives T+2 execution (107% of next_open sharpe) |
| parameter_stability | PASS | 100% of neighbours keep a positive Sharpe |
| base_cost_sharpe | PASS | base cost sharpe 1.52 vs threshold 0.00 |
| min_trades | PASS | 233 trades vs minimum 30 |
| dsr | PASS | DSR 0.991 vs minimum 0.95 |
| pbo | FAIL | PBO 0.547 vs maximum 0.30 |

**Gates passed:** 7/8  •  **Overall:** FAIL
