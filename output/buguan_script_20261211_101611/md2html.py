# -*- coding: utf-8 -*-
"""把管束模块讲解发言稿 Markdown 忠实转为符合 docx 转换规范的 HTML"""
import re, html, os

SRC = r"E:/Homework/AALB/ACode/讲代码/管束模块讲解发言稿.md"
OUT = r"E:/Homework/AALB/ACode/DongLanpec/output/buguan_script_20261211_101611/stage2/formatted-管束模块讲解发言稿.html"

def inline(s):
    s = html.escape(s, quote=False)
    s = re.sub(r'`([^`]+)`', r'<code>\1</code>', s)
    s = re.sub(r'\*\*([^*]+)\*\*', r'<strong>\1</strong>', s)
    return s

with open(SRC, encoding='utf-8') as f:
    lines = f.read().split('\n')

body = []
i = 0
quote_buf = []

def flush_quote():
    global quote_buf
    if quote_buf:
        txt = '<br>'.join(inline(x) for x in quote_buf)
        body.append(f'<blockquote>{txt}</blockquote>')
        quote_buf = []

paras_since_heading = 0
last_h2 = False

while i < len(lines):
    ln = lines[i].rstrip()
    stripped = ln.strip()

    if stripped == '':
        flush_quote(); i += 1; continue
    if stripped == '---':
        flush_quote(); i += 1; continue

    if stripped.startswith('>'):
        content = stripped[1:].strip()
        if content:
            quote_buf.append(content)
        i += 1
        continue
    else:
        flush_quote()

    m = re.match(r'^(#{1,3})\s+(.*)$', stripped)
    if m:
        lvl = len(m.group(1))
        txt = inline(m.group(2))
        # h2 后若直接跟 h3（中间无正文），先在 h3 前补一句导语
        if lvl == 3 and last_h2:
            body.append('<p>本组按 IDE TODO 面板顺序，逐条说明对应的功能点与实现位置。</p>')
            last_h2 = False
        body.append(f'<h{lvl}>{txt}</h{lvl}>')
        if lvl == 2:
            last_h2 = True
        else:
            last_h2 = False
        paras_since_heading = 0
        i += 1
        continue

    # 普通正文出现即解除 h2 直连状态
    if last_h2:
        last_h2 = False

    para = [stripped]
    i += 1
    while i < len(lines):
        nxt = lines[i].strip()
        if nxt == '' or nxt == '---' or nxt.startswith('>') or re.match(r'^#{1,3}\s', nxt):
            break
        para.append(nxt)
        i += 1
    body.append(f'<p>{inline("".join(para))}</p>')

h1 = ''
new_body = []
for b in body:
    if b.startswith('<h1>') and not h1:
        h1 = re.sub(r'</?h1>', '', b)
        continue
    new_body.append(b)
body = new_body

html_doc = f'''<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="docx-page-size" content="A4">
<title>{h1}</title>
<style>
:root {{
  --ff-body: "SimSun", "宋体", serif;
  --ff-head: "SimHei", "黑体", sans-serif;
  --ff-code: "Consolas", "Courier New", monospace;
  --fs-body: 12pt;
  --fs-h1: 22pt;
  --fs-h2: 15pt;
  --fs-h3: 12.5pt;
  --fs-quote: 11pt;
  --fs-code: 10.5pt;
  --fs-cover-sub: 13pt;
  --color-text: #1a1a1a;
  --color-head: #1a1a1a;
  --color-h3: #222222;
  --color-quote: #444444;
  --color-muted: #555555;
  --color-meta: #777777;
  --color-line: #999999;
  --color-quote-bg: #f2f2f2;
  --color-quote-bar: #888888;
  --color-code-bg: #eef3f8;
  --color-primary: #1a1a1a;
}}
@page {{
  size: A4;
  margin: 2.5cm 2.5cm 2.2cm 2.5cm;
  @bottom-center {{ content: "第 " counter(page) " 页 / 共 " counter(pages) " 页"; }}
}}
@page cover {{
  margin: 0;
  @bottom-center {{ content: none; }}
}}
section[role="cover"] {{ page: cover; page-break-after: always; }}
body {{
  font-family: var(--ff-body);
  font-size: var(--fs-body);
  line-height: 1.75;
  color: var(--color-text);
}}
h1 {{
  font-family: var(--ff-head);
  font-size: var(--fs-h1);
  font-weight: bold;
  text-align: center;
  line-height: 1.4;
  color: var(--color-head);
}}
h2 {{
  font-family: var(--ff-head);
  font-size: var(--fs-h2);
  font-weight: bold;
  color: var(--color-head);
  margin-top: 1.4em;
  margin-bottom: 0.6em;
  padding-bottom: 0.25em;
  border-bottom: 1px solid var(--color-line);
  page-break-after: avoid;
}}
h3 {{
  font-family: var(--ff-head);
  font-size: var(--fs-h3);
  font-weight: bold;
  color: var(--color-h3);
  margin-top: 1.1em;
  margin-bottom: 0.4em;
  page-break-after: avoid;
}}
p {{
  font-family: var(--ff-body);
  font-size: var(--fs-body);
  text-indent: 2em;
  margin: 0.35em 0;
  line-height: 1.75;
}}
blockquote {{
  font-family: var(--ff-body);
  font-size: var(--fs-quote);
  color: var(--color-quote);
  background: var(--color-quote-bg);
  border-left: 3px solid var(--color-quote-bar);
  padding: 0.4em 0.8em;
  margin: 0.6em 0 0.6em 2em;
  text-indent: 0;
}}
code {{
  font-family: var(--ff-code);
  font-size: var(--fs-code);
  background: var(--color-code-bg);
  padding: 0 0.15em;
}}
strong {{ font-weight: bold; }}
.cover-h1 {{ margin-top: 9cm; }}
.cover-sub {{
  font-family: var(--ff-body);
  font-size: var(--fs-cover-sub);
  color: var(--color-muted);
  margin-top: 1.5em;
  text-align: center;
  text-indent: 0;
}}
.cover-meta {{
  font-family: var(--ff-body);
  font-size: var(--fs-quote);
  color: var(--color-meta);
  margin-top: 6em;
  text-align: center;
  text-indent: 0;
}}
</style>
</head>
<body>
<section role="cover">
  <h1 class="cover-h1">{h1}</h1>
  <p class="cover-sub">按 IDE TODO 面板顺序逐条讲解</p>
  <p class="cover-meta">管束模块代码讲解材料</p>
</section>
<section role="body">
{chr(10).join(new_body)}
</section>
</body>
</html>
'''

os.makedirs(os.path.dirname(OUT), exist_ok=True)
with open(OUT, 'w', encoding='utf-8') as f:
    f.write(html_doc)
print('HTML 已生成:', OUT)
print('标题:', h1)
print('正文块数:', len(new_body))
