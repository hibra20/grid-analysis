// Run in an isolated local browser/database with playwright-cli run-code --filename.
async (page) => {
  const errors=[], requests=[];
  page.on('pageerror', error=>errors.push(error.message));
  page.on('response', response=>{
    if(response.url().includes('/across-scenarios/cells')&&response.url().includes('full=true'))
      requests.push({status:response.status(),offset:Number(new URL(response.url()).searchParams.get('offset'))});
  });
  const base=new URL(page.url()).origin;
  await page.setViewportSize({width:1440,height:1000});
  await page.emulateMedia({reducedMotion:'no-preference'});
  await page.goto(base+'/intelligence');
  await page.evaluate(()=>{
    for(const key of Object.keys(sessionStorage))if(key.startsWith('gridlens-intelligence:'))sessionStorage.removeItem(key);
    localStorage.setItem('gridlens-rail-expanded','0');
    localStorage.setItem('grid-monitor-theme-mode','dark');
  });
  await page.reload();
  await page.locator('.lp-matrix').waitFor();
  await page.locator('.lp-matrix-progress').waitFor({state:'hidden'});
  const before=Number(await page.locator('.lp-matrix').getAttribute('aria-rowcount'))-1;
  const start=await page.evaluate(()=>performance.now());
  const firstPage=page.waitForResponse(r=>r.url().includes('full=true'));
  await page.getByRole('checkbox',{name:'Gesamter Bestand',exact:true}).check();
  await firstPage;
  await page.locator('.lp-matrix-progress').waitFor({state:'hidden',timeout:120000});
  const fullLoadMs=await page.evaluate(()=>performance.now())-start;
  const full=Number(await page.locator('.lp-matrix').getAttribute('aria-rowcount'))-1;
  const mounted=await page.locator('.lp-matrix tr[data-row]').count();
  const cellCount=await page.locator('.lp-matrix-cell').count();
  const first=await page.locator('.lp-matrix tr[data-row]').first().getAttribute('data-row');
  await page.locator('.lp-matrix-scroll').evaluate(node=>{node.scrollTop=node.scrollHeight;});
  await page.waitForFunction(first=>document.querySelector('.lp-matrix tr[data-row]')?.getAttribute('data-row')!==first,first);
  const last=await page.locator('.lp-matrix tr[data-row]').last().innerText();
  await page.screenshot({path:'output/playwright/liquid-matrix-stress.png'});
  const frames=await page.evaluate(async()=>{
    const samples=[];let previous=performance.now();
    for(let i=0;i<120;i++)await new Promise(resolve=>requestAnimationFrame(stamp=>{samples.push(stamp-previous);previous=stamp;resolve();}));
    return samples;
  });
  const memory=await page.evaluate(()=>performance.memory?{used:performance.memory.usedJSHeapSize,total:performance.memory.totalJSHeapSize}:null);
  if(full<before||mounted>100||errors.length||requests.some(r=>r.status>=400))throw new Error(JSON.stringify({before,full,mounted,errors,requests}));
  return {dataset:'existing local stress fixture; synthetic',before,full,mountedRows:mounted,mountedCells:cellCount,fullLoadMs,pageRequests:requests.length,lastVisibleRow:last,animationFrameIntervalsMs:frames,jsHeap:memory,errors};
}
