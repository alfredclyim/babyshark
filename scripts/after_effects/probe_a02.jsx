#target aftereffects
(function(){var f=new File('/Users/alfred/projects/babyshark/output/BS01-A02/probe.txt'); var opened=f.open('w'); var result=opened?f.writeln('AE '+app.version+' '+new Date().toString()):false; var err=f.error; if(opened)f.close(); alert('open='+opened+' write='+result+' error='+err+' version='+app.version);})();
