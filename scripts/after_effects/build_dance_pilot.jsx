#target aftereffects
// Private BS02-C dance pilot. Opens only the staging copy of the library.
// Does not save the library, the B1 project, or the B2 project.
(function () {
    var root = new File($.fileName).parent.parent.parent.fsName;
    var stage = new Folder(root + "/output/BS02-C.staging");
    if (!stage.exists) stage.create();
    $.evalFile(new File(root + "/scripts/after_effects/library_support.jsx"));
    LIB_LOG_PATH = stage.fsName + "/ae_build.log";

    function assertPrivateCopy(file) {
        var path = file.fsName;
        var banned = ["BlueShark_AnimationLibrary.aep", "BlueShark_SingingPilot.aep", "BlueShark_SingingRefined.aep"];
        for (var i = 0; i < banned.length; i++) {
            if (path.indexOf(banned[i]) >= 0) throw new Error("Refusing protected project " + path);
        }
        if (path.indexOf("/BS02-C") < 0) throw new Error("Refusing project outside BS02-C " + path);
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

    function makeCleanComp(rig, frames) {
        var comp = app.project.items.addComp("DANCE_PILOT", 1920, 1080, 1, frames / 30, 30);
        comp.resolutionFactor = [1, 1];
        comp.frameRate = 30;
        addBackground(comp);
        var character = placeCharacter(comp, rig.body, "front");
        character.startTime = 0;
        character.inPoint = 0;
        character.outPoint = frames / 30;
        return comp;
    }

    function countNamed(comp, name) {
        var count = 0;
        for (var i = 1; i <= comp.numLayers; i++) if (comp.layer(i).name === name) count++;
        return count;
    }

    function dumpKeys(comp, layerName, channel, propName, rows) {
        var prop = effectSlider(comp, layerName, propName);
        if (!prop) return;
        for (var i = 1; i <= prop.numKeys; i++) {
            var time = prop.keyTime(i);
            rows.push({
                channel: channel,
                control: propName,
                layer: layerName,
                clip_seconds: Math.round(time * 1000000) / 1000000,
                clip_frame: Math.round(time * 30 * 10000) / 10000,
                value: prop.keyValue(i),
                interpolation: keyKind(prop, i)
            });
        }
    }

    function cachedSlider(comp, layerName, propName) {
        var prop = effectSlider(comp, layerName, propName);
        if (!prop) throw new Error("Missing " + layerName + " " + propName);
        return prop;
    }

    function writeSamples(rig, frames, path) {
        var shark = findLayer(rig.body, "SHARK_RIG");
        if (!shark) throw new Error("SHARK_RIG missing");
        var transform = shark.property("ADBE Transform Group");
        var position = transform.property("ADBE Position");
        var rotation = transform.property("ADBE Rotate Z");
        var props = [
            cachedSlider(rig.art, "FACIAL_CONTROL", "MOUTH_INDEX"),
            cachedSlider(rig.art, "FACIAL_CONTROL", "CHEERFUL_EYES"),
            cachedSlider(rig.art, "FACIAL_CONTROL", "BLINK_BOTH"),
            cachedSlider(rig.art, "FACIAL_CONTROL", "EYE_LOOK_X"),
            cachedSlider(rig.art, "FACIAL_CONTROL", "EYE_LOOK_Y"),
            cachedSlider(rig.art, "FACIAL_CONTROL", "EYE_LOOK_AMOUNT"),
            cachedSlider(rig.body, "BODY_CONTROL", "BODY_X"),
            cachedSlider(rig.body, "BODY_CONTROL", "BODY_Y"),
            cachedSlider(rig.body, "BODY_CONTROL", "BODY_ROTATION"),
            cachedSlider(rig.body, "BODY_CONTROL", "BODY_SCALE"),
            cachedSlider(rig.body, "BODY_CONTROL", "BODY_SQUASH_AMOUNT"),
            cachedSlider(rig.body, "BODY_CONTROL", "DANCE_INTENSITY"),
            cachedSlider(rig.body, "BODY_CONTROL", "DANCE_PHASE"),
            cachedSlider(rig.art, "FIN_CONTROL", "FIN_L_ANGLE"),
            cachedSlider(rig.art, "FIN_CONTROL", "FIN_L_BEND"),
            cachedSlider(rig.art, "FIN_CONTROL", "FIN_L_FLEX"),
            cachedSlider(rig.art, "FIN_CONTROL", "FIN_R_ANGLE"),
            cachedSlider(rig.art, "FIN_CONTROL", "FIN_R_BEND"),
            cachedSlider(rig.art, "FIN_CONTROL", "FIN_R_FLEX"),
            cachedSlider(rig.art, "FIN_CONTROL", "LOWER_FIN_L"),
            cachedSlider(rig.art, "FIN_CONTROL", "LOWER_FIN_R"),
            cachedSlider(rig.art, "FIN_CONTROL", "DORSAL_SWAY")
        ];
        var handle = new File(path);
        handle.encoding = "UTF-8";
        if (!handle.open("w")) throw new Error("Cannot write " + path);
        handle.writeln("frame,MOUTH_INDEX,CHEERFUL_EYES,BLINK_BOTH,EYE_LOOK_X,EYE_LOOK_Y,EYE_LOOK_AMOUNT,BODY_X,BODY_Y,BODY_ROTATION,BODY_SCALE,BODY_SQUASH_AMOUNT,DANCE_INTENSITY,DANCE_PHASE,FIN_L_ANGLE,FIN_L_BEND,FIN_L_FLEX,FIN_R_ANGLE,FIN_R_BEND,FIN_R_FLEX,LOWER_FIN_L,LOWER_FIN_R,DORSAL_SWAY,SHARK_X,SHARK_Y,SHARK_ROT");
        for (var frame = 0; frame < frames; frame++) {
            var pos = position.valueAtTime(frame / 30, false);
            var rot = rotation.valueAtTime(frame / 30, false);
            var cells = [frame];
            for (var p = 0; p < props.length; p++) cells.push(Math.round(props[p].valueAtTime(frame / 30, false) * 1000) / 1000);
            cells.push(Math.round(pos[0] * 1000) / 1000);
            cells.push(Math.round(pos[1] * 1000) / 1000);
            cells.push(Math.round(rot * 1000) / 1000);
            handle.writeln(cells.join(","));
            if (frame % 100 === 0) say("sample " + frame);
        }
        handle.close();
    }

    function expressionErrorOf(prop) {
        try { return String(prop.expressionError || ""); } catch (err) { return ""; }
    }

    try {
        app.beginSuppressDialogs();
        var oldLog = new File(LIB_LOG_PATH);
        if (oldLog.exists) oldLog.remove();
        say("DANCE_PILOT_START");
        loadFraming(root);
        var request = readJson(stage.fsName + "/pilot_request.json");
        var projectFile = new File(request.project);
        if (!projectFile.exists) throw new Error("Missing project copy " + projectFile.fsName);
        assertPrivateCopy(projectFile);
        if (app.project && app.project.file) app.project.close(CloseOptions.DO_NOT_SAVE_CHANGES);
        app.open(projectFile);
        say("opened " + app.project.file.fsName);
        assertPrivateCopy(app.project.file);
        var footage = countMissing();
        say("footage " + footage.total + " missing " + footage.missing);
        if (footage.missing > 0) throw new Error("Missing footage " + footage.missing);

        var frames = request.frames || 750;
        var comp = findComp("DANCE_PILOT");
        var rig = null;
        if (request.mode === "build" || !comp) {
            var spec = readJson(request.choreography);
            var manifest = readJson(request.catalog);
            if (spec.duration_frames !== frames) throw new Error("Duration mismatch " + spec.duration_frames);
            var built = buildFrontRig(spec, manifest.actions);
            rig = built.rig;
            if (findComp("DANCE_PILOT")) throw new Error("DANCE_PILOT already exists");
            comp = makeCleanComp(rig, frames);
            if (request.audio_wav) importAudio(comp, request.audio_wav, frames);
            var review = app.project.items.addComp("DANCE_PILOT_REVIEW", 1920, 1080, 1, frames / 30, 30);
            review.resolutionFactor = [1, 1];
            addBackground(review);
            var reviewCharacter = placeCharacter(review, rig.body, "front");
            reviewCharacter.startTime = 0;
            reviewCharacter.inPoint = 0;
            reviewCharacter.outPoint = frames / 30;
            if (spec.review_labels !== false) {
                var rows = labelRows(built.events);
                for (var labelIndex = 0; labelIndex < built.events.length; labelIndex++) {
                    var event = built.events[labelIndex];
                    var text = event.label || event.action.id;
                    addLabel(review, text, event.start_frame, event.start_frame + event.duration_frames, rows[labelIndex]);
                }
            }
            if (spec.beat_flash_frames && spec.beat_flash_frames.length) addBeatFlashFrames(review, spec.beat_flash_frames);
            if (request.audio_wav) importAudio(review, request.audio_wav, frames);
            say("built clean " + comp.name + " review " + review.name);
        } else {
            var character = findLayer(comp, "CHARACTER");
            if (!character) throw new Error("DANCE_PILOT has no CHARACTER");
            rig = {body: character.source, art: artFromBody(character.source)};
            if (!rig.art) throw new Error("Existing pilot has no art");
            say("reopened " + rig.body.name);
        }

        if (countNamed(comp, "CHARACTER") !== 1) throw new Error("Clean character count " + countNamed(comp, "CHARACTER"));
        if (comp.width !== 1920 || comp.height !== 1080) throw new Error("Clean size " + comp.width + "x" + comp.height);
        if (Math.round(comp.duration * comp.frameRate) !== frames) throw new Error("Clean frames " + Math.round(comp.duration * comp.frameRate));
        var pip = findLayer(comp, "BEAT_PIP");
        if (pip) throw new Error("Clean comp has a beat pip");

        var mouth = effectSlider(rig.art, "FACIAL_CONTROL", "MOUTH_INDEX");
        if (!mouth) throw new Error("MOUTH_INDEX missing");
        var phase = effectSlider(rig.body, "BODY_CONTROL", "DANCE_PHASE");
        if (!phase) throw new Error("DANCE_PHASE missing");
        if (phase.numKeys !== 0) throw new Error("DANCE_PHASE has keys");
        if (Math.abs(phase.value) > 0.0001) throw new Error("DANCE_PHASE " + phase.value);
        var mouthValues = {};
        for (var sampleIndex = 0; sampleIndex < frames; sampleIndex += 1) {
            var shown = mouth.valueAtTime(sampleIndex / 30, false);
            if (Math.abs(shown) > 0.001) throw new Error("Mouth not rest at " + sampleIndex + " " + shown);
            mouthValues[String(Math.round(shown))] = true;
        }
        say("mouth rest confirmed");

        if (request.mode === "build") {
            var rows = [];
            var bodyProps = ["BODY_X", "BODY_Y", "BODY_ROTATION", "BODY_SCALE", "BODY_SQUASH_AMOUNT", "DANCE_INTENSITY", "DANCE_PHASE", "USE_BODY_OVERRIDE"];
            for (var b = 0; b < bodyProps.length; b++) dumpKeys(rig.body, "BODY_CONTROL", "body", bodyProps[b], rows);
            var finProps = ["FIN_L_ANGLE", "FIN_L_BEND", "FIN_L_FLEX", "FIN_R_ANGLE", "FIN_R_BEND", "FIN_R_FLEX", "LOWER_FIN_L", "LOWER_FIN_R", "DORSAL_SWAY"];
            for (var f = 0; f < finProps.length; f++) dumpKeys(rig.art, "FIN_CONTROL", "fin", finProps[f], rows);
            var faceProps = ["MOUTH_INDEX", "CHEERFUL_EYES", "EYE_LOOK_X", "EYE_LOOK_Y", "EYE_LOOK_AMOUNT", "BLINK_BOTH", "BLINK_LEFT", "BLINK_RIGHT"];
            for (var face = 0; face < faceProps.length; face++) dumpKeys(rig.art, "FACIAL_CONTROL", "face", faceProps[face], rows);
            var routeProps = ["USE_MOUTH", "USE_GAZE", "USE_BLINK", "USE_CHEERFUL", "USE_FIN_L", "USE_FIN_R", "USE_FIN_LOWER", "USE_FIN_DORSAL"];
            for (var route = 0; route < routeProps.length; route++) dumpKeys(rig.art, "CHANNEL_ROUTING", "routing", routeProps[route], rows);
            writeJson(stage.fsName + "/channel_controls.json", {
                description: "Post-blend keys on the private dance rig. BS02-D applies body and fin channels and does not change MOUTH_INDEX.",
                framing: {scale: FRAME.frontScale, position: FRAME.frontPosition, anchor: FRAME.frontAnchor},
                keys: rows
            });
            writeSamples(rig, frames, stage.fsName + "/control_samples.csv");
            var shark = findLayer(rig.body, "SHARK_RIG");
            var transform = shark.property("ADBE Transform Group");
            writeJson(stage.fsName + "/build_result.json", {
                comp: comp.name,
                body: rig.body.name,
                art: rig.art.name,
                width: comp.width,
                height: comp.height,
                fps: comp.frameRate,
                frames: Math.round(comp.duration * comp.frameRate),
                characters: countNamed(comp, "CHARACTER"),
                footage_total: footage.total,
                footage_missing: footage.missing,
                framing_scale: FRAME.frontScale,
                framing_position: FRAME.frontPosition,
                mouth_keys: mouth.numKeys,
                mouth_value: mouth.keyValue(1),
                phase_keys: phase.numKeys,
                phase_value: phase.value,
                key_count: rows.length,
                position_expression_error: expressionErrorOf(transform.property("ADBE Position")),
                rotation_expression_error: expressionErrorOf(transform.property("ADBE Rotate Z")),
                mouth_expression_error: expressionErrorOf(mouth)
            });
            app.project.save(projectFile);
            say("BUILD_COMPLETE");
        }

        if (request.mode === "render") {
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
                rendered_end: endFrame
            });
            app.project.save(projectFile);
            say("RENDER_COMPLETE " + startFrame + " " + endFrame);
        }

        app.project.close(CloseOptions.DO_NOT_SAVE_CHANGES);
        app.endSuppressDialogs(false);
        say("PILOT_DONE");
    } catch (err) {
        try { app.endSuppressDialogs(false); } catch (ignore) {}
        say("ERROR " + err.toString() + " line " + (err.line || ""));
        try { app.project.close(CloseOptions.DO_NOT_SAVE_CHANGES); } catch (ignore2) {}
    }
})();
