# Verification Scorecard — t1-rlv_ir_core_v1-38e773991526

- **Strategy:** rlv_ir_core_v1
- **Family:** rel_lowvol
- **Rebalance / top-n:** M / 16

## Verdict: FAIL

| Statistic | Value |
| --- | --- |
| Deflated Sharpe Ratio (DSR) | 0.872 |
| Effective trials ($N_{\text{eff}}$) | 2.00 |
| CSCV PBO | 0.522 |
| Causality Gate | PASS |

## Cost Sensitivity

| Profile | CAGR | Sharpe | MaxDD | Turnover | Trades |
| --- | --- | --- | --- | --- | --- |
| `gross` | 17.9% | 1.11 | -35.3% | 4.02 | 485 |
| `statutory` | 16.5% | 1.03 | -35.4% | 4.04 | 487 |
| `base` | 12.6% | 0.82 | -35.8% | 4.04 | 495 |
| `stress` | 9.0% | 0.62 | -36.2% | 4.03 | 471 |

## Top-5% Best Trades Trimmed Comparison

| Metric | Base (full) | Trimmed top-5% |
| --- | --- | --- |
| CAGR | 12.6% | 2.3% |
| Sharpe | 0.82 | 0.22 |
| Profit Factor | 1.88 | 1.04 |
| Win Rate | 59.6% | 54.0% |

## Execution Delay

| Fill mode | CAGR | Sharpe | MaxDD |
| --- | --- | --- | --- |
| `next_open` | 12.6% | 0.82 | -35.8% |
| `next_close` | 10.3% | 0.69 | -35.1% |
| `t2_open` | 11.6% | 0.77 | -35.3% |

## Regime Breakdown

| Year | CAGR | Sharpe | MaxDD | Days |
| --- | --- | --- | --- | --- |
| 2020 | -1.8% | 0.05 | -35.8% | 250 |
| 2021 | 32.4% | 2.24 | -9.2% | 248 |
| 2022 | -4.8% | -0.27 | -19.9% | 248 |
| 2023 | 30.3% | 3.04 | -6.4% | 245 |

| Regime | CAGR | Sharpe | MaxDD | Days |
| --- | --- | --- | --- | --- |
| bull | 27.1% | 2.10 | -11.4% | 786 |
| bear_sideways | -29.9% | -1.19 | -33.8% | 202 |

## Full Gate Checklist

| Gate | Status | Summary |
| --- | --- | --- |
| causality_perturbation | PASS | pre-cutoff signals are invariant to future data corruption |
| trim_top_trades | FAIL | edge collapses without top 25/495 trades (sharpe 0.22) |
| execution_delay | PASS | edge survives T+2 execution (94% of next_open sharpe) |
| base_cost_sharpe | PASS | base cost sharpe 0.82 vs threshold 0.00 |
| min_trades | PASS | 495 trades vs minimum 30 |
| min_exposure | PASS | exposure 85% / active days 98% vs minimum 55% |
| temporal_stability | FAIL | dominant year 2021 carries 52% of gains; 50% of years positive |
| dsr | FAIL | DSR 0.872 vs minimum 0.95 |
| pbo | FAIL | PBO 0.522 vs maximum 0.30 |

**Gates passed:** 5/9  •  **Overall:** FAIL
