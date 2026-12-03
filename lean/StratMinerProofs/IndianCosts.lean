import Init
import StratMinerProofs.RatLemmas

/-!
# Theorem 4: Indian transaction-cost monotonicity and self-financing equity

Formalises `compute_order_cost` for the statutory NSE delivery schedule
(`src/stratminer/backtest/costs.py:199-232`) and the exact 2026 rates in
`configs/india_costs_2026.yaml:7-17`.  Costs are linear in turnover, so a
rebalance can only reduce the net return; they vanish exactly when there is
nothing to trade and no depository participant (CDSL DP) charge.
-/

namespace StratMinerProofs

structure IndianDeliverySchedule where
  brokeragePct : Rat
  sttBuyPct : Rat
  sttSellPct : Rat
  nseTxnPct : Rat
  ipftPct : Rat
  sebiPct : Rat
  stampBuyPct : Rat
  gstPct : Rat
  dpChargeInr : Rat
  slippageRate : Rat

/-- All statutory rates and the per-scrip DP charge are non-negative. -/
structure IndianDeliverySchedule.Valid (s : IndianDeliverySchedule) : Prop where
  brokerage_nonneg : 0 ≤ s.brokeragePct
  sttBuy_nonneg : 0 ≤ s.sttBuyPct
  sttSell_nonneg : 0 ≤ s.sttSellPct
  nseTxn_nonneg : 0 ≤ s.nseTxnPct
  ipft_nonneg : 0 ≤ s.ipftPct
  sebi_nonneg : 0 ≤ s.sebiPct
  stampBuy_nonneg : 0 ≤ s.stampBuyPct
  gst_nonneg : 0 ≤ s.gstPct
  dp_nonneg : 0 ≤ s.dpChargeInr
  slippage_nonneg : 0 ≤ s.slippageRate

/-- GST base: brokerage, exchange transaction, IPFT and SEBI charges. -/
def gstBase (s : IndianDeliverySchedule) : Rat :=
  s.brokeragePct + s.nseTxnPct + s.ipftPct + s.sebiPct

def buyComponents (s : IndianDeliverySchedule) : List Rat :=
  [s.brokeragePct, s.sttBuyPct, s.nseTxnPct, s.ipftPct, s.sebiPct,
    s.stampBuyPct, s.gstPct * gstBase s, s.slippageRate]

def sellComponents (s : IndianDeliverySchedule) : List Rat :=
  [s.brokeragePct, s.sttSellPct, s.nseTxnPct, s.ipftPct, s.sebiPct,
    s.gstPct * gstBase s, s.slippageRate]

/-- Proportional buy-side cost rate (GST is charged on the GST base). -/
def buyPropRate (s : IndianDeliverySchedule) : Rat :=
  Rat.listSum (buyComponents s)

/-- Proportional sell-side cost rate. -/
def sellPropRate (s : IndianDeliverySchedule) : Rat :=
  Rat.listSum (sellComponents s)

theorem gstBase_nonneg {s : IndianDeliverySchedule} (hv : s.Valid) : 0 ≤ gstBase s := by
  unfold gstBase
  exact Rat.add_nonneg
    (Rat.add_nonneg (Rat.add_nonneg hv.brokerage_nonneg hv.nseTxn_nonneg) hv.ipft_nonneg)
    hv.sebi_nonneg

theorem buyComponents_nonneg {s : IndianDeliverySchedule} (hv : s.Valid) :
    ∀ x ∈ buyComponents s, 0 ≤ x := by
  intro x hx
  simp only [buyComponents, List.mem_cons, List.not_mem_nil, or_false] at hx
  rcases hx with rfl | rfl | rfl | rfl | rfl | rfl | rfl | rfl
  · exact hv.brokerage_nonneg
  · exact hv.sttBuy_nonneg
  · exact hv.nseTxn_nonneg
  · exact hv.ipft_nonneg
  · exact hv.sebi_nonneg
  · exact hv.stampBuy_nonneg
  · exact Rat.mul_nonneg hv.gst_nonneg (gstBase_nonneg hv)
  · exact hv.slippage_nonneg

theorem sellComponents_nonneg {s : IndianDeliverySchedule} (hv : s.Valid) :
    ∀ x ∈ sellComponents s, 0 ≤ x := by
  intro x hx
  simp only [sellComponents, List.mem_cons, List.not_mem_nil, or_false] at hx
  rcases hx with rfl | rfl | rfl | rfl | rfl | rfl | rfl
  · exact hv.brokerage_nonneg
  · exact hv.sttSell_nonneg
  · exact hv.nseTxn_nonneg
  · exact hv.ipft_nonneg
  · exact hv.sebi_nonneg
  · exact Rat.mul_nonneg hv.gst_nonneg (gstBase_nonneg hv)
  · exact hv.slippage_nonneg

theorem buyPropRate_nonneg {s : IndianDeliverySchedule} (hv : s.Valid) :
    0 ≤ buyPropRate s :=
  Rat.listSum_nonneg (buyComponents_nonneg hv)

theorem sellPropRate_nonneg {s : IndianDeliverySchedule} (hv : s.Valid) :
    0 ≤ sellPropRate s :=
  Rat.listSum_nonneg (sellComponents_nonneg hv)

theorem sttBuy_le_buyPropRate {s : IndianDeliverySchedule} (hv : s.Valid) :
    s.sttBuyPct ≤ buyPropRate s :=
  Rat.elem_le_listSum (buyComponents_nonneg hv) (by simp [buyComponents])

theorem sttSell_le_sellPropRate {s : IndianDeliverySchedule} (hv : s.Valid) :
    s.sttSellPct ≤ sellPropRate s :=
  Rat.elem_le_listSum (sellComponents_nonneg hv) (by simp [sellComponents])

/-- Fraction of equity consumed by a rebalance, matching `costs.py:205-217`. -/
def rebalanceCostFrac (s : IndianDeliverySchedule) (equity buyTurnover sellTurnover : Rat)
    (numSellScrips : Nat) : Rat :=
  buyTurnover * buyPropRate s + sellTurnover * sellPropRate s +
    (Rat.ofNat numSellScrips * s.dpChargeInr) / equity

/-- Additive net return (`compute_order_cost` semantics). -/
def netReturn (grossRet costFrac : Rat) : Rat :=
  grossRet - costFrac

/-- Multiplicative net return used by the vectorised engine (`vectorized.py:482`). -/
def netReturnMult (grossRet costFrac : Rat) : Rat :=
  (1 + grossRet) * (1 - costFrac) - 1

theorem rebalanceCostFrac_nonneg {s : IndianDeliverySchedule} (hv : s.Valid)
    {equity buyTurnover sellTurnover : Rat} (heq : 0 < equity)
    (hbuy : 0 ≤ buyTurnover) (hsell : 0 ≤ sellTurnover) (numSellScrips : Nat) :
    0 ≤ rebalanceCostFrac s equity buyTurnover sellTurnover numSellScrips := by
  unfold rebalanceCostFrac
  refine Rat.add_nonneg ?_ ?_
  · exact Rat.add_nonneg
      (Rat.mul_nonneg hbuy (buyPropRate_nonneg hv))
      (Rat.mul_nonneg hsell (sellPropRate_nonneg hv))
  · exact Rat.div_nonneg
      (Rat.mul_nonneg (Rat.ofNat_nonneg numSellScrips) hv.dp_nonneg)
      (Rat.le_of_lt heq)

/-- Statutory delivery costs can only reduce a gross return.  They are zero
exactly when both turnovers and the per-scrip DP count vanish, and any positive
DP charge makes the reduction strict. -/
theorem indian_cost_monotonicity (s : IndianDeliverySchedule) (hv : s.Valid)
    {equity buyTurnover sellTurnover : Rat} (heq : 0 < equity)
    (hbuy : 0 ≤ buyTurnover) (hsell : 0 ≤ sellTurnover) (numSellScrips : Nat)
    (grossRet : Rat) :
    (netReturn grossRet
        (rebalanceCostFrac s equity buyTurnover sellTurnover numSellScrips) ≤ grossRet) ∧
    (0 < buyPropRate s → 0 < sellPropRate s → 0 < s.dpChargeInr →
      (netReturn grossRet
          (rebalanceCostFrac s equity buyTurnover sellTurnover numSellScrips) = grossRet ↔
        buyTurnover = 0 ∧ sellTurnover = 0 ∧ numSellScrips = 0)) ∧
    (0 < numSellScrips → 0 < s.dpChargeInr →
      netReturn grossRet
        (rebalanceCostFrac s equity buyTurnover sellTurnover numSellScrips) < grossRet) := by
  have hcf : 0 ≤ rebalanceCostFrac s equity buyTurnover sellTurnover numSellScrips :=
    rebalanceCostFrac_nonneg hv heq hbuy hsell numSellScrips
  have hA_nonneg : 0 ≤ buyTurnover * buyPropRate s :=
    Rat.mul_nonneg hbuy (buyPropRate_nonneg hv)
  have hB_nonneg : 0 ≤ sellTurnover * sellPropRate s :=
    Rat.mul_nonneg hsell (sellPropRate_nonneg hv)
  have hAB_nonneg : 0 ≤ buyTurnover * buyPropRate s + sellTurnover * sellPropRate s :=
    Rat.add_nonneg hA_nonneg hB_nonneg
  have hC_nonneg : 0 ≤ (Rat.ofNat numSellScrips * s.dpChargeInr) / equity :=
    Rat.div_nonneg (Rat.mul_nonneg (Rat.ofNat_nonneg numSellScrips) hv.dp_nonneg)
      (Rat.le_of_lt heq)
  constructor
  · unfold netReturn
    exact Rat.sub_le_self grossRet
      (rebalanceCostFrac s equity buyTurnover sellTurnover numSellScrips) hcf
  constructor
  · intro hbr hsr hdp
    constructor
    · intro hnet
      have hcf0 : rebalanceCostFrac s equity buyTurnover sellTurnover numSellScrips = 0 :=
        Rat.sub_eq_self.mp hnet
      unfold rebalanceCostFrac at hcf0
      have hpair := Rat.add_eq_zero_of_nonneg hAB_nonneg hC_nonneg hcf0
      have hAB0 : buyTurnover * buyPropRate s + sellTurnover * sellPropRate s = 0 := hpair.1
      have hC0 : (Rat.ofNat numSellScrips * s.dpChargeInr) / equity = 0 := hpair.2
      have hABpair := Rat.add_eq_zero_of_nonneg hA_nonneg hB_nonneg hAB0
      have hbuy0 : buyTurnover = 0 := by
        rcases Rat.mul_eq_zero hABpair.1 with h | h
        · exact h
        · exact absurd h (Rat.ne_of_lt hbr)
      have hsell0 : sellTurnover = 0 := by
        rcases Rat.mul_eq_zero hABpair.2 with h | h
        · exact h
        · exact absurd h (Rat.ne_of_lt hsr)
      have hn0 : numSellScrips = 0 := by
        have hnum : Rat.ofNat numSellScrips * s.dpChargeInr = 0 :=
          (Rat.div_eq_zero (Rat.ne_of_lt heq)).mp hC0
        have hof : Rat.ofNat numSellScrips = 0 := by
          rcases Rat.mul_eq_zero hnum with h | h
          · exact h
          · exact absurd h (Rat.ne_of_lt hdp)
        exact Rat.ofNat_eq_zero.mp hof
      exact ⟨hbuy0, hsell0, hn0⟩
    · intro htriple
      rcases htriple with ⟨hbuy0, hsell0, hn0⟩
      have hcf0 : rebalanceCostFrac s equity buyTurnover sellTurnover numSellScrips = 0 := by
        unfold rebalanceCostFrac
        rw [hbuy0, hsell0, hn0, Rat.zero_mul, Rat.zero_mul, Rat.zero_add]
        rw [show Rat.ofNat 0 = (0 : Rat) from Rat.ofNat_eq_zero.mpr rfl, Rat.zero_mul,
          Rat.zero_div, Rat.add_zero]
      exact Rat.sub_eq_self.mpr hcf0
  · intro hn hdp
    have hC_pos : 0 < (Rat.ofNat numSellScrips * s.dpChargeInr) / equity :=
      Rat.div_pos (Rat.mul_pos (Rat.ofNat_pos hn) hdp) heq
    have hle : (Rat.ofNat numSellScrips * s.dpChargeInr) / equity ≤
        rebalanceCostFrac s equity buyTurnover sellTurnover numSellScrips := by
      unfold rebalanceCostFrac
      rw [Rat.add_comm]
      exact Rat.le_add_of_nonneg_right hAB_nonneg
    have hcf_pos : 0 < rebalanceCostFrac s equity buyTurnover sellTurnover numSellScrips :=
      Rat.lt_of_lt_of_le hC_pos hle
    unfold netReturn
    exact Rat.sub_lt_self grossRet
      (rebalanceCostFrac s equity buyTurnover sellTurnover numSellScrips) hcf_pos

/-- Multiplicative-engine version of the monotonicity result. -/
theorem indian_cost_monotonicity_mult (s : IndianDeliverySchedule) (hv : s.Valid)
    {equity buyTurnover sellTurnover : Rat} (heq : 0 < equity)
    (hbuy : 0 ≤ buyTurnover) (hsell : 0 ≤ sellTurnover) (numSellScrips : Nat)
    (grossRet : Rat) (hg : 0 ≤ 1 + grossRet) :
    netReturnMult grossRet
        (rebalanceCostFrac s equity buyTurnover sellTurnover numSellScrips) ≤ grossRet ∧
    (0 < 1 + grossRet → 0 < numSellScrips → 0 < s.dpChargeInr →
      netReturnMult grossRet
        (rebalanceCostFrac s equity buyTurnover sellTurnover numSellScrips) < grossRet) := by
  have hcf : 0 ≤ rebalanceCostFrac s equity buyTurnover sellTurnover numSellScrips :=
    rebalanceCostFrac_nonneg hv heq hbuy hsell numSellScrips
  have hprod : 0 ≤ (1 + grossRet) *
      rebalanceCostFrac s equity buyTurnover sellTurnover numSellScrips :=
    Rat.mul_nonneg hg hcf
  have hone : (1 + grossRet) - 1 = grossRet := by
    rw [Rat.add_comm]
    exact Rat.add_sub_cancel grossRet 1
  constructor
  · unfold netReturnMult
    rw [Rat.mul_sub]
    have h1 : (1 + grossRet) * 1 - (1 + grossRet) *
        rebalanceCostFrac s equity buyTurnover sellTurnover numSellScrips ≤ (1 + grossRet) := by
      rw [Rat.mul_one]
      exact Rat.sub_le_self (1 + grossRet)
        ((1 + grossRet) * rebalanceCostFrac s equity buyTurnover sellTurnover numSellScrips)
        hprod
    have := Rat.sub_le_sub_right h1 1
    rwa [hone] at this
  · intro hgpos hn hdp
    have hC_pos : 0 < (Rat.ofNat numSellScrips * s.dpChargeInr) / equity :=
      Rat.div_pos (Rat.mul_pos (Rat.ofNat_pos hn) hdp) heq
    have hAB_nonneg : 0 ≤ buyTurnover * buyPropRate s + sellTurnover * sellPropRate s :=
      Rat.add_nonneg (Rat.mul_nonneg hbuy (buyPropRate_nonneg hv))
        (Rat.mul_nonneg hsell (sellPropRate_nonneg hv))
    have hle : (Rat.ofNat numSellScrips * s.dpChargeInr) / equity ≤
        rebalanceCostFrac s equity buyTurnover sellTurnover numSellScrips := by
      unfold rebalanceCostFrac
      rw [Rat.add_comm]
      exact Rat.le_add_of_nonneg_right hAB_nonneg
    have hcf_pos : 0 < rebalanceCostFrac s equity buyTurnover sellTurnover numSellScrips :=
      Rat.lt_of_lt_of_le hC_pos hle
    have hprod_pos : 0 < (1 + grossRet) *
        rebalanceCostFrac s equity buyTurnover sellTurnover numSellScrips :=
      Rat.mul_pos hgpos hcf_pos
    unfold netReturnMult
    rw [Rat.mul_sub]
    have h1 : (1 + grossRet) * 1 - (1 + grossRet) *
        rebalanceCostFrac s equity buyTurnover sellTurnover numSellScrips < (1 + grossRet) := by
      rw [Rat.mul_one]
      exact Rat.sub_lt_self (1 + grossRet)
        ((1 + grossRet) * rebalanceCostFrac s equity buyTurnover sellTurnover numSellScrips)
        hprod_pos
    have := Rat.sub_lt_sub_right h1 1
    rwa [hone] at this

/-! ## The exact 2026 NSE delivery schedule -/

def nseDelivery2026 : IndianDeliverySchedule where
  brokeragePct := 0
  sttBuyPct := 1 / 1000
  sttSellPct := 1 / 1000
  nseTxnPct := 297 / 10000000
  ipftPct := 1 / 1000000
  sebiPct := 1 / 1000000
  stampBuyPct := 15 / 100000
  gstPct := 18 / 100
  dpChargeInr := 1534 / 100
  slippageRate := 0

theorem nseDelivery2026_valid : nseDelivery2026.Valid := by
  refine ⟨Rat.le_refl 0, ?_, ?_, ?_, ?_, ?_, ?_, ?_, ?_, Rat.le_refl 0⟩
  all_goals
    exact Rat.le_of_lt (Rat.div_pos (Rat.ofNat_pos (by decide)) (Rat.ofNat_pos (by decide)))

theorem nseDelivery2026_dp_eq : nseDelivery2026.dpChargeInr = 1534 / 100 := rfl

theorem nseDelivery2026_dp_pos : 0 < nseDelivery2026.dpChargeInr := by
  rw [nseDelivery2026_dp_eq]
  exact Rat.div_pos (Rat.ofNat_pos (by decide)) (Rat.ofNat_pos (by decide))

theorem nseDelivery2026_buy_rate_pos : 0 < buyPropRate nseDelivery2026 :=
  Rat.lt_of_lt_of_le
    (Rat.div_pos (Rat.ofNat_pos (by decide)) (Rat.ofNat_pos (by decide)))
    (sttBuy_le_buyPropRate nseDelivery2026_valid)

theorem nseDelivery2026_sell_rate_pos : 0 < sellPropRate nseDelivery2026 :=
  Rat.lt_of_lt_of_le
    (Rat.div_pos (Rat.ofNat_pos (by decide)) (Rat.ofNat_pos (by decide)))
    (sttSell_le_sellPropRate nseDelivery2026_valid)

end StratMinerProofs
