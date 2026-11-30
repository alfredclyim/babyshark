#target aftereffects
(function () {
    var root = new File($.fileName).parent.parent.parent.fsName;
    var outDir = new Folder(root + "/output/BS01-B02");
    if (!outDir.exists) outDir.create();
    var stage = new Folder(outDir.fsName + "/staging");
    if (!stage.exists) stage.create();
    var stills = new Folder(outDir.fsName + "/stills");
    if (!stills.exists) stills.create();
    $.evalFile(new File(root + "/scripts/after_effects/library_support.jsx"));
    LIB_LOG_PATH = stage.fsName + "/build.log";
    var logFile = new File(LIB_LOG_PATH);
    if (logFile.exists) logFile.remove();

    var FULL_CHANNELS = ["body", "fin_left", "fin_right", "fin_lower", "fin_dorsal", "mouth", "gaze", "blink", "cheerful"];
    var RATE = [0.83, 1.17];
    var FRONT_LIMITS = [
        "Safe musical retiming is 100 to 140 BPM against the 120 BPM native timing.",
        "Blink pulses keep their authored frame length when the tempo changes.",
        "Mouth indexes are hold keys and do not blend.",
        "No front-view tail."
    ];
    var SIDE_LIMITS = [
        "Accepted side-view puppet swim. Not a turn into the front rig.",
        "Tempo comparison was not run on the side puppet.",
        "Instancing duplicates the rear chain and rewrites comp() expressions."
    ];

    function authored(id, display, view, category, timing, channels, mouth, contact, limits, bpm) {
        return {
            id: id,
            display_name: display,
            view: view,
            category: category,
            timing: timing,
            channels: channels,
            mouth_animation: mouth,
            contact_frame: contact,
            limitations: limits,
            native_bpm: bpm,
            transitions: view === "side" ? ["hard_cut"] : ["control_blend", "hard_cut"],
            playback_rate_range: view === "side" ? [1, 1] : RATE
        };
    }

    function expectDuration(action, frames) {
        action.expected_frames = frames;
        return action;
    }

    function faceSlider(art, name) {
        var prop = effectSlider(art, "FACIAL_CONTROL", name);
        if (!prop) throw new Error("Missing face slider " + name + " on " + art.name);
        return prop;
    }

    function finSlider(art, name) {
        var prop = effectSlider(art, "FIN_CONTROL", name);
        if (!prop) throw new Error("Missing fin slider " + name + " on " + art.name);
        return prop;
    }

    function copySliderKeys(src, dst) {
        clearKeys(dst);
        if (!src) return;
        if (src.numKeys === 0) {
            dst.setValue(src.value);
            return;
        }
        for (var i = 1; i <= src.numKeys; i++) {
            dst.setValueAtTime(src.keyTime(i), src.keyValue(i));
            var kind = keyKind(src, i);
            if (kind === "hold") dst.setInterpolationTypeAtKey(i, KeyframeInterpolationType.HOLD, KeyframeInterpolationType.HOLD);
            else if (kind === "linear") dst.setInterpolationTypeAtKey(i, KeyframeInterpolationType.LINEAR, KeyframeInterpolationType.LINEAR);
            else {
                dst.setInterpolationTypeAtKey(i, KeyframeInterpolationType.BEZIER, KeyframeInterpolationType.BEZIER);
                try {
                    var ease = new KeyframeEase(0, 70);
                    dst.setTemporalEaseAtKey(i, [ease], [ease]);
                } catch (err) {}
            }
        }
    }

    function poseOf(body, art, time) {
        function val(comp, layer, name) {
            var prop = effectSlider(comp, layer, name);
            if (!prop) return 0;
            return prop.valueAtTime(time, false);
        }
        var sample = {
            BODY_X: body ? val(body, "BODY_CONTROL", "BODY_X") : 0,
            BODY_Y: body ? val(body, "BODY_CONTROL", "BODY_Y") : 0,
            BODY_ROTATION: body ? val(body, "BODY_CONTROL", "BODY_ROTATION") : 0,
            MOUTH_INDEX: art ? val(art, "FACIAL_CONTROL", "MOUTH_INDEX") : 0,
            EYE_LOOK_X: art ? val(art, "FACIAL_CONTROL", "EYE_LOOK_X") : 0,
            EYE_LOOK_Y: art ? val(art, "FACIAL_CONTROL", "EYE_LOOK_Y") : 0,
            BLINK_BOTH: art ? val(art, "FACIAL_CONTROL", "BLINK_BOTH") : 0,
            FIN_L_ANGLE: art ? val(art, "FIN_CONTROL", "FIN_L_ANGLE") : 0,
            CHEERFUL_EYES: art ? val(art, "FACIAL_CONTROL", "CHEERFUL_EYES") : 0
        };
        var neutral = Math.abs(sample.BODY_X) < 1.5 && Math.abs(sample.BODY_Y) < 1.5 && Math.abs(sample.BODY_ROTATION) < 0.8
            && Math.abs(sample.MOUTH_INDEX) < 0.5 && Math.abs(sample.EYE_LOOK_X) < 0.05 && Math.abs(sample.EYE_LOOK_Y) < 0.05
            && sample.BLINK_BOTH < 5 && Math.abs(sample.FIN_L_ANGLE) < 0.8 && sample.CHEERFUL_EYES < 1;
        var rounded = {};
        for (var key in sample) if (sample.hasOwnProperty(key)) rounded[key] = Math.round(sample[key] * 1000) / 1000;
        rounded.label = neutral ? "neutral" : "mid_pose";
        return rounded;
    }

    function folder(name) {
        for (var i = 1; i <= app.project.numItems; i++) {
            var item = app.project.item(i);
            if (item instanceof FolderItem && item.name === name) return item;
        }
        return app.project.items.addFolder(name);
    }

    function park(item, name) {
        if (!item) return;
        try { item.parentFolder = folder(name); } catch (err) { say("park " + item.name + " " + err.toString()); }
    }

    try {
        app.beginSuppressDialogs();
        say("START version " + app.version);
        if (app.project) {
            var openName = app.project.file ? app.project.file.fsName : "untitled";
            say("discard " + openName + " dirty=" + app.project.dirty + " items=" + app.project.numItems);
            app.project.close(CloseOptions.DO_NOT_SAVE_CHANGES);
        }
        var copy = new File(stage.fsName + "/r4_source_copy.aep");
        if (!copy.exists) throw new Error("Missing R4 copy " + copy.fsName);
        app.open(copy);
        say("opened " + app.project.file.fsName + " items " + app.project.numItems);
        loadFraming(root);
        var sideFile = new File(root + "/output/BS01-A02-R3/BS01-A02-R3_BlueShark.aep");
        var options = new ImportOptions(sideFile);
        options.importAs = ImportAsType.PROJECT;
        app.project.importFile(options);
        say("imported side items " + app.project.numItems);
        requireComp("FULL_CHARACTER");
        requireComp("FIN_PERFORMANCE_MASTER");
        requireComp("DANCE_BASIC_LOOP");
        requireComp("GENTLE_SWIM");
        requireComp("NATURAL_SWIM");
        requireComp("MUSICAL_SWIM");
        var oldGreeting = findComp("FRONT_FIN_GREETING");
        if (oldGreeting) oldGreeting.name = "R3_REVIEW_FRONT_FIN_GREETING";

        var master = requireComp("FIN_PERFORMANCE_MASTER");
        var made = {};

        function neutralBody(id, frames) {
            var art = duplicateArt(master, id + "_ART", frames);
            var body = makeBody(art, id, frames);
            made[id] = {body: body, art: art};
            say("made " + id + " " + frames);
            return art;
        }

        var blink = neutralBody("FACE_BLINK", 15);
        easeKeys(faceSlider(blink, "BLINK_BOTH"), [[0, 0], [3, 0], [7, 100], [12, 0], [14, 0]]);
        var cheerful = neutralBody("FACE_CHEERFUL", 30);
        holdKeys(faceSlider(cheerful, "MOUTH_INDEX"), [[0, 5], [29, 5]]);
        holdKeys(faceSlider(cheerful, "CHEERFUL_EYES"), [[0, 100], [29, 100]]);
        neutralBody("FACE_NEUTRAL", 30);
        var gazes = {FACE_GAZE_LEFT: [-1, 0], FACE_GAZE_RIGHT: [1, 0], FACE_GAZE_UP: [0, -1], FACE_GAZE_DOWN: [0, 1]};
        for (var gazeName in gazes) if (gazes.hasOwnProperty(gazeName)) {
            var gazeArt = neutralBody(gazeName, 20);
            holdKeys(faceSlider(gazeArt, "EYE_LOOK_X"), [[0, gazes[gazeName][0]], [19, gazes[gazeName][0]]]);
            holdKeys(faceSlider(gazeArt, "EYE_LOOK_Y"), [[0, gazes[gazeName][1]], [19, gazes[gazeName][1]]]);
            faceSlider(gazeArt, "EYE_LOOK_AMOUNT").setValue(100);
        }
        var singing = neutralBody("FACE_SINGING_LOOP", 240);
        var singSource = requireComp("DANCE_SINGING_LOOP_ART");
        var faceNames = ["MOUTH_INDEX", "EYE_LOOK_X", "EYE_LOOK_Y", "EYE_LOOK_AMOUNT", "BLINK_BOTH", "BLINK_LEFT", "BLINK_RIGHT", "CHEERFUL_EYES"];
        for (var f = 0; f < faceNames.length; f++) copySliderKeys(effectSlider(singSource, "FACIAL_CONTROL", faceNames[f]), faceSlider(singing, faceNames[f]));

        var idle = neutralBody("FRONT_IDLE", 60);
        var swimArt = duplicateArt(requireComp("FRONT_FIN_SWIM_ART"), "FRONT_SWIM_GENTLE_ART", 240);
        made.FRONT_SWIM_GENTLE = {body: makeBody(swimArt, "FRONT_SWIM_GENTLE", 240), art: swimArt};
        var greetArt = duplicateArt(requireComp("FRONT_FIN_GREETING_ART"), "FRONT_FIN_GREETING_ART", 180);
        made.FRONT_FIN_GREETING = {body: makeBody(greetArt, "FRONT_FIN_GREETING", 180), art: greetArt};
        var liftL = neutralBody("FRONT_FIN_LIFT_LEFT", 45);
        easeKeys(finSlider(liftL, "FIN_L_ANGLE"), [[0, 0], [8, 0], [18, 8], [28, 3], [36, 7], [44, 0]]);
        easeKeys(finSlider(liftL, "FIN_L_BEND"), [[0, 0], [10, 0], [20, 12], [30, 5], [44, 0]]);
        easeKeys(finSlider(liftL, "FIN_L_FLEX"), [[0, 0], [16, 0], [26, 6], [40, 0], [44, 0]]);
        var liftR = neutralBody("FRONT_FIN_LIFT_RIGHT", 45);
        easeKeys(finSlider(liftR, "FIN_R_ANGLE"), [[0, 0], [6, -1.5], [16, 7], [28, 2], [38, 6], [44, 0]]);
        easeKeys(finSlider(liftR, "FIN_R_BEND"), [[0, 0], [8, 0], [18, 10], [30, 3], [44, 0]]);
        easeKeys(finSlider(liftR, "FIN_R_FLEX"), [[0, 0], [14, 0], [24, 5], [36, 1], [44, 0]]);

        var routedArt = 0;
        var routedBody = 0;
        for (var i = 1; i <= app.project.numItems; i++) {
            var item = app.project.item(i);
            if (!(item instanceof CompItem)) continue;
            if (installChannelRouting(item)) routedArt++;
            if (installBodyRouting(item)) routedBody++;
        }
        say("routing art " + routedArt + " body " + routedBody);

        var catalog = [
            expectDuration(authored("FACE_NEUTRAL", "Neutral face", "front", "facial", "loop", ["mouth", "gaze", "blink", "cheerful"], false, 8, ["Holds the tested neutral face. The other five gaze diagonals remain on EYE_LOOK_X and EYE_LOOK_Y."], 120), 30),
            expectDuration(authored("FACE_BLINK", "Blink", "front", "facial", "one_shot", ["blink"], false, 7, ["Uses the dance blink shape, about five frames around the closed peak. Not stretched when retimed."], 120), 15),
            expectDuration(authored("FACE_CHEERFUL", "Cheerful face", "front", "facial", "loop", ["mouth", "cheerful"], true, 10, ["Mouth index 5 is the smile used by the tested greeting. Cheerful eyes use the existing contour crossfade."], 120), 30),
            expectDuration(authored("FACE_GAZE_LEFT", "Gaze left", "front", "facial", "loop", ["gaze"], false, 8, ["Tested gaze preset X=-1, Y=0. Downward gaze still clips the iris."], 120), 20),
            expectDuration(authored("FACE_GAZE_RIGHT", "Gaze right", "front", "facial", "loop", ["gaze"], false, 8, ["Tested gaze preset X=1, Y=0."], 120), 20),
            expectDuration(authored("FACE_GAZE_UP", "Gaze up", "front", "facial", "loop", ["gaze"], false, 8, ["Tested gaze preset X=0, Y=-1."], 120), 20),
            expectDuration(authored("FACE_GAZE_DOWN", "Gaze down", "front", "facial", "loop", ["gaze"], false, 8, ["Tested gaze preset X=0, Y=1. Iris-boundary contact remains."], 120), 20),
            expectDuration(authored("FACE_SINGING_LOOP", "Singing face loop", "front", "facial", "loop", ["mouth", "gaze", "blink", "cheerful"], true, 30, ["Face channels copied from DANCE_SINGING_LOOP. Body and fins stay neutral so this can ride another action."], 120), 240),
            expectDuration(authored("FRONT_IDLE", "Front idle", "front", "swimming", "loop", FULL_CHANNELS, false, 15, ["Neutral body, fins and face. Used to recognise the audience and to settle."], 120), 60),
            expectDuration(authored("FRONT_SWIM_GENTLE", "Front gentle swim", "front", "swimming", "loop", FULL_CHANNELS, false, 40, ["The accepted front fin-swim cycle. Fins are expression-driven and are resampled when baked. No body travel and no tail."], 120), 240),
            expectDuration(authored("FRONT_FIN_GREETING", "Front fin greeting", "front", "fin", "one_shot", FULL_CHANNELS, true, 50, ["The accepted six-second greeting, wrapped in the body rig. Starts and ends neutral."], null), 180),
            expectDuration(authored("FRONT_FIN_LIFT_LEFT", "Lift image-left fin", "front", "fin", "one_shot", FULL_CHANNELS, false, 20, ["Isolated image-left fin wave inside the greeting's tested angle, bend and flex. Other fins hold neutral."], 120), 45),
            expectDuration(authored("FRONT_FIN_LIFT_RIGHT", "Lift image-right fin", "front", "fin", "one_shot", FULL_CHANNELS, false, 18, ["Image-right lift with its own timing, not a mirror. Stays inside the tested fin ranges."], 120), 45),
            expectDuration(authored("SIDE_SWIM_GENTLE", "Side gentle swim", "side", "swimming", "loop", ["swim_deform"], false, 15, SIDE_LIMITS, null), 60),
            expectDuration(authored("SIDE_SWIM_NATURAL", "Side natural swim", "side", "swimming", "loop", ["swim_deform"], false, 15, SIDE_LIMITS, null), 60),
            expectDuration(authored("SIDE_SWIM_MUSICAL", "Side musical swim", "side", "swimming", "loop", ["swim_deform"], false, 15, SIDE_LIMITS, null), 60),
            expectDuration(authored("DANCE_BOUNCE", "Bounce", "front", "dance", "one_shot", FULL_CHANNELS, false, 12, FRONT_LIMITS.concat(["Starts and ends on the neutral pose."]), 120), 30),
            expectDuration(authored("DANCE_SWAY", "Sway", "front", "dance", "one_shot", FULL_CHANNELS, false, 22, FRONT_LIMITS.concat(["Four-beat sway. Starts and ends neutral."]), 120), 60),
            expectDuration(authored("DANCE_LEAN_LEFT", "Lean left", "front", "dance", "one_shot", FULL_CHANNELS, false, 22, FRONT_LIMITS.concat(["Image-left lean. Not a mirror of the right lean."]), 120), 45),
            expectDuration(authored("DANCE_LEAN_RIGHT", "Lean right", "front", "dance", "one_shot", FULL_CHANNELS, false, 20, FRONT_LIMITS.concat(["Different timing from the left lean."]), 120), 45),
            expectDuration(authored("DANCE_FIN_GREETING", "Dance fin greeting", "front", "dance", "one_shot", FULL_CHANNELS, true, 40, FRONT_LIMITS.concat(["Image-left fin wave, small smile, one blink. Returns to neutral."]), 120), 90),
            expectDuration(authored("DANCE_BASIC_LOOP", "Basic dance loop", "front", "dance", "loop", FULL_CHANNELS, false, 12, FRONT_LIMITS.concat(["16 beats. The closing key is at 8.0 seconds so the last displayed frame keeps moving into frame 0."]), 120), 240),
            expectDuration(authored("DANCE_SINGING_LOOP", "Singing dance loop", "front", "dance", "loop", FULL_CHANNELS, true, 45, FRONT_LIMITS.concat(["Uses all seven mouth indexes. Loop point matches the R4 singing loop."]), 120), 240)
        ];

        var actions = [];
        for (var a = 0; a < catalog.length; a++) {
            var spec = catalog[a];
            var source = null;
            var body = null;
            var art = null;
            if (made[spec.id]) {
                body = made[spec.id].body;
                art = made[spec.id].art;
                source = body;
            } else if (spec.view === "side") {
                var sideName = spec.id.replace("SIDE_SWIM_", "") + "_SWIM";
                if (spec.id === "SIDE_SWIM_GENTLE") sideName = "GENTLE_SWIM";
                if (spec.id === "SIDE_SWIM_NATURAL") sideName = "NATURAL_SWIM";
                if (spec.id === "SIDE_SWIM_MUSICAL") sideName = "MUSICAL_SWIM";
                source = requireComp(sideName);
            } else {
                source = requireComp(spec.id);
                body = source;
                art = artFromBody(source);
                if (!art) art = findComp(spec.id + "_ART");
            }
            var frames = Math.round(source.duration * source.frameRate);
            if (frames !== spec.expected_frames) throw new Error(spec.id + " duration " + frames + " expected " + spec.expected_frames);
            var entry = poseOf(body, art, 0);
            var exit = poseOf(body, art, Math.max(0, source.duration - source.frameDuration));
            var loopPoint = poseOf(body, art, source.duration);
            var mouthMoves = false;
            if (art) {
                var mouth = effectSlider(art, "FACIAL_CONTROL", "MOUTH_INDEX");
                if (mouth && mouth.numKeys > 1) {
                    var first = mouth.keyValue(1);
                    for (var k = 2; k <= mouth.numKeys; k++) if (Math.abs(mouth.keyValue(k) - first) > 0.01) mouthMoves = true;
                }
            }
            actions.push({
                id: spec.id,
                display_name: spec.display_name,
                view: spec.view,
                category: spec.category,
                source_composition: source.name,
                art_composition: art ? art.name : null,
                body_composition: body ? body.name : null,
                fps: source.frameRate,
                duration_frames: frames,
                duration_seconds: Math.round(source.duration * 1000) / 1000,
                native_bpm: spec.native_bpm,
                beat_duration_frames: spec.native_bpm ? Math.round(source.frameRate * 60 / spec.native_bpm * 1000) / 1000 : null,
                beat_duration_seconds: spec.native_bpm ? Math.round(60 / spec.native_bpm * 1000) / 1000 : null,
                timing: spec.timing,
                entry_pose: entry.label,
                exit_pose: spec.timing === "loop" ? loopPoint.label : exit.label,
                entry_values: entry,
                exit_values: spec.timing === "loop" ? loopPoint : exit,
                transitions: spec.transitions,
                channels: spec.channels,
                mouth_animation: mouthMoves || spec.mouth_animation,
                playback_rate_range: spec.playback_rate_range,
                limitations: spec.limitations,
                contact_frame: Math.min(spec.contact_frame, frames - 1)
            });
            say("catalog " + spec.id + " " + source.name + " " + frames + "f " + entry.label);
        }

        var manifest = {
            library_version: "BS01-B02",
            fps: 30,
            baseline_bpm: 120,
            frames_per_beat_at_baseline: 15,
            channels: CHANNELS,
            gaze_presets: [
                {name: "up_left", EYE_LOOK_X: -1, EYE_LOOK_Y: -1},
                {name: "up", EYE_LOOK_X: 0, EYE_LOOK_Y: -1},
                {name: "up_right", EYE_LOOK_X: 1, EYE_LOOK_Y: -1},
                {name: "left", EYE_LOOK_X: -1, EYE_LOOK_Y: 0},
                {name: "center", EYE_LOOK_X: 0, EYE_LOOK_Y: 0},
                {name: "right", EYE_LOOK_X: 1, EYE_LOOK_Y: 0},
                {name: "down_left", EYE_LOOK_X: -1, EYE_LOOK_Y: 1},
                {name: "down", EYE_LOOK_X: 0, EYE_LOOK_Y: 1},
                {name: "down_right", EYE_LOOK_X: 1, EYE_LOOK_Y: 1}
            ],
            mouth_indexes: [0, 1, 2, 3, 4, 5, 6],
            limitations: [
                "Front and side rigs stay separate. A view change is a hard cut.",
                "Mouth selection is discrete.",
                "DANCE_PHASE shifts body controls only.",
                "Blink timing is preserved across 100, 120 and 140 BPM instead of being stretched.",
                "Safe front retiming is playback rate 0.83 to 1.17.",
                "Closed-gaze residual, iris contact, fin-root edges and combined bend-plus-flex curvature remain from the accepted rigs."
            ],
            actions: actions
        };
        writeJson(outDir.fsName + "/action_library.json", manifest);
        writeJson(root + "/library/action_library.json", manifest);
        say("manifest " + actions.length);

        function nearly(a, b) { return Math.abs(a - b) < 0.02; }
        function snap(body, art) {
            return {
                mouth: effectSlider(art, "FACIAL_CONTROL", "MOUTH_INDEX").valueAtTime(40 / 30, false),
                gaze: effectSlider(art, "FACIAL_CONTROL", "EYE_LOOK_X").valueAtTime(40 / 30, false),
                body: effectSlider(body, "BODY_CONTROL", "BODY_X").valueAtTime(40 / 30, false),
                fin: effectSlider(art, "FIN_CONTROL", "FIN_L_ANGLE").valueAtTime(40 / 30, false)
            };
        }
        var originalBody = requireComp("DANCE_BASIC_LOOP");
        var originalArt = requireComp("DANCE_BASIC_LOOP_ART");
        var before = snap(originalBody, originalArt);
        var instA = instanceActionByComp(originalBody, "QA_INST_A_");
        var instB = instanceActionByComp(originalBody, "QA_INST_B_");
        var artA = artFromBody(instA.comp);
        var artB = artFromBody(instB.comp);
        function setConstant(prop, value) {
            clearKeys(prop);
            prop.setValue(value);
        }
        setConstant(effectSlider(artA, "FACIAL_CONTROL", "MOUTH_INDEX"), 4);
        setConstant(effectSlider(artA, "FACIAL_CONTROL", "EYE_LOOK_X"), 0.8);
        setConstant(effectSlider(instA.comp, "BODY_CONTROL", "BODY_X"), 30);
        setConstant(effectSlider(artA, "FIN_CONTROL", "FIN_L_ANGLE"), 8);
        var afterA = snap(instA.comp, artA);
        var afterB = snap(instB.comp, artB);
        var afterOriginal = snap(originalBody, originalArt);
        if (!nearly(afterA.mouth, 4) || !nearly(afterA.gaze, 0.8) || !nearly(afterA.body, 30) || !nearly(afterA.fin, 8)) {
            throw new Error("Instance A did not take the edit " + jsonString(afterA));
        }
        if (!nearly(afterB.mouth, before.mouth) || !nearly(afterB.gaze, before.gaze) || !nearly(afterB.body, before.body) || !nearly(afterB.fin, before.fin)) {
            throw new Error("Instance B changed " + jsonString(before) + " -> " + jsonString(afterB));
        }
        if (!nearly(afterOriginal.mouth, before.mouth) || !nearly(afterOriginal.gaze, before.gaze) || !nearly(afterOriginal.body, before.body) || !nearly(afterOriginal.fin, before.fin)) {
            throw new Error("Original library action changed " + jsonString(afterOriginal));
        }
        var sideInst = instanceActionByComp(requireComp("GENTLE_SWIM"), "QA_SIDE_");
        var rearName = sideInst.nameMap.R3_GENTLE_REAR;
        if (!rearName) throw new Error("Side instance did not duplicate R3_GENTLE_REAR");
        var originalAmp = effectSlider(requireComp("R3_GENTLE_REAR"), "SWIM_CONTROL", "TAIL_AMPLITUDE").value;
        effectSlider(requireComp(rearName), "SWIM_CONTROL", "TAIL_AMPLITUDE").setValue(originalAmp + 4);
        var ampNow = effectSlider(requireComp("R3_GENTLE_REAR"), "SWIM_CONTROL", "TAIL_AMPLITUDE").value;
        if (Math.abs(ampNow - originalAmp) > 0.001) throw new Error("Original side amplitude changed");
        var sideExpr = findLayer(sideInst.comp, "ROOT_CONTROL").property("ADBE Transform Group").property("ADBE Position").expression;
        if (sideExpr.indexOf(rearName) < 0 || sideExpr.indexOf('comp("R3_GENTLE_REAR")') >= 0) {
            throw new Error("Side expression was not remapped " + sideExpr);
        }
        say("INSTANCE_OK");
        writeJson(outDir.fsName + "/instance_report.json", {
            before: before,
            instance_a: afterA,
            instance_b: afterB,
            original_after: afterOriginal,
            side_expression_remapped: true,
            side_original_amplitude: originalAmp
        });

        var names = ["00_MASTER_RIGS", "01_ORIGINAL_ART", "02_FACIAL_ACTIONS", "03_SWIMMING_ACTIONS", "04_FIN_ACTIONS", "05_DANCE_ACTIONS", "06_TRANSITIONS", "07_PERFORMANCES", "08_EXPORTS", "09_QA"];
        for (var n = 0; n < names.length; n++) folder(names[n]);

        var reports = [];
        var choreoNames = ["library_showcase.json", "blue_shark_demo_choreography.json", "independent_channels.json", "tempo_comparison.json", "front_side_showcase.json", "transitions.json"];
        for (var c = 0; c < choreoNames.length; c++) {
            var specFile = readJson(root + "/examples/" + choreoNames[c]);
            say("choreo " + specFile.id);
            var built = buildChoreography(specFile, actions);
            reports.push({
                id: specFile.id,
                comp: built.comp.name,
                frames: built.frames,
                fps: built.fps,
                bpm: built.bpm,
                seconds: Math.round(built.frames / built.fps * 1000) / 1000,
                transitions: built.transitions,
                samples: built.samples
            });
            say("built " + built.comp.name + " frames " + built.frames);
        }
        writeJson(outDir.fsName + "/sequence_report.json", {performances: reports});

        var basic = requireComp("DANCE_BASIC_LOOP");
        var gentle = requireComp("GENTLE_SWIM");
        var transparentBasic = app.project.items.addComp("TRANSPARENT_DANCE_BASIC", 1920, 1080, 1, basic.duration, 30);
        frameReview(transparentBasic, basic, "front", 0, Math.round(basic.duration * 30));
        var transparentSide = app.project.items.addComp("TRANSPARENT_SIDE_GENTLE", 1920, 1080, 1, gentle.duration, 30);
        frameReview(transparentSide, gentle, "side", 0, Math.round(gentle.duration * 30));
        var probeNeutral = app.project.items.addComp("PROBE_NEUTRAL", 1920, 1080, 1, 1 / 30, 30);
        addBackground(probeNeutral);
        frameReview(probeNeutral, requireComp("FULL_CHARACTER"), "front", 0, 1);
        var probeLift = app.project.items.addComp("PROBE_LIFT", 1920, 1080, 1, 8, 30);
        addBackground(probeLift);
        frameReview(probeLift, requireComp("DANCE_SINGING_LOOP"), "front", 0, 240);
        var probeSway = app.project.items.addComp("PROBE_SWAY", 1920, 1080, 1, 2, 30);
        addBackground(probeSway);
        frameReview(probeSway, requireComp("DANCE_SWAY"), "front", 0, 60);

        function reviewStill(name, source, frame) {
            var comp = app.project.items.addComp(name, 1920, 1080, 1, source.duration, 30);
            addBackground(comp);
            frameReview(comp, source, "front", 0, Math.round(source.duration * 30));
            saveStill(comp, frame / 30, stills.fsName + "/" + name + ".png");
            park(comp, "09_QA");
        }
        reviewStill("QA_INSTANCE_ORIGINAL", originalBody, 40);
        reviewStill("QA_INSTANCE_A", instA.comp, 40);
        reviewStill("QA_INSTANCE_B", instB.comp, 40);
        saveStill(requireComp("QA_NEUTRAL_MATCH"), 0, stills.fsName + "/neutral_match.png");
        saveStill(gentle, 0, stills.fsName + "/side_gentle_0000.png");
        saveStill(gentle, 30 / 30, stills.fsName + "/side_gentle_0030.png");
        saveStill(gentle, 59 / 30, stills.fsName + "/side_gentle_0059.png");
        saveStill(probeNeutral, 0, stills.fsName + "/probe_neutral.png");
        saveStill(probeLift, 50 / 30, stills.fsName + "/probe_lift.png");
        saveStill(probeSway, 22 / 30, stills.fsName + "/probe_sway.png");

        var exportNames = {
            LIBRARY_SHOWCASE: 1, FRONT_CONTINUOUS_PERFORMANCE: 1, INDEPENDENT_CHANNELS_DEMO: 1,
            TEMPO_COMPARISON: 1, FRONT_SIDE_SHOWCASE: 1, TRANSPARENT_DANCE_BASIC: 1, TRANSPARENT_SIDE_GENTLE: 1,
            TEMPO_100: 1, TEMPO_120: 1, TEMPO_140: 1
        };
        var inventory = [];
        for (var p = 1; p <= app.project.numItems; p++) {
            var projectItem = app.project.item(p);
            if (projectItem instanceof FolderItem) continue;
            if (projectItem instanceof FootageItem) {
                park(projectItem, "01_ORIGINAL_ART");
                continue;
            }
            if (!(projectItem instanceof CompItem)) continue;
            inventory.push(projectItem.name);
            if (exportNames[projectItem.name] || projectItem.name.indexOf("PROBE_") === 0) park(projectItem, "08_EXPORTS");
            else if (projectItem.name.indexOf("TRANSITION_REVIEW") === 0) park(projectItem, "06_TRANSITIONS");
            else if (projectItem.name.indexOf("QA_INST_") === 0 || projectItem.name.indexOf("QA_SIDE_") === 0 || projectItem.name.indexOf("_FULL_CHARACTER") >= 0) park(projectItem, "07_PERFORMANCES");
            else if (projectItem.name.indexOf("FACE_") === 0) park(projectItem, "02_FACIAL_ACTIONS");
            else if (projectItem.name === "FRONT_IDLE" || projectItem.name.indexOf("FRONT_IDLE_") === 0 || projectItem.name.indexOf("FRONT_SWIM_GENTLE") === 0 || projectItem.name === "GENTLE_SWIM" || projectItem.name === "NATURAL_SWIM" || projectItem.name === "MUSICAL_SWIM") park(projectItem, "03_SWIMMING_ACTIONS");
            else if (projectItem.name.indexOf("FRONT_FIN_GREETING") === 0 || projectItem.name.indexOf("FRONT_FIN_LIFT_") === 0) park(projectItem, "04_FIN_ACTIONS");
            else if (projectItem.name.indexOf("DANCE_") === 0 || projectItem.name.indexOf("BODY_TEST") === 0) park(projectItem, "05_DANCE_ACTIONS");
            else if (projectItem.name === "FULL_CHARACTER" || projectItem.name === "FIN_PERFORMANCE_MASTER" || projectItem.name.indexOf("R3_") === 0 || projectItem.name.indexOf("R2_") === 0) park(projectItem, "00_MASTER_RIGS");
            else if (projectItem.parentFolder === app.project.rootFolder) park(projectItem, "09_QA");
        }
        writeJson(outDir.fsName + "/comp_inventory.json", {compositions: inventory});
        var target = new File(outDir.fsName + "/BlueShark_AnimationLibrary.aep");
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
