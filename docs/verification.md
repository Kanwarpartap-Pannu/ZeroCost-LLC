# Verification

[← Back to README](../README.md)

The ZeroCost-LLC verification setup has three layers:

| Layer | File | Purpose |
|---|---|---|
| Golden model | `test/golden_model.py` | Generates a legal random request stream and the expected result of every request |
| Self-checking testbench | `test/cache_tb.sv` | Drives the requests into the RTL and checks every LOAD |
| Regression runner | `test/regress.py` | Runs the random test over many seeds and collects failures |

Random testing finds bugs. Directed tests and waveforms are then used to understand them and to cover specific corner cases such as relocation, VINV evictions and writeback buffer hits.

```mermaid
flowchart TB
    subgraph Gen["1 · Generate"]
        SEED(["seed"]) --> GM["golden_model.py"]
        GM --> MEMX[("rand_mem.x<br/>memory image")]
        GM --> REQX[("rand_addr.x · rand_ops.x<br/>rand_data.x · rand_rqstr.x")]
        GM --> EXPX[("rand_expected.x")]
    end
    subgraph Sim["2 · Simulate"]
        MEMX --> MEM["memory.sv<br/>$readmemh"]
        REQX --> TB["cache_tb.sv<br/>$readmemb"]
        EXPX --> TB
        TB <--> DUT["cache_controller<br/>+ tag/data arrays<br/>+ writeback buffer"]
        DUT <--> MEM
    end
    subgraph Check["3 · Check"]
        TB --> RES{"data_out ==<br/>expected?"}
        RES -- yes --> PASS["CHECK PASSED"]
        RES -- no --> FAIL["$error → $stop"]
        TB --> VCD[("cache.vcd")]
    end
```

---

## Golden Model

**File:** `test/golden_model.py`
**Usage:** `python test/golden_model.py [seed]`

### What it models

The golden model is deliberately simple. It does **not** model the LLC's sets, ways, relocation or replacement. It only tracks:

1. **A shadow copy of memory**: the true current value of every line. Because the expected data depends only on the address, relocations and evictions inside the LLC never change the expected value.
2. **Each core's private cache contents**: which lines each core holds, and whether each one is clean or dirty. This is used only to make sure every generated request is one a real private cache could send.

### Legal request rules

Each cycle, a random core is chosen and one of the operations that is legal for it is picked:

| Operation | Allowed when | Effect on the model | Expected value |
|---|---|---|---|
| `IDLE` | always | none | not checked |
| `LOAD` | the core does not hold the line, and holds fewer than `PRIV_CAP` lines | core now holds the line **clean** | current shadow value |
| `STORE` | same as `LOAD` | core holds the line **dirty**; shadow ← `store_data` | `store_data` |
| `EVICT` | the core holds the line **clean** | core drops the line | unchanged shadow value |
| `WRITEBACK` | the core holds the line **dirty** | core drops the line; shadow ← `store_data` | `store_data` |

```mermaid
stateDiagram-v2
    direction LR
    [*] --> NotHeld
    NotHeld --> Clean : LOAD
    NotHeld --> Dirty : STORE
    Clean --> NotHeld : EVICT
    Dirty --> NotHeld : WRITEBACK
```

*The life of one line in one core's private cache, as modelled by the golden model.*

### Address pool

Requests are drawn from a fixed pool of line addresses (`POOL_SIZE`). A small pool makes lines get reused, so hits, buffer hits, relocations and VINV evictions all happen often. All pool addresses lie inside `[BASE_ADDR, BASE_ADDR + MEM_BYTES)`, so no two addresses alias to the same memory bytes. A random byte offset is added to each address; the RTL ignores it, so it must not change the result.

### Memory layout

The model uses the same byte-addressable layout as `rtl/memory.sv`:

- Word *i* of `rand_mem.x` is stored little-endian in bytes `4i … 4i+3`.
- A line read from memory packs byte *i* of the line into bits `[8i+7 : 8i]`.
- Request addresses map to memory with the same `address_dat` formula as the RTL.

### Output files

All files are written to `test/test_files/`.

| File | Format | Contents |
|---|---|---|
| `rand_mem.x` | hex, one 32-bit word per line | Initial memory image |
| `rand_addr.x` | binary, 32 bits | Request address |
| `rand_ops.x` | binary, 3 bits | Operation (`000` IDLE … `100` WRITEBACK) |
| `rand_data.x` | binary, `BLOCK_SIZE × 8` bits | Store / writeback data |
| `rand_rqstr.x` | binary | Requesting core ID |
| `rand_expected.x` | hex, `BLOCK_SIZE × 8` bits | Expected line after the request (`x…x` for IDLE) |

The script also prints the seed and a count of each operation type:

```text
SEED: 944748927
OPS: IDLE=1917 LOAD=2420 STORE=1624 EVICT=2416 WRITEBACK=1624
```

> **Keep parameters in sync.** `CACHE_SIZE`, `BLOCK_SIZE`, `CORE_COUNT`, `PRIV_CAP` and `MEM_DEPTH` in the script must match the `Makefile`. `NUM_REQ` must match the array size in `cache_tb.sv`.

---

## Self-Checking Testbench

**File:** `test/cache_tb.sv`

1. **Load stimulus.** At time zero the request files are read with `$readmemb` and the expected values with `$readmemh`. Main memory loads `rand_mem.x` on its own.
2. **Drive.** On every clock edge where `stall` is low, the next request (`address`, `op`, `store_data`, `requester`) is applied.
3. **Check.** On every edge where a **LOAD** completes (`!stall && op == C_LOAD`), `data_out` is compared with the expected line:
   - match → `CHECK PASSED ------ DATA: … | Expected: …`
   - mismatch → `$error("TIME: … | ACTUAL: … | EXPECTED: …")`, which stops the simulation.
4. **Finish.** After the last request the testbench calls `$finish`.
5. **Trace.** Every signal is dumped to `sim/sim_out/cache.vcd`.

```bash
python test/golden_model.py 1234
```

```bash
make run TEST=rand_mem
```

or, in one step with a random seed:

```bash
make rand
```

---

## Regression Runner

**File:** `test/regress.py`

```bash
make regress N=50
```

```bash
make regress SEEDS="1 2 3 944748927"
```

```bash
python test/regress.py -n 100 --stop-on-fail --timeout 300
```

| Option | Default | Meaning |
|---|---|---|
| `-n`, `--count` | 20 | Number of random seeds |
| `--seeds` | – | Run these seeds instead of random ones |
| `--timeout` | 300 s | Time limit per simulation |
| `--stop-on-fail` | off | Stop at the first failing seed |

### How it runs

```mermaid
flowchart TD
    START(["start"]) --> PICK["pick next seed"]
    PICK --> GEN["golden_model.py seed"]
    GEN --> FIRST{"first seed?"}
    FIRST -- yes --> BUILD["make run TEST=rand_mem<br/>(build + run)"]
    FIRST -- no --> RUN["./obj_dir/Vcache_tb<br/>(run only)"]
    BUILD --> JUDGE
    RUN --> JUDGE{"passed?"}
    JUDGE -- yes --> LOG["record PASS"]
    JUDGE -- no --> SAVE["save log, request files<br/>and cache.vcd to<br/>regress/seed_&lt;seed&gt;/"]
    LOG --> MORE{"more seeds?"}
    SAVE --> MORE
    MORE -- yes --> PICK
    MORE -- no --> SUM["write summary.csv<br/>exit 1 if any failed"]
```

**Why it is fast.** The testbench reads its stimulus at run time, and nothing seed-specific is compiled into the binary. The simulator is therefore built only once, and each later seed only regenerates the files and reruns the binary.

**Pass criteria.** A seed passes only if the simulation:

- printed `SIMULATION START`,
- reached `$finish` and exited with code 0,
- ran at least one `CHECK PASSED`, and
- printed no `ACTUAL/EXPECTED` mismatch and no `%Error`.

**Output.**

```text
sim/sim_out/regress/
├── summary.csv            # seed, result, checks_passed, mismatches, reason
└── seed_<seed>/           # one folder per failing seed
    ├── sim.log
    ├── rand_addr.x  rand_ops.x  rand_data.x  rand_rqstr.x  rand_expected.x
    └── cache.vcd
```

> Verilator stops at the first `$error`, so each failing seed reports only its **first** mismatch.
> After a regression, `test/test_files/rand_*.x` and `sim/sim_out/cache.vcd` hold the **last** seed's data. Use the saved `seed_<seed>/` folders to inspect failures.

---

## Debugging a Failure

1. **Reproduce** the seed:
   ```bash
   python test/golden_model.py <seed> && make run TEST=rand_mem
   ```
2. **Find the failing request.** The `$error` line gives the time and the actual and expected values. Search `rand_expected.x` for the expected value to find the request index and line address.
3. **Read the line's history** in the request files: which cores loaded, stored, evicted or wrote it back, and in what order.
4. **Classify the wrong value:**
   - *Original memory value*: the latest write was lost (dropped writeback, tag invalidated, stale memory).
   - *Another line's data*: a tag points to the wrong data entry (relocation or pointer bug).
   - *An older version of the same line*: a stale copy overwrote newer data (for example, the writeback buffer draining an old entry).
5. **Open the waveform** with `make wave` and trace the line's tag through `tag_array`, `tag_metadata`, `data_metadata`, the writeback buffer and the memory write port.

Invariants worth checking in waveforms or with assertions:

| Invariant | Why it matters |
|---|---|
| `q` equals the number of dirty lines held by no core, and `q ≤ LLC_CAP − CORE_COUNT × PRIV_CAP` | Guarantees a CRE exists for every relocation |
| A data entry with `is_cre = 1` is clean and unshared | A CRE can be overwritten without a writeback |
| `shared == (sharers != 0)` for every valid tag | Keeps sharer tracking consistent |
| EVICT and WRITEBACK always hit | Required for an inclusive cache |
| RELOC_TWO always finds an empty entry or a CRE in `next_rs` | Relocation must never overwrite dirty data |
| An invalidated writeback-buffer entry is never written to memory | Stops stale data overwriting newer data |

---

## UVM Testbench

A UVM environment (`test/uvm/`: agent, driver, monitor, sequencer, scoreboard and test) is in progress and can be built with:

```bash
make run_uvm
```

It needs `UVM_HOME` to point at a UVM source distribution.

---

## Disclaimer

All RTL and testbench code (`rtl/`, `test/cache_tb.sv`, `test/uvm/`) is original work by the author. [Claude](https://www.anthropic.com/claude) (Anthropic) was used to help write the Python scripts (`test/golden_model.py`, `test/regress.py`), to assist with debugging, and to write this documentation.
