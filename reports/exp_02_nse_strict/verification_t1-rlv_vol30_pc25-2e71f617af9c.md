# Verification Scorecard — t1-rlv_vol30_pc25-2e71f617af9c

- **Strategy:** rlv_vol30_pc25
- **Family:** rel_lowvol
- **Rebalance / top-n:** M / 30

## Verdict: FAIL

| Statistic | Value |
| --- | --- |
| Deflated Sharpe Ratio (DSR) | 0.979 |
| Effective trials ($N_{\text{eff}}$) | 2.00 |
| CSCV PBO | 0.522 |
| Causality Gate | PASS |

## Cost Sensitivity

| Profile | CAGR | Sharpe | MaxDD | Turnover | Trades |
| --- | --- | --- | --- | --- | --- |
| `gross` | 21.9% | 1.50 | -26.0% | 3.12 | 1000 |
| `statutory` | 20.8% | 1.43 | -26.0% | 3.13 | 1039 |
| `base` | 18.4% | 1.29 | -26.2% | 3.15 | 1048 |
| `stress` | 15.5% | 1.12 | -26.0% | 3.16 | 1020 |

## Top-5% Best Trades Trimmed Comparison

| Metric | Base (full) | Trimmed top-5% |
| --- | --- | --- |
| CAGR | 18.4% | 2.9% |
| Sharpe | 1.29 | 0.28 |
| Profit Factor | 2.36 | 1.05 |
| Win Rate | 51.8% | 55.3% |

## Execution Delay

| Fill mode | CAGR | Sharpe | MaxDD |
| --- | --- | --- | --- |
| `next_open` | 18.4% | 1.29 | -26.2% |
| `next_close` | 18.0% | 1.27 | -25.6% |
| `t2_open` | 19.3% | 1.34 | -25.7% |

## Regime Breakdown

| Year | CAGR | Sharpe | MaxDD | Days |
| --- | --- | --- | --- | --- |
| 2020 | 14.4% | 0.80 | -26.2% | 250 |
| 2021 | 41.5% | 2.90 | -9.5% | 248 |
| 2022 | -0.4% | 0.04 | -17.7% | 248 |
| 2023 | 22.1% | 2.50 | -6.0% | 245 |

| Regime | CAGR | Sharpe | MaxDD | Days |
| --- | --- | --- | --- | --- |
| bull | 28.4% | 2.36 | -11.6% | 786 |
| bear_sideways | -14.2% | -0.58 | -24.1% | 202 |

## Full Gate Checklist

| Gate | Status | Summary |
| --- | --- | --- |
| causality_perturbation | PASS | pre-cutoff signals are invariant to future data corruption |
| trim_top_trades | FAIL | edge collapses without top 53/1048 trades (sharpe 0.28) |
| execution_delay | PASS | edge survives T+2 execution (104% of next_open sharpe) |
| parameter_stability | PASS | 100% of neighbours keep a positive Sharpe |
| base_cost_sharpe | PASS | base cost sharpe 1.29 vs threshold 0.00 |
| min_trades | PASS | 1048 trades vs minimum 30 |
| min_exposure | PASS | exposure 93% / active days 100% vs minimum 55% |
| temporal_stability | PASS | dominant year 2021 carries 51% of gains; 75% of years positive |
| dsr | PASS | DSR 0.979 vs minimum 0.95 |
| pbo | FAIL | PBO 0.522 vs maximum 0.30 |

**Gates passed:** 8/10  •  **Overall:** FAIL
