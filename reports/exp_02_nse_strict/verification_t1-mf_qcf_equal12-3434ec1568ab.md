# Verification Scorecard — t1-mf_qcf_equal12-3434ec1568ab

- **Strategy:** mf_qcf_equal12
- **Family:** multi_factor
- **Rebalance / top-n:** M / 12

## Verdict: FAIL

| Statistic | Value |
| --- | --- |
| Deflated Sharpe Ratio (DSR) | 0.957 |
| Effective trials ($N_{\text{eff}}$) | 4.00 |
| CSCV PBO | 0.424 |
| Causality Gate | PASS |

## Cost Sensitivity

| Profile | CAGR | Sharpe | MaxDD | Turnover | Trades |
| --- | --- | --- | --- | --- | --- |
| `gross` | 32.0% | 1.43 | -33.8% | 3.49 | 344 |
| `statutory` | 31.1% | 1.40 | -33.9% | 3.50 | 340 |
| `base` | 27.5% | 1.27 | -33.6% | 3.50 | 343 |
| `stress` | 23.8% | 1.12 | -33.7% | 3.52 | 368 |

## Top-5% Best Trades Trimmed Comparison

| Metric | Base (full) | Trimmed top-5% |
| --- | --- | --- |
| CAGR | 27.5% | 10.1% |
| Sharpe | 1.27 | 0.57 |
| Profit Factor | 2.85 | 1.11 |
| Win Rate | 56.0% | 52.9% |

## Execution Delay

| Fill mode | CAGR | Sharpe | MaxDD |
| --- | --- | --- | --- |
| `next_open` | 27.5% | 1.27 | -33.6% |
| `next_close` | 28.5% | 1.30 | -33.7% |
| `t2_open` | 25.5% | 1.21 | -33.7% |

## Regime Breakdown

| Year | CAGR | Sharpe | MaxDD | Days |
| --- | --- | --- | --- | --- |
| 2020 | 23.8% | 0.93 | -33.6% | 250 |
| 2021 | 30.4% | 1.44 | -11.3% | 248 |
| 2022 | 5.3% | 0.35 | -21.5% | 248 |
| 2023 | 55.8% | 3.69 | -7.4% | 245 |

| Regime | CAGR | Sharpe | MaxDD | Days |
| --- | --- | --- | --- | --- |
| bull | 47.0% | 2.32 | -11.3% | 786 |
| bear_sideways | -27.2% | -0.86 | -31.3% | 202 |

## Full Gate Checklist

| Gate | Status | Summary |
| --- | --- | --- |
| causality_perturbation | PASS | pre-cutoff signals are invariant to future data corruption |
| trim_top_trades | PASS | edge survives removing top 18/343 trades (sharpe 0.57) |
| execution_delay | PASS | edge survives T+2 execution (95% of next_open sharpe) |
| base_cost_sharpe | PASS | base cost sharpe 1.27 vs threshold 0.00 |
| min_trades | PASS | 343 trades vs minimum 30 |
| min_exposure | PASS | exposure 93% / active days 98% vs minimum 55% |
| temporal_stability | PASS | dominant year 2023 carries 45% of gains; 100% of years positive |
| dsr | PASS | DSR 0.957 vs minimum 0.95 |
| pbo | FAIL | PBO 0.424 vs maximum 0.30 |

**Gates passed:** 8/9  •  **Overall:** FAIL
