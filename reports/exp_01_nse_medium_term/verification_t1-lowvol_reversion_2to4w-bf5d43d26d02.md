# Verification Scorecard — t1-lowvol_reversion_2to4w-bf5d43d26d02

- **Strategy:** lowvol_reversion_2to4w
- **Family:** mean_reversion
- **Rebalance / top-n:** W / 20

## Verdict: FAIL

| Statistic | Value |
| --- | --- |
| Deflated Sharpe Ratio (DSR) | 0.407 |
| Effective trials ($N_{\text{eff}}$) | 2.00 |
| CSCV PBO | 0.764 |
| Causality Gate | PASS |

## Cost Sensitivity

| Profile | CAGR | Sharpe | MaxDD | Turnover | Trades |
| --- | --- | --- | --- | --- | --- |
| `gross` | 5.8% | 0.96 | -8.2% | 7.16 | 780 |
| `statutory` | 3.9% | 0.66 | -10.2% | 7.08 | 790 |
| `base` | 0.5% | 0.12 | -13.8% | 6.92 | 785 |
| `stress` | -2.7% | -0.43 | -19.0% | 6.77 | 778 |

## Top-5% Best Trades Trimmed Comparison

| Metric | Base (full) | Trimmed top-5% |
| --- | --- | --- |
| CAGR | 0.5% | -5.4% |
| Sharpe | 0.12 | -0.57 |
| Profit Factor | 1.04 | 0.67 |
| Win Rate | 47.3% | 44.4% |

## Execution Delay

| Fill mode | CAGR | Sharpe | MaxDD |
| --- | --- | --- | --- |
| `next_open` | 0.5% | 0.12 | -13.8% |
| `next_close` | -0.4% | -0.03 | -16.8% |
| `t2_open` | -0.2% | -0.01 | -15.9% |

## Regime Breakdown

| Year | CAGR | Sharpe | MaxDD | Days |
| --- | --- | --- | --- | --- |
| 2020 | 0.9% | 0.37 | -3.0% | 250 |
| 2021 | 1.8% | 0.42 | -3.2% | 248 |
| 2022 | -7.3% | -0.96 | -10.9% | 248 |
| 2023 | 7.4% | 0.97 | -5.0% | 245 |

| Regime | CAGR | Sharpe | MaxDD | Days |
| --- | --- | --- | --- | --- |
| bull | 3.5% | 0.58 | -6.5% | 772 |
| bear_sideways | -10.5% | -2.62 | -9.5% | 216 |

## Full Gate Checklist

| Gate | Status | Summary |
| --- | --- | --- |
| causality_perturbation | PASS | pre-cutoff signals are invariant to future data corruption |
| trim_top_trades | FAIL | edge collapses without top 40/785 trades (sharpe -0.57) |
| execution_delay | FAIL | T+2 execution wipes out the edge (sharpe -0.01) |
| parameter_stability | PASS | 100% of neighbours keep a positive Sharpe |
| base_cost_sharpe | PASS | base cost sharpe 0.12 vs threshold 0.00 |
| min_trades | PASS | 785 trades vs minimum 30 |
| dsr | FAIL | DSR 0.407 vs minimum 0.95 |
| pbo | FAIL | PBO 0.764 vs maximum 0.30 |

**Gates passed:** 4/8  •  **Overall:** FAIL
