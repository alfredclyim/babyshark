#target illustrator
(function(){
 var root=new File($.fileName).parent.parent.parent.fsName, dir=new Folder(root+'/output/BS01-B01'); if(!dir.exists)dir.create();
 var logf=new File(dir.fsName+'/prepare.log');logf.encoding='UTF-8';function log(s){if(logf.open('a')){logf.writeln(new Date()+' '+s);logf.close();}}
 var src,out;log('START root='+root+' Illustrator='+app.version);try{
 var target=new File(dir.fsName+'/BlueShark_Front_Master.ai');if(target.exists)throw Error('Refusing overwrite');
 app.coordinateSystem=CoordinateSystem.DOCUMENTCOORDINATESYSTEM;
 src=app.open(new File(root+'/assets/source/sharks5 graphics_mouths.ai'));out=app.documents.add(DocumentColorSpace.RGB,600,400);out.artboards[0].artboardRect=[0,400,600,0];
 var ids=[14,4,2,1,0,3,5],names=['SMILE','WIDE_TEETH','OVAL','NARROW','DOWNTURN_TEETH','SMALL_SMILE','OPEN_TEETH'], bodies=[],mouths=[];
 for(var i=0;i<7;i++){
  var b=src.layers[1].pageItems[i], sb=b.visibleBounds, layer=i===0?out.layers[0]:out.layers.add();layer.name='BODY_'+names[i];
  var copy=b.duplicate(layer,ElementPlacement.PLACEATBEGINNING), cb=copy.visibleBounds;copy.translate(110-cb[0],350-cb[1]);bodies.push(layer);
  var m=src.layers[0].pageItems[ids[i]], mb=m.visibleBounds, ml=out.layers.add();ml.name='MOUTH_'+names[i];var mc=m.duplicate(ml,ElementPlacement.PLACEATBEGINNING), bb=mc.visibleBounds;
  mc.translate(110+(mb[0]-sb[0])-bb[0],350+(mb[1]-sb[1])-bb[1]);mouths.push(ml);log('VARIANT '+names[i]+' body='+sb+' mouth='+mb+' relative='+(mb[0]-sb[0])+','+(mb[1]-sb[1]));
 }
 function visible(b,m){for(var k=0;k<7;k++){bodies[k].visible=k===b;mouths[k].visible=k===m;}}
 var opt=new ExportOptionsPNG24();opt.artBoardClipping=true;opt.transparency=true;opt.antiAliasing=true;opt.horizontalScale=400;opt.verticalScale=400;
 visible(0,0);log('BEFORE SAVE');var early=new IllustratorSaveOptions();early.pdfCompatible=true;early.compressed=true;out.saveAs(target,early);log('EARLY SAVED');
 for(var n=0;n<7;n++){
  out.activate();visible(n,-1);out.exportFile(new File(dir.fsName+'/body_'+n+'.png'),ExportType.PNG24,opt);
  visible(-1,n);out.exportFile(new File(dir.fsName+'/mouth_'+n+'.png'),ExportType.PNG24,opt);
  visible(n,n);out.exportFile(new File(dir.fsName+'/prepared_'+n+'.png'),ExportType.PNG24,opt);
  src.activate();var bounds=src.layers[1].pageItems[n].visibleBounds;src.artboards[0].artboardRect=[bounds[0]-110,bounds[1]+50,bounds[0]+490,bounds[1]-350];
  for(var a=0;a<src.layers[1].pageItems.length;a++)if(src.layers[1].pageItems[a].parent===src.layers[1])src.layers[1].pageItems[a].hidden=a!==n;
  for(var c=0;c<src.layers[0].pageItems.length;c++)if(src.layers[0].pageItems[c].parent===src.layers[0])src.layers[0].pageItems[c].hidden=c!==ids[n];
  src.exportFile(new File(dir.fsName+'/original_'+n+'.png'),ExportType.PNG24,opt);log('EXPORTED '+n);
 }
 out.activate();visible(0,0);log('SAVED '+target.fsName);out.close(SaveOptions.DONOTSAVECHANGES);src.close(SaveOptions.DONOTSAVECHANGES);log('COMPLETE');
 }catch(e){log('ERROR '+e.toString()+' line='+e.line+' stack='+$.stack);alert('B01 preparation: '+e.toString()+' line '+e.line);}
})();
