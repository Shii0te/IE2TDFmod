// Cherche les chaines definies contenant un texte et indique qui les utilise. Args : <texte> [max=20]
import ghidra.app.script.GhidraScript;
import ghidra.program.model.data.StringDataInstance;
import ghidra.program.model.listing.Data;
import ghidra.program.model.listing.DataIterator;
import ghidra.program.model.listing.Function;
import ghidra.program.model.symbol.Reference;

public class FindString extends GhidraScript {
    @Override
    protected void run() throws Exception {
        String[] a = getScriptArgs();
        if (a.length < 1) { println("usage: FindString <texte> [max]"); return; }
        String needle = a[0];
        int max = a.length > 1 ? Integer.parseInt(a[1]) : 20;
        int n = 0;
        DataIterator it = currentProgram.getListing().getDefinedData(true);
        while (it.hasNext() && n < max) {
            Data d = it.next();
            String s = StringDataInstance.getStringDataInstance(d).getStringValue();
            if (s == null || !s.contains(needle)) continue;
            StringBuilder refs = new StringBuilder();
            for (Reference r : getReferencesTo(d.getAddress())) {
                Function f = getFunctionContaining(r.getFromAddress());
                refs.append(" ").append(r.getFromAddress()).append("(").append(f == null ? "?" : f.getName()).append(")");
            }
            println("STRING " + d.getAddress() + " \"" + s.replace("\n", "\\n") + "\" refs:" + (refs.length() == 0 ? " aucune" : refs));
            n++;
        }
        println("RESULT " + n + " chaine(s)");
    }
}
