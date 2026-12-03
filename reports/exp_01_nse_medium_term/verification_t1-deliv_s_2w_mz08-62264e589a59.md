# Verification Scorecard — t1-deliv_s_2w_mz08-62264e589a59

- **Strategy:** deliv_s_2w_mz08
- **Family:** delivery_flow
- **Rebalance / top-n:** 2W / 12

## Verdict: FAIL

| Statistic | Value |
| --- | --- |
| Deflated Sharpe Ratio (DSR) | 0.993 |
| Effective trials ($N_{\text{eff}}$) | 2.00 |
| CSCV PBO | 0.545 |
| Causality Gate | PASS |

## Cost Sensitivity

| Profile | CAGR | Sharpe | MaxDD | Turnover | Trades |
| --- | --- | --- | --- | --- | --- |
| `gross` | 28.7% | 1.74 | -17.3% | 3.55 | 496 |
| `statutory` | 27.7% | 1.69 | -17.8% | 3.55 | 496 |
| `base` | 25.0% | 1.55 | -18.5% | 3.53 | 496 |
| `stress` | 22.3% | 1.40 | -20.0% | 3.51 | 494 |

## Top-5% Best Trades Trimmed Comparison

| Metric | Base (full) | Trimmed top-5% |
| --- | --- | --- |
| CAGR | 25.0% | 7.0% |
| Sharpe | 1.55 | 0.53 |
| Profit Factor | 2.84 | 1.11 |
| Win Rate | 72.6% | 42.7% |

## Execution Delay

| Fill mode | CAGR | Sharpe | MaxDD |
| --- | --- | --- | --- |
| `next_open` | 25.0% | 1.55 | -18.5% |
| `next_close` | 23.9% | 1.49 | -19.1% |
| `t2_open` | 23.7% | 1.48 | -19.3% |

## Regime Breakdown

| Year | CAGR | Sharpe | MaxDD | Days |
| --- | --- | --- | --- | --- |
| 2020 | 22.6% | 2.28 | -5.4% | 250 |
| 2021 | 40.8% | 2.04 | -11.5% | 248 |
| 2022 | 2.6% | 0.23 | -18.5% | 248 |
| 2023 | 38.3% | 2.57 | -11.4% | 245 |

| Regime | CAGR | Sharpe | MaxDD | Days |
| --- | --- | --- | --- | --- |
| bull | 35.1% | 2.05 | -13.2% | 772 |
| bear_sideways | -6.9% | -0.41 | -16.2% | 216 |

## Full Gate Checklist

| Gate | Status | Summary |
| --- | --- | --- |
| causality_perturbation | PASS | pre-cutoff signals are invariant to future data corruption |
| trim_top_trades | PASS | edge survives removing top 25/496 trades (sharpe 0.53) |
| execution_delay | PASS | edge survives T+2 execution (96% of next_open sharpe) |
| parameter_stability | PASS | 100% of neighbours keep a positive Sharpe |
| base_cost_sharpe | PASS | base cost sharpe 1.55 vs threshold 0.00 |
| min_trades | PASS | 496 trades vs minimum 30 |
| dsr | PASS | DSR 0.993 vs minimum 0.95 |
| pbo | FAIL | PBO 0.545 vs maximum 0.30 |

**Gates passed:** 7/8  •  **Overall:** FAIL
