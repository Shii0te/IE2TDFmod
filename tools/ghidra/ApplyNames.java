// Applique tools/ghidra/names.tsv : adresse<TAB>nom<TAB>commentaire (lignes # ignorees). Arg : chemin du tsv.
// A lancer SANS -readOnly. Rejouable sans risque : le projet Ghidra (C:\Tools) n'est pas dans le depot,
// names.tsv est la source de verite des noms.
import java.nio.file.Files;
import java.nio.file.Paths;
import ghidra.app.script.GhidraScript;
import ghidra.program.model.address.Address;
import ghidra.program.model.listing.Function;
import ghidra.program.model.symbol.SourceType;

public class ApplyNames extends GhidraScript {
    @Override
    protected void run() throws Exception {
        String[] a = getScriptArgs();
        if (a.length < 1) { println("usage: ApplyNames <names.tsv>"); return; }
        int ok = 0, ko = 0;
        for (String line : Files.readAllLines(Paths.get(a[0]))) {
            if (line.isBlank() || line.startsWith("#")) continue;
            String[] c = line.split("\t");
            if (c.length < 2) continue;
            Address addr = currentProgram.getAddressFactory().getAddress(c[0].trim());
            Function f = getFunctionAt(addr);
            if (f == null) f = createFunction(addr, c[1].trim());
            if (f == null) { println("ECHEC " + c[0]); ko++; continue; }
            f.setName(c[1].trim(), SourceType.USER_DEFINED);
            if (c.length > 2 && !c[2].isBlank()) f.setComment(c[2].trim());
            ok++;
        }
        println("RESULT " + ok + " fonction(s) nommee(s), " + ko + " echec(s)");
    }
}
