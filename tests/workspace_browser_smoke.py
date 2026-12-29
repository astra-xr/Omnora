"""Offline integration exercise for our own packaged programs. Use only throwaway samples."""
import io, sys, os, tempfile, subprocess, zipfile, json, time, urllib.request, urllib.error, threading, queue, traceback
from pathlib import Path
from playwright.sync_api import sync_playwright
from PIL import Image

def until(p, expr):
    for _ in range(120):
        if p.evaluate('() => ('+expr+')'): return
        p.wait_for_timeout(100)
    raise TimeoutError()
def check(s):
    print('PASS',s,flush=True)

def blob(name, text):
    return dict(name=name, mimeType='text/plain',buffer=text.encode())
def png(color):
    b=io.BytesIO()
    Image.new('RGB',(320,180),color).save(b,format='PNG')
    return dict(name=color+'.png',mimeType='image/png',buffer=b.getvalue())
def download(p,selector):
    with p.expect_download(timeout=30000) as info:
        p.click(selector)
    return info.value.path().read_bytes()
def archive(data):
    z=zipfile.ZipFile(io.BytesIO(data))
    assert not z.testzip()
    return z
def drag(p,selector):
    item=p.locator(selector)
    item.scroll_into_view_if_needed()
    b=item.bounding_box()
    def go(m):p.mouse.move(b['x']+m*b['width'], b['y']+m*b['height'],steps=10)
    go(.25)
    p.mouse.down()
    go(.70)
    p.mouse.up()
def Feidu(p):
    sample=blob('目录样本.txt','local-transfer-123')
    p.set_input_files('#file',sample)
    until(p,'document.querySelector("#items").textContent.includes("目录样本.txt")')
    p.check('#skipSame')
    p.set_input_files('#file',blob('相同.txt','local-transfer-123'))
    until(p,'document.querySelector("#skipSummary").textContent.includes("已跳过 1")')
    check('Feidu byte-identical content dedup')
    p.set_input_files('#localCheck',sample)
    until(p,'document.querySelector("#checkSummary").textContent.includes("一致 1")')
    check('Feidu SHA-256 comparison')
    p.evaluate("""() => {
        const f=new File(['subdirectory bytes'],'sample.txt');
        Object.defineProperty(f, 'webkitRelativePath', {value:'中文 目录/子目录/sample.txt'});
        enqueue([f]);
    }""")
    until(p, 'document.querySelector("#items").textContent.includes("sample.txt")')
    z=archive(download(p,'#bundle'))
    assert z.read('中文 目录/子目录/sample.txt')==b'subdirectory bytes'
    assert z.read('目录样本.txt')==sample['buffer'] and 'Feidu-report.txt' in z.namelist()
    check('Feidu nested folders, download & ZIP report')

def Zhaixing(p):
    p.evaluate('document.querySelector("#example").click()')
    p.set_input_files('#local',[dict(name=f'test{i}.html',mimeType='text/html',buffer=f'<title>离线{i}</title><article><h2>共享样本{i}</h2><a href="https://example.org/doc{i}">文档</a><time datetime="2025-01-0{i}"></time><p>测试正文</p></article>'.encode()) for i in (1,2)])
    until(p,"tasks.length===2 && tasks.every(t=>t.doc) && !busy")
    assert p.evaluate('tasks[1].doc.Rows[0][0]')=='共享样本2'
    check('Zhaixing HTML text and CSS field extraction')
    data=download(p,'#allRows').decode('utf-8-sig')
    assert '共享样本1' in data and '共享样本2' in data
    z=archive(download(p,'#xlsx'))
    assert 'xl/worksheets/sheet3.xml' in z.namelist()
    check('Zhaixing CSV and three-sheet Excel')
    project=download(p,'#saveProject')
    p.click('#findOpen')
    p.fill('#findText','共享样本')
    until(p,'document.querySelector("#findResults").textContent.includes("共享样本2")')
    p.click('#findClose')
    check('Zhaixing cross-page search')
    p.click('#cleanOpen')
    until(p,'document.querySelector("#cleanTable").textContent.includes("共享样本1")')
    layout=download(p,'#layoutSave')
    p.set_input_files('#layoutLoad',dict(name='整理.json',mimeType='application/json',buffer=layout))
    assert '共享样本2' in download(p,'#cleanCSV').decode('utf8')
    p.click('#cleanClose')
    check('Zhaixing layout roundtrip and clean CSV')
    p.click('#clear')
    until(p,'tasks.length===0')
    p.set_input_files('#openProject',dict(name='工作.zx.json',mimeType='application/json',buffer=project))
    until(p,"tasks.length===2 && tasks.every(t=>t.doc)")
    assert p.evaluate("tasks[1].doc.Rows[0][0]")=='共享样本2'
    check('Zhaixing restored saved project')
    assert len(archive(download(p,'#archive')).namelist())>=2
    check('Zhaixing offline ZIP')

def Lueying(p):
    # A generated canvas is the only source. Never request the user's real display or microphone.
    p.evaluate("""() => {
      navigator.mediaDevices.getDisplayMedia = async () => {
        const s=document.createElement('canvas'); s.width=320; s.height=180;
        const ctx=s.getContext('2d');
        const stream=s.captureStream(25);
        const timer=setInterval(()=>{ if (!stream.active) {clearInterval(timer);return}
          ctx.fillStyle='#1166aa';ctx.fillRect(0,0,320,180);
          ctx.fillStyle='white';ctx.fillRect((Date.now()/10)%300,1,15,12);
        },40);
        return stream;
      };
    }""")
    p.click('#shot')
    until(p,'document.querySelector("#canvas").width===320 && !document.querySelector("#board").hidden')
    p.locator('#tools button',has_text='矩形').click()
    drag(p,'#canvas')
    data=download(p,'#export')
    result=Image.open(io.BytesIO(data)).convert('RGB')
    assert result.size==(320,180) and any(r>150 and b<140 for r,g,b in result.get_flattened_data())
    check('Lueying generated display capture, rectangle annotation, PNG')
    p.set_input_files('#stack',[png('red'),png('blue')])
    p.click('#stitchApply')
    until(p,'document.querySelector("#canvas").height===360')
    img=Image.open(io.BytesIO(download(p,'#export'))).convert('RGB')
    assert img.getpixel((5,5))==(255,0,0) and img.getpixel((5,300))==(0,0,255)
    check('Lueying long image order and pixels')
    p.click('#batchOpen')
    p.set_input_files('#batchInput',[png('red'),png('blue')])
    p.click('#maskEdit')
    until(p,"!document.querySelector('#maskCanvas').hidden && document.querySelector('#maskCanvas').width>1")
    drag(p,'#maskCanvas')
    p.click('#maskApply')
    assert p.is_checked('#maskAnon')
    z=archive(download(p,'#batchGo'))
    imgs=[Image.open(io.BytesIO(z.read(n))).convert('RGB') for n in z.namelist() if n.endswith(('.png','.jpg','.webp'))]
    assert len(imgs)==2 and all(im.getpixel((160,90))==(0,0,0) for im in imgs)
    check('Lueying two masked output images checked by pixel')
    p.click('#batchClose')
    p.click('#record')
    p.uncheck('#system')
    p.uncheck('#mic')
    p.click('#begin')
    p.wait_for_timeout(2300)
    p.click('#finish')
    movie=download(p,'#download')
    assert movie.startswith(b'\x1aE\xdf\xa3') and len(movie)>1000
    check('Lueying recorded generated display to WebM')
    p.set_input_files('#localVideo',dict(name='screen.webm',mimeType='video/webm',buffer=movie))
    until(p,"document.querySelector('#video').readyState>=2")
    p.select_option('#gifLength','1')
    gif=Image.open(io.BytesIO(download(p,'#gif')))
    assert gif.n_frames>1
    check('Lueying animated GIF export')
    p.click('#clipPanel summary')
    p.fill('#clipStart','0');p.fill('#clipEnd','1')
    p.check('#clipSilent')
    assert download(p,'#clipSave').startswith(b'\x1aE\xdf\xa3')
    check('Lueying WebM excerpt')
    p.click('#framesPanel summary')
    p.fill('#frameStart','0');p.fill('#frameEnd','1');p.fill('#frameValue','3')
    z=archive(download(p,'#framesSave'))
    assert len(z.namelist())>=5
    check('Lueying batch frames, time list and contact sheet')

def exercise(browser,name,exe,work):
    env={**os.environ,'LOCAL_TEST':'1','OMNORA_THEME':'dark','USERPROFILE':work,'TEMP':work,'TMP':work}
    env.pop('OMNORA_UI_PROBE',None)
    ctx=browser.new_context(accept_downloads=True,viewport={'width':1250,'height':880},device_scale_factor=1.5)
    p=ctx.new_page()
    p.set_default_timeout(15000)
    p.on('dialog',lambda d:d.accept())
    errors=[]
    p.on('pageerror',lambda _:errors.append(1))
    proc=subprocess.Popen([exe],cwd=work,env=env,stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL)
    urlbox=queue.Queue()
    threading.Thread(target=lambda:urlbox.put(proc.stdout.readline().decode().strip()),daemon=True).start()
    stage='start'
    base=key=''
    try:
        url=urlbox.get(timeout=20)
        assert url.startswith('http://127.0.0.1:')
        base,key=url.split('/#')
        ctx.route('**/*',lambda r:r.continue_() if r.request.url.startswith(base+'/') else r.abort())
        try:urllib.request.build_opener(urllib.request.ProxyHandler({})).open(urllib.request.Request(base+'/api/ping',data=b''),timeout=5)
        except urllib.error.HTTPError as err:assert err.code==403
        else:raise AssertionError('session')
        assert subprocess.run([exe],env=env,cwd=work,timeout=8,capture_output=True).returncode==10
        stage='load'
        p.goto(url)
        assert p.evaluate("getComputedStyle(document.documentElement).colorScheme")=='dark'
        check(name+' session protection, duplicate protection and dark CSS at 150%')
        stage='business'
        globals()[name](p)
        assert not errors
        return True
    except Exception as ex:
        print('FAILED',name,stage,type(ex).__name__,[x.lineno for x in traceback.extract_tb(ex.__traceback__) if x.filename==__file__], 'js_errors',len(errors),flush=True)
        return False
    finally:
        if key:
            try:
                req=urllib.request.Request(base+'/api/exit',data=b'',headers={'X-Session':key})
                urllib.request.build_opener(urllib.request.ProxyHandler({})).open(req,timeout=5).close()
            except Exception:pass
        p.goto("about:blank")
        p.wait_for_timeout(500)
        p.close()
        ctx.close()
        try:proc.wait(timeout=12)
        except subprocess.TimeoutExpired:
            proc.terminate()
            proc.wait(timeout=5)
        proc.stdout.close()
        assert proc.returncode==0

if __name__=='__main__':
    modules=Path(sys.argv[1]).resolve()
    ok=True
    with tempfile.TemporaryDirectory(prefix="万象 测试 ") as temp, sync_playwright() as runner:
        browser=runner.chromium.launch(channel='chrome',headless=True)
        for name in sys.argv[2:] or ['Feidu','Zhaixing','Lueying']:
            ok=exercise(browser,name,modules/(name+'.exe'),temp) and ok
        browser.close()
    raise SystemExit(0 if ok else 1)
