#target aftereffects
(function(){
 var root=new File($.fileName).parent.parent.parent.fsName,out=new Folder(root+'/output/BS01-B01-R2-R2B-R1'),log=new File(out.fsName+'/build.log');
 function l(s){log.open('a');log.writeln(s);log.close();}
 function find(n){for(var i=1;i<=app.project.numItems;i++){var p=app.project.item(i);if(p instanceof CompItem&&p.name===n)return p;}throw Error('Missing '+n);}
 function stat(p,v){while(p.numKeys)p.removeKey(1);p.setValue(v);}
 function keys(p,frames){while(p.numKeys)p.removeKey(1);for(var j=0;j<frames.length;j++){p.setValueAtTime(frames[j][0]/30,frames[j][1]);p.setTemporalEaseAtKey(j+1,[new KeyframeEase(0,45)],[new KeyframeEase(0,45)]);}}
 try{
  if(!app.project.file || app.project.file.name!=='BlueShark_BlinkRig.aep')throw Error('Open the R2B project first; current project was not changed.');
  var base=find('FRONT_BLINK_ART'), art=base.duplicate();art.name='FRONT_BLINK_REFINED_ART';
  var blink=art.layer('EYE_CONTROL').property('ADBE Effect Parade').property('BLINK').property(1);
  // Nine-frame blink, four frames down and five up, two cycles.
  keys(blink,[[0,0],[27,0],[31,100],[36,0],[75,0],[79,100],[84,0],[119,0]]);
  var sides=['left','right'],x1=[850,1360],x2=[1075,1590],mid=[961,1475],top=[650,690],bot=[900,950],curve=[25,20];
  for(var s=0;s<2;s++){
   var lid=art.layer('EYELID_'+sides[s].toUpperCase());lid.replaceSource(app.project.importFile(new ImportOptions(new File(out.fsName+'/eyelid_'+sides[s]+'.png'))),false);
   lid.property('ADBE Mask Parade').property(1).property('ADBE Mask Shape').expression='var b=clamp(thisComp.layer("EYE_CONTROL").effect("BLINK")("Slider"),0,100)/100; var y='+top[s]+'+('+bot[s]+'-'+top[s]+')*b; var c='+curve[s]+'; createPath([['+x1[s]+',0],['+x2[s]+',0],['+x2[s]+',y],['+mid[s]+',y+c],['+x1[s]+',y]], [[0,0],[0,0],[0,0],[55,0],[0,0]], [[0,0],[0,0],[0,0],[-55,0],[0,0]], true);';
  }
  var contour=art.layers.add(app.project.importFile(new ImportOptions(new File(out.fsName+'/contour_A.png'))));contour.name='CLOSED_CONTOUR_A';contour.outPoint=4;
  contour.property('ADBE Transform Group').property('ADBE Opacity').expression='linear(clamp(thisComp.layer("EYE_CONTROL").effect("BLINK")("Slider"),0,100),85,100,0,100)';
  var comp=app.project.items.addComp('FRONT_BLINK_REFINED',1920,1080,1,4,30), layer=comp.layers.add(art);layer.property('ADBE Transform Group').property('ADBE Scale').setValue([60,60]);
  var look=art.duplicate();look.name='FRONT_BLINK_LOOK_REFINED_ART';var fx=look.layer('EYE_CONTROL').property('ADBE Effect Parade'),x=fx.property('EYE_LOOK_X').property(1),y=fx.property('EYE_LOOK_Y').property(1),kt=[0,0.6,1.4,2.1,3.0,3.9],xv=[0,-1,-1,1,1,0],yv=[0,0,1,1,-1,0];for(var t=0;t<kt.length;t++){x.setValueAtTime(kt[t],xv[t]);y.setValueAtTime(kt[t],yv[t]);}
  var lc=app.project.items.addComp('FRONT_BLINK_LOOK_REFINED',1920,1080,1,4,30),ll=lc.layers.add(look);ll.property('ADBE Transform Group').property('ADBE Scale').setValue([60,60]);
  var cheerful=art.duplicate();cheerful.name='FRONT_CLOSED_CHEERFUL_ART';stat(cheerful.layer('EYE_CONTROL').property('ADBE Effect Parade').property('BLINK').property(1),100);cheerful.layer('CLOSED_CONTOUR_A').replaceSource(app.project.importFile(new ImportOptions(new File(out.fsName+'/contour_B.png'))),false);cheerful.layer('CLOSED_CONTOUR_A').name='CLOSED_CONTOUR_B';
  var seven=art.duplicate();seven.name='FRONT_BLINK_SEVEN_FRAME_ART';keys(seven.layer('EYE_CONTROL').property('ADBE Effect Parade').property('BLINK').property(1),[[0,0],[27,0],[30,100],[34,0],[75,0],[78,100],[82,0],[119,0]]);
  app.project.save(new File(out.fsName+'/BlueShark_BlinkRig_Refined.aep'));l('SAVED');
  function dir(n){var d=new Folder(out.fsName+'/'+n);if(!d.exists)d.create();return d;}
  var cs=[comp,lc];for(var c=0;c<cs.length;c++){var d=dir(cs[c].name+'_frames');for(var f=0;f<120;f++)cs[c].saveFrameToPng(f/30,new File(d.fsName+'/frame_'+('0000'+f).slice(-4)+'.png'));l(cs[c].name+' rendered');}
  var q=dir('qa_frames');for(var n=0;n<5;n++){var a=art.duplicate();stat(a.layer('EYE_CONTROL').property('ADBE Effect Parade').property('BLINK').property(1),n*25);a.saveFrameToPng(0,new File(q.fsName+'/closure_'+n+'.png'));a.remove();}
  cheerful.saveFrameToPng(0,new File(q.fsName+'/cheerful.png'));
  for(var m=0;m<7;m++){var a=art.duplicate();stat(a.layer('EYE_CONTROL').property('ADBE Effect Parade').property('BLINK').property(1),0);stat(a.layer('MOUTH_CONTROL').property('ADBE Effect Parade').property('MOUTH_INDEX').property(1),m);a.saveFrameToPng(0,new File(q.fsName+'/mouth_'+m+'.png'));a.remove();}
  for(var f=24;f<39;f++)seven.saveFrameToPng(f/30,new File(q.fsName+'/seven_'+('0000'+f).slice(-4)+'.png'));
  l('QA rendered');
 }catch(e){l('ERROR '+e.toString()+' line '+e.line);}
})();
