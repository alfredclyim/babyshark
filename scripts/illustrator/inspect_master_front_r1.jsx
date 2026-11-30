#target illustrator
(function () {
    var root = new File($.fileName).parent.parent.parent.fsName;
    var dir = new Folder(root + '/output/BS01-B01-R1'); if (!dir.exists && !dir.create()) throw Error('Cannot create output directory');
    var logFile = new File(dir.fsName + '/diagnostic.log');
    function log(s) { logFile.encoding='UTF-8'; if (!logFile.open('a')) throw Error('Cannot open log: '+logFile.error); logFile.writeln(new Date().toString()+' '+s); logFile.close(); }
    function q(s) { return '"'+String(s).replace(/\\/g,'\\\\').replace(/"/g,'\\"').replace(/\r/g,'\\r').replace(/\n/g,'\\n').replace(/\t/g,'\\t')+'"'; }
    function value(fn, fallback) { try { var v=fn(); return v===undefined?fallback:v; } catch(e) { return fallback; } }
    function arr(a) { if (!a) return 'null'; var r=[]; for(var i=0;i<a.length;i++) r.push(isFinite(Number(a[i])) ? Number(a[i]) : 'null'); return '['+r.join(',')+']'; }
    var f, count=0, errors=0, truncated=0, first=true;
    function write(s) { if (!f.write(s)) throw Error('inventory write failed: '+f.error); }
    function record(s) { write((first?'':',\n')+s); first=false; count++; if(count%100===0) { f.close(); log('progress records='+count); if(!f.open('a')) throw Error('reopen failed '+f.error); } }
    function walk(parent, parentId, depth) {
        if(depth>32) { truncated++; log('DEPTH LIMIT '+parentId); return; }
        var collection=value(function(){return parent.pageItems;},null); if(!collection) return;
        var length=collection.length;
        for(var i=0;i<length;i++) {
            try {
                var x=collection[i]; if(x.parent != parent) continue;
                var id=parentId+'/p'+i, type=x.typename;
                var row='{'+ '"id":'+q(id)+',"parent":'+q(parentId)+',"collection_index":'+i+',"type":'+q(type)+',"name":'+q(value(function(){return x.name;},''))+',"hidden":'+value(function(){return x.hidden;},'null')+',"locked":'+value(function(){return x.locked;},'null')+',"visible_bounds":'+arr(value(function(){return x.visibleBounds;},null))+',"geometric_bounds":'+arr(value(function(){return x.geometricBounds;},null))+',"z_order":'+value(function(){return x.zOrderPosition;},'null')+',"clipped":'+value(function(){return x.clipped;},'null')+',"clipping":'+value(function(){return x.clipping;},'null')+'}';
                record(row);
                if(type==='GroupItem') walk(x,id,depth+1);
                if(type==='CompoundPathItem') {
                    var paths=x.pathItems; for(var k=0;k<paths.length;k++) { var p=paths[k]; record('{"id":'+q(id+'/c'+k)+',"parent":'+q(id)+',"collection_index":'+k+',"type":"PathItem","name":'+q(value(function(){return p.name;},''))+',"hidden":'+value(function(){return p.hidden;},'null')+',"locked":'+value(function(){return p.locked;},'null')+',"visible_bounds":'+arr(value(function(){return p.visibleBounds;},null))+',"geometric_bounds":'+arr(value(function(){return p.geometricBounds;},null))+',"z_order":'+value(function(){return p.zOrderPosition;},'null')+',"clipped":null,"clipping":'+value(function(){return p.clipping;},'null')+'}'); }
                }
            } catch(e) { errors++; log('ITEM ERROR parent='+parentId+' index='+i+' error='+e+' line='+e.line); }
        }
    }
    function layerWalk(layer,id,depth,parentId) {
        record('{"id":'+q(id)+',"parent":'+q(parentId)+',"type":"Layer","name":'+q(layer.name)+',"visible":'+layer.visible+',"locked":'+layer.locked+',"z_order":'+value(function(){return layer.zOrderPosition;},'null')+'}');
        walk(layer,id,0);
        for(var j=0;j<layer.layers.length;j++) layerWalk(layer.layers[j],id+'/l'+j,depth+1,id);
    }
    try {
        log('START script='+$.fileName+' Illustrator='+app.version+' OS='+$.os+' engine='+$.version);
        var probe=new File(dir.fsName+'/absolute_write_probe.txt'); if(!probe.open('w')) throw Error('probe open '+probe.error); if(!probe.writeln('timestamp='+new Date())) throw Error('probe write '+probe.error); probe.close(); log('absolute file creation/write OK: '+probe.fsName);
        var tests=['ASCII','Слой 2']; for(var t=0;t<tests.length;t++) { var wf=new File(dir.fsName+'/encoding_probe_'+t+'.txt'); var opened=wf.open('w'); var encoding=wf.encoding; var written=opened?wf.write(tests[t]):false; var err=wf.error; if(opened) wf.close(); log('default encoding test='+t+' encoding='+encoding+' open='+opened+' write='+written+' error='+err+' size='+wf.length); }
        var source=new File(root+'/output/BS01-B01-R1/BlueShark_Front_Master_R1.ai'); if(!source.exists) throw Error('Missing source '+source.fsName);
        var doc=app.open(source); log('OPEN '+doc.name+' width='+doc.width+' height='+doc.height+' artboards='+doc.artboards.length+' layers='+doc.layers.length+' pageItems='+doc.pageItems.length);
        f=new File(dir.fsName+'/master_inventory.json'); f.encoding='UTF-8'; if(!f.open('w')) throw Error('inventory open '+f.error);
        write('{"document":{"name":'+q(doc.name)+',"width":'+doc.width+',"height":'+doc.height+',"artboard_count":'+doc.artboards.length+',"layer_count":'+doc.layers.length+',"page_item_count":'+doc.pageItems.length+'},"artboards":[');
        for(var a=0;a<doc.artboards.length;a++) { if(a) write(','); write('{"index":'+a+',"name":'+q(doc.artboards[a].name)+',"rect":'+arr(doc.artboards[a].artboardRect)+'}'); } write('],"objects":[\n');
        for(var l=0;l<doc.layers.length;l++) layerWalk(doc.layers[l],'L'+l,0,'document');
        write('\n],"errors":'+errors+',"truncated":'+truncated+'}'); f.close(); log('COMPLETE records='+count+' errors='+errors+' truncated='+truncated);
        doc.close(SaveOptions.DONOTSAVECHANGES);
    } catch(e) { try { if(f) f.close(); log('FATAL '+e.toString()+' line='+e.line+' file='+e.fileName+' stack='+$.stack); } catch(ignored) {} alert('BS01 B01 error: '+e.toString()+' line '+e.line); }
})();
