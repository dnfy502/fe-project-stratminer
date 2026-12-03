# Verification Scorecard — t1-fuse_v3_rp_lo_exp2-6c2bca9533a3

- **Strategy:** fuse_v3_rp_lo_exp2
- **Family:** synthesis_ext
- **Rebalance / top-n:** M / 34

## Verdict: FAIL

| Statistic | Value |
| --- | --- |
| Deflated Sharpe Ratio (DSR) | 0.997 |
| Effective trials ($N_{\text{eff}}$) | 2.00 |
| CSCV PBO | 0.441 |
| Causality Gate | PASS |

## Cost Sensitivity

| Profile | CAGR | Sharpe | MaxDD | Turnover | Trades |
| --- | --- | --- | --- | --- | --- |
| `gross` | 16.3% | 1.89 | -14.9% | 3.10 | 548 |
| `statutory` | 15.3% | 1.79 | -14.9% | 3.09 | 546 |
| `base` | 13.3% | 1.57 | -15.2% | 3.08 | 550 |
| `stress` | 11.2% | 1.34 | -15.6% | 3.06 | 542 |

## Top-5% Best Trades Trimmed Comparison

| Metric | Base (full) | Trimmed top-5% |
| --- | --- | --- |
| CAGR | 13.3% | 6.5% |
| Sharpe | 1.57 | 0.82 |
| Profit Factor | 2.68 | 1.15 |
| Win Rate | 68.5% | 56.6% |

## Execution Delay

| Fill mode | CAGR | Sharpe | MaxDD |
| --- | --- | --- | --- |
| `next_open` | 13.3% | 1.57 | -15.2% |
| `next_close` | 13.5% | 1.59 | -14.5% |
| `t2_open` | 13.2% | 1.54 | -16.0% |

## Regime Breakdown

| Year | CAGR | Sharpe | MaxDD | Days |
| --- | --- | --- | --- | --- |
| 2020 | 10.0% | 1.04 | -15.2% | 250 |
| 2021 | 11.5% | 1.66 | -5.9% | 248 |
| 2022 | 3.3% | 0.48 | -6.0% | 248 |
| 2023 | 30.2% | 3.07 | -4.5% | 245 |

| Regime | CAGR | Sharpe | MaxDD | Days |
| --- | --- | --- | --- | --- |
| bull | 21.5% | 2.57 | -6.5% | 786 |
| bear_sideways | -14.0% | -1.53 | -13.2% | 202 |

## Full Gate Checklist

| Gate | Status | Summary |
| --- | --- | --- |
| causality_perturbation | PASS | pre-cutoff signals are invariant to future data corruption |
| trim_top_trades | PASS | edge survives removing top 28/550 trades (sharpe 0.82) |
| execution_delay | PASS | edge survives T+2 execution (98% of next_open sharpe) |
| parameter_stability | PASS | 100% of neighbours keep a positive Sharpe |
| base_cost_sharpe | PASS | base cost sharpe 1.57 vs threshold 0.00 |
| min_trades | PASS | 550 trades vs minimum 30 |
| min_exposure | PASS | exposure 55% / active days 100% vs minimum 55% |
| temporal_stability | PASS | dominant year 2023 carries 52% of gains; 100% of years positive |
| dsr | PASS | DSR 0.997 vs minimum 0.95 |
| pbo | FAIL | PBO 0.441 vs maximum 0.30 |

**Gates passed:** 9/10  •  **Overall:** FAIL
