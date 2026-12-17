#include "LabOptics.h"
#include <QFileInfo>
#include <QImageReader>
#include <QPainter>
#include <QPainterPath>
#include <QQmlEngine>
#include <QQuickWindow>
#include <cmath>

namespace {
constexpr int pad = 10;
qreal read(const QVariantMap &v, const char *key, qreal def) {
    const qreal x = v.value(QString::fromLatin1(key), def).toReal();
    return std::isfinite(x) ? x : def;
}
QColor mix(QColor a, QColor b, qreal u) {
    u = qBound(0., u, 1.);
    return QColor::fromRgbF(a.redF()*(1-u)+b.redF()*u, a.greenF()*(1-u)+b.greenF()*u,
                            a.blueF()*(1-u)+b.blueF()*u);
}
QColor alpha(QColor c, qreal a) { c.setAlphaF(qBound(0., a, 1.)); return c; }
void drawProductionField(QPainter &p, const QRectF &area, bool dark) {
    // A muted mineral-paper backdrop. The proportions are stable under DPI and
    // the single artwork is shared by every transmitting surface in this window.
    QLinearGradient base(80,10,960,640);
    base.setColorAt(0,dark ? "#202735" : "#E5EBF5");
    base.setColorAt(.52,dark ? "#181C29" : "#F0F2F8");
    base.setColorAt(1,dark ? "#201D2B" : "#E8EDF5");
    p.fillRect(area,base);
    QRadialGradient key(QPointF(685,62),720);
    QColor blue(dark ? "#476180" : "#A6C6E4");
    key.setColorAt(0,alpha(blue,dark?.31:.30)); key.setColorAt(.55,alpha(blue,.07));
    key.setColorAt(1,alpha(blue,0.)); p.fillRect(area,key);
    QRadialGradient fill(QPointF(48,550),540);
    QColor violet(dark ? "#564965" : "#B4ACD3");
    fill.setColorAt(0,alpha(violet,dark?.16:.22)); fill.setColorAt(1,alpha(violet,0.));
    p.fillRect(area,fill);

    // A restrained etched weave replaces the test board's saturated ribbons.
    // It provides actual edges to refract under a moving optical component.
    QColor grain(dark ? "#9AB9D5" : "#52789A");
    for (int i=-30; i<52; ++i) {
        const int x=i*29;
        const bool seam=i%5==0;
        p.setPen(QPen(alpha(grain,seam ? (dark?.145:.155) : (dark?.07:.085)),seam?1.15:.65));
        p.drawLine(QPointF(x,0),QPointF(x+427,650));
    }
    for (int i=1; i<19; ++i) {
        const int y=i*36;
        p.setPen(QPen(alpha(grain,i%5==0?(dark?.10:.11):.04),.75));
        p.drawLine(QPointF(0,y),QPointF(1000,y));
    }
}
void drawField(QPainter &p, int mode, bool dark, const QImage &photo) {
    // Unit coordinates keep the procedural test field registered at every window size.
    const QRectF area(0, 0, 1000, 650);
    if (mode == 4) { drawProductionField(p,area,dark); return; }
    if (mode == 0) { p.fillRect(area, dark ? "#212c39" : "#e4ebf2"); return; }
    QLinearGradient sky(75, 15, 910, 570);
    sky.setColorAt(0, dark ? "#13263b" : "#b4d7e9");
    sky.setColorAt(.55, dark ? "#40596a" : "#e9e1d5");
    sky.setColorAt(1, dark ? "#382f41" : "#88babb");
    p.fillRect(area, sky);
    if (mode == 1) return;
    if (mode == 2 && !photo.isNull()) {
        const qreal scale = qMax(area.width()/photo.width(), area.height()/photo.height());
        const QSizeF sz = QSizeF(photo.size()) * scale;
        p.drawImage(QRectF((1000-sz.width())/2, (650-sz.height())/2, sz.width(), sz.height()), photo);
        return;
    }
    if (mode == 2) {
        // A deterministic landscape includes fine, uninterrupted lines for inspecting edge displacement.
        QRadialGradient dawn(698, 174, 294);
        dawn.setColorAt(0, dark ? QColor("#c99777") : QColor("#fff8ce"));
        dawn.setColorAt(1, QColor(245, 196, 140, 0));
        p.fillRect(area, dawn);
        p.setPen(Qt::NoPen);
        p.setBrush(QColor(dark ? "#ffe7b7" : "#fffce5"));
        p.drawEllipse(QPointF(699, 174), 62, 62);
        for (int i = 0; i < 7; ++i) {
            QPainterPath ridge;
            ridge.moveTo(0, 650);
            for (int x = 0; x <= 1000; x += 2) {
                const double y = 200 + 59*i + 71*std::sin(.006*x + 1.7*i) +
                    25*std::cos(.017*x + i) + 8*std::sin(x*.041 + i*5) + 1.6*std::sin(.29*x);
                ridge.lineTo(x, y);
            }
            ridge.lineTo(1000, 650);
            ridge.closeSubpath();
            const auto color = mix(dark ? "#677689" : "#9cbdc1", dark ? "#0b1b2d" : "#174459", i/6.);
            QLinearGradient body(0, 175+i*58, 0, 450+i*58);
            body.setColorAt(0, color); body.setColorAt(1, color.lighter(134));
            p.fillPath(ridge, body);
        }
        return;
    }
    const QColor stroke = dark ? QColor("#bed2db") : QColor("#466477");
    p.setPen(QPen(alpha(stroke,.26),1));
    for (int x = -500; x < 1100; x += 26) p.drawLine(x,0,x+430,650);
    for (int y = 0; y < 650; y += 26) p.drawLine(0,y,1000,y);
    const QColor colors[] = {QColor("#e38b65"), QColor("#397a95"), QColor("#4b9881"), QColor("#dfb95e")};
    for (int i = 0; i < 4; ++i) {
        QPainterPath path;
        path.moveTo(-50, 85+i*123);
        path.cubicTo(320, 555-i*92, 695, -285+i*132, 1050, 260+i*81);
        p.setPen(QPen(alpha(colors[i], dark ? .68 : .84), 21+i*7)); p.drawPath(path);
        p.setPen(QPen(alpha(stroke,.53),1.8)); p.drawPath(path);
    }
    p.setBrush(Qt::NoBrush);
    for (int i=0;i<12;++i) p.drawEllipse(QPointF(750,310), 50+i*13, 50+i*13);
}
}

bool OpticsScene::loadWallpaper(const QUrl &source) {
    QImage photo;
    if (!source.isEmpty()) {
        const auto path = source.toLocalFile();
        const QFileInfo fi(path);
        if (!source.isLocalFile() || !source.host().isEmpty() || !fi.isAbsolute()
            || path.startsWith("//") || path.startsWith("\\\\") || fi.isSymLink()
            || !fi.isFile() || fi.size() > 16*1024*1024) return false;
        QImageReader reader(path);
        reader.setDecideFormatFromContent(true);
        const auto format = reader.format();
        if (format != "jpeg" && format != "png") return false;
        const auto dims = reader.size();
        if (dims.isEmpty() || dims.width() > 8192 || dims.height() > 8192
            || qint64(dims.width())*dims.height() > 12000000) return false;
        reader.setAutoTransform(true);
        reader.setScaledSize(dims.boundedTo(dims.scaled(1920, 1280, Qt::KeepAspectRatio)));
        photo = reader.read();
        if (photo.isNull()) return false;
    }
    selected = source;
    original = photo;
    notice.clear();
    emit wallpaperChanged();
    polish();
    return true;
}
void OpticsScene::setWallpaperStrength(int percent) {
    wallpaperStrength = qBound(10, percent, 45);
    polish();
}
void OpticsScene::configure(int mode, bool dark, const QUrl &source) {
    style = mode; night = dark;
    const auto requested = mode == 2 || mode == 4 ? source : QUrl();
    if (selected != requested && !loadWallpaper(requested)) {
        selected = requested;
        original = {};
        notice = QStringLiteral("无法读取原壁纸，已显示默认背景。请重新选择图片。");
        emit wallpaperChanged();
    }
    polish();
}
void OpticsScene::geometryChange(const QRectF &next, const QRectF &old) {
    QQuickPaintedItem::geometryChange(next,old);
    if (next.size() != old.size()) polish();
}
void OpticsScene::updatePolish() {
    if (!isVisible()) return;
    const qreal factor = qMin(1., 1600./qMax(1.,qMax(width(),height())));
    const QSize size(qMax(1,qRound(width()*factor)), qMax(1,qRound(height()*factor)));
    field = QImage(size, QImage::Format_RGB32);
    if (!field.isNull()) {
        QPainter p(&field);
        p.setRenderHints(QPainter::Antialiasing | QPainter::SmoothPixmapTransform);
        p.save();
        p.scale(size.width()/1000., size.height()/650.);
        drawField(p,style,night,original);
        p.restore();
        if (style == 4 && !original.isNull()) {
            const QSizeF crop = QSizeF(size).scaled(original.size(), Qt::KeepAspectRatio);
            QRectF source(QPointF(), crop);
            source.moveCenter(QRectF(original.rect()).center());
            p.setOpacity(wallpaperStrength / 100.);
            p.drawImage(QRectF(field.rect()), original, source);
        }
    }
    blur = -1; haze = {};
    emit refreshed(); update();
}
const QImage &OpticsScene::sample(int radius) {
    if (radius <= 0 || field.isNull()) return field;
    if (blur != radius) {
        blur = radius;
        // Area downsampling integrates a texel footprint; bilinear enlargement softens block edges.
        const int cell = qMax(2, qRound(radius*field.width()/qMax(width(),1.)));
        const QSize small(qMax(1,field.width()/cell), qMax(1,field.height()/cell));
        haze = field.scaled(small,Qt::IgnoreAspectRatio,Qt::SmoothTransformation)
                    .scaled(field.size(),Qt::IgnoreAspectRatio,Qt::SmoothTransformation);
    }
    return haze.isNull() ? field : haze;
}
void OpticsScene::paint(QPainter *p) {
    p->setRenderHint(QPainter::SmoothPixmapTransform);
    if (!field.isNull()) p->drawImage(boundingRect(),field);
}

OpticsLens::OpticsLens(QQuickItem *parent) : QQuickPaintedItem(parent) {
    connect(this, &QQuickItem::parentChanged, this, &OpticsLens::followParents);
    connect(this, &QQuickItem::visibleChanged, this, [this]{
        if (isVisible()) polish();
        else { cursorFade.stop(); cursorAlpha=0.; cursorOver=false; }
    });
    connect(&cursorFade, &QVariantAnimation::valueChanged, this, [this](const QVariant &value){
        cursorAlpha=value.toReal();
        if (isVisible()) update();
    });
}
void OpticsLens::followParents() {
    for (auto &c : watchers) disconnect(c);
    watchers.clear();
    // mapToItem() alone is not a notifying QML property. Track both ancestor chains,
    // including Flickable content offsets, so the sample remains fixed in scene space.
    QSet<QQuickItem *> seen;
    for (QQuickItem *node : {parentItem(), static_cast<QQuickItem *>(field.data())}) {
        for (auto *item=node; item && !seen.contains(item); item=item->parentItem()) {
            seen.insert(item);
            auto moved = [this]{ polish(); };
            watchers += connect(item, &QQuickItem::xChanged, this, moved);
            watchers += connect(item, &QQuickItem::yChanged, this, moved);
            watchers += connect(item, &QQuickItem::scaleChanged, this, moved);
            watchers += connect(item, &QQuickItem::parentChanged, this, &OpticsLens::followParents);
        }
    }
    if (field) watchers += connect(field, &OpticsScene::refreshed, this, [this]{ polish(); });
    polish();
}
void OpticsLens::configure(QQuickItem *scene, const QVariantMap &values,
                           bool dark, bool plain, bool selected) {
    auto *source = qobject_cast<OpticsScene *>(scene);
    if (field != source) { field=source; followParents(); }
    options=values; night=dark; solid=plain; marked=selected;
    polish();
}
void OpticsLens::illuminate(qreal x, qreal y, qreal press) {
    if (!options.value("clearRibbon").toBool() && !options.value("convexSelection").toBool()) {
        if (px==x && py==y && pressure==press) return;
        px=x; py=y; pressure=press;
    } else {
        const bool inside=x>=0 && y>=0 && isVisible();
        // Keep the last valid center while fading out. Real movement updates the
        // center immediately, without restarting an animation on every hover event.
        if (inside && (x!=px || y!=py)) { px=x; py=y; }
        if (inside!=cursorOver) {
            cursorOver=inside;
            cursorFade.stop();
            const qreal target=inside?1.:0.;
            if (options.value("motion",true).toBool() && isVisible() && cursorAlpha!=target) {
                cursorFade.setDuration(inside?85:160);
                cursorFade.setStartValue(cursorAlpha);
                cursorFade.setEndValue(target);
                cursorFade.setEasingCurve(QEasingCurve::OutCubic);
                cursorFade.start();
            } else cursorAlpha=target;
        }
        pressure=press;
    }
    if (isVisible() && !solid && read(options,"level",2)>1) update();
}
void OpticsLens::geometryChange(const QRectF &next, const QRectF &old) {
    QQuickPaintedItem::geometryChange(next,old);
    polish();
}
void OpticsLens::updatePolish() {
    const qreal w=width()-2*pad, h=height()-2*pad;
    if (w<1 || h<1 || !isVisible()) return;
    const int level=int(read(options,"level",2));
    const int method=int(read(options,"opticalMode",1));
    const bool convex = level>=2 && options.value("convexSelection").toBool();
    const bool clear = level>=2 && (convex || options.value("clearRibbon").toBool());
    const bool extreme = clear && level==3;
    const bool glass = level>=2 && !solid && options.value("glass",true).toBool();
    const bool sceneValid = field && (!options.value("sameWindow").toBool() ||
        (window() && window()==field->window() && field->isVisible() && field->ready()));
    radius=convex ? qMin(w,h)*.5 : qMin(read(options,"radius",16)+(clear?4.:0.), qMin(w,h)*.5);
    beam=QColor(options.value("lightColor","#81adcf").toString());
    base=night?QColor("#1c2531"):QColor("#f8fafc");
    const QColor tint(options.value("tint","#cbdcf0").toString());
    auto origin=QPointF();
    auto bottom=QPointF(w,h);
    if (sceneValid) {
        origin=mapToItem(field,QPointF(pad,pad));
        bottom=mapToItem(field,QPointF(pad+w,pad+h));
    }
    const qreal sx=sceneValid?qMax(1.,field->width()):w;
    const qreal sy=sceneValid?qMax(1.,field->height()):h;
    const qreal distance=std::hypot((origin.x()+bottom.x())*.5-sx*.3,
                                    (origin.y()+bottom.y())*.5-sy*.12);
    lum=(!solid && level && options.value("light",true).toBool()) ?
        read(options,"lightStrength",.38) /
        std::pow(1.+distance/qMax(40.,read(options,"spread",240)),read(options,"decay",1.8)*.65) : 0;
    if (level && !solid) {
        base=mix(base,tint,night?.085:.12);
        base=mix(base,beam,.4*lum+(marked?.16:0));
    }
    panel={};
    qreal coverage=1.;
    qreal backgroundTone=qGray(base.rgb())/255.;
    if (glass && sceneValid) {
        const auto &sharp=field->sample(0);
        // The travelling capsule reads the existing sharp source, not the single
        // blur cache shared by all static controls. Moving never invalidates it.
        const auto &soft=convex ? sharp : field->sample(qRound(read(options,"blur",12)*(clear?(extreme?.18:.34):1.)));
        if (!soft.isNull()) {
            // All static controls retain their original center. The small convex
            // selector uses its own central zoom and a narrow, stronger rim.
            const qreal factor=qMin(convex && extreme ? 1.5 : 1.,
                                    std::sqrt((level==3?550000.:250000.)/(w*h)));
            const int W=qMax(1,qRound(w*factor)), H=qMax(1,qRound(h*factor));
            panel=QImage(W,H,QImage::Format_RGB32);
            const qreal dx=soft.width()/sx, dy=soft.height()/sy;
            const qreal span=qMin(qMin(w,h)*(convex?.23:.48),read(options,"edgeRange",16));
            const qreal depth=read(options,"thickness",.52);
            const qreal strength=method?read(options,"refraction",6)*(.45+depth)
                *(convex?(extreme?1.35:1.08):clear?(extreme?3.0:1.9):1.):0.;
            const qreal zoom=convex ? 1./1.14 : 1.;
            const qreal centerX=(origin.x()+bottom.x())*.5;
            const qreal centerY=(origin.y()+bottom.y())*.5;
            const qreal veil=clear ? qBound(0.,read(options,"opacity",.58)*(extreme?.09:.18),.24) : 0.;
            const QColor neutral=night?QColor("#08101d"):QColor("#f6f9fc");
            const auto keepReadable=[&](QRgb pixel) {
                const qreal tone=qGray(pixel)/255.;
                // Attenuate only tones that compete with the tab labels. Preserve the
                // geometry of the scene; no whole-surface frost or flat white layer.
                const qreal correction=night ? qMax(0.,tone-.46)*1.15 : qMax(0.,.53-tone)*1.15;
                const qreal f=qBound(0.,veil+correction,.72);
                return qRgb(qRound(qRed(pixel)*(1.-f)+neutral.red()*f),
                            qRound(qGreen(pixel)*(1.-f)+neutral.green()*f),
                            qRound(qBlue(pixel)*(1.-f)+neutral.blue()*f));
            };
            auto *s=static_cast<const QImage *>(&soft);
            auto texel=[&](int x,int y,const QImage *src) {
                const auto *line=reinterpret_cast<const QRgb *>(src->constScanLine(qBound(0,y,src->height()-1)));
                return line[qBound(0,x,src->width()-1)];
            };
            auto smooth=[&](qreal x, qreal y, const QImage *src) {
                const int x0=int(std::floor(x)), y0=int(std::floor(y));
                const auto a=texel(x0,y0,src), b=texel(x0+1,y0,src);
                const auto c=texel(x0,y0+1,src), d=texel(x0+1,y0+1,src);
                const qreal k=x-x0, h=y-y0;
                auto channel=[&](int m, int n, int o, int p) {
                    return qRound((m*(1.-k)+n*k)*(1.-h)+(o*(1.-k)+p*k)*h);
                };
                return qRgb(channel(qRed(a),qRed(b),qRed(c),qRed(d)),
                            channel(qGreen(a),qGreen(b),qGreen(c),qGreen(d)),
                            channel(qBlue(a),qBlue(b),qBlue(c),qBlue(d)));
            };
            int light=0, samples=0;
            for (int j=0; j<H && !panel.isNull(); ++j) {
                QRgb *line=reinterpret_cast<QRgb *>(panel.scanLine(j));
                const qreal y=(j+.5)*h/H, v=origin.y()+(bottom.y()-origin.y())*y/h;
                for (int i=0; i<W; ++i) {
                    const qreal x=(i+.5)*w/W, u=origin.x()+(bottom.x()-origin.x())*x/w;
                    const qreal tx=(convex?centerX+(u-centerX)*zoom:u)*dx-(clear?.5:0.);
                    const qreal ty=(convex?centerY+(v-centerY)*zoom:v)*dy-(clear?.5:0.);
                    QRgb value=clear ? smooth(tx,ty,s) : texel(int(tx),int(ty),s);
                    if (strength>0 && qMin(qMin(x,w-x),qMin(y,h-y))<span+radius) {
                        const qreal ax=std::abs(x-w*.5)-w*.5+radius;
                        const qreal ay=std::abs(y-h*.5)-h*.5+radius;
                        const qreal nx=qMax(0.,ax), ny=qMax(0.,ay);
                        const qreal len=std::sqrt(nx*nx+ny*ny);
                        const qreal d=radius-len-qMin(0.,qMax(ax,ay));
                        if (d>=0 && d<span) {
                            const qreal t=1.-d/span;
                            const qreal bend=method==1 ? (clear?t*t*(3.-2.*t):t*t*(2.-t))
                                : t*std::sin(4.35*t-.9);
                            const qreal ox=(len>0?nx/len:(ax>=ay?1.:0.))*(x<w*.5?1.:-1.);
                            const qreal oy=(len>0?ny/len:(ay>ax?1.:0.))*(y<h*.5?1.:-1.);
                            const qreal ix=tx+ox*bend*strength*dx, iy=ty+oy*bend*strength*dy;
                            value=(clear || level==3) ? smooth(ix,iy,s) : texel(qRound(ix),qRound(iy),s);
                            if (convex && extreme) {
                                // Thin spatial dispersion follows actual high contrast
                                // features; no rainbow outline on flat-color scenes.
                                const qreal spread=qMin(.85,strength*.075)*t*t;
                                const auto red=smooth(ix+ox*spread*dx,iy+oy*spread*dy,s);
                                const auto blue=smooth(ix-ox*spread*dx,iy-oy*spread*dy,s);
                                value=qRgb(qRed(red),qGreen(value),qBlue(blue));
                            } else if (level==3 && !convex) {
                                // Restore fine detail only along the refracting boundary.
                                const auto detail=smooth(ix,iy,&sharp);
                                const qreal f=(clear?.85:.6)*t;
                                value=qRgb(qRed(value)+(qRed(detail)-qRed(value))*f,
                                           qGreen(value)+(qGreen(detail)-qGreen(value))*f,
                                           qBlue(value)+(qBlue(detail)-qBlue(value))*f);
                            }
                        }
                    }
                    if (clear) value=keepReadable(value);
                    line[i]=value;
                    if ((i%13)==0 && (j%13)==0) { light+=qGray(value); ++samples; }
                }
            }
            const qreal mean=light/(255.*qMax(1,samples));
            // Constrain the tint to preserve contrast in the requested theme.
            coverage=qBound(.1,read(options,"opacity",.58),1.);
            const qreal floor=night?(mean>.36?1.-.32/mean:0.):(mean<.65?1.-.43/(1.-mean):0.);
            coverage=qMax(coverage,floor);
            if (!panel.isNull()) backgroundTone=clear ? mean : (1.-coverage)*mean + coverage*backgroundTone;
            if (!clear && !panel.isNull()) {
                QPainter fill(&panel);
                fill.fillRect(panel.rect(),alpha(base,coverage));
            }
        }
    }
    const bool lost=glass && panel.isNull();
    if (lost!=fallback) { fallback=lost; emit degradedChanged(); }
    // Keep text anchored to its theme, but move it closer to absolute black/white as the
    // sampled composite approaches grey. Foreground and tint are adjusted together.
    const QColor nextInk=night
        ? mix(QColor("#e1ebf6"),Qt::white,(backgroundTone-.10)*3.4)
        : mix(QColor("#213348"),QColor("#03101e"),(.96-backgroundTone)*3.2);
    if (ink!=nextInk) { ink=nextInk; emit foregroundChanged(); }
    update();
}
void OpticsLens::paint(QPainter *p) {
    const auto rect=boundingRect().adjusted(pad,pad,-pad,-pad);
    if (rect.isEmpty()) return;
    const int level=solid?0:int(read(options,"level",2));
    const bool lit=level && options.value("light",true).toBool();
    const bool glass=level && options.value("glass",true).toBool();
    const bool convex=glass && level>=2 && !panel.isNull() && options.value("convexSelection").toBool();
    const bool clear=convex || (glass && level>=2 && !panel.isNull() && options.value("clearRibbon").toBool());
    const bool extreme=clear && level==3;
    p->setRenderHints(QPainter::Antialiasing | QPainter::SmoothPixmapTransform);
    QPainterPath shape; shape.addRoundedRect(rect,radius,radius);
    if (level) {
        const qreal shade=read(options,"shadow",.35);
        const qreal softness=read(options,"softness",.55);
        const qreal lift=1.+shade*2.;
        for (int i=7;i>0;--i) {
            const qreal halo=i*(.28+.65*softness);
            p->setBrush(alpha(QColor("#092238"),shade*(8-i)*.013));
            p->setPen(Qt::NoPen);
            p->drawRoundedRect(rect.adjusted(-halo,lift-halo,halo,lift+halo),radius+halo,radius+halo);
        }
    }
    p->save(); p->setClipPath(shape);
    if (!panel.isNull() && glass) p->drawImage(rect,panel);
    else p->fillPath(shape,base.isValid()?base:(night?QColor("#1c2531"):QColor("#f8fafc")));
    if (lit && lum>0) {
        QRadialGradient bounce(rect.topLeft(),qMax(40.,read(options,"spread",240)));
        bounce.setColorAt(0,alpha(beam,qMin(.45,lum*(clear?.26:.74)))); bounce.setColorAt(1,alpha(beam,0));
        p->fillRect(rect,bounce);
    }
    const bool hover=(clear?cursorAlpha>0.:px>=0 && py>=0) &&
        level>1 && options.value("highlight",true).toBool();
    const qreal gain=hover?read(options,"dynamic",.52)*read(options,"pointer",.8):0.;
    if (gain>0 && !clear) {
        QRadialGradient spot(px+pad,py+pad,qMax(32.,read(options,"spread",240)*.58));
        const auto glint=mix(beam,Qt::white,.65);
        const qreal peak=gain*(night?.32:.5);
        spot.setColorAt(0,alpha(glint,peak));
        spot.setColorAt(.45,alpha(glint,peak*std::pow(.55,read(options,"decay",1.8))));
        spot.setColorAt(1,alpha(glint,0.));
        p->fillRect(rect,spot);
    }
    if (convex) {
        // A second, raised lens: compact light and dark lobes on the curved
        // shoulders make the rim legible even on perfectly uniform scenes.
        const qreal reflect=read(options,"reflection",.45);
        const qreal shine=read(options,"gloss",.4);
        QLinearGradient body(rect.topLeft(),rect.bottomLeft());
        body.setColorAt(0.,alpha(Qt::white,.23+shine*.43));
        body.setColorAt(.11,alpha(Qt::white,.10+shine*.17));
        body.setColorAt(.41,alpha(Qt::white,night?.09:.16));
        body.setColorAt(.72,alpha(Qt::white,night?.045:.085));
        body.setColorAt(.91,alpha(QColor("#082444"),.07+reflect*.14));
        body.setColorAt(1.,alpha(Qt::white,.18+reflect*.42));
        p->fillRect(rect,body);
        for (int side : {-1,1}) {
            const QPointF pole(rect.center().x()+side*(rect.width()*.5-.7),
                               rect.center().y()+side*rect.height()*.14);
            QRadialGradient caustic(pole,qMax(1.,rect.height()*.31));
            caustic.setColorAt(0.,alpha(QColor("#0d2741"),reflect*.62));
            caustic.setColorAt(.23,alpha(QColor("#122b42"),reflect*.33));
            caustic.setColorAt(.49,alpha(Qt::white,.06+shine*.27));
            caustic.setColorAt(1.,alpha(Qt::white,0.));
            p->fillRect(rect,caustic);
        }
    }
    if (clear) {
        // A broad reflection on the upper lip, softly tapering inside the glass.
        // Paint inside the existing clip; the center and the surrounding UI stay clear.
        const qreal x = rect.left()+rect.width()*.29;
        const qreal width = qMin(270.,rect.width()*.49);
        const qreal depth = rect.height()*.37;
        const auto silver = mix(Qt::white,beam,.12);
        const qreal peak = (night?.29:.25)*read(options,"gloss",.4)/.55
            *(extreme?1.:.76);
        p->save();
        p->translate(x,rect.top()+.8);
        p->scale(width,depth);
        QRadialGradient glint(QPointF(0,0),1.);
        glint.setColorAt(0,alpha(silver,peak));
        glint.setColorAt(.38,alpha(silver,peak*.62));
        glint.setColorAt(.74,alpha(silver,peak*.13));
        glint.setColorAt(1,alpha(silver,0));
        p->fillRect(QRectF(-1,-1,2,2),glint);
        p->restore();
    }
    if (clear && gain>0.) {
        const qreal x=rect.left()+qBound(0.,px,rect.width());
        const qreal y=rect.top()+qBound(0.,py,rect.height());
        const auto reflected=mix(Qt::white,beam,.13);
        const qreal peak=cursorAlpha*qBound(0.,gain*(extreme?1.35:1.12),.51);
        p->save();
        p->translate(x,y);
        p->scale(qBound(40.,rect.width()*.18,90.),qBound(12.,rect.height()*.66,28.));
        QRadialGradient pooled(QPointF(0,0),1.);
        pooled.setColorAt(0,alpha(reflected,peak));
        pooled.setColorAt(.37,alpha(reflected,peak*.64));
        pooled.setColorAt(.72,alpha(reflected,peak*.16));
        pooled.setColorAt(1,alpha(reflected,0.));
        p->fillRect(QRectF(-1,-1,2,2),pooled);
        p->restore();
    }
    if (pressure>0 && level>1)
        p->fillRect(rect,alpha(night?QColor("#050811"):QColor("#122f47"),pressure*.13));
    p->restore();
    if (clear) {
        const qreal gloss=read(options,"gloss",.4);
        const qreal reflect=read(options,"reflection",.45);
        // The silhouette reads as cut glass: an internal lowlight separates the high
        // silver rim from the transmitted scene. No additive halo around the controls.
        const auto inner=rect.adjusted(1.45,1.45,-1.45,-1.45);
        if (!inner.isEmpty()) {
            QLinearGradient shade(inner.topLeft(),inner.bottomLeft());
            shade.setColorAt(0,alpha(QColor("#102735"),reflect*(extreme?.40:.28)));
            shade.setColorAt(.42,alpha(QColor("#102735"),.025));
            shade.setColorAt(1,alpha(QColor("#08141d"),reflect*(extreme?.59:.39)));
            p->setPen(QPen(shade,1.05));
            p->setBrush(Qt::NoBrush);
            p->drawRoundedRect(inner,qMax(0.,radius-1.45),qMax(0.,radius-1.45));
        }
        const qreal phase=gain>0. ? .25+(qBound(0.,px/qMax(1.,rect.width()),1.)-.25)*cursorAlpha*gain*.55 : .25;
        QLinearGradient spec(rect.topLeft()+QPointF(rect.width()*phase*.45,0),
                             rect.bottomRight()-QPointF(rect.width()*(1.-phase)*.35,0));
        spec.setColorAt(0,alpha(Qt::white,.30+gloss*.61+gain*.15));
        spec.setColorAt(.30,alpha(Qt::white,.17+reflect*.37));
        spec.setColorAt(.58,alpha(Qt::white,.13+reflect*.22));
        spec.setColorAt(1,alpha(Qt::white,.25+reflect*.68));
        p->setPen(QPen(spec,convex ? 1.65 : extreme?1.38:1.06));
    } else if (glass) {
        const qreal gloss=read(options,"gloss",.4);
        const qreal reflect=read(options,"reflection",.45);
        const qreal phase=hover?qBound(0.,px/qMax(1.,rect.width()),1.):.25;
        QLinearGradient rim(rect.topLeft()+QPointF(phase*rect.width()*.48,0),
                            rect.bottomRight()-QPointF(phase*rect.width()*.4,0));
        rim.setColorAt(0,alpha(Qt::white,.07+gloss*.74+gain*.18));
        rim.setColorAt(.44,alpha(Qt::white,.04+reflect*.14));
        rim.setColorAt(.7,alpha(QColor("#192939"),reflect*.34));
        rim.setColorAt(1,alpha(Qt::white,reflect*.83));
        p->setPen(QPen(rim,.65+read(options,"thickness",.5)*1.4));
    } else p->setPen(QPen(alpha(beam,marked?.75:.22),1));
    p->setBrush(Qt::NoBrush); p->drawPath(shape);
}
void registerLabOptics() {
    qmlRegisterType<OpticsScene>("Omnora.Optics",1,0,"OpticsScene");
    qmlRegisterType<OpticsLens>("Omnora.Optics",1,0,"OpticsLens");
}
