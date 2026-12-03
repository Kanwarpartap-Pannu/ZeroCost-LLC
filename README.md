# ZeroCost-LLC

> A SystemVerilog implementation of a **zero-inclusion-victim, inclusive shared last-level cache** for predictable multicore systems.

![Language](https://img.shields.io/badge/language-SystemVerilog-blue)
![Simulator](https://img.shields.io/badge/simulator-Verilator%205-orange)
![Waveforms](https://img.shields.io/badge/waveforms-GTKWave-lightgrey)
![Status](https://img.shields.io/badge/status-in%20development-yellow)

ZeroCost-LLC (ZCLLC) is based on the paper
**"High Performance and Predictable Shared Last-Level Cache for Safety-Critical Systems"**
by Zhuanhao Wu, Anirudh Kaushik, and Hiren Patel (*ACM Transactions on Embedded Computing Systems*, 2024).

---

## Table of Contents

- [Motivation](#motivation)
- [How ZCLLC Works](#how-zcllc-works)
- [Supported Features](#supported-features)
- [Architecture](#architecture)
- [Cache Controller FSM](#cache-controller-fsm)
- [Repository Layout](#repository-layout)
- [Getting Started](#getting-started)
- [Verification](#verification)
- [Configuration](#configuration)
- [Roadmap](#roadmap)
- [Documentation Index](#documentation-index)
- [Disclaimer](#disclaimer)

---

## Motivation

In a multicore system with an **inclusive** last-level cache, every line held in a core's private cache must also be present in the LLC. If an incoming request forces the LLC to evict a line that some core still holds, the LLC must first send a **back-invalidation** to that core. The evicted line is called an **inclusion victim**.

Back-invalidations add unpredictable latency, which is a problem for safety-critical and real-time systems that need tight worst-case timing guarantees.

```mermaid
flowchart LR
    subgraph Conventional["Conventional inclusive LLC"]
        direction LR
        A1["Miss, set full"] --> A2["Evict LRU line"]
        A2 --> A3{"Line held by<br/>a core?"}
        A3 -- yes --> A4["Back-invalidate core<br/>(unpredictable delay)"]
        A3 -- no --> A5["Insert new line"]
        A4 --> A5
    end
    subgraph ZC["ZeroCost-LLC"]
        direction LR
        B1["Miss, set full"] --> B2["Relocate victim to a<br/>clean relocation entry<br/>(3 cycles)"]
        B2 --> B3["Insert new line"]
    end
```

---

## How ZCLLC Works

ZCLLC removes inclusion victims with two mechanisms.

| Mechanism | What it does |
|---|---|
| **Relocation** | When a set has no free entry, a victim is moved to a **Clean Relocation Entry (CRE)** in another set instead of being evicted. The victim's tag entry is updated to point to its new `(set, way)`, so cores keep accessing it as normal. Relocation always takes **three cycles**. |
| **Vacancy Invariant (VINV)** | Guarantees that a CRE always exists by limiting how many dirty, unshared lines the LLC may hold. When the limit would be exceeded, a line is evicted to the writeback buffer instead. |

The VINV is:

$$
M - |Q| \geq N \cdot T
$$

| Symbol | Meaning |
|---|---|
| $M$ | LLC capacity, in lines (`LLC_CAP`) |
| $Q$ | Dirty lines not held in any private cache |
| $N$ | Number of cores (`CORE_COUNT`) |
| $T$ | Private cache capacity per core, in lines (`PRIV_CAP`) |

Because an inclusive LLC holds at least as many lines as all private caches combined, and the VINV keeps enough of the remaining space clean or empty, every relocation is guaranteed to find a clean destination, so no writeback is needed mid-relocation.

This implementation also adds a **Writeback Buffer**. Evicted dirty lines go into a searchable FIFO that drains to memory in the background while the cache is idle. A miss that hits in the buffer is served from the buffer instead of main memory.

For a cycle-by-cycle walkthrough, see **[Relocation Flow](docs/relocation_flow.md)**.

---

## Supported Features

| Feature | Status |
|---|:---:|
| Parameterizable set-associative cache | ✅ |
| Parameterizable block size, memory depth and memory delay | ✅ |
| LRU replacement policy | ✅ |
| Load / Store / Evict / Writeback requests | ✅ |
| Write-back, write-allocate policy | ✅ |
| Serial tag lookup and data access | ✅ |
| Decoupled tag and data arrays (2× tag entries per set) | ✅ |
| Relocation (zero inclusion victims) | ✅ |
| Vacancy Invariant (VINV) | ✅ |
| Searchable Writeback Buffer with background drain | ✅ |
| Self-checking random testbench and golden model | ✅ |
| Multi-seed regression runner | ✅ |

---

## Architecture

```mermaid
flowchart TB
    CORES["Private caches / cores<br/><i>op, address, store_data, requester</i>"]

    subgraph LLC["ZeroCost-LLC"]
        direction TB
        CC["<b>Cache Controller</b><br/>FSM: hit / miss / relocate / evict"]
        TA["<b>Tag Array</b><br/>tags, sharers, set/way pointers<br/>LRU, CRE tracking, VINV (q)"]
        DA["<b>Data Array</b><br/>NUM_SETS × WAYS cache lines"]
        WB["<b>Writeback Buffer</b><br/>searchable FIFO"]
        MC["<b>Memory Controller</b>"]
    end

    MEM[("Main Memory<br/>byte-addressable")]

    CORES -- request --> CC
    CC -- "data_out, stall, data_valid" --> CORES
    CC <-- "T_op / hit, set_out, way_out,<br/>relocate_ctrl, evict_ctrl" --> TA
    CC <-- "D_op, cache_line / way_data_o" --> DA
    CC <-- "push / pop / search, found, full, drain_rq" --> WB
    CC <-- "M_op, addr, data / ready, wr_finished" --> MC
    MC <--> MEM
```

The original block diagram is still available:

<details>
<summary>Component diagram (image)</summary>

![Component Diagram](docs/diagrams/zcllc_component_diagram.jpg)

</details>

<details>
<summary>Overall dataflow (image)</summary>

![Data Flow](docs/diagrams/flow_chart.jpg)

</details>

### Modules

| Module | File | Role | Docs |
|---|---|---|---|
| Cache Controller | `rtl/cache_controller.sv` | Top-level FSM that sequences every request | [States](docs/states.md) |
| Tag Array | `rtl/tag_array.sv` | Tag lookup, sharer tracking, LRU, CRE tracking, relocation, VINV | [Tag Array](docs/modules/Tag_Array.md) |
| Data Array | `rtl/data_array.sv` | Cache line storage | [Data Array](docs/modules/Data_Array.md) |
| Writeback Buffer | `rtl/writeback_buffer.sv` | FIFO of evicted dirty lines with address search | [Writeback Buffer](docs/modules/Writeback_Buffer.md) |
| Memory Controller | `rtl/memory_controller.sv` | Interface to main memory; read and write handshakes | – |
| Main Memory | `rtl/memory.sv` | Byte-addressable memory model with configurable delay | – |

### Decoupled Tag and Data Arrays

Each set has **twice as many tag entries as data ways**. A tag entry stores a pointer to wherever its data currently lives, and each data entry stores a reverse pointer back to its tag. This is what lets a line move to another set without changing how it is looked up.

```mermaid
flowchart LR
    subgraph TagSet0["Tag Array – set 0 (2 × WAYS entries)"]
        T0["tag A → (0, 1)"]
        T1["tag B → (1, 3)<br/><i>relocated</i>"]
    end
    subgraph DataSet0["Data Array – set 0"]
        D01["way 1: A ← (0, 0)"]
    end
    subgraph DataSet1["Data Array – set 1"]
        D13["way 3: B ← (0, 1)"]
    end
    T0 --> D01
    T1 --> D13
    D01 -. reverse pointer .-> T0
    D13 -. reverse pointer .-> T1
```

---

## Cache Controller FSM

```mermaid
stateDiagram-v2
    [*] --> ACTIVE

    ACTIVE --> ACTIVE : hit, no eviction
    ACTIVE --> WRITE_BUFFER : hit & evict_ctrl & buffer not full
    ACTIVE --> WRITE_MEM : hit & evict_ctrl & buffer full (direct write)
    ACTIVE --> RELOC_ONE : load/store miss & relocate_ctrl
    ACTIVE --> MISS_BUFFER_HIT : miss & found in buffer
    ACTIVE --> READING_MEM : load/store miss
    ACTIVE --> POP_BUFFER : idle & drain_rq

    READING_MEM --> READING_MEM : !ready_out
    READING_MEM --> INSERT : ready_out
    INSERT --> ACTIVE

    MISS_BUFFER_HIT --> ACTIVE

    RELOC_ONE --> RELOC_TWO
    RELOC_TWO --> RELOC_THREE
    RELOC_THREE --> MISS_BUFFER_HIT : found in buffer
    RELOC_THREE --> READING_MEM : otherwise

    WRITE_BUFFER --> ACTIVE
    POP_BUFFER --> WRITE_MEM
    WRITE_MEM --> WRITE_MEM : !wr_finished
    WRITE_MEM --> ACTIVE : wr_finished or invalid entry
```

See **[States](docs/states.md)** for what each state does.

---

## Repository Layout

```text
ZeroCost-LLC/
├── rtl/                        # Synthesizable design
│   ├── cache_controller.sv
│   ├── tag_array.sv
│   ├── data_array.sv
│   ├── writeback_buffer.sv
│   ├── memory_controller.sv
│   └── memory.sv
├── test/
│   ├── cache_tb.sv             # Self-checking directed/random testbench
│   ├── golden_model.py         # Stimulus generator + golden model
│   ├── regress.py              # Multi-seed regression runner
│   ├── request_generator.py    # Earlier stimulus generator
│   ├── test_files/             # Memory images and request files (*.x)
│   └── uvm/                    # UVM testbench (in progress)
├── sim/
│   ├── simconfig/              # Verilator file lists and lint config
│   └── sim_out/                # Logs, waveforms, regression results
├── docs/                       # Design and verification documentation
├── constants.svh               # Shared op encodings
└── Makefile
```

---

## Getting Started

### Prerequisites

| Tool | Used for |
|---|---|
| [Verilator](https://www.veripool.org/verilator/) 5.x | Lint and simulation (`--binary --timing --trace-vcd`) |
| [GTKWave](https://gtkwave.sourceforge.net/) | Viewing waveforms |
| Python 3 | Golden model and regression scripts (standard library only) |
| UVM source (`UVM_HOME`) | Only needed for `make run_uvm` |

### Make Targets

| Command | What it does |
|---|---|
| `make lint` | Lint the RTL and testbench with Verilator |
| `make run` | Build and run `cache_tb` with the memory image `test/test_files/$(TEST).x` |
| `make rand` | Generate a random test with a random seed, then build and run it |
| `make rand7` | Re-run a fixed seed (useful while debugging a specific failure) |
| `make regress N=50` | Run the random test over 50 random seeds and report pass/fail per seed |
| `make regress SEEDS="1 2 3"` | Run the random test over specific seeds |
| `make wave` | Open `sim/sim_out/cache.vcd` in GTKWave with the saved layout |
| `make run_uvm` | Build and run the UVM testbench (in progress) |
| `make clean` | Remove build output |

### Quick Start

```bash
make rand
```

```bash
make wave
```

All simulation output is written to `sim/sim_out/`. The Verilator build log, including warnings, is in `sim/sim_out/run.log`.

---

## Verification

Verification combines a **Python golden model**, a **self-checking SystemVerilog testbench**, and a **multi-seed regression runner**. Deeper behaviour such as relocation, VINV evictions and buffer hits is checked with directed tests and waveforms.

```mermaid
flowchart LR
    SEED(["seed"]) --> GM["<b>golden_model.py</b><br/>legal request stream<br/>+ expected lines"]
    GM --> FILES[("test/test_files/<br/>rand_mem.x · rand_addr.x<br/>rand_ops.x · rand_data.x<br/>rand_rqstr.x · rand_expected.x")]
    FILES --> TB["<b>cache_tb.sv</b><br/>drives requests,<br/>checks every LOAD"]
    TB --> DUT["ZeroCost-LLC<br/>(RTL)"]
    DUT --> TB
    TB --> OUT["PASS / %Error<br/>+ cache.vcd"]
    REG["<b>regress.py</b><br/>N seeds"] -. loops .-> SEED
    OUT -. collected by .-> REG
    REG --> SUM[("sim/sim_out/regress/<br/>summary.csv<br/>seed_*/ failure dumps")]
```

### Golden Model (`test/golden_model.py`)

- Generates a random but **legal** request stream. Each core's private cache is modelled, so a core only:
  - **LOADs or STOREs** a line it does not hold, and only while it holds fewer than `PRIV_CAP` lines.
  - **EVICTs** a line it holds clean.
  - **WRITEBACKs** a line it holds dirty.
- Keeps a shadow copy of memory, so the expected value of every line is always known. It does **not** model sets, ways or relocation; the expected data depends only on the address.
- Uses the same byte-addressed memory layout as `rtl/memory.sv`, so request addresses can be used directly.
- Draws requests from a pool of line addresses, so lines are reused and hits, evictions and relocations all happen.
- Writes the memory image, the request files and one expected line per request.

```bash
python test/golden_model.py 944748927
```

The seed is printed on every run, so any failure can be reproduced exactly.

### Self-Checking Testbench (`test/cache_tb.sv`)

- Reads the request and expected-value files at simulation start.
- Issues one request per cycle whenever `stall` is low.
- On every completed **LOAD**, compares `data_out` against the expected line and either prints `CHECK PASSED` or raises `$error`, which stops the simulation.
- Dumps a full VCD to `sim/sim_out/cache.vcd`.

### Regression Runner (`test/regress.py`)

```bash
make regress N=100
```

- Builds the simulator **once**, then reruns only the compiled binary for every new seed, since the testbench reads its stimulus at run time. Each extra seed costs roughly the time of the simulation itself.
- A seed **passes** only if the simulation starts, reaches `$finish`, exits cleanly, runs at least one check, and reports no mismatch or `%Error`.
- For every failing seed, the log, request files and waveform are saved to `sim/sim_out/regress/seed_<seed>/`.
- Writes `sim/sim_out/regress/summary.csv` and exits non-zero if any seed failed.

Reproduce a failing seed:

```bash
python test/golden_model.py <seed> && make run TEST=rand_mem
```

See **[Verification](docs/verification.md)** for the full description.

---

## Configuration

Cache parameters are set in the `Makefile` and passed to Verilator as defines. Any of them can be overridden on the command line, for example `make run WAYS=2`.

| Parameter | Default | Description |
|---|---:|---|
| `CACHE_SIZE` | 64 | LLC data capacity, in bytes |
| `BLOCK_SIZE` | 8 | Cache line size, in bytes |
| `WAYS` | 4 | Data ways per set |
| `NUM_SETS` | derived | `CACHE_SIZE / (BLOCK_SIZE × WAYS)` |
| `CORE_COUNT` | 2 | Number of requesting cores |
| `PRIV_CAP` | 2 | Lines each private cache can hold |
| `LLC_CAP` | 8 | LLC capacity in lines, used by the VINV |
| `MEM_DEPTH` | 65536 | Main memory depth, in cache lines |

> **Note:** `test/golden_model.py` has its own copy of these parameters. Keep them in sync with the `Makefile` when changing the cache geometry.

---

## Roadmap

- [ ] Parameterizable tag lookup width
- [ ] FIFO request and response buffers
- [ ] Cache banking
- [ ] Complete UVM testbench (`test/uvm/`)
- [ ] Directed tests for relocation, VINV evictions and writeback buffer hits
- [ ] Functional coverage of FSM states and relocation paths

---

## Documentation Index

| Document | Contents |
|---|---|
| [Relocation Flow](docs/relocation_flow.md) | The three relocation cycles and the VINV |
| [States](docs/states.md) | Cache controller FSM, state by state |
| [Tag Array](docs/modules/Tag_Array.md) | Tag/metadata structures, CRE tracking, relocation |
| [Data Array](docs/modules/Data_Array.md) | Cache line storage |
| [Writeback Buffer](docs/modules/Writeback_Buffer.md) | Searchable FIFO and drain behaviour |
| [Verification](docs/verification.md) | Golden model, testbench and regression flow |

---

## Disclaimer

All RTL (`rtl/`) and testbench code (`test/cache_tb.sv`, `test/uvm/`) in this repository is **original work written by the author**.

[Claude](https://www.anthropic.com/claude) (Anthropic) was used to help write the Python scripts (`test/golden_model.py`, `test/regress.py`), to assist with debugging, and to write and format this documentation.
