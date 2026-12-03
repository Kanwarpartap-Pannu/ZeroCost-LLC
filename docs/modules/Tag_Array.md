# Tag Array

[← Back to README](../../README.md)

**File:** `rtl/tag_array.sv`

## Overview

The Tag Array is the brain of ZCLLC. It handles:

- tag lookup and hit detection,
- tracking which cores share each line,
- clean/dirty state,
- LRU replacement,
- tracking **Clean Relocation Entries (CREs)**,
- the three-cycle **relocation** sequence, and
- the **Vacancy Invariant** counter `q` and the `evict_ctrl` decision.

Its key feature is that **tags and data are decoupled**. A tag entry points to wherever its data lives, possibly in a different set, and each data entry points back to its tag. This is what makes relocation possible.

---

## Data Structures

```mermaid
classDiagram
    direction LR
    class tag_array_e {
        tag
        sharers
        data_set
        data_way
    }
    class tag_metadata_e {
        empty
        clean
        relocated
        shared
    }
    class data_metadata_e {
        empty
        is_cre
        LRU
        tag_set
        tag_way
    }
    tag_array_e "1" --> "1" data_metadata_e : points to data entry
    data_metadata_e "1" --> "1" tag_array_e : reverse pointer
    tag_array_e .. tag_metadata_e : same index
```

| Structure | Size | Fields |
|---|---|---|
| `tag_array` | `NUM_SETS × (2 × WAYS)` | **tag**, **sharers** (one bit per core), **set/way** of the data entry |
| `tag_metadata` | `NUM_SETS × (2 × WAYS)` | **empty**, **clean**, **relocated**, **shared** |
| `data_metadata` | `NUM_SETS × WAYS` | **empty**, **is_cre**, **LRU** age, **set/way** reverse pointer to the tag |

Each set has **twice as many tag entries as data ways**. Lines relocated into a set use that set's data ways, while their tags stay in their home set, so the extra tag entries make sure a set never runs out of tag slots.

### Other state

| Signal | Description |
|---|---|
| `has_cre[NUM_SETS]` | One bit per set: does this set contain an empty entry or a CRE? |
| `next_rs` | A set with `has_cre` set; the destination of the next relocation |
| `q` | Number of dirty lines held by no core (the $\|Q\|$ of the VINV) |

---

## Clean Relocation Entries

A data entry is a **CRE** when it is **clean and not held by any core**. It can be overwritten without a writeback to memory and without a back-invalidation.

| Event | Effect on `is_cre` |
|---|---|
| Reset | All entries empty and CRE |
| Insert / relocation destination | Cleared |
| Load/store hit on an unshared line | Cleared (now shared) |
| Last sharer evicts a **clean** line | Set |
| Writeback | Cleared (now dirty) |
| Relocation source (RELOC_THREE) | Entry becomes empty and CRE |

When choosing a way for a new line, an **empty** entry is preferred, then a **CRE**. If neither exists in the set, `relocate_ctrl` is raised.

---

## Relocation

```mermaid
flowchart LR
    R1["<b>T_RELOC_ONE</b><br/>pick LRU victim in set_i<br/>save victim's tag location"]
    R2["<b>T_RELOC_TWO</b><br/>victim tag → (next_rs, free_way)<br/>CRE reverse ptr → victim tag<br/>save CRE's old tag location"]
    R3["<b>T_RELOC_THREE</b><br/>victim's old data entry → empty, CRE<br/>invalidate CRE's old tag if needed"]
    R1 --> R2 --> R3
```

See **[Relocation Flow](../relocation_flow.md)** for a full walkthrough.

---

## Vacancy Invariant and `evict_ctrl`

On an **EVICT** or **WRITEBACK** where the requester is the **last** sharer:

| Line state | Action |
|---|---|
| Clean (EVICT) | Line becomes a CRE, and `evict_ctrl` is raised so the controller removes it |
| Dirty, and `q + 1` keeps the VINV | `q ← q + 1`, the line stays in the LLC |
| Dirty, and `q + 1` would break the VINV | `evict_ctrl = 1`; the controller sends the line to the writeback buffer, or straight to memory if the buffer is full |

On a **LOAD/STORE hit** to a dirty line that no core held, `q ← q − 1`.

---

## Replacement Policy

LRU. Each data entry has an age counter. On a load/store hit, the hit entry's age resets to 0 and younger entries age by one. The oldest non-empty entry is the relocation victim.

---

## Operations

| `T_op` | Description |
|---|---|
| `T_IDLE` | No operation |
| `T_INSERT` | Create a tag entry for a newly fetched line and claim a free data entry |
| `T_REMOVE` | Invalidate a tag and its data entry (eviction) |
| `T_LOAD` | Hit: set the requester's sharer bit, update LRU and CRE state |
| `T_STORE` | Hit: as `T_LOAD`, and mark the line dirty |
| `T_RELOC_ONE` | Select the relocation victim |
| `T_RELOC_TWO` | Repoint the victim's tag and the CRE's reverse pointer |
| `T_RELOC_THREE` | Free the victim's old entry and invalidate any overwritten tag |
| `T_EVICT` | Clear the requester's sharer bit; update CRE and VINV state |
| `T_WRITEBACK` | Clear the requester's sharer bit, mark the line dirty, update VINV state |

---

## Interface

### Inputs

| Signal | Description |
|---|---|
| `clk` | Clock |
| `reset` | Active-low synchronous reset |
| `tag_i` | Tag of the requested line |
| `set_i` | Home set of the requested line |
| `requester` | ID of the requesting core |
| `T_op` | Operation |

### Outputs

| Signal | Description |
|---|---|
| `hit` | A valid matching tag was found |
| `set_out` | Data set to access |
| `way_out` | Data way to access |
| `relocate_ctrl` | The set has no empty entry or CRE, so relocation is needed |
| `evict_ctrl` | The current EVICT/WRITEBACK must remove the line from the LLC |

## Parameters

| Parameter | Description |
|---|---|
| `NUM_SETS` | Number of sets |
| `WAYS` | Data ways per set (tag entries per set = `2 × WAYS`) |
| `TAG_BITS` | Tag width |
| `SET_BITS` | Set index width |
| `CORE_COUNT` | Number of cores |
| `PRIV_CAP` | Lines per private cache |
| `LLC_CAP` | LLC capacity in lines |
