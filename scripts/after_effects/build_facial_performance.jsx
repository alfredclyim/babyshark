#target aftereffects
(function(){
 var root=new File($.fileName).parent.parent.parent.fsName, out=new Folder(root+'/output/BS01-B01-R2-R2C-R1');
 var log=new File(out.fsName+'/build.log'); function say(s){log.open('a');log.writeln(s);log.close();}
 function find(n){for(var i=1;i<=app.project.numItems;i++){var x=app.project.item(i);if(x instanceof CompItem && x.name===n)return x;}throw Error('Missing '+n);}
 function slider(f,n,v){var p=f.addProperty('ADBE Slider Control');p.name=n;p.property(1).setValue(v);return p.property(1);}
 function reset(p,v){while(p.numKeys)p.removeKey(1);p.setValue(v);}
 function key(p, data, hold){while(p.numKeys)p.removeKey(1);for(var i=0;i<data.length;i++){p.setValueAtTime(data[i][0]/30,data[i][1]);if(hold)p.setInterpolationTypeAtKey(i+1,KeyframeInterpolationType.HOLD,KeyframeInterpolationType.HOLD);}}
 try{
  if(!out.exists)throw Error('Output directory missing');
  var target=new File(out.fsName+'/BlueShark_FacialPerformance.aep');if(target.exists)throw Error('Target exists; refusing to overwrite');
  app.open(new File(root+'/output/BS01-B01-R2-R2B-R1/BlueShark_BlinkRig_Refined.aep'));
  var art=find('FRONT_BLINK_REFINED_ART').duplicate();art.name='FACIAL_PERFORMANCE_MASTER';art.duration=8;for(var i=1;i<=art.numLayers;i++)art.layer(i).outPoint=8;
  var ctl=art.layer('EYE_CONTROL');ctl.name='FACIAL_CONTROL';var fx=ctl.property('ADBE Effect Parade');
  reset(fx.property('EYE_LOOK_X').property(1),0);reset(fx.property('EYE_LOOK_Y').property(1),0);reset(fx.property('BLINK').property(1),0);
  slider(fx,'MOUTH_INDEX',0);slider(fx,'BLINK_LEFT',0);slider(fx,'BLINK_RIGHT',0);slider(fx,'BLINK_BOTH',0);slider(fx,'CHEERFUL_EYES',0);
  art.layer('MOUTH_CONTROL').property('ADBE Effect Parade').property('MOUTH_INDEX').property(1).expression='thisComp.layer("FACIAL_CONTROL").effect("MOUTH_INDEX")("Slider")';
  for(var s=0;s<2;s++){
   var side=s?'RIGHT':'LEFT', lid=art.layer('EYELID_'+side);
   var mp=lid.property('ADBE Mask Parade').property(1).property('ADBE Mask Shape');mp.expression=mp.expression.replace(/thisComp.layer\("EYE_CONTROL"\).effect\("BLINK"\)\("Slider"\)/g,'Math.max(thisComp.layer("FACIAL_CONTROL").effect("BLINK_BOTH")("Slider"),thisComp.layer("FACIAL_CONTROL").effect("BLINK_'+side+'")("Slider"))');
   lid.property('ADBE Transform Group').property('ADBE Opacity').expression='Math.max(thisComp.layer("FACIAL_CONTROL").effect("BLINK_BOTH")("Slider"),thisComp.layer("FACIAL_CONTROL").effect("BLINK_'+side+'")("Slider"))<=0?0:100';
   var iris=art.layer('IRIS_'+side).property('ADBE Transform Group').property('ADBE Position');iris.expression=iris.expression.replace(/EYE_CONTROL/g,'FACIAL_CONTROL');
  }
  var contour=art.layer('CLOSED_CONTOUR_A');var other=contour.duplicate();
  function maskContour(layer,side,style){layer.name='CONTOUR_'+side+'_'+style;var m=layer.property('ADBE Mask Parade').addProperty('ADBE Mask Atom'),shape=new Shape();shape.vertices=side==='LEFT'?[[0,0],[1200,0],[1200,1800],[0,1800]]:[[1200,0],[2400,0],[2400,1800],[1200,1800]];shape.closed=true;shape.inTangents=[[0,0],[0,0],[0,0],[0,0]];shape.outTangents=shape.inTangents;m.property('ADBE Mask Shape').setValue(shape);layer.property('ADBE Transform Group').property('ADBE Opacity').expression='var c=thisComp.layer("FACIAL_CONTROL");var b=clamp(Math.max(c.effect("BLINK_BOTH")("Slider"),c.effect("BLINK_'+side+'")("Slider")),0,100);linear(b,85,100,0,100)*'+(style==='A'?'(1-clamp(c.effect("CHEERFUL_EYES")("Slider"),0,100)/100)':'clamp(c.effect("CHEERFUL_EYES")("Slider"),0,100)/100')+';';}
  maskContour(contour,'LEFT','A');maskContour(other,'RIGHT','A');
  // Relaxed contours are preserved; cheerful is an optional alternate asset.
  for(var k=0;k<2;k++){var b=art.layers.add(app.project.importFile(new ImportOptions(new File(root+'/output/BS01-B01-R2-R2B-R1/contour_B.png'))));b.outPoint=8;maskContour(b,k?'RIGHT':'LEFT','B');}
  function performance(name,duration, mouth,x,y,blinks){var a=art.duplicate();a.name=name+'_ART';a.duration=duration;for(var j=1;j<=a.numLayers;j++)a.layer(j).outPoint=duration;var f=a.layer('FACIAL_CONTROL').property('ADBE Effect Parade');key(f.property('MOUTH_INDEX').property(1),mouth,true);key(f.property('EYE_LOOK_X').property(1),x,false);key(f.property('EYE_LOOK_Y').property(1),y,false);key(f.property('BLINK_BOTH').property(1),blinks,false);var c=app.project.items.addComp(name,1920,1080,1,duration,30),l=c.layers.add(a);l.property('ADBE Transform Group').property('ADBE Scale').setValue([60,60]);return c;}
  var idle=performance('FRONT_IDLE',8,[[0,0]],[[0,0],[45,.25],[90,0],[150,-.25],[210,0],[240,0]],[[0,0],[70,-.2],[140,.1],[210,0],[240,0]],[[0,0],[50,0],[54,100],[59,0],[155,0],[159,100],[164,0],[240,0]]);
  var singing=performance('FRONT_SINGING',8,[[0,0],[12,1],[24,2],[36,3],[48,4],[60,5],[72,6],[84,3],[96,1],[108,0],[120,4],[132,2],[144,5],[156,6],[168,1],[180,3],[192,5],[204,2],[216,4],[228,0]],[[0,0],[60,-.4],[120,.4],[180,-.2],[240,0]],[[0,0],[75,-.3],[150,.2],[240,0]],[[0,0],[65,0],[69,100],[74,0],[165,0],[169,100],[174,0],[240,0]]);
  var cheer=performance('FRONT_CHEERFUL',6,[[0,0],[25,4],[65,5],[105,6],[140,4],[165,0]],[[0,0],[40,.15],[100,-.15],[180,0]],[[0,0],[60,-.15],[180,0]],[[0,0],[45,0],[49,100],[54,0],[120,0],[124,100],[129,0],[180,0]]);
  var stress=performance('FRONT_FACIAL_STRESS_TEST',6,[[0,0],[15,1],[30,2],[45,3],[60,4],[75,5],[90,6],[150,0]],[[0,-1],[45,1],[90,-1],[135,1],[180,0]],[[0,-1],[45,1],[90,1],[135,-1],[180,0]],[[0,0],[20,0],[24,100],[29,0],[100,0],[104,100],[109,0],[180,0]]);
  var sf=find('FRONT_FACIAL_STRESS_TEST_ART').layer('FACIAL_CONTROL').property('ADBE Effect Parade');key(sf.property('BLINK_LEFT').property(1),[[0,0],[40,0],[44,100],[49,0],[180,0]],false);key(sf.property('BLINK_RIGHT').property(1),[[0,0],[65,0],[69,100],[74,0],[180,0]],false);
  app.project.save(target);say('SAVED '+target.fsName);
  var jobs=[idle,singing,cheer,stress];for(var q=0;q<jobs.length;q++){var d=new Folder(out.fsName+'/'+jobs[q].name+'_frames');if(!d.exists)d.create();for(var frame=0;frame<jobs[q].duration*30;frame++)jobs[q].saveFrameToPng(frame/30,new File(d.fsName+'/frame_'+('0000'+frame).slice(-4)+'.png'));say('QUEUED '+jobs[q].name);}
 }catch(e){say('ERROR '+e.toString()+' line '+e.line);}
})();
