#target illustrator
(function () {
    var root = new File($.fileName).parent.parent.parent;
    var out = new Folder(root.fsName + '/output'); if (!out.exists) out.create();
    var names = ['sharks5 graphics_mouths.ai', 'sharks5 graphics_mouths_2.ai'];
    function esc(s) { return String(s).replace(/\\/g,'\\\\').replace(/"/g,'\\"').replace(/[\r\n]/g,' '); }
    function item(x, depth) {
        var b; try { b = x.visibleBounds; } catch(e) { b = []; }
        var s = '{"type":"'+esc(x.typename)+'","name":"'+esc(x.name)+'","bounds":['+b+']';
        if (x.typename === 'GroupItem') { s += ',"clipped":'+x.clipped+',"children":['; for(var i=0;i<x.pageItems.length;i++){if(i)s+=','; s+=item(x.pageItems[i],depth+1);} s+=']'; }
        return s+'}';
    }
    for(var n=0;n<names.length;n++) {
        var doc=app.open(new File(root.fsName+'/assets/source/'+names[n]));
        var f=new File(out.fsName+'/inventory_'+n+'.json'); f.open('w');
        var s='{"document":"'+esc(doc.name)+'","artboards":[';
        for(var a=0;a<doc.artboards.length;a++){if(a)s+=','; s+='{"name":"'+esc(doc.artboards[a].name)+'","rect":['+doc.artboards[a].artboardRect+']}';} s+='],"layers":[';
        for(var l=0;l<doc.layers.length;l++){if(l)s+=','; var layer=doc.layers[l]; s+='{"name":"'+esc(layer.name)+'","items":['; for(var j=0;j<layer.pageItems.length;j++){if(j)s+=','; s+=item(layer.pageItems[j],0);} s+=']}';} s+=']}'; f.write(s); f.close();
        var opt=new ExportOptionsPNG24(); opt.artBoardClipping=true; opt.transparency=true; opt.horizontalScale=50; opt.verticalScale=50;
        doc.exportFile(new File(out.fsName+'/sheet_'+n+'.png'), ExportType.PNG24, opt);
        doc.close(SaveOptions.DONOTSAVECHANGES);
    }
})();
