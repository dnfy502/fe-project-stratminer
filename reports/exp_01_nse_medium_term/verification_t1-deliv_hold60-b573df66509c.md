# Verification Scorecard — t1-deliv_hold60-b573df66509c

- **Strategy:** deliv_hold60
- **Family:** delivery_flow
- **Rebalance / top-n:** 2W / 20

## Verdict: FAIL

| Statistic | Value |
| --- | --- |
| Deflated Sharpe Ratio (DSR) | 0.734 |
| Effective trials ($N_{\text{eff}}$) | 3.00 |
| CSCV PBO | 0.772 |
| Causality Gate | PASS |

## Cost Sensitivity

| Profile | CAGR | Sharpe | MaxDD | Turnover | Trades |
| --- | --- | --- | --- | --- | --- |
| `gross` | 12.3% | 0.92 | -26.6% | 3.16 | 702 |
| `statutory` | 11.3% | 0.85 | -27.4% | 3.16 | 703 |
| `base` | 9.3% | 0.72 | -28.9% | 3.13 | 714 |
| `stress` | 7.4% | 0.59 | -30.4% | 3.11 | 700 |

## Top-5% Best Trades Trimmed Comparison

| Metric | Base (full) | Trimmed top-5% |
| --- | --- | --- |
| CAGR | 9.3% | -2.4% |
| Sharpe | 0.72 | -0.07 |
| Profit Factor | 1.72 | 0.85 |
| Win Rate | 60.4% | 58.3% |

## Execution Delay

| Fill mode | CAGR | Sharpe | MaxDD |
| --- | --- | --- | --- |
| `next_open` | 9.3% | 0.72 | -28.9% |
| `next_close` | 9.6% | 0.74 | -27.6% |
| `t2_open` | 10.0% | 0.76 | -25.9% |

## Regime Breakdown

| Year | CAGR | Sharpe | MaxDD | Days |
| --- | --- | --- | --- | --- |
| 2020 | 0.0% | 0.00 | 0.0% | 250 |
| 2021 | 14.4% | 0.92 | -13.8% | 248 |
| 2022 | -5.5% | -0.20 | -24.4% | 248 |
| 2023 | 32.5% | 2.46 | -11.2% | 245 |

| Regime | CAGR | Sharpe | MaxDD | Days |
| --- | --- | --- | --- | --- |
| bull | 18.4% | 1.33 | -14.6% | 772 |
| bear_sideways | -18.8% | -1.35 | -21.5% | 216 |

## Full Gate Checklist

| Gate | Status | Summary |
| --- | --- | --- |
| causality_perturbation | PASS | pre-cutoff signals are invariant to future data corruption |
| trim_top_trades | FAIL | edge collapses without top 36/714 trades (sharpe -0.07) |
| execution_delay | PASS | edge survives T+2 execution (106% of next_open sharpe) |
| parameter_stability | PASS | 100% of neighbours keep a positive Sharpe |
| base_cost_sharpe | PASS | base cost sharpe 0.72 vs threshold 0.00 |
| min_trades | PASS | 714 trades vs minimum 30 |
| dsr | FAIL | DSR 0.734 vs minimum 0.95 |
| pbo | FAIL | PBO 0.772 vs maximum 0.30 |

**Gates passed:** 5/8  •  **Overall:** FAIL
