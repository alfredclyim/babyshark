#target aftereffects
// Queue review movies and a short transparent PNG sample, then close.
// The shell runs aerender after this script exits.
(function () {
    var root = new File($.fileName).parent.parent.parent.fsName;
    var outDir = new Folder(root + "/output/BS01-B02");
    var stage = new Folder(outDir.fsName + "/staging");
    var stills = new Folder(outDir.fsName + "/stills");
    if (!stills.exists) stills.create();
    $.evalFile(new File(root + "/scripts/after_effects/library_support.jsx"));
    LIB_LOG_PATH = stage.fsName + "/render.log";
    var logFile = new File(LIB_LOG_PATH);
    if (logFile.exists) logFile.remove();

    function queueOutput(comp, file, templates, spanFrames) {
        var item = app.project.renderQueue.items.add(comp);
        try { item.applyTemplate("Best Settings"); } catch (err) { say("RS " + err.toString()); }
        if (spanFrames) {
            try {
                item.timeSpanStart = 0;
                item.timeSpanDuration = spanFrames / comp.frameRate;
            } catch (errSpan) {
                try { item.remove(); } catch (ignore) {}
                throw new Error("time span " + errSpan.toString());
            }
        }
        var module = item.outputModule(1);
        var chosen = "";
        for (var i = 0; i < templates.length; i++) {
            try {
                module.applyTemplate(templates[i]);
                chosen = templates[i];
                break;
            } catch (err2) {
                say("OM fail " + templates[i]);
            }
        }
        if (!chosen) throw new Error("No output module for " + comp.name);
        if (file.exists) file.remove();
        module.file = file;
        say("QUEUE " + comp.name + " " + chosen + " " + file.fsName);
        return chosen;
    }

    try {
        app.beginSuppressDialogs();
        say("RENDER_START");
        loadFraming(root);
        var library = new File(outDir.fsName + "/BlueShark_AnimationLibrary.aep");
        if (!library.exists) throw new Error("Missing library");
        if (app.project) app.project.close(CloseOptions.DO_NOT_SAVE_CHANGES);
        app.open(library);
        while (app.project.renderQueue.numItems > 0) app.project.renderQueue.item(1).remove();

        var h264 = ["H.264 - Match Render Settings - 15 Mbps", "H.264 - Match Render Settings - 40 Mbps", "Lossless"];
        var movies = [
            ["LIBRARY_SHOWCASE", "LIBRARY_SHOWCASE.mp4"],
            ["FRONT_CONTINUOUS_PERFORMANCE", "FRONT_CONTINUOUS_PERFORMANCE.mp4"],
            ["INDEPENDENT_CHANNELS_DEMO", "INDEPENDENT_CHANNELS_DEMO.mp4"],
            ["TEMPO_COMPARISON", "TEMPO_COMPARISON.mp4"],
            ["FRONT_SIDE_SHOWCASE", "FRONT_SIDE_SHOWCASE.mp4"]
        ];
        for (var m = 0; m < movies.length; m++) {
            queueOutput(requireComp(movies[m][0]), new File(outDir.fsName + "/" + movies[m][1]), h264);
        }
        queueOutput(requireComp("TRANSITION_REVIEW"), new File(stage.fsName + "/TRANSITION_REVIEW.mp4"), h264);

        // Photoshop and TIFF templates write the wrong container. Only a real PNG
        // sequence is accepted here. Otherwise saveFrameToPng writes the masters.
        var pngTemplates = ["PNG Sequence"];
        var danceFolder = new Folder(outDir.fsName + "/transparent/dance_basic");
        if (!danceFolder.exists) danceFolder.create();
        var sideFolder = new Folder(outDir.fsName + "/transparent/side_gentle");
        if (!sideFolder.exists) sideFolder.create();
        var dance = requireComp("TRANSPARENT_DANCE_BASIC");
        var side = requireComp("TRANSPARENT_SIDE_GENTLE");
        dance.workAreaStart = 0;
        dance.workAreaDuration = 60 / 30;
        side.workAreaStart = 0;
        side.workAreaDuration = Math.min(side.duration, 60 / 30);
        var pngOk = false;
        try {
            queueOutput(dance, new File(danceFolder.fsName + "/frame_[#####].png"), pngTemplates, 60);
            queueOutput(side, new File(sideFolder.fsName + "/frame_[#####].png"), pngTemplates, Math.min(60, Math.round(side.duration * 30)));
            pngOk = true;
        } catch (errPng) {
            say("PNG queue skipped " + errPng.toString());
        }
        if (!pngOk) {
            for (var d = 0; d < 30; d += 5) {
                saveStill(dance, d / 30, danceFolder.fsName + "/frame_" + ("0000" + d).slice(-4) + ".png");
            }
            for (var s = 0; s < Math.min(60, Math.round(side.duration * 30)); s += 10) {
                saveStill(side, s / 30, sideFolder.fsName + "/frame_" + ("0000" + s).slice(-4) + ".png");
            }
        }

        var loopDir = new Folder(stills.fsName + "/loops");
        if (!loopDir.exists) loopDir.create();
        function framedStill(sourceName, view, frame, path) {
            var source = requireComp(sourceName);
            var comp = app.project.items.addComp("STILL_TMP", 1920, 1080, 1, Math.max(source.duration, (frame + 1) / 30), 30);
            addBackground(comp);
            frameReview(comp, source, view, 0, Math.max(1, Math.round(source.duration * 30)));
            saveStill(comp, frame / 30, path);
            comp.remove();
        }
        var loops = [
            ["DANCE_BASIC_LOOP", "front", 0], ["DANCE_BASIC_LOOP", "front", 239],
            ["DANCE_SINGING_LOOP", "front", 0], ["DANCE_SINGING_LOOP", "front", 239],
            ["FRONT_SWIM_GENTLE", "front", 0], ["FRONT_SWIM_GENTLE", "front", 239],
            ["GENTLE_SWIM", "side", 0], ["GENTLE_SWIM", "side", 59]
        ];
        for (var l = 0; l < loops.length; l++) {
            var tag = loops[l][2] === 0 ? "0000" : "last";
            framedStill(loops[l][0], loops[l][1], loops[l][2], loopDir.fsName + "/" + loops[l][0] + "_" + tag + ".png");
        }
        app.project.save(library);
        say("RENDER_PREP_COMPLETE");
        app.project.close(CloseOptions.DO_NOT_SAVE_CHANGES);
        app.endSuppressDialogs(false);
    } catch (err) {
        try { app.endSuppressDialogs(false); } catch (ignore) {}
        say("ERROR " + err.toString() + " line " + err.line);
        try { app.project.close(CloseOptions.DO_NOT_SAVE_CHANGES); } catch (ignore2) {}
    }
})();
