# Verification Scorecard — t1-mt_radj_mom_deliv_highprox-8620ba878fe0

- **Strategy:** mt_radj_mom_deliv_highprox
- **Family:** custom_agent
- **Rebalance / top-n:** 2W / 15

## Verdict: FAIL

| Statistic | Value |
| --- | --- |
| Deflated Sharpe Ratio (DSR) | - |
| Effective trials ($N_{\text{eff}}$) | - |
| CSCV PBO | - |
| Causality Gate | PASS |

## Cost Sensitivity

| Profile | CAGR | Sharpe | MaxDD | Turnover | Trades |
| --- | --- | --- | --- | --- | --- |
| `gross` | 25.1% | 1.39 | -23.4% | 9.67 | 797 |
| `statutory` | 22.4% | 1.26 | -24.3% | 9.60 | 797 |
| `base` | 13.8% | 0.83 | -29.5% | 9.31 | 802 |
| `stress` | 5.3% | 0.38 | -40.3% | 9.00 | 801 |

## Top-5% Best Trades Trimmed Comparison

| Metric | Base (full) | Trimmed top-5% |
| --- | --- | --- |
| CAGR | 13.8% | -7.7% |
| Sharpe | 0.83 | -0.13 |
| Profit Factor | 1.36 | 0.87 |
| Win Rate | 52.6% | 50.1% |

## Execution Delay

| Fill mode | CAGR | Sharpe | MaxDD |
| --- | --- | --- | --- |
| `next_open` | 13.8% | 0.83 | -29.5% |
| `next_close` | 15.7% | 0.93 | -27.5% |
| `t2_open` | 16.9% | 0.99 | -26.0% |

## Regime Breakdown

| Year | CAGR | Sharpe | MaxDD | Days |
| --- | --- | --- | --- | --- |
| 2020 | 0.0% | 0.00 | 0.0% | 250 |
| 2021 | 66.8% | 2.52 | -11.4% | 248 |
| 2022 | -16.6% | -0.71 | -27.7% | 248 |
| 2023 | 20.6% | 1.28 | -11.3% | 245 |

| Regime | CAGR | Sharpe | MaxDD | Days |
| --- | --- | --- | --- | --- |
| bull | 27.1% | 1.51 | -16.1% | 772 |
| bear_sideways | -23.9% | -1.35 | -25.0% | 216 |

## Full Gate Checklist

| Gate | Status | Summary |
| --- | --- | --- |
| causality_perturbation | PASS | pre-cutoff signals are invariant to future data corruption |
| trim_top_trades | FAIL | edge collapses without top 41/802 trades (sharpe -0.13) |
| execution_delay | PASS | edge survives T+2 execution (119% of next_open sharpe) |
| parameter_stability | PASS | 100% of neighbours keep a positive Sharpe |
| base_cost_sharpe | PASS | base cost sharpe 0.83 vs threshold 0.00 |
| min_trades | PASS | 802 trades vs minimum 30 |

**Gates passed:** 5/6  •  **Overall:** FAIL
