#target illustrator
(function () {
    var root = new File($.fileName).parent.parent.parent.fsName;
    var stage = new Folder(root + "/output/BS01-B01-R3/staging_export");
    if (!stage.exists) stage.create();
    var logf = new File(stage.fsName + "/export.log");
    function say(s) { if (logf.open("a")) { logf.writeln(new Date().toString() + " " + s); logf.close(); } }
    var opened = null;
    try {
        say("START version=" + app.version + " docs=" + app.documents.length);
        var src = new File(stage.fsName + "/BlueShark_Front_Master_copy.ai");
        if (!src.exists) throw new Error("Missing staging copy " + src.fsName);
        opened = app.open(src);
        say("OPENED " + opened.name + " layers=" + opened.layers.length);
        var body = null;
        for (var i = 0; i < opened.layers.length; i++) {
            var layer = opened.layers[i];
            var show = layer.name === "BODY_SMILE";
            layer.visible = show;
            say("layer " + i + " " + layer.name + " visible=" + show + " items=" + layer.pageItems.length);
            if (show) body = layer;
        }
        if (!body) throw new Error("BODY_SMILE missing");
        var group = body.pageItems[0];
        say("group typename=" + group.typename + " children=" + group.pageItems.length);
        for (var n = 0; n < group.pageItems.length; n++) {
            var item = group.pageItems[n];
            var b = item.visibleBounds;
            say("item " + n + " " + item.typename + " bounds=" + b[0] + "," + b[1] + "," + b[2] + "," + b[3]);
        }
        var opt = new ExportOptionsPNG24();
        opt.artBoardClipping = true;
        opt.transparency = true;
        opt.antiAliasing = true;
        opt.horizontalScale = 400;
        opt.verticalScale = 400;
        function showOnly(indices) {
            var allow = {};
            for (var a = 0; a < indices.length; a++) allow[indices[a]] = true;
            for (var p = 0; p < group.pageItems.length; p++) group.pageItems[p].hidden = !allow[p];
        }
        function allExcept(skip) {
            var list = [];
            var deny = {};
            for (var s = 0; s < skip.length; s++) deny[skip[s]] = true;
            for (var p = 0; p < group.pageItems.length; p++) if (!deny[p]) list.push(p);
            return list;
        }
        function exportSet(name, indices) {
            showOnly(indices);
            var file = new File(stage.fsName + "/" + name + ".png");
            opened.exportFile(file, ExportType.PNG24, opt);
            say("EXPORTED " + name + " bytes=" + file.length);
        }
        var all = allExcept([]);
        exportSet("full_body", all);
        exportSet("pectoral_image_left", [10]);
        exportSet("pectoral_image_right", [13]);
        exportSet("lower_image_left", [12]);
        exportSet("lower_image_right", [11]);
        exportSet("dorsal", [14]);
        exportSet("body_remainder", allExcept([10, 11, 12, 13, 14]));
        exportSet("without_pectoral_image_left", allExcept([10]));
        exportSet("without_pectoral_image_right", allExcept([13]));
        exportSet("without_lower_image_left", allExcept([12]));
        exportSet("without_lower_image_right", allExcept([11]));
        exportSet("without_dorsal", allExcept([14]));
        opened.close(SaveOptions.DONOTSAVECHANGES);
        opened = null;
        say("CLOSED_NO_SAVE");
        say("COMPLETE");
    } catch (e) {
        say("ERROR " + e.toString());
        try { if (opened) opened.close(SaveOptions.DONOTSAVECHANGES); } catch (ignore) {}
    }
})();
