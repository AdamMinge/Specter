/* ----------------------------------- Local -------------------------------- */
#include "specter/mark/marker.h"

#include "specter/log/log.h"
#include "specter/mark/widget_marker.h"
#include "specter/mark/widget_tooltip.h"
#include "specter/search/utils.h"
/* ------------------------------------ Qt ---------------------------------- */
#include <QApplication>
#include <QMouseEvent>
/* -------------------------------------------------------------------------- */

namespace specter
{

    /* ---------------------------------- Marker ------------------------------- */

    Marker::Marker(QObject *parent) : QObject(parent) {}

    Marker::~Marker() { stop(); }

    void Marker::start()
    {
        if (isMarking())
            return;
        qCInfo(log::lcMark, "marker shown");
        m_tooltip = std::make_unique<MarkerWidgetTooltip>();
        m_frame = std::make_unique<MarkerWidgetMarker>();
        m_frame->setColor(m_color);
        qApp->installEventFilter(this);
    }

    void Marker::stop()
    {
        if (!isMarking())
            return;
        qCInfo(log::lcMark, "marker hidden");
        if (qApp)
            qApp->removeEventFilter(this);
        m_tooltip.reset();
        m_frame.reset();
        m_current = nullptr;
    }

    void Marker::setMarkerColor(QColor color)
    {
        m_color = color;
        if (m_frame)
            m_frame->setColor(color);
    }

    bool Marker::eventFilter(QObject *object, QEvent *event)
    {
        if (event->type() == QEvent::MouseMove)
            mouseMoved(static_cast<QMouseEvent *>(event)->globalPosition().toPoint());
        return QObject::eventFilter(object, event);
    }

    void Marker::mouseMoved(const QPoint &screen)
    {
        auto *widget = QApplication::widgetAt(screen);
        if (widget && isOwn(widget->window())) // the tooltip came in between: it moves on now
            widget = m_current;

        m_tooltip->move(screen + QPoint(10, 10));
        if (widget == m_current)
            return;
        m_current = widget;
        m_tooltip->setWidget(widget);
        m_frame->setWidget(widget);
        Q_EMIT currentWidgetChanged(widget);
    }

} // namespace specter
