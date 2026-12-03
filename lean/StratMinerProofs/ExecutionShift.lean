import Init
import StratMinerProofs.RatLemmas

/-!
# Theorem 2: execution-shift predictability

The vectorised engine delays every target by `_FILL_SHIFT` trading days
(`src/stratminer/backtest/vectorized.py:55`).  Consequently the weight actually
held during day `t` is measurable with respect to the price history up to
`t - 1`, and therefore the day-`t` portfolio return is invariant under
perturbations of the future.
-/

namespace StratMinerProofs

/-- `N` assets, each with a rational price on every trading day. -/
def Market (N : Nat) : Type := Nat → Fin N → Rat

/-- Two markets agree on every date up to and including `t`. -/
def MarketAgreesUpTo {N : Nat} (p q : Market N) (t : Nat) : Prop :=
  ∀ s, s ≤ t → ∀ i, p s i = q s i

/-- A target policy whose day-`t` weights depend only on the history up to `t`. -/
structure CausalTargetPolicy (N : Nat) where
  target : Market N → Nat → Fin N → Rat
  causal : ∀ (p q : Market N) (t : Nat), MarketAgreesUpTo p q t →
    ∀ i, target p t i = target q t i

/-- An asset-return model whose day-`t` return depends only on the history up to `t`. -/
structure CausalAssetReturn (N : Nat) where
  ret : Market N → Nat → Fin N → Rat
  causal : ∀ (p q : Market N) (t : Nat), MarketAgreesUpTo p q t →
    ∀ i, ret p t i = ret q t i

/-- Close-to-close return: `p t / p (t-1) - 1` (zero on the first day). -/
def closeToCloseReturn {N : Nat} (p : Market N) (t : Nat) (i : Fin N) : Rat :=
  if t = 0 then 0 else p t i / p (t - 1) i - 1

theorem closeToCloseReturn_causal {N : Nat} {p q : Market N} {t : Nat}
    (h : MarketAgreesUpTo p q t) (i : Fin N) :
    closeToCloseReturn p t i = closeToCloseReturn q t i := by
  unfold closeToCloseReturn
  by_cases ht : t = 0
  · rw [if_pos ht, if_pos ht]
  · rw [if_neg ht, if_neg ht]
    rw [h t (Nat.le_refl t) i]
    have hprev : t - 1 ≤ t := Nat.sub_le t 1
    rw [h (t - 1) hprev i]

/-- The engine-enforced holding of asset `i` on day `t`: the target from
`t - shift` days earlier (zero before the first fill). -/
def heldWeight {N : Nat} (target : Market N → Nat → Fin N → Rat)
    (shift : Nat) (p : Market N) (t : Nat) (i : Fin N) : Rat :=
  if t < shift then 0 else target p (t - shift) i

/-- Held weights are `F_{t-1}`-measurable: at `t ≥ 1`, a `shift ≥ 1` weight
depends only on the history through `t - 1`.  At `t = 0` it is zero. -/
theorem held_weight_previsible {N : Nat} {policy : CausalTargetPolicy N}
    {shift : Nat} (hshift : 1 ≤ shift) {p q : Market N} {t : Nat}
    (h : MarketAgreesUpTo p q (t - 1)) :
    (t = 0 → ∀ i, heldWeight policy.target shift p t i = 0) ∧
    (1 ≤ t → ∀ i, heldWeight policy.target shift p t i =
      heldWeight policy.target shift q t i) := by
  constructor
  · intro ht i
    unfold heldWeight
    have : t < shift := by omega
    rw [if_pos this]
  · intro ht i
    unfold heldWeight
    by_cases hlt : t < shift
    · rw [if_pos hlt, if_pos hlt]
    · rw [if_neg hlt, if_neg hlt]
      have hle : t - shift ≤ t - 1 := by omega
      exact policy.causal p q (t - shift) (fun s hs => h s (Nat.le_trans hs hle)) i

/-- Realised gross return of the portfolio on day `t`. -/
def sumFin {N : Nat} (f : Fin N → Rat) : Rat :=
  match N with
  | 0 => 0
  | k + 1 => sumFin (fun i => f i.castSucc) + f (Fin.last k)

theorem sumFin_congr {N : Nat} {f g : Fin N → Rat} (h : ∀ i, f i = g i) :
    sumFin f = sumFin g := by
  induction N with
  | zero => rfl
  | succ k ih =>
    simp only [sumFin]
    rw [ih (fun i => h i.castSucc), h (Fin.last k)]

def portfolioReturn {N : Nat} (target : Market N → Nat → Fin N → Rat)
    (shift : Nat) (assetRet : Market N → Nat → Fin N → Rat)
    (p : Market N) (t : Nat) : Rat :=
  sumFin (fun i => heldWeight target shift p t i * assetRet p t i)

/-- If two markets agree through day `t`, both the held weights and the realised
day-`t` portfolio return are identical, even when every later price is mutated. -/
theorem execution_shift_predictable {N : Nat} {policy : CausalTargetPolicy N}
    {assetRet : CausalAssetReturn N} {shift : Nat} (hshift : 1 ≤ shift)
    {p q : Market N} {t : Nat} (h : MarketAgreesUpTo p q t) :
    (∀ i, heldWeight policy.target shift p t i = heldWeight policy.target shift q t i) ∧
    portfolioReturn policy.target shift assetRet.ret p t =
      portfolioReturn policy.target shift assetRet.ret q t := by
  have hprev : MarketAgreesUpTo p q (t - 1) :=
    fun s hs => h s (Nat.le_trans hs (Nat.sub_le t 1))
  have hw := held_weight_previsible (policy := policy) hshift hprev
  have hwAll : ∀ i, heldWeight policy.target shift p t i =
      heldWeight policy.target shift q t i := by
    intro i
    by_cases ht : t = 0
    · subst ht
      unfold heldWeight
      rw [if_pos (show 0 < shift by omega), if_pos (show 0 < shift by omega)]
    · exact hw.2 (by omega) i
  constructor
  · exact hwAll
  · unfold portfolioReturn
    apply sumFin_congr
    intro i
    rw [hwAll i, assetRet.causal p q t h i]

end StratMinerProofs
