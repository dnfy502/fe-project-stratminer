# Verification Scorecard — t1-rlv_vol30_pc50-9280580ccfb1

- **Strategy:** rlv_vol30_pc50
- **Family:** rel_lowvol
- **Rebalance / top-n:** M / 30

## Verdict: FAIL

| Statistic | Value |
| --- | --- |
| Deflated Sharpe Ratio (DSR) | 0.965 |
| Effective trials ($N_{\text{eff}}$) | 2.00 |
| CSCV PBO | 0.537 |
| Causality Gate | PASS |

## Cost Sensitivity

| Profile | CAGR | Sharpe | MaxDD | Turnover | Trades |
| --- | --- | --- | --- | --- | --- |
| `gross` | 19.5% | 1.34 | -26.0% | 2.86 | 955 |
| `statutory` | 18.1% | 1.26 | -26.0% | 2.85 | 945 |
| `base` | 16.3% | 1.16 | -25.8% | 2.88 | 911 |
| `stress` | 13.8% | 1.00 | -25.9% | 2.87 | 969 |

## Top-5% Best Trades Trimmed Comparison

| Metric | Base (full) | Trimmed top-5% |
| --- | --- | --- |
| CAGR | 16.3% | 2.8% |
| Sharpe | 1.16 | 0.27 |
| Profit Factor | 2.26 | 1.05 |
| Win Rate | 54.8% | 55.1% |

## Execution Delay

| Fill mode | CAGR | Sharpe | MaxDD |
| --- | --- | --- | --- |
| `next_open` | 16.3% | 1.16 | -25.8% |
| `next_close` | 16.1% | 1.15 | -25.6% |
| `t2_open` | 17.2% | 1.20 | -26.0% |

## Regime Breakdown

| Year | CAGR | Sharpe | MaxDD | Days |
| --- | --- | --- | --- | --- |
| 2020 | 17.2% | 0.91 | -25.8% | 250 |
| 2021 | 32.7% | 2.36 | -11.7% | 248 |
| 2022 | -4.1% | -0.24 | -18.3% | 248 |
| 2023 | 22.8% | 2.66 | -5.6% | 245 |

| Regime | CAGR | Sharpe | MaxDD | Days |
| --- | --- | --- | --- | --- |
| bull | 25.8% | 2.19 | -14.2% | 786 |
| bear_sideways | -14.8% | -0.60 | -24.0% | 202 |

## Full Gate Checklist

| Gate | Status | Summary |
| --- | --- | --- |
| causality_perturbation | PASS | pre-cutoff signals are invariant to future data corruption |
| trim_top_trades | FAIL | edge collapses without top 46/911 trades (sharpe 0.27) |
| execution_delay | PASS | edge survives T+2 execution (104% of next_open sharpe) |
| parameter_stability | PASS | 100% of neighbours keep a positive Sharpe |
| base_cost_sharpe | PASS | base cost sharpe 1.16 vs threshold 0.00 |
| min_trades | PASS | 911 trades vs minimum 30 |
| min_exposure | PASS | exposure 93% / active days 100% vs minimum 55% |
| temporal_stability | PASS | dominant year 2021 carries 44% of gains; 75% of years positive |
| dsr | PASS | DSR 0.965 vs minimum 0.95 |
| pbo | FAIL | PBO 0.537 vs maximum 0.30 |

**Gates passed:** 8/10  •  **Overall:** FAIL
