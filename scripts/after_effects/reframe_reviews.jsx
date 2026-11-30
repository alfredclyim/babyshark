#target aftereffects
// Apply library/framing.json to review layers named CHARACTER or CHARACTER_SIDE.
// Does not change master action keyframes or QA_NEUTRAL_MATCH.
(function () {
    var root = new File($.fileName).parent.parent.parent.fsName;
    var outDir = new Folder(root + "/output/BS01-B02");
    var stage = new Folder(outDir.fsName + "/staging");
    $.evalFile(new File(root + "/scripts/after_effects/library_support.jsx"));
    LIB_LOG_PATH = stage.fsName + "/reframe.log";
    var logFile = new File(LIB_LOG_PATH);
    if (logFile.exists) logFile.remove();

    try {
        app.beginSuppressDialogs();
        say("REFRAME_START");
        loadFraming(root);
        var library = new File(outDir.fsName + "/BlueShark_AnimationLibrary.aep");
        if (app.project && app.project.file) app.project.close(CloseOptions.DO_NOT_SAVE_CHANGES);
        app.open(library);
        var touched = 0;
        for (var i = 1; i <= app.project.numItems; i++) {
            var item = app.project.item(i);
            if (!(item instanceof CompItem)) continue;
            if (item.name === "QA_NEUTRAL_MATCH") continue;
            var before = touched;
            applyFramingTo(item);
            for (var layer = 1; layer <= item.numLayers; layer++) {
                var name = item.layer(layer).name;
                if (name === "CHARACTER" || name === "CHARACTER_SIDE") touched++;
            }
            if (touched !== before) say("reframed " + item.name);
        }
        var stills = new Folder(outDir.fsName + "/stills");
        if (!stills.exists) stills.create();
        saveStill(requireComp("PROBE_NEUTRAL"), 0, stills.fsName + "/probe_neutral.png");
        saveStill(requireComp("PROBE_LIFT"), 50 / 30, stills.fsName + "/probe_lift.png");
        saveStill(requireComp("PROBE_SWAY"), 22 / 30, stills.fsName + "/probe_sway.png");
        app.project.save(library);
        say("REFRAME_COMPLETE layers " + touched);
        app.project.close(CloseOptions.DO_NOT_SAVE_CHANGES);
        app.endSuppressDialogs(false);
    } catch (err) {
        try { app.endSuppressDialogs(false); } catch (ignore) {}
        say("ERROR " + err.toString() + " line " + err.line);
        try { app.project.close(CloseOptions.DO_NOT_SAVE_CHANGES); } catch (ignore2) {}
    }
})();
