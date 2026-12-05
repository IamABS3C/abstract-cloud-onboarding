await page.goto('file:///private/tmp/claude-501/-Users-mherbert--claude/0f35a728-55c3-471c-b7d6-e71028adc4d9/scratchpad/r4/disc/report.html', { waitUntil: 'load' }); await page.waitForTimeout(2000);
await page.evaluate(() => { const fix = v => v.split('abstract-sentinel-z2jneaoqp2alu').join('abstract-sentinel-example').split('abs-r4-shots-1205').join('abstract-sentinel-example');
  const w = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT); let n; while ((n = w.nextNode())) { const v = fix(n.nodeValue); if (v !== n.nodeValue) n.nodeValue = v; } document.title = fix(document.title); });
await shot('r4/report.png');
