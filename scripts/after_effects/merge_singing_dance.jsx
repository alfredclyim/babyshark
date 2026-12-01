#target aftereffects
// BS02-D merge. Writes B1 mouth holds onto a private copy of the C dance project.
// Read-only modes may open the B1 or C project and always close without saving.
// Merge and render refuse the library, B1, B2, and C project filenames.
(function () {
    var root = new File($.fileName).parent.parent.parent.fsName;
    var stage = new Folder(root + "/output/BS02-D.staging");
    if (!stage.exists) stage.create();
    $.evalFile(new File(root + "/scripts/after_effects/library_support.jsx"));
    LIB_LOG_PATH = stage.fsName + "/ae_merge.log";

    var PROTECTED = [
        "BlueShark_AnimationLibrary.aep",
        "BlueShark_SingingPilot.aep",
        "BlueShark_SingingRefined.aep",
        "BlueShark_DancePilot.aep"
    ];

    function isProtected(file) {
        var name = file.name;
        var path = file.fsName;
        for (var i = 0; i < PROTECTED.length; i++) {
            if (name === PROTECTED[i] || path.indexOf("/" + PROTECTED[i]) >= 0) return true;
        }
        return false;
    }

    function inStage(file) {
        var path = file.fsName;
        return path.indexOf("/BS02-D/") >= 0 || path.indexOf("/BS02-D.staging/") >= 0;
    }

    function assertWritable(file) {
        if (isProtected(file)) throw new Error("Refusing protected project " + file.fsName);
        if (!inStage(file)) throw new Error("Refusing project outside BS02-D " + file.fsName);
        if (file.name !== "BlueShark_CombinedPilot.aep") throw new Error("Refusing unexpected project name " + file.name);
    }

    function assertReadOnly(file, expectedName) {
        if (file.name !== expectedName) throw new Error("Read-only source must be " + expectedName + " not " + file.name);
    }

    function closeQuiet() {
        try {
            if (app.project) app.project.close(CloseOptions.DO_NOT_SAVE_CHANGES);
        } catch (err) {}
    }

    function openProject(file) {
        closeQuiet();
        app.open(file);
        if (!app.project || !app.project.file) throw new Error("Project did not open " + file.fsName);
        say("opened " + app.project.file.fsName);
        if (app.project.file.name !== file.name) throw new Error("Opened " + app.project.file.name + " instead of " + file.name);
    }

    function round6(value) {
        return Math.round(value * 1000000) / 1000000;
    }

    function roundValue(value) {
        if (value instanceof Array) {
            var copy = [];
            for (var i = 0; i < value.length; i++) copy.push(round6(value[i]));
            return copy;
        }
        return round6(value);
    }

    function num(value) {
        return String(round6(value));
    }

    function interpName(kind) {
        if (kind === KeyframeInterpolationType.HOLD) return "hold";
        if (kind === KeyframeInterpolationType.LINEAR) return "linear";
        if (kind === KeyframeInterpolationType.BEZIER) return "bezier";
        return "other";
    }

    function expressionOf(prop) {
        var text = "";
        var enabled = false;
        try { text = prop.expression || ""; } catch (err) {}
        try { enabled = prop.expressionEnabled === true; } catch (err2) {}
        return {expression: text, enabled: enabled};
    }

    function easeOf(prop, index, inbound) {
        try {
            var eases = inbound ? prop.keyInTemporalEase(index) : prop.keyOutTemporalEase(index);
            if (!eases || !eases.length) return null;
            return {speed: round6(eases[0].speed), influence: round6(eases[0].influence)};
        } catch (err) {
            return null;
        }
    }

    function flagOf(prop, index, which) {
        try {
            if (which === "continuous") return prop.keyTemporalContinuous(index) === true;
            return prop.keyTemporalAutoBezier(index) === true;
        } catch (err) {
            return null;
        }
    }

    function keyRecord(prop, index) {
        var inbound = easeOf(prop, index, true);
        var outbound = easeOf(prop, index, false);
        return {
            time: round6(prop.keyTime(index)),
            value: roundValue(prop.keyValue(index)),
            inInterp: interpName(prop.keyInInterpolationType(index)),
            outInterp: interpName(prop.keyOutInterpolationType(index)),
            inSpeed: inbound ? inbound.speed : null,
            inInfluence: inbound ? inbound.influence : null,
            outSpeed: outbound ? outbound.speed : null,
            outInfluence: outbound ? outbound.influence : null,
            continuous: flagOf(prop, index, "continuous"),
            autoBezier: flagOf(prop, index, "auto")
        };
    }

    function dumpProp(compKind, comp, layerName, propName) {
        var prop = effectSlider(comp, layerName, propName);
        if (!prop) throw new Error("Missing " + compKind + " " + layerName + " " + propName);
        var keys = [];
        for (var i = 1; i <= prop.numKeys; i++) keys.push(keyRecord(prop, i));
        var expr = expressionOf(prop);
        return {
            comp: compKind,
            layer: layerName,
            control: propName,
            expression: expr.expression,
            expressionEnabled: expr.enabled,
            keys: keys,
            prop: prop
        };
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
            try { path = item.file ? item.file.fsName : ""; } catch (err) {}
            if (item.footageMissing) {
                missing++;
                say("MISSING " + item.name + " " + path);
            } else if (samples.length < 3 && path) {
                samples.push(path);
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
            var exists = false;
            try {
                fileName = item.file ? item.file.name : "";
                exists = item.file && item.file.exists;
            } catch (err) {}
            if (name !== "MASTER_EXCERPT" && fileName !== "master_excerpt.wav") continue;
            if (!item.footageMissing && exists) continue;
            item.replace(file);
            replaced++;
        }
        return replaced;
    }

    function relinkMissing() {
        var replaced = 0;
        for (var i = 1; i <= app.project.numItems; i++) {
            var item = app.project.item(i);
            if (!(item instanceof FootageItem) || !item.footageMissing) continue;
            var path = "";
            try { path = item.file ? item.file.fsName : ""; } catch (err) {}
            if (!path) continue;
            var file = new File(path);
            if (!file.exists) continue;
            try {
                item.replace(file);
                replaced++;
            } catch (err2) {
                say("relink failed " + path);
            }
        }
        return replaced;
    }

    function audioNames(comp) {
        var names = [];
        for (var i = 1; i <= comp.numLayers; i++) {
            var has = false;
            try { has = comp.layer(i).hasAudio === true; } catch (err) {}
            if (has) names.push(comp.layer(i).name);
        }
        return names;
    }

    function timeRemapReport(comp, into) {
        for (var i = 1; i <= comp.numLayers; i++) {
            var layer = comp.layer(i);
            var enabled = false;
            var keys = 0;
            var stretch = 100;
            try { enabled = layer.timeRemapEnabled === true; } catch (err) {}
            try {
                var prop = layer.property("ADBE Time Remapping");
                if (prop) keys = prop.numKeys;
            } catch (err2) {}
            try { stretch = layer.stretch; } catch (err3) {}
            into.scanned++;
            if (enabled || keys > 0 || Math.abs(stretch - 100) > 0.001) {
                into.hits.push({
                    comp: comp.name,
                    layer: layer.name,
                    enabled: enabled,
                    keys: keys,
                    stretch: stretch
                });
            }
        }
    }

    function rigFromComp(comp) {
        var character = findLayer(comp, "CHARACTER");
        if (!character) throw new Error(comp.name + " has no CHARACTER");
        var body = character.source;
        var art = artFromBody(body);
        if (!body || !art) throw new Error(comp.name + " has no art rig");
        return {comp: comp, character: character, body: body, art: art};
    }

    function controlSpecs() {
        return [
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
            ["art", "CHANNEL_ROUTING", "MOUTH_OVERRIDE"],
            ["art", "CHANNEL_ROUTING", "USE_GAZE"],
            ["art", "CHANNEL_ROUTING", "USE_BLINK"],
            ["art", "CHANNEL_ROUTING", "USE_CHEERFUL"],
            ["art", "CHANNEL_ROUTING", "USE_FIN_L"],
            ["art", "CHANNEL_ROUTING", "USE_FIN_R"],
            ["art", "CHANNEL_ROUTING", "USE_FIN_LOWER"],
            ["art", "CHANNEL_ROUTING", "USE_FIN_DORSAL"],
            ["body", "BODY_CONTROL", "BODY_X"],
            ["body", "BODY_CONTROL", "BODY_Y"],
            ["body", "BODY_CONTROL", "BODY_ROTATION"],
            ["body", "BODY_CONTROL", "BODY_SCALE"],
            ["body", "BODY_CONTROL", "BODY_SQUASH_AMOUNT"],
            ["body", "BODY_CONTROL", "DANCE_INTENSITY"],
            ["body", "BODY_CONTROL", "DANCE_PHASE"],
            ["body", "BODY_CONTROL", "USE_BODY_OVERRIDE"]
        ];
    }

    function loadControls(rig) {
        var specs = controlSpecs();
        var rows = [];
        for (var i = 0; i < specs.length; i++) {
            var spec = specs[i];
            var comp = spec[0] === "art" ? rig.art : rig.body;
            rows.push(dumpProp(spec[0], comp, spec[1], spec[2]));
        }
        return rows;
    }

    function publicControls(rows) {
        var copy = [];
        for (var i = 0; i < rows.length; i++) {
            copy.push({
                comp: rows[i].comp,
                layer: rows[i].layer,
                control: rows[i].control,
                expression: rows[i].expression,
                expressionEnabled: rows[i].expressionEnabled,
                keys: rows[i].keys
            });
        }
        return copy;
    }

    function sameDump(prop, snapshot) {
        if (prop.numKeys !== snapshot.keys.length) return "count";
        var expr = expressionOf(prop);
        if (expr.expression !== snapshot.expression) return "expression";
        if (expr.enabled !== snapshot.expressionEnabled) return "expressionEnabled";
        for (var i = 0; i < snapshot.keys.length; i++) {
            var record = keyRecord(prop, i + 1);
            var prior = snapshot.keys[i];
            if (record.time !== prior.time || record.value !== prior.value) return "key";
            if (record.inInterp !== prior.inInterp || record.outInterp !== prior.outInterp) return "interp";
            if (record.inSpeed !== prior.inSpeed || record.outSpeed !== prior.outSpeed) return "ease";
            if (record.inInfluence !== prior.inInfluence || record.outInfluence !== prior.outInfluence) return "influence";
        }
        return "";
    }

    function applyMouthHolds(prop, keys) {
        var saved = expressionOf(prop);
        while (prop.numKeys) prop.removeKey(1);
        for (var i = 0; i < keys.length; i++) {
            var frame = keys[i][0];
            var value = keys[i][1];
            if (value !== Math.round(value) || value < 0 || value > 6) throw new Error("Bad mouth key " + frame + " " + value);
            prop.setValueAtTime(frame / 30, value);
            prop.setInterpolationTypeAtKey(prop.numKeys, KeyframeInterpolationType.HOLD, KeyframeInterpolationType.HOLD);
        }
        var after = expressionOf(prop);
        if (after.expression !== saved.expression) prop.expression = saved.expression;
        if (expressionOf(prop).enabled !== saved.enabled) prop.expressionEnabled = saved.enabled;
        after = expressionOf(prop);
        if (after.expression !== saved.expression || after.enabled !== saved.enabled) {
            throw new Error("MOUTH_INDEX expression changed");
        }
        if (prop.numKeys !== keys.length) throw new Error("Mouth key count " + prop.numKeys);
        for (var k = 0; k < keys.length; k++) {
            var shown = prop.valueAtTime(keys[k][0] / 30, false);
            if (Math.abs(shown - keys[k][1]) > 0.001) throw new Error("Mouth value " + keys[k][0] + " showed " + shown);
            if (prop.keyOutInterpolationType(k + 1) !== KeyframeInterpolationType.HOLD) throw new Error("Mouth key not hold " + keys[k][0]);
        }
    }

    function ensureCombined(source) {
        var existing = findComp("COMBINED_PILOT");
        if (existing) return existing;
        var copy = source.duplicate();
        copy.name = "COMBINED_PILOT";
        return copy;
    }

    function assertPilotComp(comp, frames) {
        if (!comp) throw new Error("COMBINED_PILOT missing");
        if (comp.width !== 1920 || comp.height !== 1080) throw new Error("Size " + comp.width + "x" + comp.height);
        if (Math.abs(comp.frameRate - 30) > 0.001) throw new Error("fps " + comp.frameRate);
        if (Math.round(comp.duration * comp.frameRate) !== frames) throw new Error("frames " + Math.round(comp.duration * comp.frameRate));
        var characters = 0;
        for (var i = 1; i <= comp.numLayers; i++) if (comp.layer(i).name === "CHARACTER") characters++;
        if (characters !== 1) throw new Error("character count " + characters);
        var names = audioNames(comp);
        if (names.length !== 1 || names[0] !== "MASTER_EXCERPT") throw new Error("audio layers " + names.join(","));
    }

    function writeSamples(rig, comp, frames, path) {
        var controls = loadControls(rig);
        var shark = findLayer(rig.body, "SHARK_RIG");
        if (!shark) throw new Error("SHARK_RIG missing");
        var sharkTransform = shark.property("ADBE Transform Group");
        var charTransform = comp.layer("CHARACTER") ? null : null;
        var character = findLayer(comp, "CHARACTER");
        charTransform = character.property("ADBE Transform Group");
        var sharkPos = sharkTransform.property("ADBE Position");
        var sharkRot = sharkTransform.property("ADBE Rotate Z");
        var sharkScale = sharkTransform.property("ADBE Scale");
        var charPos = charTransform.property("ADBE Position");
        var charRot = charTransform.property("ADBE Rotate Z");
        var charScale = charTransform.property("ADBE Scale");
        var charAnchor = charTransform.property("ADBE Anchor Point");
        var handle = new File(path);
        handle.encoding = "UTF-8";
        if (!handle.open("w")) throw new Error("Cannot write " + path);
        var header = ["frame"];
        for (var h = 0; h < controls.length; h++) header.push(controls[h].control);
        var sharkAnchor = sharkTransform.property("ADBE Anchor Point");
        header.push("SHARK_X", "SHARK_Y", "SHARK_ROT", "SHARK_SX", "SHARK_SY", "SHARK_AX", "SHARK_AY");
        header.push("CHAR_X", "CHAR_Y", "CHAR_ROT", "CHAR_SX", "CHAR_SY", "CHAR_AX", "CHAR_AY");
        handle.writeln(header.join(","));
        for (var frame = 0; frame < frames; frame++) {
            var time = frame / 30;
            var cells = [String(frame)];
            for (var c = 0; c < controls.length; c++) cells.push(num(controls[c].prop.valueAtTime(time, false)));
            var pos = sharkPos.valueAtTime(time, false);
            var scale = sharkScale.valueAtTime(time, false);
            var cpos = charPos.valueAtTime(time, false);
            var cscale = charScale.valueAtTime(time, false);
            var canchor = charAnchor.valueAtTime(time, false);
            var sanchor = sharkAnchor.valueAtTime(time, false);
            cells.push(num(pos[0]), num(pos[1]), num(sharkRot.valueAtTime(time, false)), num(scale[0]), num(scale[1]), num(sanchor[0]), num(sanchor[1]));
            cells.push(num(cpos[0]), num(cpos[1]), num(charRot.valueAtTime(time, false)), num(cscale[0]), num(cscale[1]), num(canchor[0]), num(canchor[1]));
            handle.writeln(cells.join(","));
            if (frame % 150 === 0) say("sample " + frame);
        }
        handle.close();
        return controls;
    }

    function writeKeyFile(path, rig, comp, controls, footage) {
        var remap = {hits: [], scanned: 0};
        timeRemapReport(comp, remap);
        timeRemapReport(rig.body, remap);
        timeRemapReport(rig.art, remap);
        var shark = findLayer(rig.body, "SHARK_RIG");
        var character = findLayer(comp, "CHARACTER");
        var transforms = [];
        function addTransform(layer, compName) {
            var group = layer.property("ADBE Transform Group");
            var names = ["ADBE Position", "ADBE Anchor Point", "ADBE Scale", "ADBE Rotate Z"];
            for (var i = 0; i < names.length; i++) {
                var prop = group.property(names[i]);
                var keys = [];
                for (var k = 1; k <= prop.numKeys; k++) keys.push(keyRecord(prop, k));
                var expr = expressionOf(prop);
                transforms.push({
                    comp: compName,
                    layer: layer.name,
                    control: names[i],
                    expression: expr.expression,
                    expressionEnabled: expr.enabled,
                    keys: keys
                });
            }
        }
        addTransform(shark, "body");
        addTransform(character, "pilot");
        writeJson(path, {
            comp: comp.name,
            body: rig.body.name,
            art: rig.art.name,
            width: comp.width,
            height: comp.height,
            fps: comp.frameRate,
            frames: Math.round(comp.duration * comp.frameRate),
            audioLayers: audioNames(comp),
            footage: footage,
            timeRemap: remap,
            controls: publicControls(controls),
            transforms: transforms
        });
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
        say("MERGE_START " + request.mode);

        if (request.mode === "sample_b1" || request.mode === "sample_c") {
            var expected = request.mode === "sample_b1" ? "BlueShark_SingingPilot.aep" : "BlueShark_DancePilot.aep";
            assertReadOnly(projectFile, expected);
            openProject(projectFile);
            if (request.audio_relink) {
                var readAudio = relinkNamedAudio(request.audio_relink);
                if (readAudio) say("audio relink " + readAudio);
            }
            var readFootage = countMissing();
            say("footage " + readFootage.total + " missing " + readFootage.missing);
            if (readFootage.missing > 0) throw new Error("Missing footage " + readFootage.missing);
            var readComp = findComp(request.mode === "sample_b1" ? "SINGING_PILOT" : "DANCE_PILOT");
            if (!readComp) throw new Error("Pilot comp missing");
            var readRig = rigFromComp(readComp);
            if (request.mode === "sample_b1") {
                var mouth = effectSlider(readRig.art, "FACIAL_CONTROL", "MOUTH_INDEX");
                if (!mouth) throw new Error("B1 MOUTH_INDEX missing");
                var mouthHandle = new File(stage.fsName + "/b1_mouth_samples.csv");
                mouthHandle.encoding = "UTF-8";
                if (!mouthHandle.open("w")) throw new Error("Cannot write B1 samples");
                mouthHandle.writeln("frame,MOUTH_INDEX");
                for (var frame = 0; frame < frames; frame++) {
                    mouthHandle.writeln(frame + "," + num(mouth.valueAtTime(frame / 30, false)));
                }
                mouthHandle.close();
                var mouthKeys = [];
                for (var keyIndex = 1; keyIndex <= mouth.numKeys; keyIndex++) mouthKeys.push(keyRecord(mouth, keyIndex));
                var mouthExpr = expressionOf(mouth);
                writeJson(stage.fsName + "/b1_sample.json", {
                    comp: readComp.name,
                    body: readRig.body.name,
                    art: readRig.art.name,
                    expression: mouthExpr.expression,
                    expressionEnabled: mouthExpr.enabled,
                    keys: mouthKeys,
                    footage: readFootage
                });
            } else {
                var cControls = writeSamples(readRig, readComp, frames, stage.fsName + "/c_control_samples.csv");
                writeKeyFile(stage.fsName + "/c_keys.json", readRig, readComp, cControls, readFootage);
            }
            closeQuiet();
            say("SAMPLE_COMPLETE " + request.mode);
        } else if (request.mode === "merge") {
            assertWritable(projectFile);
            if (!request.mouth_keys || !request.mouth_keys.length) throw new Error("mouth_keys missing");
            if (request.writes && (request.writes.length !== 1 || request.writes[0] !== "MOUTH_INDEX")) {
                throw new Error("writes must be MOUTH_INDEX only");
            }
            openProject(projectFile);
            assertWritable(app.project.file);
            if (request.audio_relink) {
                var audioRelinked = relinkNamedAudio(request.audio_relink);
                if (audioRelinked) say("audio relink " + audioRelinked);
            }
            var replaced = relinkMissing();
            if (replaced) say("relinked " + replaced);
            var footage = countMissing();
            say("footage " + footage.total + " missing " + footage.missing);
            if (footage.missing > 0) throw new Error("Missing footage " + footage.missing);
            var dance = findComp("DANCE_PILOT");
            if (!dance) throw new Error("DANCE_PILOT missing on the C copy");
            var rig = rigFromComp(dance);
            var before = loadControls(rig);
            var mouthProp = null;
            for (var b = 0; b < before.length; b++) if (before[b].control === "MOUTH_INDEX") mouthProp = before[b];
            if (!mouthProp) throw new Error("MOUTH_INDEX missing");
            applyMouthHolds(mouthProp.prop, request.mouth_keys);
            for (var check = 0; check < before.length; check++) {
                if (before[check].control === "MOUTH_INDEX") continue;
                var reason = sameDump(before[check].prop, before[check]);
                if (reason) throw new Error("Non-mouth control changed " + before[check].control + " " + reason);
            }
            var combined = ensureCombined(dance);
            assertPilotComp(combined, frames);
            app.project.save(projectFile);
            say("saved " + projectFile.fsName);
            closeQuiet();
            openProject(projectFile);
            assertWritable(app.project.file);
            var savedComp = findComp("COMBINED_PILOT");
            assertPilotComp(savedComp, frames);
            var savedRig = rigFromComp(savedComp);
            var savedControls = writeSamples(savedRig, savedComp, frames, stage.fsName + "/d_control_samples.csv");
            writeKeyFile(stage.fsName + "/d_keys.json", savedRig, savedComp, savedControls, footage);
            var savedMouth = effectSlider(savedRig.art, "FACIAL_CONTROL", "MOUTH_INDEX");
            writeJson(stage.fsName + "/merge_apply.json", {
                comp: savedComp.name,
                body: savedRig.body.name,
                art: savedRig.art.name,
                mouth_keys: savedMouth.numKeys,
                expression_preserved: expressionOf(savedMouth).expression === mouthProp.expression,
                footage_missing: footage.missing,
                footage_total: footage.total
            });
            closeQuiet();
            say("MERGE_COMPLETE");
        } else if (request.mode === "render") {
            assertWritable(projectFile);
            openProject(projectFile);
            assertWritable(app.project.file);
            if (request.audio_relink) {
                var renderAudio = relinkNamedAudio(request.audio_relink);
                if (renderAudio) say("audio relink " + renderAudio);
            }
            var renderFootage = countMissing();
            if (renderFootage.missing > 0) throw new Error("Missing footage " + renderFootage.missing);
            var renderComp = findComp("COMBINED_PILOT");
            assertPilotComp(renderComp, frames);
            var renderRig = rigFromComp(renderComp);
            var renderMouth = effectSlider(renderRig.art, "FACIAL_CONTROL", "MOUTH_INDEX");
            if (!renderMouth) throw new Error("MOUTH_INDEX missing");
            var mouthCount = renderMouth.numKeys;
            if (request.mouth_keys && renderMouth.numKeys !== request.mouth_keys.length) {
                throw new Error("Saved mouth keys " + renderMouth.numKeys + " != " + request.mouth_keys.length);
            }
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
                renderComp.saveFrameToPng(n / 30, new File(framePath));
                waitReady(framePath);
                if (n % 25 === 0 || n === endFrame - 1) say("frame " + n);
            }
            if (renderMouth.numKeys !== mouthCount) throw new Error("Render changed mouth keys");
            writeJson(stage.fsName + "/render_result.json", {
                comp: renderComp.name,
                frames: frames,
                rendered_start: startFrame,
                rendered_end: endFrame,
                mouth_keys: mouthCount,
                footage_missing: renderFootage.missing
            });
            closeQuiet();
            say("RENDER_COMPLETE " + startFrame + " " + endFrame);
        } else {
            throw new Error("Unknown mode " + request.mode);
        }

        app.endSuppressDialogs(false);
        say("MERGE_DONE");
    } catch (err) {
        try { app.endSuppressDialogs(false); } catch (ignore) {}
        say("ERROR " + err.toString() + " line " + (err.line || ""));
        closeQuiet();
    }
})();
