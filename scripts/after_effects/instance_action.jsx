#target aftereffects
// Deep-duplicate one library action so its controls are not shared.
// Usage: scripts/after_effects/run_ae.sh scripts/after_effects/instance_action.jsx
// Input: output/BS01-B02/instance_request.json with action_id and name.
(function () {
    var root = new File($.fileName).parent.parent.parent.fsName;
    var outDir = new Folder(root + "/output/BS01-B02");
    var stage = new Folder(outDir.fsName + "/staging");
    if (!stage.exists) stage.create();
    $.evalFile(new File(root + "/scripts/after_effects/library_support.jsx"));
    LIB_LOG_PATH = stage.fsName + "/instance.log";
    var logFile = new File(LIB_LOG_PATH);
    if (logFile.exists) logFile.remove();

    try {
        app.beginSuppressDialogs();
        say("INSTANCE_START");
        var library = new File(outDir.fsName + "/BlueShark_AnimationLibrary.aep");
        if (!library.exists) throw new Error("Missing library " + library.fsName);
        if (app.project && app.project.file) app.project.close(CloseOptions.DO_NOT_SAVE_CHANGES);
        app.open(library);
        var request = readJson(outDir.fsName + "/instance_request.json");
        var manifest = readJson(outDir.fsName + "/action_library.json");
        var action = lookupAction(manifest.actions, request.action_id);
        var source = requireComp(action.source_composition);
        var prefix = request.name || (request.action_id + "_INST_");
        if (prefix.charAt(prefix.length - 1) !== "_") prefix += "_";
        var inst = instanceActionByComp(source, prefix);
        writeJson(outDir.fsName + "/instance_result.json", {
            action_id: action.id,
            source_composition: source.name,
            instance_composition: inst.comp.name,
            renamed: inst.nameMap
        });
        app.project.save(library);
        say("INSTANCE_COMPLETE " + inst.comp.name);
        app.project.close(CloseOptions.DO_NOT_SAVE_CHANGES);
        app.endSuppressDialogs(false);
    } catch (err) {
        try { app.endSuppressDialogs(false); } catch (ignore) {}
        say("ERROR " + err.toString() + " line " + err.line);
        try { app.project.close(CloseOptions.DO_NOT_SAVE_CHANGES); } catch (ignore2) {}
    }
})();
