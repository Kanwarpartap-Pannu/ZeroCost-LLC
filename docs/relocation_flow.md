# Relocation Flow

[← Back to README](../README.md)

Relocation is the core feature of ZCLLC. It lets the cores of a multicore system share an inclusive last-level cache **without any back-invalidations from inclusion victims**.

Unlike cache partitioning, relocation keeps the whole cache shared, so every entry can be used. Together with the **Vacancy Invariant (VINV)**, which guarantees that a clean relocation entry always exists, the worst-case latency is comparable to a non-inclusive cache.

---

## Overview

Relocation runs when a load or store misses and the requested set has **no empty entry and no Clean Relocation Entry (CRE)**. Every line in that set is either held by a core or dirty. Evicting one would create an inclusion victim or need a writeback, so a victim is **moved** instead.

```mermaid
sequenceDiagram
    autonumber
    participant CC as Cache Controller
    participant TA as Tag Array
    participant DA as Data Array

    Note over CC,DA: Miss in a full set (relocate_ctrl = 1)

    rect rgb(235, 245, 255)
    Note over CC,DA: Cycle 1 · RELOC_ONE
    CC->>TA: T_RELOC_ONE
    TA-->>TA: pick LRU victim, save its tag location
    CC->>DA: D_READ victim
    DA-->>CC: victim line → temp
    end

    rect rgb(235, 255, 240)
    Note over CC,DA: Cycle 2 · RELOC_TWO
    CC->>TA: T_RELOC_TWO
    TA-->>TA: victim tag → (next_rs, CRE way)<br/>CRE reverse pointer → victim tag<br/>save CRE's old tag location
    CC->>DA: D_WRITE temp → CRE
    end

    rect rgb(255, 245, 235)
    Note over CC,DA: Cycle 3 · RELOC_THREE
    CC->>TA: T_RELOC_THREE
    TA-->>TA: victim's old data entry → empty<br/>invalidate CRE's old tag (if any)
    end

    Note over CC,DA: Requested set now has a free entry → READING_MEM / MISS_BUFFER_HIT
```

`next_rs` points to a set that contains a CRE. It is computed from the `has_cre` bit vector.

---

## Cycle One: Select the Victim

![Cycle One](diagrams/relocation_diagram_cycle_one.jpg)

| Label | Description |
|:---:|---|
| **A** | The tag misses, so the line must be fetched and inserted. |
| **B** | The data set has no empty entry or CRE. Evicting any line would create an inclusion victim, so **way 2** is chosen as the victim and will be relocated. |
| **C** | The victim's location in the tag array is saved in temporary registers, so its metadata can be updated next cycle. This block may already have been relocated before. |
| **D** | The victim's cache line is copied into a temporary register. |

## Cycle Two: Move the Victim

![Cycle Two](diagrams/relocation_diagram_cycle_two.jpg)

| Label | Description |
|:---:|---|
| **A** | The victim's tag entry is accessed to update its metadata. |
| **B** | The victim's tag is changed to point to its new location in the data array. |
| **C** | The relocation set (`next_rs`) has a CRE. Its reverse pointer is updated to the victim's tag. If the CRE held a clean line, that line's tag location is saved so it can be invalidated next cycle. |
| **D** | The victim's data is written into the CRE. |

## Cycle Three: Clean Up

![Cycle Three](diagrams/relocation_diagram_cycle_three.jpg)

| Label | Description |
|:---:|---|
| **A** | The tag of the line that previously occupied the CRE is invalidated, because that entry now holds the victim. This is safe because a CRE is **clean**: memory already has its data. |
| **B** | The victim's original data entry is marked empty, so the requested set can now take a new line. |
| **C** | `next_rs` moves to the next set that still contains a CRE. |

---

## Before and After

```mermaid
flowchart LR
    subgraph Before
        direction TB
        S0B["<b>Set 0</b> (full)<br/>w0: A · shared<br/>w1: B · dirty<br/>w2: <u>V · victim</u><br/>w3: C · shared"]
        S1B["<b>Set 1</b><br/>w0: D · shared<br/>w1: <u>E · clean, unshared (CRE)</u><br/>w2: F · dirty<br/>w3: G · shared"]
    end
    subgraph After
        direction TB
        S0A["<b>Set 0</b><br/>w0: A<br/>w1: B<br/>w2: <b>empty → new line</b><br/>w3: C"]
        S1A["<b>Set 1</b><br/>w0: D<br/>w1: <b>V (relocated)</b><br/>w2: F<br/>w3: G"]
    end
    Before -- "3 cycles" --> After
```

Line **E** was clean and not held by any core, so dropping it needs no writeback and no back-invalidation. Its tag is invalidated in cycle 3, and the next access to E simply misses and refetches it from memory.

---

## Vacancy Invariant (VINV)

The VINV guarantees that whenever a relocation is needed, a **clean** relocation entry exists. The relocation never has to write anything back to memory first.

$$
M - |Q| \geq N \cdot T
$$

| Symbol | Meaning | Parameter |
|---|---|---|
| $M$ | LLC capacity, in lines | `LLC_CAP` |
| $Q$ | Dirty lines **not** held in any private cache | `q` in `tag_array.sv` |
| $N$ | Number of cores | `CORE_COUNT` |
| $T$ | Private cache capacity per core, in lines | `PRIV_CAP` |

**Why it works.** At most $N \cdot T$ lines can be held by the cores, and the requesting core is about to bring in a new line, so it holds at most $T - 1$. If at most $M - N \cdot T$ lines are dirty and unshared, then at least one of the remaining lines is empty or clean and unshared, which makes it a CRE.

### Maintaining the invariant

When a core **evicts** or **writes back** a line and no other core still holds it:

```mermaid
flowchart TD
    R["EVICT / WRITEBACK<br/>from the last sharer"] --> C{"line clean?"}
    C -- yes --> CRE["Line becomes a CRE<br/>(or is removed)"]
    C -- no --> V{"would q + 1<br/>break the VINV?"}
    V -- no --> Q["q ← q + 1<br/>line stays in the LLC"]
    V -- yes --> EV["evict_ctrl = 1<br/>line goes to the writeback buffer<br/>(or straight to memory if the buffer is full)"]
```

When a core **loads or stores** a dirty line that no core held, `q` is decremented, because the line is shared again.
