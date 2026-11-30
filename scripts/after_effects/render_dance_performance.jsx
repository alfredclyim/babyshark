#target aftereffects
(function () {
    var root = new File($.fileName).parent.parent.parent.fsName;
    var out = new Folder(root + "/output/BS01-B01-R4");
    var stage = new Folder(out.fsName + "/staging");
    var logf = new File(stage.fsName + "/render.log");
    function say(s) { logf.open("a"); logf.writeln(new Date().toString() + " " + s); logf.close(); }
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
            comp.saveFrameToPng(i / 30, new File(dir.fsName + "/frame_" + ("0000" + i).slice(-4) + ".png"));
            if (i % 30 === 0) say("FRAME " + folderName + " " + i);
        }
        say("QUEUED_SEQ " + folderName + " " + frames);
        return dir;
    }
    function countPng(folder) {
        var files = folder.getFiles("*.png");
        return files ? files.length : 0;
    }
    try {
        app.beginSuppressDialogs();
        if (logf.exists) logf.remove();
        say("START version=" + app.version);
        var target = new File(stage.fsName + "/BlueShark_DancePerformance.aep");
        if (!app.project || !app.project.file || app.project.file.fsName !== target.fsName) {
            if (app.project && app.project.file) {
                say("discard " + app.project.file.fsName + " dirty=" + app.project.dirty);
                app.project.close(CloseOptions.DO_NOT_SAVE_CHANGES);
            } else if (app.project) {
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
            art.name = "QA_" + name;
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
            ["asymm", [["MOUTH_INDEX", 1], ["EYE_LOOK_X", 1], ["EYE_LOOK_Y", -1], ["EYE_LOOK_AMOUNT", 100]], [["FIN_L_ANGLE", 16], ["FIN_L_BEND", -22], ["FIN_L_FLEX", 14], ["FIN_R_ANGLE", -12], ["FIN_R_BEND", 22], ["FIN_R_FLEX", -14], ["LOWER_FIN_L", 10], ["LOWER_FIN_R", -8], ["DORSAL_SWAY", 6]]]
        ];
        var sweep = [
            ["sweep_L_a-8", [], [["FIN_L_ANGLE", -8]]],
            ["sweep_L_a-4", [], [["FIN_L_ANGLE", -4]]],
            ["sweep_L_a4", [], [["FIN_L_ANGLE", 4]]],
            ["sweep_L_a8", [], [["FIN_L_ANGLE", 8]]],
            ["sweep_L_b-12", [], [["FIN_L_BEND", -12]]],
            ["sweep_L_b-6", [], [["FIN_L_BEND", -6]]],
            ["sweep_L_b-2", [], [["FIN_L_BEND", -2]]],
            ["sweep_L_b2", [], [["FIN_L_BEND", 2]]],
            ["sweep_L_b6", [], [["FIN_L_BEND", 6]]],
            ["sweep_L_b12", [], [["FIN_L_BEND", 12]]],
            ["sweep_R_b-8", [], [["FIN_R_BEND", -8]]],
            ["sweep_R_b-2", [], [["FIN_R_BEND", -2]]],
            ["sweep_R_b2", [], [["FIN_R_BEND", 2]]],
            ["sweep_R_b8", [], [["FIN_R_BEND", 8]]],
            ["sweep_L_combo", [], [["FIN_L_ANGLE", 6], ["FIN_L_BEND", 8], ["FIN_L_FLEX", 4]]],
            ["sweep_R_combo", [], [["FIN_R_ANGLE", -6], ["FIN_R_BEND", -8], ["FIN_R_FLEX", -4]]],
            ["sweep_lower", [], [["LOWER_FIN_L", 4], ["LOWER_FIN_R", -4]]],
            ["sweep_dorsal", [], [["DORSAL_SWAY", 3]]]
        ];
        for (var s = 0; s < stills.length; s++) {
            renderStill(pose(stills[s][0], stills[s][1], stills[s][2]), new File(qa.fsName + "/" + stills[s][0] + ".png"));
        }
        for (var w = 0; w < sweep.length; w++) {
            renderStill(pose(sweep[w][0], sweep[w][1], sweep[w][2]), new File(qa.fsName + "/" + sweep[w][0] + ".png"));
        }
        say("QUEUED_STILLS " + (stills.length + sweep.length));
        var regs = ["QA_REG_IDENT", "QA_REG_MOVE", "QA_REG_ROT", "QA_REG_SCALE", "QA_REG_SQUASH", "QA_REG_COMBO"];
        var regDir = new Folder(out.fsName + "/qa_reg");
        if (!regDir.exists) regDir.create();
        for (var r = 0; r < regs.length; r++) {
            renderStill(find(regs[r]), new File(regDir.fsName + "/" + regs[r] + ".png"));
        }
        renderStill(find("QA_NEUTRAL_MATCH"), new File(out.fsName + "/qa_neutral_match.png"));
        var swimDir = new Folder(out.fsName + "/qa_swim_match");
        if (!swimDir.exists) swimDir.create();
        var swim = find("QA_SWIM_MATCH");
        var swimFrames = [0, 40, 88, 120, 200, 239];
        for (var f = 0; f < swimFrames.length; f++) {
            swim.saveFrameToPng(swimFrames[f] / 30, new File(swimDir.fsName + "/frame_" + ("0000" + swimFrames[f]).slice(-4) + ".png"));
        }
        say("QUEUED_MATCH");
        var expected = [];
        expected.push([renderSeq(find("FRONT_BODY_TEST"), "FRONT_BODY_TEST_frames", 240), 240]);
        expected.push([renderSeq(find("FRONT_DANCE_BASIC"), "FRONT_DANCE_BASIC_frames", 240), 240]);
        expected.push([renderSeq(find("FRONT_DANCE_SINGING"), "FRONT_DANCE_SINGING_frames", 240), 240]);
        expected.push([renderSeq(find("FRONT_DANCE_CHEERFUL"), "FRONT_DANCE_CHEERFUL_frames", 240), 240]);
        expected.push([renderSeq(find("FRONT_DANCE_STRESS_TEST"), "FRONT_DANCE_STRESS_TEST_frames", 240), 240]);
        expected.push([renderSeq(find("QA_FIN_CROSS_REVIEW"), "QA_FIN_CROSS_frames", 32), 32]);
        say("RENDER_QUEUED");
        var started = new Date().getTime();
        var stable = 0;
        var lastTotal = -1;
        while (new Date().getTime() - started < 2700000) {
            var ready = 0;
            var total = 0;
            for (var e = 0; e < expected.length; e++) {
                var n = countPng(expected[e][0]);
                total += n;
                if (n >= expected[e][1]) ready++;
            }
            if (total === lastTotal && ready === expected.length) {
                stable++;
                if (stable >= 3) break;
            } else {
                stable = 0;
            }
            lastTotal = total;
            if (stable === 0 && (new Date().getTime() - started) % 20000 < 1500) say("WAIT png " + total + " ready " + ready);
            $.sleep(1500);
        }
        if (stable < 3) throw new Error("render wait timeout total " + lastTotal);
        say("RENDER_COMPLETE");
        app.endSuppressDialogs(false);
    } catch (err) {
        try { app.endSuppressDialogs(false); } catch (ignore) {}
        say("ERROR " + err.toString() + " line " + err.line);
    }
})();
