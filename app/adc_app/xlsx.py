"""Small OOXML writer: text is always a string, never an executable formula."""
from io import BytesIO
from decimal import Decimal
from zipfile import ZipFile, ZIP_DEFLATED
from xml.etree.ElementTree import Element, SubElement, tostring
import re

NS = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
REL = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"


def xml(element):
    return tostring(element, encoding="utf-8", xml_declaration=True)


def column(n):
    result = ""
    while n:
        n, r = divmod(n-1, 26)
        result = chr(65+r) + result
    return result


def workbook(sheets):
    out = BytesIO()
    with ZipFile(out, "w", ZIP_DEFLATED) as z:
        types = Element("Types", xmlns="http://schemas.openxmlformats.org/package/2006/content-types")
        for ext, mime in [("rels", "application/vnd.openxmlformats-package.relationships+xml"), ("xml", "application/xml")]:
            SubElement(types, "Default", Extension=ext, ContentType=mime)
        for name, mime in [("workbook", "sheet.main"), ("styles", "styles")]:
            SubElement(types, "Override", PartName=f"/xl/{name}.xml", ContentType=f"application/vnd.openxmlformats-officedocument.spreadsheetml.{mime}+xml")
        book = Element("workbook", xmlns=NS, attrib={"xmlns:r": REL})
        nodes = SubElement(book, "sheets")
        rels = Element("Relationships", xmlns="http://schemas.openxmlformats.org/package/2006/relationships")
        for i, (name, data) in enumerate(sheets, 1):
            SubElement(nodes, "sheet", name=name, sheetId=str(i), attrib={"r:id": f"rId{i}"})
            SubElement(rels, "Relationship", Id=f"rId{i}", Type=REL+"/worksheet", Target=f"worksheets/sheet{i}.xml")
            SubElement(types, "Override", PartName=f"/xl/worksheets/sheet{i}.xml", ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml")
            sheet = Element("worksheet", xmlns=NS)
            views = SubElement(sheet, "sheetViews")
            view = SubElement(views, "sheetView", workbookViewId="0")
            SubElement(view, "pane", ySplit="1", topLeftCell="A2", activePane="bottomLeft", state="frozen")
            cols = SubElement(sheet, "cols")
            width = max((len(row) for row in data), default=1)
            SubElement(cols, "col", min="1", max=str(width), width="23", customWidth="1")
            body = SubElement(sheet, "sheetData")
            for r, values in enumerate(data, 1):
                row = SubElement(body, "row", r=str(r))
                for n, value in enumerate(values, 1):
                    attr = {"r": column(n)+str(r)}
                    if r == 1: attr["s"] = "1"
                    if isinstance(value, (int, float, Decimal)) and not isinstance(value, bool):
                        if isinstance(value, Decimal): attr["s"] = "2"
                        cell = SubElement(row, "c", **attr)
                        SubElement(cell, "v").text = str(value)
                    else:
                        cell = SubElement(row, "c", t="inlineStr", **attr)
                        text = "待核" if value is None else str(value)
                        text = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", "", text)[:32767]
                        SubElement(SubElement(cell, "is"), "t", attrib={"xml:space":"preserve"}).text = text
            if data: SubElement(sheet, "autoFilter", ref=f"A1:{column(width)}{len(data)}")
            z.writestr(f"xl/worksheets/sheet{i}.xml", xml(sheet))
        SubElement(rels, "Relationship", Id="styles", Type=REL+"/styles", Target="styles.xml")
        z.writestr("[Content_Types].xml", xml(types))
        z.writestr("xl/workbook.xml", xml(book))
        z.writestr("xl/_rels/workbook.xml.rels", xml(rels))
        z.writestr("_rels/.rels", '<?xml version="1.0" encoding="UTF-8"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="book" Type="'+REL+'/officeDocument" Target="xl/workbook.xml"/></Relationships>')
        z.writestr("xl/styles.xml", '<?xml version="1.0" encoding="UTF-8"?><styleSheet xmlns="'+NS+'"><fonts count="2"><font><sz val="11"/><name val="Microsoft YaHei"/></font><font><b/><sz val="11"/><name val="Microsoft YaHei"/></font></fonts><fills count="2"><fill><patternFill patternType="none"/></fill><fill><patternFill patternType="gray125"/></fill></fills><borders count="1"><border/></borders><cellStyleXfs count="1"><xf/></cellStyleXfs><cellXfs count="3"><xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0"/><xf numFmtId="0" fontId="1" fillId="0" borderId="0" xfId="0" applyFont="1"/><xf numFmtId="4" fontId="0" fillId="0" borderId="0" xfId="0" applyNumberFormat="1"/></cellXfs><cellStyles count="1"><cellStyle name="Normal" xfId="0" builtinId="0"/></cellStyles></styleSheet>')
    return out.getvalue()
