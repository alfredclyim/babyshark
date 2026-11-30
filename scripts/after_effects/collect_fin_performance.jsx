#target aftereffects
(function () {
    var root = new File($.fileName).parent.parent.parent.fsName;
    var out = new Folder(root + "/output/BS01-B01-R3");
    var dest = new Folder(out.fsName + "/collected");
    if (!dest.exists) dest.create();
    var footageDir = new Folder(dest.fsName + "/footage");
    if (!footageDir.exists) footageDir.create();
    var logf = new File(dest.fsName + "/collect.log");
    function say(s) { logf.open("a"); logf.write(new Date().toString() + " " + s + "\n"); logf.close(); }
    function find(name) {
        for (var i = 1; i <= app.project.numItems; i++) {
            var item = app.project.item(i);
            if (item instanceof CompItem && item.name === name) return item;
        }
        throw new Error("Missing " + name);
    }
    try {
        app.beginSuppressDialogs();
        if (logf.exists) logf.remove();
        say("START");
        var original = new File(out.fsName + "/BlueShark_FinPerformance.aep");
        if (app.project && app.project.file) {
            say("discard " + app.project.file.fsName + " dirty=" + app.project.dirty);
            app.project.close(CloseOptions.DO_NOT_SAVE_CHANGES);
        }
        app.open(original);
        var copied = 0;
        var outside = 0;
        for (var i = 1; i <= app.project.numItems; i++) {
            var item = app.project.item(i);
            if (!(item instanceof FootageItem) || !item.file) continue;
            var src = item.file;
            copied++;
            var target = new File(footageDir.fsName + "/" + ("000" + copied).slice(-3) + "_" + src.name);
            if (!src.copy(target)) throw new Error("copy failed " + src.fsName);
            item.replace(target);
            var resolved = item.file ? item.file.fsName : "none";
            var inside = resolved.indexOf(dest.fsName) === 0;
            if (!inside) outside++;
            say("FOOTAGE " + item.name + " missing=" + item.footageMissing + " inside=" + inside + " path=" + resolved);
        }
        say("COPIED " + copied + " outside " + outside);
        var collected = new File(dest.fsName + "/BlueShark_FinPerformance.aep");
        app.project.save(collected);
        say("SAVED " + collected.fsName);
        app.project.close(CloseOptions.DO_NOT_SAVE_CHANGES);
        app.open(collected);
        var bad = 0;
        var total = 0;
        for (var j = 1; j <= app.project.numItems; j++) {
            var again = app.project.item(j);
            if (!(again instanceof FootageItem) || !again.file) continue;
            total++;
            var path = again.file.fsName;
            var ok = path.indexOf(dest.fsName) === 0 && !again.footageMissing;
            if (!ok) {
                bad++;
                say("BAD " + again.name + " missing=" + again.footageMissing + " path=" + path);
            }
        }
        say("REOPENED footage=" + total + " bad=" + bad);
        if (bad > 0) throw new Error("Collected project still references outside footage");
        var comp = find("FRONT_FIN_SWIM");
        var frames = new Folder(dest.fsName + "/segment");
        if (!frames.exists) frames.create();
        for (var f = 0; f < 10; f++) {
            comp.saveFrameToPng(f / 30, new File(frames.fsName + "/frame_" + ("0000" + f).slice(-4) + ".png"));
        }
        say("QUEUED_SEGMENT 10");
        for (var w = 0; w < 10; w++) {
            var pending = new File(frames.fsName + "/frame_" + ("0000" + w).slice(-4) + ".png");
            var started = new Date().getTime();
            var lastSize = -1;
            var stable = 0;
            while (new Date().getTime() - started < 90000) {
                if (pending.exists) {
                    pending.open("r");
                    var size = pending.length;
                    pending.close();
                    if (size > 1000 && size === lastSize) {
                        stable++;
                        if (stable >= 2) break;
                    } else {
                        stable = 0;
                    }
                    lastSize = size;
                }
                $.sleep(400);
            }
            if (stable < 2) throw new Error("segment frame timeout " + w);
            say("segment " + w + " bytes " + lastSize);
        }
        app.project.close(CloseOptions.DO_NOT_SAVE_CHANGES);
        app.open(original);
        say("RESTORED " + app.project.file.fsName);
        say("COLLECT_COMPLETE");
        app.endSuppressDialogs(false);
    } catch (err) {
        try { app.endSuppressDialogs(false); } catch (ignore) {}
        say("ERROR " + err.toString() + " line " + err.line);
    }
})();
