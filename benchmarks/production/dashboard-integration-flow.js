// Run with playwright-cli run-code --filename against an isolated example database.
// n1-only and mixed-status cases deliberately override only the scenario index response.
async (page) => {
  const base = new URL(page.url()).origin;
  const checks = [], errors = [], consoleErrors = [];
  page.on('pageerror', e => errors.push(e.message));
  page.on('console', m => { if (m.type() === 'error') consoleErrors.push(m.text()); });
  const check = (name, value) => { checks.push({name, passed: !!value}); if (!value) throw new Error(name); };
  const waitMatrix = () => page.locator('.lp-matrix-cell').first().waitFor();
  const rect = selector => page.locator(selector).evaluate(el => {
    const r = el.getBoundingClientRect(); return {x:r.x,y:r.y,width:r.width,height:r.height,right:r.right};
  });
  await page.setViewportSize({width:1920,height:1080});
  await page.goto(base + '/intelligence?view=intelligence');
  await page.evaluate(() => {
    for (const key of Object.keys(sessionStorage)) if (key.startsWith('gridlens-intelligence:')) sessionStorage.removeItem(key);
  });
  await page.reload();
  await waitMatrix();
  check('legacy URL opens the main overview', new URL(page.url()).pathname === '/');
  check('new product name', (await page.getByRole('heading', {level:1}).innerText()) === 'Multi-Source Intelligence Dashboard');
  check('no standalone intelligence navigation', await page.locator('a[href^="/intelligence"]').count() === 0);
  const container = await rect('.lp-matrix-scroll'), table = await rect('.lp-matrix');
  check('matrix fills wide container', Math.abs(container.width - table.width) < 20);
  check('all six scenario columns visible on desktop', await page.locator('.lp-matrix thead th button').count() === 6);
  await page.screenshot({path:'output/playwright/dashboard-integration-desktop.png'});
  const search = page.getByRole('searchbox', {name:'Betriebsmittel filtern'});
  await search.fill('Line 16 - 24');
  await page.waitForFunction(() => document.querySelectorAll('.lp-matrix tbody tr[data-row]').length === 1);
  check('text filter limits equipment rows', await page.locator('.lp-matrix tbody tr[data-row]').count() === 1);
  await search.fill('');
  await page.waitForFunction(() => document.querySelectorAll('.lp-matrix tbody tr[data-row]').length > 1);
  await page.locator('.lp-matrix-settings > summary').click();
  await page.getByRole('combobox', {name:'Matrixgruppierung'}).selectOption('grid');
  check('grouping labels appear', await page.locator('.lp-matrix tbody th em').count() > 0);
  await page.getByRole('combobox', {name:'Matrixsortierung'}).selectOption('name');
  await page.getByRole('combobox', {name:'Referenzszenario der Matrix'}).selectOption({index:1});
  check('reference selection reaches URL', !!new URL(page.url()).searchParams.get('reference'));
  await page.getByRole('combobox', {name:'Referenzszenario der Matrix'}).selectOption('');
  await page.getByRole('combobox', {name:'Matrixgruppierung'}).selectOption('none');
  const initialColumnWidth = await page.locator('.lp-matrix thead th').nth(1).evaluate(el=>el.getBoundingClientRect().width);
  const zoom = page.getByRole('slider', {name:'Matrixzoom'});
  await zoom.focus(); await zoom.press('End');
  await page.waitForFunction(width => document.querySelectorAll('.lp-matrix thead th')[1].getBoundingClientRect().width > width * 1.5, initialColumnWidth);
  check('zoom enlarges fitted scenario columns', true);
  await zoom.press('Home');
  for (let i=0;i<3;i++) await zoom.press('ArrowRight');
  check('keyboard resets zoom to 100 percent', await zoom.inputValue() === '100');

  await page.locator('.lp-matrix-settings > summary').click();
  const download = page.waitForEvent('download');
  await page.locator('.lp-intelligence').getByRole('button', {name:'CSV',exact:true}).click();
  check('CSV export downloads', (await download).suggestedFilename().endsWith('.csv'));
  const first = page.locator('.lp-matrix-cell').first();
  await first.focus();
  await page.keyboard.press('ArrowRight');
  await page.waitForFunction(() => document.activeElement?.getAttribute('data-matrix-c') === '1');
  check('arrow navigation advances one scenario', await page.locator('.lp-matrix-cell:focus-visible').count() === 1);
  await page.getByRole('button', {name:'Matrix im Fokusmodus',exact:true}).click();
  check('focus panel above dashboard header', await page.locator('.lp-intelligence--focus').evaluate(el => {
    const r=el.getBoundingClientRect(); return el.contains(document.elementFromPoint(r.x+r.width/2,r.y+20));
  }));
  await page.screenshot({path:'output/playwright/dashboard-integration-focus.png'});
  await page.keyboard.press('Escape');
  check('Escape closes focus mode', await page.locator('.lp-intelligence--focus').count() === 0);
  await first.click();
  await page.getByRole('button', {name:'Inspector schließen'}).waitFor();
  check('inspector close is above header and clickable', await page.getByRole('button', {name:'Inspector schließen'}).evaluate(el => {
    const r=el.getBoundingClientRect(); return el.contains(document.elementFromPoint(r.x+r.width/2,r.y+r.height/2));
  }));
  await page.getByRole('button', {name:'Inspector schließen'}).click();
  await page.getByRole('button', {name:'Matrixauswahl aufheben'}).click();
  // Use real scope parameters from the example for the old-link migration.
  const index = await (await page.request.get(base+'/api/simulation/across-scenarios/index')).json();
  const scenario = index.scenarios[0].id;
  await page.goto(base+'/intelligence?view=intelligence&scenario='+encodeURIComponent(scenario)+'&reference='+encodeURIComponent(scenario)+'&resolution=raw');
  await waitMatrix();
  const restored = new URL(page.url());
  check('legacy link preserves scenario and reference', restored.searchParams.get('scenario')===scenario && restored.searchParams.get('reference')===scenario);
  for (const width of [1200,768,390]) {
    await page.setViewportSize({width,height:844});
    await page.reload(); await waitMatrix();
    check(`no page overflow at ${width}px`, await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
    check(`matrix owns horizontal scroll at ${width}px`, await page.locator('.lp-matrix-scroll').evaluate(el => el.scrollWidth > el.clientWidth));
    const brand=await rect('.dashboard-topbar__brand'), actions=await rect('.dashboard-topbar__actions');
    check(`header groups do not overlap at ${width}px`, actions.y >= brand.y + brand.height - 1 || actions.x >= brand.right - 1);
    check(`product name visible at ${width}px`, await page.getByRole('heading',{level:1}).isVisible());
    await page.locator('.lp-matrix-scroll').evaluate(el => el.scrollLeft=el.scrollWidth);
    check(`equipment column stays pinned at ${width}px`, await page.locator('.lp-matrix tbody th').first().evaluate(el => {
      const container=el.closest('.lp-matrix-scroll').getBoundingClientRect(); return Math.abs(el.getBoundingClientRect().left-container.left) < 3;
    }));
    await page.screenshot({path:`output/playwright/dashboard-integration-${width}.png`});
    if (width === 390) {
      check('mobile shows a complete value column beside equipment labels', await page.locator('.lp-matrix-scroll').evaluate(el =>
        el.clientWidth - el.querySelector('thead th').getBoundingClientRect().width >= 119));
      await page.locator('.lp-matrix-scroll').scrollIntoViewIfNeeded();
      await page.screenshot({path:'output/playwright/dashboard-integration-mobile-table.png'});
    }
  }
  await page.emulateMedia({reducedMotion:'reduce'});
  await page.getByRole('button',{name:'Matrix im Fokusmodus',exact:true}).click();
  check('mobile reduced-motion focus mode works', await page.locator('.lp-intelligence--focus').isVisible());
  await page.keyboard.press('Escape');
  await page.emulateMedia({reducedMotion:'no-preference'});
  await page.setViewportSize({width:1440,height:1000});
  // Regression: a pure n1 import has no QDS rows, but its scenario-level matrix remains available.
  const indexRoute = '**/api/simulation/across-scenarios/index*';
  await page.route(indexRoute, async route => {
    const response=await route.fetch(), data=await response.json();
    data.scenarios=data.scenarios.map(s=>({...s,qds:false}));
    await route.fulfill({response,json:data});
  });
  await page.goto(base+'/');
  await page.getByRole('combobox',{name:'Analyseebene'}).waitFor();
  await page.getByRole('combobox',{name:'Analyseebene'}).selectOption('n1');
  await waitMatrix();
  check('n1-only fixture keeps scenario matrix', await page.locator('.lp-matrix tbody tr[data-row]').count() === 2);
  await page.screenshot({path:'output/playwright/dashboard-integration-n1-only.png'});
  await page.unroute(indexRoute);
  // Regression: status scopes the matrix as well as the assessment, including an empty filtered view.
  await page.route(indexRoute, async route => {
    const response=await route.fetch(), data=await response.json();
    data.scenarios=data.scenarios.map((s,i)=>({...s,status:i===0?'not_converged':'completed'}));
    await route.fulfill({response,json:data});
  });
  await page.goto(base+'/?status=complete'); await waitMatrix();
  check('complete filter removes problematic scenario from matrix', +(await page.locator('.lp-matrix').getAttribute('aria-colcount')) === index.scenarios.length);
  await page.getByLabel('Calculation status',{exact:true}).selectOption('problems');
  await page.waitForFunction(() => document.querySelector('.lp-matrix')?.getAttribute('aria-colcount') === '2');
  check('problem filter keeps only problematic scenario', await page.locator('.lp-matrix thead th button').count() === 1);
  await page.unroute(indexRoute);
  await page.goto(base+'/?status=problems');
  await page.locator('.lp-matrix-empty').waitFor();
  check('empty status does not remove matrix controls', await page.getByRole('combobox',{name:'Analyseebene'}).isVisible());
  await page.goto(base+'/');
  await page.getByRole('combobox',{name:'Analyseebene'}).selectOption('loading'); await waitMatrix();
  check('no JavaScript exceptions', errors.length === 0);
  check('no browser console errors', consoleErrors.length === 0);
  return {checks,errors,consoleErrors,fixtureNote:'n1-only and mixed-status index responses are simulated; all normal flows use the isolated IEEE39 example backend.'};
}
