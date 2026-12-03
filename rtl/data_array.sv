/*
*
*
*
*
*/


// MODULE
module data_array #(
	parameter int DWIDTH = 32,
	parameter int WAY_BITS = 3, 
	parameter int SET_BITS = 2, 
	parameter int BLOCK_SIZE = `BLOCK_SIZE, 
	parameter int NUM_SETS = `NUM_SETS, 
	parameter int OFFSET_BITS = 3, 
	parameter int WAYS = `WAYS
	)(
	input logic clk, 
	input logic reset, 

	input logic [WAY_BITS-1:0] way_i, 
	input logic [SET_BITS-1:0] set_i, 
	input logic [OFFSET_BITS-1:0] offset,
	input logic [1:0] D_op, 
	input logic [2:0] funct3_i, 
	
	input logic [(BLOCK_SIZE*8)-1:0] cache_line_i,
	
	output logic [(BLOCK_SIZE*8)-1:0] way_data_o  
		);

// Data Array, row is a set, col is a block containing data 
logic [0:NUM_SETS-1][0:WAYS-1][(BLOCK_SIZE*8)-1:0] data_array; 
logic [(BLOCK_SIZE*8)-1:0] temp;  

// Return set indexed 
assign way_data_o = data_array[set_i][way_i]; 


always_ff @(posedge clk) begin 
	unique case (D_op)
		D_WRITE, D_STORE: begin 
			data_array[set_i][way_i] <= cache_line_i; 
		end
		D_READ: ; 
		D_IDLE: ; 
		default: ; 

	endcase 

	end

endmodule : data_array 
