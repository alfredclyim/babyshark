/* Save As from accepted AE01, replacing only the Yellow proxy. Run in an empty AE project. */
(function () {
    var root = new File($.fileName).parent.fsName;
    var log = new File(root + '/qa/ae02/build_execution.txt');
    function note(text) { if (log.open('a')) { log.writeln(text); log.close(); } }
    function check(ok, message) { if (!ok) { note('FAIL | ' + message); throw new Error(message); } }
    function local(path) {
        var file = new File(root + '/' + path);
        check(file.exists, 'Missing ' + file.fsName);
        return file;
    }
    function read(path) {
        var file = local(path);
        check(file.open('r'), 'Cannot read ' + path);
        var value = file.read();
        file.close();
        return typeof JSON !== 'undefined' && JSON.parse ? JSON.parse(value) : eval('(' + value + ')');
    }
    function byName(project, name) {
        for (var index = 1; index <= project.numItems; index++) {
            var item = project.item(index);
            if (item.name === name) return item;
        }
        throw new Error('Missing project item ' + name);
    }
    function spot(layer, start, end, fps) {
        layer.startTime = start/fps;
        layer.inPoint = start/fps;
        layer.outPoint = end/fps;
    }
    function hold(property, t, v) {
        if (property.matchName === 'ADBE Time Remapping') {
            check(property.numKeys && Math.abs(property.keyTime(1)-t[0]) < 1e-7, 'Expected first remap key at zero');
            while (property.numKeys > 1) property.removeKey(property.numKeys);
        }
        property.setValuesAtTimes(t, v);
        for (var i = 1; i <= property.numKeys; i++) {
            property.setInterpolationTypeAtKey(i, KeyframeInterpolationType.HOLD, KeyframeInterpolationType.HOLD);
        }
    }
    function tr(layer, name) { return layer.property('ADBE Transform Group').property('ADBE ' + name); }
    function importAlpha(project, folder, path, count, fps) {
        var item = project.importFile(new ImportOptions(local(path)));
        item.parentFolder = folder;
        check(!item.footageMissing && item.mainSource.hasAlpha, 'Missing or non-alpha ' + path);
        item.mainSource.alphaMode = AlphaMode.STRAIGHT;
        check(Math.round(item.duration*fps) === count && Math.abs(item.frameRate-fps) < .01, 'Invalid alpha footage timing ' + path);
        return item;
    }
    function comp(project, folder, name, width, height, frames, fps) {
        var item = project.items.addComp(name, width, height, 1, frames/fps, fps);
        item.parentFolder = folder;
        return item;
    }
    try {
        var dest = new File(root + '/BabyShark_VT08_AE02.aep');
        check(!dest.exists, 'AE02 output already exists');
        check(app.project && !app.project.file && app.project.numItems === 0 && !app.project.dirty, 'Use an empty project for AE02');
        var m = read('data/ae02_yellow_manifest.json'), fps = m.fps;
        check(m.version === 'VT08-AE-02' && fps === 24 && m.segments.length === 7, 'Wrong Yellow manifest');
        local(m.mouth_media);
        for (var i = 0; i < m.segments.length; i++) local(m.segments[i].media);
        var original = local('BabyShark_VT08_AE01.aep');
        var project = app.open(original);
        check(project.file.fsName === original.fsName, 'Could not open approved AE01 as input');

        var folder = project.items.addFolder('07_YELLOW_SOURCE_SHOTS');
        var alpha = project.items.addFolder('08_YELLOW_ALPHA_FOOTAGE');
        var chars = byName(project, '01_CHARACTERS');
        var sharks = byName(project, 'SHARKS_01_02_ALPHA | NO BACKGROUND');
        var master = byName(project, 'MUSIC_VIDEO_MASTER | add background below sharks');
        var yellowLayer = sharks.layer(2), oldYellow = yellowLayer.source, oldProxy = oldYellow.layer(1).source;
        check(oldYellow.name.indexOf('YELLOW BABY SHARK | PROXY') === 0 && oldProxy.name.indexOf('yellow_VT06_PROXY') === 0, 'Expected AE01 Yellow proxy');
        var yellow = comp(project, chars, 'YELLOW BABY SHARK | VT06 SOURCE RECONSTRUCTION', m.width, m.height, m.yellow_frames, fps);
        var mouthItem = importAlpha(project, alpha, m.mouth_media, m.yellow_frames, fps);
        var cursor = 0;
        for (var i = 0; i < m.segments.length; i++) {
            var part = m.segments[i], len = part.end_frame-part.start_frame;
            check(part.start_frame === cursor && part.frames.length === len, 'Noncontiguous segment ' + part.source);
            cursor = part.end_frame;
            var source = importAlpha(project, alpha, part.media, part.source_count, fps);
            check(source.width === part.width && source.height === part.height, 'Incorrect native footage dimensions');
            var shot = comp(project, folder, 'Y0' + (i+1) + ' | ' + part.source, m.width, m.height, len, fps);
            var body = shot.layers.add(source);
            body.name = 'BODY | ' + part.source + ' | original green-screen source';
            body.timeRemapEnabled = true;
            tr(body, 'Anchor Point').setValue([0,0]);
            var t = [], remap = [], position = [], scale = [], opacity = [];
            var mt = [], mp = [], mo = [];
            for (var j = 0; j < len; j++) {
                var frame = part.frames[j];
                check(frame.frame === part.start_frame+j && frame.source_frame >= 0 && frame.source_frame < part.source_count, 'Invalid source mapping');
                t.push(j/fps);
                remap.push(frame.source_frame/fps);
                position.push([frame.position[0]+frame.exit_offset_x, frame.position[1]+frame.exit_offset_y]);
                scale.push([frame.scale,frame.scale]);
                opacity.push(frame.visible ? 100 : 0);
                mt.push(frame.frame/fps);
                mp.push([frame.mouth_position[0]+frame.exit_offset_x,frame.mouth_position[1]+frame.exit_offset_y]);
                mo.push(frame.mouth_visible ? 100 : 0);
            }
            hold(body.property('ADBE Time Remapping'), t, remap);
            hold(tr(body,'Position'), t,position);
            hold(tr(body,'Scale'), t,scale);
            hold(tr(body,'Opacity'), t,opacity);
            spot(body,0,len,fps);
            if (part.singing) {
                var mouth = shot.layers.add(mouthItem);
                mouth.name = 'MOUTH | VT06 timing | editable overlay';
                mouth.timeRemapEnabled = true;
                tr(mouth,'Anchor Point').setValue([0,0]);
                hold(mouth.property('ADBE Time Remapping'),t,mt);
                hold(tr(mouth,'Position'),t,mp);
                hold(tr(mouth,'Opacity'),t,mo);
                spot(mouth,0,len,fps);
            }
            var layer = yellow.layers.add(shot);
            layer.name = part.source + ' | independent source shot';
            spot(layer,part.start_frame,part.end_frame,fps);
            yellow.markerProperty.setValueAtTime(part.start_frame/fps,new MarkerValue(part.source));
            note('YELLOW | ' + part.source + ' | ' + part.start_frame + '-' + (part.end_frame-1) +
                 ' | source ' + part.frames[0].source_frame + '-' + part.frames[len-1].source_frame);
        }
        check(cursor === m.yellow_frames, 'Incomplete Yellow map');
        yellowLayer.replaceSource(yellow,false);
        yellowLayer.name = '01 Yellow | editable VT06 reconstruction';
        oldYellow.remove();
        oldProxy.remove();
        sharks.markerProperty.setValueAtTime(16,new MarkerValue('Mommy entrance | Yellow exit passes below Mommy'));
        master.markerProperty.setValueAtTime(0,new MarkerValue('Yellow | recovered VT06 source performance'));
        project.save(dest);
        note('SAVED | ' + dest.fsName);
    } catch (error) {
        note('ERROR | ' + String(error) + ' | line ' + error.line);
        throw error;
    }
}());
