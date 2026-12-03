# Verification Scorecard — t1-diag_advband-ccda882eb020

- **Strategy:** diag_advband
- **Family:** delivery_flow
- **Rebalance / top-n:** W / 18

## Verdict: FAIL

| Statistic | Value |
| --- | --- |
| Deflated Sharpe Ratio (DSR) | 0.843 |
| Effective trials ($N_{\text{eff}}$) | 2.00 |
| CSCV PBO | 0.694 |
| Causality Gate | PASS |

## Cost Sensitivity

| Profile | CAGR | Sharpe | MaxDD | Turnover | Trades |
| --- | --- | --- | --- | --- | --- |
| `gross` | 21.4% | 1.38 | -24.6% | 11.54 | 1585 |
| `statutory` | 18.0% | 1.18 | -25.6% | 11.42 | 1576 |
| `base` | 10.4% | 0.75 | -28.5% | 11.15 | 1575 |
| `stress` | 3.3% | 0.29 | -35.1% | 10.79 | 1564 |

## Top-5% Best Trades Trimmed Comparison

| Metric | Base (full) | Trimmed top-5% |
| --- | --- | --- |
| CAGR | 10.4% | -9.4% |
| Sharpe | 0.75 | -0.20 |
| Profit Factor | 1.34 | 0.81 |
| Win Rate | 55.3% | 52.9% |

## Execution Delay

| Fill mode | CAGR | Sharpe | MaxDD |
| --- | --- | --- | --- |
| `next_open` | 10.4% | 0.75 | -28.5% |
| `next_close` | 12.8% | 0.90 | -25.9% |
| `t2_open` | 9.9% | 0.71 | -29.3% |

## Regime Breakdown

| Year | CAGR | Sharpe | MaxDD | Days |
| --- | --- | --- | --- | --- |
| 2020 | 15.2% | 1.91 | -4.4% | 250 |
| 2021 | 6.9% | 0.47 | -13.4% | 248 |
| 2022 | -10.4% | -0.47 | -27.7% | 248 |
| 2023 | 34.8% | 2.73 | -9.2% | 245 |

| Regime | CAGR | Sharpe | MaxDD | Days |
| --- | --- | --- | --- | --- |
| bull | 21.3% | 1.39 | -13.4% | 772 |
| bear_sideways | -22.0% | -1.61 | -21.7% | 216 |

## Full Gate Checklist

| Gate | Status | Summary |
| --- | --- | --- |
| causality_perturbation | PASS | pre-cutoff signals are invariant to future data corruption |
| trim_top_trades | FAIL | edge collapses without top 79/1575 trades (sharpe -0.20) |
| execution_delay | PASS | edge survives T+2 execution (94% of next_open sharpe) |
| parameter_stability | PASS | 100% of neighbours keep a positive Sharpe |
| base_cost_sharpe | PASS | base cost sharpe 0.75 vs threshold 0.00 |
| min_trades | PASS | 1575 trades vs minimum 30 |
| dsr | FAIL | DSR 0.843 vs minimum 0.95 |
| pbo | FAIL | PBO 0.694 vs maximum 0.30 |

**Gates passed:** 5/8  •  **Overall:** FAIL
