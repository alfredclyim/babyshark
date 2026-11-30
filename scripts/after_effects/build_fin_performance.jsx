#target aftereffects
(function () {
    var root = new File($.fileName).parent.parent.parent.fsName;
    var out = new Folder(root + "/output/BS01-B01-R3");
    if (!out.exists) out.create();
    var logf = new File(out.fsName + "/build.log");
    function say(s) { logf.open("a"); logf.writeln(new Date().toString() + " " + s); logf.close(); }
    function find(project, name) {
        for (var i = 1; i <= project.numItems; i++) {
            var item = project.item(i);
            if (item instanceof CompItem && item.name === name) return item;
        }
        throw new Error("Missing " + name);
    }
    function slider(group, name, value) {
        var prop = group.addProperty("ADBE Slider Control");
        prop.name = name;
        prop.property(1).setValue(value);
        return prop.property(1);
    }
    function clampCall(name, range) {
        return 'clamp(thisComp.layer("FIN_CONTROL").effect("' + name + '")("Slider"),' + range[0] + "," + range[1] + ")";
    }
    function easeKey(prop, frames) {
        while (prop.numKeys) prop.removeKey(1);
        var n = 0;
        var last = -1;
        for (var i = 0; i < frames.length; i++) {
            if (frames[i][0] === last) continue;
            last = frames[i][0];
            prop.setValueAtTime(frames[i][0] / 30, frames[i][1]);
            n++;
            var ease = new KeyframeEase(0, 75);
            prop.setTemporalEaseAtKey(n, [ease], [ease]);
        }
    }
    function holdKey(prop, frames) {
        while (prop.numKeys) prop.removeKey(1);
        for (var i = 0; i < frames.length; i++) {
            prop.setValueAtTime(frames[i][0] / 30, frames[i][1]);
            prop.setInterpolationTypeAtKey(i + 1, KeyframeInterpolationType.HOLD, KeyframeInterpolationType.HOLD);
        }
    }
    function finProp(comp, name) { return comp.layer("FIN_CONTROL").property("ADBE Effect Parade").property(name).property(1); }
    function faceProp(comp, name) { return comp.layer("FACIAL_CONTROL").property("ADBE Effect Parade").property(name).property(1); }
    try {
        app.beginSuppressDialogs();
        say("START version=" + app.version);
        if (app.project && app.project.file) {
            say("discard session " + app.project.file.fsName + " dirty=" + app.project.dirty);
            app.project.close(CloseOptions.DO_NOT_SAVE_CHANGES);
        }
        var facial = new File(root + "/output/BS01-B01-R2-R2C-R1/BlueShark_FacialPerformance.aep");
        app.open(facial);
        var rigFile = new File(out.fsName + "/footage/rig.json");
        rigFile.open("r");
        var rigText = rigFile.read();
        rigFile.close();
        var rig = eval("(" + rigText + ")");
        var master = find(app.project, "FACIAL_PERFORMANCE_MASTER").duplicate();
        master.name = "FIN_PERFORMANCE_MASTER";
        master.resolutionFactor = [1, 1];
        var plate = app.project.importFile(new ImportOptions(new File(out.fsName + "/footage/body_plate.png")));
        master.layer("BODY_MASTER").replaceSource(plate, false);
        var control = master.layers.addNull();
        control.name = "FIN_CONTROL";
        control.startTime = 0;
        control.outPoint = master.duration;
        var controls = control.property("ADBE Effect Parade");
        var finNames = ["FIN_L_ANGLE", "FIN_L_BEND", "FIN_L_FLEX", "FIN_R_ANGLE", "FIN_R_BEND", "FIN_R_FLEX", "DORSAL_SWAY", "LOWER_FIN_L", "LOWER_FIN_R"];
        for (var s = 0; s < finNames.length; s++) slider(controls, finNames[s], 0);
        control.moveToBeginning();
        function point2(a) {
            return [Number(a[0]), Number(a[1])];
        }
        function exprErr(prop) {
            try { return String(prop.expressionError); } catch (e) { return "unreadable"; }
        }
        function placeLayer(layer, anchor, position, angleExpr) {
            layer.startTime = 0;
            layer.inPoint = 0;
            layer.outPoint = master.duration;
            var xform = layer.property("ADBE Transform Group");
            xform.property("ADBE Anchor Point").setValue(point2(anchor));
            xform.property("ADBE Position").setValue(point2(position));
            xform.property("ADBE Rotate Z").expression = angleExpr;
            return xform;
        }
        var body = master.layer("BODY_MASTER");
        var previous = body;
        for (var f = 0; f < rig.fins.length; f++) {
            var spec = rig.fins[f];
            say("BEGIN " + spec.id);
            var footage = app.project.importFile(new ImportOptions(new File(out.fsName + "/footage/crops/" + spec.id + ".png")));
            say("imported " + footage.width + "x" + footage.height);
            var angleExpr = "(" + clampCall(spec.control_angle, spec.angle) + ")*" + spec.angle_sign;
            var still = master.layers.add(footage);
            still.name = spec.id;
            placeLayer(still, spec.pivot_in_crop, spec.pivot, angleExpr);
            say("placed still rotErr=" + exprErr(still.property("ADBE Transform Group").property("ADBE Rotate Z")));
            var deform = master.layers.add(footage);
            deform.name = spec.id + "_BEND";
            placeLayer(deform, spec.pivot_in_crop, spec.pivot, angleExpr);
            var bend = deform.property("ADBE Effect Parade").addProperty("CC Bend It");
            if (!bend) throw new Error("CC Bend It missing on " + spec.id);
            bend.property("Start").setValue(point2(spec.pivot_in_crop));
            bend.property("End").setValue(point2(spec.tip_in_crop));
            bend.property("Render Prestart").setValue(3);
            bend.property("Bend").setValue(0);
            var bendExpr;
            var stillOpacity;
            var deformOpacity;
            if (spec.control_bend) {
                var bendSlider = clampCall(spec.control_bend, spec.bend);
                var flexSlider = clampCall(spec.control_flex, spec.flex);
                bendExpr = "((" + bendSlider + ")+0.55*(" + flexSlider + "))*" + spec.bend_sign;
                stillOpacity = "var b=Math.abs(" + bendSlider + ");var fx=Math.abs(" + flexSlider + ");(b+fx)<0.001?100:0";
                deformOpacity = "var b=Math.abs(" + bendSlider + ");var fx=Math.abs(" + flexSlider + ");(b+fx)<0.001?0:100";
            } else {
                var angleSlider = clampCall(spec.control_angle, spec.angle);
                bendExpr = "(" + angleSlider + ")*" + spec.bend_from_angle + "*" + spec.bend_sign;
                stillOpacity = "Math.abs(" + angleSlider + ")<0.001?100:0";
                deformOpacity = "Math.abs(" + angleSlider + ")<0.001?0:100";
            }
            bend.property("Bend").expression = bendExpr;
            still.property("ADBE Transform Group").property("ADBE Opacity").expression = stillOpacity;
            deform.property("ADBE Transform Group").property("ADBE Opacity").expression = deformOpacity;
            say("exprErr bend=" + exprErr(bend.property("Bend")) + " still=" + exprErr(still.property("ADBE Transform Group").property("ADBE Opacity")));
            still.moveAfter(previous);
            deform.moveAfter(still);
            previous = deform;
            say("FIN " + spec.id + " pivot " + spec.pivot[0] + "," + spec.pivot[1]);
        }
        function artCopy(name, duration) {
            var art = master.duplicate();
            art.name = name + "_ART";
            art.duration = duration;
            for (var i = 1; i <= art.numLayers; i++) art.layer(i).outPoint = duration;
            var comp = app.project.items.addComp(name, 1920, 1080, 1, duration, 30);
            comp.resolutionFactor = [1, 1];
            var layer = comp.layers.add(art);
            layer.property("ADBE Transform Group").property("ADBE Scale").setValue([rig.review_scale_percent, rig.review_scale_percent]);
            layer.property("ADBE Transform Group").property("ADBE Position").setValue(point2(rig.review_position));
            return art;
        }
        var independent = artCopy("FRONT_FIN_INDEPENDENT", 8);
        easeKey(finProp(independent, "FIN_L_FLEX"), [[0, 0], [30, 0], [58, 12], [84, 4], [104, 0], [240, 0]]);
        easeKey(finProp(independent, "FIN_R_ANGLE"), [[0, 0], [108, 0], [142, 16], [170, 6], [190, 0], [214, 0], [228, -12], [240, 0]]);
        easeKey(finProp(independent, "FIN_R_BEND"), [[0, 0], [110, 0], [144, 18], [172, 8], [192, 0], [214, 0], [228, -16], [240, 0]]);
        easeKey(finProp(independent, "FIN_R_FLEX"), [[0, 0], [120, 0], [150, 12], [176, 4], [196, 0], [240, 0]]);
        easeKey(finProp(independent, "FIN_L_ANGLE"), [[0, 0], [15, 0], [50, 16], [78, 6], [96, 0], [168, 0], [196, 12], [214, 14], [232, -8], [240, 0]]);
        easeKey(finProp(independent, "FIN_L_BEND"), [[0, 0], [18, 0], [52, 18], [80, 8], [100, 0], [168, 0], [198, 14], [230, 0], [240, 0]]);
        var swim = artCopy("FRONT_FIN_SWIM", 8);
        function swimExpr(amp, phase) { return "var w=4*Math.PI*(time*30)/239;" + amp + "*Math.sin(w+" + phase + ")"; }
        finProp(swim, "FIN_L_ANGLE").expression = swimExpr(6, 0);
        finProp(swim, "FIN_R_ANGLE").expression = swimExpr(6, 0.9);
        finProp(swim, "FIN_L_BEND").expression = swimExpr(9, -0.45);
        finProp(swim, "FIN_R_BEND").expression = swimExpr(9, 0.45);
        finProp(swim, "FIN_L_FLEX").expression = swimExpr(5, -0.95);
        finProp(swim, "FIN_R_FLEX").expression = swimExpr(5, -0.15);
        finProp(swim, "LOWER_FIN_L").expression = swimExpr(4.5, 1.2);
        finProp(swim, "LOWER_FIN_R").expression = swimExpr(4.5, 2.05);
        finProp(swim, "DORSAL_SWAY").expression = swimExpr(2.8, 0.35);
        var greet = artCopy("FRONT_FIN_GREETING", 6);
        holdKey(faceProp(greet, "MOUTH_INDEX"), [[0, 0], [18, 5], [150, 5], [168, 0]]);
        easeKey(faceProp(greet, "EYE_LOOK_X"), [[0, 0], [24, -0.65], [120, -0.35], [170, 0], [180, 0]]);
        easeKey(faceProp(greet, "EYE_LOOK_Y"), [[0, 0], [36, -0.3], [130, -0.1], [175, 0], [180, 0]]);
        easeKey(faceProp(greet, "BLINK_BOTH"), [[0, 0], [72, 0], [76, 100], [81, 0], [180, 0]]);
        easeKey(finProp(greet, "FIN_L_ANGLE"), [[0, 0], [16, 0], [46, 15], [72, 7], [98, 14], [132, 4], [162, 0], [180, 0]]);
        easeKey(finProp(greet, "FIN_L_BEND"), [[0, 0], [18, 0], [50, 20], [74, 10], [102, 16], [136, 5], [164, 0], [180, 0]]);
        easeKey(finProp(greet, "FIN_L_FLEX"), [[0, 0], [28, 0], [56, 12], [108, 8], [150, 0], [180, 0]]);
        easeKey(finProp(greet, "DORSAL_SWAY"), [[0, 0], [40, 2], [120, -1.5], [180, 0]]);
        var sing = artCopy("FRONT_SINGING_WITH_FINS", 8);
        holdKey(faceProp(sing, "MOUTH_INDEX"), [[0, 0], [12, 1], [24, 2], [36, 3], [48, 4], [60, 5], [72, 6], [84, 3], [96, 1], [108, 0], [120, 4], [132, 2], [144, 5], [156, 6], [168, 1], [180, 3], [192, 5], [204, 2], [216, 4], [228, 0], [240, 0]]);
        easeKey(faceProp(sing, "EYE_LOOK_X"), [[0, 0], [60, -0.4], [120, 0.4], [180, -0.2], [240, 0]]);
        easeKey(faceProp(sing, "EYE_LOOK_Y"), [[0, 0], [75, -0.3], [150, 0.2], [240, 0]]);
        easeKey(faceProp(sing, "BLINK_BOTH"), [[0, 0], [65, 0], [69, 100], [74, 0], [165, 0], [169, 100], [174, 0], [240, 0]]);
        var lAngle = [], rAngle = [], lBend = [], rBend = [], dorsal = [];
        for (var beat = 0; beat < 20; beat++) {
            var frame = beat * 12;
            var up = (beat % 2 === 0) ? 0 : 8;
            var other = (beat % 2 === 0) ? 7 : 0;
            if (frame > 228) { up = 0; other = 0; }
            lAngle.push([frame, beat % 4 === 3 ? 11 : up]);
            rAngle.push([frame, beat % 4 === 1 ? -6 : other]);
            lBend.push([frame, up * 1.1]);
            rBend.push([frame, other * 1.05]);
            dorsal.push([frame, (beat % 2 === 0 ? 2.2 : -2.2) * (frame > 228 ? 0 : 1)]);
        }
        lAngle.push([240, 0]); rAngle.push([240, 0]); lBend.push([240, 0]); rBend.push([240, 0]); dorsal.push([240, 0]);
        easeKey(finProp(sing, "FIN_L_ANGLE"), lAngle);
        easeKey(finProp(sing, "FIN_R_ANGLE"), rAngle);
        easeKey(finProp(sing, "FIN_L_BEND"), lBend);
        easeKey(finProp(sing, "FIN_R_BEND"), rBend);
        easeKey(finProp(sing, "FIN_L_FLEX"), [[0, 0], [36, 6], [72, 0], [108, 8], [144, 0], [180, 6], [216, 0], [240, 0]]);
        easeKey(finProp(sing, "FIN_R_FLEX"), [[0, 0], [48, 6], [96, 0], [144, 7], [192, 0], [240, 0]]);
        easeKey(finProp(sing, "LOWER_FIN_L"), [[0, 0], [60, 5], [120, -3], [180, 4], [240, 0]]);
        easeKey(finProp(sing, "LOWER_FIN_R"), [[0, 0], [60, -3], [120, 5], [180, -2], [240, 0]]);
        easeKey(finProp(sing, "DORSAL_SWAY"), dorsal);
        var stress = artCopy("FRONT_FIN_STRESS_TEST", 8);
        easeKey(finProp(stress, "FIN_L_ANGLE"), [[0, 0], [12, 0], [36, 16], [66, 16], [90, -12], [114, 0], [150, 0], [168, 16], [210, 16], [232, 0], [240, 0]]);
        easeKey(finProp(stress, "FIN_R_ANGLE"), [[0, 0], [12, 0], [36, 16], [66, 16], [90, -12], [114, 0], [150, 0], [168, -12], [210, -12], [232, 0], [240, 0]]);
        easeKey(finProp(stress, "FIN_L_BEND"), [[0, 0], [96, 0], [120, 22], [144, -22], [162, -22], [210, -22], [234, 0], [240, 0]]);
        easeKey(finProp(stress, "FIN_R_BEND"), [[0, 0], [96, 0], [120, 22], [144, -22], [162, 22], [210, 22], [234, 0], [240, 0]]);
        easeKey(finProp(stress, "FIN_L_FLEX"), [[0, 0], [150, 0], [168, 14], [210, 14], [234, 0], [240, 0]]);
        easeKey(finProp(stress, "FIN_R_FLEX"), [[0, 0], [150, 0], [168, -14], [210, -14], [234, 0], [240, 0]]);
        easeKey(finProp(stress, "LOWER_FIN_L"), [[0, 0], [150, 0], [168, 10], [210, 10], [234, 0], [240, 0]]);
        easeKey(finProp(stress, "LOWER_FIN_R"), [[0, 0], [150, 0], [168, -8], [210, -8], [234, 0], [240, 0]]);
        easeKey(finProp(stress, "DORSAL_SWAY"), [[0, 0], [150, 0], [168, 6], [210, -6], [234, 0], [240, 0]]);
        holdKey(faceProp(stress, "MOUTH_INDEX"), [[0, 0], [168, 1], [174, 2], [180, 3], [186, 4], [192, 5], [198, 6], [210, 0], [240, 0]]);
        easeKey(faceProp(stress, "EYE_LOOK_X"), [[0, 0], [168, -1], [186, 1], [204, -1], [222, 0], [240, 0]]);
        easeKey(faceProp(stress, "EYE_LOOK_Y"), [[0, 0], [168, -1], [186, 1], [204, 1], [222, 0], [240, 0]]);
        easeKey(faceProp(stress, "BLINK_BOTH"), [[0, 0], [176, 0], [180, 100], [185, 0], [240, 0]]);
        easeKey(faceProp(stress, "BLINK_LEFT"), [[0, 0], [192, 0], [196, 100], [201, 0], [240, 0]]);
        easeKey(faceProp(stress, "BLINK_RIGHT"), [[0, 0], [202, 0], [206, 100], [211, 0], [240, 0]]);
        control.moveToBeginning();
        function pose(name, values) {
            var art = master.duplicate();
            art.name = name;
            art.resolutionFactor = [1, 1];
            for (var key in values) finProp(art, key).setValue(values[key]);
            return art;
        }
        var probes = new Folder(out.fsName + "/probe_frames");
        if (!probes.exists) probes.create();
        var tests = [
            [master, "neutral"],
            [pose("QA_L_ANGLE", {FIN_L_ANGLE: 14}), "L_angle"],
            [pose("QA_R_ANGLE", {FIN_R_ANGLE: 14}), "R_angle"],
            [pose("QA_L_BEND", {FIN_L_BEND: 18}), "L_bend"],
            [pose("QA_R_BEND", {FIN_R_BEND: 18}), "R_bend"],
            [pose("QA_DORSAL", {DORSAL_SWAY: 6}), "dorsal"],
            [pose("QA_LOWER", {LOWER_FIN_L: 10, LOWER_FIN_R: -8}), "lower"]
        ];
        var target = new File(out.fsName + "/BlueShark_FinPerformance.aep");
        app.project.save(target);
        say("SAVED " + target.fsName);
        for (var t = 0; t < tests.length; t++) {
            tests[t][0].saveFrameToPng(0, new File(probes.fsName + "/" + tests[t][1] + ".png"));
            say("QUEUED " + tests[t][1]);
        }
        say("BUILD_COMPLETE");
        app.endSuppressDialogs(false);
    } catch (err) {
        try { app.endSuppressDialogs(false); } catch (ignore) {}
        say("ERROR " + err.toString() + " line " + err.line);
    }
})();
