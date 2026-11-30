#target aftereffects
(function () {
    var root = new File($.fileName).parent.parent.parent.fsName;
    var stage = new Folder(root + "/output/BS01-B01-R4/staging");
    if (!stage.exists) stage.create();
    var out = new Folder(root + "/output/BS01-B01-R4");
    if (!out.exists) out.create();
    var logf = new File(stage.fsName + "/build.log");
    function say(s) { logf.open("a"); logf.writeln(new Date().toString() + " " + s); logf.close(); }
    function find(name) {
        for (var i = 1; i <= app.project.numItems; i++) {
            var item = app.project.item(i);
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
    function r2(v) { return Math.round(v * 100) / 100; }
    function clampNum(v, lo, hi) { return Math.max(lo, Math.min(hi, v)); }
    function easeKey(prop, frames) {
        while (prop.numKeys) prop.removeKey(1);
        prop.expression = "";
        var n = 0;
        var last = -9999;
        for (var i = 0; i < frames.length; i++) {
            if (frames[i][0] === last) continue;
            last = frames[i][0];
            prop.setValueAtTime(frames[i][0] / 30, frames[i][1]);
            n++;
            var ease = new KeyframeEase(0, 70);
            prop.setTemporalEaseAtKey(n, [ease], [ease]);
        }
    }
    function linearKey(prop, frames) {
        while (prop.numKeys) prop.removeKey(1);
        prop.expression = "";
        var n = 0;
        var last = -9999;
        for (var i = 0; i < frames.length; i++) {
            if (frames[i][0] === last) continue;
            last = frames[i][0];
            prop.setValueAtTime(frames[i][0] / 30, frames[i][1]);
            n++;
            prop.setInterpolationTypeAtKey(n, KeyframeInterpolationType.LINEAR, KeyframeInterpolationType.LINEAR);
        }
    }
    function holdKey(prop, frames) {
        while (prop.numKeys) prop.removeKey(1);
        prop.expression = "";
        for (var i = 0; i < frames.length; i++) {
            prop.setValueAtTime(frames[i][0] / 30, frames[i][1]);
            prop.setInterpolationTypeAtKey(i + 1, KeyframeInterpolationType.HOLD, KeyframeInterpolationType.HOLD);
        }
    }
    function sampleLinear(prop, fn, step, endFrame) {
        var keys = [];
        for (var f = 0; f <= endFrame; f += step) keys.push([f, r2(fn(f))]);
        if (keys[keys.length - 1][0] !== endFrame) keys.push([endFrame, r2(fn(endFrame))]);
        linearKey(prop, keys);
    }
    function bodyProp(comp, name) {
        return comp.layer("BODY_CONTROL").property("ADBE Effect Parade").property(name).property(1);
    }
    function finProp(comp, name) {
        return comp.layer("FIN_CONTROL").property("ADBE Effect Parade").property(name).property(1);
    }
    function faceProp(comp, name) {
        return comp.layer("FACIAL_CONTROL").property("ADBE Effect Parade").property(name).property(1);
    }
    function markBeats(comp) {
        var beats = Math.round(comp.duration * 30 / 15);
        for (var i = 0; i <= beats; i++) {
            var t = i * 0.5;
            if (t > comp.duration + 0.001) break;
            try {
                comp.markerProperty.setValueAtTime(Math.min(t, comp.duration), new MarkerValue("beat " + i));
            } catch (err) {
                say("marker " + comp.name + " " + i + " " + err.toString());
            }
        }
    }
    var BODY_W = 3600;
    var BODY_H = 2400;
    var PAD = [600, 400];
    var BODY_ANCHOR = [1204, 932];
    var REST = [PAD[0] + BODY_ANCHOR[0], PAD[1] + BODY_ANCHOR[1]];
    var REVIEW_ANCHOR = [PAD[0] + 1200, PAD[1] + 800];
    var DANCE_SCALE = 58;
    var DANCE_POS = [982, 586];
    var POS_EXPR = ""
        + "var c=thisComp.layer(\"BODY_CONTROL\");"
        + "var intensity=clamp(c.effect(\"DANCE_INTENSITY\")(\"Slider\").value,0,100)/100;"
        + "var phase=c.effect(\"DANCE_PHASE\")(\"Slider\").value/30;"
        + "var t=time+phase;"
        + "var x=clamp(c.effect(\"BODY_X\")(\"Slider\").valueAtTime(t),-80,80)*intensity;"
        + "var y=clamp(c.effect(\"BODY_Y\")(\"Slider\").valueAtTime(t),-90,40)*intensity;"
        + "[" + REST[0] + "+x," + REST[1] + "+y];";
    var ROT_EXPR = ""
        + "var c=thisComp.layer(\"BODY_CONTROL\");"
        + "var intensity=clamp(c.effect(\"DANCE_INTENSITY\")(\"Slider\").value,0,100)/100;"
        + "var phase=c.effect(\"DANCE_PHASE\")(\"Slider\").value/30;"
        + "clamp(c.effect(\"BODY_ROTATION\")(\"Slider\").valueAtTime(time+phase),-12,12)*intensity;";
    var SCALE_EXPR = ""
        + "var c=thisComp.layer(\"BODY_CONTROL\");"
        + "var intensity=clamp(c.effect(\"DANCE_INTENSITY\")(\"Slider\").value,0,100)/100;"
        + "var phase=c.effect(\"DANCE_PHASE\")(\"Slider\").value/30;"
        + "var t=time+phase;"
        + "var sc=clamp(c.effect(\"BODY_SCALE\")(\"Slider\").valueAtTime(t),96,104);"
        + "var scEff=100+(sc-100)*intensity;"
        + "var squash=clamp(c.effect(\"BODY_SQUASH_AMOUNT\")(\"Slider\").valueAtTime(t)*intensity,-2,2)/100;"
        + "[scEff*(1-squash),scEff*(1+squash)];";
    try {
        app.beginSuppressDialogs();
        if (logf.exists) logf.remove();
        say("START version=" + app.version);
        if (app.project && app.project.file) {
            say("discard " + app.project.file.fsName + " dirty=" + app.project.dirty);
            app.project.close(CloseOptions.DO_NOT_SAVE_CHANGES);
        }
        var r3 = new File(root + "/output/BS01-B01-R3/BlueShark_FinPerformance.aep");
        app.open(r3);
        say("opened " + app.project.file.fsName);
        var master = find("FIN_PERFORMANCE_MASTER");
        master.resolutionFactor = [1, 1];
        say("master " + master.width + "x" + master.height + " dur " + master.duration);
        find("FRONT_FIN_SWIM");
        find("FRONT_FIN_GREETING");
        find("FRONT_SINGING_WITH_FINS");
        var checkedExpr = false;
        function duplicateArt(name, frames) {
            var art = master.duplicate();
            art.name = name;
            art.resolutionFactor = [1, 1];
            var duration = frames / 30;
            art.duration = duration;
            for (var i = 1; i <= art.numLayers; i++) {
                art.layer(i).inPoint = 0;
                art.layer(i).outPoint = duration;
            }
            return art;
        }
        function makeBody(art, name, frames) {
            var duration = frames / 30;
            var comp = app.project.items.addComp(name, BODY_W, BODY_H, 1, duration, 30);
            comp.resolutionFactor = [1, 1];
            var control = comp.layers.addNull();
            control.name = "BODY_CONTROL";
            control.guideLayer = true;
            control.startTime = 0;
            control.inPoint = 0;
            control.outPoint = duration;
            var controls = control.property("ADBE Effect Parade");
            slider(controls, "BODY_X", 0);
            slider(controls, "BODY_Y", 0);
            slider(controls, "BODY_ROTATION", 0);
            slider(controls, "BODY_SCALE", 100);
            slider(controls, "BODY_SQUASH_AMOUNT", 0);
            slider(controls, "DANCE_INTENSITY", 100);
            slider(controls, "DANCE_PHASE", 0);
            var shark = comp.layers.add(art);
            shark.name = "SHARK_RIG";
            shark.startTime = 0;
            shark.inPoint = 0;
            shark.outPoint = duration;
            shark.motionBlur = false;
            shark.collapseTransformation = false;
            shark.quality = LayerQuality.BEST;
            var xf = shark.property("ADBE Transform Group");
            xf.property("ADBE Anchor Point").setValue(BODY_ANCHOR);
            xf.property("ADBE Position").expression = POS_EXPR;
            xf.property("ADBE Rotate Z").expression = ROT_EXPR;
            xf.property("ADBE Scale").expression = SCALE_EXPR;
            if (!checkedExpr) {
                var posErr = xf.property("ADBE Position").expressionError;
                var rotErr = xf.property("ADBE Rotate Z").expressionError;
                var scaleErr = xf.property("ADBE Scale").expressionError;
                say("expr pos=" + posErr);
                say("expr rot=" + rotErr);
                say("expr scale=" + scaleErr);
                if (posErr || rotErr || scaleErr) throw new Error("Body expression failed");
                checkedExpr = true;
            }
            control.moveToBeginning();
            markBeats(comp);
            return comp;
        }
        function makeReview(name, source, frames) {
            var comp = app.project.items.addComp(name, 1920, 1080, 1, frames / 30, 30);
            comp.resolutionFactor = [1, 1];
            var layer = comp.layers.add(source);
            layer.name = source.name;
            layer.motionBlur = false;
            layer.collapseTransformation = false;
            layer.quality = LayerQuality.BEST;
            var xf = layer.property("ADBE Transform Group");
            xf.property("ADBE Anchor Point").setValue(REVIEW_ANCHOR);
            xf.property("ADBE Position").setValue(DANCE_POS);
            xf.property("ADBE Scale").setValue([DANCE_SCALE, DANCE_SCALE]);
            markBeats(comp);
            return comp;
        }
        function placeClip(review, source, startFrame) {
            var layer = review.layers.add(source);
            layer.name = source.name;
            layer.motionBlur = false;
            layer.collapseTransformation = false;
            layer.quality = LayerQuality.BEST;
            var xf = layer.property("ADBE Transform Group");
            xf.property("ADBE Anchor Point").setValue(REVIEW_ANCHOR);
            xf.property("ADBE Position").setValue(DANCE_POS);
            xf.property("ADBE Scale").setValue([DANCE_SCALE, DANCE_SCALE]);
            layer.startTime = startFrame / 30;
            layer.inPoint = startFrame / 30;
            layer.outPoint = (startFrame / 30) + source.duration;
            return layer;
        }
        function bounceKeys(lifts, settles) {
            var y = [];
            var squash = [];
            for (var b = 0; b < lifts.length; b++) {
                y.push([b * 15, settles[b]]);
                y.push([b * 15 + 5, -lifts[b]]);
                squash.push([b * 15, r2(0.45 + (b % 3) * 0.1)]);
                squash.push([b * 15 + 5, r2(-0.25 - (b % 2) * 0.12)]);
            }
            y.push([lifts.length * 15, settles[0]]);
            squash.push([lifts.length * 15, squash[0][1]]);
            return {y: y, squash: squash};
        }
        function rotOf(frame) {
            var amp = 6.2 + 1.3 * Math.sin(2 * Math.PI * frame / 240);
            return amp * Math.sin(2 * Math.PI * (frame - 12) / 80);
        }
        function rotSing(frame) {
            var amp = 5.4 + 1.6 * Math.sin(2 * Math.PI * (frame - 30) / 240);
            return amp * Math.sin(2 * Math.PI * (frame - 28) / 60);
        }
        function swayX(frame) {
            var base = 32 * Math.sin(2 * Math.PI * (frame - 8) / 80);
            var breath = 1 + 0.18 * Math.sin(2 * Math.PI * frame / 240);
            return base * breath;
        }
        function swayXSing(frame) {
            var base = 28 * Math.sin(2 * Math.PI * (frame - 18) / 60);
            var breath = 1 + 0.15 * Math.sin(2 * Math.PI * frame / 120);
            return base * breath;
        }
        function finLAngle(frame) {
            return clampNum(5.2 * Math.sin(2 * Math.PI * (frame - 3) / 30) + 2.4 * Math.sin(2 * Math.PI * (frame - 6) / 80), -8, 8);
        }
        function finRAngle(frame) {
            return clampNum(4.4 * Math.sin(2 * Math.PI * (frame - 10) / 30) + 2.8 * Math.sin(2 * Math.PI * (frame + 12) / 120), -8, 8);
        }
        function finLBend(frame) {
            return clampNum(7.5 * Math.sin(2 * Math.PI * (frame - 8) / 30) + 3 * Math.sin(2 * Math.PI * (frame - 4) / 60), -12, 12);
        }
        function finRBend(frame) {
            return clampNum(6.2 * Math.sin(2 * Math.PI * (frame - 14) / 40) + 2.5 * Math.sin(2 * Math.PI * (frame - 2) / 80), -12, 12);
        }
        function finLFlex(frame) { return clampNum(3.5 * Math.sin(2 * Math.PI * (frame - 12) / 40), -6, 6); }
        function finRFlex(frame) { return clampNum(3.2 * Math.sin(2 * Math.PI * (frame - 5) / 48), -6, 6); }
        function lowerL(frame) { return clampNum(3.6 * Math.sin(2 * Math.PI * (frame - 8) / 40), -5, 5); }
        function lowerR(frame) { return clampNum(-3.2 * Math.sin(2 * Math.PI * (frame - 16) / 48), -5, 5); }
        function dorsal(frame) { return clampNum(2.6 * Math.sin(2 * Math.PI * (frame - 4) / 80), -3.5, 3.5); }
        function shift(fn, delta) {
            return function (frame) { return fn(frame - delta); };
        }
        function applyFins(art, endFrame, delta) {
            sampleLinear(finProp(art, "FIN_L_ANGLE"), shift(finLAngle, delta), 8, endFrame);
            sampleLinear(finProp(art, "FIN_R_ANGLE"), shift(finRAngle, delta), 8, endFrame);
            sampleLinear(finProp(art, "FIN_L_BEND"), shift(finLBend, delta), 8, endFrame);
            sampleLinear(finProp(art, "FIN_R_BEND"), shift(finRBend, delta), 8, endFrame);
            sampleLinear(finProp(art, "FIN_L_FLEX"), shift(finLFlex, delta), 8, endFrame);
            sampleLinear(finProp(art, "FIN_R_FLEX"), shift(finRFlex, delta), 8, endFrame);
            sampleLinear(finProp(art, "LOWER_FIN_L"), shift(lowerL, delta), 8, endFrame);
            sampleLinear(finProp(art, "LOWER_FIN_R"), shift(lowerR, delta), 8, endFrame);
            sampleLinear(finProp(art, "DORSAL_SWAY"), shift(dorsal, delta), 8, endFrame);
        }

        var full = makeBody(master, "FULL_CHARACTER", Math.round(master.duration * 30));
        say("FULL_CHARACTER frames " + Math.round(full.duration * 30));

        var neutralMatch = app.project.items.addComp("QA_NEUTRAL_MATCH", 1920, 1080, 1, 1 / 30, 30);
        neutralMatch.resolutionFactor = [1, 1];
        var neutralLayer = neutralMatch.layers.add(full);
        neutralLayer.collapseTransformation = false;
        neutralLayer.quality = LayerQuality.BEST;
        var neutralXf = neutralLayer.property("ADBE Transform Group");
        neutralXf.property("ADBE Anchor Point").setValue(REVIEW_ANCHOR);
        neutralXf.property("ADBE Position").setValue([993.4, 587.5]);
        neutralXf.property("ADBE Scale").setValue([94, 94]);

        var swimBody = makeBody(find("FRONT_FIN_SWIM_ART"), "QA_SWIM_BODY", 240);
        var swimMatch = app.project.items.addComp("QA_SWIM_MATCH", 1920, 1080, 1, 8, 30);
        swimMatch.resolutionFactor = [1, 1];
        var swimLayer = swimMatch.layers.add(swimBody);
        swimLayer.collapseTransformation = false;
        swimLayer.quality = LayerQuality.BEST;
        var swimXf = swimLayer.property("ADBE Transform Group");
        swimXf.property("ADBE Anchor Point").setValue(REVIEW_ANCHOR);
        swimXf.property("ADBE Position").setValue([993.4, 587.5]);
        swimXf.property("ADBE Scale").setValue([94, 94]);

        // Reusable actions. Short actions start and end on the neutral pose.
        var bounceArt = duplicateArt("DANCE_BOUNCE_ART", 30);
        var bounce = makeBody(bounceArt, "DANCE_BOUNCE", 30);
        easeKey(bodyProp(bounce, "BODY_Y"), [[0, 0], [4, 10], [12, -44], [22, 4], [29, 0]]);
        easeKey(bodyProp(bounce, "BODY_SQUASH_AMOUNT"), [[0, 0], [4, 0.6], [12, -0.4], [22, 0.25], [29, 0]]);
        easeKey(bodyProp(bounce, "BODY_SCALE"), [[0, 100], [4, 99.3], [12, 100.8], [22, 99.8], [29, 100]]);

        var swayArt = duplicateArt("DANCE_SWAY_ART", 60);
        var sway = makeBody(swayArt, "DANCE_SWAY", 60);
        easeKey(bodyProp(sway, "BODY_X"), [[0, 0], [6, -10], [22, 42], [30, 8], [38, -40], [54, 8], [59, 0]]);
        easeKey(bodyProp(sway, "BODY_ROTATION"), [[0, 0], [22, 1.6], [38, -1.4], [59, 0]]);

        var leanLArt = duplicateArt("DANCE_LEAN_LEFT_ART", 45);
        var leanL = makeBody(leanLArt, "DANCE_LEAN_LEFT", 45);
        easeKey(bodyProp(leanL, "BODY_ROTATION"), [[0, 0], [8, 1.8], [22, -7.5], [32, -6.2], [44, 0]]);
        easeKey(bodyProp(leanL, "BODY_X"), [[0, 0], [8, 6], [24, -16], [34, -12], [44, 0]]);

        var leanRArt = duplicateArt("DANCE_LEAN_RIGHT_ART", 45);
        var leanR = makeBody(leanRArt, "DANCE_LEAN_RIGHT", 45);
        easeKey(bodyProp(leanR, "BODY_ROTATION"), [[0, 0], [6, -1.2], [20, 8], [34, 5.5], [44, 0]]);
        easeKey(bodyProp(leanR, "BODY_X"), [[0, 0], [6, -4], [22, 18], [36, 10], [44, 0]]);

        var greetArt = duplicateArt("DANCE_FIN_GREETING_ART", 90);
        var greet = makeBody(greetArt, "DANCE_FIN_GREETING", 90);
        holdKey(faceProp(greetArt, "MOUTH_INDEX"), [[0, 0], [16, 5], [74, 5], [86, 0]]);
        easeKey(faceProp(greetArt, "EYE_LOOK_X"), [[0, 0], [20, -0.55], [70, -0.2], [89, 0]]);
        easeKey(faceProp(greetArt, "EYE_LOOK_Y"), [[0, 0], [24, -0.25], [80, 0], [89, 0]]);
        easeKey(faceProp(greetArt, "BLINK_BOTH"), [[0, 0], [40, 0], [44, 100], [49, 0], [89, 0]]);
        easeKey(bodyProp(greet, "BODY_Y"), [[0, 0], [18, 6], [36, -18], [70, -8], [89, 0]]);
        easeKey(bodyProp(greet, "BODY_ROTATION"), [[0, 0], [20, 1], [40, -4.5], [75, -1], [89, 0]]);
        easeKey(bodyProp(greet, "BODY_X"), [[0, 0], [40, -14], [89, 0]]);
        easeKey(finProp(greetArt, "FIN_L_ANGLE"), [[0, 0], [14, 0], [28, 8], [40, 3], [52, 8], [68, 2], [84, 0], [89, 0]]);
        easeKey(finProp(greetArt, "FIN_L_BEND"), [[0, 0], [16, 0], [32, 12], [44, 6], [56, 10], [72, 2], [89, 0]]);
        easeKey(finProp(greetArt, "FIN_L_FLEX"), [[0, 0], [30, 0], [42, 6], [60, 3], [80, 0], [89, 0]]);
        easeKey(finProp(greetArt, "DORSAL_SWAY"), [[0, 0], [36, 1.5], [70, -1], [89, 0]]);

        var scaleArt = duplicateArt("BODY_TEST_SCALE_ART", 45);
        var scaleClip = makeBody(scaleArt, "BODY_TEST_SCALE", 45);
        easeKey(bodyProp(scaleClip, "BODY_SCALE"), [[0, 100], [8, 98.6], [20, 101.6], [32, 99.2], [44, 100]]);

        var bodyTest = app.project.items.addComp("FRONT_BODY_TEST", 1920, 1080, 1, 8, 30);
        bodyTest.resolutionFactor = [1, 1];
        placeClip(bodyTest, scaleClip, 195);
        placeClip(bodyTest, leanR, 150);
        placeClip(bodyTest, leanL, 105);
        placeClip(bodyTest, bounce, 75);
        placeClip(bodyTest, sway, 15);
        placeClip(bodyTest, full, 0).outPoint = 15 / 30;
        markBeats(bodyTest);

        var basicLifts = [40, 24, 46, 20, 34, 28, 48, 18, 38, 22, 44, 26, 36, 30, 42, 21];
        var basicSettles = [7, 5, 10, 4, 8, 6, 11, 4, 9, 5, 10, 6, 8, 5, 9, 4];
        var basicBounce = bounceKeys(basicLifts, basicSettles);
        var basicArt = duplicateArt("DANCE_BASIC_LOOP_ART", 240);
        var basic = makeBody(basicArt, "DANCE_BASIC_LOOP", 240);
        easeKey(bodyProp(basic, "BODY_Y"), basicBounce.y);
        easeKey(bodyProp(basic, "BODY_SQUASH_AMOUNT"), basicBounce.squash);
        easeKey(bodyProp(basic, "BODY_SCALE"), [[0, 100], [36, 100.7], [78, 99.6], [120, 100.9], [162, 99.5], [204, 100.6], [240, 100]]);
        sampleLinear(bodyProp(basic, "BODY_ROTATION"), rotOf, 8, 240);
        sampleLinear(bodyProp(basic, "BODY_X"), swayX, 8, 240);
        applyFins(basicArt, 240, 0);
        easeKey(faceProp(basicArt, "EYE_LOOK_X"), [[0, -0.2], [70, 0.35], [140, -0.45], [210, 0.15], [240, -0.2]]);
        easeKey(faceProp(basicArt, "EYE_LOOK_Y"), [[0, 0], [90, -0.35], [170, 0.2], [240, 0]]);
        easeKey(faceProp(basicArt, "BLINK_BOTH"), [[0, 0], [68, 0], [72, 100], [77, 0], [176, 0], [180, 100], [185, 0], [240, 0]]);
        makeReview("FRONT_DANCE_BASIC", basic, 240);

        var singLifts = [28, 44, 22, 50, 26, 36, 18, 46, 30, 42, 20, 48, 24, 38, 16, 34];
        var singSettles = [5, 9, 4, 11, 6, 8, 4, 10, 5, 8, 4, 10, 6, 7, 4, 6];
        var singBounce = bounceKeys(singLifts, singSettles);
        var singArt = duplicateArt("DANCE_SINGING_LOOP_ART", 240);
        var sing = makeBody(singArt, "DANCE_SINGING_LOOP", 240);
        easeKey(bodyProp(sing, "BODY_Y"), singBounce.y);
        easeKey(bodyProp(sing, "BODY_SQUASH_AMOUNT"), singBounce.squash);
        easeKey(bodyProp(sing, "BODY_SCALE"), [[0, 100], [45, 101], [95, 99.4], [150, 100.8], [200, 99.6], [240, 100]]);
        sampleLinear(bodyProp(sing, "BODY_ROTATION"), rotSing, 8, 240);
        sampleLinear(bodyProp(sing, "BODY_X"), swayXSing, 8, 240);
        applyFins(singArt, 240, 12);
        holdKey(faceProp(singArt, "MOUTH_INDEX"), [[0, 0], [15, 5], [30, 2], [45, 6], [60, 1], [75, 3], [90, 4], [105, 5], [120, 6], [135, 2], [150, 1], [165, 0], [180, 3], [195, 6], [210, 5], [225, 2], [240, 0]]);
        easeKey(faceProp(singArt, "EYE_LOOK_X"), [[0, 0], [30, -0.7], [75, 0.15], [110, 0.85], [150, -0.2], [190, 0.55], [225, -0.35], [240, 0]]);
        easeKey(faceProp(singArt, "EYE_LOOK_Y"), [[0, 0], [40, -0.55], [90, 0.15], [130, 0.7], [170, -0.4], [210, 0.2], [240, 0]]);
        easeKey(faceProp(singArt, "BLINK_BOTH"), [[0, 0], [48, 0], [52, 100], [57, 0], [162, 0], [166, 100], [171, 0], [240, 0]]);
        makeReview("FRONT_DANCE_SINGING", sing, 240);

        var cheerArt = duplicateArt("DANCE_CHEERFUL_ART", 240);
        var cheer = makeBody(cheerArt, "DANCE_CHEERFUL", 240);
        easeKey(bodyProp(cheer, "BODY_X"), [[0, 0], [28, 8], [70, -16], [110, -8], [150, 22], [185, -6], [228, 0], [239, 0]]);
        easeKey(bodyProp(cheer, "BODY_Y"), [[0, 0], [24, 8], [48, -12], [78, -22], [120, 6], [145, -36], [175, -14], [210, -6], [228, 0], [239, 0]]);
        easeKey(bodyProp(cheer, "BODY_ROTATION"), [[0, 0], [30, 1.5], [55, -1], [85, -5], [130, 2], [160, 6.5], [190, -3], [228, 0], [239, 0]]);
        easeKey(bodyProp(cheer, "BODY_SCALE"), [[0, 100], [140, 100.8], [175, 99.6], [228, 100], [239, 100]]);
        easeKey(bodyProp(cheer, "BODY_SQUASH_AMOUNT"), [[0, 0], [24, 0.4], [48, -0.3], [145, -0.35], [175, 0.4], [228, 0], [239, 0]]);
        holdKey(faceProp(cheerArt, "MOUTH_INDEX"), [[0, 0], [62, 5], [118, 5], [128, 6], [150, 1], [170, 2], [188, 0], [239, 0]]);
        easeKey(faceProp(cheerArt, "EYE_LOOK_X"), [[0, 0.35], [20, 0.35], [50, 0], [80, -0.45], [140, 0.25], [190, 0], [220, 0], [239, 0.35]]);
        easeKey(faceProp(cheerArt, "EYE_LOOK_Y"), [[0, 0], [24, 0], [52, -0.5], [100, -0.15], [160, -0.2], [210, 0], [239, 0]]);
        easeKey(faceProp(cheerArt, "BLINK_BOTH"), [[0, 0], [50, 0], [54, 100], [59, 0], [158, 0], [162, 100], [167, 0], [239, 0]]);
        easeKey(finProp(cheerArt, "FIN_L_ANGLE"), [[0, 0], [62, 0], [82, 8], [98, 3], [114, 8], [140, 5], [170, 2], [210, 0], [239, 0]]);
        easeKey(finProp(cheerArt, "FIN_L_BEND"), [[0, 0], [66, 0], [88, 12], [104, 5], [120, 10], [150, 4], [200, 0], [239, 0]]);
        easeKey(finProp(cheerArt, "FIN_L_FLEX"), [[0, 0], [80, 0], [100, 6], [140, 2], [190, 0], [239, 0]]);
        easeKey(finProp(cheerArt, "FIN_R_ANGLE"), [[0, 0], [130, 0], [150, 6], [170, -2], [200, 0], [239, 0]]);
        easeKey(finProp(cheerArt, "FIN_R_BEND"), [[0, 0], [136, 0], [156, 8], [180, 2], [210, 0], [239, 0]]);
        easeKey(finProp(cheerArt, "LOWER_FIN_L"), [[0, 0], [140, 3], [180, -2], [220, 0], [239, 0]]);
        easeKey(finProp(cheerArt, "LOWER_FIN_R"), [[0, 0], [150, -2], [185, 3], [225, 0], [239, 0]]);
        easeKey(finProp(cheerArt, "DORSAL_SWAY"), [[0, 0], [80, 1.4], [160, -1.8], [220, 0], [239, 0]]);
        makeReview("FRONT_DANCE_CHEERFUL", cheer, 240);

        var stressArt = duplicateArt("DANCE_STRESS_ART", 240);
        var stress = makeBody(stressArt, "DANCE_STRESS", 240);
        easeKey(bodyProp(stress, "BODY_X"), [[0, 0], [30, 72], [70, -72], [120, 36], [170, -28], [210, 12], [232, 0], [239, 0]]);
        easeKey(bodyProp(stress, "BODY_Y"), [[0, 0], [24, 14], [40, -77], [80, -18], [110, -64], [150, -30], [190, -16], [232, 0], [239, 0]]);
        easeKey(bodyProp(stress, "BODY_ROTATION"), [[0, 0], [36, 10], [80, -10], [130, 8], [175, -8], [215, 3], [232, 0], [239, 0]]);
        easeKey(bodyProp(stress, "BODY_SCALE"), [[0, 100], [40, 102], [80, 98], [140, 101.5], [200, 99], [232, 100], [239, 100]]);
        easeKey(bodyProp(stress, "BODY_SQUASH_AMOUNT"), [[0, 0], [40, 2], [80, -2], [140, 1], [210, 0], [232, 0], [239, 0]]);
        easeKey(finProp(stressArt, "FIN_L_ANGLE"), [[0, 0], [30, 12], [90, 14], [150, 8], [190, 0], [232, 0], [239, 0]]);
        easeKey(finProp(stressArt, "FIN_L_BEND"), [[0, 0], [36, 16], [100, 18], [155, 6], [200, 0], [232, 0], [239, 0]]);
        easeKey(finProp(stressArt, "FIN_L_FLEX"), [[0, 0], [40, 8], [110, 10], [160, 0], [232, 0], [239, 0]]);
        easeKey(finProp(stressArt, "FIN_R_ANGLE"), [[0, 0], [34, -10], [96, -12], [150, -4], [200, 0], [232, 0], [239, 0]]);
        easeKey(finProp(stressArt, "FIN_R_BEND"), [[0, 0], [40, -14], [100, -16], [155, -4], [205, 0], [232, 0], [239, 0]]);
        easeKey(finProp(stressArt, "FIN_R_FLEX"), [[0, 0], [44, -6], [110, -8], [165, 0], [232, 0], [239, 0]]);
        easeKey(finProp(stressArt, "LOWER_FIN_L"), [[0, 0], [40, 8], [120, 9], [180, 0], [232, 0], [239, 0]]);
        easeKey(finProp(stressArt, "LOWER_FIN_R"), [[0, 0], [46, -6], [120, -7], [185, 0], [232, 0], [239, 0]]);
        easeKey(finProp(stressArt, "DORSAL_SWAY"), [[0, 0], [50, 4], [130, -5], [190, 0], [232, 0], [239, 0]]);
        holdKey(faceProp(stressArt, "MOUTH_INDEX"), [[0, 0], [140, 1], [148, 2], [156, 3], [164, 4], [172, 5], [180, 6], [196, 0], [239, 0]]);
        easeKey(faceProp(stressArt, "EYE_LOOK_X"), [[0, 0], [150, -1], [175, 1], [200, -0.5], [228, 0], [239, 0]]);
        easeKey(faceProp(stressArt, "EYE_LOOK_Y"), [[0, 0], [155, -1], [180, 1], [205, 0.4], [228, 0], [239, 0]]);
        easeKey(faceProp(stressArt, "BLINK_BOTH"), [[0, 0], [160, 0], [164, 100], [169, 0], [239, 0]]);
        easeKey(faceProp(stressArt, "BLINK_LEFT"), [[0, 0], [188, 0], [192, 100], [197, 0], [239, 0]]);
        makeReview("FRONT_DANCE_STRESS_TEST", stress, 240);

        var crossArt = duplicateArt("QA_FIN_CROSS_ART", 32);
        linearKey(finProp(crossArt, "FIN_L_BEND"), [[0, -8], [31, 8]]);
        linearKey(finProp(crossArt, "FIN_R_BEND"), [[0, 6], [8, 0], [28, -6], [31, -2]]);
        linearKey(finProp(crossArt, "FIN_L_FLEX"), [[0, 0], [16, 0], [31, 4]]);
        var crossBody = makeBody(crossArt, "QA_FIN_CROSS", 32);
        makeReview("QA_FIN_CROSS_REVIEW", crossBody, 32);

        function regComp(name, values) {
            var art = duplicateArt(name + "_ART", 1);
            var comp = makeBody(art, name, 1);
            for (var key in values) bodyProp(comp, key).setValue(values[key]);
            return comp;
        }
        regComp("QA_REG_IDENT", {});
        regComp("QA_REG_MOVE", {BODY_X: 40, BODY_Y: -30});
        regComp("QA_REG_ROT", {BODY_ROTATION: 8});
        regComp("QA_REG_SCALE", {BODY_SCALE: 101});
        regComp("QA_REG_SQUASH", {BODY_SQUASH_AMOUNT: 2});
        regComp("QA_REG_COMBO", {BODY_X: 36, BODY_Y: -24, BODY_ROTATION: -6, BODY_SCALE: 99});

        var target = new File(stage.fsName + "/BlueShark_DancePerformance.aep");
        app.project.save(target);
        say("SAVED " + target.fsName);
        say("BUILD_COMPLETE");
        app.project.close(CloseOptions.DO_NOT_SAVE_CHANGES);
        app.endSuppressDialogs(false);
    } catch (err) {
        try { app.endSuppressDialogs(false); } catch (ignore) {}
        say("ERROR " + err.toString() + " line " + err.line);
        try { app.project.close(CloseOptions.DO_NOT_SAVE_CHANGES); } catch (ignore2) {}
    }
})();
