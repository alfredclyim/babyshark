/* VT08-AE-01: editable character-only After Effects project.
   Run in an EMPTY AE project. All paths relative to this script.
   First run tools/prepare_media.py. No background layer is created.
   Never overwrite an existing project. Original footage remains available.
*/
(function () {
    var root = new File($.fileName).parent;
    var log = new File(root.fsName + '/qa/ae_build_report.txt');
    var lines = [];
    function note(s) { lines.push(String(s)); $.writeln(s); }
    function requireTrue(v,s) { if(!v) throw new Error(s); }
    function loadJson(path) {
        var f=new File(root.fsName+'/'+path); requireTrue(f.exists,'Missing '+path);
        requireTrue(f.open('r'),'Cannot read '+path); f.encoding='UTF-8'; var s=f.read();f.close();
        // Manifest is generated locally by the bundled Python script, not external/untrusted JSON.
        return (typeof JSON !== 'undefined' && JSON.parse) ? JSON.parse(s) : eval('('+s+')');
    }
    function file(path) { var f=new File(root.fsName+'/'+path);requireTrue(f.exists,'Missing '+path+'; run prepare_media.py first');return f; }
    function footage(path,folder,alpha) {
        var io=new ImportOptions(file(path));io.importAs=ImportAsType.FOOTAGE;
        var it=app.project.importFile(io);it.parentFolder=folder;
        requireTrue(!it.footageMissing,'Missing imported source '+path);
        if(alpha){requireTrue(it.mainSource.hasAlpha,'No alpha in '+path);it.mainSource.alphaMode=AlphaMode.STRAIGHT;}
        return it;
    }
    function comp(name,w,h,n,folder) {var o=app.project.items.addComp(name,w,h,1,n/FPS,FPS);o.parentFolder=folder;return o;}
    function tr(l,key) {return l.property('ADBE Transform Group').property(key);}
    function setTrack(p,times,values) {
        requireTrue(times.length===values.length && times.length>0,'Invalid keyframe data');
        // AE hides Time Remap if its last key is removed. Its first key is
        // at time zero and is replaced by the first approved source frame.
        var keep=0;
        if(p.matchName==='ADBE Time Remapping') {
            requireTrue(p.numKeys>0 && Math.abs(p.keyTime(1)-times[0])<1e-7,'Missing initial Time Remap key');
            keep=1;
        }
        while(p.numKeys>keep)p.removeKey(p.numKeys);
        p.setValuesAtTimes(times,values);
        for(var k=1;k<=p.numKeys;k++) {
            p.setInterpolationTypeAtKey(k,KeyframeInterpolationType.HOLD,KeyframeInterpolationType.HOLD);
        }
    }
    function place(layer,start,n){layer.startTime=start/FPS;layer.inPoint=start/FPS;layer.outPoint=(start+n)/FPS;}
    function mute(layer){if(layer.hasAudio)layer.audioEnabled=false;}
    function marker(comp,time,label){comp.markerProperty.setValueAtTime(time,new MarkerValue(label));}
    function saveReport(){log.encoding='UTF-8';if(log.open('w')){log.write(lines.join('\n')+'\n');log.close();}}
    var FPS=24;
    try {
        var m=loadJson('data/ae_manifest.json'); FPS=m.fps;
        requireTrue(m.version==='VT08-AE-01' && FPS===24,'Wrong manifest version or frame rate');
        var dest=new File(root.fsName+'/BabyShark_VT08_AE01.aep');
        requireTrue(!dest.exists,'Destination already exists; keep the existing AEP and use a fresh bundle');
        requireTrue(app.project && app.project.numItems===0,'Open a new EMPTY After Effects project before running. Existing projects are not modified.');
        // Preflight all media before making changes to the empty project.
        file(m.audio);file(m.yellow_proxy.media);
        for(var i=0;i<m.shots.length;i++){file(m.shots[i].media);file(m.shots[i].original);}
        for(var s=0;s<m.mouth_shapes.length;s++)file('media/mouth_'+m.mouth_shapes[s]+'.png');
        for(var r=0;r<m.references.length;r++)file(m.references[r]);
        app.beginUndoGroup('VT08 character-only master');
        var project=app.project;project.bitsPerChannel=16;
        var fMaster=project.items.addFolder('00_MASTER');
        var fChars=project.items.addFolder('01_CHARACTERS');
        var fShots=project.items.addFolder('02_MOMMY_SHOTS');
        var fAlpha=project.items.addFolder('03_ALPHA_FOOTAGE');
        var fMouth=project.items.addFolder('04_EDITABLE_MOUTHS');
        var fOriginal=project.items.addFolder('05_ORIGINAL_GREENSCREEN');
        var fAudio=project.items.addFolder('06_AUDIO');
        var fRef=project.items.addFolder('99_REFERENCE_ONLY');
        var mouthItems={};
        for(var s=0;s<m.mouth_shapes.length;s++){
            var shape=m.mouth_shapes[s];mouthItems[shape]=footage('media/mouth_'+shape+'.png',fMouth,true);
        }
        var mommy=comp('MOMMY_SHARK | VT07-F2',m.width,m.height,m.mommy_frame_count,fChars);
        var expected=0;var mouthFrames=0;
        for(var i=0;i<m.shots.length;i++){
            var sh=m.shots[i];var n=sh.frame_count;
            requireTrue(sh.start_frame===expected && sh.frames.length===n,'Non-contiguous shot '+sh.name);
            var original=footage(sh.original,fOriginal,false); // reference, never composited directly
            var body=footage(sh.media,fAlpha,true);
            requireTrue(body.width===640 && body.height===480 && Math.abs(body.frameRate-FPS)<.01,'Wrong footage format '+sh.media);
            requireTrue(Math.round(body.duration*FPS)===sh.source_count,'Wrong source frame count '+sh.media);
            var shot=comp(('0'+(i+1)).slice(-2)+' | '+sh.name,640,480,n,fShots);
            var bl=shot.layers.add(body);bl.name='BODY | '+sh.name+' | editable source time';mute(bl);
            bl.timeRemapEnabled=true;
            var times=[],remap=[],anchor=[],pos=[],scale=[],hasMouth=false;
            for(var j=0;j<n;j++){
                var fr=sh.frames[j];requireTrue(fr.source_frame>=0 && fr.source_frame<sh.source_count,'Out-of-range source frame '+sh.name);
                times.push(j/FPS);remap.push(fr.source_frame/FPS);
                anchor.push(fr.anchor);pos.push(fr.position);scale.push([fr.scale,fr.scale]);
                if(fr.mouth){hasMouth=true;mouthFrames++;}
            }
            setTrack(bl.property('ADBE Time Remapping'),times,remap);
            place(bl,0,n);
            if(hasMouth){
                for(var s=0;s<m.mouth_shapes.length;s++){
                    var shape=m.mouth_shapes[s],mp=[],ms=[],mr=[],mo=[];
                    var ml=shot.layers.add(mouthItems[shape]);ml.name='MOUTH | '+shape;place(ml,0,n);
                    tr(ml,'ADBE Anchor Point').setValue(m.mouth_anchor);
                    for(var j=0;j<n;j++){
                        var mf=sh.frames[j].mouth;requireTrue(mf,'Missing approved mouth track '+sh.name);
                        mp.push(mf.position);ms.push(mf.scale);mr.push(mf.rotation);mo.push(mf.shape===shape?100:0);
                    }
                    setTrack(tr(ml,'ADBE Position'),times,mp);
                    setTrack(tr(ml,'ADBE Scale'),times,ms);
                    setTrack(tr(ml,'ADBE Rotate Z'),times,mr);
                    setTrack(tr(ml,'ADBE Opacity'),times,mo);
                }
            }
            var sl=mommy.layers.add(shot);sl.name=sh.name+' | frame-accurate F2 transforms';
            place(sl,sh.start_frame,n);mute(sl);
            var mt=[];for(var j=0;j<n;j++)mt.push((sh.start_frame+j)/FPS);
            setTrack(tr(sl,'ADBE Anchor Point'),mt,anchor);
            setTrack(tr(sl,'ADBE Position'),mt,pos);
            setTrack(tr(sl,'ADBE Scale'),mt,scale);
            marker(mommy,sh.start_frame/FPS,sh.name+(sh.name==='PT01'?' | reverse source playback':''));
            expected+=n;note('SHOT '+sh.name+' '+n+' timeline frames; source '+sh.source_count+' frames');
        }
        requireTrue(expected===m.mommy_frame_count,'Wrong total Mommy duration');
        var yp=m.yellow_proxy;var yellow=comp('YELLOW BABY SHARK | PROXY REPLACE WITH ORIGINALS',m.width,m.height,yp.frame_count,fChars);
        var yf=footage(yp.media,fAlpha,true);requireTrue(Math.round(yf.duration*FPS)===yp.frame_count,'Wrong Yellow proxy duration');
        var yl=yellow.layers.add(yf);yl.name='TEMP matte from flattened VT06 | mouth baked';place(yl,0,yp.frame_count);mute(yl);
        yellow.comment=yp.status;
        var end=Math.max(yp.start_frame+yp.frame_count,m.mommy_start_frame+m.mommy_frame_count);
        var sharks=comp('SHARKS_01_02_ALPHA | NO BACKGROUND',m.width,m.height,end,fMaster);
        var y=sharks.layers.add(yellow);y.name='01 Yellow | PROVISIONAL proxy';place(y,yp.start_frame,yp.frame_count);mute(y);
        var p=sharks.layers.add(mommy);p.name='02 Purple | approved F2';place(p,m.mommy_start_frame,m.mommy_frame_count);mute(p);
        marker(sharks,m.mommy_start_frame/FPS,'Mommy entrance | provisional handoff overlap needs review');
        marker(sharks,19.75,'Mommy singing starts | F2 timing');
        var master=comp('MUSIC_VIDEO_MASTER | add background below sharks',m.width,m.height,m.master_frames,fMaster);
        var a=footage(m.audio,fAudio,false);var al=master.layers.add(a);al.name='ORIGINAL SONG | single audio track';al.startTime=0;al.inPoint=0;al.outPoint=Math.min(a.duration,master.duration);al.audioEnabled=true;
        var chars=master.layers.add(sharks);chars.name='CHARACTERS | transparent';place(chars,0,end);mute(chars);
        marker(master,0,'Yellow | proxy pending source recovery');marker(master,m.mommy_start_frame/FPS,'Mommy entrance');marker(master,end/FPS,'End of prepared first two characters | remaining song pending');
        master.workAreaStart=0;master.workAreaDuration=end/FPS;
        // Original previews are project-bin references, never timeline backgrounds.
        for(var r=0;r<m.references.length;r++)footage(m.references[r],fRef,false);
        requireTrue(master.numLayers===2 && sharks.numLayers===2 && mommy.numLayers===7,'Unexpected project structure');
        for(var i=1;i<=project.numItems;i++){
            var it=project.item(i);if(it instanceof FootageItem && it.file)requireTrue(!it.footageMissing,'Missing source after build: '+it.name);
        }
        project.save(dest);master.openInViewer();app.endUndoGroup();
        note('PASS saved '+dest.fsName);note('MOMMY_FRAMES='+expected+' MOUTH_TRACKED_FRAMES='+mouthFrames);note('PREPARED_MASTER_FRAMES='+end+' FULL_MASTER_FRAMES='+m.master_frames);note('BACKGROUND_LAYERS=0; ORIGINAL_AUDIO_TRACKS=1');
        note('Yellow remains a provisional flattened-reference proxy; production source reconstruction pending. Render and reopen validation required.');
        saveReport();
    } catch(e){note('FAIL '+String(e)+' line '+e.line);saveReport();throw e;}
}());
