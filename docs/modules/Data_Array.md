# Data Array

[← Back to README](../../README.md)

**File:** `rtl/data_array.sv`

## Overview

The Data Array stores the LLC's cache lines. It is a plain set-associative storage block: it does **no** tag comparison and makes **no** replacement decisions. The Tag Array decides which `(set, way)` to access, and the cache controller decides the operation.

## Organization

```mermaid
flowchart LR
    subgraph DA["data_array[NUM_SETS][WAYS]"]
        direction TB
        subgraph S0["set 0"]
            direction LR
            W00["way 0<br/>BLOCK_SIZE×8 bits"]
            W01["way 1"]
            W02["…"]
            W03["way WAYS-1"]
        end
        subgraph S1["set 1"]
            direction LR
            W10["way 0"]
            W11["way 1"]
            W12["…"]
            W13["way WAYS-1"]
        end
        SN["… set NUM_SETS-1"]
    end
    IN["set_i, way_i"] --> DA
    DA --> OUT["way_data_o"]
```

```systemverilog
logic [0:NUM_SETS-1][0:WAYS-1][(BLOCK_SIZE*8)-1:0] data_array;
```

$$
\text{Capacity (bytes)} = \text{NUM\_SETS} \times \text{WAYS} \times \text{BLOCK\_SIZE}
$$

Because relocation can move a line into **any** set, the `(set, way)` used for an access comes from the Tag Array's pointer (`set_out`, `way_out`), not directly from the request address.

## Behaviour

| Aspect | Behaviour |
|---|---|
| Read | Asynchronous. `way_data_o = data_array[set_i][way_i]` is always valid for the selected entry. |
| Write | Synchronous, on the rising clock edge. |
| Write width | Always a **full cache line** from `cache_line_i`. Stores and writebacks from the cores are whole-line operations. |
| Output | The whole line. No word or byte selection is done here. |

## Operations

| `D_op` | Encoding | Description |
|---|:---:|---|
| `D_STORE` | `00` | Write `cache_line_i` to the selected entry (store or writeback hit) |
| `D_WRITE` | `01` | Write `cache_line_i` to the selected entry (insert, relocation, buffer hit) |
| `D_READ` | `10` | No write; the selected line is read on `way_data_o` |
| `D_IDLE` | `11` | No operation |

## Interface

### Inputs

| Signal | Width | Description |
|---|---|---|
| `clk` | 1 | Clock |
| `reset` | 1 | Reset |
| `set_i` | `SET_BITS` | Selected set |
| `way_i` | `WAY_BITS` | Selected way |
| `offset` | `OFFSET_BITS` | Byte offset within the line (not used for whole-line writes) |
| `D_op` | 2 | Operation |
| `funct3_i` | 3 | Access width (not used for whole-line writes) |
| `cache_line_i` | `BLOCK_SIZE×8` | Line to write |

### Outputs

| Signal | Width | Description |
|---|---|---|
| `way_data_o` | `BLOCK_SIZE×8` | Line stored at `(set_i, way_i)` |

## Parameters

| Parameter | Description |
|---|---|
| `DWIDTH` | Word width |
| `WAY_BITS` | Bits used to index a way |
| `SET_BITS` | Bits used to index a set |
| `BLOCK_SIZE` | Line size in bytes |
| `NUM_SETS` | Number of sets |
| `OFFSET_BITS` | Bits used for the byte offset |
| `WAYS` | Ways per set |
