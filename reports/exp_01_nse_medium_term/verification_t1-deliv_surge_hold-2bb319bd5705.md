# Verification Scorecard — t1-deliv_surge_hold-2bb319bd5705

- **Strategy:** deliv_surge_hold
- **Family:** delivery_flow
- **Rebalance / top-n:** M / 20

## Verdict: FAIL

| Statistic | Value |
| --- | --- |
| Deflated Sharpe Ratio (DSR) | 0.971 |
| Effective trials ($N_{\text{eff}}$) | 2.00 |
| CSCV PBO | 0.770 |
| Causality Gate | PASS |

## Cost Sensitivity

| Profile | CAGR | Sharpe | MaxDD | Turnover | Trades |
| --- | --- | --- | --- | --- | --- |
| `gross` | 21.3% | 1.43 | -19.6% | 3.19 | 436 |
| `statutory` | 20.3% | 1.38 | -19.9% | 3.18 | 437 |
| `base` | 17.8% | 1.23 | -20.7% | 3.15 | 439 |
| `stress` | 16.7% | 1.16 | -20.5% | 3.14 | 442 |

## Top-5% Best Trades Trimmed Comparison

| Metric | Base (full) | Trimmed top-5% |
| --- | --- | --- |
| CAGR | 17.8% | 7.7% |
| Sharpe | 1.23 | 0.27 |
| Profit Factor | 2.50 | 1.61 |
| Win Rate | 63.3% | 61.4% |

## Execution Delay

| Fill mode | CAGR | Sharpe | MaxDD |
| --- | --- | --- | --- |
| `next_open` | 17.8% | 1.23 | -20.7% |
| `next_close` | 18.2% | 1.24 | -19.2% |
| `t2_open` | 25.4% | 1.64 | -17.0% |

## Regime Breakdown

| Year | CAGR | Sharpe | MaxDD | Days |
| --- | --- | --- | --- | --- |
| 2020 | 22.2% | 2.45 | -4.9% | 250 |
| 2021 | 16.3% | 1.03 | -7.6% | 248 |
| 2022 | 1.9% | 0.20 | -20.7% | 248 |
| 2023 | 33.1% | 2.54 | -8.3% | 245 |

| Regime | CAGR | Sharpe | MaxDD | Days |
| --- | --- | --- | --- | --- |
| bull | 28.6% | 1.88 | -9.2% | 772 |
| bear_sideways | -14.5% | -0.97 | -20.4% | 216 |

## Full Gate Checklist

| Gate | Status | Summary |
| --- | --- | --- |
| causality_perturbation | PASS | pre-cutoff signals are invariant to future data corruption |
| trim_top_trades | FAIL | edge collapses without top 22/439 trades (sharpe 0.27) |
| execution_delay | PASS | edge survives T+2 execution (134% of next_open sharpe) |
| parameter_stability | PASS | 100% of neighbours keep a positive Sharpe |
| base_cost_sharpe | PASS | base cost sharpe 1.23 vs threshold 0.00 |
| min_trades | PASS | 439 trades vs minimum 30 |
| dsr | PASS | DSR 0.971 vs minimum 0.95 |
| pbo | FAIL | PBO 0.770 vs maximum 0.30 |

**Gates passed:** 6/8  •  **Overall:** FAIL
