# Verification Scorecard — t1-deliv_streak-ddd27835f073

- **Strategy:** deliv_streak
- **Family:** delivery_flow
- **Rebalance / top-n:** 2W / 12

## Verdict: FAIL

| Statistic | Value |
| --- | --- |
| Deflated Sharpe Ratio (DSR) | 0.983 |
| Effective trials ($N_{\text{eff}}$) | 2.00 |
| CSCV PBO | 0.545 |
| Causality Gate | PASS |

## Cost Sensitivity

| Profile | CAGR | Sharpe | MaxDD | Turnover | Trades |
| --- | --- | --- | --- | --- | --- |
| `gross` | 24.5% | 1.61 | -27.7% | 3.58 | 474 |
| `statutory` | 23.3% | 1.54 | -28.3% | 3.56 | 483 |
| `base` | 20.7% | 1.39 | -29.6% | 3.54 | 484 |
| `stress` | 18.0% | 1.23 | -31.0% | 3.51 | 483 |

## Top-5% Best Trades Trimmed Comparison

| Metric | Base (full) | Trimmed top-5% |
| --- | --- | --- |
| CAGR | 20.7% | 2.7% |
| Sharpe | 1.39 | 0.26 |
| Profit Factor | 2.48 | 1.05 |
| Win Rate | 71.7% | 42.5% |

## Execution Delay

| Fill mode | CAGR | Sharpe | MaxDD |
| --- | --- | --- | --- |
| `next_open` | 20.7% | 1.39 | -29.6% |
| `next_close` | 21.9% | 1.46 | -29.1% |
| `t2_open` | 21.8% | 1.45 | -28.9% |

## Regime Breakdown

| Year | CAGR | Sharpe | MaxDD | Days |
| --- | --- | --- | --- | --- |
| 2020 | 20.6% | 2.88 | -3.6% | 250 |
| 2021 | 27.5% | 1.45 | -15.3% | 248 |
| 2022 | -7.7% | -0.39 | -24.2% | 248 |
| 2023 | 50.2% | 3.19 | -7.5% | 245 |

| Regime | CAGR | Sharpe | MaxDD | Days |
| --- | --- | --- | --- | --- |
| bull | 32.9% | 2.04 | -19.4% | 772 |
| bear_sideways | -16.1% | -1.25 | -16.8% | 216 |

## Full Gate Checklist

| Gate | Status | Summary |
| --- | --- | --- |
| causality_perturbation | PASS | pre-cutoff signals are invariant to future data corruption |
| trim_top_trades | FAIL | edge collapses without top 25/484 trades (sharpe 0.26) |
| execution_delay | PASS | edge survives T+2 execution (104% of next_open sharpe) |
| parameter_stability | PASS | 100% of neighbours keep a positive Sharpe |
| base_cost_sharpe | PASS | base cost sharpe 1.39 vs threshold 0.00 |
| min_trades | PASS | 484 trades vs minimum 30 |
| dsr | PASS | DSR 0.983 vs minimum 0.95 |
| pbo | FAIL | PBO 0.545 vs maximum 0.30 |

**Gates passed:** 6/8  •  **Overall:** FAIL
