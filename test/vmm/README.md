# Comparing Omarchy memory policies

Use one x86-64 Linux host with KVM. This boots a fresh, headless Omarchy desktop
for every measurement. The benchmark never reconfigures host swap, cgroups or
sysctls. Run it as an ordinary user. Close heavy applications, use AC power,
and leave the machine idle. Keep the same power profile and CPU settings.

From the repository root, run the following for the stock and combined policies.

```sh
./test/vmm/run --out ~/vmm-results
```

The defaults are 2, 4, 8, 12 and 16 GiB, four virtual CPUs and one seed.
For a quick check, add `--ram 2 12`. Add `--plan` to print the upper bound on
boots without downloading anything. The first run caches about 5 GB under
`~/.cache/omarchy-vmm/537`. Allow several more GB for one disposable disk in
`/var/tmp`. Each size needs at least 4 GiB of additional available host memory.
A machine with 64 GiB installed may have much less usable after graphics
reservations. Use a roomier host for a real 64 GiB guest. To exercise the
40 GiB cap threshold, request 42 or 48 GiB when available.

On another Omarchy machine, install missing prerequisites with
`sudo pacman -S --needed qemu-system-x86 qemu-img qemu-hw-display-virtio-vga qemu-hw-display-virtio-gpu openssh curl tar python`.
Search also needs Cargo and Rust 1.85 or newer. No nested compositor or
browser opens on the host. The guest has restricted networking and no
shared host folders. An ephemeral key allows SSH on a loopback port. Only
the disposable image uses its stock account for sudo. The setup helper
requires KVM and a matching per-boot UUID before touching any settings.

## Experiments

```sh
./test/vmm/run --individual --out ~/vmm-results
./test/vmm/run --ram 2 12 --search 1 --out ~/vmm-search
./test/vmm/run --ram 2 12 --validate --repeats 3 --out ~/vmm-search
```

The first command adds one-factor comparisons to the stock and combined runs.
Zram size and compression are a joint change here. Identical effective
configurations reuse the same measurement. Each guest uses its actual
MemTotal. For example, a 16 GiB guest generally reports slightly less than
16 GiB, so half of RAM is slightly below the 8 GiB limit.

Search evaluates whole curves across the specified RAM sizes. Increase the
generation count or RAM list for broader coverage. Six initial curves plus
six proposals per generation come from heuropt 0.11 NSGA-II with seed 73.
`--search 0` measures just the initial population and controls. Reusing the
same arguments and output directory resumes interrupted runs. Results are
keyed by RAM, seed and profile. An environment fingerprint rejects a changed
harness, kernel, CPU model or QEMU version. Use a new output directory for an
independent replication. A new invocation replaces the summary for its
selected arms. Raw measurements remain in place.

The validation command remeasures stock and the observed aggregate front
with disjoint seeds starting at 100041. Use the same RAM list as the search.
Check both the aggregate and each size before selecting a curve. A new seed
changes page content and read order. It does not change the workload family.

## What runs

The pinned 4.6.1 CI image predates upstream e5252f5df. The runner verifies
SHA-256 hashes for the disk, kernel, initrd and command line. It applies
the newer session protection and pressure-only OOM policy to both arms.
It masks boot zram setup and configures an empty device after login. Checks
cover the effective session and ancestor memory minima, the graphical cap,
OOM triggers, zram size, codec, priority, absence of disk swap, zswap state,
MGLRU support and TTL, swappiness and dirty limits. This compares effective
runtime policies. It does not test installation, migrations or resume.

* Stock uses full-RAM zstd and swappiness 100 through 9 GiB of reported RAM.
  Above that it uses half-RAM lzo-rle capped at 8 GiB and swappiness 1.
* Combined uses twice RAM capped at 8 GiB with lzo-rle, swappiness 100
  through 8 GiB, 60 below 64 GiB and 10 thereafter, a 1 second MGLRU
  protection window, adaptive fast-root writeback and the earlier graphical
  cap. Neither arm uses disk swap.
* The seven numbers in a search name are swappiness in tens at 4 and
  32 GiB (interpolated over log RAM, held at the endpoints, minimum 1),
  zram in quarters of RAM capped at 8 GiB, codec (0 lzo-rle, 1 zstd),
  TTL in 250 ms units, dirty ceiling in 128 MiB units, and graphical cap
  threshold (0 for 56 GiB, 1 for 40 GiB). The VM models fast storage.

The probe times Hyprland's monitor query every 100 ms inside session.slice.
It includes late wakeups. This measures compositor IPC, not displayed frame
time. Separate app-graphical.slice units write and fsync 768 MiB, hold
an idle anonymous working set, read twelve shuffled 64 MiB ranges, and
grow a disposable leak while rereading hot data. The idle set occupies
one third of usable RAM above 1 GiB, with a 128 MiB minimum. Each page
contains half random data and half zeros. The leak grows at the greater
of 64 MiB/s and twice reported RAM per 45 seconds, up to twice RAM.
These are synthetic proxies. Repeat any promising finding on physical
hardware under a representative mix of browser tabs, builds and agents.

## Reading the output

Each trial saves its settings, timings, sample count, zram footprint,
leak progress in 128 MiB increments, guest journal and victim evidence.
`report.json` and `validation.json` contain four scores in this order.

1. Worst compositor stall in milliseconds, including missed probe wakeups.
2. Milliseconds for the fixed write and read workload together.
3. Percentage of elapsed measurement time in full memory pressure (PSI).
4. Worst percentage loss of median allocation headroom relative to stock at the same RAM size. Negative values mean a gain.

Lower is better. Each score is the worst across RAM sizes of the median
across seeds. A null score means at least one run lacked a confirmed
leak-only kill or lost the idle workload. Such a curve cannot win. Setup,
transport or probe errors stop the run for diagnosis. Rerun to resume.
`front` contains nondominated measured curves, `by_ram` the individual
fronts, and `sources` identifies reused trials in size then seed order.
Inspect leak progress and pressure duration alongside the scores. An earlier
kill can reduce observed stalls. One seed is a smoke test, not evidence
for changing a default. Check for host swapping or heavy host load before
trusting a surprising result.

Run `python3 -B test/vmm/test_bench.py` for the offline policy and ranking tests.

## Confirming a noisy screen

After the screen finishes successfully, save its final report and run the
paired confirmation instead of the quick validation described above.

```sh
cp ~/vmm-search/report.json ~/vmm-search/screen.json
prlimit --core=1:1 -- python3 -B test/vmm/confirm.py ~/vmm-search
```

The controls are stock and combined. Each aggregate finalist joins them in
every block. A block uses one new seed at one RAM size, in a randomized arm
order. Each arm gets a fresh boot even when the effective policies coincide.
Randomize RAM order too. The runner saves the design before collecting data,
logs host load, temperatures and swap counters, and on hosts reporting Tctl
waits for a start temperature of 75 °C or less. Resume with the same command.
Never mix a changed harness or machine into an existing experiment.

The sampling unit is a block of boots, not a compositor probe. At 16, 24 and
32 blocks per size, invert the exact sign test for the median paired change
using binomial order statistics. Bonferroni divides 0.05 over all planned
looks, sizes, nonstock arms and metrics. Joint coverage assumes independent
blocks with stable distributions. Serial thermal drift can break this
assumption. The intervals compare each arm with stock only. Pareto membership
is descriptive, not a simultaneous claim of superiority over other finalists.

A result is practically similar if the entire interval lies within ±10 ms
of worst stall, ±5% of fixed work time, or ±2 percentage points of full
memory pressure, respectively. Intervals strictly beyond the margin indicate
improvement or regression. Stop a RAM size when all eligible comparisons
resolve, or retain uncertainty at 32. A failed victim check disqualifies
the affected arm at that size and from the aggregate front. No performance
comparison is made against a disqualified control. Infrastructure errors
interrupt the study. Inspect attempts.jsonl and guest logs before interpreting
retries. Results live under confirmation/validation.json.

## Interpreting capacity

Run `python3 -B test/vmm/capacity.py OUT` on a saved screen with a confirmation
design. It writes a separate `capacity.json` from complete blocks only. It checks
the original scores, follows reused screen trials and lists any newly competitive
policies absent from confirmation. The original three paired intervals and stop
rules still cover timing and pressure only. Capacity is exploratory.

The last flushed 128 MiB allocation checkpoint before the leak dies measures
extra anonymous memory with the idle workload alive. This depends on page
compressibility and kill timing. It cannot establish that an application could
keep using that much memory. The optional `stock_floor_front` excludes any
policy whose median checkpoint falls below stock at even one RAM size.

For a separate disk-swap experiment, test the former 24 GiB target as a
hypothesis. For zram, estimate the net gain from logical bytes stored minus
physical bytes used at the same instant. For zswap, count backing slots once
and subtract the RAM used by the cache. Exclude hibernation-only space.
Compare these estimates against completed, repeatedly accessed working sets
at several compressibilities. Record throughput, probe stalls and survival
during a fixed hold before running the destructive leak test in a fresh VM.

## Combined desktop calibration

Run `prlimit --core=1:1 -- test/vmm/desktop-pilot --ram 4 --policy stock --seed 41 --out ~/vmm-pilot-4g`
from this checkout. Use a new output directory per boot and one guest at a time.
The host provides SQLite 3.54.1 as a single C source file. Set `VMM_SQLITE` to
its absolute path or use the cached libsqlite3-sys 0.39.1 Cargo source. The
runner checks the SHA-256 before copying it into the guest.

Use the same source revision, seed, RAM and image for paired policies. At each
of 6, 18 and 36 tabs, keep the previous tabs open. Play a muted 720p 30 fps
loop in Chrome while the foreground browser searches Omarchy source documents,
decodes illustrations and scrolls. Detach automation between tab visits.
The browser, media player and each terminal build run in distinct graphical
scopes. The report records browser and player cgroup memory and swap usage.
Compare results with matching `workflow` digests and browser versions only.
Verify that every tab retains its in-memory identity, draft and search result
count. In foot, edit and verify a script with Neovim, run ripgrep, compile
SQLite with full-text search and retrieve the edit with the new executable.

Run `python3 -B test/vmm/calibration.py ~/vmm-pilot-4g` with all trial
directories as arguments, including failed trials. It reports each stage
separately. The 27 fps flag describes delivery of at least 90% of the clip's
nominal rate. Keep slower trials. A round trip means the guest recorded both
swap reads and writes in that stage, possibly for different pages.

### What the calibration establishes

- Switch time includes activation, attaching the driver, searching and waiting
  for two animation callbacks. It does not measure physical display latency.
- The guest uses local data and virtual graphics. There is no network delay,
  live conferencing, personal browser profile or guaranteed GPU acceleration.
- Inspect the time for the terminal job, app memory and observed paging
  alongside switch latency. Tab count alone does not specify memory pressure.
  An idle tier can establish overhead, but cannot select a swap backend.
- Use identical loads across RAM tiers. Check the session mix against real
  work and repeat seeds before selecting optimization loads. Do not pool
  these application trials with the previous runaway test or infer useful
  capacity from a last allocation before OOM.

### Media export calibration

The ordinary desktop trace stays identical across sizes. Add `--frames 540`,
`--frames 900` or `--frames 1260` to the pilot for an additional media-editing
task at 36 tabs. FFmpeg upscales the repeated test clip onto a 3840×2160
timeline, reverses it, and produces a 720p VP8 proxy. Reversal buffers decoded
frames. This is a specific editing task with highly compressible generated
content. It cannot stand in for typical browsing or every kind of footage.

The guest compares 64×36 grayscale frame checksums in reverse order before
encoding and verifies the proxy's decoded frame count. It starts foreground
work when approximately 360 input frames remain. The export record includes
the number of tab returns started while FFmpeg was alive, observed cgroup
memory peak, largest sampled swap usage and total time through verification.
Video playback and wall time use the same foreground interval.

Run `prlimit --core=1:1 -- python3 -B test/vmm/desktop_pairs.py NEW_DIRECTORY`
for two exploratory blocks. The common desktop trace runs on 2, 4, 8, 12
and 16 GiB. The additional export cases use 540, 900 and 1260 frames on 8,
12 and 16 GiB respectively. Compare within each RAM size and frame count.
Never interpret a difference across clip lengths as a RAM or policy effect.
Each block shuffles the load order. Each policy goes first once per load.
Review failed boots, host swap changes, delivered frames, tab latency,
build duration and actual swap traffic before interpreting the comparison.
Two blocks check feasibility and variability, not statistical significance.

## Searching independently by RAM tier

Use `prlimit --core=1:1 -- python3 -B test/vmm/tune.py OUT --plan` to list
the designs. Use a fresh output directory and `--ram 32` to run only the
32 GiB extension without repeating smaller tiers. Reserve at least 36 GiB
of available host memory for this tier, including the 4 GiB host margin.
Without `--plan`, each invocation runs up to 24 fresh serial
boots. Repeat with the same OUT and commit to continue. The directory lock
prevents overlapping writers. Inspect unclassified failures before proceeding.

The first pass enumerates the Cartesian product at each tier. The stock
policy and the hand-designed candidate are included once each. This is a
finite zram grid, not a claim about all possible hardware or kernel settings.

| Nominal GiB | Swappiness | Zram fraction of usable RAM | MGLRU minimum TTL (ms) | Dirty ceiling (MiB) | Export frames |
|---|---|---|---|---|---|
| 2 | 60, 100, 150 | 1, 2 | 0, 250 | 128, 256 | 0 |
| 4 | 60, 100, 150 | 1, 2 | 0, 250 | 128, 256 | 180 |
| 8 | 60, 100, 150 | ½, 1 | 0, 1000 | 256, 512 | 540 |
| 12 | 1, 60, 120 | ½, 1 | 0, 1000 | 256, 512 | 900 |
| 16 | 1, 60, 120 | ¼, ½ | 0, 1000 | 256, 512 | 1260 |
| 32 | 1, 60, 120 | stock, ½ | 0, 1000 | 256, 512 | 2700 |

Each row tests zstd and lzo-rle. The 32 GiB tier compares the stock 8192 MiB
against half of usable RAM, deliberately allowing more than 8192 MiB.
Smaller tiers retain their original 8192 MiB ceiling. The candidate
code encodes swappiness, zram quarter units (0 keeps stock), codec (0 lzo-rle, 1 zstd), TTL
in milliseconds and dirty ceiling in MiB. The guest verifies effective values.
The standalone MGLRU ablation retains 1000 ms for reproduction. The combined
candidate leaves TTL at stock through 4096 MiB after Chrome OOMs at 2 GiB. It also keeps zstd up to 2048 MiB.
Short export cases are paced across the foreground interval.

The score vector minimizes worst switch across stages, summed terminal work
seconds, cumulative full pressure seconds, verified export seconds and worst
stage frame-rate shortfall from 30 fps. Reject failed or unsafe boots and
exports overlapping fewer than 29 switches. Check all five scores separately.
Rank the observed Pareto front by largest normalized regression then sum of
normalized changes, with denominator floors of 100 ms, 1 s, 1 s, 1 s and 1 fps.
Up to three challengers receive two fresh counterbalanced seeds against
stock on the common desktop and the tier load. A pair of seed medians is
exploratory. Eligibility requires no failed holdout and no median regression
over 5% or the corresponding absolute tolerance, whichever is larger
(10 ms, 0 s, 0.1 s, 0 s and 1 fps). The extra capacity check adds 90 frames
to the tier workload. If stock passes it, challengers must pass too.
This is a discrete completion test, not a measurement of maximum usable RAM.
Inspect per-boot host swap changes and confirm finalists independently before
recommending settings. No search result changes the live host.
