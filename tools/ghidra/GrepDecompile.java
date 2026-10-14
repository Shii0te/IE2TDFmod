// Decompile toutes les fonctions d'un bloc memoire et affiche celles dont le C contient une expression reguliere.
// Args : <nom_du_bloc ex. overlay_d_00 ou ARM9_Main_Memory> <regex ; motifs alternatifs separes par @@> [max_resultats=15]
import java.util.regex.Pattern;
import ghidra.app.decompiler.DecompInterface;
import ghidra.app.decompiler.DecompileResults;
import ghidra.app.script.GhidraScript;
import ghidra.program.model.address.AddressSet;
import ghidra.program.model.listing.Function;
import ghidra.program.model.listing.FunctionIterator;
import ghidra.program.model.mem.MemoryBlock;

public class GrepDecompile extends GhidraScript {
    @Override
    protected void run() throws Exception {
        String[] a = getScriptArgs();
        if (a.length < 2) { println("usage: GrepDecompile <bloc> <regex> [max]"); return; }
        int max = a.length > 2 ? Integer.parseInt(a[2]) : 15;
        MemoryBlock b = currentProgram.getMemory().getBlock(a[0]);
        if (b == null) { println("RESULT bloc introuvable : " + a[0]); return; }
        // plusieurs motifs separes par "@@" (cmd.exe avale | et ; dans les arguments d'un .bat)
        Pattern p = Pattern.compile(a[1].replace("@@", "|"), Pattern.DOTALL);
        DecompInterface d = new DecompInterface();
        d.openProgram(currentProgram);
        int scanned = 0, found = 0;
        FunctionIterator it = currentProgram.getFunctionManager().getFunctions(new AddressSet(b.getStart(), b.getEnd()), true);
        while (it.hasNext() && found < max) {
            Function f = it.next();
            if (f.getBody().getNumAddresses() < 24) continue;
            DecompileResults r = d.decompileFunction(f, 20, monitor);
            scanned++;
            if (!r.decompileCompleted()) continue;
            String c = r.getDecompiledFunction().getC();
            java.util.regex.Matcher m = p.matcher(c);
            if (m.find()) {
                found++;
                int s = Math.max(0, m.start() - 60), e = Math.min(c.length(), m.end() + 60);
                println("MATCH " + f.getName() + " @ " + f.getEntryPoint() + " : ..." + c.substring(s, e).replace("\n", " ").replaceAll("\\s+", " ") + "...");
            }
        }
        println("RESULT " + found + " fonction(s) sur " + scanned + " decompilee(s)");
    }
}
