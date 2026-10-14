// Affiche la langue, les blocs memoire et les compteurs du programme courant.
import ghidra.app.script.GhidraScript;
import ghidra.program.model.mem.MemoryBlock;

public class ProgramInfo extends GhidraScript {
    @Override
    protected void run() throws Exception {
        println("PROGRAM " + currentProgram.getName());
        println("LANGUAGE " + currentProgram.getLanguageID() + " / " + currentProgram.getCompilerSpec().getCompilerSpecID());
        println("IMAGEBASE " + currentProgram.getImageBase());
        for (MemoryBlock b : currentProgram.getMemory().getBlocks()) {
            println(String.format("BLOCK %-24s %s - %s  %8d octets  init=%b r=%b w=%b x=%b",
                b.getName(), b.getStart(), b.getEnd(), b.getSize(), b.isInitialized(), b.isRead(), b.isWrite(), b.isExecute()));
        }
        println("FUNCTIONS " + currentProgram.getFunctionManager().getFunctionCount());
        println("SYMBOLS " + currentProgram.getSymbolTable().getNumSymbols());
        println("INSTRUCTIONS " + currentProgram.getListing().getNumInstructions());
    }
}
