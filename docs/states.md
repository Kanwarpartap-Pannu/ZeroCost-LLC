# Cache Controller FSM

[← Back to README](../README.md)

The cache controller (`rtl/cache_controller.sv`) is a finite state machine that coordinates the **Tag Array**, **Data Array**, **Writeback Buffer** and **Memory Controller** for every request.

---

## State Diagram

```mermaid
stateDiagram-v2
    [*] --> ACTIVE

    READING_MEM --> INSERT : ready_out
    RELOC_ONE --> RELOC_TWO
    RELOC_TWO --> RELOC_THREE
    POP_BUFFER --> WRITE_MEM

    ACTIVE --> ACTIVE : hit, no eviction / idle, buffer empty
    ACTIVE --> WRITE_BUFFER : hit & evict_ctrl & !full
    ACTIVE --> WRITE_MEM : hit & evict_ctrl & full
    ACTIVE --> RELOC_ONE : load/store miss & relocate_ctrl
    ACTIVE --> MISS_BUFFER_HIT : miss & found
    ACTIVE --> READING_MEM : load/store miss
    ACTIVE --> POP_BUFFER : idle & drain_rq

    READING_MEM --> READING_MEM : !ready_out
    INSERT --> ACTIVE
    MISS_BUFFER_HIT --> ACTIVE
    RELOC_THREE --> MISS_BUFFER_HIT : found
    RELOC_THREE --> READING_MEM : !found
    WRITE_BUFFER --> ACTIVE
    WRITE_MEM --> WRITE_MEM : !wr_finished
    WRITE_MEM --> ACTIVE : wr_finished / invalid entry
```

<details>
<summary>Original state diagram (image)</summary>

![State Diagram](diagrams/state_diagram.jpg)

</details>

### Summary

| State | `stall` | Tag op | Data op | Memory op | Next |
|---|:---:|---|---|---|---|
| `ACTIVE` | depends | `T_LOAD` / `T_STORE` / `T_EVICT` / `T_WRITEBACK` on hit | `D_READ` / `D_STORE` on hit | – | see below |
| `READING_MEM` | 1 | – | – | `M_READ` | `INSERT` when `ready_out` |
| `INSERT` | 1 | `T_INSERT` | `D_WRITE` | – | `ACTIVE` |
| `MISS_BUFFER_HIT` | 1 | `T_INSERT` | `D_WRITE` | – | `ACTIVE` |
| `RELOC_ONE` | 1 | `T_RELOC_ONE` | `D_READ` | – | `RELOC_TWO` |
| `RELOC_TWO` | 1 | `T_RELOC_TWO` | `D_WRITE` | – | `RELOC_THREE` |
| `RELOC_THREE` | 1 | `T_RELOC_THREE` | – | – | `MISS_BUFFER_HIT` / `READING_MEM` |
| `WRITE_BUFFER` | 0 | `T_REMOVE` | – | – | `ACTIVE` |
| `POP_BUFFER` | 1 | – | – | – | `WRITE_MEM` |
| `WRITE_MEM` | 1 | `T_REMOVE` (direct write only) | – | `M_WRITE` | `ACTIVE` when `wr_finished` |

---

## ACTIVE

The default state. The tag lookup for the current request is performed and the result decides what happens next.

```mermaid
flowchart TD
    A{"op"} -- C_IDLE --> I{"drain_rq?"}
    I -- yes --> POP["POP_BUFFER"]
    I -- no --> STAY1["ACTIVE"]
    A -- other --> H{"hit?"}
    H -- yes --> OP["perform op<br/>LOAD / STORE / EVICT / WRITEBACK"]
    OP --> E{"evict_ctrl?"}
    E -- no --> STAY2["ACTIVE"]
    E -- yes --> F{"buffer full?"}
    F -- no --> WB["WRITE_BUFFER"]
    F -- yes --> WM["WRITE_MEM<br/>(direct write)"]
    H -- no --> R{"load/store &<br/>relocate_ctrl?"}
    R -- yes --> R1["RELOC_ONE"]
    R -- no --> FD{"found in<br/>buffer?"}
    FD -- yes --> MBH["MISS_BUFFER_HIT"]
    FD -- no --> LS{"load/store?"}
    LS -- yes --> RM["READING_MEM"]
    LS -- no --> STAY3["ACTIVE"]
```

### Idle request

- If the writeback buffer asserts `drain_rq`, go to `POP_BUFFER` to drain one entry.
- Otherwise stay in `ACTIVE`.

### Cache hit

| Request | Action |
|---|---|
| `C_LOAD` | Read the line, update sharers and LRU, assert `data_valid` |
| `C_STORE` | Write `store_data` to the line, mark it dirty, update sharers and LRU |
| `C_EVICT` | Clear the requester's sharer bit; if no sharers remain, update CRE and VINV state |
| `C_WRITEBACK` | Write `store_data` to the line, mark it dirty, clear the requester's sharer bit; if no sharers remain, update VINV state |

If the tag array asserts `evict_ctrl` (the VINV would be broken, or a clean line has lost its last sharer):

- **Buffer not full** → `WRITE_BUFFER`.
- **Buffer full** → `WRITE_MEM` with a **direct write**. The line's data is latched into `temp` on this cycle (`way_data_o` for an EVICT, `store_data` for a WRITEBACK) and `mem_ovwr` is set.

### Cache miss

1. Load/store miss with `relocate_ctrl` (no empty entry or CRE in the set) → `RELOC_ONE`.
2. Otherwise, if the line is in the writeback buffer → `MISS_BUFFER_HIT`.
3. Otherwise, for a load/store → `READING_MEM`.
4. Any other request that misses stays in `ACTIVE`.

`stall` is asserted whenever the miss needs more cycles.

---

## READING_MEM

Fetches the missing line from main memory.

- `stall = 1`, `M_op = M_READ`.
- Waits for the memory controller's `ready_out`, then captures the line in `temp`.

| Condition | Next |
|---|---|
| `!ready_out` | `READING_MEM` |
| `ready_out` | `INSERT` |

## INSERT

Inserts the fetched line.

- `stall = 1`, `T_op = T_INSERT`, `D_op = D_WRITE`.
- Writes `temp` into the free way chosen by the tag array (an empty entry, or else a CRE) and creates the tag entry.

**Next:** `ACTIVE`, where the original request is retried and now hits.

## MISS_BUFFER_HIT

Serves a miss from the writeback buffer instead of main memory.

- `stall = 1`, `T_op = T_INSERT`, `D_op = D_WRITE`.
- Writes `search_data_o` from the buffer into the data array.
- Asserts `push_en` and `pop_en` together. The buffer treats this as "invalidate the matching entry", so the stale copy is never drained to memory.

**Next:** `ACTIVE`.

---

## RELOC_ONE · RELOC_TWO · RELOC_THREE

Relocation frees an entry in a full set without creating an inclusion victim.

| Cycle | State | What happens |
|---|---|---|
| 1 | `RELOC_ONE` | Pick the LRU victim in the requested set. Save its tag location and copy its data into `temp`. |
| 2 | `RELOC_TWO` | Write `temp` into a CRE in set `next_rs`. Point the victim's tag at the new `(set, way)` and set the new reverse pointer. If the CRE held a clean line, save that line's tag location. |
| 3 | `RELOC_THREE` | Mark the victim's old data entry empty. If needed, invalidate the tag of the line that was in the CRE. |

After `RELOC_THREE` the requested set has a free entry:

| Condition | Next |
|---|---|
| line is in the writeback buffer | `MISS_BUFFER_HIT` |
| otherwise | `READING_MEM` |

See **[Relocation Flow](relocation_flow.md)** for a full walkthrough.

---

## WRITE_BUFFER

Moves an evicted line into the writeback buffer.

- `push_en = 1` with `{read_address, way_data_o}`.
- `T_op = T_REMOVE` removes the tag and frees the data entry.
- `stall = 0`, so the request completes this cycle.

**Next:** `ACTIVE`.

## POP_BUFFER

Starts draining the oldest buffer entry while the cache is idle.

- `stall = 1`, `pop_en = 1`.
- The buffer presents the popped `{valid flag, address, data}` on `data_o`.

**Next:** `WRITE_MEM`.

## WRITE_MEM

Writes a line to main memory. It is reached in two ways:

| Entered from | Source of address and data | Extra action |
|---|---|---|
| `POP_BUFFER` (drain) | Popped buffer entry | If the entry was invalidated by a buffer hit, skip the write and return to `ACTIVE` |
| `ACTIVE` (eviction with a full buffer) | `read_address` and the latched `temp` (`mem_ovwr = 1`) | `T_REMOVE` removes the evicted line from the LLC |

- `stall = 1`, `M_op = M_WRITE`.
- Stays in `WRITE_MEM` until the memory controller asserts `wr_finished`.

| Condition | Next |
|---|---|
| invalidated buffer entry (drain only) | `ACTIVE` |
| `!wr_finished` | `WRITE_MEM` |
| `wr_finished` | `ACTIVE` |
