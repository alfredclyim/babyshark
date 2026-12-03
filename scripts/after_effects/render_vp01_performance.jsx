#target aftereffects
// VP01 singing plate. Opens a copy of the Yellow rig, writes a new project,
// and does not save the approved project. Gaze keys come from the request.
// Blink sliders are reset to 0 before those keys are applied.
(function () {
    var root = new File($.fileName).parent.parent.parent.fsName;
    var requestPath = root + "/output/VP01/ae_request.json";
    var pointer = new File(root + "/output/vp01_active_request.txt");
    if (pointer.exists) {
        pointer.encoding = "UTF-8";
        pointer.open("r");
        var pointed = pointer.readln();
        pointer.close();
        if (pointed && pointed.length > 0) requestPath = pointed;
    }
    var requestFile = new File(requestPath);
    if (!requestFile.exists) throw new Error("missing output/VP01/ae_request.json");
    requestFile.encoding = "UTF-8";
    requestFile.open("r");
    var spec = eval("(" + requestFile.read() + ")");
    requestFile.close();

    var logPath = String(spec.log || "");
    if (logPath.indexOf("/") !== 0) logPath = root + "/" + logPath;
    var logf = new File(logPath);
    logf.encoding = "UTF-8";
    logf.lineFeed = "unix";
    if (logf.parent && !logf.parent.exists) logf.parent.create();

    function say(message) {
        logf.open("a");
        logf.writeln(message);
        logf.close();
    }
    function pad4(value) {
        var text = String(value);
        while (text.length < 4) text = "0" + text;
        return text;
    }
    function canonical(path) {
        var file = new File(path);
        return file.fsName;
    }
    function forbidden(path) {
        var text = String(path).replace(/\\/g, "/").toLowerCase();
        if (text.indexOf("y01-b2") >= 0) return true;
        if (text.indexOf("/tmp/") >= 0 || text.indexOf("/private/tmp/") >= 0) return true;
        if (text.indexOf("/var/folders/") >= 0 || text.indexOf("/trash/") >= 0) return true;
        return false;
    }
    function findComp(name) {
        for (var i = 1; i <= app.project.numItems; i++) {
            var item = app.project.item(i);
            if (item instanceof CompItem && item.name === name) return item;
        }
        throw new Error("missing comp " + name);
    }
    function findLayer(comp, name) {
        for (var i = 1; i <= comp.numLayers; i++) {
            if (comp.layer(i).name === name) return comp.layer(i);
        }
        throw new Error("missing layer " + name + " in " + comp.name);
    }
    function sliderProp(comp, control, name) {
        var effect = findLayer(comp, control).property("ADBE Effect Parade").property(name);
        if (!effect) throw new Error("missing slider " + control + " " + name);
        return effect.property(1);
    }
    function resetSlider(comp, control, name, value) {
        var prop = sliderProp(comp, control, name);
        try { prop.expressionEnabled = false; } catch (err) {}
        try { prop.expression = ""; } catch (err2) {}
        while (prop.numKeys > 0) prop.removeKey(1);
        prop.setValue(value);
        return prop;
    }
    function holdKeys(prop, frames, fps) {
        while (prop.numKeys) prop.removeKey(1);
        var count = 0;
        var last = -1;
        for (var i = 0; i < frames.length; i++) {
            if (frames[i][0] === last) continue;
            last = frames[i][0];
            prop.setValueAtTime(frames[i][0] / fps, frames[i][1]);
            count++;
            prop.setInterpolationTypeAtKey(count, KeyframeInterpolationType.HOLD, KeyframeInterpolationType.HOLD);
        }
    }
    function easeKeys(prop, frames, fps) {
        while (prop.numKeys) prop.removeKey(1);
        var count = 0;
        var last = -1;
        for (var i = 0; i < frames.length; i++) {
            if (frames[i][0] === last) continue;
            last = frames[i][0];
            prop.setValueAtTime(frames[i][0] / fps, frames[i][1]);
            count++;
            var ease = new KeyframeEase(0, 75);
            try { prop.setTemporalEaseAtKey(count, [ease], [ease]); } catch (easeErr) { say("ease " + easeErr); }
        }
    }
    function extendComp(comp, seconds) {
        comp.duration = seconds;
        for (var i = 1; i <= comp.numLayers; i++) comp.layer(i).outPoint = seconds;
    }
    function assertCleanSession() {
        var items = 0;
        var dirty = false;
        var name = "";
        try { items = app.project.numItems; } catch (err0) { items = 0; }
        try { dirty = app.project.dirty === true; } catch (err1) { dirty = false; }
        try { if (app.project.file) name = app.project.file.fsName; } catch (err2) {}
        if (name && String(name).toLowerCase().indexOf("y01-b2") >= 0) {
            throw new Error("Y01-B2 project is open. Refusing to touch After Effects.");
        }
        if (items > 0 && dirty) throw new Error("Refusing to discard unsaved AE changes in " + (name || "(untitled)"));
    }
    function inventory() {
        var missing = 0;
        var total = 0;
        for (var i = 1; i <= app.project.numItems; i++) {
            var item = app.project.item(i);
            if (!(item instanceof FootageItem)) continue;
            total++;
            var path = "";
            try { path = item.file ? item.file.fsName : ""; } catch (err) {}
            if (item.footageMissing) {
                missing++;
                say("MISSING " + item.name + " " + path);
            } else if (path) {
                say("FOOTAGE " + item.name + " " + path);
                if (forbidden(path)) throw new Error("temporary footage " + path);
            }
        }
        say("FOOTAGE_COUNT " + total + " missing " + missing);
        if (missing > 0) throw new Error("missing footage " + missing);
        return missing;
    }
    function waitForFile(file) {
        var path = file.fsName;
        var last = -1;
        var stable = 0;
        var current;
        for (var i = 0; i < 400; i++) {
            current = new File(path);
            if (current.exists && current.length > 0 && current.length === last) {
                stable++;
                if (stable >= 2) return;
            } else {
                stable = 0;
                if (current.exists) last = current.length;
            }
            $.sleep(100);
        }
        current = new File(path);
        throw new Error("render missing " + path + " exists=" + current.exists + " length=" + current.length);
    }
    function renderSpan(comp, dir, start, end) {
        var folder = new Folder(dir);
        if (!folder.exists) folder.create();
        for (var frame = start; frame < end; frame++) {
            var file = new File(folder.fsName + "/frame_" + pad4(frame) + ".png");
            if (file.exists) file.remove();
            comp.saveFrameToPng(frame / comp.frameRate, file);
            waitForFile(file);
            if ((frame - start) % 15 === 0) say("FRAME " + frame + " bytes " + file.length);
        }
        say("RENDER_RANGE " + start + " " + end);
    }
    function applyKeys(rig, keys, fps) {
        for (var i = 0; i < keys.length; i++) {
            var item = keys[i];
            var prop = sliderProp(rig, item.layer, item.slider);
            try { prop.expressionEnabled = false; } catch (err) {}
            try { prop.expression = ""; } catch (err2) {}
            if (item.interpolation === "hold") holdKeys(prop, item.keys, fps);
            else easeKeys(prop, item.keys, fps);
            say("KEYS " + item.layer + " " + item.slider + " " + prop.numKeys);
        }
    }

    try {
        app.beginSuppressDialogs();
        say("START action=" + spec.action);
        assertCleanSession();
        var outputPath = canonical(spec.output_project);
        var inputPath = canonical(spec.input_project);
        if (outputPath === inputPath) throw new Error("refusing to overwrite the input project");
        if (forbidden(outputPath)) throw new Error("refusing temporary output " + outputPath);
        var blocked = spec.protected_projects || [];
        var b;
        for (b = 0; b < blocked.length; b++) {
            if (outputPath === canonical(blocked[b])) throw new Error("refusing to overwrite protected project " + blocked[b]);
        }
        try { app.project.close(CloseOptions.DO_NOT_SAVE_CHANGES); } catch (closeErr) { say("close " + closeErr); }

        if (spec.action === "build") {
            var input = new File(inputPath);
            if (!input.exists) throw new Error("missing input " + input.fsName);
            app.open(input);
            say("OPENED " + input.fsName);
            inventory();
            var master = findComp("YB_ART_MASTER");
            var rig = master.duplicate();
            rig.name = "YB_VP01_RIG";
            var fps = spec.fps;
            var frames = spec.frames;
            var seconds = frames / fps;
            rig.frameRate = fps;
            extendComp(rig, seconds);
            var face = ["MOUTH_INDEX", "MOUTH_VISIBLE", "EYE_LOOK_X", "EYE_LOOK_Y", "EYE_LOOK_AMOUNT", "BLINK_BOTH", "BLINK_LEFT", "BLINK_RIGHT"];
            var faceDefault = [0, 100, 0, 0, 0, 0, 0, 0];
            for (var f = 0; f < face.length; f++) resetSlider(rig, "FACIAL_CONTROL", face[f], faceDefault[f]);
            var fins = ["FIN_L_ANGLE", "FIN_R_ANGLE", "DORSAL_SWAY"];
            for (var n = 0; n < fins.length; n++) resetSlider(rig, "FIN_CONTROL", fins[n], 0);
            var body = ["BODY_X", "BODY_Y", "BODY_ROTATION", "BODY_SQUASH_AMOUNT"];
            for (var k = 0; k < body.length; k++) resetSlider(rig, "BODY_CONTROL", body[k], 0);
            resetSlider(rig, "BODY_CONTROL", "BODY_SCALE", 100);
            say("EYE_CONTROLS " + (spec.eye_controls || "unspecified"));
            applyKeys(rig, spec.keys, fps);
            var plate = app.project.items.addComp("YB_VP01_PLATE", spec.width, spec.height, 1, seconds, fps);
            plate.frameRate = fps;
            plate.resolutionFactor = [1, 1];
            plate.duration = seconds;
            var layer = plate.layers.add(rig);
            layer.name = "CHARACTER";
            layer.startTime = 0;
            layer.inPoint = 0;
            layer.outPoint = seconds;
            layer.motionBlur = false;
            try { layer.quality = LayerQuality.BEST; } catch (qErr) {}
            var form = layer.property("ADBE Transform Group");
            form.property("ADBE Anchor Point").setValue(spec.anchor);
            form.property("ADBE Position").setValue(spec.position);
            form.property("ADBE Scale").setValue([100, 100]);
            var output = new File(outputPath);
            if (output.parent && !output.parent.exists) output.parent.create();
            app.project.save(output);
            say("SAVED " + output.fsName);
            inventory();
            app.project.close(CloseOptions.DO_NOT_SAVE_CHANGES);
            say("CLOSED " + output.fsName);
        } else if (spec.action === "saveframes" || spec.action === "inventory") {
            var project = new File(outputPath);
            if (!project.exists) throw new Error("missing performance project " + project.fsName);
            app.open(project);
            say("OPENED " + project.fsName);
            inventory();
            if (spec.action === "saveframes") {
                var comp = findComp("YB_VP01_PLATE");
                var ranges = spec.render_ranges;
                if (!ranges || !ranges.length) ranges = [[spec.render_start, spec.render_end]];
                for (var r = 0; r < ranges.length; r++) {
                    renderSpan(comp, spec.frames_dir, ranges[r][0], ranges[r][1]);
                }
            }
            app.project.close(CloseOptions.DO_NOT_SAVE_CHANGES);
            say("CLOSED " + project.fsName);
        } else {
            throw new Error("unknown action " + spec.action);
        }
        say("COMPLETE");
    } catch (err) {
        var lineNo = "";
        try { lineNo = String(err.line); } catch (lineErr) { lineNo = "?"; }
        say("ERROR " + err.toString() + " line " + lineNo);
        var message = String(err);
        if (message.indexOf("Y01-B2") === -1 && message.indexOf("unsaved AE") === -1) {
            try { app.project.close(CloseOptions.DO_NOT_SAVE_CHANGES); } catch (closeFail) {}
        }
    } finally {
        try { app.endSuppressDialogs(false); } catch (endErr) {}
    }
})();
