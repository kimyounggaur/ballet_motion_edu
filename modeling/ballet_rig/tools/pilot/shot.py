"""usage: python3 shot.py OUT.png GLB poses views w h [dsf] [target_node]   (env MARK=1: x-ray floor + paint vertices >1 mm below the floor red)"""
import asyncio, pathlib, sys, urllib.parse
from playwright.async_api import async_playwright
out, glb, poses, views, w, h = sys.argv[1:7]; dsf = float(sys.argv[7]) if len(sys.argv) > 7 else 1; tnode = sys.argv[8] if len(sys.argv) > 8 else ''
async def main():
    async with async_playwright() as p:
        b = await p.chromium.launch(args=['--use-angle=swiftshader', '--enable-unsafe-swiftshader', '--allow-file-access-from-files'])
        n, m = len(poses.split(',')), len(views.split(';'))
        pg = await b.new_page(viewport={'width': int(w) * n, 'height': int(h) * m}, device_scale_factor=dsf)
        logs = []; pg.on('pageerror', lambda e: logs.append('PAGEERROR ' + str(e)))
        qs = urllib.parse.urlencode({'glb': glb, 'poses': poses, 'views': views, 'w': w, 'h': h, **({'tnode': tnode} if tnode else {}), **({'mark': 1, 'xfloor': 1} if __import__('os').environ.get('MARK') else {})})
        await pg.goto('file://' + str(pathlib.Path(__import__('os').environ.get('PAGE', 'render.html')).resolve()) + '?' + qs)
        await pg.wait_for_function('window.__done || window.__err', timeout=120000)
        err = await pg.evaluate('window.__err || null')
        if err or logs: print('ERR', err, logs)
        await pg.screenshot(path=out); await b.close()
asyncio.run(main())
