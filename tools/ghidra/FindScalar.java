// Cherche les instructions dont un operande est une valeur immediate donnee (ex. offset de structure). Args : <valeur_hex> [max=60]
import ghidra.app.script.GhidraScript;
import ghidra.program.model.listing.Function;
import ghidra.program.model.listing.Instruction;
import ghidra.program.model.listing.InstructionIterator;
import ghidra.program.model.scalar.Scalar;

public class FindScalar extends GhidraScript {
    @Override
    protected void run() throws Exception {
        String[] a = getScriptArgs();
        if (a.length < 1) { println("usage: FindScalar <valeur_hex> [max]"); return; }
        long v = Long.parseLong(a[0].replace("0x", ""), 16);
        int max = a.length > 1 ? Integer.parseInt(a[1]) : 60;
        int n = 0, total = 0;
        InstructionIterator it = currentProgram.getListing().getInstructions(true);
        while (it.hasNext()) {
            Instruction ins = it.next();
            boolean hit = false;
            for (int i = 0; i < ins.getNumOperands() && !hit; i++)
                for (Object o : ins.getOpObjects(i))
                    if (o instanceof Scalar && ((Scalar) o).getUnsignedValue() == v) { hit = true; break; }
            if (!hit) continue;
            total++;
            if (n >= max) continue;
            Function f = getFunctionContaining(ins.getAddress());
            println("SCALAR " + ins.getAddress() + " " + ins + " dans " + (f == null ? "?" : f.getName()));
            n++;
        }
        println("RESULT " + total + " instruction(s) avec " + a[0]);
    }
}
