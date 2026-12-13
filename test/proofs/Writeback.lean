-- Model of omarchy-apply-writeback. Input in KiB, limits in whole MiB.
def dirty (kib : Nat) (fast : Bool) : Nat :=
  min (if fast then 512 else 256) (max 64 (kib / 16384))

theorem limits (kib : Nat) (fast : Bool) :
    let limit := dirty kib fast
    let background := limit / 4
    64 ≤ limit ∧ limit ≤ 512 ∧ 16 ≤ background ∧ background ≤ 128 ∧
    background < limit ∧ (fast = false → limit ≤ 256) ∧
    (1048576 ≤ kib → limit * 16384 ≤ kib) := by
  cases fast <;> simp [dirty] <;> omega

theorem monotone (a b : Nat) (fast : Bool) (h : a ≤ b) :
    dirty a fast ≤ dirty b fast := by
  unfold dirty
  omega

theorem conservative (kib : Nat) : dirty kib false ≤ dirty kib true := by
  simp [dirty]
  omega
