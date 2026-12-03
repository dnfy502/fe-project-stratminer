# Verification Scorecard — t1-deliv_broad40-148203a7b990

- **Strategy:** deliv_broad40
- **Family:** delivery_flow
- **Rebalance / top-n:** M / 40

## Verdict: FAIL

| Statistic | Value |
| --- | --- |
| Deflated Sharpe Ratio (DSR) | 0.851 |
| Effective trials ($N_{\text{eff}}$) | 2.00 |
| CSCV PBO | 0.764 |
| Causality Gate | PASS |

## Cost Sensitivity

| Profile | CAGR | Sharpe | MaxDD | Turnover | Trades |
| --- | --- | --- | --- | --- | --- |
| `gross` | 13.4% | 1.06 | -22.9% | 3.60 | 854 |
| `statutory` | 12.2% | 0.98 | -23.5% | 3.57 | 852 |
| `base` | 9.4% | 0.78 | -25.0% | 3.54 | 847 |
| `stress` | 7.2% | 0.62 | -26.3% | 3.50 | 850 |

## Top-5% Best Trades Trimmed Comparison

| Metric | Base (full) | Trimmed top-5% |
| --- | --- | --- |
| CAGR | 9.4% | 2.1% |
| Sharpe | 0.78 | 0.08 |
| Profit Factor | 1.66 | 1.13 |
| Win Rate | 64.9% | 63.1% |

## Execution Delay

| Fill mode | CAGR | Sharpe | MaxDD |
| --- | --- | --- | --- |
| `next_open` | 9.4% | 0.78 | -25.0% |
| `next_close` | 11.0% | 0.89 | -23.0% |
| `t2_open` | 9.0% | 0.75 | -22.5% |

## Regime Breakdown

| Year | CAGR | Sharpe | MaxDD | Days |
| --- | --- | --- | --- | --- |
| 2020 | 0.0% | 0.00 | 0.0% | 250 |
| 2021 | 23.4% | 1.52 | -11.7% | 248 |
| 2022 | -11.2% | -0.59 | -22.2% | 248 |
| 2023 | 31.3% | 2.68 | -8.1% | 245 |

| Regime | CAGR | Sharpe | MaxDD | Days |
| --- | --- | --- | --- | --- |
| bull | 17.3% | 1.38 | -13.6% | 772 |
| bear_sideways | -15.7% | -1.13 | -17.3% | 216 |

## Full Gate Checklist

| Gate | Status | Summary |
| --- | --- | --- |
| causality_perturbation | PASS | pre-cutoff signals are invariant to future data corruption |
| trim_top_trades | FAIL | edge collapses without top 43/847 trades (sharpe 0.08) |
| execution_delay | PASS | edge survives T+2 execution (97% of next_open sharpe) |
| parameter_stability | PASS | 100% of neighbours keep a positive Sharpe |
| base_cost_sharpe | PASS | base cost sharpe 0.78 vs threshold 0.00 |
| min_trades | PASS | 847 trades vs minimum 30 |
| dsr | FAIL | DSR 0.851 vs minimum 0.95 |
| pbo | FAIL | PBO 0.764 vs maximum 0.30 |

**Gates passed:** 5/8  •  **Overall:** FAIL
