#target aftereffects
// Move overlapping review labels on INDEPENDENT_CHANNELS_DEMO onto separate rows
// and queue only that movie. Does not rebuild the rig or the other performances.
(function () {
    var root = new File($.fileName).parent.parent.parent.fsName;
    var outDir = new Folder(root + "/output/BS01-B02");
    var stage = new Folder(outDir.fsName + "/staging");
    if (!stage.exists) stage.create();
    $.evalFile(new File(root + "/scripts/after_effects/library_support.jsx"));
    LIB_LOG_PATH = stage.fsName + "/restack.log";
    var logFile = new File(LIB_LOG_PATH);
    if (logFile.exists) logFile.remove();

    function findExact(name) {
        var found = null;
        for (var i = 1; i <= app.project.numItems; i++) {
            var item = app.project.item(i);
            if (item instanceof CompItem && item.name === name) {
                if (found) throw new Error("Duplicate comp " + name);
                found = item;
            }
        }
        if (!found) throw new Error("Missing " + name);
        return found;
    }

    function restack(comp) {
        var labels = [];
        for (var i = 1; i <= comp.numLayers; i++) {
            var layer = comp.layer(i);
            if (layer.name.indexOf("LABEL ") === 0) labels.push(layer);
        }
        for (var a = 0; a < labels.length; a++) {
            for (var b = a + 1; b < labels.length; b++) {
                if (labels[b].inPoint < labels[a].inPoint) {
                    var swap = labels[a];
                    labels[a] = labels[b];
                    labels[b] = swap;
                }
            }
        }
        var rows = [];
        for (var n = 0; n < labels.length; n++) {
            var start = labels[n].inPoint;
            var end = labels[n].outPoint;
            var row = 0;
            var open = false;
            while (!open) {
                open = true;
                for (var j = 0; j < n; j++) {
                    if (rows[j] !== row) continue;
                    if (labels[j].inPoint < end - 0.001 && start < labels[j].outPoint - 0.001) {
                        row++;
                        open = false;
                        break;
                    }
                }
            }
            rows.push(row);
            labels[n].property("ADBE Transform Group").property("ADBE Position").setValue([88, 64 + row * 48]);
            say("LABEL row " + row + " " + labels[n].name);
        }
        say("RESTACKED " + labels.length);
        if (labels.length < 6) throw new Error("Expected 6 channel labels, found " + labels.length);
    }

    try {
        app.beginSuppressDialogs();
        say("RESTACK_START");
        var library = new File(outDir.fsName + "/BlueShark_AnimationLibrary.aep");
        if (!library.exists) throw new Error("Missing library");
        if (app.project) app.project.close(CloseOptions.DO_NOT_SAVE_CHANGES);
        app.open(library);
        var comp = findExact("INDEPENDENT_CHANNELS_DEMO");
        restack(comp);
        var stills = new Folder(outDir.fsName + "/stills/labels");
        if (!stills.exists) stills.create();
        saveStill(comp, 180 / 30, stills.fsName + "/channels_6s.png");
        saveStill(comp, 367 / 30, stills.fsName + "/channels_blink.png");
        saveStill(comp, 420 / 30, stills.fsName + "/channels_14s.png");
        say("LABEL_STILLS");

        while (app.project.renderQueue.numItems > 0) app.project.renderQueue.item(1).remove();
        var item = app.project.renderQueue.items.add(comp);
        try { item.applyTemplate("Best Settings"); } catch (errRs) { say("RS " + errRs.toString()); }
        var module = item.outputModule(1);
        var templates = ["H.264 - Match Render Settings - 15 Mbps", "H.264 - Match Render Settings - 40 Mbps", "Lossless"];
        var chosen = "";
        for (var t = 0; t < templates.length; t++) {
            try {
                module.applyTemplate(templates[t]);
                chosen = templates[t];
                break;
            } catch (errOm) {
                say("OM fail " + templates[t]);
            }
        }
        if (!chosen) throw new Error("No H.264 output module");
        var movie = new File(outDir.fsName + "/INDEPENDENT_CHANNELS_DEMO.mp4");
        if (movie.exists) movie.remove();
        module.file = movie;
        say("QUEUE " + chosen + " " + movie.fsName);
        app.project.save(library);
        say("RESTACK_COMPLETE");
        app.project.close(CloseOptions.DO_NOT_SAVE_CHANGES);
        app.endSuppressDialogs(false);
    } catch (err) {
        try { app.endSuppressDialogs(false); } catch (ignore) {}
        say("ERROR " + err.toString() + " line " + err.line);
        try { app.project.close(CloseOptions.DO_NOT_SAVE_CHANGES); } catch (ignore2) {}
    }
})();
