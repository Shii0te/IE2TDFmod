// Decompile la fonction contenant une adresse. Args : <adresse> [lignes_max=80]
// Adresse : "02039784" (ARM9) ou "overlay_d_00::02117cac" (overlay).
import ghidra.app.decompiler.DecompInterface;
import ghidra.app.decompiler.DecompileResults;
import ghidra.app.script.GhidraScript;
import ghidra.program.model.address.Address;
import ghidra.program.model.listing.Function;

public class Decompile extends GhidraScript {
    @Override
    protected void run() throws Exception {
        String[] a = getScriptArgs();
        if (a.length < 1) { println("usage: Decompile <adresse> [lignes_max]"); return; }
        int max = a.length > 1 ? Integer.parseInt(a[1]) : 80;
        Address addr = currentProgram.getAddressFactory().getAddress(a[0]);
        Function f = getFunctionContaining(addr);
        if (f == null) { println("RESULT aucune fonction en " + addr); return; }
        DecompInterface d = new DecompInterface();
        d.openProgram(currentProgram);
        DecompileResults r = d.decompileFunction(f, 60, monitor);
        if (!r.decompileCompleted()) { println("RESULT echec : " + r.getErrorMessage()); return; }
        String[] lines = r.getDecompiledFunction().getC().split("\n");
        println("RESULT " + f.getName() + " @ " + f.getEntryPoint() + " (" + lines.length + " lignes)");
        for (int i = 0; i < Math.min(max, lines.length); i++) println("C| " + lines[i]);
        if (lines.length > max) println("C| ... (" + (lines.length - max) + " lignes de plus)");
    }
}
