#target aftereffects
(function () {
    var root=new File($.fileName).parent.parent.parent.fsName;
    var dir=new Folder(root+'/output/BS01-A02'); if(!dir.exists) dir.create();
    var lf=new File(dir.fsName+'/environment.log'); lf.encoding='UTF-8';
    function log(s){if(!lf.open('a')) throw Error('log open '+lf.error); lf.writeln(new Date().toString()+' '+s); lf.close();}
    try {
        log('START After Effects '+app.version+' OS '+$.os+' ExtendScript '+$.version);
        if(app.project && (app.project.file || app.project.numItems>0)) throw Error('Existing project is open; refusing to replace it');
        var source=new File(root+'/output/BS01-A01/BlueShark_Side_Master.ai'); if(!source.exists) throw Error('Missing source '+source.fsName);
        var target=new File(dir.fsName+'/A02_environment_probe.aep'); if(target.exists) throw Error('Refusing to overwrite '+target.fsName);
        var opts=new ImportOptions(source); if(!opts.canImportAs(ImportAsType.COMP_CROPPED_LAYERS)) throw Error('Composition retain layer sizes unavailable'); opts.importAs=ImportAsType.COMP_CROPPED_LAYERS;
        var comp=app.project.importFile(opts); log('IMPORT name='+comp.name+' type='+comp.typeName+' size='+comp.width+'x'+comp.height+' layers='+comp.numLayers);
        comp.frameRate=30; comp.duration=2;
        for(var i=1;i<=comp.numLayers;i++){var l=comp.layer(i); log('LAYER '+i+' name='+l.name+' enabled='+l.enabled+' size='+l.width+'x'+l.height); l.enabled=(l.name.indexOf('BODY_MASTER')>=0 || l.name.indexOf('MOUTH_SMALL_SMILE')>=0);}
        comp.name='A02_NEUTRAL';
        app.project.save(target); log('SAVED '+target.fsName);
        comp.saveFrameToPng(0,new File(dir.fsName+'/neutral_ae.png')); log('FRAME exported');
    }catch(e){log('ERROR '+e+' line='+e.line+' stack='+$.stack); alert('A02 environment: '+e+' line '+e.line);}
})();
