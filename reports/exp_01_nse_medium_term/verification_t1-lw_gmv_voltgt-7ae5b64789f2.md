# Verification Scorecard — t1-lw_gmv_voltgt-7ae5b64789f2

- **Strategy:** lw_gmv_voltgt
- **Family:** portfolio_opt
- **Rebalance / top-n:** M / 50

## Verdict: FAIL

| Statistic | Value |
| --- | --- |
| Deflated Sharpe Ratio (DSR) | 0.956 |
| Effective trials ($N_{\text{eff}}$) | 2.00 |
| CSCV PBO | 0.742 |
| Causality Gate | PASS |

## Cost Sensitivity

| Profile | CAGR | Sharpe | MaxDD | Turnover | Trades |
| --- | --- | --- | --- | --- | --- |
| `gross` | 15.0% | 1.36 | -15.9% | 3.01 | 816 |
| `statutory` | 13.9% | 1.27 | -16.7% | 3.00 | 822 |
| `base` | 11.8% | 1.10 | -17.7% | 2.99 | 819 |
| `stress` | 9.6% | 0.91 | -19.1% | 2.98 | 817 |

## Top-5% Best Trades Trimmed Comparison

| Metric | Base (full) | Trimmed top-5% |
| --- | --- | --- |
| CAGR | 11.8% | 4.6% |
| Sharpe | 1.10 | 0.16 |
| Profit Factor | 2.40 | 1.50 |
| Win Rate | 63.2% | 61.3% |

## Execution Delay

| Fill mode | CAGR | Sharpe | MaxDD |
| --- | --- | --- | --- |
| `next_open` | 11.8% | 1.10 | -17.7% |
| `next_close` | 11.5% | 1.07 | -17.7% |
| `t2_open` | 11.5% | 1.07 | -17.7% |

## Regime Breakdown

| Year | CAGR | Sharpe | MaxDD | Days |
| --- | --- | --- | --- | --- |
| 2020 | 14.5% | 1.88 | -3.4% | 250 |
| 2021 | 13.4% | 1.08 | -9.8% | 248 |
| 2022 | -4.4% | -0.27 | -14.4% | 248 |
| 2023 | 26.0% | 2.88 | -6.0% | 245 |

| Regime | CAGR | Sharpe | MaxDD | Days |
| --- | --- | --- | --- | --- |
| bull | 18.7% | 1.64 | -10.6% | 772 |
| bear_sideways | -10.7% | -1.05 | -11.8% | 216 |

## Full Gate Checklist

| Gate | Status | Summary |
| --- | --- | --- |
| causality_perturbation | PASS | pre-cutoff signals are invariant to future data corruption |
| trim_top_trades | FAIL | edge collapses without top 41/819 trades (sharpe 0.16) |
| execution_delay | PASS | edge survives T+2 execution (97% of next_open sharpe) |
| parameter_stability | PASS | 100% of neighbours keep a positive Sharpe |
| base_cost_sharpe | PASS | base cost sharpe 1.10 vs threshold 0.00 |
| min_trades | PASS | 819 trades vs minimum 30 |
| dsr | PASS | DSR 0.956 vs minimum 0.95 |
| pbo | FAIL | PBO 0.742 vs maximum 0.30 |

**Gates passed:** 6/8  •  **Overall:** FAIL
