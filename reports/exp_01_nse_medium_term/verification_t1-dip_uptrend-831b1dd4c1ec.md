# Verification Scorecard — t1-dip_uptrend-831b1dd4c1ec

- **Strategy:** dip_uptrend
- **Family:** portfolio_opt
- **Rebalance / top-n:** M / 30

## Verdict: FAIL

| Statistic | Value |
| --- | --- |
| Deflated Sharpe Ratio (DSR) | 0.957 |
| Effective trials ($N_{\text{eff}}$) | 2.00 |
| CSCV PBO | 0.764 |
| Causality Gate | PASS |

## Cost Sensitivity

| Profile | CAGR | Sharpe | MaxDD | Turnover | Trades |
| --- | --- | --- | --- | --- | --- |
| `gross` | 15.9% | 1.55 | -12.3% | 4.10 | 865 |
| `statutory` | 14.7% | 1.45 | -13.4% | 4.08 | 864 |
| `base` | 11.4% | 1.15 | -17.3% | 4.03 | 863 |
| `stress` | 8.1% | 0.84 | -21.4% | 3.97 | 861 |

## Top-5% Best Trades Trimmed Comparison

| Metric | Base (full) | Trimmed top-5% |
| --- | --- | --- |
| CAGR | 11.4% | 4.3% |
| Sharpe | 1.15 | 0.22 |
| Profit Factor | 1.84 | 1.31 |
| Win Rate | 56.5% | 54.2% |

## Execution Delay

| Fill mode | CAGR | Sharpe | MaxDD |
| --- | --- | --- | --- |
| `next_open` | 11.4% | 1.15 | -17.3% |
| `next_close` | 10.3% | 1.05 | -17.5% |
| `t2_open` | 10.2% | 1.04 | -17.7% |

## Regime Breakdown

| Year | CAGR | Sharpe | MaxDD | Days |
| --- | --- | --- | --- | --- |
| 2020 | 12.0% | 2.48 | -2.2% | 250 |
| 2021 | 9.5% | 0.88 | -10.4% | 248 |
| 2022 | -3.9% | -0.29 | -13.0% | 248 |
| 2023 | 30.7% | 2.67 | -8.3% | 245 |

| Regime | CAGR | Sharpe | MaxDD | Days |
| --- | --- | --- | --- | --- |
| bull | 17.3% | 1.64 | -11.7% | 772 |
| bear_sideways | -8.2% | -0.94 | -10.2% | 216 |

## Full Gate Checklist

| Gate | Status | Summary |
| --- | --- | --- |
| causality_perturbation | PASS | pre-cutoff signals are invariant to future data corruption |
| trim_top_trades | FAIL | edge collapses without top 44/863 trades (sharpe 0.22) |
| execution_delay | PASS | edge survives T+2 execution (91% of next_open sharpe) |
| parameter_stability | PASS | 100% of neighbours keep a positive Sharpe |
| base_cost_sharpe | PASS | base cost sharpe 1.15 vs threshold 0.00 |
| min_trades | PASS | 863 trades vs minimum 30 |
| dsr | PASS | DSR 0.957 vs minimum 0.95 |
| pbo | FAIL | PBO 0.764 vs maximum 0.30 |

**Gates passed:** 6/8  •  **Overall:** FAIL
