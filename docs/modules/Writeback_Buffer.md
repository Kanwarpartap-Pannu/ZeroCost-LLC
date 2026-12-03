# Writeback Buffer

[← Back to README](../../README.md)

**File:** `rtl/writeback_buffer.sv`

## Overview

The Writeback Buffer holds dirty lines evicted from the LLC until they can be written to main memory. It is a **FIFO with associative search**:

- Evictions complete quickly, because they only need a push into the buffer.
- Entries **drain to memory in the background** when the cache is idle.
- A miss to a line that is still waiting in the buffer is served **from the buffer**, avoiding a memory read and avoiding stale data.

---

## Entry Format

Each entry is `DWIDTH + AWIDTH + 1` bits wide:

```text
 bit  DWIDTH+AWIDTH   DWIDTH+AWIDTH-1 … DWIDTH   DWIDTH-1 … 0
     ┌─────────────┬──────────────────────────┬───────────────┐
     │ invalid     │ line address             │ line data     │
     └─────────────┴──────────────────────────┴───────────────┘
```

| Field | Description |
|---|---|
| **invalid** | Set when the entry has been popped, or claimed back by a buffer hit. Invalid entries are ignored by the search and are not written to memory. |
| **address** | Line address of the evicted line |
| **data** | The evicted line |

---

## Structure

```mermaid
flowchart LR
    PUSH["push_en<br/>data_i"] --> TAIL
    subgraph FIFO["fifo_buffer[DEPTH]"]
        direction LR
        E0["entry 0"] --- E1["entry 1"] --- E2["…"] --- E3["entry DEPTH-1"]
    end
    TAIL(["tail"]) --> FIFO
    HEAD(["head"]) --> FIFO
    FIFO --> POP["pop_en<br/>data_o"]
    SA["search_addr"] --> CMP{"match &<br/>valid?"}
    FIFO --> CMP
    CMP --> FOUND["found<br/>search_data_o"]
```

### Head and tail pointers

Both pointers have **one extra bit** so a full FIFO can be told apart from an empty one:

| Condition | Meaning |
|---|---|
| `head == tail` | **Empty** |
| Lower bits equal, extra bit different | **Full** |

`drain_rq` is high whenever the FIFO is not empty.

---

## Operations

| `push_en` | `pop_en` | Operation | Effect |
|:---:|:---:|---|---|
| 1 | 0 | **Push** | Write `data_i` at `tail`, advance `tail` (ignored if full) |
| 0 | 1 | **Pop** | Present the entry at `head` on `data_o` (including its invalid bit), advance `head`, mark the entry invalid |
| 1 | 1 | **Invalidate on hit** | Set the invalid bit of the entry that matched `search_addr` |
| – | – | **Search** | Always on: `found` and `search_data_o` for a valid entry matching `search_addr` |

### How the controller uses it

```mermaid
sequenceDiagram
    participant CC as Cache Controller
    participant WB as Writeback Buffer
    participant MEM as Memory

    Note over CC,WB: Eviction (evict_ctrl, buffer not full)
    CC->>WB: push {address, line}

    Note over CC,WB: Later miss to the same line
    CC->>WB: search_addr
    WB-->>CC: found, search_data_o
    CC->>WB: push_en + pop_en (invalidate entry)

    Note over CC,MEM: Idle drain
    CC->>WB: pop_en
    WB-->>CC: data_o {invalid, address, line}
    alt entry still valid
        CC->>MEM: M_WRITE address, line
    else entry invalidated
        CC-->>CC: skip write
    end
```

If an eviction happens while the buffer is **full**, the controller skips the buffer and writes the line straight to memory (see `WRITE_MEM` in [States](../states.md)).

---

## Interface

### Inputs

| Signal | Width | Description |
|---|---|---|
| `clk` | 1 | Clock |
| `reset` | 1 | Active-low synchronous reset |
| `data_i` | `DWIDTH+AWIDTH` | `{address, line}` to push |
| `push_en` | 1 | Push enable |
| `pop_en` | 1 | Pop enable |
| `search_addr` | `AWIDTH` | Address to search for |

### Outputs

| Signal | Width | Description |
|---|---|---|
| `drain_rq` | 1 | Buffer is not empty |
| `search_data_o` | `DWIDTH` | Line from the matching entry |
| `found` | 1 | A valid entry matches `search_addr` |
| `data_o` | `DWIDTH+AWIDTH+1` | Popped entry, `{invalid, address, line}` |
| `data_valid` | 1 | `data_o` holds a freshly popped entry |
| `full` | 1 | No free entries |

## Parameters

| Parameter | Default | Description |
|---|---:|---|
| `DEPTH` | 8 | Number of entries |
| `DWIDTH` | `BLOCK_SIZE×8` | Line width |
| `AWIDTH` | 32 | Address width |

$$
\text{Storage (bits)} = \text{DEPTH} \times (\text{DWIDTH} + \text{AWIDTH} + 1)
$$
