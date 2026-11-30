#target aftereffects
(function(){
 var root=new File($.fileName).parent.parent.parent.fsName,dir=new Folder(root+'/output/BS01-B01'),logf=new File(dir.fsName+'/ae_build.log');logf.encoding='UTF-8';
 function log(s){if(logf.open('a')){logf.writeln(new Date().toString()+' '+s);logf.close();}}
 function slider(layer,n,v){var e=layer.property('ADBE Effect Parade').addProperty('ADBE Slider Control');e.name=n;e.property(1).setValue(v);return e.property(1);}
 try{
 var target=new File(dir.fsName+'/BS01-B01_BlueShark_Front.aep');if(target.exists)throw Error('Refusing overwrite');
 if(app.project && app.project.file) app.project.save(new File(dir.fsName+'/R3_scratch_preserved.aep'));app.newProject();var bodies=[],mouths=[],names=['SMILE','WIDE_TEETH','OVAL','NARROW','DOWNTURN_TEETH','SMALL_SMILE','OPEN_TEETH'];
 for(var i=0;i<7;i++){bodies[i]=app.project.importFile(new ImportOptions(new File(dir.fsName+'/body_'+i+'.png')));mouths[i]=app.project.importFile(new ImportOptions(new File(dir.fsName+'/mouth_'+i+'.png')));}
 function build(n,dur,bob,tilt,dance,sing){
  var c=app.project.items.addComp(n,600,400,1,dur,30);var ctrl=c.layers.addNull();ctrl.name='FRONT_CONTROLS';var index=slider(ctrl,'MOUTH_INDEX',0);slider(ctrl,'BODY_BOB',bob);slider(ctrl,'BODY_TILT',tilt);slider(ctrl,'DANCE_SPEED',0.5);slider(ctrl,'DANCE_AMPLITUDE',dance);
  var pos=ctrl.property('ADBE Effect Parade').addProperty('ADBE Point Control');pos.name='ROOT_POSITION';pos.property(1).setValue([300,200]);
  var art=c.layers.addNull();art.name='CHARACTER_ROOT';art.property('ADBE Transform Group').property('ADBE Position').expression='var c=thisComp.layer("FRONT_CONTROLS");var p=c.effect("ROOT_POSITION")("Point");var s=c.effect("DANCE_SPEED")("Slider");var a=c.effect("DANCE_AMPLITUDE")("Slider");p+[0,(c.effect("BODY_BOB")("Slider")+a)*Math.sin(2*Math.PI*s*time)]';
  art.property('ADBE Transform Group').property('ADBE Rotate Z').expression='var c=thisComp.layer("FRONT_CONTROLS");var a=c.effect("DANCE_AMPLITUDE")("Slider");(c.effect("BODY_TILT")("Slider")+a*0.2)*Math.sin(2*Math.PI*c.effect("DANCE_SPEED")("Slider")*time)';
  for(var j=0;j<7;j++){var b=c.layers.add(bodies[j]);b.name='BODY_'+names[j];b.property('ADBE Transform Group').property('ADBE Scale').setValue([25,25]);b.property('ADBE Transform Group').property('ADBE Position').setValue([300,200]);b.parent=art;b.property('ADBE Transform Group').property('ADBE Opacity').expression='Math.round(thisComp.layer("FRONT_CONTROLS").effect("MOUTH_INDEX")("Slider"))==='+j+'?100:0';}
  for(var k=0;k<7;k++){var m=c.layers.add(mouths[k]);m.name='MOUTH_'+names[k];m.property('ADBE Transform Group').property('ADBE Scale').setValue([25,25]);m.property('ADBE Transform Group').property('ADBE Position').setValue([300,200]);m.parent=art;m.property('ADBE Transform Group').property('ADBE Opacity').expression='Math.round(thisComp.layer("FRONT_CONTROLS").effect("MOUTH_INDEX")("Slider"))==='+k+'?100:0';}
  if(sing){index=ctrl.property('ADBE Effect Parade').property('MOUTH_INDEX').property(1);for(var q=0;q<7;q++){index.setValueAtTime(q*dur/7,q);}for(var z=1;z<=index.numKeys;z++)index.setInterpolationTypeAtKey(z,KeyframeInterpolationType.HOLD,KeyframeInterpolationType.HOLD);}
  return c;
 }
 var idle=build('FRONT_IDLE',2,3,1,0,false),sing=build('FRONT_SING',4,2,0.5,0,true),dance=build('FRONT_DANCE_PRELIMINARY',4,3,2,6,false),happy=build('FRONT_HAPPY_PRELIMINARY',3,2,2,5,false);
 app.project.save(target);log('SAVED preliminary project '+target.fsName);idle.saveFrameToPng(0,new File(dir.fsName+'/ae_idle_neutral.png'));for(var f=0;f<120;f++)sing.saveFrameToPng(f/30,new File(dir.fsName+'/sing_frames/frame_'+('0000'+f).slice(-4)+'.png'));log('QUEUED sing 120');
 }catch(e){log('ERROR '+e.toString()+' line='+e.line);alert('B01 build failed '+e.toString()+' line '+e.line);}
})();
