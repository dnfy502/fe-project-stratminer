import Init
import StratMinerProofs.RatLemmas

/-!
# Theorem 1: rolling-indicator causality

A trailing window over a price history only ever references dates `≤ t`, so any
functional of that window is unchanged when the future is perturbed.  This is
the formal counterpart of the causality contract in
`src/stratminer/strategies/library.py`.
-/

namespace StratMinerProofs

/-- Two histories agree on every date up to and including `t`. -/
def AgreesUpTo {α : Type} (p q : Nat → α) (t : Nat) : Prop :=
  ∀ s, s ≤ t → p s = q s

/-- The trailing window of length `W` ending at `t`: `[p t, p (t-1), ..., p (t-W+1)]`. -/
def rollingWindow {α : Type} (p : Nat → α) (W t : Nat) : List α :=
  (List.range W).map (fun k => p (t - k))

/-- Any indicator computed from a trailing window is causal. -/
theorem rolling_indicator_causal {α β : Type} (p q : Nat → α) (W t : Nat)
    (f : List α → β) (h : AgreesUpTo p q t) :
    f (rollingWindow p W t) = f (rollingWindow q W t) := by
  apply congrArg f
  unfold rollingWindow
  apply List.map_congr_left
  intro k _
  exact h (t - k) (Nat.sub_le t k)

/-! ## Concrete indicators from the strategy library -/

/-- Simple moving average of a trailing window (used by `high_52w_proximity`,
`vol_breakout_trend` and `uptrend_pullback`). -/
def rollingMean (p : Nat → Rat) (W t : Nat) : Rat :=
  Rat.listSum (rollingWindow p W t) / Rat.ofNat W

/-- Maximum of a trailing window (the 52-week high of `high_52w_proximity`). -/
def listMax : List Rat → Rat
  | [] => 0
  | x :: xs => max x (listMax xs)

def rollingMax (p : Nat → Rat) (W t : Nat) : Rat :=
  listMax (rollingWindow p W t)

/-- Momentum with a skip window (`momentum_skip_signal`). -/
def momentumSkip (p : Nat → Rat) (lookback skip t : Nat) : Rat :=
  p (t - skip) / p (t - lookback) - 1

/-- Plain lookback return (`delivery_accumulation`, `uptrend_pullback`,
`low_vol_momentum`). -/
def lookbackReturn (p : Nat → Rat) (lookback t : Nat) : Rat :=
  p t / p (t - lookback) - 1

theorem rollingMean_causal {p q : Nat → Rat} {W t : Nat} (h : AgreesUpTo p q t) :
    rollingMean p W t = rollingMean q W t := by
  unfold rollingMean
  have hlist : rollingWindow p W t = rollingWindow q W t :=
    rolling_indicator_causal p q W t id h
  rw [hlist]

theorem rollingMax_causal {p q : Nat → Rat} {W t : Nat} (h : AgreesUpTo p q t) :
    rollingMax p W t = rollingMax q W t := by
  unfold rollingMax
  exact rolling_indicator_causal p q W t listMax h

theorem momentumSkip_causal {p q : Nat → Rat} {lookback skip t : Nat}
    (h : AgreesUpTo p q t) :
    momentumSkip p lookback skip t = momentumSkip q lookback skip t := by
  unfold momentumSkip
  rw [h (t - skip) (Nat.sub_le t skip), h (t - lookback) (Nat.sub_le t lookback)]

theorem lookbackReturn_causal {p q : Nat → Rat} {lookback t : Nat}
    (h : AgreesUpTo p q t) :
    lookbackReturn p lookback t = lookbackReturn q lookback t := by
  unfold lookbackReturn
  rw [h t (Nat.le_refl t), h (t - lookback) (Nat.sub_le t lookback)]

end StratMinerProofs
