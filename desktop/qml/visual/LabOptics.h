#pragma once
#include <QImage>
#include <QPointer>
#include <QQuickPaintedItem>
#include <QUrl>
#include <QVariantAnimation>
#include <QVariantMap>

// Window-local background shared by the glass controls.
class OpticsScene : public QQuickPaintedItem {
    Q_OBJECT
    Q_PROPERTY(QString imageNotice READ imageNotice NOTIFY wallpaperChanged)
    Q_PROPERTY(bool hasWallpaper READ hasWallpaper NOTIFY wallpaperChanged)
    Q_PROPERTY(bool ready READ ready NOTIFY refreshed)
public:
    using QQuickPaintedItem::QQuickPaintedItem;
    Q_INVOKABLE void configure(int mode, bool dark, const QUrl &source);
    Q_INVOKABLE bool loadWallpaper(const QUrl &source);
    Q_INVOKABLE void setWallpaperStrength(int percent);
    QString imageNotice() const { return notice; }
    bool hasWallpaper() const { return !original.isNull(); }
    bool ready() const { return !field.isNull(); }
    const QImage &sample(int radius);
    void paint(QPainter *) override;
signals:
    void wallpaperChanged();
    void refreshed();
protected:
    void geometryChange(const QRectF &, const QRectF &) override;
    void updatePolish() override;
private:
    QImage original, field, haze;
    QUrl selected;
    int style = 1, blur = -1, wallpaperStrength = 32;
    bool night = false;
    QString notice;
};

class OpticsLens : public QQuickPaintedItem {
    Q_OBJECT
    Q_PROPERTY(QColor foreground READ foreground NOTIFY foregroundChanged)
    Q_PROPERTY(bool degraded READ degraded NOTIFY degradedChanged)
public:
    explicit OpticsLens(QQuickItem *parent = nullptr);
    Q_INVOKABLE void configure(QQuickItem *scene, const QVariantMap &values,
                               bool dark, bool plain, bool selected);
    Q_INVOKABLE void illuminate(qreal x, qreal y, qreal press);
    QColor foreground() const { return ink; }
    bool degraded() const { return fallback; }
    void paint(QPainter *) override;
signals:
    void foregroundChanged();
    void degradedChanged();
protected:
    void geometryChange(const QRectF &, const QRectF &) override;
    void updatePolish() override;
private:
    void followParents();
    QPointer<OpticsScene> field;
    QList<QMetaObject::Connection> watchers;
    QVariantMap options;
    QImage panel;
    QColor ink, base, beam;
    bool night = false, solid = false, marked = false, fallback = false;
    qreal px = -1, py = -1, pressure = 0, radius = 0, lum = 0;
    QVariantAnimation cursorFade;
    qreal cursorAlpha = 0.;
    bool cursorOver = false;
};
void registerLabOptics();
