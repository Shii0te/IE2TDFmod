// Nomme (ou cree puis nomme) la fonction a une adresse. Args : <adresse> <nom> [commentaire]
// A lancer SANS -readOnly pour sauvegarder.
import ghidra.app.script.GhidraScript;
import ghidra.program.model.address.Address;
import ghidra.program.model.listing.Function;
import ghidra.program.model.symbol.SourceType;

public class RenameFunction extends GhidraScript {
    @Override
    protected void run() throws Exception {
        String[] a = getScriptArgs();
        if (a.length < 2) { println("usage: RenameFunction <adresse> <nom> [commentaire]"); return; }
        Address addr = currentProgram.getAddressFactory().getAddress(a[0]);
        Function f = getFunctionAt(addr);
        if (f == null) f = createFunction(addr, a[1]);
        if (f == null) { println("RESULT impossible de creer une fonction en " + addr); return; }
        String old = f.getName();
        f.setName(a[1], SourceType.USER_DEFINED);
        if (a.length > 2) f.setComment(a[2]);
        println("RESULT " + addr + " : " + old + " -> " + f.getName());
    }
}
