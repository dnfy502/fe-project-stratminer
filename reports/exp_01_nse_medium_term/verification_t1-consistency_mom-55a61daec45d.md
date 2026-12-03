# Verification Scorecard — t1-consistency_mom-55a61daec45d

- **Strategy:** consistency_mom
- **Family:** trend_defense
- **Rebalance / top-n:** M / 25

## Verdict: FAIL

| Statistic | Value |
| --- | --- |
| Deflated Sharpe Ratio (DSR) | 0.978 |
| Effective trials ($N_{\text{eff}}$) | 1.00 |
| CSCV PBO | 0.926 |
| Causality Gate | PASS |

## Cost Sensitivity

| Profile | CAGR | Sharpe | MaxDD | Turnover | Trades |
| --- | --- | --- | --- | --- | --- |
| `gross` | 18.6% | 1.23 | -26.5% | 3.07 | 525 |
| `statutory` | 18.1% | 1.20 | -27.2% | 3.06 | 527 |
| `base` | 15.5% | 1.05 | -28.6% | 3.05 | 531 |
| `stress` | 12.8% | 0.89 | -30.1% | 3.01 | 532 |

## Top-5% Best Trades Trimmed Comparison

| Metric | Base (full) | Trimmed top-5% |
| --- | --- | --- |
| CAGR | 15.5% | 4.2% |
| Sharpe | 1.05 | 0.14 |
| Profit Factor | 2.14 | 1.27 |
| Win Rate | 69.1% | 67.5% |

## Execution Delay

| Fill mode | CAGR | Sharpe | MaxDD |
| --- | --- | --- | --- |
| `next_open` | 15.5% | 1.05 | -28.6% |
| `next_close` | 15.8% | 1.06 | -27.1% |
| `t2_open` | 18.1% | 1.21 | -26.0% |

## Regime Breakdown

| Year | CAGR | Sharpe | MaxDD | Days |
| --- | --- | --- | --- | --- |
| 2020 | 0.0% | 0.00 | 0.0% | 250 |
| 2021 | 44.8% | 2.42 | -11.1% | 248 |
| 2022 | -10.3% | -0.39 | -26.5% | 248 |
| 2023 | 37.6% | 2.66 | -8.0% | 245 |

| Regime | CAGR | Sharpe | MaxDD | Days |
| --- | --- | --- | --- | --- |
| bull | 25.5% | 1.71 | -14.9% | 772 |
| bear_sideways | -14.1% | -0.78 | -19.9% | 216 |

## Full Gate Checklist

| Gate | Status | Summary |
| --- | --- | --- |
| causality_perturbation | PASS | pre-cutoff signals are invariant to future data corruption |
| trim_top_trades | FAIL | edge collapses without top 27/531 trades (sharpe 0.14) |
| execution_delay | PASS | edge survives T+2 execution (115% of next_open sharpe) |
| parameter_stability | PASS | 100% of neighbours keep a positive Sharpe |
| base_cost_sharpe | PASS | base cost sharpe 1.05 vs threshold 0.00 |
| min_trades | PASS | 531 trades vs minimum 30 |
| dsr | PASS | DSR 0.978 vs minimum 0.95 |
| pbo | FAIL | PBO 0.926 vs maximum 0.30 |

**Gates passed:** 6/8  •  **Overall:** FAIL
