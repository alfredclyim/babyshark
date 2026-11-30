#target aftereffects
// Build one editable performance comp from a choreography JSON file.
// Usage: scripts/after_effects/run_ae.sh scripts/after_effects/build_timeline.jsx
// Input: output/BS01-B02/choreography_request.json
// The library project must already exist. This does not rebuild the action catalog.
(function () {
    var root = new File($.fileName).parent.parent.parent.fsName;
    var outDir = new Folder(root + "/output/BS01-B02");
    var stage = new Folder(outDir.fsName + "/staging");
    if (!stage.exists) stage.create();
    $.evalFile(new File(root + "/scripts/after_effects/library_support.jsx"));
    LIB_LOG_PATH = stage.fsName + "/timeline.log";
    var logFile = new File(LIB_LOG_PATH);
    if (logFile.exists) logFile.remove();

    try {
        app.beginSuppressDialogs();
        say("TIMELINE_START");
        loadFraming(root);
        var library = new File(outDir.fsName + "/BlueShark_AnimationLibrary.aep");
        if (!library.exists) throw new Error("Missing library " + library.fsName);
        if (app.project && app.project.file) app.project.close(CloseOptions.DO_NOT_SAVE_CHANGES);
        app.open(library);
        say("opened " + app.project.file.fsName);
        var requestPath = outDir.fsName + "/choreography_request.json";
        var spec = readJson(requestPath);
        var manifest = readJson(outDir.fsName + "/action_library.json");
        if (!spec.id) throw new Error("Choreography JSON needs an id");
        say("request " + spec.id + " mode " + spec.mode);
        var built = buildChoreography(spec, manifest.actions);
        writeJson(outDir.fsName + "/timeline_result.json", {
            id: spec.id,
            comp: built.comp.name,
            frames: built.frames,
            fps: built.fps,
            bpm: built.bpm,
            seconds: Math.round(built.frames / built.fps * 1000) / 1000,
            transitions: built.transitions
        });
        app.project.save(library);
        say("TIMELINE_COMPLETE " + built.comp.name + " frames " + built.frames);
        app.project.close(CloseOptions.DO_NOT_SAVE_CHANGES);
        app.endSuppressDialogs(false);
    } catch (err) {
        try { app.endSuppressDialogs(false); } catch (ignore) {}
        say("ERROR " + err.toString() + " line " + err.line);
        try { app.project.close(CloseOptions.DO_NOT_SAVE_CHANGES); } catch (ignore2) {}
    }
})();
