#target aftereffects
// Add gaze and blink layers to a copy of the Y01-B1-R1 mouth project.
// This script does not open the mouth project itself and does not save over it.
// Blink uses a source-space mask. It does not use Linear Wipe.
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
        if (dst.parent !== src.parent) dst.parent = src.parent;
        var a = src.property("ADBE Transform Group");
        var b = dst.property("ADBE Transform Group");
        b.property("ADBE Anchor Point").setValue(a.property("ADBE Anchor Point").value);
        b.property("ADBE Position").setValue(a.property("ADBE Position").value);
        b.property("ADBE Scale").setValue(a.property("ADBE Scale").value);
        b.property("ADBE Rotate Z").setValue(a.property("ADBE Rotate Z").value);
    }
    function gazeExpression(maxX, maxUp, maxDown) {
        // ExtendScript reports a 2D position as length 3. The expression engine
        // rejects a third component, so the result stays two-dimensional.
        var result = "[base[0]+dx,base[1]+dy]";
        return 'var x=clamp(thisComp.layer("FACIAL_CONTROL").effect("EYE_LOOK_X")("Slider"),-1,1);'
            + 'var y=clamp(thisComp.layer("FACIAL_CONTROL").effect("EYE_LOOK_Y")("Slider"),-1,1);'
            + 'var amount=clamp(thisComp.layer("FACIAL_CONTROL").effect("EYE_LOOK_AMOUNT")("Slider"),0,100)/100;'
            + 'var dx=Math.round(x*amount*' + maxX + ');'
            + 'var yLimit=(y<0)?' + maxUp + ':' + maxDown + ';'
            + 'var dy=Math.round(y*amount*yLimit);'
            + 'var base=thisComp.layer("BODY").transform.position;'
            + result + ';';
    }
    function lidOpacityExpression(side) {
        return 'var both=clamp(thisComp.layer("FACIAL_CONTROL").effect("BLINK_BOTH")("Slider"),0,100);'
            + 'var side=clamp(thisComp.layer("FACIAL_CONTROL").effect("' + side + '")("Slider"),0,100);'
            + '(Math.max(both,side)<=0)?0:100;';
    }
    function lidMaskExpression(box, side, width) {
        return 'var both=clamp(thisComp.layer("FACIAL_CONTROL").effect("BLINK_BOTH")("Slider"),0,100);'
            + 'var side=clamp(thisComp.layer("FACIAL_CONTROL").effect("' + side + '")("Slider"),0,100);'
            + 'var blink=Math.max(both,side);'
            + 'var cutoff=' + box[1] + '+' + box[3] + '*blink/100;'
            + 'createPath([[0,0],[' + width + ',0],[' + width + ',cutoff],[0,cutoff]],[],[],true);';
    }
    function applyLid(layer, box, side, width, label) {
        var opacity = layer.property("ADBE Transform Group").property("ADBE Opacity");
        opacity.expression = lidOpacityExpression(side);
        assertHealthy(opacity, label + " opacity");
        var parade = layer.property("ADBE Mask Parade");
        var mask = parade.addProperty("ADBE Mask Atom");
        mask.name = "BLINK_WIPE";
        try { mask.maskMode = MaskMode.ADD; } catch (modeErr) { say("mask mode " + modeErr); }
        try { mask.inverted = false; } catch (invertErr) { say("mask invert " + invertErr); }
        var feather = mask.property("ADBE Mask Feather");
        if (feather) feather.setValue([0, 0]);
        var shape = mask.property("ADBE Mask Shape");
        shape.expression = lidMaskExpression(box, side, width);
        assertHealthy(shape, label + " mask");
    }
    function addEyes(comp, irisItem, leftItem, rightItem) {
        var existing = null;
        for (var i = 1; i <= comp.numLayers; i++) {
            if (comp.layer(i).name === "IRIS") existing = comp.layer(i);
        }
        if (existing) throw new Error(comp.name + " already has IRIS");
        var body = findLayer(comp, "BODY");
        var limits = job.limits;
        var iris = body.duplicate();
        iris.name = "IRIS";
        iris.replaceSource(irisItem, false);
        iris.motionBlur = false;
        iris.guideLayer = false;
        iris.threeDLayer = false;
        try { iris.quality = LayerQuality.BEST; } catch (qErr) {}
        copyTransform(body, iris);
        var pos = iris.property("ADBE Transform Group").property("ADBE Position");
        pos.expression = gazeExpression(limits.max_x, limits.max_up, limits.max_down);
        assertHealthy(pos, comp.name + " IRIS");
        say("iris " + comp.name + " posLen=" + pos.value.length + " parent=" + iris.parent.name);

        var lidR = iris.duplicate();
        lidR.name = "EYELID_RIGHT";
        lidR.replaceSource(rightItem, false);
        lidR.motionBlur = false;
        lidR.guideLayer = false;
        lidR.threeDLayer = false;
        lidR.property("ADBE Transform Group").property("ADBE Position").expression = "";
        copyTransform(body, lidR);
        applyLid(lidR, job.boxes.right, "BLINK_RIGHT", job.canvas[0], comp.name + " EYELID_RIGHT");

        var lidL = lidR.duplicate();
        lidL.name = "EYELID_LEFT";
        lidL.replaceSource(leftItem, false);
        lidL.motionBlur = false;
        lidL.guideLayer = false;
        lidL.threeDLayer = false;
        lidL.property("ADBE Transform Group").property("ADBE Position").expression = "";
        var copiedMasks = lidL.property("ADBE Mask Parade");
        while (copiedMasks.numProperties > 0) copiedMasks.property(1).remove();
        copyTransform(body, lidL);
        applyLid(lidL, job.boxes.left, "BLINK_LEFT", job.canvas[0], comp.name + " EYELID_LEFT");
        say("eyes stacked " + comp.name);
    }
    function setDuration(comp, seconds) {
        comp.duration = seconds;
        for (var i = 1; i <= comp.numLayers; i++) comp.layer(i).outPoint = seconds;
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
    function rewriteLabel(comp, gazeEnd, blinkEnd) {
        var layer = findLayer(comp, "CUE_LABEL");
        var document = layer.property("ADBE Text Properties").property("ADBE Text Document");
        document.expression = 'var rig=comp("YB_EYE_DEMO_RIG");'
            + 'var face=rig.layer("FACIAL_CONTROL");'
            + 'var x=face.effect("EYE_LOOK_X")("Slider");'
            + 'var y=face.effect("EYE_LOOK_Y")("Slider");'
            + 'var amt=face.effect("EYE_LOOK_AMOUNT")("Slider");'
            + 'var both=face.effect("BLINK_BOTH")("Slider");'
            + 'var left=face.effect("BLINK_LEFT")("Slider");'
            + 'var right=face.effect("BLINK_RIGHT")("Slider");'
            + 'var idx=face.effect("MOUTH_INDEX")("Slider");'
            + 'var vis=face.effect("MOUTH_VISIBLE")("Slider");'
            + 'var phase=(time<' + gazeEnd + ')?"GAZE":((time<' + blinkEnd + ')?"BLINK":"COMBINED");'
            + 'var mouth=(vis<50)?"MOUTH OFF":("MOUTH "+Math.round(idx));'
            + '"Y01-B2  "+phase+"  |  synthetic cues, not lip-sync\\r"'
            + '+"look "+Math.round(x*100)/100+" "+Math.round(y*100)/100+"  blink L "+Math.round(Math.max(both,left))+" R "+Math.round(Math.max(both,right))+"  "+mouth;';
        assertHealthy(document, "EYE_CUE");
        say("eye label added");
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
        if (job.action !== "build_eyes") throw new Error("unexpected action " + job.action);
        if (isTemporary(job.footage_dir)) throw new Error("temporary footage " + job.footage_dir);
        if (isTemporary(job.output_project)) throw new Error("temporary output " + job.output_project);
        var output = new File(job.output_project);
        var input = new File(job.input_project);
        if (!input.exists) throw new Error("missing input " + input.fsName);
        if (input.fsName === output.fsName) throw new Error("input and output AEP paths must differ");
        var protectedPaths = job.protected_outputs || [];
        var p;
        for (p = 0; p < protectedPaths.length; p++) {
            var protectedFile = new File(protectedPaths[p]);
            if (output.fsName === protectedFile.fsName || input.fsName === protectedFile.fsName) {
                throw new Error("refusing to open or save a protected project");
            }
        }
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
        if (width !== job.canvas[0] || height !== job.canvas[1]) {
            throw new Error("canvas " + width + "x" + height);
        }
        var irisItem = importStill(new File(dir + "iris.png"), width, height);
        var leftItem = importStill(new File(dir + "eyelid_left.png"), width, height);
        var rightItem = importStill(new File(dir + "eyelid_right.png"), width, height);
        addEyes(master, irisItem, leftItem, rightItem);
        var demoRig = findComp("YB_DEMO_RIG");
        addEyes(demoRig, irisItem, leftItem, rightItem);
        var eyeRig = demoRig.duplicate();
        eyeRig.name = "YB_EYE_DEMO_RIG";
        var seconds = job.duration_frames / job.fps;
        setDuration(eyeRig, seconds);
        applyDemoKeys(eyeRig, job.demo_keys, job.fps);
        var eyeDemo = findComp("YB_FRONT_DEMO").duplicate();
        eyeDemo.name = "YB_EYE_DEMO";
        setDuration(eyeDemo, seconds);
        var rigLayer = findLayer(eyeDemo, "YB_DEMO_RIG");
        rigLayer.replaceSource(eyeRig, false);
        rigLayer.name = "YB_EYE_DEMO_RIG";
        rewriteLabel(eyeDemo, job.gaze_end_frame / job.fps, job.blink_end_frame / job.fps);
        try {
            var marker = new MarkerValue("Y01-B2 gaze and blink are live. Demo cues are synthetic. They are not lip-sync and they are not a verse.");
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
