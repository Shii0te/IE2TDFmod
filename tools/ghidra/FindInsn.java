// Cherche les instructions dont le texte contient une chaine (ex. une adresse d'appel). Args : <texte> [max=60]
import ghidra.app.script.GhidraScript;
import ghidra.program.model.listing.Function;
import ghidra.program.model.listing.Instruction;
import ghidra.program.model.listing.InstructionIterator;

public class FindInsn extends GhidraScript {
    @Override
    protected void run() throws Exception {
        String[] a = getScriptArgs();
        if (a.length < 1) { println("usage: FindInsn <texte> [max]"); return; }
        int max = a.length > 1 ? Integer.parseInt(a[1]) : 60;
        int n = 0, total = 0;
        InstructionIterator it = currentProgram.getListing().getInstructions(true);
        while (it.hasNext()) {
            Instruction ins = it.next();
            if (!ins.toString().toLowerCase().contains(a[0].toLowerCase())) continue;
            total++;
            if (n >= max) continue;
            Function f = getFunctionContaining(ins.getAddress());
            println("INSN " + ins.getAddress() + " " + ins + " dans " + (f == null ? "?" : f.getName()));
            n++;
        }
        println("RESULT " + total + " instruction(s) contenant " + a[0]);
    }
}
