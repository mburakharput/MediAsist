"""Safe rich subtitle drawing in the video viewport, without loading HTML assets."""
import html
from html.parser import HTMLParser
import re
from PySide6 import QtCore as C,QtGui as G
from AltyaziBicimIslemleri import POSITION


class SafeMarkup(HTMLParser):
    def __init__(self):super().__init__(convert_charrefs=True);self.parts=[];self.open=[]
    def handle_data(self,text):self.parts.append(html.escape(text).replace('\n','<br/>'))
    def handle_starttag(self,tag,attrs):
        if tag=='br':self.parts.append('<br/>');return
        if tag in ('i','b','u','s'):
            self.parts.append('<'+tag+'>');self.open.append((tag,tag));return
        if tag=='font':
            attrs=dict(attrs);styles=[]
            if re.fullmatch('#[0-9a-fA-F]{6}',attrs.get('color','')):styles.append('color:'+attrs['color'])
            face=attrs.get('face','')
            if face and re.fullmatch(r'[\w .-]{1,80}',face):styles.append('font-family:'+face)
            size=attrs.get('size','')
            if size.isdigit() and 8<=int(size)<=300:styles.append('font-size:'+size+'px')
            self.parts.append('<span style="'+html.escape(';'.join(styles),quote=True)+'">');self.open.append((tag,'span'))
    def handle_endtag(self,tag):
        if self.open and self.open[-1][0]==tag:self.parts.append('</'+self.open.pop()[1]+'>')
    def result(self):
        return ''.join(self.parts)+''.join('</'+closing+'>' for _,closing in reversed(self.open))


def rich_text(text, scale=1):
    parser=SafeMarkup();parser.feed(POSITION.sub('',text));parser.close();return re.sub(r"font-size:(\d+)px", lambda m: "font-size:"+str(max(1,round(int(m[1])*scale)))+"px", parser.result())


def cue_alignment(text,options):
    if options.get('alignment'):return int(options['alignment'])
    match=POSITION.search(text)
    return int(match.group()[4]) if match else 2


def placement(rect,width,height,alignment,options,elapsed,duration):
    column=(alignment-1)%3;row=(alignment-1)//3
    if options.get('placement','normal') in ('fixed','move'):
        x=options.get('x',0);y=options.get('y',0)
        if options.get('placement')=='move':
            fraction=min(1,max(0,elapsed/max(1,duration)))
            x+=(options.get('x2',x)-x)*fraction;y+=(options.get('y2',y)-y)*fraction
        ax=rect.left()+x/max(1,options.get('width',1920))*rect.width()
        ay=rect.top()+y/max(1,options.get('height',1080))*rect.height()
    else:
        margin=max(4,rect.height()*.035)
        ax=(rect.left()+margin,rect.center().x(),rect.right()-margin)[column]
        ay=(rect.bottom()-margin,rect.center().y(),rect.top()+margin)[row]
    x=ax-(0,width/2,width)[column]
    y=ay-(height,height/2,0)[row]
    opacity=1.0
    if options.get('fade_in',0)>0:opacity=min(opacity,max(0,elapsed/options['fade_in']))
    if options.get('fade_out',0)>0:opacity=min(opacity,max(0,(duration-elapsed)/options['fade_out']))
    return C.QRectF(x,y,width,height),C.QPointF(ax,ay),opacity


class SubtitlePainter:
    def __init__(self):self.cache={}
    def document(self,text,options,rect,alignment):
        scale=max(0.42,rect.height()/max(1,options.get('height',1080)))
        # Accessibility preferences affect only the on-screen preview.
        app=G.QGuiApplication.instance()
        factor={'Normal':1.0,'Büyük':1.2,'Çok büyük':1.45}.get(app.property('subtitle_preview_size') if app else None,1.0)
        scale*=factor
        key=(text,tuple(sorted(options.items())),round(rect.width(),2),round(rect.height(),2),alignment, G.QGuiApplication.instance().property('subtitle_preview_size') if G.QGuiApplication.instance() else None, G.QGuiApplication.instance().property('subtitle_preview_contrast') if G.QGuiApplication.instance() else None)
        if key in self.cache:return self.cache[key]
        document=G.QTextDocument();document.setDocumentMargin(0)
        font=G.QFont(options.get('font','Arial'));font.setPixelSize(max(1,round(options.get('size',48)*scale)))
        document.setDefaultFont(font)
        foreground=options.get('color','#ffffff')
        if not re.fullmatch('#[0-9a-fA-F]{6}',foreground):foreground='#ffffff'
        document.setDefaultStyleSheet('body {color:'+foreground+';}')
        document.setHtml('<body>'+rich_text(text,scale)+'</body>')
        cursor=G.QTextCursor(document);cursor.select(G.QTextCursor.SelectionType.Document)
        block=G.QTextBlockFormat();block.setAlignment((C.Qt.AlignmentFlag.AlignLeft,C.Qt.AlignmentFlag.AlignHCenter,C.Qt.AlignmentFlag.AlignRight)[(alignment-1)%3]);cursor.mergeBlockFormat(block)
        fmt=G.QTextCharFormat();outline=G.QPen(G.QColor(options.get('border_color','#000000')))
        contrast=app.property('subtitle_preview_contrast') if app else None
        if contrast is False:outline.setStyle(C.Qt.PenStyle.NoPen)
        else:outline.setWidthF(max(1.0,options.get('outline',2)*scale))
        outline.setJoinStyle(C.Qt.PenJoinStyle.RoundJoin)
        fmt.setTextOutline(outline if options.get('outline',2)>0 else G.QPen(C.Qt.PenStyle.NoPen));cursor.mergeCharFormat(fmt)
        document.setTextWidth(max(10,rect.width()*.92))
        document.setTextWidth(min(rect.width()*.92,max(1,document.idealWidth())))
        shadow=document.clone();cursor=G.QTextCursor(shadow);cursor.select(G.QTextCursor.SelectionType.Document)
        fmt=G.QTextCharFormat();fmt.setForeground(G.QColor('#000000'));fmt.setTextOutline(outline);cursor.mergeCharFormat(fmt)
        if len(self.cache)>128:self.cache.clear()
        result=(document,shadow,scale);self.cache[key]=result;return result
    def draw(self,painter,rect,entries,position):
        offsets={}
        for cue,options in entries:
            alignment=cue_alignment(cue['text'],options)
            doc,shadow,scale=self.document(cue['text'],options,rect,alignment)
            box,anchor,opacity=placement(rect,doc.size().width(),doc.size().height(),alignment,options,position-cue['start'],cue['end']-cue['start'])
            if options.get('placement','normal')=='normal':
                amount=offsets.get(alignment,0);direction=-1 if alignment<=3 else 1
                box.translate(0,amount*direction);anchor.setY(anchor.y()+amount*direction)
                offsets[alignment]=amount+box.height()+max(2,4*scale)
            painter.save();painter.setClipRect(rect);painter.setOpacity(min(1,max(0,opacity)))
            rotation=options.get('rotation',0)
            painter.translate(anchor);painter.rotate(-rotation);painter.translate(box.topLeft()-anchor)
            if options.get('shadow',1)>0:
                painter.save();delta=options.get('shadow',1)*scale;painter.translate(delta,delta);shadow.drawContents(painter);painter.restore()
            doc.drawContents(painter);painter.restore()
