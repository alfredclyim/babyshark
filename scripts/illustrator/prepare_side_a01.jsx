#target illustrator
(function () {
    var root = new File($.fileName).parent.parent.parent.fsName;
    var dir = new Folder(root+'/output/BS01-A01'); if (!dir.exists && !dir.create()) throw Error('Cannot create output directory');
    var logFile = new File(dir.fsName+'/prepare.log'); logFile.encoding='UTF-8';
    function log(s) { if(!logFile.open('a')) throw Error(logFile.error); logFile.writeln(new Date()+' '+s); logFile.close(); }
    var target = new File(dir.fsName+'/BlueShark_Side_Master.ai');
    if(target.exists) { alert('Refusing to overwrite '+target.fsName); return; }
    var src, out;
    try {
        log('START Illustrator '+app.version); app.coordinateSystem=CoordinateSystem.DOCUMENTCOORDINATESYSTEM;
        src = app.open(new File(root+'/assets/source/sharks5 graphics_mouths_2.ai'));
        log('OPEN '+src.name);
        var names=['MOUTH_SMALL_SMILE','MOUTH_OPEN_TEETH','MOUTH_NARROW','MOUTH_OVAL','MOUTH_WIDE_SMILE'];
        var mouthIdx=[0,1,2,3,4], bodies=[], mouths=[];
        out=app.documents.add(DocumentColorSpace.RGB,600,300); out.artboards[0].artboardRect=[0,300,600,0];
        var first=out.layers[0]; first.name='BODY_MASTER';
        for(var i=0;i<5;i++) {
            var b=src.layers[1].pageItems[i], bounds=b.visibleBounds;
            var layer=i===0?first:out.layers.add(); if(i!==0) layer.name='BODY_VARIANT_'+i;
            var clone=b.duplicate(layer,ElementPlacement.PLACEATBEGINNING);
            var cb=clone.visibleBounds; var dx=70-cb[0],dy=250-cb[1]; clone.translate(dx,dy); log('CLONE before='+cb+' after='+clone.visibleBounds+' artboard='+out.artboards[0].artboardRect);
            bodies.push(layer);
            log('BODY '+i+' sourceBounds='+bounds+' translation='+dx+','+dy);
        }
        for(var j=0;j<5;j++) {
            var ml=out.layers.add(); ml.name=names[j];
            var mb=src.layers[1].pageItems[j].visibleBounds;
            var originalM=src.layers[0].pageItems[mouthIdx[j]]; var sourceM=originalM.visibleBounds; var m=originalM.duplicate(ml,ElementPlacement.PLACEATBEGINNING); var mc=m.visibleBounds; m.translate(70+(sourceM[0]-mb[0])-mc[0],250+(sourceM[1]-mb[1])-mc[1]); mouths.push(ml); log('MOUTH '+j+' source='+sourceM+' placed='+m.visibleBounds);
        }
        var opt=new ExportOptionsPNG24(); opt.artBoardClipping=true; opt.transparency=true; opt.antiAliasing=true; opt.horizontalScale=200; opt.verticalScale=200;
        function vis(bodyIndex,mouthIndex) { for(var k=0;k<5;k++){bodies[k].visible=(k===bodyIndex); mouths[k].visible=(k===mouthIndex);} }
        for(var n=0;n<5;n++) {
            var sb=src.layers[1].pageItems[n].visibleBounds;
            src.activate(); src.artboards[0].artboardRect=[sb[0]-70,sb[1]+50,sb[0]+530,sb[1]-250]; log('SOURCE '+n+' artboard='+src.artboards[0].artboardRect+' bounds='+src.layers[1].pageItems[n].visibleBounds);
            for(var a=0;a<src.layers[1].pageItems.length;a++){var si=src.layers[1].pageItems[a]; if(si.parent===src.layers[1]) si.hidden=(a!==n);}
            for(var c=0;c<src.layers[0].pageItems.length;c++){var mi=src.layers[0].pageItems[c]; if(mi.parent===src.layers[0]) mi.hidden=true;}
            src.exportFile(new File(dir.fsName+'/body_source_'+n+'.png'),ExportType.PNG24,opt);
            src.layers[0].pageItems[mouthIdx[n]].hidden=false;
            src.exportFile(new File(dir.fsName+'/expression_source_'+n+'.png'),ExportType.PNG24,opt);
            out.activate(); vis(n,-1); out.exportFile(new File(dir.fsName+'/body_original_'+n+'.png'),ExportType.PNG24,opt);
            vis(n,n); out.exportFile(new File(dir.fsName+'/expression_original_'+n+'.png'),ExportType.PNG24,opt);
            vis(0,n); out.exportFile(new File(dir.fsName+'/expression_master_'+n+'.png'),ExportType.PNG24,opt);
            log('EXPORTED variant '+n);
        }
        vis(0,0);
        var save=new IllustratorSaveOptions(); save.pdfCompatible=true; save.compressed=true;
        out.saveAs(target,save); log('SAVED '+target.fsName);
        out.close(SaveOptions.DONOTSAVECHANGES); src.close(SaveOptions.DONOTSAVECHANGES); log('COMPLETE');
    } catch(e) { log('ERROR '+e+' line='+e.line+' file='+e.fileName+' stack='+$.stack); alert('A01 preparation failed: '+e+' line '+e.line); }
})();
