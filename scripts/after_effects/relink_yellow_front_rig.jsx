#target aftereffects
// Yellow front rig session. This replaces the old in-place relink.
// The old script read /tmp/y01a-reloc/request.json and saved spec.project
// in place, so a temporary footage directory could be written into a
// production AEP. This script does not read that file.
//
// Write output/yellow_front_job.json and run this file. input_project and
// output_project must be different paths. A production save is refused when
// any footage path, including a resolved symlink, is under /tmp, /var/folders,
// Trash, or a staging directory.
(function () {
    var root = new File($.fileName).parent.parent.parent.fsName;
    var jobFile = new File(root + "/output/yellow_front_job.json");
    if (!jobFile.exists) {
        throw new Error("Refusing the old in-place relink. Write output/yellow_front_job.json with distinct input_project and output_project paths.");
    }
    jobFile.encoding = "UTF-8";
    jobFile.open("r");
    var spec = eval("(" + jobFile.read() + ")");
    jobFile.close();
    jobFile.remove();
    if (!spec.log) throw new Error("job is missing log");
    var logf = new File(spec.log);
    logf.encoding = "UTF-8";
    logf.lineFeed = "unix";
    function say(message) {
        logf.open("a");
        logf.writeln(message);
        logf.close();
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
        var trimmed = lower;
        while (trimmed.length > 1 && trimmed.charAt(trimmed.length - 1) === "/") {
            trimmed = trimmed.substring(0, trimmed.length - 1);
        }
        var exact = ["/tmp", "/private/tmp", "/var/tmp", "/private/var/tmp"];
        var roots = ["/tmp/", "/private/tmp/", "/var/tmp/", "/private/var/tmp/", "/var/folders/", "/private/var/folders/"];
        var i;
        for (i = 0; i < exact.length; i++) if (trimmed === exact[i]) return true;
        for (i = 0; i < roots.length; i++) if (lower.indexOf(roots[i]) === 0) return true;
        var parts = text.split("/");
        for (i = 0; i < parts.length; i++) {
            var name = parts[i].toLowerCase();
            if (name === "trash" || name === ".trash") return true;
            if (name === "staging") return true;
            if (name.length >= 8 && name.substring(name.length - 8) === ".staging") return true;
        }
        return false;
    }
    function inside(child, parent) {
        var c = String(child);
        var p = String(parent);
        if (c === p) return true;
        if (p.charAt(p.length - 1) !== "/") p = p + "/";
        return c.indexOf(p) === 0;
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
    function alphaName(item) {
        try {
            var mode = item.mainSource.alphaMode;
            if (mode === AlphaMode.STRAIGHT) return "straight";
            if (mode === AlphaMode.PREMUL) return "premul";
            if (mode === AlphaMode.IGNORE) return "ignore";
            return "mode" + mode;
        } catch (err) {
            return "none";
        }
    }
    function qualityName(layer) {
        try {
            if (layer.quality === LayerQuality.BEST) return "best";
            if (layer.quality === LayerQuality.DRAFT) return "draft";
            if (layer.quality === LayerQuality.WIREFRAME) return "wireframe";
        } catch (err) {}
        return "unknown";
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
    function inventory() {
        var paths = [];
        var missing = 0;
        for (var i = 1; i <= app.project.numItems; i++) {
            var item = app.project.item(i);
            if (!(item instanceof FootageItem) || !item.file) continue;
            var exists = item.file.exists ? 1 : 0;
            var miss = item.footageMissing ? 1 : 0;
            if (miss || !exists) missing++;
            say("FOOTAGE name=" + item.name + " missing=" + miss + " exists=" + exists + " w=" + item.width + " h=" + item.height + " alpha=" + alphaName(item) + " path=" + item.file.fsName);
            paths.push(item.file.fsName);
        }
        say("FOOTAGE_COUNT missing=" + missing + " items=" + paths.length);
        return {paths: paths, missing: missing};
    }
    function logComp(name) {
        var comp;
        try { comp = findComp(name); } catch (err) { say("COMP missing " + name); return; }
        var res = "";
        try { res = comp.resolutionFactor[0] + "x" + comp.resolutionFactor[1]; } catch (err2) { res = "?"; }
        say("COMP name=" + comp.name + " w=" + comp.width + " h=" + comp.height + " fps=" + comp.frameRate + " res=" + res);
        for (var i = 1; i <= comp.numLayers; i++) {
            var layer = comp.layer(i);
            say("LAYER comp=" + comp.name + " name=" + layer.name + " enabled=" + (layer.enabled ? 1 : 0) + " quality=" + qualityName(layer));
        }
    }
    function assertLinksSafe(footagePaths) {
        if (!spec.input_project || !spec.output_project || !spec.footage_dir) throw new Error("missing relink paths");
        var input = new File(spec.input_project);
        var output = new File(spec.output_project);
        if (input.fsName === output.fsName) throw new Error("input and output AEP paths must differ");
        var protectedPaths = spec.protected_outputs || [];
        var p;
        for (p = 0; p < protectedPaths.length; p++) {
            if (output.fsName === new File(protectedPaths[p]).fsName) throw new Error("refusing to overwrite a protected project");
        }
        var temp = isTemporary(spec.footage_dir) || isTemporary(output.fsName);
        for (p = 0; p < footagePaths.length; p++) if (isTemporary(footagePaths[p])) temp = true;
        if (!temp) return;
        if (spec.relocation_test !== true) throw new Error("temporary footage or output is not allowed for a production relink");
        if (!spec.isolated_test_root || !inside(output.fsName, spec.isolated_test_root)) throw new Error("relocation output is not inside the isolated root");
        var roots = spec.production_roots || [];
        for (p = 0; p < roots.length; p++) {
            if (inside(output.fsName, roots[p]) || inside(spec.isolated_test_root, roots[p])) {
                throw new Error("relocation test must not write into a production directory");
            }
        }
    }
    function renderOne(request) {
        var comp = findComp(request.comp);
        var undoLayers = [];
        var undoSliders = [];
        try {
            var disables = request.disable || [];
            var i;
            for (i = 0; i < disables.length; i++) {
                var host = findComp(disables[i].comp);
                var layer = findLayer(host, disables[i].layer);
                undoLayers.push({layer: layer, enabled: layer.enabled});
                layer.enabled = false;
            }
            var sliders = request.sliders || [];
            for (i = 0; i < sliders.length; i++) {
                var control = findLayer(findComp(sliders[i].comp), sliders[i].control);
                var effect = control.property("ADBE Effect Parade").property(sliders[i].name);
                if (!effect) throw new Error("missing slider " + sliders[i].name);
                var prop = effect.property(1);
                undoSliders.push({prop: prop, value: prop.value});
                prop.setValue(sliders[i].value);
            }
            var file = new File(request.file);
            if (file.parent && !file.parent.exists) file.parent.create();
            comp.saveFrameToPng(request.frame / comp.frameRate, file);
            waitForFile(file);
            say("RENDER comp=" + comp.name + " frame=" + request.frame + " bytes=" + file.length + " path=" + file.fsName);
        } finally {
            var u;
            for (u = 0; u < undoLayers.length; u++) undoLayers[u].layer.enabled = undoLayers[u].enabled;
            for (u = 0; u < undoSliders.length; u++) undoSliders[u].prop.setValue(undoSliders[u].value);
        }
    }
    function renderList(frames) {
        var list = frames || [];
        for (var i = 0; i < list.length; i++) renderOne(list[i]);
    }
    function renderRange(range) {
        if (!range) return;
        var comp = findComp(range.comp);
        var folder = new Folder(range.dir);
        if (!folder.exists) folder.create();
        var prefix = range.prefix || "frame_";
        for (var frame = range.start; frame < range.end; frame++) {
            var file = new File(folder.fsName + "/" + prefix + pad(frame) + ".png");
            comp.saveFrameToPng(frame / comp.frameRate, file);
            waitForFile(file);
            if (frame % 30 === 0) say("RENDER comp=" + comp.name + " frame=" + frame + " bytes=" + file.length);
        }
        say("RENDER_RANGE " + range.start + " " + range.end);
    }
    function logNamedComps() {
        var names = spec.comp_names || ["YB_ART_MASTER", "YB_DEMO_RIG", "YB_FRONT_NEUTRAL", "YB_FRONT_DEMO"];
        for (var i = 0; i < names.length; i++) logComp(names[i]);
    }
    function refuseTemporaryFootage(found) {
        var i;
        if (found.missing > 0) throw new Error("missing footage " + found.missing);
        for (i = 0; i < found.paths.length; i++) {
            if (isTemporary(found.paths[i])) throw new Error("temporary footage " + found.paths[i]);
        }
    }
    try {
        app.beginSuppressDialogs();
        say("START action=" + spec.action + " ae=" + app.version);
        assertNoUnsavedWork();
        if (spec.action === "relink") {
            var input = new File(spec.input_project);
            if (!input.exists) throw new Error("missing input " + input.fsName);
            try { app.project.close(CloseOptions.DO_NOT_SAVE_CHANGES); } catch (closeErr) { say("close " + closeErr); }
            app.open(input);
            say("OPENED " + input.fsName);
            var dir = String(spec.footage_dir);
            if (dir.charAt(dir.length - 1) !== "/") dir += "/";
            var replaced = 0;
            for (var i = 1; i <= app.project.numItems; i++) {
                var item = app.project.item(i);
                if (!(item instanceof FootageItem) || !item.file) continue;
                var replacement = new File(dir + item.file.name);
                if (!replacement.exists) throw new Error("missing replacement " + replacement.fsName);
                item.replace(replacement);
                replaced++;
            }
            say("REPLACED " + replaced);
            var found = inventory();
            assertLinksSafe(found.paths);
            if (found.missing > 0) throw new Error("missing footage " + found.missing);
            var output = new File(spec.output_project);
            if (output.parent && !output.parent.exists) output.parent.create();
            app.project.save(output);
            say("SAVED " + output.fsName);
            logNamedComps();
            renderList(spec.frames);
            renderRange(spec.frame_range);
            app.project.close(CloseOptions.DO_NOT_SAVE_CHANGES);
            say("CLOSED " + output.fsName);
            say("COMPLETE");
        } else if (spec.action === "render" || spec.action === "gate") {
            var projects = spec.projects;
            if (!projects) projects = [{path: spec.input_project, frames: spec.frames, frame_range: spec.frame_range}];
            for (var n = 0; n < projects.length; n++) {
                assertNoUnsavedWork();
                var projectFile = new File(projects[n].path);
                if (!projectFile.exists) throw new Error("missing project " + projectFile.fsName);
                try { app.project.close(CloseOptions.DO_NOT_SAVE_CHANGES); } catch (closeErr2) {}
                app.open(projectFile);
                say("OPENED " + projectFile.fsName);
                var opened = inventory();
                refuseTemporaryFootage(opened);
                logNamedComps();
                renderList(projects[n].frames);
                renderRange(projects[n].frame_range || spec.frame_range);
                app.project.close(CloseOptions.DO_NOT_SAVE_CHANGES);
                say("CLOSED " + projectFile.fsName);
            }
            say("COMPLETE");
        } else {
            throw new Error("unknown action " + spec.action);
        }
    } catch (err) {
        var lineNo = "";
        try { lineNo = String(err.line); } catch (lineErr) { lineNo = "?"; }
        say("ERROR " + err.toString() + " line " + lineNo);
        var message = String(err);
        if (message.indexOf("unsaved AE") === -1) {
            try { app.project.close(CloseOptions.DO_NOT_SAVE_CHANGES); } catch (closeFail) {}
        }
    } finally {
        try { app.endSuppressDialogs(false); } catch (endErr) {}
    }
})();
