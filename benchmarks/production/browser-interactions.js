// Run on a loaded production map with playwright-cli run-code --filename.
async (page) => {
  const errors=[];
  const onError=error=>errors.push(error.message);
  page.on('pageerror',onError);
  const blocks=()=>page.evaluate(()=>performance.getEntriesByType('resource').filter(e=>e.name.includes('/block?')).length);
  const before=await blocks();
  await page.getByRole('button',{name:'Detailansicht',exact:true}).click();
  await page.getByRole('button',{name:'Zoom in',exact:true}).click();
  await page.getByRole('button',{name:'Zoom out',exact:true}).click();
  await page.getByRole('combobox',{name:'Heatmap-Kontrast',exact:true}).selectOption('strong');
  const representationReusedValues=(await blocks())===before;
  await page.locator('.ab-map__frame').scrollIntoViewIfNeeded();
  const target=await page.locator('.ab-map__frame').evaluate(frame=>{
    const area=frame.getBoundingClientRect();
    for(let y=Math.max(0,area.top)+10;y<Math.min(innerHeight,area.bottom)-10;y+=7)
      for(let x=Math.max(0,area.left)+10;x<Math.min(innerWidth,area.right)-10;x+=7){
        const node=document.elementFromPoint(x,y)?.closest('[data-index]');
        if(node&&frame.contains(node))return {x,y,index:node.getAttribute('data-index')};
      }
    return null;
  });
  if(!target)throw new Error('No visible equipment target for hover verification');
  await page.mouse.move(target.x,target.y);
  await page.getByRole('region',{name:'Stundenvergleich beim Hover',exact:true}).waitFor({state:'visible'});
  const hover=await page.getByRole('region',{name:'Stundenvergleich beim Hover',exact:true}).innerText();
  await page.mouse.click(target.x,target.y);
  const selector=page.getByRole('combobox',{name:'Szenario',exact:true});
  await selector.selectOption({index:1});
  const expected=await selector.inputValue();
  await page.waitForFunction(scenario=>document.querySelector('.ab-map__frame')?.dataset.renderedScenario===scenario,expected);
  await page.locator('.ab-map__pending').waitFor({state:'hidden'});
  page.off('pageerror',onError);
  return {representationReusedValues,hoverTarget:target.index,hover,scenario:expected,
    renderedScenario:await page.locator('.ab-map__frame').getAttribute('data-rendered-scenario'),
    errors,alerts:await page.getByRole('alert').allTextContents()};
}
