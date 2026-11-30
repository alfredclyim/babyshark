#target aftereffects
(function(){
 var root=new File($.fileName).parent.parent.parent.fsName, dir=new Folder(root+'/output/BS01-A02');
 var logf=new File(dir.fsName+'/build.log'); logf.encoding='UTF-8';
 function log(s){if(logf.open('a')){logf.writeln(new Date().toString()+' '+s);logf.close();}}
 function slider(layer,name,value){var fx=layer.property('ADBE Effect Parade').addProperty('ADBE Slider Control');fx.name=name;fx.property(1).setValue(value);return fx.property(1);}
 try {
  var dst=new File(dir.fsName+'/BS01-A02_BlueShark.aep'); if(dst.exists) throw 'Refusing to overwrite '+dst.fsName;
  var art=null; for(var i=1;i<=app.project.numItems;i++) if(app.project.item(i).name==='A02_NEUTRAL' && app.project.item(i) instanceof CompItem) art=app.project.item(i);
  if(!art) throw 'Run validate_a02.jsx first in an empty project';
  art.resolutionFactor=[1,1]; art.frameRate=30; art.duration=4; art.saveFrameToPng(0,new File(dir.fsName+'/neutral_ae_full.png'));
  var demo=art.duplicate(); demo.name='MOUTH_DEMO'; demo.duration=4; demo.resolutionFactor=[1,1];
  var ctl=demo.layers.addNull(); ctl.name='MOUTH_CONTROL'; var mouth=slider(ctl,'MOUTH_INDEX',0);
  var names=['MOUTH_SMALL_SMILE','MOUTH_OPEN_TEETH','MOUTH_NARROW','MOUTH_OVAL','MOUTH_WIDE_SMILE'];
  for(var j=0;j<5;j++){mouth.setValueAtTime(j*0.8,j); var m=demo.layer(names[j]); if(!m) throw 'Missing layer '+names[j]; m.enabled=true; m.property('ADBE Transform Group').property('ADBE Opacity').expression='Math.round(thisComp.layer("MOUTH_CONTROL").effect("MOUTH_INDEX")("Slider")) === '+j+' ? 100 : 0';}
  for(var k=1;k<=mouth.numKeys;k++) mouth.setInterpolationTypeAtKey(k,KeyframeInterpolationType.HOLD,KeyframeInterpolationType.HOLD);
  var comp=app.project.items.addComp('V0_BASELINE',600,300,1,2,30); comp.resolutionFactor=[1,1];
  var c=comp.layers.addNull();c.name='SWIM_CONTROL';slider(c,'SWIM_SPEED',1);slider(c,'TAIL_AMPLITUDE',0);slider(c,'BODY_SWAY',2);slider(c,'BODY_BOB',3);slider(c,'TAIL_DEPTH',0);slider(c,'MOUTH_INDEX',0);var point=c.property('ADBE Effect Parade').addProperty('ADBE Point Control');point.name='ROOT_POSITION';point.property(1).setValue([300,150]);
  var shark=comp.layers.add(art);shark.name='SHARK_ART';
  shark.property('ADBE Transform Group').property('ADBE Position').expression='var c=thisComp.layer("SWIM_CONTROL"); var s=c.effect("SWIM_SPEED")("Slider"); var p=c.effect("ROOT_POSITION")("Point"); var b=c.effect("BODY_BOB")("Slider"); p+[0,b*Math.sin(2*Math.PI*s*time)];';
  shark.property('ADBE Transform Group').property('ADBE Rotate Z').expression='var c=thisComp.layer("SWIM_CONTROL"); c.effect("BODY_SWAY")("Slider")*Math.sin(2*Math.PI*c.effect("SWIM_SPEED")("Slider")*time);';
  app.project.save(dst); log('SAVED '+dst.fsName+' V0_BASELINE and MOUTH_DEMO');
  comp.saveFrameToPng(0,new File(dir.fsName+'/baseline_t0.png')); log('SAVED baseline frame');
 }catch(e){log('ERROR '+e.toString()+' line='+e.line);alert('A02 baseline: '+e.toString()+' line '+e.line);}
})();
