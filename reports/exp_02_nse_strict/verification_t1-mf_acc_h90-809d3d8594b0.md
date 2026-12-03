# Verification Scorecard — t1-mf_acc_h90-809d3d8594b0

- **Strategy:** mf_acc_h90
- **Family:** multi_factor
- **Rebalance / top-n:** M / 14

## Verdict: FAIL

| Statistic | Value |
| --- | --- |
| Deflated Sharpe Ratio (DSR) | 0.998 |
| Effective trials ($N_{\text{eff}}$) | 2.00 |
| CSCV PBO | 0.504 |
| Causality Gate | PASS |

## Cost Sensitivity

| Profile | CAGR | Sharpe | MaxDD | Turnover | Trades |
| --- | --- | --- | --- | --- | --- |
| `gross` | 26.0% | 1.81 | -21.9% | 2.14 | 279 |
| `statutory` | 25.5% | 1.79 | -22.1% | 2.15 | 290 |
| `base` | 23.7% | 1.68 | -23.2% | 2.14 | 296 |
| `stress` | 21.9% | 1.56 | -24.2% | 2.14 | 296 |

## Top-5% Best Trades Trimmed Comparison

| Metric | Base (full) | Trimmed top-5% |
| --- | --- | --- |
| CAGR | 23.7% | 10.2% |
| Sharpe | 1.68 | 0.80 |
| Profit Factor | 3.44 | 1.16 |
| Win Rate | 60.5% | 44.4% |

## Execution Delay

| Fill mode | CAGR | Sharpe | MaxDD |
| --- | --- | --- | --- |
| `next_open` | 23.7% | 1.68 | -23.2% |
| `next_close` | 23.4% | 1.67 | -22.3% |
| `t2_open` | 23.6% | 1.67 | -22.0% |

## Regime Breakdown

| Year | CAGR | Sharpe | MaxDD | Days |
| --- | --- | --- | --- | --- |
| 2020 | 21.5% | 2.33 | -4.3% | 250 |
| 2021 | 51.8% | 2.78 | -11.4% | 248 |
| 2022 | 0.7% | 0.13 | -21.0% | 248 |
| 2023 | 26.2% | 2.29 | -7.3% | 245 |

| Regime | CAGR | Sharpe | MaxDD | Days |
| --- | --- | --- | --- | --- |
| bull | 35.0% | 2.35 | -13.3% | 786 |
| bear_sideways | -12.4% | -0.92 | -17.0% | 202 |

## Full Gate Checklist

| Gate | Status | Summary |
| --- | --- | --- |
| causality_perturbation | PASS | pre-cutoff signals are invariant to future data corruption |
| trim_top_trades | PASS | edge survives removing top 15/296 trades (sharpe 0.80) |
| execution_delay | PASS | edge survives T+2 execution (100% of next_open sharpe) |
| base_cost_sharpe | PASS | base cost sharpe 1.68 vs threshold 0.00 |
| min_trades | PASS | 296 trades vs minimum 30 |
| min_exposure | PASS | exposure 78% / active days 81% vs minimum 55% |
| temporal_stability | PASS | dominant year 2021 carries 49% of gains; 100% of years positive |
| dsr | PASS | DSR 0.998 vs minimum 0.95 |
| pbo | FAIL | PBO 0.504 vs maximum 0.30 |

**Gates passed:** 8/9  •  **Overall:** FAIL
