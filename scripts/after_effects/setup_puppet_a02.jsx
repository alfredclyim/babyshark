#target aftereffects
(function(){var dir=new Folder(new File($.fileName).parent.parent.parent.fsName+'/output/BS01-A02');var f=new File(dir.fsName+'/puppet.log');f.encoding='UTF-8';function log(s){if(f.open('a')){f.writeln(new Date().toString()+' '+s);f.close();}}
try {var art=null;for(var i=1;i<=app.project.numItems;i++){var x=app.project.item(i);if(x instanceof CompItem&&x.name==='A02_NEUTRAL')art=x;}if(!art)throw 'Missing A02_NEUTRAL';
var body=art.duplicate();body.name='BODY_FOR_PUPPET';body.duration=2;for(var j=1;j<=body.numLayers;j++)body.layer(j).enabled=(body.layer(j).name==='BODY_MASTER');
var rig=app.project.items.addComp('PUPPET_WORK',600,300,1,2,30);rig.resolutionFactor=[1,1];var layer=rig.layers.add(body);layer.name='PUPPET_BODY';layer.property('ADBE Transform Group').property('ADBE Anchor Point').setValue([0,0]);layer.property('ADBE Transform Group').property('ADBE Position').setValue([0,0]);layer.selected=true;rig.openInViewer();app.project.save();log('PUPPET_WORK created for manual pin placement');
}catch(e){log('ERROR '+e.toString()+' line '+e.line);alert(e.toString());}})();
