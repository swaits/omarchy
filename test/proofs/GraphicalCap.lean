-- Run with Lean 4. The kernel reports KiB, the generated drop-in uses whole MiB.
def graphicalMax (kib : Nat) : Option Nat :=
  if kib < 41943040 then none else some (kib / 1024 - 11264)

theorem graphical_reserve (kib cap : Nat) (h : graphicalMax kib = some cap) :
    29696 ≤ cap ∧ 11264 * 1024 ≤ kib - cap * 1024 ∧
    kib - cap * 1024 < 11265 * 1024 := by
  unfold graphicalMax at h
  split at h
  · contradiction
  · injection h
    omega
