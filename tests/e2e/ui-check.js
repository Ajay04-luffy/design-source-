async page => {
  const out = {};
  await page.setViewportSize({ width: 1500, height: 950 });
  await page.goto('http://127.0.0.1:8080/');
  await page.waitForFunction(() => document.querySelector('#name') || /to review/.test(document.body.innerText));
  if (await page.locator('#name').count()) {
    await page.fill('#name', 'test-e2e'); await page.fill('#pw', process.env.E2E_PASSWORD);
    await page.getByRole('button', { name: 'Log in' }).click();
  }
  await page.waitForFunction(() => /[1-9][0-9]* to review/.test(document.body.innerText)); await page.waitForSelector('article');
  out.totals = await page.locator('[aria-label="Check totals"]').innerText();
  out.ko03 = await page.locator('article', { hasText: 'Likely FAIL of CM5-09' }).count();
  out.verify = await page.locator('article', { hasText: 'VERIFY:' }).count();
  out.ruleGroup = await page.locator('summary', { hasText: 'Rule findings' }).count();
  await page.getByRole('button', { name: 'Reports', exact: true }).click();
  await page.waitForSelector('a:has-text("Verification run")');
  const href = await page.locator('a', { hasText: 'Verification run' }).first().getAttribute('href');
  const res = await page.request.get('http://127.0.0.1:8080' + href);
  out.reportPdf = (res.headers()['content-type'] || '') + ' ' + (await res.body()).subarray(0, 4).toString();
  await page.goto('http://127.0.0.1:8080/view?refs=J57&nets=CM5_3V3');
  await page.waitForFunction(() => /J57 on cm5\.kicad_sch|J57 not found on the schematic/.test(document.body.innerText), null, { timeout: 90000 });
  out.schStatus = await page.locator('[aria-live="polite"]').first().innerText();
  await page.waitForTimeout(800);
  await page.screenshot({ path: '/tmp/pcbr-ui-sch.png' });
  await page.getByRole('button', { name: 'PCB', exact: true }).click();
  await page.waitForFunction(() => /selected; rings mark|not found on the board/.test(document.body.innerText), null, { timeout: 150000 });
  await page.waitForTimeout(1500);
  out.pcbStatus = await page.locator('[aria-live="polite"]').first().innerText();
  await page.screenshot({ path: '/tmp/pcbr-ui-pcb.png' });
  await page.goto('http://127.0.0.1:8080/view?finding=KO-16');
  await page.waitForFunction(() => /rings mark 16 locations/.test(document.body.innerText), null, { timeout: 150000 });
  out.ko16 = await page.locator('[aria-live="polite"]').first().innerText();
  await page.waitForTimeout(1500);
  await page.screenshot({ path: '/tmp/pcbr-ui-ko16.png' });
  await page.goto('http://127.0.0.1:8080/targets');
  await page.waitForSelector('text=Design targets');
  out.targetsPending = await page.locator('li', { hasText: 'pending approval' }).count();
  const sims = await (await page.request.get('http://127.0.0.1:8080/api/sims')).json();
  const withScenario = sims.find((s) => s.scenario && s.status === 'done');
  if (withScenario) {
    await page.goto(`http://127.0.0.1:8080/sim/${withScenario.scenario}`);
    await page.waitForSelector('.main-svg', { timeout: 60000 });
    out.simPlot = await page.locator('.main-svg').count();
    out.simModels = await page.locator('h2', { hasText: 'Models used' }).count();
    await page.screenshot({ path: '/tmp/pcbr-ui-sim.png' });
  }
  await page.goto('http://127.0.0.1:8080/sims?check=PWR-16');
  await page.waitForSelector('text=PWR-16 brake');
  out.simRows = await page.locator('tbody tr').count();
  await page.getByRole('button', { name: 'New simulation' }).click();
  await page.getByRole('button', { name: /Brake clamp trip/ }).click();
  await page.waitForURL(/\/sim\/\d+$/, { timeout: 120000 });
  await page.waitForSelector('text=A draft: edit it');
  out.simDraft = 1;
  await page.getByRole('button', { name: 'Confirm and run' }).first().click();
  await page.waitForSelector('text=Confirmed and queued');
  out.simQueued = 1;
  await page.goto('http://127.0.0.1:8080/?layout=1');
  await page.locator('article', { hasText: 'VMOT_P' }).first().waitFor();
  out.layoutKO16 = await page.locator('article', { hasText: 'KO-16' }).count();
  out.layoutKO03 = await page.locator('article', { hasText: 'KO-03' }).count();
  out.layoutDrc = await page.locator('article', { hasText: 'DRC:' }).count();
  await page.goto('http://127.0.0.1:8080/');
  await page.waitForSelector('#search');
  await page.fill('#search', 'U10');
  await page.waitForSelector('text=TPS62933');
  out.search = await page.getByRole('button', { name: /U10/ }).first().innerText();
  return JSON.stringify(out);
}
