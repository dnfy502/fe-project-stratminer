# Verification Scorecard — t1-e2c_regime_dual-cd09912355b0

- **Strategy:** e2c_regime_dual
- **Family:** exp2_crisis
- **Rebalance / top-n:** M / 18

## Verdict: FAIL

| Statistic | Value |
| --- | --- |
| Deflated Sharpe Ratio (DSR) | 0.593 |
| Effective trials ($N_{\text{eff}}$) | 3.00 |
| CSCV PBO | 0.228 |
| Causality Gate | PASS |

## Cost Sensitivity

| Profile | CAGR | Sharpe | MaxDD | Turnover | Trades |
| --- | --- | --- | --- | --- | --- |
| `gross` | 12.4% | 0.76 | -30.7% | 4.49 | 595 |
| `statutory` | 11.1% | 0.69 | -30.8% | 4.51 | 596 |
| `base` | 7.8% | 0.52 | -30.6% | 4.50 | 593 |
| `stress` | 4.2% | 0.32 | -30.9% | 4.51 | 609 |

## Top-5% Best Trades Trimmed Comparison

| Metric | Base (full) | Trimmed top-5% |
| --- | --- | --- |
| CAGR | 7.8% | -5.8% |
| Sharpe | 0.52 | -0.26 |
| Profit Factor | 1.34 | 0.95 |
| Win Rate | 51.6% | 51.1% |

## Execution Delay

| Fill mode | CAGR | Sharpe | MaxDD |
| --- | --- | --- | --- |
| `next_open` | 7.8% | 0.52 | -30.6% |
| `next_close` | 6.8% | 0.47 | -31.0% |
| `t2_open` | 8.1% | 0.53 | -31.0% |

## Regime Breakdown

| Year | CAGR | Sharpe | MaxDD | Days |
| --- | --- | --- | --- | --- |
| 2020 | 0.7% | 0.15 | -30.6% | 250 |
| 2021 | 29.7% | 1.66 | -11.7% | 248 |
| 2022 | -17.7% | -1.13 | -22.2% | 248 |
| 2023 | 25.7% | 2.28 | -5.7% | 245 |

| Regime | CAGR | Sharpe | MaxDD | Days |
| --- | --- | --- | --- | --- |
| bull | 19.7% | 1.30 | -20.2% | 786 |
| bear_sideways | -29.0% | -1.23 | -28.6% | 202 |

## Full Gate Checklist

| Gate | Status | Summary |
| --- | --- | --- |
| causality_perturbation | PASS | pre-cutoff signals are invariant to future data corruption |
| trim_top_trades | FAIL | edge collapses without top 30/593 trades (sharpe -0.26) |
| execution_delay | PASS | edge survives T+2 execution (103% of next_open sharpe) |
| base_cost_sharpe | PASS | base cost sharpe 0.52 vs threshold 0.00 |
| min_trades | PASS | 593 trades vs minimum 30 |
| min_exposure | PASS | exposure 89% / active days 98% vs minimum 55% |
| temporal_stability | PASS | dominant year 2021 carries 53% of gains; 75% of years positive |
| dsr | FAIL | DSR 0.593 vs minimum 0.95 |
| pbo | PASS | PBO 0.228 vs maximum 0.30 |

**Gates passed:** 7/9  •  **Overall:** FAIL
