
## Golden model / stimulus generator for ZeroCost-LLC
##
## Generates random IDLE/LOAD/STORE/EVICT/WRITEBACK requests and the expected
## cache line for each one. It does not model the LLC itself (sets, ways,
## relocation); it keeps a shadow copy of memory, which is the true value of
## every line, plus the set of lines each core's private cache holds so that
## every request is one a real private cache could send:
##   - LOAD/STORE only for lines the core does not hold, and only while it
##     holds fewer than PRIV_CAP lines
##   - EVICT only for lines the core holds clean (it loaded them)
##   - WRITEBACK only for lines the core holds dirty (it stored to them)
## Deeper behaviour is checked with directed tests and waveforms.
##
## Usage: python test/golden_model.py [seed]

import random
import sys

## Parameters - must match the Makefile defaults
CACHE_SIZE = 64
BLOCK_SIZE = 8              # bytes per cache line
WAYS = 2
CORE_COUNT = 2
PRIV_CAP = 2                # lines each core's private cache can hold
MEM_DEPTH = 65536
BASE_ADDR = 0x01000000      # same as memory_controller.sv
ADDR_LENGTH = 32            # AWIDTH in cache_controller.sv
DWIDTH = 32                 # width of one word in rand_mem.x

## Testbench parameters - must match cache_tb.sv
NUM_REQ = 10001                # cache_tb.sv reads arrays [0:20]
POOL_SIZE = 100             # distinct lines to draw requests from (reuse gives hits)


def clog2(n):
    ## same result as $clog2 in SystemVerilog
    return (n - 1).bit_length()


## Derived widths, computed the same way as cache_controller.sv
NUM_SETS = CACHE_SIZE // (BLOCK_SIZE * WAYS)
OFFSET_BITS = clog2(BLOCK_SIZE)
SET_BITS = clog2(NUM_SETS)
TAG_BITS = ADDR_LENGTH - SET_BITS - OFFSET_BITS
LINE_BITS = 8 * BLOCK_SIZE
RQSTR_BITS = max(1, clog2(CORE_COUNT))
MEM_BYTES = MEM_DEPTH * BLOCK_SIZE  # same as memory.sv

## Seed (printed so a run can be reproduced)
seed = int(sys.argv[1]) if len(sys.argv) > 1 else random.randrange(2**32)
random.seed(seed)
print(f"SEED: {seed}")
print(f"BLOCK_SIZE={BLOCK_SIZE} NUM_SETS={NUM_SETS} OFFSET_BITS={OFFSET_BITS} "
      f"SET_BITS={SET_BITS} TAG_BITS={TAG_BITS} MEM_BYTES=0x{MEM_BYTES:x}")

# 0 = IDLE, 1 = LOAD, 2 = STORE, 3 = EVICT, 4 = WRITEBACK
C_IDLE, C_LOAD, C_STORE, C_EVICT, C_WRITEBACK = 0b000, 0b001, 0b010, 0b011, 0b100
# relative chance of each op when it is legal for the chosen core
op_weights = {C_IDLE: 1, C_LOAD: 3, C_STORE: 2, C_EVICT: 2, C_WRITEBACK: 2}

## MEM initialization
## Byte-addressable memory, same layout as main_memory in rtl/memory.sv:
## word i is stored little-endian in bytes 4i..4i+3
memory = bytearray(MEM_BYTES)
for i in range(MEM_BYTES // 4):
    mem_data = random.getrandbits(DWIDTH)  # generate random word
    memory[4*i:4*i + 4] = mem_data.to_bytes(4, "little")


## Read a 32-bit little-endian word starting at a byte address
def read_word(byte_addr):
    return int.from_bytes(memory[byte_addr:byte_addr + 4], "little")


## Write memory to file for verilog initialization
## one 32-bit word per line, rebuilt from bytes 4i..4i+3 (what $readmemh expects)
with open("test/test_files/rand_mem.x", "w") as file:
    for i in range(MEM_BYTES // 4):
        file.write(f"{read_word(4*i):08x}\n")


## Byte address in memory for a request address, same mapping as
## address_dat in rtl/memory.sv
def mem_index(addr):
    if addr < BASE_ADDR:
        return addr % MEM_BYTES
    return (addr - BASE_ADDR) % MEM_BYTES


## Shadow memory: the true value of each line, keyed by line byte address.
## A line read from memory is packed like data_dat_o in memory.sv:
## byte i of the line sits at bits [8i+7:8i].
shadow = {}


def read_line(line_idx):
    if line_idx not in shadow:
        shadow[line_idx] = int.from_bytes(memory[line_idx:line_idx + BLOCK_SIZE], "little")
    return shadow[line_idx]


## Address pool
## Addresses lie inside [BASE_ADDR, BASE_ADDR + MEM_BYTES) so no two
## addresses wrap onto the same memory bytes. The offset is random but the
## RTL clears it, so it must not change the result.
pool = set()
while len(pool) < POOL_SIZE:
    line_num = random.randrange(MEM_BYTES // BLOCK_SIZE)
    pool.add(BASE_ADDR + line_num * BLOCK_SIZE)
pool = sorted(pool)

## Private cache state: for each core, the lines it holds (line address ->
## dirty). A line is dirty once the core has stored to it.
held = [dict() for _ in range(CORE_COUNT)]

## Generate requests
addrs = []
operations = []
store_data = []
requester = []
expected = []
op_count = {op: 0 for op in op_weights}

for n in range(NUM_REQ):
    rqstr = random.randrange(CORE_COUNT)
    core = held[rqstr]
    not_held = [a for a in pool if a not in core]
    clean = [a for a, dirty in core.items() if not dirty]
    dirty = [a for a, dirty in core.items() if dirty]

    # which ops this core may legally send right now, and on which lines
    candidates = {C_IDLE: pool}
    if len(core) < PRIV_CAP and not_held:
        candidates[C_LOAD] = not_held
        candidates[C_STORE] = not_held
    if clean:
        candidates[C_EVICT] = clean
    if dirty:
        candidates[C_WRITEBACK] = dirty

    ops = list(candidates)
    op = random.choices(ops, weights=[op_weights[o] for o in ops])[0]
    line_addr = random.choice(candidates[op])  # read_address in cache_controller.sv
    addr = line_addr | random.getrandbits(OFFSET_BITS)
    store = random.getrandbits(LINE_BITS)

    line_idx = mem_index(line_addr)
    set_i = (addr >> OFFSET_BITS) & ((1 << SET_BITS) - 1)
    tag_i = addr >> (OFFSET_BITS + SET_BITS)

    # update private cache state and shadow memory;
    # expected = contents of the line after this request completes
    if op == C_LOAD:
        core[line_addr] = False
        exp = read_line(line_idx)
    elif op == C_STORE:
        core[line_addr] = True
        shadow[line_idx] = store  # whole-line store
        exp = store
    elif op == C_EVICT:
        del core[line_addr]
        exp = read_line(line_idx)  # clean eviction leaves the line unchanged
    elif op == C_WRITEBACK:
        del core[line_addr]
        shadow[line_idx] = store  # whole-line writeback of the core's dirty data
        exp = store
    else:
        exp = None  # IDLE: nothing to check
    op_count[op] += 1

    addrs.append(addr)
    operations.append(op)
    store_data.append(store)
    requester.append(rqstr)
    expected.append(exp)

    exp_str = f"{exp:0{LINE_BITS // 4}x}" if exp is not None else "-"
    #    print(f"{n:2d} OP:{op} RQ:{rqstr} ADDR:{addr:08x} SET:{set_i} TAG:{tag_i:x} "
    #      f"MEM:{line_idx:x} EXPECTED: {exp_str}")

print("OPS: " + " ".join(f"{name}={op_count[op]}" for name, op in
      [("IDLE", C_IDLE), ("LOAD", C_LOAD), ("STORE", C_STORE),
       ("EVICT", C_EVICT), ("WRITEBACK", C_WRITEBACK)]))


## Output files read by cache_tb.sv
with open("test/test_files/rand_addr.x", "w") as file:
    for addr in addrs:
        file.write(f"{addr:0{ADDR_LENGTH}b}\n")

with open("test/test_files/rand_ops.x", "w") as file:
    for op in operations:
        file.write(f"{op:03b}\n")

with open("test/test_files/rand_data.x", "w") as file:
    for data in store_data:
        file.write(f"{data:0{LINE_BITS}b}\n")

with open("test/test_files/rand_rqstr.x", "w") as file:
    for rqstr in requester:
        file.write(f"{rqstr:0{RQSTR_BITS}b}\n")

## Expected line per request (hex, for $readmemh). IDLE requests are all x.
## For a LOAD, compare against data_out when data_valid is high.
with open("test/test_files/rand_expected.x", "w") as file:
    for exp in expected:
        if exp is None:
            file.write("x" * (LINE_BITS // 4) + "\n")
        else:
            file.write(f"{exp:0{LINE_BITS // 4}x}\n")
