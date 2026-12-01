#target aftereffects
// BS02-D-R1. Writes body, fin, gaze, and cheerful keys on a private copy of the
// combined pilot. Mouth holds and blink keys are checked and never cleared.
(function () {
    var root = new File($.fileName).parent.parent.parent.fsName;
    var stage = new Folder(root + "/output/BS02-D-R1.staging");
    if (!stage.exists) stage.create();
    $.evalFile(new File(root + "/scripts/after_effects/library_support.jsx"));
    LIB_LOG_PATH = stage.fsName + "/ae_energetic.log";

    var PROTECTED = [
        "BlueShark_AnimationLibrary.aep",
        "BlueShark_SingingPilot.aep",
        "BlueShark_SingingRefined.aep",
        "BlueShark_DancePilot.aep",
        "BlueShark_CombinedPilot.aep"
    ];
    var FROZEN = [
        ["art", "FACIAL_CONTROL", "MOUTH_INDEX"],
        ["art", "FACIAL_CONTROL", "BLINK_BOTH"],
        ["art", "FACIAL_CONTROL", "BLINK_LEFT"],
        ["art", "FACIAL_CONTROL", "BLINK_RIGHT"],
        ["art", "CHANNEL_ROUTING", "USE_MOUTH"],
        ["art", "CHANNEL_ROUTING", "USE_GAZE"],
        ["art", "CHANNEL_ROUTING", "USE_BLINK"],
        ["art", "CHANNEL_ROUTING", "USE_CHEERFUL"],
        ["art", "CHANNEL_ROUTING", "USE_FIN_L"],
        ["art", "CHANNEL_ROUTING", "USE_FIN_R"],
        ["art", "CHANNEL_ROUTING", "USE_FIN_LOWER"],
        ["art", "CHANNEL_ROUTING", "USE_FIN_DORSAL"],
        ["body", "BODY_CONTROL", "DANCE_PHASE"],
        ["body", "BODY_CONTROL", "USE_BODY_OVERRIDE"]
    ];

    function isProtected(file) {
        var name = file.name;
        var path = file.fsName;
        for (var i = 0; i < PROTECTED.length; i++) {
            if (name === PROTECTED[i] || path.indexOf("/" + PROTECTED[i]) >= 0) return true;
        }
        return false;
    }

    function assertWritable(file) {
        if (isProtected(file)) throw new Error("Refusing protected project " + file.fsName);
        var path = file.fsName;
        if (path.indexOf("/BS02-D-R1/") < 0 && path.indexOf("/BS02-D-R1.staging/") < 0) {
            throw new Error("Refusing project outside BS02-D-R1 " + path);
        }
        if (file.name !== "BlueShark_EnergeticPilot.aep") throw new Error("Refusing unexpected project name " + file.name);
    }

    function closeQuiet() {
        if (!app.project) return;
        var file = null;
        var dirty = false;
        try { file = app.project.file; } catch (err) {}
        try { dirty = app.project.dirty === true; } catch (err2) {}
        // Never discard an unrelated unsaved project. Our own pilot is saved
        // before this runs on the apply path, and render mode does not save.
        if (dirty && !(file && file.name === "BlueShark_EnergeticPilot.aep")) {
            throw new Error("Refusing to close a dirty project " + (file ? file.fsName : "unsaved"));
        }
        app.project.close(CloseOptions.DO_NOT_SAVE_CHANGES);
    }

    function openProject(file) {
        closeQuiet();
        app.open(file);
        if (!app.project || !app.project.file) throw new Error("Project did not open " + file.fsName);
        say("opened " + app.project.file.fsName);
        if (app.project.file.name !== file.name) throw new Error("Opened " + app.project.file.name);
    }

    function rigFromComp(comp) {
        var character = findLayer(comp, "CHARACTER");
        if (!character) throw new Error(comp.name + " has no CHARACTER");
        var body = character.source;
        var art = artFromBody(body);
        if (!body || !art) throw new Error(comp.name + " has no art rig");
        return {comp: comp, character: character, body: body, art: art};
    }

    function slider(rig, where, layerName, control) {
        var comp = where === "art" ? rig.art : rig.body;
        var prop = effectSlider(comp, layerName, control);
        if (!prop) throw new Error("Missing " + layerName + " " + control);
        return prop;
    }

    function expressionOf(prop) {
        var text = "";
        var enabled = false;
        try { text = prop.expression || ""; } catch (err) {}
        try { enabled = prop.expressionEnabled === true; } catch (err2) {}
        return {expression: text, enabled: enabled};
    }

    function keySnap(prop) {
        var rows = [];
        for (var i = 1; i <= prop.numKeys; i++) {
            rows.push({time: prop.keyTime(i), value: prop.keyValue(i)});
        }
        return rows;
    }

    function sameSnap(before, after) {
        if (before.length !== after.length) return false;
        for (var i = 0; i < before.length; i++) {
            if (Math.abs(before[i].time - after[i].time) > 0.0001) return false;
            if (Math.abs(before[i].value - after[i].value) > 0.0001) return false;
        }
        return true;
    }

    function snapshot(rig) {
        var rows = [];
        for (var i = 0; i < FROZEN.length; i++) {
            var spec = FROZEN[i];
            var prop = slider(rig, spec[0], spec[1], spec[2]);
            rows.push({control: spec[2], prop: prop, keys: keySnap(prop), expression: expressionOf(prop).expression});
        }
        return rows;
    }

    function assertFrozen(rows) {
        for (var i = 0; i < rows.length; i++) {
            if (!sameSnap(rows[i].keys, keySnap(rows[i].prop))) throw new Error("Frozen keys changed " + rows[i].control);
            if (expressionOf(rows[i].prop).expression !== rows[i].expression) throw new Error("Frozen expression changed " + rows[i].control);
        }
    }

    function expectedMouth(keys, frame) {
        var value = keys[0][1];
        for (var i = 0; i < keys.length; i++) {
            if (keys[i][0] <= frame) value = keys[i][1];
            else break;
        }
        return value;
    }

    function assertMouth(prop, keys, frames) {
        var mismatches = 0;
        var worst = 0;
        for (var frame = 0; frame < frames; frame++) {
            var expected = expectedMouth(keys, frame);
            var shown = prop.valueAtTime(frame / 30, false);
            var delta = Math.abs(shown - expected);
            if (delta > worst) worst = delta;
            if (delta > 0.001 || Math.round(shown) !== expected) mismatches++;
        }
        if (mismatches) throw new Error("Mouth mismatches " + mismatches + " worst " + worst);
        for (var k = 1; k <= prop.numKeys; k++) {
            if (prop.keyOutInterpolationType(k) !== KeyframeInterpolationType.HOLD) throw new Error("Mouth key not hold");
        }
        return {mismatches: mismatches, worst: worst, keys: prop.numKeys};
    }

    function clearKeys(prop) {
        while (prop.numKeys > 0) prop.removeKey(1);
    }

    function writeChannel(rig, channel) {
        var name = channel.control;
        for (var i = 0; i < FROZEN.length; i++) if (FROZEN[i][2] === name) throw new Error("Refusing write " + name);
        var prop = slider(rig, channel.where, channel.layer, name);
        var expr = expressionOf(prop);
        // Routing expressions pass the keyed slider through while USE_* is off.
        // They are the authoring value. Any other expression would hide the keys.
        if (expr.enabled && expr.expression && expr.expression.indexOf("BS01_ROUTE") < 0) {
            throw new Error("Slider expression blocks " + name);
        }
        clearKeys(prop);
        var kind = channel.interpolation || "ease";
        var keys = channel.keys;
        for (var k = 0; k < keys.length; k++) putKey(prop, keys[k][0] / 30, keys[k][1], kind);
        return prop.numKeys;
    }

    function ensurePilot(frames) {
        var comp = findComp("ENERGETIC_PILOT");
        if (!comp) {
            comp = findComp("COMBINED_PILOT");
            if (!comp) throw new Error("ENERGETIC_PILOT missing");
            comp.name = "ENERGETIC_PILOT";
            say("renamed comp ENERGETIC_PILOT");
        }
        if (comp.width !== 1920 || comp.height !== 1080) throw new Error("Size " + comp.width + "x" + comp.height);
        if (Math.abs(comp.frameRate - 30) > 0.001) throw new Error("fps " + comp.frameRate);
        if (Math.round(comp.duration * comp.frameRate) !== frames) throw new Error("frames " + Math.round(comp.duration * comp.frameRate));
        var characters = 0;
        for (var i = 1; i <= comp.numLayers; i++) if (comp.layer(i).name === "CHARACTER") characters++;
        if (characters !== 1) throw new Error("character count " + characters);
        return comp;
    }

    function countMissing() {
        var missing = 0;
        var total = 0;
        var samples = [];
        for (var i = 1; i <= app.project.numItems; i++) {
            var item = app.project.item(i);
            if (!(item instanceof FootageItem)) continue;
            total++;
            var path = "";
            var width = 0;
            var height = 0;
            try { path = item.file ? item.file.fsName : ""; } catch (err) {}
            try { width = item.width; height = item.height; } catch (err2) {}
            if (item.footageMissing) {
                missing++;
                say("MISSING " + item.name + " " + path);
            }
            if (samples.length < 200) {
                samples.push({name: item.name, width: width, height: height, missing: item.footageMissing === true});
            }
        }
        return {missing: missing, total: total, samples: samples};
    }

    function relinkNamedAudio(explicitPath) {
        if (!explicitPath) return 0;
        var file = new File(explicitPath);
        if (!file.exists) throw new Error("Audio relink missing " + file.fsName);
        var replaced = 0;
        for (var i = 1; i <= app.project.numItems; i++) {
            var item = app.project.item(i);
            if (!(item instanceof FootageItem)) continue;
            var name = item.name || "";
            var fileName = "";
            try { fileName = item.file ? item.file.name : ""; } catch (err) {}
            if (name !== "MASTER_EXCERPT" && fileName !== "master_excerpt.wav") continue;
            item.replace(file);
            replaced++;
        }
        return replaced;
    }

    function round6(value) {
        return Math.round(value * 1000000) / 1000000;
    }

    function writeSamples(rig, comp, frames, path) {
        var specs = [
            ["art", "FACIAL_CONTROL", "MOUTH_INDEX"],
            ["art", "FACIAL_CONTROL", "CHEERFUL_EYES"],
            ["art", "FACIAL_CONTROL", "BLINK_BOTH"],
            ["art", "FACIAL_CONTROL", "BLINK_LEFT"],
            ["art", "FACIAL_CONTROL", "BLINK_RIGHT"],
            ["art", "FACIAL_CONTROL", "EYE_LOOK_X"],
            ["art", "FACIAL_CONTROL", "EYE_LOOK_Y"],
            ["art", "FACIAL_CONTROL", "EYE_LOOK_AMOUNT"],
            ["art", "FIN_CONTROL", "FIN_L_ANGLE"],
            ["art", "FIN_CONTROL", "FIN_L_BEND"],
            ["art", "FIN_CONTROL", "FIN_L_FLEX"],
            ["art", "FIN_CONTROL", "FIN_R_ANGLE"],
            ["art", "FIN_CONTROL", "FIN_R_BEND"],
            ["art", "FIN_CONTROL", "FIN_R_FLEX"],
            ["art", "FIN_CONTROL", "LOWER_FIN_L"],
            ["art", "FIN_CONTROL", "LOWER_FIN_R"],
            ["art", "FIN_CONTROL", "DORSAL_SWAY"],
            ["art", "CHANNEL_ROUTING", "USE_MOUTH"],
            ["body", "BODY_CONTROL", "BODY_X"],
            ["body", "BODY_CONTROL", "BODY_Y"],
            ["body", "BODY_CONTROL", "BODY_ROTATION"],
            ["body", "BODY_CONTROL", "BODY_SCALE"],
            ["body", "BODY_CONTROL", "BODY_SQUASH_AMOUNT"],
            ["body", "BODY_CONTROL", "DANCE_INTENSITY"],
            ["body", "BODY_CONTROL", "DANCE_PHASE"],
            ["body", "BODY_CONTROL", "USE_BODY_OVERRIDE"]
        ];
        var props = [];
        for (var s = 0; s < specs.length; s++) props.push(slider(rig, specs[s][0], specs[s][1], specs[s][2]));
        var shark = findLayer(rig.body, "SHARK_RIG");
        var sharkTransform = shark.property("ADBE Transform Group");
        var character = findLayer(comp, "CHARACTER");
        var charTransform = character.property("ADBE Transform Group");
        var handle = new File(path);
        handle.encoding = "UTF-8";
        if (!handle.open("w")) throw new Error("Cannot write " + path);
        var header = ["frame"];
        for (var h = 0; h < specs.length; h++) header.push(specs[h][2]);
        header.push("SHARK_X", "SHARK_Y", "SHARK_ROT", "SHARK_SX", "SHARK_SY", "SHARK_AX", "SHARK_AY");
        header.push("CHAR_X", "CHAR_Y", "CHAR_ROT", "CHAR_SX", "CHAR_SY", "CHAR_AX", "CHAR_AY");
        handle.writeln(header.join(","));
        for (var frame = 0; frame < frames; frame++) {
            var time = frame / 30;
            var cells = [String(frame)];
            for (var c = 0; c < props.length; c++) cells.push(String(round6(props[c].valueAtTime(time, false))));
            var pos = sharkTransform.property("ADBE Position").valueAtTime(time, false);
            var scale = sharkTransform.property("ADBE Scale").valueAtTime(time, false);
            var anchor = sharkTransform.property("ADBE Anchor Point").valueAtTime(time, false);
            var cpos = charTransform.property("ADBE Position").valueAtTime(time, false);
            var cscale = charTransform.property("ADBE Scale").valueAtTime(time, false);
            var canchor = charTransform.property("ADBE Anchor Point").valueAtTime(time, false);
            cells.push(String(round6(pos[0])), String(round6(pos[1])), String(round6(sharkTransform.property("ADBE Rotate Z").valueAtTime(time, false))));
            cells.push(String(round6(scale[0])), String(round6(scale[1])), String(round6(anchor[0])), String(round6(anchor[1])));
            cells.push(String(round6(cpos[0])), String(round6(cpos[1])), String(round6(charTransform.property("ADBE Rotate Z").valueAtTime(time, false))));
            cells.push(String(round6(cscale[0])), String(round6(cscale[1])), String(round6(canchor[0])), String(round6(canchor[1])));
            handle.writeln(cells.join(","));
        }
        handle.close();
    }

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

    try {
        app.beginSuppressDialogs();
        var request = readJson(stage.fsName + "/ae_request.json");
        if (request.clear_channels) throw new Error("clear_channels is refused");
        if (request.rest_mouth) throw new Error("rest_mouth is refused");
        var frames = request.frames || 750;
        var projectFile = new File(request.project);
        if (!projectFile.exists) throw new Error("Missing project " + projectFile.fsName);
        say("ENERGETIC_START " + request.mode);
        assertWritable(projectFile);
        openProject(projectFile);
        assertWritable(app.project.file);
        if (request.audio_relink) {
            var replaced = relinkNamedAudio(request.audio_relink);
            if (replaced) say("audio relink " + replaced);
        }
        var footage = countMissing();
        say("footage " + footage.total + " missing " + footage.missing);
        if (footage.missing > 0) throw new Error("Missing footage " + footage.missing);
        var comp = ensurePilot(frames);
        var rig = rigFromComp(comp);
        var mouth = slider(rig, "art", "FACIAL_CONTROL", "MOUTH_INDEX");
        if (!request.mouth_keys || !request.mouth_keys.length) throw new Error("mouth_keys missing");

        if (request.mode === "apply") {
            var frozen = snapshot(rig);
            var channels = request.channels || [];
            if (!channels.length) throw new Error("channels missing");
            var written = [];
            for (var c = 0; c < channels.length; c++) {
                written.push(channels[c].control + ":" + writeChannel(rig, channels[c]));
            }
            say("wrote " + written.join(","));
            assertFrozen(frozen);
            var mouthReport = assertMouth(mouth, request.mouth_keys, frames);
            var phase = slider(rig, "body", "BODY_CONTROL", "DANCE_PHASE");
            if (phase.numKeys !== 0 || Math.abs(phase.value) > 0.0001) throw new Error("DANCE_PHASE changed");
            var useMouth = slider(rig, "art", "CHANNEL_ROUTING", "USE_MOUTH");
            if (Math.abs(useMouth.valueAtTime(0, false)) > 0.0001) throw new Error("USE_MOUTH on");
            app.project.save(projectFile);
            say("saved " + projectFile.fsName);
            closeQuiet();
            openProject(projectFile);
            assertWritable(app.project.file);
            comp = ensurePilot(frames);
            rig = rigFromComp(comp);
            mouth = slider(rig, "art", "FACIAL_CONTROL", "MOUTH_INDEX");
            mouthReport = assertMouth(mouth, request.mouth_keys, frames);
            writeSamples(rig, comp, frames, stage.fsName + "/control_samples.csv");
            writeJson(stage.fsName + "/apply_result.json", {
                comp: comp.name,
                body: rig.body.name,
                art: rig.art.name,
                mouth_keys: mouthReport.keys,
                mouth_mismatches: mouthReport.mismatches,
                footage_missing: footage.missing,
                footage_total: footage.total,
                footage_samples: footage.samples,
                written: written
            });
            closeQuiet();
            say("APPLY_COMPLETE");
        } else if (request.mode === "render") {
            var beforeKeys = mouth.numKeys;
            assertMouth(mouth, request.mouth_keys, frames);
            var startFrame = request.frame_start || 0;
            var endFrame = request.frame_end || frames;
            var frameDir = new Folder(request.frame_dir || (stage.fsName + "/frames"));
            if (!frameDir.exists) frameDir.create();
            var only = request.frame_list || null;
            function renderOne(n) {
                var name = ("0000" + n).slice(-4);
                var framePath = frameDir.fsName + "/frame_" + name + ".png";
                var existing = new File(framePath);
                if (existing.exists && existing.length > 500 && request.skip_existing) return;
                if (existing.exists) existing.remove();
                comp.saveFrameToPng(n / 30, new File(framePath));
                waitReady(framePath);
            }
            if (only && only.length) {
                for (var listIndex = 0; listIndex < only.length; listIndex++) {
                    renderOne(only[listIndex]);
                    if (listIndex % 20 === 0) say("frame " + only[listIndex]);
                }
            } else {
                for (var n = startFrame; n < endFrame; n++) {
                    renderOne(n);
                    if (n % 25 === 0 || n === endFrame - 1) say("frame " + n);
                }
            }
            if (mouth.numKeys !== beforeKeys) throw new Error("Render changed mouth keys");
            writeJson(stage.fsName + "/render_result.json", {
                comp: comp.name,
                frames: frames,
                rendered_start: startFrame,
                rendered_end: endFrame,
                frame_dir: frameDir.fsName,
                mouth_keys: mouth.numKeys,
                footage_missing: footage.missing,
                footage_total: footage.total,
                footage_samples: footage.samples
            });
            closeQuiet();
            say("RENDER_COMPLETE " + startFrame + " " + endFrame);
        } else if (request.mode === "sample") {
            assertMouth(mouth, request.mouth_keys, frames);
            writeSamples(rig, comp, frames, stage.fsName + "/control_samples.csv");
            closeQuiet();
            say("SAMPLE_COMPLETE");
        } else {
            throw new Error("Unknown mode " + request.mode);
        }
        app.endSuppressDialogs(false);
        say("ENERGETIC_DONE");
    } catch (err) {
        try { app.endSuppressDialogs(false); } catch (ignore) {}
        say("ERROR " + err.toString() + " line " + (err.line || ""));
        try { closeQuiet(); } catch (ignoreClose) {}
    }
})();
