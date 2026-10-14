// Liste les references vers une adresse (appelants, lectures de donnees). Args : <adresse> [max=40]
import ghidra.app.script.GhidraScript;
import ghidra.program.model.address.Address;
import ghidra.program.model.listing.Function;
import ghidra.program.model.symbol.Reference;

public class Xrefs extends GhidraScript {
    @Override
    protected void run() throws Exception {
        String[] a = getScriptArgs();
        if (a.length < 1) { println("usage: Xrefs <adresse> [max]"); return; }
        int max = a.length > 1 ? Integer.parseInt(a[1]) : 40;
        Address addr = currentProgram.getAddressFactory().getAddress(a[0]);
        int n = 0, total = 0;
        for (Reference r : getReferencesTo(addr)) {
            total++;
            if (n >= max) continue;
            Function f = getFunctionContaining(r.getFromAddress());
            println("XREF " + r.getFromAddress() + " " + r.getReferenceType() + " dans " + (f == null ? "?" : f.getName() + "@" + f.getEntryPoint()));
            n++;
        }
        println("RESULT " + total + " reference(s) vers " + addr);
    }
}
