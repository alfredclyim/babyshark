#target aftereffects
(function () {
    var root = new File($.fileName).parent.parent.parent.fsName;
    var out = new Folder(root + "/output/BS01-B01-R4");
    var source = new File(out.fsName + "/staging/BlueShark_DancePerformance.aep");
    var dest = new Folder(out.fsName + "/collected");
    if (!dest.exists) dest.create();
    var footageDir = new Folder(dest.fsName + "/footage");
    if (!footageDir.exists) footageDir.create();
    var logf = new File(dest.fsName + "/collect.log");
    function say(s) { logf.open("a"); logf.writeln(new Date().toString() + " " + s); logf.close(); }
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
        if (app.project) app.project.close(CloseOptions.DO_NOT_SAVE_CHANGES);
        app.open(source);
        var copied = 0;
        var outside = 0;
        for (var i = 1; i <= app.project.numItems; i++) {
            var item = app.project.item(i);
            if (!(item instanceof FootageItem) || !item.file) continue;
            copied++;
            var target = new File(footageDir.fsName + "/" + ("000" + copied).slice(-3) + "_" + item.file.name);
            if (!item.file.copy(target)) throw new Error("copy failed " + item.file.fsName);
            item.replace(target);
            var resolved = item.file ? item.file.fsName : "none";
            var inside = resolved.indexOf(dest.fsName) === 0;
            if (!inside) outside++;
            say("FOOTAGE " + item.name + " missing=" + item.footageMissing + " inside=" + inside);
        }
        say("COPIED " + copied + " outside " + outside);
        var collected = new File(dest.fsName + "/BlueShark_DancePerformance.aep");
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
        var comp = find("FRONT_DANCE_BASIC");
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
            while (new Date().getTime() - started < 120000) {
                if (pending.exists) {
                    pending.open("r");
                    var size = pending.length;
                    pending.close();
                    if (size > 1000 && size === lastSize) {
                        stable++;
                        if (stable >= 2) break;
                    } else stable = 0;
                    lastSize = size;
                }
                $.sleep(400);
            }
            if (stable < 2) throw new Error("segment frame timeout " + w);
            say("segment " + w + " bytes " + lastSize);
        }
        app.project.close(CloseOptions.DO_NOT_SAVE_CHANGES);
        say("COLLECT_COMPLETE");
        app.endSuppressDialogs(false);
    } catch (err) {
        try { app.endSuppressDialogs(false); } catch (ignore) {}
        say("ERROR " + err.toString() + " line " + err.line);
    }
})();
