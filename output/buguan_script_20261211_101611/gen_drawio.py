# -*- coding: utf-8 -*-
"""把四张讲解用 SVG 流程图还原成 draw.io 源文件（一个文件、四个 tab 页）。"""
import html
from datetime import datetime

OUT = r'E:/Homework/AALB/ACode/讲代码/管束模块讲解流程图.drawio'

EDGE = ('edgeStyle=none;rounded=0;html=1;endArrow=block;endFill=1;'
        'strokeColor=#8FA8BD;strokeWidth=2;')

TITLE = ('text;html=1;strokeColor=none;fillColor=none;align=center;'
         'verticalAlign=middle;fontSize=22;fontStyle=1;fontColor=#1A3B5C;'
         'fontFamily=Microsoft YaHei;')
SUBTITLE = ('text;html=1;strokeColor=none;fillColor=none;align=center;'
            'verticalAlign=middle;fontSize=13;fontColor=#7A8A9A;'
            'fontFamily=Microsoft YaHei;')
NOTE = ('rounded=1;arcSize=10;html=1;fillColor=#F5F8FB;strokeColor=#DCE6EF;'
        'strokeWidth=1;align=left;verticalAlign=middle;spacingLeft=14;'
        'fontSize=13;fontColor=#4A6A8A;fontFamily=Microsoft YaHei;')

BLUE = ('rounded=1;arcSize=16;html=1;fillColor=#EAF2FB;strokeColor=#3B82C4;'
        'strokeWidth=2;align=center;verticalAlign=middle;'
        'fontFamily=Microsoft YaHei;')
GREEN = ('rounded=1;arcSize=16;html=1;fillColor=#E8F6F2;strokeColor=#2E9E85;'
         'strokeWidth=2;align=center;verticalAlign=middle;'
         'fontFamily=Microsoft YaHei;')
ORANGE = ('rounded=1;arcSize=16;html=1;fillColor=#FFF2E6;strokeColor=#E08B3C;'
          'strokeWidth=2;align=center;verticalAlign=middle;'
          'fontFamily=Microsoft YaHei;')

CB, SB = '#1A3B5C', '#4A6A8A'   # 蓝
CG, SG = '#1C5C50', '#3E7A6C'   # 绿
CO, SO = '#7A4A1C', '#A06A35'   # 橙
CM = '#8A97A5'                  # 文件名灰


def esc(s):
    return html.escape(s, quote=True)


def vcell(cid, value, x, y, w, h, style):
    return (f'<mxCell id="{cid}" value="{esc(value)}" style="{style}" '
            f'vertex="1" parent="1">'
            f'<mxGeometry x="{x}" y="{y}" width="{w}" height="{h}" as="geometry"/>'
            f'</mxCell>')


def ecell(cid, src, tgt):
    return (f'<mxCell id="{cid}" style="{EDGE}" edge="1" parent="1" '
            f'source="{src}" target="{tgt}">'
            f'<mxGeometry relative="1" as="geometry"/></mxCell>')


def two_line(title, sub, c1):
    return (f'<b style="font-size:16px;color:{c1}">{title}</b><br>'
            f'<span style="font-size:12px;color:{c1}">{sub}</span>')


def three_line(title, sub, code, c1, c2):
    return (f'<b style="font-size:16px;color:{c1}">{title}</b><br>'
            f'<span style="font-size:12px;color:{c2}">{sub}</span><br>'
            f'<span style="font-size:11px;color:{CM}">{code}</span>')


def head(cid, title, sub, cx, width):
    return (vcell(cid + 't', title, cx - width / 2, 8, width, 30, TITLE) +
            vcell(cid + 's', sub, cx - width / 2, 36, width, 24, SUBTITLE))


def wrap(name, body, page_w=1200, page_h=400):
    did = 'dia' + str(abs(hash(name)) % 100000)
    return (f'<diagram id="{did}" name="{esc(name)}">'
            f'<mxGraphModel dx="1200" dy="700" grid="0" gridSize="10" '
            f'guides="1" tooltips="1" connect="1" arrows="1" fold="1" '
            f'page="1" pageScale="1" pageWidth="{page_w}" pageHeight="{page_h}" '
            f'math="0" shadow="0">'
            f'<root><mxCell id="0"/><mxCell id="1" parent="0"/>'
            f'{body}</root></mxGraphModel></diagram>')


# ---------------- 图1 整体流程 ----------------
g1 = head('a', '管束模块整体流程', '从产品 ID 到数量表，一条数据链走到底', 580, 800)
n1 = [
    ('n11', 30, 165, BLUE, three_line('① 产品管理', '产出产品 ID', 'chanpinguanli', CB, SB)),
    ('n12', 215, 165, BLUE, three_line('② 参数下传', '数据库 → JSON', 'sql.py', CB, SB)),
    ('n13', 400, 165, GREEN, three_line('③ 界面加载', '读参数 + 历史坐标', 'load_initial_data', CG, SG)),
    ('n14', 585, 165, ORANGE, three_line('④ 布管计算', '算出管心坐标', 'compute_centers', CO, SO)),
    ('n15', 770, 165, ORANGE, three_line('⑤ 画布绘制', '换热管/拉杆/挡板', 'component/*.py', CO, SO)),
    ('n16', 955, 175, GREEN, three_line('⑥ 保存出量', '回写库 + 数量表', 'save_data', CG, SG)),
]
for cid, x, w, st, val in n1:
    g1 += vcell(cid, val, x, 100, w, 74, st)
for i in range(5):
    g1 += ecell(f'a_e{i}', n1[i][0], n1[i + 1][0])
g1 += vcell('a_note',
            '关键点：① 不属于管束模块（产品管理负责）；②③④⑤⑥ 是我负责的部分，全靠「产品 ID」串起来',
            30, 235, 1100, 42, NOTE)

# ---------------- 图2 四个页签 ----------------
g2 = head('b', '界面结构：顶部四个页签',
          '顶部切页，下方是「左参数表 + 右画布」，底部一个保存按钮', 580, 900)


def tab_card(title, bg, lines, codes, border, fill):
    body = '<div style="padding:6px 9px;text-align:left;line-height:1.55;">'
    body += '<br>'.join(lines)
    body += '<br><br><span style="color:#8A97A5;font-size:11px;">'
    body += '<br>'.join(codes) + '</span></div>'
    head_div = (f'<div style="background:{bg};color:#FFFFFF;font-weight:bold;'
                f'padding:4px 8px;font-size:15px;">{title}</div>')
    style = (f'rounded=1;arcSize=8;html=1;fillColor={fill};strokeColor={border};'
             f'strokeWidth=2;align=left;verticalAlign=top;spacing=0;'
             f'fontSize=13;fontColor=#3A4A5A;fontFamily=Microsoft YaHei;')
    return head_div + body, style


cards = [
    ('页签 0　管板型式', '#3B82C4', ['左侧：选型式', '右侧：示意图 + 参数'],
     ['sheet_form_page.py', 'showEvent / setup_ui'], '#9DB6CF', '#F2F6FB'),
    ('页签 1　布管（默认）', '#E08B3C', ['左：参数表　中：工具栏', '右：管心画布'],
     ['My_Piping.py', 'create_tube_layout_page'], '#E0A367', '#FFF7EF'),
    ('页签 2　管-板连接', '#3B82C4', ['选连接形式', '示意图 + 参数表'],
     ['tube_sheet_connection.py', 'showEvent / setup_ui'], '#9DB6CF', '#F2F6FB'),
    ('页签 3　轴向设计', '#3B82C4', ['上：元件表（增删改）', '下：轴向剖面图'],
     ['axial_design_page.py', '_setup_ui / initial_draw_layout'], '#9DB6CF', '#F2F6FB'),
]
for idx, (title, bg, lines, codes, border, fill) in enumerate(cards, 1):
    val, st = tab_card(title, bg, lines, codes, border, fill)
    g2 += vcell(f'b{idx}', val, 40 + (idx - 1) * 275, 88, 255, 150, st)
g2 += vcell('b_note',
            '页签切换走 switch_page(index)：切页时会自动刷新对应页的数据，比如切到轴向页会重画整张图',
            40, 257, 1080, 30, NOTE)

# ---------------- 图3 调用链 ----------------
g3 = head('c', '代码走读示例：点一下「换热管」按钮发生了什么',
          '从按钮点击一路追到画布上多出一个圆', 500, 900)
n3 = [
    ('c1', 40, 220, BLUE, two_line('界面点按钮', 'create_tube_layout_page', CB)),
    ('c2', 300, 220, BLUE, two_line('事件入口', 'on_huanreguan_click', CB)),
    ('c3', 560, 220, ORANGE, two_line('算坐标', 'compute_centers', CO)),
    ('c4', 820, 300, ORANGE, two_line('画到画布', 'draw_lagan_at_position 等 component 函数', CO)),
]
for cid, x, w, st, val in n3:
    g3 += vcell(cid, val, x, 88, w, 56, st)
for i in range(3):
    g3 += ecell(f'c_e{i}', n3[i][0], n3[i + 1][0])
g3 += vcell('c_note',
            '<div style="line-height:1.75">'
            '按钮 → 事件函数 → 计算/绘制 → 落库，这条链就是整个模块的套路<br>'
            '工具栏上 11 个按钮（换热管、拉杆、滑道、防冲板…）走的是同一套路，只是最后调用不同的 component 函数<br>'
            '讲解时：搜函数名 on_huanreguan_click → 顺着看到 compute_centers → 再跳到 component/lagan.py</div>',
            40, 180, 1080, 90, NOTE)

# ---------------- 图4 保存与同步 ----------------
g4 = head('d', '保存链路与参数同步', '点「保存」之后，数据怎么回到数据库', 500, 800)
n4 = [
    ('d1', 60, 190, BLUE, two_line('点保存', 'save_data', CB)),
    ('d2', 290, 190, BLUE, two_line('判断当前页', '决定保存哪几页', CB)),
    ('d3', 520, 190, ORANGE, two_line('坐标写 JSON', 'save_current_centers...', CO)),
    ('d4', 750, 190, GREEN, two_line('落库 + 出量', 'buguan_shuliang.py', CG)),
]
for cid, x, w, st, val in n4:
    g4 += vcell(cid, val, x, 95, w, 60, st)
for i in range(3):
    g4 += ecell(f'd_e{i}', n4[i][0], n4[i + 1][0])
g4 += vcell('d_note',
            '<div style="line-height:1.75">'
            '<b>两个容易被问到的细节：</b><br>'
            '1. 四个页签的数据全靠 variable.py 的 sync_from_editor 保持同步，各页看到同一份参数<br>'
            '2. 布管算出的 AD 与手填值有差异时，tube_sheet_ad_sync.py 按 ±5% 规则决定覆盖还是询问</div>',
            60, 195, 880, 95, NOTE)

diagrams = [
    wrap('图1 整体流程', g1, 1200, 340),
    wrap('图2 四个页签结构', g2, 1200, 340),
    wrap('图3 点换热管的调用链', g3, 1200, 360),
    wrap('图4 保存与参数同步', g4, 1200, 350),
]
now = datetime.now().isoformat(timespec='seconds')
xml = (f'<mxfile host="app.diagrams.net" modified="{now}" '
       f'agent="WorkBuddy" version="21.0.0">'
       + ''.join(diagrams) + '</mxfile>')

with open(OUT, 'w', encoding='utf-8') as f:
    f.write(xml)

# 校验
import xml.etree.ElementTree as ET
root = ET.parse(OUT).getroot()
print('输出文件:', OUT)
print('文件大小:', len(xml), '字节')
print('tab 页数:', len(root.findall('diagram')))
for d in root.findall('diagram'):
    cells = d.findall('.//mxCell')
    print(' ', d.get('name'), '->', len(cells), '个图元')
