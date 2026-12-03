# Verification Scorecard — t1-rlv_midflow_m12-fe86ef652376

- **Strategy:** rlv_midflow_m12
- **Family:** rel_lowvol
- **Rebalance / top-n:** M / 12

## Verdict: FAIL

| Statistic | Value |
| --- | --- |
| Deflated Sharpe Ratio (DSR) | 0.962 |
| Effective trials ($N_{\text{eff}}$) | 2.00 |
| CSCV PBO | 0.460 |
| Causality Gate | PASS |

## Cost Sensitivity

| Profile | CAGR | Sharpe | MaxDD | Turnover | Trades |
| --- | --- | --- | --- | --- | --- |
| `gross` | 23.6% | 1.37 | -31.9% | 3.27 | 379 |
| `statutory` | 21.7% | 1.26 | -32.0% | 3.24 | 375 |
| `base` | 18.9% | 1.12 | -32.0% | 3.26 | 384 |
| `stress` | 16.7% | 1.01 | -32.1% | 3.27 | 388 |

## Top-5% Best Trades Trimmed Comparison

| Metric | Base (full) | Trimmed top-5% |
| --- | --- | --- |
| CAGR | 18.9% | 3.9% |
| Sharpe | 1.12 | 0.31 |
| Profit Factor | 2.13 | 1.06 |
| Win Rate | 53.6% | 53.2% |

## Execution Delay

| Fill mode | CAGR | Sharpe | MaxDD |
| --- | --- | --- | --- |
| `next_open` | 18.9% | 1.12 | -32.0% |
| `next_close` | 18.0% | 1.08 | -32.4% |
| `t2_open` | 20.5% | 1.17 | -33.0% |

## Regime Breakdown

| Year | CAGR | Sharpe | MaxDD | Days |
| --- | --- | --- | --- | --- |
| 2020 | 23.1% | 1.08 | -32.0% | 250 |
| 2021 | 32.8% | 1.74 | -12.9% | 248 |
| 2022 | -1.0% | 0.00 | -15.6% | 248 |
| 2023 | 23.5% | 1.84 | -6.8% | 245 |

| Regime | CAGR | Sharpe | MaxDD | Days |
| --- | --- | --- | --- | --- |
| bull | 33.6% | 2.07 | -12.9% | 786 |
| bear_sideways | -24.9% | -1.12 | -28.4% | 202 |

## Full Gate Checklist

| Gate | Status | Summary |
| --- | --- | --- |
| causality_perturbation | PASS | pre-cutoff signals are invariant to future data corruption |
| trim_top_trades | FAIL | edge collapses without top 20/384 trades (sharpe 0.31) |
| execution_delay | PASS | edge survives T+2 execution (104% of next_open sharpe) |
| parameter_stability | PASS | 100% of neighbours keep a positive Sharpe |
| base_cost_sharpe | PASS | base cost sharpe 1.12 vs threshold 0.00 |
| min_trades | PASS | 384 trades vs minimum 30 |
| min_exposure | PASS | exposure 85% / active days 100% vs minimum 55% |
| temporal_stability | PASS | dominant year 2021 carries 40% of gains; 75% of years positive |
| dsr | PASS | DSR 0.962 vs minimum 0.95 |
| pbo | FAIL | PBO 0.460 vs maximum 0.30 |

**Gates passed:** 8/10  •  **Overall:** FAIL
