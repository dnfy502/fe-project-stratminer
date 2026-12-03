# Verification Scorecard — t1-lowvol_wide_long-117532bfeb82

- **Strategy:** lowvol_wide_long
- **Family:** trend_defense
- **Rebalance / top-n:** M / 150

## Verdict: FAIL

| Statistic | Value |
| --- | --- |
| Deflated Sharpe Ratio (DSR) | 0.984 |
| Effective trials ($N_{\text{eff}}$) | 2.00 |
| CSCV PBO | 0.711 |
| Causality Gate | PASS |

## Cost Sensitivity

| Profile | CAGR | Sharpe | MaxDD | Turnover | Trades |
| --- | --- | --- | --- | --- | --- |
| `gross` | 24.4% | 1.57 | -21.5% | 2.60 | 2829 |
| `statutory` | 23.1% | 1.50 | -21.7% | 2.60 | 2840 |
| `base` | 20.4% | 1.35 | -22.8% | 2.58 | 2831 |
| `stress` | 17.7% | 1.19 | -24.2% | 2.57 | 2814 |

## Top-5% Best Trades Trimmed Comparison

| Metric | Base (full) | Trimmed top-5% |
| --- | --- | --- |
| CAGR | 20.4% | 9.9% |
| Sharpe | 1.35 | 0.24 |
| Profit Factor | 2.45 | 1.63 |
| Win Rate | 68.2% | 66.6% |

## Execution Delay

| Fill mode | CAGR | Sharpe | MaxDD |
| --- | --- | --- | --- |
| `next_open` | 20.4% | 1.35 | -22.8% |
| `next_close` | 20.9% | 1.38 | -22.0% |
| `t2_open` | 21.4% | 1.40 | -21.8% |

## Regime Breakdown

| Year | CAGR | Sharpe | MaxDD | Days |
| --- | --- | --- | --- | --- |
| 2020 | 19.8% | 1.69 | -7.3% | 250 |
| 2021 | 37.1% | 2.27 | -11.0% | 248 |
| 2022 | -2.2% | -0.01 | -22.1% | 248 |
| 2023 | 31.2% | 2.45 | -11.1% | 245 |

| Regime | CAGR | Sharpe | MaxDD | Days |
| --- | --- | --- | --- | --- |
| bull | 33.6% | 2.17 | -12.2% | 772 |
| bear_sideways | -17.6% | -1.07 | -21.7% | 216 |

## Full Gate Checklist

| Gate | Status | Summary |
| --- | --- | --- |
| causality_perturbation | PASS | pre-cutoff signals are invariant to future data corruption |
| trim_top_trades | FAIL | edge collapses without top 142/2831 trades (sharpe 0.24) |
| execution_delay | PASS | edge survives T+2 execution (104% of next_open sharpe) |
| parameter_stability | PASS | 100% of neighbours keep a positive Sharpe |
| base_cost_sharpe | PASS | base cost sharpe 1.35 vs threshold 0.00 |
| min_trades | PASS | 2831 trades vs minimum 30 |
| dsr | PASS | DSR 0.984 vs minimum 0.95 |
| pbo | FAIL | PBO 0.711 vs maximum 0.30 |

**Gates passed:** 6/8  •  **Overall:** FAIL
