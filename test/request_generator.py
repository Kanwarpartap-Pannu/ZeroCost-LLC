
import random 

CACHE_SIZE = 32
BLOCK_SIZE = 8 
WAYS = 2 
NUM_SETS = CACHE_SIZE // (BLOCK_SIZE * WAYS) 
MEM_DEPTH = 65634
META_DATA_LENGTH = (NUM_SETS.bit_length() + BLOCK_SIZE.bit_length()) 
ADDR_LENGTH = MEM_DEPTH.bit_length()
TAG_LENGTH = ADDR_LENGTH - META_DATA_LENGTH 
DWIDTH = 32 
CORE_COUNT = 1
addrs = []; 
operations = []; 
store_data = []; 
requester = []; 

operation_bucket = [0b000, 0b001, 0b010, 0b011, 0b100] 

for _ in range(20): 
    idx = random.getrandbits(NUM_SETS.bit_length())    
    offset = random.getrandbits(BLOCK_SIZE.bit_length())    
    tag = random.getrandbits(TAG_LENGTH)    
    addr = (tag << META_DATA_LENGTH) | (idx << BLOCK_SIZE.bit_length()) | offset 
    addrs.append(addr)

    op = random.choice(operation_bucket) 
    operations.append(op)
    
    store = random.getrandbits(DWIDTH)
    store_data.append(store)

    rqstr = random.getrandbits(CORE_COUNT.bit_length())
    requester.append(rqstr)

with open("test/test_files/rand_addr.x" , "w" ) as file: 
    for addr in addrs:
        file.write(f"{addr:0{ADDR_LENGTH}b}\n") 

with open("test/test_files/rand_ops.x" , "w" ) as file: 
    for op in operations:
        file.write(f"{op:03b}\n") 

with open("test/test_files/rand_data.x" , "w" ) as file: 
    for data in store_data:
        file.write(f"{data:0{DWIDTH}b}\n") 

with open("test/test_files/rand_rqstr.x" , "w" ) as file: 
    for rqstr in requester:
        file.write(f"{rqstr:0{CORE_COUNT.bit_length()}b}\n") 

