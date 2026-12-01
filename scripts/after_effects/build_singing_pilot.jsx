#target aftereffects
// Private BS02-B1 singing pilot. Opens a copy of the library project.
// Does not save the library AEP and does not modify original artwork.
// Request: output/BS02-B1.staging/pilot_request.json
(function () {
    var root = new File($.fileName).parent.parent.parent.fsName;
    var stage = new Folder(root + "/output/BS02-B1.staging");
    if (!stage.exists) stage.create();
    $.evalFile(new File(root + "/scripts/after_effects/library_support.jsx"));
    LIB_LOG_PATH = stage.fsName + "/ae_build.log";

    function disableSlider(prop) {
        try { prop.expressionEnabled = false; } catch (err) {}
        try { prop.expression = ""; } catch (err2) {}
        while (prop.numKeys) prop.removeKey(1);
    }

    function forceValue(comp, layerName, effectName, value) {
        var prop = effectSlider(comp, layerName, effectName);
        if (!prop) {
            say("missing slider " + layerName + " " + effectName);
            return null;
        }
        disableSlider(prop);
        prop.setValue(value);
        return prop;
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

    function freezeRig(rig) {
        var bodyNames = ["BODY_X", "BODY_Y", "BODY_ROTATION", "BODY_SQUASH_AMOUNT", "DANCE_INTENSITY", "DANCE_PHASE", "USE_BODY_OVERRIDE"];
        for (var i = 0; i < bodyNames.length; i++) forceValue(rig.body, "BODY_CONTROL", bodyNames[i], 0);
        forceValue(rig.body, "BODY_CONTROL", "BODY_SCALE", 100);
        forceValue(rig.body, "BODY_CONTROL", "BODY_SCALE_OVERRIDE", 100);
        var finNames = ["FIN_L_ANGLE", "FIN_L_BEND", "FIN_L_FLEX", "FIN_R_ANGLE", "FIN_R_BEND", "FIN_R_FLEX", "LOWER_FIN_L", "LOWER_FIN_R", "DORSAL_SWAY"];
        for (var f = 0; f < finNames.length; f++) forceValue(rig.art, "FIN_CONTROL", finNames[f], 0);
        var faceStill = ["EYE_LOOK_X", "EYE_LOOK_Y", "EYE_LOOK_AMOUNT", "BLINK_BOTH", "BLINK_LEFT", "BLINK_RIGHT", "CHEERFUL_EYES"];
        for (var g = 0; g < faceStill.length; g++) forceValue(rig.art, "FACIAL_CONTROL", faceStill[g], 0);
        var routing = findLayer(rig.art, "CHANNEL_ROUTING");
        if (routing) {
            var switches = ["USE_MOUTH", "USE_GAZE", "USE_BLINK", "USE_CHEERFUL", "USE_FIN_L", "USE_FIN_R", "USE_FIN_LOWER", "USE_FIN_DORSAL"];
            for (var s = 0; s < switches.length; s++) forceValue(rig.art, "CHANNEL_ROUTING", switches[s], 0);
        }
        var mouth = effectSlider(rig.art, "FACIAL_CONTROL", "MOUTH_INDEX");
        if (!mouth) throw new Error("FACIAL_CONTROL MOUTH_INDEX missing");
        disableSlider(mouth);
        mouth.setValue(0);
        var artLayers = [];
        for (var layerIndex = 1; layerIndex <= rig.art.numLayers; layerIndex++) artLayers.push(rig.art.layer(layerIndex).name);
        say("art layers " + artLayers.join(" | "));
        return mouth;
    }

    function makePilotComp(rig, frames) {
        var comp = app.project.items.addComp("SINGING_PILOT", 1920, 1080, 1, frames / 30, 30);
        comp.resolutionFactor = [1, 1];
        comp.frameRate = 30;
        addBackground(comp);
        var character = placeCharacter(comp, rig.body, "front");
        character.startTime = 0;
        character.inPoint = 0;
        character.outPoint = frames / 30;
        return comp;
    }

    function importAudio(comp, wavPath, frames) {
        var file = new File(wavPath);
        if (!file.exists) throw new Error("Missing audio " + wavPath);
        var options = new ImportOptions(file);
        var footage = app.project.importFile(options);
        footage.name = "MASTER_EXCERPT";
        var layer = comp.layers.add(footage);
        layer.name = "MASTER_EXCERPT";
        layer.startTime = 0;
        layer.inPoint = 0;
        layer.outPoint = frames / 30;
        say("audio layer " + layer.name + " duration " + footage.duration);
        return layer;
    }

    try {
        app.beginSuppressDialogs();
        say("PILOT_START");
        loadFraming(root);
        var request = readJson(stage.fsName + "/pilot_request.json");
        var projectFile = new File(request.project);
        if (!projectFile.exists) throw new Error("Missing project copy " + projectFile.fsName);
        if (app.project && app.project.file) app.project.close(CloseOptions.DO_NOT_SAVE_CHANGES);
        app.open(projectFile);
        say("opened " + app.project.file.fsName);
        var footage = countMissing();
        say("footage " + footage.total + " missing " + footage.missing);
        if (footage.missing > 0) throw new Error("Missing footage " + footage.missing);

        var frames = request.frames || 750;
        var rig;
        var mouth;
        var comp = findComp("SINGING_PILOT");
        if (request.mode === "contact" || !comp) {
            var master = requireComp("FULL_CHARACTER");
            var inst = instanceActionByComp(master, "BS02B1_");
            rig = {body: inst.comp, art: artFromBody(inst.comp)};
            if (!rig.art) throw new Error("Private instance has no art");
            var id;
            for (id in inst.map) if (inst.map.hasOwnProperty(id)) extendComp(inst.map[id], frames);
            extendComp(rig.body, frames);
            extendComp(rig.art, frames);
            rig.body.duration = frames / 30;
            rig.art.duration = frames / 30;
            mouth = freezeRig(rig);
            comp = makePilotComp(rig, frames);
            say("built " + comp.name + " body " + rig.body.name + " art " + rig.art.name);
        } else {
            rig = {body: null, art: null};
            var character = findLayer(comp, "CHARACTER");
            if (!character) throw new Error("SINGING_PILOT has no CHARACTER");
            rig.body = character.source;
            rig.art = artFromBody(rig.body);
            if (!rig.art) throw new Error("Existing pilot has no art");
            mouth = effectSlider(rig.art, "FACIAL_CONTROL", "MOUTH_INDEX");
            if (!mouth) throw new Error("MOUTH_INDEX missing on existing pilot");
            say("reopened pilot body " + rig.body.name);
        }

        if (request.mode === "contact") {
            var stillDir = new Folder(stage.fsName + "/mouth_stills");
            if (!stillDir.exists) stillDir.create();
            var checks = [];
            for (var index = 0; index <= 6; index++) {
                disableSlider(mouth);
                mouth.setValue(index);
                var shown = mouth.valueAtTime(0, false);
                var path = stillDir.fsName + "/mouth_" + index + ".png";
                saveStill(comp, 0, path);
                checks.push({mouth_index: index, value: shown, file: path});
                say("contact " + index + " value " + shown);
            }
            disableSlider(mouth);
            mouth.setValue(0);
            writeJson(stage.fsName + "/contact_result.json", {
                comp: comp.name,
                body: rig.body.name,
                art: rig.art.name,
                width: comp.width,
                height: comp.height,
                fps: comp.frameRate,
                frames: Math.round(comp.duration * comp.frameRate),
                checks: checks
            });
            app.project.save(projectFile);
            say("CONTACT_COMPLETE");
        }

        if (request.mode === "render") {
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
            var samples = [];
            for (var s = 0; s < request.mouth_keys.length; s++) {
                var frame = request.mouth_keys[s][0];
                samples.push({
                    frame: frame,
                    expected: request.mouth_keys[s][1],
                    shown: mouth.valueAtTime(frame / 30, false)
                });
            }
            if (request.audio_wav && !findLayer(comp, "MASTER_EXCERPT")) importAudio(comp, request.audio_wav, frames);
            var startFrame = request.frame_start || 0;
            var endFrame = request.frame_end || frames;
            var frameDir = new Folder(stage.fsName + "/frames");
            if (!frameDir.exists) frameDir.create();
            function waitReady(path) {
                var started = new Date().getTime();
                var last = -1;
                while (new Date().getTime() - started < 30000) {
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
                frames: frames,
                rendered_start: startFrame,
                rendered_end: endFrame,
                keys: keyDump,
                samples: samples,
                expression_enabled: mouth.expressionEnabled
            });
            app.project.save(projectFile);
            say("RENDER_COMPLETE " + startFrame + " " + endFrame);
        }

        app.project.close(CloseOptions.DO_NOT_SAVE_CHANGES);
        app.endSuppressDialogs(false);
        say("PILOT_DONE");
    } catch (err) {
        try { app.endSuppressDialogs(false); } catch (ignore) {}
        say("ERROR " + err.toString() + " line " + err.line);
        try { app.project.close(CloseOptions.DO_NOT_SAVE_CHANGES); } catch (ignore2) {}
    }
})();
