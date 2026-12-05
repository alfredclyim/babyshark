/* Reopen the saved project, verify its editable animation, and render its work area. */
(function () {
    var dir = new File($.fileName).parent;
    var root = dir.parent.fsName;
    var log = new File(dir.fsName + '/ae_reopen_audit.txt');
    var lines = [];
    var errors = {};
    var checks = 0;
    function note(message) {
        lines.push(String(message));
        if (log.open('w')) {
            log.write(lines.join('\n') + '\n');
            log.close();
        }
    }
    function check(condition, message) {
        checks++;
        if (!condition) { note("FAILED CHECK | " + message); throw new Error(message); }
    }
    function near(actual, expected, label, tolerance) {
        if (expected instanceof Array) {
            if (actual.length === 3 && expected.length === 2) {
                near(actual[2], label.indexOf('scale') >= 0 ? 100 : 0, label + ' inactive z', tolerance);
            } else {
                check(actual.length === expected.length, label + ' dimensions');
            }
            for (var i = 0; i < expected.length; i++) near(actual[i], expected[i], label, tolerance);
            return;
        }
        var difference = Math.abs(actual - expected);
        errors[label] = Math.max(errors[label] || 0, difference);
        check(difference <= tolerance, label + ' expected ' + expected + ' actual ' + actual);
    }
    function parse(path) {
        var f = new File(root + '/' + path);
        check(f.open('r'), 'Cannot open ' + path);
        var s = f.read();
        f.close();
        return (typeof JSON !== 'undefined' && JSON.parse) ? JSON.parse(s) : eval('(' + s + ')');
    }
    function findComp(project, name) {
        for (var i = 1; i <= project.numItems; i++) {
            var item = project.item(i);
            if (item instanceof CompItem && item.name === name) return item;
        }
        throw new Error('Missing composition ' + name);
    }
    function transform(layer, name) { return layer.property('ADBE Transform Group').property('ADBE ' + name); }
    function timing(layer, start, end) {
        near(layer.startTime, start, 'start seconds', 1e-7);
        near(layer.inPoint, start, 'in seconds', 1e-7);
        near(layer.outPoint, end, 'out seconds', 1e-7);
    }
    function key(prop, index, time, value, label, tolerance) {
        near(prop.keyTime(index), time, 'key time seconds', 1e-7);
        near(prop.keyValue(index), value, label, tolerance);
        near(prop.valueAtTime(time, false), value, label, tolerance);
        check(prop.keyOutInterpolationType(index) === KeyframeInterpolationType.HOLD, label + ' key is not Hold');
    }
    function count(props, frames) {
        for (var i = 0; i < props.length; i++) check(props[i].numKeys === frames, props[i].name + ' key count');
    }
    try {
        var m = parse('data/ae_manifest.json');
        var a = parse('data/ae_manifest.approved.json');
        var fps = m.fps;
        var file = new File(root + '/BabyShark_VT08_AE01.aep');
        check(file.exists, 'AEP missing');
        var alreadyOpen = typeof VT08_AUDIT_CURRENT !== 'undefined' && VT08_AUDIT_CURRENT;
        if (alreadyOpen) {
            check(app.project && app.project.file && app.project.file.fsName === file.fsName, 'Current project is not the reopened AEP');
        } else if (app.project && app.project.file && app.project.file.fsName === file.fsName) {
            check(!app.project.dirty, 'The saved project has unsaved changes');
            check(app.project.close(CloseOptions.DO_NOT_SAVE_CHANGES), 'Could not close saved AEP');
        } else {
            check(!app.project || (!app.project.file && app.project.numItems === 0 && !app.project.dirty), 'Project is not empty');
        }
        var p = alreadyOpen ? app.project : app.open(file);
        check(p && p.file.fsName === file.fsName, 'AEP did not reopen from the permanent path');
        note('REOPENED in After Effects ' + app.version + ' | ' + p.file.fsName);
        var expected = {};
        function expect(path, alpha) { expected[new File(root + '/' + path).fsName] = alpha; }
        expect(m.audio, false);
        expect(m.yellow_proxy.media, true);
        for (var i = 0; i < m.shots.length; i++) {
            expect(m.shots[i].original, false);
            expect(m.shots[i].media, true);
        }
        for (var i = 0; i < m.mouth_shapes.length; i++) expect('media/mouth_' + m.mouth_shapes[i] + '.png', true);
        for (var i = 0; i < m.references.length; i++) expect(m.references[i], false);
        var footage = 0, alpha = 0, audio = 0, comps = 0;
        for (var i = 1; i <= p.numItems; i++) {
            var item = p.item(i);
            if (item instanceof FootageItem) {
                footage++;
                check(item.file && !item.footageMissing && item.file.exists, 'Missing footage or non-file footage ' + item.name);
                var path = item.file.fsName;
                check(expected.hasOwnProperty(path), 'Unexpected or duplicate footage ' + path);
                if (expected[path]) {
                    alpha++;
                    check(item.mainSource.hasAlpha && item.mainSource.alphaMode === AlphaMode.STRAIGHT, 'Alpha interpretation ' + path);
                }
                note('FOOTAGE | ' + (expected[path] ? 'straight alpha' : 'original/reference/audio') + ' | ' + path);
                delete expected[path];
            }
            if (item instanceof CompItem) {
                comps++;
                near(item.frameRate, fps, 'comp fps', 1e-6);
                for (var j = 1; j <= item.numLayers; j++) {
                    var layer = item.layer(j);
                    check(layer.source && layer.enabled, 'Unexpected or disabled layer ' + layer.name);
                    if (layer.hasAudio && layer.audioEnabled) audio++;
                    if (layer.source instanceof FootageItem) {
                        check(!(layer.source.mainSource instanceof SolidSource), 'Solid layer ' + layer.name);
                        var parent = layer.source.parentFolder.name;
                        check(parent !== '99_REFERENCE_ONLY' && parent !== '05_ORIGINAL_GREENSCREEN', 'Reference used as layer ' + layer.name);
                    }
                }
            }
        }
        for (var missing in expected) if (expected.hasOwnProperty(missing)) throw new Error('Expected item absent ' + missing);
        check(footage === 23 && alpha === 13 && comps === 11 && audio === 1, 'Unexpected aggregate item or audio layer count');
        note('MISSING FOOTAGE = 0 | FOOTAGE = ' + footage + ' | STRAIGHT ALPHA = ' + alpha + ' | COMPS = ' + comps + ' | ACTIVE AUDIO LAYERS = ' + audio);
        var master = findComp(p, 'MUSIC_VIDEO_MASTER | add background below sharks');
        var sharks = findComp(p, 'SHARKS_01_02_ALPHA | NO BACKGROUND');
        var mommy = findComp(p, 'MOMMY_SHARK | VT07-F2');
        var yellow = findComp(p, 'YELLOW BABY SHARK | PROXY REPLACE WITH ORIGINALS');
        var end = (m.mommy_start_frame + m.mommy_frame_count) / fps;
        var full = [master, sharks, mommy, yellow];
        for (var i = 0; i < full.length; i++) check(full[i].width === 1280 && full[i].height === 720, 'Composition size');
        check(master.numLayers === 2 && sharks.numLayers === 2 && mommy.numLayers === 7 && yellow.numLayers === 1, 'Composition structure');
        check(master.layer(1).source === sharks && sharks.layer(1).source === mommy && sharks.layer(2).source === yellow, 'Composition nesting');
        var song = master.layer(2);
        check(song.source.file.fsName === new File(root + '/' + m.audio).fsName, 'Soundtrack source');
        check(song.audioEnabled && !song.timeRemapEnabled && song.stretch === 100, 'Soundtrack layer settings');
        timing(song, 0, song.source.duration);
        check(master.duration >= song.source.duration && master.duration - song.source.duration < 1/fps + 1e-6, 'Master does not cover exact song length within one frame');
        near(master.duration, m.master_frames/fps, 'master seconds', 1e-7);
        near(master.workAreaStart, 0, 'work area start', 1e-7);
        near(master.workAreaDuration, end, 'work area seconds', 1e-7);
        timing(master.layer(1), 0, end);
        near(sharks.duration, end, 'character comp seconds', 1e-7);
        timing(sharks.layer(1), 16, end);
        timing(sharks.layer(2), 0, 18);
        timing(yellow.layer(1), 0, 18);
        note('TIMELINE | 1280x720 at 24fps | master ' + master.duration + 's | song ' + song.source.duration + 's | character work area 0-' + end + 's');
        var tracked = 0, total = 0;
        for (var i = 0; i < m.shots.length; i++) {
            var sh = m.shots[i];
            var sl = mommy.layer(m.shots.length - i);
            var shot = sl.source;
            var n = sh.frame_count;
            check(sl.name.indexOf(sh.name + ' | ') === 0 && shot.width === 640 && shot.height === 480, 'Incorrect shot ' + sh.name);
            timing(sl, sh.start_frame/fps, (sh.start_frame+n)/fps);
            var mouth = !!sh.frames[0].mouth;
            check(shot.numLayers === (mouth ? 6 : 1), 'Mouth editability ' + sh.name);
            var body = shot.layer(shot.numLayers);
            check(body.timeRemapEnabled && !body.frameBlending && body.source.file.fsName === new File(root + '/' + sh.media).fsName, 'Body remap or source ' + sh.name);
            timing(body, 0, n/fps);
            var rp = body.property('ADBE Time Remapping');
            var at = transform(sl, 'Anchor Point'), pt = transform(sl, 'Position'), st = transform(sl, 'Scale');
            count([rp,at,pt,st], n);
            var mouths = {};
            if (mouth) {
                for (var k = 1; k <= m.mouth_shapes.length; k++) {
                    var ml = shot.layer(k), shape = ml.name.substring(8);
                    check(ml.name.indexOf('MOUTH | ') === 0 && !mouths[shape] && ml.source.file.name === 'mouth_' + shape + '.png', 'Independent mouth sprite');
                    timing(ml, 0, n/fps);
                    near(transform(ml,'Anchor Point').value, m.mouth_anchor, 'mouth anchor pixels', 1e-6);
                    var mp = transform(ml,'Position'), ms = transform(ml,'Scale'), mr = transform(ml,'Rotate Z'), mo = transform(ml,'Opacity');
                    count([mp,ms,mr,mo], n);
                    mouths[shape] = [mp,ms,mr,mo];
                }
                var mouthState = shot.layer(1).enabled;
                shot.layer(1).enabled = false;
                check(body.enabled && body.timeRemapEnabled, 'Mouth switch changed body state');
                shot.layer(1).enabled = mouthState;
            }
            for (var j = 0; j < n; j++) {
                var fr = a.shots[i].frames[j], t = j/fps, ct = (sh.start_frame+j)/fps;
                key(rp,j+1,t,fr.source_frame/fps,'source remap seconds',5e-7);
                key(at,j+1,ct,fr.anchor,'body anchor pixels',4e-5);
                key(pt,j+1,ct,fr.position,'body position pixels',4e-5);
                key(st,j+1,ct,[fr.scale,fr.scale],'body scale percent',4e-5);
                if (fr.mouth) {
                    tracked++;
                    for (var k = 0; k < m.mouth_shapes.length; k++) {
                        var shape = m.mouth_shapes[k], props = mouths[shape], f = fr.mouth;
                        key(props[0],j+1,t,f.position,'mouth position pixels',4e-5);
                        key(props[1],j+1,t,f.scale,'mouth scale percent',4e-5);
                        key(props[2],j+1,t,f.rotation,'mouth roll degrees',4e-5);
                        key(props[3],j+1,t,shape === f.shape ? 100 : 0,'mouth opacity percent',1e-7);
                    }
                }
                total++;
            }
            note('SHOT | ' + sh.name + ' | ' + n + ' approved frames | start ' + (16+sh.start_frame/fps) + 's | source ' + Math.round(rp.keyValue(1)*fps) + ' to ' + Math.round(rp.keyValue(n)*fps));
        }
        check(total === 399 && tracked === 207, 'Frame totals');
        for (var label in errors) if (errors.hasOwnProperty(label)) note('MAX DELTA | ' + label + ' | ' + errors[label]);
        note('VERIFIED KEYFRAMES | ' + total + ' body frames | ' + tracked + ' mouth-tracked frames | ' + checks + ' assertions');
        var rq = p.renderQueue.items.add(sharks);
        rq.timeSpanStart = 0;
        rq.timeSpanDuration = end;
        var om = rq.outputModule(1);
        note('AE OUTPUT MODULES | ' + om.templates.join(' | '));
        // Do not persist the temporary render queue or the audit's mouth visibility test.
        note('AUDIT PASS');
    } catch (error) {
        note('AUDIT FAIL | ' + String(error));
        throw error;
    }
}());
