# Verification Scorecard — t1-e2c_eq_longhold-cd836df23e0c

- **Strategy:** e2c_eq_longhold
- **Family:** exp2_crisis
- **Rebalance / top-n:** M / 36

## Verdict: FAIL

| Statistic | Value |
| --- | --- |
| Deflated Sharpe Ratio (DSR) | 0.977 |
| Effective trials ($N_{\text{eff}}$) | 2.00 |
| CSCV PBO | 0.669 |
| Causality Gate | PASS |

## Cost Sensitivity

| Profile | CAGR | Sharpe | MaxDD | Turnover | Trades |
| --- | --- | --- | --- | --- | --- |
| `gross` | 17.6% | 1.37 | -21.7% | 1.46 | 628 |
| `statutory` | 17.0% | 1.32 | -22.3% | 1.46 | 628 |
| `base` | 15.6% | 1.23 | -23.2% | 1.47 | 636 |
| `stress` | 13.8% | 1.10 | -24.5% | 1.47 | 626 |

## Top-5% Best Trades Trimmed Comparison

| Metric | Base (full) | Trimmed top-5% |
| --- | --- | --- |
| CAGR | 15.6% | 5.2% |
| Sharpe | 1.23 | 0.47 |
| Profit Factor | 2.69 | 1.09 |
| Win Rate | 71.5% | 56.7% |

## Execution Delay

| Fill mode | CAGR | Sharpe | MaxDD |
| --- | --- | --- | --- |
| `next_open` | 15.6% | 1.23 | -23.2% |
| `next_close` | 15.1% | 1.19 | -23.7% |
| `t2_open` | 15.1% | 1.19 | -24.0% |

## Regime Breakdown

| Year | CAGR | Sharpe | MaxDD | Days |
| --- | --- | --- | --- | --- |
| 2020 | 13.9% | 1.19 | -17.1% | 250 |
| 2021 | 33.2% | 2.26 | -10.2% | 248 |
| 2022 | -11.5% | -0.85 | -16.5% | 248 |
| 2023 | 33.3% | 2.52 | -8.8% | 245 |

| Regime | CAGR | Sharpe | MaxDD | Days |
| --- | --- | --- | --- | --- |
| bull | 25.8% | 1.95 | -15.6% | 786 |
| bear_sideways | -17.3% | -1.33 | -15.7% | 202 |

## Full Gate Checklist

| Gate | Status | Summary |
| --- | --- | --- |
| causality_perturbation | PASS | pre-cutoff signals are invariant to future data corruption |
| trim_top_trades | FAIL | edge collapses without top 32/636 trades (sharpe 0.47) |
| execution_delay | PASS | edge survives T+2 execution (97% of next_open sharpe) |
| parameter_stability | PASS | 100% of neighbours keep a positive Sharpe |
| base_cost_sharpe | PASS | base cost sharpe 1.23 vs threshold 0.00 |
| min_trades | PASS | 636 trades vs minimum 30 |
| min_exposure | PASS | exposure 69% / active days 98% vs minimum 55% |
| temporal_stability | PASS | dominant year 2021 carries 41% of gains; 75% of years positive |
| dsr | PASS | DSR 0.977 vs minimum 0.95 |
| pbo | FAIL | PBO 0.669 vs maximum 0.30 |

**Gates passed:** 8/10  •  **Overall:** FAIL
