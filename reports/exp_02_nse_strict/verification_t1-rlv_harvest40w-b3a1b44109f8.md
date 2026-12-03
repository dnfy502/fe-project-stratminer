# Verification Scorecard — t1-rlv_harvest40w-b3a1b44109f8

- **Strategy:** rlv_harvest40w
- **Family:** rel_lowvol
- **Rebalance / top-n:** W / 40

## Verdict: FAIL

| Statistic | Value |
| --- | --- |
| Deflated Sharpe Ratio (DSR) | 0.738 |
| Effective trials ($N_{\text{eff}}$) | 2.00 |
| CSCV PBO | 0.576 |
| Causality Gate | PASS |

## Cost Sensitivity

| Profile | CAGR | Sharpe | MaxDD | Turnover | Trades |
| --- | --- | --- | --- | --- | --- |
| `gross` | 15.3% | 1.03 | -34.5% | 6.96 | 4169 |
| `statutory` | 11.4% | 0.79 | -34.9% | 7.06 | 4229 |
| `base` | 6.6% | 0.50 | -34.9% | 7.10 | 3926 |
| `stress` | 0.7% | 0.12 | -35.3% | 7.30 | 3980 |

## Top-5% Best Trades Trimmed Comparison

| Metric | Base (full) | Trimmed top-5% |
| --- | --- | --- |
| CAGR | 6.6% | -9.8% |
| Sharpe | 0.50 | -0.63 |
| Profit Factor | 1.26 | 0.88 |
| Win Rate | 36.1% | 53.2% |

## Execution Delay

| Fill mode | CAGR | Sharpe | MaxDD |
| --- | --- | --- | --- |
| `next_open` | 6.6% | 0.50 | -34.9% |
| `next_close` | 5.3% | 0.43 | -34.2% |
| `t2_open` | 7.0% | 0.53 | -33.7% |

## Regime Breakdown

| Year | CAGR | Sharpe | MaxDD | Days |
| --- | --- | --- | --- | --- |
| 2020 | 0.6% | 0.15 | -34.9% | 250 |
| 2021 | 14.5% | 1.25 | -9.3% | 248 |
| 2022 | -3.2% | -0.18 | -16.5% | 248 |
| 2023 | 15.7% | 1.89 | -7.9% | 245 |

| Regime | CAGR | Sharpe | MaxDD | Days |
| --- | --- | --- | --- | --- |
| bull | 18.5% | 1.69 | -12.0% | 786 |
| bear_sideways | -29.7% | -1.24 | -32.6% | 202 |

## Full Gate Checklist

| Gate | Status | Summary |
| --- | --- | --- |
| causality_perturbation | PASS | pre-cutoff signals are invariant to future data corruption |
| trim_top_trades | FAIL | edge collapses without top 197/3926 trades (sharpe -0.63) |
| execution_delay | PASS | edge survives T+2 execution (106% of next_open sharpe) |
| parameter_stability | PASS | 100% of neighbours keep a positive Sharpe |
| base_cost_sharpe | PASS | base cost sharpe 0.50 vs threshold 0.00 |
| min_trades | PASS | 3926 trades vs minimum 30 |
| min_exposure | PASS | exposure 91% / active days 100% vs minimum 55% |
| temporal_stability | PASS | dominant year 2023 carries 50% of gains; 75% of years positive |
| dsr | FAIL | DSR 0.738 vs minimum 0.95 |
| pbo | FAIL | PBO 0.576 vs maximum 0.30 |

**Gates passed:** 7/10  •  **Overall:** FAIL
