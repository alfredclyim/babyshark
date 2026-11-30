#target aftereffects
// Collect footage into /tmp/bs01-b02-portable, reopen that copy, and render
// one front frame and one side frame. Does not modify or move the original artwork.
(function () {
    var root = new File($.fileName).parent.parent.parent.fsName;
    var portable = new Folder("/tmp/bs01-b02-portable");
    if (!portable.exists) portable.create();
    var footageDir = new Folder(portable.fsName + "/footage");
    if (!footageDir.exists) footageDir.create();
    var logFile = new File(portable.fsName + "/collect.log");
    function say(message) {
        logFile.encoding = "UTF-8";
        logFile.open("a");
        logFile.writeln(new Date().toString() + " " + message);
        logFile.close();
    }
    function findNamed(name) {
        for (var i = 1; i <= app.project.numItems; i++) {
            var item = app.project.item(i);
            if (item instanceof CompItem && item.name === name) return item;
        }
        throw new Error("Missing " + name);
    }
    function waitPng(path) {
        var handle = new File(path);
        var started = new Date().getTime();
        var last = -1;
        var stable = 0;
        while (new Date().getTime() - started < 180000) {
            if (handle.exists) {
                handle.open("r");
                var size = handle.length;
                handle.close();
                if (size > 500 && size === last) {
                    stable++;
                    if (stable >= 2) return size;
                } else stable = 0;
                last = size;
            }
            $.sleep(400);
        }
        throw new Error("Timeout " + path);
    }
    try {
        app.beginSuppressDialogs();
        if (logFile.exists) logFile.remove();
        say("COLLECT_START");
        var source = new File(portable.fsName + "/BlueShark_AnimationLibrary.aep");
        if (!source.exists) throw new Error("Copy the library AEP to " + source.fsName + " before collecting");
        if (app.project) app.project.close(CloseOptions.DO_NOT_SAVE_CHANGES);
        app.open(source);
        var copied = 0;
        var outside = 0;
        for (var i = 1; i <= app.project.numItems; i++) {
            var item = app.project.item(i);
            if (!(item instanceof FootageItem) || !item.file) continue;
            copied++;
            var target = new File(footageDir.fsName + "/" + ("000" + copied).slice(-3) + "_" + item.file.name);
            if (!target.exists) {
                if (!item.file.copy(target)) throw new Error("copy failed " + item.file.fsName);
            }
            item.replace(target);
            var resolved = item.file ? item.file.fsName : "";
            if (resolved.indexOf(portable.fsName) !== 0) outside++;
            say("FOOTAGE " + item.name + " missing=" + item.footageMissing + " " + resolved);
        }
        say("COPIED " + copied + " outside " + outside);
        if (outside > 0) throw new Error("Footage still outside the portable folder");
        app.project.save(source);
        app.project.close(CloseOptions.DO_NOT_SAVE_CHANGES);
        app.open(source);
        var bad = 0;
        var total = 0;
        for (var j = 1; j <= app.project.numItems; j++) {
            var again = app.project.item(j);
            if (!(again instanceof FootageItem) || !again.file) continue;
            total++;
            var path = again.file.fsName;
            if (path.indexOf(portable.fsName) !== 0 || again.footageMissing) {
                bad++;
                say("BAD " + again.name + " " + path);
            }
        }
        say("REOPENED footage=" + total + " bad=" + bad);
        if (bad > 0) throw new Error("Reopened project has outside or missing footage");
        var frames = new Folder(portable.fsName + "/segment");
        if (!frames.exists) frames.create();
        var front = findNamed("QA_NEUTRAL_MATCH");
        var side = findNamed("GENTLE_SWIM");
        front.saveFrameToPng(0, new File(frames.fsName + "/front_neutral.png"));
        side.saveFrameToPng(0, new File(frames.fsName + "/side_gentle.png"));
        side.saveFrameToPng(30 / 30, new File(frames.fsName + "/side_gentle_0030.png"));
        say("front " + waitPng(frames.fsName + "/front_neutral.png"));
        say("side " + waitPng(frames.fsName + "/side_gentle.png"));
        say("side30 " + waitPng(frames.fsName + "/side_gentle_0030.png"));
        app.project.close(CloseOptions.DO_NOT_SAVE_CHANGES);
        say("COLLECT_COMPLETE");
        app.endSuppressDialogs(false);
    } catch (err) {
        try { app.endSuppressDialogs(false); } catch (ignore) {}
        say("ERROR " + err.toString() + " line " + err.line);
        try { app.project.close(CloseOptions.DO_NOT_SAVE_CHANGES); } catch (ignore2) {}
    }
})();
