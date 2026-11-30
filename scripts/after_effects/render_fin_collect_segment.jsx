#target aftereffects
(function () {
    var root = new File($.fileName).parent.parent.parent.fsName;
    var out = new Folder(root + "/output/BS01-B01-R3");
    var dest = new Folder(out.fsName + "/collected");
    var logf = new File(dest.fsName + "/segment.log");
    function say(s) { logf.open("a"); logf.write(new Date().toString() + " " + s + "\n"); logf.close(); }
    function find(name) {
        for (var i = 1; i <= app.project.numItems; i++) {
            var item = app.project.item(i);
            if (item instanceof CompItem && item.name === name) return item;
        }
        throw new Error("Missing " + name);
    }
    function waitFile(file) {
        var start = new Date().getTime();
        var last = -1;
        var stable = 0;
        while (new Date().getTime() - start < 90000) {
            if (file.exists) {
                file.open("r");
                var size = file.length;
                file.close();
                if (size > 1000 && size === last) {
                    stable++;
                    if (stable >= 2) return size;
                } else {
                    stable = 0;
                }
                last = size;
            }
            $.sleep(400);
        }
        throw new Error("segment frame timeout " + file.fsName);
    }
    try {
        app.beginSuppressDialogs();
        if (logf.exists) logf.remove();
        var collected = new File(dest.fsName + "/BlueShark_FinPerformance.aep");
        var original = new File(out.fsName + "/BlueShark_FinPerformance.aep");
        if (app.project && app.project.file) app.project.close(CloseOptions.DO_NOT_SAVE_CHANGES);
        app.open(collected);
        var outside = 0;
        var total = 0;
        for (var i = 1; i <= app.project.numItems; i++) {
            var item = app.project.item(i);
            if (!(item instanceof FootageItem) || !item.file) continue;
            total++;
            if (item.footageMissing || item.file.fsName.indexOf(dest.fsName) !== 0) outside++;
        }
        say("footage " + total + " outside " + outside);
        if (outside > 0) throw new Error("collected footage is not self-contained");
        var comp = find("FRONT_FIN_SWIM");
        var frames = new Folder(dest.fsName + "/segment");
        if (!frames.exists) frames.create();
        var files = [];
        for (var f = 0; f < 10; f++) {
            var file = new File(frames.fsName + "/frame_" + ("0000" + f).slice(-4) + ".png");
            if (file.exists) file.remove();
            comp.saveFrameToPng(f / 30, file);
            files.push(file);
        }
        for (var w = 0; w < files.length; w++) say("frame " + w + " bytes " + waitFile(files[w]));
        say("SEGMENT_DONE");
        app.project.close(CloseOptions.DO_NOT_SAVE_CHANGES);
        app.open(original);
        say("restored " + app.project.file.fsName);
        app.endSuppressDialogs(false);
    } catch (err) {
        try { app.endSuppressDialogs(false); } catch (ignore) {}
        say("ERROR " + err.toString() + " line " + err.line);
    }
})();
