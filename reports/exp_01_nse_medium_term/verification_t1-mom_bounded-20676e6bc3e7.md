# Verification Scorecard — t1-mom_bounded-20676e6bc3e7

- **Strategy:** mom_bounded
- **Family:** portfolio_opt
- **Rebalance / top-n:** M / 40

## Verdict: FAIL

| Statistic | Value |
| --- | --- |
| Deflated Sharpe Ratio (DSR) | 0.967 |
| Effective trials ($N_{\text{eff}}$) | 2.00 |
| CSCV PBO | 0.642 |
| Causality Gate | PASS |

## Cost Sensitivity

| Profile | CAGR | Sharpe | MaxDD | Turnover | Trades |
| --- | --- | --- | --- | --- | --- |
| `gross` | 18.0% | 1.56 | -12.7% | 3.42 | 1098 |
| `statutory` | 16.7% | 1.46 | -13.5% | 3.40 | 1101 |
| `base` | 13.9% | 1.23 | -14.9% | 3.38 | 1098 |
| `stress` | 11.0% | 1.00 | -17.8% | 3.34 | 1101 |

## Top-5% Best Trades Trimmed Comparison

| Metric | Base (full) | Trimmed top-5% |
| --- | --- | --- |
| CAGR | 13.9% | 5.3% |
| Sharpe | 1.23 | 0.23 |
| Profit Factor | 2.07 | 1.38 |
| Win Rate | 56.4% | 54.1% |

## Execution Delay

| Fill mode | CAGR | Sharpe | MaxDD |
| --- | --- | --- | --- |
| `next_open` | 13.9% | 1.23 | -14.9% |
| `next_close` | 14.2% | 1.25 | -14.8% |
| `t2_open` | 14.0% | 1.24 | -15.3% |

## Regime Breakdown

| Year | CAGR | Sharpe | MaxDD | Days |
| --- | --- | --- | --- | --- |
| 2020 | 9.8% | 1.69 | -3.8% | 250 |
| 2021 | 16.9% | 1.29 | -11.1% | 248 |
| 2022 | 1.2% | 0.16 | -10.5% | 248 |
| 2023 | 29.6% | 2.16 | -9.6% | 245 |

| Regime | CAGR | Sharpe | MaxDD | Days |
| --- | --- | --- | --- | --- |
| bull | 21.2% | 1.72 | -11.1% | 772 |
| bear_sideways | -9.5% | -1.10 | -10.1% | 216 |

## Full Gate Checklist

| Gate | Status | Summary |
| --- | --- | --- |
| causality_perturbation | PASS | pre-cutoff signals are invariant to future data corruption |
| trim_top_trades | FAIL | edge collapses without top 55/1098 trades (sharpe 0.23) |
| execution_delay | PASS | edge survives T+2 execution (100% of next_open sharpe) |
| parameter_stability | PASS | 100% of neighbours keep a positive Sharpe |
| base_cost_sharpe | PASS | base cost sharpe 1.23 vs threshold 0.00 |
| min_trades | PASS | 1098 trades vs minimum 30 |
| dsr | PASS | DSR 0.967 vs minimum 0.95 |
| pbo | FAIL | PBO 0.642 vs maximum 0.30 |

**Gates passed:** 6/8  •  **Overall:** FAIL
