#target aftereffects
// Add seven mouth layers to a copy of the Y01-A-R2 project.
// This script never opens the R2 project and never saves over it.
// The historical builder, build_yellow_front_rig.jsx, is not used here.
(function () {
    var root = new File($.fileName).parent.parent.parent.fsName;
    var jobFile = new File(root + "/output/yellow_front_job.json");
    if (!jobFile.exists) throw new Error("missing output/yellow_front_job.json");
    jobFile.encoding = "UTF-8";
    jobFile.open("r");
    var jobText = jobFile.read();
    jobFile.close();
    jobFile.remove();
    var job = eval("(" + jobText + ")");
    if (!job.log) throw new Error("job is missing log");
    var logf = new File(job.log);
    logf.encoding = "UTF-8";
    logf.lineFeed = "unix";
    function say(message) {
        logf.open("a");
        logf.writeln(new Date().toString() + " " + message);
        logf.close();
    }
    function isTemporary(path) {
        if (!path) return false;
        var text = String(path).replace(/\\/g, "/");
        var lower = text.toLowerCase();
        var roots = ["/tmp/", "/private/tmp/", "/var/tmp/", "/private/var/tmp/", "/var/folders/", "/private/var/folders/"];
        var i;
        for (i = 0; i < roots.length; i++) if (lower.indexOf(roots[i]) === 0) return true;
        var parts = text.split("/");
        for (i = 0; i < parts.length; i++) {
            var name = parts[i].toLowerCase();
            if (name === "trash" || name === ".trash" || name === "staging") return true;
            if (name.length >= 8 && name.substring(name.length - 8) === ".staging") return true;
        }
        return false;
    }
    function assertNoUnsavedWork() {
        var items = 0;
        var dirty = false;
        try { items = app.project.numItems; } catch (err0) { items = 0; }
        try { dirty = app.project.dirty === true; } catch (err1) { dirty = false; }
        if (items > 0 && dirty) {
            var name = "(untitled)";
            try { if (app.project.file) name = app.project.file.fsName; } catch (err2) {}
            throw new Error("Refusing to discard unsaved AE changes in " + name);
        }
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
    function exprError(prop) {
        try { return String(prop.expressionError); } catch (err) { return "unreadable"; }
    }
    function assertHealthy(prop, label) {
        var err = exprError(prop);
        say("expr " + label + "=" + err);
        if (err && err !== "null" && err !== "undefined" && err !== "") throw new Error(label + " " + err);
    }
    function mouthExpression(index) {
        return 'var vis=thisComp.layer("FACIAL_CONTROL").effect("MOUTH_VISIBLE")("Slider");'
            + 'var idx=thisComp.layer("FACIAL_CONTROL").effect("MOUTH_INDEX")("Slider");'
            + 'if (vis < 50) { 0; } else { var n = Math.round(idx); if (!(n >= 0 && n <= 6)) { 0; } else { (n == ' + index + ') ? 100 : 0; } }';
    }
    function importStill(file, width, height) {
        if (!file.exists) throw new Error("missing footage " + file.fsName);
        var footage = app.project.importFile(new ImportOptions(file));
        footage.name = file.name;
        try {
            if (footage.mainSource && footage.mainSource.hasAlpha) footage.mainSource.alphaMode = AlphaMode.STRAIGHT;
        } catch (alphaErr) { say("alpha " + file.name + " " + alphaErr); }
        if (footage.width !== width || footage.height !== height) {
            throw new Error(file.name + " is " + footage.width + "x" + footage.height);
        }
        return footage;
    }
    function copyTransform(src, dst) {
        var a = src.property("ADBE Transform Group");
        var b = dst.property("ADBE Transform Group");
        b.property("ADBE Anchor Point").setValue(a.property("ADBE Anchor Point").value);
        b.property("ADBE Position").setValue(a.property("ADBE Position").value);
        b.property("ADBE Scale").setValue(a.property("ADBE Scale").value);
        b.property("ADBE Rotate Z").setValue(a.property("ADBE Rotate Z").value);
    }
    function setMouthExpression(layer, index) {
        var opacity = layer.property("ADBE Transform Group").property("ADBE Opacity");
        opacity.expression = mouthExpression(index);
        assertHealthy(opacity, layer.name);
    }
    function addMouths(comp, footageByIndex, bodyPivot) {
        var rest = findLayer(comp, "MOUTH_REST");
        if (!rest.parent || rest.parent.name !== "BODY_PIVOT") throw new Error(comp.name + " MOUTH_REST parent");
        rest.name = "MOUTH_00";
        rest.replaceSource(footageByIndex[0], false);
        setMouthExpression(rest, 0);
        if (rest.parent !== bodyPivot) rest.parent = bodyPivot;
        for (var index = 1; index <= 6; index++) {
            var dup = rest.duplicate();
            dup.name = "MOUTH_0" + index;
            dup.replaceSource(footageByIndex[index], false);
            dup.motionBlur = false;
            dup.guideLayer = false;
            dup.threeDLayer = false;
            try { dup.quality = LayerQuality.BEST; } catch (qErr) {}
            copyTransform(rest, dup);
            if (dup.parent !== bodyPivot) dup.parent = bodyPivot;
            setMouthExpression(dup, index);
            say("added " + comp.name + " " + dup.name + " parent=" + dup.parent.name);
        }
        say("mouths on " + comp.name);
    }
    function extendComp(comp, seconds) {
        comp.duration = seconds;
        for (var i = 1; i <= comp.numLayers; i++) {
            var layer = comp.layer(i);
            layer.outPoint = seconds;
        }
    }
    function sliderProp(comp, control, name) {
        var effect = findLayer(comp, control).property("ADBE Effect Parade").property(name);
        if (!effect) throw new Error("missing slider " + control + " " + name);
        return effect.property(1);
    }
    function resetSlider(comp, control, name, value) {
        var prop = sliderProp(comp, control, name);
        while (prop.numKeys > 0) prop.removeKey(1);
        prop.setValue(value);
        return prop;
    }
    function holdKeys(prop, frames, fps) {
        while (prop.numKeys) prop.removeKey(1);
        for (var i = 0; i < frames.length; i++) {
            prop.setValueAtTime(frames[i][0] / fps, frames[i][1]);
            prop.setInterpolationTypeAtKey(i + 1, KeyframeInterpolationType.HOLD, KeyframeInterpolationType.HOLD);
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
            prop.setTemporalEaseAtKey(count, [ease], [ease]);
        }
    }
    function applyDemoKeys(comp, keys, fps) {
        var defaults = {
            BODY_X: 0, BODY_Y: 0, BODY_ROTATION: 0, BODY_SCALE: 100, BODY_SQUASH_AMOUNT: 0,
            FIN_L_ANGLE: 0, FIN_R_ANGLE: 0, DORSAL_SWAY: 0,
            MOUTH_INDEX: 0, MOUTH_VISIBLE: 100,
            EYE_LOOK_X: 0, EYE_LOOK_Y: 0, EYE_LOOK_AMOUNT: 0,
            BLINK_BOTH: 0, BLINK_LEFT: 0, BLINK_RIGHT: 0
        };
        var controls = ["BODY_CONTROL", "FIN_CONTROL", "FACIAL_CONTROL"];
        var c, name;
        for (c = 0; c < controls.length; c++) {
            var layer = findLayer(comp, controls[c]);
            var parade = layer.property("ADBE Effect Parade");
            for (var e = 1; e <= parade.numProperties; e++) {
                name = parade.property(e).name;
                if (defaults.hasOwnProperty(name)) resetSlider(comp, controls[c], name, defaults[name]);
            }
        }
        for (var k = 0; k < keys.length; k++) {
            var spec = keys[k];
            var prop = sliderProp(comp, spec.layer, spec.slider);
            if (spec.interpolation === "hold") holdKeys(prop, spec.keys, fps);
            else easeKeys(prop, spec.keys, fps);
            say("keys " + spec.layer + " " + spec.slider + " " + prop.numKeys);
        }
    }
    function addCueLabel(comp, splitFrame, fps) {
        var layer = comp.layers.addText("Y01-B1");
        layer.name = "CUE_LABEL";
        layer.guideLayer = false;
        layer.moveToBeginning();
        var document = layer.property("ADBE Text Properties").property("ADBE Text Document");
        var value = document.value;
        value.fontSize = 36;
        value.fillColor = [0.08, 0.10, 0.14];
        try { value.font = "ArialMT"; } catch (fontErr) { say("font " + fontErr); }
        try { value.justification = ParagraphJustification.LEFT_JUSTIFY; } catch (justErr) {}
        document.setValue(value);
        layer.property("ADBE Transform Group").property("ADBE Position").setValue([56, 78]);
        var split = splitFrame / fps;
        document.expression = 'var rig=comp("YB_DEMO_RIG");'
            + 'var idx=rig.layer("FACIAL_CONTROL").effect("MOUTH_INDEX")("Slider");'
            + 'var vis=rig.layer("FACIAL_CONTROL").effect("MOUTH_VISIBLE")("Slider");'
            + 'var names=["0 REST SMILE","1 WIDE OPEN","2 ROUNDED O","3 NARROW SLIT","4 CLOSED CONSONANT","5 MEDIUM SMILE","6 TALL A"];'
            + 'var n=Math.round(idx);'
            + 'var shown=(vis<50)?"MOUTH OFF":((n<0||n>6)?("INVALID "+idx):names[n]);'
            + 'var phase=(time<' + split + ')?"DIAGNOSTIC":"RHYTHM";'
            + '"Y01-B1  "+phase+"  |  synthetic cues, not lip-sync, not a verse\\r"+shown;';
        assertHealthy(document, "CUE_LABEL");
        layer.outPoint = comp.duration;
        say("label added");
    }
    function waitForFile(file) {
        var path = file.fsName;
        var last = -1;
        var stable = 0;
        var current;
        for (var i = 0; i < 300; i++) {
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
    function ensureFolder(folder) {
        if (!folder || folder.exists) return;
        var parent = folder.parent;
        if (parent && parent.fsName !== folder.fsName) ensureFolder(parent);
        if (!folder.create()) throw new Error("could not create " + folder.fsName);
    }
    function renderOne(request, outDir) {
        var comp = findComp(request.comp);
        var undo = [];
        try {
            var sliders = request.sliders || [];
            var i;
            for (i = 0; i < sliders.length; i++) {
                var prop = sliderProp(findComp(sliders[i].comp), sliders[i].control, sliders[i].name);
                undo.push({prop: prop, value: prop.value});
                prop.setValue(sliders[i].value);
            }
            // outDir is the project folder. request.file is relative to that folder.
            var file = new File(outDir + "/" + request.file);
            ensureFolder(file.parent);
            comp.saveFrameToPng((request.frame || 0) / comp.frameRate, file);
            waitForFile(file);
            say("STILL " + request.file + " bytes " + file.length);
        } finally {
            for (var u = 0; u < undo.length; u++) undo[u].prop.setValue(undo[u].value);
        }
    }
    function inventory() {
        var missing = 0;
        var count = 0;
        for (var i = 1; i <= app.project.numItems; i++) {
            var item = app.project.item(i);
            if (!(item instanceof FootageItem) || !item.file) continue;
            count++;
            var exists = item.file.exists ? 1 : 0;
            var miss = item.footageMissing ? 1 : 0;
            if (miss || !exists) missing++;
            say("FOOTAGE name=" + item.name + " missing=" + miss + " exists=" + exists + " path=" + item.file.fsName);
            if (isTemporary(item.file.fsName)) throw new Error("temporary footage " + item.file.fsName);
        }
        say("FOOTAGE_COUNT missing=" + missing + " items=" + count);
        if (missing) throw new Error("missing footage " + missing);
    }
    try {
        app.beginSuppressDialogs();
        say("START ae=" + app.version);
        if (job.action !== "build_mouths") throw new Error("unexpected action " + job.action);
        if (isTemporary(job.footage_dir)) throw new Error("temporary footage " + job.footage_dir);
        var outputLower = String(job.output_project).toLowerCase();
        if (outputLower.indexOf("/tmp/") >= 0 || outputLower.indexOf("/private/tmp/") >= 0 || outputLower.indexOf("/var/folders/") >= 0 || outputLower.indexOf("/trash/") >= 0) {
            throw new Error("temporary output " + job.output_project);
        }
        var r2 = new File(job.r2_project);
        var output = new File(job.output_project);
        var input = new File(job.input_project);
        if (!input.exists) throw new Error("missing input " + input.fsName);
        if (output.fsName === r2.fsName || input.fsName === r2.fsName) throw new Error("refusing to open or save the R2 project");
        assertNoUnsavedWork();
        try { app.project.close(CloseOptions.DO_NOT_SAVE_CHANGES); } catch (closeErr) { say("close " + closeErr); }
        app.open(input);
        say("OPENED " + input.fsName);
        var dir = String(job.footage_dir);
        if (dir.charAt(dir.length - 1) !== "/") dir += "/";
        var replaced = 0;
        var i;
        for (i = 1; i <= app.project.numItems; i++) {
            var item = app.project.item(i);
            if (!(item instanceof FootageItem) || !item.file) continue;
            var replacement = new File(dir + item.file.name);
            if (!replacement.exists) throw new Error("missing replacement " + replacement.fsName);
            item.replace(replacement);
            replaced++;
        }
        say("RELINKED " + replaced);
        var master = findComp("YB_ART_MASTER");
        var width = master.width;
        var height = master.height;
        var mouthRestItem = null;
        for (i = 1; i <= app.project.numItems; i++) {
            item = app.project.item(i);
            if (item instanceof FootageItem && item.file && item.file.name === "mouth_rest.png") mouthRestItem = item;
        }
        if (!mouthRestItem) throw new Error("mouth_rest footage was not relinked");
        var mouth00 = new File(dir + "mouth_00.png");
        mouthRestItem.replace(mouth00);
        mouthRestItem.name = "mouth_00.png";
        try {
            if (mouthRestItem.mainSource && mouthRestItem.mainSource.hasAlpha) mouthRestItem.mainSource.alphaMode = AlphaMode.STRAIGHT;
        } catch (restAlphaErr) { say("alpha mouth_00 " + restAlphaErr); }
        say("REST footage " + mouthRestItem.file.fsName);
        var footageByIndex = {};
        footageByIndex[0] = mouthRestItem;
        for (var m = 1; m <= 6; m++) {
            footageByIndex[m] = importStill(new File(dir + "mouth_0" + m + ".png"), width, height);
        }
        var bodyPivot = findLayer(master, "BODY_PIVOT");
        addMouths(master, footageByIndex, bodyPivot);
        var demoRig = findComp("YB_DEMO_RIG");
        addMouths(demoRig, footageByIndex, findLayer(demoRig, "BODY_PIVOT"));
        var seconds = job.duration_frames / job.fps;
        extendComp(master, seconds);
        extendComp(demoRig, seconds);
        var demo = findComp("YB_FRONT_DEMO");
        extendComp(demo, seconds);
        applyDemoKeys(demoRig, job.demo_keys, job.fps);
        addCueLabel(demo, job.diagnostic_end_frame, job.fps);
        try {
            var marker = new MarkerValue("Y01-B1 seven mouths. Gaze and blink remain placeholders. Demo cues are synthetic and are not lip-sync.");
            master.markerProperty.setValueAtTime(0, marker);
        } catch (markerErr) { say("marker " + markerErr); }
        inventory();
        if (output.parent && !output.parent.exists) output.parent.create();
        app.project.save(output);
        say("SAVED " + output.fsName);
        var stills = job.stills || [];
        for (var s = 0; s < stills.length; s++) renderOne(stills[s], output.parent.fsName);
        app.project.save(output);
        say("COMPLETE");
        app.project.close(CloseOptions.DO_NOT_SAVE_CHANGES);
    } catch (err) {
        var lineNo = "";
        try { lineNo = String(err.line); } catch (lineErr) { lineNo = "?"; }
        say("ERROR " + err.toString() + " line " + lineNo);
        if (String(err).indexOf("unsaved AE") === -1) {
            try { app.project.close(CloseOptions.DO_NOT_SAVE_CHANGES); } catch (closeFail) {}
        }
    } finally {
        try { app.endSuppressDialogs(false); } catch (endErr) {}
    }
})();
