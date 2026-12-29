#!/usr/bin/env python3
"""Generate the embedded outline-font data in std/gfx.yev.

YEV's text engine renders real font outlines (shaping + bidi
in YEV, scanline fill, supersampled AA) instead of bitmap or
stroke glyphs. The outlines are subsets of SIL Open Font
License 1.1 fonts (http://scripts.sil.org/OFL):

  * Noto Naskh Arabic Regular (Copyright 2019-2020 Google LLC)
    for Arabic letters, presentation forms, marks and digits.
  * Liberation Sans Regular (Digitized data copyright (c) 2010
    Google Corporation; Copyright (c) 2012 Red Hat, Inc.)
    for Latin / Latin-1 / common punctuation.
  * Noto Sans Devanagari Regular and Noto Sans Thai Regular
    (Copyright Google LLC) for Hindi (Devanagari) and Thai.
  * Noto Sans CJK Regular, SC face (Copyright Google LLC /
    Adobe) for Chinese han (the 1299 Unihan kFrequency 1-3
    characters plus common Japanese kanji), Japanese kana and
    Korean jamo. Hangul syllables are composed from jamo
    outlines at draw time in std/gfx.yev, so all 11172
    syllables render without embedding each one; han beyond
    the subset honestly fall back to '?' (see
    std/font_world.yev for a coverage check). Embedding the
    five extra scripts costs roughly 0.35 MB of packed outline
    data in every binary that links the text engine -- far
    less than the megabytes a full CJK font would add.

This script reads the system font files (paths overridable
via YEV_FONT_ARABIC / YEV_FONT_LATIN / YEV_FONT_DEVANAGARI /
YEV_FONT_THAI / YEV_FONT_CJK), flattens quadratic (TrueType)
and cubic (CFF) outlines to polygons in a 1000-unit em, and
rewrites the marked section of std/gfx.yev. It is a build-time
tool only; the generated data is committed so YEV itself has
no font-file dependency.
"""
import os
import re
import sys
from pathlib import Path

from fontTools.ttLib import TTFont, TTCollection
from fontTools.pens.recordingPen import (
    DecomposingRecordingPen)

ROOT = Path(__file__).resolve().parent.parent
GFX = ROOT / "std" / "gfx.yev"
BEGIN = "// BEGIN GENERATED FONT DATA (scripts/gen_font_data.py)"
END = "// END GENERATED FONT DATA"

ARABIC_FONT = os.environ.get(
    "YEV_FONT_ARABIC",
    "/usr/share/fonts/truetype/noto/NotoNaskhArabic-Regular.ttf")
LATIN_FONT = os.environ.get(
    "YEV_FONT_LATIN",
    "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf")
DEVANAGARI_FONT = os.environ.get(
    "YEV_FONT_DEVANAGARI",
    "/usr/share/fonts/truetype/noto/"
    "NotoSansDevanagari-Regular.ttf")
THAI_FONT = os.environ.get(
    "YEV_FONT_THAI",
    "/usr/share/fonts/truetype/noto/NotoSansThai-Regular.ttf")
# A .ttc collection; face 2 is the SC (Simplified Chinese)
# face, whose cmap also carries kana and jamo.
CJK_FONT = os.environ.get(
    "YEV_FONT_CJK",
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc")
CJK_FACE = int(os.environ.get("YEV_FONT_CJK_FACE", "2"))

# Chinese han subset: the 1299 characters Unihan rates
# kFrequency 1-3 (the most common characters in general
# text), embedded as text so regeneration needs no Unihan
# download. Common Japanese kanji not already in that set
# are added in KANJI_EXTRA below.
HAN_FREQ123 = (
    "一七三上下不专且世业东两严並个中为主丽举久义之乎乐九也习书买乱亂了争事二五亚些亞"
    "交亦享亮亲人什仁今介仍从仔他付代令以们件任份众会伟传伤似但位低住何佛作你佳使來例"
    "供依便係俊保信修個們倒候值假偉做停備傳傷像價優元兄充先光克免兒入內全兩八公六兰共"
    "关兴兵其具典养再写军冷凤凰出击刀分切列刘则刚创初判別利到制刻則前剑剛剧創劃劇劉劍"
    "力办功加务动助努势動務勝勢包化北区医區十千升午半华协協单卖南博卡卫印即卻历压原去"
    "参參又及友双反发取受变口古句另叫可台史右叶号司吃各合吉同名向吗君否吧含吳呀呆告员"
    "呜呢周味呵呼命和品哇哈响員哥哦哪唉售唱商啊問啟啥啦善喔喜單嗎嗚嗯嘛嘻嘿器嚴囉四回"
    "因团园国图國園圖團土在地场均坐块型垒城執基堂堆報場塊境增壓壘壞士声处备外多夜夠夢"
    "大天太夫央失头奇奏套女她好如妈妳妹始姐委威媽子字存学孩學它守安完宗官定宜宝实客宣"
    "室害家容宿寄密實寫寶对寻导封射将將專尋對導小少尔尚尤就尽局居展属屬山岁工左巧差己"
    "已巴市布师希帝带師帮帶常幕幫平年幸幹幾广应底店府度座康廠廣建开弄式引弟张張強弹彈"
    "归当形彩影往待很律後得從復微徵德心必忆志忘忙快念态怎怕思急性怪总恋恐息恶您悲情惜"
    "惡想意愛感態慢慧慮憶懂應懷戀戏成我或战戰戲房所扁手才打执找承技把抓投护报抱担拉招"
    "拜择拿持指按换授掉排接控推提換援搞播擇擊擔據支收改攻放政故效救敗教敢数整數文料断"
    "斯新斷方於施旁族无既日旧早时明易星春昨是显時晚普景智暗暴曲更書曾最會月有朋服望期"
    "木未本术杀杂权李条来杨東板林果架某查标树校样核根格案档梅條梦检棒楊楚業極楼概榮構"
    "樂樓標模樣樹機檔檢權次欢欣欲歉歌歡止正此步武歲歷歸死段殺母每毒比毕毛民氣水永求汉"
    "江決沒油治況法波注洋活派流测济浪海消深清測湖湾源準溫满滿演漢漫激濟灌灣火灯灵点為"
    "烂烦热無然照煩熱燈營爛爭爱爲父爽爾片版牌牛物特状狀狂狗独獨率王玩环现班現球理琴環"
    "甚生產産用田由甲电男画界留畢畫異當疑病痛登發白百的皆皮益盡目直相省看真眼眾睡督知"
    "石码研破硬碟確碼磁示礼社神票福禮科称程種稱究空穿突立站竟章竹笑笔第筆等答策签简算"
    "管節篇簡簽类精系紀約紅純紙級素細紹終組結絕絡給統經維網線緣編練總繼續红约级纪纯纸"
    "练组细终绍经结给络统继续维编缘缺罗罢罪置罵罷羅美群義習翻老考者而耶聊职联聖聞聯聲"
    "職聽肉育背能脑脸腦腳臉自至致臺與興舉舊舞般良色艺节花若苦英草荣莫華萤营萬落葉著蓝"
    "薦藍藝蘭虎虑處號虽蛮螢蠻血衆行術衛补表被装補裝裡製西要見規視親覺觀见观规视觉角解"
    "言計訊討訓記設許訴註評詞試話該詳認語誠誤說誰課調談請論諸謂講謝證識警議護讀變讓计"
    "认讨让训议讯记讲许论设证评识诉词试诚话该详语误说请诸读课谁调谈谓谢象豬貓負責貴買"
    "費貼資賞賣質賽负责败质贴贵费资赏赛走赵起超越趕趙趣足跑跟路跳身車軍軟較載輕輯輸轉"
    "车转软轻载较辑输辦边达过迎运近还这进远连述迷追退送选這通速造逢連週進遇遊運過道達"
    "遠適選還邊那部郭都配酒醫释釋里重野量金銘錄錢錯鍵鐘鐵钟钱铁铭错键長长門開間關门问"
    "间闻队防阳阵阿附际陆陈限院陣除险陳陸陽隊随際隨險隻难雄集雖雙雜離難雨雲雷電需靈青"
    "静靜非靠面音響項順須預領頭題願類顧顯项顺须顾预领题風风飛飞養餐館馆首香馬騎驗马验"
    "骑體高鬼魔魚鱼鳥鳳鸟麗麻麼黃黑點黨龍龙"
)

KANJI_EXTRA = (
    "日本語東京大学先生学校電車飛行機天気雨雪山川田中小大"
    "月火水木金土曜日時間分秒円万億買売見聞読書話語言"
    "行来帰食飲会社会人間男女子供父母友達先生医者病院"
    "駅道橋海空森島港県市区町村都道府県新古高安低早遅"
    "多多少長短明暗強弱重軽広狭近遠暑寒暖涼忙楽嬉悲"
    "怒笑泣歌音楽映画写真絵本新聞雑誌手紙電話質問答問題"
    "仕事会社銀行店屋部屋家家族旅行写真飛行船車自転車"
    "春夏秋冬朝昼夜晩今明日昨日毎週今年去年来年午前午後"
    "午前後半全部分全部一緒別々同違正誤真偽始終開閉入出"
    "上下降乗降着脱置持取渡受送教習勉强試験宿題授業"
)

# Extended Arabic presentation-form bases used by
# gfx_arabic_ext_table in std/gfx.yev (isolated form codepoints).
EXT_BASES = [
    64336, 64477, 64358, 64350, 64338, 64342, 64354, 64346, 64374,
    64370, 64378, 64382, 64392, 64388, 64386, 64390, 64396, 64394,
    64362, 64366, 64398, 64467, 64402, 64410, 64406, 64414, 64416,
    64426, 64420, 64422, 64480, 64473, 64471, 64475, 64482, 64478,
    64508, 64484, 64430, 64432,
]


def arabic_codepoints():
    cps = set()
    cps.update(range(0x0621, 0x064B))          # base letters
    cps.update(range(0x064B, 0x0660))          # vowel marks
    cps.update(range(0x0660, 0x066D))          # digits/punct
    cps.update(range(0x06F0, 0x06FA))          # extended digits
    cps.update(range(0x0671, 0x06D4))          # extended letters
    cps.update([0x060C, 0x061B, 0x061F, 0x0640, 0x0670])
    cps.update(range(0x0610, 0x061B))          # marks
    cps.update(range(0x06D6, 0x06EE))          # Quranic marks
    cps.update(range(0xFE80, 0xFF00))          # presentation forms B
    # Closure50-c coverage: Arabic signs (0600-060F), the
    # 06D4-06FF marks/letters, presentation-form ligatures
    # (FDF0-FDFF: Allah, basmala, salla...) and FE70-FE7F
    # marks all measured as missing glyphs ('?') before.
    cps.update(range(0x0600, 0x0610))
    cps.update(range(0x06D4, 0x0700))
    cps.update(range(0xFDF0, 0xFE00))
    cps.update(range(0xFE70, 0xFE80))
    for base in EXT_BASES:                     # presentation forms A
        cps.update(range(base, base + 4))
    return sorted(cps)


def latin_codepoints():
    cps = set(range(0x20, 0x7F))
    cps.update(range(0xA0, 0x100))
    cps.update([0x2013, 0x2014, 0x2018, 0x2019, 0x201C, 0x201D,
                0x2022, 0x2026, 0x20AC, 0x2212, 0x2190, 0x2191,
                0x2192, 0x2193, 0x2713, 0x2605, 0x00D7, 0x00F7])
    # Closure50-c coverage (only codepoints the font actually
    # has are emitted): Latin Extended-A (compose targets
    # like ğ/ş/ı and European text), Hebrew, Greek, Cyrillic,
    # general punctuation, currency, letterlike, arrows,
    # math, geometric shapes and dingbats. 53 of 56 probed
    # codepoints measured missing before this.
    cps.update(range(0x0100, 0x0180))
    cps.update(range(0x0590, 0x0600))
    cps.update(range(0x0370, 0x0400))
    cps.update(range(0x0400, 0x0500))
    cps.update(range(0x2000, 0x2070))
    cps.update(range(0x20A0, 0x20C0))
    cps.update(range(0x2100, 0x2150))
    cps.update(range(0x2190, 0x2300))
    cps.update(range(0x25A0, 0x2800))
    return sorted(cps)


def devanagari_codepoints():
    cps = set(range(0x0900, 0x0980))       # Devanagari block
    cps.update(range(0xA8E0, 0xA900))      # Devanagari Extended
    return sorted(cps)


def thai_codepoints():
    return list(range(0x0E00, 0x0E80))     # Thai block


def cjk_codepoints():
    cps = set()
    cps.update(range(0x3000, 0x3100))      # CJK symbols, kana
    cps.update(range(0x31F0, 0x3200))      # katakana phonetic ext
    cps.update(range(0x1100, 0x1113))      # hangul choseong (19)
    cps.update(range(0x1161, 0x1176))      # hangul jungseong (21)
    cps.update(range(0x11A8, 0x11C3))      # hangul jongseong (27)
    cps.update(range(0x3130, 0x3190))      # hangul compat jamo
    cps.update(range(0xFF01, 0xFF66))      # fullwidth forms
    cps.update(ord(ch) for ch in HAN_FREQ123)
    cps.update(ord(ch) for ch in KANJI_EXTRA)
    return sorted(cps)


def flatten_cff_glyph(font, glyph_name):
    """Like flatten_glyph but for CFF (cubic) outlines, as in
    Noto Sans CJK. Same return shape: (advance, contours) in
    a 1000-unit em."""
    glyph_set = font.getGlyphSet()
    pen = DecomposingRecordingPen(glyph_set)
    glyph_set[glyph_name].draw(pen)
    upem = font["head"].unitsPerEm
    scale = 1000.0 / upem
    advance = round(font["hmtx"][glyph_name][0] * scale)
    contours = []
    cur = None
    for op, args in pen.value:
        if op == "moveTo":
            cur = [(args[0][0] * scale, args[0][1] * scale)]
            contours.append(cur)
        elif op == "lineTo":
            cur.append((args[0][0] * scale,
                        args[0][1] * scale))
        elif op == "curveTo":
            x0, y0 = cur[-1]
            c1 = (args[0][0] * scale, args[0][1] * scale)
            c2 = (args[1][0] * scale, args[1][1] * scale)
            x1, y1 = args[2][0] * scale, args[2][1] * scale
            steps = 6
            for s in range(1, steps + 1):
                tt = s / steps
                mt = 1 - tt
                cur.append((
                    mt ** 3 * x0 + 3 * mt * mt * tt * c1[0]
                    + 3 * mt * tt * tt * c2[0] + tt ** 3 * x1,
                    mt ** 3 * y0 + 3 * mt * mt * tt * c1[1]
                    + 3 * mt * tt * tt * c2[1] + tt ** 3 * y1))
        elif op == "qCurveTo":
            # Not produced by CFF charstrings; keep the end
            # point so the contour stays closed and honest.
            cur.append((args[-1][0] * scale,
                        args[-1][1] * scale))
        # closePath / endPath need nothing: contours are
        # treated as closed polygons by the rasterizer.
    out = []
    for poly in contours:
        qpoly = []
        for x, y in poly:
            q = (round(x), round(y))
            if not qpoly or abs(q[0] - qpoly[-1][0]) + \
                    abs(q[1] - qpoly[-1][1]) >= 6:
                qpoly.append(q)
        if len(qpoly) > 1 and qpoly[0] == qpoly[-1]:
            qpoly.pop()
        if len(qpoly) >= 3:
            # CJK strokes tolerate a slightly larger
            # simplification epsilon; it keeps the han subset
            # near 0.25 MB instead of growing past it.
            simplified = simplify_closed(qpoly, 10.0)
            if len(simplified) >= 3:
                out.append(simplified)
    return advance, out


def collect_cjk(font_path, face, codepoints):
    collection = TTCollection(font_path)
    font = collection.fonts[face]
    cmap = font.getBestCmap()
    out = {}
    for cp in codepoints:
        name = cmap.get(cp)
        if name is None:
            continue
        out[cp] = flatten_cff_glyph(font, name)
    return out


def flatten_glyph(font, glyph_name):
    """Return (advance_em1000, [contour, ...]) with quadratic
    curves flattened to polygons, coords in a 1000-unit em."""
    upem = font["head"].unitsPerEm
    scale = 1000.0 / upem
    advance = round(font["hmtx"][glyph_name][0] * scale)
    glyf = font["glyf"]
    glyph = glyf[glyph_name]
    if glyph.numberOfContours == 0:
        return advance, []
    coords, end_pts, flags = glyph.getCoordinates(glyf)
    contours = []
    start = 0
    for end in end_pts:
        pts = [(coords[i][0], coords[i][1], bool(flags[i] & 1))
               for i in range(start, end + 1)]
        start = end + 1
        # Expand implied on-curve points between off-curve points.
        expanded = []
        n = len(pts)
        for i in range(n):
            x, y, on = pts[i]
            expanded.append((x, y, on))
            nx, ny, non = pts[(i + 1) % n]
            if not on and not non:
                expanded.append(((x + nx) / 2, (y + ny) / 2, True))
        # Rotate so the contour starts on-curve.
        if not expanded[0][2]:
            if expanded[-1][2]:
                expanded = [expanded[-1]] + expanded[:-1]
            else:
                mx = (expanded[0][0] + expanded[-1][0]) / 2
                my = (expanded[0][1] + expanded[-1][1]) / 2
                expanded = [(mx, my, True)] + expanded
        poly = [(expanded[0][0], expanded[0][1])]
        i = 1
        while i < len(expanded):
            x, y, on = expanded[i]
            if on:
                poly.append((x, y))
                i += 1
            else:
                # Quadratic Bezier from last point via (x, y) to
                # the next on-curve point (wrapping to start).
                x0, y0 = poly[-1]
                if i + 1 < len(expanded):
                    x2, y2 = expanded[i + 1][0], expanded[i + 1][1]
                    i += 2
                else:
                    x2, y2 = poly[0]
                    i += 1
                steps = 5
                for s in range(1, steps + 1):
                    t = s / steps
                    mt = 1 - t
                    qx = mt * mt * x0 + 2 * mt * t * x + t * t * x2
                    qy = mt * mt * y0 + 2 * mt * t * y + t * t * y2
                    poly.append((qx, qy))
        # Scale, quantize, drop near-duplicate points.
        qpoly = []
        for x, y in poly:
            q = (round(x * scale), round(y * scale))
            if not qpoly or abs(q[0] - qpoly[-1][0]) + \
                    abs(q[1] - qpoly[-1][1]) >= 6:
                qpoly.append(q)
        if len(qpoly) > 1 and qpoly[0] == qpoly[-1]:
            qpoly.pop()
        if len(qpoly) >= 3:
            contours.append(simplify_closed(qpoly, 6.0))
    return advance, contours


def _dp(pts, eps):
    import math
    if len(pts) <= 2:
        return pts
    a, b = pts[0], pts[-1]
    dmax, idx = 0.0, 0
    for i in range(1, len(pts) - 1):
        p = pts[i]
        if a == b:
            d = math.hypot(p[0] - a[0], p[1] - a[1])
        else:
            d = abs((b[1] - a[1]) * p[0] - (b[0] - a[0]) * p[1]
                    + b[0] * a[1] - b[1] * a[0]) / math.hypot(
                        b[1] - a[1], b[0] - a[0])
        if d > dmax:
            dmax, idx = d, i
    if dmax > eps:
        return _dp(pts[:idx + 1], eps)[:-1] + _dp(pts[idx:], eps)
    return [a, b]


def simplify_closed(poly, eps):
    if len(poly) <= 4:
        return poly
    out = _dp(poly + [poly[0]], eps)[:-1]
    return out if len(out) >= 3 else poly


# Packed encoding: unsigned varints in base 44 over printable
# ASCII bytes 35..126 (excluding backslash); a byte whose symbol
# index is >= 44 is a continuation digit (index - 44). Signed
# values are zigzag-coded. Stream per glyph: contour count,
# then per contour point count and delta-coded points.
SYMBOLS = [b for b in range(35, 127) if b != 92]


def encode_uint(v):
    out = []
    while True:
        digit = v % 44
        v //= 44
        if v == 0:
            out.append(chr(SYMBOLS[digit]))
            return "".join(out)
        out.append(chr(SYMBOLS[44 + digit]))


def encode_int(v):
    return encode_uint(2 * v if v >= 0 else -2 * v - 1)


def encode_glyph(contours):
    parts = [encode_uint(len(contours))]
    for contour in contours:
        parts.append(encode_uint(len(contour)))
        px = py = 0
        for x, y in contour:
            parts.append(encode_int(x - px))
            parts.append(encode_int(y - py))
            px, py = x, y
    return "".join(parts)


def collect(font_path, codepoints):
    font = TTFont(font_path)
    cmap = font.getBestCmap()
    out = {}
    for cp in codepoints:
        name = cmap.get(cp)
        if name is None:
            continue
        out[cp] = flatten_glyph(font, name)
    return out


def fmt_int(v):
    return str(v) if v >= 0 else f"0 - {-v}"


def wrap_list(values, indent="            "):
    lines = []
    cur = indent
    for v in values:
        tok = fmt_int(v) + ", "
        if len(cur) + len(tok) > 76:
            lines.append(cur.rstrip())
            cur = indent
        cur += tok
    if cur.strip():
        lines.append(cur.rstrip().rstrip(","))
    return "\n".join(lines)


def main():
    glyphs = {}
    glyphs.update(collect(LATIN_FONT, latin_codepoints()))
    glyphs.update(collect(DEVANAGARI_FONT,
                          devanagari_codepoints()))
    glyphs.update(collect(THAI_FONT, thai_codepoints()))
    glyphs.update(collect_cjk(CJK_FONT, CJK_FACE,
                              cjk_codepoints()))
    # Arabic wins on overlap (digits/punctuation shapes).
    glyphs.update(collect(ARABIC_FONT, arabic_codepoints()))
    cps = sorted(glyphs)
    total_points = sum(len(c) for _, cs in glyphs.values()
                       for c in cs)
    out = []
    out.append(BEGIN)
    out.append("// Embedded outline subset: Noto Naskh Arabic,")
    out.append("// Liberation Sans, Noto Sans Devanagari,")
    out.append("// Noto Sans Thai and Noto Sans CJK (SC face:")
    out.append("// han kFrequency 1-3 + common kanji, kana,")
    out.append("// hangul jamo), SIL Open Font License 1.1")
    out.append("// (see scripts/gen_font_data.py for notices).")
    out.append(f"// {len(cps)} glyphs, {total_points} outline points,")
    out.append("// 1000-unit em, y up. Do not edit by hand.")
    packed_parts = []
    metas = {}
    offset = 0
    for cp in cps:
        enc = encode_glyph(glyphs[cp][1])
        metas[cp] = (glyphs[cp][0], offset, len(enc))
        packed_parts.append(enc)
        offset += len(enc)
    packed = "".join(packed_parts)
    out.append("// Packed outline stream (base-44 varints, delta")
    out.append("// points; decoder is gfx_font_outline below).")
    chunks = [packed[i:i + 96] for i in range(0, len(packed), 96)]
    # One function, literal chunks only: the compiler folds a
    # literal `+` chain into static data (closure37).
    # Splitting this into per-chunk functions and concatenating
    # their results at runtime copied the whole table on every
    # glyph drawn and made the first frame take seconds.
    out.append("// One function, literal chunks only: the compiler folds a")
    out.append("// literal `+` chain into static data (closure37). Splitting")
    out.append("// this into per-chunk functions and concatenating their")
    out.append("// results at runtime copied the whole table on every")
    out.append("// glyph drawn and made the first frame take seconds.")
    out.append("fn gfx_font_data() -> String {")
    # Parenthesised groups of 100: the parser caps one operator
    # chain at 512, and the fold recurses through parentheses.
    groups = [chunks[i:i + 100]
              for i in range(0, len(chunks), 100)]
    for gi, group in enumerate(groups):
        for i, chunk in enumerate(group):
            esc = chunk.replace("\\", "\\\\").replace('"', '\\"')
            if gi == 0 and i == 0:
                prefix = "    return ("
            elif i == 0:
                prefix = "        + ("
            else:
                prefix = "        + "
            suffix = ")" if i == len(group) - 1 else ""
            if gi == len(groups) - 1 and i == len(group) - 1:
                suffix = ");"
            out.append(f'{prefix}"{esc}"{suffix}')
    out.append("}")
    out.append("// [advance_em1000, data_offset, data_length] or []")
    out.append("fn gfx_font_meta(cp: Int) -> List<Int> {")
    out.append("    // Binary dispatch over the same table (closure46-perf):")
    out.append("    // the linear if-chain scanned ~600 branches for Arabic")
    out.append("    // presentation-form glyphs on every measure/draw.")

    def emit_meta(items, depth):
        ind = "    " * depth
        if len(items) <= 8:
            for cp in items:
                adv, off, ln = metas[cp]
                out.append(
                    f"{ind}if cp == {cp} "
                    f"{{ return [{adv}, {off}, {ln}]; }}")
            return
        mid = len(items) // 2
        out.append(f"{ind}if cp < {items[mid]} {{")
        emit_meta(items[:mid], depth + 1)
        out.append(f"{ind}}} else {{")
        emit_meta(items[mid:], depth + 1)
        out.append(f"{ind}}}")

    emit_meta(cps, 1)
    out.append("    return [];")
    out.append("}")
    out.append(END)
    section = "\n".join(out) + "\n"

    text = GFX.read_text()
    if BEGIN in text:
        text = re.sub(re.escape(BEGIN) + r".*?" + re.escape(END)
                      + r"\n", section, text, flags=re.S)
    else:
        marker = "// =====================================================================\n// Modern text engine"
        assert marker in text, "engine marker not found"
        text = text.replace(marker, section + marker)
    GFX.write_text(text)
    print(f"glyphs={len(cps)} points={total_points} "
          f"section_bytes={len(section)}")


if __name__ == "__main__":
    sys.exit(main())
