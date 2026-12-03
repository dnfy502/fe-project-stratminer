# Verification Scorecard — t1-sharpe_select-7184d082311c

- **Strategy:** sharpe_select
- **Family:** portfolio_opt
- **Rebalance / top-n:** M / 30

## Verdict: FAIL

| Statistic | Value |
| --- | --- |
| Deflated Sharpe Ratio (DSR) | 0.985 |
| Effective trials ($N_{\text{eff}}$) | 2.00 |
| CSCV PBO | 0.652 |
| Causality Gate | PASS |

## Cost Sensitivity

| Profile | CAGR | Sharpe | MaxDD | Turnover | Trades |
| --- | --- | --- | --- | --- | --- |
| `gross` | 18.2% | 1.64 | -14.6% | 2.59 | 734 |
| `statutory` | 17.4% | 1.57 | -15.1% | 2.59 | 730 |
| `base` | 15.4% | 1.41 | -16.8% | 2.55 | 727 |
| `stress` | 13.3% | 1.24 | -19.0% | 2.54 | 725 |

## Top-5% Best Trades Trimmed Comparison

| Metric | Base (full) | Trimmed top-5% |
| --- | --- | --- |
| CAGR | 15.4% | 7.1% |
| Sharpe | 1.41 | 0.27 |
| Profit Factor | 2.41 | 1.63 |
| Win Rate | 59.7% | 57.5% |

## Execution Delay

| Fill mode | CAGR | Sharpe | MaxDD |
| --- | --- | --- | --- |
| `next_open` | 15.4% | 1.41 | -16.8% |
| `next_close` | 15.0% | 1.38 | -16.7% |
| `t2_open` | 14.7% | 1.35 | -17.0% |

## Regime Breakdown

| Year | CAGR | Sharpe | MaxDD | Days |
| --- | --- | --- | --- | --- |
| 2020 | 16.0% | 2.75 | -2.6% | 250 |
| 2021 | 20.0% | 1.57 | -10.2% | 248 |
| 2022 | -2.9% | -0.20 | -13.1% | 248 |
| 2023 | 31.5% | 2.41 | -9.2% | 245 |

| Regime | CAGR | Sharpe | MaxDD | Days |
| --- | --- | --- | --- | --- |
| bull | 24.0% | 2.01 | -10.2% | 772 |
| bear_sideways | -11.6% | -1.41 | -12.0% | 216 |

## Full Gate Checklist

| Gate | Status | Summary |
| --- | --- | --- |
| causality_perturbation | PASS | pre-cutoff signals are invariant to future data corruption |
| trim_top_trades | FAIL | edge collapses without top 37/727 trades (sharpe 0.27) |
| execution_delay | PASS | edge survives T+2 execution (96% of next_open sharpe) |
| parameter_stability | PASS | 100% of neighbours keep a positive Sharpe |
| base_cost_sharpe | PASS | base cost sharpe 1.41 vs threshold 0.00 |
| min_trades | PASS | 727 trades vs minimum 30 |
| dsr | PASS | DSR 0.985 vs minimum 0.95 |
| pbo | FAIL | PBO 0.652 vs maximum 0.30 |

**Gates passed:** 6/8  •  **Overall:** FAIL
