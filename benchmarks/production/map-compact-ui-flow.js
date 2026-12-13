// Run with playwright-cli run-code --filename against an isolated example database.
async (page) => {
  const base=new URL(page.url()).origin, checks=[], geometry=[], errors=[], consoleErrors=[];
  page.on('pageerror', e=>errors.push(e.message));
  page.on('console', m=>{if(m.type()==='error')consoleErrors.push(m.text());});
  const check=(name,value)=>{checks.push({name,passed:!!value});if(!value)throw new Error(name);};
  await page.goto(base+'/network');
  await page.evaluate(()=>sessionStorage.removeItem('gridlensPageView:/network'));
  await page.reload();
  {const collapse=page.getByRole('button',{name:'Alles einklappen',exact:true});if(await collapse.count())await collapse.click();}
  await page.getByRole('button',{name:'Alles ausklappen',exact:true}).click();
  await page.locator('.ab-map__frame svg').first().waitFor();
  for(const [width,height] of [[1920,1080],[1280,900],[768,700],[390,844]]) {
    await page.setViewportSize({width,height});
    const measurements=await page.evaluate(()=>{
      const box=selector=>{const r=document.querySelector(selector).getBoundingClientRect();return {top:r.top,bottom:r.bottom,height:r.height};};
      return {viewport:innerWidth,toolbar:box('.ab-map__controls'),map:box('.ab-map__frame'),main:box('.nw-main'),dock:box('.lp-time-dock')};
    });
    geometry.push(measurements);
    check(`no second timestamp above map at ${width}px`, !/UTC|\d{2}:\d{2}/.test(await page.locator('.ab-map__controls').innerText()));
    check(`time navigation available at ${width}px`, await page.getByRole('region',{name:'Zeitnavigation',exact:true}).isVisible());
    check(`no page overflow at ${width}px`, await page.evaluate(()=>document.documentElement.scrollWidth <= innerWidth));
    if(width===1920) {
      check('desktop controls occupy one row', measurements.toolbar.height <= 44);
      check('desktop map starts within first 210 pixels', measurements.map.top <= 210);
      check('desktop canvas fits above time dock', measurements.map.bottom <= measurements.main.bottom+1);
    }
    const filters=page.locator('.nw-map-filter-popover');
    const top=await page.locator('.ab-map__frame').evaluate(el=>el.getBoundingClientRect().top);
    await filters.locator('summary').click();
    check(`map filter opens above canvas at ${width}px`, await page.locator('.nw-map-filter-content').isVisible());
    const after=await page.locator('.ab-map__frame').evaluate(el=>el.getBoundingClientRect().top);
    check(`filter does not push drawing at ${width}px`, Math.abs(top-after)<2);
    await page.getByRole('button',{name:'Kartenfilter schließen',exact:true}).focus();
    await page.keyboard.press('Escape');
    check(`Escape closes filter at ${width}px`, !(await filters.evaluate(el=>el.open)));
    check(`filter focus restored at ${width}px`, await filters.locator('summary').evaluate(el=>el===document.activeElement));
    if(width<=760) {
      await page.getByRole('button',{name:'Kartenansicht und Zoom',exact:true}).click();
      const options=page.getByRole('dialog',{name:'Kartenansicht und Zoom',exact:true});
      check(`mobile map options accessible at ${width}px`, await options.getByRole('combobox',{name:'Netzkarte auswählen',exact:true}).isVisible());
      const drawing=page.locator('.ab-map__canvas svg').first();
      const before=await drawing.getAttribute('viewBox');
      await options.getByRole('button',{name:'Zoom in',exact:true}).click();
      await page.waitForFunction(old=>document.querySelector('.ab-map__canvas svg')?.getAttribute('viewBox')!==old,before);
      check(`mobile zoom changes drawing at ${width}px`, (await drawing.getAttribute('viewBox'))!==before);
      await options.getByRole('button',{name:'Gesamtnetz',exact:true}).click();
      await options.getByRole('button',{name:'Information schließen',exact:true}).click();
      check(`compact mobile header at ${width}px`, await page.locator('.nw-header').evaluate(el=>el.clientHeight<125));
      check(`compact mobile time dock at ${width}px`, await page.locator('.lp-time-dock').evaluate(el=>el.clientHeight<155));
    }
    await page.screenshot({path:`output/playwright/map-compact-${width}.png`});
  }
  await page.setViewportSize({width:1920,height:1080});
  await page.getByRole('button',{name:'Netzkarte einklappen',exact:true}).click();
  check('closed map keeps a reachable toggle', await page.getByRole('button',{name:'Netzkarte ausklappen',exact:true}).isVisible());
  await page.keyboard.press('Enter');
  await page.locator('.ab-map__frame svg').first().waitFor();
  check('keyboard restores map', await page.getByRole('button',{name:'Netzkarte einklappen',exact:true}).isVisible());
  const time=await page.locator('.lp-time-dock__stamp strong').innerText();
  await page.getByRole('button',{name:'Nächster Simulationszeitpunkt',exact:true}).click();
  await page.waitForFunction(old=>document.querySelector('.lp-time-dock__stamp strong').textContent!==old,time);
  check('bottom dock remains the active time control', (await page.locator('.lp-time-dock__stamp strong').innerText())!==time);
  await page.getByRole('button',{name:'Betriebsmittel auswählen',exact:true}).click();
  await page.getByRole('listbox').getByRole('option').first().click();
  await page.getByRole('button',{name:'Zeitreihe öffnen',exact:true}).click();
  await page.locator('.nw-plot-window canvas').first().waitFor();
  check('plot access retained in compact toolbar', await page.locator('.nw-plot-window:visible').count()>0);
  await page.locator('.nw-map-filter-popover summary').click();
  check('filter menu is above plot windows', await page.locator('.nw-map-filter-content').evaluate(el=>{
    const r=el.getBoundingClientRect();return el.contains(document.elementFromPoint(r.x+r.width/2,r.y+r.height/2));
  }));
  await page.getByRole('button',{name:'Kartenfilter schließen',exact:true}).click();
  for(const [width,height] of [[1920,1080],[900,600],[390,844]]) {
    await page.setViewportSize({width,height});
    await page.getByRole('button',{name:'Karten-Vollmodus',exact:true}).click();
    await page.waitForFunction(()=>{
      const a=document.querySelector('.nw-context').getBoundingClientRect(), b=document.querySelector('.ab-map__controls').getBoundingClientRect();return b.top>=a.bottom+3;
    });
    check(`full-mode controls below wrapped context at ${width}px`, await page.locator('.ab-map__controls').isVisible());
    check(`full-mode drawing visible at ${width}px`, await page.locator('.ab-map__frame').isVisible());
    await page.locator('.nw-map-filter-popover summary').click();
    await page.getByRole('button',{name:'Kartenfilter schließen',exact:true}).click();
    check(`filter close preserves full mode at ${width}px`, await page.locator('.nw-page--map-only').count()===1);
    await page.screenshot({path:`output/playwright/map-compact-full-${width}.png`});
    await page.getByRole('button',{name:'Vollmodus verlassen',exact:true}).last().click();
  }
  check('no page errors', errors.length===0);
  check('no console errors', consoleErrors.length===0);
  return {checks,geometry,errors,consoleErrors};
}
