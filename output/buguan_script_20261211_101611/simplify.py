# -*- coding: utf-8 -*-
"""把已生成的 HTML 改成朴素排版：去封面、去底色/边框装饰，保留必要的技术底线"""
import re, os

P = r"E:/Homework/AALB/ACode/DongLanpec/output/buguan_script_20261211_101611/stage2/formatted-管束模块讲解发言稿.html"
html = open(P, encoding='utf-8').read()

# 标题（从封面 h1 取）
m = re.search(r'<h1 class="cover-h1">(.*?)</h1>', html)
title = m.group(1) if m else '管束模块讲解发言稿'

# 提取正文 section 内容
m = re.search(r'<section role="body">(.*?)</section>', html, re.S)
content = m.group(1) if m else ''

STYLE = '''<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="docx-page-size" content="A4">
<title>__TITLE__</title>
<style>
:root {
  --ff-body: "SimSun", "宋体", serif;
  --ff-head: "SimHei", "黑体", sans-serif;
  --ff-code: "Consolas", "Courier New", monospace;
  --fs-body: 12pt;
  --fs-h1: 18pt;
  --fs-h2: 14pt;
  --fs-h3: 12pt;
  --fs-quote: 11pt;
  --color-text: #000000;
  --color-head: #000000;
  --color-quote: #444444;
  --color-primary: #000000;
}
@page {
  size: A4;
  margin: 2.5cm 2.5cm 2.2cm 2.5cm;
  @bottom-center { content: "第 " counter(page) " 页 / 共 " counter(pages) " 页"; }
}
body { font-family: var(--ff-body); font-size: var(--fs-body); line-height: 1.7; color: var(--color-text); }
h1 { font-family: var(--ff-head); font-size: var(--fs-h1); font-weight: bold; text-align: center; color: var(--color-head); margin-bottom: 1.2em; }
h2 { font-family: var(--ff-head); font-size: var(--fs-h2); font-weight: bold; color: var(--color-head); margin-top: 1.2em; margin-bottom: 0.5em; page-break-after: avoid; }
h3 { font-family: var(--ff-head); font-size: var(--fs-h3); font-weight: bold; color: var(--color-head); margin-top: 0.9em; margin-bottom: 0.3em; page-break-after: avoid; }
p { font-family: var(--ff-body); font-size: var(--fs-body); text-indent: 2em; margin: 0.3em 0; line-height: 1.7; }
blockquote { font-family: var(--ff-body); font-size: var(--fs-quote); color: var(--color-quote); text-indent: 2em; margin: 0.4em 0; }
code { font-family: var(--ff-code); }
strong { font-weight: bold; }
</style>
</head>
<body>
<section role="body">
<h1>__TITLE__</h1>
__CONTENT__
</section>
</body>
</html>
'''.replace('__TITLE__', title).replace('__CONTENT__', content)

open(P, 'w', encoding='utf-8').write(STYLE)
print('朴素版 HTML 已生成')
