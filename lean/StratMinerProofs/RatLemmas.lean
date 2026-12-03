import Init

/-!
# Rational arithmetic lemmas for StratMinerProofs

Lean 4.16 core does not ship a general-purpose `Rat` type (the only rational
implementation in the toolchain, `Std.Internal.Rat`, is a decision-procedure
helper with no algebraic lemmas).  This module therefore constructs the field
of rational numbers from `Int` as a quotient of pairs `(num, den)` with a
strictly positive integer denominator, and proves the ordered-field and
list-sum lemmas that the strategy proofs below rely on.

Everything here is proved from `Init` alone: no Mathlib, no extra assumptions and
no unfinished proofs.
-/

namespace StratMinerProofs

/-! ## Representation -/

/-- A rational number represented as `num / den` with `0 < den`. -/
structure PreRat where
  num : Int
  den : Int
  den_pos : 0 < den

namespace PreRat

/-- Two representatives denote the same rational iff their cross products agree. -/
def rel (a b : PreRat) : Prop := a.num * b.den = b.num * a.den

theorem rel_refl (a : PreRat) : rel a a := by
  simp [rel]

theorem rel_symm {a b : PreRat} (h : rel a b) : rel b a := by
  simpa [rel] using h.symm

theorem rel_trans {a b c : PreRat} (h1 : rel a b) (h2 : rel b c) : rel a c := by
  have hb : b.den ≠ 0 := Int.ne_of_gt b.den_pos
  have key : (a.num * c.den) * b.den = (c.num * a.den) * b.den := by
    calc (a.num * c.den) * b.den
        = (a.num * b.den) * c.den := by
          simp [Int.mul_assoc, Int.mul_comm, Int.mul_left_comm]
      _ = (b.num * a.den) * c.den := by rw [h1]
      _ = (b.num * c.den) * a.den := by
          simp [Int.mul_assoc, Int.mul_comm, Int.mul_left_comm]
      _ = (c.num * b.den) * a.den := by rw [h2]
      _ = (c.num * a.den) * b.den := by
          simp [Int.mul_assoc, Int.mul_comm, Int.mul_left_comm]
  exact Int.eq_of_mul_eq_mul_right hb key

theorem rel_zero_left {a b : PreRat} (h : rel a b) (ha : a.num = 0) : b.num = 0 := by
  have h' : (0 : Int) * b.den = b.num * a.den := by simpa [rel, ha] using h
  have h'' : b.num * a.den = 0 := by simpa [Int.zero_mul] using h'.symm
  rcases Int.mul_eq_zero.mp h'' with hb | hd
  · exact hb
  · exact absurd hd (Int.ne_of_gt a.den_pos)

theorem rel_pos_left {a b : PreRat} (h : rel a b) (ha : 0 < a.num) : 0 < b.num := by
  have h1 : 0 < a.num * b.den := Int.mul_pos ha b.den_pos
  rw [show rel a b from h] at h1
  have h2 : (0 : Int) * a.den < b.num * a.den := by simpa [Int.zero_mul] using h1
  exact Int.lt_of_mul_lt_mul_right h2 (Int.le_of_lt a.den_pos)

theorem rel_neg_left {a b : PreRat} (h : rel a b) (ha : a.num < 0) : b.num < 0 := by
  have ha' : 0 < -a.num := by omega
  have h1 : 0 < (-a.num) * b.den := Int.mul_pos ha' b.den_pos
  have h2 : 0 < -(b.num * a.den) := by
    calc (0 : Int) < (-a.num) * b.den := h1
      _ = -(a.num * b.den) := by simp [Int.neg_mul]
      _ = -(b.num * a.den) := by rw [show rel a b from h]
  have h3 : b.num * a.den < 0 := by omega
  have h4 : b.num * a.den < (0 : Int) * a.den := by simpa [Int.zero_mul] using h3
  exact Int.lt_of_mul_lt_mul_right h4 (Int.le_of_lt a.den_pos)

end PreRat

instance preRatSetoid : Setoid PreRat where
  r := PreRat.rel
  iseqv := ⟨PreRat.rel_refl, PreRat.rel_symm, PreRat.rel_trans⟩

/-- The rational numbers. -/
def Rat : Type := Quotient preRatSetoid

namespace PreRat

def add (a b : PreRat) : PreRat :=
  ⟨a.num * b.den + b.num * a.den, a.den * b.den, Int.mul_pos a.den_pos b.den_pos⟩

def neg (a : PreRat) : PreRat :=
  ⟨-a.num, a.den, a.den_pos⟩

def mul (a b : PreRat) : PreRat :=
  ⟨a.num * b.num, a.den * b.den, Int.mul_pos a.den_pos b.den_pos⟩

def zero : PreRat := ⟨0, 1, by decide⟩

def one : PreRat := ⟨1, 1, by decide⟩

def ofNat (n : Nat) : PreRat := ⟨(n : Int), 1, by decide⟩

def inv (a : PreRat) : PreRat :=
  if h : a.num = 0 then zero
  else if hp : 0 < a.num then ⟨a.den, a.num, hp⟩
  else ⟨-a.den, -a.num, by omega⟩

theorem add_respects {a a' b b' : PreRat} (ha : rel a a') (hb : rel b b') :
    rel (add a b) (add a' b') := by
  show (a.num * b.den + b.num * a.den) * (a'.den * b'.den)
      = (a'.num * b'.den + b'.num * a'.den) * (a.den * b.den)
  calc (a.num * b.den + b.num * a.den) * (a'.den * b'.den)
      = (a.num * a'.den) * (b.den * b'.den) + (b.num * b'.den) * (a.den * a'.den) := by
        simp [Int.add_mul, Int.mul_add, Int.mul_assoc, Int.mul_left_comm, Int.mul_comm]
    _ = (a'.num * a.den) * (b.den * b'.den) + (b'.num * b.den) * (a.den * a'.den) := by
        rw [ha, hb]
    _ = (a'.num * b'.den + b'.num * a'.den) * (a.den * b.den) := by
        simp [Int.add_mul, Int.mul_add, Int.mul_assoc, Int.mul_left_comm, Int.mul_comm]

theorem neg_respects {a a' : PreRat} (ha : rel a a') : rel (neg a) (neg a') := by
  show -a.num * a'.den = -a'.num * a.den
  have h : -(a.num * a'.den) = -(a'.num * a.den) := by rw [ha]
  simpa [Int.neg_mul] using h

theorem mul_respects {a a' b b' : PreRat} (ha : rel a a') (hb : rel b b') :
    rel (mul a b) (mul a' b') := by
  show (a.num * b.num) * (a'.den * b'.den) = (a'.num * b'.num) * (a.den * b.den)
  calc (a.num * b.num) * (a'.den * b'.den)
      = (a.num * a'.den) * (b.num * b'.den) := by
        simp [Int.mul_assoc, Int.mul_left_comm, Int.mul_comm]
    _ = (a'.num * a.den) * (b'.num * b.den) := by rw [ha, hb]
    _ = (a'.num * b'.num) * (a.den * b.den) := by
        simp [Int.mul_assoc, Int.mul_left_comm, Int.mul_comm]

theorem inv_respects {a a' : PreRat} (ha : rel a a') : rel (inv a) (inv a') := by
  by_cases h0 : a.num = 0
  · have h0' : a'.num = 0 := rel_zero_left ha h0
    simp [inv, h0, h0', rel_refl]
  · have h0' : a'.num ≠ 0 := by
      intro h; exact h0 (by
        have := rel_zero_left (rel_symm ha) h
        exact this)
    by_cases hp : 0 < a.num
    · have hp' : 0 < a'.num := rel_pos_left ha hp
      simp [inv, h0, h0', hp, hp']
      show a.den * a'.num = a'.den * a.num
      simpa [Int.mul_comm] using ha.symm
    · have hn : a.num < 0 := by omega
      have hn' : a'.num < 0 := rel_neg_left ha hn
      have hp' : ¬ 0 < a'.num := by omega
      simp [inv, h0, h0', hp, hp']
      show (-a.den) * (-a'.num) = (-a'.den) * (-a.num)
      calc (-a.den) * (-a'.num) = a.den * a'.num := by
            simp [Int.neg_mul, Int.mul_neg, Int.neg_neg]
        _ = a'.den * a.num := by simpa [Int.mul_comm] using ha.symm
        _ = (-a'.den) * (-a.num) := by
            simp [Int.neg_mul, Int.mul_neg, Int.neg_neg]

/-- Comparison on representatives: cross-multiply by the positive denominators. -/
def le (a b : PreRat) : Prop := a.num * b.den ≤ b.num * a.den

def lt (a b : PreRat) : Prop := a.num * b.den < b.num * a.den

instance (a b : PreRat) : Decidable (le a b) :=
  inferInstanceAs (Decidable (a.num * b.den ≤ b.num * a.den))

instance (a b : PreRat) : Decidable (lt a b) :=
  inferInstanceAs (Decidable (a.num * b.den < b.num * a.den))

theorem le_respects {a a' b b' : PreRat} (ha : rel a a') (hb : rel b b') :
    le a b ↔ le a' b' := by
  have hposa : 0 < a.den * b.den := Int.mul_pos a.den_pos b.den_pos
  have hposb : 0 < a'.den * b'.den := Int.mul_pos a'.den_pos b'.den_pos
  constructor
  · intro h
    have m1 : (a.num * b.den) * (a'.den * b'.den) ≤ (b.num * a.den) * (a'.den * b'.den) :=
      Int.mul_le_mul_of_nonneg_right h (Int.le_of_lt hposb)
    have e2 : (b.num * b'.den) * (a.den * a'.den) = (b'.num * b.den) * (a.den * a'.den) := by
      rw [hb]
    have m2 : (a'.num * b'.den) * (a.den * b.den) ≤ (b'.num * a'.den) * (a.den * b.den) := by
      calc (a'.num * b'.den) * (a.den * b.den)
          = (a'.num * a.den) * (b.den * b'.den) := by
            simp [Int.mul_assoc, Int.mul_left_comm, Int.mul_comm]
        _ = (a.num * a'.den) * (b.den * b'.den) := by rw [← ha]
        _ = (a.num * b.den) * (a'.den * b'.den) := by
            simp [Int.mul_assoc, Int.mul_left_comm, Int.mul_comm]
        _ ≤ (b.num * a.den) * (a'.den * b'.den) := m1
        _ = (b.num * b'.den) * (a.den * a'.den) := by
            simp [Int.mul_assoc, Int.mul_left_comm, Int.mul_comm]
        _ = (b'.num * b.den) * (a.den * a'.den) := e2
        _ = (b'.num * a'.den) * (a.den * b.den) := by
            simp [Int.mul_assoc, Int.mul_left_comm, Int.mul_comm]
    exact Int.le_of_mul_le_mul_right m2 hposa
  · intro h
    have m1 : (a'.num * b'.den) * (a.den * b.den) ≤ (b'.num * a'.den) * (a.den * b.den) :=
      Int.mul_le_mul_of_nonneg_right h (Int.le_of_lt hposa)
    have e2 : (b'.num * b.den) * (a'.den * a.den) = (b.num * b'.den) * (a'.den * a.den) := by
      rw [hb]
    have m2 : (a.num * b.den) * (a'.den * b'.den) ≤ (b.num * a.den) * (a'.den * b'.den) := by
      calc (a.num * b.den) * (a'.den * b'.den)
          = (a.num * a'.den) * (b.den * b'.den) := by
            simp [Int.mul_assoc, Int.mul_left_comm, Int.mul_comm]
        _ = (a'.num * a.den) * (b.den * b'.den) := by rw [ha]
        _ = (a'.num * b'.den) * (a.den * b.den) := by
            simp [Int.mul_assoc, Int.mul_left_comm, Int.mul_comm]
        _ ≤ (b'.num * a'.den) * (a.den * b.den) := m1
        _ = (b'.num * b.den) * (a'.den * a.den) := by
            simp [Int.mul_assoc, Int.mul_left_comm, Int.mul_comm]
        _ = (b.num * b'.den) * (a'.den * a.den) := e2
        _ = (b.num * a.den) * (a'.den * b'.den) := by
            simp [Int.mul_assoc, Int.mul_left_comm, Int.mul_comm]
    exact Int.le_of_mul_le_mul_right m2 hposb

theorem lt_respects {a a' b b' : PreRat} (ha : rel a a') (hb : rel b b') :
    lt a b ↔ lt a' b' := by
  have hposa : 0 < a.den * b.den := Int.mul_pos a.den_pos b.den_pos
  have hposb : 0 < a'.den * b'.den := Int.mul_pos a'.den_pos b'.den_pos
  constructor
  · intro h
    have m1 : (a.num * b.den) * (a'.den * b'.den) < (b.num * a.den) * (a'.den * b'.den) :=
      Int.mul_lt_mul_of_pos_right h hposb
    have e2 : (b.num * b'.den) * (a.den * a'.den) = (b'.num * b.den) * (a.den * a'.den) := by
      rw [hb]
    have m2 : (a'.num * b'.den) * (a.den * b.den) < (b'.num * a'.den) * (a.den * b.den) := by
      calc (a'.num * b'.den) * (a.den * b.den)
          = (a'.num * a.den) * (b.den * b'.den) := by
            simp [Int.mul_assoc, Int.mul_left_comm, Int.mul_comm]
        _ = (a.num * a'.den) * (b.den * b'.den) := by rw [← ha]
        _ = (a.num * b.den) * (a'.den * b'.den) := by
            simp [Int.mul_assoc, Int.mul_left_comm, Int.mul_comm]
        _ < (b.num * a.den) * (a'.den * b'.den) := m1
        _ = (b.num * b'.den) * (a.den * a'.den) := by
            simp [Int.mul_assoc, Int.mul_left_comm, Int.mul_comm]
        _ = (b'.num * b.den) * (a.den * a'.den) := e2
        _ = (b'.num * a'.den) * (a.den * b.den) := by
            simp [Int.mul_assoc, Int.mul_left_comm, Int.mul_comm]
    exact Int.lt_of_mul_lt_mul_right m2 (Int.le_of_lt hposa)
  · intro h
    have m1 : (a'.num * b'.den) * (a.den * b.den) < (b'.num * a'.den) * (a.den * b.den) :=
      Int.mul_lt_mul_of_pos_right h hposa
    have e2 : (b'.num * b.den) * (a'.den * a.den) = (b.num * b'.den) * (a'.den * a.den) := by
      rw [hb]
    have m2 : (a.num * b.den) * (a'.den * b'.den) < (b.num * a.den) * (a'.den * b'.den) := by
      calc (a.num * b.den) * (a'.den * b'.den)
          = (a.num * a'.den) * (b.den * b'.den) := by
            simp [Int.mul_assoc, Int.mul_left_comm, Int.mul_comm]
        _ = (a'.num * a.den) * (b.den * b'.den) := by rw [ha]
        _ = (a'.num * b'.den) * (a.den * b.den) := by
            simp [Int.mul_assoc, Int.mul_left_comm, Int.mul_comm]
        _ < (b'.num * a'.den) * (a.den * b.den) := m1
        _ = (b'.num * b.den) * (a'.den * a.den) := by
            simp [Int.mul_assoc, Int.mul_left_comm, Int.mul_comm]
        _ = (b.num * b'.den) * (a'.den * a.den) := e2
        _ = (b.num * a.den) * (a'.den * b'.den) := by
            simp [Int.mul_assoc, Int.mul_left_comm, Int.mul_comm]
    exact Int.lt_of_mul_lt_mul_right m2 (Int.le_of_lt hposb)

end PreRat

namespace Rat

def mk (a : PreRat) : Rat := Quotient.mk preRatSetoid a

theorem mk_rel {a b : PreRat} (h : mk a = mk b) : PreRat.rel a b :=
  Quotient.exact h

theorem mk_eq {a b : PreRat} (h : PreRat.rel a b) : mk a = mk b :=
  Quotient.sound h

def add (x y : Rat) : Rat :=
  Quotient.lift₂ (fun a b => mk (PreRat.add a b))
    (fun _ _ _ _ ha hb => mk_eq (PreRat.add_respects ha hb)) x y

def neg (x : Rat) : Rat :=
  Quotient.lift (fun a => mk (PreRat.neg a))
    (fun _ _ h => mk_eq (PreRat.neg_respects h)) x

def mul (x y : Rat) : Rat :=
  Quotient.lift₂ (fun a b => mk (PreRat.mul a b))
    (fun _ _ _ _ ha hb => mk_eq (PreRat.mul_respects ha hb)) x y

def zero : Rat := mk PreRat.zero

def one : Rat := mk PreRat.one

def ofNat (n : Nat) : Rat := mk (PreRat.ofNat n)

def inv (x : Rat) : Rat :=
  Quotient.lift (fun a => mk (PreRat.inv a))
    (fun _ _ h => mk_eq (PreRat.inv_respects h)) x

instance : Add Rat := ⟨add⟩
instance : Neg Rat := ⟨neg⟩
instance : Mul Rat := ⟨mul⟩
instance : Zero Rat := ⟨zero⟩
instance (n : Nat) : OfNat Rat n := ⟨ofNat n⟩
instance : Sub Rat := ⟨fun x y => add x (neg y)⟩
instance : Div Rat := ⟨fun x y => mul x (inv y)⟩

@[simp] theorem add_mk (a b : PreRat) : mk a + mk b = mk (PreRat.add a b) := rfl
@[simp] theorem neg_mk (a : PreRat) : -(mk a) = mk (PreRat.neg a) := rfl
@[simp] theorem mul_mk (a b : PreRat) : mk a * mk b = mk (PreRat.mul a b) := rfl
@[simp] theorem sub_mk (a b : PreRat) : mk a - mk b = mk (PreRat.add a (PreRat.neg b)) := rfl
@[simp] theorem inv_mk (a : PreRat) : Rat.inv (mk a) = mk (PreRat.inv a) := rfl
@[simp] theorem ofNat_mk (n : Nat) : ofNat n = mk (PreRat.ofNat n) := rfl

macro "rat_ring" : tactic =>
  `(tactic| simp [PreRat.rel, PreRat.add, PreRat.neg, PreRat.mul, PreRat.zero, PreRat.one,
      PreRat.ofNat, Int.add_mul, Int.mul_add, Int.mul_assoc, Int.mul_left_comm, Int.mul_comm,
      Int.add_assoc, Int.add_comm, Int.add_left_comm, Int.sub_eq_add_neg,
      Int.add_right_neg, Int.add_left_neg, Int.add_zero, Int.zero_add,
      Int.mul_zero, Int.zero_mul, Int.mul_one, Int.one_mul,
      Int.neg_neg, Int.neg_zero, Int.neg_mul, Int.mul_neg])

theorem add_comm (x y : Rat) : x + y = y + x := by
  refine Quotient.inductionOn₂ x y (fun a b => ?_)
  apply mk_eq
  rat_ring

theorem add_assoc (x y z : Rat) : x + y + z = x + (y + z) := by
  refine Quotient.inductionOn₃ x y z (fun a b c => ?_)
  apply mk_eq
  rat_ring

theorem add_zero (x : Rat) : x + 0 = x := by
  refine Quotient.inductionOn x (fun a => ?_)
  apply mk_eq
  rat_ring

theorem zero_add (x : Rat) : 0 + x = x := by
  rw [add_comm, add_zero]

theorem neg_add_cancel (x : Rat) : -x + x = 0 := by
  refine Quotient.inductionOn x (fun a => ?_)
  apply mk_eq
  rat_ring

theorem add_neg_cancel (x : Rat) : x + -x = 0 := by
  rw [add_comm, neg_add_cancel]

theorem sub_eq_add_neg (x y : Rat) : x - y = x + -y := rfl

theorem mul_comm (x y : Rat) : x * y = y * x := by
  refine Quotient.inductionOn₂ x y (fun a b => ?_)
  apply mk_eq
  rat_ring

theorem mul_assoc (x y z : Rat) : x * y * z = x * (y * z) := by
  refine Quotient.inductionOn₃ x y z (fun a b c => ?_)
  apply mk_eq
  rat_ring

theorem mul_one (x : Rat) : x * 1 = x := by
  refine Quotient.inductionOn x (fun a => ?_)
  apply mk_eq
  rat_ring

theorem one_mul (x : Rat) : 1 * x = x := by
  rw [mul_comm, mul_one]

theorem mul_zero (x : Rat) : x * 0 = 0 := by
  refine Quotient.inductionOn x (fun a => ?_)
  apply mk_eq
  rat_ring

theorem zero_mul (x : Rat) : 0 * x = 0 := by
  rw [mul_comm, mul_zero]

theorem left_distrib (x y z : Rat) : x * (y + z) = x * y + x * z := by
  refine Quotient.inductionOn₃ x y z (fun a b c => ?_)
  apply mk_eq
  rat_ring

theorem right_distrib (x y z : Rat) : (x + y) * z = x * z + y * z := by
  rw [mul_comm, left_distrib, mul_comm z x, mul_comm z y]

theorem sub_eq_add_neg' (x y : Rat) : x - y = x + -y := rfl

theorem sub_add_cancel (x y : Rat) : x - y + y = x := by
  rw [sub_eq_add_neg, add_assoc, neg_add_cancel, add_zero]

theorem add_sub_cancel (x y : Rat) : x + y - y = x := by
  rw [sub_eq_add_neg, add_assoc, add_neg_cancel, add_zero]

/-! ## Order -/

def le (x y : Rat) : Prop :=
  Quotient.lift₂ (fun a b => PreRat.le a b)
    (fun _ _ _ _ ha hb => propext (PreRat.le_respects ha hb)) x y

def lt (x y : Rat) : Prop :=
  Quotient.lift₂ (fun a b => PreRat.lt a b)
    (fun _ _ _ _ ha hb => propext (PreRat.lt_respects ha hb)) x y

instance : LE Rat := ⟨le⟩
instance : LT Rat := ⟨lt⟩

@[simp] theorem le_mk (a b : PreRat) : (mk a ≤ mk b) = PreRat.le a b := rfl

@[simp] theorem lt_mk (a b : PreRat) : (mk a < mk b) = PreRat.lt a b := rfl

theorem le_refl (x : Rat) : x ≤ x := by
  refine Quotient.inductionOn x (fun a => ?_)
  show PreRat.le a a
  exact Int.le_refl _

theorem le_trans {x y z : Rat} (h1 : x ≤ y) (h2 : y ≤ z) : x ≤ z := by
  revert h1 h2
  refine Quotient.inductionOn₃ x y z (fun a b c => ?_)
  intro h1 h2
  show PreRat.le a c
  have hb : 0 < b.den := b.den_pos
  have h1' : (a.num * b.den) * c.den ≤ (b.num * a.den) * c.den :=
    Int.mul_le_mul_of_nonneg_right h1 (Int.le_of_lt c.den_pos)
  have h2' : (b.num * c.den) * a.den ≤ (c.num * b.den) * a.den :=
    Int.mul_le_mul_of_nonneg_right h2 (Int.le_of_lt a.den_pos)
  have hsum : (a.num * c.den) * b.den ≤ (c.num * a.den) * b.den := by
    calc (a.num * c.den) * b.den
        = (a.num * b.den) * c.den := by rat_ring
      _ ≤ (b.num * a.den) * c.den := h1'
      _ = (b.num * c.den) * a.den := by rat_ring
      _ ≤ (c.num * b.den) * a.den := h2'
      _ = (c.num * a.den) * b.den := by rat_ring
  exact Int.le_of_mul_le_mul_right hsum hb

theorem le_antisymm {x y : Rat} (h1 : x ≤ y) (h2 : y ≤ x) : x = y := by
  revert h1 h2
  refine Quotient.inductionOn₂ x y (fun a b => ?_)
  intro h1 h2
  apply mk_eq
  show PreRat.rel a b
  have h1' : a.num * b.den ≤ b.num * a.den := h1
  have h2' : b.num * a.den ≤ a.num * b.den := h2
  exact Int.le_antisymm h1' h2'

theorem le_total (x y : Rat) : x ≤ y ∨ y ≤ x := by
  refine Quotient.inductionOn₂ x y (fun a b => ?_)
  rcases Int.le_total (a.num * b.den) (b.num * a.den) with h | h
  · exact Or.inl h
  · exact Or.inr h

theorem lt_iff_le_not_le {x y : Rat} : x < y ↔ x ≤ y ∧ ¬ y ≤ x := by
  refine Quotient.inductionOn₂ x y (fun a b => ?_)
  exact Int.lt_iff_le_not_le

theorem le_of_lt {x y : Rat} (h : x < y) : x ≤ y := by
  rw [lt_iff_le_not_le] at h
  exact h.1

theorem lt_of_le_of_lt {x y z : Rat} (h1 : x ≤ y) (h2 : y < z) : x < z := by
  revert h1 h2
  refine Quotient.inductionOn₃ x y z (fun a b c => ?_)
  intro h1 h2
  rw [lt_iff_le_not_le] at h2 ⊢
  constructor
  · exact le_trans h1 h2.1
  · intro h
    exact h2.2 (le_trans h h1)

theorem lt_of_lt_of_le {x y z : Rat} (h1 : x < y) (h2 : y ≤ z) : x < z := by
  revert h1 h2
  refine Quotient.inductionOn₃ x y z (fun a b c => ?_)
  intro h1 h2
  rw [lt_iff_le_not_le] at h1 ⊢
  constructor
  · exact le_trans h1.1 h2
  · intro h
    exact h1.2 (le_trans h2 h)

theorem not_le_of_lt {x y : Rat} (h : x < y) : ¬ y ≤ x := by
  rw [lt_iff_le_not_le] at h
  exact h.2

theorem not_lt_of_le {x y : Rat} (h : x ≤ y) : ¬ y < x := by
  intro h'
  exact (not_le_of_lt h') h

macro "rat_pre" : tactic =>
  `(tactic| simp [PreRat.le, PreRat.lt, PreRat.add, PreRat.mul, PreRat.ofNat, PreRat.neg,
      PreRat.zero, PreRat.one, Int.add_mul, Int.mul_add, Int.mul_assoc, Int.mul_left_comm,
      Int.mul_comm, Int.add_assoc, Int.add_comm, Int.add_left_comm])

theorem zero_le_one : (0 : Rat) ≤ 1 := by
  show PreRat.le (PreRat.ofNat 0) (PreRat.ofNat 1)
  rat_pre

theorem add_le_add {a b c d : Rat} (h1 : a ≤ b) (h2 : c ≤ d) : a + c ≤ b + d := by
  revert h1 h2
  refine Quotient.inductionOn₂ a b (fun a' b' => ?_)
  refine Quotient.inductionOn₂ c d (fun c' d' => ?_)
  intro h1 h2
  show PreRat.le (PreRat.add a' c') (PreRat.add b' d')
  have h1' : a'.num * b'.den ≤ b'.num * a'.den := h1
  have h2' : c'.num * d'.den ≤ d'.num * c'.den := h2
  have hsum : (a'.num * b'.den) * (c'.den * d'.den) + (c'.num * d'.den) * (a'.den * b'.den)
      ≤ (b'.num * a'.den) * (c'.den * d'.den) + (d'.num * c'.den) * (a'.den * b'.den) :=
    Int.add_le_add
      (Int.mul_le_mul_of_nonneg_right h1'
        (Int.mul_nonneg (Int.le_of_lt c'.den_pos) (Int.le_of_lt d'.den_pos)))
      (Int.mul_le_mul_of_nonneg_right h2'
        (Int.mul_nonneg (Int.le_of_lt a'.den_pos) (Int.le_of_lt b'.den_pos)))
  simp [PreRat.le, PreRat.lt, PreRat.add, PreRat.mul, PreRat.ofNat, PreRat.neg, PreRat.zero, PreRat.one, Int.add_mul, Int.mul_add, Int.mul_assoc, Int.mul_left_comm, Int.mul_comm, Int.add_assoc, Int.add_comm, Int.add_left_comm] at hsum ⊢
  exact hsum

theorem add_le_add_left {a b : Rat} (h : a ≤ b) (c : Rat) : c + a ≤ c + b :=
  add_le_add (le_refl c) h

theorem add_le_add_right {a b : Rat} (h : a ≤ b) (c : Rat) : a + c ≤ b + c :=
  add_le_add h (le_refl c)

theorem add_lt_add_left {a b : Rat} (h : a < b) (c : Rat) : c + a < c + b := by
  revert h
  refine Quotient.inductionOn₃ c a b (fun c' a' b' => ?_)
  intro h
  show PreRat.lt (PreRat.add c' a') (PreRat.add c' b')
  have h' : a'.num * b'.den < b'.num * a'.den := h
  have hm : (a'.num * b'.den) * (c'.den * c'.den) < (b'.num * a'.den) * (c'.den * c'.den) :=
    Int.mul_lt_mul_of_pos_right h' (Int.mul_pos c'.den_pos c'.den_pos)
  have key : c'.num * a'.den * c'.den * b'.den + (a'.num * b'.den) * (c'.den * c'.den)
      < c'.num * a'.den * c'.den * b'.den + (b'.num * a'.den) * (c'.den * c'.den) :=
    Int.add_lt_add_left hm _
  simp [PreRat.le, PreRat.lt, PreRat.add, PreRat.mul, PreRat.ofNat, PreRat.neg, PreRat.zero, PreRat.one, Int.add_mul, Int.mul_add, Int.mul_assoc, Int.mul_left_comm, Int.mul_comm, Int.add_assoc, Int.add_comm, Int.add_left_comm] at key ⊢
  exact key

theorem add_lt_add_right {a b : Rat} (h : a < b) (c : Rat) : a + c < b + c := by
  rw [add_comm a c, add_comm b c]
  exact add_lt_add_left h c

theorem le_add_of_nonneg_right {a b : Rat} (h : 0 ≤ b) : a ≤ a + b := by
  have := add_le_add_left h a
  rwa [add_zero] at this

theorem add_eq_zero_of_nonneg {a b : Rat} (ha : 0 ≤ a) (hb : 0 ≤ b) (h : a + b = 0) :
    a = 0 ∧ b = 0 := by
  have h1 : a ≤ 0 := by
    have h' : a ≤ a + b := le_add_of_nonneg_right hb
    rwa [h] at h'
  have ha0 : a = 0 := le_antisymm h1 ha
  have hb0 : b = 0 := by
    have h' : b ≤ a + b := by
      rw [add_comm]
      exact le_add_of_nonneg_right ha
    rw [h] at h'
    exact le_antisymm h' hb
  exact ⟨ha0, hb0⟩

theorem mul_nonneg {a b : Rat} (ha : 0 ≤ a) (hb : 0 ≤ b) : 0 ≤ a * b := by
  revert ha hb
  refine Quotient.inductionOn₂ a b (fun a' b' => ?_)
  intro ha hb
  show PreRat.le (PreRat.ofNat 0) (PreRat.mul a' b')
  have ha' : 0 ≤ a'.num := by
    have := ha
    change PreRat.le (PreRat.ofNat 0) a' at this
    simpa [PreRat.le, PreRat.ofNat] using this
  have hb' : 0 ≤ b'.num := by
    have := hb
    change PreRat.le (PreRat.ofNat 0) b' at this
    simpa [PreRat.le, PreRat.ofNat] using this
  rat_pre
  exact Int.mul_nonneg ha' hb'

theorem mul_pos {a b : Rat} (ha : 0 < a) (hb : 0 < b) : 0 < a * b := by
  revert ha hb
  refine Quotient.inductionOn₂ a b (fun a' b' => ?_)
  intro ha hb
  show PreRat.lt (PreRat.ofNat 0) (PreRat.mul a' b')
  have ha' : 0 < a'.num := by
    have := ha
    change PreRat.lt (PreRat.ofNat 0) a' at this
    simpa [PreRat.lt, PreRat.ofNat] using this
  have hb' : 0 < b'.num := by
    have := hb
    change PreRat.lt (PreRat.ofNat 0) b' at this
    simpa [PreRat.lt, PreRat.ofNat] using this
  rat_pre
  exact Int.mul_pos ha' hb'

theorem mul_le_mul_of_nonneg_left {a b : Rat} (h : a ≤ b) {c : Rat} (hc : 0 ≤ c) :
    c * a ≤ c * b := by
  revert h hc
  refine Quotient.inductionOn₃ c a b (fun c' a' b' => ?_)
  intro h hc
  show PreRat.le (PreRat.mul c' a') (PreRat.mul c' b')
  have h' : a'.num * b'.den ≤ b'.num * a'.den := h
  have hc' : 0 ≤ c'.num := by
    have := hc
    change PreRat.le (PreRat.ofNat 0) c' at this
    simpa [PreRat.le, PreRat.ofNat] using this
  have hm : (a'.num * b'.den) * (c'.num * c'.den) ≤ (b'.num * a'.den) * (c'.num * c'.den) :=
    Int.mul_le_mul_of_nonneg_right h'
      (Int.mul_nonneg hc' (Int.le_of_lt c'.den_pos))
  simp [PreRat.le, PreRat.lt, PreRat.add, PreRat.mul, PreRat.ofNat, PreRat.neg, PreRat.zero, PreRat.one, Int.add_mul, Int.mul_add, Int.mul_assoc, Int.mul_left_comm, Int.mul_comm, Int.add_assoc, Int.add_comm, Int.add_left_comm] at hm ⊢
  exact hm

theorem mul_le_mul_of_nonneg_right {a b : Rat} (h : a ≤ b) {c : Rat} (hc : 0 ≤ c) :
    a * c ≤ b * c := by
  rw [mul_comm a c, mul_comm b c]
  exact mul_le_mul_of_nonneg_left h hc

theorem mul_lt_mul_of_pos_left {a b : Rat} (h : a < b) {c : Rat} (hc : 0 < c) :
    c * a < c * b := by
  revert h hc
  refine Quotient.inductionOn₃ c a b (fun c' a' b' => ?_)
  intro h hc
  show PreRat.lt (PreRat.mul c' a') (PreRat.mul c' b')
  have h' : a'.num * b'.den < b'.num * a'.den := h
  have hc' : 0 < c'.num := by
    have := hc
    change PreRat.lt (PreRat.ofNat 0) c' at this
    simpa [PreRat.lt, PreRat.ofNat] using this
  have hm : (a'.num * b'.den) * (c'.num * c'.den) < (b'.num * a'.den) * (c'.num * c'.den) :=
    Int.mul_lt_mul_of_pos_right h' (Int.mul_pos hc' c'.den_pos)
  simp [PreRat.le, PreRat.lt, PreRat.add, PreRat.mul, PreRat.ofNat, PreRat.neg, PreRat.zero, PreRat.one, Int.add_mul, Int.mul_add, Int.mul_assoc, Int.mul_left_comm, Int.mul_comm, Int.add_assoc, Int.add_comm, Int.add_left_comm] at hm ⊢
  exact hm

theorem mul_lt_mul_of_pos_right {a b : Rat} (h : a < b) {c : Rat} (hc : 0 < c) :
    a * c < b * c := by
  rw [mul_comm a c, mul_comm b c]
  exact mul_lt_mul_of_pos_left h hc

theorem mul_eq_zero {a b : Rat} (h : a * b = 0) : a = 0 ∨ b = 0 := by
  revert h
  refine Quotient.inductionOn₂ a b (fun a' b' => ?_)
  intro h
  have h' : a'.num * b'.num = 0 := by
    have := mk_rel h
    simpa [PreRat.rel, PreRat.mul, PreRat.ofNat] using this
  rcases Int.mul_eq_zero.mp h' with ha | hb
  · left
    apply mk_eq
    simpa [PreRat.rel, PreRat.ofNat] using ha
  · right
    apply mk_eq
    simpa [PreRat.rel, PreRat.ofNat] using hb

theorem mul_ne_zero {a b : Rat} (ha : a ≠ 0) (hb : b ≠ 0) : a * b ≠ 0 := by
  intro h
  rcases mul_eq_zero h with h' | h'
  · exact ha h'
  · exact hb h'

theorem one_ne_zero : (1 : Rat) ≠ 0 := by
  intro h
  have h' : (1 : Int) * 1 = 0 * 1 := mk_rel h
  exact absurd h' (by decide)

theorem lt_of_le_of_ne {a b : Rat} (h : a ≤ b) (hne : a ≠ b) : a < b := by
  rw [lt_iff_le_not_le]
  refine ⟨h, fun h' => ?_⟩
  exact hne (le_antisymm h h')

theorem zero_lt_one : (0 : Rat) < 1 :=
  lt_of_le_of_ne zero_le_one (fun h => one_ne_zero h.symm)

/-! ## Negation, subtraction and division -/

theorem neg_zero : -(0 : Rat) = 0 := by
  have h := neg_add_cancel (0 : Rat)
  rwa [add_zero] at h

theorem neg_neg (x : Rat) : - -x = x := by
  refine Quotient.inductionOn x (fun a => ?_)
  apply mk_eq
  rat_ring

theorem neg_nonpos {x : Rat} (h : 0 ≤ x) : -x ≤ 0 := by
  revert h
  refine Quotient.inductionOn x (fun a => ?_)
  intro h
  show PreRat.le (PreRat.neg a) (PreRat.ofNat 0)
  have ha : 0 ≤ a.num := by
    have := h
    change PreRat.le (PreRat.ofNat 0) a at this
    simpa [PreRat.le, PreRat.ofNat] using this
  simp [PreRat.le, PreRat.neg, PreRat.ofNat]
  omega

theorem neg_neg_iff {x : Rat} (h : 0 < x) : -x < 0 := by
  revert h
  refine Quotient.inductionOn x (fun a => ?_)
  intro h
  show PreRat.lt (PreRat.neg a) (PreRat.ofNat 0)
  have ha : 0 < a.num := by
    have := h
    change PreRat.lt (PreRat.ofNat 0) a at this
    simpa [PreRat.lt, PreRat.ofNat] using this
  simp [PreRat.lt, PreRat.neg, PreRat.ofNat]
  omega

theorem mul_neg (a b : Rat) : a * (-b) = -(a * b) := by
  refine Quotient.inductionOn₂ a b (fun a' b' => ?_)
  apply mk_eq
  rat_ring

theorem neg_mul (a b : Rat) : (-a) * b = -(a * b) := by
  rw [mul_comm, mul_neg, mul_comm]

theorem mul_sub (a b c : Rat) : a * (b - c) = a * b - a * c := by
  rw [sub_eq_add_neg, left_distrib, mul_neg, sub_eq_add_neg]

theorem sub_nonneg_of_le {a b : Rat} (h : a ≤ b) : 0 ≤ b - a := by
  revert h
  refine Quotient.inductionOn₂ a b (fun a' b' => ?_)
  intro h
  show PreRat.le (PreRat.ofNat 0) (PreRat.add b' (PreRat.neg a'))
  have h' : a'.num * b'.den ≤ b'.num * a'.den := h
  simp [PreRat.le, PreRat.add, PreRat.neg, PreRat.ofNat]
  omega

theorem le_of_sub_nonneg {a b : Rat} (h : 0 ≤ b - a) : a ≤ b := by
  revert h
  refine Quotient.inductionOn₂ a b (fun a' b' => ?_)
  intro h
  show a'.num * b'.den ≤ b'.num * a'.den
  have h' : (0 : Int) ≤ b'.num * a'.den - a'.num * b'.den := by
    have := h
    change PreRat.le (PreRat.ofNat 0) (PreRat.add b' (PreRat.neg a')) at this
    simpa [PreRat.le, PreRat.add, PreRat.neg, PreRat.ofNat, Int.sub_eq_add_neg] using this
  have := Int.le_of_sub_nonneg h'
  omega

theorem sub_le_self (a b : Rat) (h : 0 ≤ b) : a - b ≤ a := by
  rw [sub_eq_add_neg]
  have := add_le_add (le_refl a) (neg_nonpos h)
  rwa [add_zero] at this

theorem sub_lt_self (a b : Rat) (h : 0 < b) : a - b < a := by
  rw [sub_eq_add_neg]
  have := add_lt_add_left (neg_neg_iff h) a
  rwa [add_zero] at this

theorem sub_le_sub_right {a b : Rat} (h : a ≤ b) (c : Rat) : a - c ≤ b - c := by
  rw [sub_eq_add_neg, sub_eq_add_neg]
  exact add_le_add h (le_refl _)

theorem sub_lt_sub_right {a b : Rat} (h : a < b) (c : Rat) : a - c < b - c := by
  rw [sub_eq_add_neg, sub_eq_add_neg]
  exact add_lt_add_right h _

theorem add_left_cancel {a b c : Rat} (h : a + b = a + c) : b = c := by
  revert h
  refine Quotient.inductionOn₃ a b c (fun a' b' c' => ?_)
  intro h
  apply mk_eq
  have h' : PreRat.rel (PreRat.add a' b') (PreRat.add a' c') := mk_rel h
  simp [PreRat.rel, PreRat.add, Int.add_mul, Int.mul_add] at h'
  have hcomm : (a'.num * b'.den) * (a'.den * c'.den)
      = (a'.num * c'.den) * (a'.den * b'.den) := by rat_ring
  have h2 : (b'.num * a'.den) * (a'.den * c'.den)
      = (c'.num * a'.den) * (a'.den * b'.den) := by
    rw [hcomm] at h'
    exact Int.add_left_cancel h'
  have hs : (b'.num * c'.den) * (a'.den * a'.den) = (c'.num * b'.den) * (a'.den * a'.den) := by
    have := h2
    simp [Int.mul_assoc, Int.mul_left_comm, Int.mul_comm] at this ⊢
    exact this
  exact Int.eq_of_mul_eq_mul_right (by
    have : 0 < a'.den * a'.den := Int.mul_pos a'.den_pos a'.den_pos
    exact Int.ne_of_gt this) hs

theorem add_right_cancel {a b c : Rat} (h : b + a = c + a) : b = c := by
  rw [add_comm b a, add_comm c a] at h
  exact add_left_cancel h

theorem add_eq_self {a b : Rat} (h : a + b = a) : b = 0 := by
  have h' : a + b = a + 0 := by rwa [add_zero]
  exact add_left_cancel h'

theorem ne_of_gt {a b : Rat} (h : a < b) : a ≠ b := by
  intro he
  rw [he] at h
  exact (not_lt_of_le (le_refl b)) h

theorem ne_of_lt {a b : Rat} (h : a < b) : b ≠ a := fun he => ne_of_gt h he.symm

/-! ## Inverse -/

theorem inv_pos {x : Rat} (h : 0 < x) : 0 < Rat.inv x := by
  revert h
  refine Quotient.inductionOn x (fun a => ?_)
  intro h
  show PreRat.lt (PreRat.ofNat 0) (PreRat.inv a)
  have ha : 0 < a.num := by
    have := h
    change PreRat.lt (PreRat.ofNat 0) a at this
    simpa [PreRat.lt, PreRat.ofNat] using this
  have hne : a.num ≠ 0 := Int.ne_of_gt ha
  simp [PreRat.inv, PreRat.lt, PreRat.ofNat, hne, ha]
  simpa using a.den_pos

theorem inv_nonneg {x : Rat} (h : 0 ≤ x) : 0 ≤ Rat.inv x := by
  revert h
  refine Quotient.inductionOn x (fun a => ?_)
  intro h
  show PreRat.le (PreRat.ofNat 0) (PreRat.inv a)
  have ha : 0 ≤ a.num := by
    have := h
    change PreRat.le (PreRat.ofNat 0) a at this
    simpa [PreRat.le, PreRat.ofNat] using this
  by_cases h0 : a.num = 0
  · simp [PreRat.inv, h0, PreRat.le, PreRat.zero, PreRat.ofNat]
  · have hp : 0 < a.num := by omega
    simp [PreRat.inv, h0, hp, PreRat.le, PreRat.ofNat, PreRat.zero]
    exact Int.le_of_lt a.den_pos

theorem mul_inv_cancel {x : Rat} (h : x ≠ 0) : x * Rat.inv x = 1 := by
  revert h
  refine Quotient.inductionOn x (fun a => ?_)
  intro h
  have hne : a.num ≠ 0 := by
    intro ha
    apply h
    apply mk_eq
    simpa [PreRat.rel, PreRat.ofNat] using ha
  by_cases hp : 0 < a.num
  · apply mk_eq
    simp [PreRat.rel, PreRat.mul, PreRat.inv, PreRat.one, hne, hp]
    rat_ring
  · have hn : a.num < 0 := by omega
    apply mk_eq
    simp [PreRat.rel, PreRat.mul, PreRat.inv, PreRat.one, hne, hp]
    rat_ring

theorem inv_mul_cancel {x : Rat} (h : x ≠ 0) : Rat.inv x * x = 1 := by
  rw [mul_comm, mul_inv_cancel h]

theorem le_of_mul_le_mul_right {a b c : Rat} (h : a * c ≤ b * c) (hc : 0 < c) : a ≤ b := by
  revert h hc
  refine Quotient.inductionOn₃ a b c (fun a' b' c' => ?_)
  intro h hc
  show a'.num * b'.den ≤ b'.num * a'.den
  have h' : PreRat.le (PreRat.mul a' c') (PreRat.mul b' c') := h
  simp [PreRat.le, PreRat.mul] at h'
  have hc' : 0 < c'.num := by
    have := hc
    change PreRat.lt (PreRat.ofNat 0) c' at this
    simpa [PreRat.lt, PreRat.ofNat] using this
  have hpos : 0 < c'.num * c'.den := Int.mul_pos hc' c'.den_pos
  have h'' : (a'.num * b'.den) * (c'.num * c'.den) ≤ (b'.num * a'.den) * (c'.num * c'.den) := by
    simp [Int.mul_assoc, Int.mul_left_comm, Int.mul_comm] at h' ⊢
    exact h'
  exact Int.le_of_mul_le_mul_right h'' hpos

theorem lt_of_mul_lt_mul_right {a b c : Rat} (h : a * c < b * c) (hc : 0 < c) : a < b := by
  revert h hc
  refine Quotient.inductionOn₃ a b c (fun a' b' c' => ?_)
  intro h hc
  show a'.num * b'.den < b'.num * a'.den
  have h' : PreRat.lt (PreRat.mul a' c') (PreRat.mul b' c') := h
  simp [PreRat.lt, PreRat.mul] at h'
  have hc' : 0 < c'.num := by
    have := hc
    change PreRat.lt (PreRat.ofNat 0) c' at this
    simpa [PreRat.lt, PreRat.ofNat] using this
  have hpos : 0 < c'.num * c'.den := Int.mul_pos hc' c'.den_pos
  have h'' : (a'.num * b'.den) * (c'.num * c'.den) < (b'.num * a'.den) * (c'.num * c'.den) := by
    simp [Int.mul_assoc, Int.mul_left_comm, Int.mul_comm] at h' ⊢
    exact h'
  exact Int.lt_of_mul_lt_mul_right h'' (Int.le_of_lt hpos)

theorem inv_le_one_of_one_le {x : Rat} (h : 1 ≤ x) : Rat.inv x ≤ 1 := by
  have hx : 0 < x := lt_of_lt_of_le zero_lt_one h
  have h1 : Rat.inv x * x ≤ 1 * x := by
    rw [inv_mul_cancel (ne_of_lt hx)]
    simpa [one_mul] using h
  exact le_of_mul_le_mul_right h1 hx

theorem div_eq_mul_inv (a b : Rat) : a / b = a * Rat.inv b := rfl

theorem div_nonneg {a b : Rat} (ha : 0 ≤ a) (hb : 0 ≤ b) : 0 ≤ a / b :=
  mul_nonneg ha (inv_nonneg hb)

theorem div_pos {a b : Rat} (ha : 0 < a) (hb : 0 < b) : 0 < a / b :=
  mul_pos ha (inv_pos hb)

theorem div_le_one {a b : Rat} (hb : 0 < b) (h : a ≤ b) : a / b ≤ 1 := by
  rw [div_eq_mul_inv]
  have := mul_le_mul_of_nonneg_right h (le_of_lt (inv_pos hb))
  rwa [mul_inv_cancel (fun h0 => by rw [h0] at hb; exact not_lt_of_le (le_refl _) hb)] at this

theorem div_le_self {a b : Rat} (ha : 0 ≤ a) (hb : 1 ≤ b) : a / b ≤ a := by
  rw [div_eq_mul_inv]
  have := mul_le_mul_of_nonneg_left (inv_le_one_of_one_le hb) ha
  rwa [mul_one] at this

/-! ## Natural-number embedding -/

theorem ofNat_pos {n : Nat} (h : 0 < n) : 0 < ofNat n := by
  show PreRat.lt (PreRat.ofNat 0) (PreRat.ofNat n)
  simpa [PreRat.lt, PreRat.ofNat] using (Int.ofNat_pos.mpr h)

theorem ofNat_eq_zero {n : Nat} : ofNat n = 0 ↔ n = 0 := by
  constructor
  · intro h
    have h' : (n : Int) = 0 := by simpa [PreRat.rel, PreRat.ofNat] using mk_rel h
    exact Int.ofNat_eq_zero.mp h'
  · intro h
    subst h
    rfl

/-! ## Boolean comparisons (decidable, computable) -/

def ble (x y : Rat) : Bool :=
  Quotient.lift₂ (fun a b => decide (PreRat.le a b))
    (fun _ _ _ _ ha hb =>
      decide_eq_decide.mpr (PreRat.le_respects ha hb)) x y

def blt (x y : Rat) : Bool :=
  Quotient.lift₂ (fun a b => decide (PreRat.lt a b))
    (fun _ _ _ _ ha hb =>
      decide_eq_decide.mpr (PreRat.lt_respects ha hb)) x y

@[simp] theorem ble_mk (a b : PreRat) :
    ble (mk a) (mk b) = decide (PreRat.le a b) := rfl

@[simp] theorem blt_mk (a b : PreRat) :
    blt (mk a) (mk b) = decide (PreRat.lt a b) := rfl

theorem ble_iff {x y : Rat} : (ble x y = true) ↔ x ≤ y := by
  refine Quotient.inductionOn₂ x y (fun a b => ?_)
  exact decide_eq_true_iff

theorem blt_iff {x y : Rat} : (blt x y = true) ↔ x < y := by
  refine Quotient.inductionOn₂ x y (fun a b => ?_)
  exact decide_eq_true_iff

/-! ## min / max -/

def min (a b : Rat) : Rat := if ble a b = true then a else b

def max (a b : Rat) : Rat := if ble a b = true then b else a

instance : Min Rat := ⟨min⟩
instance : Max Rat := ⟨max⟩

theorem min_le_left (a b : Rat) : min a b ≤ a := by
  unfold min
  by_cases h : ble a b = true
  · rw [if_pos h]
    exact le_refl a
  · rw [if_neg h]
    rcases le_total a b with h' | h'
    · exact absurd (ble_iff.mpr h') (fun hh => h hh)
    · exact h'

theorem min_le_right (a b : Rat) : min a b ≤ b := by
  unfold min
  by_cases h : ble a b = true
  · rw [if_pos h]
    exact ble_iff.mp h
  · rw [if_neg h]
    exact le_refl b

theorem le_min {a b c : Rat} (h1 : c ≤ a) (h2 : c ≤ b) : c ≤ min a b := by
  unfold min
  by_cases h : ble a b = true
  · rw [if_pos h]
    exact h1
  · rw [if_neg h]
    exact h2

theorem le_max_left (a b : Rat) : a ≤ max a b := by
  unfold max
  by_cases h : ble a b = true
  · rw [if_pos h]
    exact ble_iff.mp h
  · rw [if_neg h]
    exact le_refl a

theorem le_max_right (a b : Rat) : b ≤ max a b := by
  unfold max
  by_cases h : ble a b = true
  · rw [if_pos h]
    exact le_refl b
  · rw [if_neg h]
    rcases le_total a b with h' | h'
    · exact absurd (ble_iff.mpr h') (fun hh => h hh)
    · exact h'

theorem max_le {a b c : Rat} (h1 : a ≤ c) (h2 : b ≤ c) : max a b ≤ c := by
  unfold max
  by_cases h : ble a b = true
  · rw [if_pos h]
    exact h2
  · rw [if_neg h]
    exact h1

/-! ## List sums -/

def listSum : List Rat → Rat
  | [] => 0
  | x :: xs => x + listSum xs

@[simp] theorem listSum_nil : listSum [] = 0 := rfl

@[simp] theorem listSum_cons (x : Rat) (xs : List Rat) : listSum (x :: xs) = x + listSum xs :=
  rfl

theorem listSum_append (xs ys : List Rat) :
    listSum (xs ++ ys) = listSum xs + listSum ys := by
  induction xs with
  | nil => simp [zero_add]
  | cons x xs ih => simp [ih, add_assoc]

theorem add_nonneg {a b : Rat} (ha : 0 ≤ a) (hb : 0 ≤ b) : 0 ≤ a + b := by
  have := add_le_add ha hb
  simpa [zero_add] using this

theorem listSum_nonneg {l : List Rat} (h : ∀ x ∈ l, 0 ≤ x) : 0 ≤ listSum l := by
  induction l with
  | nil => rw [listSum_nil]; exact le_refl 0
  | cons x xs ih =>
    rw [listSum_cons]
    exact add_nonneg (h x (by simp)) (ih (fun y hy => h y (by simp [hy])))

theorem listSum_map_mul_right (c : Rat) (l : List Rat) :
    listSum (l.map (fun x => x * c)) = listSum l * c := by
  induction l with
  | nil => simp [zero_mul]
  | cons x xs ih =>
    rw [List.map_cons, listSum_cons, ih, listSum_cons, right_distrib]

theorem listSum_map_div (l : List Rat) (t : Rat) :
    listSum (l.map (fun x => x / t)) = listSum l / t := by
  simp only [div_eq_mul_inv]
  exact listSum_map_mul_right (Rat.inv t) l

theorem listSum_eq_zero {l : List Rat} (h : ∀ x ∈ l, 0 ≤ x) (hzero : listSum l = 0) :
    ∀ x ∈ l, x = 0 := by
  induction l with
  | nil => simp
  | cons y ys ih =>
    intro x hx
    have hy : 0 ≤ y := h y (by simp)
    have hys : ∀ z ∈ ys, 0 ≤ z := fun z hz => h z (by simp [hz])
    have hsum0 : y + listSum ys = 0 := by simpa using hzero
    have hpair := add_eq_zero_of_nonneg hy (listSum_nonneg hys) hsum0
    simp only [List.mem_cons] at hx
    rcases hx with rfl | hx'
    · exact hpair.1
    · exact ih hys hpair.2 x hx'

theorem elem_le_listSum {l : List Rat} {x : Rat} (h : ∀ y ∈ l, 0 ≤ y) (hx : x ∈ l) :
    x ≤ listSum l := by
  induction l with
  | nil => simp at hx
  | cons y ys ih =>
    rw [listSum_cons]
    simp only [List.mem_cons] at hx
    rcases hx with rfl | hx'
    · exact le_add_of_nonneg_right (listSum_nonneg (fun z hz => h z (by simp [hz])))
    · have hy : 0 ≤ y := h y (by simp)
      have hys : ∀ z ∈ ys, 0 ≤ z := fun z hz => h z (by simp [hz])
      have h1 : x ≤ listSum ys := ih hys hx'
      have h2 : listSum ys ≤ y + listSum ys := by
        rw [add_comm]
        exact le_add_of_nonneg_right hy
      exact le_trans h1 h2

theorem add_sub_cancel' (a b : Rat) : a + (b - a) = b := by
  rw [sub_eq_add_neg]
  calc a + (b + -a) = (a + b) + -a := by rw [add_assoc]
    _ = a + (b + -a) := by rw [add_assoc]
    _ = a + (-a + b) := by rw [add_comm b (-a)]
    _ = (a + -a) + b := by rw [← add_assoc]
    _ = 0 + b := by rw [add_neg_cancel]
    _ = b := zero_add b

theorem sub_eq_self {a b : Rat} : a - b = a ↔ b = 0 := by
  constructor
  · intro h
    rw [sub_eq_add_neg] at h
    have h1 : -b = 0 := add_eq_self h
    have h2 : -(-b) = -(0 : Rat) := congrArg Neg.neg h1
    simpa [neg_neg, neg_zero] using h2
  · intro h
    rw [h, sub_eq_add_neg, neg_zero, add_zero]

theorem div_self {a : Rat} (h : a ≠ 0) : a / a = 1 := by
  rw [div_eq_mul_inv]
  exact mul_inv_cancel h

theorem zero_div (a : Rat) : 0 / a = 0 := by
  rw [div_eq_mul_inv, zero_mul]

theorem div_eq_zero {a b : Rat} (hb : b ≠ 0) : a / b = 0 ↔ a = 0 := by
  have hinv : Rat.inv b ≠ 0 := by
    intro h0
    have h1 : b * Rat.inv b = 1 := mul_inv_cancel hb
    rw [h0, mul_zero] at h1
    exact one_ne_zero h1.symm
  constructor
  · intro h
    rw [div_eq_mul_inv] at h
    rcases mul_eq_zero h with h' | h'
    · exact h'
    · exact absurd h' hinv
  · intro h
    rw [h, div_eq_mul_inv, zero_mul]

theorem le_of_not_lt {a b : Rat} (h : ¬ a < b) : b ≤ a := by
  rcases le_total a b with h' | h'
  · by_cases hba : ble b a = true
    · exact ble_iff.mp hba
    · exfalso
      apply h
      rw [lt_iff_le_not_le]
      exact ⟨h', fun hle => hba (ble_iff.mpr hle)⟩
  · exact h'

theorem add_pos_of_pos_of_nonneg {a b : Rat} (ha : 0 < a) (hb : 0 ≤ b) : 0 < a + b :=
  lt_of_lt_of_le ha (le_add_of_nonneg_right hb)

theorem ofNat_nonneg (n : Nat) : 0 ≤ ofNat n := by
  show PreRat.le (PreRat.ofNat 0) (PreRat.ofNat n)
  simpa [PreRat.le, PreRat.ofNat] using (Int.ofNat_nonneg n)

theorem ofNat_ne_zero {n : Nat} (h : n ≠ 0) : ofNat n ≠ 0 := by
  intro h0
  exact h (ofNat_eq_zero.mp h0)

end Rat

end StratMinerProofs
