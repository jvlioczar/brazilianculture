# Brazilian Culture: grava no HTML o conteúdo que o script monta (listas, cidades, linha do tempo, rodapé...).
# Assim o Google e outros robôs leem o texto de cada página sem precisar rodar JavaScript.
# Cada bloco gravado leva data-pre; o script.js esvazia esses blocos antes de montar a página de novo,
# então quem visita vê exatamente o mesmo de sempre (nada aparece duplicado).
# Rode depois de qualquer mudança em data.js, pt/data.js ou script.js:  python tools/prerender.py
# Só algumas páginas:  python tools/prerender.py pt/natureza.html quiz.html
import re, os, sys, glob, time, html as H, subprocess, threading, functools, http.server, socketserver

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CHROME = r'C:\Program Files\Google\Chrome\Application\chrome.exe'
# blocos que guardam texto de verdade (os botões de filtro, mapas, quiz e desenhos ficam de fora)
TARGETS = [r'data-list="[^"]+"', r'id="staples"', r'id="cityBars"', r'id="profiles"', r'id="igBars"', r'id="facts"',
           r'id="timeline"', r'id="econNums"', r'id="cmpPartidos"', r'id="cmpLideres"', r'id="recs"', r'id="twList"',
           r'id="nextStop"', r'id="foot"', r'id="stamps"', r'id="wayRow"']
VOID = {'area', 'base', 'br', 'col', 'embed', 'hr', 'img', 'input', 'link', 'meta', 'source', 'track', 'wbr'}


def serve():
    class Quiet(http.server.SimpleHTTPRequestHandler):
        def log_message(self, *a): pass
    h = functools.partial(Quiet, directory=ROOT)
    socketserver.ThreadingTCPServer.request_queue_size = 128  # o Chrome abre várias conexões de uma vez
    socketserver.ThreadingTCPServer.daemon_threads = True
    s = socketserver.ThreadingTCPServer(('127.0.0.1', 0), h)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    return s


def inner(dom, start):
    """Conteúdo do elemento que abre em `start` (o DOM do Chrome vem bem formado)."""
    name = re.match(r'<(\w+)', dom[start:]).group(1)
    i = dom.index('>', start) + 1
    body0, depth = i, 1
    for m in re.compile(r'<(/?)(\w+)[^>]*?(/?)>').finditer(dom, i):
        tag = m.group(2).lower()
        if tag != name or tag in VOID or m.group(3):
            continue
        depth += -1 if m.group(1) else 1
        if depth == 0:
            return dom[body0:m.start()]
    raise ValueError('sem fechamento: ' + name)


def clean(s):
    s = re.sub(r'<script\b.*?</script>', '', s, flags=re.S)
    s = re.sub(r' style="[^"]*"', '', s)                       # larguras animadas e afins: o script põe de novo
    s = re.sub(r'class="([^"]*)"', lambda m: 'class="%s"' % ' '.join(c for c in m.group(1).split() if c not in ('rv', 'in')), s)
    s = s.replace(' class=""', '')
    return re.sub(r'\n\s*\n', '\n', s).strip()


def main():
    srv = serve()
    port = srv.server_address[1]
    pages = [p for p in glob.glob(os.path.join(ROOT, '*.html')) + glob.glob(os.path.join(ROOT, 'pt', '*.html'))
             if 'data-stub' not in open(p, encoding='utf-8').read() and not p.endswith('404.html')]
    so = sys.argv[1:]
    for p in sorted(pages):
        rel = os.path.relpath(p, ROOT).replace('\\', '/')
        if so and rel not in so:
            continue
        src = open(p, encoding='utf-8', newline='').read()
        nl = '\r\n' if '\r\n' in src else '\n'
        # tira o que uma rodada anterior gravou, para o script montar a página do zero
        src0 = strip(src)
        open(p, 'w', encoding='utf-8', newline='').write(src0)
        # a página só conta como montada quando o rodapé aparece; se não, tenta de novo
        for tent in range(8):
            try:
                dom = subprocess.run([CHROME, '--headless=new', '--disable-gpu', '--lang=' + ('pt-BR' if rel.startswith('pt/') else 'en'),
                                      '--user-agent=Mozilla/5.0 (prerender bot)',
                                      # só o servidor local: fontes, analytics e barra externa ficam de fora (senão a página espera por eles)
                                      '--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1', '--dump-dom',
                                      f'http://127.0.0.1:{port}/{rel}'], capture_output=True, encoding='utf-8', timeout=90).stdout
            except subprocess.TimeoutExpired:  # às vezes o Chrome trava: tenta de novo
                continue
            if 'id="foot"><div' in dom and all(filled(dom, k) for k in keys(src0)):
                break
            time.sleep(1)
        else:
            open(p, 'w', encoding='utf-8', newline='').write(src)  # devolve a página como estava
            raise SystemExit(f'{rel}: o script não montou a página')
        out, n = src0, 0
        for t in TARGETS:
            for m in re.finditer(r'<(\w+)((?:(?!>).)*?%s[^>]*)></\1>' % t, src0):
                key = re.search(t, m.group(0)).group(0)
                dm = re.search(r'<\w+[^>]*?%s[^>]*>' % re.escape(key), dom)
                if not dm:
                    continue
                body = clean(inner(dom, dm.start()))
                if not body:
                    continue
                out = out.replace(m.group(0), f'<{m.group(1)}{m.group(2)} data-pre>{body}</{m.group(1)}>', 1)
                n += 1
        open(p, 'w', encoding='utf-8', newline='').write(out.replace('\r\n', '\n').replace('\n', nl))
        print(f'{rel}: {n} blocos, {len(out) - len(src0):+,} caracteres')
    srv.shutdown()


def keys(src):
    """Atributos-chave dos blocos vazios da página (os que o script vai preencher)."""
    return [re.search(t, m.group(0)).group(0) for t in TARGETS
            for m in re.finditer(r'<(\w+)((?:(?!>).)*?%s[^>]*)></\1>' % t, src)]


def filled(dom, key):
    m = re.search(r'<\w+[^>]*?%s[^>]*>' % re.escape(key), dom)
    return bool(m and inner(dom, m.start()).strip())


def strip(src):
    """Esvazia os blocos data-pre de uma rodada anterior."""
    while True:
        m = re.search(r'<(\w+)([^>]*?) data-pre>', src)
        if not m:
            return src
        body = inner(src, m.start())
        end = m.end() + len(body)
        src = src[:m.start()] + f'<{m.group(1)}{m.group(2)}>' + src[end:]


if __name__ == '__main__':
    main()
