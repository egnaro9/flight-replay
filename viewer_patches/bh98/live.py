
import asyncio, json, sys
from playwright.async_api import async_playwright
async def main():
    async with async_playwright() as p:
        b = await p.chromium.launch(executable_path='/usr/bin/google-chrome',args=['--no-sandbox','--use-gl=swiftshader','--enable-unsafe-swiftshader','--ignore-gpu-blocklist'])
        for name,url,vp in [('proof','https://flightreplay.org/?proof=1&split=1&v=20261220w',(1280,720)),('root','https://flightreplay.org/',(1280,720))]:
            pg = await b.new_page(viewport={'width':vp[0],'height':vp[1]})
            errs=[]; bad=[]
            pg.on('console', lambda m: errs.append(m.text) if m.type=='error' else None)
            pg.on('pageerror', lambda e: errs.append(str(e)))
            pg.on('response', lambda r: bad.append((r.status,r.url)) if r.status>=400 else None)
            await pg.goto(url, wait_until='load')
            await pg.wait_for_timeout(14000)
            await pg.screenshot(path=f'/workspace/flight-replay-w/live_{name}.png')
            title = await pg.title()
            print(name, 'errors', errs[:3], 'bad', [x for x in bad if 'youtube' not in x[1]][:5], title)
            await pg.close()
        await b.close()
asyncio.run(main())
