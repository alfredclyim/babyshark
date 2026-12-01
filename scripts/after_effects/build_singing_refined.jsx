#target aftereffects
// BS02-B2 mouth-only refine. Opens a copy of the B1 singing project.
// Replaces MOUTH_INDEX hold keys and relinks the master excerpt.
// Does not save the B1 project, the library, or original artwork.
// Request: output/BS02-B2.staging/refine_request.json
(function () {
    var root = new File($.fileName).parent.parent.parent.fsName;
    var stage = new Folder(root + "/output/BS02-B2.staging");
    if (!stage.exists) stage.create();
    $.evalFile(new File(root + "/scripts/after_effects/library_support.jsx"));
    LIB_LOG_PATH = stage.fsName + "/ae_build.log";

    function disableSlider(prop) {
        try { prop.expressionEnabled = false; } catch (err) {}
        try { prop.expression = ""; } catch (err2) {}
        while (prop.numKeys) prop.removeKey(1);
    }

    function setHoldKeys(prop, keys) {
        disableSlider(prop);
        for (var i = 0; i < keys.length; i++) {
            prop.setValueAtTime(keys[i][0] / 30, keys[i][1]);
            prop.setInterpolationTypeAtKey(prop.numKeys, KeyframeInterpolationType.HOLD, KeyframeInterpolationType.HOLD);
        }
    }

    function countMissing() {
        var missing = 0;
        var total = 0;
        for (var i = 1; i <= app.project.numItems; i++) {
            var item = app.project.item(i);
            if (!(item instanceof FootageItem)) continue;
            total++;
            if (item.footageMissing) {
                missing++;
                var path = "";
                try { path = item.file ? item.file.fsName : ""; } catch (err) {}
                say("MISSING " + item.name + " " + path);
            }
        }
        return {missing: missing, total: total};
    }

    function refuseProject(path) {
        if (!path || path.indexOf("BS02-B2.staging") < 0 || path.indexOf("BlueShark_SingingRefined.aep") < 0) {
            throw new Error("Refusing project outside B2 staging " + path);
        }
        if (path.indexOf("BS01-B02") >= 0 || path.indexOf("BS02-B1") >= 0) {
            throw new Error("Refusing baseline project " + path);
        }
    }

    function near(left, right) {
        return Math.abs(left - right) < 0.05;
    }

    function readPlacement(layer) {
        var transform = layer.property("ADBE Transform Group");
        var scale = transform.property("ADBE Scale").valueAtTime(0, false);
        var position = transform.property("ADBE Position").valueAtTime(0, false);
        return {sx: scale[0], sy: scale[1], x: position[0], y: position[1]};
    }

    function assertPlacement(layer) {
        var placed = readPlacement(layer);
        if (!near(placed.sx, FRAME.frontScale) || !near(placed.sy, FRAME.frontScale)) {
            throw new Error("Character scale " + placed.sx + "," + placed.sy + " expected " + FRAME.frontScale);
        }
        if (!near(placed.x, FRAME.frontPosition[0]) || !near(placed.y, FRAME.frontPosition[1])) {
            throw new Error("Character position " + placed.x + "," + placed.y);
        }
        say("character scale " + placed.sx + "," + placed.sy + " pos " + placed.x + "," + placed.y);
        return placed;
    }

    function watchList() {
        return [
            ["body", "BODY_CONTROL", "BODY_X"],
            ["body", "BODY_CONTROL", "BODY_Y"],
            ["body", "BODY_CONTROL", "BODY_ROTATION"],
            ["body", "BODY_CONTROL", "BODY_SCALE"],
            ["body", "BODY_CONTROL", "BODY_SQUASH_AMOUNT"],
            ["art", "FACIAL_CONTROL", "EYE_LOOK_X"],
            ["art", "FACIAL_CONTROL", "EYE_LOOK_Y"],
            ["art", "FACIAL_CONTROL", "EYE_LOOK_AMOUNT"],
            ["art", "FACIAL_CONTROL", "BLINK_BOTH"],
            ["art", "FACIAL_CONTROL", "BLINK_LEFT"],
            ["art", "FACIAL_CONTROL", "BLINK_RIGHT"],
            ["art", "FACIAL_CONTROL", "CHEERFUL_EYES"],
            ["art", "FIN_CONTROL", "FIN_L_ANGLE"],
            ["art", "FIN_CONTROL", "FIN_R_ANGLE"],
            ["art", "FIN_CONTROL", "LOWER_FIN_L"],
            ["art", "FIN_CONTROL", "LOWER_FIN_R"],
            ["art", "FIN_CONTROL", "DORSAL_SWAY"]
        ];
    }

    function snapshotKeys(body, art) {
        var rows = [];
        var spec = watchList();
        for (var i = 0; i < spec.length; i++) {
            var comp = spec[i][0] === "body" ? body : art;
            var prop = effectSlider(comp, spec[i][1], spec[i][2]);
            if (!prop) throw new Error("Missing control " + spec[i][1] + " " + spec[i][2]);
            rows.push({layer: spec[i][1], control: spec[i][2], keys: prop.numKeys});
        }
        return rows;
    }

    function sameKeys(before, after) {
        if (before.length !== after.length) return false;
        for (var i = 0; i < before.length; i++) {
            if (before[i].control !== after[i].control || before[i].keys !== after[i].keys) return false;
        }
        return true;
    }

    function relinkMaster(comp, wavPath) {
        var layer = findLayer(comp, "MASTER_EXCERPT");
        if (!layer) throw new Error("MASTER_EXCERPT layer missing");
        var file = new File(wavPath);
        if (!file.exists) throw new Error("Missing audio " + wavPath);
        var source = layer.source;
        if (!(source instanceof FootageItem)) throw new Error("MASTER_EXCERPT is not footage");
        source.replace(file);
        source.name = "MASTER_EXCERPT";
        layer.startTime = 0;
        layer.inPoint = 0;
        layer.outPoint = comp.duration;
        if (Math.abs(source.duration - comp.duration) > 0.05) {
            throw new Error("Audio duration " + source.duration + " comp " + comp.duration);
        }
        say("relinked audio " + file.fsName + " duration " + source.duration);
    }

    function waitReady(path) {
        var started = new Date().getTime();
        var last = -1;
        while (new Date().getTime() - started < 90000) {
            var handle = new File(path);
            if (handle.exists && handle.length > 500) {
                if (handle.length === last) return handle.length;
                last = handle.length;
            }
            $.sleep(200);
        }
        var done = new File(path);
        if (done.exists && done.length > 500) return done.length;
        throw new Error("Timeout waiting for " + path);
    }

    try {
        app.beginSuppressDialogs();
        say("REFINE_START");
        loadFraming(root);
        var request = readJson(stage.fsName + "/refine_request.json");
        var projectFile = new File(request.project);
        if (!projectFile.exists) throw new Error("Missing project copy " + projectFile.fsName);
        refuseProject(projectFile.fsName);
        if (app.project && app.project.file) app.project.close(CloseOptions.DO_NOT_SAVE_CHANGES);
        app.open(projectFile);
        var opened = app.project.file ? app.project.file.fsName : "";
        say("opened " + opened);
        refuseProject(opened);

        var frames = request.frames || 750;
        var comp = findComp("SINGING_PILOT");
        if (!comp) throw new Error("SINGING_PILOT missing on the B2 copy");
        if (comp.width !== 1920 || comp.height !== 1080) throw new Error("Comp size " + comp.width + "x" + comp.height);
        if (Math.abs(comp.frameRate - 30) > 0.01) throw new Error("Comp fps " + comp.frameRate);
        var counted = Math.round(comp.duration * comp.frameRate);
        if (counted !== frames) throw new Error("Comp frames " + counted);

        var character = findLayer(comp, "CHARACTER");
        if (!character) throw new Error("CHARACTER missing");
        var body = character.source;
        var art = artFromBody(body);
        if (!art) throw new Error("Existing pilot has no art");
        var placed = assertPlacement(character);
        var beforeKeys = snapshotKeys(body, art);
        var mouth = effectSlider(art, "FACIAL_CONTROL", "MOUTH_INDEX");
        if (!mouth) throw new Error("MOUTH_INDEX missing");
        say("reopened body " + body.name + " art " + art.name + " mouth keys " + mouth.numKeys);

        var footage = countMissing();
        say("footage " + footage.total + " missing " + footage.missing);
        if (footage.missing > 0) throw new Error("Missing footage " + footage.missing);

        if (!request.mouth_keys || !request.mouth_keys.length) throw new Error("mouth_keys missing");
        setHoldKeys(mouth, request.mouth_keys);
        var keyDump = [];
        for (var k = 1; k <= mouth.numKeys; k++) {
            keyDump.push({
                frame: Math.round(mouth.keyTime(k) * 30),
                value: mouth.keyValue(k),
                hold: mouth.keyOutInterpolationType(k) === KeyframeInterpolationType.HOLD
            });
        }
        if (keyDump.length !== request.mouth_keys.length) {
            throw new Error("Key count " + keyDump.length + " expected " + request.mouth_keys.length);
        }
        for (var s = 0; s < request.mouth_keys.length; s++) {
            var frame = request.mouth_keys[s][0];
            var shown = mouth.valueAtTime(frame / 30, false);
            if (Math.round(shown) !== request.mouth_keys[s][1] || keyDump[s].frame !== frame || !keyDump[s].hold) {
                throw new Error("Key mismatch at " + frame + " shown " + shown);
            }
        }
        relinkMaster(comp, request.audio_wav);
        assertPlacement(character);
        var afterKeys = snapshotKeys(body, art);
        if (!sameKeys(beforeKeys, afterKeys)) throw new Error("A non-mouth control changed key count");
        var footageAfter = countMissing();
        say("footage after relink " + footageAfter.total + " missing " + footageAfter.missing);
        if (footageAfter.missing > 0) throw new Error("Missing footage after relink " + footageAfter.missing);

        comp.name = "SINGING_REFINED";
        var startFrame = request.frame_start || 0;
        var endFrame = request.frame_end || frames;
        var frameDir = new Folder(stage.fsName + "/frames");
        if (!frameDir.exists) frameDir.create();
        for (var n = startFrame; n < endFrame; n++) {
            var name = ("0000" + n).slice(-4);
            var framePath = frameDir.fsName + "/frame_" + name + ".png";
            var existing = new File(framePath);
            if (existing.exists && existing.length > 500 && request.skip_existing) {
                if (n % 50 === 0) say("skip " + n);
                continue;
            }
            if (existing.exists) existing.remove();
            comp.saveFrameToPng(n / 30, new File(framePath));
            waitReady(framePath);
            if (n % 25 === 0 || n === endFrame - 1) say("frame " + n);
        }
        writeJson(stage.fsName + "/render_result.json", {
            comp: comp.name,
            width: comp.width,
            height: comp.height,
            fps: comp.frameRate,
            frames: counted,
            rendered_start: startFrame,
            rendered_end: endFrame,
            placement: placed,
            untouched_keys: afterKeys,
            mouth_keys_before: beforeKeys.length,
            keys: keyDump,
            footage: footageAfter,
            expression_enabled: mouth.expressionEnabled,
            project: opened
        });
        app.project.save(projectFile);
        say("RENDER_COMPLETE " + startFrame + " " + endFrame);
        app.project.close(CloseOptions.DO_NOT_SAVE_CHANGES);
        app.endSuppressDialogs(false);
        say("REFINE_DONE");
    } catch (err) {
        try { app.endSuppressDialogs(false); } catch (ignore) {}
        say("ERROR " + err.toString() + " line " + err.line);
        try { app.project.close(CloseOptions.DO_NOT_SAVE_CHANGES); } catch (ignore2) {}
    }
})();
