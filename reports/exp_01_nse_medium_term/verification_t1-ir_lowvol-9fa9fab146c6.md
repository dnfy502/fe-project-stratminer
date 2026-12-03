# Verification Scorecard — t1-ir_lowvol-9fa9fab146c6

- **Strategy:** ir_lowvol
- **Family:** portfolio_opt
- **Rebalance / top-n:** M / 25

## Verdict: FAIL

| Statistic | Value |
| --- | --- |
| Deflated Sharpe Ratio (DSR) | 0.986 |
| Effective trials ($N_{\text{eff}}$) | 2.00 |
| CSCV PBO | 0.754 |
| Causality Gate | PASS |

## Cost Sensitivity

| Profile | CAGR | Sharpe | MaxDD | Turnover | Trades |
| --- | --- | --- | --- | --- | --- |
| `gross` | 16.4% | 1.65 | -17.0% | 2.49 | 533 |
| `statutory` | 15.5% | 1.57 | -17.8% | 2.48 | 531 |
| `base` | 13.5% | 1.38 | -19.5% | 2.47 | 530 |
| `stress` | 11.5% | 1.19 | -21.3% | 2.46 | 533 |

## Top-5% Best Trades Trimmed Comparison

| Metric | Base (full) | Trimmed top-5% |
| --- | --- | --- |
| CAGR | 13.5% | 6.2% |
| Sharpe | 1.38 | 0.26 |
| Profit Factor | 2.86 | 1.77 |
| Win Rate | 64.2% | 62.2% |

## Execution Delay

| Fill mode | CAGR | Sharpe | MaxDD |
| --- | --- | --- | --- |
| `next_open` | 13.5% | 1.38 | -19.5% |
| `next_close` | 14.4% | 1.46 | -18.5% |
| `t2_open` | 14.4% | 1.46 | -18.3% |

## Regime Breakdown

| Year | CAGR | Sharpe | MaxDD | Days |
| --- | --- | --- | --- | --- |
| 2020 | 0.0% | 0.00 | 0.0% | 250 |
| 2021 | 26.2% | 2.18 | -10.1% | 248 |
| 2022 | -4.7% | -0.33 | -17.9% | 248 |
| 2023 | 38.4% | 3.48 | -5.3% | 245 |

| Regime | CAGR | Sharpe | MaxDD | Days |
| --- | --- | --- | --- | --- |
| bull | 19.9% | 1.95 | -12.8% | 772 |
| bear_sideways | -7.5% | -0.80 | -9.1% | 216 |

## Full Gate Checklist

| Gate | Status | Summary |
| --- | --- | --- |
| causality_perturbation | PASS | pre-cutoff signals are invariant to future data corruption |
| trim_top_trades | FAIL | edge collapses without top 27/530 trades (sharpe 0.26) |
| execution_delay | PASS | edge survives T+2 execution (105% of next_open sharpe) |
| parameter_stability | PASS | 100% of neighbours keep a positive Sharpe |
| base_cost_sharpe | PASS | base cost sharpe 1.38 vs threshold 0.00 |
| min_trades | PASS | 530 trades vs minimum 30 |
| dsr | PASS | DSR 0.986 vs minimum 0.95 |
| pbo | FAIL | PBO 0.754 vs maximum 0.30 |

**Gates passed:** 6/8  •  **Overall:** FAIL
