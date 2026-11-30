#target aftereffects
(function () {
    var root = new File($.fileName).parent.parent.parent.fsName;
    var out = new Folder(root + "/output/BS01-B01-R3");
    var logf = new File(out.fsName + "/render.log");
    function say(s) { logf.open("a"); logf.write(new Date().toString() + " " + s + "\n"); logf.close(); }
    function find(name) {
        for (var i = 1; i <= app.project.numItems; i++) {
            var item = app.project.item(i);
            if (item instanceof CompItem && item.name === name) return item;
        }
        throw new Error("Missing " + name);
    }
    function apply(art, layerName, pairs) {
        if (!pairs) return;
        for (var i = 0; i < pairs.length; i++) {
            var prop = art.layer(layerName).property("ADBE Effect Parade").property(pairs[i][0]).property(1);
            while (prop.numKeys) prop.removeKey(1);
            prop.expression = "";
            prop.setValue(pairs[i][1]);
        }
    }
    function renderStill(comp, file) {
        comp.saveFrameToPng(0, file);
    }
    function renderSeq(comp, folderName, frames) {
        var dir = new Folder(out.fsName + "/" + folderName);
        if (!dir.exists) dir.create();
        say("START_SEQ " + folderName + " " + frames + " " + comp.width + "x" + comp.height);
        for (var i = 0; i < frames; i++) {
            var name = ("0000" + i).slice(-4);
            comp.saveFrameToPng(i / 30, new File(dir.fsName + "/frame_" + name + ".png"));
            if (i % 30 === 0) say("FRAME " + folderName + " " + i);
        }
        say("QUEUED_SEQ " + folderName + " " + frames);
    }
    try {
        app.beginSuppressDialogs();
        say("START version=" + app.version);
        var target = new File(out.fsName + "/BlueShark_FinPerformance.aep");
        if (!app.project || !app.project.file || app.project.file.fsName !== target.fsName) {
            if (app.project && app.project.file) {
                say("discard " + app.project.file.fsName + " dirty=" + app.project.dirty);
                app.project.close(CloseOptions.DO_NOT_SAVE_CHANGES);
            }
            app.open(target);
        }
        say("project " + app.project.file.fsName);
        var master = find("FIN_PERFORMANCE_MASTER");
        var qa = new Folder(out.fsName + "/qa_frames");
        if (!qa.exists) qa.create();
        function pose(name, face, fins) {
            var art = master.duplicate();
            art.name = name;
            art.resolutionFactor = [1, 1];
            apply(art, "FACIAL_CONTROL", face);
            apply(art, "FIN_CONTROL", fins);
            return art;
        }
        var stills = [
            ["mouth_0", [], []],
            ["mouth_1", [["MOUTH_INDEX", 1]], []],
            ["mouth_2", [["MOUTH_INDEX", 2]], []],
            ["mouth_3", [["MOUTH_INDEX", 3]], []],
            ["mouth_4", [["MOUTH_INDEX", 4]], []],
            ["mouth_5", [["MOUTH_INDEX", 5]], []],
            ["mouth_6", [["MOUTH_INDEX", 6]], []],
            ["gaze_0", [["EYE_LOOK_X", -1], ["EYE_LOOK_Y", -1], ["EYE_LOOK_AMOUNT", 100]], []],
            ["gaze_1", [["EYE_LOOK_X", 0], ["EYE_LOOK_Y", -1], ["EYE_LOOK_AMOUNT", 100]], []],
            ["gaze_2", [["EYE_LOOK_X", 1], ["EYE_LOOK_Y", -1], ["EYE_LOOK_AMOUNT", 100]], []],
            ["gaze_3", [["EYE_LOOK_X", -1], ["EYE_LOOK_Y", 0], ["EYE_LOOK_AMOUNT", 100]], []],
            ["gaze_4", [["EYE_LOOK_X", 0], ["EYE_LOOK_Y", 0], ["EYE_LOOK_AMOUNT", 100]], []],
            ["gaze_5", [["EYE_LOOK_X", 1], ["EYE_LOOK_Y", 0], ["EYE_LOOK_AMOUNT", 100]], []],
            ["gaze_6", [["EYE_LOOK_X", -1], ["EYE_LOOK_Y", 1], ["EYE_LOOK_AMOUNT", 100]], []],
            ["gaze_7", [["EYE_LOOK_X", 0], ["EYE_LOOK_Y", 1], ["EYE_LOOK_AMOUNT", 100]], []],
            ["gaze_8", [["EYE_LOOK_X", 1], ["EYE_LOOK_Y", 1], ["EYE_LOOK_AMOUNT", 100]], []],
            ["blink_left", [["BLINK_LEFT", 100]], []],
            ["blink_right", [["BLINK_RIGHT", 100]], []],
            ["blink_both", [["BLINK_BOTH", 100]], []],
            ["blink_mid", [["BLINK_BOTH", 50]], []],
            ["gaze_closed", [["BLINK_BOTH", 100], ["EYE_LOOK_X", 1], ["EYE_LOOK_Y", 1], ["EYE_LOOK_AMOUNT", 100]], []],
            ["gaze_reopen", [["BLINK_BOTH", 0], ["EYE_LOOK_X", 1], ["EYE_LOOK_Y", 1], ["EYE_LOOK_AMOUNT", 100]], []],
            ["L_mid", [], [["FIN_L_ANGLE", 8], ["FIN_L_BEND", 10], ["FIN_L_FLEX", 6]]],
            ["L_neg", [], [["FIN_L_ANGLE", -12], ["FIN_L_BEND", -22], ["FIN_L_FLEX", -14]]],
            ["R_mid", [], [["FIN_R_ANGLE", 8], ["FIN_R_BEND", 10], ["FIN_R_FLEX", 6]]],
            ["R_neg", [], [["FIN_R_ANGLE", -12], ["FIN_R_BEND", -22], ["FIN_R_FLEX", -14]]],
            ["asymm", [["MOUTH_INDEX", 1], ["EYE_LOOK_X", 1], ["EYE_LOOK_Y", -1], ["EYE_LOOK_AMOUNT", 100], ["BLINK_BOTH", 0]], [["FIN_L_ANGLE", 16], ["FIN_L_BEND", -22], ["FIN_L_FLEX", 14], ["FIN_R_ANGLE", -12], ["FIN_R_BEND", 22], ["FIN_R_FLEX", -14], ["LOWER_FIN_L", 10], ["LOWER_FIN_R", -8], ["DORSAL_SWAY", 6]]]
        ];
        for (var s = 0; s < stills.length; s++) {
            var comp = pose("QA_" + stills[s][0], stills[s][1], stills[s][2]);
            renderStill(comp, new File(qa.fsName + "/" + stills[s][0] + ".png"));
            say("QUEUED_STILL " + stills[s][0]);
        }
        renderSeq(find("FRONT_FIN_INDEPENDENT"), "FRONT_FIN_INDEPENDENT_frames", 240);
        renderSeq(find("FRONT_FIN_SWIM"), "FRONT_FIN_SWIM_frames", 240);
        renderSeq(find("FRONT_FIN_GREETING"), "FRONT_FIN_GREETING_frames", 180);
        renderSeq(find("FRONT_SINGING_WITH_FINS"), "FRONT_SINGING_WITH_FINS_frames", 240);
        renderSeq(find("FRONT_FIN_STRESS_TEST"), "FRONT_FIN_STRESS_TEST_frames", 240);
        say("RENDER_QUEUED");
        app.endSuppressDialogs(false);
    } catch (err) {
        try { app.endSuppressDialogs(false); } catch (ignore) {}
        say("ERROR " + err.toString() + " line " + err.line);
    }
})();
