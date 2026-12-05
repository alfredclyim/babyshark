/* Read the saved AE02 project in an empty session and verify both editable tracks. */
(function () {
    var root = new File($.fileName).parent.parent.fsName;
    var ae03 = typeof VT08_VERIFY_AE03 !== 'undefined' && VT08_VERIFY_AE03;
    var report = new File(root + (ae03 ? '/qa/ae03/project_audit.txt' : '/qa/ae02/project_audit.txt'));
    var checks = 0, maxPixelDelta = 0, maxRemapDelta = 0;
    function note(text) { if (report.open('a')) { report.writeln(text); report.close(); } }
    function check(condition, message) {
        checks++;
        if (!condition) { note('FAIL | ' + message); throw new Error(message); }
    }
    function near(a,b,t,label) {
        check(Math.abs(a-b) <= t,label + ' actual ' + a + ' expected ' + b);
    }
    function pair(a,b,t,label) {
        near(a[0],b[0],t,label + ' x');
        near(a[1],b[1],t,label + ' y');
        maxPixelDelta = Math.max(maxPixelDelta,Math.abs(a[0]-b[0]),Math.abs(a[1]-b[1]));
    }
    function load(path) {
        var f = new File(root+'/' +path);
        check(f.open('r'),'Missing ' + path);
        var text = f.read();
        f.close();
        return typeof JSON !== 'undefined' && JSON.parse ? JSON.parse(text) : eval('(' + text + ')');
    }
    function named(p,name) {
        for (var i=1;i<=p.numItems;i++) {
            var item=p.item(i);
            if (item instanceof CompItem && item.name===name) return item;
        }
        throw new Error('Missing ' + name);
    }
    function tl(l,start,end) {
        near(l.startTime,start,1e-7,l.name+' start');
        near(l.inPoint,start,1e-7,l.name+' in');
        near(l.outPoint,end,1e-7,l.name+' out');
    }
    function tr(l,n) { return l.property('ADBE Transform Group').property('ADBE '+n); }
    function checkKey(p,index,t,value,tolerance,label) {
        near(p.keyTime(index),t,1e-7,label+' key timestamp');
        check(p.keyOutInterpolationType(index)===KeyframeInterpolationType.HOLD,label+' Hold key');
        var a=p.keyValue(index), b=p.valueAtTime(t,false);
        if (value instanceof Array) {
            pair(a,value,tolerance,label+' key');
            pair(b,value,tolerance,label+' evaluated');
        } else {
            near(a,value,tolerance,label+' key');
            near(b,value,tolerance,label+' evaluated');
        }
    }
    function checkRemap(p,index,t,frame,label) {
        checkKey(p,index,t,frame/24,5e-7,label);
        var value=p.valueAtTime(t,false);
        check(Math.round(value*24)===frame,label+' resolved source frame');
        maxRemapDelta=Math.max(maxRemapDelta,Math.abs(value-frame/24));
    }
    function allCount(props,n,label) {
        for (var i=0;i<props.length;i++) check(props[i].numKeys===n,label+' key count '+props[i].name);
    }
    try {
        if (report.open('w')) report.close();
        var ae02 = new File(root+(ae03?'/BabyShark_VT08_AE03.aep':'/BabyShark_VT08_AE02.aep'));
        check(ae02.exists,'Saved AE02 is missing');
        check(app.project && !app.project.file && !app.project.dirty && app.project.numItems===0,'Use an empty audit session');
        var p=app.open(ae02);
        check(p && p.file.fsName===ae02.fsName,'AE02 failed to reopen');
        note('REOPENED | AE '+app.version+' | '+p.file.fsName);
        var m=load('data/ae02_yellow_manifest.json'), f2=load('data/ae_manifest.approved.json');
        var footage=0, alpha=0, audio=0, compCount=0;
        for (var i=1;i<=p.numItems;i++){
            var item=p.item(i);
            if (item instanceof FootageItem){
                footage++;
                check(item.file && item.file.exists && !item.footageMissing,'Missing or non-file footage '+item.name);
                check(item.name.indexOf('yellow_VT06_PROXY')<0,'Legacy Yellow proxy is still imported');
                if (item.mainSource.hasAlpha) {
                    alpha++;
                    check(item.mainSource.alphaMode===AlphaMode.STRAIGHT,'Wrong alpha interpretation '+item.name);
                }
                note('FOOTAGE | '+item.file.fsName);
            }
            if (item instanceof CompItem) {
                compCount++;
                near(item.frameRate,24,1e-7,item.name+' fps');
                check(item.name.indexOf('PROXY REPLACE')<0,'Legacy Yellow proxy comp still present');
                for (var j=1;j<=item.numLayers;j++) {
                    var l=item.layer(j);
                    check(l.source && l.enabled,'Unexpected layer type or disabled layer '+l.name);
                    if (l.hasAudio && l.audioEnabled) audio++;
                    if (l.source instanceof FootageItem) {
                        check(!(l.source.mainSource instanceof SolidSource),'Background or solid layer '+l.name);
                        check(l.source.parentFolder.name!=='99_REFERENCE_ONLY','Flattened reference layer '+l.name);
                    }
                }
            }
        }
        check(footage===30 && alpha===20 && audio===1 && compCount===18,'Unexpected file, alpha, audio or comp count');
        var master=named(p,'MUSIC_VIDEO_MASTER | add background below sharks');
        var sharks=named(p,'SHARKS_01_02_ALPHA | NO BACKGROUND');
        var mommy=named(p,'MOMMY_SHARK | VT07-F2');
        var yellow=named(p,'YELLOW BABY SHARK | VT06 SOURCE RECONSTRUCTION');
        check(master.numLayers===2 && master.layer(1).source.id===sharks.id && sharks.numLayers===2,'Unexpected master structure');
        check(sharks.layer(1).source.id===mommy.id && sharks.layer(2).source.id===yellow.id,'Independent character layers missing');
        check(master.width===1280 && master.height===720 && sharks.width===1280 && sharks.height===720,'Incorrect master format');
        tl(master.layer(1),0,32.625);tl(sharks.layer(1),16,32.625);tl(sharks.layer(2),0,18);
        near(master.workAreaStart,0,1e-7,'Master work start');
        near(master.workAreaDuration,32.625,1e-7,'Master work duration');
        near(sharks.workAreaDuration,32.625,1e-7,'Alpha comp duration');
        var song=master.layer(2);
        check(song.source.file.fsName===new File(root+'/'+f2.audio).fsName && song.audioEnabled && song.stretch===100 && !song.timeRemapEnabled,'Original song altered');
        tl(song,0,song.source.duration);
        check(master.duration>=song.source.duration && master.duration-song.source.duration<1/24,'Master does not cover entire song');
        note('TIMELINE | master '+master.duration+'s | audio '+song.source.duration+'s | work area 0-32.625s | missing footage 0 | footage '+footage+' | straight alpha '+alpha);
        near(yellow.duration,18,1e-7,'Yellow duration');
        check(yellow.numLayers===m.segments.length && mommy.numLayers===7,'Incorrect independent shot count');

        var yellowFrames=0,yellowMouth=0;
        for (var i=0;i<m.segments.length;i++){
            var s=m.segments[i], n=s.frames.length;
            var segment=yellow.layer(m.segments.length-i);
            tl(segment,s.start_frame/24,s.end_frame/24);
            var c=segment.source, body=c.layer(c.numLayers);
            check(c.numLayers===(s.singing?2:1) && body.source.file.fsName===new File(root+'/'+s.media).fsName,'Yellow must use keyed original body footage');
            check(body.timeRemapEnabled && !body.frameBlending,'Yellow body remap not editable');
            tl(body,0,n/24);
            var bp=tr(body,'Position'), bs=tr(body,'Scale'), bo=tr(body,'Opacity'), br=body.property('ADBE Time Remapping');
            allCount([bp,bs,bo,br],n,s.source);
            var mouth, mp, mo, mr;
            if(s.singing){
                mouth=c.layer(1);mp=tr(mouth,'Position');mo=tr(mouth,'Opacity');mr=mouth.property('ADBE Time Remapping');
                check(mouth.name.indexOf('MOUTH | ')===0 && mouth.source.file.fsName===new File(root+'/'+m.mouth_media).fsName,'Missing separate Yellow mouth');
                tl(mouth,0,n/24);
                allCount([mp,mo,mr],n,s.source+' mouth');
            }
            for(var j=0;j<n;j++){
                var f=s.frames[j], t=j/24;
                checkRemap(br,j+1,t,f.source_frame,s.source);
                checkKey(bp,j+1,t,[f.position[0]+f.exit_offset_x,f.position[1]+f.exit_offset_y],.00016,'Yellow position');
                checkKey(bs,j+1,t,[f.scale,f.scale],.00002,'Yellow scale');
                checkKey(bo,j+1,t,f.visible?100:0,1e-7,'Yellow opacity');
                if(s.singing){
                    checkRemap(mr,j+1,t,f.frame,'Yellow mouth reference frame');
                    checkKey(mp,j+1,t,[f.mouth_position[0]+f.exit_offset_x,f.mouth_position[1]+f.exit_offset_y],.00008,'Yellow mouth position');
                    checkKey(mo,j+1,t,f.mouth_visible?100:0,1e-7,'Yellow mouth opacity');
                    if(f.mouth_visible) yellowMouth++;
                }
                yellowFrames++;
            }
            note('YELLOW | '+s.source+' | '+s.start_frame+'-'+(s.end_frame-1)+' | frames '+n);
        }

        var bodyFrames=0, mouthFrames=0;
        for (var i=0;i<f2.shots.length;i++){
            var s=f2.shots[i], n=s.frames.length, layer=mommy.layer(f2.shots.length-i), c=layer.source;
            tl(layer,s.start_frame/24,(s.start_frame+n)/24);
            check(layer.name.indexOf(s.name+' | ')===0 && c.width===640 && c.height===480,'Wrong approved Mommy shot');
            var body=c.layer(c.numLayers), rp=body.property('ADBE Time Remapping');
            check(body.timeRemapEnabled && !body.frameBlending && body.source.file.fsName===new File(root+'/'+s.media).fsName,'Wrong approved Mommy source');
            tl(body,0,n/24);
            var at=tr(layer,'Anchor Point'), pt=tr(layer,'Position'), st=tr(layer,'Scale');
            allCount([rp,at,pt,st],n,s.name);
            var mouths={};
            check(c.numLayers===(s.frames[0].mouth?6:1),'Mommy independent mouth layers altered');
            for(var k=1;k<c.numLayers;k++){
                var ml=c.layer(k), shape=ml.name.substring(8);
                check(ml.source.file.fsName===new File(root+'/media/mouth_'+shape+'.png').fsName,'Mommy mouth sprite substituted');
                tl(ml,0,n/24);
                pair(tr(ml,'Anchor Point').value,f2.mouth_anchor,1e-6,'Mommy mouth anchor');
                mouths[shape]=[tr(ml,'Position'),tr(ml,'Scale'),tr(ml,'Rotate Z'),tr(ml,'Opacity')];
                allCount(mouths[shape],n,s.name+' mouth');
            }
            for(var j=0;j<n;j++){
                var f=s.frames[j], t=j/24, ct=(s.start_frame+j)/24;
                checkRemap(rp,j+1,t,f.source_frame,s.name);
                checkKey(at,j+1,ct,f.anchor,.00004,'Mommy anchor');
                checkKey(pt,j+1,ct,f.position,.00004,'Mommy position');
                checkKey(st,j+1,ct,[f.scale,f.scale],.00004,'Mommy scale');
                if(f.mouth){
                    for(var k=0;k<f2.mouth_shapes.length;k++){
                        var shape=f2.mouth_shapes[k], tracks=mouths[shape], mouth=f.mouth;
                        checkKey(tracks[0],j+1,t,mouth.position,.00004,'Mommy mouth position');
                        checkKey(tracks[1],j+1,t,mouth.scale,.00004,'Mommy mouth scale');
                        checkKey(tracks[2],j+1,t,mouth.rotation,.00004,'Mommy mouth roll');
                        checkKey(tracks[3],j+1,t,shape===mouth.shape?100:0,1e-7,'Mommy mouth opacity');
                    }
                    mouthFrames++;
                }
                bodyFrames++;
            }
        }
        check(yellowFrames===432 && bodyFrames===399 && mouthFrames===207,'Frame totals');
        note('VERIFIED | Yellow '+yellowFrames+' frames, '+yellowMouth+' separate visible mouth frames | Mommy '+bodyFrames+' body frames, '+mouthFrames+' tracked frames');
        note('MAX DELTAS | stored 2D component '+maxPixelDelta+' | source seconds '+maxRemapDelta+' | '+checks+' assertions');
        note('AUDIT PASS');
    } catch (error) {
        note('ERROR | '+String(error));
        throw error;
    }
}());
