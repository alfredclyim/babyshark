#target aftereffects
(function () {
    var root = new File($.fileName).parent.parent.parent.fsName;
    var buildPath = root + "/assets/prepared/yellow/front/rig_build.json";
    var jobFile = new File(root + "/output/yellow_front_job.json");
    var job = null;
    if (jobFile.exists) {
        jobFile.encoding = "UTF-8";
        jobFile.open("r");
        var jobText = jobFile.read();
        jobFile.close();
        var parsedJob = eval("(" + jobText + ")");
        if (parsedJob.action === "build") {
            job = parsedJob;
            if (parsedJob.build_json) buildPath = parsedJob.build_json;
            jobFile.remove();
        }
    }
    var buildFile = new File(buildPath);
    if (!buildFile.exists) throw new Error("Missing " + buildFile.fsName);
    buildFile.encoding = "UTF-8";
    buildFile.open("r");
    var spec = eval("(" + buildFile.read() + ")");
    buildFile.close();
    var out = new Folder(spec.output_dir);
    if (!out.exists) out.create();
    var logf = new File(out.fsName + "/build.log");
    logf.encoding = "UTF-8";
    logf.lineFeed = "unix";
    function say(message) {
        logf.open("a");
        logf.writeln(new Date().toString() + " " + message);
        logf.close();
    }
    function num(value) {
        var n = Number(value);
        if (isNaN(n) || n === Infinity || n === -Infinity) throw new Error("bad number " + value);
        return n;
    }
    // eval() JSON arrays are not always accepted by Property.setValue.
    function pair(values) {
        return [num(values[0]), num(values[1])];
    }
    function setVec(prop, values) {
        try { prop.dimensionsSeparated = false; } catch (sepErr) {}
        var count = 2;
        try { count = prop.value.length; } catch (lenErr) { count = 2; }
        if (count === 3) prop.setValue([num(values[0]), num(values[1]), values.length > 2 ? num(values[2]) : 0]);
        else if (count === 1) prop.setValue(num(values[0]));
        else prop.setValue(pair(values));
    }
    function pad(value) {
        var text = String(value);
        while (text.length < 4) text = "0" + text;
        return text;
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
    function waitForFile(file) {
        // File.exists and File.length are cached on the object. Poll a new
        // object so a frame that lands after the first check is still seen.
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
    function bestQuality(layer) {
        try { layer.quality = LayerQuality.BEST; } catch (qErr) { say("quality " + qErr); }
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
        throw new Error("Missing layer " + name);
    }
    function slider(group, name, value) {
        var prop = group.addProperty("ADBE Slider Control");
        prop.name = name;
        prop.property(1).setValue(value);
        return prop.property(1);
    }
    function exprError(prop) {
        try { return String(prop.expressionError); } catch (err) { return "unreadable"; }
    }
    function easeKeys(prop, frames) {
        while (prop.numKeys) prop.removeKey(1);
        var count = 0;
        var last = -1;
        for (var i = 0; i < frames.length; i++) {
            if (frames[i][0] === last) continue;
            last = frames[i][0];
            prop.setValueAtTime(frames[i][0] / spec.fps, frames[i][1]);
            count++;
            var ease = new KeyframeEase(0, 75);
            prop.setTemporalEaseAtKey(count, [ease], [ease]);
        }
    }
    function holdKeys(prop, frames) {
        while (prop.numKeys) prop.removeKey(1);
        for (var i = 0; i < frames.length; i++) {
            prop.setValueAtTime(frames[i][0] / spec.fps, frames[i][1]);
            prop.setInterpolationTypeAtKey(i + 1, KeyframeInterpolationType.HOLD, KeyframeInterpolationType.HOLD);
        }
    }
    function tripleColor(values) {
        return [num(values[0]), num(values[1]), num(values[2])];
    }
    function clampExpr(layerName, sliderName, range) {
        return 'clamp(thisComp.layer("' + layerName + '").effect("' + sliderName + '")("Slider"),' + range[0] + "," + range[1] + ")";
    }
    try {
        app.beginSuppressDialogs();
        say("START ae=" + app.version);
        if (isTemporary(spec.footage_dir)) throw new Error("refusing temporary footage " + spec.footage_dir);
        assertNoUnsavedWork();
        try { app.project.close(CloseOptions.DO_NOT_SAVE_CHANGES); } catch (closeErr) { say("close " + closeErr); }
        app.newProject();
        try { app.project.bitsPerChannel = 8; } catch (bitErr) { say("bits " + bitErr); }
        try { app.project.workingSpace = "None"; } catch (spaceErr) { say("workingSpace " + spaceErr); }
        var width = spec.canvas[0];
        var height = spec.canvas[1];
        var duration = spec.demo_frames / spec.fps;
        var master = app.project.items.addComp("YB_ART_MASTER", width, height, 1, duration, spec.fps);
        master.resolutionFactor = [1, 1];
        master.motionBlur = false;

        var controlNames = ["BODY_CONTROL", "FIN_CONTROL", "FACIAL_CONTROL"];
        for (var c = 0; c < controlNames.length; c++) {
            var control = master.layers.addNull();
            control.name = controlNames[c];
            control.guideLayer = true;
            control.label = 9;
            var parade = control.property("ADBE Effect Parade");
            var sliders = spec.sliders[controlNames[c]];
            for (var sliderName in sliders) {
                if (!sliders.hasOwnProperty(sliderName)) continue;
                slider(parade, sliderName, sliders[sliderName]["default"]);
            }
        }
        var bodyNull = master.layers.addNull();
        bodyNull.name = "BODY_PIVOT";
        bodyNull.guideLayer = true;
        bodyNull.property("ADBE Transform Group").property("ADBE Anchor Point").setValue([0, 0]);
        setVec(bodyNull.property("ADBE Transform Group").property("ADBE Position"), spec.body_pivot);
        say("body null at " + num(spec.body_pivot[0]) + "," + num(spec.body_pivot[1]));
        var finNulls = {};
        for (var f = 0; f < spec.fins.length; f++) {
            var fin = spec.fins[f];
            var finNull = master.layers.addNull();
            finNull.name = fin["null"];
            finNull.guideLayer = true;
            finNull.threeDLayer = false;
            finNull.property("ADBE Transform Group").property("ADBE Anchor Point").setValue([0, 0]);
            setVec(finNull.property("ADBE Transform Group").property("ADBE Position"), fin.pivot);
            finNulls[fin["null"]] = fin;
            say("fin null " + fin["null"]);
        }

        var imported = {};
        for (var layerIndex = spec.layers.length - 1; layerIndex >= 0; layerIndex--) {
            var record = spec.layers[layerIndex];
            say("begin " + record.name);
            var file = new File(spec.footage_dir + "/" + record.file);
            if (!file.exists) throw new Error("Missing footage " + file.fsName);
            var footage = imported[record.file];
            if (!footage) {
                footage = app.project.importFile(new ImportOptions(file));
                footage.name = record.file;
                try {
                    if (footage.mainSource && footage.mainSource.hasAlpha) footage.mainSource.alphaMode = AlphaMode.STRAIGHT;
                } catch (alphaErr) { say("alpha " + record.file + " " + alphaErr.toString()); }
                if (footage.width !== width || footage.height !== height) {
                    throw new Error(record.file + " is " + footage.width + "x" + footage.height);
                }
                imported[record.file] = footage;
                say("imported " + record.file + " " + footage.width + "x" + footage.height);
            }
            var art = master.layers.add(footage);
            art.name = record.name;
            art.motionBlur = false;
            art.guideLayer = false;
            art.threeDLayer = false;
            bestQuality(art);
            art.startTime = 0;
            art.inPoint = 0;
            art.outPoint = duration;
            var xform = art.property("ADBE Transform Group");
            var anchorProp = xform.property("ADBE Anchor Point");
            var positionProp = xform.property("ADBE Position");
            var px = num(record.pivot[0]);
            var py = num(record.pivot[1]);
            say("place " + record.name + " pivot " + px + "," + py + " anchorLen " + anchorProp.value.length + " posLen " + positionProp.value.length);
            setVec(anchorProp, [px, py]);
            say("anchor set " + record.name);
            setVec(positionProp, [px, py]);
            say("position set " + record.name);
            setVec(xform.property("ADBE Scale"), [100, 100]);
            xform.property("ADBE Rotate Z").setValue(0);
            say("layer " + record.name + " " + width + "x" + height);
        }

        for (var n = 0; n < spec.fins.length; n++) {
            findLayer(master, spec.fins[n]["null"]).parent = findLayer(master, "BODY_PIVOT");
        }
        for (var p = 0; p < spec.layers.length; p++) {
            findLayer(master, spec.layers[p].name).parent = findLayer(master, spec.layers[p].parent);
        }

        var bodyPos = 'var x=' + clampExpr("BODY_CONTROL", "BODY_X", spec.body_ranges.BODY_X) + ";"
            + 'var y=' + clampExpr("BODY_CONTROL", "BODY_Y", spec.body_ranges.BODY_Y) + ";"
            + "[(" + spec.body_pivot[0] + ")+x,(" + spec.body_pivot[1] + ")+y];";
        var bodyScale = 'var s=' + clampExpr("BODY_CONTROL", "BODY_SCALE", spec.body_ranges.BODY_SCALE) + ";"
            + 'var q=' + clampExpr("BODY_CONTROL", "BODY_SQUASH_AMOUNT", spec.body_ranges.BODY_SQUASH_AMOUNT) + ";"
            + "[s*(100+q)/100,s*(100-q)/100];";
        var bodyRot = clampExpr("BODY_CONTROL", "BODY_ROTATION", spec.body_ranges.BODY_ROTATION) + ";";
        var bodyXform = findLayer(master, "BODY_PIVOT").property("ADBE Transform Group");
        bodyXform.property("ADBE Position").expression = bodyPos;
        bodyXform.property("ADBE Scale").expression = bodyScale;
        bodyXform.property("ADBE Rotate Z").expression = bodyRot;
        say("body expr " + exprError(bodyXform.property("ADBE Position")) + " " + exprError(bodyXform.property("ADBE Scale")));
        if (exprError(bodyXform.property("ADBE Position")) !== "" && exprError(bodyXform.property("ADBE Position")) !== "null") {
            // expressionError is empty when healthy. Some builds return "undefined".
        }
        for (var e = 0; e < spec.fins.length; e++) {
            var finSpec = spec.fins[e];
            var finProp = findLayer(master, finSpec["null"]).property("ADBE Transform Group").property("ADBE Rotate Z");
            finProp.expression = "(" + clampExpr("FIN_CONTROL", finSpec.control, [finSpec.min, finSpec.max]) + ")*" + finSpec.sign + ";";
            var finErr = exprError(finProp);
            say("fin " + finSpec["null"] + " expr=" + finErr);
            if (finErr && finErr !== "null" && finErr !== "undefined" && finErr !== "") throw new Error(finSpec["null"] + " " + finErr);
        }
        var mouthOpacity = findLayer(master, "MOUTH_REST").property("ADBE Transform Group").property("ADBE Opacity");
        mouthOpacity.expression = 'var vis=thisComp.layer("FACIAL_CONTROL").effect("MOUTH_VISIBLE")("Slider");'
            + 'var idx=thisComp.layer("FACIAL_CONTROL").effect("MOUTH_INDEX")("Slider");'
            + '(vis>=50 && Math.abs(idx)<0.5)?100:0;';
        var mouthErr = exprError(mouthOpacity);
        say("mouth expr=" + mouthErr);
        if (mouthErr && mouthErr !== "null" && mouthErr !== "undefined" && mouthErr !== "") throw new Error("mouth " + mouthErr);

        try {
            var markerText = spec.marker ? String(spec.marker) : "Y01-A rest mouth only. Gaze, blink, and MOUTH_INDEX other than 0 are placeholders.";
            var marker = new MarkerValue(markerText);
            master.markerProperty.setValueAtTime(0, marker);
        } catch (markerErr) { say("marker " + markerErr); }

        function placeReview(name, source, seconds) {
            var comp = app.project.items.addComp(name, spec.review.width, spec.review.height, 1, seconds, spec.fps);
            comp.resolutionFactor = [1, 1];
            var bg = comp.layers.addSolid(tripleColor(spec.background), "REVIEW_BG", spec.review.width, spec.review.height, 1, seconds);
            bg.moveToEnd();
            var layer = comp.layers.add(source);
            layer.name = source.name;
            layer.motionBlur = false;
            layer.threeDLayer = false;
            bestQuality(layer);
            bestQuality(bg);
            var form = layer.property("ADBE Transform Group");
            setVec(form.property("ADBE Anchor Point"), spec.review.anchor);
            setVec(form.property("ADBE Position"), spec.review.position);
            setVec(form.property("ADBE Scale"), [num(spec.review.scale), num(spec.review.scale)]);
            return comp;
        }
        var neutral = placeReview("YB_FRONT_NEUTRAL", master, spec.neutral_frames / spec.fps);
        var demoRig = master.duplicate();
        demoRig.name = "YB_DEMO_RIG";
        for (var k = 0; k < spec.demo_keys.length; k++) {
            var keySpec = spec.demo_keys[k];
            var prop = findLayer(demoRig, keySpec.layer).property("ADBE Effect Parade").property(keySpec.slider).property(1);
            if (keySpec.interpolation === "hold") holdKeys(prop, keySpec.keys);
            else easeKeys(prop, keySpec.keys);
        }
        var demo = placeReview("YB_FRONT_DEMO", demoRig, duration);
        var projectName = spec.project_name ? String(spec.project_name) : "YellowBabyShark_FrontRig.aep";
        if (projectName.indexOf("/") >= 0 || projectName.indexOf("\\") >= 0) throw new Error("bad project name");
        var projectFile = new File(out.fsName + "/" + projectName);
        var protectedOriginal = new File(root + "/output/Y01-A/YellowBabyShark_FrontRig.aep");
        if (projectFile.fsName === protectedOriginal.fsName) throw new Error("refusing to overwrite the Y01-A baseline AEP");
        app.project.save(projectFile);
        say("SAVED " + projectFile.fsName);

        var renderDir = new Folder(out.fsName + "/renders");
        if (!renderDir.exists) renderDir.create();
        var neutralWorking = new File(renderDir.fsName + "/neutral_working.png");
        var neutralHd = new File(renderDir.fsName + "/neutral_hd.png");
        master.saveFrameToPng(0, neutralWorking);
        waitForFile(neutralWorking);
        say("RENDER neutral_working");
        neutral.saveFrameToPng(0, neutralHd);
        waitForFile(neutralHd);
        say("RENDER neutral_hd");
        var stills = spec.qa_stills || [];
        for (var s = 0; s < stills.length; s++) {
            var still = stills[s];
            var stillComp = findComp(still.comp);
            var undo = [];
            var sliderList = still.sliders || [];
            for (var sv = 0; sv < sliderList.length; sv++) {
                var sliderComp = findComp(sliderList[sv].comp);
                var control = findLayer(sliderComp, sliderList[sv].control);
                var effect = control.property("ADBE Effect Parade").property(sliderList[sv].name);
                if (!effect) throw new Error("missing slider " + sliderList[sv].name);
                var prop = effect.property(1);
                undo.push({prop: prop, value: prop.value});
                prop.setValue(sliderList[sv].value);
            }
            var stillFile = new File(out.fsName + "/" + still.file);
            if (stillFile.parent && !stillFile.parent.exists) stillFile.parent.create();
            stillComp.saveFrameToPng((still.frame || 0) / stillComp.frameRate, stillFile);
            waitForFile(stillFile);
            say("STILL " + still.file + " bytes " + stillFile.length);
            for (var un = 0; un < undo.length; un++) undo[un].prop.setValue(undo[un].value);
        }
        var skipDemo = new File(out.fsName + "/SKIP_DEMO");
        var renderDemo = !skipDemo.exists;
        if (job && job.render_demo === false) renderDemo = false;
        if (job && job.render_demo === true) renderDemo = true;
        if (!renderDemo) {
            say("demo render skipped");
        } else {
            var frames = new Folder(renderDir.fsName + "/demo_frames");
            if (!frames.exists) frames.create();
            for (var frame = 0; frame < spec.demo_frames; frame++) {
                var demoFile = new File(frames.fsName + "/frame_" + pad(frame) + ".png");
                demo.saveFrameToPng(frame / spec.fps, demoFile);
                waitForFile(demoFile);
                if (frame % 30 === 0) say("RENDER demo " + frame);
            }
            say("RENDER demo complete " + spec.demo_frames);
        }
        app.project.save(projectFile);
        say("COMPLETE");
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
