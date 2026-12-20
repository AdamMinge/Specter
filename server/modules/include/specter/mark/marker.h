#ifndef SPECTER_MARK_MARKER_H
#define SPECTER_MARK_MARKER_H

/* ------------------------------------ Qt ---------------------------------- */
#include <QColor>
#include <QObject>
#include <QPoint>
#include <QPointer>
#include <QWidget>
/* --------------------------------- Standard ------------------------------- */
#include <memory>
/* ----------------------------------- Local -------------------------------- */
#include "specter/export.h"
/* -------------------------------------------------------------------------- */

namespace specter
{

    class MarkerWidgetTooltip;
    class MarkerWidgetMarker;

    /* ---------------------------------- Marker ------------------------------- */

    // While it is started, a frame and a tooltip follow the mouse from widget to widget. The two windows exist only then,
    // and are no part of the application's objects (see isOwn()).
    class LIB_SPECTER_API Marker : public QObject
    {
        Q_OBJECT

    public:
        explicit Marker(QObject *parent = nullptr);
        ~Marker() override;

        void start();
        void stop();
        [[nodiscard]] bool isMarking() const { return m_frame != nullptr; }

        [[nodiscard]] QColor getMarkerColor() const { return m_color; }
        void setMarkerColor(QColor color);

        bool eventFilter(QObject *object, QEvent *event) override;

    Q_SIGNALS:
        void currentWidgetChanged(QWidget *widget);

    private:
        void mouseMoved(const QPoint &screen);

    private:
        QColor m_color = Qt::red;
        std::unique_ptr<MarkerWidgetTooltip> m_tooltip;
        std::unique_ptr<MarkerWidgetMarker> m_frame;
        QPointer<QWidget> m_current;
    };

} // namespace specter

#endif // SPECTER_MARK_MARKER_H
