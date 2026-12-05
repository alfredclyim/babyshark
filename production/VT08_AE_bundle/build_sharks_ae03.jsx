(function () {
    var root=new File($.fileName).parent.fsName;
    var qa=new Folder(root+'/qa/ae03');
    if(!qa.exists && !qa.create())throw new Error('Cannot create AE03 QA directory');
    var log=new File(qa.fsName+'/build.txt');
    function note(s){if(log.open('a')){log.writeln(s);log.close();}}
    function file(n){return new File(root+'/'+n);}
    function check(v,s){if(!v)throw new Error(s);}
    function median(v){v.sort(function(a,b){return a-b;});return v[Math.floor(v.length/2)];}
    function dimension(c,i){var v=[];for(var k=0;k<c.samples.length;k++)v.push(c.samples[k][i]);return median(v);}
    function ease(f,r){var x=Math.max(0,Math.min(1,(f-r[0])/(r[1]-r[0])));return x*x*(3-2*x);}
    try {
        check(!app.project.file && !app.project.dirty && app.project.numItems===0,'Expected empty AE instance');
        var from=file('BabyShark_VT08_AE02.aep'), dest=file('BabyShark_VT08_AE03.aep');
        check(from.exists && !dest.exists,'Invalid input or destination already exists');
        var cfg=file('data/ae03_character_scale.json');check(cfg.open('r'),'Missing scale config');
        var raw=cfg.read();cfg.close();
        var c=eval('('+raw+')'), b=c.characters.baby, m=c.characters[c.reference], q=c.placement;
        var scale=b.target_linear_ratio*Math.sqrt(dimension(m,1)*dimension(m,2)/(dimension(b,1)*dimension(b,2)));
        var p=app.open(from), shots;
        for(var i=1;i<=p.numItems;i++)if(p.item(i).name==='SHARKS_01_02_ALPHA | NO BACKGROUND')shots=p.item(i);
        check(shots && shots.numLayers===2,'Cannot find character composition');
        var baby=shots.layer(2), tr=baby.property('ADBE Transform Group');
        check(baby.name.indexOf('01 Yellow')===0,'Wrong character layer');
        tr.property('ADBE Anchor Point').setValue(q.center);
        tr.property('ADBE Scale').setValue([scale*100,scale*100]);
        var t=[], positions=[], position=tr.property('ADBE Position');
        for(var f=0;f<432;f++){
            var x=q.left_edge+(q.center[0]-q.left_edge)*ease(f,q.entry_blend_frames)*(1-ease(f,q.exit_x_blend_frames));
            var y=q.center[1]+(q.bottom_edge-q.center[1])*ease(f,q.exit_y_blend_frames);
            t.push(f/24);
            positions.push([q.center[0]*scale+x*(1-scale),q.center[1]*scale+y*(1-scale)]);
        }
        position.setValuesAtTimes(t,positions);
        for(var f=1;f<=position.numKeys;f++)position.setInterpolationTypeAtKey(f,KeyframeInterpolationType.HOLD,KeyframeInterpolationType.HOLD);
        p.save(dest);
        note('SAVED | '+dest.fsName+' | Yellow uniform scale '+scale*100);
        // Temporary isolated layer renders retain the final master transforms.
        var scratch=shots.duplicate();scratch.name='AE03 QA Yellow isolated';scratch.layer(1).enabled=false;
        p.save(file('qa/ae03/AE03_scratch.aep'));
    }catch(e){note(String(e));throw e;}
}());
