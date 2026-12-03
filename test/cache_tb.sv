`include "constants.svh"

module cache_tb; 

// reg
logic clk; 
logic reset; 
parameter int AWIDTH = 32;
parameter int DWIDTH = 32;
localparam int NUM_SETS = `CACHE_SIZE / (`BLOCK_SIZE * `WAYS); 
localparam OFFSET_BITS   = $clog2(`BLOCK_SIZE);
localparam INDEX_BITS    = $clog2(NUM_SETS);
localparam TAG_BITS      = AWIDTH - INDEX_BITS - OFFSET_BITS;
localparam NUM_REQ      = 10000; 

logic [AWIDTH-1:0] address; 
logic [(`BLOCK_SIZE*8)-1:0] store_data; 
logic [2:0] op; 
logic [2:0] funct3_i;  
logic [(`BLOCK_SIZE*8)-1:0] data_out;
logic stall;  
logic data_valid;
logic [$clog2(`CORE_COUNT)-1:0] requester; 

// dut 
cache_controller #(
) cache (.*); 

always @(posedge clk) begin
    if((!stall) && (op == C_LOAD)) begin
        if ( data_out != expected[i-1]) begin 
            $error("TIME: %t | ACTUAL: %h | EXPECTED: %h", $time, data_out, expected[i-1]);
        end
        else begin
            $display("CHECK PASSED ------ DATA: %h | Expected: %h",data_out, expected[i-1]);
        end
    end
end


logic start; 
initial begin 
    clk = 0;  
    reset = 0;  
    op = 0; 
    funct3_i = 0;
    store_data = 0; 
    address = 0;
    start=0; 
    i = 0;
    $readmemb("test/test_files/rand_addr.x", test_addresses); 
    $readmemb("test/test_files/rand_ops.x", test_ops); 
    $readmemb("test/test_files/rand_data.x", test_data); 
    $readmemb("test/test_files/rand_rqstr.x", test_rqstr); 
    $readmemh("test/test_files/rand_expected.x", expected); 
end

always #1 clk = ~clk;

logic [55:0] test_addresses [0:NUM_REQ];
logic [2:0] test_ops [0:NUM_REQ];
logic [(`BLOCK_SIZE*8)-1:0] test_data [0:NUM_REQ];
logic [(`BLOCK_SIZE*8)-1:0] expected [0:NUM_REQ];
logic test_rqstr [0:NUM_REQ];

// Logic to test the LRU replacement Policy
integer i; 
always @(posedge clk ) begin 
    if ((!stall) && start) begin 
        if (i == NUM_REQ+1 ) begin
            address <= 0;
            op <= 0; 
            store_data <= 0;  
            requester <= 0;  
            $finish; 
        end
        else begin
            address <= test_addresses[i];
            op <= test_ops[i];
            store_data <= test_data[i]; 
            requester <= test_rqstr[i];  
            i <= i+1;
        end
    end
    else begin 
        address <= address; 
    end
end 



// simulation 
initial begin 
    $display("SIMULATION START"); 
    op = 0; 
    funct3_i = 11; 
    store_data = 0;
    #2
    start = 1; 
    reset = 1;  
end 

initial begin 
    $dumpfile("sim/sim_out/cache.vcd");
    $dumpvars(0, cache_tb);  
end


endmodule
