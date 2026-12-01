"""Tiny .docx writer on the standard library only (no python-docx).

Shared by make_pricing_docx.py and make_hld_docx.py. Supports: title, Heading1,
paragraphs with **bold**, bullet / numbered lists, bordered tables with a shaded
header row, and a one-row "flow strip" (boxes joined by arrows).
"""
import re
import zipfile
from xml.sax.saxutils import escape

BLUE = "1F3864"
GREY = "595959"
BORDER = "BFBFBF"
HEAD_FILL = "DCE6F1"
TOTAL_FILL = "F2F2F2"

BULLET, NUMBERED = 1, 2


def runs(text, size=None, color=None, bold_all=False):
    """Text with **bold** segments -> w:r elements. A newline becomes a line break."""
    out = []
    for i, part in enumerate(re.split(r"\*\*(.+?)\*\*", text)):
        if not part:
            continue
        bold = bold_all or i % 2 == 1
        rpr = ""
        if bold:
            rpr += "<w:b/>"
        if color:
            rpr += f'<w:color w:val="{color}"/>'
        if size:
            rpr += f'<w:sz w:val="{size}"/><w:szCs w:val="{size}"/>'
        rpr = f"<w:rPr>{rpr}</w:rPr>" if rpr else ""
        lines = part.split("\n")
        body = '<w:br/>'.join(f'<w:t xml:space="preserve">{escape(l)}</w:t>' for l in lines)
        out.append(f"<w:r>{rpr}{body}</w:r>")
    return "".join(out)


def p(text, style=None, size=None, color=None, after=None, num=None, align=None, bold=False):
    ppr = ""
    if style:
        ppr += f'<w:pStyle w:val="{style}"/>'
    if num:
        ppr += f'<w:numPr><w:ilvl w:val="0"/><w:numId w:val="{num}"/></w:numPr>'
    if after is not None:
        ppr += f'<w:spacing w:after="{after}"/>'
    if align:
        ppr += f'<w:jc w:val="{align}"/>'
    return f"<w:p><w:pPr>{ppr}</w:pPr>{runs(text, size, color, bold)}</w:p>"


def _border(val="single"):
    b = f'w:val="{val}" w:sz="4" w:space="0" w:color="{BORDER}"'
    return f"<w:top {b}/><w:left {b}/><w:bottom {b}/><w:right {b}/>"


def table(rows, widths, total_rows=(), size=20):
    """rows[0] = header. widths in twips. total_rows = indexes shaded grey."""
    grid = "".join(f'<w:gridCol w:w="{w}"/>' for w in widths)
    b = f'w:val="single" w:sz="4" w:space="0" w:color="{BORDER}"'
    xml = [f'<w:tbl><w:tblPr><w:tblW w:w="{sum(widths)}" w:type="dxa"/>'
           f"<w:tblBorders>{_border()}<w:insideH {b}/><w:insideV {b}/></w:tblBorders>"
           '<w:tblCellMar><w:top w:w="70" w:type="dxa"/><w:left w:w="110" w:type="dxa"/>'
           '<w:bottom w:w="70" w:type="dxa"/><w:right w:w="110" w:type="dxa"/></w:tblCellMar>'
           f"</w:tblPr><w:tblGrid>{grid}</w:tblGrid>"]
    for r, row in enumerate(rows):
        head = r == 0
        fill = HEAD_FILL if head else (TOTAL_FILL if r in total_rows else None)
        trpr = "<w:trPr><w:tblHeader/><w:cantSplit/></w:trPr>" if head else "<w:trPr><w:cantSplit/></w:trPr>"
        xml.append(f"<w:tr>{trpr}")
        for c, cell in enumerate(row):
            shd = f'<w:shd w:val="clear" w:color="auto" w:fill="{fill}"/>' if fill else ""
            xml.append(f'<w:tc><w:tcPr><w:tcW w:w="{widths[c]}" w:type="dxa"/>{shd}</w:tcPr>'
                       f'<w:p><w:pPr><w:spacing w:after="0"/></w:pPr>'
                       f"{runs(cell, size=size, color=BLUE if head else None, bold_all=head)}</w:p></w:tc>")
        xml.append("</w:tr>")
    xml.append("</w:tbl>")
    xml.append(p("", after=60))
    return "".join(xml)


def flow(items, box_w=1140, arrow_w=210, size=18):
    """One-row strip: [box] → [box] → … Boxes shaded and bordered, arrows plain."""
    cells, widths = [], []
    for i, item in enumerate(items):
        if i:
            widths.append(arrow_w)
            cells.append('<w:tc><w:tcPr><w:tcW w:w="%d" w:type="dxa"/><w:vAlign w:val="center"/></w:tcPr>'
                         '<w:p><w:pPr><w:spacing w:after="0"/><w:jc w:val="center"/></w:pPr>%s</w:p></w:tc>'
                         % (arrow_w, runs("→", size=24, color=GREY)))
        widths.append(box_w)
        cells.append(f'<w:tc><w:tcPr><w:tcW w:w="{box_w}" w:type="dxa"/>'
                     f"<w:tcBorders>{_border()}</w:tcBorders>"
                     f'<w:shd w:val="clear" w:color="auto" w:fill="{HEAD_FILL}"/><w:vAlign w:val="center"/></w:tcPr>'
                     '<w:p><w:pPr><w:spacing w:after="0"/><w:jc w:val="center"/></w:pPr>'
                     f"{runs(item, size=size, color=BLUE, bold_all=True)}</w:p></w:tc>")
    grid = "".join(f'<w:gridCol w:w="{w}"/>' for w in widths)
    return (f'<w:tbl><w:tblPr><w:tblW w:w="{sum(widths)}" w:type="dxa"/><w:jc w:val="center"/>'
            '<w:tblCellMar><w:top w:w="90" w:type="dxa"/><w:left w:w="40" w:type="dxa"/>'
            '<w:bottom w:w="90" w:type="dxa"/><w:right w:w="40" w:type="dxa"/></w:tblCellMar>'
            f'</w:tblPr><w:tblGrid>{grid}</w:tblGrid><w:tr><w:trPr><w:trHeight w:val="620"/></w:trPr>'
            + "".join(cells) + "</w:tr></w:tbl>" + p("", after=60))


NS = ('xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main" '
      'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"')

_STYLES = f'''<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<w:styles {NS}>
 <w:docDefaults>
  <w:rPrDefault><w:rPr><w:rFonts w:ascii="Calibri" w:hAnsi="Calibri" w:eastAsia="Calibri" w:cs="Calibri"/>
   <w:sz w:val="22"/><w:szCs w:val="22"/><w:lang w:val="en-GB"/></w:rPr></w:rPrDefault>
  <w:pPrDefault><w:pPr><w:spacing w:after="120" w:line="276" w:lineRule="auto"/></w:pPr></w:pPrDefault>
 </w:docDefaults>
 <w:style w:type="paragraph" w:default="1" w:styleId="Normal"><w:name w:val="Normal"/><w:qFormat/></w:style>
 <w:style w:type="paragraph" w:styleId="Title"><w:name w:val="Title"/><w:basedOn w:val="Normal"/><w:qFormat/>
  <w:pPr><w:spacing w:after="60"/></w:pPr>
  <w:rPr><w:b/><w:color w:val="{BLUE}"/><w:sz w:val="40"/><w:szCs w:val="40"/></w:rPr></w:style>
 <w:style w:type="paragraph" w:styleId="Heading1"><w:name w:val="heading 1"/><w:basedOn w:val="Normal"/><w:next w:val="Normal"/><w:qFormat/>
  <w:pPr><w:keepNext/><w:spacing w:before="320" w:after="100"/>
   <w:pBdr><w:bottom w:val="single" w:sz="6" w:space="2" w:color="{HEAD_FILL}"/></w:pBdr><w:outlineLvl w:val="0"/></w:pPr>
  <w:rPr><w:b/><w:color w:val="{BLUE}"/><w:sz w:val="28"/><w:szCs w:val="28"/></w:rPr></w:style>
</w:styles>'''

_NUMBERING = f'''<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<w:numbering {NS}>
 <w:abstractNum w:abstractNumId="0"><w:multiLevelType w:val="singleLevel"/>
  <w:lvl w:ilvl="0"><w:start w:val="1"/><w:numFmt w:val="bullet"/><w:lvlText w:val="•"/><w:lvlJc w:val="left"/>
   <w:pPr><w:ind w:left="360" w:hanging="360"/></w:pPr></w:lvl></w:abstractNum>
 <w:abstractNum w:abstractNumId="1"><w:multiLevelType w:val="singleLevel"/>
  <w:lvl w:ilvl="0"><w:start w:val="1"/><w:numFmt w:val="decimal"/><w:lvlText w:val="%1."/><w:lvlJc w:val="left"/>
   <w:pPr><w:ind w:left="360" w:hanging="360"/></w:pPr></w:lvl></w:abstractNum>
 <w:num w:numId="1"><w:abstractNumId w:val="0"/></w:num>
 <w:num w:numId="2"><w:abstractNumId w:val="1"/></w:num>
</w:numbering>'''

_CONTENT_TYPES = '''<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">
 <Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>
 <Default Extension="xml" ContentType="application/xml"/>
 <Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>
 <Override PartName="/word/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.styles+xml"/>
 <Override PartName="/word/numbering.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.numbering+xml"/>
 <Override PartName="/docProps/core.xml" ContentType="application/vnd.openxmlformats-package.core-properties+xml"/>
</Types>'''

_RELS = '''<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
 <Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/>
 <Relationship Id="rId2" Type="http://schemas.openxmlformats.org/package/2006/relationships/metadata/core-properties" Target="docProps/core.xml"/>
</Relationships>'''

_DOC_RELS = '''<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
 <Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/>
 <Relationship Id="rId2" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/numbering" Target="numbering.xml"/>
</Relationships>'''


def save(body, out, title, created="2026-12-01T00:00:00Z"):
    """Write the body (list of XML strings) as an A4 .docx at `out`."""
    document = (f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?><w:document {NS}><w:body>'
                + "".join(body) +
                '<w:sectPr><w:pgSz w:w="11906" w:h="16838"/>'
                '<w:pgMar w:top="1300" w:right="1300" w:bottom="1300" w:left="1300" w:header="708" w:footer="708" w:gutter="0"/>'
                "</w:sectPr></w:body></w:document>")
    core = f'''<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<cp:coreProperties xmlns:cp="http://schemas.openxmlformats.org/package/2006/metadata/core-properties"
 xmlns:dc="http://purl.org/dc/elements/1.1/" xmlns:dcterms="http://purl.org/dc/terms/"
 xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance">
 <dc:title>{escape(title)}</dc:title>
 <dcterms:created xsi:type="dcterms:W3CDTF">{created}</dcterms:created>
</cp:coreProperties>'''
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml", _CONTENT_TYPES)
        z.writestr("_rels/.rels", _RELS)
        z.writestr("word/document.xml", document)
        z.writestr("word/_rels/document.xml.rels", _DOC_RELS)
        z.writestr("word/styles.xml", _STYLES)
        z.writestr("word/numbering.xml", _NUMBERING)
        z.writestr("docProps/core.xml", core)
    print("wrote", out)
