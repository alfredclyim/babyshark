#target illustrator
(function(){
 var root=new File($.fileName).parent.parent.parent.fsName,dir=new Folder(root+'/output/BS01-B01-R1'),logf=new File(dir.fsName+'/illustrator.log');logf.encoding='UTF-8';function log(s){if(logf.open('a')){logf.writeln(new Date().toString()+' '+s);logf.close();}}
 try{var dest=new File(dir.fsName+'/BlueShark_Front_Master_R1.ai');if(dest.exists)throw Error('Refusing overwrite');var doc=app.open(new File(root+'/output/BS01-B01/BlueShark_Front_Master.ai'));var names=['SMILE','WIDE_TEETH','OVAL','NARROW','DOWNTURN_TEETH','SMALL_SMILE','OPEN_TEETH'];var s=0.963001,tx=2.648,ty=4.152;
 for(var i=0;i<names.length;i++){var ml=doc.layers.getByName('MOUTH_'+names[i]);ml.visible=true;var item=ml.pageItems[0];if(i>=1&&i<=4){var b=item.visibleBounds;var x=s*b[0]+tx, y=400-(s*(400-b[1])+ty);item.resize(s*100,s*100,true,true,true,true,s*100,Transformation.CENTER);var c=item.visibleBounds;item.translate(x-c[0],y-c[1]);}ml.visible=i===0;doc.layers.getByName('BODY_'+names[i]).visible=i===0;log('REGISTERED '+names[i]);}
 var opt=new IllustratorSaveOptions();opt.pdfCompatible=true;opt.compressed=true;doc.saveAs(dest,opt);log('SAVED '+dest.fsName);doc.close(SaveOptions.DONOTSAVECHANGES);
 }catch(e){log('ERROR '+e.toString()+' line '+e.line);alert(e.toString());}
})();
