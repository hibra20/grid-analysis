// Run on /network?perf=1 with playwright-cli run-code --filename.
async (page) => {
  const errors = [];
  const consoleErrors = [];
  const onConsole = message => {if(message.type()==='error') consoleErrors.push(message.text());};
  const onError = error => errors.push(error.message);
  page.on('pageerror', onError);
  page.on('console',onConsole);
  const cdp=await page.context().newCDPSession(page);
  await cdp.send('Performance.enable');
  const metrics=async()=>Object.fromEntries((await cdp.send('Performance.getMetrics')).metrics
    .filter(m=>['JSHeapUsedSize','JSHeapTotalSize','Nodes','LayoutDuration','RecalcStyleDuration','ScriptDuration','TaskDuration'].includes(m.name))
    .map(m=>[m.name,m.value]));
  const browserBefore=await metrics();
  const timings = () => page.locator('.ab-map__performance').innerText();
  const settle = async () => {
    await page.locator('.ab-map__pending').waitFor({state:'hidden'});
    await page.evaluate(() => new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve))));
  };
  const before = await page.evaluate(() => performance.getEntriesByType('resource').length);
  const samples = [];
  const frames = await page.evaluateHandle(() => {
    const state = {intervals:[],last:0,id:0};
    const sample = now => {if(state.last) state.intervals.push(now-state.last); state.last=now; state.id=requestAnimationFrame(sample);};
    state.id=requestAnimationFrame(sample); return state;
  });
  for (let i=0;i<8;i++) {
    const start = Date.now();
    await page.getByRole('button',{name:'Eine Stunde weiter',exact:true}).click();
    await settle();
    samples.push({action:'next_hour',ms:Date.now()-start,timing:await timings()});
  }
  const filteredBefore = await page.evaluate(() => performance.getEntriesByType('resource').filter(e=>e.name.includes('/block?')).length);
  await page.getByRole('group',{name:'Betriebsmittelart',exact:true}).getByRole('button',{name:'Leitungen',exact:true}).click();
  await settle();
  const filteredAfter = await page.evaluate(() => performance.getEntriesByType('resource').filter(e=>e.name.includes('/block?')).length);
  const filterReusedValues = filteredBefore === filteredAfter;
  const input = page.getByRole('textbox',{name:'Zu UTC-Zeitpunkt springen',exact:true});
  for (const date of ['2025-02-15T03:00','2025-05-10T15:00','2025-08-11T11:00','2025-11-01T09:00']) await input.fill(date);
  await settle();
  const scenario = await page.getByRole('combobox',{name:'Szenario',exact:true}).inputValue();
  const selectedTime = await input.inputValue();
  const resources = await page.evaluate(start => performance.getEntriesByType('resource').slice(start)
    .filter(e=>e.name.includes('/api/')).map(e=>({url:e.name,ms:e.duration,wireBytes:e.encodedBodySize,
      decodedBytes:e.decodedBodySize,server:e.serverTiming.map(t=>({name:t.name,ms:t.duration}))})),before);
  const frameIntervals = await frames.evaluate(state=>{cancelAnimationFrame(state.id);return state.intervals;});
  await frames.dispose();
  page.off('pageerror',onError);
  page.off('console',onConsole);
  const browserAfter=await metrics(); await cdp.detach();
  const rendered = await page.locator('.ab-map__frame').getAttribute('data-rendered-time');
  const expected = Date.parse(selectedTime+'Z')/1000;
  if (rendered !== String(expected)) throw new Error('A stale time was rendered after rapid jumps');
  return {mode:'production SVG; UI action through two animation frames; rAF intervals during interactions approximate rendering cadence, not GPU completion',
    samples,filterReusedValues,selectedTime,scenario,resources,frameIntervals,errors,consoleErrors,browser:{before:browserBefore,after:browserAfter},
    finalTiming:await timings(),alerts:await page.getByRole('alert').allTextContents()};
}
