/* Queue an isolated review render in a temporary copy of the reopened project. */
(function () {
    var dir = new File($.fileName).parent;
    var p = app.project;
    var saved = new File(dir.parent.fsName + '/BabyShark_VT08_AE01.aep');
    var handoff = typeof VT08_HANDOFF_ONLY !== 'undefined' && VT08_HANDOFF_ONLY;
    var scratch = new File(handoff ? '/tmp/VT08_AE01_handoff_QA.aep' : '/tmp/VT08_AE01_mouth_muted_QA.aep');
    if (!p || !p.file || p.file.fsName !== saved.fsName || scratch.exists) throw new Error('Invalid QA render setup');
    var sharks, singing;
    for (var i = 1; i <= p.numItems; i++) {
        var item = p.item(i);
        if (item instanceof CompItem && item.name === 'SHARKS_01_02_ALPHA | NO BACKGROUND') sharks = item;
        if (item instanceof CompItem && item.name === '04 | PV07_mouthless') singing = item;
    }
    if (!sharks || !singing || singing.numLayers !== 6) throw new Error('Missing QA comps');
    var queue = p.renderQueue;
    while (queue.numItems) queue.item(queue.numItems).remove();
    if (handoff) {
        if (sharks.layer(2).name.indexOf('01 Yellow | ') !== 0) throw new Error('Expected Yellow layer');
        sharks.layer(2).enabled = false;
    } else {
        for (var j = 1; j <= 5; j++) {
            if (singing.layer(j).name.indexOf('MOUTH | ') !== 0) throw new Error('Unexpected layer');
            singing.layer(j).enabled = false;
        }
        if (!singing.layer(6).enabled) throw new Error('Body not enabled');
    }
    var job = queue.items.add(sharks);
    job.applyTemplate('Best Settings');
    job.timeSpanStart = (handoff ? 372 : 574) / 24;
    job.timeSpanDuration = (handoff ? 73 : 1) / 24;
    var module = job.outputModule(1);
    module.applyTemplate('High Quality with Alpha');
    module.file = new File(handoff ? dir.fsName + '/VT08_AE01_mommy_only_handoff.mov' : dir.fsName + '/VT08_AE01_mouth_muted_frame_574.mov');
    p.save(scratch);
}());
