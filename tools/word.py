# -*- coding: utf-8 -*-
# Copyright 2026 道可道Science · https://github.com/DaokedaoScience/DaoPaperDownload
# SPDX-License-Identifier: Apache-2.0
"""写 Word 文件（.docx）。只用 Python 自带的功能，不用另装软件包：docx 就是一个压缩包，里面是几份 XML。"""
import os, re, time, zipfile
from urllib.parse import quote
from common import ROOT, rm

INK, BLUE, GREEN, AMBER, GREY, RED = "262626", "1F4E79", "2E7D32", "A85A00", "6B7280", "B42318"
PALE, MINT, CREAM, MIST, RULE = "E8F0F8", "E9F5EA", "FCF1E3", "F1F3F5", "D5DCE4"
WIDE = 9638                                             # 正文有多宽：A4 纸左右各留 2 厘米，单位是 1/20 磅
W = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"'
REL, OFFICE = "http://schemas.openxmlformats.org/package/2006/relationships", "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
TOP = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
PRAISE = os.path.join(ROOT, "tools", "tool", "praise.jpg")     # 微信赞赏码：放在最后
FACE = os.path.join(ROOT, "tools", "tool", "creator.png")      # 作者头像：放在第一页最上面和每一页的页眉


def esc(s):
    """XML 里不能出现的字符去掉，& < > 换成转义。"""
    s = re.sub("[^\t\n\x20-\ud7ff\ue000-\ufffd\U00010000-\U0010ffff]", "", str("" if s is None else s))
    return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace('"', "&quot;")


def link(u):
    """网址里的空格、尖括号、汉字要转码，不然 Word 会说文件损坏。"""
    return quote(re.sub(r"%(?![0-9A-Fa-f]{2})", "%25", u), safe="%/:=&?~#+!$,;'@()*")


def width(s, size):
    """这段字大概有多宽（磅），用来决定在哪里换行：汉字占一个字宽，西文平均占半个。"""
    return sum(size if c > "\u2e7f" else size / 2 for c in s)


def slurp(path):
    try:
        with open(path, "rb") as f:
            return f.read()
    except OSError:
        return b""


def jpg_size(b):
    """JPEG 图的宽和高（像素），从文件头里读。"""
    i = 2
    while b[:2] == b"\xff\xd8" and i + 9 < len(b) and b[i] == 0xFF:
        if 0xC0 <= b[i + 1] <= 0xCF and b[i + 1] not in (0xC4, 0xC8, 0xCC):
            return int.from_bytes(b[i + 7:i + 9], "big"), int.from_bytes(b[i + 5:i + 7], "big")
        i += 2 + int.from_bytes(b[i + 2:i + 4], "big")
    return 614, 563


class Doc:
    def __init__(self, title, top="", mark=""):
        """top：页眉上的字，前面带一个小头像。mark：写在文件属性里的记录编号，结果文件夹搬了家靠它认回来。"""
        self.title, self.top, self.mark, self.body, self.links = title, top, mark, [], []
        self.png, self.jpg = slurp(FACE), slurp(PRAISE)      # 图片文件不见了：清单照写，只是没有图

    def face(self, cm, i):
        """头像，边长 cm 厘米。i：全文里图片的编号，不能重复。"""
        return self.png and self.image("face", "creator.png", "道可道Science 头像", cm, cm, i) or ""

    def praise(self, i):
        """赞赏码，照原图（每英寸 96 点）缩小一半。"""
        w, h = (x / 96 * 2.54 / 2 for x in jpg_size(self.jpg))
        return self.jpg and self.image("praise", "praise.jpg", "道可道Science 的微信赞赏码", w, h, i) or ""

    def image(self, rid, name, alt, w, h, i):
        n, m, A = int(w * 360000), int(h * 360000), "http://schemas.openxmlformats.org/drawingml/2006"
        return (
            f'<w:r><w:drawing><wp:inline xmlns:wp="{A}/wordprocessingDrawing" distT="0" distB="0" distL="0" distR="0"><wp:extent cx="{n}" cy="{m}"/><wp:docPr id="{i}" name="图片{i}" descr="{alt}"/><a:graphic xmlns:a="{A}/main"><a:graphicData uri="{A}/picture">'
            f'<pic:pic xmlns:pic="{A}/picture"><pic:nvPicPr><pic:cNvPr id="{i}" name="{name}"/><pic:cNvPicPr/></pic:nvPicPr><pic:blipFill><a:blip r:embed="{rid}"/><a:stretch><a:fillRect/></a:stretch></pic:blipFill>'
            f'<pic:spPr><a:xfrm><a:off x="0" y="0"/><a:ext cx="{n}" cy="{m}"/></a:xfrm><a:prstGeom prst="rect"><a:avLst/></a:prstGeom></pic:spPr></pic:pic></a:graphicData></a:graphic></wp:inline></w:drawing></w:r>')

    def t(self, text, size=0, bold=False, color="", url="", mark=""):
        """一小段文字。给了 url 就是能点开的链接。mark：荧光笔的颜色。"""
        pr = "<w:b/>" * bold + (f'<w:color w:val="{color}"/>' if color else "") + (f'<w:sz w:val="{round(size * 2)}"/><w:szCs w:val="{round(size * 2)}"/>' if size else "") + (f'<w:highlight w:val="{mark}"/>' if mark else "") + '<w:u w:val="single"/>' * bool(url)
        r = f'<w:r><w:rPr>{pr}</w:rPr><w:t xml:space="preserve">{esc(text)}</w:t></w:r>'
        if not url:
            return r
        self.links.append(link(url))
        return f'<w:hyperlink r:id="link{len(self.links)}" w:history="1">{r}</w:hyperlink>'

    def p(self, *runs, style="", align="", before=0, after=0, keep=False, hang=0, line=False):
        """一段。before、after 是段前段后的空，hang 是第二行起往里缩多少，单位是 1/20 磅。line：上面画一条横线。"""
        return ("<w:p><w:pPr>" + (f'<w:pStyle w:val="{style}"/>' if style else "") + "<w:keepNext/>" * keep + f'<w:pBdr><w:top w:val="single" w:sz="6" w:space="8" w:color="{RULE}"/></w:pBdr>' * line + (f'<w:spacing w:before="{before}" w:after="{after}"/>' if before or after or not style else "")
                + (f'<w:ind w:left="{hang}" w:hanging="{hang}"/>' if hang else "") + (f'<w:jc w:val="{align}"/>' if align else "") + f"</w:pPr>{''.join(runs)}</w:p>")

    def add(self, *xml):
        self.body += xml

    def table(self, rows, widths, line=True, pad=70):
        """rows：[(格子, 选项)]，格子是 [(内容, 底色)]；只有一个格子的行占满整行。选项 head：跨页时重复的表头。line：画不画横线。"""
        edge = "".join(f'<w:{k} w:val="single" w:sz="4" w:space="0" w:color="{RULE}"/>' if line and k in ("top", "bottom", "insideH") else f'<w:{k} w:val="none" w:sz="0" w:space="0" w:color="auto"/>' for k in ("top", "left", "bottom", "right", "insideH", "insideV"))
        grid = "".join(f'<w:gridCol w:w="{x}"/>' for x in widths)
        out = [f'<w:tbl><w:tblPr><w:tblW w:w="{sum(widths)}" w:type="dxa"/><w:tblBorders>{edge}</w:tblBorders><w:tblLayout w:type="fixed"/><w:tblCellMar><w:top w:w="{pad}" w:type="dxa"/><w:left w:w="110" w:type="dxa"/><w:bottom w:w="{pad}" w:type="dxa"/>'
               f'<w:right w:w="110" w:type="dxa"/></w:tblCellMar></w:tblPr><w:tblGrid>{grid}</w:tblGrid>']
        for cells, opt in rows:
            one = len(cells) == 1 and len(widths) > 1
            out.append("<w:tr><w:trPr><w:cantSplit/>" + "<w:tblHeader/>" * ("head" in opt) + "</w:trPr>")
            for (xml, fill), w in zip(cells, [sum(widths)] if one else widths):
                out.append(f'<w:tc><w:tcPr><w:tcW w:w="{w}" w:type="dxa"/>' + (f'<w:gridSpan w:val="{len(widths)}"/>' if one else "") + (f'<w:shd w:val="clear" w:color="auto" w:fill="{fill}"/>' if fill else "") + f'<w:vAlign w:val="center"/></w:tcPr>{xml}</w:tc>')
            out.append("</w:tr>")
        self.body.append("".join(out) + "</w:tbl>")

    def parts(self):
        """压缩包里的每一份文件。"""
        head = lambda i, name, size, color, before, after, level: (f'<w:style w:type="paragraph" w:styleId="{i}"><w:name w:val="{name}"/><w:basedOn w:val="Normal"/><w:next w:val="Normal"/><w:qFormat/><w:pPr><w:keepNext/><w:spacing w:before="{before}" w:after="{after}"/>'
                                                                   + (f'<w:outlineLvl w:val="{level}"/>' if level is not None else "") + f'</w:pPr><w:rPr><w:b/><w:color w:val="{color}"/><w:sz w:val="{size * 2}"/><w:szCs w:val="{size * 2}"/></w:rPr></w:style>')
        styles = (f'{TOP}<w:styles {W}><w:docDefaults><w:rPrDefault><w:rPr><w:rFonts w:ascii="Segoe UI" w:hAnsi="Segoe UI" w:eastAsia="微软雅黑" w:cs="Segoe UI"/><w:color w:val="{INK}"/><w:sz w:val="21"/><w:szCs w:val="21"/><w:lang w:val="en-US" w:eastAsia="zh-CN" w:bidi="ar-SA"/></w:rPr></w:rPrDefault>'
                  '<w:pPrDefault><w:pPr><w:spacing w:before="0" w:after="0" w:line="252" w:lineRule="auto"/></w:pPr></w:pPrDefault></w:docDefaults><w:style w:type="paragraph" w:default="1" w:styleId="Normal"><w:name w:val="Normal"/><w:qFormat/><w:pPr><w:snapToGrid w:val="0"/></w:pPr></w:style>'
                  '<w:style w:type="table" w:default="1" w:styleId="TableNormal"><w:name w:val="Normal Table"/><w:uiPriority w:val="99"/><w:semiHidden/><w:unhideWhenUsed/><w:tblPr><w:tblInd w:w="0" w:type="dxa"/><w:tblCellMar><w:top w:w="0" w:type="dxa"/><w:left w:w="108" w:type="dxa"/>'
                  '<w:bottom w:w="0" w:type="dxa"/><w:right w:w="108" w:type="dxa"/></w:tblCellMar></w:tblPr></w:style>' + head("Title", "Title", 24, BLUE, 0, 60, None) + head("Heading1", "heading 1", 15, BLUE, 420, 120, 0) + head("Heading2", "heading 2", 12, INK, 260, 80, 1) + "</w:styles>")
        small = f'<w:rPr><w:color w:val="{GREY}"/><w:sz w:val="17"/><w:szCs w:val="17"/></w:rPr>'
        word = lambda s: f'<w:r>{small}<w:t xml:space="preserve">{s}</w:t></w:r>'
        field = lambda s: "".join(f"<w:r>{small}{x}</w:r>" for x in ('<w:fldChar w:fldCharType="begin"/>', f'<w:instrText xml:space="preserve"> {s} </w:instrText>', '<w:fldChar w:fldCharType="separate"/>', "<w:t>1</w:t>", '<w:fldChar w:fldCharType="end"/>'))
        face = f'<Relationship Id="face" Type="{OFFICE}/image" Target="media/creator.png"/>' if self.png else ""
        kind, now = "application/vnd.openxmlformats-officedocument.wordprocessingml.", time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
        return {
            "[Content_Types].xml": f'{TOP}<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/><Default Extension="png" ContentType="image/png"/><Default Extension="jpg" ContentType="image/jpeg"/>'
            + "".join(f'<Override PartName="/{a}" ContentType="{b}"/>' for a, b in (("word/document.xml", kind + "document.main+xml"), ("word/styles.xml", kind + "styles+xml"), ("word/settings.xml", kind + "settings+xml"), ("word/footer1.xml", kind + "footer+xml"), ("word/header1.xml", kind + "header+xml"),
                                                                                  ("docProps/core.xml", "application/vnd.openxmlformats-package.core-properties+xml"))) + "</Types>",
            "_rels/.rels": f'{TOP}<Relationships xmlns="{REL}"><Relationship Id="main" Type="{OFFICE}/officeDocument" Target="word/document.xml"/><Relationship Id="core" Type="http://schemas.openxmlformats.org/package/2006/relationships/metadata/core-properties" Target="docProps/core.xml"/></Relationships>',
            "docProps/core.xml": f'{TOP}<cp:coreProperties xmlns:cp="http://schemas.openxmlformats.org/package/2006/metadata/core-properties" xmlns:dc="http://purl.org/dc/elements/1.1/" xmlns:dcterms="http://purl.org/dc/terms/" xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance">'
            f'<dc:title>{esc(self.title)}</dc:title><dc:creator>DaoPaperDownload</dc:creator>{f"<dc:identifier>DaoPaperDownload:{esc(self.mark)}</dc:identifier>" if self.mark else ""}<dcterms:created xsi:type="dcterms:W3CDTF">{now}</dcterms:created><dcterms:modified xsi:type="dcterms:W3CDTF">{now}</dcterms:modified></cp:coreProperties>',
            "word/document.xml": f'{TOP}<w:document {W}><w:body>{"".join(self.body)}<w:sectPr><w:headerReference w:type="default" r:id="top"/><w:footerReference w:type="default" r:id="foot"/><w:pgSz w:w="11906" w:h="16838"/><w:pgMar w:top="1474" w:right="1134" w:bottom="1134" w:left="1134" w:header="510" w:footer="567" w:gutter="0"/></w:sectPr></w:body></w:document>',
            "word/styles.xml": styles,
            "word/settings.xml": f'{TOP}<w:settings {W}><w:zoom w:percent="100"/><w:compat><w:compatSetting w:name="compatibilityMode" w:uri="http://schemas.microsoft.com/office/word" w:val="15"/></w:compat></w:settings>',
            "word/footer1.xml": f'{TOP}<w:ftr {W}><w:p><w:pPr><w:jc w:val="center"/></w:pPr>{word("第 ")}{field("PAGE")}{word(" 页，共 ")}{field("NUMPAGES")}{word(" 页")}</w:p></w:ftr>',
            "word/header1.xml": f'{TOP}<w:hdr {W}><w:p><w:pPr><w:pBdr><w:bottom w:val="single" w:sz="4" w:space="4" w:color="{RULE}"/></w:pBdr><w:textAlignment w:val="center"/></w:pPr>{self.face(0.9, 2)}{word("  " * bool(self.png) + esc(self.top))}</w:p></w:hdr>',
            "word/_rels/header1.xml.rels": f'{TOP}<Relationships xmlns="{REL}">{face}</Relationships>',
            **({"word/media/creator.png": self.png} if self.png else {}), **({"word/media/praise.jpg": self.jpg} if self.jpg else {}),
            "word/_rels/document.xml.rels": f'{TOP}<Relationships xmlns="{REL}">' + "".join(f'<Relationship Id="{i}" Type="{OFFICE}/{t}" Target="{f}"/>' for i, t, f in (("styles", "styles", "styles.xml"), ("settings", "settings", "settings.xml"), ("foot", "footer", "footer1.xml"), ("top", "header", "header1.xml"))) + face + (f'<Relationship Id="praise" Type="{OFFICE}/image" Target="media/praise.jpg"/>' if self.jpg else "")
            + "".join(f'<Relationship Id="link{i}" Type="{OFFICE}/hyperlink" Target="{esc(u)}" TargetMode="External"/>' for i, u in enumerate(self.links, 1)) + "</Relationships>"}

    def save(self, path):
        """存盘，返回真正存成的文件。用户正用 Word 开着旧的那份：另存成「……（新）.docx」，不耽误事；下次能写了再把它收掉。"""
        new, P = path[:-5] + "（新）.docx", self.parts()
        for q in (path, new, path[:-5] + time.strftime("_%H%M%S.docx")):
            tmp = f"{q}.{os.getpid()}.tmp"
            try:
                with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as z:
                    for name, xml in P.items():
                        z.writestr(name, xml if isinstance(xml, bytes) else xml.encode("utf-8"))
                os.replace(tmp, q)
            except OSError:
                rm(tmp)
                continue
            if q == path and os.path.isfile(new):
                rm(new)
            return q
        return ""
