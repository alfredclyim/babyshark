// Shared helpers for the Blue Shark animation library.
// ExtendScript, ES3. The build and timeline scripts evalFile this.
var LIB_LOG_PATH = null;
var FRAME = {
    frontScale: 86,
    frontAnchor: [1800, 1200],
    frontPosition: [960, 640],
    background: [0.9137, 0.9137, 0.902],
    sideFraction: 0.75,
    sideTarget: 0.7
};
var REST = [1804, 1332];
var BODY_ANCHOR = [1204, 932];
var CHANNELS = {
    body: {layer: "BODY_CONTROL", where: "body", props: ["BODY_X", "BODY_Y", "BODY_ROTATION", "BODY_SCALE", "BODY_SQUASH_AMOUNT"]},
    fin_left: {layer: "FIN_CONTROL", where: "art", props: ["FIN_L_ANGLE", "FIN_L_BEND", "FIN_L_FLEX"]},
    fin_right: {layer: "FIN_CONTROL", where: "art", props: ["FIN_R_ANGLE", "FIN_R_BEND", "FIN_R_FLEX"]},
    fin_lower: {layer: "FIN_CONTROL", where: "art", props: ["LOWER_FIN_L", "LOWER_FIN_R"]},
    fin_dorsal: {layer: "FIN_CONTROL", where: "art", props: ["DORSAL_SWAY"]},
    mouth: {layer: "FACIAL_CONTROL", where: "art", props: ["MOUTH_INDEX"], discrete: true},
    gaze: {layer: "FACIAL_CONTROL", where: "art", props: ["EYE_LOOK_X", "EYE_LOOK_Y", "EYE_LOOK_AMOUNT"]},
    blink: {layer: "FACIAL_CONTROL", where: "art", props: ["BLINK_BOTH", "BLINK_LEFT", "BLINK_RIGHT"], blink: true},
    cheerful: {layer: "FACIAL_CONTROL", where: "art", props: ["CHEERFUL_EYES"]}
};
var BLENDABLE = {body: 1, fin_left: 1, fin_right: 1, fin_lower: 1, fin_dorsal: 1, gaze: 1};

function say(message) {
    if (!LIB_LOG_PATH) {
        $.writeln(message);
        return;
    }
    var handle = new File(LIB_LOG_PATH);
    handle.encoding = "UTF-8";
    handle.open("a");
    handle.writeln(new Date().toString() + " " + message);
    handle.close();
}

function readJson(path) {
    var handle = new File(path);
    if (!handle.exists) throw new Error("Missing JSON " + path);
    handle.encoding = "UTF-8";
    if (!handle.open("r")) throw new Error("Cannot read " + path);
    var text = handle.read();
    handle.close();
    if (text.length && text.charCodeAt(0) === 65279) text = text.substring(1);
    // eval inside a function is unreliable in ExtendScript. Evaluate from a file instead.
    var temp = new File("/tmp/bs01_json_" + (new Date().getTime()) + "_" + Math.floor(Math.random() * 100000) + ".jsx");
    temp.encoding = "UTF-8";
    if (!temp.open("w")) throw new Error("Cannot write JSON eval file " + temp.fsName);
    temp.write("var BS01_JSON_PARSED = (" + text + ");\n");
    temp.close();
    try {
        $.evalFile(temp);
    } catch (err) {
        throw new Error("json eval " + path + " line " + err.line + " " + err.toString());
    }
    try { temp.remove(); } catch (ignore) {}
    if (typeof BS01_JSON_PARSED === "undefined") throw new Error("json eval produced no value " + path);
    return BS01_JSON_PARSED;
}

function jsonString(value) {
    if (value === null || value === undefined) return "null";
    var kind = typeof value;
    if (kind === "number") {
        if (isNaN(value) || value === Infinity || value === -Infinity) return "null";
        var rounded = Math.round(value * 1000000) / 1000000;
        return String(rounded);
    }
    if (kind === "boolean") return value ? "true" : "false";
    if (kind === "string") {
        return '"' + value.replace(/\\/g, "\\\\").replace(/"/g, '\\"').replace(/\r/g, "\\r").replace(/\n/g, "\\n") + '"';
    }
    if (value instanceof Array) {
        var items = [];
        for (var i = 0; i < value.length; i++) items.push(jsonString(value[i]));
        return "[" + items.join(",") + "]";
    }
    var keys = [];
    for (var key in value) if (value.hasOwnProperty(key)) keys.push(key);
    var parts = [];
    for (var k = 0; k < keys.length; k++) parts.push(jsonString(keys[k]) + ":" + jsonString(value[keys[k]]));
    return "{" + parts.join(",") + "}";
}

function writeJson(path, value) {
    var handle = new File(path);
    handle.encoding = "UTF-8";
    if (!handle.open("w")) throw new Error("Cannot write " + path);
    handle.write(jsonString(value));
    handle.close();
}

function loadFraming(root) {
    try {
        var data = readJson(root + "/library/framing.json");
        if (data.front_scale) FRAME.frontScale = data.front_scale;
        if (data.front_anchor) FRAME.frontAnchor = data.front_anchor;
        if (data.front_position) FRAME.frontPosition = data.front_position;
        if (data.background) FRAME.background = data.background;
        if (data.side_character_fraction) FRAME.sideFraction = data.side_character_fraction;
        if (data.side_target_width_fraction) FRAME.sideTarget = data.side_target_width_fraction;
        say("framing scale " + FRAME.frontScale + " pos " + FRAME.frontPosition[0] + "," + FRAME.frontPosition[1]);
    } catch (err) {
        say("framing default " + err.toString() + " line " + err.line + " path " + root);
    }
}

function findComp(name) {
    for (var i = 1; i <= app.project.numItems; i++) {
        var item = app.project.item(i);
        if (item instanceof CompItem && item.name === name) return item;
    }
    return null;
}

function requireComp(name) {
    var comp = findComp(name);
    if (!comp) throw new Error("Missing comp " + name);
    return comp;
}

function uniqueName(base) {
    var name = base;
    var n = 2;
    while (findComp(name)) {
        name = base + "_" + n;
        n++;
    }
    return name;
}

function findLayer(comp, name) {
    for (var i = 1; i <= comp.numLayers; i++) {
        if (comp.layer(i).name === name) return comp.layer(i);
    }
    return null;
}

function findEffect(layer, name) {
    var effects = layer.property("ADBE Effect Parade");
    if (!effects) return null;
    for (var i = 1; i <= effects.numProperties; i++) {
        if (effects.property(i).name === name) return effects.property(i);
    }
    return null;
}

function addSlider(group, name, value) {
    var prop = group.addProperty("ADBE Slider Control");
    prop.name = name;
    prop.property(1).setValue(value);
    return prop.property(1);
}

function ensureSlider(layer, name, value) {
    var existing = findEffect(layer, name);
    if (existing) return existing.property(1);
    return addSlider(layer.property("ADBE Effect Parade"), name, value);
}

function effectSlider(comp, layerName, effectName) {
    var layer = findLayer(comp, layerName);
    if (!layer) return null;
    var effect = findEffect(layer, effectName);
    if (!effect) return null;
    return effect.property(1);
}

function layerSource(layer) {
    try {
        if (layer.nullLayer) return null;
        return layer.source;
    } catch (err) {
        return null;
    }
}

function remapExpressions(comp, nameMap) {
    var oldNames = [];
    for (var oldName in nameMap) if (nameMap.hasOwnProperty(oldName)) oldNames.push(oldName);
    oldNames.sort(function (a, b) { return b.length - a.length; });
    function rewrite(expression) {
        var next = expression;
        for (var i = 0; i < oldNames.length; i++) {
            var oldName = oldNames[i];
            var newer = nameMap[oldName];
            if (!newer || newer === oldName) continue;
            next = next.split('comp("' + oldName + '")').join('comp("' + newer + '")');
            next = next.split("comp('" + oldName + "')").join("comp('" + newer + "')");
        }
        return next;
    }
    function walk(prop) {
        try {
            if (prop.expression && prop.expression.length) {
                var updated = rewrite(prop.expression);
                if (updated !== prop.expression) prop.expression = updated;
            }
        } catch (err) {}
        var count = 0;
        try { count = prop.numProperties; } catch (err2) { count = 0; }
        for (var i = 1; i <= count; i++) {
            try { walk(prop.property(i)); } catch (err3) {}
        }
    }
    for (var layerIndex = 1; layerIndex <= comp.numLayers; layerIndex++) walk(comp.layer(layerIndex));
}

function deepDuplicate(comp, prefix, map, nameMap) {
    if (map[comp.id]) return map[comp.id];
    say("duplicate " + comp.name);
    var copy = comp.duplicate();
    copy.name = uniqueName(prefix + comp.name);
    map[comp.id] = copy;
    nameMap[comp.name] = copy.name;
    for (var i = 1; i <= copy.numLayers; i++) {
        var source = layerSource(copy.layer(i));
        if (source && (source instanceof CompItem)) {
            var nested = deepDuplicate(source, prefix, map, nameMap);
            copy.layer(i).replaceSource(nested, false);
        }
    }
    return copy;
}

function instanceActionByComp(comp, prefix) {
    var map = {};
    var nameMap = {};
    var copy = deepDuplicate(comp, prefix, map, nameMap);
    for (var id in map) if (map.hasOwnProperty(id)) remapExpressions(map[id], nameMap);
    return {comp: copy, map: map, nameMap: nameMap};
}

function bodyExpression(kind) {
    var common = 'var c=thisComp.layer("BODY_CONTROL");var use=c.effect("USE_BODY_OVERRIDE")("Slider").value;';
    if (kind === "position") {
        return common
            + 'var x;var y;'
            + 'if(use>=0.5){x=clamp(c.effect("BODY_X_OVERRIDE")("Slider").value,-80,80);y=clamp(c.effect("BODY_Y_OVERRIDE")("Slider").value,-90,40);}'
            + 'else{var intensity=clamp(c.effect("DANCE_INTENSITY")("Slider").value,0,100)/100;var phase=c.effect("DANCE_PHASE")("Slider").value/30;var t=time+phase;'
            + 'x=clamp(c.effect("BODY_X")("Slider").valueAtTime(t),-80,80)*intensity;'
            + 'y=clamp(c.effect("BODY_Y")("Slider").valueAtTime(t),-90,40)*intensity;}'
            + '[' + REST[0] + '+x,' + REST[1] + '+y];';
    }
    if (kind === "rotation") {
        return common
            + 'if(use>=0.5) clamp(c.effect("BODY_ROTATION_OVERRIDE")("Slider").value,-12,12);'
            + 'else {var intensity=clamp(c.effect("DANCE_INTENSITY")("Slider").value,0,100)/100;var phase=c.effect("DANCE_PHASE")("Slider").value/30;'
            + 'clamp(c.effect("BODY_ROTATION")("Slider").valueAtTime(time+phase),-12,12)*intensity;}';
    }
    return common
        + 'if(use>=0.5){var sc=clamp(c.effect("BODY_SCALE_OVERRIDE")("Slider").value,96,104);var squash=clamp(c.effect("BODY_SQUASH_OVERRIDE")("Slider").value,-2,2)/100;[sc*(1-squash),sc*(1+squash)];}'
        + 'else {var intensity=clamp(c.effect("DANCE_INTENSITY")("Slider").value,0,100)/100;var phase=c.effect("DANCE_PHASE")("Slider").value/30;var t=time+phase;'
        + 'var sc2=clamp(c.effect("BODY_SCALE")("Slider").valueAtTime(t),96,104);var scEff=100+(sc2-100)*intensity;'
        + 'var squash2=clamp(c.effect("BODY_SQUASH_AMOUNT")("Slider").valueAtTime(t)*intensity,-2,2)/100;[scEff*(1-squash2),scEff*(1+squash2)];}';
}

function installBodyRouting(comp) {
    var shark = findLayer(comp, "SHARK_RIG");
    var control = findLayer(comp, "BODY_CONTROL");
    if (!shark || !control) return false;
    ensureSlider(control, "USE_BODY_OVERRIDE", 0);
    ensureSlider(control, "BODY_X_OVERRIDE", 0);
    ensureSlider(control, "BODY_Y_OVERRIDE", 0);
    ensureSlider(control, "BODY_ROTATION_OVERRIDE", 0);
    ensureSlider(control, "BODY_SCALE_OVERRIDE", 100);
    ensureSlider(control, "BODY_SQUASH_OVERRIDE", 0);
    var transform = shark.property("ADBE Transform Group");
    transform.property("ADBE Position").expression = bodyExpression("position");
    transform.property("ADBE Rotate Z").expression = bodyExpression("rotation");
    transform.property("ADBE Scale").expression = bodyExpression("scale");
    var positionError = transform.property("ADBE Position").expressionError;
    var rotationError = transform.property("ADBE Rotate Z").expressionError;
    var scaleError = transform.property("ADBE Scale").expressionError;
    if (positionError || rotationError || scaleError) {
        throw new Error("Body expression " + comp.name + " pos=" + positionError + " rot=" + rotationError + " scale=" + scaleError);
    }
    return true;
}

function routeExpression(useName, overrideName, discrete) {
    var read = 'var p=r.effect("' + overrideName + '")("Slider");var n=p.numKeys;var v=p.value;'
        + 'if(n>0){var i=p.nearestKey(time).index;if(p.key(i).time>time+0.0001&&i>1)i--;v=p.key(i).value;}';
    if (discrete) read += "v=Math.round(clamp(v,0,6));";
    return 'var BS01_ROUTE=1;var r=thisComp.layer("CHANNEL_ROUTING");'
        + 'if(r.effect("' + useName + '")("Slider").value<0.5) value;'
        + "else {" + read + "v;}";
}

function installChannelRouting(comp) {
    if (!findLayer(comp, "FACIAL_CONTROL") && !findLayer(comp, "FIN_CONTROL")) return false;
    if (findLayer(comp, "CHANNEL_ROUTING")) return false;
    var duration = comp.duration;
    var routing = comp.layers.addNull();
    routing.name = "CHANNEL_ROUTING";
    routing.guideLayer = true;
    routing.startTime = 0;
    routing.inPoint = 0;
    routing.outPoint = duration;
    var switches = [
        ["USE_MOUTH", 0], ["MOUTH_OVERRIDE", 0],
        ["USE_GAZE", 0], ["GAZE_X_OVERRIDE", 0], ["GAZE_Y_OVERRIDE", 0], ["GAZE_AMOUNT_OVERRIDE", 100],
        ["USE_BLINK", 0], ["BLINK_BOTH_OVERRIDE", 0], ["BLINK_LEFT_OVERRIDE", 0], ["BLINK_RIGHT_OVERRIDE", 0],
        ["USE_CHEERFUL", 0], ["CHEERFUL_OVERRIDE", 0],
        ["USE_FIN_L", 0], ["FIN_L_ANGLE_OVERRIDE", 0], ["FIN_L_BEND_OVERRIDE", 0], ["FIN_L_FLEX_OVERRIDE", 0],
        ["USE_FIN_R", 0], ["FIN_R_ANGLE_OVERRIDE", 0], ["FIN_R_BEND_OVERRIDE", 0], ["FIN_R_FLEX_OVERRIDE", 0],
        ["USE_FIN_LOWER", 0], ["LOWER_L_OVERRIDE", 0], ["LOWER_R_OVERRIDE", 0],
        ["USE_FIN_DORSAL", 0], ["DORSAL_OVERRIDE", 0]
    ];
    for (var i = 0; i < switches.length; i++) ensureSlider(routing, switches[i][0], switches[i][1]);
    var routes = [
        ["FACIAL_CONTROL", "MOUTH_INDEX", "USE_MOUTH", "MOUTH_OVERRIDE", true],
        ["FACIAL_CONTROL", "EYE_LOOK_X", "USE_GAZE", "GAZE_X_OVERRIDE", false],
        ["FACIAL_CONTROL", "EYE_LOOK_Y", "USE_GAZE", "GAZE_Y_OVERRIDE", false],
        ["FACIAL_CONTROL", "EYE_LOOK_AMOUNT", "USE_GAZE", "GAZE_AMOUNT_OVERRIDE", false],
        ["FACIAL_CONTROL", "BLINK_BOTH", "USE_BLINK", "BLINK_BOTH_OVERRIDE", false],
        ["FACIAL_CONTROL", "BLINK_LEFT", "USE_BLINK", "BLINK_LEFT_OVERRIDE", false],
        ["FACIAL_CONTROL", "BLINK_RIGHT", "USE_BLINK", "BLINK_RIGHT_OVERRIDE", false],
        ["FACIAL_CONTROL", "CHEERFUL_EYES", "USE_CHEERFUL", "CHEERFUL_OVERRIDE", false],
        ["FIN_CONTROL", "FIN_L_ANGLE", "USE_FIN_L", "FIN_L_ANGLE_OVERRIDE", false],
        ["FIN_CONTROL", "FIN_L_BEND", "USE_FIN_L", "FIN_L_BEND_OVERRIDE", false],
        ["FIN_CONTROL", "FIN_L_FLEX", "USE_FIN_L", "FIN_L_FLEX_OVERRIDE", false],
        ["FIN_CONTROL", "FIN_R_ANGLE", "USE_FIN_R", "FIN_R_ANGLE_OVERRIDE", false],
        ["FIN_CONTROL", "FIN_R_BEND", "USE_FIN_R", "FIN_R_BEND_OVERRIDE", false],
        ["FIN_CONTROL", "FIN_R_FLEX", "USE_FIN_R", "FIN_R_FLEX_OVERRIDE", false],
        ["FIN_CONTROL", "LOWER_FIN_L", "USE_FIN_LOWER", "LOWER_L_OVERRIDE", false],
        ["FIN_CONTROL", "LOWER_FIN_R", "USE_FIN_LOWER", "LOWER_R_OVERRIDE", false],
        ["FIN_CONTROL", "DORSAL_SWAY", "USE_FIN_DORSAL", "DORSAL_OVERRIDE", false]
    ];
    for (var r = 0; r < routes.length; r++) {
        var spec = routes[r];
        var slider = effectSlider(comp, spec[0], spec[1]);
        if (!slider) continue;
        var existing = "";
        try { existing = slider.expression || ""; } catch (err) { existing = ""; }
        if (existing.length && existing.indexOf("BS01_ROUTE") < 0) {
            say("route skip expression " + comp.name + " " + spec[1]);
            continue;
        }
        slider.expression = routeExpression(spec[2], spec[3], spec[4]);
        if (slider.expressionError) throw new Error("Route expression " + comp.name + " " + spec[1] + " " + slider.expressionError);
    }
    routing.moveToBeginning();
    return true;
}

function duplicateArt(master, name, frames) {
    var art = master.duplicate();
    art.name = uniqueName(name);
    art.resolutionFactor = [1, 1];
    var duration = frames / 30;
    art.duration = duration;
    for (var i = 1; i <= art.numLayers; i++) {
        art.layer(i).inPoint = 0;
        try { art.layer(i).outPoint = duration; } catch (err) {}
    }
    return art;
}

function makeBody(art, name, frames) {
    var duration = frames / 30;
    var comp = app.project.items.addComp(uniqueName(name), 3600, 2400, 1, duration, 30);
    comp.resolutionFactor = [1, 1];
    var control = comp.layers.addNull();
    control.name = "BODY_CONTROL";
    control.guideLayer = true;
    control.startTime = 0;
    control.inPoint = 0;
    control.outPoint = duration;
    var effects = control.property("ADBE Effect Parade");
    addSlider(effects, "BODY_X", 0);
    addSlider(effects, "BODY_Y", 0);
    addSlider(effects, "BODY_ROTATION", 0);
    addSlider(effects, "BODY_SCALE", 100);
    addSlider(effects, "BODY_SQUASH_AMOUNT", 0);
    addSlider(effects, "DANCE_INTENSITY", 100);
    addSlider(effects, "DANCE_PHASE", 0);
    var shark = comp.layers.add(art);
    shark.name = "SHARK_RIG";
    shark.startTime = 0;
    shark.inPoint = 0;
    shark.outPoint = duration;
    shark.motionBlur = false;
    shark.collapseTransformation = false;
    shark.quality = LayerQuality.BEST;
    var transform = shark.property("ADBE Transform Group");
    transform.property("ADBE Anchor Point").setValue(BODY_ANCHOR);
    installBodyRouting(comp);
    control.moveToBeginning();
    return comp;
}

function clearKeys(prop) {
    while (prop.numKeys) prop.removeKey(1);
}

function easeKeys(prop, frames) {
    clearKeys(prop);
    var count = 0;
    var last = -99999;
    for (var i = 0; i < frames.length; i++) {
        if (frames[i][0] === last) continue;
        last = frames[i][0];
        prop.setValueAtTime(frames[i][0] / 30, frames[i][1]);
        count++;
        prop.setInterpolationTypeAtKey(count, KeyframeInterpolationType.BEZIER, KeyframeInterpolationType.BEZIER);
        var ease = new KeyframeEase(0, 70);
        try { prop.setTemporalEaseAtKey(count, [ease], [ease]); } catch (err) {}
    }
}

function holdKeys(prop, frames) {
    clearKeys(prop);
    for (var i = 0; i < frames.length; i++) {
        prop.setValueAtTime(frames[i][0] / 30, frames[i][1]);
        prop.setInterpolationTypeAtKey(i + 1, KeyframeInterpolationType.HOLD, KeyframeInterpolationType.HOLD);
    }
}

function markBeats(comp, bpm) {
    var tempo = bpm || 120;
    var frame = 0;
    var beat = 0;
    var limit = Math.round(comp.duration * comp.frameRate);
    while (frame <= limit) {
        var time = frame / comp.frameRate;
        if (time > comp.duration) break;
        try { comp.markerProperty.setValueAtTime(Math.min(time, Math.max(0, comp.duration - 0.001)), new MarkerValue("beat " + beat)); } catch (err) {}
        beat++;
        var next = Math.round(beat * comp.frameRate * 60 / tempo);
        if (next <= frame) next = frame + 1;
        frame = next;
    }
}

function beatFrame(beat, bpm, fps) {
    return Math.round(beat * fps * 60 / bpm);
}

function sideScaleFor(comp) {
    var fraction = FRAME.sideFraction;
    if (comp.width > 1600) fraction = 0.55;
    var scale = 100 * (FRAME.sideTarget * 1920 / fraction) / comp.width;
    var height = comp.height * scale / 100;
    if (height > 980) scale = scale * (980 / height);
    return Math.round(scale * 100) / 100;
}

function placeCharacter(comp, source, view) {
    var layer = comp.layers.add(source);
    layer.name = view === "side" ? "CHARACTER_SIDE" : "CHARACTER";
    layer.motionBlur = false;
    layer.collapseTransformation = false;
    layer.quality = LayerQuality.BEST;
    var transform = layer.property("ADBE Transform Group");
    if (view === "side") {
        var scale = sideScaleFor(source);
        transform.property("ADBE Anchor Point").setValue([source.width / 2, source.height / 2]);
        transform.property("ADBE Position").setValue([960, 540]);
        transform.property("ADBE Scale").setValue([scale, scale]);
        say("side scale " + source.name + " " + scale);
    } else {
        transform.property("ADBE Anchor Point").setValue(FRAME.frontAnchor);
        transform.property("ADBE Position").setValue(FRAME.frontPosition);
        transform.property("ADBE Scale").setValue([FRAME.frontScale, FRAME.frontScale]);
    }
    return layer;
}

function addBackground(comp) {
    var solid = comp.layers.addSolid(FRAME.background, "REVIEW_BACKGROUND", comp.width, comp.height, 1, comp.duration);
    solid.moveToEnd();
    return solid;
}

function addLabel(comp, text, startFrame, endFrame, row) {
    try {
        var layer = comp.layers.addText(text);
        layer.name = "LABEL " + text;
        layer.startTime = 0;
        layer.inPoint = startFrame / comp.frameRate;
        layer.outPoint = Math.max(layer.inPoint + comp.frameDuration, endFrame / comp.frameRate);
        var document = layer.property("ADBE Text Properties").property("ADBE Text Document");
        var value = document.value;
        value.text = text;
        value.fontSize = 36;
        value.fillColor = [0.12, 0.16, 0.22];
        try { value.justification = ParagraphJustification.LEFT_JUSTIFY; } catch (err) {}
        document.setValue(value);
        var line = row || 0;
        layer.property("ADBE Transform Group").property("ADBE Position").setValue([48, 64 + line * 44]);
    } catch (err2) {
        say("label skip " + text + " " + err2.toString());
    }
}

function labelRows(events) {
    var rows = [];
    for (var i = 0; i < events.length; i++) {
        var start = events[i].start_frame;
        var end = start + events[i].duration_frames;
        var row = 0;
        var open = false;
        while (!open) {
            open = true;
            for (var j = 0; j < i; j++) {
                if (rows[j] !== row) continue;
                var otherStart = events[j].start_frame;
                var otherEnd = otherStart + events[j].duration_frames;
                if (otherStart < end && start < otherEnd) {
                    row++;
                    open = false;
                    break;
                }
            }
        }
        rows.push(row);
    }
    return rows;
}

function addBeatPip(comp, bpm) {
    var pip = comp.layers.addSolid([0.15, 0.2, 0.28], "BEAT_PIP", 26, 26, 1, comp.duration);
    pip.property("ADBE Transform Group").property("ADBE Position").setValue([36, 120]);
    var opacity = pip.property("ADBE Transform Group").property("ADBE Opacity");
    var frame = 0;
    var beat = 0;
    var limit = Math.round(comp.duration * comp.frameRate);
    while (frame < limit) {
        opacity.setValueAtTime(frame / comp.frameRate, 100);
        opacity.setInterpolationTypeAtKey(opacity.numKeys, KeyframeInterpolationType.HOLD, KeyframeInterpolationType.HOLD);
        var off = Math.min(limit, frame + 2);
        opacity.setValueAtTime(off / comp.frameRate, 0);
        opacity.setInterpolationTypeAtKey(opacity.numKeys, KeyframeInterpolationType.HOLD, KeyframeInterpolationType.HOLD);
        beat++;
        var next = Math.round(beat * comp.frameRate * 60 / bpm);
        if (next <= frame) next = frame + 1;
        frame = next;
    }
}

function waitForFile(path, minimum) {
    var handle = new File(path);
    var started = new Date().getTime();
    var last = -1;
    var stable = 0;
    while (new Date().getTime() - started < 180000) {
        if (handle.exists) {
            handle.open("r");
            var size = handle.length;
            handle.close();
            if (size > minimum && size === last) {
                stable++;
                if (stable >= 2) return size;
            } else stable = 0;
            last = size;
        }
        $.sleep(400);
    }
    throw new Error("Timeout waiting for " + path);
}

function saveStill(comp, time, path) {
    var file = new File(path);
    if (file.exists) file.remove();
    comp.saveFrameToPng(time, file);
    var size = waitForFile(path, 500);
    say("still " + path + " " + size);
    return size;
}

function artFromBody(body) {
    if (!body) return null;
    var shark = findLayer(body, "SHARK_RIG");
    if (!shark) return null;
    var source = layerSource(shark);
    if (source && (source instanceof CompItem)) return source;
    return null;
}

function lookupAction(catalog, id) {
    for (var i = 0; i < catalog.length; i++) if (catalog[i].id === id) return catalog[i];
    throw new Error("Unknown action " + id);
}

function resolveRig(action) {
    var body = action.body_composition ? findComp(action.body_composition) : null;
    var art = action.art_composition ? findComp(action.art_composition) : null;
    if (!art && body) art = artFromBody(body);
    if (!body && action.source_composition) body = findComp(action.source_composition);
    return {body: body, art: art, source: findComp(action.source_composition)};
}

function keyKind(prop, index) {
    try {
        var kind = prop.keyOutInterpolationType(index);
        if (kind === KeyframeInterpolationType.HOLD) return "hold";
        if (kind === KeyframeInterpolationType.LINEAR) return "linear";
    } catch (err) {}
    return "ease";
}

function putKey(prop, time, value, kind) {
    if (time < -0.0005) return;
    prop.setValueAtTime(time, value);
    var index = 1;
    var best = 999;
    for (var i = 1; i <= prop.numKeys; i++) {
        var delta = Math.abs(prop.keyTime(i) - time);
        if (delta < best) {
            best = delta;
            index = i;
        }
    }
    if (kind === "hold") prop.setInterpolationTypeAtKey(index, KeyframeInterpolationType.HOLD, KeyframeInterpolationType.HOLD);
    else if (kind === "linear") prop.setInterpolationTypeAtKey(index, KeyframeInterpolationType.LINEAR, KeyframeInterpolationType.LINEAR);
    else {
        prop.setInterpolationTypeAtKey(index, KeyframeInterpolationType.BEZIER, KeyframeInterpolationType.BEZIER);
        try {
            var ease = new KeyframeEase(0, 66);
            prop.setTemporalEaseAtKey(index, [ease], [ease]);
        } catch (err) {}
    }
}

function hasOwnExpression(prop) {
    try {
        return prop.expression && prop.expression.length && prop.expression.indexOf("BS01_ROUTE") < 0 && prop.expressionEnabled !== false;
    } catch (err) {
        return false;
    }
}

function findBlinkPulses(prop, srcFrames) {
    var pulses = [];
    if (prop.numKeys > 0 && !hasOwnExpression(prop)) {
        for (var i = 1; i <= prop.numKeys; i++) {
            if (prop.keyValue(i) < 50) continue;
            var prevValue = i > 1 ? prop.keyValue(i - 1) : 0;
            var nextValue = i < prop.numKeys ? prop.keyValue(i + 1) : 0;
            if (prevValue >= 50 || nextValue >= 50) continue;
            pulses.push({
                start: i > 1 ? prop.keyTime(i - 1) * 30 : prop.keyTime(i) * 30,
                peak: prop.keyTime(i) * 30,
                end: i < prop.numKeys ? prop.keyTime(i + 1) * 30 : prop.keyTime(i) * 30,
                peakVal: prop.keyValue(i)
            });
        }
        return pulses;
    }
    var active = false;
    var start = 0;
    var peak = 0;
    var peakVal = 0;
    for (var frame = 0; frame <= srcFrames; frame++) {
        var value = prop.valueAtTime(frame / 30, false);
        if (!active && value > 20) {
            active = true;
            start = frame;
            peak = frame;
            peakVal = value;
        } else if (active && value >= peakVal) {
            peak = frame;
            peakVal = value;
        }
        if (active && (value < 20 || frame === srcFrames)) {
            pulses.push({start: start, peak: peak, end: frame, peakVal: peakVal});
            active = false;
        }
    }
    return pulses;
}

function writeBlinkChannel(src, dst, destStart, destDur, rate, repeats, srcFrames, sourceOffset) {
    if (sourceOffset === undefined || sourceOffset === null) sourceOffset = 0;
    putKey(dst, destStart / 30, 0, "hold");
    var pulses = findBlinkPulses(src, srcFrames);
    for (var rep = 0; rep < repeats; rep++) {
        var offset = destStart + rep * (srcFrames / rate);
        for (var p = 0; p < pulses.length; p++) {
            var pulse = pulses[p];
            if (pulse.end < sourceOffset) continue;
            var peak = offset + (pulse.peak - sourceOffset) / rate;
            var openA = peak - (pulse.peak - pulse.start);
            var openB = peak + (pulse.end - pulse.peak);
            if (openB < destStart || openA > destStart + destDur) continue;
            putKey(dst, openA / 30, 0, "ease");
            putKey(dst, peak / 30, pulse.peakVal, "ease");
            putKey(dst, openB / 30, 0, "ease");
        }
    }
}

function writeCopiedChannel(src, dst, destStart, destDur, rate, repeats, srcFrames, discrete, blink, sourceOffset) {
    if (sourceOffset === undefined || sourceOffset === null) sourceOffset = 0;
    if (!src) {
        putKey(dst, destStart / 30, 0, "hold");
        return;
    }
    var retimed = Math.abs(rate - 1) > 0.02;
    if (blink && retimed) {
        writeBlinkChannel(src, dst, destStart, destDur, rate, repeats, srcFrames, sourceOffset);
        return;
    }
    if (hasOwnExpression(src) && src.numKeys === 0) {
        for (var rep = 0; rep < repeats; rep++) {
            var cycle = srcFrames / rate;
            var cycleStart = destStart + rep * cycle;
            var cycleEnd = Math.min(destStart + destDur, cycleStart + cycle);
            var steps = Math.max(1, Math.round((cycleEnd - cycleStart) / 2));
            for (var step = 0; step <= steps; step++) {
                var local = (cycleEnd - cycleStart) * step / steps;
                var sourceFrame = Math.min(srcFrames, sourceOffset + local * rate);
                var sample = src.valueAtTime(sourceFrame / 30, false);
                putKey(dst, (cycleStart + local) / 30, Math.round(sample * 1000) / 1000, "linear");
            }
        }
        return;
    }
    if (src.numKeys === 0) {
        var constant = src.value;
        if (discrete) constant = Math.round(constant);
        putKey(dst, destStart / 30, constant, "hold");
        return;
    }
    for (var copy = 0; copy < repeats; copy++) {
        var cycleFrames = srcFrames / rate;
        var base = destStart + copy * cycleFrames;
        if (base >= destStart + destDur - 0.01) break;
        for (var keyIndex = 1; keyIndex <= src.numKeys; keyIndex++) {
            var sourceFrame = src.keyTime(keyIndex) * 30;
            if (sourceFrame + 0.01 < sourceOffset) continue;
            var destFrame = base + (sourceFrame - sourceOffset) / rate;
            if (destFrame < destStart - 0.01 || destFrame > destStart + destDur + 0.05) continue;
            var keyValue = src.keyValue(keyIndex);
            var kind = discrete ? "hold" : keyKind(src, keyIndex);
            if (discrete) keyValue = Math.round(Math.max(0, Math.min(6, keyValue)));
            putKey(dst, destFrame / 30, keyValue, kind);
        }
    }
}

function planPlay(event, action) {
    var src = action.duration_frames;
    var dest = event.duration_frames;
    var rate = event.playback_rate;
    var repeats = event.repeats;
    if (rate === undefined || rate === null) {
        if (repeats) rate = (repeats * src) / dest;
        else rate = 1;
    }
    if (!repeats) {
        if (Math.abs(rate - 1) < 0.0001 && action.timing === "loop" && dest > src + 0.01) repeats = Math.ceil(dest / src - 1e-6);
        else repeats = 1;
    }
    return {rate: rate, repeats: repeats};
}

function eventChannels(event, action) {
    var owned = event.channels || action.channels;
    var list = [];
    for (var i = 0; i < owned.length; i++) {
        var name = owned[i];
        if (!CHANNELS[name]) continue;
        var allowed = false;
        for (var j = 0; j < action.channels.length; j++) if (action.channels[j] === name) allowed = true;
        if (allowed) list.push(name);
    }
    if (event.channel_overrides) {
        for (var key in event.channel_overrides) if (event.channel_overrides.hasOwnProperty(key) && CHANNELS[key]) list.push(key);
    }
    var unique = [];
    for (var n = 0; n < list.length; n++) {
        var seen = false;
        for (var m = 0; m < unique.length; m++) if (unique[m] === list[n]) seen = true;
        if (!seen) unique.push(list[n]);
    }
    return unique;
}

function channelOverridden(event, name) {
    return event.channel_overrides && event.channel_overrides.hasOwnProperty(name);
}

function writeOverride(rig, channelName, override, destStart) {
    var spec = CHANNELS[channelName];
    var keys = override.keys || [];
    var interp = override.interp || (spec.discrete || spec.blink ? "hold" : "ease");
    for (var i = 0; i < keys.length; i++) {
        var frame = keys[i][0];
        var raw = keys[i][1];
        for (var q = 0; q < spec.props.length; q++) {
            var propName = spec.props[q];
            var value = null;
            if (typeof raw === "number") {
                if (spec.props.length === 1) value = raw;
            } else if (raw && raw.hasOwnProperty(propName)) value = raw[propName];
            if (value === null || value === undefined) continue;
            if (spec.discrete) value = Math.round(Math.max(0, Math.min(6, value)));
            var target = effectSlider(spec.where === "art" ? rig.art : rig.body, spec.layer, propName);
            if (target) putKey(target, (destStart + frame) / 30, value, interp);
        }
    }
}

function checkOverlaps(spans) {
    for (var i = 0; i < spans.length; i++) {
        for (var j = i + 1; j < spans.length; j++) {
            if (spans[i].channel !== spans[j].channel) continue;
            if (spans[i].end <= spans[j].start || spans[j].end <= spans[i].start) continue;
            throw new Error("Channel overlap " + spans[i].channel + " " + spans[i].id + " / " + spans[j].id);
        }
    }
}

function extendComp(comp, frames) {
    var duration = frames / comp.frameRate;
    if (comp.duration < duration) comp.duration = duration;
    for (var i = 1; i <= comp.numLayers; i++) {
        try { comp.layer(i).outPoint = Math.max(comp.layer(i).outPoint, duration); } catch (err) {}
    }
}

function sampleRig(rig, frame) {
    var names = ["BODY_X", "BODY_Y", "BODY_ROTATION", "BODY_SCALE", "BODY_SQUASH_AMOUNT", "MOUTH_INDEX", "EYE_LOOK_X", "EYE_LOOK_Y", "BLINK_BOTH", "FIN_L_ANGLE", "FIN_R_ANGLE", "CHEERFUL_EYES", "DANCE_INTENSITY"];
    var sample = {frame: frame};
    for (var i = 0; i < names.length; i++) {
        var prop = effectSlider(rig.body, "BODY_CONTROL", names[i]);
        if (!prop) prop = effectSlider(rig.art, "FACIAL_CONTROL", names[i]);
        if (!prop) prop = effectSlider(rig.art, "FIN_CONTROL", names[i]);
        if (!prop) continue;
        sample[names[i]] = Math.round(prop.valueAtTime(frame / 30, false) * 1000) / 1000;
    }
    return sample;
}

function blendEvent(rig, event, written) {
    if (event.transition_in !== "control_blend" || event.start_frame <= 0) return;
    var blendFrames;
    if (event.transition_frames !== undefined && event.transition_frames !== null) {
        blendFrames = Math.round(event.transition_frames);
        if (blendFrames < 1) blendFrames = 1;
    } else {
        blendFrames = Math.max(4, Math.round((event.transition_beats || 1) * event.fps * 60 / event.bpm));
    }
    if (blendFrames > event.duration_frames * 0.45) blendFrames = Math.max(4, Math.floor(event.duration_frames * 0.45));
    for (var c = 0; c < written.length; c++) {
        if (!BLENDABLE[written[c]]) continue;
        var spec = CHANNELS[written[c]];
        for (var p = 0; p < spec.props.length; p++) {
            var prop = effectSlider(spec.where === "art" ? rig.art : rig.body, spec.layer, spec.props[p]);
            if (!prop) continue;
            var exitValue = prop.valueAtTime((event.start_frame - 1) / event.fps, false);
            var incoming = [];
            for (var f = 0; f < blendFrames; f++) incoming.push(prop.valueAtTime((event.start_frame + f) / event.fps, false));
            for (var w = 0; w < blendFrames; w++) {
                var u = (w + 1) / blendFrames;
                u = u * u * (3 - 2 * u);
                putKey(prop, (event.start_frame + w) / event.fps, Math.round((exitValue * (1 - u) + incoming[w] * u) * 1000) / 1000, "linear");
            }
        }
    }
}

function resetSlider(comp, layerName, propName, value) {
    var prop = effectSlider(comp, layerName, propName);
    if (!prop) return null;
    clearKeys(prop);
    prop.setValue(value);
    return prop;
}

function resetRequestedChannels(rig, names) {
    // Only the dance pilot sets this. Older callers leave inherited keys alone.
    for (var i = 0; i < names.length; i++) {
        var channelSpec = CHANNELS[names[i]];
        if (!channelSpec) continue;
        var comp = channelSpec.where === "art" ? rig.art : rig.body;
        for (var p = 0; p < channelSpec.props.length; p++) {
            var propName = channelSpec.props[p];
            var value = propName === "BODY_SCALE" ? 100 : 0;
            resetSlider(comp, channelSpec.layer, propName, value);
        }
    }
    resetSlider(rig.body, "BODY_CONTROL", "DANCE_PHASE", 0);
    resetSlider(rig.body, "BODY_CONTROL", "DANCE_INTENSITY", 100);
    resetSlider(rig.body, "BODY_CONTROL", "USE_BODY_OVERRIDE", 0);
    var switches = ["USE_MOUTH", "USE_GAZE", "USE_BLINK", "USE_CHEERFUL", "USE_FIN_L", "USE_FIN_R", "USE_FIN_LOWER", "USE_FIN_DORSAL"];
    for (var s = 0; s < switches.length; s++) resetSlider(rig.art, "CHANNEL_ROUTING", switches[s], 0);
}

function prepareRig(prefix, frames) {
    var master = requireComp("FULL_CHARACTER");
    var inst = instanceActionByComp(master, prefix);
    var body = inst.comp;
    var art = artFromBody(body);
    if (!art) throw new Error("Instance has no art " + prefix);
    extendComp(art, frames);
    extendComp(body, frames);
    body.duration = frames / 30;
    art.duration = frames / 30;
    return {body: body, art: art};
}

function hasExplicitSpan(source) {
    return source.start_frame !== undefined && source.start_frame !== null
        && source.duration_frames !== undefined && source.duration_frames !== null;
}

function eventSpan(source, bpm, fps) {
    if (hasExplicitSpan(source)) {
        var explicitStart = source.start_frame;
        var explicitDuration = source.duration_frames;
        if (!(explicitDuration > 0)) throw new Error("Empty event " + (source.action_id || ""));
        return {start: explicitStart, end: explicitStart + explicitDuration};
    }
    var beatStart = beatFrame(source.start_beat, bpm, fps);
    var beatEnd = beatFrame(source.start_beat + source.duration_beats, bpm, fps);
    if (beatEnd <= beatStart) throw new Error("Empty event " + (source.action_id || ""));
    return {start: beatStart, end: beatEnd};
}

function markFrameList(comp, frames) {
    for (var i = 0; i < frames.length; i++) {
        var frame = frames[i];
        if (frame < 0) continue;
        var time = frame / comp.frameRate;
        if (time > comp.duration) continue;
        try { comp.markerProperty.setValueAtTime(Math.min(time, Math.max(0, comp.duration - 0.001)), new MarkerValue("beat " + i)); } catch (err) {}
    }
}

function addBeatFlashFrames(comp, frames) {
    var pip = comp.layers.addSolid([0.15, 0.2, 0.28], "BEAT_PIP", 26, 26, 1, comp.duration);
    pip.property("ADBE Transform Group").property("ADBE Position").setValue([36, 120]);
    var opacity = pip.property("ADBE Transform Group").property("ADBE Opacity");
    opacity.setValueAtTime(0, 0);
    opacity.setInterpolationTypeAtKey(opacity.numKeys, KeyframeInterpolationType.HOLD, KeyframeInterpolationType.HOLD);
    var limit = Math.round(comp.duration * comp.frameRate);
    for (var i = 0; i < frames.length; i++) {
        var frame = frames[i];
        if (frame < 0 || frame >= limit) continue;
        opacity.setValueAtTime(frame / comp.frameRate, 100);
        opacity.setInterpolationTypeAtKey(opacity.numKeys, KeyframeInterpolationType.HOLD, KeyframeInterpolationType.HOLD);
        var off = Math.min(limit, frame + 2);
        opacity.setValueAtTime(off / comp.frameRate, 0);
        opacity.setInterpolationTypeAtKey(opacity.numKeys, KeyframeInterpolationType.HOLD, KeyframeInterpolationType.HOLD);
    }
}

function restFace(rig) {
    var mouth = effectSlider(rig.art, "FACIAL_CONTROL", "MOUTH_INDEX");
    if (!mouth) throw new Error("MOUTH_INDEX missing");
    clearKeys(mouth);
    putKey(mouth, 0, 0, "hold");
    var cheerful = effectSlider(rig.art, "FACIAL_CONTROL", "CHEERFUL_EYES");
    if (cheerful) {
        clearKeys(cheerful);
        putKey(cheerful, 0, 0, "hold");
    }
    var useMouth = effectSlider(rig.art, "CHANNEL_ROUTING", "USE_MOUTH");
    if (useMouth) {
        clearKeys(useMouth);
        putKey(useMouth, 0, 0, "hold");
    }
    var useCheer = effectSlider(rig.art, "CHANNEL_ROUTING", "USE_CHEERFUL");
    if (useCheer) {
        clearKeys(useCheer);
        putKey(useCheer, 0, 0, "hold");
    }
}

function buildFrontRig(spec, catalog) {
    var fps = spec.fps || 30;
    var bpm = spec.bpm || 120;
    var events = [];
    var endBeat = 0;
    for (var i = 0; i < spec.events.length; i++) {
        var source = spec.events[i];
        var action = lookupAction(catalog, source.action_id);
        if (action.view !== "front") throw new Error("Front rig cannot bake side action " + action.id);
        var span = eventSpan(source, bpm, fps);
        if (!hasExplicitSpan(source) && source.start_beat + source.duration_beats > endBeat) endBeat = source.start_beat + source.duration_beats;
        var copy = {};
        for (var key in source) if (source.hasOwnProperty(key)) copy[key] = source[key];
        copy.action = action;
        copy.start_frame = span.start;
        copy.duration_frames = span.end - span.start;
        copy.fps = fps;
        copy.bpm = bpm;
        events.push(copy);
    }
    var total = spec.duration_frames ? spec.duration_frames : beatFrame(endBeat, bpm, fps);
    if (spec.duration_frames) {
        for (var guard = 0; guard < events.length; guard++) {
            var eventEnd = events[guard].start_frame + events[guard].duration_frames;
            if (eventEnd > spec.duration_frames + 0.001) {
                throw new Error("Event ends after duration " + events[guard].action.id + " " + eventEnd);
            }
        }
    }
    var spans = [];
    for (var e = 0; e < events.length; e++) {
        var names = eventChannels(events[e], events[e].action);
        events[e].write_channels = names;
        for (var c = 0; c < names.length; c++) {
            spans.push({channel: names[c], start: events[e].start_frame, end: events[e].start_frame + events[e].duration_frames, id: events[e].action.id + "@" + events[e].start_beat});
        }
    }
    checkOverlaps(spans);
    var rig = prepareRig(spec.id + "_", total);
    if (spec.clear_channels && spec.clear_channels.length) resetRequestedChannels(rig, spec.clear_channels);
    for (var ev = 0; ev < events.length; ev++) {
        var item = events[ev];
        var play = planPlay(item, item.action);
        var resolved = resolveRig(item.action);
        say("event " + spec.id + " " + item.action.id + " @" + item.start_frame + " x" + play.rate + " rep " + play.repeats);
        if (item.intensity !== undefined && item.intensity !== null) {
            var intensity = effectSlider(rig.body, "BODY_CONTROL", "DANCE_INTENSITY");
            if (intensity) putKey(intensity, item.start_frame / fps, item.intensity, "hold");
        }
        for (var ch = 0; ch < item.write_channels.length; ch++) {
            var channel = item.write_channels[ch];
            if (channelOverridden(item, channel)) {
                writeOverride(rig, channel, item.channel_overrides[channel], item.start_frame);
                continue;
            }
            var channelSpec = CHANNELS[channel];
            for (var p = 0; p < channelSpec.props.length; p++) {
                var sourceProp = effectSlider(channelSpec.where === "art" ? resolved.art : resolved.body, channelSpec.layer, channelSpec.props[p]);
                var destProp = effectSlider(channelSpec.where === "art" ? rig.art : rig.body, channelSpec.layer, channelSpec.props[p]);
                if (!destProp) throw new Error("Missing dest " + channelSpec.props[p]);
                writeCopiedChannel(sourceProp, destProp, item.start_frame, item.duration_frames, play.rate, play.repeats, item.action.duration_frames, !!channelSpec.discrete, !!channelSpec.blink, item.source_frame || 0);
            }
        }
    }
    for (var blendIndex = 0; blendIndex < events.length; blendIndex++) blendEvent(rig, events[blendIndex], events[blendIndex].write_channels);
    if (spec.rest_mouth) restFace(rig);
    if (spec.beat_flash_frames && spec.beat_flash_frames.length) markFrameList(rig.body, spec.beat_flash_frames);
    else markBeats(rig.body, bpm);
    var transitions = [];
    for (var t = 0; t < events.length; t++) {
        if (t === 0) continue;
        transitions.push({
            frame: events[t].start_frame,
            from: events[t - 1].action.id,
            to: events[t].action.id,
            type: events[t].transition_in || "hard_cut",
            beats: events[t].transition_beats || 0
        });
    }
    var samples = [];
    for (var beat = 0; beat <= endBeat; beat++) {
        var frame = beatFrame(beat, bpm, fps);
        if (frame >= total) frame = total - 1;
        samples.push(sampleRig(rig, frame));
    }
    return {rig: rig, frames: total, fps: fps, bpm: bpm, transitions: transitions, samples: samples, events: events};
}

function frameReview(comp, source, view, startFrame, durationFrames) {
    var layer = placeCharacter(comp, source, view);
    layer.startTime = startFrame / comp.frameRate;
    layer.inPoint = startFrame / comp.frameRate;
    layer.outPoint = (startFrame + durationFrames) / comp.frameRate;
    return layer;
}

function buildSequence(spec, catalog) {
    var fps = spec.fps || 30;
    var cursor = 0;
    var placed = [];
    for (var i = 0; i < spec.events.length; i++) {
        var event = spec.events[i];
        var action = lookupAction(catalog, event.action_id);
        var frames = event.duration_frames;
        if (!frames && event.duration_beats) frames = beatFrame(event.duration_beats, event.bpm || spec.bpm || 120, fps);
        if (!frames) frames = action.duration_frames;
        if (frames > action.duration_frames) frames = action.duration_frames;
        placed.push({action: action, start: cursor, frames: frames, label: event.label || action.display_name});
        cursor += frames;
    }
    var comp = app.project.items.addComp(uniqueName(spec.id), 1920, 1080, 1, cursor / fps, fps);
    if (spec.background !== false) addBackground(comp);
    for (var p = 0; p < placed.length; p++) {
        var source = requireComp(placed[p].action.source_composition);
        frameReview(comp, source, placed[p].action.view, placed[p].start, placed[p].frames);
        if (spec.review_labels !== false) addLabel(comp, placed[p].label, placed[p].start, placed[p].start + placed[p].frames);
    }
    if (spec.beat_pip) addBeatPip(comp, spec.bpm || 120);
    markBeats(comp, spec.bpm || 120);
    var transitions = [];
    for (var t = 1; t < placed.length; t++) {
        transitions.push({frame: placed[t].start, from: placed[t - 1].action.id, to: placed[t].action.id, type: "hard_cut", beats: 0});
    }
    return {comp: comp, frames: cursor, fps: fps, bpm: spec.bpm || 120, transitions: transitions, samples: [], events: placed};
}

function attachReview(name, rig, frames, fps, bpm, labels, events, pip) {
    var comp = app.project.items.addComp(uniqueName(name), 1920, 1080, 1, frames / fps, fps);
    addBackground(comp);
    frameReview(comp, rig.body, "front", 0, frames);
    if (labels) {
        var rows = labelRows(events);
        for (var i = 0; i < events.length; i++) {
            var label = events[i].label || events[i].action.display_name || events[i].action.id;
            addLabel(comp, label, events[i].start_frame, events[i].start_frame + events[i].duration_frames, rows[i]);
        }
    }
    if (pip) addBeatPip(comp, bpm);
    markBeats(comp, bpm);
    var characters = 0;
    for (var layer = 1; layer <= comp.numLayers; layer++) if (comp.layer(layer).name === "CHARACTER") characters++;
    if (characters !== 1) throw new Error(name + " character layers " + characters);
    return comp;
}

function buildChoreography(spec, catalog) {
    if (spec.mode === "sequence") return buildSequence(spec, catalog);
    if (spec.mode === "segments") {
        var pieces = [];
        var total = 0;
        for (var i = 0; i < spec.segments.length; i++) {
            var segment = spec.segments[i];
            segment.mode = "front_rig";
            segment.fps = segment.fps || spec.fps || 30;
            var built = buildFrontRig(segment, catalog);
            var review = attachReview(segment.id, built.rig, built.frames, built.fps, built.bpm, false, built.events, false);
            pieces.push({built: built, review: review, label: segment.label || segment.id});
            total += built.frames;
        }
        var parent = app.project.items.addComp(uniqueName(spec.id), 1920, 1080, 1, total / (spec.fps || 30), spec.fps || 30);
        addBackground(parent);
        var cursor = 0;
        var transitions = [];
        var samples = [];
        for (var p = 0; p < pieces.length; p++) {
            var layer = parent.layers.add(pieces[p].review);
            layer.name = "SEGMENT";
            layer.startTime = cursor / parent.frameRate;
            layer.collapseTransformation = false;
            layer.outPoint = (cursor + pieces[p].built.frames) / parent.frameRate;
            if (spec.review_labels !== false) addLabel(parent, pieces[p].label, cursor, cursor + pieces[p].built.frames);
            addBeatPipOnRange(parent, pieces[p].built.bpm, cursor, pieces[p].built.frames);
            for (var s = 0; s < pieces[p].built.samples.length; s++) {
                var sample = pieces[p].built.samples[s];
                sample.frame = sample.frame + cursor;
                sample.segment = pieces[p].label;
                samples.push(sample);
            }
            if (p > 0) transitions.push({frame: cursor, from: pieces[p - 1].label, to: pieces[p].label, type: "hard_cut", beats: 0});
            cursor += pieces[p].built.frames;
        }
        return {comp: parent, frames: total, fps: spec.fps || 30, bpm: 0, transitions: transitions, samples: samples, events: pieces};
    }
    var front = buildFrontRig(spec, catalog);
    var flash = spec.beat_flash_frames && spec.beat_flash_frames.length;
    var comp = attachReview(spec.id, front.rig, front.frames, front.fps, front.bpm, spec.review_labels !== false, front.events, !!spec.beat_pip && !flash);
    if (flash) addBeatFlashFrames(comp, spec.beat_flash_frames);
    return {comp: comp, frames: front.frames, fps: front.fps, bpm: front.bpm, transitions: front.transitions, samples: front.samples, events: front.events, rig: front.rig};
}

function addBeatPipOnRange(comp, bpm, startFrame, durationFrames) {
    var pip = comp.layers.addSolid([0.15, 0.2, 0.28], "BEAT_PIP", 26, 26, 1, comp.duration);
    pip.property("ADBE Transform Group").property("ADBE Position").setValue([36, 120]);
    pip.startTime = 0;
    pip.inPoint = startFrame / comp.frameRate;
    pip.outPoint = (startFrame + durationFrames) / comp.frameRate;
    var opacity = pip.property("ADBE Transform Group").property("ADBE Opacity");
    var local = 0;
    var beat = 0;
    while (local < durationFrames) {
        opacity.setValueAtTime((startFrame + local) / comp.frameRate, 100);
        opacity.setInterpolationTypeAtKey(opacity.numKeys, KeyframeInterpolationType.HOLD, KeyframeInterpolationType.HOLD);
        var off = Math.min(durationFrames, local + 2);
        opacity.setValueAtTime((startFrame + off) / comp.frameRate, 0);
        opacity.setInterpolationTypeAtKey(opacity.numKeys, KeyframeInterpolationType.HOLD, KeyframeInterpolationType.HOLD);
        beat++;
        var next = Math.round(beat * comp.frameRate * 60 / bpm);
        if (next <= local) next = local + 1;
        local = next;
    }
}

function applyFramingTo(comp) {
    for (var i = 1; i <= comp.numLayers; i++) {
        var layer = comp.layer(i);
        if (layer.name !== "CHARACTER" && layer.name !== "CHARACTER_SIDE") continue;
        var source = layerSource(layer);
        var transform = layer.property("ADBE Transform Group");
        if (layer.name === "CHARACTER_SIDE" && source) {
            var scale = sideScaleFor(source);
            transform.property("ADBE Anchor Point").setValue([source.width / 2, source.height / 2]);
            transform.property("ADBE Position").setValue([960, 540]);
            transform.property("ADBE Scale").setValue([scale, scale]);
        } else {
            transform.property("ADBE Anchor Point").setValue(FRAME.frontAnchor);
            transform.property("ADBE Position").setValue(FRAME.frontPosition);
            transform.property("ADBE Scale").setValue([FRAME.frontScale, FRAME.frontScale]);
        }
    }
}
