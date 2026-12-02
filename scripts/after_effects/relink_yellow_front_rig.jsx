#target aftereffects
(function () {
    var requestFile = new File("/tmp/y01a-reloc/request.json");
    if (!requestFile.exists) throw new Error("Missing relocate request");
    requestFile.encoding = "UTF-8";
    requestFile.open("r");
    var spec = eval("(" + requestFile.read() + ")");
    requestFile.close();
    var logf = new File(spec.log);
    logf.encoding = "UTF-8";
    logf.lineFeed = "unix";
    function say(message) {
        logf.open("a");
        logf.writeln(message);
        logf.close();
    }
    try {
        app.beginSuppressDialogs();
        try { app.project.close(CloseOptions.DO_NOT_SAVE_CHANGES); } catch (closeErr) {}
        var project = new File(spec.project);
        app.open(project);
        var missing = 0;
        var relinked = 0;
        for (var i = 1; i <= app.project.numItems; i++) {
            var item = app.project.item(i);
            if (!(item instanceof FootageItem) || !item.file) continue;
            var replacement = new File(spec.footage_dir + "/" + item.file.name);
            if (!replacement.exists) {
                missing++;
                say("missing " + item.file.name);
                continue;
            }
            item.replace(replacement);
            relinked++;
            say("relink " + item.name + " " + item.width + "x" + item.height);
        }
        if (missing > 0) throw new Error("missing footage " + missing);
        var comp = null;
        for (var c = 1; c <= app.project.numItems; c++) {
            var candidate = app.project.item(c);
            if (candidate instanceof CompItem && candidate.name === "YB_ART_MASTER") comp = candidate;
        }
        if (!comp) throw new Error("missing master");
        var out = new File(spec.frame);
        comp.saveFrameToPng(0, out);
        app.project.save(new File(spec.project));
        say("COMPLETE relinked " + relinked);
    } catch (err) {
        var lineNo = "";
        try { lineNo = String(err.line); } catch (lineErr) { lineNo = "?"; }
        say("ERROR " + err.toString() + " line " + lineNo);
    } finally {
        try { app.endSuppressDialogs(false); } catch (endErr) {}
    }
})();
