# StratMiner formal core

Machine-checked invariants for the StratMiner backtester, written in **pure
Lean 4.16.0** with **zero Mathlib** dependencies.

The whole development is intentionally small and self-contained: `Rat` is
constructed from `Int` pairs with positive denominators in
[`StratMinerProofs/RatLemmas.lean`](StratMinerProofs/RatLemmas.lean), so the
ordered-field and list-sum lemmas used below are proved from `Init` alone. The
result is a full build in roughly 3–4 seconds, **zero `sorry`**, **zero
`admit`**, and **zero custom axioms** — a proof artifact that can be audited and
re-run in CI without pulling a large external dependency.

## Build and audit

```bash
cd lean
lake build

# Standard axiom footprint: [propext, Quot.sound]
printf 'import StratMinerProofs\n#print axioms StratMinerProofs.execution_shift_predictable\n' \
  | lake env lean --stdin

cd ..
uv run pytest tests/test_lean_proofs.py -q
```

The pytest gate rebuilds the project, greps every source file for unfinished
proofs or custom axioms, and parses `#print axioms` for every exported theorem.

## Theorem-to-code map

The four numbered theorems are the headline guarantees; the supporting results
are the lemmas that make them land on the Python implementation.

| # | Lean theorem (`lean/StratMinerProofs/…`) | Implementation counterpart | Invariant proved |
| --- | --- | --- | --- |
| 1 | `rolling_indicator_causal` — [`Causality.lean:24`](StratMinerProofs/Causality.lean#L24) | [`strategies/library.py:164`](../src/stratminer/strategies/library.py#L164) (`high_52w_proximity`), `:246` (`vol_breakout_trend`), `:267` (`uptrend_pullback`), `:140` (`momentum_skip`), `:190` (`delivery_accumulation`), `:292` (`low_vol_momentum`) | A functional of a trailing window `[p t, p (t-1), …, p (t-W+1)]` depends only on dates `≤ t`; perturbing the future cannot change the signal. |
| 2 | `execution_shift_predictable` — [`ExecutionShift.lean:98`](StratMinerProofs/ExecutionShift.lean#L98) | [`backtest/vectorized.py:55`](../src/stratminer/backtest/vectorized.py#L55) (`_FILL_SHIFT`), `:658` (targets planned at `t - shift`), `:482` (multiplicative net return) | With a one-day-or-longer fill shift, the weight held on day `t` is `F_{t-1}`-measurable; if asset returns are `F_t`-adapted, the day-`t` portfolio return is invariant under any mutation of prices after `t`. |
| 3 | `direct_weights_budget_safe` — [`BudgetSafety.lean:56`](StratMinerProofs/BudgetSafety.lean#L56) | [`backtest/contract.py:216-241`](../src/stratminer/backtest/contract.py#L216-L241) (`weighting="direct"`) | Every direct target weight satisfies `0 ≤ w ≤ max_weight`, the book never levers up (`Σw ≤ 1`), and the residual `cash = 1 - Σw` is non-negative: a self-financing, long-only, cash-conserving portfolio. |
| 4 | `indian_cost_monotonicity` — [`IndianCosts.lean:140`](StratMinerProofs/IndianCosts.lean#L140) | [`backtest/costs.py:199-232`](../src/stratminer/backtest/costs.py#L199-L232) (`total` at `:217`), [`configs/india_costs_2026.yaml:7-17`](../configs/india_costs_2026.yaml#L7-L17) | Statutory delivery costs (brokerage, STT, NSE txn, IPFT, SEBI, stamp duty, GST, DP, slippage) can only reduce a gross return; the reduction is zero exactly when both turnovers and the DP count vanish, and it is strict whenever a positive DP charge is incurred. |
| — | `held_weight_previsible` — [`ExecutionShift.lean:58`](StratMinerProofs/ExecutionShift.lean#L58) | [`backtest/vectorized.py:55`](../src/stratminer/backtest/vectorized.py#L55) | The engine-held weight is either zero (before the first fill) or a target from `t - shift`, hence `F_{t-1}`-measurable. This is the lemma that drives theorem 2. |
| — | `indian_cost_monotonicity_mult` — [`IndianCosts.lean:219`](StratMinerProofs/IndianCosts.lean#L219) | [`backtest/vectorized.py:482`](../src/stratminer/backtest/vectorized.py#L482) | The multiplicative engine `(1 + r)(1 - c) - 1` preserves the same monotonicity: costs weakly reduce net return and strictly reduce it when a positive DP charge is paid. |
| — | `nseDelivery2026_valid` — [`IndianCosts.lean:288`](StratMinerProofs/IndianCosts.lean#L288) | [`configs/india_costs_2026.yaml:7-17`](../configs/india_costs_2026.yaml#L7-L17) | The concrete 2026 NSE delivery schedule — STT 10 bps each side, NSE txn 0.297 bps, IPFT/SEBI 0.1 bps, stamp duty 1.5 bps buy-side, 18% GST, ₹15.34 DP per sell scrip, zero slippage — satisfies every non-negativity hypothesis of theorem 4. |

The Tier 2 gates that exercise these facts at runtime are
[`verify/stress.py:399`](../src/stratminer/verify/stress.py#L399)
(`causality_perturbation_test`, future-corruption equivalence) and
[`verify/stress.py:630`](../src/stratminer/verify/stress.py#L630)
(`execution_delay_test`, next-open vs T+2-open decay).

## Axiom footprint

`#print axioms` for all exported theorems reports only

```text
[propext, Quot.sound]
```

`propext` and `Quot.sound` are the standard kernel axioms behind Lean's
quotient type, used to build `Rat`. There is no `Classical.choice`, no
`sorryAx`, and no project-specific axiom. Build products live in `lean/.lake/`
and are gitignored.
