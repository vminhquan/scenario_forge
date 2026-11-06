"""Build a Word companion from product Markdown with TNR 13 and justified text.

Supported blocks: headings, paragraphs, lists, tables, local PNG figures, and
<!-- toc -->. Markdown remains the canonical content; rendering is a separate gate.
"""
from pathlib import Path
import argparse
import re
from docx import Document
from docx.shared import Cm, Pt, RGBColor
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.enum.table import WD_TABLE_ALIGNMENT, WD_CELL_VERTICAL_ALIGNMENT
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.opc.constants import RELATIONSHIP_TYPE as RT
from PIL import Image

def font(run, bold=False, italic=False):
    run.font.name='Times New Roman'; run.font.size=Pt(13)
    run.font.color.rgb=RGBColor(0,0,0); run.bold=bold; run.italic=italic
    rpr=run._element.get_or_add_rPr()
    rf=rpr.find(qn('w:rFonts'))
    if rf is None: rf=OxmlElement('w:rFonts');rpr.insert(0,rf)
    for a in ('ascii','hAnsi','eastAsia','cs'):rf.set(qn('w:'+a),'Times New Roman')

def inline(p,text):
    pattern=r'(\*\*.+?\*\*|`[^`]+`|\[[^\]]+\]\([^)]+\))'
    for part in re.split(pattern,text):
        if not part:continue
        link=re.fullmatch(r'\[([^\]]+)\]\(([^)]+)\)',part)
        if link:
            h=OxmlElement('w:hyperlink');h.set(qn('r:id'),p.part.relate_to(link[2],RT.HYPERLINK,is_external=True))
            r=OxmlElement('w:r');pr=OxmlElement('w:rPr')
            rf=OxmlElement('w:rFonts')
            for a in ('ascii','hAnsi','eastAsia','cs'):rf.set(qn('w:'+a),'Times New Roman')
            pr.append(rf);sz=OxmlElement('w:sz');sz.set(qn('w:val'),'26');pr.append(sz)
            color=OxmlElement('w:color');color.set(qn('w:val'),'245B86');pr.append(color)
            r.append(pr);t=OxmlElement('w:t');t.text=link[1];r.append(t);h.append(r);p._p.append(h)
        else:
            b=part.startswith('**'); code=part.startswith('`')
            run=p.add_run(part[2:-2] if b else part[1:-1] if code else part);font(run,b)

def paragraph(doc,text='',style=None):
    p=doc.add_paragraph(style=style);p.alignment=WD_ALIGN_PARAGRAPH.JUSTIFY
    inline(p,text)
    if style and (style.startswith('Heading') or style=='Title'):
        for run in p.runs:run.bold=True
    return p

def field(p,code):
    r=p.add_run();font(r)
    for tag,txt in [('begin',None),(None,code),('end',None)]:
        e=OxmlElement('w:fldChar' if tag else 'w:instrText')
        if tag:e.set(qn('w:fldCharType'),tag)
        else:e.set(qn('xml:space'),'preserve');e.text=txt
        r._r.append(e)

def build(src,out,asset_root=None):
    src=Path(src);out=Path(out);doc=Document();sec=doc.sections[0]
    sec.page_width=Cm(21);sec.page_height=Cm(29.7)
    sec.top_margin=Cm(1.8);sec.bottom_margin=Cm(1.8)
    sec.left_margin=Cm(2.1);sec.right_margin=Cm(2.1)
    sec.header_distance=Cm(.8);sec.footer_distance=Cm(.8)
    for s in doc.styles:
        if s.type==1:
            s.font.name='Times New Roman';s.font.size=Pt(13);s.font.color.rgb=RGBColor(0,0,0)
            s.paragraph_format.alignment=WD_ALIGN_PARAGRAPH.JUSTIFY
            s.paragraph_format.line_spacing=1.08;s.paragraph_format.space_after=Pt(6)
            for border in s._element.xpath('./w:pPr/w:pBdr'):border.getparent().remove(border)
    for n in ['Title','Subtitle','Heading 1','Heading 2','Heading 3']:
        s=doc.styles[n];s.font.bold=n!='Subtitle';s.paragraph_format.space_before=Pt(10)
        s.paragraph_format.keep_with_next=True
    for p,text in [(sec.header.paragraphs[0],'Scenario Forge RAV-03 · P-065'),(sec.footer.paragraphs[0],'')]:
        p.alignment=WD_ALIGN_PARAGRAPH.RIGHT
        if text:font(p.add_run(text))
    foot=sec.footer.paragraphs[0];font(foot.add_run('Trang '));field(foot,' PAGE ');font(foot.add_run(' / '));field(foot,' NUMPAGES ')
    lines=src.read_text(encoding='utf-8').splitlines();i=0
    while i<len(lines):
        line=lines[i].strip();i+=1
        if not line:continue
        if line=='<!-- toc -->':
            doc.add_page_break();paragraph(doc,'Mục lục','Title')
            field(paragraph(doc),' TOC \\o "1-2" \\h \\z \\u ');doc.add_page_break();continue
        if line.startswith('<!--'):continue
        img=re.fullmatch(r'!\[([^\]]*)\]\(([^)]+)\)',line)
        if img:
            path=(Path(asset_root) if asset_root else src.parent)/img[2]
            if not path.is_file():raise FileNotFoundError(path)
            w,h=Image.open(path).size
            wc=min(16.7,21.7*w/h)
            p=paragraph(doc);p.paragraph_format.keep_with_next=True
            p.add_run().add_picture(str(path),width=Cm(wc))
            p.alignment=WD_ALIGN_PARAGRAPH.CENTER
            p=paragraph(doc,img[1]);p.alignment=WD_ALIGN_PARAGRAPH.CENTER
            for run in p.runs:run.italic=True
            continue
        if line.startswith('|'):
            rows=[line]
            while i<len(lines) and lines[i].strip().startswith('|'):rows.append(lines[i].strip());i+=1
            cells=[[c.strip() for c in r.strip('|').split('|')] for r in rows]
            cells=[r for r in cells if not all(re.fullmatch(r':?-+:?',c) for c in r)]
            n=len(cells[0]);t=doc.add_table(rows=0,cols=n);t.autofit=False;t.alignment=WD_TABLE_ALIGNMENT.CENTER
            widths=([.3,.7] if n==2 else [.5,.25,.25] if 'Thao tác' in cells[0][0] else [.18,.2,.62] if n==3 else [1/n]*n)
            for col,wc in zip(t.columns,widths):col.width=Cm(16.7*wc)
            pr=t._tbl.tblPr;b=OxmlElement('w:tblBorders')
            for name in ('top','left','bottom','right','insideH','insideV'):
                e=OxmlElement('w:'+name);e.set(qn('w:val'),'single');e.set(qn('w:sz'),'4');e.set(qn('w:color'),'B6C3CF');b.append(e)
            pr.append(b)
            for ri,row in enumerate(cells):
                added=t.add_row();tr=added._tr.get_or_add_trPr();tr.append(OxmlElement('w:cantSplit'))
                if ri==0:tr.append(OxmlElement('w:tblHeader'))
                for ci,val in enumerate(row):
                    c=added.cells[ci];c.width=Cm(16.7*widths[ci]);c.vertical_alignment=WD_CELL_VERTICAL_ALIGNMENT.CENTER
                    p=c.paragraphs[0];p.alignment=WD_ALIGN_PARAGRAPH.JUSTIFY
                    p.paragraph_format.space_before=Pt(3);p.paragraph_format.space_after=Pt(3);inline(p,val)
                    if ri==0:
                        shade=OxmlElement('w:shd');shade.set(qn('w:fill'),'E9F0F6');c._tc.get_or_add_tcPr().append(shade)
                        for run in p.runs:run.bold=True
            paragraph(doc).paragraph_format.space_after=Pt(0);continue
        heading=re.match(r'^(#{1,4}) (.*)',line)
        if heading:
            level=len(heading[1]);style='Title' if level==1 else 'Heading '+str(level-1)
            p=paragraph(doc,heading[2],style)
            continue
        bullet=re.match(r'^(- |\d+\. )(.*)',line)
        if bullet:paragraph(doc,bullet[2],'List Bullet' if line.startswith('- ') else 'List Number');continue
        paragraph(doc,line)
    update=OxmlElement('w:updateFields');update.set(qn('w:val'),'true');doc.settings.element.append(update)
    out.parent.mkdir(parents=True,exist_ok=True);doc.save(out)

if __name__=='__main__':
    ap=argparse.ArgumentParser(description=__doc__);ap.add_argument('input',type=Path);ap.add_argument('output',type=Path);ap.add_argument('--asset-root',type=Path)
    a=ap.parse_args();build(a.input,a.output,a.asset_root)
