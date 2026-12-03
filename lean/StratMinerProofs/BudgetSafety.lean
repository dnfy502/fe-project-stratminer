import Init
import StratMinerProofs.RatLemmas

/-!
# Theorem 3: direct-weight long-only budget and cash conservation

Formalises the `weighting="direct"` branch of `build_target_weights`
(`src/stratminer/backtest/contract.py:216-241`): scores are treated as desired
target weights, clamped into `[0, max_weight]`, scaled down only when the book
would exceed 100%, and the remainder is held as cash.
-/

namespace StratMinerProofs

/-- Clamp a desired weight into `[0, M]`. -/
def clampWeight (M s : Rat) : Rat := min (max s 0) M

/-- Apply the clamp to a whole cross-section of scores. -/
def clampedWeights (M : Rat) (scores : List Rat) : List Rat :=
  scores.map (clampWeight M)

/-- Direct weighting: renormalise only when the clamped book exceeds 100%. -/
def directWeights (M : Rat) (scores : List Rat) : List Rat :=
  let cs := clampedWeights M scores
  let total := Rat.listSum cs
  if Rat.blt 1 total = true then cs.map (fun c => c / total) else cs

/-- The un-invested remainder of the book. -/
def cashWeight (M : Rat) (scores : List Rat) : Rat :=
  1 - Rat.listSum (directWeights M scores)

theorem clamp_nonneg {M : Rat} (hM : 0 < M) (s : Rat) : 0 ≤ clampWeight M s := by
  unfold clampWeight
  exact Rat.le_min (Rat.le_max_right s 0) (Rat.le_of_lt hM)

theorem clamp_le (M s : Rat) : clampWeight M s ≤ M := by
  unfold clampWeight
  exact Rat.min_le_right _ _

theorem clamped_nonneg {M : Rat} (hM : 0 < M) {scores : List Rat} :
    ∀ w ∈ clampedWeights M scores, 0 ≤ w := by
  intro w hw
  simp only [clampedWeights, List.mem_map] at hw
  rcases hw with ⟨s, _, rfl⟩
  exact clamp_nonneg hM s

theorem clamped_le (M : Rat) {scores : List Rat} :
    ∀ w ∈ clampedWeights M scores, w ≤ M := by
  intro w hw
  simp only [clampedWeights, List.mem_map] at hw
  rcases hw with ⟨s, _, rfl⟩
  exact clamp_le M s

/-- Direct weights never short, never exceed the concentration cap, never
lever up, and always leave a self-financing cash balance. -/
theorem direct_weights_budget_safe (M : Rat) (hM : 0 < M) (scores : List Rat) :
    (∀ w ∈ directWeights M scores, 0 ≤ w ∧ w ≤ M) ∧
    Rat.listSum (directWeights M scores) ≤ 1 ∧
    (0 ≤ cashWeight M scores ∧
      Rat.listSum (directWeights M scores) + cashWeight M scores = 1) := by
  by_cases hb : Rat.blt 1 (Rat.listSum (clampedWeights M scores)) = true
  · have hdir : directWeights M scores =
        (clampedWeights M scores).map
          (fun c => c / Rat.listSum (clampedWeights M scores)) := by
      unfold directWeights
      rw [if_pos hb]
    have htotal_gt : 1 < Rat.listSum (clampedWeights M scores) := Rat.blt_iff.mp hb
    have htotal_pos : 0 < Rat.listSum (clampedWeights M scores) :=
      Rat.lt_of_lt_of_le Rat.zero_lt_one (Rat.le_of_lt htotal_gt)
    have htotal_le : 1 ≤ Rat.listSum (clampedWeights M scores) := Rat.le_of_lt htotal_gt
    have hsum_map :
        Rat.listSum ((clampedWeights M scores).map
          (fun c => c / Rat.listSum (clampedWeights M scores))) = 1 := by
      rw [Rat.listSum_map_div, Rat.div_self (Rat.ne_of_lt htotal_pos)]
    have hsum : Rat.listSum (directWeights M scores) = 1 := by
      rw [hdir, hsum_map]
    have hzero : (1 : Rat) - 1 = 0 := by
      rw [Rat.sub_eq_add_neg, Rat.add_neg_cancel]
    constructor
    · intro w hw
      rw [hdir] at hw
      simp only [List.mem_map] at hw
      rcases hw with ⟨c, hc, rfl⟩
      constructor
      · exact Rat.div_nonneg (clamped_nonneg hM c hc) (Rat.le_of_lt htotal_pos)
      · exact Rat.le_trans (Rat.div_le_self (clamped_nonneg hM c hc) htotal_le) (clamped_le M c hc)
    constructor
    · rw [hsum]
      exact Rat.le_refl 1
    · constructor
      · unfold cashWeight
        rw [hdir, hsum_map, hzero]
        exact Rat.le_refl 0
      · unfold cashWeight
        rw [hdir, hsum_map, hzero, Rat.add_zero]
  · have hdir : directWeights M scores = clampedWeights M scores := by
      unfold directWeights
      rw [if_neg hb]
    have htotal_le : Rat.listSum (clampedWeights M scores) ≤ 1 :=
      Rat.le_of_not_lt (fun hlt => hb (Rat.blt_iff.mpr hlt))
    constructor
    · intro w hw
      rw [hdir] at hw
      exact ⟨clamped_nonneg hM w hw, clamped_le M w hw⟩
    constructor
    · rw [hdir]
      exact htotal_le
    · constructor
      · unfold cashWeight
        rw [hdir]
        exact Rat.sub_nonneg_of_le htotal_le
      · unfold cashWeight
        rw [hdir]
        exact Rat.add_sub_cancel' (Rat.listSum (clampedWeights M scores)) 1

/-- When the clamped book is already within budget, direct weighting leaves it
untouched (partial cash is intentional, never scaled up). -/
theorem direct_weights_preserves_partial_cash (M : Rat) (scores : List Rat)
    (h : Rat.listSum (clampedWeights M scores) ≤ 1) :
    directWeights M scores = clampedWeights M scores := by
  unfold directWeights
  have hnot : ¬ Rat.blt 1 (Rat.listSum (clampedWeights M scores)) = true := by
    intro hb
    exact Rat.not_lt_of_le h (Rat.blt_iff.mp hb)
  rw [if_neg hnot]

end StratMinerProofs
